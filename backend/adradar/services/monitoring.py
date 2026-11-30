"""Coleta programada, saúde das fontes e agendador em segundo plano."""
from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import date, datetime, timedelta, timezone

from .. import db
from ..config import get_settings
from ..security import decrypt

STALE_AFTER_HOURS = {"meta_ad_library": 48, "meta_marketing": 36}


def source_health() -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for s in db.rows("SELECT * FROM data_sources ORDER BY kind, name"):
        last = db.parse_dt(s["last_success_at"])
        stale = None
        if last and s["code"] in STALE_AFTER_HOURS:
            stale = (now - last) > timedelta(hours=STALE_AFTER_HOURS[s["code"]])
        out.append({**s, "stale": stale, "hours_since_success": round((now - last).total_seconds() / 3600, 1) if last else None,
                    "open_outage": db.one("SELECT started_at, error FROM source_outages WHERE source_code = ? AND ended_at IS NULL", (s["code"],))})
    return out


def _source_ok(code: str) -> None:
    db.execute("UPDATE data_sources SET last_success_at = ?, status = 'connected', last_error = NULL WHERE code = ?", (db.now_iso(), code))
    db.execute("UPDATE source_outages SET ended_at = ? WHERE source_code = ? AND ended_at IS NULL", (db.now_iso(), code))


def _source_fail(code: str, err: str) -> None:
    db.execute("UPDATE data_sources SET last_error_at = ?, last_error = ? WHERE code = ?", (db.now_iso(), err[:500], code))
    if not db.one("SELECT id FROM source_outages WHERE source_code = ? AND ended_at IS NULL", (code,)):
        db.insert("source_outages", {"id": db.new_id(), "source_code": code, "started_at": db.now_iso(), "error": err[:500]})


def run_monitor(m: dict, fetcher=None) -> dict:
    """Executa um monitor. fetcher permite injetar a chamada à API (testes)."""
    from ..integrations import meta_ad_library as mal
    from . import collector, creatives
    sources = db.jload(m["sources"], ["meta_ad_library"])
    terms = db.jload(m["terms"], []) + db.jload(m["advertisers"], [])
    countries = db.jload(m["countries"], []) or ["BR"]
    results = []
    for src in sources:
        run_id = db.new_id("run_")
        db.insert("collection_runs", {"id": run_id, "source_code": src, "monitor_id": m["id"], "query_json": json.dumps({"terms": terms, "countries": countries}),
                                      "status": "running", "started_at": db.now_iso()})
        if src != "meta_ad_library":
            db.update("collection_runs", {"id": run_id}, {"status": "skipped", "error": "Fonte sem coleta automática disponível.", "finished_at": db.now_iso()})
            continue
        if not (fetcher or mal.resolve_token()[0]):
            db.update("collection_runs", {"id": run_id}, {"status": "pending_credentials", "error": "Sem token da Ad Library: conecte a Meta com o e-mail do proprietário ou defina META_AD_LIBRARY_TOKEN.", "finished_at": db.now_iso()})
            results.append({"source": src, "status": "pending_credentials"})
            continue
        try:
            from .. routes.admin import limit
            items = []
            for term in terms or [""]:
                q = mal.Query(terms=term, countries=countries, limit=limit("max_ads_per_collection"))
                raw = fetcher(q) if fetcher else mal.fetch(q)
                items += [mal.normalize(x, countries) for x in raw]
            st = collector.ingest(items, run_id)
            creatives.persist_clusters([a for a in db.rows("SELECT * FROM ads WHERE is_demo = 0 AND last_seen_at >= ? AND cluster_id IS NULL", (db.to_iso(datetime.now(timezone.utc) - timedelta(days=1)),))][:3000])
            db.update("collection_runs", {"id": run_id}, {"status": "success", "items_found": st["found"], "items_new": st["new"], "items_changed": st["changed"], "finished_at": db.now_iso()})
            _source_ok(src)
            results.append({"source": src, "status": "success", **st})
        except Exception as e:
            db.update("collection_runs", {"id": run_id}, {"status": "error", "error": str(e)[:1000], "finished_at": db.now_iso()})
            _source_fail(src, str(e))
            results.append({"source": src, "status": "error", "error": str(e)})
    nxt = db.to_iso(datetime.now(timezone.utc) + timedelta(hours=m["frequency_hours"]))
    db.update("monitors", {"id": m["id"]}, {"last_run_at": db.now_iso(), "next_run_at": nxt})
    return {"monitor_id": m["id"], "results": results, "next_run_at": nxt}


def sync_meta_accounts(org_id: str | None = None, http=None) -> list[dict]:
    from ..integrations import meta_marketing as mm
    out = []
    creds = db.rows("SELECT * FROM connector_credentials WHERE source_code = 'meta_marketing'" + (" AND org_id = ?" if org_id else ""), (org_id,) if org_id else ())
    for c in creds:
        blob = json.loads(decrypt(c["encrypted_blob"]) or "{}")
        token = blob.get("access_token")
        if not token:
            continue
        for acc in db.rows("SELECT * FROM ad_accounts WHERE org_id = ? AND source_code = 'meta_marketing' AND status = 'active'", (c["org_id"],)):
            since = db.today() - timedelta(days=3 if acc["last_sync_at"] else 89)
            try:
                rows = mm.fetch_insights(token, acc["external_id"], since, db.today(), http=http)
                store_insights(c["org_id"], acc["id"], rows, "meta_marketing")
                db.update("ad_accounts", {"id": acc["id"]}, {"last_sync_at": db.now_iso()})
                _source_ok("meta_marketing")
                out.append({"account": acc["name"], "rows": len(rows)})
            except mm.MarketingApiError as e:
                if e.token_expired:
                    db.update("ad_accounts", {"id": acc["id"]}, {"status": "token_expired"})
                _source_fail("meta_marketing", str(e))
                out.append({"account": acc["name"], "error": str(e)})
    return out


def store_insights(org_id: str, account_id: str, rows: list[dict], source: str, is_demo: int = 0) -> None:
    with db.tx():
        for r in rows:
            c = db.one("SELECT id FROM campaigns WHERE ad_account_id = ? AND external_id = ?", (account_id, r["campaign_external_id"]))
            if not c:
                c = {"id": db.new_id("cmp_")}
                db.insert("campaigns", {"id": c["id"], "org_id": org_id, "ad_account_id": account_id, "external_id": r["campaign_external_id"], "name": r["campaign_name"],
                                        "objective": r.get("objective"), "is_demo": is_demo})
            s = db.one("SELECT id FROM adsets WHERE campaign_id = ? AND external_id = ?", (c["id"], r["adset_external_id"]))
            if not s:
                s = {"id": db.new_id("ads_")}
                db.insert("adsets", {"id": s["id"], "org_id": org_id, "campaign_id": c["id"], "external_id": r["adset_external_id"], "name": r["adset_name"], "is_demo": is_demo})
            a = db.one("SELECT id FROM own_ads WHERE adset_id = ? AND external_id = ?", (s["id"], r["ad_external_id"]))
            if not a:
                a = {"id": db.new_id("oad_")}
                db.insert("own_ads", {"id": a["id"], "org_id": org_id, "adset_id": s["id"], "external_id": r["ad_external_id"], "name": r["ad_name"], "is_demo": is_demo})
            vals = {k: r[k] for k in ("spend_cents", "impressions", "reach", "clicks", "platform_conversions", "platform_revenue_cents")}
            ex = db.one("SELECT id FROM daily_insights WHERE level = 'ad' AND entity_id = ? AND day = ? AND source_code = ?", (a["id"], r["day"], source))
            if ex:  # a Meta revisa números dos últimos dias: atualiza em vez de duplicar
                db.update("daily_insights", {"id": ex["id"]}, {**vals, "collected_at": db.now_iso()})
            else:
                db.insert("daily_insights", {"id": db.new_id("ins_"), "org_id": org_id, "level": "ad", "entity_id": a["id"], "campaign_id": c["id"], "day": r["day"],
                                             "source_code": source, "collected_at": db.now_iso(), "is_demo": is_demo, **vals})


def sandbox_renewals(now: datetime | None = None) -> int:
    """Somente fora de produção: simula a cobrança que o provedor faria ao fim do teste/período (sandbox)."""
    if not get_settings().allow_sandbox_payments:
        return 0
    from ..payments import sandbox_provider as sp
    from . import subscription
    now = now or datetime.now(timezone.utc)
    n = 0
    for s in db.rows("SELECT * FROM subscriptions WHERE provider = 'sandbox' AND billing_authorized_at IS NOT NULL AND cancel_at_period_end = 0 AND status IN ('trialing','active','past_due')"):
        due = db.parse_dt(s["current_period_end"] if s["status"] == "active" else s["trial_end"]) if (s["current_period_end"] or s["trial_end"]) else None
        if s["status"] == "past_due":
            due = db.parse_dt(s["current_period_end"] or s["trial_end"])
        if not due or now < due:
            continue
        ev = {"event_id": f"renew:{s['id']}:{db.to_iso(due)}", "kind": "payment_succeeded", "org_id": s["org_id"], "payment_id": f"sbx_in_{s['id'][-6:]}_{int(due.timestamp())}",
              "amount_cents": 6990, "currency": "BRL", "period_start": db.to_iso(due), "period_end": db.to_iso(due + timedelta(days=30))}
        raw = json.dumps(ev).encode()
        subscription.handle_webhook("sandbox", raw, {"x-sandbox-signature": sp.sign(raw)})
        n += 1
    return n


def tick(now: datetime | None = None) -> dict:
    from . import alerts, lgpd, subscription
    now = now or datetime.now(timezone.utc)
    out = {"monitors": 0, "reminders": 0, "renewals": 0, "alerts": 0}
    agents_on = bool(db.scalar("SELECT COUNT(*) FROM agents WHERE enabled = 1"))
    if not agents_on:  # sem agentes, o agendador simples faz a coleta; com agentes, o RADAR GLOBAL assume
        for m in db.rows("SELECT * FROM monitors WHERE active = 1 AND (next_run_at IS NULL OR next_run_at <= ?)", (db.to_iso(now),)):
            run_monitor(m)
            out["monitors"] += 1
    out["reminders"] = subscription.send_trial_reminders(now)
    out["renewals"] = sandbox_renewals(now)
    last = db.scalar("SELECT value FROM app_settings WHERE key = 'last_daily_jobs'")
    if last != str(now.date()):
        db.execute("INSERT INTO app_settings (key, value) VALUES ('last_daily_jobs', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (str(now.date()),))
        if not agents_on:
            sync_meta_accounts()
            for org in db.rows("SELECT id FROM organizations"):
                out["alerts"] += alerts.evaluate(org["id"], 0)
            subscription.reprocess_failed_webhooks()
        lgpd.apply_retention(now)
    return out


class Scheduler:
    def __init__(self, interval_s: int = 60):
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._t: threading.Thread | None = None

    def start(self) -> None:
        if self._t:
            return
        self._t = threading.Thread(target=self._loop, name="adradar-scheduler", daemon=True)
        self._t.start()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            try:
                tick()
            except Exception:
                traceback.print_exc()
            finally:
                db.close()

    def stop(self) -> None:
        self._stop.set()


scheduler = Scheduler()

"""Rastreamento de cliques/eventos, ingestão de pedidos com deduplicação, modelos de atribuição e conciliação."""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from .. import db
from ..integrations.checkouts import NormalizedOrder
from ..security import pii_hash

MODELS = {"last_click": "Último clique", "first_click": "Primeiro clique", "linear": "Linear (todos os cliques da janela)"}
SALE_STATUSES = ("paid", "refunded", "chargeback")


def tracking_key(org_id: str) -> str:
    k = db.scalar("SELECT tracking_key FROM organizations WHERE id = ?", (org_id,))
    if not k:
        k = "trk_" + secrets.token_urlsafe(12)
        db.execute("UPDATE organizations SET tracking_key = ? WHERE id = ?", (k, org_id))
    return k


def org_by_tracking_key(key: str) -> str | None:
    return db.scalar("SELECT id FROM organizations WHERE tracking_key = ?", (key,))


def _resolve_ids(org_id: str, campaign: str | None, adset: str | None, ad: str | None, utm_campaign: str | None, utm_content: str | None) -> dict:
    """Mapeia ids/UTMs externos para entidades internas da organização."""
    out = {"campaign_id": None, "adset_id": None, "ad_id": None}
    if ad or utm_content:
        r = db.one("""SELECT oa.id ad_id, s.id adset_id, c.id campaign_id FROM own_ads oa JOIN adsets s ON s.id = oa.adset_id JOIN campaigns c ON c.id = s.campaign_id
                      WHERE oa.org_id = ? AND (oa.external_id = ? OR oa.external_id = ? OR oa.name = ?) LIMIT 1""", (org_id, ad, utm_content, utm_content))
        if r:
            return r
    if adset:
        r = db.one("SELECT s.id adset_id, s.campaign_id FROM adsets s WHERE s.org_id = ? AND s.external_id = ? LIMIT 1", (org_id, adset))
        if r:
            out.update(r)
            return out
    if campaign or utm_campaign:
        r = db.one("SELECT id FROM campaigns WHERE org_id = ? AND (external_id = ? OR external_id = ? OR name = ?) LIMIT 1", (org_id, campaign, utm_campaign, utm_campaign))
        if r:
            out["campaign_id"] = r["id"]
    return out


def record_click(org_id: str, p: dict, ip: str | None = None, ua: str | None = None, is_demo: int = 0, at: str | None = None) -> dict:
    click_id = p.get("click_id") or ("adr_" + secrets.token_hex(10))
    visitor_id = p.get("visitor_id") or ("v_" + secrets.token_hex(10))
    ids = _resolve_ids(org_id, p.get("campaign_id"), p.get("adset_id"), p.get("ad_id"), p.get("utm_campaign"), p.get("utm_content"))
    db.insert_ignore("tracking_sessions", {
        "id": db.new_id("ses_"), "org_id": org_id, "click_id": click_id, "visitor_id": visitor_id, "fbclid": p.get("fbclid"), "gclid": p.get("gclid"),
        "utm_source": p.get("utm_source"), "utm_medium": p.get("utm_medium"), "utm_campaign": p.get("utm_campaign"), "utm_content": p.get("utm_content"),
        "utm_term": p.get("utm_term"), **ids, "landing_url": (p.get("url") or "")[:1000], "ip_hash": pii_hash(ip), "ua_hash": pii_hash(ua),
        "is_demo": is_demo, "created_at": at or db.now_iso(),
    })
    return {"click_id": click_id, "visitor_id": visitor_id}


def record_event(org_id: str, p: dict, source: str = "tracker", is_demo: int = 0) -> bool:
    return db.insert_ignore("tracking_events", {
        "id": db.new_id("evt_"), "org_id": org_id, "event_id": str(p["event_id"])[:200], "click_id": p.get("click_id"), "name": p["name"][:60],
        "value_cents": p.get("value_cents"), "currency": p.get("currency"), "source": source, "is_demo": is_demo, "occurred_at": p.get("occurred_at") or db.now_iso(),
    })


STATUS_RANK = {"pending": 0, "canceled": 1, "paid": 2, "refunded": 3, "chargeback": 4}


def upsert_order(org_id: str, source: str, o: NormalizedOrder, is_demo: int = 0) -> dict:
    """Idempotente: o mesmo pedido nunca é contabilizado duas vezes (UNIQUE org+fonte+id externo)."""
    now = db.now_iso()
    with db.tx():
        ex = db.one("SELECT * FROM orders WHERE org_id = ? AND source_code = ? AND external_id = ?", (org_id, source, o.external_id))
        click = o.click_id
        sess = db.one("SELECT * FROM tracking_sessions WHERE org_id = ? AND click_id = ?", (org_id, click)) if click else None
        ids = {"campaign_id": sess["campaign_id"], "adset_id": sess["adset_id"], "ad_id": sess["ad_id"]} if sess else \
            _resolve_ids(org_id, None, None, None, o.utm.get("utm_campaign"), o.utm.get("utm_content"))
        if not ex:
            db.insert("orders", {
                "id": db.new_id("ord_"), "org_id": org_id, "source_code": source, "external_id": o.external_id, "status": o.status,
                "gross_cents": o.gross_cents, "fees_cents": o.fees_cents, "commission_cents": o.commission_cents, "tax_cents": o.tax_cents,
                "currency": o.currency, "product_ref": o.product_ref, "customer_hash": pii_hash(o.customer_email), "click_id": click,
                "visitor_id": o.visitor_id or (sess["visitor_id"] if sess else None),
                "utm_source": o.utm.get("utm_source"), "utm_campaign": o.utm.get("utm_campaign"), "utm_content": o.utm.get("utm_content"), **ids,
                "ordered_at": o.ordered_at or o.paid_at or now, "paid_at": o.paid_at, "refunded_at": o.refunded_at, "is_demo": is_demo,
                "created_at": now, "updated_at": now,
            })
            order = db.one("SELECT * FROM orders WHERE org_id = ? AND source_code = ? AND external_id = ?", (org_id, source, o.external_id))
            result = "created"
        else:
            order = ex
            upd = {"updated_at": now}
            if STATUS_RANK.get(o.status, 0) >= STATUS_RANK.get(ex["status"], 0) and o.status != ex["status"]:
                upd["status"] = o.status
            if o.paid_at and not ex["paid_at"]:
                upd["paid_at"] = o.paid_at
            if o.refunded_at and not ex["refunded_at"]:
                upd["refunded_at"] = o.refunded_at
            for k in ("fees_cents", "commission_cents", "tax_cents"):
                if getattr(o, k) and not ex[k]:
                    upd[k] = getattr(o, k)
            if not ex["click_id"] and click:
                upd.update(click_id=click, **ids)
            db.update("orders", {"id": ex["id"]}, upd)
            result = "updated" if len(upd) > 1 else "duplicate"
        if o.status == "paid" and o.paid_at:
            db.insert_ignore("order_payments", {"id": db.new_id(), "order_id": order["id"], "external_ref": o.event_id or o.external_id,
                                                "amount_cents": o.gross_cents, "status": "paid", "occurred_at": o.paid_at})
        if o.status in ("refunded", "chargeback") and o.refund_cents:
            db.insert_ignore("refunds", {"id": db.new_id(), "order_id": order["id"], "kind": "chargeback" if o.status == "chargeback" else "refund",
                                         "amount_cents": o.refund_cents, "external_ref": o.event_id or f"{o.external_id}:{o.status}", "occurred_at": o.refunded_at or now})
    return {"result": result, "order_id": order["id"]}


def credits(org_id: str, orders: list[dict], model: str, window_days: int) -> dict[str, list[tuple[dict, float]]]:
    """Para cada pedido: lista de (toque {campaign_id, adset_id, ad_id}, peso). Pedidos sem toque ficam com lista vazia (não atribuídos)."""
    out: dict[str, list] = {}
    for o in orders:
        touch = {"campaign_id": o["campaign_id"], "adset_id": o["adset_id"], "ad_id": o["ad_id"]}
        if model == "last_click" or not o.get("visitor_id"):
            out[o["id"]] = [(touch, 1.0)] if o["campaign_id"] else []
            continue
        ref = db.parse_dt(o["ordered_at"])
        sess = db.rows("""SELECT campaign_id, adset_id, ad_id, created_at FROM tracking_sessions WHERE org_id = ? AND visitor_id = ? AND campaign_id IS NOT NULL
                          AND created_at <= ? AND created_at >= ? ORDER BY created_at""",
                       (org_id, o["visitor_id"], o["ordered_at"], db.to_iso(ref - timedelta(days=window_days))))
        if not sess:
            out[o["id"]] = [(touch, 1.0)] if o["campaign_id"] else []
        elif model == "first_click":
            out[o["id"]] = [(sess[0], 1.0)]
        else:
            w = 1.0 / len(sess)
            out[o["id"]] = [(s, w) for s in sess]
    return out


def reconciliation(org_id: str, is_demo: int, since: str, until: str) -> dict:
    """Compara vendas do checkout (fonte da verdade financeira) com conversões informadas pelas plataformas de anúncio."""
    until_end = until + "T23:59:59Z"
    orders = db.rows("SELECT * FROM orders WHERE org_id = ? AND is_demo = ? AND ordered_at >= ? AND ordered_at <= ? AND status IN ('paid','refunded','chargeback')",
                     (org_id, is_demo, since, until_end))
    by_c: dict[str, dict] = {}
    for c in db.rows("SELECT id, name FROM campaigns WHERE org_id = ? AND is_demo = ?", (org_id, is_demo)):
        by_c[c["id"]] = {"campaign_id": c["id"], "campaign": c["name"], "checkout_orders": 0, "platform_conversions": 0}
    for r in db.rows("""SELECT campaign_id, SUM(platform_conversions) pc FROM daily_insights WHERE org_id = ? AND is_demo = ? AND day >= ? AND day <= ? AND level = 'ad'
                        GROUP BY campaign_id""", (org_id, is_demo, since, until)):
        if r["campaign_id"] in by_c:
            by_c[r["campaign_id"]]["platform_conversions"] = r["pc"] or 0
    unattributed = 0
    for o in orders:
        if o["campaign_id"] and o["campaign_id"] in by_c:
            by_c[o["campaign_id"]]["checkout_orders"] += 1
        else:
            unattributed += 1
    rows = []
    for v in by_c.values():
        if not v["checkout_orders"] and not v["platform_conversions"]:
            continue
        diff = v["platform_conversions"] - v["checkout_orders"]
        v["difference"] = diff
        v["difference_pct"] = round(diff / v["checkout_orders"], 3) if v["checkout_orders"] else None
        v["status"] = "ok" if abs(diff) <= max(1, 0.1 * max(v["checkout_orders"], 1)) else "divergente"
        rows.append(v)
    orphan_clicks = db.scalar("""SELECT COUNT(*) FROM orders o WHERE o.org_id = ? AND o.is_demo = ? AND o.click_id IS NOT NULL AND o.ordered_at >= ? AND o.ordered_at <= ?
                                 AND NOT EXISTS (SELECT 1 FROM tracking_sessions s WHERE s.org_id = o.org_id AND s.click_id = o.click_id)""", (org_id, is_demo, since, until_end))
    purchase_events = db.scalar("""SELECT COUNT(*) FROM tracking_events e WHERE e.org_id = ? AND e.is_demo = ? AND e.name = 'purchase' AND e.occurred_at >= ? AND e.occurred_at <= ?""",
                                (org_id, is_demo, since, until_end))
    return {"period": [since, until], "checkout_orders_total": len(orders), "unattributed_orders": unattributed,
            "orders_with_unknown_click": orphan_clicks, "tracker_purchase_events": purchase_events, "by_campaign": rows,
            "note": "Vendas do checkout são a referência financeira. Conversões da plataforma são exibidas apenas para comparação e não somam receita."}

"""GLOBAL TREND RADAR — consulta e agregação de anúncios observados, sempre com evidências e origem."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from .. import db
from ..integrations.meta_ad_library import coverage_note
from . import collector
from .intelligence import INSUFFICIENT, data_confidence, obs_date, trend_score

GROUPS = {"offer": "Oferta (domínio de destino)", "advertiser": "Anunciante", "niche": "Nicho", "country": "País"}
REGIONS = {
    "EU": ["AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE"],
    "LATAM": ["BR", "AR", "CL", "CO", "MX", "PE", "UY", "PY", "EC", "BO", "VE"],
}


def ad_library_link(ad: dict) -> str | None:
    if ad["source_code"] == "meta_ad_library":
        return f"https://www.facebook.com/ads/library/?id={ad['external_id']}"
    return ad.get("snapshot_url")


def query_ads(is_demo: int, f: dict) -> list[dict]:
    window = int(f.get("period_days") or 14)
    since = str(db.today() - timedelta(days=window * 2 - 1))
    where = ["a.is_demo = ?", "COALESCE(a.start_date, substr(a.first_seen_at, 1, 10)) >= ?"]
    params: list = [is_demo, since]
    if f.get("q"):
        for term in str(f["q"]).lower().split()[:6]:
            where.append("(lower(COALESCE(a.body_text,'')) LIKE ? OR lower(COALESCE(a.title,'')) LIKE ? OR lower(COALESCE(a.description,'')) LIKE ? OR lower(adv.name) LIKE ? OR lower(COALESCE(a.landing_domain,'')) LIKE ?)")
            params += [f"%{term}%"] * 5
    countries = expand_countries(f.get("countries"))
    if countries:
        where.append("(" + " OR ".join("a.countries LIKE ?" for _ in countries) + ")")
        params += [f'%"{c}"%' for c in countries]
    if f.get("language"):
        where.append("a.languages LIKE ?")
        params.append(f'%"{f["language"]}"%')
    if f.get("niche"):
        where.append("(a.niche_id = ? OR n.slug = ?)")
        params += [f["niche"], f["niche"]]
    if f.get("advertiser_id"):
        where.append("a.advertiser_id = ?")
        params.append(f["advertiser_id"])
    if f.get("offer_id"):
        where.append("a.offer_id = ?")
        params.append(f["offer_id"])
    if f.get("source"):
        where.append("a.source_code = ?")
        params.append(f["source"])
    if f.get("digital_only"):
        where.append("(" + " OR ".join("a.landing_domain LIKE ?" for _ in collector.DIGITAL_DOMAINS) + ")")
        params += [f"%{d}%" for d in collector.DIGITAL_DOMAINS]
    if f.get("active_only"):
        where.append("a.is_active = 1")
    sql = f"""SELECT a.*, adv.name AS advertiser_name, adv.page_url AS advertiser_url, n.name AS niche_name, n.slug AS niche_slug
              FROM ads a LEFT JOIN advertisers adv ON adv.id = a.advertiser_id LEFT JOIN niches n ON n.id = a.niche_id
              WHERE {' AND '.join(where)} ORDER BY a.start_date DESC LIMIT 20000"""
    return db.rows(sql, params)


def expand_countries(cs) -> list[str]:
    if not cs:
        return []
    if isinstance(cs, str):
        cs = [c.strip() for c in cs.split(",") if c.strip()]
    out: list[str] = []
    for c in cs:
        out += REGIONS.get(c.upper(), [c.upper()])
    return sorted(set(out))


def _key(ad: dict, group: str) -> list[tuple[str, str]]:
    if group == "offer":
        return [(ad["offer_id"], ad["landing_domain"])] if ad.get("offer_id") else []
    if group == "advertiser":
        return [(ad["advertiser_id"], ad["advertiser_name"])] if ad.get("advertiser_id") else []
    if group == "niche":
        return [(ad["niche_id"], ad["niche_name"])] if ad.get("niche_id") else []
    if group == "country":
        return [(c, c) for c in db.jload(ad["countries"], [])]
    return []


def evidence(ads: list[dict], k: int = 5) -> list[dict]:
    sample = sorted(ads, key=lambda a: a.get("start_date") or "", reverse=True)[:k]
    return [{"ad_id": a["id"], "advertiser": a.get("advertiser_name"), "start_date": a.get("start_date"), "is_active": bool(a["is_active"]),
             "text_excerpt": (a.get("body_text") or a.get("title") or "")[:140], "link": ad_library_link(a), "source": a["source_code"],
             "first_seen_at": a["first_seen_at"], "last_seen_at": a["last_seen_at"]} for a in sample]


def radar(is_demo: int, f: dict, group: str = "offer", limit: int = 50) -> dict:
    if group not in GROUPS:
        group = "offer"
    window = int(f.get("period_days") or 14)
    ads = query_ads(is_demo, f)
    buckets: dict[str, dict] = {}
    for a in ads:
        for k, label in _key(a, group):
            b = buckets.setdefault(k, {"key": k, "label": label, "ads": []})
            b["ads"].append(a)
    ordered = sorted(buckets.values(), key=lambda b: len(b["ads"]), reverse=True)[:limit]
    countries = expand_countries(f.get("countries"))
    results = []
    for b in ordered:
        group_ads = b["ads"]
        ts = trend_score(group_ads, window_days=window)
        dc = data_confidence(group_ads, countries)
        results.append({
            "key": b["key"], "label": b["label"], "group": group,
            "ads_observed": len(group_ads), "ads_current_window": ts["counts"]["ads_current_window"], "ads_previous_window": ts["counts"]["ads_previous_window"],
            "advertisers": len({a["advertiser_id"] for a in group_ads}), "active_ads": sum(1 for a in group_ads if a["is_active"]),
            "countries": sorted({c for a in group_ads for c in db.jload(a["countries"], [])}),
            "first_seen": min(a["first_seen_at"] for a in group_ads), "last_seen": max(a["last_seen_at"] for a in group_ads),
            "sources": sorted({a["source_code"] for a in group_ads}),
            "trend": ts, "confidence": dc, "evidence": evidence(group_ads),
        })
    results.sort(key=lambda r: (r["trend"]["score"] is not None, r["trend"]["score"] or 0), reverse=True)
    notes = []
    note = coverage_note(countries) if countries else None
    if note:
        notes.append(note)
    if not ads:
        notes.append("Nenhum anúncio encontrado nas fontes conectadas para estes filtros. Nenhum dado foi inventado para preencher o resultado.")
    return {"group": group, "group_label": GROUPS[group], "filters": {**f, "countries": countries}, "period_days": window,
            "total_ads": len(ads), "results": results, "notes": notes, "is_demo": bool(is_demo), "generated_at": db.now_iso(),
            "method": "Agregação de anúncios observados em coletas programadas; scores calculados pelo Intelligence Engine."}


def timeseries(ads: list[dict], days: int = 28) -> list[dict]:
    """Anúncios iniciados por dia (dado observado) — base dos gráficos."""
    today = db.today()
    counts = {str(today - timedelta(days=i)): 0 for i in range(days - 1, -1, -1)}
    for a in ads:
        d = str(obs_date(a))
        if d in counts:
            counts[d] += 1
    return [{"day": d, "new_ads": c} for d, c in counts.items()]


def entity_detail(is_demo: int, group: str, key: str, period_days: int = 14) -> dict:
    f = {"period_days": max(period_days, 14)}
    if group == "offer":
        f["offer_id"] = key
    elif group == "advertiser":
        f["advertiser_id"] = key
    elif group == "niche":
        f["niche"] = key
    ads = query_ads(is_demo, {**f, "period_days": 45})
    if group == "country":
        ads = [a for a in query_ads(is_demo, {"period_days": 45}) if key in db.jload(a["countries"], [])]
    snaps = []
    if ads:
        ids = [a["id"] for a in ads[:2000]]
        snaps = db.rows(f"""SELECT substr(collected_at, 1, 10) AS day, COUNT(DISTINCT ad_id) AS ads_seen, SUM(is_active) AS active_seen
                            FROM ad_snapshots WHERE ad_id IN ({','.join('?' * len(ids))}) GROUP BY substr(collected_at, 1, 10) ORDER BY day""", ids)
    return {"group": group, "key": key, "ads": [{**{k: a[k] for k in ("id", "source_code", "external_id", "body_text", "title", "description", "cta", "media_type",
                                                                     "landing_domain", "start_date", "end_date", "is_active", "first_seen_at", "last_seen_at", "advertiser_name", "niche_name")},
                                                  "countries": db.jload(a["countries"], []), "link": ad_library_link(a)} for a in ads[:300]],
            "series_new_ads": timeseries(ads, 45), "series_snapshots": snaps,
            "trend": trend_score(ads, window_days=period_days), "confidence": data_confidence(ads), "is_demo": bool(is_demo)}


def overview(is_demo: int, org_id: str) -> dict:
    from . import finance
    r = radar(is_demo, {"period_days": 14}, "offer", limit=30)
    niches = radar(is_demo, {"period_days": 14}, "niche", limit=12)
    week = str(db.today() - timedelta(days=6))
    new_offers = db.rows("SELECT id, landing_domain, first_seen_at FROM offers WHERE is_demo = ? AND first_seen_at >= ? ORDER BY first_seen_at DESC LIMIT 10", (is_demo, week))
    perf = finance.compute(org_id, is_demo, db.today() - timedelta(days=29), db.today(), level="account")
    alerts = db.rows("SELECT id, kind, severity, title, reason, created_at, read_at FROM alerts WHERE org_id = ? AND is_demo = ? ORDER BY created_at DESC LIMIT 6", (org_id, is_demo))
    from .monitoring import source_health
    all_ads = query_ads(is_demo, {"period_days": 14})
    return {
        "is_demo": bool(is_demo), "generated_at": db.now_iso(),
        "market": {"ads_observed_28d": r["total_ads"], "advertisers_identified": db.scalar("SELECT COUNT(*) FROM advertisers WHERE is_demo = ?", (is_demo,)),
                   "offers_monitored": db.scalar("SELECT COUNT(*) FROM offers WHERE is_demo = ?", (is_demo,)),
                   "series": timeseries(all_ads, 28),
                   "top_trends": [x for x in r["results"] if not x["trend"]["insufficient"]][:5],
                   "insufficient_count": sum(1 for x in r["results"] if x["trend"]["insufficient"]),
                   "new_offers_7d": new_offers, "top_niches": [x for x in niches["results"] if not x["trend"]["insufficient"]][:5]},
        "performance": perf["totals"] | {"has_data": perf["has_data"], "period": perf["period"]},
        "alerts": alerts, "sources": source_health(), "notes": r["notes"],
    }

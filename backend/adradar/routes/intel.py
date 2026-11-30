"""Início, O que está em alta, Anúncios e criativos, Oportunidades, Monitores, Fontes, Alertas, Pesquisa."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from pydantic import BaseModel, Field

from .. import db
from ..http import ApiError, Ctx, api, audit
from ..services import alerts, creatives, finance, intelligence, monitoring, nlsearch, trends


def _filters(q: dict) -> dict:
    f = {}
    for k in ("q", "language", "niche", "advertiser_id", "source", "offer_id"):
        if q.get(k):
            f[k] = q[k][:120]
    if q.get("countries"):
        f["countries"] = [c for c in q["countries"].split(",") if c][:30]
    if q.get("period_days"):
        f["period_days"] = max(1, min(int(q["period_days"]), 90))
    if q.get("digital_only") in ("1", "true"):
        f["digital_only"] = True
    if q.get("active_only") in ("1", "true"):
        f["active_only"] = True
    return f


@api("/api/overview")
def overview(ctx: Ctx):
    return trends.overview(int(ctx.show_demo), ctx.org_id)


@api("/api/radar")
def radar(ctx: Ctx):
    return trends.radar(int(ctx.show_demo), _filters(ctx.query), ctx.query.get("group", "offer"), limit=min(int(ctx.query.get("limit", 50)), 200))


@api("/api/radar/{group}/{key}")
def radar_detail(ctx: Ctx):
    return trends.entity_detail(int(ctx.show_demo), ctx.path["group"], ctx.path["key"], int(ctx.query.get("period_days", 14)))


class SearchIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)


@api("/api/search", ["POST"], body=SearchIn)
def search(ctx: Ctx):
    p = nlsearch.parse(ctx.body.text)
    out = {"interpretation": p}
    if p["intent"] in ("trends", "opportunities"):
        out["radar"] = trends.radar(int(ctx.show_demo), p["filters"], p["group"], limit=20)
    elif p["intent"] == "own_performance":
        days = p["filters"].get("period_days", 30)
        f = finance.compute(ctx.org_id, int(ctx.show_demo), db.today() - timedelta(days=days - 1), db.today(), "campaign")
        out["performance"] = {"rows": [{k: r[k] for k in ("id", "name", "spend_cents", "gross_revenue_cents", "net_profit_cents", "roas", "conversions")} for r in f["rows"]],
                              "totals": {k: f["totals"][k] for k in ("spend_cents", "gross_revenue_cents", "net_profit_cents", "roas")}, "has_data": f["has_data"], "period": f["period"]}
    elif p["intent"] == "creatives":
        ads = trends.query_ads(int(ctx.show_demo), p["filters"])
        out["creatives"] = creatives.patterns(ads)
    return out


# ---------------- Criativos ----------------

@api("/api/creatives")
def creatives_list(ctx: Ctx):
    f = _filters(ctx.query)
    ads = trends.query_ads(int(ctx.show_demo), f)
    page, size = int(ctx.query.get("page", 1)), min(int(ctx.query.get("size", 30)), 100)
    fmt = ctx.query.get("format")
    if fmt:
        ads = [a for a in ads if (a.get("media_type") or "") == fmt]
    sl = ads[(page - 1) * size: page * size]
    return {"total": len(ads), "page": page, "size": size, "is_demo": ctx.show_demo,
            "items": [{"id": a["id"], "source": a["source_code"], "advertiser": a["advertiser_name"], "body_text": a["body_text"], "title": a["title"],
                       "description": a["description"], "cta": a["cta"], "format": a["media_type"], "landing_domain": a["landing_domain"], "start_date": a["start_date"],
                       "end_date": a["end_date"], "is_active": bool(a["is_active"]), "countries": db.jload(a["countries"], []), "cluster_id": a["cluster_id"],
                       "first_seen_at": a["first_seen_at"], "last_seen_at": a["last_seen_at"], "link": trends.ad_library_link(a), "analysis": creatives.analyze(a)} for a in sl]}


@api("/api/creatives/patterns")
def creatives_patterns(ctx: Ctx):
    ads = trends.query_ads(int(ctx.show_demo), _filters(ctx.query))
    groups = creatives.cluster(ads)[:30]
    by_id = {a["id"]: a for a in ads}
    for g in groups:
        g["examples"] = [{"id": i, "advertiser": by_id[i]["advertiser_name"], "text": (by_id[i]["body_text"] or "")[:200], "link": trends.ad_library_link(by_id[i])} for i in g["ad_ids"][:3]]
    return {"patterns": creatives.patterns(ads), "clusters": groups,
            "visual_analysis": "Agrupamento visual indisponível: a API oficial não fornece os arquivos de mídia. Os anúncios podem ser abertos pelo link original."}


# ---------------- Oportunidades ----------------

def _opp(kind, title, ref, justification, evidence, score=None, confidence=None):
    return {"kind": kind, "title": title, "ref_id": ref, "justification": justification, "evidence": evidence, "trend_score": score, "confidence": confidence}


@api("/api/opportunities")
def opportunities(ctx: Ctx):
    demo = int(ctx.show_demo)
    out = []
    off = trends.radar(demo, {"period_days": 14}, "offer", limit=80)
    for r in off["results"]:
        t, c = r["trend"], r["confidence"]
        if t["insufficient"]:
            continue
        top = sorted(t["components"], key=lambda x: -x["score"] * x["weight"])[:3]
        just = [f"{x['label']}: {x['observed']}" for x in top]
        ev = {"evidence": r["evidence"], "sources": r["sources"], "period": t["counts"], "components": t["components"]}
        if t["score"] >= 60 and c["score"] >= 45:
            out.append(_opp("growing_offer", f"Oferta em crescimento: {r['label']}", f"offer:{r['key']}", just, ev, t["score"], c["score"]))
        elif t["score"] >= 60:
            out.append(_opp("investigate", f"Investigar: {r['label']} (sinal forte, dados limitados)", f"offer:{r['key']}",
                            just + [f"Confiança dos dados {c['level']} ({c['score']})."], ev, t["score"], c["score"]))
        if (datetime.now(timezone.utc) - db.parse_dt(r["first_seen"])).days <= 14 and r["ads_observed"] >= 3 and r["advertisers"] >= 2:
            out.append(_opp("emerging", f"Oferta emergente: {r['label']}", f"emerging:{r['key']}",
                            [f"Primeira observação em {r['first_seen'][:10]}", f"{r['ads_observed']} anúncios de {r['advertisers']} anunciantes"], ev, t["score"], c["score"]))
    for group, kind, label in (("niche", "niche_activity", "Nicho com aumento de atividade"), ("advertiser", "advertiser_expansion", "Anunciante em expansão")):
        res = trends.radar(demo, {"period_days": 14}, group, limit=40)
        for r in res["results"]:
            t = r["trend"]
            if t["insufficient"]:
                continue
            cur, prev = r["ads_current_window"], r["ads_previous_window"]
            if cur >= 5 and cur >= prev * 1.3:
                out.append(_opp(kind, f"{label}: {r['label']}", f"{group}:{r['key']}",
                                [f"Anúncios observados: {prev} → {cur} (14 dias vs. 14 anteriores)", f"{r['advertisers']} anunciantes · países {', '.join(r['countries'][:6])}"],
                                {"evidence": r["evidence"], "sources": r["sources"], "period": t["counts"]}, t["score"], r["confidence"]["score"]))
    ads = trends.query_ads(demo, {"period_days": 14})
    for g in creatives.cluster(ads)[:10]:
        if g["size"] >= 3 and g["advertisers"] >= 2:
            out.append(_opp("creative_pattern", f"Padrão criativo recorrente: {g['label'][:60]}", f"cluster:{g['label'][:80]}",
                            [f"{g['size']} anúncios semelhantes de {g['advertisers']} anunciantes", g["method"], "Frequência não indica desempenho."],
                            {"ad_ids": g["ad_ids"][:10]}))
    f = finance.compute(ctx.org_id, demo, db.today() - timedelta(days=29), db.today(), "campaign")
    for r in f["rows"]:
        ps = intelligence.performance_score(r)
        if r["net_profit_cents"] > 0 and not ps["insufficient"] and ps["score"] >= 55:
            out.append(_opp("own_positive", f"Campanha com resultado positivo: {r['name']}", f"campaign:{r['id']}",
                            [f"Lucro líquido {r['net_profit_cents'] / 100:.2f} em 30 dias", f"ROAS {r['roas']}", f"Performance Score {ps['score']}"], {"performance": ps}))
        elif r["spend_cents"] > 0 and (r["net_profit_cents"] < 0 or (r["roas"] is not None and r["roas"] < 1)):
            out.append(_opp("own_attention", f"Campanha precisa de atenção: {r['name']}", f"campaign:{r['id']}",
                            [f"Lucro líquido {r['net_profit_cents'] / 100:.2f} em 30 dias", f"ROAS {r['roas'] if r['roas'] is not None else 'sem vendas'}",
                             ps.get("message") or f"Performance Score {ps['score']}"], {"performance": ps}))
    saved = {s["ref_id"]: s for s in db.rows("SELECT * FROM saved_opportunities WHERE org_id = ?", (ctx.org_id,))}
    for o in out:
        s = saved.get(o["ref_id"])
        o["saved"] = bool(s)
        o["note"] = s["note"] if s else None
    return {"items": out, "is_demo": ctx.show_demo, "generated_at": db.now_iso(),
            "note": "Oportunidades são sugestões de investigação baseadas em sinais observados. Não são promessa de lucro."}


class SaveOppIn(BaseModel):
    kind: str = Field(max_length=40)
    ref_id: str = Field(max_length=200)
    title: str = Field(max_length=300)
    evidence: dict | list = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=4000)


@api("/api/opportunities/saved")
def saved_list(ctx: Ctx):
    return {"items": [{**s, "evidence": db.jload(s["evidence_json"], {})} for s in db.rows("SELECT * FROM saved_opportunities WHERE org_id = ? ORDER BY updated_at DESC", (ctx.org_id,))]}


@api("/api/opportunities/saved", ["POST"], body=SaveOppIn)
def save_opp(ctx: Ctx):
    b: SaveOppIn = ctx.body
    ex = db.one("SELECT id FROM saved_opportunities WHERE org_id = ? AND kind = ? AND ref_id = ?", (ctx.org_id, b.kind, b.ref_id))
    if ex:
        db.update("saved_opportunities", {"id": ex["id"]}, {"note": b.note, "title": b.title, "updated_at": db.now_iso()})
    else:
        db.insert("saved_opportunities", {"id": db.new_id("opp_"), "org_id": ctx.org_id, "user_id": ctx.user["id"], "kind": b.kind, "ref_id": b.ref_id, "title": b.title,
                                          "evidence_json": json.dumps(b.evidence, ensure_ascii=False)[:200000], "note": b.note, "created_at": db.now_iso(), "updated_at": db.now_iso()})
    return saved_list(ctx)


@api("/api/opportunities/saved/{id}", ["DELETE"])
def delete_opp(ctx: Ctx):
    db.execute("DELETE FROM saved_opportunities WHERE id = ? AND org_id = ?", (ctx.path["id"], ctx.org_id))
    return saved_list(ctx)


# ---------------- Monitores e fontes ----------------

class MonitorIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    terms: list[str] = Field(default_factory=list, max_length=20)
    countries: list[str] = Field(default_factory=lambda: ["BR"], max_length=30)
    niches: list[str] = Field(default_factory=list, max_length=20)
    advertisers: list[str] = Field(default_factory=list, max_length=20)
    sources: list[str] = Field(default_factory=lambda: ["meta_ad_library"])
    frequency_hours: int = Field(default=24, ge=1, le=168)
    active: bool = True


@api("/api/monitors")
def monitors(ctx: Ctx):
    return {"monitors": [{**m, **{k: db.jload(m[k], []) for k in ("terms", "countries", "niches", "advertisers", "sources")}}
                         for m in db.rows("SELECT * FROM monitors WHERE org_id = ? ORDER BY created_at DESC", (ctx.org_id,))],
            "runs": db.rows("""SELECT r.* FROM collection_runs r JOIN monitors m ON m.id = r.monitor_id WHERE m.org_id = ? ORDER BY r.started_at DESC LIMIT 50""", (ctx.org_id,))}


@api("/api/monitors", ["POST"], body=MonitorIn)
def create_monitor(ctx: Ctx):
    from .admin import limit
    b: MonitorIn = ctx.body
    if not (b.terms or b.advertisers):
        raise ApiError(422, "terms_required", "Informe ao menos um termo ou anunciante para monitorar.")
    if db.scalar("SELECT COUNT(*) FROM monitors WHERE org_id = ?", (ctx.org_id,)) >= limit("max_monitors_per_org"):
        raise ApiError(409, "limit_reached", "Limite de monitores do plano atingido.", "Exclua um monitor antes de criar outro.")
    if b.frequency_hours < limit("min_collection_interval_hours"):
        raise ApiError(422, "frequency_too_high", f"A frequência mínima é a cada {limit('min_collection_interval_hours')} horas.",
                       "A fonte não oferece atualização em tempo real; coletas muito frequentes não trazem dados novos.")
    known = {r["code"] for r in db.rows("SELECT code FROM data_sources WHERE kind = 'market'")}
    if any(s not in known for s in b.sources):
        raise ApiError(422, "unknown_source", "Fonte de mercado desconhecida.")
    from ..services.trends import expand_countries
    m = {"id": db.new_id("mon_"), "org_id": ctx.org_id, "name": b.name, "terms": b.terms, "countries": expand_countries(b.countries), "niches": b.niches,
         "advertisers": b.advertisers, "sources": b.sources, "frequency_hours": b.frequency_hours, "active": int(b.active), "next_run_at": db.now_iso(), "created_at": db.now_iso()}
    db.insert("monitors", m)
    audit(ctx, "monitor.create", m["id"])
    from ..integrations.meta_ad_library import coverage_note
    return {"monitor": m, "coverage_note": coverage_note(m["countries"])}


@api("/api/monitors/{id}", ["DELETE"])
def delete_monitor(ctx: Ctx):
    db.execute("DELETE FROM monitors WHERE id = ? AND org_id = ?", (ctx.path["id"], ctx.org_id))
    return monitors(ctx)


@api("/api/monitors/{id}/run", ["POST"])
def run_monitor(ctx: Ctx):
    m = db.one("SELECT * FROM monitors WHERE id = ? AND org_id = ?", (ctx.path["id"], ctx.org_id))
    if not m:
        raise ApiError(404, "not_found", "Monitor não encontrado.")
    return monitoring.run_monitor(m)


@api("/api/sources")
def sources(ctx: Ctx):
    return {"sources": monitoring.source_health()}


# ---------------- Alertas ----------------

@api("/api/alerts")
def alerts_list(ctx: Ctx):
    alerts.ensure_default_rules(ctx.org_id)
    items = db.rows("SELECT * FROM alerts WHERE org_id = ? AND is_demo = ? ORDER BY created_at DESC LIMIT 200", (ctx.org_id, int(ctx.show_demo)))
    return {"items": [{**a, "evidence": db.jload(a["evidence_json"], {})} for a in items],
            "rules": [{**r, "params": db.jload(r["params_json"], {}), "label": alerts.KINDS.get(r["kind"], ("", r["kind"]))[1], "scope": alerts.KINDS.get(r["kind"], ("",))[0]}
                      for r in db.rows("SELECT * FROM alert_rules WHERE org_id = ? ORDER BY kind", (ctx.org_id,))]}


@api("/api/alerts/evaluate", ["POST"])
def alerts_eval(ctx: Ctx):
    return {"created": alerts.evaluate(ctx.org_id, int(ctx.show_demo))}


@api("/api/alerts/{id}/read", ["POST"])
def alert_read(ctx: Ctx):
    db.execute("UPDATE alerts SET read_at = ? WHERE id = ? AND org_id = ?", (db.now_iso(), ctx.path["id"], ctx.org_id))
    return {"ok": True}


class RuleIn(BaseModel):
    active: bool
    params: dict[str, float]


@api("/api/alerts/rules/{id}", ["PUT"], body=RuleIn)
def rule_update(ctx: Ctx):
    r = db.one("SELECT * FROM alert_rules WHERE id = ? AND org_id = ?", (ctx.path["id"], ctx.org_id))
    if not r:
        raise ApiError(404, "not_found", "Regra não encontrada.")
    allowed = set(alerts.KINDS[r["kind"]][2].keys())
    bad = set(ctx.body.params) - allowed
    if bad:
        raise ApiError(422, "invalid_params", f"Parâmetros inválidos: {', '.join(bad)}")
    params = {**db.jload(r["params_json"], {}), **ctx.body.params}
    db.update("alert_rules", {"id": r["id"]}, {"active": int(ctx.body.active), "params_json": json.dumps(params)})
    return alerts_list(ctx)

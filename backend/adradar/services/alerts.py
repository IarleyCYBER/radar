"""Alertas configuráveis. Cada alerta registra a razão e os dados que o originaram (evidence_json)."""
from __future__ import annotations

import json
from datetime import date, timedelta

from .. import db
from .reports import brl


def _x(v: float) -> str:
    return f"{v:.2f}x".replace(".", ",")

KINDS = {
    "product_growth": ("market", "Crescimento de oferta/produto", {"min_growth_pct": 50, "min_ads": 5}),
    "new_offer": ("market", "Novas ofertas", {"min_ads": 3}),
    "niche_activity": ("market", "Aumento de atividade em nicho", {"min_growth_pct": 30, "min_ads": 10}),
    "advertiser_expansion": ("market", "Expansão de anunciante", {"min_growth_pct": 50, "min_ads": 5}),
    "creative_pattern": ("market", "Novo padrão criativo recorrente", {"min_cluster_size": 4}),
    "monitored_ad_change": ("market", "Alteração em anúncio monitorado", {}),
    "performance_drop": ("own", "Queda de desempenho (lucro)", {"min_drop_pct": 30}),
    "cpa_increase": ("own", "Aumento de CPA", {"min_increase_pct": 25, "min_conversions": 5}),
    "roas_drop": ("own", "Redução de ROAS", {"min_drop_pct": 20, "min_spend_cents": 10000}),
    "margin_drop": ("own", "Queda de margem", {"min_drop_pp": 10}),
    "tracking_issue": ("own", "Problema de rastreamento", {"max_unattributed_pct": 40, "min_orders": 5}),
}


def ensure_default_rules(org_id: str) -> None:
    if db.scalar("SELECT COUNT(*) FROM alert_rules WHERE org_id = ?", (org_id,)):
        return
    for k, (_, _, params) in KINDS.items():
        db.insert("alert_rules", {"id": db.new_id("rul_"), "org_id": org_id, "kind": k, "params_json": json.dumps(params), "active": 1, "created_at": db.now_iso()})


def _emit(org_id: str, rule: dict, kind: str, severity: str, title: str, reason: str, evidence: dict, key: str, is_demo: int) -> bool:
    return db.insert_ignore("alerts", {"id": db.new_id("alr_"), "org_id": org_id, "rule_id": rule["id"], "kind": kind, "severity": severity, "title": title,
                                       "reason": reason, "evidence_json": json.dumps(evidence, ensure_ascii=False, default=str), "dedupe_key": key, "is_demo": is_demo,
                                       "created_at": db.now_iso()})


def _pct(cur, prev):
    return ((cur - prev) / prev * 100) if prev else None


def evaluate(org_id: str, is_demo: int = 0, today: date | None = None, scope: str = "all") -> int:
    from . import finance, trends
    ensure_default_rules(org_id)
    today = today or db.today()
    week_key = f"{today.isocalendar()[0]}W{today.isocalendar()[1]}"
    rules = {r["kind"]: {**r, "params": json.loads(r["params_json"])} for r in db.rows("SELECT * FROM alert_rules WHERE org_id = ? AND active = 1", (org_id,))}
    n = 0
    # -------- Mercado
    if scope == "own":
        rules = {k: v for k, v in rules.items() if KINDS.get(k, ("",))[0] == "own"}
    elif scope == "market":
        rules = {k: v for k, v in rules.items() if KINDS.get(k, ("",))[0] == "market"}
    group_for = {"product_growth": "offer", "niche_activity": "niche", "advertiser_expansion": "advertiser"}
    for kind, group in group_for.items():
        if kind not in rules:
            continue
        p = rules[kind]["params"]
        res = trends.radar(is_demo, {"period_days": 7}, group, limit=100)
        for r in res["results"]:
            cur, prev = r["ads_current_window"], r["ads_previous_window"]
            g = _pct(cur, prev)
            if cur >= p["min_ads"] and g is not None and g >= p["min_growth_pct"]:
                ev = {"current_window": r["trend"]["counts"]["current_window"], "previous_window": r["trend"]["counts"]["previous_window"],
                      "ads_current": cur, "ads_previous": prev, "advertisers": r["advertisers"], "sources": r["sources"],
                      "trend_score": r["trend"]["score"], "confidence": r["confidence"]["score"], "sample": r["evidence"][:3]}
                n += _emit(org_id, rules[kind], kind, "info", f"{KINDS[kind][1]}: {r['label']}",
                           f"Anúncios observados passaram de {prev} para {cur} (+{g:.0f}%) em 7 dias.", ev, f"{kind}:{r['key']}:{week_key}", is_demo)
    if "new_offer" in rules:
        p = rules["new_offer"]["params"]
        since = str(today - timedelta(days=6))
        for o in db.rows("""SELECT o.id, o.landing_domain, o.first_seen_at, COUNT(a.id) n, COUNT(DISTINCT a.advertiser_id) advs FROM offers o JOIN ads a ON a.offer_id = o.id
                            WHERE o.is_demo = ? AND o.first_seen_at >= ? GROUP BY o.id, o.landing_domain, o.first_seen_at HAVING COUNT(a.id) >= ?""", (is_demo, since, p["min_ads"])):
            n += _emit(org_id, rules["new_offer"], "new_offer", "info", f"Nova oferta observada: {o['landing_domain']}",
                       f"Primeira observação em {o['first_seen_at'][:10]}, com {o['n']} anúncios de {o['advs']} anunciante(s).", o, f"new_offer:{o['id']}", is_demo)
    if "creative_pattern" in rules:
        p = rules["creative_pattern"]["params"]
        for c in db.rows("""SELECT c.id, c.label, c.size, c.method FROM creative_clusters c WHERE c.size >= ? AND c.created_at >= ?
                            AND EXISTS (SELECT 1 FROM ads a WHERE a.cluster_id = c.id AND a.is_demo = ?)""", (p["min_cluster_size"], str(today - timedelta(days=7)), is_demo)):
            n += _emit(org_id, rules["creative_pattern"], "creative_pattern", "info", f"Padrão criativo recorrente: {c['label'][:60]}",
                       f"{c['size']} anúncios com texto semelhante ({c['method']}).", c, f"creative_pattern:{c['label'][:80]}:{week_key}", is_demo)
    if "monitored_ad_change" in rules:
        terms = [t for m in db.rows("SELECT advertisers FROM monitors WHERE org_id = ? AND active = 1", (org_id,)) for t in db.jload(m["advertisers"], [])]
        if terms:
            q = " OR ".join("lower(adv.name) LIKE ?" for _ in terms)
            for s in db.rows(f"""SELECT s.id, s.change_kind, s.collected_at, a.external_id, adv.name FROM ad_snapshots s JOIN ads a ON a.id = s.ad_id
                                 JOIN advertisers adv ON adv.id = a.advertiser_id WHERE s.is_demo = ? AND s.change_kind IN ('changed','stopped','reactivated')
                                 AND s.collected_at >= ? AND ({q})""", [is_demo, str(today - timedelta(days=2))] + [f"%{t.lower()}%" for t in terms]):
                n += _emit(org_id, rules["monitored_ad_change"], "monitored_ad_change", "info", f"Anúncio monitorado alterado ({s['name']})",
                           f"Mudança '{s['change_kind']}' detectada na coleta de {s['collected_at'][:16]}.", s, f"mac:{s['id']}", is_demo)
    # -------- Operação própria
    cur = finance.compute(org_id, is_demo, today - timedelta(days=6), today, "campaign")
    prev = finance.compute(org_id, is_demo, today - timedelta(days=13), today - timedelta(days=7), "campaign")
    prev_by = {r["id"]: r for r in prev["rows"]}
    for r in cur["rows"]:
        pr = prev_by.get(r["id"])
        if not pr:
            continue
        ev = {"campaign": r.get("name"), "current_period": cur["period"], "previous_period": prev["period"],
              "current": {k: r[k] for k in ("spend_cents", "conversions", "cpa_cents", "roas", "net_profit_cents", "net_margin")},
              "previous": {k: pr[k] for k in ("spend_cents", "conversions", "cpa_cents", "roas", "net_profit_cents", "net_margin")}}
        if "cpa_increase" in rules and r["cpa_cents"] and pr["cpa_cents"] and r["conversions"] >= rules["cpa_increase"]["params"]["min_conversions"]:
            g = _pct(r["cpa_cents"], pr["cpa_cents"])
            if g >= rules["cpa_increase"]["params"]["min_increase_pct"]:
                n += _emit(org_id, rules["cpa_increase"], "cpa_increase", "warning", f"CPA subiu em {r.get('name')}",
                           f"CPA foi de {brl(pr['cpa_cents'])} para {brl(r['cpa_cents'])} (+{g:.0f}%) na comparação semanal.", ev, f"cpa:{r['id']}:{week_key}", is_demo)
        if "roas_drop" in rules and r["roas"] is not None and pr["roas"] and r["spend_cents"] >= rules["roas_drop"]["params"]["min_spend_cents"]:
            g = _pct(r["roas"], pr["roas"])
            if g <= -rules["roas_drop"]["params"]["min_drop_pct"]:
                n += _emit(org_id, rules["roas_drop"], "roas_drop", "warning", f"ROAS caiu em {r.get('name')}",
                           f"ROAS foi de {_x(pr['roas'])} para {_x(r['roas'])} ({g:.0f}%).", ev, f"roas:{r['id']}:{week_key}", is_demo)
        if "margin_drop" in rules and r["net_margin"] is not None and pr["net_margin"] is not None:
            dpp = (pr["net_margin"] - r["net_margin"]) * 100
            if dpp >= rules["margin_drop"]["params"]["min_drop_pp"]:
                n += _emit(org_id, rules["margin_drop"], "margin_drop", "warning", f"Margem caiu em {r.get('name')}",
                           f"Margem líquida caiu {dpp:.1f} pontos percentuais.".replace(".", ",", 1), ev, f"margin:{r['id']}:{week_key}", is_demo)
        if "performance_drop" in rules and pr["net_profit_cents"] > 0:
            g = _pct(r["net_profit_cents"], pr["net_profit_cents"])
            if g is not None and g <= -rules["performance_drop"]["params"]["min_drop_pct"]:
                n += _emit(org_id, rules["performance_drop"], "performance_drop", "warning", f"Lucro caiu em {r.get('name')}",
                           f"Lucro líquido foi de {brl(pr['net_profit_cents'])} para {brl(r['net_profit_cents'])}.", ev, f"perf:{r['id']}:{week_key}", is_demo)
    if "tracking_issue" in rules:
        from .attribution import reconciliation
        rec = reconciliation(org_id, is_demo, str(today - timedelta(days=6)), str(today))
        p = rules["tracking_issue"]["params"]
        tot = rec["checkout_orders_total"]
        if tot >= p["min_orders"]:
            pct = rec["unattributed_orders"] / tot * 100
            if pct >= p["max_unattributed_pct"] or rec["orders_with_unknown_click"]:
                n += _emit(org_id, rules["tracking_issue"], "tracking_issue", "critical", "Possível problema de rastreamento",
                           f"{rec['unattributed_orders']} de {tot} vendas ({pct:.0f}%) sem campanha identificada; {rec['orders_with_unknown_click']} com clique desconhecido.",
                           rec, f"tracking:{week_key}", is_demo)
    return n

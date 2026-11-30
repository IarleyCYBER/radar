"""Métricas de performance e resultado financeiro das operações próprias.

Fórmulas (exibidas na interface):
  CPA = investimento em mídia / conversões
  ROAS = receita atribuída / investimento em mídia
  ROI = lucro líquido / investimento total
  Ticket médio = receita bruta / pedidos
  Margem líquida = lucro líquido / receita líquida
  Receita líquida = receita bruta − reembolsos − chargebacks − taxas do checkout − impostos
  Lucro líquido = receita líquida − mídia − comissões − custos cadastrados (produto, operacionais, outros)
  Investimento total = mídia + comissões + custos cadastrados
Conversões = pedidos conciliados do checkout atribuídos (não as conversões informadas pela plataforma).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .. import db
from . import attribution

LEVELS = ("account", "campaign", "adset", "ad")


def _div(a, b):
    return (a / b) if b else None


def _days(since: date, until: date) -> list[str]:
    return [str(since + timedelta(days=i)) for i in range((until - since).days + 1)]


def _empty() -> dict:
    return defaultdict(int)


def finalize(m: dict) -> dict:
    spend = m["spend_cents"]
    total_inv = spend + m["commission_cents"] + m["costs_cents"]
    net_rev = m["gross_revenue_cents"] - m["refunds_cents"] - m["fees_cents"] - m["tax_cents"]
    profit = net_rev - spend - m["commission_cents"] - m["costs_cents"]
    out = dict(m)
    out.update(
        net_revenue_cents=net_rev, net_profit_cents=profit, total_investment_cents=total_inv,
        cpc_cents=_div(spend, m["clicks"]), cpm_cents=_div(spend * 1000, m["impressions"]), ctr=_div(m["clicks"], m["impressions"]),
        frequency=_div(m["impressions"], m["reach"]), cpa_cents=_div(spend, m["conversions"]), roas=_div(m["gross_revenue_cents"], spend),
        roi=_div(profit, total_inv), avg_ticket_cents=_div(m["gross_revenue_cents"], m["orders"]), net_margin=_div(profit, net_rev) if net_rev > 0 else None,
        refund_rate=_div(m["refunded_orders"], m["orders"]),
    )
    for k in ("cpc_cents", "cpm_cents", "cpa_cents", "avg_ticket_cents"):
        if out[k] is not None:
            out[k] = round(out[k])
    for k in ("ctr", "frequency", "roas", "roi", "net_margin", "refund_rate"):
        if out[k] is not None:
            out[k] = round(out[k], 4)
    return out


def compute(org_id: str, is_demo: int, since: date, until: date, level: str = "campaign", account_id: str | None = None,
            campaign_id: str | None = None, adset_id: str | None = None, model: str | None = None) -> dict:
    org = db.one("SELECT attribution_model, attribution_window_days FROM organizations WHERE id = ?", (org_id,)) or {}
    model = model or org.get("attribution_model") or "last_click"
    window = org.get("attribution_window_days") or 7
    s, u = str(since), str(until)
    # Entidades
    ents = db.rows("""SELECT oa.id ad_id, oa.name ad_name, s.id adset_id, s.name adset_name, c.id campaign_id, c.name campaign_name, c.status campaign_status,
                      acc.id account_id, acc.name account_name, acc.source_code
                      FROM campaigns c JOIN ad_accounts acc ON acc.id = c.ad_account_id
                      LEFT JOIN adsets s ON s.campaign_id = c.id LEFT JOIN own_ads oa ON oa.adset_id = s.id
                      WHERE c.org_id = ? AND c.is_demo = ?""", (org_id, is_demo))
    if account_id:
        ents = [e for e in ents if e["account_id"] == account_id]
    if campaign_id:
        ents = [e for e in ents if e["campaign_id"] == campaign_id]
    if adset_id:
        ents = [e for e in ents if e["adset_id"] == adset_id]
    camp_ids = {e["campaign_id"] for e in ents}
    ad_map = {e["ad_id"]: e for e in ents if e["ad_id"]}
    camp_map = {e["campaign_id"]: e for e in ents}

    def key_of(campaign: str | None, adset: str | None, ad: str | None) -> str | None:
        if level == "account":
            return camp_map[campaign]["account_id"] if campaign in camp_map else None
        if level == "campaign":
            return campaign
        if level == "adset":
            return adset
        return ad

    agg: dict[str, dict] = defaultdict(_empty)
    daily: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(_empty))
    # Insights: usa nível 'ad' quando existir para a campanha/dia; caso contrário, nível 'campaign' (evita dupla contagem)
    ins = db.rows("SELECT * FROM daily_insights WHERE org_id = ? AND is_demo = ? AND day >= ? AND day <= ?", (org_id, is_demo, s, u))
    has_ad_level = {(r["campaign_id"], r["day"], r["source_code"]) for r in ins if r["level"] == "ad"}
    for r in ins:
        if r["campaign_id"] not in camp_ids:
            continue
        if r["level"] == "campaign" and (r["campaign_id"], r["day"], r["source_code"]) in has_ad_level:
            continue
        if r["level"] == "ad":
            e = ad_map.get(r["entity_id"])
            if not e:
                continue
            k = key_of(e["campaign_id"], e["adset_id"], e["ad_id"])
        else:
            if level in ("adset", "ad"):
                k = f"sem-detalhe:{r['campaign_id']}"
            else:
                k = key_of(r["campaign_id"], None, None)
        if not k:
            continue
        for f in ("spend_cents", "impressions", "reach", "clicks", "platform_conversions", "platform_revenue_cents"):
            agg[k][f] += r[f]
            daily[k][r["day"]][f] += r[f]
    # Pedidos conciliados
    orders = db.rows("""SELECT * FROM orders WHERE org_id = ? AND is_demo = ? AND ordered_at >= ? AND ordered_at <= ? AND status IN ('paid','refunded','chargeback')""",
                     (org_id, is_demo, s, u + "T23:59:59Z"))
    refunds = {r["order_id"]: r["amt"] for r in db.rows("""SELECT r.order_id, SUM(r.amount_cents) amt FROM refunds r JOIN orders o ON o.id = r.order_id
                                                         WHERE o.org_id = ? AND o.is_demo = ? GROUP BY r.order_id""", (org_id, is_demo))}
    cr = attribution.credits(org_id, orders, model, window)
    totals_all = _empty()
    for o in orders:
        ref = min(refunds.get(o["id"], 0), o["gross_cents"])
        vals = {"orders": 1, "conversions": 1, "gross_revenue_cents": o["gross_cents"], "refunds_cents": ref, "fees_cents": o["fees_cents"],
                "commission_cents": o["commission_cents"], "tax_cents": o["tax_cents"], "refunded_orders": 1 if o["status"] in ("refunded", "chargeback") else 0}
        for f, v in vals.items():
            totals_all[f] += v
        for touch, w in cr.get(o["id"], []):
            if touch["campaign_id"] not in camp_ids:
                continue
            k = key_of(touch["campaign_id"], touch["adset_id"], touch["ad_id"]) or (f"sem-detalhe:{touch['campaign_id']}" if level in ("adset", "ad") else None)
            if not k:
                continue
            for f, v in vals.items():
                agg[k][f] += v * w
            d = o["ordered_at"][:10]
            daily[k][d]["revenue_cents"] += o["gross_cents"] * w
            daily[k][d]["conversions"] += w
    # Custos cadastrados (rateio diário de recorrentes mensais)
    costs = db.rows("SELECT * FROM costs WHERE org_id = ? AND is_demo = ?", (org_id, is_demo))
    total_costs = 0.0
    for c in costs:
        if c["recurring"] == "monthly":
            start = date.fromisoformat(c["day"])
            days_in = sum(1 for d in _days(since, until) if date.fromisoformat(d) >= start)
            amount = c["amount_cents"] * days_in / 30
        else:
            amount = c["amount_cents"] if s <= c["day"] <= u else 0
        if not amount:
            continue
        total_costs += amount
        if c["campaign_id"] and c["campaign_id"] in camp_ids and level in ("campaign", "account"):
            k = key_of(c["campaign_id"], None, None)
            agg[k]["costs_cents"] += amount
    # Monta linhas
    names = {}
    for e in ents:
        names[e["account_id"]] = {"name": e["account_name"], "source": e["source_code"]}
        names[e["campaign_id"]] = {"name": e["campaign_name"], "status": e["campaign_status"], "account": e["account_name"]}
        if e["adset_id"]:
            names[e["adset_id"]] = {"name": e["adset_name"], "campaign": e["campaign_name"], "account": e["account_name"]}
        if e["ad_id"]:
            names[e["ad_id"]] = {"name": e["ad_name"], "adset": e["adset_name"], "campaign": e["campaign_name"], "account": e["account_name"]}
    fields = ("spend_cents", "impressions", "reach", "clicks", "platform_conversions", "platform_revenue_cents", "orders", "conversions",
              "gross_revenue_cents", "refunds_cents", "fees_cents", "commission_cents", "tax_cents", "refunded_orders", "costs_cents")
    rows = []
    for k, m in agg.items():
        base = {f: m.get(f, 0) for f in fields}
        for f in ("orders", "conversions", "gross_revenue_cents", "refunds_cents", "fees_cents", "commission_cents", "tax_cents", "refunded_orders", "costs_cents"):
            base[f] = round(base[f], 2) if f in ("orders", "conversions", "refunded_orders") else round(base[f])
        r = finalize(base)
        meta = names.get(k, {"name": "Sem detalhamento (dados no nível de campanha)" if str(k).startswith("sem-detalhe") else k})
        r.update(id=k, level=level, **meta)
        r["daily"] = [{"day": d, "spend_cents": daily[k][d].get("spend_cents", 0), "revenue_cents": round(daily[k][d].get("revenue_cents", 0)),
                       "conversions": round(daily[k][d].get("conversions", 0), 2), "clicks": daily[k][d].get("clicks", 0)} for d in _days(since, until)]
        rows.append(r)
    rows.sort(key=lambda r: r["spend_cents"], reverse=True)
    # Totais: mídia de todas as campanhas + TODOS os pedidos do checkout (atribuídos ou não) + todos os custos
    t = {f: 0 for f in fields}
    for r in rows:
        for f in ("spend_cents", "impressions", "reach", "clicks", "platform_conversions", "platform_revenue_cents"):
            t[f] += r[f]
    for f in ("orders", "conversions", "gross_revenue_cents", "refunds_cents", "fees_cents", "commission_cents", "tax_cents", "refunded_orders"):
        t[f] = totals_all.get(f, 0)
    t["costs_cents"] = round(total_costs)
    totals = finalize(t)
    totals["attributed_revenue_cents"] = round(sum(r["gross_revenue_cents"] for r in rows))
    totals["attributed_conversions"] = round(sum(r["conversions"] for r in rows), 2)
    totals["roas_attributed"] = round(totals["attributed_revenue_cents"] / totals["spend_cents"], 4) if totals["spend_cents"] else None
    tdaily = defaultdict(_empty)
    for r in rows:
        for d in r["daily"]:
            for f in ("spend_cents", "revenue_cents", "conversions", "clicks"):
                tdaily[d["day"]][f] += d[f]
    totals["daily"] = [{"day": d, **{f: round(tdaily[d].get(f, 0), 2) for f in ("spend_cents", "revenue_cents", "conversions", "clicks")}} for d in _days(since, until)]
    has_data = bool(ins or orders)
    return {"period": [s, u], "level": level, "model": model, "model_label": attribution.MODELS.get(model, model), "window_days": window,
            "rows": rows, "totals": totals, "has_data": has_data, "is_demo": bool(is_demo),
            "notes": ["Alcance é a soma dos valores diários informados pela plataforma (pode contar a mesma pessoa em dias diferentes).",
                      "Totais incluem todos os pedidos do checkout, inclusive os não atribuídos a campanhas; linhas mostram apenas receita atribuída.",
                      "Custos sem campanha vinculada entram apenas nos totais."]}

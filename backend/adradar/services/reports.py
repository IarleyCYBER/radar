"""Relatórios automáticos em CSV e PDF. Todo relatório informa fontes, período, data de geração e se usa dados fictícios."""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from .. import db

KINDS = {
    "market": "Relatório de mercado", "country": "Tendências por país", "niche": "Análise de nichos", "offers": "Análise de ofertas",
    "creatives": "Comparação de criativos", "campaigns": "Relatório de campanhas", "financial": "Relatório financeiro", "history": "Evolução histórica",
}


def brl(c) -> str:
    if c is None:
        return "—"
    s = f"{abs(c) / 100:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("-R$ " if c < 0 else "R$ ") + s


def pct(v) -> str:
    return "—" if v is None else f"{v * 100:.1f}%".replace(".", ",")


def build(kind: str, org_id: str, is_demo: int, params: dict) -> dict:
    from . import creatives, finance, trends
    days = int(params.get("period_days") or 30)
    until = db.today()
    since = until - timedelta(days=days - 1)
    title = KINDS[kind]
    header: list[str]
    rows: list[list]
    notes: list[str] = []
    if kind in ("market", "country", "niche", "offers"):
        group = {"market": "offer", "offers": "offer", "country": "country", "niche": "niche"}[kind]
        r = trends.radar(is_demo, {"period_days": min(days, 45), **{k: v for k, v in params.items() if k in ("countries", "niche", "q")}}, group, limit=100)
        header = ["Item", "Anúncios observados", "Janela atual", "Janela anterior", "Anunciantes", "Países", "Trend Score", "Confiança dos dados", "Fontes", "Primeira observação", "Última observação"]
        rows = [[x["label"], x["ads_observed"], x["ads_current_window"], x["ads_previous_window"], x["advertisers"], " ".join(x["countries"]),
                 "AMOSTRA INSUFICIENTE" if x["trend"]["insufficient"] else x["trend"]["score"], x["confidence"]["score"], ", ".join(x["sources"]),
                 x["first_seen"][:10], x["last_seen"][:10]] for x in r["results"]]
        notes += r["notes"] + ["Trend Score mede sinais observados de atividade; não representa lucro, vendas ou faturamento."]
    elif kind == "creatives":
        ads = trends.query_ads(is_demo, {"period_days": min(days, 45)})
        p = creatives.patterns(ads)
        header = ["Categoria", "Padrão", "Anúncios", "Participação"]
        rows = []
        for cat, key in (("Promessa", "promises"), ("Prova social", "social_proof"), ("CTA", "ctas"), ("Estrutura de copy", "structures")):
            rows += [[cat, x["label"], x["count"], pct(x["share"])] for x in p.get(key, [])]
        for g in creatives.cluster(ads)[:20]:
            rows.append(["Grupo de anúncios semelhantes", g["label"], g["size"], f"similaridade média {g['avg_similarity']}"])
        notes.append(p.get("disclaimer", ""))
        if p.get("note"):
            notes.append(p["note"])
    elif kind in ("campaigns", "financial"):
        f = finance.compute(org_id, is_demo, since, until, "campaign")
        if kind == "campaigns":
            header = ["Campanha", "Conta", "Investimento", "Impressões", "Cliques", "CTR", "CPC", "CPM", "Conversões", "CPA", "Receita atribuída", "ROAS", "Lucro líquido", "ROI", "Margem"]
            rows = [[r["name"], r.get("account", ""), brl(r["spend_cents"]), r["impressions"], r["clicks"], pct(r["ctr"]), brl(r["cpc_cents"]), brl(r["cpm_cents"]),
                     r["conversions"], brl(r["cpa_cents"]), brl(r["gross_revenue_cents"]), r["roas"] or "—", brl(r["net_profit_cents"]), pct(r["roi"]), pct(r["net_margin"])] for r in f["rows"]]
        else:
            t = f["totals"]
            header = ["Indicador", "Valor"]
            rows = [["Investimento em mídia", brl(t["spend_cents"])], ["Receita bruta (checkout)", brl(t["gross_revenue_cents"])],
                    ["Reembolsos e chargebacks", brl(t["refunds_cents"])], ["Taxas do checkout", brl(t["fees_cents"])], ["Impostos", brl(t["tax_cents"])],
                    ["Receita líquida", brl(t["net_revenue_cents"])], ["Comissões", brl(t["commission_cents"])], ["Custos cadastrados", brl(t["costs_cents"])],
                    ["Lucro líquido", brl(t["net_profit_cents"])], ["Pedidos", t["orders"]], ["Ticket médio", brl(t["avg_ticket_cents"])], ["ROAS (total)", t["roas"] or "—"],
                    ["ROI", pct(t["roi"])], ["Margem líquida", pct(t["net_margin"])], ["Receita atribuída a campanhas", brl(t["attributed_revenue_cents"])]]
            rows += [[f"Dia {d['day']}", f"mídia {brl(d['spend_cents'])} · receita atribuída {brl(d['revenue_cents'])}"] for d in t["daily"]]
        notes += f["notes"] + [f"Modelo de atribuição: {f['model_label']} (janela {f['window_days']} dias)."]
        if not f["has_data"]:
            notes.append("Nenhum dado de campanhas ou vendas no período. Conecte suas contas ou importe arquivos.")
    elif kind == "history":
        ads = trends.query_ads(is_demo, {"period_days": min(days, 45)})
        header = ["Dia", "Novos anúncios observados"]
        rows = [[x["day"], x["new_ads"]] for x in trends.timeseries(ads, min(days, 90))]
        runs = db.rows("SELECT source_code, status, items_found, items_new, started_at FROM collection_runs WHERE started_at >= ? ORDER BY started_at", (str(since),))
        rows += [[f"Coleta {r['started_at'][:16]}", f"{r['source_code']} · {r['status']} · {r['items_found']} encontrados · {r['items_new']} novos"] for r in runs[-60:]]
    else:
        raise ValueError(kind)
    return {"kind": kind, "title": title, "period": [str(since), str(until)], "generated_at": db.now_iso(), "is_demo": bool(is_demo),
            "header": header, "rows": rows, "notes": [n for n in notes if n]}


def to_csv(rep: dict) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([f"ZEUS RADAR INTELIGENTE — {rep['title']}"])
    w.writerow([f"Período: {rep['period'][0]} a {rep['period'][1]}", f"Gerado em: {rep['generated_at']}"])
    if rep["is_demo"]:
        w.writerow(["ATENÇÃO: DADOS FICTÍCIOS DE DEMONSTRAÇÃO — NÃO REPRESENTAM O MERCADO NEM RESULTADOS REAIS"])
    w.writerow([])
    w.writerow(rep["header"])
    for r in rep["rows"]:
        w.writerow(r)
    w.writerow([])
    for n in rep["notes"]:
        w.writerow([f"Nota: {n}"])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_pdf(rep: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    wide = len(rep["header"]) > 6
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4) if wide else A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"ZEUS RADAR — {rep['title']}", author="ZEUS RADAR INTELIGENTE")
    ss = getSampleStyleSheet()
    small = ParagraphStyle("small", parent=ss["BodyText"], fontSize=8, leading=10)
    cell = ParagraphStyle("cell", parent=ss["BodyText"], fontSize=7 if wide else 8, leading=9)
    story = [Paragraph(f"ZEUS RADAR INTELIGENTE — {rep['title']}", ss["Title"]),
             Paragraph(f"Período: {rep['period'][0]} a {rep['period'][1]} · Gerado em {rep['generated_at']}", small), Spacer(1, 4 * mm)]
    if rep["is_demo"]:
        story.append(Paragraph("<b>ATENÇÃO: DADOS FICTÍCIOS DE DEMONSTRAÇÃO</b> — não representam o mercado nem resultados reais.",
                               ParagraphStyle("warn", parent=small, textColor=colors.HexColor("#B45309"), fontSize=10)))
        story.append(Spacer(1, 3 * mm))
    if not rep["rows"]:
        story.append(Paragraph("Sem registros para o período e filtros escolhidos. Nenhum dado foi inventado.", ss["BodyText"]))
    else:
        data = [[Paragraph(f"<font color='white'><b>{escape(str(h))}</b></font>", cell) for h in rep["header"]]] + \
               [[Paragraph(escape(str(c)), cell) for c in r] for r in rep["rows"][:1500]]
        t = Table(data, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F1F5F9")])]))
        story.append(t)
    story.append(Spacer(1, 4 * mm))
    for n in rep["notes"]:
        story.append(Paragraph(f"• {escape(n)}", small))
    doc.build(story)
    return buf.getvalue()

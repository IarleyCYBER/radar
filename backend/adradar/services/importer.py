"""Importação de CSV com validação de colunas, formatos, datas e duplicidades. Toda importação registra a origem do arquivo."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import unicodedata
from datetime import datetime, timezone

from .. import db
from ..http import ApiError
from ..integrations.checkouts import NormalizedOrder, cents

SPECS = {
    "orders": {"required": ["external_id", "status", "gross", "ordered_at"],
               "optional": ["fees", "commission", "tax", "currency", "click_id", "utm_source", "utm_campaign", "utm_content", "product", "email", "paid_at", "refund_amount", "refunded_at", "platform"],
               "label": "Vendas/pedidos"},
    "costs": {"required": ["kind", "description", "amount", "day"], "optional": ["campaign", "recurring"], "label": "Custos"},
    "insights": {"required": ["day", "campaign", "spend"], "optional": ["account", "impressions", "clicks", "reach", "conversions", "revenue", "currency"], "label": "Métricas de campanhas"},
    "ads": {"required": ["external_id", "advertiser", "text", "start_date"], "optional": ["title", "description", "landing_url", "end_date", "countries", "languages", "cta", "format", "link"],
            "label": "Anúncios de mercado (exportação manual)"},
}
ALIASES = {
    "id": "external_id", "pedido": "external_id", "codigo": "external_id", "transacao": "external_id", "order_id": "external_id", "id_anuncio": "external_id",
    "situacao": "status", "valor": "gross", "valor_bruto": "gross", "total": "gross", "amount_gross": "gross", "data": "ordered_at", "data_pedido": "ordered_at",
    "date": "ordered_at", "taxa": "fees", "taxas": "fees", "comissao": "commission", "imposto": "tax", "impostos": "tax", "moeda": "currency", "produto": "product",
    "data_pagamento": "paid_at", "reembolso": "refund_amount", "tipo": "kind", "descricao": "description", "valor_custo": "amount", "dia": "day", "campanha": "campaign",
    "recorrencia": "recurring", "conta": "account", "investimento": "spend", "valor_gasto": "spend", "amount_spent": "spend", "impressoes": "impressions",
    "cliques": "clicks", "alcance": "reach", "conversoes": "conversions", "receita": "revenue", "anunciante": "advertiser", "texto": "text", "titulo": "title",
    "inicio": "start_date", "data_inicio": "start_date", "fim": "end_date", "paises": "countries", "idiomas": "languages", "url": "landing_url", "destino": "landing_url",
}
ORDER_STATUS = {"paid": "paid", "pago": "paid", "aprovado": "paid", "approved": "paid", "completo": "paid", "pendente": "pending", "pending": "pending",
                "reembolsado": "refunded", "refunded": "refunded", "chargeback": "chargeback", "cancelado": "canceled", "canceled": "canceled", "cancelled": "canceled"}
COST_KINDS = {"produto": "product", "product": "product", "taxa": "fee", "fee": "fee", "comissao": "commission", "commission": "commission", "imposto": "tax",
              "tax": "tax", "operacional": "operational", "operational": "operational", "outros": "other", "other": "other", "midia": "media_other"}


def _key(h: str) -> str:
    h = "".join(c for c in unicodedata.normalize("NFKD", h.strip().lower()) if not unicodedata.combining(c))
    h = re.sub(r"[^a-z0-9]+", "_", h).strip("_")
    return ALIASES.get(h, h)


def parse_date(v: str, with_time: bool = False) -> str:
    v = (v or "").strip()
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(v, fmt).replace(tzinfo=timezone.utc)
            return db.to_iso(dt) if with_time else dt.date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"data inválida '{v}' (use AAAA-MM-DD ou DD/MM/AAAA)")


def parse_int(v: str) -> int:
    v = (v or "0").strip().replace(".", "").replace(",", "")
    return int(v or 0)


def decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ApiError(400, "encoding", "Não foi possível ler o arquivo.", "Salve o CSV em UTF-8.")


def run(org_id: str, user_id: str, kind: str, filename: str, raw: bytes, max_rows: int = 50000) -> dict:
    if kind not in SPECS:
        raise ApiError(422, "unknown_kind", "Tipo de importação desconhecido.", f"Use um de: {', '.join(SPECS)}.")
    sha = hashlib.sha256(raw).hexdigest()
    prev = db.one("SELECT id, created_at FROM imports WHERE org_id = ? AND sha256 = ? AND kind = ?", (org_id, sha, kind))
    text = decode(raw)
    sample = text[:4096]
    delim = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    if not reader.fieldnames:
        raise ApiError(400, "empty_file", "O arquivo está vazio ou sem cabeçalho.", "A primeira linha deve conter os nomes das colunas.")
    kind_alias = {"costs": {"gross": "amount", "ordered_at": "day"}, "insights": {"ordered_at": "day", "gross": "spend"},
                  "ads": {"ordered_at": "start_date"}}.get(kind, {})
    header_map = {h: kind_alias.get(_key(h), _key(h)) for h in reader.fieldnames}
    cols = set(header_map.values())
    spec = SPECS[kind]
    missing = [c for c in spec["required"] if c not in cols]
    if missing:
        raise ApiError(422, "missing_columns", f"Colunas obrigatórias ausentes: {', '.join(missing)}.",
                       f"Colunas aceitas: {', '.join(spec['required'] + spec['optional'])}. Baixe o modelo em Relatórios › Importar.", {"columns_found": sorted(cols)})
    errors: list[dict] = []
    ok = dup = total = 0
    seen: set = set()
    with db.tx():
        acct_cache: dict = {}
        ads_batch = []
        for i, raw_row in enumerate(reader, start=2):
            total += 1
            if total > max_rows:
                errors.append({"line": i, "error": f"Limite de {max_rows} linhas por arquivo atingido; linhas seguintes ignoradas."})
                total -= 1
                break
            row = {header_map[k]: (v or "").strip() for k, v in raw_row.items() if k in header_map}
            try:
                if kind == "orders":
                    st = ORDER_STATUS.get(row["status"].lower())
                    if not st:
                        raise ValueError(f"status '{row['status']}' não reconhecido")
                    if row["external_id"] in seen:
                        dup += 1
                        continue
                    seen.add(row["external_id"])
                    o = NormalizedOrder(external_id=row["external_id"], status=st, gross_cents=cents(row["gross"]), currency=(row.get("currency") or "BRL").upper(),
                                        fees_cents=cents(row.get("fees")), commission_cents=cents(row.get("commission")), tax_cents=cents(row.get("tax")),
                                        product_ref=row.get("product"), customer_email=row.get("email") or None, click_id=row.get("click_id") or None,
                                        utm={k: row.get(k) or None for k in ("utm_source", "utm_campaign", "utm_content")},
                                        ordered_at=parse_date(row["ordered_at"], True), paid_at=parse_date(row["paid_at"], True) if row.get("paid_at") else (parse_date(row["ordered_at"], True) if st == "paid" else None),
                                        refund_cents=cents(row.get("refund_amount")) or (cents(row["gross"]) if st in ("refunded", "chargeback") else 0),
                                        refunded_at=parse_date(row["refunded_at"], True) if row.get("refunded_at") else None)
                    if o.gross_cents < 0:
                        raise ValueError("valor negativo")
                    from .attribution import upsert_order
                    src = "csv_import" if not row.get("platform") else f"csv:{row['platform'].lower()[:20]}"
                    res = upsert_order(org_id, src, o)
                    if res["result"] == "duplicate":
                        dup += 1
                    else:
                        ok += 1
                elif kind == "costs":
                    k = COST_KINDS.get(_key(row["kind"]))
                    if not k:
                        raise ValueError(f"tipo de custo '{row['kind']}' inválido (produto, taxa, comissao, imposto, operacional, outros)")
                    camp = None
                    if row.get("campaign"):
                        c = db.one("SELECT id FROM campaigns WHERE org_id = ? AND (name = ? OR external_id = ?)", (org_id, row["campaign"], row["campaign"]))
                        if not c:
                            raise ValueError(f"campanha '{row['campaign']}' não encontrada")
                        camp = c["id"]
                    rec = (row.get("recurring") or "none").lower()
                    rec = "monthly" if rec in ("mensal", "monthly") else "none"
                    sig = (k, row["description"], cents(row["amount"]), parse_date(row["day"]), camp, rec)
                    if sig in seen or db.one("SELECT id FROM costs WHERE org_id = ? AND kind = ? AND description = ? AND amount_cents = ? AND day = ? AND COALESCE(campaign_id,'') = ?",
                                             (org_id, k, sig[1], sig[2], sig[3], camp or "")):
                        dup += 1
                        continue
                    seen.add(sig)
                    db.insert("costs", {"id": db.new_id("cst_"), "org_id": org_id, "kind": k, "description": row["description"][:200], "amount_cents": sig[2],
                                        "day": sig[3], "campaign_id": camp, "recurring": rec, "created_at": db.now_iso()})
                    ok += 1
                elif kind == "insights":
                    day = parse_date(row["day"])
                    acct_name = row.get("account") or "Importação CSV"
                    if acct_name not in acct_cache:
                        a = db.one("SELECT id FROM ad_accounts WHERE org_id = ? AND source_code = 'csv_import' AND external_id = ?", (org_id, acct_name))
                        if not a:
                            a = {"id": db.new_id("acc_")}
                            db.insert("ad_accounts", {"id": a["id"], "org_id": org_id, "source_code": "csv_import", "external_id": acct_name, "name": acct_name,
                                                      "currency": (row.get("currency") or "BRL").upper(), "status": "imported", "connected_at": db.now_iso()})
                        acct_cache[acct_name] = a["id"]
                    acc = acct_cache[acct_name]
                    c = db.one("SELECT id FROM campaigns WHERE ad_account_id = ? AND external_id = ?", (acc, row["campaign"]))
                    if not c:
                        c = {"id": db.new_id("cmp_")}
                        db.insert("campaigns", {"id": c["id"], "org_id": org_id, "ad_account_id": acc, "external_id": row["campaign"], "name": row["campaign"], "status": "imported"})
                    inserted = db.insert_ignore("daily_insights", {
                        "id": db.new_id("ins_"), "org_id": org_id, "level": "campaign", "entity_id": c["id"], "campaign_id": c["id"], "day": day,
                        "spend_cents": cents(row["spend"]), "impressions": parse_int(row.get("impressions")), "reach": parse_int(row.get("reach")),
                        "clicks": parse_int(row.get("clicks")), "platform_conversions": parse_int(row.get("conversions")),
                        "platform_revenue_cents": cents(row.get("revenue")), "source_code": "csv_import", "collected_at": db.now_iso()})
                    if inserted:
                        ok += 1
                    else:
                        dup += 1
                elif kind == "ads":
                    from urllib.parse import urlparse
                    url = row.get("landing_url") or ""
                    dom = (urlparse(url if "://" in url else "http://" + url).hostname or "").replace("www.", "") or None if url else None
                    content = "|".join([row["text"], row.get("title", ""), row.get("description", "")])
                    ads_batch.append({"source_code": "csv_import", "external_id": row["external_id"], "advertiser_external_id": row["advertiser"].lower(),
                                      "advertiser_name": row["advertiser"], "body_text": row["text"], "title": row.get("title") or None, "description": row.get("description") or None,
                                      "cta": row.get("cta") or None, "media_type": row.get("format") or None, "snapshot_url": row.get("link") or None, "landing_url": url or None,
                                      "landing_domain": dom, "start_date": parse_date(row["start_date"]), "end_date": parse_date(row["end_date"]) if row.get("end_date") else None,
                                      "is_active": 0 if row.get("end_date") else 1, "countries": [c.strip().upper() for c in re.split(r"[,|]", row.get("countries") or "") if c.strip()],
                                      "languages": [c.strip() for c in re.split(r"[,|]", row.get("languages") or "") if c.strip()], "platforms": [],
                                      "content_hash": hashlib.sha256(content.encode()).hexdigest()})
            except (ValueError, KeyError) as e:
                errors.append({"line": i, "error": str(e)})
        if kind == "ads" and ads_batch:
            from .collector import ingest
            run_id = db.new_id("run_")
            db.insert("collection_runs", {"id": run_id, "source_code": "csv_import", "query_json": json.dumps({"file": filename}), "status": "success", "started_at": db.now_iso()})
            st = ingest(ads_batch, run_id)
            ok, dup = st["new"] + st["changed"], dup + st["unchanged"] + (len(ads_batch) - len({(a['source_code'], a['external_id']) for a in ads_batch}))
            db.update("collection_runs", {"id": run_id}, {"items_found": st["found"], "items_new": st["new"], "items_changed": st["changed"], "finished_at": db.now_iso()})
        rec = {"id": db.new_id("imp_"), "org_id": org_id, "user_id": user_id, "filename": filename[:200], "kind": kind, "sha256": sha, "rows_total": total,
               "rows_ok": ok, "rows_rejected": len([e for e in errors if "Limite" not in e["error"]]), "rows_duplicated": dup,
               "errors_json": json.dumps(errors[:500], ensure_ascii=False), "created_at": db.now_iso()}
        db.insert("imports", rec)
    rec["errors"] = errors[:100]
    rec["warning"] = f"Este mesmo arquivo já foi importado em {prev['created_at'][:16]}. Linhas repetidas foram ignoradas." if prev else None
    return rec


def template(kind: str) -> str:
    spec = SPECS[kind]
    examples = {
        "orders": "PED-0001,pago,197.00,2026-11-20 14:30,9.85,0,0,BRL,adr_0123456789abcdef,facebook,campanha-black,anuncio-01,Curso X,cliente@exemplo.com,,,,",
        "costs": "produto,Custo do produto,35.00,2026-11-01,,nenhuma",
        "insights": "2026-11-20,Campanha Black Friday,150.00,Conta principal,12000,340,9500,8,1576.00,BRL",
        "ads": "123456789,Nome do anunciante,Texto principal do anúncio,2026-11-10,Título,Descrição,https://exemplo.com/oferta,,BR,pt,Saiba mais,video,https://www.facebook.com/ads/library/?id=123456789",
    }
    return ",".join(spec["required"] + spec["optional"]) + "\n" + examples[kind] + "\n"

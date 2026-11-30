"""DADOS FICTÍCIOS DE DEMONSTRAÇÃO.

Gerados localmente, com semente fixa, para o usuário conhecer a interface antes de conectar fontes reais.
Todos os registros têm is_demo = 1, fonte 'demo' (qualidade 0) e nomes explicitamente fictícios.
Nunca são misturados a dados reais: a interface mostra OU dados reais OU a demonstração, com faixa de aviso.
"""
from __future__ import annotations

import hashlib
import random
from datetime import date, datetime, timedelta, timezone

from .. import db
from ..integrations.checkouts import NormalizedOrder
from . import attribution, collector, creatives

HOOKS = ["Você ainda sofre com {p}?", "Descubra o método que {n} pessoas já usam.", "Pare de perder tempo com {p}.", "Eu estava cansada de {p} até descobrir isso.",
         "Últimas vagas com desconto!", "Novo: {prod} com frete grátis.", "Quer resultado em 7 dias?", "✅ Prático ✅ Rápido ✅ Garantido"]
BODIES = ["Conheça o {prod}. Garantia de 30 dias ou seu dinheiro de volta. Clique em Saiba mais.", "Mais de {n} clientes satisfeitos. Compre agora com 40% de desconto.",
          "Aprenda do zero, sem experiência. Inscreva-se hoje. Avaliações 4,9 estrelas.", "Só hoje: {prod} por um preço especial. Garanta já o seu.",
          "Recomendado por especialistas. Resultado comprovado em poucas semanas."]
NICHES = [("n_beleza", "sérum facial", "manchas na pele"), ("n_emagrecimento", "programa de treino", "dietas que não funcionam"),
          ("n_financas", "curso de investimentos", "dinheiro parado"), ("n_educacao", "curso de inglês", "travar na conversa"),
          ("n_pets", "ração natural", "pet sem energia"), ("n_casa", "organizador de cozinha", "bagunça na cozinha"),
          ("n_tecnologia", "fone sem fio", "fio embolado"), ("n_saude", "suplemento para o sono", "noites mal dormidas")]
COUNTRIES = ["BR", "BR", "BR", "PT", "US", "ES", "MX"]


def ensure_market_demo(today: date | None = None) -> None:
    if db.scalar("SELECT COUNT(*) FROM ads WHERE is_demo = 1"):
        return
    rnd = random.Random(42)
    today = today or db.today()
    offers = []
    for i in range(24):
        nid, prod, pain = NICHES[i % len(NICHES)]
        # perfis: crescente, estável, em queda, recente
        profile = ["crescente", "estavel", "queda", "recente"][i % 4]
        offers.append({"dom": f"oferta-ficticia-{i + 1:02d}.demo" if i % 3 else f"pay.checkout-ficticio-{i + 1:02d}.demo", "nid": nid, "prod": prod, "pain": pain, "profile": profile,
                       "advs": [f"Anunciante Fictício {rnd.randint(1, 60):02d}" for _ in range(rnd.randint(1, 7))]})
    runs = {}
    for back in range(35, -1, -1):
        d = today - timedelta(days=back)
        runs[d] = db.new_id("run_")
        db.insert("collection_runs", {"id": runs[d], "source_code": "demo", "status": "success", "query_json": '{"demo": true}',
                                      "started_at": f"{d}T09:00:00Z", "finished_at": f"{d}T09:01:00Z"})
    ad_seq = 0
    all_items = {}
    for o in offers:
        for back in range(35, -1, -1):
            d = today - timedelta(days=back)
            age = 35 - back
            rate = {"crescente": 0.15 + age * 0.04, "estavel": 0.6, "queda": max(0.05, 1.6 - age * 0.045), "recente": 0 if back > 10 else 1.2}[o["profile"]]
            k = int(rate) + (1 if rnd.random() < rate - int(rate) else 0)
            for _ in range(k):
                ad_seq += 1
                adv = rnd.choice(o["advs"])
                body = rnd.choice(HOOKS).format(p=o["pain"], n=rnd.choice([500, 1200, 3000]), prod=o["prod"]) + " " + rnd.choice(BODIES).format(prod=o["prod"], n=rnd.choice([500, 1200, 3000]))
                dur = rnd.randint(2, 40)
                end = d + timedelta(days=dur)
                all_items[f"demo-{ad_seq:05d}"] = {
                    "source_code": "demo", "external_id": f"demo-{ad_seq:05d}", "advertiser_external_id": adv.lower().replace(" ", "-"), "advertiser_name": adv + " (FICTÍCIO)",
                    "body_text": body, "title": o["prod"].capitalize() + " — exemplo fictício", "description": None, "cta": rnd.choice(["Saiba mais", "Comprar agora", "Inscreva-se"]),
                    "media_type": rnd.choice(["vídeo", "imagem", "carrossel"]), "snapshot_url": None, "landing_url": f"https://{o['dom']}/", "landing_domain": o["dom"],
                    "languages": ["pt"] if rnd.random() < 0.8 else ["es"], "countries": [rnd.choice(COUNTRIES)], "platforms": ["facebook", "instagram"],
                    "start_date": str(d), "end_date": str(end) if end < today else None, "is_active": 0 if end < today else 1,
                    "content_hash": hashlib.sha256(body.encode()).hexdigest(), "_start": d, "_end": min(end, today)}
    # snapshots diários: cada anúncio aparece nas coletas enquanto ativo
    for back in range(35, -1, -1):
        d = today - timedelta(days=back)
        batch = []
        for it in all_items.values():
            if it["_start"] <= d <= it["_end"]:
                x = {k: v for k, v in it.items() if not k.startswith("_")}
                x["is_active"] = 0 if (d == it["_end"] and it["end_date"]) else 1
                batch.append(x)
        if batch:
            collector.ingest(batch, runs[d], collected_at=f"{d}T09:00:00Z", is_demo=1)
    creatives.persist_clusters(db.rows("SELECT * FROM ads WHERE is_demo = 1 ORDER BY start_date DESC LIMIT 1500"))


def ensure_demo(org_id: str, today: date | None = None) -> None:
    ensure_market_demo(today)
    if db.scalar("SELECT COUNT(*) FROM campaigns WHERE org_id = ? AND is_demo = 1", (org_id,)):
        return
    rnd = random.Random(7)
    today = today or db.today()
    with db.tx():
        acc = db.new_id("acc_")
        db.insert("ad_accounts", {"id": acc, "org_id": org_id, "source_code": "demo", "external_id": "demo-account", "name": "Conta FICTÍCIA de demonstração",
                                  "currency": "BRL", "status": "demo", "is_demo": 1, "connected_at": db.now_iso()})
        plans = [("Campanha Fictícia A — Conversão", 1.05, 3.4), ("Campanha Fictícia B — Remarketing", 0.6, 4.2),
                 ("Campanha Fictícia C — Teste de criativo", 0.8, 1.1), ("Campanha Fictícia D — Público frio", 1.3, 2.0)]
        ads_ids = []
        for ci, (name, spend_k, roas_k) in enumerate(plans):
            cid = db.new_id("cmp_")
            db.insert("campaigns", {"id": cid, "org_id": org_id, "ad_account_id": acc, "external_id": f"demo-c{ci}", "name": name, "status": "ACTIVE", "objective": "OUTCOME_SALES", "is_demo": 1})
            for si in range(2):
                sid = db.new_id("ads_")
                db.insert("adsets", {"id": sid, "org_id": org_id, "campaign_id": cid, "external_id": f"demo-c{ci}-s{si}", "name": f"Conjunto fictício {si + 1}", "is_demo": 1})
                for ai in range(2):
                    aid = db.new_id("oad_")
                    db.insert("own_ads", {"id": aid, "org_id": org_id, "adset_id": sid, "external_id": f"demo-c{ci}-s{si}-a{ai}", "name": f"Anúncio fictício {ai + 1}", "is_demo": 1})
                    ads_ids.append((cid, sid, aid, spend_k, roas_k, ci))
        oseq = 0
        for back in range(44, -1, -1):
            d = today - timedelta(days=back)
            for cid, sid, aid, spend_k, roas_k, ci in ads_ids:
                trend = 1.0 if ci != 3 else (1.4 if back > 10 else 0.7)  # campanha D piora recentemente
                spend = int(rnd.uniform(2500, 6000) * spend_k)
                impressions = int(spend / 100 * rnd.uniform(35, 55))
                clicks = int(impressions * rnd.uniform(0.008, 0.02))
                conv_expected = spend * roas_k * trend / 19700
                n_orders = int(conv_expected) + (1 if rnd.random() < conv_expected - int(conv_expected) else 0)
                db.insert("daily_insights", {"id": db.new_id("ins_"), "org_id": org_id, "level": "ad", "entity_id": aid, "campaign_id": cid, "day": str(d),
                                             "spend_cents": spend, "impressions": impressions, "reach": int(impressions * 0.75), "clicks": clicks,
                                             "platform_conversions": n_orders + (1 if rnd.random() < 0.3 else 0), "platform_revenue_cents": 0, "source_code": "demo",
                                             "collected_at": f"{d}T23:00:00Z", "is_demo": 1})
                for _ in range(min(clicks, 6)):
                    attribution.record_click(org_id, {"campaign_id": f"demo-c{ci}", "adset_id": f"demo-c{ci}-s{sid[-1:]}", "ad_id": None, "utm_source": "facebook"}, is_demo=1,
                                             at=f"{d}T{rnd.randint(8, 22):02d}:{rnd.randint(0, 59):02d}:00Z")
                for _ in range(n_orders):
                    oseq += 1
                    clk = attribution.record_click(org_id, {"utm_source": "facebook", "utm_content": f"demo-c{ci}-s{sid[-1:]}-a0"}, is_demo=1, at=f"{d}T10:00:00Z")
                    db.execute("UPDATE tracking_sessions SET campaign_id = ?, adset_id = ?, ad_id = ? WHERE org_id = ? AND click_id = ?", (cid, sid, aid, org_id, clk["click_id"]))
                    status = "refunded" if rnd.random() < 0.06 else "paid"
                    ts = f"{d}T{rnd.randint(9, 23):02d}:{rnd.randint(0, 59):02d}:00Z"
                    attribution.upsert_order(org_id, "demo", NormalizedOrder(external_id=f"DEMO-{oseq:05d}", status=status, gross_cents=19700, fees_cents=1300,
                                                                             commission_cents=0, tax_cents=0, click_id=clk["click_id"], ordered_at=ts, paid_at=ts,
                                                                             refunded_at=ts if status == "refunded" else None, refund_cents=19700 if status == "refunded" else 0,
                                                                             event_id=f"DEMO-{oseq:05d}"), is_demo=1)
            # algumas vendas sem rastreamento para demonstrar conciliação
            if rnd.random() < 0.3:
                oseq += 1
                ts = f"{d}T15:00:00Z"
                attribution.upsert_order(org_id, "demo", NormalizedOrder(external_id=f"DEMO-{oseq:05d}", status="paid", gross_cents=19700, fees_cents=1300, ordered_at=ts, paid_at=ts), is_demo=1)
        first = today - timedelta(days=44)
        db.insert("costs", {"id": db.new_id("cst_"), "org_id": org_id, "kind": "operational", "description": "Ferramentas (FICTÍCIO)", "amount_cents": 30000,
                            "day": str(first), "recurring": "monthly", "is_demo": 1, "created_at": db.now_iso()})
        db.insert("costs", {"id": db.new_id("cst_"), "org_id": org_id, "kind": "product", "description": "Produção de criativos (FICTÍCIO)", "amount_cents": 80000,
                            "day": str(today - timedelta(days=12)), "campaign_id": None, "recurring": "none", "is_demo": 1, "created_at": db.now_iso()})
    from . import alerts
    alerts.evaluate(org_id, is_demo=1, today=today)

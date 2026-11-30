"""Motor de inteligência, coleta/histórico, conectores, atribuição, financeiro, importação, relatórios, alertas, busca, rastreamento."""
import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from conftest import signup


def _db():
    from adradar import db
    return db


def ad(i, start, adv="adv1", dom="exemplo.com", body=None, end=None):
    body = body or f"Texto do anúncio {i} sobre sérum para pele"
    return {"source_code": "meta_ad_library", "external_id": str(i), "advertiser_external_id": adv, "advertiser_name": adv.upper(), "body_text": body,
            "title": None, "description": None, "cta": None, "media_type": None, "snapshot_url": None, "landing_url": None, "landing_domain": dom,
            "languages": ["pt"], "countries": ["BR"], "platforms": ["facebook"], "start_date": str(start), "end_date": str(end) if end else None,
            "is_active": 0 if end else 1, "content_hash": hashlib.sha256(body.encode()).hexdigest()}


# ---------------- Intelligence Engine ----------------

def test_trend_insufficient_sample(client):
    from adradar.services.intelligence import INSUFFICIENT, trend_score
    t = trend_score([{"start_date": str(_db().today()), "first_seen_at": "x", "advertiser_id": "a", "content_hash": "h", "landing_domain": "d"}] * 4)
    assert t["insufficient"] and t["score"] is None and t["message"] == INSUFFICIENT


def test_trend_score_components_and_weights(client):
    from adradar.services.intelligence import TREND_WEIGHTS, trend_score
    today = _db().today()
    ads = [{"start_date": str(today - timedelta(days=d % 7)), "first_seen_at": "", "last_seen_at": str(today), "advertiser_id": f"a{d % 5}",
            "content_hash": f"h{d}", "landing_domain": "x.com", "end_date": None} for d in range(20)]
    ads += [{"start_date": str(today - timedelta(days=20)), "first_seen_at": "", "last_seen_at": str(today), "advertiser_id": "a0", "content_hash": "old",
             "landing_domain": "x.com", "end_date": str(today - timedelta(days=18))} for _ in range(5)]
    t = trend_score(ads, window_days=14)
    assert not t["insufficient"]
    assert abs(sum(TREND_WEIGHTS.values()) - 1) < 1e-9
    comp = {c["key"]: c for c in t["components"]}
    assert comp["growth"]["score"] > 33.4  # cresceu (5 -> 20)
    assert comp["recency"]["score"] == pytest.approx(80.0)  # 20 de 25 nos últimos 7 dias
    assert t["score"] == pytest.approx(sum(c["score"] * c["weight"] for c in t["components"]), abs=0.1)
    assert "não representa probabilidade de lucro" in t["disclaimer"]


def test_performance_score_requires_minimum(client):
    from adradar.services.intelligence import performance_score
    r = performance_score({"daily": [{"spend_cents": 100, "revenue_cents": 0}] * 3, "conversions": 2})
    assert r["insufficient"] and "Mínimo de 7 dias" in r["requirement"]


# ---------------- Coleta, histórico e Ad Library ----------------

def test_ingest_dedup_snapshots_and_changes(client):
    from adradar.services import collector
    today = _db().today()
    batch = [ad(1, today), ad(1, today), ad(2, today)]
    st = collector.ingest(batch, None)
    assert st["new"] == 2 and _db().scalar("SELECT COUNT(*) FROM ads") == 2
    changed = ad(1, today, body="Texto NOVO do anúncio")
    stopped = ad(2, today, end=today)
    st = collector.ingest([changed, stopped], None)
    kinds = sorted(r["change_kind"] for r in _db().rows("SELECT change_kind FROM ad_snapshots WHERE change_kind != 'new'"))
    assert kinds == ["changed", "stopped"] and _db().scalar("SELECT COUNT(*) FROM ad_snapshots") == 4
    assert _db().scalar("SELECT niche_id FROM ads WHERE external_id = '2'") == "n_beleza"  # "sérum", "pele"


def test_meta_ad_library_fetch_pagination_errors_and_normalize(client):
    from adradar.integrations import meta_ad_library as mal

    class R:
        def __init__(self, body, status=200):
            self._b, self.status_code = body, status
        def json(self):
            return self._b

    pages = [R({"data": [{"id": "1", "page_id": "9", "page_name": "Loja", "ad_creative_bodies": ["Compre já"], "ad_creative_link_captions": ["www.Loja.com.br"],
                          "ad_delivery_start_time": "2026-11-20", "publisher_platforms": ["facebook"], "languages": ["pt"]}], "paging": {"next": "https://next"}}),
             R({"data": [{"id": "2", "page_id": "9", "page_name": "Loja", "ad_delivery_start_time": "2026-11-21", "ad_delivery_stop_time": "2026-11-25"}]})]

    class Http:
        def __init__(self):
            self.calls = []
        def get(self, url, params=None, timeout=None):
            self.calls.append((url, params))
            return pages[len(self.calls) - 1]

    http = Http()
    items = list(mal.fetch(mal.Query(terms="loja", countries=["BR"]), token="tok", session=http))
    assert len(items) == 2 and http.calls[1][1] is None
    n = mal.normalize(items[0], ["BR"])
    assert n["landing_domain"] == "loja.com.br" and n["is_active"] == 1 and n["library_url"].endswith("id=1")
    assert mal.normalize(items[1], ["BR"])["is_active"] == 0
    assert "temas sociais" in mal.coverage_note(["BR", "PT"]) and mal.coverage_note(["PT", "FR"]) is None

    class Err:
        def get(self, *a, **k):
            return R({"error": {"message": "limite", "code": 613}}, 400)
    with pytest.raises(mal.AdLibraryError) as e:
        list(mal.fetch(mal.Query(terms="x", countries=["PT"]), token="t", session=Err()))
    assert e.value.retryable


def test_monitor_pending_credentials_and_run_with_fetcher(client):
    from adradar.services import monitoring
    h, u = signup(client)
    r = client.post("/api/monitors", headers=h, json={"name": "Teste", "terms": ["sérum"], "countries": ["BR"], "frequency_hours": 24})
    assert r.status_code == 200 and "temas sociais" in r.json()["coverage_note"]
    assert client.post("/api/monitors", headers=h, json={"name": "Rápido", "terms": ["x"], "frequency_hours": 1}).status_code == 422
    m = _db().one("SELECT * FROM monitors")
    res = monitoring.run_monitor(m)
    assert res["results"][0]["status"] == "pending_credentials"
    today = str(_db().today())
    fake = lambda q: [{"id": "77", "page_id": "5", "page_name": "P", "ad_creative_bodies": ["Sérum para pele"], "ad_creative_link_captions": ["p.com"], "ad_delivery_start_time": today}]
    res = monitoring.run_monitor(m, fetcher=fake)
    assert res["results"][0]["status"] == "success" and res["results"][0]["new"] == 1
    assert _db().scalar("SELECT status FROM data_sources WHERE code='meta_ad_library'") == "connected"


def test_radar_real_mode_never_shows_demo(client):
    h, u = signup(client)
    client.patch("/api/me/preferences", headers=h, json={"show_demo": True})
    demo = client.get("/api/radar", headers=h).json()
    assert demo["total_ads"] > 0 and demo["is_demo"] and all(r["sources"] == ["demo"] for r in demo["results"])
    client.patch("/api/me/preferences", headers=h, json={"show_demo": False})
    real = client.get("/api/radar", headers=h).json()
    assert real["total_ads"] == 0 and real["results"] == [] and "Nenhum dado foi inventado" in real["notes"][0]
    ov = client.get("/api/overview", headers=h).json()
    assert ov["market"]["ads_observed_28d"] == 0 and not ov["performance"]["has_data"]


def test_radar_results_have_evidence_and_sources(client):
    from adradar.services import collector
    today = _db().today()
    collector.ingest([ad(i, today - timedelta(days=i % 5), adv=f"a{i % 3}") for i in range(12)], None)
    h, _ = signup(client)
    r = client.get("/api/radar?group=offer", headers=h).json()
    x = r["results"][0]
    assert x["label"] == "exemplo.com" and x["sources"] == ["meta_ad_library"] and x["evidence"][0]["link"].startswith("https://www.facebook.com/ads/library/")
    assert x["confidence"]["components"] and x["trend"]["score"] is not None


# ---------------- Checkouts ----------------

def test_checkout_normalizers_signatures(client):
    from adradar.integrations import checkouts as ck
    hot = {"id": "e1", "event": "PURCHASE_APPROVED", "data": {"product": {"id": 1}, "buyer": {"email": "c@c.com"}, "purchase": {"transaction": "HP1", "order_date": 1764000000000,
           "approved_date": 1764000000000, "price": {"value": 197.0, "currency_value": "BRL"}, "origin": {"sck": "adr_abcdef123456"}}, "commissions": [{"source": "MARKETPLACE", "value": 19.7}]}}
    with pytest.raises(ck.SignatureError):
        ck.hotmart(hot, {"x-hotmart-hottok": "errado"}, "certo", {})
    o = ck.hotmart(hot, {"x-hotmart-hottok": "certo"}, "certo", {})
    assert o.gross_cents == 19700 and o.fees_cents == 1970 and o.click_id == "adr_abcdef123456" and o.status == "paid"
    kw = {"order_id": "K1", "order_status": "paid", "Commissions": {"charge_amount": 9700, "kiwify_fee": 800, "my_commission": 8900}, "created_at": "2026-11-20 10:00:00",
          "approved_date": "2026-11-20 10:01:00", "TrackingParameters": {"sck": "adr_000111222333"}}
    raw = json.dumps(kw).encode()
    sig = hmac.new(b"tok", raw, hashlib.sha1).hexdigest()
    o = ck.kiwify(kw, {}, "tok", {"signature": sig}, raw)
    assert o.gross_cents == 9700 and o.fees_cents == 800 and o.paid_at == "2026-11-20T13:01:00Z"  # horário de Brasília -> UTC
    with pytest.raises(ck.SignatureError):
        ck.kiwify(kw, {}, "tok", {"signature": "x"}, raw)
    sh = {"id": 55, "financial_status": "paid", "total_price": "150.00", "currency": "BRL", "total_tax": "0.00", "landing_site": "/?utm_campaign=c1&adr_click=adr_aaaaaabbbbbb",
          "created_at": "2026-11-20T10:00:00-03:00", "processed_at": "2026-11-20T10:00:00-03:00"}
    raw = json.dumps(sh).encode()
    o = ck.shopify(sh, {"x-shopify-hmac-sha256": base64.b64encode(hmac.new(b"s", raw, hashlib.sha256).digest()).decode()}, "s", {}, raw)
    assert o.gross_cents == 15000 and o.click_id == "adr_aaaaaabbbbbb" and o.utm["utm_campaign"] == "c1"
    wc = {"id": 9, "status": "refunded", "total": "50.00", "currency": "BRL", "date_created_gmt": "2026-11-20T10:00:00", "date_modified_gmt": "2026-11-21T10:00:00"}
    raw = json.dumps(wc).encode()
    o = ck.woocommerce(wc, {"x-wc-webhook-signature": base64.b64encode(hmac.new(b"w", raw, hashlib.sha256).digest()).decode()}, "w", {}, raw)
    assert o.status == "refunded" and o.refund_cents == 5000
    mz = {"chave_unica": "ch", "venda": {"codigo": "M1", "status": "Finalizada", "valor": "97,00", "dataInicio": "2026-11-20 10:00:00", "dataFinalizada": "2026-11-20 10:05:00"}}
    assert ck.monetizze(mz, {}, "ch", {}).gross_cents == 9700
    assert ck.cents("1.234,56") == 123456 and ck.cents("1234.56") == 123456


def test_checkout_webhook_dedup_and_refund(client):
    h, u = signup(client)
    conn = client.post("/api/connect/checkouts/hotmart", headers=h, json={"secret": "hottok123"}).json()
    url = next(c["webhook_url"] for c in conn["checkouts"] if c["platform"] == "hotmart").split("8765")[-1].replace("http://127.0.0.1", "")
    url = url[url.index("/api/"):]
    ev = {"id": "e1", "event": "PURCHASE_APPROVED", "data": {"purchase": {"transaction": "HP9", "order_date": 1764000000000, "approved_date": 1764000000000, "price": {"value": 100}}}}
    assert client.post(url, json=ev, headers={"x-hotmart-hottok": "errado"}).status_code == 401
    r1 = client.post(url, json=ev, headers={"x-hotmart-hottok": "hottok123"}).json()
    r2 = client.post(url, json=ev, headers={"x-hotmart-hottok": "hottok123"}).json()
    assert r1["result"] == "created" and r2.get("duplicate") is True  # reenvio barrado no registro de eventos
    ref = {**ev, "id": "e2", "event": "PURCHASE_REFUNDED", "creation_date": 1764100000000}
    client.post(url, json=ref, headers={"x-hotmart-hottok": "hottok123"})
    assert _db().scalar("SELECT COUNT(*) FROM orders") == 1 and _db().scalar("SELECT status FROM orders") == "refunded"
    assert _db().scalar("SELECT SUM(amount_cents) FROM refunds") == 10000
    # credencial guardada criptografada
    assert "hottok123" not in _db().scalar("SELECT encrypted_blob FROM connector_credentials")


# ---------------- Financeiro e atribuição ----------------

def _setup_campaign(org):
    db = _db()
    db.insert("ad_accounts", {"id": "acc1", "org_id": org, "source_code": "meta_marketing", "external_id": "act_1", "name": "Conta 1", "currency": "BRL", "status": "active", "connected_at": "x"})
    db.insert("campaigns", {"id": "c1", "org_id": org, "ad_account_id": "acc1", "external_id": "111", "name": "Camp 1"})
    db.insert("adsets", {"id": "s1", "org_id": org, "campaign_id": "c1", "external_id": "222", "name": "Conj 1"})
    db.insert("own_ads", {"id": "a1", "org_id": org, "adset_id": "s1", "external_id": "333", "name": "Ad 1"})


def test_finance_formulas_exact(client):
    from adradar.integrations.checkouts import NormalizedOrder
    from adradar.services import attribution, finance
    h, u = signup(client)
    org = u["org_id"]
    _setup_campaign(org)
    today = _db().today()
    for d in range(2):
        _db().insert("daily_insights", {"id": f"i{d}", "org_id": org, "level": "ad", "entity_id": "a1", "campaign_id": "c1", "day": str(today - timedelta(days=d)),
                                        "spend_cents": 50000, "impressions": 10000, "reach": 8000, "clicks": 200, "platform_conversions": 6, "source_code": "meta_marketing", "collected_at": "x"})
    attribution.record_click(org, {"click_id": "adr_click000001", "ad_id": "333"})
    for i in range(10):
        st = "refunded" if i == 0 else "paid"
        ts = f"{today}T12:00:00Z"
        attribution.upsert_order(org, "hotmart", NormalizedOrder(external_id=f"P{i}", status=st, gross_cents=20000, fees_cents=1000, click_id="adr_click000001",
                                                                 ordered_at=ts, paid_at=ts, refund_cents=20000 if st == "refunded" else 0, refunded_at=ts if st == "refunded" else None))
    _db().insert("costs", {"id": "k1", "org_id": org, "kind": "product", "description": "p", "amount_cents": 30000, "day": str(today), "campaign_id": "c1", "recurring": "none", "created_at": "x"})
    m = finance.compute(org, 0, today - timedelta(days=6), today, "campaign")
    r = m["rows"][0]
    assert r["spend_cents"] == 100000 and r["conversions"] == 10 and r["orders"] == 10
    assert r["cpa_cents"] == 10000                                  # 1000 / 10
    assert r["roas"] == 2.0                                         # 2000 / 1000
    assert r["net_revenue_cents"] == 200000 - 20000 - 10000         # bruta - reembolso - taxas
    assert r["net_profit_cents"] == 170000 - 100000 - 30000         # líquida - mídia - custos
    assert r["roi"] == round(40000 / 130000, 4)                     # lucro / investimento total
    assert r["avg_ticket_cents"] == 20000 and r["net_margin"] == round(40000 / 170000, 4)
    assert r["ctr"] == 0.02 and r["cpm_cents"] == 5000 and r["refund_rate"] == 0.1
    # nível anúncio usa o mesmo dado sem duplicar
    ad_level = finance.compute(org, 0, today - timedelta(days=6), today, "ad")
    assert ad_level["rows"][0]["spend_cents"] == 100000 and ad_level["totals"]["spend_cents"] == 100000


def test_attribution_models(client):
    from adradar.integrations.checkouts import NormalizedOrder
    from adradar.services import attribution, finance
    h, u = signup(client)
    org = u["org_id"]
    _setup_campaign(org)
    _db().insert("campaigns", {"id": "c2", "org_id": org, "ad_account_id": "acc1", "external_id": "999", "name": "Camp 2"})
    today = _db().today()
    attribution.record_click(org, {"click_id": "adr_first0000001", "visitor_id": "v1", "campaign_id": "999"}, at=f"{today}T08:00:00Z")
    attribution.record_click(org, {"click_id": "adr_last00000001", "visitor_id": "v1", "campaign_id": "111"}, at=f"{today}T09:00:00Z")
    attribution.upsert_order(org, "csv_import", NormalizedOrder(external_id="O1", status="paid", gross_cents=10000, click_id="adr_last00000001",
                                                                ordered_at=f"{today}T10:00:00Z", paid_at=f"{today}T10:00:00Z"))
    def by(model):
        return {r["id"]: r["gross_revenue_cents"] for r in finance.compute(org, 0, today, today, "campaign", model=model)["rows"]}
    assert by("last_click") == {"c1": 10000}
    assert by("first_click") == {"c2": 10000}
    assert by("linear") == {"c1": 5000, "c2": 5000}


def test_reconciliation_shows_divergence(client):
    from adradar.services import attribution
    h, u = signup(client)
    org = u["org_id"]
    _setup_campaign(org)
    today = str(_db().today())
    _db().insert("daily_insights", {"id": "i1", "org_id": org, "level": "ad", "entity_id": "a1", "campaign_id": "c1", "day": today, "spend_cents": 1, "platform_conversions": 9,
                                    "source_code": "meta_marketing", "collected_at": "x"})
    r = client.get("/api/performance/reconciliation?days=7", headers=h).json()
    assert r["by_campaign"][0]["platform_conversions"] == 9 and r["by_campaign"][0]["checkout_orders"] == 0 and r["by_campaign"][0]["status"] == "divergente"


def test_meta_marketing_sync_updates_without_duplicates(client):
    from adradar.integrations import meta_marketing as mm
    from adradar.security import encrypt
    from adradar.services import monitoring
    h, u = signup(client)
    org = u["org_id"]
    _db().insert("connector_credentials", {"id": "cr", "org_id": org, "source_code": "meta_marketing", "encrypted_blob": encrypt(json.dumps({"access_token": "t"})),
                                           "created_at": "x", "updated_at": "x"})
    _db().insert("ad_accounts", {"id": "accm", "org_id": org, "source_code": "meta_marketing", "external_id": "act_5", "name": "Minha conta", "currency": "BRL", "status": "active", "connected_at": "x"})
    spend = {"v": "10.50"}

    class R:
        def json(self):
            return {"data": [{"date_start": str(_db().today()), "campaign_id": "c", "campaign_name": "C", "adset_id": "s", "adset_name": "S", "ad_id": "a", "ad_name": "A",
                              "spend": spend["v"], "impressions": "1000", "reach": "900", "clicks": "30",
                              "actions": [{"action_type": "purchase", "value": "2"}, {"action_type": "omni_purchase", "value": "2"}],
                              "action_values": [{"action_type": "purchase", "value": "300.00"}]}]}

    class Http:
        def get(self, url, params=None, timeout=None):
            return R()

    monitoring.sync_meta_accounts(org, http=Http())
    spend["v"] = "12.00"  # Meta revisou o número do dia
    monitoring.sync_meta_accounts(org, http=Http())
    rows = _db().rows("SELECT * FROM daily_insights")
    assert len(rows) == 1 and rows[0]["spend_cents"] == 1200 and rows[0]["platform_conversions"] == 2 and rows[0]["platform_revenue_cents"] == 30000


# ---------------- Importação ----------------

def test_csv_import_orders_validation_and_duplicates(client):
    h, u = signup(client)
    csv_text = ("pedido;situacao;valor;data;taxa\nA1;pago;1.234,56;20/11/2026 10:00;10,00\nA1;pago;1.234,56;20/11/2026 10:00;10,00\n"
                "A2;desconhecido;10;2026-11-20;0\nA3;reembolsado;50,00;2026-11-21;0\nA4;pago;abc;2026-11-21;0\n").encode("utf-8")
    r = client.post("/api/import/orders?filename=vendas.csv", headers=h, content=csv_text).json()
    assert r["rows_ok"] == 2 and r["rows_duplicated"] == 1 and r["rows_rejected"] == 2
    assert {e["line"] for e in r["errors"]} == {4, 6}
    assert _db().scalar("SELECT gross_cents FROM orders WHERE external_id='A1'") == 123456
    again = client.post("/api/import/orders?filename=vendas.csv", headers=h, content=csv_text).json()
    assert again["rows_ok"] == 0 and again["warning"]
    bad = client.post("/api/import/orders?filename=x.csv", headers=h, content=b"foo,bar\n1,2\n")
    assert bad.status_code == 422 and "external_id" in bad.json()["error"]["message"]


def test_csv_import_insights_costs_and_ads(client):
    h, u = signup(client)
    ins = "day,campaign,spend,impressions,clicks\n2026-11-20,Camp X,100.00,1000,10\n2026-11-20,Camp X,100.00,1000,10\n".encode()
    r = client.post("/api/import/insights?filename=m.csv", headers=h, content=ins).json()
    assert r["rows_ok"] == 1 and r["rows_duplicated"] == 1
    costs = "tipo,descricao,valor,dia,campanha,recorrencia\noperacional,Ferramenta,99,2026-11-01,,mensal\nproduto,X,10,2026-11-01,Inexistente,\n".encode()
    r = client.post("/api/import/costs?filename=c.csv", headers=h, content=costs).json()
    assert r["rows_ok"] == 1 and "não encontrada" in r["errors"][0]["error"]
    ads = f"external_id,advertiser,text,start_date,landing_url,countries\n1,Loja,Compre o sérum,{_db().today()},https://www.loja.com/x,BR|PT\n".encode()
    r = client.post("/api/import/ads?filename=a.csv", headers=h, content=ads).json()
    assert r["rows_ok"] == 1 and _db().scalar("SELECT landing_domain FROM ads") == "loja.com"
    assert client.get("/api/import/template/orders", headers=h).text.startswith("external_id,status,gross,ordered_at")


# ---------------- Relatórios, alertas, busca, rastreamento ----------------

def test_reports_pdf_csv_and_demo_marking(client):
    h, u = signup(client)
    r = client.post("/api/reports", headers=h, json={"kind": "financial", "format": "pdf"})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    client.patch("/api/me/preferences", headers=h, json={"show_demo": True})
    r = client.post("/api/reports", headers=h, json={"kind": "market", "format": "csv"})
    assert "DEMO" in r.headers["content-disposition"] and "DADOS FICTÍCIOS" in r.content.decode("utf-8-sig")
    assert client.post("/api/reports", headers=h, json={"kind": "invalido", "format": "pdf"}).status_code == 422


def test_alert_cpa_increase_with_evidence(client):
    from adradar.integrations.checkouts import NormalizedOrder
    from adradar.services import alerts, attribution
    h, u = signup(client)
    org = u["org_id"]
    _setup_campaign(org)
    today = _db().today()
    attribution.record_click(org, {"click_id": "adr_cpa000000001", "ad_id": "333"})
    for d, (spend, n) in {3: (100000, 10), 10: (50000, 10)}.items():
        day = today - timedelta(days=d)
        _db().insert("daily_insights", {"id": f"i{d}", "org_id": org, "level": "ad", "entity_id": "a1", "campaign_id": "c1", "day": str(day), "spend_cents": spend,
                                        "source_code": "meta_marketing", "collected_at": "x"})
        for i in range(n):
            attribution.upsert_order(org, "x", NormalizedOrder(external_id=f"{d}-{i}", status="paid", gross_cents=10000, click_id="adr_cpa000000001",
                                                               ordered_at=f"{day}T12:00:00Z", paid_at=f"{day}T12:00:00Z"))
    assert alerts.evaluate(org) >= 1
    a = _db().one("SELECT * FROM alerts WHERE kind = 'cpa_increase'")
    ev = json.loads(a["evidence_json"])
    assert ev["previous"]["cpa_cents"] == 5000 and ev["current"]["cpa_cents"] == 10000 and "+100%" in a["reason"]
    assert alerts.evaluate(org) == 0  # sem duplicar


@pytest.mark.parametrize("text,check", [
    ("Quais ofertas estão em alta no Brasil?", lambda p: p["filters"]["countries"] == ["BR"] and p["intent"] == "trends"),
    ("Quais produtos estão ganhando espaço nos Estados Unidos?", lambda p: p["filters"]["countries"] == ["US"]),
    ("Quais nichos apresentam crescimento na Europa?", lambda p: p["group"] == "niche" and p["filters"]["countries"] == ["EU"]),
    ("Quais produtos digitais estão aparecendo com maior frequência?", lambda p: p["filters"].get("digital_only") is True),
    ("Quais ofertas merecem ser investigadas esta semana?", lambda p: p["intent"] == "opportunities" and p["filters"]["period_days"] == 7),
    ("Quero pesquisar produtos de beleza nos Estados Unidos.", lambda p: p["filters"]["niche"] == "n_beleza" and p["filters"]["countries"] == ["US"]),
    ("Quero saber qual campanha está dando lucro.", lambda p: p["intent"] == "own_performance"),
    ("Quero descobrir quais criativos merecem ser testados.", lambda p: p["intent"] == "creatives"),
])
def test_natural_language_examples(client, text, check):
    from adradar.services.nlsearch import parse_rules
    assert check(parse_rules(text)), parse_rules(text)


def test_tracking_redirect_and_event_dedup(client):
    h, u = signup(client)
    info = client.get("/api/connections", headers=h).json()["tracking"]
    key = info["key"]
    r = client.get(f"/t/{key}?url=https://evil.com/x", follow_redirects=False)
    assert r.status_code == 400  # sem domínio autorizado não redireciona (anti open-redirect)
    client.put("/api/tracking/domains", headers=h, json={"domains": ["meusite.com.br"]})
    r = client.get(f"/t/{key}?url=https://www.meusite.com.br/p?x=1&utm_campaign=111", follow_redirects=False)
    assert r.status_code == 302 and "adr_click=adr_" in r.headers["location"] and "x=1" in r.headers["location"]
    assert _db().scalar("SELECT ip_hash FROM tracking_sessions") != "testclient"  # IP pseudonimizado
    ev = {"key": key, "event_id": "evt-1", "name": "purchase"}
    assert client.post("/api/track/event", json=ev).json()["deduplicated"] is False
    assert client.post("/api/track/event", json=ev).json()["deduplicated"] is True


def test_opportunities_have_justification(client):
    h, u = signup(client)
    client.patch("/api/me/preferences", headers=h, json={"show_demo": True})
    items = client.get("/api/opportunities", headers=h).json()["items"]
    assert items and all(o["justification"] for o in items)
    r = client.post("/api/opportunities/saved", headers=h, json={"kind": items[0]["kind"], "ref_id": items[0]["ref_id"], "title": items[0]["title"], "note": "testar"})
    assert r.json()["items"][0]["note"] == "testar"


def test_migrations_idempotent(client):
    from adradar import db
    assert db.migrate() == []
    assert {r["version"] for r in db.rows("SELECT version FROM schema_migrations")} == {"001_init", "002_seed", "003_attribution_visitors", "004_zeus"}

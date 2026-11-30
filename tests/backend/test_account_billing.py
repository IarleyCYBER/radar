"""Cadastro, login, recuperação de senha, assinatura, pagamentos (sandbox e Stripe), webhooks, admin e LGPD."""
import json
import re
import time
from datetime import datetime, timedelta, timezone

from conftest import signup


def _db():
    from adradar import db
    return db


def test_signup_requires_terms_and_strong_password(client):
    r = client.post("/api/auth/signup", json={"name": "A", "email": "a@a.com", "password": "senhaForte1", "accept_terms": False, "accept_privacy": True})
    assert r.status_code == 422
    r = client.post("/api/auth/signup", json={"name": "Ana", "email": "a@a.com", "password": "12345678", "accept_terms": True, "accept_privacy": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "weak_password"
    r = client.post("/api/auth/signup", json={"name": "Ana", "email": "invalido", "password": "senhaForte1", "accept_terms": True, "accept_privacy": True})
    assert r.status_code == 422 and r.json()["error"]["fields"][0]["field"] == "email"


def test_signup_login_duplicate_and_consents(client):
    h, u = signup(client)
    assert u["role"] == "user"
    assert client.post("/api/auth/signup", json={"name": "Ana", "email": "ANA@teste.com", "password": "senhaForte1", "accept_terms": True, "accept_privacy": True}).status_code == 409
    assert client.post("/api/auth/login", json={"email": "ana@teste.com", "password": "errada123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "Ana@Teste.com", "password": "senhaForte1"}).status_code == 200
    kinds = {r["kind"]: r["granted"] for r in _db().rows("SELECT kind, granted FROM consents")}
    assert kinds == {"terms": 1, "privacy": 1, "marketing": 0}
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers=h).json()["access"]["status"] == "trialing"


def test_lockout_after_failed_logins(client):
    signup(client)
    for _ in range(8):
        client.post("/api/auth/login", json={"email": "ana@teste.com", "password": "errada123"})
    r = client.post("/api/auth/login", json={"email": "ana@teste.com", "password": "senhaForte1"})
    assert r.status_code == 423


def test_password_reset_flow_and_token_revocation(client):
    from adradar.services import mailer
    h, _ = signup(client)
    assert client.post("/api/auth/forgot", json={"email": "naoexiste@x.com"}).json()["ok"]
    assert len(mailer.OUTBOX) == 0
    client.post("/api/auth/forgot", json={"email": "ana@teste.com"})
    token = re.search(r"token=([\w\-]+)", mailer.OUTBOX[-1]["text"]).group(1)
    assert client.post("/api/auth/reset", json={"token": token, "password": "NovaSenha99"}).status_code == 200
    assert client.post("/api/auth/reset", json={"token": token, "password": "OutraSenha99"}).status_code == 400  # uso único
    assert client.get("/api/me", headers=h).status_code == 401  # sessões antigas revogadas
    assert client.post("/api/auth/login", json={"email": "ana@teste.com", "password": "NovaSenha99"}).status_code == 200


def test_admin_role_and_access_control(client):
    h, _ = signup(client)
    assert client.get("/api/admin/metrics", headers=h).status_code == 403
    ha, ua = signup(client, email="admin@adradar.test", name="Dono")
    assert ua["role"] == "admin"
    assert client.get("/api/admin/metrics", headers=ha).status_code == 200


def test_trial_expires_without_charge(client):
    h, u = signup(client)
    s = client.get("/api/subscription", headers=h).json()
    assert s["subscription"]["status"] == "trialing" and s["subscription"]["trial_days_left"] == 7
    assert s["subscription"]["next_charge_at"] is None and s["plan"]["price_cents"] == 6990
    _db().execute("UPDATE subscriptions SET trial_end = ? WHERE org_id = ?", ("2020-01-01T00:00:00Z", u["org_id"]))
    r = client.get("/api/overview", headers=h)
    assert r.status_code == 402
    s = client.get("/api/subscription", headers=h).json()
    assert s["subscription"]["status"] == "expired" and s["payments"] == []


def test_trial_reminder_sent_once(client):
    from adradar.services import mailer, subscription
    h, u = signup(client)
    soon = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat().replace("+00:00", "Z")
    _db().execute("UPDATE subscriptions SET trial_end = ?", (soon,))
    assert subscription.send_trial_reminders() == 1
    assert subscription.send_trial_reminders() == 0
    assert "Sem contratação, nada será cobrado" in mailer.OUTBOX[-1]["text"]


def test_sandbox_checkout_trial_then_renewal_and_idempotency(client):
    from adradar.services import monitoring
    h, u = signup(client)
    r = client.post("/api/subscription/checkout", headers=h).json()
    assert r["sandbox"] is True
    s = client.post("/api/subscription/sandbox/confirm", headers=h, json={"session": r["session"], "outcome": "authorize"}).json()
    assert s["subscription"]["billing_authorized"] and s["subscription"]["status"] == "trialing"
    assert s["payments"] == []  # nada cobrado durante o teste
    assert s["subscription"]["next_charge_at"] == s["subscription"]["trial_end"]
    assert client.post("/api/subscription/checkout", headers=h).status_code == 409
    # fim do teste -> provedor cobra -> ativa
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    _db().execute("UPDATE subscriptions SET trial_end = ?", (past,))
    assert monitoring.sandbox_renewals() == 1
    assert monitoring.sandbox_renewals() == 0  # período seguinte ainda não venceu
    # reenvio do MESMO webhook de cobrança não gera segundo pagamento
    from adradar.payments import sandbox_provider as sp
    from adradar.services import subscription
    w = _db().one("SELECT payload FROM webhook_events WHERE event_type = 'payment_succeeded'")
    raw = w["payload"].encode()
    assert subscription.handle_webhook("sandbox", raw, {"x-sandbox-signature": sp.sign(raw)}).get("duplicate")
    s = client.get("/api/subscription", headers=h).json()
    assert s["subscription"]["status"] == "active" and len(s["payments"]) == 1 and s["payments"][0]["is_test"] == 1
    assert _db().scalar("SELECT COUNT(*) FROM webhook_events WHERE status='processed'") >= 3


def test_cancel_during_trial_keeps_access_and_never_charges(client):
    from adradar.services import monitoring
    h, u = signup(client)
    r = client.post("/api/subscription/checkout", headers=h).json()
    client.post("/api/subscription/sandbox/confirm", headers=h, json={"session": r["session"], "outcome": "authorize"})
    s = client.post("/api/subscription/cancel", headers=h).json()
    assert s["subscription"]["cancel_at_period_end"] and s["subscription"]["next_charge_at"] is None
    assert client.get("/api/overview", headers=h).status_code == 200  # acesso mantido
    _db().execute("UPDATE subscriptions SET trial_end = ?", ("2026-01-01T00:00:00Z",))
    assert monitoring.sandbox_renewals() == 0
    s = client.get("/api/subscription", headers=h).json()
    assert s["subscription"]["status"] == "canceled" and s["payments"] == []
    assert client.get("/api/overview", headers=h).status_code == 402


def test_payment_failure_grace_then_unpaid(client):
    from adradar.services import subscription
    h, u = signup(client)
    _db().execute("UPDATE subscriptions SET status='active', current_period_end=?, provider='sandbox', provider_subscription_id='sbx_sub_1'", ("2026-01-01T00:00:00Z",))
    sub = subscription.current(u["org_id"])
    assert subscription.refresh_status(sub, datetime(2026, 1, 2, tzinfo=timezone.utc))["status"] == "past_due"
    assert subscription.access_state(u["org_id"], datetime(2026, 1, 2, tzinfo=timezone.utc))["has_access"]
    assert not subscription.access_state(u["org_id"], datetime(2026, 1, 6, tzinfo=timezone.utc))["has_access"]


def test_stripe_signature_and_event_normalization(client):
    from adradar.payments.stripe_provider import normalize_event, sign_payload, verify_signature
    body = b'{"id":"evt_1"}'
    hdr = sign_payload(body, "whsec_x")
    assert verify_signature(body, hdr, "whsec_x")
    assert not verify_signature(body + b" ", hdr, "whsec_x")
    assert not verify_signature(body, hdr, "whsec_y")
    old = sign_payload(body, "whsec_x", ts=int(time.time()) - 1000)
    assert not verify_signature(body, old, "whsec_x")  # replay fora da tolerância
    zero = {"id": "evt_0", "type": "invoice.paid", "livemode": False, "data": {"object": {"amount_paid": 0}}}
    assert normalize_event(zero) is None  # fatura de R$ 0 do início do teste não é pagamento
    paid = {"id": "evt_2", "type": "invoice.paid", "livemode": True, "data": {"object": {"id": "in_1", "amount_paid": 6990, "currency": "brl", "customer": "cus_1",
            "subscription": "sub_1", "lines": {"data": [{"period": {"start": 1767225600, "end": 1769904000}}]}}}}
    ev = normalize_event(paid)
    assert ev.kind == "payment_succeeded" and ev.amount_cents == 6990 and ev.currency == "BRL" and not ev.is_test


def test_stripe_webhook_end_to_end_with_real_signature(client, monkeypatch):
    from adradar.config import get_settings
    from adradar.payments.stripe_provider import sign_payload
    s = get_settings()
    monkeypatch.setattr(s, "stripe_webhook_secret", "whsec_test")
    h, u = signup(client)
    ev = {"id": "evt_auth", "type": "checkout.session.completed", "livemode": False,
          "data": {"object": {"client_reference_id": u["org_id"], "customer": "cus_9", "subscription": "sub_9"}}}
    raw = json.dumps(ev).encode()
    bad = client.post("/api/webhooks/billing/stripe", content=raw, headers={"stripe-signature": "t=1,v1=00"})
    assert bad.status_code == 400
    ok = client.post("/api/webhooks/billing/stripe", content=raw, headers={"stripe-signature": sign_payload(raw, "whsec_test")})
    assert ok.status_code == 200
    dup = client.post("/api/webhooks/billing/stripe", content=raw, headers={"stripe-signature": sign_payload(raw, "whsec_test")})
    assert dup.json().get("duplicate") is True
    pay = {"id": "evt_pay", "type": "invoice.paid", "livemode": False, "data": {"object": {"id": "in_9", "amount_paid": 6990, "currency": "brl", "customer": "cus_9",
           "subscription": "sub_9", "lines": {"data": [{"period": {"start": int(time.time()), "end": int(time.time()) + 30 * 86400}}]}}}}
    raw = json.dumps(pay).encode()
    client.post("/api/webhooks/billing/stripe", content=raw, headers={"stripe-signature": sign_payload(raw, "whsec_test")})
    sub = client.get("/api/subscription", headers=h).json()
    assert sub["subscription"]["status"] == "active" and sub["payments"][0]["amount_cents"] == 6990 and sub["payments"][0]["is_test"] == 1


def test_stripe_checkout_request_shape(client, monkeypatch):
    """Sem chave real: valida a requisição enviada à API do Stripe com um cliente HTTP simulado."""
    from adradar.config import get_settings
    from adradar.payments.stripe_provider import StripeProvider
    from adradar.services import subscription
    s = get_settings()
    monkeypatch.setattr(s, "payment_provider", "stripe")
    for k, v in (("stripe_secret_key", "sk_test_123"), ("stripe_webhook_secret", "whsec_1"), ("stripe_price_id", "price_1")):
        monkeypatch.setattr(s, k, v)
    sent = {}

    class Resp:
        status_code = 200
        def json(self):
            return {"id": "cs_1", "url": "https://checkout.stripe.com/c/cs_1"}

    class Http:
        def post(self, url, data, headers, timeout):
            sent.update(url=url, data=data, headers=headers)
            return Resp()

    subscription.set_provider("stripe", StripeProvider(Http()))
    try:
        h, u = signup(client)
        r = client.post("/api/subscription/checkout", headers=h).json()
        assert r["url"].startswith("https://checkout.stripe.com") and not r["sandbox"]
        assert sent["data"]["mode"] == "subscription" and sent["data"]["line_items[0][price]"] == "price_1"
        assert "subscription_data[trial_end]" in sent["data"]  # nada cobrado antes do fim do teste
        assert "Idempotency-Key" in sent["headers"]
    finally:
        subscription.set_provider("stripe", StripeProvider())


def test_admin_mrr_excludes_trials_and_test_payments(client):
    from adradar.services import monitoring
    ha, _ = signup(client, email="admin@adradar.test")
    h, u = signup(client, email="b@b.com")
    r = client.post("/api/subscription/checkout", headers=h).json()
    client.post("/api/subscription/sandbox/confirm", headers=h, json={"session": r["session"], "outcome": "authorize"})
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    _db().execute("UPDATE subscriptions SET trial_end = ? WHERE org_id = ?", (past, u["org_id"]))
    monitoring.sandbox_renewals()
    m = client.get("/api/admin/metrics", headers=ha).json()
    assert m["trials_active"] == 1 and m["paid_active"] == 0 and m["paid_active_test_mode"] == 1 and m["mrr_cents"] == 0
    # assinatura real paga conta no MRR
    _db().execute("UPDATE subscriptions SET is_test = 0 WHERE org_id = ?", (u["org_id"],))
    assert client.get("/api/admin/metrics", headers=ha).json()["mrr_cents"] == 6990
    # preço brasileiro bloqueado
    r = client.post("/api/admin/plans", headers=ha, json={"code": "AD_RADAR_PRO", "name": "Plano BR", "price_cents": 100, "currency": "BRL", "country": "BR"})
    assert r.status_code == 409


def test_lgpd_export_and_delete(client):
    h, u = signup(client)
    client.post("/api/costs", headers=h, json={"kind": "product", "description": "Produto", "amount_cents": 1000, "day": "2026-11-01"})
    exp = client.get("/api/me/export", headers=h)
    assert exp.status_code == 200 and len(exp.json()["costs"]) == 1 and "password_hash" not in json.dumps(exp.json()["user"])
    assert client.post("/api/me/delete", headers=h, json={"password": "errada", "confirm": "EXCLUIR"}).status_code == 400
    assert client.post("/api/me/delete", headers=h, json={"password": "senhaForte1", "confirm": "EXCLUIR"}).status_code == 200
    assert _db().scalar("SELECT COUNT(*) FROM costs") == 0
    assert _db().scalar("SELECT email FROM users").endswith("@anon.invalid")
    assert client.post("/api/auth/login", json={"email": "ana@teste.com", "password": "senhaForte1"}).status_code == 401


def test_org_isolation(client):
    ha, _ = signup(client, email="a@a.com")
    hb, _ = signup(client, email="b@b.com")
    client.post("/api/costs", headers=ha, json={"kind": "product", "description": "Segredo A", "amount_cents": 1000, "day": "2026-11-01"})
    assert client.get("/api/costs", headers=hb).json()["items"] == []
    cid = client.get("/api/costs", headers=ha).json()["items"][0]["id"]
    client.delete(f"/api/costs/{cid}", headers=hb)
    assert len(client.get("/api/costs", headers=ha).json()["items"]) == 1


def test_security_headers_and_error_format(client):
    r = client.get("/")
    assert r.headers["x-frame-options"] == "DENY" and "content-security-policy" in r.headers
    r = client.post("/api/auth/login", content=b"{nao json", headers={"content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_json"

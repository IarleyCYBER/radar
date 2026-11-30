"""Stripe Billing (cartão e Pix Automático, conforme métodos habilitados no painel Stripe).

- Checkout em modo assinatura, com trial_end igual ao fim dos 7 dias: a autorização é explícita e nada é cobrado antes do fim do teste.
- Webhooks verificados pelo esquema Stripe-Signature (HMAC-SHA256, tolerância de 5 minutos).
- Chaves sk_test_ produzem pagamentos marcados como is_test e nunca entram na receita.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import datetime, timezone

import requests

from ..config import get_settings
from ..db import parse_dt
from .base import BillingEvent, CheckoutResult

API = "https://api.stripe.com/v1"


class StripeError(Exception):
    pass


def _ts_iso(ts: int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat().replace("+00:00", "Z")


def verify_signature(raw_body: bytes, header: str, secret: str, tolerance_s: int = 300, now: float | None = None) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
        ts = int(parts["t"])
        sigs = [v for k, v in (p.split("=", 1) for p in header.split(",") if "=" in p) if k == "v1"]
    except (KeyError, ValueError):
        return False
    if abs((now or time.time()) - ts) > tolerance_s:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, s) for s in sigs)


def sign_payload(raw_body: bytes, secret: str, ts: int | None = None) -> str:
    """Gera cabeçalho Stripe-Signature (usado nos testes automatizados)."""
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


class StripeProvider:
    code = "stripe"

    def __init__(self, session: requests.Session | None = None):
        self.http = session or requests.Session()

    def configured(self) -> bool:
        s = get_settings()
        return bool(s.stripe_secret_key and s.stripe_webhook_secret and s.stripe_price_id)

    @property
    def test_mode(self) -> bool:
        return (get_settings().stripe_secret_key or "").startswith("sk_test_")

    def _post(self, path: str, data: dict, idem: str | None = None) -> dict:
        s = get_settings()
        headers = {"Authorization": f"Bearer {s.stripe_secret_key}"}
        if idem:
            headers["Idempotency-Key"] = idem
        r = self.http.post(f"{API}{path}", data=data, headers=headers, timeout=20)
        body = r.json()
        if r.status_code >= 400:
            raise StripeError(body.get("error", {}).get("message", "Erro Stripe"))
        return body

    def create_checkout(self, org_id: str, email: str, subscription: dict, plan: dict) -> CheckoutResult:
        s = get_settings()
        data = {
            "mode": "subscription",
            "customer_email": email,
            "client_reference_id": org_id,
            "line_items[0][price]": plan.get("provider_price_id") or s.stripe_price_id,
            "line_items[0][quantity]": "1",
            "success_url": f"{s.public_base_url}/#/assinatura?checkout=ok",
            "cancel_url": f"{s.public_base_url}/#/assinatura?checkout=cancelado",
            "subscription_data[metadata][org_id]": org_id,
            "metadata[org_id]": org_id,
            "locale": "pt-BR",
        }
        trial_end = parse_dt(subscription.get("trial_end"))
        # Stripe exige trial_end pelo menos 48h no futuro; abaixo disso a cobrança começa no ato, e a tela avisa isso.
        if trial_end and trial_end.timestamp() - time.time() > 48 * 3600:
            data["subscription_data[trial_end]"] = str(int(trial_end.timestamp()))
        body = self._post("/checkout/sessions", data, idem=f"checkout-{org_id}-{subscription['id']}-{int(time.time() // 600)}")
        return CheckoutResult(url=body["url"], provider_ref=body["id"])

    def cancel(self, subscription: dict, immediately: bool) -> None:
        sid = subscription.get("provider_subscription_id")
        if not sid:
            return
        if immediately:
            s = get_settings()
            r = self.http.delete(f"{API}/subscriptions/{sid}", headers={"Authorization": f"Bearer {s.stripe_secret_key}"}, timeout=20)
            if r.status_code >= 400:
                raise StripeError(r.json().get("error", {}).get("message", "Erro Stripe"))
        else:
            self._post(f"/subscriptions/{sid}", {"cancel_at_period_end": "true"})

    def parse_webhook(self, raw_body: bytes, headers: dict) -> BillingEvent | None:
        s = get_settings()
        sig = headers.get("stripe-signature", "")
        if not s.stripe_webhook_secret or not verify_signature(raw_body, sig, s.stripe_webhook_secret):
            raise PermissionError("Assinatura do webhook Stripe inválida")
        ev = json.loads(raw_body)
        return normalize_event(ev)


def normalize_event(ev: dict) -> BillingEvent | None:
    t = ev.get("type", "")
    obj = ev.get("data", {}).get("object", {})
    base = dict(provider="stripe", event_id=ev["id"], raw_type=t, is_test=not ev.get("livemode", False))
    if t == "checkout.session.completed":
        return BillingEvent(kind="authorized", org_id=obj.get("client_reference_id") or obj.get("metadata", {}).get("org_id"),
                            provider_customer_id=obj.get("customer"), provider_subscription_id=obj.get("subscription"), **base)
    if t in ("invoice.paid", "invoice.payment_succeeded"):
        if (obj.get("amount_paid") or 0) <= 0:
            return None  # fatura de R$ 0 no início do teste: não é pagamento
        line = (obj.get("lines", {}).get("data") or [{}])[0]
        period = line.get("period", {})
        return BillingEvent(kind="payment_succeeded", org_id=(obj.get("subscription_details") or {}).get("metadata", {}).get("org_id"),
                            provider_customer_id=obj.get("customer"), provider_subscription_id=obj.get("subscription"),
                            payment_id=obj.get("id"), amount_cents=obj.get("amount_paid"), currency=(obj.get("currency") or "brl").upper(),
                            period_start=_ts_iso(period.get("start")), period_end=_ts_iso(period.get("end")), **base)
    if t == "invoice.payment_failed":
        return BillingEvent(kind="payment_failed", provider_customer_id=obj.get("customer"), provider_subscription_id=obj.get("subscription"),
                            payment_id=obj.get("id"), amount_cents=obj.get("amount_due"), currency=(obj.get("currency") or "brl").upper(), **base)
    if t == "customer.subscription.deleted":
        return BillingEvent(kind="canceled", provider_customer_id=obj.get("customer"), provider_subscription_id=obj.get("id"),
                            org_id=obj.get("metadata", {}).get("org_id"), **base)
    if t == "charge.refunded":
        return BillingEvent(kind="refunded", payment_id=obj.get("invoice"), amount_cents=obj.get("amount_refunded"), **base)
    if t == "payment_method.attached":
        card = obj.get("card") or {}
        return BillingEvent(kind="payment_method", provider_customer_id=obj.get("customer"), card_brand=card.get("brand") or obj.get("type"),
                            card_last4=card.get("last4"), **base)
    return None

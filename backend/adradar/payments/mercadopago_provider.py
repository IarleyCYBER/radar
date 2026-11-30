"""Mercado Pago — Assinaturas (API /preapproval), conta recebedora do PROPRIETÁRIO do ZEUS.

Fluxo:
1. Cliente clica em "Contratar". O backend cria uma assinatura SEM plano associado (status pending) com
   external_reference = org_id, valor R$ 69,90/mês e start_date = fim do teste grátis (nada é cobrado antes).
2. O cliente é redirecionado ao init_point (checkout do Mercado Pago) e AUTORIZA a cobrança recorrente.
3. O Mercado Pago envia webhooks (subscription_preapproval, subscription_authorized_payment, payment).
4. O backend valida a assinatura HMAC (x-signature) e, em seguida, CONSULTA o recurso na API do Mercado Pago.
   Nenhuma liberação é feita com base no corpo da notificação ou no retorno do navegador.

Meios de pagamento: os habilitados pelo Mercado Pago para Assinaturas na conta do vendedor (cartão e saldo em conta;
Pix em assinaturas depende da disponibilidade na conta — ver docs/MERCADO_PAGO.md). Pix avulso NÃO é tratado como recorrência.
Credenciais somente no backend (MP_ACCESS_TOKEN, MP_WEBHOOK_SECRET). Token TEST-... = sandbox (is_test).
"""
from __future__ import annotations

import hashlib
import hmac
import time
from datetime import datetime, timedelta, timezone

import requests

from ..config import get_settings
from ..db import parse_dt, to_iso
from .base import BillingEvent, CheckoutResult

API = "https://api.mercadopago.com"
SIGNATURE_TOLERANCE_S = 600


class MercadoPagoError(Exception):
    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status, self.retryable = status, retryable


def build_manifest(data_id: str, request_id: str, ts: str) -> str:
    """Modelo oficial: id:[data.id_url];request-id:[x-request-id_header];ts:[ts_header];  (partes ausentes são omitidas)."""
    parts = []
    if data_id:
        parts.append(f"id:{data_id.lower() if data_id.isalnum() else data_id};")
    if request_id:
        parts.append(f"request-id:{request_id};")
    parts.append(f"ts:{ts};")
    return "".join(parts)


def verify_signature(x_signature: str, x_request_id: str, data_id: str, secret: str, now: float | None = None) -> bool:
    try:
        kv = dict(p.strip().split("=", 1) for p in (x_signature or "").split(",") if "=" in p)
        ts, v1 = kv["ts"], kv["v1"]
    except (KeyError, ValueError):
        return False
    expected = hmac.new(secret.encode(), build_manifest(data_id, x_request_id, ts).encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, v1):
        return False
    try:  # proteção contra repetição: ts pode vir em segundos ou milissegundos
        t = int(ts)
        t = t / 1000 if t > 10**11 else t
        return abs((now or time.time()) - t) <= SIGNATURE_TOLERANCE_S
    except ValueError:
        return False


def sign(data_id: str, request_id: str, secret: str, ts: int | None = None) -> str:
    """Gera x-signature no formato do Mercado Pago (usado nos testes automatizados)."""
    ts = ts or int(time.time())
    v1 = hmac.new(secret.encode(), build_manifest(data_id, request_id, str(ts)).encode(), hashlib.sha256).hexdigest()
    return f"ts={ts},v1={v1}"


class MercadoPagoProvider:
    code = "mercadopago"

    def __init__(self, session: requests.Session | None = None):
        self.http = session or requests.Session()

    def configured(self) -> bool:
        s = get_settings()
        return bool(s.mp_access_token and s.mp_webhook_secret)

    @property
    def test_mode(self) -> bool:
        return (get_settings().mp_access_token or "").startswith("TEST-")

    def _req(self, method: str, path: str, json: dict | None = None, idem: str | None = None) -> dict:
        s = get_settings()
        headers = {"Authorization": f"Bearer {s.mp_access_token}", "Content-Type": "application/json"}
        if idem:
            headers["X-Idempotency-Key"] = idem
        delay = 1.0
        for attempt in range(3):  # retry controlado com backoff exponencial para 429/5xx
            r = self.http.request(method, f"{API}{path}", json=json, headers=headers, timeout=20)
            if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                ra = r.headers.get("Retry-After") if hasattr(r, "headers") and r.headers else None
                time.sleep(min(float(ra) if ra and str(ra).isdigit() else delay, 8))
                delay *= 2
                continue
            body = r.json() if r.content else {}
            if r.status_code >= 400:
                raise MercadoPagoError(body.get("message") or f"Erro Mercado Pago HTTP {r.status_code}", r.status_code, r.status_code in (429, 500, 502, 503, 504))
            return body
        raise MercadoPagoError("Mercado Pago indisponível após novas tentativas", retryable=True)

    def create_checkout(self, org_id: str, email: str, subscription: dict, plan: dict) -> CheckoutResult:
        s = get_settings()
        now = datetime.now(timezone.utc)
        trial_end = parse_dt(subscription.get("trial_end"))
        start = trial_end if trial_end and trial_end - now > timedelta(hours=1) else now + timedelta(minutes=5)
        body = {
            "reason": f"{plan['name']} — assinatura mensal",
            "external_reference": org_id,
            "payer_email": email,
            "back_url": f"{s.public_base_url}/#/assinatura?checkout=ok",
            "status": "pending",
            "auto_recurring": {"frequency": 1, "frequency_type": "months", "start_date": start.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
                               "transaction_amount": round(plan["price_cents"] / 100, 2), "currency_id": plan["currency"]},
        }
        res = self._req("POST", "/preapproval", body, idem=f"zeus-{org_id}-{subscription['id']}-{int(time.time() // 600)}")
        url = res.get("sandbox_init_point") if self.test_mode and res.get("sandbox_init_point") else res["init_point"]
        return CheckoutResult(url=url, provider_ref=res["id"])

    def cancel(self, subscription: dict, immediately: bool) -> None:
        """No Mercado Pago o cancelamento encerra cobranças futuras; o acesso local segue até o fim do período/teste."""
        sid = subscription.get("provider_subscription_id")
        if sid:
            self._req("PUT", f"/preapproval/{sid}", {"status": "cancelled"})

    # --------- Webhooks ---------
    def parse_webhook(self, raw_body: bytes, headers: dict, query: dict | None = None) -> BillingEvent | None:
        import json as _json
        s = get_settings()
        query = query or {}
        body = _json.loads(raw_body or b"{}")
        data_id = str(query.get("data.id") or (body.get("data") or {}).get("id") or query.get("id") or "")
        topic = query.get("type") or query.get("topic") or body.get("type") or body.get("topic") or ""
        if not s.mp_webhook_secret or not verify_signature(headers.get("x-signature", ""), headers.get("x-request-id", ""), data_id, s.mp_webhook_secret):
            raise PermissionError("Assinatura do webhook Mercado Pago inválida")
        if not data_id:
            return None
        return self.resolve(topic, data_id, live_mode=body.get("live_mode"))

    def resolve(self, topic: str, data_id: str, live_mode=None) -> BillingEvent | None:
        """Consulta o recurso na API (fonte da verdade) e converte em evento interno."""
        is_test = self.test_mode or live_mode is False
        if topic in ("subscription_preapproval", "preapproval"):
            p = self._req("GET", f"/preapproval/{data_id}")
            st = p.get("status")
            base = dict(provider="mercadopago", org_id=p.get("external_reference"), provider_customer_id=str(p.get("payer_id") or ""),
                        provider_subscription_id=p["id"], is_test=is_test, raw_type=f"preapproval.{st}", event_id=f"preapproval:{p['id']}:{st}")
            if st == "authorized":
                return BillingEvent(kind="authorized", card_brand=p.get("payment_method_id"), card_last4=None, **base)
            if st == "cancelled":
                return BillingEvent(kind="canceled", **base)
            if st == "paused":
                return BillingEvent(kind="payment_failed", amount_cents=None, **base)
            return None  # pending: cliente ainda não autorizou
        if topic in ("subscription_authorized_payment", "authorized_payment"):
            a = self._req("GET", f"/authorized_payments/{data_id}")
            pay = a.get("payment") or {}
            pst, st = pay.get("status"), a.get("status")
            pre = self._req("GET", f"/preapproval/{a['preapproval_id']}") if a.get("preapproval_id") else {}
            base = dict(provider="mercadopago", org_id=pre.get("external_reference"), provider_subscription_id=a.get("preapproval_id"),
                        payment_id=str(a["id"]), amount_cents=int(round(float(a.get("transaction_amount") or 0) * 100)), currency=a.get("currency_id") or "BRL",
                        is_test=is_test, raw_type=f"authorized_payment.{st}.{pst}", event_id=f"authorized_payment:{a['id']}:{st}:{pst}")
            if pst == "approved":
                start = parse_dt(a.get("debit_date") or a.get("date_created")) or datetime.now(timezone.utc)
                return BillingEvent(kind="payment_succeeded", period_start=to_iso(start), period_end=to_iso(start + timedelta(days=30)),
                                    card_brand=pre.get("payment_method_id"), **base)
            if st in ("recycling", "cancelled") or pst in ("rejected", "cancelled"):
                return BillingEvent(kind="payment_failed", **base)
            return None
        if topic == "payment":
            p = self._req("GET", f"/v1/payments/{data_id}")
            if p.get("status") in ("refunded", "charged_back"):
                return BillingEvent(provider="mercadopago", kind="refunded", payment_id=str(((p.get("metadata") or {}).get("authorized_payment_id")) or p["id"]),
                                    amount_cents=int(round(float(p.get("transaction_amount_refunded") or p.get("transaction_amount") or 0) * 100)),
                                    is_test=is_test, raw_type=f"payment.{p['status']}", event_id=f"payment:{p['id']}:{p['status']}")
            return None
        return None

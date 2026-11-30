"""Provedor SANDBOX local — exclusivamente para desenvolvimento e testes automatizados.

Desativado automaticamente quando ADRADAR_ENV=production. Todo pagamento gerado aqui é is_test=1,
aparece como "TESTE" na interface e nunca é contabilizado como receita.
"""
from __future__ import annotations

import hashlib
import hmac
import json

from ..config import get_settings
from ..db import new_id
from .base import BillingEvent, CheckoutResult


def _secret() -> str:
    return "sandbox-" + get_settings().jwt_secret[:16]


def sign(raw: bytes) -> str:
    return hmac.new(_secret().encode(), raw, hashlib.sha256).hexdigest()


class SandboxProvider:
    code = "sandbox"

    def configured(self) -> bool:
        return get_settings().allow_sandbox_payments

    def create_checkout(self, org_id: str, email: str, subscription: dict, plan: dict) -> CheckoutResult:
        ref = new_id("sbx_cs_")
        return CheckoutResult(url=f"/#/sandbox-checkout?session={ref}", provider_ref=ref)

    def cancel(self, subscription: dict, immediately: bool) -> None:
        return None

    def parse_webhook(self, raw_body: bytes, headers: dict) -> BillingEvent | None:
        if not self.configured():
            raise PermissionError("Sandbox desativado neste ambiente")
        if not hmac.compare_digest(sign(raw_body), headers.get("x-sandbox-signature", "")):
            raise PermissionError("Assinatura sandbox inválida")
        d = json.loads(raw_body)
        d.pop("provider", None)
        d.pop("is_test", None)
        return BillingEvent(provider="sandbox", is_test=True, **d)

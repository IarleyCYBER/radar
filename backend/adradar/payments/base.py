"""Interface de provedores de pagamento. Os eventos dos provedores são convertidos em eventos internos normalizados."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class CheckoutResult:
    url: str
    provider_ref: str


@dataclass
class BillingEvent:
    """Evento normalizado. kind: authorized | payment_succeeded | payment_failed | canceled | refunded"""
    provider: str
    event_id: str
    kind: str
    org_id: str | None = None
    provider_customer_id: str | None = None
    provider_subscription_id: str | None = None
    payment_id: str | None = None
    amount_cents: int | None = None
    currency: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    card_brand: str | None = None
    card_last4: str | None = None
    is_test: bool = False
    raw_type: str = ""
    extra: dict = field(default_factory=dict)


class PaymentProvider(Protocol):
    code: str

    def configured(self) -> bool: ...
    def create_checkout(self, org_id: str, email: str, subscription: dict, plan: dict) -> CheckoutResult: ...
    def cancel(self, subscription: dict, immediately: bool) -> None: ...
    def parse_webhook(self, raw_body: bytes, headers: dict) -> BillingEvent | None: ...

"""Normalizadores de webhooks de checkout.

Status de cada conector (honesto): a verificação de assinatura e a conversão de payload foram implementadas
segundo a documentação pública de cada plataforma e testadas com payloads de exemplo construídos localmente.
NENHUM foi testado com conta real — a integração só deve ser marcada como concluída após o teste com a conta do cliente.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse


@dataclass
class NormalizedOrder:
    external_id: str
    status: str  # pending | paid | refunded | chargeback | canceled
    gross_cents: int
    currency: str = "BRL"
    fees_cents: int = 0
    commission_cents: int = 0
    tax_cents: int = 0
    product_ref: str | None = None
    customer_email: str | None = None
    click_id: str | None = None
    visitor_id: str | None = None
    utm: dict = field(default_factory=dict)
    ordered_at: str | None = None
    paid_at: str | None = None
    refunded_at: str | None = None
    refund_cents: int = 0
    event_id: str | None = None


class SignatureError(Exception):
    pass


def cents(v) -> int:
    if v is None or v == "":
        return 0
    if isinstance(v, int):
        return v * 100
    if isinstance(v, float):
        return int(round(v * 100))
    s = str(v).strip().replace("R$", "").replace(" ", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    return int(round(float(s) * 100))


def _iso(v) -> str | None:
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        ts = v / 1000 if v > 10**11 else v
        return datetime.fromtimestamp(ts, tz=timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    s = str(v).strip().replace(" ", "T")
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone(timedelta(hours=-3)))  # plataformas BR enviam horário de Brasília
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


_CLICK_RE = re.compile(r"adr_[A-Za-z0-9]{6,64}")


def _click_from(*vals) -> str | None:
    """Convenção ZEUS RADAR: o link rastreado injeta o click id ('adr_<hex>') em src/sck/utm_term/metadados."""
    for v in vals:
        if isinstance(v, str):
            m = _CLICK_RE.search(v)
            if m:
                return m.group(0)
    return None


# ---------------- Hotmart ----------------
HOTMART_STATUS = {"PURCHASE_APPROVED": "paid", "PURCHASE_COMPLETE": "paid", "PURCHASE_REFUNDED": "refunded", "PURCHASE_CHARGEBACK": "chargeback",
                  "PURCHASE_CANCELED": "canceled", "PURCHASE_BILLET_PRINTED": "pending", "PURCHASE_DELAYED": "pending", "PURCHASE_PROTEST": "pending",
                  "PURCHASE_EXPIRED": "canceled"}


def hotmart(payload: dict, headers: dict, secret: str, query: dict) -> NormalizedOrder | None:
    if not hmac.compare_digest(headers.get("x-hotmart-hottok", ""), secret):
        raise SignatureError("Hottok inválido")
    ev = payload.get("event")
    status = HOTMART_STATUS.get(ev)
    if not status:
        return None
    d = payload.get("data", {})
    pur = d.get("purchase", {})
    origin = pur.get("origin", {}) or {}
    comms = d.get("commissions") or []
    fees = sum(cents(c.get("value")) for c in comms if c.get("source") == "MARKETPLACE")
    others = sum(cents(c.get("value")) for c in comms if c.get("source") in ("AFFILIATE", "COPRODUCER"))
    gross = cents((pur.get("price") or {}).get("value"))
    return NormalizedOrder(
        external_id=pur.get("transaction") or payload.get("id"), status=status, gross_cents=gross,
        currency=(pur.get("price") or {}).get("currency_value", "BRL"), fees_cents=fees, commission_cents=others,
        product_ref=str((d.get("product") or {}).get("id") or ""), customer_email=(d.get("buyer") or {}).get("email"),
        click_id=_click_from(origin.get("sck"), origin.get("src"), origin.get("xcod")),
        utm={"utm_source": origin.get("src"), "utm_content": origin.get("sck")},
        ordered_at=_iso(pur.get("order_date")) or _iso(payload.get("creation_date")), paid_at=_iso(pur.get("approved_date")) if status == "paid" else None,
        refunded_at=_iso(payload.get("creation_date")) if status in ("refunded", "chargeback") else None,
        refund_cents=gross if status in ("refunded", "chargeback") else 0, event_id=payload.get("id"),
    )


# ---------------- Kiwify ----------------
KIWIFY_STATUS = {"paid": "paid", "approved": "paid", "refunded": "refunded", "chargedback": "chargeback", "waiting_payment": "pending",
                 "refused": "canceled", "canceled": "canceled"}


def kiwify(payload: dict, headers: dict, secret: str, query: dict, raw: bytes = b"") -> NormalizedOrder | None:
    sig = query.get("signature", "")
    expected = hmac.new(secret.encode(), raw, hashlib.sha1).hexdigest()
    if not sig or not hmac.compare_digest(sig, expected):
        raise SignatureError("Assinatura Kiwify inválida")
    status = KIWIFY_STATUS.get(payload.get("order_status"))
    if not status:
        return None
    c = payload.get("Commissions") or {}
    tp = payload.get("TrackingParameters") or {}
    gross = int(c.get("charge_amount") or 0)  # Kiwify envia valores em centavos
    return NormalizedOrder(
        external_id=payload["order_id"], status=status, gross_cents=gross, currency=c.get("currency", "BRL"),
        fees_cents=int(c.get("kiwify_fee") or 0), commission_cents=max(0, gross - int(c.get("kiwify_fee") or 0) - int(c.get("my_commission") or gross)),
        product_ref=(payload.get("Product") or {}).get("product_id"), customer_email=(payload.get("Customer") or {}).get("email"),
        click_id=_click_from(tp.get("sck"), tp.get("src"), tp.get("utm_term")),
        utm={k: tp.get(k) for k in ("utm_source", "utm_campaign", "utm_content")},
        ordered_at=_iso(payload.get("created_at")), paid_at=_iso(payload.get("approved_date")) if status == "paid" else None,
        refunded_at=_iso(payload.get("refunded_at") or payload.get("updated_at")) if status in ("refunded", "chargeback") else None,
        refund_cents=gross if status in ("refunded", "chargeback") else 0, event_id=f"{payload['order_id']}:{payload.get('order_status')}",
    )


# ---------------- Eduzz ----------------
EDUZZ_STATUS = {"paid": "paid", "refunded": "refunded", "chargeback": "chargeback", "open": "pending", "waiting_refund": "paid", "canceled": "canceled", "expired": "canceled"}


def eduzz(payload: dict, headers: dict, secret: str, query: dict, raw: bytes = b"") -> NormalizedOrder | None:
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(headers.get("x-signature", ""), expected):
        raise SignatureError("Assinatura Eduzz inválida")
    d = payload.get("data", {})
    status = EDUZZ_STATUS.get(d.get("status"))
    if not status:
        return None
    utm = d.get("utm") or {}
    gross = cents((d.get("paid") or d.get("price") or {}).get("value"))
    return NormalizedOrder(
        external_id=str(d.get("id")), status=status, gross_cents=gross, currency=(d.get("paid") or {}).get("currency", "BRL"),
        product_ref=str(((d.get("items") or [{}])[0]).get("productId") or ""), customer_email=(d.get("buyer") or {}).get("email"),
        click_id=_click_from(utm.get("term"), utm.get("content")),
        utm={"utm_source": utm.get("source"), "utm_campaign": utm.get("campaign"), "utm_content": utm.get("content")},
        ordered_at=_iso(d.get("createdAt")), paid_at=_iso(d.get("paidAt")) if status == "paid" else None,
        refunded_at=_iso(d.get("refundedAt") or payload.get("sentDate")) if status in ("refunded", "chargeback") else None,
        refund_cents=gross if status in ("refunded", "chargeback") else 0, event_id=payload.get("id"),
    )


# ---------------- Monetizze ----------------
MONETIZZE_STATUS = {"Finalizada": "paid", "Completa": "paid", "Aguardando pagamento": "pending", "Cancelada": "canceled", "Devolvida": "refunded", "Bloqueada": "chargeback"}


def monetizze(payload: dict, headers: dict, secret: str, query: dict) -> NormalizedOrder | None:
    if not hmac.compare_digest(str(payload.get("chave_unica", "")), secret):
        raise SignatureError("Chave única Monetizze inválida")
    v = payload.get("venda", {})
    status = MONETIZZE_STATUS.get(v.get("status"))
    if not status:
        return None
    gross = cents(v.get("valor"))
    return NormalizedOrder(
        external_id=str(v.get("codigo")), status=status, gross_cents=gross,
        product_ref=str((payload.get("produto") or {}).get("codigo") or ""), customer_email=(payload.get("comprador") or {}).get("email"),
        click_id=_click_from(v.get("src"), v.get("utm_term")),
        utm={"utm_source": v.get("utm_source"), "utm_campaign": v.get("utm_campaign"), "utm_content": v.get("utm_content")},
        ordered_at=_iso(v.get("dataInicio")), paid_at=_iso(v.get("dataFinalizada")) if status == "paid" else None,
        refunded_at=_iso(v.get("dataFinalizada")) if status in ("refunded", "chargeback") else None,
        refund_cents=gross if status in ("refunded", "chargeback") else 0, event_id=f"{v.get('codigo')}:{v.get('status')}",
    )


# ---------------- Stripe (vendas do próprio usuário) ----------------
def stripe_checkout(payload: dict, headers: dict, secret: str, query: dict, raw: bytes = b"") -> NormalizedOrder | None:
    from ..payments.stripe_provider import verify_signature
    if not verify_signature(raw, headers.get("stripe-signature", ""), secret):
        raise SignatureError("Assinatura Stripe inválida")
    t = payload.get("type")
    o = payload.get("data", {}).get("object", {})
    md = o.get("metadata") or {}
    if t == "checkout.session.completed" and o.get("payment_status") == "paid":
        return NormalizedOrder(external_id=o.get("payment_intent") or o["id"], status="paid", gross_cents=int(o.get("amount_total") or 0),
                               currency=(o.get("currency") or "brl").upper(), tax_cents=int((o.get("total_details") or {}).get("amount_tax") or 0),
                               customer_email=(o.get("customer_details") or {}).get("email"), click_id=_click_from(o.get("client_reference_id"), md.get("adr_click")),
                               utm={k: md.get(k) for k in ("utm_source", "utm_campaign", "utm_content")},
                               ordered_at=_iso(o.get("created")), paid_at=_iso(o.get("created")), event_id=payload.get("id"))
    if t in ("charge.refunded", "charge.dispute.created"):
        st = "refunded" if t == "charge.refunded" else "chargeback"
        amt = int(o.get("amount_refunded") or o.get("amount") or 0)
        return NormalizedOrder(external_id=o.get("payment_intent") or o["id"], status=st, gross_cents=int(o.get("amount") or amt),
                               currency=(o.get("currency") or "brl").upper(), refund_cents=amt, refunded_at=_iso(payload.get("created")),
                               ordered_at=_iso(o.get("created")), event_id=payload.get("id"))
    return None


# ---------------- Shopify ----------------
def _hmac_b64(secret: str, raw: bytes) -> str:
    return base64.b64encode(hmac.new(secret.encode(), raw, hashlib.sha256).digest()).decode()


def shopify(payload: dict, headers: dict, secret: str, query: dict, raw: bytes = b"") -> NormalizedOrder | None:
    if not hmac.compare_digest(headers.get("x-shopify-hmac-sha256", ""), _hmac_b64(secret, raw)):
        raise SignatureError("HMAC Shopify inválido")
    fs = payload.get("financial_status")
    status = {"paid": "paid", "partially_refunded": "paid", "refunded": "refunded", "pending": "pending", "authorized": "pending", "voided": "canceled"}.get(fs)
    if not status:
        return None
    land = payload.get("landing_site") or ""
    qs = {k: v[0] for k, v in parse_qs(urlparse(land).query).items()}
    notes = {n.get("name"): n.get("value") for n in payload.get("note_attributes") or []}
    gross = cents(payload.get("total_price"))
    refunded = sum(cents(t.get("amount")) for r in payload.get("refunds") or [] for t in r.get("transactions") or [])
    return NormalizedOrder(
        external_id=str(payload["id"]), status=status, gross_cents=gross, currency=payload.get("currency", "BRL"),
        tax_cents=cents(payload.get("total_tax")), customer_email=payload.get("email"),
        click_id=_click_from(notes.get("adr_click"), qs.get("adr_click"), qs.get("utm_term")), visitor_id=notes.get("adr_visitor"),
        utm={k: qs.get(k) for k in ("utm_source", "utm_campaign", "utm_content")},
        ordered_at=_iso(payload.get("created_at")), paid_at=_iso(payload.get("processed_at")) if status == "paid" else None,
        refunded_at=_iso(payload.get("updated_at")) if refunded else None, refund_cents=refunded or (gross if status == "refunded" else 0),
        event_id=headers.get("x-shopify-webhook-id") or f"{payload['id']}:{fs}:{payload.get('updated_at')}",
    )


# ---------------- WooCommerce ----------------
def woocommerce(payload: dict, headers: dict, secret: str, query: dict, raw: bytes = b"") -> NormalizedOrder | None:
    if not hmac.compare_digest(headers.get("x-wc-webhook-signature", ""), _hmac_b64(secret, raw)):
        raise SignatureError("Assinatura WooCommerce inválida")
    st = payload.get("status")
    status = {"processing": "paid", "completed": "paid", "refunded": "refunded", "pending": "pending", "on-hold": "pending",
              "cancelled": "canceled", "failed": "canceled"}.get(st)
    if not status:
        return None
    meta = {m.get("key"): m.get("value") for m in payload.get("meta_data") or []}
    gross = cents(payload.get("total"))
    return NormalizedOrder(
        external_id=str(payload["id"]), status=status, gross_cents=gross, currency=payload.get("currency", "BRL"),
        tax_cents=cents(payload.get("total_tax")), customer_email=(payload.get("billing") or {}).get("email"),
        click_id=_click_from(meta.get("adr_click"), meta.get("utm_term")), visitor_id=meta.get("adr_visitor"),
        utm={k: meta.get(k) for k in ("utm_source", "utm_campaign", "utm_content")},
        ordered_at=_iso((payload.get("date_created_gmt") or "") + "Z" if payload.get("date_created_gmt") else None),
        paid_at=_iso((payload.get("date_paid_gmt") or "") + "Z") if payload.get("date_paid_gmt") and status == "paid" else None,
        refunded_at=_iso((payload.get("date_modified_gmt") or "") + "Z") if status == "refunded" and payload.get("date_modified_gmt") else None,
        refund_cents=gross if status == "refunded" else 0,
        event_id=headers.get("x-wc-webhook-delivery-id") or f"{payload['id']}:{st}:{payload.get('date_modified_gmt')}",
    )


def event_type(platform: str, payload: dict, headers: dict) -> str:
    """Tipo de evento informado pela plataforma (para o registro de eventos, inclusive os ignorados)."""
    if platform == "hotmart":
        return str(payload.get("event") or "")
    if platform == "kiwify":
        return str(payload.get("webhook_event_type") or payload.get("order_status") or "")
    if platform == "eduzz":
        return str(payload.get("event") or (payload.get("data") or {}).get("status") or "")
    if platform == "monetizze":
        return str((payload.get("venda") or {}).get("status") or payload.get("tipoEvento") or "")
    if platform == "stripe_checkout":
        return str(payload.get("type") or "")
    if platform == "shopify":
        return str(headers.get("x-shopify-topic") or payload.get("financial_status") or "")
    if platform == "woocommerce":
        return str(headers.get("x-wc-webhook-topic") or payload.get("status") or "")
    return ""


SUBSCRIPTION_EVENTS = {
    # eventos de assinatura dos CLIENTES do usuário (não alteram receita; renovações chegam como novos pedidos pagos)
    "hotmart": {"SUBSCRIPTION_CANCELLATION": "assinatura_cancelada", "SWITCH_PLAN": "assinatura_alterada", "UPDATE_SUBSCRIPTION_CHARGE_DATE": "assinatura_alterada"},
    "kiwify": {"subscription_canceled": "assinatura_cancelada", "subscription_renewed": "assinatura_renovada", "subscription_late": "assinatura_atrasada"},
    "stripe_checkout": {"customer.subscription.created": "assinatura_criada", "customer.subscription.deleted": "assinatura_cancelada",
                        "customer.subscription.updated": "assinatura_alterada", "invoice.paid": "assinatura_renovada"},
}


NORMALIZERS = {"hotmart": hotmart, "kiwify": kiwify, "eduzz": eduzz, "monetizze": monetizze, "stripe_checkout": stripe_checkout, "shopify": shopify, "woocommerce": woocommerce}
NEEDS_RAW = {"kiwify", "eduzz", "stripe_checkout", "shopify", "woocommerce"}
FORM_ENCODED = {"monetizze"}

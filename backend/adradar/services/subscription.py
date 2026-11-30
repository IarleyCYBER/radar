"""Ciclo de vida da assinatura ZEUS RADAR PRO (R$ 69,90/mês, 7 dias grátis).

Estados: trialing -> (autorização explícita) trialing+billing_authorized -> active -> past_due -> canceled/expired.
Regras:
- Teste de 7 dias sem cartão. Sem autorização de pagamento, o teste termina em 'expired' e nada é cobrado.
- Cobrança só acontece pelo provedor, após checkout em que o usuário autoriza expressamente.
- Cancelamento durante o teste: acesso até o fim do teste, sem cobrança posterior.
- Cancelamento com plano pago: acesso até o fim do período já pago.
- Webhooks idempotentes (UNIQUE provider+event_id) e pagamentos únicos (UNIQUE provider+payment_id).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from .. import db
from ..config import get_settings
from ..http import ApiError
from ..payments.base import BillingEvent
from ..payments.sandbox_provider import SandboxProvider
from ..payments.mercadopago_provider import MercadoPagoProvider
from ..payments.stripe_provider import StripeProvider

GRACE_DAYS_PAST_DUE = 3

_providers = {"mercadopago": MercadoPagoProvider(), "stripe": StripeProvider(), "sandbox": SandboxProvider()}


def provider(code: str | None = None):
    code = code or get_settings().payment_provider
    p = _providers.get(code)
    if not p:
        raise ApiError(500, "provider_unknown", f"Provedor de pagamento desconhecido: {code}")
    return p


def set_provider(code: str, impl) -> None:
    _providers[code] = impl


def active_provider():
    """Stripe quando configurado; sandbox apenas fora de produção."""
    s = get_settings()
    p = provider(s.payment_provider)
    if p.configured():
        return p
    sb = _providers["sandbox"]
    if sb.configured():
        return sb
    return None


def plan() -> dict:
    return db.one("SELECT * FROM plans WHERE code = 'AD_RADAR_PRO' AND country = 'BR' AND active = 1")


def start_trial(org_id: str) -> dict:
    p = plan()
    now = datetime.now(timezone.utc)
    sub = {
        "id": db.new_id("sub_"), "org_id": org_id, "plan_id": p["id"], "status": "trialing",
        "trial_start": db.to_iso(now), "trial_end": db.to_iso(now + timedelta(days=p["trial_days"])),
        "cancel_at_period_end": 0, "is_test": 0, "created_at": db.now_iso(), "updated_at": db.now_iso(),
    }
    db.insert("subscriptions", sub)
    return sub


def current(org_id: str) -> dict | None:
    return db.one("SELECT * FROM subscriptions WHERE org_id = ? ORDER BY created_at DESC LIMIT 1", (org_id,))


def refresh_status(sub: dict, now: datetime | None = None) -> dict:
    """Aplica transições por tempo (fim de teste, fim de período)."""
    now = now or datetime.now(timezone.utc)
    st = sub["status"]
    new = st
    trial_end = db.parse_dt(sub["trial_end"])
    period_end = db.parse_dt(sub["current_period_end"])
    if st == "trialing" and trial_end and now >= trial_end:
        if sub["cancel_at_period_end"]:
            new = "canceled"
        elif sub["billing_authorized_at"]:
            new = "past_due"  # aguardando confirmação do primeiro pagamento pelo webhook
        else:
            new = "expired"
    elif st == "active" and period_end and now >= period_end:
        new = "canceled" if sub["cancel_at_period_end"] else "past_due"
    elif st == "past_due":
        ref = period_end or trial_end
        if ref and now >= ref + timedelta(days=GRACE_DAYS_PAST_DUE):
            new = "canceled" if sub["cancel_at_period_end"] else "unpaid"
    if new != st:
        db.update("subscriptions", {"id": sub["id"]}, {"status": new, "updated_at": db.now_iso()})
        sub = {**sub, "status": new}
    return sub


def access_state(org_id: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    sub = current(org_id)
    if not sub:
        return {"has_access": False, "status": "none", "message": "Nenhuma assinatura encontrada."}
    sub = refresh_status(sub, now)
    st = sub["status"]
    if st == "trialing":
        return {"has_access": True, "status": st, "message": "Período de teste ativo."}
    if st == "active":
        return {"has_access": True, "status": st, "message": "Assinatura ativa."}
    if st == "past_due":
        return {"has_access": True, "status": st, "message": "Pagamento pendente. Atualize a forma de pagamento para não perder o acesso."}
    if st == "expired":
        return {"has_access": False, "status": st, "message": "Seu período de teste terminou. Nenhuma cobrança foi feita."}
    if st == "incomplete":
        return {"has_access": False, "status": st, "message": "Aguardando a confirmação do pagamento da assinatura."}
    if st == "unpaid":
        return {"has_access": False, "status": st, "message": "Não conseguimos confirmar o pagamento da assinatura."}
    return {"has_access": False, "status": st, "message": "Sua assinatura foi cancelada."}


def summary(org_id: str) -> dict:
    sub = current(org_id)
    p = plan()
    if not sub:
        return {"subscription": None}
    sub = refresh_status(sub)
    now = datetime.now(timezone.utc)
    trial_end = db.parse_dt(sub["trial_end"])
    days_left = max(0, (trial_end - now).days + (1 if (trial_end - now).seconds > 0 else 0)) if trial_end and sub["status"] == "trialing" else 0
    if sub["status"] == "trialing":
        next_charge = sub["trial_end"] if sub["billing_authorized_at"] and not sub["cancel_at_period_end"] else None
    elif sub["status"] == "active" and not sub["cancel_at_period_end"]:
        next_charge = sub["current_period_end"]
    else:
        next_charge = None
    pays = db.rows("SELECT id, provider, amount_cents, currency, status, is_test, paid_at, period_start, period_end, created_at FROM payments WHERE org_id = ? ORDER BY created_at DESC", (org_id,))
    prov = active_provider()
    return {
        "plan": {"name": p["name"], "price_cents": p["price_cents"], "currency": p["currency"], "interval": p["billing_interval"], "trial_days": p["trial_days"]},
        "subscription": {
            "status": sub["status"], "trial_start": sub["trial_start"], "trial_end": sub["trial_end"], "trial_days_left": days_left,
            "current_period_end": sub["current_period_end"], "cancel_at_period_end": bool(sub["cancel_at_period_end"]),
            "canceled_at": sub["canceled_at"], "billing_authorized": bool(sub["billing_authorized_at"]),
            "next_charge_at": next_charge, "next_charge_cents": p["price_cents"] if next_charge else None,
            "payment_method": ({"brand": sub["payment_method_brand"], "last4": sub["payment_method_last4"]} if sub["payment_method_brand"] else None),
            "provider": sub["provider"], "is_test": bool(sub["is_test"]),
        },
        "access": access_state(org_id),
        "payments": pays,
        "checkout_available": prov is not None,
        "checkout_provider": prov.code if prov else None,
        "checkout_is_sandbox": bool(prov and prov.code == "sandbox"),
    }


def start_checkout(org_id: str, email: str) -> dict:
    sub = refresh_status(current(org_id))
    if sub["status"] == "active" and not sub["cancel_at_period_end"]:
        raise ApiError(409, "already_active", "Sua assinatura já está ativa.")
    if sub["status"] == "trialing" and sub["billing_authorized_at"] and not sub["cancel_at_period_end"]:
        raise ApiError(409, "already_authorized", "Você já autorizou a cobrança. Ela acontece somente ao fim do teste.")
    prov = active_provider()
    if not prov:
        raise ApiError(503, "payments_not_configured", "O pagamento ainda não está configurado neste servidor.",
                       "O administrador precisa definir MP_ACCESS_TOKEN e MP_WEBHOOK_SECRET (Mercado Pago) no servidor.")
    if sub["status"] not in ("trialing",):
        # Teste encerrado/cancelado: nova assinatura sem novo teste
        new = {**sub, "id": db.new_id("sub_"), "status": "incomplete", "trial_start": None, "trial_end": None,
               "current_period_start": None, "current_period_end": None, "cancel_at_period_end": 0, "canceled_at": None,
               "billing_authorized_at": None, "provider_subscription_id": None, "created_at": db.now_iso(), "updated_at": db.now_iso()}
        db.insert("subscriptions", new)
        sub = new
    res = prov.create_checkout(org_id, email, sub, plan())
    db.update("subscriptions", {"id": sub["id"]}, {"provider": prov.code, "is_test": int(prov.code == "sandbox" or getattr(prov, "test_mode", False)), "updated_at": db.now_iso()})
    return {"url": res.url, "provider": prov.code, "session": res.provider_ref, "sandbox": prov.code == "sandbox"}


def cancel(org_id: str) -> dict:
    sub = refresh_status(current(org_id))
    if sub["status"] in ("canceled", "expired", "unpaid"):
        raise ApiError(409, "not_cancelable", "Não há assinatura ativa para cancelar.")
    if sub["cancel_at_period_end"]:
        return summary(org_id)
    if sub["provider"] and sub["provider_subscription_id"]:
        # No teste: cancela no provedor imediatamente (garante nenhuma cobrança); acesso local segue até o fim do teste.
        provider(sub["provider"]).cancel(sub, immediately=sub["status"] == "trialing")
    status = sub["status"]
    if status == "incomplete":
        status = "canceled"
    db.update("subscriptions", {"id": sub["id"]}, {"cancel_at_period_end": 1, "canceled_at": db.now_iso(), "status": status, "updated_at": db.now_iso()})
    return summary(org_id)


def _find_sub(ev: BillingEvent) -> dict | None:
    if ev.org_id:
        s = current(ev.org_id)
        if s:
            return s
    if ev.provider_subscription_id:
        s = db.one("SELECT * FROM subscriptions WHERE provider = ? AND provider_subscription_id = ? ORDER BY created_at DESC LIMIT 1", (ev.provider, ev.provider_subscription_id))
        if s:
            return s
    if ev.provider_customer_id:
        return db.one("SELECT * FROM subscriptions WHERE provider = ? AND provider_customer_id = ? ORDER BY created_at DESC LIMIT 1", (ev.provider, ev.provider_customer_id))
    return None


def handle_webhook(provider_code: str, raw_body: bytes, headers: dict, query: dict | None = None) -> dict:
    prov = provider(provider_code)
    try:
        ev = prov.parse_webhook(raw_body, headers, query) if provider_code == "mercadopago" else prov.parse_webhook(raw_body, headers)
    except PermissionError as e:
        raise ApiError(400, "invalid_signature", str(e))
    if ev is None:
        return {"ok": True, "ignored": True}
    with db.tx():
        fresh = db.insert_ignore("webhook_events", {
            "id": db.new_id("whe_"), "provider": ev.provider, "provider_event_id": ev.event_id, "event_type": ev.raw_type or ev.kind,
            "status": "received", "attempts": 1, "payload": raw_body.decode("utf-8", "replace")[:20000], "received_at": db.now_iso(),
        })
        if not fresh:
            prev = db.one("SELECT status FROM webhook_events WHERE provider = ? AND provider_event_id = ?", (ev.provider, ev.event_id))
            if prev and prev["status"] == "processed":
                return {"ok": True, "duplicate": True}
            db.execute("UPDATE webhook_events SET attempts = attempts + 1 WHERE provider = ? AND provider_event_id = ?", (ev.provider, ev.event_id))
    try:
        with db.tx():
            org = apply_event(ev)
            db.execute("UPDATE webhook_events SET status = 'processed', processed_at = ?, org_id = ?, error = NULL WHERE provider = ? AND provider_event_id = ?",
                       (db.now_iso(), org, ev.provider, ev.event_id))
    except Exception as e:
        db.execute("UPDATE webhook_events SET status = 'failed', error = ? WHERE provider = ? AND provider_event_id = ?", (str(e)[:1000], ev.provider, ev.event_id))
        raise
    return {"ok": True}


def apply_event(ev: BillingEvent) -> str | None:
    sub = _find_sub(ev)
    if not sub:
        raise ValueError("Assinatura não encontrada para o evento")
    now = db.now_iso()
    upd: dict = {"updated_at": now}
    if ev.kind == "authorized":
        upd.update(billing_authorized_at=now, provider=ev.provider, provider_customer_id=ev.provider_customer_id,
                   provider_subscription_id=ev.provider_subscription_id, cancel_at_period_end=0, canceled_at=None)
        if ev.is_test:
            upd["is_test"] = 1
        if ev.card_brand:
            upd.update(payment_method_brand=ev.card_brand, payment_method_last4=ev.card_last4)
        if sub["status"] == "incomplete":
            upd["status"] = "incomplete"  # ativa somente quando o pagamento for confirmado
    elif ev.kind == "payment_method":
        upd.update(payment_method_brand=ev.card_brand, payment_method_last4=ev.card_last4)
    elif ev.kind == "payment_succeeded":
        inserted = db.insert_ignore("payments", {
            "id": db.new_id("pay_"), "org_id": sub["org_id"], "subscription_id": sub["id"], "provider": ev.provider,
            "provider_payment_id": ev.payment_id, "amount_cents": ev.amount_cents, "currency": ev.currency or "BRL", "status": "paid",
            "is_test": int(ev.is_test), "period_start": ev.period_start, "period_end": ev.period_end, "paid_at": now, "created_at": now,
        })
        if inserted or sub["status"] != "active":
            upd.update(status="active", current_period_start=ev.period_start, current_period_end=ev.period_end)
            if ev.card_brand:
                upd.update(payment_method_brand=ev.card_brand, payment_method_last4=ev.card_last4)
    elif ev.kind == "payment_failed":
        db.insert_ignore("payments", {
            "id": db.new_id("pay_"), "org_id": sub["org_id"], "subscription_id": sub["id"], "provider": ev.provider,
            "provider_payment_id": f"{ev.payment_id}:failed:{ev.event_id}", "amount_cents": ev.amount_cents or 0, "currency": ev.currency or "BRL",
            "status": "failed", "is_test": int(ev.is_test), "created_at": now,
        })
        if sub["status"] in ("active", "trialing", "incomplete"):
            upd["status"] = "past_due"
    elif ev.kind == "canceled":
        if sub["status"] in ("trialing", "active") and sub["cancel_at_period_end"]:
            pass  # cancelamento já registrado; acesso segue até o fim do período
        else:
            upd.update(status="canceled", canceled_at=sub["canceled_at"] or now)
    elif ev.kind == "refunded":
        db.execute("UPDATE payments SET status = 'refunded' WHERE provider = ? AND provider_payment_id = ?", (ev.provider, ev.payment_id))
    db.update("subscriptions", {"id": sub["id"]}, upd)
    return sub["org_id"]


def send_trial_reminders(now: datetime | None = None) -> int:
    """Aviso 2 dias antes do fim do teste (uma única vez)."""
    from . import mailer
    now = now or datetime.now(timezone.utc)
    limit = db.to_iso(now + timedelta(days=2))
    subs = db.rows("""SELECT s.*, u.email, u.name FROM subscriptions s JOIN users u ON u.org_id = s.org_id AND u.deleted_at IS NULL
                      WHERE s.status = 'trialing' AND s.trial_reminder_sent_at IS NULL AND s.trial_end <= ?""", (limit,))
    n = 0
    for s in subs:
        if s["cancel_at_period_end"]:
            msg = "Seu teste do ZEUS RADAR PRO termina em breve. Você cancelou, então nenhuma cobrança será feita."
        elif s["billing_authorized_at"]:
            msg = f"Seu teste termina em {s['trial_end'][:10]}. A primeira cobrança de R$ 69,90 acontecerá nessa data, conforme sua autorização. Você pode cancelar em 'Minha assinatura'."
        else:
            msg = f"Seu teste termina em {s['trial_end'][:10]}. Para continuar usando, contrate o ZEUS RADAR PRO (R$ 69,90/mês) em 'Minha assinatura'. Sem contratação, nada será cobrado."
        mailer.send(s["email"], "Seu teste do ZEUS RADAR PRO está terminando", f"Olá, {s['name']}.\n\n{msg}\n\nEquipe ZEUS RADAR")
        db.update("subscriptions", {"id": s["id"]}, {"trial_reminder_sent_at": db.now_iso()})
        n += 1
    return n


def reprocess_failed_webhooks() -> int:
    n = 0
    for w in db.rows("SELECT * FROM webhook_events WHERE status = 'failed' AND attempts < 5"):
        try:
            ev_raw = (w["payload"] or "").encode()
            if w["provider"] == "stripe":
                from ..payments.stripe_provider import normalize_event
                ev = normalize_event(json.loads(ev_raw))
            elif w["provider"] == "mercadopago":
                topic, _, rest = w["provider_event_id"].partition(":")
                ev = provider("mercadopago").resolve({"preapproval": "subscription_preapproval", "authorized_payment": "subscription_authorized_payment"}.get(topic, topic), rest.split(":")[0])
            else:
                d = json.loads(ev_raw)
                d.pop("provider", None)
                d.pop("is_test", None)
                ev = BillingEvent(provider=w["provider"], is_test=True, **d)
            if ev:
                with db.tx():
                    org = apply_event(ev)
                    db.execute("UPDATE webhook_events SET status='processed', processed_at=?, org_id=?, attempts=attempts+1 WHERE id=?", (db.now_iso(), org, w["id"]))
                n += 1
        except Exception as e:
            db.execute("UPDATE webhook_events SET attempts = attempts + 1, error = ? WHERE id = ?", (str(e)[:1000], w["id"]))
    return n

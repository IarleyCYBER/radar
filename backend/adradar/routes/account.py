"""Cadastro, login, recuperação de senha, perfil, assinatura, LGPD."""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field, field_validator
from starlette.responses import JSONResponse

from .. import db
from ..config import get_settings
from ..http import ApiError, Ctx, api, audit
from ..security import create_token, hash_password, password_problems, rate_limiter, token_hash, verify_password
from ..services import mailer, subscription

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)
    company: str | None = Field(default=None, max_length=120)
    accept_terms: bool
    accept_privacy: bool
    marketing_consent: bool = False

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("E-mail inválido")
        return v


class LoginIn(BaseModel):
    email: str
    password: str


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    token: str
    password: str


class PrefsIn(BaseModel):
    ui_mode: str | None = Field(default=None, pattern="^(simple|advanced)$")
    locale: str | None = Field(default=None, pattern="^(pt-BR|en|es)$")
    onboarding_done: bool | None = None
    show_demo: bool | None = None
    name: str | None = Field(default=None, min_length=2, max_length=120)


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: str


class DeleteAccountIn(BaseModel):
    password: str
    confirm: str


def public_user(u: dict) -> dict:
    from ..http import is_owner
    return {k: u[k] for k in ("id", "org_id", "email", "name", "role", "locale", "ui_mode")} | {
        "onboarding_done": bool(u["onboarding_done"]), "show_demo": bool(u["show_demo"]), "is_owner": is_owner(u)}


def _session(u: dict) -> dict:
    return {"token": create_token(u["id"], u["org_id"], u["role"], u["token_version"]), "user": public_user(u)}


@api("/api/auth/signup", ["POST"], auth=None, body=SignupIn)
def signup(ctx: Ctx):
    b: SignupIn = ctx.body
    if not rate_limiter.allow(f"signup:{ctx.ip_hash()}", 10, 3600):
        raise ApiError(429, "rate_limited", "Muitas tentativas de cadastro.", "Aguarde alguns minutos e tente de novo.")
    if not (b.accept_terms and b.accept_privacy):
        raise ApiError(422, "terms_required", "É preciso aceitar os Termos de Uso e a Política de Privacidade.", "Marque as duas caixas para continuar.")
    probs = password_problems(b.password)
    if probs:
        raise ApiError(422, "weak_password", " ".join(probs), "Escolha uma senha com 8+ caracteres, letras e números.")
    if db.one("SELECT id FROM users WHERE email = ?", (b.email,)):
        raise ApiError(409, "email_taken", "Este e-mail já tem cadastro.", "Entre com sua senha ou use 'Esqueci minha senha'.")
    s = get_settings()
    now = db.now_iso()
    with db.tx():
        org = {"id": db.new_id("org_"), "name": b.company or b.name, "created_at": now}
        db.insert("organizations", org)
        role = "admin" if (b.email in s.admin_emails or b.email in s.owner_emails) else "user"
        u = {"id": db.new_id("usr_"), "org_id": org["id"], "email": b.email, "name": b.name.strip(), "password_hash": hash_password(b.password),
             "role": role, "terms_version": s.terms_version, "terms_accepted_at": now, "created_at": now}
        db.insert("users", u)
        for kind, granted in (("terms", True), ("privacy", True), ("marketing", b.marketing_consent)):
            db.insert("consents", {"id": db.new_id(), "user_id": u["id"], "kind": kind, "granted": int(granted), "version": s.terms_version, "created_at": now})
        subscription.start_trial(org["id"])
        audit(ctx, "auth.signup", u["id"], org_id=org["id"], user_id=u["id"])
    u = db.one("SELECT * FROM users WHERE id = ?", (u["id"],))
    return _session(u)


@api("/api/auth/login", ["POST"], auth=None, body=LoginIn)
def login(ctx: Ctx):
    b: LoginIn = ctx.body
    email = b.email.strip().lower()
    if not rate_limiter.allow(f"login:{ctx.ip_hash()}", 20, 300):
        raise ApiError(429, "rate_limited", "Muitas tentativas de login.", "Aguarde 5 minutos e tente novamente.")
    u = db.one("SELECT * FROM users WHERE email = ? AND deleted_at IS NULL", (email,))
    now = datetime.now(timezone.utc)
    if u and u["locked_until"] and db.parse_dt(u["locked_until"]) > now:
        raise ApiError(423, "locked", "Conta bloqueada temporariamente por tentativas incorretas.", "Aguarde 15 minutos ou redefina sua senha.")
    if not u or not verify_password(b.password, u["password_hash"]):
        if u:
            fails = u["failed_logins"] + 1
            db.update("users", {"id": u["id"]}, {"failed_logins": fails, "locked_until": db.to_iso(now + timedelta(minutes=15)) if fails >= 8 else None})
            audit(ctx, "auth.login_failed", u["id"], org_id=u["org_id"], user_id=u["id"])
        raise ApiError(401, "invalid_credentials", "E-mail ou senha incorretos.", "Confira os dados ou use 'Esqueci minha senha'.")
    db.update("users", {"id": u["id"]}, {"failed_logins": 0, "locked_until": None})
    if (u["email"] in get_settings().admin_emails or u["email"] in get_settings().owner_emails) and u["role"] != "admin":
        db.update("users", {"id": u["id"]}, {"role": "admin"})
        u["role"] = "admin"
    audit(ctx, "auth.login", u["id"], org_id=u["org_id"], user_id=u["id"])
    return _session(u)


@api("/api/auth/forgot", ["POST"], auth=None, body=ForgotIn)
def forgot(ctx: Ctx):
    email = ctx.body.email.strip().lower()
    if not rate_limiter.allow(f"forgot:{email}", 5, 3600):
        raise ApiError(429, "rate_limited", "Muitos pedidos de recuperação.", "Aguarde uma hora.")
    u = db.one("SELECT * FROM users WHERE email = ? AND deleted_at IS NULL", (email,))
    if u:
        token = secrets.token_urlsafe(32)
        db.insert("password_resets", {"id": db.new_id(), "user_id": u["id"], "token_hash": token_hash(token),
                                      "expires_at": db.to_iso(datetime.now(timezone.utc) + timedelta(hours=1)), "created_at": db.now_iso()})
        link = f"{get_settings().public_base_url}/#/redefinir-senha?token={token}"
        mailer.send(u["email"], "Redefinição de senha — ZEUS RADAR", f"Olá, {u['name']}.\n\nPara criar uma nova senha, acesse (válido por 1 hora):\n{link}\n\nSe não foi você, ignore este e-mail.")
        audit(ctx, "auth.forgot", u["id"], org_id=u["org_id"], user_id=u["id"])
    # Mesma resposta sempre: não revela se o e-mail existe.
    return {"ok": True, "message": "Se o e-mail estiver cadastrado, enviaremos um link de redefinição."}


@api("/api/auth/reset", ["POST"], auth=None, body=ResetIn)
def reset(ctx: Ctx):
    b: ResetIn = ctx.body
    r = db.one("SELECT * FROM password_resets WHERE token_hash = ?", (token_hash(b.token),))
    if not r or r["used_at"] or db.parse_dt(r["expires_at"]) < datetime.now(timezone.utc):
        raise ApiError(400, "invalid_token", "Link de redefinição inválido ou expirado.", "Peça um novo link em 'Esqueci minha senha'.")
    probs = password_problems(b.password)
    if probs:
        raise ApiError(422, "weak_password", " ".join(probs))
    with db.tx():
        db.execute("UPDATE users SET password_hash = ?, token_version = token_version + 1, failed_logins = 0, locked_until = NULL WHERE id = ?",
                   (hash_password(b.password), r["user_id"]))
        db.update("password_resets", {"id": r["id"]}, {"used_at": db.now_iso()})
        audit(None, "auth.reset", r["user_id"], user_id=r["user_id"])
    return {"ok": True}


@api("/api/me", auth="user", subscription=False)
def me(ctx: Ctx):
    return {"user": public_user(ctx.user), "access": subscription.access_state(ctx.org_id)}


@api("/api/me/preferences", ["PATCH"], auth="user", subscription=False, body=PrefsIn)
def prefs(ctx: Ctx):
    data = {k: (int(v) if isinstance(v, bool) else v) for k, v in ctx.body.model_dump().items() if v is not None}
    if data:
        db.update("users", {"id": ctx.user["id"]}, data)
    if data.get("show_demo"):
        from ..services import demo
        demo.ensure_demo(ctx.org_id)
    u = db.one("SELECT * FROM users WHERE id = ?", (ctx.user["id"],))
    return {"user": public_user(u)}


@api("/api/me/password", ["POST"], auth="user", subscription=False, body=ChangePasswordIn)
def change_password(ctx: Ctx):
    b: ChangePasswordIn = ctx.body
    if not verify_password(b.current_password, ctx.user["password_hash"]):
        raise ApiError(401, "invalid_credentials", "Senha atual incorreta.")
    probs = password_problems(b.new_password)
    if probs:
        raise ApiError(422, "weak_password", " ".join(probs))
    db.execute("UPDATE users SET password_hash = ?, token_version = token_version + 1 WHERE id = ?", (hash_password(b.new_password), ctx.user["id"]))
    audit(ctx, "auth.password_changed")
    u = db.one("SELECT * FROM users WHERE id = ?", (ctx.user["id"],))
    return _session(u)


@api("/api/auth/logout-all", ["POST"], auth="user", subscription=False)
def logout_all(ctx: Ctx):
    db.execute("UPDATE users SET token_version = token_version + 1 WHERE id = ?", (ctx.user["id"],))
    audit(ctx, "auth.logout_all")
    return {"ok": True}


# ---------------- Assinatura ----------------

@api("/api/subscription", auth="user", subscription=False)
def sub_get(ctx: Ctx):
    return subscription.summary(ctx.org_id)


@api("/api/subscription/checkout", ["POST"], auth="user", subscription=False)
def sub_checkout(ctx: Ctx):
    res = subscription.start_checkout(ctx.org_id, ctx.user["email"])
    audit(ctx, "subscription.checkout_started", meta={"provider": res["provider"]})
    return res


@api("/api/subscription/cancel", ["POST"], auth="user", subscription=False)
def sub_cancel(ctx: Ctx):
    res = subscription.cancel(ctx.org_id)
    audit(ctx, "subscription.canceled")
    return res


class SandboxConfirmIn(BaseModel):
    session: str
    outcome: str = Field(pattern="^(authorize|decline)$")
    card_last4: str = Field(default="4242", pattern=r"^\d{4}$")


@api("/api/subscription/sandbox/confirm", ["POST"], auth="user", subscription=False, body=SandboxConfirmIn)
def sandbox_confirm(ctx: Ctx):
    """Simula o retorno do checkout no SANDBOX, gerando webhooks assinados que passam pelo mesmo processamento do provedor real."""
    from ..payments import sandbox_provider as sp
    if not get_settings().allow_sandbox_payments:
        raise ApiError(403, "sandbox_disabled", "Sandbox desativado neste ambiente.")
    b: SandboxConfirmIn = ctx.body
    sub = subscription.current(ctx.org_id)
    if b.outcome == "decline":
        return {"ok": True, "declined": True}
    events = [
        {"event_id": f"{b.session}:auth", "kind": "authorized", "org_id": ctx.org_id, "provider_customer_id": f"sbx_cus_{ctx.org_id[-8:]}",
         "provider_subscription_id": f"sbx_sub_{sub['id'][-8:]}"},
        {"event_id": f"{b.session}:pm", "kind": "payment_method", "org_id": ctx.org_id, "card_brand": "visa", "card_last4": b.card_last4},
    ]
    if sub["status"] == "incomplete":  # sem teste restante: cobra no ato (simulado)
        now = datetime.now(timezone.utc)
        events.append({"event_id": f"{b.session}:inv", "kind": "payment_succeeded", "org_id": ctx.org_id, "payment_id": f"sbx_in_{b.session[-10:]}",
                       "amount_cents": 6990, "currency": "BRL", "period_start": db.to_iso(now), "period_end": db.to_iso(now + timedelta(days=30))})
    for e in events:
        raw = json.dumps(e).encode()
        subscription.handle_webhook("sandbox", raw, {"x-sandbox-signature": sp.sign(raw)})
    audit(ctx, "subscription.sandbox_authorized")
    return subscription.summary(ctx.org_id)


@api("/api/webhooks/billing/{provider}", ["POST"], auth=None)
def billing_webhook(ctx: Ctx):
    headers = {k.lower(): v for k, v in ctx.request.headers.items()}
    return subscription.handle_webhook(ctx.path["provider"], ctx.raw_body, headers, ctx.query)


# ---------------- LGPD ----------------

@api("/api/me/export", auth="user", subscription=False)
def export_my_data(ctx: Ctx):
    org = ctx.org_id
    data = {"exported_at": db.now_iso(), "user": public_user(ctx.user),
            "consents": db.rows("SELECT kind, granted, version, created_at FROM consents WHERE user_id = ?", (ctx.user["id"],))}
    for t in ("subscriptions", "payments", "monitors", "ad_accounts", "campaigns", "adsets", "own_ads", "daily_insights", "orders", "refunds",
              "costs", "imports", "saved_opportunities", "alert_rules", "alerts", "reports", "tracking_sessions", "tracking_events"):
        if t == "refunds":
            data[t] = db.rows("SELECT r.* FROM refunds r JOIN orders o ON o.id = r.order_id WHERE o.org_id = ?", (org,))
        else:
            data[t] = db.rows(f"SELECT * FROM {t} WHERE org_id = ?", (org,))
    audit(ctx, "lgpd.export")
    return JSONResponse(data, headers={"Content-Disposition": 'attachment; filename="meus-dados-adradar.json"'})


@api("/api/me/delete", ["POST"], auth="user", subscription=False, body=DeleteAccountIn)
def delete_account(ctx: Ctx):
    b: DeleteAccountIn = ctx.body
    if b.confirm != "EXCLUIR" or not verify_password(b.password, ctx.user["password_hash"]):
        raise ApiError(400, "confirmation_failed", "Confirmação inválida.", "Digite EXCLUIR e sua senha atual.")
    from ..services.lgpd import erase_org
    sub = subscription.current(ctx.org_id)
    if sub and sub["status"] in ("trialing", "active", "past_due") and not sub["cancel_at_period_end"]:
        subscription.cancel(ctx.org_id)
    erase_org(ctx.org_id, ctx.user["id"])
    return {"ok": True}

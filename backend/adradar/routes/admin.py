"""Painel administrativo do proprietário. Expõe somente dados comerciais agregados e de conta — nunca campanhas ou vendas dos clientes."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, Field

from .. import db
from ..config import get_settings
from ..http import ApiError, Ctx, api, audit
from ..services import subscription

DEFAULT_LIMITS = {"max_monitors_per_org": "20", "max_ads_per_collection": "500", "min_collection_interval_hours": "6", "max_import_rows": "50000"}


def limit(key: str) -> int:
    v = db.scalar("SELECT value FROM app_settings WHERE key = ?", (key,))
    return int(v if v is not None else DEFAULT_LIMITS[key])


@api("/api/admin/metrics", auth="admin")
def metrics(ctx: Ctx):
    # Atualiza transições por tempo antes de contar
    for s in db.rows("SELECT * FROM subscriptions WHERE status IN ('trialing','active','past_due')"):
        subscription.refresh_status(s)
    latest = """SELECT s.* FROM subscriptions s JOIN (SELECT org_id, MAX(created_at) mc FROM subscriptions GROUP BY org_id) l
                ON l.org_id = s.org_id AND l.mc = s.created_at JOIN organizations o ON o.id = s.org_id"""
    subs = db.rows(latest)
    price = subscription.plan()["price_cents"]
    paid_real = [s for s in subs if s["status"] == "active" and not s["is_test"]]
    paid_test = [s for s in subs if s["status"] == "active" and s["is_test"]]
    trials = [s for s in subs if s["status"] == "trialing"]
    trials_ended = db.scalar("SELECT COUNT(DISTINCT org_id) FROM subscriptions WHERE trial_end IS NOT NULL AND trial_end <= ?", (db.now_iso(),)) or 0
    converted = db.scalar("""SELECT COUNT(DISTINCT s.org_id) FROM subscriptions s JOIN payments p ON p.org_id = s.org_id
                             WHERE s.trial_end IS NOT NULL AND p.status = 'paid' AND p.is_test = 0""") or 0
    since = db.to_iso(datetime.now(timezone.utc) - timedelta(days=30))
    monthly = db.rows("""SELECT substr(paid_at, 1, 7) AS month, SUM(amount_cents) AS revenue_cents, COUNT(*) AS payments
                         FROM payments WHERE status = 'paid' AND is_test = 0 GROUP BY substr(paid_at, 1, 7) ORDER BY month""")
    return {
        "generated_at": db.now_iso(),
        "users_total": db.scalar("SELECT COUNT(*) FROM users WHERE deleted_at IS NULL"),
        "trials_active": len(trials),
        "trials_authorized": sum(1 for s in trials if s["billing_authorized_at"] and not s["cancel_at_period_end"]),
        "paid_active": len(paid_real),
        "paid_active_test_mode": len(paid_test),
        "mrr_cents": len(paid_real) * price,
        "mrr_note": "MRR considera apenas assinaturas ativas pagas em modo real. Testes gratuitos e pagamentos de teste/sandbox não contam como receita.",
        "cancellations_30d": db.scalar("SELECT COUNT(*) FROM subscriptions WHERE canceled_at >= ?", (since,)),
        "delinquent": sum(1 for s in subs if s["status"] in ("past_due", "unpaid") and not s["is_test"]),
        "trial_to_paid": {"converted": converted, "trials_ended": trials_ended,
                          "rate": (converted / trials_ended) if trials_ended else None,
                          "note": None if trials_ended >= 20 else "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL."},
        "revenue_by_month": monthly,
        "status_breakdown": {st: sum(1 for s in subs if s["status"] == st) for st in sorted({s["status"] for s in subs})},
    }


@api("/api/admin/users", auth="admin")
def users(ctx: Ctx):
    q = (ctx.query.get("q") or "").strip().lower()
    sql = """SELECT u.id, u.email, u.name, u.role, u.created_at, u.org_id, s.status AS sub_status, s.trial_end, s.current_period_end, s.is_test
             FROM users u LEFT JOIN subscriptions s ON s.id = (SELECT id FROM subscriptions WHERE org_id = u.org_id ORDER BY created_at DESC LIMIT 1)
             WHERE u.deleted_at IS NULL"""
    params: list = []
    if q:
        sql += " AND (lower(u.email) LIKE ? OR lower(u.name) LIKE ?)"
        params += [f"%{q}%", f"%{q}%"]
    sql += " ORDER BY u.created_at DESC LIMIT 500"
    return {"users": db.rows(sql, params)}


class SubAdminIn(BaseModel):
    action: str = Field(pattern="^(extend_trial|cancel)$")
    days: int = Field(default=7, ge=1, le=60)


@api("/api/admin/orgs/{org_id}/subscription", ["POST"], auth="admin", body=SubAdminIn)
def manage_sub(ctx: Ctx):
    org = ctx.path["org_id"]
    sub = subscription.current(org)
    if not sub:
        raise ApiError(404, "not_found", "Assinatura não encontrada.")
    b: SubAdminIn = ctx.body
    if b.action == "extend_trial":
        if sub["status"] not in ("trialing", "expired"):
            raise ApiError(409, "invalid_state", "Só é possível estender testes (ativos ou expirados).")
        base = max(db.parse_dt(sub["trial_end"]), datetime.now(timezone.utc))
        db.update("subscriptions", {"id": sub["id"]}, {"status": "trialing", "trial_end": db.to_iso(base + timedelta(days=b.days)), "updated_at": db.now_iso()})
    else:
        subscription.cancel(org)
    audit(ctx, f"admin.subscription.{b.action}", org, meta={"days": b.days})
    return {"ok": True, "subscription": subscription.current(org)}


@api("/api/admin/payments", auth="admin")
def payments(ctx: Ctx):
    return {"payments": db.rows("""SELECT p.id, p.provider, p.amount_cents, p.currency, p.status, p.is_test, p.paid_at, p.created_at, u.email
                                   FROM payments p LEFT JOIN users u ON u.org_id = p.org_id ORDER BY p.created_at DESC LIMIT 500"""),
            "webhooks": db.rows("SELECT provider, provider_event_id, event_type, status, attempts, error, received_at, processed_at FROM webhook_events ORDER BY received_at DESC LIMIT 200")}


@api("/api/admin/webhooks/reprocess", ["POST"], auth="admin")
def reprocess(ctx: Ctx):
    n = subscription.reprocess_failed_webhooks()
    audit(ctx, "admin.webhooks.reprocess", meta={"n": n})
    return {"reprocessed": n}


@api("/api/admin/sources", auth="admin")
def sources(ctx: Ctx):
    from ..services.monitoring import source_health
    return {"sources": source_health(),
            "runs": db.rows("SELECT * FROM collection_runs ORDER BY started_at DESC LIMIT 100"),
            "outages": db.rows("SELECT * FROM source_outages ORDER BY started_at DESC LIMIT 100")}


@api("/api/admin/errors", auth="admin")
def errors(ctx: Ctx):
    return {"errors": db.rows("SELECT * FROM app_errors ORDER BY created_at DESC LIMIT 200")}


@api("/api/admin/infra", auth="admin")
def infra(ctx: Ctx):
    s = get_settings()
    size = (db.scalar("SELECT pg_database_size(current_database())") if db.is_postgres() else
            (os.path.getsize(s.database_path) if os.path.exists(s.database_path) else 0))
    tables = db.table_names()
    counts = {t: db.scalar(f"SELECT COUNT(*) FROM {t}") for t in tables}
    usage = db.rows("""SELECT o.id AS org_id, o.name, (SELECT COUNT(*) FROM monitors m WHERE m.org_id = o.id) AS monitors,
                       (SELECT COUNT(*) FROM imports i WHERE i.org_id = o.id) AS imports,
                       (SELECT COUNT(*) FROM reports r WHERE r.org_id = o.id) AS reports
                       FROM organizations o ORDER BY monitors DESC LIMIT 100""")
    return {"database_bytes": size, "row_counts": counts, "usage_by_org": usage, "environment": s.env,
            "scheduler_enabled": s.scheduler_enabled}


@api("/api/admin/plans", auth="admin")
def plans(ctx: Ctx):
    return {"plans": db.rows("SELECT * FROM plans ORDER BY created_at")}


class PlanIn(BaseModel):
    code: str = Field(pattern="^[A-Z0-9_]{3,40}$")
    name: str = Field(min_length=2, max_length=80)
    price_cents: int = Field(ge=100, le=10_000_000)
    currency: str = Field(pattern="^[A-Z]{3}$")
    country: str = Field(pattern="^[A-Z]{2}$")
    provider_price_id: str | None = None
    active: bool = False


@api("/api/admin/plans", ["POST"], auth="admin", body=PlanIn)
def upsert_plan(ctx: Ctx):
    b: PlanIn = ctx.body
    if b.country == "BR" or b.code == "AD_RADAR_PRO":
        raise ApiError(409, "br_price_locked", "O plano brasileiro ZEUS RADAR PRO (R$ 69,90) não pode ser alterado por aqui.",
                       "Planos internacionais usam códigos e países próprios.")
    existing = db.one("SELECT id FROM plans WHERE code = ? AND country = ?", (b.code, b.country))
    data = {"name": b.name, "price_cents": b.price_cents, "currency": b.currency, "provider_price_id": b.provider_price_id, "active": int(b.active)}
    if existing:
        db.update("plans", {"id": existing["id"]}, data)
    else:
        db.insert("plans", {"id": db.new_id("plan_"), "code": b.code, "country": b.country, "billing_interval": "month", "trial_days": 7, "created_at": db.now_iso(), **data})
    audit(ctx, "admin.plan.upsert", b.code)
    return plans(ctx)


@api("/api/admin/limits", auth="admin")
def get_limits(ctx: Ctx):
    return {"limits": {k: str(limit(k)) for k in DEFAULT_LIMITS}}


class LimitsIn(BaseModel):
    limits: dict[str, int]


@api("/api/admin/limits", ["PUT"], auth="admin", body=LimitsIn)
def set_limits(ctx: Ctx):
    for k, v in ctx.body.limits.items():
        if k not in DEFAULT_LIMITS:
            raise ApiError(422, "unknown_limit", f"Limite desconhecido: {k}")
        if v < 1:
            raise ApiError(422, "invalid_limit", "Limites devem ser positivos.")
        db.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (k, str(v)))
    audit(ctx, "admin.limits.update", meta=ctx.body.limits)
    return get_limits(ctx)


@api("/api/admin/audit", auth="admin")
def audit_log(ctx: Ctx):
    return {"audit": db.rows("SELECT action, target, org_id, user_id, created_at FROM audit_logs ORDER BY created_at DESC LIMIT 300")}

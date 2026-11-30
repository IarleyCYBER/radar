"""Exclusão e retenção de dados (LGPD).

- Exclusão a pedido: remove dados operacionais da organização (campanhas, vendas, rastreamento, credenciais,
  monitores, alertas, relatórios) e anonimiza o usuário.
- Retenção legal: registros de pagamento da assinatura são mantidos (obrigação fiscal, 5 anos) sem dados pessoais.
- Política automática: sessões de rastreamento com mais de 13 meses são apagadas.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import db
from ..http import audit

ORG_TABLES_DELETE = [
    "alerts", "alert_rules", "saved_opportunities", "reports", "imports", "costs", "tracking_events", "tracking_sessions",
    "daily_insights", "connector_credentials", "monitors",
]


def erase_org(org_id: str, user_id: str) -> None:
    with db.tx():
        order_ids = [r["id"] for r in db.rows("SELECT id FROM orders WHERE org_id = ?", (org_id,))]
        for oid in order_ids:
            db.execute("DELETE FROM refunds WHERE order_id = ?", (oid,))
            db.execute("DELETE FROM order_payments WHERE order_id = ?", (oid,))
        db.execute("DELETE FROM orders WHERE org_id = ?", (org_id,))
        for t in ORG_TABLES_DELETE:
            db.execute(f"DELETE FROM {t} WHERE org_id = ?", (org_id,))
        db.execute("DELETE FROM own_ads WHERE org_id = ?", (org_id,))
        db.execute("DELETE FROM adsets WHERE org_id = ?", (org_id,))
        db.execute("DELETE FROM campaigns WHERE org_id = ?", (org_id,))
        db.execute("DELETE FROM ad_accounts WHERE org_id = ?", (org_id,))
        db.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
        anon = f"excluido+{user_id[-10:]}@anon.invalid"
        db.execute("UPDATE users SET email = ?, name = 'Usuário excluído', password_hash = '!', deleted_at = ?, token_version = token_version + 1 WHERE id = ?",
                   (anon, db.now_iso(), user_id))
        db.execute("UPDATE organizations SET name = 'Organização excluída' WHERE id = ?", (org_id,))
        audit(None, "lgpd.erase", org_id, org_id=org_id, user_id=user_id)


def apply_retention(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    cutoff = db.to_iso(now - timedelta(days=396))
    n = db.execute("DELETE FROM tracking_sessions WHERE created_at < ? AND is_demo = 0", (cutoff,))
    n += db.execute("DELETE FROM tracking_events WHERE occurred_at < ? AND is_demo = 0", (cutoff,))
    db.execute("DELETE FROM password_resets WHERE expires_at < ?", (db.to_iso(now - timedelta(days=7)),))
    return n

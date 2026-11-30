"""Envio de e-mails transacionais. Sem SMTP configurado, as mensagens ficam na caixa de saída local (outbox) e não são enviadas."""
from __future__ import annotations

import smtplib
from email.message import EmailMessage

from .. import db
from ..config import get_settings

OUTBOX: list[dict] = []  # usado pelos testes e pelo modo desenvolvimento


def send(to: str, subject: str, text: str) -> dict:
    s = get_settings()
    rec = {"to": to, "subject": subject, "text": text, "sent": False, "at": db.now_iso()}
    if s.smtp_host:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
        msg.set_content(text)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password or "")
            smtp.send_message(msg)
        rec["sent"] = True
    OUTBOX.append(rec)
    return rec

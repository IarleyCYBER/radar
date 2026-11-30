"""Senhas (scrypt), tokens (JWT HS256), criptografia de credenciais (Fernet/AES), hash de dados pessoais e limitação de taxa."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings

_SCRYPT = dict(n=2**14, r=8, p=1, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$%d$%d$%d$%s$%s" % (_SCRYPT["n"], _SCRYPT["r"], _SCRYPT["p"], base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except Exception:
        return False


def password_problems(password: str) -> list[str]:
    p = []
    if len(password) < 8:
        p.append("A senha precisa ter pelo menos 8 caracteres.")
    if password.isdigit() or password.isalpha():
        p.append("Use letras e números na senha.")
    if password.lower() in {"12345678", "password", "senha123", "adradar123"}:
        p.append("Essa senha é muito comum. Escolha outra.")
    return p


def create_token(user_id: str, org_id: str, role: str, token_version: int) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    payload = {"sub": user_id, "org": org_id, "role": role, "tv": token_version, "iat": now, "exp": now + timedelta(minutes=s.jwt_ttl_minutes)}
    return jwt.encode(payload, s.jwt_secret, algorithm="HS256")


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return None


def pii_hash(value: str | None) -> str | None:
    """Pseudonimização (LGPD): e-mails, IPs e user-agents nunca são guardados em claro no rastreamento."""
    if not value:
        return None
    return hashlib.sha256((get_settings().hash_salt + value.strip().lower()).encode()).hexdigest()


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class RateLimiter:
    """Janela deslizante por chave. Ao bloquear, informa em quantos segundos tentar de novo (Retry-After)
    e registra a ocorrência para métricas. O fator ZEUS_RATE_LIMIT_FACTOR ajusta todos os limites."""

    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()
        self.blocked: dict[str, int] = {}
        self.last_retry_after = 0

    def allow(self, key: str, limit: int, window_s: int) -> bool:
        from .config import get_settings
        limit = max(1, int(limit * get_settings().rate_limit_factor))
        now = time.monotonic()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if now - t < window_s]
            if len(hits) >= limit:
                self._hits[key] = hits
                self.last_retry_after = max(1, int(window_s - (now - hits[0])) + 1)
                bucket = key.split(":", 1)[0]
                self.blocked[bucket] = self.blocked.get(bucket, 0) + 1
                return False
            hits.append(now)
            self._hits[key] = hits
            if len(self._hits) > 50000:  # evita crescimento de memória
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < 3600}
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self.blocked.clear()


rate_limiter = RateLimiter()

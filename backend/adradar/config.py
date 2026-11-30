"""Configuração via variáveis de ambiente. Nenhum segredo é embutido no código ou no app desktop."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str | None = None) -> str | None:
    """Aceita o prefixo novo ZEUS_ e o antigo ADRADAR_ (compatibilidade com instalações existentes)."""
    names = [name]
    if name.startswith("ADRADAR_"):
        names.insert(0, "ZEUS_" + name[len("ADRADAR_"):])
    for n in names:
        v = os.environ.get(n)
        if v not in (None, ""):
            return v
    return default


@dataclass
class Settings:
    env: str = field(default_factory=lambda: _env("ADRADAR_ENV", "development"))
    database_path: str = field(default_factory=lambda: _env("ADRADAR_DB_PATH", str(ROOT / "build" / "data" / "adradar.db")))
    migrations_dir: str = field(default_factory=lambda: str(ROOT / "database" / "migrations"))
    frontend_dist: str = field(default_factory=lambda: _env("ADRADAR_FRONTEND_DIST", str(ROOT / "build" / "frontend")))
    public_base_url: str = field(default_factory=lambda: _env("ADRADAR_PUBLIC_URL", "http://127.0.0.1:8765"))
    # Segredos — obrigatórios em produção; em dev são gerados por processo (sessões não sobrevivem a reinício).
    jwt_secret: str = field(default_factory=lambda: _env("ADRADAR_JWT_SECRET") or "")
    encryption_key: str = field(default_factory=lambda: _env("ADRADAR_ENCRYPTION_KEY") or "")
    hash_salt: str = field(default_factory=lambda: _env("ADRADAR_HASH_SALT") or "")
    jwt_ttl_minutes: int = field(default_factory=lambda: int(_env("ADRADAR_JWT_TTL_MINUTES", "720")))
    # Pagamentos
    payment_provider: str = field(default_factory=lambda: _env("ADRADAR_PAYMENT_PROVIDER", "mercadopago"))
    # Mercado Pago (conta recebedora do proprietário). TEST-... = sandbox.
    mp_access_token: str | None = field(default_factory=lambda: _env("MP_ACCESS_TOKEN"))
    mp_webhook_secret: str | None = field(default_factory=lambda: _env("MP_WEBHOOK_SECRET"))
    stripe_secret_key: str | None = field(default_factory=lambda: _env("STRIPE_SECRET_KEY"))
    stripe_webhook_secret: str | None = field(default_factory=lambda: _env("STRIPE_WEBHOOK_SECRET"))
    stripe_price_id: str | None = field(default_factory=lambda: _env("STRIPE_PRICE_ID"))
    allow_sandbox_payments: bool = field(default_factory=lambda: _env("ADRADAR_ALLOW_SANDBOX", "1") == "1")
    # Meta
    meta_app_id: str | None = field(default_factory=lambda: _env("META_APP_ID"))
    meta_app_secret: str | None = field(default_factory=lambda: _env("META_APP_SECRET"))
    meta_ad_library_token: str | None = field(default_factory=lambda: _env("META_AD_LIBRARY_TOKEN"))
    # v26.0 (jul/2026) é a versão atual; a v21.0 é removida pela Meta em 21/01/2027
    meta_graph_version: str = field(default_factory=lambda: _env("META_GRAPH_VERSION", "v26.0"))
    # Apps do tipo Empresa usam o Login do Facebook para Empresas: o diálogo recebe config_id em vez de scope
    meta_login_config_id: str | None = field(default_factory=lambda: _env("META_LOGIN_CONFIG_ID"))
    # IA (opcional). Sem chave, o sistema usa o interpretador por regras.
    anthropic_api_key: str | None = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    # E-mail (recuperação de senha, aviso de fim do teste)
    smtp_host: str | None = field(default_factory=lambda: _env("SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: int(_env("SMTP_PORT", "587")))
    smtp_user: str | None = field(default_factory=lambda: _env("SMTP_USER"))
    smtp_password: str | None = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    smtp_from: str = field(default_factory=lambda: _env("SMTP_FROM", "ZEUS RADAR <no-reply@adradar.local>"))
    admin_emails: list[str] = field(default_factory=lambda: [e.strip().lower() for e in (_env("ADRADAR_ADMIN_EMAILS", "") or "").split(",") if e.strip()])
    # Proprietário: único com acesso à central privada de agentes (ZEUS AI COMMAND CENTER).
    owner_emails: list[str] = field(default_factory=lambda: [e.strip().lower() for e in (_env("ADRADAR_OWNER_EMAILS", "") or "").split(",") if e.strip()])
    trust_proxy: bool = field(default_factory=lambda: _env("ADRADAR_TRUST_PROXY", "0") == "1")
    # Netlify na frente (proxy assinado): mesmo valor da variável usada em `signed = ...` no netlify.toml
    proxy_secret: str | None = field(default_factory=lambda: _env("ADRADAR_PROXY_SECRET"))
    edge_ip_header: str = field(default_factory=lambda: (_env("ADRADAR_EDGE_IP_HEADER", "x-nf-client-connection-ip") or "").lower())
    rate_limit_factor: float = field(default_factory=lambda: float(_env("ADRADAR_RATE_LIMIT_FACTOR", "1")))
    agents_in_process: bool = field(default_factory=lambda: _env("ADRADAR_AGENTS_IN_PROCESS", "1") == "1")
    repo_dir: str = field(default_factory=lambda: _env("ADRADAR_REPO_DIR", str(ROOT)))
    scheduler_enabled: bool = field(default_factory=lambda: _env("ADRADAR_SCHEDULER", "1") == "1")
    cors_origins: list[str] = field(default_factory=lambda: (_env("ADRADAR_CORS", "tauri://localhost,http://tauri.localhost,https://tauri.localhost") or "").split(","))
    terms_version: str = "2026-11-29"

    def __post_init__(self) -> None:
        if self.env == "production":
            missing = [n for n, v in (("ADRADAR_JWT_SECRET", self.jwt_secret), ("ADRADAR_ENCRYPTION_KEY", self.encryption_key), ("ADRADAR_HASH_SALT", self.hash_salt)) if not v]
            if missing:
                raise RuntimeError(f"Variáveis obrigatórias em produção ausentes: {', '.join(missing)}")
            if len(self.jwt_secret) < 32 or len(self.hash_salt) < 16:
                raise RuntimeError("ADRADAR_JWT_SECRET (32+ caracteres) e ADRADAR_HASH_SALT (16+) muito curtos para produção.")
            if not self.public_base_url.startswith("https://") or any(h in self.public_base_url for h in ("127.0.0.1", "localhost")):
                raise RuntimeError("Em produção, ZEUS_PUBLIC_URL deve ser um endereço público HTTPS (webhooks nunca podem apontar para localhost).")
            self.allow_sandbox_payments = False
        self.jwt_secret = self.jwt_secret or secrets.token_urlsafe(48)
        self.hash_salt = self.hash_salt or secrets.token_hex(16)
        if not self.encryption_key:
            from cryptography.fernet import Fernet
            self.encryption_key = Fernet.generate_key().decode()

    @property
    def is_production(self) -> bool:
        return self.env == "production"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings(**overrides) -> Settings:
    global _settings
    _settings = Settings()
    for k, v in overrides.items():
        setattr(_settings, k, v)
    return _settings

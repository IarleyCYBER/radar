"""Proteção do motor quando ele fica atrás da Netlify (proxy assinado).

Com ZEUS_PROXY_SECRET definido, o servidor só atende requisições que chegaram pelo proxy
da Netlify: cada uma traz o cabeçalho ``x-nf-sign`` (JWS HS256 assinado com o mesmo
segredo, emissor "netlify"). Acesso direto ao endereço do servidor recebe 403, então ninguém
contorna o domínio público, os cabeçalhos de segurança ou falsifica o IP de origem.
``/api/health`` fica aberto para a checagem de saúde da hospedagem (não expõe dados).
"""
from __future__ import annotations

import json
import sys

import jwt
from starlette.datastructures import Headers

from .config import get_settings

OPEN_PATHS = ("/api/health",)
_warned_missing_ip = False


def verify_edge_signature(token: str | None, secret: str | None) -> bool:
    if not token or not secret:
        return False
    try:
        jwt.decode(token, secret, algorithms=["HS256"], issuer="netlify", leeway=60,
                   options={"require": ["exp", "iss"]})
        return True
    except jwt.PyJWTError:
        return False


def edge_client_ip(scope) -> str | None:
    """IP real do visitante informado pela Netlify (só vale para requisição com assinatura válida)."""
    global _warned_missing_ip
    if not (scope.get("state") or {}).get("via_edge"):
        return None
    ip = Headers(scope=scope).get(get_settings().edge_ip_header)
    if ip:
        return ip.split(",")[0].strip()
    if not _warned_missing_ip:  # aviso único nos logs: sem o cabeçalho, o limite por IP fica agrupado
        _warned_missing_ip = True
        print(f"[edge] cabeçalho {get_settings().edge_ip_header} ausente na requisição da Netlify", file=sys.stderr)
    return None


class EdgeGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        secret = get_settings().proxy_secret
        if scope["type"] != "http" or not secret or scope.get("path") in OPEN_PATHS:
            return await self.app(scope, receive, send)
        if not verify_edge_signature(Headers(scope=scope).get("x-nf-sign"), secret):
            body = json.dumps({"error": {"code": "forbidden_origin", "message": "Acesso direto ao servidor não é permitido.",
                                         "how_to_fix": "Use o endereço público do ZEUS RADAR."}}).encode()
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body})
            return
        scope.setdefault("state", {})["via_edge"] = True
        await self.app(scope, receive, send)

"""Infraestrutura HTTP: registro de rotas, autenticação, validação, erros padronizados e auditoria."""
from __future__ import annotations

import json
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import db
from .security import decode_token, pii_hash


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, how_to_fix: str | None = None, extra: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.how_to_fix, self.extra = status, code, message, how_to_fix, extra or {}

    def response(self) -> JSONResponse:
        body = {"error": {"code": self.code, "message": self.message, "how_to_fix": self.how_to_fix, **self.extra}}
        headers = {}
        if self.status == 429:
            from .security import rate_limiter
            headers["Retry-After"] = str(self.extra.get("retry_after") or rate_limiter.last_retry_after or 60)
        return JSONResponse(body, status_code=self.status, headers=headers)


@dataclass
class Ctx:
    request: Request
    user: dict | None = None
    body: Any = None
    raw_body: bytes = b""
    query: dict = field(default_factory=dict)
    path: dict = field(default_factory=dict)

    @property
    def org_id(self) -> str:
        assert self.user
        return self.user["org_id"]

    @property
    def show_demo(self) -> bool:
        return bool(self.user and self.user.get("show_demo"))

    def client_ip(self) -> str | None:
        return client_ip(self.request)

    def ip_hash(self) -> str | None:
        return pii_hash(self.client_ip())


ROUTES: list[Route] = []


def client_ip(request: Request) -> str | None:
    """X-Forwarded-For só é considerado atrás de proxy confiável (ZEUS_TRUST_PROXY=1); senão, seria falsificável."""
    from .config import get_settings
    from .edge import edge_client_ip
    ip = edge_client_ip(request.scope)  # atrás da Netlify, com assinatura válida
    if ip:
        return ip
    if get_settings().trust_proxy:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[-1].strip()  # último salto adicionado pelo nosso proxy
    return request.client.host if request.client else None


def is_owner(user: dict | None) -> bool:
    from .config import get_settings
    return bool(user and user.get("role") == "admin" and user["email"] in get_settings().owner_emails)


def _load_user(request: Request) -> dict | None:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    claims = decode_token(auth[7:].strip())
    if not claims:
        return None
    u = db.one("SELECT * FROM users WHERE id = ? AND deleted_at IS NULL", (claims["sub"],))
    if not u or u["token_version"] != claims.get("tv"):
        return None
    return u


def api(path: str, methods: list[str] | None = None, auth: str | None = "user", subscription: bool = True,
        body: type[BaseModel] | None = None, raw: bool = False):
    """auth: None | 'user' | 'admin'. subscription: exige teste ou assinatura ativa."""
    methods = methods or ["GET"]

    def deco(fn: Callable[[Ctx], Any]):
        async def endpoint(request: Request) -> Response:
            try:
                raw_body = await request.body() if request.method in ("POST", "PUT", "PATCH", "DELETE") else b""
                ctx = Ctx(request=request, raw_body=raw_body, query=dict(request.query_params), path=dict(request.path_params))
                if auth:
                    user = await run_in_threadpool(_load_user, request)
                    if not user:
                        raise ApiError(401, "unauthenticated", "Sua sessão expirou ou não é válida.", "Entre novamente com seu e-mail e senha.")
                    if auth == "admin" and user["role"] != "admin":
                        raise ApiError(403, "forbidden", "Área restrita a administradores autorizados.")
                    if auth == "owner" and not is_owner(user):
                        _log_denied(request, user)
                        raise ApiError(404, "not_found", "Rota não encontrada.")
                    ctx.user = user
                    if subscription and auth not in ("admin", "owner"):
                        from .services.subscription import access_state
                        st = await run_in_threadpool(access_state, user["org_id"])
                        if not st["has_access"]:
                            raise ApiError(402, "subscription_required", st["message"], "Abra 'Minha assinatura' para contratar o ZEUS RADAR PRO.")
                if body is not None:
                    try:
                        data = json.loads(raw_body or b"{}")
                        ctx.body = body.model_validate(data)
                    except json.JSONDecodeError:
                        raise ApiError(400, "invalid_json", "O conteúdo enviado não é um JSON válido.")
                    except ValidationError as e:
                        fields = [{"field": ".".join(str(p) for p in err["loc"]), "message": err["msg"]} for err in e.errors()]
                        raise ApiError(422, "validation_error", "Alguns campos estão inválidos.", "Revise os campos destacados.", {"fields": fields})
                result = await run_in_threadpool(fn, ctx)
                if isinstance(result, Response):
                    return result
                return JSONResponse(result)
            except ApiError as e:
                return e.response()
            except Exception as e:  # registro de erro sem vazar detalhes ao usuário
                tb = traceback.format_exc()
                try:
                    db.insert("app_errors", {"id": db.new_id(), "path": request.url.path, "error": tb[-4000:], "created_at": db.now_iso()})
                except Exception:
                    pass
                print(tb)
                return JSONResponse({"error": {"code": "internal_error", "message": "Ocorreu um erro inesperado. A equipe foi notificada.",
                                               "how_to_fix": "Tente novamente em alguns instantes."}}, status_code=500)

        ROUTES.append(Route(path, endpoint, methods=methods))
        return fn

    return deco


def _log_denied(request: Request, user: dict) -> None:
    try:
        db.insert("audit_logs", {"id": db.new_id(), "org_id": user["org_id"], "user_id": user["id"], "action": "owner_area.denied",
                                 "target": request.url.path, "ip_hash": pii_hash(client_ip(request)), "meta_json": "{}", "created_at": db.now_iso()})
    except Exception:
        pass


def audit(ctx: Ctx | None, action: str, target: str | None = None, meta: dict | None = None, org_id: str | None = None, user_id: str | None = None) -> None:
    db.insert("audit_logs", {
        "id": db.new_id(), "org_id": org_id or (ctx.user["org_id"] if ctx and ctx.user else None),
        "user_id": user_id or (ctx.user["id"] if ctx and ctx.user else None), "action": action, "target": target,
        "ip_hash": ctx.ip_hash() if ctx else None, "meta_json": json.dumps(meta or {}, ensure_ascii=False), "created_at": db.now_iso(),
    })


def demo_clause(ctx: Ctx, alias: str = "") -> tuple[str, list]:
    """Dados fictícios só aparecem quando o usuário liga a demonstração, e nunca misturados com reais."""
    col = f"{alias}.is_demo" if alias else "is_demo"
    return (f"{col} = ?", [1 if ctx.show_demo else 0])

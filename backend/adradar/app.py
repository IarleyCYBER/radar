"""Aplicação ASGI do ZEUS RADAR INTELIGENTE."""
from __future__ import annotations

import contextlib
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import __version__, db
from .config import get_settings
from .edge import EdgeGuard
from .http import ROUTES
from .routes import account, admin, intel, owner, performance  # noqa: F401  (registram as rotas)


async def health(request: Request) -> JSONResponse:
    try:
        db.scalar("SELECT 1")
        ok = True
    except Exception:
        ok = False
    return JSONResponse({"status": "ok" if ok else "degraded", "version": __version__, "env": get_settings().env}, status_code=200 if ok else 503)


async def config_public(request: Request) -> JSONResponse:
    from .services.subscription import plan
    p = plan()
    return JSONResponse({"version": __version__, "plan": {"name": p["name"], "price_cents": p["price_cents"], "currency": p["currency"], "trial_days": p["trial_days"]},
                         "terms_version": get_settings().terms_version, "requires_internet": True})


def _spa(request: Request) -> Response:
    dist = Path(get_settings().frontend_dist)
    path = request.path_params.get("path", "")
    f = (dist / path).resolve()
    if path and f.is_file() and dist.resolve() in f.parents:
        return FileResponse(f)
    index = dist / "index.html"
    if index.exists():
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return JSONResponse({"error": "Frontend não compilado. Execute deployment/build_frontend.sh"}, status_code=404)


async def spa(request: Request) -> Response:
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": {"code": "not_found", "message": "Rota não encontrada."}}, status_code=404)
    return _spa(request)


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope.get("path", "")

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                h = list(message.get("headers", []))
                if path.startswith("/api/"):
                    # respostas da API nunca podem ficar em cache de CDN/proxy (são por usuário)
                    h = [(k, v) for k, v in h if k.lower() not in (b"cache-control", b"etag", b"last-modified")]
                    h.append((b"cache-control", b"no-store"))
                h += [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"strict-origin-when-cross-origin"),
                      (b"x-frame-options", b"DENY"), (b"permissions-policy", b"camera=(), microphone=(), geolocation=()")]
                if not path.startswith("/api/") and path != "/t.js":
                    h.append((b"content-security-policy", b"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'"))
                if path.startswith("/api/track/"):
                    h += [(b"access-control-allow-origin", b"*"), (b"access-control-allow-headers", b"content-type"), (b"access-control-allow-methods", b"POST, OPTIONS")]
                if get_settings().is_production:
                    h.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                message["headers"] = h
            await send(message)

        if path.startswith("/api/track/") and scope["method"] == "OPTIONS":
            await send_wrapper({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})
            return
        await self.app(scope, receive, send_wrapper)


@contextlib.asynccontextmanager
async def lifespan(app):
    db.migrate()
    s = get_settings()
    from .agents.runtime import Worker, ensure_agents
    ensure_agents()
    if s.scheduler_enabled:
        from .services.monitoring import scheduler
        scheduler.start()
    worker = None
    if s.scheduler_enabled and s.agents_in_process:  # servidor único/local; na nuvem use backend/worker.py em processo próprio
        worker = Worker()
        worker.start_thread()
    yield
    if worker:
        worker.stop()


def create_app() -> Starlette:
    s = get_settings()
    routes = [Route("/api/health", health), Route("/api/config", config_public), *ROUTES,
              Route("/", spa), Route("/{path:path}", spa)]
    middleware = [Middleware(EdgeGuard), Middleware(SecurityHeaders),
                  Middleware(CORSMiddleware, allow_origins=[o for o in s.cors_origins if o], allow_methods=["*"], allow_headers=["*"], allow_credentials=False)]
    return Starlette(routes=routes, middleware=middleware, lifespan=lifespan)


app = create_app()

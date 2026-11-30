"""Motor atrás da Netlify: só requisições com assinatura válida do proxy, IP real do visitante e API sem cache."""
import time

import jwt
import pytest

from conftest import signup

SECRET = "segredo-do-proxy-com-32-caracteres!!"


def nf_sign(secret=SECRET, exp_in=60, iss="netlify"):
    return jwt.encode({"deploy_context": "production", "exp": int(time.time()) + exp_in, "iss": iss,
                       "netlify_id": "teste", "site_url": "https://zeusradar.netlify.app"}, secret, algorithm="HS256")


@pytest.fixture()
def edge_client(client):
    from adradar.config import get_settings
    get_settings().proxy_secret = SECRET
    yield client
    get_settings().proxy_secret = None


def test_direct_access_blocked_without_signature(edge_client):
    r = edge_client.get("/api/config")
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"
    assert edge_client.get("/").status_code == 403  # interface também só pelo domínio público


@pytest.mark.parametrize("token", [nf_sign(secret="outro-segredo-qualquer-32-caracteres"), nf_sign(exp_in=-600), nf_sign(iss="outro"), "lixo"])
def test_invalid_signatures_rejected(edge_client, token):
    assert edge_client.get("/api/config", headers={"x-nf-sign": token}).status_code == 403


def test_health_open_for_platform_checks(edge_client):
    assert edge_client.get("/api/health").status_code == 200


def test_signed_request_passes_and_uses_real_visitor_ip(edge_client):
    from adradar.security import rate_limiter
    r = edge_client.get("/api/config", headers={"x-nf-sign": nf_sign()})
    assert r.status_code == 200
    # cada visitante tem o próprio limite de login, mesmo chegando todos pelo mesmo proxy
    for i in range(25):
        r = edge_client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"},
                             headers={"x-nf-sign": nf_sign(), "x-nf-client-connection-ip": f"200.1.1.{i}"})
        assert r.status_code == 401, r.text
    for _ in range(21):
        r = edge_client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"},
                             headers={"x-nf-sign": nf_sign(), "x-nf-client-connection-ip": "200.9.9.9"})
    assert r.status_code == 429
    assert rate_limiter.blocked.get("login", 0) >= 1


def test_visitor_ip_header_ignored_without_valid_signature(client):
    # sem proxy configurado, o cabeçalho da Netlify é falsificável e não pode ser usado
    for i in range(25):
        r = client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"}, headers={"x-nf-client-connection-ip": f"10.0.0.{i}"})
    assert r.status_code == 429


def test_api_responses_never_cached(client):
    h, _ = signup(client)
    for path in ("/api/config", "/api/me"):
        r = client.get(path, headers=h)
        assert r.headers.get("cache-control") == "no-store", path
        assert "etag" not in r.headers and "last-modified" not in r.headers

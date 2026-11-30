"""Meta em 2026: versão v26.0, Login para Empresas (config_id), token da Ad Library vindo do login do proprietário,
cobertura UE + Reino Unido e mensagens claras quando a Meta recusa o acesso."""
import json
from urllib.parse import parse_qs, urlparse

import pytest

from conftest import signup


def _db():
    from adradar import db
    return db


def test_graph_version_default_is_current():
    from adradar.config import Settings
    assert Settings().meta_graph_version == "v26.0"


def test_oauth_url_scope_or_business_login_config(client, monkeypatch):
    from adradar.config import get_settings
    from adradar.integrations import meta_marketing as mm
    s = get_settings()
    monkeypatch.setattr(s, "meta_app_id", "123")
    monkeypatch.setattr(s, "public_base_url", "https://zeusradar.netlify.app")
    u = urlparse(mm.oauth_url("st"))
    q = parse_qs(u.query)
    assert u.path == "/v26.0/dialog/oauth" and q["scope"] == ["ads_read,business_management"] and "config_id" not in q
    assert q["redirect_uri"] == ["https://zeusradar.netlify.app/api/connect/meta/callback"]
    monkeypatch.setattr(s, "meta_login_config_id", "987")
    q = parse_qs(urlparse(mm.oauth_url("st")).query)
    assert q["config_id"] == ["987"] and "scope" not in q and q["response_type"] == ["code"]


def _connect_meta(org, token, expires_at=None, cid="cr"):
    from adradar.security import encrypt
    _db().insert("connector_credentials", {"id": cid, "org_id": org, "source_code": "meta_marketing", "encrypted_blob": encrypt(json.dumps({"access_token": token})),
                                           "expires_at": expires_at, "created_at": "x", "updated_at": "x"})


def test_ad_library_token_from_owner_login(client, monkeypatch):
    from adradar.config import get_settings
    from adradar.integrations import meta_ad_library as mal
    s = get_settings()
    assert mal.resolve_token() == (None, "nenhum")
    _, cli = signup(client, email="cliente@x.com", name="Cliente")
    _connect_meta(cli["org_id"], "tok-cliente", cid="c1")
    monkeypatch.setattr(s, "owner_emails", ["dono@zeus.test"])
    assert mal.resolve_token()[0] is None  # login de cliente nunca vira token da plataforma
    _, own = signup(client, email="dono@zeus.test", name="Dono")
    _connect_meta(own["org_id"], "tok-expirado", expires_at="2020-01-01T00:00:00Z", cid="c2")
    assert mal.resolve_token()[0] is None  # expirado é ignorado
    _db().execute("UPDATE connector_credentials SET expires_at = ? WHERE id = 'c2'", ("2099-01-01T00:00:00Z",))
    assert mal.resolve_token() == ("tok-expirado", "login do proprietário")
    monkeypatch.setattr(s, "meta_ad_library_token", "tok-servidor")
    assert mal.resolve_token() == ("tok-servidor", "servidor")  # variável do servidor tem prioridade


def test_monitor_collects_with_owner_login_token(client, monkeypatch):
    from adradar.config import get_settings
    from adradar.integrations import meta_ad_library as mal
    from adradar.services import monitoring
    monkeypatch.setattr(get_settings(), "owner_emails", ["dono@zeus.test"])
    h, own = signup(client, email="dono@zeus.test", name="Dono")
    _connect_meta(own["org_id"], "tok-dono", expires_at="2099-01-01T00:00:00Z")
    assert client.post("/api/monitors", headers=h, json={"name": "PT", "terms": ["curso"], "countries": ["PT"], "frequency_hours": 24}).status_code == 200
    seen = {}

    class R:
        status_code = 200
        def json(self):
            return {"data": [{"id": "77", "page_id": "5", "page_name": "Escola", "ad_creative_bodies": ["Curso online"], "ad_delivery_start_time": "2026-11-28"}]}

    class Http:
        def get(self, url, params=None, timeout=None):
            seen.update(url=url, token=(params or {}).get("access_token"))
            return R()

    real = mal.fetch
    monkeypatch.setattr(mal, "fetch", lambda q, token=None, session=None: real(q, token=token, session=Http()))
    res = monitoring.run_monitor(_db().one("SELECT * FROM monitors"))
    assert res["results"][0]["status"] == "success" and res["results"][0]["new"] == 1
    assert seen["token"] == "tok-dono" and "/v26.0/ads_archive" in seen["url"]


def test_coverage_includes_uk_and_suggests_portugal():
    from adradar.integrations import meta_ad_library as mal
    assert mal.coverage_note(["GB", "PT"]) is None
    note = mal.coverage_note(["BR"])
    assert "temas sociais" in note and "PT" in note


@pytest.mark.parametrize("err,expected", [
    ({"code": 10, "message": "Application does not have permission for this action", "error_subcode": 2332002}, "facebook.com/ID"),
    ({"code": 190, "message": "Error validating access token"}, "reconecte a Meta"),
    ({"code": 1, "message": "Erro qualquer"}, "Erro qualquer"),
])
def test_friendly_errors(err, expected):
    from adradar.integrations import meta_ad_library as mal

    class R:
        status_code = 400
        def json(self):
            return {"error": err}

    class Http:
        def get(self, *a, **k):
            return R()

    with pytest.raises(mal.AdLibraryError) as e:
        list(mal.fetch(mal.Query(terms="x", countries=["PT"]), token="t", session=Http()))
    assert expected in str(e.value)


def test_owner_console_runtime_info_in_production(client, monkeypatch):
    from adradar.config import get_settings
    from adradar.agents import runtime
    from adradar.routes.owner import _runtime_info
    monkeypatch.setattr(get_settings(), "env", "production")
    info = _runtime_info({"agents"})
    assert info["note"] is None and "24 h no servidor de produção" in info["info"]
    assert "Nenhum worker" in _runtime_info(set())["note"]
    monkeypatch.setattr(get_settings(), "env", "development")
    assert "servidor local" in _runtime_info({"agents"})["note"]
    assert _runtime_info({"cloud-worker"})["note"] is None
    assert runtime  # módulo importável junto com a rota

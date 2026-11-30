import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
# Nenhuma variável do ambiente real pode vazar para os testes (ex.: banco de produção)
_INSIDE_AGENT = os.environ.get("ZEUS_INSIDE_AGENT_TESTS")
for _k in [k for k in os.environ if k.startswith(("ZEUS_", "ADRADAR_", "MP_", "STRIPE_", "META_"))]:
    del os.environ[_k]
os.environ["ADRADAR_SCHEDULER"] = "0"
if _INSIDE_AGENT:
    os.environ["ZEUS_INSIDE_AGENT_TESTS"] = "1"  # trava de profundidade: a suíte executada por agente não dispara outra
os.environ.setdefault("ADRADAR_ADMIN_EMAILS", "admin@adradar.test")


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # isola o banco de teste em AMBOS os prefixos (ZEUS_ tem prioridade sobre ADRADAR_)
    for prefix in ("ZEUS_", "ADRADAR_"):
        monkeypatch.setenv(prefix + "DB_PATH", str(tmp_path / "t.db"))
        monkeypatch.setenv(prefix + "ENV", "development")
    from adradar import db
    from adradar.config import reset_settings
    from adradar.security import rate_limiter
    from adradar.services import collector, mailer
    db.close()
    reset_settings()
    rate_limiter.reset()
    mailer.OUTBOX.clear()
    collector._niches_cache = None
    from starlette.testclient import TestClient
    from adradar.app import app
    with TestClient(app) as c:
        yield c
    db.close()


def signup(client, email="ana@teste.com", password="senhaForte1", name="Ana"):
    r = client.post("/api/auth/signup", json={"name": name, "email": email, "password": password, "accept_terms": True, "accept_privacy": True})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}, r.json()["user"]

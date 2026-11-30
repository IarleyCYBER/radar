"""ZEUS: Mercado Pago, privacidade da central, agentes, autocorreção (níveis 1/2/3), 429, checkouts, proxy."""
import json
import os
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from conftest import signup


def _db():
    from adradar import db
    return db


def owner(client, monkeypatch, email="dono@zeus.test"):
    from adradar.config import get_settings
    monkeypatch.setattr(get_settings(), "owner_emails", [email])
    return signup(client, email=email, name="Dono")


# ---------------- Mercado Pago ----------------

class FakeMP:
    """Simula a API do Mercado Pago (respostas no formato documentado)."""

    def __init__(self, resources):
        self.resources, self.calls = resources, []

    def request(self, method, url, json=None, headers=None, timeout=None):
        self.calls.append((method, url, json, headers))
        path = url.split("api.mercadopago.com")[1]

        class R:
            def __init__(s, body, status=200):
                s._b, s.status_code, s.content, s.headers = body, status, b"x", {}

            def json(s):
                return s._b
        if method == "POST" and path == "/preapproval":
            return R({"id": "pre_123", "init_point": "https://www.mercadopago.com.br/subscriptions/checkout?preapproval_id=pre_123",
                      "sandbox_init_point": "https://sandbox.mercadopago.com.br/subscriptions/checkout?preapproval_id=pre_123"})
        if method == "PUT":
            self.resources[path] = {**self.resources.get(path, {}), **(json or {})}
            return R(self.resources[path])
        if path in self.resources:
            return R(self.resources[path])
        return R({"message": "not found"}, 404)


def _mp(monkeypatch, resources):
    from adradar.config import get_settings
    from adradar.payments.mercadopago_provider import MercadoPagoProvider
    from adradar.services import subscription
    s = get_settings()
    monkeypatch.setattr(s, "mp_access_token", "TEST-123")
    monkeypatch.setattr(s, "mp_webhook_secret", "mpsecret")
    fake = FakeMP(resources)
    subscription.set_provider("mercadopago", MercadoPagoProvider(fake))
    return fake


def _mp_post(client, topic, data_id, secret="mpsecret", req="req-1", ts=None):
    from adradar.payments.mercadopago_provider import sign
    body = json.dumps({"type": topic, "data": {"id": data_id}, "live_mode": False}).encode()
    return client.post(f"/api/webhooks/billing/mercadopago?type={topic}&data.id={data_id}", content=body,
                       headers={"x-signature": sign(data_id, req, secret, ts), "x-request-id": req, "content-type": "application/json"})


def test_mp_signature_manifest_and_replay():
    from adradar.payments.mercadopago_provider import build_manifest, sign, verify_signature
    assert build_manifest("ABC123", "r1", "100") == "id:abc123;request-id:r1;ts:100;"  # data.id alfanumérico em minúsculas (doc oficial)
    sig = sign("123", "r1", "s")
    assert verify_signature(sig, "r1", "123", "s")
    assert not verify_signature(sig, "r2", "123", "s") and not verify_signature(sig, "r1", "124", "s") and not verify_signature(sig, "r1", "123", "x")
    old = sign("123", "r1", "s", ts=int(time.time()) - 3600)
    assert not verify_signature(old, "r1", "123", "s")  # repetição antiga rejeitada


def test_mp_full_subscription_flow(client, monkeypatch):
    from adradar.services import subscription
    h, u = signup(client)
    fake = _mp(monkeypatch, {})
    try:
        r = client.post("/api/subscription/checkout", headers=h).json()
        assert r["provider"] == "mercadopago" and "sandbox.mercadopago" in r["url"]
        sent = fake.calls[0][2]
        assert sent["external_reference"] == u["org_id"] and sent["auto_recurring"]["transaction_amount"] == 69.9 and sent["auto_recurring"]["currency_id"] == "BRL"
        trial_end = _db().scalar("SELECT trial_end FROM subscriptions")
        assert sent["auto_recurring"]["start_date"][:16] == trial_end[:16]  # 1ª cobrança só no fim do teste
        assert "X-Idempotency-Key" in fake.calls[0][3]
        # webhook com assinatura inválida é recusado
        assert _mp_post(client, "subscription_preapproval", "pre_123", secret="errado").status_code == 400
        # o navegador "dizer" que pagou não libera nada: só o recurso consultado na API
        fake.resources["/preapproval/pre_123"] = {"id": "pre_123", "status": "pending", "external_reference": u["org_id"]}
        assert _mp_post(client, "subscription_preapproval", "pre_123").json().get("ignored")
        fake.resources["/preapproval/pre_123"] = {"id": "pre_123", "status": "authorized", "external_reference": u["org_id"], "payer_id": 9, "payment_method_id": "master"}
        assert _mp_post(client, "subscription_preapproval", "pre_123").status_code == 200
        s = client.get("/api/subscription", headers=h).json()["subscription"]
        assert s["billing_authorized"] and s["status"] == "trialing" and s["payment_method"]["brand"] == "master"
        assert client.get("/api/subscription", headers=h).json()["payments"] == []
        # cobrança aprovada após o teste
        now = datetime.now(timezone.utc).isoformat()
        fake.resources["/authorized_payments/777"] = {"id": 777, "status": "processed", "preapproval_id": "pre_123", "transaction_amount": 69.9, "currency_id": "BRL",
                                                     "debit_date": now, "payment": {"id": 999, "status": "approved"}}
        assert _mp_post(client, "subscription_authorized_payment", "777", req="r2").status_code == 200
        assert _mp_post(client, "subscription_authorized_payment", "777", req="r3").json().get("duplicate")  # reenvio
        sub = client.get("/api/subscription", headers=h).json()
        assert sub["subscription"]["status"] == "active" and len(sub["payments"]) == 1 and sub["payments"][0]["amount_cents"] == 6990 and sub["payments"][0]["is_test"] == 1
        # cancelamento consulta e atualiza a assinatura no Mercado Pago
        client.post("/api/subscription/cancel", headers=h)
        assert fake.resources["/preapproval/pre_123"]["status"] == "cancelled"
    finally:
        from adradar.payments.mercadopago_provider import MercadoPagoProvider
        subscription.set_provider("mercadopago", MercadoPagoProvider())


def test_mp_not_configured_falls_back_to_sandbox_only_in_dev(client):
    h, u = signup(client)
    assert client.post("/api/subscription/checkout", headers=h).json()["provider"] == "sandbox"


def test_production_requires_public_https_url(monkeypatch):
    from adradar.config import Settings
    env = {"ZEUS_ENV": "production", "ZEUS_JWT_SECRET": "x" * 40, "ZEUS_HASH_SALT": "y" * 20, "ZEUS_ENCRYPTION_KEY": "k"}
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("ZEUS_PUBLIC_URL", "http://127.0.0.1:8765")
    with pytest.raises(RuntimeError, match="HTTPS"):
        Settings()
    monkeypatch.setenv("ZEUS_PUBLIC_URL", "https://api.zeusradar.com.br")
    s = Settings()
    assert s.allow_sandbox_payments is False and s.env == "production"


# ---------------- Privacidade da central ----------------

def test_owner_area_invisible_to_clients_and_admins(client, monkeypatch):
    from adradar.config import get_settings
    hc, _ = signup(client, email="cliente@x.com")
    ha, ua = signup(client, email="admin@adradar.test")
    assert ua["role"] == "admin"
    hown, uown = owner(client, monkeypatch)
    assert uown["is_owner"] and not ua.get("is_owner")
    paths = ["/api/owner/zeus/state", "/api/owner/console/app.js", "/api/owner/zeus/healing", "/api/owner/zeus/logs", "/api/owner/zeus/agents/zeus_master"]
    for p in paths:
        for h in (hc, ha, {}):
            r = client.get(p, headers=h)
            assert r.status_code in (401, 404), (p, r.status_code)
            assert "agent" not in r.text.lower() or r.status_code == 401
    assert client.post("/api/owner/zeus/agents/zeus_master/pause", headers=ha).status_code == 404
    assert _db().scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'owner_area.denied'") >= 8
    assert client.get("/api/owner/zeus/state", headers=hown).status_code == 200
    js = client.get("/api/owner/console/app.js", headers=hown)
    assert js.status_code == 200 and "COMMAND CENTER" in js.text
    public = open(os.path.join(get_settings().frontend_dist, "app.js"), encoding="utf-8").read()
    for secret_word in ("COMMAND CENTER", "AUTO FIXER", "/api/owner/zeus"):
        assert secret_word not in public  # o pacote dos clientes não revela os agentes


# ---------------- Agentes ----------------

def test_agents_cycle_real_tasks_and_handoffs(client, monkeypatch):
    from adradar.agents import runtime
    h, _ = owner(client, monkeypatch)
    runtime.schedule_master()
    res = runtime.run_pending(80)
    assert len(res) >= 18 and all(r["status"] == "done" for r in res)
    st = client.get("/api/owner/zeus/state", headers=h).json()
    assert len(st["agents"]) == 18
    assert {a["code"]: a["status"] for a in st["agents"]}["meta_intelligence"] == "waiting_credentials"  # estado verdadeiro
    kinds = {e["kind"] for e in st["events"]}
    assert {"task_started", "step", "handoff", "task_done"} <= kinds
    h0 = next(e for e in st["events"] if e["kind"] == "handoff")
    assert h0["agent_code"] == "zeus_master" and h0["to_agent"] and h0["data"]["new_task_id"]
    # cursor incremental
    st2 = client.get(f"/api/owner/zeus/state?since={st['cursor']}", headers=h).json()
    assert st2["events"] == []


def test_pause_is_cooperative_resume_restart_and_run(client, monkeypatch):
    from adradar.agents import runtime
    h, _ = owner(client, monkeypatch)
    tid = runtime.enqueue("data_validator", "periodic", "Teste")
    t = runtime.claim_next("w1", set())
    assert t["id"] == tid
    runtime.pause("data_validator", "dono")
    out = runtime.execute(t)  # o primeiro passo detecta a pausa
    assert out["status"] == "paused" and _db().scalar("SELECT status FROM agent_tasks WHERE id = ?", (tid,)) == "queued"
    assert runtime.claim_next("w1", set()) is None  # pausado não recebe tarefas
    assert client.post("/api/owner/zeus/agents/data_validator/run", headers=h).status_code == 409
    client.post("/api/owner/zeus/agents/data_validator/resume", headers=h)
    assert runtime.run_pending(5)[0]["status"] == "done"
    r = client.post("/api/owner/zeus/agents/offer_hunter/run", headers=h).json()
    assert r["task_id"] and _db().scalar("SELECT priority FROM agent_tasks WHERE id = ?", (r["task_id"],)) == 1
    client.post("/api/owner/zeus/agents/offer_hunter/restart", headers=h)
    assert _db().scalar("SELECT status FROM agent_tasks WHERE id = ?", (r["task_id"],)) == "cancelled"
    client.put("/api/owner/zeus/agents/offer_hunter/settings", headers=h, json={"priority": 2, "interval_minutes": 30})
    assert _db().one("SELECT priority, interval_minutes FROM agents WHERE code = 'offer_hunter'") == {"priority": 2, "interval_minutes": 30}


def test_atomic_claim_with_concurrent_workers(client):
    from adradar.agents import runtime
    for c in ("offer_hunter", "data_validator", "creative_analyst", "trend_detector"):
        runtime.enqueue(c, "periodic", "x")
    claimed, lock = [], threading.Lock()

    def worker(i):
        from adradar import db
        while True:
            t = runtime.claim_next(f"w{i}", set())
            if not t:
                break
            with lock:
                claimed.append(t["id"])
        db.close()
    ths = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    assert len(claimed) == len(set(claimed)) == 4  # nenhuma tarefa pega por dois workers


def test_failed_task_retries_with_backoff_and_logs_error(client, monkeypatch):
    from adradar.agents import handlers, runtime
    monkeypatch.setitem(handlers.HANDLERS, "offer_hunter", lambda ctx: 1 / 0)
    tid = runtime.enqueue("offer_hunter", "periodic", "Vai falhar")
    out = runtime.run_pending(3)
    assert out[0]["status"] == "error"
    t = _db().one("SELECT status, attempts, run_after FROM agent_tasks WHERE id = ?", (tid,))
    assert t["status"] == "queued" and t["attempts"] == 1 and t["run_after"] > _db().now_iso()  # nova tentativa adiada
    assert _db().scalar("SELECT COUNT(*) FROM app_errors WHERE path LIKE 'agent:offer_hunter%'") == 1


# ---------------- Autocorreção ----------------

def test_self_healing_level1_stuck_tasks_full_flow(client, monkeypatch):
    from adradar.agents import runtime
    h, _ = owner(client, monkeypatch)
    tid = runtime.enqueue("report_generator", "periodic", "Ficou presa")
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    _db().execute("UPDATE agent_tasks SET status = 'running', claimed_by = 'worker-morto', started_at = ? WHERE id = ?", (old, tid))
    runtime.enqueue("system_guardian", "periodic", "check")
    runtime.run_pending(30)  # guardião detecta -> auto fixer corrige -> test agent valida
    inc = _db().one("SELECT * FROM incidents WHERE fingerprint = 'tasks:stuck'")
    fix = _db().one("SELECT * FROM fix_actions WHERE incident_id = ?", (inc["id"],))
    assert fix["level"] == 1 and fix["status"] == "validated" and inc["status"] == "resolved"
    assert _db().scalar("SELECT status FROM agent_tasks WHERE id = ?", (tid,)) in ("queued", "done")
    kinds = [e["kind"] for e in _db().rows("SELECT kind FROM agent_events ORDER BY id")]
    assert "fix_started" in kinds and "fix_applied" in kinds and "test_passed" in kinds


def test_self_healing_rollback_when_verification_fails(client, monkeypatch):
    from adradar.agents import healing, runtime
    runtime.enqueue("report_generator", "periodic", "x")
    tid = _db().scalar("SELECT id FROM agent_tasks")
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    _db().execute("UPDATE agent_tasks SET status = 'running', claimed_by = 'w', started_at = ? WHERE id = ?", (old, tid))
    label, act, _, rb = healing.PLAYBOOKS["reset_stuck_tasks"]
    monkeypatch.setitem(healing.PLAYBOOKS, "reset_stuck_tasks", (label, act, lambda b, p: (False, "verificação forçada a falhar"), rb))
    runtime.enqueue("system_guardian", "periodic", "check")
    runtime.run_pending(30)
    fix = _db().one("SELECT * FROM fix_actions WHERE level = 1")
    assert fix["status"] == "rolled_back"
    assert _db().scalar("SELECT status FROM agent_tasks WHERE id = ?", (tid,)) == "running"  # estado anterior restaurado
    assert _db().scalar("SELECT status FROM incidents WHERE fingerprint = 'tasks:stuck'") == "escalated"


def test_bug_hunter_groups_errors_and_escalates_unknown(client, monkeypatch):
    from adradar.agents import runtime
    from adradar.services import mailer
    owner(client, monkeypatch)
    tb = 'Traceback (most recent call last):\n  File "/app/x.py", line 10, in f\n    1/0\nZeroDivisionError: division by zero'
    for _ in range(3):
        _db().insert("app_errors", {"id": _db().new_id(), "path": "/api/x", "error": tb, "created_at": _db().now_iso()})
    _db().insert("app_errors", {"id": _db().new_id(), "path": "/api/y", "error": "sqlite3.OperationalError: database is locked", "created_at": _db().now_iso()})
    runtime.enqueue("bug_hunter", "periodic", "x")
    runtime.run_pending(20)
    incs = {i["kind"]: i for i in _db().rows("SELECT * FROM incidents")}
    assert incs["code_error"]["occurrences"] == 3 and incs["code_error"]["status"] == "escalated"
    assert _db().one("SELECT status, level FROM fix_actions WHERE incident_id = ?", (incs["code_error"]["id"],)) == {"status": "awaiting_patch", "level": 2}
    assert incs["db_lock"]["status"] == "resolved"  # procedimento nível 1 (checkpoint) aplicado e validado
    assert any("Incidente nível 2" in m["subject"] for m in mailer.OUTBOX)


def test_level3_never_automatic(client, monkeypatch):
    from adradar.agents import healing, runtime
    h, _ = owner(client, monkeypatch)
    _db().execute("UPDATE users SET role = 'admin' WHERE email = 'dono@zeus.test'")
    signup(client, email="intruso@x.com")
    _db().execute("UPDATE users SET role = 'admin' WHERE email = 'intruso@x.com'")
    runtime.enqueue("security_guardian", "periodic", "x")
    runtime.run_pending(5)
    fx = _db().one("SELECT * FROM fix_actions WHERE level = 3")
    assert fx and fx["status"] == "escalated"
    assert _db().scalar("SELECT role FROM users WHERE email = 'intruso@x.com'") == "admin"  # o agente NÃO altera permissões
    r = client.post(f"/api/owner/zeus/fixes/{fx['id']}/approve", headers=h).json()
    assert r["status"] == "approved_manual" and "manualmente" in r["note"]


def _git_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "tests" / "backend").mkdir(parents=True)
    (repo / "calc.py").write_text("def soma(a, b):\n    return a - b\n")
    (repo / "tests" / "backend" / "test_calc.py").write_text("import sys, os\nsys.path.insert(0, os.getcwd())\nfrom calc import soma\n\ndef test_soma():\n    assert soma(2, 3) == 5\n")
    for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"]):
        subprocess.run(["git", *cmd], cwd=repo, check=True)
    return repo


GOOD_PATCH = """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def soma(a, b):
-    return a - b
+    return a + b
"""
BAD_PATCH = """diff --git a/tests/backend/test_calc.py b/tests/backend/test_calc.py
--- a/tests/backend/test_calc.py
+++ b/tests/backend/test_calc.py
@@ -4,2 +4,3 @@ from calc import soma

+@pytest.mark.skip
 def test_soma():
"""


def test_level2_patch_pipeline_isolated_review_tests_approval_rollback(client, monkeypatch, tmp_path):
    from adradar.agents import runtime
    from adradar.config import get_settings
    repo = _git_repo(tmp_path)
    monkeypatch.setattr(get_settings(), "repo_dir", str(repo))
    monkeypatch.setenv("ZEUS_ALLOW_NESTED_TESTS", "1")
    h, _ = owner(client, monkeypatch)
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    fid = client.post("/api/owner/zeus/fixes", headers=h, json={"description": "Corrige soma", "patch": GOOD_PATCH}).json()["fix_id"]
    runtime.run_pending(10)  # auto fixer (ramo isolado) -> code reviewer -> test agent
    fx = _db().one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    assert fx["status"] == "pending_approval", fx
    assert json.loads(fx["test_json"])["passed"] == 1
    assert "a - b" in (repo / "calc.py").read_text()  # código principal intocado antes da aprovação
    r = client.post(f"/api/owner/zeus/fixes/{fid}/approve", headers=h).json()
    assert r["status"] == "applied" and "a + b" in (repo / "calc.py").read_text()
    r = client.post(f"/api/owner/zeus/fixes/{fid}/rollback", headers=h).json()
    assert r["status"] == "rolled_back" and "a - b" in (repo / "calc.py").read_text()
    log = subprocess.run(["git", "log", "--oneline"], cwd=repo, capture_output=True, text=True).stdout
    assert "Revert" in log and base[:7] in subprocess.run(["git", "log", "--format=%h"], cwd=repo, capture_output=True, text=True).stdout
    # patch que desativa teste é barrado na revisão
    bad = client.post("/api/owner/zeus/fixes", headers=h, json={"description": "Pula teste", "patch": BAD_PATCH}).json()["fix_id"]
    runtime.run_pending(10)
    fb = _db().one("SELECT status, review_json FROM fix_actions WHERE id = ?", (bad,))
    assert fb["status"] == "rejected_by_review" and "desativa testes" in fb["review_json"]
    assert "zeus-fix" not in subprocess.run(["git", "branch"], cwd=repo, capture_output=True, text=True).stdout  # ramos limpos


# ---------------- 429, proxy, checkouts ----------------

def test_rate_limit_returns_retry_after(client):
    for _ in range(20):
        client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"})
    r = client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"})
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    from adradar.security import rate_limiter
    assert rate_limiter.blocked.get("login", 0) >= 1


def test_forwarded_for_not_trusted_by_default(client):
    from adradar.security import rate_limiter
    for i in range(25):  # trocar X-Forwarded-For não burla o limite sem proxy confiável
        r = client.post("/api/auth/login", json={"email": "x@x.com", "password": "y"}, headers={"x-forwarded-for": f"10.0.0.{i}"})
    assert r.status_code == 429


def test_checkout_states_event_log_and_rotation(client):
    from adradar.integrations import checkouts  # noqa
    h, u = signup(client)
    st = {c["platform"]: c for c in client.get("/api/connections", headers=h).json()["checkouts"]}
    assert st["hotmart"]["state"] == "nao_configurada"
    conn = client.post("/api/connect/checkouts/hotmart", headers=h, json={"secret": "hottok123"}).json()
    c = next(x for x in conn["checkouts"] if x["platform"] == "hotmart")
    assert c["state"] == "aguardando_primeiro_evento"
    url = c["webhook_url"][c["webhook_url"].index("/api/"):]
    client.post(url, json={"event": "PURCHASE_APPROVED"}, headers={"x-hotmart-hottok": "errado"})
    c = next(x for x in client.get("/api/connections", headers=h).json()["checkouts"] if x["platform"] == "hotmart")
    assert c["state"] == "erro_autenticacao" and c["counters"]["events_invalid"] == 1
    ev = {"id": "e1", "event": "PURCHASE_APPROVED", "data": {"purchase": {"transaction": "HP1", "order_date": 1764000000000, "approved_date": 1764000000000, "price": {"value": 50}}}}
    client.post(url, json=ev, headers={"x-hotmart-hottok": "hottok123"})
    client.post(url, json={"id": "e2", "event": "SUBSCRIPTION_CANCELLATION", "data": {}}, headers={"x-hotmart-hottok": "hottok123"})
    c = next(x for x in client.get("/api/connections", headers=h).json()["checkouts"] if x["platform"] == "hotmart")
    assert c["state"] == "recebendo_eventos" and c["counters"]["events_ok"] == 2
    log = client.get("/api/connect/checkouts/hotmart/events", headers=h).json()["items"]
    assert {e["status"] for e in log} >= {"processed", "assinatura_cancelada", "invalid_signature"}
    new = next(x for x in client.post("/api/connect/checkouts/hotmart/rotate", headers=h).json()["checkouts"] if x["platform"] == "hotmart")
    assert new["webhook_url"] != c["webhook_url"]
    assert client.post(url, json=ev, headers={"x-hotmart-hottok": "hottok123"}).status_code == 404  # URL antiga invalidada


def test_business_timezone_today():
    from adradar import db
    from zoneinfo import ZoneInfo
    assert db.today() == datetime.now(ZoneInfo("America/Sao_Paulo")).date()


def test_test_agent_never_touches_real_database(client, monkeypatch, tmp_path):
    """Regressão do defeito encontrado no E2E: a suíte executada pelo TEST AGENT contaminou o banco real."""
    if os.environ.get("ZEUS_INSIDE_AGENT_TESTS"):
        pytest.skip("já é a execução aninhada disparada por este próprio teste")
    from adradar.agents import runtime
    from adradar.config import get_settings
    monkeypatch.setenv("ZEUS_ALLOW_NESTED_TESTS", "1")
    monkeypatch.setattr(get_settings(), "repo_dir", os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    monkeypatch.setenv("ZEUS_DB_PATH", get_settings().database_path)  # simula o servidor real com a variável nova
    before = {t: _db().scalar(f"SELECT COUNT(*) FROM {t}") for t in ("users", "ads", "orders")}
    runtime.enqueue("test_agent", "periodic", "Regressão")
    out = runtime.run_pending(2)
    assert out[0]["status"] == "done" and "passed" in _db().scalar("SELECT last_result FROM agents WHERE code = 'test_agent'")
    assert {t: _db().scalar(f"SELECT COUNT(*) FROM {t}") for t in ("users", "ads", "orders")} == before

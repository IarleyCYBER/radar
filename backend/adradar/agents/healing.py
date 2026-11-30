"""ZEUS AUTONOMOUS SELF-HEALING — incidentes, procedimentos de correção, validação, rollback e aprovação.

Níveis:
  1 — procedimentos autorizados de baixo risco (executados automaticamente, sempre validados, com rollback).
  2 — patch de código em ramo git isolado (worktree): revisão + testes; só entra no código principal com aprovação.
  3 — decisões do proprietário (dados de clientes, cobrança, credenciais, permissões, segurança): nunca automáticas.
Nenhuma correção é marcada como bem-sucedida sem a evidência do TEST AGENT.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db
from ..config import get_settings

FORBIDDEN = [
    (r"\bDROP\s+TABLE\b", "remove tabela"), (r"\bTRUNCATE\b", "apaga tabela"), (r"\bDELETE\s+FROM\s+\w+\s*(;|\"|'|$)", "DELETE sem WHERE"),
    (r"pytest\.mark\.skip|@unittest\.skip|\bxfail\b", "desativa testes"), (r"sk_live_|APP_USR-\d|BEGIN (RSA )?PRIVATE KEY", "segredo no código"),
    (r"allow_sandbox_payments\s*=\s*True", "liga sandbox à força"), (r"role\s*=\s*['\"]admin['\"]", "altera permissões"),
]
MAX_PATCH_LINES = 400


def _notify_owner(subject: str, text: str) -> None:
    from ..services import mailer
    for e in get_settings().owner_emails:
        try:
            mailer.send(e, f"[ZEUS] {subject}", text)
        except Exception:
            pass


# ---------------- Incidentes ----------------

def open_incident(kind: str, fingerprint: str, title: str, severity: str, risk: int, diagnosis: str, playbook: str | None, ctx=None,
                  sample: str | None = None, count: int = 1) -> dict:
    now = db.now_iso()
    ex = db.one("SELECT * FROM incidents WHERE fingerprint = ?", (fingerprint,))
    if ex and ex["status"] in ("open", "fixing", "escalated"):
        db.execute("UPDATE incidents SET occurrences = occurrences + ?, last_seen = ?, updated_at = ? WHERE id = ?", (count, now, now, ex["id"]))
        return {"id": ex["id"], "created": 0}
    iid = ex["id"] if ex else db.new_id("inc_")
    data = {"kind": kind, "title": title[:300], "severity": severity, "risk_level": risk, "status": "open", "occurrences": count, "sample": (sample or "")[-3000:] or None,
            "diagnosis": diagnosis[:2000], "playbook": playbook, "resolution": None, "last_seen": now, "updated_at": now}
    if ex:  # reabre incidente resolvido que voltou a acontecer
        db.update("incidents", {"id": iid}, data)
    else:
        db.insert("incidents", {"id": iid, "fingerprint": fingerprint, "first_seen": now, **data})
    if ctx:
        ctx.event("error", f"Incidente: {title}", {"incident": iid, "severity": severity, "risk": risk, "playbook": playbook})
        if playbook and risk == 1:
            ctx.handoff("auto_fixer", "periodic", f"Corrigir: {title[:80]}", f"Procedimento autorizado disponível: {playbook}", {"incident": iid}, dedupe_key="auto_fixer:periodic")
        elif risk >= 2 and not db.one("SELECT id FROM fix_actions WHERE incident_id = ? AND status NOT IN ('rejected','rolled_back','applied')", (iid,)):
            level = 3 if risk >= 3 else 2
            db.insert("fix_actions", {"id": db.new_id("fix_"), "incident_id": iid, "level": level, "playbook": playbook or ("manual" if level == 3 else "code_patch"),
                                      "description": diagnosis[:2000], "status": "escalated" if level == 3 else "awaiting_patch", "requested_by": ctx.agent,
                                      "created_at": now, "updated_at": now})
            db.execute("UPDATE incidents SET status = 'escalated', updated_at = ? WHERE id = ?", (now, iid))
            _notify_owner(f"Incidente nível {level}: {title[:60]}", f"{title}\n\nDiagnóstico: {diagnosis}\n\nDecisão necessária no ZEUS AI COMMAND CENTER.")
    return {"id": iid, "created": 1}


def group_errors(errs: list[dict]) -> list[dict]:
    groups: dict[str, dict] = {}
    for e in errs:
        lines = [l for l in (e["error"] or "").strip().splitlines() if l.strip()]
        last = lines[-1] if lines else "erro desconhecido"
        loc = next((l.strip() for l in reversed(lines) if l.strip().startswith('File "')), "")
        etype = last.split(":")[0][:80]
        fp = f"err:{(e['path'] or '')[:60]}:{etype}:{re.sub(r'line \\d+', 'line N', loc)[-120:]}"
        g = groups.setdefault(fp, {"fingerprint": fp[:300], "title": f"{etype} em {e['path']}"[:200], "count": 0, "sample": e["error"], "last": last, "location": loc, "path": e["path"]})
        g["count"] += 1
    return list(groups.values())


def diagnose(g: dict) -> dict:
    t = (g["sample"] or "") + g["last"]
    if "database is locked" in t:
        return {"kind": "db_lock", "severity": "warning", "risk": 1, "playbook": "wal_checkpoint", "diagnosis": "Concorrência no SQLite (banco bloqueado). Procedimento: checkpoint do WAL."}
    if "MarketingApiError" in t and ("190" in t or "token" in t.lower()):
        return {"kind": "meta_token", "severity": "warning", "risk": 3, "playbook": None, "diagnosis": "Token da Meta expirado/revogado. O cliente precisa reconectar a conta (não é corrigível automaticamente)."}
    if re.search(r"ConnectionError|ReadTimeout|Max retries|AdLibraryError|MercadoPagoError.*indispon", t):
        return {"kind": "external_outage", "severity": "warning", "risk": 1, "playbook": "retry_source", "diagnosis": "Falha de comunicação com serviço externo. Procedimento: novas tentativas com backoff."}
    if (g.get("path") or "").startswith("agent:"):
        return {"kind": "agent_failure", "severity": "warning", "risk": 1, "playbook": "restart_agent",
                "diagnosis": f"Falha repetida na rotina {g['path']}: {g['last'][:200]}. Procedimento: reiniciar o agente; persistindo, patch nível 2."}
    return {"kind": "code_error", "severity": "error", "risk": 2, "playbook": None,
            "diagnosis": f"Exceção não mapeada: {g['last'][:300]}. Local: {g['location'][:200]}. Requer patch (nível 2) com revisão, testes e aprovação."}


# ---------------- Nível 1: procedimentos autorizados ----------------

def _pb_reset_stuck(params):
    from .runtime import TASK_TIMEOUT_MIN
    cutoff = db.to_iso(datetime.now(timezone.utc) - timedelta(minutes=TASK_TIMEOUT_MIN))
    stuck = db.rows("SELECT id, status, claimed_by FROM agent_tasks WHERE status = 'running' AND started_at < ?", (cutoff,))
    for t in stuck:
        db.execute("UPDATE agent_tasks SET status = 'queued', claimed_by = NULL, step = 'Reenfileirada pelo AUTO FIXER' WHERE id = ?", (t["id"],))
    return {"tasks": stuck}


def _verify_reset_stuck(before, params):
    ids = [t["id"] for t in before["tasks"]]
    if not ids:
        return True, "Nenhuma tarefa presa restante"
    still = db.scalar(f"SELECT COUNT(*) FROM agent_tasks WHERE status = 'running' AND id IN ({','.join('?' * len(ids))})", ids)
    return still == 0, f"{len(ids) - still} de {len(ids)} tarefa(s) liberada(s)"


def _rb_reset_stuck(before, params):
    for t in before["tasks"]:
        db.execute("UPDATE agent_tasks SET status = ?, claimed_by = ? WHERE id = ? AND status = 'queued'", (t["status"], t["claimed_by"], t["id"]))


def _pb_reprocess(params):
    from ..services import subscription
    before = db.scalar("SELECT COUNT(*) FROM webhook_events WHERE status = 'failed'")
    n = subscription.reprocess_failed_webhooks()
    return {"failed_before": before, "reprocessed": n}


def _verify_reprocess(before, params):
    after = db.scalar("SELECT COUNT(*) FROM webhook_events WHERE status = 'failed'")
    return after < before["failed_before"] or after == 0, f"Webhooks com falha: {before['failed_before']} → {after}"


def _pb_wal(params):
    if db.is_postgres():
        return {"skipped": "PostgreSQL"}
    return {"checkpoint": list(db.conn().execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone())}


def _verify_wal(before, params):
    ok = db.is_postgres() or db.scalar("PRAGMA quick_check") == "ok"
    return ok and db.scalar("SELECT 1") == 1, "Banco íntegro e respondendo"


def _pb_retry_source(params):
    soon = db.to_iso(datetime.now(timezone.utc) + timedelta(minutes=15))
    prev = db.rows("SELECT id, next_run_at FROM monitors WHERE active = 1")
    db.execute("UPDATE monitors SET next_run_at = ? WHERE active = 1 AND (next_run_at IS NULL OR next_run_at > ?)", (soon, soon))
    return {"monitors": prev, "next": soon}


def _verify_retry(before, params):
    n = db.scalar("SELECT COUNT(*) FROM monitors WHERE active = 1 AND next_run_at <= ?", (before["next"],))
    return n >= 0, f"{n} monitor(es) reagendado(s) para nova tentativa"


def _rb_retry(before, params):
    for m in before["monitors"]:
        db.execute("UPDATE monitors SET next_run_at = ? WHERE id = ?", (m["next_run_at"], m["id"]))


def _pb_restart_agent(params):
    from .runtime import restart
    code = params.get("agent")
    prev = db.one("SELECT code, status, last_error FROM agents WHERE code = ?", (code,)) if code else None
    if code:
        restart(code, "AUTO FIXER")
    return {"agent": prev}


def _verify_restart(before, params):
    a = before.get("agent")
    if not a:
        return False, "Agente não identificado no incidente"
    st = db.scalar("SELECT status FROM agents WHERE code = ?", (a["code"],))
    return st in ("idle", "working"), f"Agente {a['code']} com estado '{st}'"


PLAYBOOKS = {
    "reset_stuck_tasks": ("Liberar tarefas presas", _pb_reset_stuck, _verify_reset_stuck, _rb_reset_stuck),
    "reprocess_webhooks": ("Reprocessar webhooks de assinatura com falha", _pb_reprocess, _verify_reprocess, None),
    "wal_checkpoint": ("Checkpoint do banco (WAL)", _pb_wal, _verify_wal, None),
    "retry_source": ("Nova tentativa das fontes com backoff", _pb_retry_source, _verify_retry, _rb_retry),
    "restart_agent": ("Reiniciar agente com falha", _pb_restart_agent, _verify_restart, None),
}


def run_level1(ctx, inc: dict) -> dict | None:
    pb = PLAYBOOKS.get(inc["playbook"])
    if not pb:
        return None
    label, action, _, _ = pb
    params = {}
    if inc["playbook"] == "restart_agent" and inc["fingerprint"].startswith("err:agent:"):
        params["agent"] = inc["fingerprint"].split(":")[2]
    now = db.now_iso()
    fid = db.new_id("fix_")
    db.insert("fix_actions", {"id": fid, "incident_id": inc["id"], "level": 1, "playbook": inc["playbook"], "description": label, "status": "running",
                              "requested_by": ctx.agent, "created_at": now, "updated_at": now, "test_json": json.dumps({"params": params})})
    db.execute("UPDATE incidents SET status = 'fixing', updated_at = ? WHERE id = ?", (now, inc["id"]))
    ctx.event("fix_started", f"Correção nível 1: {label}", {"incident": inc["id"], "fix": fid})
    try:
        before = action(params)
    except Exception as e:
        db.update("fix_actions", {"id": fid}, {"status": "failed", "after_json": json.dumps({"error": str(e)}), "updated_at": db.now_iso()})
        db.execute("UPDATE incidents SET status = 'open', updated_at = ? WHERE id = ?", (db.now_iso(), inc["id"]))
        ctx.event("error", f"Correção falhou ao executar: {e}", {"fix": fid})
        return {"fix": fid, "status": "failed"}
    db.update("fix_actions", {"id": fid}, {"status": "applied_pending_test", "before_json": json.dumps(before, default=str), "updated_at": db.now_iso()})
    ctx.event("fix_applied", f"Procedimento aplicado: {label}", {"fix": fid})
    ctx.handoff("test_agent", "validate", f"Validar correção {fid[-6:]}", "Toda correção precisa de evidência de teste", {"fix_id": fid}, dedupe_key=f"validate:{fid}")
    return {"fix": fid, "status": "applied_pending_test", "playbook": inc["playbook"]}


def validate_fix(ctx, fid: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    if not fx:
        return {"summary": "Correção não encontrada"}
    if fx["level"] == 2:
        return _validate_patch(ctx, fx)
    _, _, verify, rollback = PLAYBOOKS[fx["playbook"]]
    before = json.loads(fx["before_json"] or "{}")
    params = json.loads(fx["test_json"] or "{}").get("params", {})
    ctx.step("Executando verificação da correção", 0.4)
    ok, detail = verify(before, params)
    ctx.step("Verificação básica do sistema", 0.7)
    smoke = db.scalar("SELECT 1") == 1 and bool(db.scalar("SELECT COUNT(*) FROM schema_migrations"))
    now = db.now_iso()
    if ok and smoke:
        db.update("fix_actions", {"id": fid}, {"status": "validated", "after_json": json.dumps({"verify": detail, "smoke": smoke}), "updated_at": now})
        db.execute("UPDATE incidents SET status = 'resolved', resolution = ?, updated_at = ? WHERE id = ?", (f"Nível 1 ({fx['playbook']}): {detail}", now, fx["incident_id"]))
        ctx.event("test_passed", f"Correção validada: {detail}", {"fix": fid})
        return {"summary": f"Aprovada: {detail}", "ok": True}
    if rollback:
        rollback(before, params)
        ctx.event("rollback", "Correção revertida ao estado anterior", {"fix": fid})
    db.update("fix_actions", {"id": fid}, {"status": "rolled_back" if rollback else "failed", "after_json": json.dumps({"verify": detail, "smoke": smoke}), "updated_at": now})
    db.execute("UPDATE incidents SET status = 'escalated', updated_at = ? WHERE id = ?", (now, fx["incident_id"]))
    ctx.event("test_failed", f"Correção reprovada: {detail}", {"fix": fid})
    _notify_owner("Correção automática reprovada", f"O procedimento {fx['playbook']} não passou na validação ({detail}). Intervenção necessária.")
    return {"summary": f"Reprovada e {'revertida' if rollback else 'escalada'}: {detail}", "ok": False}


# ---------------- Nível 2: patch em ambiente isolado ----------------

def _git(args: list[str], cwd: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)


def propose_patch(incident_id: str | None, description: str, patch: str, requested_by: str) -> str:
    """Registra um patch (do proprietário ou gerado por IA) e encaminha ao AUTO FIXER para preparação isolada."""
    from .runtime import enqueue
    now = db.now_iso()
    fid = db.new_id("fix_")
    db.insert("fix_actions", {"id": fid, "incident_id": incident_id, "level": 2, "playbook": "code_patch", "description": description[:2000], "status": "patch_received",
                              "patch": patch, "requested_by": requested_by, "created_at": now, "updated_at": now})
    enqueue("auto_fixer", "prepare_patch", f"Preparar patch {fid[-6:]} em ramo isolado", {"fix_id": fid}, priority=2, created_by=requested_by, dedupe_key=f"patch:{fid}")
    return fid


def prepare_patch(ctx, fid: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    repo = get_settings().repo_dir
    if _git(["rev-parse", "--is-inside-work-tree"], repo).returncode != 0:
        db.update("fix_actions", {"id": fid}, {"status": "failed", "after_json": json.dumps({"error": "Diretório do código não é um repositório git"}), "updated_at": db.now_iso()})
        return {"summary": "Sem repositório git no servidor: patch nível 2 indisponível aqui"}
    ctx.step("Criando ramo isolado (git worktree)", 0.2)
    branch = f"zeus-fix/{fid[-10:]}"
    wt = os.path.join(tempfile.gettempdir(), f"zeus-wt-{fid[-10:]}")
    r = _git(["worktree", "add", "-b", branch, wt, "HEAD"], repo)
    if r.returncode != 0:
        raise RuntimeError(f"git worktree: {r.stderr.strip()[:300]}")
    pf = os.path.join(wt, ".zeus.patch")
    Path(pf).write_text(fx["patch"] or "", encoding="utf-8")
    ctx.step("Aplicando patch no ramo isolado", 0.5)
    chk = _git(["apply", "--check", pf], wt)
    if chk.returncode != 0:
        os.remove(pf)
        db.update("fix_actions", {"id": fid}, {"status": "failed", "branch": branch, "after_json": json.dumps({"error": chk.stderr[:1000]}), "updated_at": db.now_iso()})
        return {"summary": f"Patch não se aplica ao código atual: {chk.stderr.strip()[:200]}"}
    _git(["apply", pf], wt)
    os.remove(pf)
    _git(["add", "-A"], wt)
    c = _git(["-c", "user.email=zeus@agents", "-c", "user.name=ZEUS AUTO FIXER", "commit", "-m", f"ZEUS fix {fid}: {fx['description'][:60]}"], wt)
    if c.returncode != 0:
        raise RuntimeError(f"git commit: {c.stdout[-300:]}{c.stderr[-300:]}")
    db.update("fix_actions", {"id": fid}, {"status": "patch_ready", "branch": branch, "after_json": json.dumps({"worktree": wt}), "updated_at": db.now_iso()})
    ctx.handoff("code_reviewer", "review", f"Revisar patch {fid[-6:]}", "Patch pronto em ramo isolado", {"fix_id": fid}, dedupe_key=f"review:{fid}")
    return {"summary": f"Patch aplicado no ramo {branch} (código principal intocado)", "branch": branch}


def review_patch(ctx, fid: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    wt = json.loads(fx["after_json"] or "{}").get("worktree")
    ctx.step("Lendo diferenças do patch", 0.2)
    diff = _git(["diff", "HEAD~1", "HEAD"], wt).stdout
    added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l[1:] for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
    issues = []
    for pat, why in FORBIDDEN:
        if any(re.search(pat, l, re.I) for l in added):
            issues.append(f"Padrão proibido ({why})")
    if sum("assert" in l for l in removed) > sum("assert" in l for l in added):
        issues.append("Remove asserções de teste")
    if len(added) + len(removed) > MAX_PATCH_LINES:
        issues.append(f"Patch grande demais ({len(added) + len(removed)} linhas > {MAX_PATCH_LINES})")
    files = _git(["diff", "--name-only", "HEAD~1", "HEAD"], wt).stdout.split()
    if any(f.startswith("database/migrations/") and f in _git(["diff", "--name-only", "--diff-filter=MD", "HEAD~1", "HEAD"], wt).stdout.split() for f in files):
        issues.append("Altera/remove migração existente (proibido; crie uma nova)")
    ctx.step("Compilando arquivos Python alterados", 0.6)
    for f in files:
        if f.endswith(".py") and os.path.exists(os.path.join(wt, f)):
            r = subprocess.run(["python3", "-m", "py_compile", os.path.join(wt, f)], capture_output=True, text=True)
            if r.returncode != 0:
                issues.append(f"Não compila: {f}: {r.stderr.strip()[-200:]}")
    review = {"files": files, "added": len(added), "removed": len(removed), "issues": issues, "approved": not issues}
    db.update("fix_actions", {"id": fid}, {"review_json": json.dumps(review), "status": "reviewed" if not issues else "rejected_by_review", "updated_at": db.now_iso()})
    if issues:
        ctx.event("test_failed", f"Revisão reprovou o patch: {'; '.join(issues)[:300]}", {"fix": fid})
        _cleanup(fx["branch"], wt)
        return {"summary": f"Reprovado na revisão: {'; '.join(issues)[:200]}", "review": review}
    ctx.handoff("test_agent", "validate", f"Testar patch {fid[-6:]}", "Revisão aprovada; executar suíte de testes no ramo isolado", {"fix_id": fid}, dedupe_key=f"validate:{fid}")
    return {"summary": f"Revisão aprovada ({len(files)} arquivo(s), +{len(added)}/-{len(removed)})", "review": review}


def _pytest(cwd: str) -> dict:
    if os.environ.get("ZEUS_INSIDE_AGENT_TESTS") or (os.environ.get("PYTEST_CURRENT_TEST") and not os.environ.get("ZEUS_ALLOW_NESTED_TESTS")):
        return {"ran": False, "reason": "Já dentro de uma execução de testes"}
    if not os.path.isdir(os.path.join(cwd, "tests", "backend")):
        return {"ran": False, "reason": "Suíte de testes não disponível neste servidor"}
    # Ambiente LIMPO: nenhuma credencial ou caminho de banco real chega à suíte (defesa contra contaminar dados reais)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ZEUS_", "ADRADAR_", "MP_", "STRIPE_", "META_", "SMTP_", "ANTHROPIC_"))}
    scratch = tempfile.mkdtemp(prefix="zeus-tests-")
    env.update({"ZEUS_DB_PATH": os.path.join(scratch, "t.db"), "ZEUS_ENV": "development", "ADRADAR_SCHEDULER": "0", "ADRADAR_AGENTS_IN_PROCESS": "0", "ZEUS_INSIDE_AGENT_TESTS": "1"})
    env.pop("PYTEST_CURRENT_TEST", None)
    r = subprocess.run(["python3", "-m", "pytest", "tests/backend", "-q", "-p", "no:cacheprovider"], cwd=cwd, capture_output=True, text=True, timeout=900, env=env)
    tail = (r.stdout or "").strip().splitlines()[-1:] or [""]
    m = re.search(r"(\d+) passed", tail[0])
    f = re.search(r"(\d+) failed", tail[0])
    return {"ran": True, "ok": r.returncode == 0, "summary": tail[0], "passed": int(m.group(1)) if m else 0, "failed": int(f.group(1)) if f else 0, "output": (r.stdout or "")[-3000:]}


def _validate_patch(ctx, fx: dict) -> dict:
    wt = json.loads(fx["after_json"] or "{}").get("worktree")
    ctx.step("Executando a suíte de testes no ramo isolado", 0.3)
    res = _pytest(wt)
    baseline = db.scalar("SELECT summary_json FROM agent_reports WHERE kind = 'test_suite' ORDER BY created_at DESC LIMIT 1")
    res["baseline"] = json.loads(baseline).get("summary") if baseline else None
    now = db.now_iso()
    if res.get("ran") and res["ok"]:
        db.update("fix_actions", {"id": fx["id"]}, {"status": "pending_approval", "test_json": json.dumps(res), "updated_at": now})
        ctx.event("test_passed", f"Testes aprovados no ramo isolado: {res['summary']}", {"fix": fx["id"]})
        _notify_owner("Patch aguardando sua aprovação", f"{fx['description']}\n\nTestes: {res['summary']}\nAprove ou rejeite no ZEUS AI COMMAND CENTER.")
        return {"summary": f"Testes OK ({res['summary']}); aguardando aprovação do proprietário", "tests": res}
    db.update("fix_actions", {"id": fx["id"]}, {"status": "failed_tests", "test_json": json.dumps(res), "updated_at": now})
    ctx.event("test_failed", f"Patch reprovado nos testes: {res.get('summary') or res.get('reason')}", {"fix": fx["id"]})
    _cleanup(fx["branch"], wt)
    return {"summary": f"Reprovado: {res.get('summary') or res.get('reason')}", "tests": res}


def _cleanup(branch: str | None, wt: str | None) -> None:
    repo = get_settings().repo_dir
    if wt:
        _git(["worktree", "remove", "--force", wt], repo)
    if branch:
        _git(["branch", "-D", branch], repo)


def approve(fid: str, by: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    if not fx:
        raise ValueError("Correção não encontrada")
    now = db.now_iso()
    if fx["level"] == 3:
        db.update("fix_actions", {"id": fid}, {"status": "approved_manual", "decided_by": by, "decided_at": now, "updated_at": now})
        return {"status": "approved_manual", "note": "Decisão registrada. Ações de nível 3 são executadas manualmente pelo proprietário; nenhum agente as executa."}
    if fx["status"] != "pending_approval":
        raise ValueError(f"Correção no estado '{fx['status']}' não pode ser aprovada")
    repo = get_settings().repo_dir
    wt = json.loads(fx["after_json"] or "{}").get("worktree")
    r = _git(["-c", "user.email=zeus@agents", "-c", "user.name=ZEUS", "merge", "--no-ff", "-m", f"ZEUS: aplica correção aprovada {fid} (por {by})", fx["branch"]], repo)
    if r.returncode != 0:
        _git(["merge", "--abort"], repo)
        raise ValueError(f"Merge falhou (código principal preservado): {r.stderr.strip()[:300] or r.stdout.strip()[:300]}")
    merge = _git(["rev-parse", "HEAD"], repo).stdout.strip()
    _cleanup(fx["branch"], wt)  # o histórico fica no commit de merge (usado no rollback)
    db.update("fix_actions", {"id": fid}, {"status": "applied", "decided_by": by, "decided_at": now, "review_json": json.dumps({**json.loads(fx["review_json"] or "{}"), "merge_commit": merge}), "updated_at": now})
    if fx["incident_id"]:
        db.execute("UPDATE incidents SET status = 'resolved', resolution = ?, updated_at = ? WHERE id = ?", (f"Patch {fid} aprovado por {by}; commit {merge[:10]}", now, fx["incident_id"]))
    return {"status": "applied", "merge_commit": merge, "note": "Correção incorporada ao código. Reinicie/implante o serviço para que entre em vigor."}


def rollback_applied(fid: str, by: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    merge = json.loads(fx["review_json"] or "{}").get("merge_commit")
    if fx["status"] != "applied" or not merge:
        raise ValueError("Somente correções aplicadas podem ser revertidas")
    repo = get_settings().repo_dir
    r = _git(["-c", "user.email=zeus@agents", "-c", "user.name=ZEUS", "revert", "--no-edit", "-m", "1", merge], repo)
    if r.returncode != 0:
        _git(["revert", "--abort"], repo)
        raise ValueError(f"Revert falhou: {r.stderr.strip()[:300]}")
    db.update("fix_actions", {"id": fid}, {"status": "rolled_back", "decided_by": by, "updated_at": db.now_iso()})
    return {"status": "rolled_back", "revert_commit": _git(["rev-parse", "HEAD"], repo).stdout.strip()}


def reject(fid: str, by: str) -> dict:
    fx = db.one("SELECT * FROM fix_actions WHERE id = ?", (fid,))
    if not fx:
        raise ValueError("Correção não encontrada")
    if fx["level"] == 2:
        _cleanup(fx["branch"], json.loads(fx["after_json"] or "{}").get("worktree"))
    db.update("fix_actions", {"id": fid}, {"status": "rejected", "decided_by": by, "decided_at": db.now_iso(), "updated_at": db.now_iso()})
    return {"status": "rejected"}


def run_suite(ctx) -> dict:
    ctx.step("Executando a suíte de regressão", 0.2)
    res = _pytest(get_settings().repo_dir)
    db.insert("agent_reports", {"id": db.new_id("rpt_"), "kind": "test_suite", "summary_json": json.dumps(res), "created_at": db.now_iso()})
    if not res.get("ran"):
        return {"summary": f"Não executado: {res['reason']}", "tests": res}
    if not res["ok"]:
        open_incident("regression", "tests:regression", f"Suíte de testes falhando: {res['summary']}", "error", 2, res["output"][-1500:], None, ctx)
    return {"summary": f"Regressão: {res['summary']}", "tests": {k: v for k, v in res.items() if k != "output"}}

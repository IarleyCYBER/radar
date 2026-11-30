"""ZEUS AI COMMAND CENTER — API exclusiva do proprietário.

Toda rota usa auth="owner": autorização verificada no backend em cada chamada. Para qualquer outra conta
(inclusive administradores comuns) a resposta é 404, sem revelar que a área existe, e a tentativa é auditada.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import BaseModel, Field
from starlette.responses import Response

from .. import db
from ..config import ROOT, get_settings
from ..http import ApiError, Ctx, api, audit
from ..agents import healing, runtime


def _agent_or_404(code: str) -> dict:
    a = db.one("SELECT * FROM agents WHERE code = ?", (code,))
    if not a:
        raise ApiError(404, "not_found", "Agente não encontrado.")
    return a


@api("/api/owner/console/app.js", auth="owner")
def console_bundle(ctx: Ctx):
    f = Path(get_settings().frontend_dist).parent / "private" / "console.js"
    if not f.exists():
        f = ROOT / "build" / "private" / "console.js"
    if not f.exists():
        raise ApiError(404, "not_built", "Interface privada não compilada.", "Execute node frontend/build.mjs.")
    return Response(f.read_bytes(), media_type="application/javascript", headers={"Cache-Control": "no-store"})


@api("/api/owner/zeus/state", auth="owner")
def state(ctx: Ctx):
    since = ctx.query.get("since") or ""
    now = datetime.now(timezone.utc)
    day = db.to_iso(now - timedelta(hours=24))
    agents = db.rows("SELECT a.*, t.title AS task_title, t.progress AS task_progress, t.step AS task_step, t.started_at AS task_started_at FROM agents a "
                     "LEFT JOIN agent_tasks t ON t.id = a.current_task_id ORDER BY a.priority, a.code")
    for a in agents:
        a["queued"] = db.scalar("SELECT COUNT(*) FROM agent_tasks WHERE agent_code = ? AND status = 'queued'", (a["code"],))
        a["avg_ms"] = round(a["total_ms"] / a["tasks_done"]) if a["tasks_done"] else None
    events = db.rows("SELECT * FROM agent_events WHERE id > ? ORDER BY id DESC LIMIT 200", (since,)) if since else db.rows("SELECT * FROM agent_events ORDER BY id DESC LIMIT 120")
    for e in events:
        e["data"] = db.jload(e.pop("data_json"), None)
    workers = db.rows("SELECT * FROM worker_heartbeats ORDER BY last_beat_at DESC")
    for w in workers:
        w["alive"] = (now - db.parse_dt(w["last_beat_at"])).total_seconds() < runtime.WORKER_STALE_S
    alive_kinds = {w["kind"] for w in workers if w["alive"]}
    st = {r["status"]: r["n"] for r in db.rows("SELECT status, COUNT(*) n FROM agents GROUP BY status")}
    durations = db.one("SELECT AVG(duration_ms) avg FROM agent_tasks WHERE status = 'done' AND finished_at >= ?", (day,))
    return {
        "now": db.now_iso(), "cursor": events[0]["id"] if events else since,
        "agents": agents, "events": events, "workers": workers,
        "indicators": {
            "active": st.get("working", 0), "waiting": st.get("idle", 0) + st.get("waiting", 0) + st.get("waiting_credentials", 0), "waiting_credentials": st.get("waiting_credentials", 0),
            "paused": st.get("paused", 0), "error": st.get("error", 0),
            "tasks_running": db.scalar("SELECT COUNT(*) FROM agent_tasks WHERE status = 'running'"),
            "tasks_queued": db.scalar("SELECT COUNT(*) FROM agent_tasks WHERE status = 'queued'"),
            "tasks_done_24h": db.scalar("SELECT COUNT(*) FROM agent_tasks WHERE status = 'done' AND finished_at >= ?", (day,)),
            "failures_24h": db.scalar("SELECT COUNT(*) FROM agent_events WHERE kind = 'error' AND created_at >= ?", (day,)),
            "fixes_done": db.scalar("SELECT COUNT(*) FROM fix_actions WHERE status IN ('validated','applied')"),
            "fixes_pending": db.scalar("SELECT COUNT(*) FROM fix_actions WHERE status IN ('pending_approval','escalated','awaiting_patch','patch_received','patch_ready','reviewed','applied_pending_test')"),
            "open_incidents": db.scalar("SELECT COUNT(*) FROM incidents WHERE status IN ('open','fixing','escalated')"),
            "avg_task_ms": round(durations["avg"]) if durations and durations["avg"] else None,
            "ai_cost": None, "ai_cost_note": "Nenhum agente consome IA paga nesta configuração; custo de tokens não aplicável.",
        },
        "runtime": _runtime_info(alive_kinds),
    }


def _runtime_info(alive_kinds: set) -> dict:
    """Situação real de execução: servidor de produção 24 h, PC local ou nenhum worker ativo."""
    from ..config import get_settings
    prod = get_settings().is_production
    info = {"cloud_worker_alive": "cloud-worker" in alive_kinds, "local_worker_alive": "agents" in alive_kinds,
            "production": prod, "note": None, "info": None}
    if not alive_kinds:
        info["note"] = "Nenhum worker de agentes ativo agora: as tarefas ficam na fila até um worker voltar (o RECOVERY AGENT reenfileira o que estava em andamento)."
    elif prod:
        info["info"] = ("Agentes rodando 24 h no servidor de produção, independentes do seu computador. Cada agente trabalha em ciclos: "
                        "acorda no intervalo configurado, executa a rotina e volta a aguardar o próximo ciclo.")
    elif "cloud-worker" not in alive_kinds:
        info["note"] = ("Agentes rodando apenas dentro do servidor local. Eles param quando o servidor desliga. "
                        "Para operar 24 h, use o servidor na nuvem (docs/IMPLANTACAO.md).")
    return info


@api("/api/owner/zeus/agents/{code}", auth="owner")
def agent_detail(ctx: Ctx):
    a = _agent_or_404(ctx.path["code"])
    tasks = db.rows("SELECT id, kind, title, status, priority, progress, step, error, origin_agent, created_by, attempts, created_at, started_at, finished_at, duration_ms, result_json "
                    "FROM agent_tasks WHERE agent_code = ? ORDER BY created_at DESC LIMIT 50", (a["code"],))
    for t in tasks:
        t["result"] = db.jload(t.pop("result_json"), None)
    events = db.rows("SELECT * FROM agent_events WHERE agent_code = ? OR to_agent = ? ORDER BY id DESC LIMIT 100", (a["code"], a["code"]))
    for e in events:
        e["data"] = db.jload(e.pop("data_json"), None)
    return {"agent": a, "tasks": tasks, "events": events}


@api("/api/owner/zeus/agents/{code}/{action}", ["POST"], auth="owner")
def agent_action(ctx: Ctx):
    a = _agent_or_404(ctx.path["code"])
    action, who = ctx.path["action"], ctx.user["email"]
    if action == "pause":
        runtime.pause(a["code"], who)
    elif action == "resume":
        runtime.resume(a["code"], who)
    elif action == "restart":
        runtime.restart(a["code"], who)
    elif action == "run":
        if a["status"] == "paused":
            raise ApiError(409, "paused", "Agente pausado.", "Retome o agente antes de executar uma tarefa.")
        tid = runtime.run_now(a["code"], who)
        audit(ctx, "owner.agent.run", a["code"])
        return {"ok": True, "task_id": tid, "note": None if tid else "Já existe uma execução manual na fila."}
    else:
        raise ApiError(404, "not_found", "Ação desconhecida.")
    audit(ctx, f"owner.agent.{action}", a["code"])
    return {"ok": True, "agent": db.one("SELECT * FROM agents WHERE code = ?", (a["code"],))}


class PriorityIn(BaseModel):
    priority: int = Field(ge=1, le=9)
    interval_minutes: int | None = Field(default=None, ge=1, le=10080)


@api("/api/owner/zeus/agents/{code}/settings", ["PUT"], auth="owner", body=PriorityIn)
def agent_settings(ctx: Ctx):
    a = _agent_or_404(ctx.path["code"])
    upd = {"priority": ctx.body.priority}
    if ctx.body.interval_minutes:
        upd["interval_minutes"] = ctx.body.interval_minutes
    runtime.set_agent(a["code"], **upd)
    runtime.emit(a["code"], "settings", f"Prioridade {ctx.body.priority}" + (f", intervalo {ctx.body.interval_minutes} min" if ctx.body.interval_minutes else "") + f" (por {ctx.user['email']})")
    audit(ctx, "owner.agent.settings", a["code"], meta=upd)
    return {"ok": True}


@api("/api/owner/zeus/tasks/{id}", auth="owner")
def task_detail(ctx: Ctx):
    t = db.one("SELECT * FROM agent_tasks WHERE id = ?", (ctx.path["id"],))
    if not t:
        raise ApiError(404, "not_found", "Tarefa não encontrada.")
    t["params"], t["result"] = db.jload(t.pop("params_json"), {}), db.jload(t.pop("result_json"), None)
    t["events"] = db.rows("SELECT * FROM agent_events WHERE task_id = ? ORDER BY id", (t["id"],))
    t["children"] = db.rows("SELECT id, agent_code, title, status FROM agent_tasks WHERE parent_id = ?", (t["id"],))
    return t


@api("/api/owner/zeus/healing", auth="owner")
def healing_state(ctx: Ctx):
    inc = db.rows("SELECT * FROM incidents ORDER BY CASE status WHEN 'escalated' THEN 0 WHEN 'open' THEN 1 WHEN 'fixing' THEN 2 ELSE 3 END, last_seen DESC LIMIT 100")
    fixes = db.rows("SELECT id, incident_id, level, playbook, description, status, branch, review_json, test_json, requested_by, decided_by, decided_at, created_at, updated_at "
                    "FROM fix_actions ORDER BY created_at DESC LIMIT 100")
    for f in fixes:
        f["review"], f["tests"] = db.jload(f.pop("review_json"), None), db.jload(f.pop("test_json"), None)
    return {"incidents": inc, "fixes": fixes, "playbooks": {k: v[0] for k, v in healing.PLAYBOOKS.items()}}


class PatchIn(BaseModel):
    description: str = Field(min_length=5, max_length=2000)
    patch: str = Field(min_length=10, max_length=200_000)
    incident_id: str | None = None


@api("/api/owner/zeus/fixes", ["POST"], auth="owner", body=PatchIn)
def submit_patch(ctx: Ctx):
    fid = healing.propose_patch(ctx.body.incident_id, ctx.body.description, ctx.body.patch, ctx.user["email"])
    audit(ctx, "owner.fix.submit", fid)
    return {"ok": True, "fix_id": fid}


@api("/api/owner/zeus/fixes/{id}/{decision}", ["POST"], auth="owner")
def fix_decision(ctx: Ctx):
    d, fid, who = ctx.path["decision"], ctx.path["id"], ctx.user["email"]
    try:
        if d == "approve":
            res = healing.approve(fid, who)
        elif d == "reject":
            res = healing.reject(fid, who)
        elif d == "rollback":
            res = healing.rollback_applied(fid, who)
        else:
            raise ApiError(404, "not_found", "Decisão desconhecida.")
    except ValueError as e:
        raise ApiError(409, "invalid_state", str(e))
    audit(ctx, f"owner.fix.{d}", fid)
    return res


@api("/api/owner/zeus/logs", auth="owner")
def logs(ctx: Ctx):
    return {"errors": db.rows("SELECT id, path, error, created_at FROM app_errors ORDER BY created_at DESC LIMIT 100"),
            "access": db.rows("SELECT action, target, user_id, created_at FROM audit_logs WHERE action LIKE 'owner%' ORDER BY created_at DESC LIMIT 100"),
            "reports": [{**r, "summary": db.jload(r.pop("summary_json"), {})} for r in db.rows("SELECT * FROM agent_reports ORDER BY created_at DESC LIMIT 20")]}

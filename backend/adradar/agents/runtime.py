"""Runtime dos agentes: registro, fila de tarefas, eventos, heartbeat, controles e worker.

Tudo o que o escritório virtual mostra vem destas tabelas (agents, agent_tasks, agent_events, worker_heartbeats).
Nada é animado sem um evento real correspondente.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .. import db

# code, nome, função, equipe, descrição, intervalo (min), prioridade (1 = mais alta)
AGENTS = [
    ("zeus_master", "ZEUS MASTER", "Coordenador central", "coordenacao", "Distribui tarefas, define prioridades, detecta conflitos e consolida a execução.", 5, 1),
    ("radar_global", "RADAR GLOBAL", "Tendências e monitores de mercado", "mercado", "Executa os monitores de mercado nas fontes autorizadas e entrega anúncios novos aos analistas.", 60, 3),
    ("meta_intelligence", "META INTELLIGENCE", "Meta Ad Library e Marketing API", "mercado", "Sincroniza contas Meta autorizadas e acompanha novas peças coletadas da Ad Library.", 360, 3),
    ("creative_analyst", "CREATIVE ANALYST", "Análise de criativos", "mercado", "Agrupa anúncios semelhantes e mede padrões de copy, ganchos, provas e CTAs. Não gera vídeos.", 180, 4),
    ("offer_hunter", "OFFER HUNTER", "Ofertas", "mercado", "Localiza ofertas novas e em expansão a partir dos anúncios coletados (sem raspar páginas).", 180, 4),
    ("trend_detector", "TREND DETECTOR", "Detecção de tendências", "mercado", "Compara períodos, detecta crescimentos relevantes e gera alertas de mercado.", 120, 3),
    ("performance_agent", "PERFORMANCE AGENT", "Campanhas próprias", "operacoes", "Analisa investimento, vendas, CPA, ROAS, ROI e lucro de cada cliente e gera alertas.", 360, 3),
    ("checkout_monitor", "CHECKOUT MONITOR", "Checkouts e webhooks", "operacoes", "Verifica estados das conexões, reenvios, falhas de assinatura e inconsistências de vendas.", 60, 2),
    ("data_validator", "DATA VALIDATOR", "Qualidade dos dados", "operacoes", "Procura duplicidades, registros incompletos e fontes desatualizadas; mede a confiabilidade.", 240, 4),
    ("competitor_watcher", "COMPETITOR WATCHER", "Concorrentes", "mercado", "Acompanha mudanças observáveis dos anunciantes monitorados. Nunca presume vendas ou lucro.", 240, 5),
    ("report_generator", "REPORT GENERATOR", "Relatórios internos", "operacoes", "Consolida os resultados dos agentes em relatórios e mantém o histórico.", 1440, 5),
    ("system_guardian", "SYSTEM GUARDIAN", "Saúde da plataforma", "engenharia", "Monitora banco, disco, workers, filas, webhooks e fontes; aciona a recuperação.", 5, 1),
    ("bug_hunter", "BUG HUNTER", "Caçador de erros", "engenharia", "Agrupa exceções em incidentes, investiga a causa provável e classifica o risco.", 10, 2),
    ("auto_fixer", "AUTO FIXER", "Correção automática", "engenharia", "Executa procedimentos de recuperação autorizados (nível 1) e prepara patches isolados (nível 2).", 15, 2),
    ("code_reviewer", "CODE REVIEWER", "Revisão de correções", "engenharia", "Revisa patches propostos: segurança, compilação, padrões proibidos e tamanho.", 60, 3),
    ("test_agent", "TEST AGENT", "Testes e validação", "engenharia", "Valida cada correção com verificações e testes; sem evidência, a correção não é aprovada.", 1440, 2),
    ("recovery_agent", "RECOVERY AGENT", "Recuperação de serviços", "engenharia", "Reenfileira tarefas de workers parados e agenda novas tentativas de fontes indisponíveis.", 10, 2),
    ("security_guardian", "SECURITY GUARDIAN", "Segurança", "engenharia", "Audita configuração, privilégios e tentativas suspeitas. Não altera credenciais.", 60, 2),
]
AGENT_CODES = [a[0] for a in AGENTS]
TASK_TIMEOUT_MIN = 15
WORKER_STALE_S = 180


class Paused(Exception):
    """Interrupção cooperativa: o agente foi pausado/reiniciado durante a tarefa."""


def event_id() -> str:
    return f"{time.time_ns():020d}{secrets.token_hex(3)}"  # ordenável por tempo (cursor do painel)


def ensure_agents() -> None:
    now = db.now_iso()
    for code, name, role, team, desc, interval, prio in AGENTS:
        db.execute("""INSERT INTO agents (code, name, role, description, team, status, enabled, priority, interval_minutes, updated_at)
                      VALUES (?, ?, ?, ?, ?, 'idle', 1, ?, ?, ?) ON CONFLICT (code) DO UPDATE SET name = excluded.name, role = excluded.role,
                      description = excluded.description, team = excluded.team""", (code, name, role, desc, team, prio, interval, now))


def emit(agent: str, kind: str, message: str, task_id: str | None = None, to_agent: str | None = None, data: dict | None = None) -> str:
    eid = event_id()
    db.insert("agent_events", {"id": eid, "agent_code": agent, "task_id": task_id, "kind": kind, "message": message[:500], "to_agent": to_agent,
                               "data_json": json.dumps(data, ensure_ascii=False, default=str)[:20000] if data else None, "created_at": db.now_iso()})
    return eid


def set_agent(code: str, **fields) -> None:
    fields["updated_at"] = db.now_iso()
    db.update("agents", {"code": code}, fields)


def enqueue(agent: str, kind: str, title: str, params: dict | None = None, priority: int | None = None, created_by: str = "system",
            origin_agent: str | None = None, parent_id: str | None = None, dedupe_key: str | None = None, delay_s: int = 0) -> str | None:
    """Enfileira tarefa. Com dedupe_key, não cria se já houver uma igual na fila ou em execução."""
    if dedupe_key and db.one("SELECT id FROM agent_tasks WHERE dedupe_key = ? AND status IN ('queued','running')", (dedupe_key,)):
        return None
    a = db.one("SELECT priority FROM agents WHERE code = ?", (agent,))
    if not a:
        raise ValueError(f"agente desconhecido: {agent}")
    tid = db.new_id("tsk_")
    db.insert("agent_tasks", {"id": tid, "agent_code": agent, "kind": kind, "title": title[:200], "status": "queued", "priority": priority or a["priority"],
                              "params_json": json.dumps(params or {}, ensure_ascii=False, default=str), "parent_id": parent_id, "origin_agent": origin_agent,
                              "created_by": created_by, "dedupe_key": dedupe_key, "run_after": db.to_iso(datetime.now(timezone.utc) + timedelta(seconds=delay_s)),
                              "created_at": db.now_iso()})
    emit(agent, "task_queued", f"Tarefa na fila: {title}", tid, data={"kind": kind, "by": origin_agent or created_by})
    return tid


class TaskCtx:
    def __init__(self, task: dict):
        self.task = task
        self.agent = task["agent_code"]
        self.params = json.loads(task["params_json"] or "{}")
        self.handoffs: list[str] = []

    def _check(self) -> None:
        a = db.one("SELECT status FROM agents WHERE code = ?", (self.agent,))
        t = db.one("SELECT status FROM agent_tasks WHERE id = ?", (self.task["id"],))
        if (a and a["status"] in ("paused", "restarting")) or (t and t["status"] == "cancelled"):
            raise Paused()

    def step(self, message: str, progress: float | None = None) -> None:
        self._check()
        upd = {"step": message[:300]}
        if progress is not None:
            upd["progress"] = max(0.0, min(1.0, progress))
        db.update("agent_tasks", {"id": self.task["id"]}, upd)
        set_agent(self.agent, current_step=message[:300], **({"progress": upd["progress"]} if "progress" in upd else {}))
        emit(self.agent, "step", message, self.task["id"], data={"progress": upd.get("progress")})

    def event(self, kind: str, message: str, data: dict | None = None) -> None:
        emit(self.agent, kind, message, self.task["id"], data=data)

    def handoff(self, to_agent: str, kind: str, title: str, reason: str, params: dict | None = None, dedupe_key: str | None = None) -> str | None:
        tid = enqueue(to_agent, kind, title, params, origin_agent=self.agent, parent_id=self.task["id"], dedupe_key=dedupe_key)
        if tid:
            emit(self.agent, "handoff", reason, self.task["id"], to_agent=to_agent, data={"new_task_id": tid, "kind": kind, "title": title, "ref": params})
            self.handoffs.append(tid)
        return tid

    def waiting(self, reason: str) -> None:
        """Sinaliza que o agente não pode trabalhar (ex.: credencial pendente). Mostrado como estado real no painel."""
        self.event("waiting", reason)
        self.waiting_reason = reason


def claim_next(worker_id: str, exclude_agents: set[str]) -> dict | None:
    now = db.now_iso()
    rows = db.rows("""SELECT t.id, t.agent_code FROM agent_tasks t JOIN agents a ON a.code = t.agent_code
                      WHERE t.status = 'queued' AND t.run_after <= ? AND a.enabled = 1 AND a.status NOT IN ('paused','restarting')
                      AND NOT EXISTS (SELECT 1 FROM agent_tasks r WHERE r.agent_code = t.agent_code AND r.status = 'running')
                      ORDER BY t.priority, t.created_at LIMIT 20""", (now,))
    for r in rows:
        if r["agent_code"] in exclude_agents:
            continue
        n = db.execute("UPDATE agent_tasks SET status = 'running', claimed_by = ?, started_at = ?, attempts = attempts + 1 WHERE id = ? AND status = 'queued'",
                       (worker_id, now, r["id"]))
        if n == 1:  # reserva atômica: só um worker vence
            return db.one("SELECT * FROM agent_tasks WHERE id = ?", (r["id"],))
    return None


def execute(task: dict) -> dict:
    from .handlers import handler_for
    code = task["agent_code"]
    ctx = TaskCtx(task)
    t0 = time.monotonic()
    cur = db.one("SELECT status FROM agents WHERE code = ?", (code,))
    if cur and cur["status"] in ("paused", "restarting"):  # pausado entre a reserva e o início: devolve à fila sem executar
        db.update("agent_tasks", {"id": task["id"]}, {"status": "queued", "claimed_by": None, "attempts": max(0, task["attempts"] - 1)})
        emit(code, "paused", "Tarefa devolvida à fila: agente pausado", task["id"])
        return {"status": "paused"}
    set_agent(code, status="working", current_task_id=task["id"], current_step="Iniciando", progress=0, last_started_at=db.now_iso(), status_reason=None,
              last_heartbeat_at=db.now_iso())
    emit(code, "task_started", f"Iniciou: {task['title']}", task["id"])
    handler = handler_for(task)
    try:
        if not handler:
            raise RuntimeError(f"Sem rotina para a tarefa '{task['kind']}'")
        result = handler(ctx) or {}
        ms = int((time.monotonic() - t0) * 1000)
        db.update("agent_tasks", {"id": task["id"]}, {"status": "done", "progress": 1.0, "result_json": json.dumps(result, ensure_ascii=False, default=str)[:50000],
                                                      "finished_at": db.now_iso(), "duration_ms": ms})
        waiting = getattr(ctx, "waiting_reason", None)
        db.execute("UPDATE agents SET tasks_done = tasks_done + 1, total_ms = total_ms + ? WHERE code = ?", (ms, code))
        status = ("waiting_credentials" if "credencia" in waiting.lower() or "token" in waiting.lower() else "waiting") if waiting else "idle"
        set_agent(code, status=status, status_reason=waiting, current_task_id=None, current_step=None, progress=0,
                  last_finished_at=db.now_iso(), last_result=(result.get("summary") or "")[:500], last_error=None)
        emit(code, "task_done", f"Concluiu: {result.get('summary') or task['title']}", task["id"], data={"duration_ms": ms, "handoffs": len(ctx.handoffs)})
        return {"status": "done", "result": result}
    except Paused:
        db.update("agent_tasks", {"id": task["id"]}, {"status": "queued", "claimed_by": None, "step": "Interrompida (pausa/reinício)", "progress": 0})
        cur = db.one("SELECT status FROM agents WHERE code = ?", (code,))
        set_agent(code, current_task_id=None, current_step=None, progress=0, status=cur["status"] if cur and cur["status"] in ("paused",) else "idle")
        emit(code, "paused", "Tarefa interrompida e devolvida à fila", task["id"])
        return {"status": "paused"}
    except Exception as e:
        ms = int((time.monotonic() - t0) * 1000)
        tb = traceback.format_exc()
        attempts = task["attempts"]
        retry = attempts < task["max_attempts"]
        delay = min(30 * (2 ** (attempts - 1)), 1800)  # backoff exponencial limitado
        db.update("agent_tasks", {"id": task["id"]}, {"status": "queued" if retry else "failed", "error": tb[-4000:], "claimed_by": None, "finished_at": None if retry else db.now_iso(),
                                                      "run_after": db.to_iso(datetime.now(timezone.utc) + timedelta(seconds=delay)), "duration_ms": ms})
        db.execute("UPDATE agents SET tasks_failed = tasks_failed + 1 WHERE code = ?", (code,))
        set_agent(code, status="error" if not retry else "idle", current_task_id=None, current_step=None, progress=0, last_error=str(e)[:500], last_finished_at=db.now_iso())
        emit(code, "error", f"Erro: {e}" + (f" — nova tentativa em {delay}s" if retry else " — tentativas esgotadas"), task["id"], data={"traceback": tb[-2000:]})
        db.insert("app_errors", {"id": db.new_id(), "path": f"agent:{code}:{task['kind']}", "error": tb[-4000:], "created_at": db.now_iso()})
        return {"status": "error", "error": str(e)}


def run_pending(max_tasks: int = 50, worker_id: str = "inline") -> list[dict]:
    """Executa tarefas pendentes de forma síncrona (testes e execução manual)."""
    out = []
    for _ in range(max_tasks):
        t = claim_next(worker_id, set())
        if not t:
            break
        out.append({"task": t["id"], "agent": t["agent_code"], "kind": t["kind"], **execute(t)})
    return out


def schedule_master() -> None:
    a = db.one("SELECT * FROM agents WHERE code = 'zeus_master'")
    if not a or not a["enabled"] or a["status"] == "paused":
        return
    last = db.parse_dt(a["last_finished_at"])
    if not last or datetime.now(timezone.utc) - last >= timedelta(minutes=a["interval_minutes"]):
        enqueue("zeus_master", "plan_cycle", "Ciclo de coordenação", created_by="scheduler", dedupe_key="zeus_master:plan_cycle")


# ---------------- Controles do proprietário (ações reais) ----------------

def pause(code: str, by: str) -> None:
    set_agent(code, status="paused", status_reason=f"Pausado por {by}")
    emit(code, "paused", f"Agente pausado por {by}")


def resume(code: str, by: str) -> None:
    set_agent(code, status="idle", status_reason=None)
    emit(code, "resumed", f"Agente retomado por {by}")


def restart(code: str, by: str) -> None:
    set_agent(code, status="restarting")
    db.execute("UPDATE agent_tasks SET status = 'cancelled', finished_at = ?, error = 'Cancelada no reinício' WHERE agent_code = ? AND status = 'queued'", (db.now_iso(), code))
    stuck = db.rows("SELECT id FROM agent_tasks WHERE agent_code = ? AND status = 'running'", (code,))
    for t in stuck:  # a tarefa em execução é interrompida no próximo passo (cooperativo); se o worker morreu, é liberada
        db.execute("UPDATE agent_tasks SET status = 'cancelled', finished_at = ? WHERE id = ?", (db.now_iso(), t["id"]))
    set_agent(code, status="idle", current_task_id=None, current_step=None, progress=0, last_error=None, status_reason=None)
    emit(code, "restarted", f"Agente reiniciado por {by}")


def run_now(code: str, by: str) -> str | None:
    from .handlers import DEFAULT_KIND
    return enqueue(code, DEFAULT_KIND.get(code, code), f"Execução manual solicitada por {by}", priority=1, created_by=by, dedupe_key=f"{code}:manual")


# ---------------- Worker (processo separado na nuvem ou thread local) ----------------

class Worker:
    def __init__(self, concurrency: int = 4, poll_s: float = 2.0, kind: str = "agents"):
        self.id = f"{socket.gethostname()}:{os.getpid()}:{secrets.token_hex(2)}"
        self.concurrency, self.poll_s, self.kind = concurrency, poll_s, kind
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="zeus-agent")
        self._running: dict[str, object] = {}
        self._thread: threading.Thread | None = None

    def beat(self) -> None:
        now = db.now_iso()
        db.execute("""INSERT INTO worker_heartbeats (worker_id, kind, host, pid, started_at, last_beat_at, info_json) VALUES (?, ?, ?, ?, ?, ?, ?)
                      ON CONFLICT (worker_id) DO UPDATE SET last_beat_at = excluded.last_beat_at, info_json = excluded.info_json""",
                   (self.id, self.kind, socket.gethostname(), os.getpid(), now, now, json.dumps({"running": list(self._running)})))
        running = [c for c in self._running]
        if running:
            db.execute(f"UPDATE agents SET last_heartbeat_at = ? WHERE code IN ({','.join('?' * len(running))})", [now, *running])

    def _run_one(self, task: dict) -> None:
        try:
            execute(task)
        finally:
            self._running.pop(task["agent_code"], None)
            db.close()

    def loop_once(self) -> None:
        self.beat()
        schedule_master()
        while len(self._running) < self.concurrency:
            t = claim_next(self.id, set(self._running))
            if not t:
                break
            self._running[t["agent_code"]] = t["id"]
            self._pool.submit(self._run_one, t)

    def run_forever(self) -> None:
        ensure_agents()
        while not self._stop.is_set():
            try:
                self.loop_once()
            except Exception:
                traceback.print_exc()
            self._stop.wait(self.poll_s)
        db.close()

    def start_thread(self) -> None:
        if not self._thread:
            self._thread = threading.Thread(target=self.run_forever, name="zeus-worker", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

"""Rotinas reais de cada agente. Cada função recebe TaskCtx e retorna um resumo verificável (summary + dados)."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone

from .. import db
from ..config import get_settings
from . import healing
from .runtime import AGENT_CODES, TASK_TIMEOUT_MIN, WORKER_STALE_S, TaskCtx, enqueue

DEFAULT_KIND = {c: "periodic" for c in AGENT_CODES} | {"zeus_master": "plan_cycle"}


def _ago(minutes: int) -> str:
    return db.to_iso(datetime.now(timezone.utc) - timedelta(minutes=minutes))


def _real_orgs() -> list[str]:
    return [r["id"] for r in db.rows("SELECT o.id FROM organizations o WHERE EXISTS (SELECT 1 FROM users u WHERE u.org_id = o.id AND u.deleted_at IS NULL)")]


# ---------------- Coordenação ----------------

def zeus_master(ctx: TaskCtx) -> dict:
    ctx.step("Verificando agendas dos agentes", 0.1)
    agents = db.rows("SELECT * FROM agents WHERE code != 'zeus_master'")
    dispatched, skipped = [], []
    for i, a in enumerate(agents):
        if not a["enabled"] or a["status"] in ("paused", "restarting"):
            skipped.append(a["code"])
            continue
        last = db.parse_dt(a["last_finished_at"])
        due = not last or datetime.now(timezone.utc) - last >= timedelta(minutes=a["interval_minutes"])
        if due:
            tid = ctx.handoff(a["code"], DEFAULT_KIND[a["code"]], f"Rotina periódica de {a['name']}", f"Agenda vencida (a cada {a['interval_minutes']} min)",
                              dedupe_key=f"{a['code']}:periodic")
            if tid:
                dispatched.append(a["code"])
        ctx.step(f"Agenda analisada: {a['name']}", 0.1 + 0.6 * (i + 1) / len(agents))
    ctx.step("Procurando conflitos na fila", 0.8)
    dup = db.rows("""SELECT dedupe_key, COUNT(*) n FROM agent_tasks WHERE status = 'queued' AND dedupe_key IS NOT NULL GROUP BY dedupe_key HAVING COUNT(*) > 1""")
    for d in dup:
        extra = db.rows("SELECT id FROM agent_tasks WHERE status = 'queued' AND dedupe_key = ? ORDER BY created_at", (d["dedupe_key"],))[1:]
        for e in extra:
            db.execute("UPDATE agent_tasks SET status = 'cancelled', error = 'Duplicada (conflito resolvido pelo ZEUS MASTER)', finished_at = ? WHERE id = ?", (db.now_iso(), e["id"]))
    ctx.step("Consolidando última hora", 0.9)
    stats = db.one("SELECT SUM(CASE WHEN status='done' THEN 1 ELSE 0 END) done, SUM(CASE WHEN status='failed' THEN 1 ELSE 0 END) failed FROM agent_tasks WHERE finished_at >= ?", (_ago(60),))
    return {"summary": f"{len(dispatched)} tarefa(s) distribuída(s); {len(dup)} conflito(s) resolvido(s); última hora: {stats['done'] or 0} concluídas, {stats['failed'] or 0} falhas",
            "dispatched": dispatched, "skipped_paused": skipped, "conflicts": len(dup)}


# ---------------- Mercado ----------------

def radar_global(ctx: TaskCtx) -> dict:
    from ..services import monitoring
    ctx.step("Buscando monitores vencidos", 0.1)
    due = db.rows("SELECT * FROM monitors WHERE active = 1 AND (next_run_at IS NULL OR next_run_at <= ?)", (db.now_iso(),))
    total = db.scalar("SELECT COUNT(*) FROM monitors WHERE active = 1") or 0
    if not total:
        ctx.waiting("Nenhum monitor de mercado criado pelos clientes.")
        return {"summary": "Nenhum monitor ativo para executar.", "monitors": 0}
    new_items, pending = 0, 0
    for i, m in enumerate(due):
        ctx.step(f"Coletando: {m['name']}", 0.1 + 0.8 * i / max(1, len(due)))
        res = monitoring.run_monitor(m)
        for r in res["results"]:
            pending += r["status"] == "pending_credentials"
            new_items += r.get("new", 0) or 0
            if r.get("new"):
                ctx.event("data_found", f"{r['new']} anúncio(s) novo(s) em '{m['name']}'", {"monitor": m["id"], **{k: r.get(k) for k in ("found", "new", "changed")}})
    if pending and pending == len(due):
        ctx.waiting("Credencial pendente: Ad Library sem token (conecte a Meta com o e-mail do proprietário). Coletas registradas como pendentes.")
    if new_items:
        ctx.handoff("trend_detector", "periodic", "Recalcular tendências", f"{new_items} anúncio(s) novo(s) coletado(s)", {"new_items": new_items}, dedupe_key="trend_detector:periodic")
        ctx.handoff("creative_analyst", "periodic", "Analisar criativos novos", "Novos criativos para agrupar", {"new_items": new_items}, dedupe_key="creative_analyst:periodic")
        ctx.handoff("data_validator", "periodic", "Validar dados novos", "Conferir integridade da nova coleta", dedupe_key="data_validator:periodic")
    return {"summary": f"{len(due)} monitor(es) executado(s); {new_items} anúncio(s) novo(s); {pending} pendente(s) de credencial", "due": len(due), "new": new_items}


def meta_intelligence(ctx: TaskCtx) -> dict:
    from ..integrations import meta_marketing
    from ..services import monitoring
    s = get_settings()
    ctx.step("Verificando credenciais Meta", 0.1)
    from ..integrations import meta_ad_library
    if not meta_ad_library.resolve_token()[0] and not meta_marketing.configured():
        ctx.waiting("Credenciais pendentes: configure META_APP_ID/META_APP_SECRET no servidor e conecte a Meta com o e-mail do proprietário.")
        return {"summary": "Aguardando credenciais da Meta.", "synced": 0}
    synced = []
    if meta_marketing.configured():
        ctx.step("Sincronizando contas Meta Ads autorizadas", 0.4)
        synced = monitoring.sync_meta_accounts()
    ctx.step("Medindo novas peças da Ad Library (24 h)", 0.8)
    new_ads = db.scalar("SELECT COUNT(*) FROM ads WHERE source_code = 'meta_ad_library' AND first_seen_at >= ?", (_ago(1440),)) or 0
    changed = db.scalar("""SELECT COUNT(*) FROM ad_snapshots s JOIN ads a ON a.id = s.ad_id WHERE a.source_code = 'meta_ad_library' AND s.change_kind IN ('changed','stopped','reactivated')
                           AND s.collected_at >= ?""", (_ago(1440),)) or 0
    errors = [x for x in synced if x.get("error")]
    return {"summary": f"{len(synced)} conta(s) sincronizada(s) ({len(errors)} com erro); {new_ads} peças novas e {changed} mudanças na Ad Library em 24 h",
            "accounts": synced, "new_ads_24h": new_ads, "changes_24h": changed}


def _recent_real_ads(days: int = 14) -> list[dict]:
    return db.rows("SELECT * FROM ads WHERE is_demo = 0 AND COALESCE(start_date, substr(first_seen_at, 1, 10)) >= ?", (str(db.today() - timedelta(days=days)),))


def creative_analyst(ctx: TaskCtx) -> dict:
    from ..services import creatives
    ctx.step("Carregando anúncios reais dos últimos 14 dias", 0.1)
    ads = _recent_real_ads()
    if not ads:
        return {"summary": "Nenhum anúncio real coletado ainda — nada a analisar.", "n": 0}
    ctx.step(f"Agrupando {len(ads)} anúncios por similaridade", 0.4)
    groups = creatives.persist_clusters([a for a in ads if not a["cluster_id"]])
    ctx.step("Medindo padrões de copy", 0.7)
    p = creatives.patterns(ads)
    top = {k: (p[k][0]["label"] if p.get(k) else None) for k in ("promises", "social_proof", "ctas", "structures")}
    ctx.event("analysis_done", "Padrões criativos atualizados", {"n": p["n"], "top": top, "new_clusters": groups})
    if groups:
        ctx.handoff("report_generator", "periodic", "Incluir novos padrões no relatório", f"{groups} novo(s) grupo(s) de criativos", dedupe_key="report_generator:periodic")
    return {"summary": f"{len(ads)} anúncios analisados; {groups} grupo(s) novo(s); estrutura mais comum: {top['structures']}", "top": top, "insufficient": p.get("note")}


def offer_hunter(ctx: TaskCtx) -> dict:
    ctx.step("Procurando ofertas novas (7 dias)", 0.3)
    since = str(db.today() - timedelta(days=6))
    rows = db.rows("""SELECT o.id, o.landing_domain, o.first_seen_at, COUNT(a.id) n, COUNT(DISTINCT a.advertiser_id) advs FROM offers o JOIN ads a ON a.offer_id = o.id
                      WHERE o.is_demo = 0 AND o.first_seen_at >= ? GROUP BY o.id, o.landing_domain, o.first_seen_at ORDER BY n DESC LIMIT 30""", (since,))
    for r in rows[:5]:
        ctx.event("data_found", f"Oferta nova: {r['landing_domain']} ({r['n']} anúncios, {r['advs']} anunciantes)", r)
    if rows:
        ctx.handoff("report_generator", "periodic", "Registrar ofertas encontradas", f"{len(rows)} oferta(s) nova(s)", dedupe_key="report_generator:periodic")
    return {"summary": f"{len(rows)} oferta(s) nova(s) observada(s) nos últimos 7 dias", "offers": rows[:30]}


def trend_detector(ctx: TaskCtx) -> dict:
    from ..services import alerts, trends
    found = []
    for i, g in enumerate(("offer", "niche", "advertiser")):
        ctx.step(f"Comparando períodos por {g}", 0.1 + 0.25 * i)
        r = trends.radar(0, {"period_days": 7}, g, limit=100)
        for x in r["results"]:
            cur, prev = x["ads_current_window"], x["ads_previous_window"]
            if cur >= 5 and cur >= max(prev, 1) * 1.5:
                found.append({"group": g, "label": x["label"], "prev": prev, "cur": cur, "trend": x["trend"]["score"]})
    ctx.step("Gerando alertas de mercado", 0.85)
    created = sum(alerts.evaluate(o, 0, scope="market") for o in _real_orgs())
    for f in found[:5]:
        ctx.event("data_found", f"Crescimento: {f['label']} ({f['prev']} → {f['cur']} anúncios)", f)
    return {"summary": f"{len(found)} crescimento(s) relevante(s); {created} alerta(s) novo(s)", "changes": found[:50], "alerts": created}


def competitor_watcher(ctx: TaskCtx) -> dict:
    ctx.step("Lendo anunciantes monitorados", 0.2)
    names = sorted({n for m in db.rows("SELECT advertisers FROM monitors WHERE active = 1") for n in db.jload(m["advertisers"], [])})
    if not names:
        ctx.waiting("Nenhum concorrente configurado nos monitores.")
        return {"summary": "Nenhum concorrente configurado.", "watched": 0}
    out = []
    for i, n in enumerate(names):
        ctx.step(f"Verificando mudanças: {n}", 0.2 + 0.7 * i / len(names))
        r = db.one("""SELECT COUNT(DISTINCT CASE WHEN s.change_kind = 'new' THEN s.ad_id END) new_ads,
                      COUNT(DISTINCT CASE WHEN s.change_kind IN ('changed','stopped','reactivated') THEN s.ad_id END) changed
                      FROM ad_snapshots s JOIN ads a ON a.id = s.ad_id JOIN advertisers adv ON adv.id = a.advertiser_id
                      WHERE a.is_demo = 0 AND lower(adv.name) LIKE ? AND s.collected_at >= ?""", (f"%{n.lower()}%", _ago(1440)))
        out.append({"advertiser": n, **r})
    return {"summary": f"{len(names)} concorrente(s) verificado(s); {sum(x['new_ads'] or 0 for x in out)} peça(s) nova(s), {sum(x['changed'] or 0 for x in out)} mudança(s) em 24 h",
            "watched": out, "note": "Somente mudanças observáveis; vendas e lucro de concorrentes não são estimados."}


# ---------------- Operações ----------------

def performance_agent(ctx: TaskCtx) -> dict:
    from ..services import alerts, finance
    orgs = [r["org_id"] for r in db.rows("SELECT DISTINCT org_id FROM campaigns WHERE is_demo = 0")]
    if not orgs:
        return {"summary": "Nenhum cliente com campanhas conectadas.", "orgs": 0}
    created, negative = 0, 0
    for i, o in enumerate(orgs):
        ctx.step(f"Analisando cliente {i + 1}/{len(orgs)}", 0.1 + 0.8 * i / len(orgs))
        f = finance.compute(o, 0, db.today() - timedelta(days=6), db.today(), "campaign")
        negative += sum(1 for r in f["rows"] if r["net_profit_cents"] < 0 and r["spend_cents"] > 0)
        created += alerts.evaluate(o, 0, scope="own")
    return {"summary": f"{len(orgs)} cliente(s) analisado(s); {negative} campanha(s) com prejuízo em 7 dias; {created} alerta(s) novo(s)", "orgs": len(orgs)}


def checkout_monitor(ctx: TaskCtx) -> dict:
    from ..routes.performance import connection_state
    ctx.step("Verificando conexões de checkout", 0.2)
    creds = db.rows("SELECT * FROM connector_credentials WHERE source_code LIKE 'checkout:%'")
    states: dict[str, int] = {}
    problems = []
    for c in creds:
        st = connection_state(c)["state"]
        states[st] = states.get(st, 0) + 1
        if st in ("erro_autenticacao", "erro_processamento"):
            problems.append({"org": c["org_id"], "platform": c["source_code"].split(":")[1], "state": st})
        if st == "aguardando_primeiro_evento" and db.parse_dt(c["created_at"]) < datetime.now(timezone.utc) - timedelta(days=3):
            problems.append({"org": c["org_id"], "platform": c["source_code"].split(":")[1], "state": "sem_eventos_3_dias"})
    ctx.step("Procurando inconsistências de vendas", 0.6)
    incons = db.one("""SELECT SUM(CASE WHEN status='paid' AND gross_cents <= 0 THEN 1 ELSE 0 END) zero_paid,
                       SUM(CASE WHEN status='paid' AND paid_at IS NULL THEN 1 ELSE 0 END) paid_no_date FROM orders WHERE is_demo = 0""")
    over_refund = db.scalar("""SELECT COUNT(*) FROM (SELECT r.order_id FROM refunds r JOIN orders o ON o.id = r.order_id WHERE o.is_demo = 0
                               GROUP BY r.order_id, o.gross_cents HAVING SUM(r.amount_cents) > o.gross_cents) x""") or 0
    dups = db.scalar("SELECT COUNT(*) FROM checkout_events WHERE status = 'duplicate' AND received_at >= ?", (_ago(1440),)) or 0
    failed_billing = db.scalar("SELECT COUNT(*) FROM webhook_events WHERE status = 'failed'") or 0
    if failed_billing:
        healing.open_incident("billing_webhooks_failed", "billing:failed_webhooks", f"{failed_billing} webhook(s) de assinatura com falha", "warning", 1,
                              "Reprocessar webhooks com falha (procedimento autorizado).", "reprocess_webhooks", ctx)
    return {"summary": f"{len(creds)} conexão(ões); {len(problems)} com problema; {dups} reenvio(s) barrado(s) em 24 h; {failed_billing} webhook(s) de assinatura com falha",
            "states": states, "problems": problems[:50], "inconsistencies": {**(incons or {}), "refund_over_gross": over_refund}, "duplicates_24h": dups}


def data_validator(ctx: TaskCtx) -> dict:
    from ..services.monitoring import source_health
    ctx.step("Medindo integridade dos anúncios", 0.2)
    total = db.scalar("SELECT COUNT(*) FROM ads WHERE is_demo = 0") or 0
    incomplete = db.scalar("SELECT COUNT(*) FROM ads WHERE is_demo = 0 AND (body_text IS NULL OR start_date IS NULL OR landing_domain IS NULL)") or 0
    ctx.step("Procurando conteúdo duplicado", 0.5)
    dup = db.scalar("""SELECT COUNT(*) FROM (SELECT advertiser_id, content_hash FROM ads WHERE is_demo = 0 AND content_hash IS NOT NULL
                       GROUP BY advertiser_id, content_hash HAVING COUNT(*) > 1) x""") or 0
    ctx.step("Conferindo atualidade das fontes", 0.8)
    stale = [s["name"] for s in source_health() if s.get("stale")]
    orders_no_currency = db.scalar("SELECT COUNT(*) FROM orders WHERE is_demo = 0 AND (currency IS NULL OR currency = '')") or 0
    score = None if total == 0 else round(100 * (1 - incomplete / total) * (0.9 if stale else 1), 1)
    return {"summary": ("Sem anúncios reais para validar." if not total else f"Qualidade {score}/100: {incomplete} de {total} incompletos; {dup} grupo(s) de conteúdo repetido")
            + (f"; fontes desatualizadas: {', '.join(stale)}" if stale else ""), "score": score, "incomplete": incomplete, "duplicate_groups": dup, "stale_sources": stale,
            "orders_without_currency": orders_no_currency}


def report_generator(ctx: TaskCtx) -> dict:
    ctx.step("Coletando últimos resultados dos agentes", 0.3)
    last = {}
    for a in db.rows("SELECT code, name, status, last_result, last_finished_at, tasks_done, tasks_failed FROM agents"):
        last[a["code"]] = a
    ctx.step("Gerando relatório consolidado", 0.7)
    rid = db.new_id("rpt_")
    db.insert("agent_reports", {"id": rid, "kind": "consolidated", "summary_json": json.dumps(last, ensure_ascii=False), "created_at": db.now_iso()})
    return {"summary": f"Relatório consolidado {rid[-6:]} com {len(last)} agentes", "report_id": rid}


# ---------------- Engenharia: saúde, erros, correção, testes, recuperação, segurança ----------------

def system_guardian(ctx: TaskCtx) -> dict:
    checks = {}
    ctx.step("Verificando banco de dados", 0.1)
    if not db.is_postgres():
        checks["db"] = db.scalar("PRAGMA quick_check")
    ctx.step("Verificando disco", 0.25)
    du = shutil.disk_usage(get_settings().database_path.rsplit("/", 1)[0] if "/" in get_settings().database_path else ".")
    checks["disk_free_pct"] = round(du.free / du.total * 100, 1)
    ctx.step("Verificando workers e tarefas presas", 0.45)
    stale = db.rows("SELECT worker_id, last_beat_at FROM worker_heartbeats WHERE last_beat_at < ?", (db.to_iso(datetime.now(timezone.utc) - timedelta(seconds=WORKER_STALE_S)),))
    stuck = db.rows("SELECT id, agent_code FROM agent_tasks WHERE status = 'running' AND started_at < ?", (_ago(TASK_TIMEOUT_MIN),))
    ctx.step("Verificando erros, fontes e webhooks", 0.7)
    recent_errors = db.scalar("SELECT COUNT(*) FROM app_errors WHERE created_at >= ?", (_ago(10),)) or 0
    outages = db.rows("SELECT source_code, started_at FROM source_outages WHERE ended_at IS NULL")
    checks.update(stale_workers=len(stale), stuck_tasks=len(stuck), errors_10min=recent_errors, open_outages=len(outages))
    problems = 0
    if checks.get("db") not in (None, "ok"):
        problems += 1
        healing.open_incident("db_integrity", "db:integrity", "Falha na verificação de integridade do banco", "critical", 3, str(checks["db"]), None, ctx)
    if checks["disk_free_pct"] < 10:
        problems += 1
        healing.open_incident("disk_low", "disk:low", f"Disco com {checks['disk_free_pct']}% livre", "critical", 3, "Ampliar disco ou limpar backups antigos.", None, ctx)
    if stuck:
        problems += 1
        healing.open_incident("stuck_tasks", "tasks:stuck", f"{len(stuck)} tarefa(s) presa(s) há mais de {TASK_TIMEOUT_MIN} min", "warning", 1,
                              "Tarefas em execução sem término — worker provavelmente interrompido.", "reset_stuck_tasks", ctx)
    if stale:
        problems += 1
        ctx.handoff("recovery_agent", "periodic", "Recuperar workers parados", f"{len(stale)} worker(s) sem heartbeat", {"workers": [w["worker_id"] for w in stale]},
                    dedupe_key="recovery_agent:periodic")
    if recent_errors:
        ctx.handoff("bug_hunter", "periodic", "Investigar erros recentes", f"{recent_errors} erro(s) nos últimos 10 min", dedupe_key="bug_hunter:periodic")
    if outages:
        ctx.handoff("recovery_agent", "periodic", "Recuperar fontes indisponíveis", f"{len(outages)} fonte(s) em indisponibilidade", dedupe_key="recovery_agent:periodic")
    return {"summary": f"{'Tudo saudável' if not problems and not recent_errors and not outages else f'{problems} problema(s) detectado(s)'} — disco {checks['disk_free_pct']}% livre, "
                       f"{recent_errors} erro(s) em 10 min, {len(outages)} fonte(s) fora", "checks": checks}


def bug_hunter(ctx: TaskCtx) -> dict:
    ctx.step("Lendo exceções registradas", 0.2)
    cursor = db.scalar("SELECT value FROM app_settings WHERE key = 'bug_hunter_cursor'") or "1970"
    errs = db.rows("SELECT * FROM app_errors WHERE created_at > ? ORDER BY created_at LIMIT 500", (cursor,))
    grouped = healing.group_errors(errs)
    opened = 0
    for i, g in enumerate(grouped):
        ctx.step(f"Investigando: {g['title'][:60]}", 0.3 + 0.6 * i / max(1, len(grouped)))
        diag = healing.diagnose(g)
        inc = healing.open_incident(diag["kind"], g["fingerprint"], g["title"], diag["severity"], diag["risk"], diag["diagnosis"], diag["playbook"], ctx,
                                    sample=g["sample"], count=g["count"])
        opened += inc["created"]
    if errs:
        db.execute("INSERT INTO app_settings (key, value) VALUES ('bug_hunter_cursor', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (errs[-1]["created_at"],))
    return {"summary": f"{len(errs)} erro(s) lido(s) em {len(grouped)} grupo(s); {opened} incidente(s) novo(s)", "groups": [{k: g[k] for k in ("fingerprint", "title", "count")} for g in grouped]}


def auto_fixer(ctx: TaskCtx) -> dict:
    if ctx.params.get("fix_id"):  # patch nível 2 recebido para preparar em ambiente isolado
        return healing.prepare_patch(ctx, ctx.params["fix_id"])
    ctx.step("Procurando incidentes com procedimento autorizado", 0.2)
    incs = db.rows("SELECT * FROM incidents WHERE status = 'open' AND playbook IS NOT NULL ORDER BY risk_level, last_seen")
    done = []
    for inc in incs:
        res = healing.run_level1(ctx, inc)
        if res:
            done.append(res)
    return {"summary": f"{len(done)} correção(ões) automática(s) iniciada(s); {len(incs) - len(done)} incidente(s) exigem outra abordagem", "fixes": done}


def code_reviewer(ctx: TaskCtx) -> dict:
    fid = ctx.params.get("fix_id")
    if not fid:
        pending = db.rows("SELECT id FROM fix_actions WHERE level = 2 AND status = 'patch_ready'")
        for p in pending:
            ctx.handoff("code_reviewer", "review", "Revisar patch pendente", "Patch aguardando revisão", {"fix_id": p["id"]}, dedupe_key=f"review:{p['id']}")
        return {"summary": f"{len(pending)} patch(es) encaminhado(s) para revisão"}
    return healing.review_patch(ctx, fid)


def test_agent(ctx: TaskCtx) -> dict:
    fid = ctx.params.get("fix_id")
    if fid:
        return healing.validate_fix(ctx, fid)
    return healing.run_suite(ctx)


def recovery_agent(ctx: TaskCtx) -> dict:
    ctx.step("Procurando workers sem heartbeat", 0.2)
    stale = db.rows("SELECT worker_id FROM worker_heartbeats WHERE last_beat_at < ?", (db.to_iso(datetime.now(timezone.utc) - timedelta(seconds=WORKER_STALE_S)),))
    requeued = 0
    for w in stale:
        requeued += db.execute("UPDATE agent_tasks SET status = 'queued', claimed_by = NULL, step = 'Reenfileirada pelo RECOVERY AGENT' WHERE status = 'running' AND claimed_by = ?", (w["worker_id"],))
        db.execute("DELETE FROM worker_heartbeats WHERE worker_id = ?", (w["worker_id"],))
        ctx.event("fix_applied", f"Worker {w['worker_id']} removido; tarefas reenfileiradas", {"worker": w["worker_id"]})
    ctx.step("Agendando novas tentativas de fontes indisponíveis", 0.6)
    retried = 0
    for o in db.rows("SELECT * FROM source_outages WHERE ended_at IS NULL"):
        mins = (datetime.now(timezone.utc) - db.parse_dt(o["started_at"])).total_seconds() / 60
        backoff = min(15 * 2 ** int(mins // 60), 720)  # 15 min, dobrando a cada hora de indisponibilidade, máx. 12 h
        n = db.execute("UPDATE monitors SET next_run_at = ? WHERE active = 1 AND sources LIKE ? AND (next_run_at IS NULL OR next_run_at > ?)",
                       (db.to_iso(datetime.now(timezone.utc) + timedelta(minutes=backoff)), f'%"{o["source_code"]}"%', db.to_iso(datetime.now(timezone.utc) + timedelta(minutes=backoff))))
        retried += n
    ctx.step("Verificando agentes em erro", 0.85)
    restarted = []
    for a in db.rows("SELECT code FROM agents WHERE status = 'error'"):
        from .runtime import restart
        restart(a["code"], "RECOVERY AGENT")
        restarted.append(a["code"])
    return {"summary": f"{len(stale)} worker(s) parado(s) tratado(s), {requeued} tarefa(s) reenfileirada(s); {retried} monitor(es) reagendado(s); {len(restarted)} agente(s) reiniciado(s)",
            "restarted": restarted}


def security_guardian(ctx: TaskCtx) -> dict:
    s = get_settings()
    findings = []
    ctx.step("Auditando configuração", 0.15)
    if s.is_production and s.allow_sandbox_payments:
        findings.append(("critical", "Sandbox de pagamentos ativo em produção"))
    if not s.owner_emails:
        findings.append(("warning", "Nenhum proprietário configurado (ZEUS_OWNER_EMAILS)"))
    if any(o.strip() == "*" for o in s.cors_origins):
        findings.append(("warning", "CORS aberto para qualquer origem"))
    if s.is_production and not s.trust_proxy:
        findings.append(("info", "Produção sem ZEUS_TRUST_PROXY=1: limites por IP usam o IP do proxy"))
    ctx.step("Conferindo privilégios administrativos", 0.4)
    allowed = set(s.admin_emails) | set(s.owner_emails)
    drift = [u["email"] for u in db.rows("SELECT email FROM users WHERE role = 'admin' AND deleted_at IS NULL") if u["email"] not in allowed]
    if drift:
        findings.append(("critical", f"Administradores fora da lista autorizada: {', '.join(drift)}"))
    ctx.step("Procurando comportamento anormal", 0.7)
    fails = db.scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'auth.login_failed' AND created_at >= ?", (_ago(60),)) or 0
    bad_sig = db.scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'webhook.checkout.invalid_signature' AND created_at >= ?", (_ago(1440),)) or 0
    denied = db.scalar("SELECT COUNT(*) FROM audit_logs WHERE action = 'owner_area.denied' AND created_at >= ?", (_ago(1440),)) or 0
    if fails > 30:
        findings.append(("warning", f"{fails} logins falhos na última hora (possível ataque de senha)"))
    if bad_sig > 20:
        findings.append(("warning", f"{bad_sig} webhooks com assinatura inválida em 24 h"))
    if denied:
        findings.append(("warning", f"{denied} tentativa(s) de acesso à área privada por contas não autorizadas em 24 h"))
    for sev, msg in findings:
        if sev != "info":
            healing.open_incident("security", f"security:{msg[:60]}", msg, sev, 3, "Requer decisão do proprietário. O agente não altera credenciais nem permissões.", None, ctx)
    return {"summary": f"{len(findings)} achado(s) de segurança" + (f": {findings[0][1]}" if findings else " — nenhum problema"), "findings": findings}


HANDLERS = {
    "plan_cycle": zeus_master, "zeus_master": zeus_master, "radar_global": radar_global, "meta_intelligence": meta_intelligence,
    "creative_analyst": creative_analyst, "offer_hunter": offer_hunter, "trend_detector": trend_detector, "performance_agent": performance_agent,
    "checkout_monitor": checkout_monitor, "data_validator": data_validator, "competitor_watcher": competitor_watcher, "report_generator": report_generator,
    "system_guardian": system_guardian, "bug_hunter": bug_hunter, "auto_fixer": auto_fixer, "code_reviewer": code_reviewer, "test_agent": test_agent,
    "recovery_agent": recovery_agent, "security_guardian": security_guardian,
}


def handler_for(task: dict):
    if task["kind"] in ("periodic", "review", "validate", "prepare_patch"):
        return HANDLERS[task["agent_code"]]
    return HANDLERS.get(task["kind"]) or HANDLERS.get(task["agent_code"])

// ZEUS AI COMMAND CENTER — pacote PRIVADO (entregue somente ao proprietário pelo backend).
// Tudo o que aparece aqui vem dos eventos reais do runtime dos agentes. Nada é animado sem um evento correspondente.
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";

type Ctx = { token: string; apiBase: string };
let CTX: Ctx = { token: "", apiBase: "" };

async function call(path: string, opts: { method?: string; body?: any } = {}) {
  const r = await fetch(CTX.apiBase + path, { method: opts.method || (opts.body ? "POST" : "GET"), headers: { Authorization: `Bearer ${CTX.token}`, ...(opts.body ? { "Content-Type": "application/json" } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j?.error?.message || `HTTP ${r.status}`);
  return j;
}

const ROOMS = [
  { id: "coordenacao", label: "Coordenação", hint: "Distribuição e consolidação" },
  { id: "mercado", label: "Inteligência de Mercado", hint: "Anúncios, ofertas, tendências" },
  { id: "operacoes", label: "Operações", hint: "Campanhas, checkouts, dados, relatórios" },
  { id: "engenharia", label: "Engenharia e Manutenção", hint: "Saúde, erros, correções, testes, segurança" },
];
const STATUS: Record<string, { label: string; color: string; ring: string }> = {
  working: { label: "Trabalhando", color: "#22d3ee", ring: "ring-cyan-400/50" },
  idle: { label: "Aguardando tarefa", color: "#64748b", ring: "ring-white/5" },
  waiting: { label: "Aguardando dados", color: "#a78bfa", ring: "ring-violet-400/30" },
  waiting_credentials: { label: "Aguardando credenciais", color: "#f59e0b", ring: "ring-amber-400/40" },
  paused: { label: "Pausado", color: "#94a3b8", ring: "ring-slate-400/30" },
  error: { label: "Erro", color: "#f43f5e", ring: "ring-rose-500/60" },
  restarting: { label: "Reiniciando", color: "#38bdf8", ring: "ring-sky-400/40" },
};
const EV: Record<string, [string, string]> = {
  task_queued: ["＋", "text-slate-400"], task_started: ["▶", "text-cyan-300"], step: ["·", "text-slate-400"], data_found: ["◆", "text-emerald-300"],
  analysis_done: ["✓", "text-emerald-300"], handoff: ["⇢", "text-violet-300"], error: ["!", "text-rose-300"], fix_started: ["🔧", "text-amber-300"],
  fix_applied: ["🔧", "text-amber-200"], test_passed: ["✔", "text-emerald-300"], test_failed: ["✖", "text-rose-300"], rollback: ["↺", "text-amber-300"],
  task_done: ["■", "text-emerald-200"], paused: ["Ⅱ", "text-slate-300"], resumed: ["▶", "text-slate-300"], restarted: ["⟳", "text-sky-300"],
  waiting: ["…", "text-amber-200"], settings: ["⚙", "text-slate-300"],
};
const ago = (iso?: string | null) => {
  if (!iso) return "nunca";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  return s < 60 ? `há ${Math.max(1, Math.round(s))}s` : s < 3600 ? `há ${Math.round(s / 60)} min` : s < 86400 ? `há ${Math.round(s / 3600)} h` : `há ${Math.round(s / 86400)} d`;
};
// Próximo ciclo = última execução + intervalo configurado (o ZEUS MASTER distribui quando vence)
const nextCycle = (a: any) => {
  if (a.status === "paused") return "pausado";
  if (a.status === "working") return "agora";
  if (!a.last_finished_at || !a.interval_minutes) return "em breve";
  const s = (new Date(a.last_finished_at).getTime() + a.interval_minutes * 60000 - Date.now()) / 1000;
  return s <= 60 ? "em instantes" : s < 3600 ? `em ${Math.round(s / 60)} min` : `em ${Math.round(s / 3600)} h`;
};
const hhmmss = (iso: string) => new Date(iso).toLocaleTimeString("pt-BR");
const initials = (n: string) => n.split(/\s+/).map((w) => w[0]).join("").slice(0, 2);

function Workstation({ a, onOpen, deskRef }: { a: any; onOpen: () => void; deskRef: (el: HTMLElement | null) => void }) {
  const st = STATUS[a.status] || STATUS.idle;
  const working = a.status === "working";
  const progress = Math.round((a.task_progress ?? a.progress ?? 0) * 100);
  return (
    <button ref={deskRef} onClick={onOpen} data-agent={a.code} aria-label={`${a.name}: ${st.label}`}
      className={`group relative flex w-full flex-col rounded-xl border border-white/5 bg-[#0b1222]/90 p-3 text-left ring-1 ${st.ring} transition hover:border-cyan-400/30 hover:bg-[#0e1730] focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400`}>
      <div className="flex items-start gap-3">
        <svg viewBox="0 0 64 52" className="h-12 w-14 shrink-0" aria-hidden>
          <rect x="4" y="40" width="56" height="5" rx="2" fill="#1e293b" />
          <rect x="28" y="33" width="8" height="8" fill="#334155" />
          <rect x="10" y="4" width="44" height="30" rx="3" fill="#0f172a" stroke={working ? st.color : "#334155"} strokeWidth="1.5" />
          <rect x="13" y="7" width="38" height="24" rx="1.5" fill={working ? "#082f49" : a.status === "error" ? "#3f0d18" : "#0b1120"} />
          {working && (
            <g fill={st.color}>
              <rect x="16" y="11" width="20" height="2" opacity=".9"><animate attributeName="width" values="6;28;14;24" dur="2.2s" repeatCount="indefinite" /></rect>
              <rect x="16" y="16" width="26" height="2" opacity=".6"><animate attributeName="width" values="20;10;30;18" dur="1.7s" repeatCount="indefinite" /></rect>
              <rect x="16" y="21" width="14" height="2" opacity=".4"><animate attributeName="width" values="8;22;12" dur="2.6s" repeatCount="indefinite" /></rect>
            </g>
          )}
          {a.status === "error" && <text x="32" y="24" textAnchor="middle" fontSize="12" fill="#fb7185" fontWeight="700">!</text>}
          {(a.status === "paused") && <g fill="#94a3b8"><rect x="27" y="13" width="3" height="12" /><rect x="34" y="13" width="3" height="12" /></g>}
          {a.status === "waiting_credentials" && <text x="32" y="24" textAnchor="middle" fontSize="11" fill="#f59e0b">🔑</text>}
        </svg>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="grid h-6 w-6 shrink-0 place-items-center rounded-md text-[10px] font-bold text-slate-950" style={{ background: a.code === "zeus_master" ? "linear-gradient(135deg,#fde047,#f59e0b)" : st.color }}>
              {a.code === "zeus_master" ? "⚡" : initials(a.name)}
            </span>
            <p className="truncate text-[13px] font-semibold tracking-wide text-slate-100">{a.name}</p>
          </div>
          <p className="mt-0.5 truncate text-[11px] text-slate-500">{a.role}</p>
          <p className="mt-1 flex items-center gap-1.5 whitespace-nowrap text-[11px] font-medium" style={{ color: st.color }}>
            <span className={`h-2 w-2 rounded-full ${working || a.status === "error" ? "animate-pulse" : ""}`} style={{ background: st.color }} />{st.label}
            {a.queued > 0 && <span className="text-slate-500">· {a.queued} na fila</span>}
          </p>
        </div>
      </div>
      <div className="mt-2 min-h-[44px] text-[11px] leading-snug">
        {working ? (
          <>
            <p className="truncate text-slate-200">{a.task_title}</p>
            <p className="truncate text-slate-400">{a.task_step || a.current_step}</p>
            <div className="mt-1.5 h-1 overflow-hidden rounded bg-white/5"><div className="h-full bg-cyan-400 transition-all duration-700" style={{ width: `${progress}%` }} /></div>
          </>
        ) : (
          <p className="line-clamp-2 text-slate-400">{a.status_reason || a.last_error || a.last_result || "Ainda não executou."}</p>
        )}
      </div>
      <p className="mt-1 text-[10px] text-slate-600">última: {ago(a.last_finished_at)} · próxima: {nextCycle(a)} · {a.tasks_done} ok / {a.tasks_failed} falhas{a.avg_ms ? ` · ${(a.avg_ms / 1000).toFixed(1)}s méd.` : ""}</p>
    </button>
  );
}

type Flight = { id: string; from: string; to: string; label: string };

function HandoffLayer({ flights, refs, container }: { flights: Flight[]; refs: Record<string, HTMLElement | null>; container: HTMLElement | null }) {
  const [, force] = useState(0);
  useLayoutEffect(() => force((x) => x + 1), [flights]);
  if (!container) return null;
  const base = container.getBoundingClientRect();
  const center = (code: string) => {
    const el = refs[code];
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { x: r.left - base.left + r.width / 2, y: r.top - base.top + r.height / 2 };
  };
  return (
    <svg className="pointer-events-none absolute inset-0 z-20 h-full w-full" aria-hidden>
      <defs><filter id="glow"><feGaussianBlur stdDeviation="3" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter></defs>
      {flights.map((f) => {
        const a = center(f.from), b = center(f.to);
        if (!a || !b) return null;
        const mx = (a.x + b.x) / 2, my = Math.min(a.y, b.y) - 60;
        const d = `M${a.x},${a.y} Q${mx},${my} ${b.x},${b.y}`;
        return (
          <g key={f.id}>
            <path d={d} fill="none" stroke="#a78bfa" strokeOpacity=".45" strokeWidth="1.5" strokeDasharray="4 5"><animate attributeName="stroke-dashoffset" from="40" to="0" dur="1s" repeatCount="indefinite" /></path>
            <circle r="6" fill="#c4b5fd" filter="url(#glow)"><animateMotion dur="1.6s" repeatCount="1" fill="freeze" path={d} /></circle>
          </g>
        );
      })}
    </svg>
  );
}

function Drawer({ code, onClose, onChanged }: { code: string; onClose: () => void; onChanged: () => void }) {
  const [d, setD] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const load = useCallback(() => call(`/api/owner/zeus/agents/${code}`).then(setD).catch((e) => setMsg(e.message)), [code]);
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, [load]);
  const act = async (a: string) => {
    setBusy(a); setMsg("");
    try { const r = await call(`/api/owner/zeus/agents/${code}/${a}`, { method: "POST" }); setMsg(r.note || "Comando executado no servidor."); onChanged(); load(); }
    catch (e: any) { setMsg(e.message); } finally { setBusy(""); }
  };
  if (!d) return null;
  const a = d.agent, st = STATUS[a.status] || STATUS.idle;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-950/60" onClick={onClose}>
      <aside className="h-full w-full max-w-xl overflow-y-auto border-l border-white/10 bg-[#0a101e] p-6" onClick={(e) => e.stopPropagation()} role="dialog" aria-label={a.name}>
        <div className="flex items-start justify-between">
          <div><h2 className="text-lg font-bold tracking-wide text-white">{a.name}</h2><p className="text-sm text-slate-400">{a.role}</p></div>
          <button onClick={onClose} aria-label="Fechar" className="rounded px-2 text-slate-400 hover:bg-white/5">✕</button>
        </div>
        <p className="mt-3 text-sm text-slate-300">{a.description}</p>
        <p className="mt-3 text-sm" style={{ color: st.color }}>● {st.label}{a.status_reason ? ` — ${a.status_reason}` : ""}</p>
        <div className="mt-4 flex flex-wrap gap-2">
          {a.status === "paused" ? <Btn busy={busy === "resume"} onClick={() => act("resume")}>Retomar</Btn> : <Btn busy={busy === "pause"} onClick={() => act("pause")}>Pausar</Btn>}
          <Btn busy={busy === "restart"} onClick={() => act("restart")}>Reiniciar</Btn>
          <Btn busy={busy === "run"} primary onClick={() => act("run")}>Executar agora</Btn>
        </div>
        <Settings a={a} onSaved={() => { load(); onChanged(); }} />
        {msg && <p className="mt-2 text-xs text-cyan-200">{msg}</p>}
        <h3 className="mt-6 text-xs font-semibold uppercase tracking-wider text-slate-500">Histórico de tarefas</h3>
        <ul className="mt-2 space-y-2">
          {d.tasks.map((t: any) => (
            <li key={t.id} className="rounded-lg border border-white/5 p-2.5 text-xs">
              <div className="flex justify-between gap-2"><span className="font-medium text-slate-200">{t.title}</span><span className={t.status === "done" ? "text-emerald-300" : t.status === "failed" ? "text-rose-300" : "text-slate-400"}>{t.status}</span></div>
              <p className="mt-0.5 text-slate-500">{t.created_by}{t.origin_agent ? ` (via ${t.origin_agent})` : ""} · {t.started_at ? hhmmss(t.started_at) : "na fila"}{t.duration_ms ? ` · ${(t.duration_ms / 1000).toFixed(1)}s` : ""} · tentativa {t.attempts}</p>
              {t.result?.summary && <p className="mt-1 text-slate-300">{t.result.summary}</p>}
              {t.error && <details className="mt-1"><summary className="cursor-pointer text-rose-300">erro</summary><pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[10px] text-rose-200/70">{t.error}</pre></details>}
            </li>
          ))}
          {d.tasks.length === 0 && <li className="text-xs text-slate-500">Nenhuma tarefa ainda.</li>}
        </ul>
        <h3 className="mt-6 text-xs font-semibold uppercase tracking-wider text-slate-500">Eventos</h3>
        <ul className="mt-2 space-y-1 text-[11px]">{d.events.map((e: any) => <EventRow key={e.id} e={e} names={{}} />)}</ul>
      </aside>
    </div>
  );
}

function Settings({ a, onSaved }: { a: any; onSaved: () => void }) {
  const [p, setP] = useState(String(a.priority));
  const [iv, setIv] = useState(String(a.interval_minutes));
  return (
    <form className="mt-4 flex flex-wrap items-end gap-2 text-xs" onSubmit={async (e) => { e.preventDefault(); await call(`/api/owner/zeus/agents/${a.code}/settings`, { method: "PUT", body: { priority: Number(p), interval_minutes: Number(iv) } }); onSaved(); }}>
      <label className="text-slate-400">Prioridade (1 = alta)<select value={p} onChange={(e) => setP(e.target.value)} className="mt-1 block rounded border border-white/10 bg-slate-950 px-2 py-1 text-slate-100">{[1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => <option key={n}>{n}</option>)}</select></label>
      <label className="text-slate-400">Intervalo (min)<input type="number" min={1} value={iv} onChange={(e) => setIv(e.target.value)} className="mt-1 block w-24 rounded border border-white/10 bg-slate-950 px-2 py-1 text-slate-100" /></label>
      <Btn>Salvar</Btn>
    </form>
  );
}

function Btn({ children, onClick, busy, primary }: { children: React.ReactNode; onClick?: () => void; busy?: boolean; primary?: boolean }) {
  return <button onClick={onClick} disabled={busy} className={`rounded-lg px-3 py-1.5 text-xs font-medium disabled:opacity-50 ${primary ? "bg-cyan-400 text-slate-950 hover:bg-cyan-300" : "border border-white/10 text-slate-200 hover:bg-white/5"}`}>{busy ? "…" : children}</button>;
}

function EventRow({ e, names }: { e: any; names: Record<string, string> }) {
  const [icon, cls] = EV[e.kind] || ["•", "text-slate-400"];
  const n = (c: string) => names[c] || c;
  return (
    <li className="flex gap-2 border-b border-white/[0.03] py-1">
      <span className="w-14 shrink-0 tabular-nums text-slate-600">{hhmmss(e.created_at)}</span>
      <span className={`w-4 shrink-0 text-center ${cls}`}>{icon}</span>
      <span className="min-w-0 text-slate-300">
        <b className="text-slate-200">{n(e.agent_code)}</b>{e.to_agent && <> <span className="text-violet-300">→ {n(e.to_agent)}</span></>}: {e.message}
        {e.kind === "handoff" && e.data?.new_task_id && <span className="text-slate-600"> · tarefa {String(e.data.new_task_id).slice(-6)}</span>}
      </span>
    </li>
  );
}

function Healing({ onChanged }: { onChanged: () => void }) {
  const [d, setD] = useState<any>(null);
  const [patch, setPatch] = useState("");
  const [desc, setDesc] = useState("");
  const [msg, setMsg] = useState("");
  const load = useCallback(() => call("/api/owner/zeus/healing").then(setD), []);
  useEffect(() => { load(); const t = setInterval(load, 5000); return () => clearInterval(t); }, [load]);
  const decide = async (id: string, d: string) => {
    if (d !== "reject" && !confirm(d === "approve" ? "Aprovar esta correção? Patches nível 2 serão incorporados ao código principal." : "Reverter esta correção aplicada?")) return;
    try { const r = await call(`/api/owner/zeus/fixes/${id}/${d}`, { method: "POST" }); setMsg(r.note || `Status: ${r.status}`); load(); onChanged(); } catch (e: any) { setMsg(e.message); }
  };
  if (!d) return <p className="text-sm text-slate-500">Carregando…</p>;
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <section>
        <h3 className="mb-2 text-sm font-semibold text-slate-200">Incidentes</h3>
        {d.incidents.length === 0 ? <p className="text-sm text-slate-500">Nenhum incidente registrado.</p> : (
          <ul className="space-y-2">{d.incidents.map((i: any) => (
            <li key={i.id} className="rounded-lg border border-white/5 bg-white/[0.02] p-3 text-xs">
              <div className="flex justify-between gap-2"><b className="text-slate-100">{i.title}</b><span className={i.status === "resolved" ? "text-emerald-300" : i.status === "escalated" ? "text-rose-300" : "text-amber-300"}>{i.status}</span></div>
              <p className="mt-1 text-slate-400">{i.diagnosis}</p>
              <p className="mt-1 text-slate-500">nível de risco {i.risk_level} · {i.occurrences}× · {ago(i.last_seen)}{i.playbook ? ` · procedimento: ${d.playbooks[i.playbook] || i.playbook}` : ""}</p>
              {i.resolution && <p className="mt-1 text-emerald-200/80">✔ {i.resolution}</p>}
            </li>))}</ul>
        )}
      </section>
      <section>
        <h3 className="mb-2 text-sm font-semibold text-slate-200">Correções</h3>
        {msg && <p className="mb-2 text-xs text-cyan-200">{msg}</p>}
        <ul className="space-y-2">{d.fixes.map((f: any) => (
          <li key={f.id} className="rounded-lg border border-white/5 bg-white/[0.02] p-3 text-xs">
            <div className="flex justify-between gap-2"><b className="text-slate-100">Nível {f.level} · {f.description.slice(0, 90)}</b><span className="text-slate-300">{f.status}</span></div>
            <p className="mt-1 text-slate-500">{f.requested_by} · {ago(f.created_at)}{f.branch ? ` · ramo ${f.branch}` : ""}{f.decided_by ? ` · decidido por ${f.decided_by}` : ""}</p>
            {f.review?.issues?.length > 0 && <p className="mt-1 text-rose-300">Revisão: {f.review.issues.join("; ")}</p>}
            {f.tests?.summary && <p className="mt-1 text-slate-300">Testes: {f.tests.summary}{f.tests.baseline ? ` (antes: ${f.tests.baseline})` : ""}</p>}
            <div className="mt-2 flex gap-2">
              {(f.status === "pending_approval" || f.status === "escalated") && <><Btn primary onClick={() => decide(f.id, "approve")}>Aprovar</Btn><Btn onClick={() => decide(f.id, "reject")}>Rejeitar</Btn></>}
              {f.status === "applied" && <Btn onClick={() => decide(f.id, "rollback")}>Reverter (rollback)</Btn>}
            </div>
          </li>))}
          {d.fixes.length === 0 && <li className="text-sm text-slate-500">Nenhuma correção registrada.</li>}
        </ul>
        <form className="mt-4 space-y-2" onSubmit={async (e) => { e.preventDefault(); try { await call("/api/owner/zeus/fixes", { body: { description: desc, patch } }); setMsg("Patch enviado ao AUTO FIXER (ramo isolado → revisão → testes → sua aprovação)."); setPatch(""); setDesc(""); load(); } catch (er: any) { setMsg(er.message); } }}>
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Enviar patch (nível 2)</h4>
          <input aria-label="Descrição do patch" value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="Descrição da correção" className="w-full rounded border border-white/10 bg-slate-950 px-2 py-1.5 text-xs text-slate-100" />
          <textarea aria-label="Patch (diff unificado)" value={patch} onChange={(e) => setPatch(e.target.value)} rows={5} placeholder="Diff unificado (git diff)" className="w-full rounded border border-white/10 bg-slate-950 px-2 py-1.5 font-mono text-[11px] text-slate-100" />
          <Btn>Enviar para o pipeline</Btn>
        </form>
      </section>
    </div>
  );
}

function Logs() {
  const [d, setD] = useState<any>(null);
  useEffect(() => { call("/api/owner/zeus/logs").then(setD); }, []);
  if (!d) return <p className="text-sm text-slate-500">Carregando…</p>;
  return (
    <div className="grid gap-4 xl:grid-cols-3 text-xs">
      <section><h3 className="mb-2 text-sm font-semibold text-slate-200">Erros da aplicação</h3><ul className="space-y-1">{d.errors.slice(0, 40).map((e: any) => <li key={e.id}><details><summary className="cursor-pointer text-slate-300">{hhmmss(e.created_at)} · {e.path}</summary><pre className="max-h-40 overflow-auto whitespace-pre-wrap text-[10px] text-rose-200/70">{e.error}</pre></details></li>)}{!d.errors.length && <li className="text-slate-500">Nenhum.</li>}</ul></section>
      <section><h3 className="mb-2 text-sm font-semibold text-slate-200">Acessos à área privada</h3><ul className="space-y-1">{d.access.map((a: any, i: number) => <li key={i} className={a.action.includes("denied") ? "text-rose-300" : "text-slate-400"}>{new Date(a.created_at).toLocaleString("pt-BR")} · {a.action} · {a.target}</li>)}</ul></section>
      <section><h3 className="mb-2 text-sm font-semibold text-slate-200">Relatórios internos</h3><ul className="space-y-1">{d.reports.map((r: any) => <li key={r.id} className="text-slate-400">{new Date(r.created_at).toLocaleString("pt-BR")} · {r.kind}{r.summary?.summary ? ` · ${r.summary.summary}` : ""}</li>)}</ul></section>
    </div>
  );
}

function CommandCenter() {
  const [s, setS] = useState<any>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [flights, setFlights] = useState<Flight[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [tab, setTab] = useState("office");
  const [filter, setFilter] = useState("");
  const [err, setErr] = useState("");
  const cursor = useRef("");
  const refs = useRef<Record<string, HTMLElement | null>>({});
  const floor = useRef<HTMLDivElement>(null);
  const poll = useCallback(async () => {
    try {
      const d = await call(`/api/owner/zeus/state?since=${encodeURIComponent(cursor.current)}`);
      setErr("");
      const fresh = cursor.current ? d.events : [];
      cursor.current = d.cursor || cursor.current;
      setS(d);
      setEvents((prev) => (prev.length && fresh.length ? [...fresh, ...prev] : prev.length ? prev : d.events).slice(0, 400));
      const hs = fresh.filter((e: any) => e.kind === "handoff" && e.to_agent).map((e: any) => ({ id: e.id, from: e.agent_code, to: e.to_agent, label: e.message }));
      if (hs.length) {
        setFlights((f) => [...f, ...hs]);
        setTimeout(() => setFlights((f) => f.filter((x) => !hs.find((h: Flight) => h.id === x.id))), 2600);
      }
    } catch (e: any) { setErr(e.message); }
  }, []);
  useEffect(() => { poll(); const t = setInterval(poll, 2000); return () => clearInterval(t); }, [poll]);
  const names = useMemo(() => Object.fromEntries((s?.agents || []).map((a: any) => [a.code, a.name])), [s]);
  if (!s) return <p className="p-8 text-sm text-slate-400">{err || "Conectando à central…"}</p>;
  const i = s.indicators;
  const shown = filter ? events.filter((e) => e.agent_code === filter || e.to_agent === filter) : events;
  return (
    <div className="text-slate-200">
      <header className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-[0.3em] text-amber-300/80">Área privada do proprietário</p>
          <h1 className="text-2xl font-bold tracking-wide text-white">⚡ ZEUS AI COMMAND CENTER</h1>
        </div>
        <div className="flex gap-1 rounded-lg border border-white/10 p-1 text-xs" role="tablist">
          {[["office", "Escritório"], ["healing", "Incidentes e correções"], ["logs", "Logs"]].map(([id, l]) => <button key={id} role="tab" aria-selected={tab === id} onClick={() => setTab(id)} className={`rounded-md px-3 py-1.5 ${tab === id ? "bg-white/10 text-white" : "text-slate-400"}`}>{l}</button>)}
        </div>
      </header>
      {s.runtime.note && <p className="mb-3 rounded-lg border border-amber-400/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-100">{s.runtime.note}</p>}
      {s.runtime.info && <p className="mb-3 rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-100">{s.runtime.info}</p>}
      {err && <p className="mb-3 rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-100">Conexão instável: {err}</p>}
      <div className="mb-4 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {[["Ativos", i.active, "#22d3ee"], ["Aguardando", i.waiting, "#a78bfa"], ["Pausados", i.paused, "#94a3b8"], ["Em execução", i.tasks_running, "#22d3ee"], ["Na fila", i.tasks_queued, "#64748b"],
          ["Concluídas 24h", i.tasks_done_24h, "#34d399"], ["Falhas 24h", i.failures_24h, "#fb7185"], ["Correções ok / pend.", `${i.fixes_done} / ${i.fixes_pending}`, "#fbbf24"]].map(([l, v, c]) => (
          <div key={l as string} className="rounded-xl border border-white/5 bg-[#0b1222] p-3"><p className="text-[10px] text-slate-500">{l}</p><p className="mt-1 text-xl font-semibold tabular-nums" style={{ color: c as string }}>{v as any}</p></div>
        ))}
      </div>
      <p className="mb-4 text-[11px] text-slate-500">Tempo médio por tarefa (24h): {i.avg_task_ms ? `${(i.avg_task_ms / 1000).toFixed(1)}s` : "—"} · Incidentes abertos: {i.open_incidents} · Tokens/custo de IA: {i.ai_cost ?? "não aplicável"} ({i.ai_cost_note}) · Workers: {s.workers.filter((w: any) => w.alive).map((w: any) => `${w.kind} ${w.worker_id.split(":")[0]}`).join(", ") || "nenhum ativo"}</p>
      {tab === "office" && (
        <div className="grid gap-4 2xl:grid-cols-[1fr_380px]">
          <div ref={floor} className="relative rounded-2xl border border-white/5 bg-[radial-gradient(circle_at_1px_1px,rgba(148,163,184,0.08)_1px,transparent_0)] bg-[length:22px_22px] p-4">
            <HandoffLayer flights={flights} refs={refs.current} container={floor.current} />
            <div className="grid gap-4">
              {ROOMS.map((r) => (
                <section key={r.id} className="rounded-xl border border-white/5 bg-slate-950/40 p-3">
                  <h2 className="mb-2 flex items-baseline gap-2 text-xs font-semibold uppercase tracking-wider text-slate-400">{r.label}<span className="font-normal normal-case tracking-normal text-slate-600">{r.hint}</span></h2>
                  <div className="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(250px,1fr))]">
                    {s.agents.filter((a: any) => a.team === r.id).map((a: any) => <Workstation key={a.code} a={a} onOpen={() => setOpen(a.code)} deskRef={(el) => (refs.current[a.code] = el)} />)}
                  </div>
                </section>
              ))}
            </div>
          </div>
          <aside className="rounded-2xl border border-white/5 bg-[#0a101e] p-3">
            <div className="mb-2 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-200">Atividades em tempo real</h2>
              <select aria-label="Filtrar por agente" value={filter} onChange={(e) => setFilter(e.target.value)} className="rounded border border-white/10 bg-slate-950 px-1.5 py-1 text-[11px]">
                <option value="">Todos</option>{s.agents.map((a: any) => <option key={a.code} value={a.code}>{a.name}</option>)}
              </select>
            </div>
            <ul className="max-h-[78vh] overflow-y-auto text-[11px]" aria-live="polite">{shown.map((e) => <EventRow key={e.id} e={e} names={names} />)}{!shown.length && <li className="text-slate-500">Sem eventos.</li>}</ul>
          </aside>
        </div>
      )}
      {tab === "healing" && <Healing onChanged={poll} />}
      {tab === "logs" && <Logs />}
      {open && <Drawer code={open} onClose={() => setOpen(null)} onChanged={poll} />}
    </div>
  );
}

export function mount(el: HTMLElement, ctx: Ctx) {
  CTX = ctx;
  const root = createRoot(el);
  root.render(<CommandCenter />);
  return () => root.unmount();
}

import React, { useState } from "react";
import { api } from "../lib/api";
import { toast, useApi } from "../lib/store";
import { ago, brl, dt, num, pct } from "../lib/format";
import { Badge, Button, Card, ErrorBox, Field, Input, Loading, PageHeader, Select, Stat, Table, Tabs } from "../components/ui";
import { Bars } from "../components/charts";

function Overview() {
  const { data, error, loading } = useApi<any>("/api/admin/metrics");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Usuários cadastrados" value={num(data.users_total)} />
        <Stat label="Testes ativos" value={num(data.trials_active)} hint={`${data.trials_authorized} com cobrança autorizada`} />
        <Stat label="Assinaturas pagas ativas" value={num(data.paid_active)} hint={data.paid_active_test_mode ? `+${data.paid_active_test_mode} em modo teste (não contam)` : undefined} />
        <Stat label="Receita recorrente mensal (MRR)" value={brl(data.mrr_cents)} origin={data.mrr_note} />
        <Stat label="Cancelamentos (30 dias)" value={num(data.cancellations_30d)} />
        <Stat label="Inadimplência" value={num(data.delinquent)} origin="Assinaturas com pagamento pendente ou não pago (modo real)." />
        <Stat label="Conversão teste → pago" value={data.trial_to_paid.rate === null ? "—" : pct(data.trial_to_paid.rate)} hint={`${data.trial_to_paid.converted} de ${data.trial_to_paid.trials_ended} testes encerrados`} />
        <Stat label="Situação das assinaturas" value={<span className="text-sm">{Object.entries(data.status_breakdown).map(([k, v]) => `${k}: ${v}`).join(" · ") || "—"}</span>} />
      </div>
      {data.trial_to_paid.note && <p className="mt-2 text-xs text-amber-200/80">{data.trial_to_paid.note}</p>}
      <Card className="mt-4" title="Receita confirmada por mês (somente pagamentos reais)">
        <Bars ariaLabel="Receita por mês" items={data.revenue_by_month.map((m: any) => ({ label: m.month, value: m.revenue_cents, sub: `(${m.payments} pagamentos)` }))} format={brl} />
      </Card>
    </>
  );
}

function Users() {
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useApi<any>(`/api/admin/users?q=${encodeURIComponent(q)}`);
  const act = async (org: string, action: string) => {
    try { await api(`/api/admin/orgs/${org}/subscription`, { body: { action, days: 7 } }); toast("ok", "Atualizado."); reload(); } catch (e: any) { toast("error", e.message); }
  };
  return (
    <Card title="Usuários" subtitle="Somente dados de conta e assinatura. Campanhas e vendas dos clientes não são exibidas aqui.">
      <Input aria-label="Buscar usuário" placeholder="Buscar por nome ou e-mail" value={q} onChange={(e) => setQ(e.target.value)} className="mb-3 max-w-sm" />
      {error ? <ErrorBox error={error} /> : loading || !data ? <Loading /> : (
        <Table dense head={["Nome", "E-mail", "Papel", "Cadastro", "Assinatura", "Fim do teste / período", "Ações"]}>
          {data.users.map((u: any) => <tr key={u.id}><td className="px-3 py-2">{u.name}</td><td className="px-3 py-2">{u.email}</td><td className="px-3 py-2">{u.role}</td><td className="px-3 py-2">{dt(u.created_at)}</td>
            <td className="px-3 py-2"><Badge>{u.sub_status}</Badge>{u.is_test ? <Badge tone="amber">teste</Badge> : null}</td><td className="px-3 py-2">{dt(u.current_period_end || u.trial_end)}</td>
            <td className="space-x-2 px-3 py-2"><button className="text-cyan-300" onClick={() => act(u.org_id, "extend_trial")}>+7 dias de teste</button><button className="text-rose-300" onClick={() => act(u.org_id, "cancel")}>cancelar</button></td></tr>)}
        </Table>
      )}
    </Card>
  );
}

function Payments() {
  const { data, error, loading, reload } = useApi<any>("/api/admin/payments");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  return (
    <>
      <Card title="Pagamentos" actions={<Button size="sm" variant="outline" onClick={async () => { const r = await api("/api/admin/webhooks/reprocess", { method: "POST" }); toast("info", `${r.reprocessed} reprocessado(s).`); reload(); }}>Reprocessar webhooks com falha</Button>}>
        <Table dense head={["Data", "Usuário", "Valor", "Status", "Modo", "Provedor"]}>
          {data.payments.map((p: any) => <tr key={p.id}><td className="px-3 py-2">{dt(p.paid_at || p.created_at, true)}</td><td className="px-3 py-2">{p.email}</td><td className="px-3 py-2">{brl(p.amount_cents)}</td><td className="px-3 py-2">{p.status}</td><td className="px-3 py-2">{p.is_test ? <Badge tone="amber">teste</Badge> : <Badge tone="green">real</Badge>}</td><td className="px-3 py-2">{p.provider}</td></tr>)}
        </Table>
      </Card>
      <Card className="mt-4" title="Webhooks recebidos">
        <Table dense head={["Recebido", "Provedor", "Tipo", "Status", "Tentativas", "Erro"]}>
          {data.webhooks.map((w: any) => <tr key={w.provider + w.provider_event_id}><td className="px-3 py-2">{dt(w.received_at, true)}</td><td className="px-3 py-2">{w.provider}</td><td className="px-3 py-2">{w.event_type}</td>
            <td className="px-3 py-2"><Badge tone={w.status === "processed" ? "green" : w.status === "failed" ? "red" : "amber"}>{w.status}</Badge></td><td className="px-3 py-2">{w.attempts}</td><td className="max-w-xs truncate px-3 py-2" title={w.error}>{w.error}</td></tr>)}
        </Table>
      </Card>
    </>
  );
}

function System() {
  const src = useApi<any>("/api/admin/sources");
  const err = useApi<any>("/api/admin/errors");
  const infra = useApi<any>("/api/admin/infra");
  const plans = useApi<any>("/api/admin/plans");
  const lim = useApi<any>("/api/admin/limits");
  const [limits, setLimits] = useState<Record<string, string> | null>(null);
  const [plan, setPlan] = useState({ code: "AD_RADAR_PRO_US", name: "ZEUS RADAR PRO (US)", price: "", currency: "USD", country: "US" });
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Fontes de dados">
        {src.loading || !src.data ? <Loading /> : (
          <Table dense head={["Fonte", "Status", "Último sucesso", "Erro"]}>
            {src.data.sources.map((s: any) => <tr key={s.code}><td className="px-3 py-2">{s.name}</td><td className="px-3 py-2"><Badge tone={s.status === "connected" ? (s.stale ? "red" : "green") : s.status === "disabled" ? "slate" : "amber"}>{s.stale ? "desatualizada" : s.status}</Badge></td>
              <td className="px-3 py-2">{ago(s.last_success_at)}</td><td className="max-w-[200px] truncate px-3 py-2" title={s.last_error}>{s.last_error}</td></tr>)}
          </Table>
        )}
      </Card>
      <Card title="Infraestrutura">
        {infra.loading || !infra.data ? <Loading /> : (
          <div className="space-y-2 text-sm">
            <p>Ambiente: <b>{infra.data.environment}</b> · Banco: <b>{(infra.data.database_bytes / 1024 / 1024).toFixed(1)} MB</b> · Agendador: {infra.data.scheduler_enabled ? "ativo" : "desligado"}</p>
            <details><summary className="cursor-pointer text-cyan-300">Registros por tabela</summary><ul className="mt-2 grid grid-cols-2 gap-x-4 text-xs text-slate-400">{Object.entries(infra.data.row_counts).map(([k, v]) => <li key={k}>{k}: {num(v as number)}</li>)}</ul></details>
            <details><summary className="cursor-pointer text-cyan-300">Uso por organização</summary><ul className="mt-2 text-xs text-slate-400">{infra.data.usage_by_org.slice(0, 20).map((u: any) => <li key={u.org_id}>{u.name}: {u.monitors} monitores · {u.imports} importações · {u.reports} relatórios</li>)}</ul></details>
          </div>
        )}
      </Card>
      <Card title="Limites do plano">
        {lim.loading || !lim.data ? <Loading /> : (
          <form className="grid grid-cols-2 gap-3" onSubmit={async (e) => { e.preventDefault(); try { await api("/api/admin/limits", { method: "PUT", body: { limits: Object.fromEntries(Object.entries(limits || lim.data.limits).map(([k, v]) => [k, Number(v)])) } }); toast("ok", "Limites salvos."); lim.reload(); } catch (er: any) { toast("error", er.message); } }}>
            {Object.entries(limits || lim.data.limits).map(([k, v]) => <Field key={k} label={k}><Input type="number" value={v as string} onChange={(e) => setLimits({ ...(limits || lim.data.limits), [k]: e.target.value })} /></Field>)}
            <Button type="submit" className="col-span-2">Salvar limites</Button>
          </form>
        )}
      </Card>
      <Card title="Planos" subtitle="O plano brasileiro (R$ 69,90) é fixo. Planos internacionais podem ser preparados aqui.">
        {plans.data && <ul className="mb-4 space-y-1 text-sm">{plans.data.plans.map((p: any) => <li key={p.id}>{p.name} — {(p.price_cents / 100).toFixed(2)} {p.currency} · {p.country} · {p.active ? "ativo" : "inativo"}</li>)}</ul>}
        <form className="grid grid-cols-2 gap-2" onSubmit={async (e) => { e.preventDefault(); try { await api("/api/admin/plans", { body: { code: plan.code, name: plan.name, price_cents: Math.round(parseFloat(plan.price) * 100), currency: plan.currency, country: plan.country, active: false } }); toast("ok", "Plano salvo (inativo)."); plans.reload(); } catch (er: any) { toast("error", er.message, er.howToFix); } }}>
          <Input aria-label="Código" value={plan.code} onChange={(e) => setPlan({ ...plan, code: e.target.value })} /><Input aria-label="Nome" value={plan.name} onChange={(e) => setPlan({ ...plan, name: e.target.value })} />
          <Input aria-label="Preço" placeholder="Preço (ex.: 14.90)" value={plan.price} onChange={(e) => setPlan({ ...plan, price: e.target.value })} />
          <div className="flex gap-2"><Input aria-label="Moeda" value={plan.currency} onChange={(e) => setPlan({ ...plan, currency: e.target.value })} /><Input aria-label="País" value={plan.country} onChange={(e) => setPlan({ ...plan, country: e.target.value })} /></div>
          <Button type="submit" variant="outline" className="col-span-2">Salvar plano internacional</Button>
        </form>
      </Card>
      <Card className="xl:col-span-2" title="Erros recentes">
        {err.loading || !err.data ? <Loading /> : err.data.errors.length === 0 ? <p className="text-sm text-slate-400">Nenhum erro registrado.</p> : (
          <ul className="space-y-2">{err.data.errors.slice(0, 30).map((e: any) => <li key={e.id}><details><summary className="cursor-pointer text-sm text-slate-300">{dt(e.created_at, true)} · {e.path}</summary><pre className="mt-1 max-h-48 overflow-auto rounded bg-slate-950 p-2 text-[11px] text-rose-200/80">{e.error}</pre></details></li>)}</ul>
        )}
      </Card>
    </div>
  );
}

export function Admin() {
  const [tab, setTab] = useState("visao");
  return (
    <>
      <PageHeader title="Administração" desc="Painel do proprietário. Acesso restrito a administradores autorizados." />
      <div className="mb-4"><Tabs value={tab} onChange={setTab} tabs={[{ id: "visao", label: "Visão comercial" }, { id: "usuarios", label: "Usuários" }, { id: "pagamentos", label: "Pagamentos" }, { id: "sistema", label: "Sistema" }]} /></div>
      {tab === "visao" && <Overview />}
      {tab === "usuarios" && <Users />}
      {tab === "pagamentos" && <Payments />}
      {tab === "sistema" && <System />}
    </>
  );
}

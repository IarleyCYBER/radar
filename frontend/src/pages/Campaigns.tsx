import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { navigate, toast, useApi, useRoute, useSession } from "../lib/store";
import { ago, brl, dt, num, pct, x } from "../lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Loading, PageHeader, ScoreBadge, Select, Stat, Table, Tabs, Textarea } from "../components/ui";
import { LineChart } from "../components/charts";

const FORMULA_INFO: Record<string, string> = {
  spend: "Gasto informado pela plataforma de anúncios.", revenue: "Vendas do checkout atribuídas às campanhas pelo modelo escolhido.",
  profit: "Receita líquida − mídia − comissões − custos cadastrados.", roas: "Receita atribuída ÷ investimento em mídia.", cpa: "Investimento em mídia ÷ conversões conciliadas.",
  roi: "Lucro líquido ÷ investimento total (mídia + comissões + custos).", margin: "Lucro líquido ÷ receita líquida.", ticket: "Receita bruta ÷ pedidos.",
};

function Overview() {
  const { user } = useSession();
  const adv = user?.ui_mode === "advanced";
  const [f, setF] = useState({ days: "30", level: "campaign", account_id: "", campaign_id: "", model: "" });
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const { data, error, loading, reload } = useApi<any>(`/api/performance?${qs}`, [user?.show_demo]);
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (loading || !data) return <Loading />;
  const t = data.totals;
  if (!data.has_data) return (
    <Empty title="Nenhum dado de campanhas ou vendas ainda" action={<Button onClick={() => navigate("/campanhas", { tab: "conexoes" })}>Conectar fontes</Button>}>
      Conecte sua conta da Meta Ads, um checkout (Hotmart, Kiwify, Eduzz, Monetizze, Stripe, Shopify, WooCommerce) ou importe um CSV. Nenhum número é exibido sem dados reais.
    </Empty>
  );
  const levelLabel = { account: "Conta", campaign: "Campanha", adset: "Conjunto", ad: "Anúncio" }[f.level];
  return (
    <>
      <Card>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="Período"><Select value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })}><option value="7">7 dias</option><option value="14">14 dias</option><option value="30">30 dias</option><option value="90">90 dias</option></Select></Field>
          <Field label="Conta"><Select value={f.account_id} onChange={(e) => setF({ ...f, account_id: e.target.value, campaign_id: "" })}><option value="">Todas as contas</option>{data.accounts.map((a: any) => <option key={a.id} value={a.id}>{a.name}</option>)}</Select></Field>
          <Field label="Campanha"><Select value={f.campaign_id} onChange={(e) => setF({ ...f, campaign_id: e.target.value })}><option value="">Todas</option>{data.campaigns.filter((c: any) => !f.account_id || c.ad_account_id === f.account_id).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
          <Field label="Detalhar por"><Select value={f.level} onChange={(e) => setF({ ...f, level: e.target.value })}><option value="account">Conta</option><option value="campaign">Campanha</option><option value="adset">Conjunto</option><option value="ad">Anúncio</option></Select></Field>
          {adv ? <Field label="Modelo de atribuição"><Select value={f.model} onChange={(e) => setF({ ...f, model: e.target.value })}><option value="">Padrão ({data.model_label})</option>{Object.entries(data.models).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}</Select></Field> : <div />}
        </div>
      </Card>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-6">
        <Stat label="Investimento" value={brl(t.spend_cents)} origin={FORMULA_INFO.spend} />
        <Stat label="Receita bruta" value={brl(t.gross_revenue_cents)} hint={`atribuída: ${brl(t.attributed_revenue_cents)}`} origin="Todas as vendas do checkout no período (deduplicadas). Abaixo, a parte atribuída a campanhas." />
        <Stat label="Lucro líquido" value={brl(t.net_profit_cents)} tone={t.net_profit_cents >= 0 ? "good" : "bad"} origin={FORMULA_INFO.profit} />
        <Stat label="ROAS" value={x(t.roas)} hint={`atribuído: ${x(t.roas_attributed)}`} origin="Total: receita bruta ÷ mídia. Atribuído: só vendas atribuídas ÷ mídia." />
        <Stat label="CPA" value={brl(t.cpa_cents)} origin={FORMULA_INFO.cpa} />
        <Stat label="Vendas" value={num(t.orders)} hint={`${num(t.refunded_orders)} reembolsadas`} origin="Pedidos do checkout, sem duplicidade." />
      </div>
      {adv && (
        <div className="mt-3 grid gap-3 sm:grid-cols-3 xl:grid-cols-6">
          <Stat label="Receita líquida" value={brl(t.net_revenue_cents)} origin="Bruta − reembolsos − chargebacks − taxas − impostos." />
          <Stat label="ROI" value={pct(t.roi)} origin={FORMULA_INFO.roi} />
          <Stat label="Margem líquida" value={pct(t.net_margin)} origin={FORMULA_INFO.margin} />
          <Stat label="Ticket médio" value={brl(t.avg_ticket_cents)} origin={FORMULA_INFO.ticket} />
          <Stat label="CTR" value={pct(t.ctr, 2)} origin="Cliques ÷ impressões." />
          <Stat label="CPM" value={brl(t.cpm_cents)} origin="Investimento ÷ impressões × 1.000." />
        </div>
      )}
      <Card className="mt-4" title="Investimento × receita atribuída por dia" actions={<ScoreBadge label="Performance" data={t.performance_score} explain="Calculado só com seus dados financeiros." />}>
        <LineChart ariaLabel="Investimento e receita por dia" labels={t.daily.map((d: any) => d.day)} series={[
          { name: "Investimento", color: "#f59e0b", values: t.daily.map((d: any) => d.spend_cents / 100), format: (v) => brl(v * 100) },
          { name: "Receita atribuída", color: "#22d3ee", values: t.daily.map((d: any) => d.revenue_cents / 100), format: (v) => brl(v * 100) },
        ]} />
        <p className="mt-2 text-[11px] text-slate-500">Modelo: {data.model_label} · janela {data.window_days} dias · período {dt(data.period[0])} a {dt(data.period[1])}</p>
      </Card>
      <Card className="mt-4" title={`Resultado por ${levelLabel?.toLowerCase()}`}>
        <Table head={[levelLabel, "Investimento", ...(adv ? ["Impr.", "Cliques", "CTR", "CPC", "CPM", "Freq."] : []), "Vendas", "CPA", "Receita", "ROAS", "Lucro", ...(adv ? ["ROI", "Margem", "Conv. plataforma"] : []), "Score"]} dense={adv}>
          {data.rows.map((r: any) => (
            <tr key={r.id}>
              <td className="min-w-[200px] px-3 py-2.5"><p className="font-medium text-slate-100">{r.name}</p>{r.account && <p className="text-[11px] text-slate-500">{r.account}</p>}</td>
              <td className="px-3 py-2.5 tabular-nums">{brl(r.spend_cents)}</td>
              {adv && <><td className="px-3 py-2.5 tabular-nums">{num(r.impressions)}</td><td className="px-3 py-2.5 tabular-nums">{num(r.clicks)}</td><td className="px-3 py-2.5">{pct(r.ctr, 2)}</td>
                <td className="px-3 py-2.5">{brl(r.cpc_cents)}</td><td className="px-3 py-2.5">{brl(r.cpm_cents)}</td><td className="px-3 py-2.5">{r.frequency?.toFixed(2) ?? "—"}</td></>}
              <td className="px-3 py-2.5 tabular-nums">{num(r.conversions, r.conversions % 1 ? 1 : 0)}</td>
              <td className="px-3 py-2.5">{brl(r.cpa_cents)}</td>
              <td className="px-3 py-2.5">{brl(r.gross_revenue_cents)}</td>
              <td className="px-3 py-2.5">{x(r.roas)}</td>
              <td className={`px-3 py-2.5 font-medium ${r.net_profit_cents >= 0 ? "text-emerald-300" : "text-rose-300"}`}>{brl(r.net_profit_cents)}</td>
              {adv && <><td className="px-3 py-2.5">{pct(r.roi)}</td><td className="px-3 py-2.5">{pct(r.net_margin)}</td><td className="px-3 py-2.5 tabular-nums">{num(r.platform_conversions)}</td></>}
              <td className="px-3 py-2.5"><ScoreBadge label="Perf." data={r.performance_score} explain="Somente dados próprios." /></td>
            </tr>
          ))}
        </Table>
        <ul className="mt-3 space-y-0.5 text-[11px] text-slate-500">{data.notes.map((n: string) => <li key={n}>• {n}</li>)}</ul>
        {adv && <details className="mt-3 text-xs text-slate-400"><summary className="cursor-pointer text-slate-300">Fórmulas</summary><ul className="mt-2 grid gap-1 md:grid-cols-2">{Object.entries(data.formulas).map(([k, v]) => <li key={k}><b>{k}</b> = {v as string}</li>)}</ul></details>}
      </Card>
    </>
  );
}

function Reconciliation() {
  const { user } = useSession();
  const [days, setDays] = useState("30");
  const { data, error, loading } = useApi<any>(`/api/performance/reconciliation?days=${days}`, [user?.show_demo]);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  return (
    <>
      <div className="mb-4 w-40"><Field label="Período"><Select value={days} onChange={(e) => setDays(e.target.value)}><option value="7">7 dias</option><option value="30">30 dias</option><option value="90">90 dias</option></Select></Field></div>
      <div className="grid gap-3 sm:grid-cols-4">
        <Stat label="Vendas no checkout" value={num(data.checkout_orders_total)} origin="Pedidos aprovados/reembolsados recebidos dos checkouts e importações." />
        <Stat label="Sem campanha identificada" value={num(data.unattributed_orders)} tone={data.unattributed_orders ? "bad" : "neutral"} origin="Vendas sem clique rastreado nem UTM reconhecida." />
        <Stat label="Clique desconhecido" value={num(data.orders_with_unknown_click)} origin="Vendas com código de clique que não existe no rastreamento — indica link sem o rastreador ZEUS RADAR." />
        <Stat label="Eventos de compra (site)" value={num(data.tracker_purchase_events)} origin="Eventos 'purchase' enviados pelo script do site." />
      </div>
      <Card className="mt-4" title="Checkout × plataforma por campanha" subtitle={data.note}>
        {data.by_campaign.length === 0 ? <p className="text-sm text-slate-400">Sem campanhas com vendas ou conversões no período.</p> : (
          <Table head={["Campanha", "Vendas no checkout", "Conversões informadas pela plataforma", "Diferença", "Situação"]}>
            {data.by_campaign.map((r: any) => (
              <tr key={r.campaign_id}><td className="px-3 py-2.5">{r.campaign}</td><td className="px-3 py-2.5 tabular-nums">{r.checkout_orders}</td><td className="px-3 py-2.5 tabular-nums">{r.platform_conversions}</td>
                <td className="px-3 py-2.5 tabular-nums">{r.difference > 0 ? "+" : ""}{r.difference}{r.difference_pct !== null && <span className="text-xs text-slate-500"> ({pct(r.difference_pct, 0)})</span>}</td>
                <td className="px-3 py-2.5">{r.status === "ok" ? <Badge tone="green">conciliado</Badge> : <Badge tone="amber">divergente</Badge>}</td></tr>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function Costs() {
  const { user } = useSession();
  const { data, error, loading, reload } = useApi<any>("/api/costs", [user?.show_demo]);
  const perf = useApi<any>("/api/performance?days=90", [user?.show_demo]);
  const [f, setF] = useState({ kind: "product", description: "", amount: "", day: new Date().toISOString().slice(0, 10), campaign_id: "", recurring: "none" });
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    const cents = Math.round(parseFloat(f.amount.replace(/\./g, "").replace(",", ".")) * 100);
    if (!cents || cents <= 0) return toast("error", "Informe um valor válido.", "Exemplo: 150,00");
    try {
      await api("/api/costs", { body: { kind: f.kind, description: f.description, amount_cents: cents, day: f.day, campaign_id: f.campaign_id || null, recurring: f.recurring } });
      toast("ok", "Custo adicionado.");
      setF({ ...f, description: "", amount: "" });
      reload();
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    }
  };
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <Card title="Adicionar custo" subtitle="Usado no cálculo do lucro líquido.">
        {user?.show_demo && <p className="mb-3 text-xs text-amber-200">Você está na demonstração; custos adicionados aqui vão para seus dados reais.</p>}
        <form onSubmit={add} className="space-y-3">
          <Field label="Tipo"><Select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="product">Produto</option><option value="fee">Taxas</option><option value="commission">Comissões</option><option value="tax">Impostos</option><option value="operational">Despesas operacionais</option><option value="other">Outros</option></Select></Field>
          <Field label="Descrição"><Input required value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Valor (R$)"><Input required inputMode="decimal" value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} placeholder="150,00" /></Field>
            <Field label="Data"><Input type="date" required value={f.day} onChange={(e) => setF({ ...f, day: e.target.value })} /></Field>
          </div>
          <Field label="Campanha (opcional)"><Select value={f.campaign_id} onChange={(e) => setF({ ...f, campaign_id: e.target.value })}><option value="">Geral (somente nos totais)</option>{perf.data?.campaigns?.map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
          <Field label="Recorrência"><Select value={f.recurring} onChange={(e) => setF({ ...f, recurring: e.target.value })}><option value="none">Único</option><option value="monthly">Mensal (rateado por dia)</option></Select></Field>
          <Button type="submit">Adicionar</Button>
        </form>
      </Card>
      <Card className="xl:col-span-2" title="Custos cadastrados">
        {error ? <ErrorBox error={error} /> : loading ? <Loading /> : data.items.length === 0 ? <p className="text-sm text-slate-400">Nenhum custo cadastrado.</p> : (
          <Table head={["Data", "Tipo", "Descrição", "Campanha", "Recorrência", "Valor", ""]}>
            {data.items.map((c: any) => <tr key={c.id}><td className="px-3 py-2">{dt(c.day)}</td><td className="px-3 py-2">{c.kind}</td><td className="px-3 py-2">{c.description}</td><td className="px-3 py-2 text-xs">{c.campaign_name || "geral"}</td>
              <td className="px-3 py-2 text-xs">{c.recurring === "monthly" ? "mensal" : "único"}</td><td className="px-3 py-2">{brl(c.amount_cents)}</td>
              <td className="px-3 py-2">{!c.is_demo && <button className="text-xs text-rose-300" onClick={async () => { await api(`/api/costs/${c.id}`, { method: "DELETE" }); reload(); }}>excluir</button>}</td></tr>)}
          </Table>
        )}
      </Card>
    </div>
  );
}

function Connections() {
  const { query } = useRoute();
  const { data, error, loading, reload } = useApi<any>("/api/connections");
  const [secret, setSecret] = useState<Record<string, string>>({});
  const [domains, setDomains] = useState("");
  useEffect(() => {
    if (query.meta === "ok") toast("ok", "Conta da Meta conectada. Selecione as contas de anúncio para sincronizar.");
    if (query.meta && query.meta !== "ok") toast("error", `Conexão com a Meta não concluída (${query.meta}).`, "Tente novamente e autorize o acesso ads_read.");
  }, [query.meta]);
  useEffect(() => { if (data) setDomains(data.tracking.domains.join(", ")); }, [data]);
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (loading || !data) return <Loading />;
  const meta = data.meta;
  return (
    <div className="space-y-4">
      <Card title="Meta Ads (Marketing API)" subtitle="Leitura de campanhas, conjuntos, anúncios e métricas das SUAS contas, mediante sua autorização (somente leitura).">
        {!meta.configured_on_server ? (
          <p className="rounded-lg border border-amber-400/20 bg-amber-500/5 p-3 text-sm text-amber-100/90"><b>Integração pendente de credenciais do servidor.</b> {meta.requirements}</p>
        ) : !meta.connected ? (
          <Button onClick={async () => { const r = await api("/api/connect/meta/start"); location.href = r.url; }}>Conectar Meta Ads</Button>
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-slate-300">Conectado · token válido até {dt(meta.expires_at)}</p>
            <MetaAccounts accounts={meta.accounts} onDone={reload} />
            <div className="flex gap-2"><Button variant="outline" size="sm" onClick={async () => { const r = await api("/api/connect/meta/sync", { method: "POST" }); toast("info", `Sincronizado: ${r.sync.map((s: any) => `${s.account} (${s.rows ?? s.error})`).join(", ") || "nenhuma conta ativa"}`); reload(); }}>Sincronizar agora</Button>
              <Button variant="ghost" size="sm" onClick={async () => { await api("/api/connect/meta", { method: "DELETE" }); reload(); }}>Desconectar</Button></div>
          </div>
        )}
      </Card>

      <Card title="Checkouts (webhooks)" subtitle="Vendas, reembolsos e chargebacks chegam em tempo real e são deduplicadas. Cole a chave/segredo do webhook da plataforma; o ZEUS RADAR gera a URL para você cadastrar lá.">
        <div className="grid gap-3 md:grid-cols-2">
          {data.checkouts.map((c: any) => (
            <div key={c.platform} className="rounded-xl border border-white/5 p-4">
              <div className="flex items-center justify-between gap-2"><p className="font-medium text-slate-100">{c.name}</p>
                <Badge tone={{ recebendo_eventos: "green", conectada: "cyan", aguardando_primeiro_evento: "amber", erro_autenticacao: "red", erro_processamento: "red" }[c.state as string] as any || "slate"}>{c.label}{c.last_received_at ? ` · ${ago(c.last_received_at)}` : ""}</Badge></div>
              {c.hint && <p className="mt-1 text-[11px] text-amber-200/80">{c.hint}</p>}
              {c.counters && <p className="mt-1 text-[11px] text-slate-500">{c.counters.events_ok} processados · {c.counters.events_duplicate} reenvios barrados · {c.counters.events_invalid} com assinatura inválida</p>}
              <p className="mt-1 text-[11px] text-slate-500">{c.status_note}</p>
              {c.connected ? (
                <div className="mt-2 space-y-2"><p className="text-xs text-slate-400">URL do webhook:</p><code className="block break-all rounded bg-slate-950 p-2 text-[11px] text-cyan-200">{c.webhook_url}</code>
                  <div className="flex gap-3 text-xs"><button className="text-cyan-300" onClick={async () => { if (confirm("Gerar nova URL? A URL atual deixará de funcionar imediatamente.")) { await api(`/api/connect/checkouts/${c.platform}/rotate`, { method: "POST" }); toast("ok", "Nova URL gerada. Atualize-a na plataforma."); reload(); } }}>gerar nova URL</button>
                  <button className="text-slate-300" onClick={async () => { const r = await api(`/api/connect/checkouts/${c.platform}/events`); alert(r.items.slice(0, 15).map((e: any) => `${new Date(e.received_at).toLocaleString("pt-BR")} · ${e.event_type || "?"} · ${e.status}${e.error ? " · " + e.error : ""}`).join("\n") || "Nenhum evento recebido."); }}>registro de eventos</button>
                  <button className="text-rose-300" onClick={async () => { await api(`/api/connect/checkouts/${c.platform}`, { method: "DELETE" }); reload(); }}>remover</button></div></div>
              ) : (
                <form className="mt-2 flex gap-2" onSubmit={async (e) => { e.preventDefault(); try { await api(`/api/connect/checkouts/${c.platform}`, { body: { secret: secret[c.platform] || "" } }); toast("ok", "Webhook criado. Cadastre a URL na plataforma."); reload(); } catch (er: any) { toast("error", er.message, er.howToFix); } }}>
                  <Input aria-label={`Segredo do webhook ${c.name}`} placeholder={c.platform === "hotmart" ? "Hottok" : c.platform === "monetizze" ? "Chave única" : "Segredo/token do webhook"} value={secret[c.platform] || ""} onChange={(e) => setSecret({ ...secret, [c.platform]: e.target.value })} />
                  <Button type="submit" variant="outline">Conectar</Button>
                </form>
              )}
            </div>
          ))}
        </div>
      </Card>

      <Card title="Rastreamento de cliques (UTMs)" subtitle="Liga cada venda ao anúncio que gerou o clique.">
        <ol className="list-inside list-decimal space-y-1 text-sm text-slate-300">{data.tracking.instructions.map((i: string) => <li key={i}>{i}</li>)}</ol>
        <form className="mt-3 flex gap-2" onSubmit={async (e) => { e.preventDefault(); try { await api("/api/tracking/domains", { method: "PUT", body: { domains: domains.split(",").map((s) => s.trim()).filter(Boolean) } }); toast("ok", "Domínios salvos."); reload(); } catch (er: any) { toast("error", er.message); } }}>
          <Input aria-label="Domínios autorizados" placeholder="meusite.com.br, pay.hotmart.com" value={domains} onChange={(e) => setDomains(e.target.value)} />
          <Button type="submit" variant="outline">Salvar domínios</Button>
        </form>
        <p className="mt-4 text-xs text-slate-400">Link rastreado (use como URL do anúncio):</p>
        <code className="mt-1 block break-all rounded bg-slate-950 p-2 text-[11px] text-cyan-200">{data.tracking.redirect_pattern}</code>
        <p className="mt-3 text-xs text-slate-400">Script para a página de destino (registra visitas e repassa o clique ao checkout):</p>
        <code className="mt-1 block break-all rounded bg-slate-950 p-2 text-[11px] text-cyan-200">{data.tracking.snippet}</code>
      </Card>

      <Card title="Importar arquivos" subtitle="Sem integração? Importe vendas, custos ou métricas de campanhas em CSV.">
        <a href="#/relatorios?tab=importar" className="text-sm text-cyan-300">Ir para importação →</a>
      </Card>
    </div>
  );
}

function MetaAccounts({ accounts, onDone }: { accounts: any[]; onDone: () => void }) {
  const [sel, setSel] = useState<string[]>(accounts.filter((a) => a.status === "active").map((a) => a.id));
  if (!accounts.length) return <p className="text-sm text-slate-400">Nenhuma conta de anúncio encontrada para este usuário da Meta.</p>;
  return (
    <div>
      <p className="mb-2 text-xs text-slate-400">Contas a sincronizar (os dados de cada conta ficam identificados e separados):</p>
      <ul className="space-y-1">{accounts.map((a) => (
        <li key={a.id}><label className="flex items-center gap-2 text-sm"><input type="checkbox" className="accent-cyan-400" checked={sel.includes(a.id)} onChange={(e) => setSel(e.target.checked ? [...sel, a.id] : sel.filter((x) => x !== a.id))} />
          {a.name} <span className="text-xs text-slate-500">{a.external_id} · {a.currency} · {a.status}{a.last_sync_at ? ` · sincronizada ${ago(a.last_sync_at)}` : ""}</span></label></li>
      ))}</ul>
      <Button size="sm" className="mt-2" onClick={async () => { await api("/api/connect/meta/accounts", { body: { account_ids: sel } }); toast("ok", "Contas salvas e sincronização iniciada."); onDone(); }}>Salvar seleção</Button>
    </div>
  );
}

function AttributionSettings() {
  const [m, setM] = useState("last_click");
  const [w, setW] = useState("7");
  return (
    <Card title="Modelo de atribuição padrão" subtitle="Define como cada venda é creditada às campanhas.">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Modelo"><Select value={m} onChange={(e) => setM(e.target.value)}><option value="last_click">Último clique</option><option value="first_click">Primeiro clique</option><option value="linear">Linear</option></Select></Field>
        <Field label="Janela (dias)"><Input type="number" min={1} max={90} value={w} onChange={(e) => setW(e.target.value)} /></Field>
        <div className="flex items-end"><Button onClick={async () => { await api("/api/performance/attribution", { method: "PUT", body: { model: m, window_days: Number(w) } }); toast("ok", "Modelo salvo."); }}>Salvar</Button></div>
      </div>
      <p className="mt-3 text-xs text-slate-500">Primeiro clique e linear usam o histórico de cliques do mesmo visitante (identificador próprio, pseudônimo) dentro da janela.</p>
    </Card>
  );
}

export function Campaigns() {
  const { query } = useRoute();
  const { user } = useSession();
  const tab = query.tab || "visao";
  const tabs = [{ id: "visao", label: "Visão geral" }, { id: "conciliacao", label: "Conciliação" }, { id: "custos", label: "Custos" }, { id: "conexoes", label: "Conexões" }];
  if (user?.ui_mode === "advanced") tabs.push({ id: "atribuicao", label: "Atribuição" });
  return (
    <>
      <PageHeader title="Minhas campanhas" desc="PERFORMANCE CENTER: investimento, vendas conciliadas e lucro real das suas operações." />
      <div className="mb-4"><Tabs value={tab} onChange={(t) => navigate("/campanhas", { tab: t })} tabs={tabs} /></div>
      {tab === "visao" && <Overview />}
      {tab === "conciliacao" && <Reconciliation />}
      {tab === "custos" && <Costs />}
      {tab === "conexoes" && <Connections />}
      {tab === "atribuicao" && <AttributionSettings />}
    </>
  );
}

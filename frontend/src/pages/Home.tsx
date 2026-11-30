import React from "react";
import { useApi, useSession } from "../lib/store";
import { ago, brl, dt, num, x } from "../lib/format";
import { Badge, Card, Empty, ErrorBox, Insufficient, PageHeader, ScoreBadge, Skeleton, SourceLine, Stat } from "../components/ui";
import { LineChart } from "../components/charts";

export function Home() {
  const { user } = useSession();
  const { data, error, loading, reload } = useApi<any>("/api/overview", [user?.show_demo]);
  const adv = user?.ui_mode === "advanced";
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (loading || !data) return <div className="grid gap-4 md:grid-cols-3"><Skeleton /><Skeleton /><Skeleton /><Skeleton h={260} /></div>;
  const m = data.market, p = data.performance;
  const marketSources = data.sources.filter((s: any) => (data.is_demo ? s.code === "demo" : s.kind === "market"));
  const noMarket = m.ads_observed_28d === 0;
  return (
    <>
      <PageHeader title={`Olá, ${user?.name.split(" ")[0]}`} desc="Visão geral do mercado observado e das suas operações. Cada número tem origem: passe o mouse no (i) para ver de onde vem." />
      {data.notes?.map((n: string) => <p key={n} className="mb-4 rounded-lg border border-white/5 bg-white/[0.02] px-3 py-2 text-xs text-slate-400">{n}</p>)}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Anúncios observados (28 dias)" value={num(m.ads_observed_28d)} origin="Anúncios com início nos últimos 28 dias, registrados nas coletas das fontes conectadas. Não é o total de anúncios existentes no mercado." />
        <Stat label="Ofertas monitoradas" value={num(m.offers_monitored)} origin="Domínios de destino distintos encontrados nos anúncios coletados." />
        <Stat label="Anunciantes identificados" value={num(m.advertisers_identified)} origin="Páginas/anunciantes distintos nas coletas." />
        <Stat label="Lucro líquido (30 dias)" value={p.has_data ? brl(p.net_profit_cents) : "—"} tone={p.has_data ? (p.net_profit_cents >= 0 ? "good" : "bad") : "neutral"}
          hint={p.has_data ? `Receita ${brl(p.gross_revenue_cents)} · mídia ${brl(p.spend_cents)}` : "Conecte campanhas e checkout"}
          origin="Receita líquida do checkout − mídia − comissões − custos cadastrados. Calculado só com os seus dados conectados ou importados." />
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Novos anúncios observados por dia" info="Quantidade de anúncios que começaram a ser veiculados em cada dia, entre os coletados. Depende da cobertura das fontes.">
          {noMarket ? (
            <Empty title="Ainda não há anúncios coletados" action={<a className="text-sm text-cyan-300" href="#/em-alta?tab=monitorar">Criar um monitor de mercado →</a>}>
              Crie um monitor com termos e países para iniciar a coleta. Enquanto isso, você pode ativar a demonstração (dados fictícios).
            </Empty>
          ) : <LineChart area ariaLabel="Novos anúncios por dia" labels={m.series.map((s: any) => s.day)} series={[{ name: "Novos anúncios", color: "#22d3ee", values: m.series.map((s: any) => s.new_ads) }]} />}
          <SourceLine sources={marketSources.filter((s: any) => data.is_demo || s.last_success_at).map((s: any) => s.name)} at={data.generated_at} />
        </Card>
        <Card title="Alertas recentes" actions={<a href="#/alertas" className="text-xs text-cyan-300">ver todos</a>}>
          {data.alerts.length === 0 ? <p className="text-sm text-slate-400">Nenhum alerta. Os alertas indicam a razão e os dados que os originaram.</p> : (
            <ul className="space-y-3">
              {data.alerts.slice(0, 4).map((a: any) => (
                <li key={a.id} className="text-sm">
                  <div className="flex items-center gap-2"><Badge tone={a.severity === "critical" ? "red" : a.severity === "warning" ? "amber" : "cyan"}>{a.severity === "critical" ? "crítico" : a.severity === "warning" ? "atenção" : "info"}</Badge><span className="text-xs text-slate-500">{ago(a.created_at)}</span></div>
                  <p className="mt-1 font-medium text-slate-200">{a.title}</p>
                  <p className="text-xs text-slate-400">{a.reason}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-2">
        <Card title="Tendências em crescimento" subtitle="Ofertas com mais sinais de atividade nos últimos 14 dias vs. 14 anteriores" actions={<a href="#/em-alta" className="text-xs text-cyan-300">abrir radar</a>}>
          {m.top_trends.length === 0 ? (noMarket ? <p className="text-sm text-slate-400">Sem dados coletados.</p> : <Insufficient detail={`${m.insufficient_count} ofertas com poucas observações para calcular.`} />) : (
            <ul className="divide-y divide-white/5">
              {m.top_trends.map((r: any) => (
                <li key={r.key} className="flex items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0">
                    <a href={`#/em-alta/offer/${r.key}`} className="truncate text-sm font-medium text-slate-100 hover:text-cyan-200">{r.label}</a>
                    <p className="text-xs text-slate-500">{r.ads_previous_window} → {r.ads_current_window} anúncios · {r.advertisers} anunciantes · {r.countries.join(", ")}</p>
                  </div>
                  <div className="flex shrink-0 gap-1.5">
                    <ScoreBadge label="Trend" data={r.trend} explain="Mede sinais observados de crescimento, não lucro." />
                    {adv && <ScoreBadge label="Confiança" data={r.confidence} explain="Confiabilidade da análise." />}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Nichos em destaque">
          {m.top_niches.length === 0 ? <p className="text-sm text-slate-400">{noMarket ? "Sem dados coletados." : "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL."}</p> : (
            <ul className="divide-y divide-white/5">
              {m.top_niches.map((r: any) => (
                <li key={r.key} className="flex items-center justify-between py-2.5">
                  <a href={`#/em-alta/niche/${r.key}`} className="text-sm text-slate-100 hover:text-cyan-200">{r.label}</a>
                  <div className="flex items-center gap-2 text-xs text-slate-400">{r.ads_observed} anúncios <ScoreBadge label="Trend" data={r.trend} explain="Sinais observados." /></div>
                </li>
              ))}
            </ul>
          )}
          {m.new_offers_7d.length > 0 && (
            <>
              <h3 className="mt-5 text-xs font-semibold uppercase tracking-wider text-slate-500">Novas ofertas (7 dias)</h3>
              <ul className="mt-2 flex flex-wrap gap-1.5">{m.new_offers_7d.map((o: any) => <li key={o.id}><a href={`#/em-alta/offer/${o.id}`}><Badge tone="violet">{o.landing_domain} · {dt(o.first_seen_at)}</Badge></a></li>)}</ul>
            </>
          )}
        </Card>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Resumo das campanhas próprias (30 dias)" actions={<a href="#/campanhas" className="text-xs text-cyan-300">abrir</a>}>
          {!p.has_data ? (
            <Empty title="Nenhuma campanha ou venda conectada" action={<a href="#/campanhas?tab=conexoes" className="text-sm text-cyan-300">Conectar Meta Ads, checkout ou importar CSV →</a>}>
              O lucro é calculado com seus próprios dados: investimento das plataformas e vendas conciliadas do checkout.
            </Empty>
          ) : (
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-5">
              <Stat label="Investimento" value={brl(p.spend_cents)} origin="Soma do gasto informado pelas plataformas de anúncio." />
              <Stat label="Receita bruta" value={brl(p.gross_revenue_cents)} origin="Vendas aprovadas no checkout (inclui não atribuídas)." />
              <Stat label="ROAS" value={x(p.roas)} origin="Receita bruta ÷ investimento em mídia." />
              <Stat label="Vendas" value={num(p.orders)} origin="Pedidos do checkout no período, deduplicados." />
              <Stat label="Ticket médio" value={brl(p.avg_ticket_cents)} origin="Receita bruta ÷ pedidos." />
            </div>
          )}
        </Card>
        <Card title="Última atualização dos dados">
          <ul className="space-y-2 text-sm">
            {data.sources.filter((s: any) => s.status !== "disabled").map((s: any) => (
              <li key={s.code} className="flex items-center justify-between gap-2">
                <span className="truncate text-slate-300" title={s.notes}>{s.name}</span>
                {s.status === "pending_credentials" ? <Badge tone="amber">pendente</Badge> : s.stale ? <Badge tone="red">desatualizada</Badge> : <span className="text-xs text-slate-500">{s.code === "demo" ? "fictício" : ago(s.last_success_at)}</span>}
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </>
  );
}

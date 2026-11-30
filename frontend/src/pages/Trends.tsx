import React, { useMemo, useState } from "react";
import { api } from "../lib/api";
import { navigate, toast, useApi, useRoute, useSession } from "../lib/store";
import { COUNTRY, ago, dt, num } from "../lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Insufficient, Loading, PageHeader, ScoreBadge, Select, SourceLine, Table, Tabs } from "../components/ui";
import { LineChart } from "../components/charts";

const NICHES = [["", "Todos os nichos"], ["n_beleza", "Beleza"], ["n_saude", "Saúde"], ["n_emagrecimento", "Emagrecimento"], ["n_financas", "Finanças"], ["n_educacao", "Educação"],
  ["n_marketing", "Marketing digital"], ["n_relacionamento", "Relacionamento"], ["n_casa", "Casa"], ["n_pets", "Pets"], ["n_moda", "Moda"], ["n_tecnologia", "Tecnologia"], ["n_infantil", "Infantil"]];
const REGIONS = [["", "Todos os países"], ["BR", "Brasil"], ["US", "Estados Unidos"], ["PT", "Portugal"], ["ES", "Espanha"], ["MX", "México"], ["EU", "União Europeia"], ["LATAM", "América Latina"]];

export function RadarResults({ data, compact }: { data: any; compact?: boolean }) {
  const { user } = useSession();
  const adv = user?.ui_mode === "advanced";
  if (!data) return null;
  return (
    <>
      {data.notes?.map((n: string) => <p key={n} className="mb-3 rounded-lg border border-amber-400/15 bg-amber-500/5 px-3 py-2 text-xs text-amber-100/80">{n}</p>)}
      {data.results.length === 0 ? <Empty title="Nada encontrado com esses filtros">Nenhum dado foi inventado para preencher o resultado. Tente ampliar o período ou remover filtros.</Empty> : (
        <Table head={[data.group_label, "Anúncios (anterior → atual)", "Anunciantes", ...(adv ? ["Ativos", "Países", "Primeira observação"] : []), "Indicadores", ""]}>
          {data.results.map((r: any) => (
            <tr key={r.key} className="hover:bg-white/[0.02]">
              <td className="px-3 py-2.5"><a className="font-medium text-slate-100 hover:text-cyan-200" href={`#/em-alta/${data.group}/${encodeURIComponent(r.key)}`}>{data.group === "country" ? COUNTRY[r.label] || r.label : r.label}</a>
                <div className="text-[11px] text-slate-500">{r.sources.join(", ")}</div></td>
              <td className="px-3 py-2.5 tabular-nums">{r.ads_previous_window} → <b>{r.ads_current_window}</b> <span className="text-xs text-slate-500">({r.ads_observed} no total)</span></td>
              <td className="px-3 py-2.5 tabular-nums">{r.advertisers}</td>
              {adv && <><td className="px-3 py-2.5 tabular-nums">{r.active_ads}</td><td className="px-3 py-2.5 text-xs">{r.countries.slice(0, 5).join(", ")}</td><td className="px-3 py-2.5 text-xs">{dt(r.first_seen)}</td></>}
              <td className="px-3 py-2.5"><div className="flex flex-wrap gap-1.5">
                <ScoreBadge label="Trend" data={r.trend} explain="Sinais observados de crescimento. Não representa probabilidade de lucro." />
                <ScoreBadge label="Confiança" data={r.confidence} explain="Confiabilidade da análise com base nas fontes e no volume de dados." />
              </div></td>
              <td className="px-3 py-2.5 text-right"><a className="text-xs text-cyan-300" href={`#/em-alta/${data.group}/${encodeURIComponent(r.key)}`}>evidências →</a></td>
            </tr>
          ))}
        </Table>
      )}
      {!compact && <div className="mt-2"><SourceLine at={data.generated_at} period={`${data.period_days} dias vs. ${data.period_days} anteriores`} /><p className="text-[11px] text-slate-500">{data.method}</p></div>}
    </>
  );
}

function Radar() {
  const { user } = useSession();
  const { query } = useRoute();
  const [f, setF] = useState({ q: query.q || "", countries: query.countries || "", niche: query.niche || "", period_days: query.period_days || "14", group: query.group || "offer", language: query.language || "", digital_only: query.digital_only || "" });
  const qs = useMemo(() => new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString(), [f]);
  const { data, error, loading, reload } = useApi<any>(`/api/radar?${qs}`, [user?.show_demo]);
  const set = (k: string, v: string) => setF((x) => ({ ...x, [k]: v }));
  return (
    <>
      <Card>
        <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Field label="Palavra-chave"><Input placeholder="ex.: sérum, curso, fone" value={f.q} onChange={(e) => set("q", e.target.value)} /></Field>
          <Field label="País/região"><Select value={f.countries} onChange={(e) => set("countries", e.target.value)}>{REGIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
          <Field label="Nicho"><Select value={f.niche} onChange={(e) => set("niche", e.target.value)}>{NICHES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
          <Field label="Período"><Select value={f.period_days} onChange={(e) => set("period_days", e.target.value)}><option value="7">7 dias</option><option value="14">14 dias</option><option value="30">30 dias</option></Select></Field>
          <Field label="Agrupar por"><Select value={f.group} onChange={(e) => set("group", e.target.value)}><option value="offer">Ofertas</option><option value="advertiser">Anunciantes</option><option value="niche">Nichos</option><option value="country">Países</option></Select></Field>
          {user?.ui_mode === "advanced" ? (
            <Field label="Idioma"><Select value={f.language} onChange={(e) => set("language", e.target.value)}><option value="">Todos</option><option value="pt">Português</option><option value="en">Inglês</option><option value="es">Espanhol</option></Select></Field>
          ) : <div />}
        </div>
        <label className="mt-3 flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" className="accent-cyan-400" checked={!!f.digital_only} onChange={(e) => set("digital_only", e.target.checked ? "1" : "")} /> Somente produtos digitais (checkouts Hotmart, Kiwify, Eduzz…)</label>
      </Card>
      <div className="mt-4">
        {error ? <ErrorBox error={error} onRetry={reload} /> : loading ? <Loading /> : <RadarResults data={data} />}
      </div>
    </>
  );
}

function Monitors() {
  const { data, error, loading, reload } = useApi<any>("/api/monitors");
  const src = useApi<any>("/api/sources");
  const [f, setF] = useState({ name: "", terms: "", countries: "BR", advertisers: "", frequency_hours: "24" });
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const lib = src.data?.sources.find((s: any) => s.code === "meta_ad_library");
  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    try {
      const r = await api("/api/monitors", { body: { name: f.name, terms: f.terms.split(",").map((s) => s.trim()).filter(Boolean), countries: f.countries.split(",").map((s) => s.trim()).filter(Boolean),
        advertisers: f.advertisers.split(",").map((s) => s.trim()).filter(Boolean), frequency_hours: Number(f.frequency_hours) } });
      setNote(r.coverage_note);
      toast("ok", "Monitor criado. A primeira coleta roda em até 1 minuto.");
      setF({ ...f, name: "", terms: "", advertisers: "" });
      reload();
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Card className="xl:col-span-2" title="Novo monitor de mercado" subtitle="Coleta programada com histórico (snapshots) e detecção de mudanças.">
        {lib && lib.status !== "connected" && <p className="mb-4 rounded-lg border border-amber-400/20 bg-amber-500/5 p-3 text-xs text-amber-100/90"><b>Fonte pendente:</b> {lib.name} ainda não tem token configurado no servidor. O monitor fica salvo e as coletas registram "credencial pendente" até a configuração. {lib.notes}</p>}
        <form onSubmit={create} className="space-y-3">
          <Field label="Nome"><Input required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Ex.: Skincare Portugal" /></Field>
          <Field label="Termos (separados por vírgula)"><Input value={f.terms} onChange={(e) => setF({ ...f, terms: e.target.value })} placeholder="sérum, vitamina c" /></Field>
          <Field label="Anunciantes a acompanhar (opcional)"><Input value={f.advertisers} onChange={(e) => setF({ ...f, advertisers: e.target.value })} /></Field>
          <Field label="Países (códigos)" hint="Ex.: BR, PT, ES ou EU (União Europeia)"><Input value={f.countries} onChange={(e) => setF({ ...f, countries: e.target.value })} /></Field>
          <Field label="Frequência"><Select value={f.frequency_hours} onChange={(e) => setF({ ...f, frequency_hours: e.target.value })}><option value="6">A cada 6 horas</option><option value="12">A cada 12 horas</option><option value="24">Diária</option><option value="72">A cada 3 dias</option><option value="168">Semanal</option></Select></Field>
          <p className="text-xs text-slate-500">A fonte não oferece tempo real; a frequência mínima é de 6 horas.</p>
          <Button type="submit" loading={busy}>Criar monitor</Button>
          {note && <p className="text-xs text-amber-200/80">{note}</p>}
        </form>
      </Card>
      <Card className="xl:col-span-3" title="Monitores e coletas">
        {error ? <ErrorBox error={error} /> : loading ? <Loading /> : data.monitors.length === 0 ? <p className="text-sm text-slate-400">Nenhum monitor criado.</p> : (
          <ul className="divide-y divide-white/5">
            {data.monitors.map((m: any) => (
              <li key={m.id} className="flex items-center justify-between gap-3 py-3 text-sm">
                <div><p className="font-medium text-slate-100">{m.name}</p><p className="text-xs text-slate-500">{[...m.terms, ...m.advertisers].join(", ")} · {m.countries.join(", ")} · a cada {m.frequency_hours} h · última: {ago(m.last_run_at)}</p></div>
                <div className="flex gap-2">
                  <Button size="sm" variant="outline" onClick={async () => { const r = await api(`/api/monitors/${m.id}/run`, { method: "POST" }); toast("info", r.results.map((x: any) => `${x.source}: ${x.status}${x.new !== undefined ? ` (${x.new} novos)` : ""}`).join(" · ") || "Executado"); reload(); }}>Coletar agora</Button>
                  <Button size="sm" variant="ghost" onClick={async () => { await api(`/api/monitors/${m.id}`, { method: "DELETE" }); reload(); }}>Excluir</Button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {data?.runs?.length > 0 && (
          <>
            <h3 className="mb-2 mt-5 text-xs font-semibold uppercase tracking-wider text-slate-500">Registro de coletas</h3>
            <Table dense head={["Início", "Fonte", "Status", "Encontrados", "Novos", "Alterados", "Detalhe"]}>
              {data.runs.slice(0, 15).map((r: any) => (
                <tr key={r.id}><td className="px-3 py-2">{dt(r.started_at, true)}</td><td className="px-3 py-2">{r.source_code}</td>
                  <td className="px-3 py-2"><Badge tone={r.status === "success" ? "green" : r.status === "error" ? "red" : "amber"}>{r.status}</Badge></td>
                  <td className="px-3 py-2">{r.items_found}</td><td className="px-3 py-2">{r.items_new}</td><td className="px-3 py-2">{r.items_changed}</td><td className="max-w-xs truncate px-3 py-2 text-slate-500" title={r.error}>{r.error}</td></tr>
              ))}
            </Table>
          </>
        )}
      </Card>
    </div>
  );
}

export function Trends() {
  const { query } = useRoute();
  const tab = query.tab || "radar";
  return (
    <>
      <PageHeader title="O que está em alta" desc="GLOBAL TREND RADAR: ofertas, anunciantes e nichos com sinais observados de crescimento, sempre com evidências, fonte e período." />
      <div className="mb-4"><Tabs value={tab} onChange={(t) => navigate("/em-alta", { tab: t })} tabs={[{ id: "radar", label: "Radar" }, { id: "monitorar", label: "Monitorar" }]} /></div>
      {tab === "radar" ? <Radar /> : <Monitors />}
    </>
  );
}

export function TrendDetail({ group, id }: { group: string; id: string }) {
  const { user } = useSession();
  const { data, error, loading } = useApi<any>(`/api/radar/${group}/${encodeURIComponent(id)}`, [user?.show_demo]);
  const [saving, setSaving] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const title = data.ads[0] ? (group === "offer" ? data.ads[0].landing_domain : group === "advertiser" ? data.ads[0].advertiser_name : group === "niche" ? data.ads[0].niche_name : COUNTRY[id] || id) : id;
  const save = async () => {
    setSaving(true);
    try {
      await api("/api/opportunities/saved", { body: { kind: `radar_${group}`, ref_id: `${group}:${id}`, title: String(title), evidence: { trend: data.trend, confidence: data.confidence, ads: data.ads.slice(0, 5).map((a: any) => a.link) } } });
      toast("ok", "Salvo em Oportunidades.");
    } finally {
      setSaving(false);
    }
  };
  return (
    <>
      <PageHeader title={String(title)} desc={`Detalhe de ${group === "offer" ? "oferta" : group === "advertiser" ? "anunciante" : group === "niche" ? "nicho" : "país"} — últimos 45 dias de observações.`}
        actions={<><a href="#/em-alta" className="text-sm text-slate-400 hover:text-white">← voltar</a><Button variant="outline" loading={saving} onClick={save}>Salvar oportunidade</Button></>} />
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title="Evolução observada" info="Linha 1: anúncios que começaram em cada dia. Linha 2: anúncios distintos vistos em cada coleta (histórico de snapshots).">
          <LineChart ariaLabel="Evolução" labels={data.series_new_ads.map((s: any) => s.day)} series={[
            { name: "Novos anúncios", color: "#22d3ee", values: data.series_new_ads.map((s: any) => s.new_ads) },
            { name: "Anúncios vistos na coleta", color: "#a78bfa", values: data.series_new_ads.map((s: any) => data.series_snapshots.find((x: any) => x.day === s.day)?.ads_seen ?? null) },
          ]} />
        </Card>
        <Card title="Indicadores">
          <div className="space-y-3">
            <div className="flex items-center justify-between"><span className="text-sm text-slate-300">Trend Score</span><ScoreBadge label="Trend" data={data.trend} explain="Não representa lucro." /></div>
            <div className="flex items-center justify-between"><span className="text-sm text-slate-300">Confiança dos dados</span><ScoreBadge label="Confiança" data={data.confidence} explain="Confiabilidade da análise." /></div>
            {data.trend.insufficient && <Insufficient />}
            <p className="text-xs text-slate-500">Anunciar por muito tempo ou com muitos anúncios não comprova que a oferta é lucrativa.</p>
          </div>
        </Card>
      </div>
      <Card className="mt-4" title={`Anúncios observados (${data.ads.length})`} subtitle="Evidências: abra o anúncio original na fonte.">
        <Table head={["Anunciante", "Texto", "Início", "Status", "Países", "Fonte", ""]}>
          {data.ads.slice(0, 100).map((a: any) => (
            <tr key={a.id}>
              <td className="px-3 py-2 text-xs">{a.advertiser_name}</td>
              <td className="max-w-md px-3 py-2 text-xs text-slate-300">{(a.body_text || a.title || "").slice(0, 160)}</td>
              <td className="whitespace-nowrap px-3 py-2 text-xs">{dt(a.start_date)}</td>
              <td className="px-3 py-2">{a.is_active ? <Badge tone="green">ativo</Badge> : <Badge>encerrado</Badge>}</td>
              <td className="px-3 py-2 text-xs">{a.countries.join(", ")}</td>
              <td className="px-3 py-2 text-xs text-slate-500">{a.source_code}<br />{dt(a.first_seen_at)}–{dt(a.last_seen_at)}</td>
              <td className="px-3 py-2">{a.link ? <a href={a.link} target="_blank" rel="noopener noreferrer" className="text-xs text-cyan-300">original ↗</a> : <span className="text-xs text-slate-600">sem link</span>}</td>
            </tr>
          ))}
        </Table>
      </Card>
    </>
  );
}

export function SearchPage() {
  const { query } = useRoute();
  const { user } = useSession();
  const [state, setState] = useState<{ data: any; err: any; loading: boolean }>({ data: null, err: null, loading: true });
  React.useEffect(() => {
    setState({ data: null, err: null, loading: true });
    api("/api/search", { body: { text: query.q || "" } }).then((d) => setState({ data: d, err: null, loading: false })).catch((e) => setState({ data: null, err: e, loading: false }));
  }, [query.q, user?.show_demo]);
  const { data, err, loading } = state;
  return (
    <>
      <PageHeader title={`“${query.q}”`} desc="Interpretação da pesquisa e resultados encontrados nas fontes conectadas." />
      {err ? <ErrorBox error={err} /> : loading ? <Loading /> : (
        <>
          <Card title="Como entendi sua pergunta" subtitle={`Interpretador: ${data.interpretation.interpreter}`}>
            <ul className="list-inside list-disc space-y-1 text-sm text-slate-300">{data.interpretation.explanation.map((e: string) => <li key={e}>{e}</li>)}</ul>
            {data.interpretation.explanation.length === 0 && <p className="text-sm text-slate-400">Pesquisa geral, sem filtros específicos.</p>}
            <a className="mt-3 inline-block text-sm text-cyan-300" href={`#${data.interpretation.route}?${new URLSearchParams({ ...Object.fromEntries(Object.entries(data.interpretation.filters).map(([k, v]) => [k, Array.isArray(v) ? v.join(",") : String(v)])), group: data.interpretation.group })}`}>Abrir com estes filtros →</a>
          </Card>
          <div className="mt-4">
            {data.radar && <RadarResults data={data.radar} />}
            {data.performance && (data.performance.has_data ? (
              <Card title="Suas campanhas" subtitle={`Período ${dt(data.performance.period[0])} a ${dt(data.performance.period[1])}`}>
                <Table head={["Campanha", "Investimento", "Receita atribuída", "Lucro líquido", "ROAS"]}>
                  {data.performance.rows.map((r: any) => <tr key={r.id}><td className="px-3 py-2">{r.name}</td><td className="px-3 py-2">{(r.spend_cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</td>
                    <td className="px-3 py-2">{(r.gross_revenue_cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</td>
                    <td className={`px-3 py-2 ${r.net_profit_cents >= 0 ? "text-emerald-300" : "text-rose-300"}`}>{(r.net_profit_cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</td><td className="px-3 py-2">{r.roas ?? "—"}</td></tr>)}
                </Table>
              </Card>
            ) : <Empty title="Nenhuma campanha conectada">Conecte suas contas em Minhas campanhas para responder perguntas sobre lucro.</Empty>)}
            {data.creatives && (
              <Card title="Padrões de criativos encontrados" subtitle={data.creatives.disclaimer}>
                {data.creatives.n === 0 ? <p className="text-sm text-slate-400">Nenhum anúncio para analisar.</p> : (
                  <div className="grid gap-4 md:grid-cols-2">{(["promises", "social_proof", "ctas", "structures"] as const).map((k) => (
                    <div key={k}><h4 className="mb-2 text-xs uppercase text-slate-500">{{ promises: "Promessas", social_proof: "Provas sociais", ctas: "Chamadas", structures: "Estruturas" }[k]}</h4>
                      <ul className="space-y-1 text-sm">{data.creatives[k].slice(0, 5).map((x: any) => <li key={x.label} className="flex justify-between"><span>{x.label}</span><span className="text-slate-400">{num(x.count)} anúncios</span></li>)}</ul></div>
                  ))}</div>
                )}
                {data.creatives.note && <div className="mt-3"><Insufficient /></div>}
              </Card>
            )}
          </div>
        </>
      )}
    </>
  );
}

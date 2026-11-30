import React, { useState } from "react";
import { useApi, useSession } from "../lib/store";
import { dt, pct } from "../lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Insufficient, Loading, PageHeader, Select, Tabs } from "../components/ui";
import { Bars } from "../components/charts";

export function Creatives() {
  const { user } = useSession();
  const [tab, setTab] = useState("ads");
  const [q, setQ] = useState("");
  const [applied, setApplied] = useState("");
  const [fmt, setFmt] = useState("");
  const [page, setPage] = useState(1);
  const qs = new URLSearchParams({ period_days: "30", ...(applied ? { q: applied } : {}), ...(fmt ? { format: fmt } : {}), page: String(page) }).toString();
  const list = useApi<any>(tab === "ads" ? `/api/creatives?${qs}` : null, [user?.show_demo]);
  const pats = useApi<any>(tab !== "ads" ? `/api/creatives/patterns?period_days=30${applied ? `&q=${encodeURIComponent(applied)}` : ""}` : null, [user?.show_demo]);
  return (
    <>
      <PageHeader title="Anúncios e criativos" desc="Ganchos, promessas, provas sociais, chamadas e estruturas de copy dos anúncios observados — para estudar estratégias, sem copiar materiais protegidos." />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "ads", label: "Anúncios" }, { id: "patterns", label: "Padrões" }, { id: "clusters", label: "Anúncios semelhantes" }]} />
        <form className="flex flex-1 items-end gap-2" onSubmit={(e) => { e.preventDefault(); setApplied(q); setPage(1); }}>
          <div className="w-full max-w-xs"><Field label="Filtrar por palavra"><Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="ex.: garantia, curso" /></Field></div>
          {tab === "ads" && <div className="w-40"><Field label="Formato"><Select value={fmt} onChange={(e) => { setFmt(e.target.value); setPage(1); }}><option value="">Todos</option><option value="vídeo">Vídeo</option><option value="imagem">Imagem</option><option value="carrossel">Carrossel</option></Select></Field></div>}
          <Button type="submit" variant="outline">Aplicar</Button>
        </form>
      </div>

      {tab === "ads" && (list.error ? <ErrorBox error={list.error} /> : list.loading || !list.data ? <Loading /> : list.data.total === 0 ? (
        <Empty title="Nenhum anúncio coletado">Crie um monitor em "O que está em alta › Monitorar" ou importe uma exportação em Relatórios › Importar.</Empty>
      ) : (
        <>
          <p className="mb-3 text-xs text-slate-500">{list.data.total} anúncios · página {list.data.page}</p>
          <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
            {list.data.items.map((a: any) => (
              <article key={a.id} className="flex flex-col rounded-2xl border border-white/5 bg-panel p-4">
                <header className="flex items-start justify-between gap-2">
                  <div className="min-w-0"><p className="truncate text-sm font-medium text-slate-100">{a.advertiser}</p><p className="text-[11px] text-slate-500">{a.landing_domain || "destino não informado"} · desde {dt(a.start_date)}</p></div>
                  {a.is_active ? <Badge tone="green">ativo</Badge> : <Badge>encerrado</Badge>}
                </header>
                {a.analysis.hook && <p className="mt-3 text-sm font-semibold text-cyan-100">“{a.analysis.hook}”</p>}
                <p className="mt-1 line-clamp-4 text-sm text-slate-300">{a.body_text}</p>
                <div className="mt-3 flex flex-wrap gap-1.5">
                  <Badge tone="violet">{a.analysis.structure.label}</Badge>
                  {a.analysis.promises.map((p: string) => <Badge key={p} tone="cyan">{p}</Badge>)}
                  {a.analysis.social_proof.map((p: string) => <Badge key={p} tone="amber">{p}</Badge>)}
                  {a.analysis.cta_detected && <Badge>CTA: {a.analysis.cta_detected}</Badge>}
                  <Badge>{a.format || "formato n/d"}</Badge>
                </div>
                <footer className="mt-auto flex items-center justify-between pt-4 text-[11px] text-slate-500">
                  <span>Fonte: {a.source} · visto {dt(a.first_seen_at)}–{dt(a.last_seen_at)}</span>
                  {a.link ? <a href={a.link} target="_blank" rel="noopener noreferrer" className="text-cyan-300">ver original ↗</a> : <span>sem link</span>}
                </footer>
              </article>
            ))}
          </div>
          <div className="mt-4 flex justify-center gap-2">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Anterior</Button>
            <Button variant="outline" size="sm" disabled={page * list.data.size >= list.data.total} onClick={() => setPage(page + 1)}>Próxima</Button>
          </div>
        </>
      ))}

      {tab === "patterns" && (pats.error ? <ErrorBox error={pats.error} /> : pats.loading || !pats.data ? <Loading /> : pats.data.patterns.n === 0 ? <Empty title="Nenhum anúncio para analisar" /> : (
        <>
          <p className="mb-3 text-xs text-slate-400">{pats.data.patterns.n} anúncios analisados nos últimos 30 dias. {pats.data.patterns.disclaimer}</p>
          {pats.data.patterns.note && <div className="mb-3"><Insufficient /></div>}
          <div className="grid gap-4 md:grid-cols-2">
            {([["promises", "Promessas"], ["social_proof", "Provas sociais"], ["ctas", "Chamadas para ação"], ["structures", "Estruturas de copy"]] as const).map(([k, l]) => (
              <Card key={k} title={l} info="Frequência = proporção dos anúncios analisados em que o padrão aparece (detecção por regras explicáveis).">
                <Bars ariaLabel={l} items={pats.data.patterns[k].map((x: any) => ({ label: x.label, value: x.share, sub: `(${x.count})` }))} format={(v) => pct(v, 0)} />
              </Card>
            ))}
          </div>
        </>
      ))}

      {tab === "clusters" && (pats.error ? <ErrorBox error={pats.error} /> : pats.loading || !pats.data ? <Loading /> : (
        <>
          <p className="mb-3 text-xs text-slate-400">Agrupamento por similaridade de texto (TF-IDF + cosseno). {pats.data.visual_analysis}</p>
          {pats.data.clusters.length === 0 ? <Empty title="Nenhum grupo de anúncios semelhantes encontrado" /> : (
            <div className="grid gap-4 lg:grid-cols-2">
              {pats.data.clusters.map((g: any, i: number) => (
                <Card key={i} title={g.label} subtitle={`${g.size} anúncios · ${g.advertisers} anunciante(s) · similaridade média ${g.avg_similarity}`}>
                  <ul className="space-y-2">{g.examples.map((e: any) => (
                    <li key={e.id} className="rounded-lg bg-white/[0.02] p-2.5 text-xs text-slate-300"><b className="text-slate-200">{e.advertiser}</b>: {e.text}
                      {e.link && <a href={e.link} target="_blank" rel="noopener noreferrer" className="ml-1 text-cyan-300">↗</a>}</li>
                  ))}</ul>
                </Card>
              ))}
            </div>
          )}
        </>
      ))}
    </>
  );
}

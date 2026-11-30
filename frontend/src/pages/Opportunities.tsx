import React, { useState } from "react";
import { api } from "../lib/api";
import { toast, useApi, useSession } from "../lib/store";
import { dt } from "../lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Loading, Modal, PageHeader, ScoreBadge, Tabs, Textarea } from "../components/ui";

const KIND: Record<string, [string, any]> = {
  growing_offer: ["Oferta em crescimento", "cyan"], emerging: ["Produto emergente", "violet"], niche_activity: ["Nicho em alta", "cyan"],
  advertiser_expansion: ["Anunciante em expansão", "cyan"], creative_pattern: ["Padrão criativo", "violet"], investigate: ["Investigar", "amber"],
  own_positive: ["Campanha positiva", "green"], own_attention: ["Precisa de atenção", "red"],
};

export function Opportunities() {
  const { user } = useSession();
  const [tab, setTab] = useState("descobertas");
  const { data, error, loading, reload, setData } = useApi<any>("/api/opportunities", [user?.show_demo]);
  const saved = useApi<any>("/api/opportunities/saved");
  const [edit, setEdit] = useState<any>(null);
  const [note, setNote] = useState("");
  const [filter, setFilter] = useState("");
  const save = async (o: any, n?: string) => {
    await api("/api/opportunities/saved", { body: { kind: o.kind, ref_id: o.ref_id, title: o.title, evidence: { justification: o.justification, ...o.evidence }, note: n ?? o.note ?? null } });
    toast("ok", "Oportunidade salva.");
    setData((d: any) => ({ ...d, items: d.items.map((i: any) => (i.kind === o.kind && i.ref_id === o.ref_id ? { ...i, saved: true, note: n ?? i.note } : i)) }));
    saved.reload();
  };
  const items = (data?.items || []).filter((o: any) => !filter || o.kind === filter);
  return (
    <>
      <PageHeader title="Oportunidades" desc="Centro de descobertas: cada sugestão traz uma justificativa verificável e as evidências que a originaram." />
      <div className="mb-4"><Tabs value={tab} onChange={setTab} tabs={[{ id: "descobertas", label: "Descobertas" }, { id: "salvas", label: `Salvas${saved.data ? ` (${saved.data.items.length})` : ""}` }]} /></div>
      {tab === "descobertas" && (error ? <ErrorBox error={error} onRetry={reload} /> : loading || !data ? <Loading label="Analisando sinais…" /> : (
        <>
          <p className="mb-3 text-xs text-slate-400">{data.note}</p>
          <div className="mb-4 flex flex-wrap gap-1.5">
            <button onClick={() => setFilter("")} className={`rounded-md px-2 py-1 text-xs ${!filter ? "bg-white/10 text-white" : "text-slate-400"}`}>Todas ({data.items.length})</button>
            {Object.entries(KIND).map(([k, [l]]) => { const n = data.items.filter((o: any) => o.kind === k).length; return n ? <button key={k} onClick={() => setFilter(k)} className={`rounded-md px-2 py-1 text-xs ${filter === k ? "bg-white/10 text-white" : "text-slate-400"}`}>{l} ({n})</button> : null; })}
          </div>
          {items.length === 0 ? <Empty title="Nenhuma oportunidade com evidência suficiente">Quando houver dados coletados ou campanhas conectadas, as oportunidades aparecerão aqui — nunca sem justificativa.</Empty> : (
            <div className="grid gap-4 lg:grid-cols-2">
              {items.map((o: any) => (
                <Card key={o.kind + o.ref_id}>
                  <div className="flex items-start justify-between gap-3">
                    <div><Badge tone={KIND[o.kind]?.[1] || "slate"}>{KIND[o.kind]?.[0] || o.kind}</Badge><h3 className="mt-2 text-sm font-semibold text-slate-100">{o.title}</h3></div>
                    <div className="flex shrink-0 gap-1.5">
                      {o.trend_score !== null && o.trend_score !== undefined && <Badge tone="cyan">Trend {Math.round(o.trend_score)}</Badge>}
                      {o.confidence !== null && o.confidence !== undefined && <Badge>Confiança {Math.round(o.confidence)}</Badge>}
                      {o.evidence?.performance && <ScoreBadge label="Perf." data={o.evidence.performance} explain="Somente dados próprios." />}
                    </div>
                  </div>
                  <h4 className="mt-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Justificativa</h4>
                  <ul className="mt-1 list-inside list-disc space-y-0.5 text-sm text-slate-300">{o.justification.map((j: string) => <li key={j}>{j}</li>)}</ul>
                  {o.evidence?.evidence?.length > 0 && (
                    <details className="mt-3 text-xs"><summary className="cursor-pointer text-cyan-300">Ver evidências ({o.evidence.evidence.length} anúncios · fonte {o.evidence.sources?.join(", ")})</summary>
                      <ul className="mt-2 space-y-1.5">{o.evidence.evidence.map((e: any) => <li key={e.ad_id} className="rounded bg-white/[0.02] p-2 text-slate-400"><b className="text-slate-300">{e.advertiser}</b> · {dt(e.start_date)} — {e.text_excerpt} {e.link && <a href={e.link} target="_blank" rel="noopener noreferrer" className="text-cyan-300">↗</a>}</li>)}</ul>
                      {o.evidence.period && <p className="mt-1 text-slate-500">Janela atual {o.evidence.period.current_window?.join(" a ")} vs. anterior {o.evidence.period.previous_window?.join(" a ")}</p>}
                    </details>
                  )}
                  <div className="mt-4 flex gap-2">
                    {o.saved ? <Badge tone="green">salva</Badge> : <Button size="sm" variant="outline" onClick={() => save(o)}>Salvar</Button>}
                    <Button size="sm" variant="ghost" onClick={() => { setEdit(o); setNote(o.note || ""); }}>Adicionar observação</Button>
                  </div>
                  {o.note && <p className="mt-2 rounded bg-white/[0.03] p-2 text-xs text-slate-300">📝 {o.note}</p>}
                </Card>
              ))}
            </div>
          )}
        </>
      ))}
      {tab === "salvas" && (saved.loading || !saved.data ? <Loading /> : saved.data.items.length === 0 ? <Empty title="Nenhuma oportunidade salva" /> : (
        <div className="space-y-3">
          {saved.data.items.map((s: any) => (
            <Card key={s.id} title={s.title} subtitle={`Salva em ${dt(s.created_at, true)}`} actions={<Button size="sm" variant="ghost" onClick={async () => { await api(`/api/opportunities/saved/${s.id}`, { method: "DELETE" }); saved.reload(); reload(); }}>Remover</Button>}>
              {s.evidence?.justification && <ul className="list-inside list-disc text-sm text-slate-300">{s.evidence.justification.map((j: string) => <li key={j}>{j}</li>)}</ul>}
              <p className="mt-2 text-sm text-slate-400">{s.note || "Sem observações."}</p>
            </Card>
          ))}
        </div>
      ))}
      {edit && (
        <Modal title="Observação pessoal" onClose={() => setEdit(null)}>
          <Textarea aria-label="Observação" value={note} onChange={(e) => setNote(e.target.value)} rows={5} placeholder="Ex.: testar ângulo de garantia; checar preço do concorrente" />
          <div className="mt-4 flex justify-end gap-2"><Button variant="ghost" onClick={() => setEdit(null)}>Cancelar</Button><Button onClick={async () => { await save(edit, note); setEdit(null); }}>Salvar</Button></div>
        </Modal>
      )}
    </>
  );
}

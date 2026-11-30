import React, { useRef, useState } from "react";
import { api, download } from "../lib/api";
import { navigate, toast, useApi, useRoute, useSession } from "../lib/store";
import { dt } from "../lib/format";
import { Badge, Button, Card, ErrorBox, Field, Loading, PageHeader, Select, Table, Tabs } from "../components/ui";

const DESC: Record<string, string> = {
  market: "Ofertas observadas com Trend Score e confiança.", country: "Atividade publicitária observada por país.", niche: "Nichos com mais sinais de atividade.",
  offers: "Detalhe das ofertas (domínios de destino).", creatives: "Promessas, provas sociais, CTAs, estruturas e grupos semelhantes.",
  campaigns: "Métricas completas por campanha.", financial: "Receita bruta, líquida, custos e lucro, com série diária.", history: "Novos anúncios por dia e registro de coletas.",
};

function Generate() {
  const { user } = useSession();
  const { data } = useApi<any>("/api/reports");
  const [days, setDays] = useState("30");
  const [busy, setBusy] = useState<string | null>(null);
  const gen = async (kind: string, format: string) => {
    setBusy(kind + format);
    try {
      const name = await download("/api/reports", { kind, format, params: { period_days: Number(days) } }, `relatorio.${format}`);
      toast("ok", `Relatório gerado: ${name}`);
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    } finally {
      setBusy(null);
    }
  };
  return (
    <>
      {user?.show_demo && <p className="mb-3 text-xs text-amber-200">Na demonstração, os relatórios saem marcados como DADOS FICTÍCIOS.</p>}
      <div className="mb-4 w-48"><Field label="Período"><Select value={days} onChange={(e) => setDays(e.target.value)}><option value="7">7 dias</option><option value="14">14 dias</option><option value="30">30 dias</option><option value="90">90 dias</option></Select></Field></div>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {data && Object.entries(data.kinds).map(([k, label]) => (
          <Card key={k} title={label as string} subtitle={DESC[k]}>
            <div className="flex gap-2"><Button size="sm" loading={busy === k + "pdf"} onClick={() => gen(k, "pdf")}>PDF</Button><Button size="sm" variant="outline" loading={busy === k + "csv"} onClick={() => gen(k, "csv")}>CSV</Button></div>
          </Card>
        ))}
      </div>
      {data?.history?.length > 0 && (
        <Card className="mt-4" title="Gerados recentemente">
          <ul className="text-sm text-slate-400">{data.history.slice(0, 10).map((h: any, i: number) => <li key={i}>{dt(h.created_at, true)} — {data.kinds[h.kind]} ({h.file_format.toUpperCase()})</li>)}</ul>
        </Card>
      )}
    </>
  );
}

function Import() {
  const { data, error, loading, reload } = useApi<any>("/api/imports");
  const [kind, setKind] = useState("orders");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<any>(null);
  const file = useRef<HTMLInputElement>(null);
  const send = async () => {
    const f = file.current?.files?.[0];
    if (!f) return toast("error", "Escolha um arquivo CSV.");
    setBusy(true);
    setResult(null);
    try {
      const r = await api(`/api/import/${kind}?filename=${encodeURIComponent(f.name)}`, { method: "POST", raw: await f.arrayBuffer(), headers: { "Content-Type": "text/csv" } });
      setResult(r);
      toast(r.rows_rejected ? "info" : "ok", `${r.rows_ok} linhas importadas, ${r.rows_duplicated} duplicadas ignoradas, ${r.rows_rejected} rejeitadas.`);
      reload();
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    } finally {
      setBusy(false);
    }
  };
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const spec = data.specs[kind];
  return (
    <div className="grid gap-4 xl:grid-cols-5">
      <Card className="xl:col-span-2" title="Importar CSV" subtitle="Colunas, datas, valores e duplicidades são validados. A origem do arquivo fica registrada.">
        <div className="space-y-3">
          <Field label="Tipo de dado"><Select value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(data.specs).map(([k, s]: any) => <option key={k} value={k}>{s.label}</option>)}</Select></Field>
          <p className="text-xs text-slate-400"><b>Obrigatórias:</b> {spec.required.join(", ")}<br /><b>Opcionais:</b> {spec.optional.join(", ")}</p>
          <button className="text-xs text-cyan-300" onClick={() => download(`/api/import/template/${kind}`, null, `modelo-${kind}.csv`)}>Baixar modelo de planilha</button>
          <Field label="Arquivo (.csv, separador vírgula ou ponto e vírgula)"><input ref={file} type="file" accept=".csv,text/csv" className="block w-full text-sm text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-white/10 file:px-3 file:py-2 file:text-slate-100" /></Field>
          <Button loading={busy} onClick={send}>Importar</Button>
        </div>
        {result && (
          <div className="mt-4 rounded-lg border border-white/10 p-3 text-sm">
            <p>{result.rows_total} linhas · <span className="text-emerald-300">{result.rows_ok} importadas</span> · {result.rows_duplicated} duplicadas · <span className="text-rose-300">{result.rows_rejected} rejeitadas</span></p>
            {result.warning && <p className="mt-1 text-xs text-amber-200">{result.warning}</p>}
            {result.errors.length > 0 && <ul className="mt-2 max-h-40 overflow-auto text-xs text-rose-200/80">{result.errors.map((e: any, i: number) => <li key={i}>Linha {e.line}: {e.error}</li>)}</ul>}
          </div>
        )}
      </Card>
      <Card className="xl:col-span-3" title="Histórico de importações">
        {data.items.length === 0 ? <p className="text-sm text-slate-400">Nenhuma importação.</p> : (
          <Table head={["Data", "Arquivo", "Tipo", "Linhas", "OK", "Duplicadas", "Rejeitadas"]}>
            {data.items.map((i: any) => <tr key={i.id}><td className="px-3 py-2 text-xs">{dt(i.created_at, true)}</td><td className="px-3 py-2 text-xs">{i.filename}</td><td className="px-3 py-2 text-xs">{data.specs[i.kind]?.label}</td>
              <td className="px-3 py-2">{i.rows_total}</td><td className="px-3 py-2 text-emerald-300">{i.rows_ok}</td><td className="px-3 py-2">{i.rows_duplicated}</td><td className="px-3 py-2">{i.rows_rejected ? <Badge tone="red">{i.rows_rejected}</Badge> : 0}</td></tr>)}
          </Table>
        )}
      </Card>
    </div>
  );
}

export function Reports() {
  const { query } = useRoute();
  const tab = query.tab || "gerar";
  return (
    <>
      <PageHeader title="Relatórios" desc="Relatórios automáticos com fonte, período e data de geração. Exportação em PDF e CSV." />
      <div className="mb-4"><Tabs value={tab} onChange={(t) => navigate("/relatorios", { tab: t })} tabs={[{ id: "gerar", label: "Gerar relatório" }, { id: "importar", label: "Importar dados" }]} /></div>
      {tab === "gerar" ? <Generate /> : <Import />}
    </>
  );
}

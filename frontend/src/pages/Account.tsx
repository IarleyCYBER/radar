import React, { useState } from "react";
import { api, download, setToken } from "../lib/api";
import { navigate, toast, useApi, useRoute, useSession } from "../lib/store";
import { ago, brl, dt } from "../lib/format";
import { Badge, Button, Card, Empty, ErrorBox, Field, Input, Loading, Modal, PageHeader, Select, Stat, Table } from "../components/ui";

const STATUS: Record<string, [string, any]> = {
  trialing: ["Teste gratuito", "cyan"], active: ["Ativa", "green"], past_due: ["Pagamento pendente", "amber"], canceled: ["Cancelada", "slate"],
  expired: ["Teste encerrado", "slate"], unpaid: ["Não paga", "red"], incomplete: ["Aguardando pagamento", "amber"],
};

export function Subscription() {
  const { query } = useRoute();
  const { refresh } = useSession();
  const { data, error, loading, reload } = useApi<any>(`/api/subscription?r=${query.checkout || ""}`);
  const [busy, setBusy] = useState(false);
  const [confirmCancel, setConfirmCancel] = useState(false);
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (loading || !data) return <Loading />;
  const s = data.subscription, p = data.plan;
  const checkout = async () => {
    setBusy(true);
    try {
      const r = await api("/api/subscription/checkout", { method: "POST" });
      if (r.sandbox) navigate("/sandbox-checkout", { session: r.session });
      else location.href = r.url;
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    } finally {
      setBusy(false);
    }
  };
  const cancel = async () => {
    setBusy(true);
    try {
      await api("/api/subscription/cancel", { method: "POST" });
      toast("ok", s.status === "trialing" ? "Cancelado. Você mantém o acesso até o fim do teste e nada será cobrado." : "Cancelado. O acesso segue até o fim do período pago.");
      setConfirmCancel(false);
      reload();
      refresh();
    } catch (e: any) {
      toast("error", e.message, e.howToFix);
    } finally {
      setBusy(false);
    }
  };
  const canSubscribe = (s.status === "trialing" && (!s.billing_authorized || s.cancel_at_period_end)) || ["expired", "canceled", "unpaid", "incomplete"].includes(s.status) || (s.status === "active" && s.cancel_at_period_end);
  const canCancel = ["trialing", "active", "past_due"].includes(s.status) && !s.cancel_at_period_end;
  return (
    <>
      <PageHeader title="Minha assinatura" desc="Plano, teste gratuito, próxima cobrança e histórico — sem letras miúdas." />
      {query.checkout === "ok" && <p className="mb-4 rounded-lg border border-emerald-400/20 bg-emerald-500/5 p-3 text-sm text-emerald-200">Checkout concluído. A confirmação do provedor pode levar alguns segundos.</p>}
      {!data.access.has_access && <p className="mb-4 rounded-lg border border-amber-400/20 bg-amber-500/5 p-3 text-sm text-amber-100">{data.access.message} Para voltar a usar a plataforma, contrate o ZEUS RADAR PRO.</p>}
      <div className="grid gap-4 xl:grid-cols-3">
        <Card className="xl:col-span-2" title={p.name} actions={<Badge tone={STATUS[s.status]?.[1]}>{STATUS[s.status]?.[0] || s.status}{s.is_test ? " · TESTE" : ""}</Badge>}>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label="Valor" value={`${brl(p.price_cents)}/mês`} hint="Renovação mensal" />
            {s.status === "trialing" ? <Stat label="Dias restantes do teste" value={s.trial_days_left} hint={`Início ${dt(s.trial_start)} · fim ${dt(s.trial_end, true)}`} /> : <Stat label="Período atual até" value={dt(s.current_period_end)} />}
            <Stat label="Próxima cobrança" value={s.next_charge_at ? dt(s.next_charge_at) : "nenhuma"} hint={s.next_charge_at ? brl(s.next_charge_cents) : s.status === "trialing" ? "Sem autorização de pagamento, nada será cobrado." : undefined} />
          </div>
          <div className="mt-5 space-y-2 text-sm text-slate-300">
            <p><b>Forma de pagamento:</b> {s.payment_method ? `${s.payment_method.brand} final ${s.payment_method.last4}` : "não cadastrada"}</p>
            {s.cancel_at_period_end && <p className="text-amber-200">Cancelamento agendado em {dt(s.canceled_at)}. Acesso até {dt(s.status === "trialing" ? s.trial_end : s.current_period_end)}, sem novas cobranças.</p>}
            {s.status === "trialing" && s.billing_authorized && !s.cancel_at_period_end && <p className="text-emerald-200">Você autorizou a cobrança. A primeira cobrança de {brl(p.price_cents)} acontece em {dt(s.trial_end)}.</p>}
          </div>
          <div className="mt-6 flex flex-wrap gap-3">
            {canSubscribe && (data.checkout_available ? <Button loading={busy} onClick={checkout}>{s.status === "trialing" ? `Contratar agora (cobrança só em ${dt(s.trial_end)})` : `Assinar por ${brl(p.price_cents)}/mês`}</Button>
              : <p className="text-sm text-amber-200">Pagamentos ainda não configurados neste servidor. Fale com o suporte.</p>)}
            {canCancel && <Button variant="outline" onClick={() => setConfirmCancel(true)}>Cancelar assinatura</Button>}
          </div>
          {data.checkout_is_sandbox && <p className="mt-3 text-xs text-amber-200/80">Ambiente de testes: o checkout usa o SANDBOX local. Nenhum pagamento real é processado.</p>}
        </Card>
        <Card title="Como funciona">
          <ol className="list-inside list-decimal space-y-2 text-sm text-slate-300">
            <li>7 dias grátis, com todas as funções, sem cartão.</li>
            <li>Avisamos por e-mail 2 dias antes do fim do teste.</li>
            <li>Se quiser continuar, você contrata e autoriza a cobrança recorrente no checkout seguro do Mercado Pago, com os meios de pagamento habilitados para assinaturas.</li>
            <li>Cobrança mensal de {brl(p.price_cents)}. Cancele quando quiser, em um clique.</li>
          </ol>
          <p className="mt-3 text-xs text-slate-500">O ZEUS RADAR nunca armazena o número do seu cartão.</p>
        </Card>
      </div>
      <Card className="mt-4" title="Histórico de pagamentos">
        {data.payments.length === 0 ? <p className="text-sm text-slate-400">Nenhum pagamento até agora.</p> : (
          <Table head={["Data", "Valor", "Status", "Período", "Provedor"]}>
            {data.payments.map((x: any) => <tr key={x.id}><td className="px-3 py-2">{dt(x.paid_at || x.created_at, true)}</td><td className="px-3 py-2">{brl(x.amount_cents)}</td>
              <td className="px-3 py-2"><Badge tone={x.status === "paid" ? "green" : x.status === "failed" ? "red" : "slate"}>{x.status === "paid" ? "pago" : x.status === "failed" ? "falhou" : x.status}</Badge>{x.is_test ? <Badge tone="amber">TESTE</Badge> : null}</td>
              <td className="px-3 py-2 text-xs">{x.period_start ? `${dt(x.period_start)} – ${dt(x.period_end)}` : "—"}</td><td className="px-3 py-2 text-xs">{x.provider}</td></tr>)}
          </Table>
        )}
      </Card>
      {confirmCancel && (
        <Modal title="Cancelar assinatura?" onClose={() => setConfirmCancel(false)}>
          <p className="text-sm text-slate-300">{s.status === "trialing" ? `Você continua com acesso até ${dt(s.trial_end, true)} e nada será cobrado.` : `Você continua com acesso até ${dt(s.current_period_end)} e não haverá novas cobranças.`}</p>
          <div className="mt-5 flex justify-end gap-2"><Button variant="ghost" onClick={() => setConfirmCancel(false)}>Manter</Button><Button variant="danger" loading={busy} onClick={cancel}>Confirmar cancelamento</Button></div>
        </Modal>
      )}
    </>
  );
}

export function SandboxCheckout() {
  const { query } = useRoute();
  const { refresh } = useSession();
  const [busy, setBusy] = useState(false);
  const go = async (outcome: string) => {
    setBusy(true);
    try {
      await api("/api/subscription/sandbox/confirm", { body: { session: query.session, outcome, card_last4: "4242" } });
      await refresh();
      navigate("/assinatura", { checkout: outcome === "authorize" ? "ok" : "cancelado" });
    } catch (e: any) {
      toast("error", e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mx-auto max-w-md">
      <Card title="Checkout SANDBOX (ambiente de testes)">
        <p className="rounded-lg bg-amber-400 p-2 text-center text-xs font-bold text-amber-950">AMBIENTE DE TESTES — NENHUM PAGAMENTO REAL</p>
        <p className="mt-4 text-sm text-slate-300">Simula o checkout do provedor. Em produção, esta etapa acontece na página segura do Mercado Pago.</p>
        <p className="mt-2 text-sm text-slate-300">Cartão de teste: <b>Visa final 4242</b></p>
        <div className="mt-5 flex gap-2"><Button loading={busy} onClick={() => go("authorize")}>Autorizar assinatura de teste</Button><Button variant="ghost" onClick={() => go("decline")}>Desistir</Button></div>
      </Card>
    </div>
  );
}

export function Alerts() {
  const { user } = useSession();
  const { data, error, loading, reload } = useApi<any>("/api/alerts", [user?.show_demo]);
  const [busy, setBusy] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  return (
    <>
      <PageHeader title="Alertas" desc="Cada alerta mostra a razão e os dados que o originaram." actions={<Button variant="outline" loading={busy} onClick={async () => { setBusy(true); const r = await api("/api/alerts/evaluate", { method: "POST" }); toast("info", `${r.created} novo(s) alerta(s).`); setBusy(false); reload(); }}>Verificar agora</Button>} />
      <div className="grid gap-4 xl:grid-cols-3">
        <div className="space-y-3 xl:col-span-2">
          {data.items.length === 0 ? <Empty title="Nenhum alerta">As regras são avaliadas diariamente e quando você clica em "Verificar agora".</Empty> : data.items.map((a: any) => (
            <Card key={a.id} className={a.read_at ? "opacity-70" : ""}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2"><Badge tone={a.severity === "critical" ? "red" : a.severity === "warning" ? "amber" : "cyan"}>{a.severity}</Badge><span className="text-xs text-slate-500">{ago(a.created_at)}</span></div>
                  <h3 className="mt-1.5 text-sm font-semibold text-slate-100">{a.title}</h3>
                  <p className="text-sm text-slate-300">{a.reason}</p>
                </div>
                {!a.read_at && <Button size="sm" variant="ghost" onClick={async () => { await api(`/api/alerts/${a.id}/read`, { method: "POST" }); reload(); }}>Marcar como lido</Button>}
              </div>
              <details className="mt-2 text-xs"><summary className="cursor-pointer text-cyan-300">Dados que originaram o alerta</summary><pre className="mt-2 max-h-64 overflow-auto rounded bg-slate-950 p-2 text-[11px] text-slate-400">{JSON.stringify(a.evidence, null, 2)}</pre></details>
            </Card>
          ))}
        </div>
        <Card title="Regras de alerta">
          <ul className="space-y-3">{data.rules.map((r: any) => <RuleRow key={r.id} r={r} onSaved={reload} adv={user?.ui_mode === "advanced"} />)}</ul>
        </Card>
      </div>
    </>
  );
}

function RuleRow({ r, onSaved, adv }: { r: any; onSaved: () => void; adv: boolean }) {
  const [p, setP] = useState<Record<string, any>>(r.params);
  const save = async (active: boolean) => {
    try { await api(`/api/alerts/rules/${r.id}`, { method: "PUT", body: { active, params: Object.fromEntries(Object.entries(p).map(([k, v]) => [k, Number(v)])) } }); toast("ok", "Regra salva."); onSaved(); }
    catch (e: any) { toast("error", e.message); }
  };
  return (
    <li className="rounded-lg border border-white/5 p-3 text-sm">
      <label className="flex items-center justify-between gap-2"><span className="text-slate-200">{r.label} <span className="text-[11px] text-slate-500">({r.scope === "own" ? "minhas campanhas" : "mercado"})</span></span>
        <input type="checkbox" className="accent-cyan-400" checked={!!r.active} onChange={(e) => save(e.target.checked)} aria-label={`Ativar ${r.label}`} /></label>
      {adv && Object.keys(p).length > 0 && (
        <div className="mt-2 grid grid-cols-2 gap-2">
          {Object.entries(p).map(([k, v]) => <label key={k} className="text-[11px] text-slate-400">{k}<Input className="mt-1 h-8" type="number" value={v} onChange={(e) => setP({ ...p, [k]: e.target.value })} /></label>)}
          <Button size="sm" variant="outline" className="col-span-2" onClick={() => save(!!r.active)}>Salvar limites</Button>
        </div>
      )}
    </li>
  );
}

export function Settings() {
  const { user, updatePrefs, logout } = useSession();
  const [pw, setPw] = useState({ current: "", next: "" });
  const [del, setDel] = useState(false);
  const [delF, setDelF] = useState({ password: "", confirm: "" });
  if (!user) return null;
  return (
    <>
      <PageHeader title="Configurações" />
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Preferências">
          <div className="space-y-3">
            <Field label="Nome"><Input defaultValue={user.name} onBlur={(e) => e.target.value !== user.name && updatePrefs({ name: e.target.value }).then(() => toast("ok", "Nome atualizado."))} /></Field>
            <Field label="Idioma"><Select value={user.locale} onChange={(e) => updatePrefs({ locale: e.target.value })}><option value="pt-BR">Português (Brasil)</option><option value="en">English (parcial)</option><option value="es">Español (parcial)</option></Select></Field>
            <Field label="Modo de uso"><Select value={user.ui_mode} onChange={(e) => updatePrefs({ ui_mode: e.target.value as any })}><option value="simple">Simples (recomendado para começar)</option><option value="advanced">Avançado</option></Select></Field>
            <label className="flex items-center gap-2 text-sm text-slate-300"><input type="checkbox" className="accent-cyan-400" checked={user.show_demo} onChange={(e) => updatePrefs({ show_demo: e.target.checked })} /> Mostrar dados FICTÍCIOS de demonstração (separados dos reais)</label>
            <Button variant="ghost" size="sm" onClick={() => updatePrefs({ onboarding_done: false })}>Rever tutorial</Button>
          </div>
        </Card>
        <Card title="Segurança">
          <form className="space-y-3" onSubmit={async (e) => { e.preventDefault(); try { const r = await api("/api/me/password", { body: { current_password: pw.current, new_password: pw.next } }); setToken(r.token); toast("ok", "Senha alterada. Outras sessões foram encerradas."); setPw({ current: "", next: "" }); } catch (er: any) { toast("error", er.message); } }}>
            <Field label="Senha atual"><Input type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
            <Field label="Nova senha"><Input type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
            <Button type="submit" variant="outline">Alterar senha</Button>
          </form>
          <Button variant="ghost" size="sm" className="mt-3" onClick={async () => { await api("/api/auth/logout-all", { method: "POST" }); logout(); }}>Sair de todos os dispositivos</Button>
        </Card>
        <Card title="Privacidade e dados (LGPD)">
          <p className="text-sm text-slate-300">Você pode baixar todos os seus dados ou excluir sua conta a qualquer momento. Seus dados de campanhas e vendas nunca são compartilhados sem autorização.</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button variant="outline" onClick={() => download("/api/me/export", null, "meus-dados-adradar.json")}>Exportar meus dados</Button>
            <Button variant="danger" onClick={() => setDel(true)}>Excluir minha conta</Button>
          </div>
          <p className="mt-3 text-xs text-slate-500"><a href="#/privacidade" className="underline">Política de Privacidade</a> · <a href="#/termos" className="underline">Termos de Uso</a></p>
        </Card>
      </div>
      {del && (
        <Modal title="Excluir conta definitivamente" onClose={() => setDel(false)}>
          <p className="text-sm text-slate-300">Remove campanhas, vendas, rastreamento, credenciais, monitores, alertas e relatórios. Registros de pagamento da assinatura são mantidos de forma anônima por obrigação fiscal. A assinatura é cancelada.</p>
          <div className="mt-4 space-y-3">
            <Field label="Senha atual"><Input type="password" value={delF.password} onChange={(e) => setDelF({ ...delF, password: e.target.value })} /></Field>
            <Field label='Digite "EXCLUIR" para confirmar'><Input value={delF.confirm} onChange={(e) => setDelF({ ...delF, confirm: e.target.value })} /></Field>
          </div>
          <div className="mt-5 flex justify-end gap-2"><Button variant="ghost" onClick={() => setDel(false)}>Cancelar</Button>
            <Button variant="danger" onClick={async () => { try { await api("/api/me/delete", { body: delF }); toast("ok", "Conta excluída."); logout(); } catch (e: any) { toast("error", e.message, e.howToFix); } }}>Excluir</Button></div>
        </Modal>
      )}
    </>
  );
}

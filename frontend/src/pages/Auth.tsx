import React, { useState } from "react";
import { api, ApiError } from "../lib/api";
import { navigate, toast, useRoute, useSession } from "../lib/store";
import { Button, ErrorBox, Field, Input } from "../components/ui";

function Shell({ title, sub, children }: { title: string; sub?: string; children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen bg-ink lg:grid-cols-[1fr_minmax(420px,520px)]">
      <div className="relative hidden overflow-hidden lg:block">
        <img src="zeus-hero.jpg" alt="" className="absolute inset-0 h-full w-full object-cover object-top opacity-80" />
        <div className="absolute inset-0 bg-gradient-to-r from-transparent via-ink/30 to-ink" />
        <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-ink via-ink/70 to-transparent p-10">
          <p className="text-3xl font-extrabold tracking-[0.14em] text-white">ZEUS RADAR <span className="text-amber-300">INTELIGENTE</span></p>
          <p className="mt-2 max-w-md text-sm text-slate-300">Inteligência de mercado, anúncios, ofertas, tendências e performance de tráfego pago — com dados verificáveis.</p>
        </div>
      </div>
      <div className="grid place-items-center bg-[radial-gradient(ellipse_at_top,rgba(34,211,238,0.10),transparent_60%)] px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-8 flex flex-col items-center text-center">
          <img src="icon.svg" alt="" className="mb-3 h-14 w-14" />
          <p className="text-xl font-extrabold tracking-[0.12em] text-white">ZEUS RADAR <span className="text-amber-300">INTELIGENTE</span></p>
          <p className="mt-1 text-xs text-slate-400">Inteligência de mercado e de performance, com dados verificáveis.</p>
        </div>
        <div className="rounded-2xl border border-white/10 bg-panel p-7 shadow-2xl">
          <h1 className="text-lg font-semibold text-white">{title}</h1>
          {sub && <p className="mt-1 text-sm text-slate-400">{sub}</p>}
          <div className="mt-6">{children}</div>
        </div>
      </div>
      </div>
    </div>
  );
}

export function Login() {
  const { login } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api("/api/auth/login", { body: { email, password } });
      login(r.token, r.user);
      navigate("/");
    } catch (e: any) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell title="Entrar" sub="Acesse sua conta do ZEUS RADAR.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="E-mail"><Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
        <Field label="Senha"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy} className="w-full">Entrar</Button>
        <div className="flex justify-between text-sm">
          <a href="#/esqueci-senha" className="text-slate-400 hover:text-white">Esqueci minha senha</a>
          <a href="#/cadastro" className="font-medium text-cyan-300 hover:text-cyan-200">Criar conta grátis</a>
        </div>
      </form>
    </Shell>
  );
}

export function Signup() {
  const { login } = useSession();
  const [f, setF] = useState({ name: "", email: "", password: "", company: "", accept_terms: false, accept_privacy: false, marketing_consent: false });
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: any) => setF((x) => ({ ...x, [k]: v }));
  const fieldErr = (k: string) => err?.fields?.find((x) => x.field === k)?.message;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      const r = await api("/api/auth/signup", { body: { ...f, company: f.company || null } });
      login(r.token, r.user);
      toast("ok", "Conta criada! Seu teste de 7 dias começou.", "Nenhum cartão foi solicitado e nada será cobrado sem sua autorização.");
      navigate("/");
    } catch (e: any) {
      setErr(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Shell title="Teste o ZEUS RADAR PRO por 7 dias" sub="Sem cartão de crédito. Depois, R$ 69,90/mês somente se você contratar.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Seu nome" error={fieldErr("name")}><Input required autoComplete="name" value={f.name} onChange={(e) => set("name", e.target.value)} /></Field>
        <Field label="E-mail" error={fieldErr("email")}><Input type="email" required autoComplete="email" value={f.email} onChange={(e) => set("email", e.target.value)} /></Field>
        <Field label="Senha" hint="Mínimo de 8 caracteres, com letras e números."><Input type="password" required autoComplete="new-password" value={f.password} onChange={(e) => set("password", e.target.value)} /></Field>
        <Field label="Empresa (opcional)"><Input value={f.company} onChange={(e) => set("company", e.target.value)} /></Field>
        <div className="space-y-2 text-sm text-slate-300">
          <label className="flex gap-2.5"><input type="checkbox" className="mt-0.5 accent-cyan-400" checked={f.accept_terms} onChange={(e) => set("accept_terms", e.target.checked)} /> <span>Li e aceito os <a href="#/termos" target="_blank" className="text-cyan-300 underline">Termos de Uso</a>.</span></label>
          <label className="flex gap-2.5"><input type="checkbox" className="mt-0.5 accent-cyan-400" checked={f.accept_privacy} onChange={(e) => set("accept_privacy", e.target.checked)} /> <span>Li e aceito a <a href="#/privacidade" target="_blank" className="text-cyan-300 underline">Política de Privacidade</a> (LGPD).</span></label>
          <label className="flex gap-2.5 text-slate-400"><input type="checkbox" className="mt-0.5 accent-cyan-400" checked={f.marketing_consent} onChange={(e) => set("marketing_consent", e.target.checked)} /> <span>Quero receber novidades por e-mail (opcional).</span></label>
        </div>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy} className="w-full">Criar conta e começar o teste</Button>
        <p className="text-center text-sm text-slate-400">Já tem conta? <a href="#/entrar" className="text-cyan-300">Entrar</a></p>
      </form>
    </Shell>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Shell title="Recuperar senha" sub="Enviaremos um link válido por 1 hora.">
      {sent ? <p className="text-sm text-emerald-200">{sent}</p> : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault(); setBusy(true); setErr(null);
          try { setSent((await api("/api/auth/forgot", { body: { email } })).message); } catch (e: any) { setErr(e); } finally { setBusy(false); }
        }}>
          <Field label="E-mail"><Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></Field>
          <ErrorBox error={err} />
          <Button type="submit" loading={busy} className="w-full">Enviar link</Button>
        </form>
      )}
      <p className="mt-4 text-center text-sm"><a href="#/entrar" className="text-slate-400 hover:text-white">Voltar ao login</a></p>
    </Shell>
  );
}

export function Reset() {
  const { query } = useRoute();
  const [pw, setPw] = useState("");
  const [err, setErr] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Shell title="Criar nova senha">
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setErr(null);
        try { await api("/api/auth/reset", { body: { token: query.token, password: pw } }); toast("ok", "Senha alterada. Entre com a nova senha."); navigate("/entrar"); }
        catch (e: any) { setErr(e); } finally { setBusy(false); }
      }}>
        <Field label="Nova senha" hint="Mínimo de 8 caracteres, com letras e números."><Input type="password" required value={pw} onChange={(e) => setPw(e.target.value)} /></Field>
        <ErrorBox error={err} />
        <Button type="submit" loading={busy} className="w-full">Salvar nova senha</Button>
      </form>
    </Shell>
  );
}

export function Legal({ kind }: { kind: "termos" | "privacidade" }) {
  return (
    <Shell title={kind === "termos" ? "Termos de Uso" : "Política de Privacidade"}>
      <div className="prose-sm max-h-[60vh] space-y-3 overflow-auto text-sm leading-relaxed text-slate-300">
        {kind === "termos" ? (
          <>
            <p><b>1. Serviço.</b> O ZEUS RADAR PRO é uma assinatura mensal de R$ 69,90 com teste gratuito de 7 dias. A cobrança só ocorre após sua autorização expressa no checkout do provedor de pagamento.</p>
            <p><b>2. Cancelamento.</b> Você pode cancelar a qualquer momento em "Minha assinatura". Se cancelar durante o teste, mantém o acesso até o fim do teste e não há cobrança. Se cancelar um período pago, mantém o acesso até o fim do período.</p>
            <p><b>3. Dados de terceiros.</b> Informações de mercado vêm de fontes públicas e autorizadas, com as limitações exibidas na plataforma. O ZEUS RADAR não garante lucro, vendas ou resultados, e indicadores de tendência não representam desempenho financeiro de terceiros.</p>
            <p><b>4. Uso adequado.</b> É proibido usar a plataforma para copiar materiais protegidos por direitos autorais ou violar termos das plataformas de origem.</p>
            <p><b>5. Contato.</b> Dúvidas e solicitações: canal de suporte indicado no site do produto.</p>
          </>
        ) : (
          <>
            <p><b>Controlador.</b> Empresa responsável pelo ZEUS RADAR (dados cadastrais a preencher antes do lançamento — ver docs/LGPD.md).</p>
            <p><b>Dados tratados.</b> Cadastro (nome, e-mail), dados de assinatura (status, últimos 4 dígitos do cartão informados pelo provedor — nunca o número completo), dados de campanhas e vendas que você conectar, e dados de rastreamento pseudonimizados (IP e navegador armazenados apenas como hash).</p>
            <p><b>Finalidades e bases legais.</b> Execução do contrato (prestação do serviço), cumprimento de obrigação legal (registros fiscais de pagamento) e consentimento (comunicações de marketing, opcional).</p>
            <p><b>Compartilhamento.</b> Seus dados de campanhas e vendas nunca são compartilhados sem autorização. Operadores: provedor de pagamento e de infraestrutura.</p>
            <p><b>Retenção.</b> Dados de rastreamento: 13 meses. Pagamentos: 5 anos (obrigação fiscal), anonimizados após exclusão da conta.</p>
            <p><b>Seus direitos.</b> Em Configurações você pode exportar seus dados (JSON) e excluir sua conta a qualquer momento.</p>
          </>
        )}
      </div>
    </Shell>
  );
}

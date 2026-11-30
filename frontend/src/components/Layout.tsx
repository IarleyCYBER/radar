import React, { useState } from "react";
import { navigate, useRoute, useSession } from "../lib/store";
import { t, useLocale } from "../i18n";
import { Button, cx } from "./ui";
import { Onboarding } from "./Onboarding";

const NAV = [
  { path: "/", key: "nav.home", icon: "M3 11l9-7 9 7v9a1 1 0 01-1 1h-5v-6H9v6H4a1 1 0 01-1-1z" },
  { path: "/em-alta", key: "nav.trends", icon: "M3 17l6-6 4 4 8-8M15 7h6v6" },
  { path: "/criativos", key: "nav.creatives", icon: "M4 5h16v14H4zM4 15l4-4 4 4 3-3 5 5" },
  { path: "/campanhas", key: "nav.campaigns", icon: "M4 19V9m6 10V5m6 14v-7m4 7H2" },
  { path: "/oportunidades", key: "nav.opportunities", icon: "M12 3l2.6 5.6L20 9.3l-4 4 1 5.7-5-2.8-5 2.8 1-5.7-4-4 5.4-.7z" },
  { path: "/relatorios", key: "nav.reports", icon: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6" },
];

function Icon({ d }: { d: string }) {
  return <svg viewBox="0 0 24 24" className="h-[18px] w-[18px] shrink-0" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden><path d={d} /></svg>;
}

export function Layout({ children }: { children: React.ReactNode }) {
  useLocale();
  const { path } = useRoute();
  const { user, logout, updatePrefs, online } = useSession();
  const [q, setQ] = useState("");
  const [menu, setMenu] = useState(false);
  if (!user) return null;
  const active = (p: string) => (p === "/" ? path === "/" : path.startsWith(p));
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (q.trim().length >= 2) navigate("/busca", { q: q.trim() });
  };
  return (
    <div className="flex min-h-screen bg-ink text-slate-200">
      <a href="#conteudo" className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-[70] focus:rounded focus:bg-cyan-400 focus:px-3 focus:py-2 focus:text-slate-950">Pular para o conteúdo</a>
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-white/5 bg-[#0a0f1c] px-3 py-5 lg:flex">
        <a href="#/" className="mb-7 flex items-center gap-2.5 px-2">
          <img src="icon.svg" alt="" className="h-9 w-9" />
          <span className="leading-tight">
            <span className="block text-sm font-extrabold tracking-[0.12em] text-white">ZEUS RADAR</span>
            <span className="block text-[10px] font-semibold tracking-[0.28em] text-amber-300/90">INTELIGENTE</span>
          </span>
        </a>
        <nav aria-label="Navegação principal" className="space-y-0.5">
          {NAV.map((n) => (
            <a key={n.path} href={"#" + n.path} aria-current={active(n.path) ? "page" : undefined}
              className={cx("flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition", active(n.path) ? "bg-cyan-400/10 font-medium text-cyan-200" : "text-slate-400 hover:bg-white/[0.04] hover:text-slate-100")}>
              <Icon d={n.icon} />
              {t(n.key)}
            </a>
          ))}
        </nav>
        <div className="mt-auto space-y-1 border-t border-white/5 pt-4">
          <a href="#/assinatura" className={cx("block rounded-lg px-3 py-2 text-sm", active("/assinatura") ? "text-cyan-200" : "text-slate-400 hover:text-slate-100")}>{t("nav.subscription")}</a>
          <a href="#/configuracoes" className={cx("block rounded-lg px-3 py-2 text-sm", active("/configuracoes") ? "text-cyan-200" : "text-slate-400 hover:text-slate-100")}>{t("nav.settings")}</a>
          {user.role === "admin" && <a href="#/admin" className={cx("block rounded-lg px-3 py-2 text-sm", active("/admin") ? "text-cyan-200" : "text-slate-400 hover:text-slate-100")}>{t("nav.admin")}</a>}
          {user.is_owner && <a href="#/central" className={cx("block rounded-lg px-3 py-2 text-sm font-medium", active("/central") ? "text-amber-200" : "text-amber-300/80 hover:text-amber-200")}>⚡ Central do proprietário</a>}
          <div className="px-3 pt-2 text-xs text-slate-500">
            <p className="truncate text-slate-300">{user.name}</p>
            <p className="truncate">{user.email}</p>
            <button onClick={logout} className="mt-2 text-slate-400 underline-offset-2 hover:text-white hover:underline">{t("nav.logout")}</button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {!online && <div role="alert" className="bg-rose-600 px-4 py-1.5 text-center text-xs font-medium text-white">Sem conexão com a internet. O ZEUS RADAR precisa de conexão para atualizar dados; a tela mostra a última informação carregada.</div>}
        {user.show_demo && (
          <div role="note" className="flex items-center justify-center gap-3 bg-amber-400 px-4 py-1.5 text-center text-xs font-bold tracking-wide text-amber-950">
            {t("demo.banner")}
            <button onClick={() => updatePrefs({ show_demo: false })} className="rounded bg-amber-950/15 px-2 py-0.5 font-semibold hover:bg-amber-950/25">Sair da demonstração</button>
          </div>
        )}
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-white/5 bg-ink/85 px-4 py-3 backdrop-blur lg:px-8">
          <button className="rounded-lg p-2 text-slate-300 hover:bg-white/5 lg:hidden" aria-label="Abrir menu" onClick={() => setMenu(true)}>☰</button>
          <form onSubmit={submit} role="search" className="relative flex-1">
            <label htmlFor="nl-search" className="sr-only">Pesquisa em linguagem natural</label>
            <svg viewBox="0 0 24 24" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="11" cy="11" r="7" /><path d="M20 20l-3.5-3.5" /></svg>
            <input id="nl-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search.placeholder")}
              className="h-10 w-full max-w-2xl rounded-xl border border-white/10 bg-white/[0.03] pl-9 pr-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/50 focus:outline-none focus:ring-2 focus:ring-cyan-400/20" />
          </form>
          <a href="#/alertas" className="rounded-lg p-2 text-slate-400 hover:bg-white/5 hover:text-white" aria-label={t("nav.alerts")} title={t("nav.alerts")}>
            <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M6 8a6 6 0 1112 0c0 7 3 8 3 8H3s3-1 3-8M10 20a2 2 0 004 0" /></svg>
          </a>
          <div className="hidden items-center rounded-lg border border-white/10 p-0.5 text-xs sm:flex" role="group" aria-label="Modo de uso">
            {(["simple", "advanced"] as const).map((m) => (
              <button key={m} onClick={() => updatePrefs({ ui_mode: m })} aria-pressed={user.ui_mode === m}
                className={cx("rounded-md px-2.5 py-1.5", user.ui_mode === m ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200")}>{m === "simple" ? "Simples" : "Avançado"}</button>
            ))}
          </div>
          {!user.show_demo && <Button variant="outline" size="sm" onClick={() => updatePrefs({ show_demo: true })} title="Carrega dados fictícios, separados dos reais">Ver demonstração</Button>}
        </header>
        {menu && (
          <div className="fixed inset-0 z-50 bg-slate-950/80 lg:hidden" onClick={() => setMenu(false)}>
            <nav className="h-full w-64 space-y-1 bg-[#0a0f1c] p-4" onClick={(e) => e.stopPropagation()} aria-label="Navegação principal">
              {NAV.map((n) => <a key={n.path} href={"#" + n.path} onClick={() => setMenu(false)} className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm text-slate-200 hover:bg-white/5"><Icon d={n.icon} />{t(n.key)}</a>)}
              <hr className="border-white/10" />
              <a href="#/assinatura" onClick={() => setMenu(false)} className="block px-3 py-2 text-sm text-slate-400">{t("nav.subscription")}</a>
              <a href="#/configuracoes" onClick={() => setMenu(false)} className="block px-3 py-2 text-sm text-slate-400">{t("nav.settings")}</a>
              {user.role === "admin" && <a href="#/admin" onClick={() => setMenu(false)} className="block px-3 py-2 text-sm text-slate-400">{t("nav.admin")}</a>}
              <button onClick={logout} className="px-3 py-2 text-sm text-slate-400">{t("nav.logout")}</button>
            </nav>
          </div>
        )}
        <main id="conteudo" className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 lg:px-8 lg:py-8">{children}</main>
      </div>
      {!user.onboarding_done && <Onboarding />}
    </div>
  );
}

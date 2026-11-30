import React from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";
import { SessionProvider, navigate, useRoute, useSession } from "./lib/store";
import { Layout } from "./components/Layout";
import { Loading, Toasts } from "./components/ui";
import { Forgot, Legal, Login, Reset, Signup } from "./pages/Auth";
import { Home } from "./pages/Home";
import { SearchPage, TrendDetail, Trends } from "./pages/Trends";
import { Creatives } from "./pages/Creatives";
import { Campaigns } from "./pages/Campaigns";
import { Opportunities } from "./pages/Opportunities";
import { Reports } from "./pages/Reports";
import { Alerts, SandboxCheckout, Settings, Subscription } from "./pages/Account";
import { Admin } from "./pages/Admin";
import { OwnerConsole } from "./pages/OwnerConsole";

const PUBLIC = ["/entrar", "/cadastro", "/esqueci-senha", "/redefinir-senha", "/termos", "/privacidade"];
const FREE = ["/assinatura", "/sandbox-checkout", "/configuracoes"]; // acessíveis mesmo sem assinatura ativa

function Routes() {
  const { path } = useRoute();
  const { user, ready, access } = useSession();
  if (!ready) return <div className="grid min-h-screen place-items-center bg-ink"><Loading /></div>;
  if (path === "/termos") return <Legal kind="termos" />;
  if (path === "/privacidade") return <Legal kind="privacidade" />;
  if (!user) {
    if (path === "/cadastro") return <Signup />;
    if (path === "/esqueci-senha") return <Forgot />;
    if (path === "/redefinir-senha") return <Reset />;
    if (!PUBLIC.includes(path)) setTimeout(() => navigate("/entrar"));
    return <Login />;
  }
  if (PUBLIC.includes(path)) setTimeout(() => navigate("/"));
  if (access && !access.has_access && !FREE.includes(path)) setTimeout(() => navigate("/assinatura"));
  let page: React.ReactNode;
  const m = path.match(/^\/em-alta\/(offer|advertiser|niche|country)\/(.+)$/);
  if (m) page = <TrendDetail group={m[1]} id={decodeURIComponent(m[2])} />;
  else page = {
    "/": <Home />, "/em-alta": <Trends />, "/criativos": <Creatives />, "/campanhas": <Campaigns />, "/oportunidades": <Opportunities />, "/relatorios": <Reports />,
    "/busca": <SearchPage />, "/alertas": <Alerts />, "/assinatura": <Subscription />, "/sandbox-checkout": <SandboxCheckout />, "/configuracoes": <Settings />,
    "/admin": user.role === "admin" ? <Admin /> : <p className="text-sm text-slate-400">Área restrita a administradores.</p>,
    "/central": user.is_owner ? <OwnerConsole /> : undefined,
  }[path] ?? <p className="text-sm text-slate-400">Página não encontrada. <a className="text-cyan-300" href="#/">Voltar ao início</a></p>;
  return <Layout key={user.show_demo ? "demo" : "real"}>{page}</Layout>;
}

// No app desktop (Tauri), links externos com target=_blank são encaminhados ao navegador padrão pelo processo nativo.
if ((window as any).__TAURI_INTERNALS__) {
  document.addEventListener("click", (e) => {
    const a = (e.target as HTMLElement).closest?.("a[target=_blank]") as HTMLAnchorElement | null;
    if (a && /^https?:/.test(a.href)) {
      e.preventDefault();
      location.href = a.href;
    }
  });
}

createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <SessionProvider>
      <Routes />
      <Toasts />
    </SessionProvider>
  </React.StrictMode>,
);

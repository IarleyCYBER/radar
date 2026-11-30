// Internacionalização: pt-BR completo; en e es cobrem navegação e termos comuns (preparado para expansão).
import { useSyncExternalStore } from "react";

type Dict = Record<string, string>;

const ptBR: Dict = {
  "nav.home": "Início", "nav.trends": "O que está em alta", "nav.creatives": "Anúncios e criativos", "nav.campaigns": "Minhas campanhas",
  "nav.opportunities": "Oportunidades", "nav.reports": "Relatórios", "nav.subscription": "Minha assinatura", "nav.settings": "Configurações",
  "nav.admin": "Administração", "nav.alerts": "Alertas", "nav.logout": "Sair", "mode.simple": "Modo simples", "mode.advanced": "Modo avançado",
  "search.placeholder": "Pergunte: \"Quais ofertas estão em alta no Brasil?\"", "demo.banner": "DADOS FICTÍCIOS DE DEMONSTRAÇÃO — não representam o mercado nem resultados reais.",
  "insufficient": "AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL.", "loading": "Carregando…", "source": "Fonte", "updated": "Atualizado",
};
const en: Dict = {
  "nav.home": "Home", "nav.trends": "Trending", "nav.creatives": "Ads & creatives", "nav.campaigns": "My campaigns", "nav.opportunities": "Opportunities",
  "nav.reports": "Reports", "nav.subscription": "My subscription", "nav.settings": "Settings", "nav.admin": "Admin", "nav.alerts": "Alerts", "nav.logout": "Sign out",
  "mode.simple": "Simple mode", "mode.advanced": "Advanced mode", "search.placeholder": "Ask: \"Which offers are trending in Brazil?\"",
  "demo.banner": "FICTITIOUS DEMO DATA — not real market data or results.", "insufficient": "INSUFFICIENT SAMPLE FOR A RELIABLE CONCLUSION.", "loading": "Loading…",
  "source": "Source", "updated": "Updated",
};
const es: Dict = {
  "nav.home": "Inicio", "nav.trends": "En tendencia", "nav.creatives": "Anuncios y creativos", "nav.campaigns": "Mis campañas", "nav.opportunities": "Oportunidades",
  "nav.reports": "Informes", "nav.subscription": "Mi suscripción", "nav.settings": "Configuración", "nav.admin": "Administración", "nav.alerts": "Alertas", "nav.logout": "Salir",
  "mode.simple": "Modo simple", "mode.advanced": "Modo avanzado", "search.placeholder": "Pregunta: \"¿Qué ofertas son tendencia en Brasil?\"",
  "demo.banner": "DATOS FICTICIOS DE DEMOSTRACIÓN — no representan el mercado ni resultados reales.", "insufficient": "MUESTRA INSUFICIENTE PARA UNA CONCLUSIÓN CONFIABLE.",
  "loading": "Cargando…", "source": "Fuente", "updated": "Actualizado",
};
const dicts: Record<string, Dict> = { "pt-BR": ptBR, en, es };
let locale = "pt-BR";
const subs = new Set<() => void>();

export function setLocale(l: string) {
  locale = dicts[l] ? l : "pt-BR";
  document.documentElement.lang = locale;
  subs.forEach((s) => s());
}
export function t(key: string): string {
  return dicts[locale]?.[key] ?? ptBR[key] ?? key;
}
export function useLocale() {
  return useSyncExternalStore((cb) => (subs.add(cb), () => subs.delete(cb)), () => locale);
}

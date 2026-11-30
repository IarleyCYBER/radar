export const brl = (cents: number | null | undefined) =>
  cents === null || cents === undefined ? "—" : (cents / 100).toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export const num = (n: number | null | undefined, d = 0) =>
  n === null || n === undefined ? "—" : n.toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d });

export const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? "—" : `${(v * 100).toLocaleString("pt-BR", { maximumFractionDigits: d, minimumFractionDigits: d })}%`);

export const x = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${v.toLocaleString("pt-BR", { maximumFractionDigits: 2, minimumFractionDigits: 2 })}x`);

export const dt = (iso: string | null | undefined, withTime = false) => {
  if (!iso) return "—";
  const d = new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso);
  return withTime ? d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" }) : d.toLocaleDateString("pt-BR");
};

export const ago = (iso: string | null | undefined) => {
  if (!iso) return "nunca";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "agora";
  if (s < 3600) return `há ${Math.round(s / 60)} min`;
  if (s < 86400) return `há ${Math.round(s / 3600)} h`;
  return `há ${Math.round(s / 86400)} dias`;
};

export const COUNTRY: Record<string, string> = {
  BR: "Brasil", US: "Estados Unidos", PT: "Portugal", ES: "Espanha", MX: "México", AR: "Argentina", CO: "Colômbia", CL: "Chile", FR: "França",
  DE: "Alemanha", IT: "Itália", GB: "Reino Unido", CA: "Canadá", IE: "Irlanda", NL: "Países Baixos", PL: "Polônia", BE: "Bélgica", AT: "Áustria", SE: "Suécia", AU: "Austrália",
};

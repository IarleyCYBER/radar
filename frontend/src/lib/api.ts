// Cliente HTTP. No app desktop, a URL do backend vem da build (ADRADAR_API_URL); no navegador, mesma origem.
declare const __API_URL__: string;

export const API_BASE: string = (typeof __API_URL__ !== "undefined" && __API_URL__) || "";

export class ApiError extends Error {
  status: number;
  code: string;
  howToFix?: string | null;
  fields?: { field: string; message: string }[];
  constructor(status: number, code: string, message: string, howToFix?: string | null, fields?: any) {
    super(message);
    this.status = status;
    this.code = code;
    this.howToFix = howToFix;
    this.fields = fields;
  }
}

const TOKEN_KEY = "adradar.token";
let token: string | null = null;
try {
  token = localStorage.getItem(TOKEN_KEY);
} catch {
  token = null;
}

export function setToken(t: string | null) {
  token = t;
  try {
    if (t) localStorage.setItem(TOKEN_KEY, t);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* armazenamento indisponível: sessão só em memória */
  }
}
export const getToken = () => token;

type Listener = (e: ApiError) => void;
const listeners: Listener[] = [];
export const onApiError = (l: Listener) => listeners.push(l);

const inflight = new Map<string, Promise<any>>();
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export async function api<T = any>(path: string, opts: { method?: string; body?: any; raw?: BodyInit; headers?: Record<string, string> } = {}): Promise<T> {
  const method = opts.method || (opts.body !== undefined || opts.raw ? "POST" : "GET");
  if (method !== "GET") return request<T>(path, opts, method);
  // GET idêntico em andamento é reaproveitado (evita requisições duplicadas)
  const key = path + "|" + (token || "");
  const cur = inflight.get(key);
  if (cur) return cur;
  const p = request<T>(path, opts, method).finally(() => inflight.delete(key));
  inflight.set(key, p);
  return p;
}

async function request<T>(path: string, opts: { method?: string; body?: any; raw?: BodyInit; headers?: Record<string, string> }, method: string): Promise<T> {
  const headers: Record<string, string> = { ...(opts.headers || {}) };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  let body: BodyInit | undefined = opts.raw;
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  let res: Response;
  try {
    res = await fetch(API_BASE + path, { method, headers, body });
    // Retry controlado: só leituras (GET), no máximo 2 vezes, respeitando Retry-After (backoff exponencial, teto 8 s)
    for (let attempt = 0; method === "GET" && (res.status === 429 || res.status === 503) && attempt < 2; attempt++) {
      const ra = Number(res.headers.get("Retry-After"));
      const wait = Math.min(Number.isFinite(ra) && ra > 0 ? ra * 1000 : 1000 * 2 ** attempt, 8000);
      await sleep(wait);
      res = await fetch(API_BASE + path, { method, headers, body });
    }
  } catch {
    const e = new ApiError(0, "offline", "Sem conexão com o servidor do ZEUS RADAR.", "Verifique sua internet. O ZEUS RADAR precisa de conexão para buscar dados e validar a assinatura.");
    listeners.forEach((l) => l(e));
    throw e;
  }
  const ct = res.headers.get("content-type") || "";
  if (!res.ok) {
    let e: ApiError;
    if (ct.includes("json")) {
      const j = await res.json();
      const er = j.error || {};
      e = new ApiError(res.status, er.code || "error", er.message || "Erro inesperado.", er.how_to_fix, er.fields);
    } else e = new ApiError(res.status, "error", "Erro inesperado.");
    listeners.forEach((l) => l(e));
    throw e;
  }
  if (ct.includes("json")) return res.json();
  return (await res.blob()) as any;
}

export async function loadPrivateModule(path: string): Promise<any> {
  const res = await fetch(API_BASE + path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "not_found", "Página não encontrada.");
  const url = URL.createObjectURL(new Blob([await res.text()], { type: "text/javascript" }));
  try {
    return await import(/* @vite-ignore */ url);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export async function download(path: string, body: any, fallbackName: string) {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const res = await fetch(API_BASE + path, { method: body ? "POST" : "GET", headers, body: body ? JSON.stringify(body) : undefined });
  if (!res.ok) {
    const j = await res.json().catch(() => ({}));
    throw new ApiError(res.status, j?.error?.code || "error", j?.error?.message || "Falha ao gerar arquivo.", j?.error?.how_to_fix);
  }
  const cd = res.headers.get("content-disposition") || "";
  const name = /filename="([^"]+)"/.exec(cd)?.[1] || fallbackName;
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
  return name;
}

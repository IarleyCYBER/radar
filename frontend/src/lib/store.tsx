import React, { createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore } from "react";
import { api, ApiError, getToken, onApiError, setToken } from "./api";
import { setLocale } from "../i18n";

export type User = { id: string; org_id: string; email: string; name: string; role: string; locale: string; ui_mode: "simple" | "advanced"; onboarding_done: boolean; show_demo: boolean; is_owner?: boolean };
export type Access = { has_access: boolean; status: string; message: string };

// ---------- Router por hash (funciona no navegador e no Tauri) ----------
function readHash() {
  const h = location.hash.replace(/^#/, "") || "/";
  const [path, qs] = h.split("?");
  return { path: path || "/", query: Object.fromEntries(new URLSearchParams(qs || "")) as Record<string, string> };
}
let route = readHash();
const routeSubs = new Set<() => void>();
window.addEventListener("hashchange", () => {
  route = readHash();
  routeSubs.forEach((s) => s());
});
export function useRoute() {
  return useSyncExternalStore((cb) => (routeSubs.add(cb), () => routeSubs.delete(cb)), () => route);
}
export function navigate(path: string, query?: Record<string, any>) {
  const qs = query ? "?" + new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)])).toString() : "";
  location.hash = path + (qs === "?" ? "" : qs);
}

// ---------- Toasts ----------
export type Toast = { id: number; kind: "ok" | "error" | "info"; text: string; hint?: string | null };
let toasts: Toast[] = [];
const toastSubs = new Set<() => void>();
export function toast(kind: Toast["kind"], text: string, hint?: string | null) {
  const t = { id: Date.now() + Math.random(), kind, text, hint };
  toasts = [...toasts, t];
  toastSubs.forEach((s) => s());
  setTimeout(() => {
    toasts = toasts.filter((x) => x.id !== t.id);
    toastSubs.forEach((s) => s());
  }, kind === "error" ? 9000 : 4500);
}
export function useToasts() {
  return useSyncExternalStore((cb) => (toastSubs.add(cb), () => toastSubs.delete(cb)), () => toasts);
}

// ---------- Sessão ----------
type Session = {
  user: User | null;
  access: Access | null;
  ready: boolean;
  online: boolean;
  login: (token: string, user: User) => void;
  logout: () => void;
  refresh: () => Promise<void>;
  updatePrefs: (p: Partial<User>) => Promise<void>;
};
const Ctx = createContext<Session>(null as any);
export const useSession = () => useContext(Ctx);

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [access, setAccess] = useState<Access | null>(null);
  const [ready, setReady] = useState(false);
  const [online, setOnline] = useState(navigator.onLine);

  const refresh = useCallback(async () => {
    if (!getToken()) {
      setUser(null);
      setReady(true);
      return;
    }
    try {
      const r = await api("/api/me");
      setUser(r.user);
      setAccess(r.access);
      setLocale(r.user.locale);
      setOnline(true);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setToken(null);
        setUser(null);
      }
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    refresh();
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    onApiError((e) => {
      if (e.status === 0) setOnline(false);
      if (e.status === 401 && getToken()) {
        setToken(null);
        setUser(null);
        navigate("/entrar");
      }
      if (e.status === 402) {
        setAccess((a) => (a ? { ...a, has_access: false, message: e.message } : { has_access: false, status: "expired", message: e.message }));
        navigate("/assinatura");
      }
    });
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, [refresh]);

  const login = (t: string, u: User) => {
    setToken(t);
    setUser(u);
    setLocale(u.locale);
    refresh();
  };
  const logout = () => {
    setToken(null);
    setUser(null);
    navigate("/entrar");
  };
  const updatePrefs = async (p: Partial<User>) => {
    if (p.show_demo) toast("info", "Preparando a demonstração com dados fictícios…", "Leva alguns segundos na primeira vez.");
    const r = await api("/api/me/preferences", { method: "PATCH", body: p });
    setUser(r.user);
    if (p.locale) setLocale(p.locale);
  };
  return <Ctx.Provider value={{ user, access, ready, online, login, logout, refresh, updatePrefs }}>{children}</Ctx.Provider>;
}

// ---------- Busca de dados ----------
export function useApi<T = any>(path: string | null, deps: any[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(!!path);
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    setLoading(true);
    setError(null);
    api<T>(path)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setError(e))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [path, n, ...deps]);
  return { data, error, loading, reload: () => setN((x) => x + 1), setData };
}

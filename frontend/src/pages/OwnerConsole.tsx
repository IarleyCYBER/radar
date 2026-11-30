// Carrega a interface privada do proprietário. O código dela NÃO faz parte deste pacote:
// é entregue pelo backend somente após verificar que o usuário autenticado é o proprietário.
import React, { useEffect, useRef, useState } from "react";
import { API_BASE, getToken, loadPrivateModule } from "../lib/api";
import { Loading } from "../components/ui";

export function OwnerConsole() {
  const el = useRef<HTMLDivElement>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let unmount: (() => void) | undefined;
    loadPrivateModule("/api/owner/console/app.js")
      .then((m) => { if (el.current) unmount = m.mount(el.current, { token: getToken() || "", apiBase: API_BASE }); })
      .catch(() => setErr("Página não encontrada."));
    return () => unmount?.();
  }, []);
  if (err) return <p className="text-sm text-slate-400">{err}</p>;
  return <div ref={el}><Loading label="Carregando…" /></div>;
}

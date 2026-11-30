import React, { useState } from "react";
import { useSession } from "../lib/store";
import { Button } from "./ui";

const STEPS = [
  { t: "Bem-vindo ao ZEUS RADAR", d: "Aqui você descobre ofertas em crescimento e acompanha o lucro real das suas campanhas — tudo com fonte e data de cada informação. Seu teste gratuito de 7 dias já começou, sem cartão." },
  { t: "Pergunte em português", d: "Use a barra de pesquisa no topo: \"Quais ofertas estão em alta no Brasil?\" ou \"Qual campanha está dando lucro?\". O sistema transforma a pergunta em filtros e mostra as evidências." },
  { t: "Dados verdadeiros, sempre", d: "Nada é inventado. Quando não há dados suficientes, você verá \"AMOSTRA INSUFICIENTE PARA UMA CONCLUSÃO CONFIÁVEL\". Clique em qualquer nota (Trend, Confiança, Performance) para ver como foi calculada." },
  { t: "Conecte quando quiser", d: "Em \"Minhas campanhas\" você conecta a Meta Ads, seu checkout (Hotmart, Kiwify…) ou importa um CSV. Não é obrigatório: dá para explorar a demonstração com dados fictícios, claramente marcados." },
  { t: "Simples ou avançado", d: "O modo simples mostra o essencial. O modo avançado (botão no topo) libera métricas, filtros e configurações detalhadas." },
];

export function Onboarding() {
  const { updatePrefs } = useSession();
  const [i, setI] = useState(0);
  const [busy, setBusy] = useState(false);
  const done = async (demo?: boolean) => { setBusy(true); try { await updatePrefs({ onboarding_done: true, ...(demo ? { show_demo: true } : {}) }); } finally { setBusy(false); } };
  const s = STEPS[i];
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/80 p-4 backdrop-blur-sm">
      <div role="dialog" aria-modal="true" aria-labelledby="onb-t" className="w-full max-w-md rounded-2xl border border-white/10 bg-slate-900 p-6 shadow-2xl">
        <p className="text-xs font-medium text-cyan-300">Passo {i + 1} de {STEPS.length}</p>
        <h2 id="onb-t" className="mt-2 text-lg font-semibold text-white">{s.t}</h2>
        <p className="mt-2 text-sm leading-relaxed text-slate-300">{s.d}</p>
        <div className="mt-5 flex gap-1.5">{STEPS.map((_, k) => <span key={k} className={`h-1 flex-1 rounded ${k <= i ? "bg-cyan-400" : "bg-white/10"}`} />)}</div>
        <div className="mt-6 flex items-center justify-between">
          <button onClick={() => done()} className="text-sm text-slate-400 hover:text-white">Pular tutorial</button>
          <div className="flex gap-2">
            {i > 0 && <Button variant="ghost" onClick={() => setI(i - 1)}>Voltar</Button>}
            {i < STEPS.length - 1 ? <Button onClick={() => setI(i + 1)}>Próximo</Button> : (
              <>
                <Button variant="outline" loading={busy} onClick={() => done(true)}>Ver demonstração</Button>
                <Button onClick={() => done()}>Começar</Button>
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

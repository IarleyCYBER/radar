import React, { useEffect, useId, useRef, useState } from "react";
import { ApiError } from "../lib/api";
import { useToasts } from "../lib/store";
import { t } from "../i18n";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Card({ title, subtitle, actions, children, className, info }: { title?: React.ReactNode; subtitle?: React.ReactNode; actions?: React.ReactNode; children?: React.ReactNode; className?: string; info?: string }) {
  return (
    <section className={cx("rounded-2xl border border-white/5 bg-panel p-5 shadow-[0_1px_0_0_rgba(255,255,255,0.03)_inset]", className)}>
      {(title || actions) && (
        <header className="mb-4 flex items-start justify-between gap-3">
          <div>
            {title && (
              <h2 className="flex items-center gap-2 text-[15px] font-semibold text-slate-100">
                {title}
                {info && <InfoTip text={info} />}
              </h2>
            )}
            {subtitle && <p className="mt-0.5 text-xs text-slate-400">{subtitle}</p>}
          </div>
          {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function InfoTip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <span className="relative inline-flex">
      <button type="button" aria-describedby={id} aria-label="Explicação" onClick={() => setOpen((o) => !o)} onBlur={() => setOpen(false)}
        className="grid h-4 w-4 place-items-center rounded-full border border-slate-500/60 text-[10px] font-bold leading-none text-slate-400 hover:border-cyan-400 hover:text-cyan-300 focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400">
        i
      </button>
      <span id={id} role="tooltip" className={cx("absolute left-1/2 top-6 z-40 w-72 -translate-x-1/2 rounded-lg border border-white/10 bg-slate-900 p-3 text-xs font-normal leading-relaxed text-slate-200 shadow-xl", !open && "hidden")}>
        {text}
      </span>
    </span>
  );
}

export function Stat({ label, value, hint, origin, tone }: { label: string; value: React.ReactNode; hint?: React.ReactNode; origin?: string; tone?: "good" | "bad" | "neutral" }) {
  return (
    <div className="rounded-xl border border-white/5 bg-white/[0.02] p-4">
      <div className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
        {label}
        {origin && <InfoTip text={origin} />}
      </div>
      <div className={cx("mt-1.5 break-words text-xl font-semibold tabular-nums tracking-tight 2xl:text-2xl", tone === "good" ? "text-emerald-300" : tone === "bad" ? "text-rose-300" : "text-slate-50")}>{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Badge({ children, tone = "slate", title }: { children: React.ReactNode; tone?: "slate" | "cyan" | "green" | "amber" | "red" | "violet"; title?: string }) {
  const tones = {
    slate: "bg-slate-500/15 text-slate-300 ring-slate-400/20", cyan: "bg-cyan-500/15 text-cyan-200 ring-cyan-400/25", green: "bg-emerald-500/15 text-emerald-200 ring-emerald-400/25",
    amber: "bg-amber-500/15 text-amber-200 ring-amber-400/25", red: "bg-rose-500/15 text-rose-200 ring-rose-400/25", violet: "bg-violet-500/15 text-violet-200 ring-violet-400/25",
  };
  return <span title={title} className={cx("inline-flex items-center gap-1 whitespace-nowrap rounded-md px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset", tones[tone])}>{children}</span>;
}

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" | "outline"; loading?: boolean; size?: "sm" | "md" };
export function Button({ variant = "primary", loading, size = "md", className, children, disabled, ...p }: BtnProps) {
  const v = {
    primary: "bg-cyan-400 text-slate-950 hover:bg-cyan-300", outline: "border border-white/10 bg-white/[0.03] text-slate-100 hover:bg-white/[0.07]",
    ghost: "text-slate-300 hover:bg-white/5 hover:text-white", danger: "bg-rose-500/90 text-white hover:bg-rose-500",
  }[variant];
  return (
    <button {...p} disabled={disabled || loading} className={cx("inline-flex items-center justify-center gap-2 rounded-lg font-medium transition focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400 disabled:cursor-not-allowed disabled:opacity-50",
      size === "sm" ? "h-8 px-3 text-xs" : "h-10 px-4 text-sm", v, className)}>
      {loading && <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden />}
      {children}
    </button>
  );
}

export function Field({ label, children, hint, error }: { label: string; children: React.ReactElement<any>; hint?: string; error?: string }) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="block text-xs font-medium text-slate-300">{label}</label>
      {React.cloneElement(children, { id, "aria-invalid": !!error, "aria-describedby": hint || error ? id + "-h" : undefined })}
      {(hint || error) && <p id={id + "-h"} className={cx("text-xs", error ? "text-rose-300" : "text-slate-500")}>{error || hint}</p>}
    </div>
  );
}

export const inputCls = "h-10 w-full rounded-lg border border-white/10 bg-slate-950/60 px-3 text-sm text-slate-100 placeholder:text-slate-500 focus:border-cyan-400/60 focus:outline-none focus:ring-2 focus:ring-cyan-400/20";
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={cx(inputCls, p.className)} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={cx(inputCls, "pr-8", p.className)} />;
export const Textarea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={cx(inputCls, "h-auto min-h-[80px] py-2", p.className)} />;

export function Loading({ label }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 p-6 text-sm text-slate-400">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-cyan-400 border-t-transparent" aria-hidden />
      {label || t("loading")}
    </div>
  );
}

export function Skeleton({ h = 120 }: { h?: number }) {
  return <div className="animate-pulse rounded-xl bg-white/[0.03]" style={{ height: h }} />;
}

export function ErrorBox({ error, onRetry }: { error: ApiError | Error | null; onRetry?: () => void }) {
  if (!error) return null;
  const e = error as ApiError;
  return (
    <div role="alert" className="rounded-xl border border-rose-400/20 bg-rose-500/5 p-4 text-sm">
      <p className="font-medium text-rose-200">{e.message}</p>
      {e.howToFix && <p className="mt-1 text-rose-200/70">Como resolver: {e.howToFix}</p>}
      {onRetry && <Button variant="outline" size="sm" className="mt-3" onClick={onRetry}>Tentar novamente</Button>}
    </div>
  );
}

export function Empty({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-white/10 p-8 text-center">
      <p className="text-sm font-medium text-slate-200">{title}</p>
      {children && <div className="mx-auto mt-1.5 max-w-lg text-sm text-slate-400">{children}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Insufficient({ detail }: { detail?: string }) {
  return (
    <div className="rounded-lg border border-amber-400/20 bg-amber-500/5 px-3 py-2 text-xs font-semibold tracking-wide text-amber-200">
      {t("insufficient")}
      {detail && <span className="mt-0.5 block font-normal normal-case tracking-normal text-amber-200/70">{detail}</span>}
    </div>
  );
}

export function scoreTone(s: number | null | undefined) {
  if (s === null || s === undefined) return "slate" as const;
  return s >= 70 ? ("green" as const) : s >= 45 ? ("amber" as const) : ("red" as const);
}

export function ScoreBreakdown({ title, data, onClose }: { title: string; data: any; onClose: () => void }) {
  return (
    <Modal title={title} onClose={onClose}>
      {data.insufficient ? (
        <Insufficient detail={data.requirement || "Poucas observações no período para calcular o indicador."} />
      ) : (
        <div className="space-y-3">
          <p className="text-3xl font-semibold text-slate-50">{data.score}<span className="text-base text-slate-500"> / 100</span></p>
          <ul className="space-y-2">
            {data.components?.map((c: any) => (
              <li key={c.key} className="rounded-lg border border-white/5 p-3">
                <div className="flex items-center justify-between text-sm">
                  <span className="font-medium text-slate-200">{c.label}</span>
                  <span className="tabular-nums text-slate-300">{c.score} <span className="text-xs text-slate-500">× peso {Math.round(c.weight * 100)}%</span></span>
                </div>
                <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-white/5"><div className="h-full bg-cyan-400/70" style={{ width: `${c.score}%` }} /></div>
                <p className="mt-1.5 text-xs text-slate-400"><b className="text-slate-300">Observado:</b> {c.observed}. {c.explanation}</p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.disclaimer && <p className="mt-4 text-xs text-slate-500">{data.disclaimer}</p>}
    </Modal>
  );
}

export function ScoreBadge({ label, data, explain }: { label: string; data: any; explain: string }) {
  const [open, setOpen] = useState(false);
  const s = data?.score;
  const insufficient = data?.insufficient || s === null || s === undefined;
  return (
    <>
      <button onClick={() => setOpen(true)} className="group inline-flex items-center gap-1.5 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400" aria-label={`${label} ${insufficient ? "indisponível" : Math.round(s)}: ver como foi calculado`} title="Ver como foi calculado">
        <Badge tone={insufficient ? "slate" : scoreTone(s)}>{label} {insufficient ? "—" : Math.round(s)}</Badge>
      </button>
      {open && <ScoreBreakdown title={`${label} — como foi calculado`} data={{ ...data, disclaimer: data?.disclaimer || explain }} onClose={() => setOpen(false)} />}
    </>
  );
}

export function Modal({ title, children, onClose, wide }: { title: string; children: React.ReactNode; onClose: () => void; wide?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => {
      window.removeEventListener("keydown", k);
      prev?.focus();
    };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-950/70 p-4 backdrop-blur-sm" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-label={title}
        className={cx("max-h-[88vh] w-full overflow-auto rounded-2xl border border-white/10 bg-slate-900 p-6 shadow-2xl focus:outline-none", wide ? "max-w-4xl" : "max-w-lg")}>
        <div className="mb-4 flex items-start justify-between gap-4">
          <h3 className="text-base font-semibold text-slate-50">{title}</h3>
          <button onClick={onClose} aria-label="Fechar" className="rounded-md px-2 text-slate-400 hover:bg-white/5 hover:text-white">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string }[]; value: string; onChange: (id: string) => void }) {
  return (
    <div role="tablist" className="flex flex-wrap gap-1 rounded-xl border border-white/5 bg-white/[0.02] p-1">
      {tabs.map((tb) => (
        <button key={tb.id} role="tab" aria-selected={value === tb.id} onClick={() => onChange(tb.id)}
          className={cx("rounded-lg px-3 py-1.5 text-sm transition focus:outline-none focus-visible:ring-2 focus-visible:ring-cyan-400", value === tb.id ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200")}>
          {tb.label}
        </button>
      ))}
    </div>
  );
}

export function Toasts() {
  const list = useToasts();
  return (
    <div aria-live="polite" className="fixed bottom-4 right-4 z-[60] flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2">
      {list.map((x) => (
        <div key={x.id} className={cx("rounded-xl border p-3 text-sm shadow-xl backdrop-blur", x.kind === "error" ? "border-rose-400/30 bg-rose-950/90 text-rose-100" : x.kind === "ok" ? "border-emerald-400/30 bg-emerald-950/90 text-emerald-100" : "border-white/10 bg-slate-900/95 text-slate-100")}>
          <p className="font-medium">{x.text}</p>
          {x.hint && <p className="mt-0.5 text-xs opacity-80">{x.hint}</p>}
        </div>
      ))}
    </div>
  );
}

export function SourceLine({ sources, at, period }: { sources?: string[]; at?: string; period?: string }) {
  return (
    <p className="text-[11px] text-slate-500">
      {[sources && sources.length > 0 ? `Fonte: ${sources.join(", ")}` : null, at ? `coletado/gerado em ${new Date(at).toLocaleString("pt-BR")}` : null, period ? `período ${period}` : null]
        .filter(Boolean).join(" · ")}
    </p>
  );
}

export function Table({ head, children, dense }: { head: React.ReactNode[]; children: React.ReactNode; dense?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-xl border border-white/5">
      <table className={cx("w-full text-left", dense ? "text-xs" : "text-sm")}>
        <thead className="bg-white/[0.03] text-xs text-slate-400">
          <tr>{head.map((h, i) => <th key={i} scope="col" className="whitespace-nowrap px-3 py-2.5 font-medium">{h}</th>)}</tr>
        </thead>
        <tbody className="divide-y divide-white/5 text-slate-200">{children}</tbody>
      </table>
    </div>
  );
}

export function PageHeader({ title, desc, actions }: { title: string; desc?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-white">{title}</h1>
        {desc && <p className="mt-1 max-w-3xl text-sm text-slate-400">{desc}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

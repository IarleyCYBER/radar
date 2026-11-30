// Gráficos SVG leves e acessíveis. Só desenham dados recebidos da API — nunca há série de preenchimento.
import React, { useMemo, useState } from "react";

export type Series = { name: string; color: string; values: (number | null)[]; format?: (v: number) => string };

export function LineChart({ labels, series, height = 220, ariaLabel, area }: { labels: string[]; series: Series[]; height?: number; ariaLabel: string; area?: boolean }) {
  const [hover, setHover] = useState<number | null>(null);
  const W = 720, H = height, P = { l: 48, r: 12, t: 12, b: 26 };
  const all = series.flatMap((s) => s.values.filter((v): v is number => v !== null));
  const max = Math.max(1, ...all);
  const nice = niceMax(max);
  const xs = (i: number) => P.l + (labels.length <= 1 ? 0 : (i * (W - P.l - P.r)) / (labels.length - 1));
  const ys = (v: number) => H - P.b - (v / nice) * (H - P.t - P.b);
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * nice);
  const fmt = series[0]?.format || ((v: number) => v.toLocaleString("pt-BR", { maximumFractionDigits: 1 }));
  if (!labels.length || !all.length) return <p className="py-8 text-center text-sm text-slate-500">Sem dados no período.</p>;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={ariaLabel} onMouseLeave={() => setHover(null)}>
        {ticks.map((tk, i) => (
          <g key={i}>
            <line x1={P.l} x2={W - P.r} y1={ys(tk)} y2={ys(tk)} stroke="rgba(148,163,184,0.12)" />
            <text x={P.l - 8} y={ys(tk) + 4} textAnchor="end" fontSize="10" fill="#64748b">{compact(tk, fmt)}</text>
          </g>
        ))}
        {labels.map((l, i) => (i % Math.ceil(labels.length / 7) === 0 || i === labels.length - 1) && (
          <text key={i} x={xs(i)} y={H - 8} textAnchor="middle" fontSize="10" fill="#64748b">{short(l)}</text>
        ))}
        {series.map((s, si) => {
          const pts = s.values.map((v, i) => (v === null ? null : [xs(i), ys(v)])).filter(Boolean) as number[][];
          const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0]},${p[1]}`).join(" ");
          return (
            <g key={si}>
              {area && si === 0 && pts.length > 1 && <path d={`${d} L${pts[pts.length - 1][0]},${H - P.b} L${pts[0][0]},${H - P.b} Z`} fill={s.color} opacity="0.08" />}
              <path d={d} fill="none" stroke={s.color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
            </g>
          );
        })}
        {labels.map((_, i) => (
          <rect key={i} x={xs(i) - (W - P.l - P.r) / labels.length / 2} y={P.t} width={(W - P.l - P.r) / labels.length} height={H - P.t - P.b} fill="transparent" onMouseEnter={() => setHover(i)} />
        ))}
        {hover !== null && <line x1={xs(hover)} x2={xs(hover)} y1={P.t} y2={H - P.b} stroke="rgba(148,163,184,0.35)" strokeDasharray="3 3" />}
        {hover !== null && series.map((s, si) => s.values[hover] !== null && <circle key={si} cx={xs(hover)} cy={ys(s.values[hover] as number)} r="3.5" fill={s.color} />)}
      </svg>
      {hover !== null && (
        <div className="pointer-events-none absolute top-2 rounded-lg border border-white/10 bg-slate-900/95 px-3 py-2 text-xs shadow-xl" style={{ left: `min(calc(${(xs(hover) / W) * 100}% + 12px), calc(100% - 180px))` }}>
          <p className="mb-1 font-medium text-slate-200">{labels[hover]}</p>
          {series.map((s) => <p key={s.name} className="text-slate-300"><span className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: s.color }} />{s.name}: <b>{s.values[hover] === null ? "—" : (s.format || fmt)(s.values[hover] as number)}</b></p>)}
        </div>
      )}
      {series.length > 1 && (
        <div className="mt-2 flex flex-wrap gap-4 text-xs text-slate-400">
          {series.map((s) => <span key={s.name}><span className="mr-1.5 inline-block h-2 w-2 rounded-full" style={{ background: s.color }} />{s.name}</span>)}
        </div>
      )}
      <table className="sr-only">
        <caption>{ariaLabel}</caption>
        <thead><tr><th>Data</th>{series.map((s) => <th key={s.name}>{s.name}</th>)}</tr></thead>
        <tbody>{labels.map((l, i) => <tr key={l}><td>{l}</td>{series.map((s) => <td key={s.name}>{s.values[i] ?? "—"}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Bars({ items, format, ariaLabel, color = "#22d3ee" }: { items: { label: string; value: number; sub?: string }[]; format?: (v: number) => string; ariaLabel: string; color?: string }) {
  const max = useMemo(() => Math.max(1, ...items.map((i) => Math.abs(i.value))), [items]);
  if (!items.length) return <p className="py-6 text-center text-sm text-slate-500">Sem dados.</p>;
  return (
    <ul className="space-y-2.5" aria-label={ariaLabel}>
      {items.map((it) => (
        <li key={it.label}>
          <div className="flex justify-between gap-3 text-xs">
            <span className="truncate text-slate-300">{it.label}</span>
            <span className="shrink-0 tabular-nums text-slate-400">{format ? format(it.value) : it.value}{it.sub && <span className="ml-1 text-slate-500">{it.sub}</span>}</span>
          </div>
          <div className="mt-1 h-1.5 overflow-hidden rounded bg-white/5">
            <div className="h-full rounded" style={{ width: `${(Math.abs(it.value) / max) * 100}%`, background: it.value < 0 ? "#fb7185" : color }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function niceMax(v: number) {
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}
function compact(v: number, fmt: (v: number) => string) {
  const s = fmt(v);
  if (s.length <= 9) return s;
  const k = (n: number, d: number) => (n % 1 === 0 ? n.toFixed(0) : n.toFixed(d)).replace(".", ",");
  return v >= 1e6 ? k(v / 1e6, 1) + "M" : v >= 1e3 ? k(v / 1e3, 2) + "k" : s;
}
function short(l: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(l) ? `${l.slice(8, 10)}/${l.slice(5, 7)}` : l;
}

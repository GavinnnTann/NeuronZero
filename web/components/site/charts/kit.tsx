"use client";
// What the charts share: a frame (title, how to read it, controls, legend,
// the plot, the source, and a switch to the same numbers as a table), a
// tooltip that leads with the value, scales, and axis ticks. Every plot is
// SVG drawn at the width its frame has.
import { useEffect, useId, useRef, useState } from "react";
import s from "./charts.module.css";

export interface Tip {
  x: number; // px, in the plot
  y: number;
  value: string;
  label: string;
  more?: string[];
  glyph?: React.ReactNode;
}

export type ShowTip = (t: Tip | null) => void;

export interface LegendItem {
  label: string;
  color: string;
  kind?: "dot" | "line" | "rect" | "tick";
}

export interface TableData {
  head: string[];
  rows: React.ReactNode[][];
  numeric?: boolean[]; // right-align these columns
}

function useWidth<T extends HTMLElement>(initial: number) {
  const ref = useRef<T>(null);
  const [w, setW] = useState(initial);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => {
      const cw = Math.round(e.contentRect.width);
      if (cw > 0) setW(cw);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <ul className={s.legend}>
      {items.map((it) => (
        <li key={it.label}>
          <svg width="18" height="12" aria-hidden="true">
            {it.kind === "line" ? (
              <line x1="1" y1="6" x2="17" y2="6" stroke={it.color} strokeWidth="2" strokeLinecap="round" />
            ) : it.kind === "rect" ? (
              <rect x="2" y="1" width="14" height="10" rx="2" fill={it.color} />
            ) : it.kind === "tick" ? (
              <line x1="9" y1="0" x2="9" y2="12" stroke={it.color} strokeWidth="2" />
            ) : (
              <circle cx="9" cy="6" r="5" fill={it.color} />
            )}
          </svg>
          {it.label}
        </li>
      ))}
    </ul>
  );
}

export function DataTable({ data, caption }: { data: TableData; caption?: string }) {
  return (
    <div className={s.tableWrap}>
      <table className={s.table}>
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr>
            {data.head.map((h, i) => (
              <th key={h} scope="col" className={data.numeric?.[i] ? s.right : undefined}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r, i) => (
            <tr key={i}>
              {r.map((c, j) =>
                j === 0 ? (
                  <th key={j} scope="row">
                    {c}
                  </th>
                ) : (
                  <td key={j} className={data.numeric?.[j] ? s.right : undefined}>
                    {c}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function TipBox({ tip, width }: { tip: Tip; width: number }) {
  // Right of the mark, or left of it near the right edge; either way the
  // box keeps its own width instead of squeezing into what space is left.
  const flip = tip.x > width - 280;
  const side = flip ? { right: width - tip.x + 14 } : { left: tip.x + 14 };
  return (
    <div className={s.tip} style={{ ...side, top: tip.y, transform: "translateY(-50%)" }} role="status">
      {tip.glyph}
      <div>
        <strong>{tip.value}</strong>
        <span>{tip.label}</span>
        {tip.more?.map((m) => (
          <span key={m} className={s.tipMore}>
            {m}
          </span>
        ))}
      </div>
    </div>
  );
}

export function ChartFrame({
  title,
  how,
  controls,
  legend,
  table,
  source,
  children,
}: {
  title: string;
  how: React.ReactNode;
  controls?: React.ReactNode;
  legend?: LegendItem[];
  table: TableData;
  source: React.ReactNode;
  children: (ctx: { width: number; tip: ShowTip }) => React.ReactNode;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(640);
  const [tip, setTip] = useState<Tip | null>(null);
  const [asTable, setAsTable] = useState(false);
  const id = useId();
  return (
    <figure className={s.frame} aria-labelledby={`${id}-t`}>
      <div className={s.head}>
        <h3 id={`${id}-t`} className={s.title}>
          {title}
        </h3>
        <p className={s.how}>{how}</p>
      </div>
      {(controls || legend) && (
        <div className={s.toolbar}>
          {controls}
          {legend && !asTable && <Legend items={legend} />}
        </div>
      )}
      <div ref={ref} className={s.plot} hidden={asTable} onPointerLeave={() => setTip(null)}>
        {/* A plot is never drawn narrower than a phone's: while a page is
            still laying out, a frame can briefly measure a few pixels wide. */}
        {children({ width: Math.max(width, 280), tip: setTip })}
        {tip && <TipBox tip={tip} width={width} />}
      </div>
      {asTable && <DataTable data={table} caption={title} />}
      <div className={s.foot}>
        <p className={s.source}>{source}</p>
        <button type="button" className={s.switch} aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
          {asTable ? "Show the chart" : "Show the numbers"}
        </button>
      </div>
    </figure>
  );
}

// A row of buttons that picks one of several views.
export function Toggle<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <div className={s.toggle} role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={value === v} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

// Scales.
export const linear = (d0: number, d1: number, r0: number, r1: number) => (v: number) => r0 + ((v - d0) / (d1 - d0)) * (r1 - r0);
export const log10Scale = (d0: number, d1: number, r0: number, r1: number) => {
  const a = Math.log10(d0);
  const b = Math.log10(d1);
  return (v: number) => r0 + ((Math.log10(v) - a) / (b - a)) * (r1 - r0);
};

// Round ticks across [d0, d1]: steps of 1, 2 or 5 times a power of ten.
export function ticks(d0: number, d1: number, count: number) {
  const span = d1 - d0;
  let step = Math.pow(10, Math.floor(Math.log10(span / count)));
  const err = (count / span) * step;
  if (err <= 0.15) step *= 10;
  else if (err <= 0.35) step *= 5;
  else if (err <= 0.75) step *= 2;
  const out: number[] = [];
  for (let v = Math.ceil(d0 / step) * step; v <= d1 + step * 1e-9; v += step) out.push(Math.round(v / step) * step);
  return out;
}

// 1e-9 -> "1 ns": a quantity in SI units, for log axes.
export function si(v: number, unit: string) {
  const prefixes: [number, string][] = [
    [1, ""],
    [1e-3, "m"],
    [1e-6, "µ"],
    [1e-9, "n"],
    [1e-12, "p"],
  ];
  for (const [p, name] of prefixes) {
    if (v >= p * 0.999) {
      const n = v / p;
      const t = n >= 100 ? n.toFixed(0) : n >= 10 ? n.toFixed(1).replace(/\.0$/, "") : n.toFixed(2).replace(/\.?0+$/, "");
      return `${t} ${name}${unit}`;
    }
  }
  return `${v} ${unit}`;
}

export const signed = (v: number, digits = 1) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}`;

// Hover and keyboard focus on a mark both show its tooltip.
export function markProps(tip: ShowTip, make: () => Tip, label: string) {
  return {
    tabIndex: 0,
    role: "img" as const,
    "aria-label": label,
    onPointerEnter: () => tip(make()),
    onFocus: () => tip(make()),
    onBlur: () => tip(null),
  };
}

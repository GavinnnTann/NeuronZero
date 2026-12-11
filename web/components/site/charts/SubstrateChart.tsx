"use client";
// One decision on each substrate, on a log axis: how long it takes, or the
// energy it costs. A dimension line, as on a drawing, spans the chip and the
// built relay board.
import { useState } from "react";
import { SUBSTRATES } from "@/lib/site/data";
import { ChartFrame, log10Scale, markProps, si, Toggle } from "./kit";
import s from "./charts.module.css";

type Measure = "time" | "energy";

const AXES: Record<Measure, { lo: number; hi: number; unit: string; every: number; ratio: string }> = {
  time: { lo: 1e-9, hi: 1e-1, unit: "s", every: 1, ratio: "about 1.8 million times as long" },
  energy: { lo: 1e-12, hi: 1, unit: "J", every: 3, ratio: "about 2 billion times the energy" },
};

const fmt = (v: number, unit: string) => si(v, unit).replace(" ", " ");

export default function SubstrateChart() {
  const [m, setM] = useState<Measure>("time");
  const ax = AXES[m];
  return (
    <ChartFrame
      title="One decision, on each substrate"
      how="Nine inputs, one program, one answer. The axis is logarithmic: each step along it is ten times the last."
      controls={
        <Toggle
          label="Measure"
          value={m}
          onChange={setM}
          options={[
            ["time", "Time a decision"],
            ["energy", "Energy a decision"],
          ]}
        />
      }
      table={{
        head: ["Substrate", "What runs it", "Time a decision", "Energy a decision", "Where it comes from"],
        rows: SUBSTRATES.map((r) => [
          r.name,
          r.what,
          r.time ? `${fmt(r.time, "s")} (${r.timeNote})` : "-",
          r.energy ? `${r.energyLabel ?? fmt(r.energy, "J")} (${r.energyNote})` : r.energyNote,
          r.source,
        ]),
      }}
      source={
        <>
          From <code>docs/details.md</code>, &ldquo;One neuron on five substrates&rdquo;. The software and chip energies are bounds and
          estimates; the relay board&apos;s is worked out from its coil and lamp currents, not measured at its supply.
        </>
      }
    >
      {({ width, tip }) => {
        const narrow = width < 560;
        const labelW = narrow ? 112 : 190;
        const rowH = 46;
        const top = 8;
        const plotW = Math.max(width - labelW - 70, 120);
        const x = log10Scale(ax.lo, ax.hi, labelW, labelW + plotW);
        const rows = SUBSTRATES.length;
        const dimY = top + rows * rowH + 18;
        const axisY = dimY + 26;
        const H = axisY + 34;
        const decades: number[] = [];
        for (let e = Math.log10(ax.lo); e <= Math.log10(ax.hi) + 1e-9; e++) decades.push(Math.pow(10, e));
        const labelled = (v: number) => {
          const e = Math.round(Math.log10(v) - Math.log10(ax.lo));
          const every = narrow ? ax.every * (m === "time" ? 2 : 1) : ax.every;
          return e % every === 0;
        };
        const chip = SUBSTRATES.find((r) => r.name === "Chip")!;
        const relays = SUBSTRATES.find((r) => r.name === "Relays, built")!;
        const a = x((m === "time" ? chip.time : chip.energy)!);
        const b = x((m === "time" ? relays.time : relays.energy)!);
        return (
          <svg width={width} height={H} role="group" aria-label={`One decision on each substrate: ${m === "time" ? "time" : "energy"}, on a log axis`}>
            {decades.map((d) => (
              <line key={d} x1={x(d)} x2={x(d)} y1={top} y2={axisY} className={s.grid} />
            ))}
            {SUBSTRATES.map((r, i) => {
              const y = top + i * rowH + rowH / 2;
              const v = m === "time" ? r.time : r.energy;
              const note = m === "time" ? r.timeNote : r.energyNote;
              const label = v ? (m === "energy" && r.energyLabel ? r.energyLabel : fmt(v, m === "time" ? "s" : "J")) : "";
              return (
                <g key={r.name}>
                  <text x={0} y={y - (narrow ? 0 : 3)} className={s.rowLabel} dominantBaseline="middle">
                    {r.name}
                  </text>
                  {!narrow && (
                    <text x={0} y={y + 14} className={s.rowSub} dominantBaseline="middle">
                      {r.what}
                    </text>
                  )}
                  <line x1={labelW} x2={labelW + plotW} y1={y} y2={y} className={s.grid} />
                  {v ? (
                    <g
                      {...markProps(
                        tip,
                        () => ({ x: x(v), y, value: label, label: `${r.name}: ${note}`, more: [r.source] }),
                        `${r.name}: ${label}, ${note}`,
                      )}
                    >
                      <rect className={s.hit} x={x(v) - 14} y={y - 16} width={28} height={32} rx={6} />
                      <circle cx={x(v)} cy={y} r={6.5} fill="var(--s1)" className={s.ring} />
                      <text x={x(v) + 13} y={y} className={s.valueLabel} dominantBaseline="middle">
                        {label}
                      </text>
                    </g>
                  ) : (
                    <text x={labelW + 6} y={y} className={s.note} dominantBaseline="middle">
                      {note}
                    </text>
                  )}
                </g>
              );
            })}
            {/* The dimension line: chip to relays. */}
            <g aria-hidden="true">
              <line x1={a} x2={a} y1={dimY - 10} y2={dimY + 6} stroke="var(--accent)" strokeWidth={1} />
              <line x1={b} x2={b} y1={dimY - 10} y2={dimY + 6} stroke="var(--accent)" strokeWidth={1} />
              <line x1={a} x2={b} y1={dimY} y2={dimY} stroke="var(--accent)" strokeWidth={1.5} />
              <path d={`M${a + 7},${dimY - 4} L${a},${dimY} L${a + 7},${dimY + 4}`} fill="none" stroke="var(--accent)" strokeWidth={1.5} />
              <path d={`M${b - 7},${dimY - 4} L${b},${dimY} L${b - 7},${dimY + 4}`} fill="none" stroke="var(--accent)" strokeWidth={1.5} />
              <text x={(a + b) / 2} y={dimY - 8} textAnchor="middle" className={s.valueLabel}>
                {narrow ? ax.ratio.replace("about ", "") : `Relays against the chip: ${ax.ratio}`}
              </text>
            </g>
            <line x1={labelW} x2={labelW + plotW} y1={axisY} y2={axisY} className={s.axis} />
            {decades.filter(labelled).map((d) => (
              <text key={d} x={x(d)} y={axisY + 18} textAnchor="middle" className={s.tick}>
                {si(d, ax.unit)}
              </text>
            ))}
          </svg>
        );
      }}
    </ChartFrame>
  );
}

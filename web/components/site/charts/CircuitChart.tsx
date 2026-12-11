"use client";
// LTspice, the whole board: each digit's program shown three frames, the
// node's margin over the comparator's reference for each. Right of the
// threshold, the lamp lights.
import { TRANSIENT, type Frame } from "@/lib/site/data";
import { ChartFrame, linear, markProps, signed, ticks } from "./kit";
import s from "./charts.module.css";

const COLOUR: Record<Frame["kind"], string> = { own: "var(--s1)", rival: "var(--s2)", easy: "var(--s3)" };
const WORD: Record<Frame["kind"], string> = { own: "its own digit", rival: "its closest rival", easy: "an easy reject" };

function Glyph({ pattern }: { pattern: string }) {
  return (
    <span className={s.glyph} aria-hidden="true">
      {[...pattern].map((c, i) => (
        <i key={i} className={c === "1" ? s.on : undefined} />
      ))}
    </span>
  );
}

export default function CircuitChart() {
  const all = TRANSIENT.flat();
  const lo = Math.min(...all.map((f) => f.mv));
  const hi = Math.max(...all.map((f) => f.mv));
  return (
    <ChartFrame
      title="Every program, three frames"
      how="LTspice runs the whole board: each digit's program sees its own digit, its closest rival and an easy reject. Plotted is the summing node's margin over the comparator's reference; right of the line, the lamp lights."
      legend={[
        { label: "its own digit", color: COLOUR.own },
        { label: "its closest rival", color: COLOUR.rival },
        { label: "an easy reject", color: COLOUR.easy },
      ]}
      table={{
        head: ["Program", "Frame", "3x3 pattern", "Node − VREF", "Lamp"],
        rows: TRANSIENT.flatMap((row, d) =>
          row.map((f) => [`"${d}"`, `${WORD[f.kind]} (a ${f.shows})`, f.pattern, `${signed(f.mv)} mV`, f.mv > 0 ? (f.kind === "own" ? "fires" : "fires: a false alarm") : "holds"]),
        ),
        numeric: [false, false, false, true, false],
      }}
      source={
        <>
          From <code>docs/simulation_report.md</code>, 6.2: 30 frames through the whole simulated board, every verdict the program&apos;s.
          The seven false alarms are the 3x3 resolution, not the circuit: the commonest &ldquo;2&rdquo; and &ldquo;3&rdquo; are the same nine pixels.
        </>
      }
    >
      {({ width, tip }) => {
        const labelW = 40;
        const right = 14;
        const top = 26;
        const rowH = 30;
        const x = linear(Math.floor(lo / 50) * 50, Math.ceil(hi / 50) * 50, labelW, width - right);
        const axisY = top + 10 * rowH + 4;
        const H = axisY + 40;
        const zero = x(0);
        return (
          <svg width={width} height={H} role="group" aria-label="Each digit program's node margin on three frames, from LTspice">
            {ticks(Math.floor(lo / 50) * 50, Math.ceil(hi / 50) * 50, width < 520 ? 4 : 8).map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={top - 6} y2={axisY} className={s.grid} />
                <text x={x(t)} y={axisY + 18} textAnchor="middle" className={s.tick}>
                  {t > 0 ? `+${t}` : t}
                </text>
              </g>
            ))}
            <line x1={labelW} x2={width - right} y1={axisY} y2={axisY} className={s.axis} />
            <text x={width - right} y={axisY + 36} textAnchor="end" className={s.axisTitle}>
              node − VREF, mV
            </text>
            <line x1={zero} x2={zero} y1={top - 14} y2={axisY} stroke="var(--accent)" strokeWidth={1.5} />
            <text x={zero + 6} y={top - 10} className={s.note}>
              fires
            </text>
            <text x={zero - 6} y={top - 10} textAnchor="end" className={s.note}>
              holds
            </text>
            {TRANSIENT.map((row, d) => {
              const y = top + d * rowH + rowH / 2;
              return (
                <g key={d}>
                  <text x={4} y={y} className={s.rowLabel} dominantBaseline="middle">
                    &ldquo;{d}&rdquo;
                  </text>
                  <line x1={labelW} x2={width - right} y1={y} y2={y} className={s.grid} />
                  {row.map((f) => {
                    const cx = x(f.mv);
                    const verdict = f.mv > 0 ? (f.kind === "own" ? "fires" : "fires: a false alarm") : "holds";
                    const make = () => ({
                      x: cx,
                      y,
                      value: `${signed(f.mv)} mV`,
                      label: `The "${d}" program on ${WORD[f.kind]}, a ${f.shows}: ${verdict}`,
                      glyph: <Glyph pattern={f.pattern} />,
                    });
                    return (
                      <g key={f.kind} {...markProps(tip, make, `The ${d} program on ${WORD[f.kind]}, a ${f.shows}: ${signed(f.mv)} millivolts, ${verdict}`)}>
                        <circle className={s.hit} cx={cx} cy={y} r={12} />
                        <circle cx={cx} cy={y} r={5.5} fill={COLOUR[f.kind]} className={s.ring} />
                      </g>
                    );
                  })}
                </g>
              );
            })}
          </svg>
        );
      }}
    </ChartFrame>
  );
}

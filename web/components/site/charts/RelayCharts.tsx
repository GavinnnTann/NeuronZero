"use client";
// The relay board's charts: where its misses went over four 100-digit runs,
// what the settling time costs, and how its threshold drifts with the
// inputs lit.
import { useState } from "react";
import { CONFUSION, DRIFT, SETTLING } from "@/lib/site/data";
import { ChartFrame, linear, markProps, type ShowTip, signed, ticks } from "./kit";
import s from "./charts.module.css";

// ------------------------------------------------------------- confusion
// A miss count's fill: one hue, darker for fewer, on the dark surface.
const MISS = ["var(--seq-2)", "var(--seq-3)", "var(--seq-4)", "var(--seq-4)", "var(--seq-5)", "var(--seq-5)", "var(--seq-6)", "var(--seq-6)"];
const missFill = (n: number) => MISS[Math.min(n, 8) - 1];
const missInk = (n: number) => (n >= 5 ? "#0b0f24" : "#ffffff");

export function ConfusionChart() {
  const total = CONFUSION.flat().reduce((a, v) => a + v, 0);
  const right = CONFUSION.reduce((a, row, i) => a + row[i], 0);
  return (
    <ChartFrame
      title="Where the misses went"
      how="All four runs together: the digit drawn in each row, the digit the relays read in each column. The diagonal is right; every other filled square is a miss, darker for fewer."
      legend={[
        { label: "read right", color: "var(--panel-2)", kind: "rect" },
        { label: "1 miss", color: missFill(1), kind: "rect" },
        { label: "3", color: missFill(3), kind: "rect" },
        { label: "8", color: missFill(8), kind: "rect" },
      ]}
      table={{
        head: ["Drawn", ...Array.from({ length: 10 }, (_, d) => `read ${d}`), "Right"],
        rows: CONFUSION.map((row, d) => [d, ...row.map((v) => (v ? v : "")), `${row[d]} / ${row.reduce((a, v) => a + v, 0)}`]),
        numeric: [false, ...Array(11).fill(true)],
      }}
      source={
        <>
          {right} of {total} right over four runs of the same 100 MNIST test digits, 3 November; the model alone reads 380. The 9 read as a 7, eight
          times, is all the board&apos;s: the model reads each of those 9s right. From <code>docs/repeatability_report.md</code>.
        </>
      }
    >
      {({ width, tip }) => {
        const labelW = 34;
        const cell = Math.max(22, Math.min(42, Math.floor((width - labelW - 76) / 10)));
        const top = 24;
        const W = labelW + 10 * cell + 76;
        const H = top + 10 * cell + 6;
        return (
          <svg width={Math.min(width, W)} height={H} role="group" aria-label={`Confusion over four runs: ${right} of ${total} right`}>
            {Array.from({ length: 10 }, (_, c) => (
              <text key={c} x={labelW + c * cell + cell / 2} y={top - 9} textAnchor="middle" className={s.tick}>
                {c}
              </text>
            ))}
            <text x={labelW + 10 * cell + 12} y={top - 9} className={s.tick}>
              right
            </text>
            {CONFUSION.map((row, r) => {
              const rowTotal = row.reduce((a, v) => a + v, 0);
              return (
                <g key={r}>
                  <text x={labelW - 10} y={top + r * cell + cell / 2} textAnchor="end" dominantBaseline="middle" className={s.tick}>
                    {r}
                  </text>
                  {row.map((v, c) => {
                    const x = labelW + c * cell;
                    const y = top + r * cell;
                    const diag = r === c;
                    if (!v && !diag) return <rect key={c} x={x + 1} y={y + 1} width={cell - 2} height={cell - 2} rx={3} fill="none" stroke="var(--grid)" />;
                    const fill = diag ? "var(--panel-2)" : missFill(v);
                    const ink = diag ? "var(--text)" : missInk(v);
                    const label = diag ? `${v} of ${rowTotal} ${r}s read right` : `${v} ${v === 1 ? "time" : "times"}: drawn ${r}, read as ${c}`;
                    const make = () => ({ x: x + cell, y: y + cell / 2, value: String(v), label: diag ? `${r}s read right, of ${rowTotal}` : `drawn ${r}, read as ${c}` });
                    return (
                      <g key={c} {...markProps(tip, make, label)}>
                        <rect className={s.hit} x={x} y={y} width={cell} height={cell} />
                        <rect x={x + 1} y={y + 1} width={cell - 2} height={cell - 2} rx={3} fill={fill} />
                        {cell >= 26 && (
                          <text x={x + cell / 2} y={y + cell / 2 + 1} textAnchor="middle" dominantBaseline="middle" fontSize={12} fontWeight={600} fill={ink}>
                            {v}
                          </text>
                        )}
                      </g>
                    );
                  })}
                  <text x={labelW + 10 * cell + 12} y={top + r * cell + cell / 2} dominantBaseline="middle" className={s.tick}>
                    {row[r]}/{rowTotal}
                  </text>
                </g>
              );
            })}
          </svg>
        );
      }}
    </ChartFrame>
  );
}

// ------------------------------------------------------------- settling
// Where each point's label goes.
const SETTLE_LABEL: Record<string, { text: string; dx: number; dy: number; anchor: "start" | "end" | "middle" }> = {
  "24 ms": { text: "24 ms to settle", dx: 12, dy: -2, anchor: "start" },
  "48 ms": { text: "48 ms: the firmware since 8 Dec", dx: 10, dy: -14, anchor: "start" },
  "96 ms": { text: "96 ms", dx: 0, dy: -16, anchor: "middle" },
  "24 ms, a no read again at 96 ms": { text: "24 ms, a no read again at 96 ms (4 Nov)", dx: 12, dy: 14, anchor: "start" },
};

export function SettleChart() {
  const curve = SETTLING.filter((p) => !p.fix);
  return (
    <ChartFrame
      title="Wrong answers against time a question"
      how="The same 300 questions, ten times each, with the inputs given longer to settle before MATCH is read. Clear-cut answers are those 17 or more steps from the threshold: they should never be wrong."
      legend={[
        { label: "one read, after a longer wait", color: "var(--s1)" },
        { label: "a second look at a no", color: "var(--accent)" },
      ]}
      table={{
        head: ["Settling", "Time a question", "Clear-cut answers wrong", "Same answer all 10 times"],
        rows: SETTLING.map((p) => [p.label, `${p.perQuestion} ms`, `${p.wrong}% (${p.wrongOf})`, `${p.same}%`]),
        numeric: [false, true, true, true],
      }}
      source={
        <>
          Measured on the relay board, 3 and 4 November (<code>repeat.py questions --settle</code>). With seven to nine inputs switching, up to 534 mA of coil
          current is moving the analog rail when MATCH is read. From <code>docs/repeatability_report.md</code>.
        </>
      }
    >
      {({ width, tip }) => {
        const left = 46;
        const right = width < 560 ? 16 : 150;
        const top = 22;
        const plotH = 230;
        const x = linear(40, 130, left, width - right);
        const y = linear(0, 9, top + plotH, top);
        const H = top + plotH + 46;
        const path = curve.map((p, i) => `${i ? "L" : "M"}${x(p.perQuestion)},${y(p.wrong)}`).join(" ");
        return (
          <svg width={width} height={H} role="group" aria-label="Clear-cut wrong answers against time per question, at each settling time">
            {ticks(0, 9, 5).map((t) => (
              <g key={t}>
                <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className={s.grid} />
                <text x={left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className={s.tick}>
                  {t}%
                </text>
              </g>
            ))}
            {ticks(40, 130, width < 520 ? 4 : 9).map((t) => (
              <text key={t} x={x(t)} y={top + plotH + 18} textAnchor="middle" className={s.tick}>
                {t}
              </text>
            ))}
            <line x1={left} x2={width - right} y1={top + plotH} y2={top + plotH} className={s.axis} />
            <text x={width - right} y={top + plotH + 38} textAnchor="end" className={s.axisTitle}>
              ms a question
            </text>
            <path d={path} fill="none" stroke="var(--s1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {SETTLING.map((p) => {
              const px = x(p.perQuestion);
              const py = y(p.wrong);
              const l = SETTLE_LABEL[p.label];
              const make = () => ({
                x: px,
                y: py,
                value: `${p.wrong}% wrong`,
                label: `${p.label}: ${p.perQuestion} ms a question`,
                more: [`${p.wrongOf} clear-cut answers`, `${p.same}% answered the same all 10 times`],
              });
              return (
                <g key={p.label} {...markProps(tip, make, `${p.label}: ${p.wrong}% of clear-cut answers wrong, ${p.perQuestion} ms a question`)}>
                  <circle className={s.hit} cx={px} cy={py} r={14} />
                  <circle cx={px} cy={py} r={p.fix ? 7.5 : 6} fill={p.fix ? "var(--accent)" : "var(--s1)"} className={s.ring} />
                  {width >= 560 && (
                    <text x={px + l.dx} y={py + l.dy} textAnchor={l.anchor} dominantBaseline="middle" className={s.valueLabel}>
                      {l.text}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        );
      }}
    </ChartFrame>
  );
}

// ------------------------------------------------------------- drift
const DRIFT_COLOUR = ["var(--s1)", "var(--s2)"];

export function DriftChart() {
  const ns = [1, 2, 3, 4, 5, 6, 7, 8, 9];
  return (
    <ChartFrame
      title="The threshold moves with the inputs lit"
      how="Where the board starts saying yes, above the model's threshold, for each number of inputs lit. The band around each line is its spread; the grey band is the 8 steps of margin every program keeps."
      legend={[
        { label: "1 November", color: DRIFT_COLOUR[0], kind: "line" },
        { label: "3 November", color: DRIFT_COLOUR[1], kind: "line" },
        { label: "every program's 8-step margin", color: "var(--grid)", kind: "rect" },
      ]}
      table={{
        head: ["Inputs lit", "1 Nov: shift ± spread", "3 Nov: shift ± spread"],
        rows: ns.map((n) => [n, `${signed(DRIFT[0].mu[n])} ± ${DRIFT[0].sigma[n]}`, `${signed(DRIFT[1].mu[n])} ± ${DRIFT[1].sigma[n]}`]),
        numeric: [false, true, true],
      }}
      source={
        <>
          In wiper steps: one step is the smallest change a weight can make. 1 Nov: {DRIFT[0].detail}; 3 Nov: {DRIFT[1].detail}. The lab&apos;s
          simulated board draws its answers from these two tables, and the touchscreen now measures the drift at boot.
        </>
      }
    >
      {({ width, tip }) => <DriftPlot width={width} tip={tip} />}
    </ChartFrame>
  );
}

const NS = [1, 2, 3, 4, 5, 6, 7, 8, 9];

// The drift's plot, with a crosshair that snaps to the nearest input count.
function DriftPlot({ width, tip }: { width: number; tip: ShowTip }) {
  const [at, setAt] = useState<number | null>(null);
  const left = 46;
  const right = 62;
  const top = 14;
  const plotH = 250;
  const x = linear(1, 9, left + 10, width - right);
  const y = linear(-25, 80, top + plotH, top);
  const H = top + plotH + 46;
  const line = (k: number) => NS.map((n, i) => `${i ? "L" : "M"}${x(n)},${y(DRIFT[k].mu[n])}`).join(" ");
  const band = (k: number) =>
    NS.map((n, i) => `${i ? "L" : "M"}${x(n)},${y(DRIFT[k].mu[n] + DRIFT[k].sigma[n])}`).join(" ") +
    " " +
    [...NS].reverse().map((n) => `L${x(n)},${y(DRIFT[k].mu[n] - DRIFT[k].sigma[n])}`).join(" ") +
    " Z";
  const show = (n: number | null) => {
    setAt(n);
    if (n === null) return tip(null);
    tip({
      x: x(n),
      y: y(Math.max(DRIFT[0].mu[n], DRIFT[1].mu[n])),
      value: `${n} ${n === 1 ? "input" : "inputs"} lit`,
      label: `1 Nov: ${signed(DRIFT[0].mu[n])} ± ${DRIFT[0].sigma[n]} steps`,
      more: [`3 Nov: ${signed(DRIFT[1].mu[n])} ± ${DRIFT[1].sigma[n]} steps`],
    });
  };
  const nearest = (e: React.PointerEvent<SVGRectElement>) => {
    const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
    const px = e.clientX - r.left;
    return Math.max(1, Math.min(9, Math.round(1 + ((px - x(1)) / (x(9) - x(1))) * 8)));
  };
  return (
    <svg width={width} height={H} role="group" aria-label="The relay board's threshold shift against the number of inputs lit, measured on 1 and 3 November">
      <rect x={left} y={y(8)} width={width - right - left} height={y(-8) - y(8)} fill="var(--grid)" opacity={0.7} />
      {ticks(-25, 80, 6).map((t) => (
        <g key={t}>
          <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className={s.grid} />
          <text x={left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className={s.tick}>
            {t > 0 ? `+${t}` : t}
          </text>
        </g>
      ))}
      <line x1={left} x2={width - right} y1={y(0)} y2={y(0)} stroke="var(--axis)" />
      {NS.map((n) => (
        <text key={n} x={x(n)} y={top + plotH + 18} textAnchor="middle" className={s.tick}>
          {n}
        </text>
      ))}
      <line x1={left} x2={width - right} y1={top + plotH} y2={top + plotH} className={s.axis} />
      <text x={width - right} y={top + plotH + 38} textAnchor="end" className={s.axisTitle}>
        inputs lit
      </text>
      <text x={left + 4} y={top + 10} className={s.axisTitle}>
        steps above the model&apos;s threshold
      </text>
      {at !== null && <line x1={x(at)} x2={x(at)} y1={top} y2={top + plotH} stroke="var(--soft)" strokeWidth={1} />}
      {[0, 1].map((k) => (
        <g key={k}>
          <path d={band(k)} fill={DRIFT_COLOUR[k]} opacity={0.1} />
          <path d={line(k)} fill="none" stroke={DRIFT_COLOUR[k]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {NS.map((n) => (
            <circle key={n} cx={x(n)} cy={y(DRIFT[k].mu[n])} r={at === n ? 5.5 : 4} fill={DRIFT_COLOUR[k]} className={s.ring} />
          ))}
          <text x={x(9) + 10} y={y(DRIFT[k].mu[9])} dominantBaseline="middle" className={s.valueLabel}>
            {DRIFT[k].label}
          </text>
        </g>
      ))}
      <rect
        className={s.hit}
        x={left}
        y={top}
        width={width - right - left}
        height={plotH}
        onPointerMove={(e) => show(nearest(e))}
        onPointerLeave={() => show(null)}
      />
      {/* Keyboard: one stop per input count. */}
      {NS.map((n) => (
        <g
          key={n}
          tabIndex={0}
          role="img"
          aria-label={`${n} inputs lit: 1 November ${signed(DRIFT[0].mu[n])} plus or minus ${DRIFT[0].sigma[n]} steps; 3 November ${signed(DRIFT[1].mu[n])} plus or minus ${DRIFT[1].sigma[n]}`}
          onFocus={() => show(n)}
          onBlur={() => show(null)}
        >
          <rect className={s.hit} x={x(n) - 3} y={top + plotH - 6} width={6} height={6} pointerEvents="none" />
        </g>
      ))}
    </svg>
  );
}

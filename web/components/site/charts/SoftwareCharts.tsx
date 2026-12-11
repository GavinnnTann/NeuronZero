"use client";
// The software chapter's charts: each digit's detector on two kinds of
// input (a dumbbell per digit), and the lab's five CNNs (accuracy against
// the time a digit takes on the board).
import { DETECTORS, NETWORKS } from "@/lib/site/data";
import { ChartFrame, linear, markProps, ticks } from "./kit";
import s from "./charts.module.css";

const PIX = "var(--seq-3)";
const FEAT = "var(--seq-5)";

export function DetectorChart() {
  const mean = (k: "pixels" | "features") => DETECTORS.reduce((a, d) => a + d[k], 0) / DETECTORS.length;
  return (
    <ChartFrame
      title="Ten detectors, two kinds of input"
      how="Each digit's detector, scored on the MNIST test set: on the drawing's 3x3 pixels, and on nine measurements of it, through the same nine relays. The tick is the best any rule of nine pixels could do."
      legend={[
        { label: "3x3 pixels", color: PIX },
        { label: "nine features", color: FEAT },
        { label: "best any 3x3 rule", color: "var(--soft)", kind: "tick" },
      ]}
      table={{
        head: ["Digit", "3x3 pixels", "Best any 3x3 rule", "Nine features"],
        rows: DETECTORS.map((d) => [d.digit, `${d.pixels.toFixed(1)}%`, `${d.best.toFixed(1)}%`, `${d.features.toFixed(1)}%`]),
        numeric: [false, true, true, true],
      }}
      source={
        <>
          Balanced accuracy: the mean of the hit rate on the digit and the reject rate on the other nine. Means {mean("pixels").toFixed(1)}% and{" "}
          {mean("features").toFixed(1)}%. From <code>docs/details.md</code> and the CYD&apos;s program tables.
        </>
      }
    >
      {({ width, tip }) => {
        const labelW = 64;
        const rowH = 30;
        const top = 6;
        const right = 16;
        const x = linear(60, 100, labelW, width - right);
        const axisY = top + 10 * rowH + 6;
        const H = axisY + 36;
        return (
          <svg width={width} height={H} role="group" aria-label="Each digit detector's accuracy on 3x3 pixels and on nine features">
            {ticks(60, 100, 8).map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={top} y2={axisY} className={s.grid} />
                <text x={x(t)} y={axisY + 18} textAnchor="middle" className={s.tick}>
                  {t}%
                </text>
              </g>
            ))}
            <line x1={labelW} x2={width - right} y1={axisY} y2={axisY} className={s.axis} />
            {DETECTORS.map((d, i) => {
              const y = top + i * rowH + rowH / 2;
              const make = () => ({
                x: x(d.features),
                y,
                value: `${d.pixels.toFixed(1)}% to ${d.features.toFixed(1)}%`,
                label: `The ${d.digit} detector: 3x3 pixels to nine features`,
                more: [`Best any 3x3 rule: ${d.best.toFixed(1)}%`],
              });
              return (
                <g key={d.digit} {...markProps(tip, make, `Digit ${d.digit}: ${d.pixels.toFixed(1)}% on pixels, ${d.features.toFixed(1)}% on features, best 3x3 rule ${d.best.toFixed(1)}%`)}>
                  <rect className={s.hit} x={0} y={y - rowH / 2} width={width} height={rowH} />
                  <text x={8} y={y} className={s.rowLabel} dominantBaseline="middle">
                    {d.digit}
                  </text>
                  <line x1={x(d.pixels)} x2={x(d.features)} y1={y} y2={y} stroke="var(--edge)" strokeWidth={3} strokeLinecap="round" />
                  <line x1={x(d.best)} x2={x(d.best)} y1={y - 8} y2={y + 8} stroke="var(--soft)" strokeWidth={2} />
                  <circle cx={x(d.pixels)} cy={y} r={6} fill={PIX} className={s.ring} />
                  <circle cx={x(d.features)} cy={y} r={6} fill={FEAT} className={s.ring} />
                </g>
              );
            })}
          </svg>
        );
      }}
    </ChartFrame>
  );
}

// Where each network's label sits beside its point, so none collide.
const PLACE: Record<string, { dx: number; dy: number; anchor: "start" | "end" }> = {
  "g24_c8-16_d128-64_corrected": { dx: -12, dy: -2, anchor: "end" },
  "g24_c8-16_d128-64_measured": { dx: -12, dy: 0, anchor: "end" },
  "g12_c8-16_d128-64_corrected": { dx: 12, dy: -12, anchor: "start" },
  "g12_c8-16_d128-64": { dx: 12, dy: 14, anchor: "start" },
  "g16_c4-8_d64_edges": { dx: -12, dy: 14, anchor: "end" },
};

const LABEL: Record<string, string> = {
  "g24_c8-16_d128-64_corrected": "24 × 24, for a corrected board",
  "g24_c8-16_d128-64_measured": "24 × 24, for the board as it is",
  "g12_c8-16_d128-64_corrected": "12 × 12, the CYD's own",
  "g12_c8-16_d128-64": "12 × 12, first on the relays",
  "g16_c4-8_d64_edges": "16 × 16, edge kernels first",
};

export function CnnChart() {
  return (
    <ChartFrame
      title="Five CNNs, one neuron"
      how="Each network the lab carries: its accuracy on the MNIST test set, against how long one digit took on the board when the network was trained. The two that ran on the real relays are in yellow."
      legend={[
        { label: "ran on the real relays", color: "var(--accent)" },
        { label: "the others", color: "var(--s1)" },
      ]}
      table={{
        head: ["Network", "MNIST", "Questions a digit", "Board time a digit"],
        rows: NETWORKS.map((n) => [n.title, `${n.accuracy.toFixed(1)}%`, Math.round(n.questions).toLocaleString("en-GB"), `${n.seconds.toFixed(0)} s`]),
        numeric: [false, true, true, true],
      }}
      source={
        <>
          From <code>cnn/train.py</code>, via <code>public/models/index.json</code>: the MNIST test set read as the board reads it, with the model
          answering. Board time is the mean over 200 test digits at the November pace, 24 ms for the inputs to settle; since 8 December the
          firmware waits 48 ms, so a reading now takes longer.
        </>
      }
    >
      {({ width, tip }) => {
        const left = 52;
        const right = 20;
        const top = 18;
        const plotH = 250;
        const x = linear(0, 110, left, width - right);
        const y = linear(84, 96, top + plotH, top);
        const H = top + plotH + 44;
        return (
          <svg width={width} height={H} role="group" aria-label="MNIST accuracy against board time for the lab's five CNNs">
            {ticks(84, 96, 6).map((t) => (
              <g key={t}>
                <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} className={s.grid} />
                <text x={left - 8} y={y(t)} textAnchor="end" dominantBaseline="middle" className={s.tick}>
                  {t}%
                </text>
              </g>
            ))}
            {ticks(0, 110, width < 520 ? 4 : 8).map((t) => (
              <text key={t} x={x(t)} y={top + plotH + 18} textAnchor="middle" className={s.tick}>
                {t} s
              </text>
            ))}
            <line x1={left} x2={width - right} y1={top + plotH} y2={top + plotH} className={s.axis} />
            <text x={width - right} y={top + plotH + 38} textAnchor="end" className={s.axisTitle}>
              board time for one digit
            </text>
            {NETWORKS.map((n) => {
              const px = x(n.seconds);
              const py = y(n.accuracy);
              const p = PLACE[n.name] ?? { dx: 12, dy: 0, anchor: "start" as const };
              const make = () => ({
                x: px,
                y: py,
                value: `${n.accuracy.toFixed(1)}% in ${n.seconds.toFixed(0)} s`,
                label: n.title,
                more: [`${Math.round(n.questions).toLocaleString("en-GB")} questions a digit`, n.onRelays ?? n.note],
              });
              return (
                <g key={n.name} {...markProps(tip, make, `${n.title}: ${n.accuracy.toFixed(1)}% of MNIST, ${n.seconds.toFixed(0)} seconds a digit on the board`)}>
                  <circle className={s.hit} cx={px} cy={py} r={14} />
                  <circle cx={px} cy={py} r={7} fill={n.onRelays ? "var(--accent)" : "var(--s1)"} className={s.ring} />
                  <text x={px + p.dx} y={py + p.dy} textAnchor={p.anchor} dominantBaseline="middle" className={s.valueLabel}>
                    {LABEL[n.name] ?? n.short}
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

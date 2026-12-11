"use client";
// The neuron, to try. Nine inputs in the 3x3 the relays sit in, each with the
// weight the CYD writes onto the pots for one digit's detector; the bias;
// the node z; and K10 - MATCH - lit when z > 0. Under it, all 512 inputs at
// once, grouped by how many are lit, yellow where this program fires.
// Lit inputs are cyan and MATCH yellow, as in the lab's relay board.
import { useEffect, useMemo, useRef, useState } from "react";
import { biasOf, nodeSteps, popcount, weightsOf } from "@/lib/cyd/neuron";
import { PROGRAMS } from "@/lib/cyd/tables";
import s from "./playground.module.css";

// Each digit's own 3x3 frame, the one LTspice fired it on
// (docs/simulation_report.md, 6.2): P0..P8, row by row from the top left.
const OWN = ["111101111", "010010010", "011011111", "011011111", "011111010", "011110110", "010111111", "111011010", "111110110", "111111010"];
const bitsOf = (p: string) => [...p].reduce((b, c, i) => b | (c === "1" ? 1 << i : 0), 0);
const signed = (v: number) => (v > 0 ? `+${v}` : v < 0 ? `−${-v}` : "0");

// The 512 inputs in ten groups by how many are lit, nine to a row.
const GROUPS = Array.from({ length: 10 }, (_, n) => Array.from({ length: 512 }, (_, v) => v).filter((v) => popcount(v) === n));
const PER_ROW = 9;
const TALL = Math.max(...GROUPS.map((g) => Math.ceil(g.length / PER_ROW)));
const CELL = 6;
const GAP = 1;
const GROUP_GAP = 7;
const GROUP_W = PER_ROW * (CELL + GAP) - GAP;
const MAP_W = 10 * GROUP_W + 9 * GROUP_GAP;
const MAP_H = TALL * (CELL + GAP) - GAP;
// Where each input sits: its group's column, standing on a shared baseline.
const POS = Array.from({ length: 512 }, (_, v) => {
  const n = popcount(v);
  const k = GROUPS[n].indexOf(v);
  return { x: n * (GROUP_W + GROUP_GAP) + (k % PER_ROW) * (CELL + GAP), y: MAP_H - (Math.floor(k / PER_ROW) + 1) * (CELL + GAP) + GAP };
});

// Relay clicks, synthesised: a short burst of filtered noise and a thump.
class Clicks {
  private ctx: AudioContext | null = null;
  private noise: AudioBuffer | null = null;
  on = false;

  enable() {
    this.ctx ??= new AudioContext();
    if (!this.noise) {
      const n = Math.round(this.ctx.sampleRate * 0.05);
      this.noise = this.ctx.createBuffer(1, n, this.ctx.sampleRate);
      const d = this.noise.getChannelData(0);
      for (let i = 0; i < n; i++) d[i] = (Math.random() * 2 - 1) * Math.exp(-i / (n / 6));
    }
    void this.ctx.resume();
    this.on = true;
  }

  play(strong: boolean, delay = 0) {
    const ctx = this.ctx;
    if (!this.on || !ctx || !this.noise) return;
    const t = ctx.currentTime + delay;
    const src = ctx.createBufferSource();
    src.buffer = this.noise;
    const band = ctx.createBiquadFilter();
    band.type = "bandpass";
    band.frequency.value = strong ? 2300 : 3400;
    band.Q.value = 1.4;
    const g = ctx.createGain();
    g.gain.setValueAtTime(strong ? 0.45 : 0.2, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + 0.03);
    src.connect(band).connect(g).connect(ctx.destination);
    src.start(t);
    src.stop(t + 0.05);
    const o = ctx.createOscillator();
    o.frequency.setValueAtTime(strong ? 150 : 210, t);
    o.frequency.exponentialRampToValueAtTime(55, t + 0.035);
    const og = ctx.createGain();
    og.gain.setValueAtTime(strong ? 0.22 : 0.08, t);
    og.gain.exponentialRampToValueAtTime(0.001, t + 0.045);
    o.connect(og).connect(ctx.destination);
    o.start(t);
    o.stop(t + 0.05);
  }
}

export default function Playground() {
  const [digit, setDigit] = useState(0);
  const [bits, setBits] = useState(0); // the inputs held
  const [peek, setPeek] = useState<number | null>(null); // an input the map is pointing at
  const [sound, setSound] = useState(false);
  const clicks = useRef<Clicks | null>(null);
  const touched = useRef(false);

  const codes = PROGRAMS[0][digit];
  const w = useMemo(() => weightsOf(codes), [codes]);
  const bias = biasOf(codes);
  const shown = peek ?? bits;
  const z = nodeSteps(codes, shown);
  const fires = z > 0;
  const lit = popcount(shown);
  const sum = z - bias;
  const lo = bias + w.reduce((a, v) => a + Math.min(v, 0), 0);
  const hi = bias + w.reduce((a, v) => a + Math.max(v, 0), 0);
  const reach = Math.max(Math.abs(lo), Math.abs(hi), 1);
  const fireCount = useMemo(() => Array.from({ length: 512 }, (_, v) => nodeSteps(codes, v) > 0).filter(Boolean).length, [codes]);

  // Once, on arrival: the "0" detector's own frame closes relay by relay and
  // the sum climbs past the threshold. Skipped for reduced motion, and the
  // moment anyone touches the neuron.
  useEffect(() => {
    const target = bitsOf(OWN[0]);
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setBits(target);
      return;
    }
    const order = [0, 1, 2, 3, 4, 5, 6, 7, 8].filter((i) => target & (1 << i));
    const timers = order.map((i, k) =>
      window.setTimeout(() => {
        if (!touched.current) setBits((b) => b | (1 << i));
      }, 700 + k * 170),
    );
    return () => timers.forEach(clearTimeout);
  }, []);

  const audio = () => (clicks.current ??= new Clicks());

  const commit = (next: number, prevFires: boolean) => {
    touched.current = true;
    const changed = next ^ bits;
    const c = audio();
    if (changed) c.play((next & changed) !== 0);
    const nowFires = nodeSteps(codes, next) > 0;
    if (nowFires !== prevFires) c.play(true, 0.012 * 3); // K10, a rank or two later
    setBits(next);
  };

  const toggle = (i: number) => commit(bits ^ (1 << i), nodeSteps(codes, bits) > 0);

  const pickDigit = (d: number) => {
    touched.current = true;
    const before = nodeSteps(codes, bits) > 0;
    const next = bitsOf(OWN[d]);
    setDigit(d);
    setPeek(null);
    setBits(next);
    const c = audio();
    if (next !== bits) c.play(true);
    if (nodeSteps(PROGRAMS[0][d], next) > 0 !== before) c.play(true, 0.036);
  };

  const flipSound = () => {
    const c = audio();
    if (sound) c.on = false;
    else c.enable();
    setSound(!sound);
  };

  // The map: every input once, and which one is under the pointer.
  const svg = useRef<SVGSVGElement>(null);
  const cells = useMemo(
    () => POS.map(({ x, y }, v) => <rect key={v} x={x} y={y} width={CELL} height={CELL} rx={1} className={nodeSteps(codes, v) > 0 ? s.fire : s.hold} />),
    [codes],
  );
  const pointAt = (e: { clientX: number; clientY: number }) => {
    const r = svg.current!.getBoundingClientRect();
    const px = ((e.clientX - r.left) / r.width) * MAP_W;
    const py = ((e.clientY - r.top) / r.height) * (MAP_H + 14);
    const n = Math.floor(px / (GROUP_W + GROUP_GAP));
    if (n < 0 || n > 9 || py > MAP_H) return null;
    const gx = px - n * (GROUP_W + GROUP_GAP);
    if (gx > GROUP_W) return null;
    const col = Math.floor(gx / (CELL + GAP));
    const row = Math.floor((MAP_H - py) / (CELL + GAP));
    return GROUPS[n][row * PER_ROW + col] ?? null;
  };

  return (
    <div className={s.panel}>
      <div className={s.top}>
        <h2 className={s.heading}>Try the neuron</h2>
        <button type="button" className={`${s.sound} ${sound ? s.soundOn : ""}`} aria-pressed={sound} onClick={flipSound}>
          {sound ? "Relay sound on" : "Relay sound off"}
        </button>
      </div>

      <div className={s.program}>
        <span id="pg-digit">Programmed to find</span>
        <div className={s.digits} role="group" aria-labelledby="pg-digit">
          {PROGRAMS[0].map((_, d) => (
            <button key={d} type="button" aria-pressed={digit === d} className={digit === d ? s.digitOn : ""} onClick={() => pickDigit(d)}>
              {d}
            </button>
          ))}
        </div>
      </div>

      <div className={s.body}>
        <div className={s.grid} role="group" aria-label="The nine inputs: press to light or dark each one">
          {w.map((wi, i) => {
            const on = (shown >> i) & 1;
            return (
              <button
                key={i}
                type="button"
                className={`${s.cell} ${on ? s.cellOn : ""}`}
                aria-pressed={!!on}
                aria-label={`Input ${i + 1}, row ${Math.floor(i / 3) + 1} column ${(i % 3) + 1}, weight ${signed(wi)}`}
                onClick={() => toggle(i)}
              >
                <span className={s.lamp} aria-hidden="true" />
                <span className={`${s.weight} ${wi < 0 ? s.neg : wi > 0 ? s.pos : ""}`}>{signed(wi)}</span>
                <span className={s.bar} aria-hidden="true">
                  <i style={{ width: `${(Math.abs(wi) / 112) * 100}%` }} className={wi < 0 ? s.negBar : s.posBar} />
                </span>
              </button>
            );
          })}
        </div>

        <div className={s.sum}>
          <dl className={s.rows}>
            <div>
              <dt>Bias</dt>
              <dd>{signed(bias)}</dd>
            </div>
            <div>
              <dt>
                {lit} {lit === 1 ? "input" : "inputs"} lit
              </dt>
              <dd>{signed(sum)}</dd>
            </div>
            <div className={s.total}>
              <dt>Node z</dt>
              <dd>{signed(z)}</dd>
            </div>
          </dl>
          <div className={s.track} aria-hidden="true">
            <span className={s.threshold} />
            <span className={s.marker} style={{ left: `${50 + (50 * Math.max(-1, Math.min(1, z / reach)))}%` }} />
          </div>
          <div className={s.out} aria-live="polite">
            <span className={`${s.k10} ${fires ? s.k10On : ""}`} aria-hidden="true" />
            <span>
              <strong>{fires ? "MATCH lit" : "MATCH dark"}</strong>
              <br />
              <span className={s.verdict}>{fires ? `z > 0: it reads as a ${digit}` : `z ≤ 0: not a ${digit}`}</span>
            </span>
          </div>
        </div>
      </div>

      <div className={s.map}>
        <svg
          ref={svg}
          viewBox={`0 0 ${MAP_W} ${MAP_H + 14}`}
          className={s.mapSvg}
          role="img"
          aria-label={`All 512 inputs, grouped by how many are lit: ${fireCount} of them light MATCH for the ${digit} program`}
          onPointerMove={(e) => setPeek(pointAt(e))}
          onPointerLeave={() => setPeek(null)}
          onClick={(e) => {
            const v = pointAt(e);
            if (v !== null) {
              setPeek(null);
              commit(v, nodeSteps(codes, bits) > 0);
            }
          }}
        >
          {cells}
          <rect x={POS[shown].x - 1.5} y={POS[shown].y - 1.5} width={CELL + 3} height={CELL + 3} rx={2} className={s.here} />
          {GROUPS.map((_, n) => (
            <text key={n} x={n * (GROUP_W + GROUP_GAP) + GROUP_W / 2} y={MAP_H + 12} className={s.groupLabel}>
              {n}
            </text>
          ))}
        </svg>
        <p className={s.mapNote}>
          <strong>
            {fireCount} of the 512 inputs
          </strong>{" "}
          light MATCH for this program, grouped by how many inputs are lit, 0 to 9. LTspice, the FPGA&apos;s Verilog and the
          chip give this same map in simulation. The relay board differs on 2-4% of answers: its threshold drifts.
        </p>
      </div>
    </div>
  );
}

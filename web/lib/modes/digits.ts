// The digit screens. SCAN: one neuron reads any digit - the drawing's nine
// features held on the relays while the ten digit programs take turns on
// the pots, then head-to-heads between the ones that matched. 3x3 and FEAT:
// one digit's detector, on the drawing's 3x3 pixels or its nine features.
import type { Stroke } from "../sensor.ts";
import { FEATURE_NAMES, pixels, type Sensed, screenInk, sense, sensedFrom } from "../cyd/features.ts";
import { nodeSteps } from "../cyd/neuron.ts";
import { ACCURACY_PERMILLE, PAIR_PROGRAMS, PROGRAMS } from "../cyd/tables.ts";
import { Base } from "./engine.ts";

const pairIndex = (a: number, b: number) => a * 9 - (a * (a - 1)) / 2 + b - a - 1;
const SCAN_DWELL_MS = 150; // each answer stays up this long
const BLANK_MS = 30; // 3x3 and FEAT present a frame: blank, then the bits
const SETTLE_MS = 40;

export type Lamp = "idle" | "yes" | "no" | "challenging" | "won" | "lost";

export class ScanEngine extends Base {
  labels = FEATURE_NAMES;
  strokes: Stroke[] = []; // the drawing, kept while the tab is away
  sensed: Sensed | null = null;
  lamps: Lamp[] = Array(10).fill("idle");
  asking = -1; // the digit whose program is on the pots
  pair: [number, number] | null = null; // a head-to-head on the pots
  answer: number | null = null; // -1: none matched
  note = "draw any digit, then GO";
  private queue: (() => number)[] = [];

  // What the sensor makes of the drawing, before GO.
  preview(strokes: Stroke[]) {
    this.strokes = strokes;
    this.sensed = sense(strokes);
    this.lamps.fill("idle");
    this.answer = null;
    this.changed();
  }

  go(strokes: Stroke[]) {
    this.strokes = strokes;
    this.sensed = sense(strokes);
    this.lamps.fill("idle");
    this.answer = null;
    this.pair = null;
    this.relay.count();
    if (this.sensed.blank) {
      this.note = "draw something first";
      this.changed();
      return;
    }
    const bits = this.sensed.bits;
    const matched: number[] = [];
    this.queue = PROGRAMS[1].map((codes, d) => () => {
      this.asking = d;
      this.relay.program = `"${d}" FEAT`;
      const yes = this.relay.ask(codes, bits);
      this.lamps[d] = yes ? "yes" : "no";
      if (yes) matched.push(d);
      if (d === 9) this.settle(matched, bits);
      return this.relay.ms + SCAN_DWELL_MS;
    });
    this.note = "asking all ten programs ...";
    this.changed();
  }

  // More than one match: the first holds, each later one challenges it.
  private settle(matched: number[], bits: number) {
    let found = matched.length ? matched[0] : -1;
    for (const c of matched.slice(1))
      this.queue.push(() => {
        const [a, b] = [Math.min(found, c), Math.max(found, c)];
        this.asking = -1;
        this.pair = [a, b];
        this.lamps[found] = this.lamps[c] = "challenging";
        this.relay.program = `"${a}" or "${b}"?`;
        const yes = this.relay.ask(PAIR_PROGRAMS[pairIndex(a, b)], bits);
        const winner = yes ? a : b;
        this.lamps[winner === found ? c : found] = "lost";
        this.lamps[winner] = "won";
        found = winner;
        return this.relay.ms + SCAN_DWELL_MS;
      });
    this.queue.push(() => {
      this.asking = -1;
      this.pair = null;
      if (found >= 0) this.lamps[found] = "won";
      this.answer = found;
      this.note = found < 0 ? "no digit - none of 10 matched" : `it's a ${found}, ${matched.length} of 10 matched`;
      this.relay.park();
      return 0;
    });
  }

  clear() {
    this.queue = [];
    this.strokes = [];
    this.sensed = null;
    this.lamps.fill("idle");
    this.asking = -1;
    this.pair = null;
    this.answer = null;
    this.note = "draw any digit, then GO";
    this.relay.park();
    this.changed();
  }

  get busy() {
    return this.queue.length > 0;
  }

  tick(): number | null {
    const step = this.queue.shift();
    if (!step) return null;
    const ms = step();
    this.changed();
    return ms;
  }

  // The CYD's own scan (cyd/src/main.cpp scan()).
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    if (w[0] === "sensed") this.sensed = sensedFrom(w);
    else if (w[0] === "scanstart") {
      this.lamps.fill("idle");
      this.answer = null;
      this.pair = null;
      this.note = "asking all ten programs ...";
    } else if (w[0] === "scan") {
      this.asking = n[0];
      this.lamps[n[0]] = n[1] ? "yes" : "no";
    } else if (w[0] === "scanpair") {
      const [found, c, winner] = n;
      this.asking = -1;
      this.pair = [Math.min(found, c), Math.max(found, c)];
      this.lamps[winner === found ? c : found] = "lost";
      this.lamps[winner] = "won";
    } else if (w[0] === "scanend") {
      this.asking = -1;
      this.pair = null;
      this.answer = n[0];
      if (n[0] >= 0) this.lamps[n[0]] = "won";
      this.note = n[0] < 0 ? "no digit - none of 10 matched" : `it's a ${n[0]}`;
    }
    this.changed();
  }
}

export class ClassifyEngine extends Base {
  kind: 0 | 1; // 3x3 pixels, or the nine features
  labels: string[];
  selected = 0;
  strokes: Stroke[] = [];
  bits = 0;
  coverage: number[] = Array(9).fill(0); // 3x3: each block's ink
  sensed: Sensed | null = null; // FEAT
  verdict: { match: boolean; model: boolean } | null = null;
  note = "";
  private pending = false;

  constructor(kind: 0 | 1) {
    super();
    this.kind = kind;
    this.labels = kind === 0 ? ["P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"] : FEATURE_NAMES;
    this.note = this.programLabel();
  }

  programLabel() {
    return `"${this.selected}" ${this.kind ? "FEAT" : "3x3"}  ${(ACCURACY_PERMILLE[this.kind][this.selected] / 10).toFixed(1)}% MNIST`;
  }

  select(d: number) {
    this.selected = d;
    this.verdict = null;
    this.note = this.programLabel();
    this.relay.program = `"${d}" ${this.kind ? "FEAT" : "3x3"}`;
    this.changed();
  }

  // The drawing reduced to nine bits; GO asks the board.
  read(strokes: Stroke[], size: number) {
    this.strokes = strokes;
    if (this.kind === 0) {
      const p = pixels(screenInk(strokes, size));
      this.bits = p.bits;
      this.coverage = p.coverage;
    } else {
      this.sensed = sense(strokes);
      this.bits = this.sensed.bits;
    }
    this.verdict = null;
    this.changed();
  }

  go(strokes: Stroke[], size: number) {
    this.read(strokes, size);
    this.pending = true;
  }

  clear() {
    this.strokes = [];
    this.bits = 0;
    this.coverage.fill(0);
    this.sensed = null;
    this.verdict = null;
    this.note = this.programLabel();
    this.relay.park();
    this.changed();
  }

  tick(): number | null {
    if (!this.pending) return null;
    this.pending = false;
    const codes = PROGRAMS[this.kind][this.selected];
    this.relay.program = `"${this.selected}" ${this.kind ? "FEAT" : "3x3"}`;
    const match = this.relay.ask(codes, this.bits);
    this.verdict = { match, model: this.relay.last!.model };
    this.note = match === this.verdict.model
      ? `${match ? "MATCH" : "no match"}  "${this.selected}"`
      : `board ${match ? "MATCH" : "no"}, model ${this.verdict.model ? "MATCH" : "no"}`;
    this.changed();
    return BLANK_MS + SETTLE_MS;
  }

  // The CYD's own reading: "classify kind digit bits match [coverage]", and
  // FEAT's "sensed".
  live(w: string[]) {
    if (w[0] === "sensed") this.sensed = sensedFrom(w);
    else if (w[0] === "classify") {
      const n = w.slice(1).map(Number);
      this.selected = n[1];
      this.bits = n[2];
      const model = nodeSteps(PROGRAMS[this.kind][this.selected], this.bits) > 0;
      this.verdict = { match: n[3] === 1, model };
      if (n.length >= 13) this.coverage = n.slice(4, 13).map((v) => v / 1000);
      this.note = `${this.verdict.match ? "MATCH" : "no match"}  "${this.selected}"`;
    }
    this.changed();
  }
}

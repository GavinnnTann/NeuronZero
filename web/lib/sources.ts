// Who answers the questions: the model, a simulated relay board, or the
// real one (serial.ts). The first two are paced at the board's measured
// speed, times the speed setting.
import { type Ask, codes, fires, litCount, nodeSteps, type Neuron, PRESENT_MS, SETTLE_MS, WRITE_MS } from "./net.ts";

// The relay board as measured (cnn/sim.py): with n inputs lit, its
// threshold sits mu[n] steps up, give or take sigma[n].
export interface BoardModel {
  mu: number[];
  sigma: number[];
  // Measured by the CYD (cyd/include/drift.h): the flip point as
  // a * (the lit weights' sizes, summed, steps) + b * (inputs lit) + c. When present
  // it, not mu, is what a correction goes by.
  gain?: { a: number; b: number; c: number };
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const frame = () => new Promise((r) => requestAnimationFrame(() => r(null)));

// Board time slept in frame-sized pieces, so fast speeds stay smooth.
export class Pace {
  speed = 1; // 0: as fast as the page can draw
  stopped = false;
  held = false; // frozen: the reading waits between questions
  private debt = 0;
  private count = 0;
  private lastCodes = "";
  private lastBits = -1;

  // The time this question takes on the board, then wait it out.
  async question(ne: Neuron, bits: number, b: number): Promise<void> {
    while (this.held && !this.stopped) await sleep(50);
    if (this.stopped) throw new Stopped();
    const c = codes(ne, b).join(",");
    const ms = SETTLE_MS + (c !== this.lastCodes ? WRITE_MS : 0) + (bits !== this.lastBits ? PRESENT_MS : 0);
    this.lastCodes = c;
    this.lastBits = bits;
    if (this.speed === 0) {
      if (++this.count % 300 === 0) await frame();
      return;
    }
    this.debt += ms / this.speed;
    if (this.debt >= 16) {
      const wait = this.debt;
      this.debt = 0;
      await sleep(wait);
    }
  }
}

export class Stopped extends Error {
  constructor() {
    super("stopped");
  }
}

export function modelBoard(pace: Pace): Ask {
  return async (ne, bits, b) => {
    await pace.question(ne, bits, b);
    return fires(ne, bits, b);
  };
}

// A board with the measured drift. Deterministic, like the real one: each
// program's threshold for each input pattern is drawn once and kept.
export function simulatedBoard(model: BoardModel, pace: Pace, corrected: boolean, seed = 1): Ask {
  const random = gaussian(seed);
  const tables = new Map<Neuron, Float64Array>();
  return async (ne, bits, b) => {
    await pace.question(ne, bits, b);
    let t = tables.get(ne);
    if (!t) {
      t = new Float64Array(1 << ne.w.length);
      for (let p = 0; p < t.length; p++) {
        const n = litCount(p);
        t[p] = model.mu[n] + model.sigma[n] * random();
        if (corrected) t[p] -= Math.round(model.mu[n]) - 1; // the bias moved by the drift
      }
      tables.set(ne, t);
    }
    return nodeSteps(ne, bits, b) >= t[bits];
  };
}

function gaussian(seed: number): () => number {
  let s = seed >>> 0;
  const uniform = () => {
    s = (s + 0x6d2b79f5) >>> 0; // mulberry32
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return () => Math.sqrt(-2 * Math.log(1 - uniform())) * Math.cos(2 * Math.PI * uniform());
}

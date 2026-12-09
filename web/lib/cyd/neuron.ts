// The relay neuron as the CYD's screens ask it (cyd/include/neuron.h):
// twelve wiper codes - W1-W9, then the bias channels BC, BM, BF on R/8,
// R/2 and R - and nine input bits give the node z in wiper steps, and the
// board lights MATCH when z > 0.
//
// Every mode asks through a Relay, which keeps the last question for the
// neuron panel and counts the board against the model. What answers is the
// model, the board as measured (its threshold drifting with the inputs
// lit), or - over the CYD's link - the relays themselves.
import type { BoardModel } from "../sources.ts";

export type Codes = readonly number[];

export function nodeSteps(codes: Codes, bits: number): number {
  let z = 8 * (codes[9] - 128) + 2 * (codes[10] - 128) + (codes[11] - 128);
  for (let i = 0; i < 9; i++) if (bits & (1 << i)) z += codes[i] - 128;
  return z;
}

// The twelve codes for nine weights and a bias, all in wiper steps: BC takes
// the bias in eights (held to -44..4), BM the rest in twos, BF the last step.
export function build(weight: readonly number[], bias: number): number[] {
  const codes = Array.from({ length: 9 }, (_, i) => 128 + (weight[i] ?? 0));
  const bc = Math.min(Math.max(Math.trunc(bias / 8), -44), 4);
  const rest = bias - 8 * bc;
  codes.push(128 + bc, 128 + Math.trunc(rest / 2), 128 + (rest % 2));
  return codes;
}

// The weights and bias the codes hold, in steps.
export const weightsOf = (codes: Codes) => codes.slice(0, 9).map((c) => c - 128);
export const biasOf = (codes: Codes) => 8 * (codes[9] - 128) + 2 * (codes[10] - 128) + (codes[11] - 128);

export const popcount = (bits: number) => {
  let n = 0;
  for (let b = bits; b; b &= b - 1) n++;
  return n;
};

export type Answerer = (codes: Codes, bits: number) => boolean;

export const modelAnswers: Answerer = (codes, bits) => nodeSteps(codes, bits) > 0;

// The board as measured: with n inputs lit it says yes once z reaches a
// threshold drawn around mu[n], spread sigma[n]. Drawn once per program and
// input pattern, from a hash of the two, so the same question always gets
// the same answer, as on the real board.
export function boardAnswers(model: BoardModel, seed = 1): Answerer {
  const kept = new Map<string, number>();
  return (codes, bits) => {
    const key = `${codes.join(",")}/${bits}`;
    let t = kept.get(key);
    if (t === undefined) {
      const n = popcount(bits);
      t = model.mu[n] + model.sigma[n] * gaussian(hash(key) ^ seed);
      kept.set(key, t);
    }
    return nodeSteps(codes, bits) >= t;
  };
}

function hash(s: string): number {
  let h = 2166136261;
  for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619);
  return h >>> 0;
}

function gaussian(seed: number): number {
  let s = seed >>> 0;
  const uniform = () => {
    s = (s + 0x6d2b79f5) >>> 0; // mulberry32
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  return Math.sqrt(-2 * Math.log(1 - uniform())) * Math.cos(2 * Math.PI * uniform());
}

// Board time, as measured through the host link: new codes onto the pots,
// new bits through the input relays, then K10 following the comparator.
const WRITE_MS = 2;
const PRESENT_MS = 24;
const SETTLE_MS = 12;

export interface Asked {
  codes: number[];
  bits: number;
  z: number;
  match: boolean; // what the board said
  model: boolean; // what it should have
}

export class Relay {
  answer: Answerer = modelAnswers;
  last: Asked | null = null;
  program = ""; // what the pots hold, in words
  asked = 0;
  agreed = 0;
  version = 0;
  ms = 0; // the last question's board time
  private held = "";
  private shown = -1;

  // One question; returns MATCH, and keeps how long the board took.
  ask(codes: Codes, bits: number): boolean {
    return this.record(codes, bits, this.answer(codes, bits));
  }

  // A question and its answer: asked here, or by the CYD, which says so.
  record(codes: Codes, bits: number, match: boolean): boolean {
    const z = nodeSteps(codes, bits);
    this.last = { codes: [...codes], bits, z, match, model: z > 0 };
    this.asked++;
    this.agreed += match === z > 0 ? 1 : 0;
    const key = codes.join(",");
    this.ms = SETTLE_MS + (key !== this.held ? WRITE_MS : 0) + (bits !== this.shown ? PRESENT_MS : 0);
    this.held = key;
    this.shown = bits;
    this.version++;
    return match;
  }

  // Parked between runs: every input dark, every pot at 0.
  park() {
    this.held = "";
    this.shown = 0;
    this.last = null;
    this.version++;
  }

  count() {
    this.asked = this.agreed = 0;
    this.version++;
  }
}

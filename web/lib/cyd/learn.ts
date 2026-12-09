// The perceptron rule run on the board (cyd/include/learn.h): every weight
// starts at 0 and moves 16 steps when the board's own answer is wrong.
import { build, nodeSteps, popcount } from "./neuron.ts";

export const STEP = 16;
export const MAX_W = 112;
const BIAS_MIN = -8 - 27 * STEP;
const BIAS_MAX = -8 + 8 * STEP;
export const CONCEPTS = ["TOP", "LEFT", "MID", "ODD"];
export const CONCEPT_NOTES = [
  "any of the top row lit",
  "more lit on the left than the right",
  "two of the middle row lit",
  "an odd number lit: no single neuron can",
];

export class Perceptron {
  w = Array(9).fill(0);
  bias = -STEP / 2;

  reset() {
    this.w.fill(0);
    this.bias = -STEP / 2;
  }

  codes() {
    return build(this.w, this.bias);
  }

  // The rule: wrong, every lit input's weight and the bias move 16 steps
  // toward the right answer. Returns whether anything moved.
  update(bits: number, said: boolean, want: boolean): boolean {
    if (said === want) return false;
    const d = want ? STEP : -STEP;
    for (let i = 0; i < 9; i++) if (bits & (1 << i)) this.w[i] = Math.min(Math.max(this.w[i] + d, -MAX_W), MAX_W);
    this.bias = Math.min(Math.max(this.bias + d, BIAS_MIN), BIAS_MAX);
    return true;
  }
}

export function teach(k: number, bits: number): boolean {
  switch (k) {
    case 0:
      return (bits & 0x007) !== 0;
    case 1:
      return popcount(bits & 0x049) > popcount(bits & 0x124);
    case 2:
      return popcount(bits & 0x038) >= 2;
    default:
      return (popcount(bits) & 1) === 1;
  }
}

// How many of the 512 patterns the weights get right, by the model.
export function score(p: Perceptron, k: number): number {
  const codes = p.codes();
  let right = 0;
  for (let b = 0; b < 512; b++) right += nodeSteps(codes, b) > 0 === teach(k, b) ? 1 : 0;
  return right;
}

// Conway's Game of Life on a 10 x 10 torus, the relay neuron deciding every
// cell of every generation (cyd/include/life.h). A cell's neighbourhood is
// the nine inputs, P4 the cell; two programs a generation, ENOUGH then
// CROWDED, since the rule is not one threshold.
import { build } from "./neuron.ts";

export const N = 10;
export const CELLS = N * N;
const NEIGHBOUR = 112;
const SELF = 56;
export const ENOUGH = 5;
export const CROWDED = 8;

export const at = (x: number, y: number) => ((y + N) % N) * N + ((x + N) % N);

// The nine inputs for cell (x, y), in reading order: P4 is the cell.
export function neighbourhood(w: Uint8Array, x: number, y: number): number {
  let bits = 0;
  for (let dy = -1; dy <= 1; dy++)
    for (let dx = -1; dx <= 1; dx++) if (w[at(x + dx, y + dy)]) bits |= 1 << ((dy + 1) * 3 + dx + 1);
  return bits;
}

// "2 x neighbours + cell >= threshold"
export function program(threshold: number): number[] {
  return build(Array.from({ length: 9 }, (_, i) => (i === 4 ? SELF : NEIGHBOUR)), -(threshold * SELF - SELF / 2));
}

export const PATTERN_NAMES = ["GLIDE", "SHIP", "OSC", "RPENT", "RAND"];
const PATTERNS: [number, number, string[]][] = [
  [1, 1, [".#.", "..#", "###"]],
  [1, 3, [".#..#", "#....", "#...#", "####."]],
  [1, 1, ["###"]],
  [4, 4, [".##", "##.", ".#."]],
];

function place(w: Uint8Array, [x, y, rows]: [number, number, string[]]) {
  rows.forEach((row, r) => [...row].forEach((ch, c) => ch === "#" && (w[at(x + c, y + r)] = 1)));
}

export function seed(k: number, s: number): Uint8Array {
  const w = new Uint8Array(CELLS);
  if (k < PATTERNS.length) {
    place(w, PATTERNS[k]);
    if (k === 2) place(w, [4, 6, [".###", "###."]]);
    return w;
  }
  s = s >>> 0 || 1;
  for (let i = 0; i < CELLS; i++) {
    s ^= s << 13;
    s ^= s >>> 17;
    s ^= s << 5;
    s >>>= 0;
    w[i] = s % 3 === 0 ? 1 : 0;
  }
  return w;
}

export const population = (w: Uint8Array) => w.reduce((a, b) => a + b, 0);

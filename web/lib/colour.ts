// Blue -> green -> yellow: viridis. In "answers" each layer has its own
// colour, further along the deeper it is; in "sums" every cell is coloured
// by the node it summed, the threshold half way along.
import type { Neuron } from "./net.ts";

export type RGB = [number, number, number];

const VIRIDIS: RGB[] = [
  [68, 1, 84], [72, 40, 120], [62, 73, 137], [49, 104, 142], [38, 130, 142],
  [31, 158, 137], [53, 183, 121], [110, 206, 88], [181, 222, 43], [253, 231, 37],
];

export const OFF: RGB = [26, 35, 72]; // a cell never asked, or a no
export const YELLOW: RGB = [253, 231, 37];
export const EDGE = "#2a3566";
export const DIM = "#8a96b8";
export const TEXT = "#e6ecf5";

export function viridis(t: number): RGB {
  const s = Math.min(Math.max(t, 0), 1) * (VIRIDIS.length - 1);
  const i = Math.min(Math.floor(s), VIRIDIS.length - 2);
  const f = s - i;
  return [0, 1, 2].map((k) => Math.round(VIRIDIS[i][k] * (1 - f) + VIRIDIS[i + 1][k] * f)) as RGB;
}

// Layer d of n: input 0, the last dense layer n - 1.
export const layerColour = (d: number, n: number): RGB => viridis(0.3 + (0.6 * d) / Math.max(n - 1, 1));

// A node of this neuron in steps: below the threshold blue, above it green
// to yellow, scaled by the furthest the neuron can reach either way.
export function sumColour(ne: Neuron, z: number): RGB {
  const reach = Math.max(Math.abs(16 * (ne.lo + ne.b) + 8), Math.abs(16 * (ne.hi + ne.b) + 8), 1);
  return viridis(0.5 + (0.5 * z) / reach);
}

export const css = ([r, g, b]: RGB) => `rgb(${r},${g},${b})`;

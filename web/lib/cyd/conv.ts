// A convolution layer on the relay neuron (cyd/include/conv.h): four 3x3
// edge kernels slid over a 12 x 12 drawing, every output pixel one question.
import { build } from "./neuron.ts";

export const N = 12;
export const KERNELS = 4;
const UNIT = 112;
const FIRE_AT = 2;
export const KERNEL: { name: string; k: number[] }[] = [
  { name: "HORIZ", k: [0, -1, 0, 1, 1, 1, 0, -1, 0] },
  { name: "VERT", k: [0, 1, 0, -1, 1, -1, 0, 1, 0] },
  { name: "DIAG \\", k: [1, 0, -1, 0, 1, 0, -1, 0, 1] },
  { name: "DIAG /", k: [-1, 0, 1, 0, 1, 0, 1, 0, -1] },
];

export const program = (kernel: number) => build(KERNEL[kernel].k.map((v) => v * UNIT), -(FIRE_AT * UNIT - UNIT / 2));

// The patch centred on (x, y); outside the drawing is paper.
export function patch(im: Uint8Array, x: number, y: number): number {
  let bits = 0;
  for (let dy = -1; dy <= 1; dy++)
    for (let dx = -1; dx <= 1; dx++) {
      const u = x + dx;
      const v = y + dy;
      if (u >= 0 && v >= 0 && u < N && v < N && im[v * N + u]) bits |= 1 << ((dy + 1) * 3 + dx + 1);
    }
  return bits;
}

// XOR from the one neuron run three times as two layers
// (cyd/include/xornet.h): H1 = A OR B, H2 = A AND B, OUT = H1 AND NOT H2.
import { build } from "./neuron.ts";

const W = 112;
export const H1 = 0;
export const H2 = 1;
export const OUT = 2;
export const NODE_NAMES = ["OR", "AND", "OUT"];
export const WEIGHT = [[W, W], [W, W], [W, -W]];
export const BIAS = [-W / 2, (-3 * W) / 2, -W / 2];

export const program = (node: number) => build(WEIGHT[node], BIAS[node]);
export const inputs = (a: boolean, b: boolean) => (a ? 1 : 0) | (b ? 2 : 0);

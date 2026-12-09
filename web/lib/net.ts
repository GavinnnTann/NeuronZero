// The relay CNN as the board runs it: cnn/net.py in TypeScript, question
// for question. Every weighted sum is one question to the relay neuron -
// up to nine 0/1 inputs, a program on the pots, MATCH the answer - and the
// host only moves bits between layers. scripts/check.ts holds this to
// net.py's answers on 1,200 MNIST digits.

export const W_MAX = 7; // weight units: 16 wiper steps each, codes 16-240
export const B_MIN = -28; // bias units: 16 b + 8 steps, BC codes 84-132
export const B_MAX = 7;
export const UNIT = 16;
export const FAN_IN = 9;

// Board time a question, measured on the relay board through the host link.
export const WRITE_MS = 2; // twelve codes onto the pots
export const PRESENT_MS = 48; // new bits through the input relays (the CYD's inputSettleMs)
export const SETTLE_MS = 12; // K10 follows the comparator

export type ConvTap = [number, number, number]; // channel, dy, dx

export interface Neuron {
  taps: (number | ConvTap)[];
  w: number[];
  b: number;
  live: number; // inputs with a weight: if none is lit, the bias answers
  lo: number; // the smallest and largest w . x any input can make
  hi: number;
}

export interface Layer {
  kind: "conv" | "dense" | "readout";
  name: string;
  li: number; // index among layers of its kind
  neurons: Neuron[];
}

export interface Net {
  name: string;
  grid: number;
  convs: Layer[];
  denses: Layer[];
  readout: Layer;
}

interface NetJson {
  meta: { grid: number };
  layers: { type: string; name: string; kernels?: RawNeuron[]; neurons?: RawNeuron[] }[];
}
interface RawNeuron {
  taps: (number | ConvTap)[];
  w: number[];
  b: number;
}

function neuron(r: RawNeuron): Neuron {
  let live = 0;
  let lo = 0;
  let hi = 0;
  r.w.forEach((v, i) => {
    if (v) live |= 1 << i;
    if (v < 0) lo += v;
    else hi += v;
  });
  return { taps: r.taps, w: r.w, b: r.b, live, lo, hi };
}

export function parseNet(name: string, json: NetJson): Net {
  const convs: Layer[] = [];
  const denses: Layer[] = [];
  let readout: Layer | null = null;
  for (const lay of json.layers) {
    if (lay.type === "conv") {
      convs.push({ kind: "conv", name: lay.name, li: convs.length, neurons: lay.kernels!.map(neuron) });
    } else if (lay.type === "dense") {
      denses.push({ kind: "dense", name: lay.name, li: denses.length, neurons: lay.neurons!.map(neuron) });
    } else {
      readout = { kind: "readout", name: lay.name, li: 0, neurons: lay.neurons!.map(neuron) };
    }
  }
  if (!readout) throw new Error(`${name}: no readout`);
  return { name, grid: json.meta.grid, convs, denses, readout };
}

// neuron::build in cyd/include/neuron.h: weights and bias in steps, twelve codes.
export function build(weight: number[], bias: number): number[] {
  const bc = Math.max(-44, Math.min(4, Math.trunc(bias / 8)));
  const rest = bias - 8 * bc;
  const bm = Math.trunc(rest / 2);
  return [...weight.map((w) => 128 + w), 128 + bc, 128 + bm, 128 + rest - 2 * bm];
}

export function weightSteps(ne: Neuron): number[] {
  const out = ne.w.map((v) => UNIT * v);
  while (out.length < FAN_IN) out.push(0);
  return out;
}

export function codes(ne: Neuron, b: number = ne.b, shift = 0): number[] {
  return build(weightSteps(ne), UNIT * b + UNIT / 2 + shift);
}

export function sum(ne: Neuron, bits: number): number {
  let z = 0;
  for (let i = 0; i < ne.w.length; i++) if (bits & (1 << i)) z += ne.w[i];
  return z;
}

export const fires = (ne: Neuron, bits: number, b: number = ne.b) => sum(ne, bits) + b >= 0;

// The summing node in wiper steps, as the CYD's nodeSteps reads it.
export const nodeSteps = (ne: Neuron, bits: number, b: number = ne.b) =>
  UNIT * (sum(ne, bits) + b) + UNIT / 2;

export const litCount = (bits: number) => {
  let n = 0;
  for (let v = bits; v; v &= v - 1) n++;
  return n;
};

export interface Question {
  kind: Layer["kind"];
  layer: string;
  li: number;
  index: number; // which neuron of the layer
  bits: number;
  b: number; // the bias it was asked with
  answer: boolean;
  asked: boolean; // false: nothing weighted was lit, the bias answered
  y: number; // conv: the window's centre on the layer's input
  x: number;
  z: number; // the node, in steps, as the model sums it
}

// The board: MATCH for one question. May take its time.
export type Ask = (ne: Neuron, bits: number, b: number) => boolean | Promise<boolean>;

export const modelAsk: Ask = (ne, bits, b) => fires(ne, bits, b);

export interface RunResult {
  digit: number;
  clamped: number; // bar questions the bias range could not ask exactly
}

// One drawing, question by question, in the firmware's order: a pass a
// kernel, 2 x 2 block by block, each block asked until the kernel says
// yes; then each dense neuron; then the bar.
export async function run(
  net: Net,
  grid: Uint8Array,
  ask: Ask,
  onEvent: (q: Question) => void = () => {},
): Promise<RunResult> {
  const question = async (lay: Layer, index: number, bits: number, b: number, y = -1, x = -1) => {
    const ne = lay.neurons[index];
    const asked = (bits & ne.live) !== 0;
    const answer = asked ? await ask(ne, bits, b) : b >= 0;
    onEvent({
      kind: lay.kind, layer: lay.name, li: lay.li, index, bits, b, answer, asked, y, x,
      z: nodeSteps(ne, bits, b),
    });
    return answer;
  };

  let maps: Uint8Array[] = [grid];
  let side = net.grid;
  for (const conv of net.convs) {
    const half = side / 2;
    const out = conv.neurons.map(() => new Uint8Array(half * half));
    for (let k = 0; k < conv.neurons.length; k++) {
      const ker = conv.neurons[k];
      for (let wy = 0; wy < half; wy++) {
        for (let wx = 0; wx < half; wx++) {
          for (let y = 2 * wy; y < 2 * wy + 2 && !out[k][wy * half + wx]; y++) {
            for (let x = 2 * wx; x < 2 * wx + 2 && !out[k][wy * half + wx]; x++) {
              let bits = 0;
              ker.taps.forEach((t, i) => {
                const [ch, dy, dx] = t as ConvTap;
                const yy = y + dy;
                const xx = x + dx;
                if (yy >= 0 && yy < side && xx >= 0 && xx < side && maps[ch][yy * side + xx]) bits |= 1 << i;
              });
              out[k][wy * half + wx] = (await question(conv, k, bits, ker.b, y, x)) ? 1 : 0;
            }
          }
        }
      }
    }
    maps = out;
    side = half;
  }

  let flat = new Uint8Array(maps.length * side * side);
  maps.forEach((m, c) => flat.set(m, c * side * side));
  for (const dense of net.denses) {
    const out = new Uint8Array(dense.neurons.length);
    for (let j = 0; j < dense.neurons.length; j++) {
      out[j] = (await question(dense, j, bitsOf(dense.neurons[j], flat), dense.neurons[j].b)) ? 1 : 0;
    }
    flat = out;
  }
  return decide(net.readout, flat, question);
}

export function bitsOf(ne: Neuron, x: Uint8Array): number {
  let bits = 0;
  ne.taps.forEach((t, i) => {
    if (x[t as number]) bits |= 1 << i;
  });
  return bits;
}

type Questioner = (lay: Layer, index: number, bits: number, b: number) => Promise<boolean>;

// The readout raises the bar: every digit is asked at its own bias, and
// while more than one says yes the bar goes up for those (down for all, if
// none did), halving the range, until one is left. A tie goes to the lower
// digit. A question the bias range cannot hold is asked at the nearest bias
// it can, or not at all when its answer is certain.
async function decide(lay: Layer, x: Uint8Array, question: Questioner): Promise<RunResult> {
  const ns = lay.neurons;
  const bits = ns.map((ne) => bitsOf(ne, x));
  let clamped = 0;
  const reaches = async (c: number, bar: number) => {
    const ne = ns[c];
    const need = bar - ne.b; // w . x >= need
    if (need <= ne.lo) return true;
    if (need > ne.hi) return false;
    let b = -need;
    if (b < B_MIN || b > B_MAX) {
      clamped++;
      b = Math.min(B_MAX, Math.max(B_MIN, b));
    }
    return question(lay, c, bits[c], b);
  };

  let cands: number[] = [];
  for (let c = 0; c < ns.length; c++) if (await reaches(c, 0)) cands.push(c);
  if (cands.length === 1) return { digit: cands[0], clamped };
  let lo: number;
  let hi: number;
  if (cands.length) {
    lo = 0;
    hi = Math.max(...cands.map((c) => ns[c].hi + ns[c].b));
  } else {
    cands = ns.map((_, c) => c);
    lo = Math.max(...ns.map((ne) => ne.lo + ne.b));
    hi = -1;
  }
  while (cands.length > 1 && lo < hi) {
    const bar = Math.floor((lo + hi + 1) / 2);
    const up: number[] = [];
    for (const c of cands) if (await reaches(c, bar)) up.push(c);
    if (up.length) {
      cands = up;
      lo = bar;
    } else {
      hi = bar - 1;
    }
  }
  return { digit: cands[0], clamped };
}

// Board time for a run's questions: a write when the program changes, a
// settle when the inputs do, and K10 every time.
export class BoardClock {
  private lastCodes = "";
  private lastBits = -1;
  ms = 0;

  add(net: Net, q: Question): number {
    if (!q.asked) return 0;
    const lay = q.kind === "conv" ? net.convs[q.li] : q.kind === "dense" ? net.denses[q.li] : net.readout;
    const c = codes(lay.neurons[q.index], q.b).join(",");
    let t = SETTLE_MS;
    if (c !== this.lastCodes) t += WRITE_MS;
    if (q.bits !== this.lastBits) t += PRESENT_MS;
    this.lastCodes = c;
    this.lastBits = q.bits;
    this.ms += t;
    return t;
  }
}

export function layerOf(net: Net, q: Question): Layer {
  return q.kind === "conv" ? net.convs[q.li] : q.kind === "dense" ? net.denses[q.li] : net.readout;
}

// A grid from hex rows, the first column the top bit (cnn/web_export.py).
export function gridFromRows(rows: string[], g: number): Uint8Array {
  const out = new Uint8Array(g * g);
  rows.forEach((h, r) => {
    const bits = BigInt("0x" + h);
    for (let c = 0; c < g; c++) out[r * g + c] = Number((bits >> BigInt(g - 1 - c)) & 1n);
  });
  return out;
}

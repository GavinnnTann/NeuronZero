// What the pictures show, kept outside React: every question's answer lands
// here as it happens, and the 2D maps and the 3D stack redraw from it when
// its version moves.
import { BoardClock, bitsOf, type Net, type Question, sum } from "./net.ts";

export type View = "sums" | "answers";

export interface Cursor {
  kind: Question["kind"];
  li: number;
  index: number;
  y: number;
  x: number;
  answer: boolean; // what the board said
}

export class Scene {
  net: Net | null = null;
  grid: Uint8Array = new Uint8Array(0);
  sides: number[] = []; // each conv layer's input side
  // Each conv kernel's node at every window it was asked at (NaN: never
  // asked), on the layer's input grid, and its pooled answers.
  convSums: Float32Array[][] = [];
  convPooled: Uint8Array[][] = [];
  denseSums: Float32Array[] = [];
  denseBits: Uint8Array[] = [];
  ticks: { c: number; bar: number; yes: boolean }[] = [];
  scores: number[] | null = null;
  digit: number | null = null;
  cursor: Cursor | null = null;
  asked = 0;
  clock = new BoardClock();
  version = 0;

  reset(net: Net | null, grid: Uint8Array) {
    this.net = net;
    this.grid = grid;
    this.sides = [];
    this.convSums = [];
    this.convPooled = [];
    this.denseSums = [];
    this.denseBits = [];
    if (net) {
      let side = net.grid;
      for (const conv of net.convs) {
        this.sides.push(side);
        this.convSums.push(conv.neurons.map(() => new Float32Array(side * side).fill(NaN)));
        this.convPooled.push(conv.neurons.map(() => new Uint8Array((side / 2) * (side / 2))));
        side /= 2;
      }
      for (const dense of net.denses) {
        this.denseSums.push(new Float32Array(dense.neurons.length).fill(NaN));
        this.denseBits.push(new Uint8Array(dense.neurons.length));
      }
    }
    this.ticks = [];
    this.scores = null;
    this.digit = null;
    this.cursor = null;
    this.asked = 0;
    this.clock = new BoardClock();
    this.version++;
  }

  apply(q: Question) {
    const net = this.net!;
    if (!q.asked && !q.answer) return; // an unasked no changes nothing
    this.clock.add(net, q);
    if (q.asked) this.asked++;
    if (q.kind === "conv") {
      const side = this.sides[q.li];
      if (q.asked) this.convSums[q.li][q.index][q.y * side + q.x] = q.z;
      if (q.answer) this.convPooled[q.li][q.index][(q.y >> 1) * (side / 2) + (q.x >> 1)] = 1;
    } else if (q.kind === "dense") {
      if (q.asked) this.denseSums[q.li][q.index] = q.z;
      if (q.answer) this.denseBits[q.li][q.index] = 1;
    } else if (q.asked) {
      this.ticks.push({ c: q.index, bar: net.readout.neurons[q.index].b - q.b, yes: q.answer });
    }
    if (q.asked) this.cursor = { kind: q.kind, li: q.li, index: q.index, y: q.y, x: q.x, answer: q.answer };
    this.version++;
  }

  // The answer, and the ten sums the bar was reading.
  finish(digit: number) {
    const net = this.net!;
    const last = this.denseBits[this.denseBits.length - 1];
    this.scores = net.readout.neurons.map((ne) => sum(ne, bitsOf(ne, last)) + ne.b);
    this.digit = digit;
    this.cursor = null;
    this.version++;
  }
}

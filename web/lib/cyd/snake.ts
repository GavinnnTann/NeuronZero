// Snake on an 8 x 8 board, the relay neuron choosing the moves
// (cyd/include/snake.h, line for line). Each move the snake could make is
// three facts - SAFE, GAIN, TIDY - on the nine inputs, one row a fact and
// one column a move, and the board answers "does move a beat move b?".
import { type Codes, nodeSteps } from "./neuron.ts";

export const N = 8;
export const CELLS = N * N;
export const MOVES = 3;
export const FACTS = 3;

export type Dir = 0 | 1 | 2 | 3; // up, right, down, left: clockwise
export const TURN_LEFT = 0;
export const STRAIGHT = 1;
export const TURN_RIGHT = 2;
export const SAFE = 0;
export const GAIN = 1;
export const TIDY = 2;
export const MOVE_NAMES = ["L", "S", "R"];
export const FACT_NAMES = ["SAFE", "GAIN", "TIDY"];

export const bitOf = (fact: number, move: number) => fact * MOVES + move;
export const turn = (d: Dir, move: number) => ((d + move + 3) % 4) as Dir;

export interface Cell {
  x: number;
  y: number;
}

const same = (a: Cell, b: Cell) => a.x === b.x && a.y === b.y;
const inside = (c: Cell) => c.x >= 0 && c.y >= 0 && c.x < N && c.y < N;
const DX = [0, 1, 0, -1];
const DY = [-1, 0, 1, 0];
export const ahead = (c: Cell, d: number): Cell => ({ x: c.x + DX[d], y: c.y + DY[d] });

// xorshift32, as the CYD draws its food.
export class Rng {
  s: number;
  constructor(seed: number) {
    this.s = seed >>> 0 || 1;
  }
  next() {
    let s = this.s;
    s ^= s << 13;
    s >>>= 0;
    s ^= s >>> 17;
    s ^= s << 5;
    this.s = s >>> 0;
    return this.s;
  }
  below(n: number) {
    return this.next() % n;
  }
}

export const HUNGRY = 2 * CELLS;
export const STALLED = 6 * CELLS;

export interface Game {
  body: Cell[]; // head first
  dir: Dir;
  food: Cell; // (-1, -1) once the board is full
  score: number;
  moves: number;
  hunger: number;
  over: boolean;
  won: boolean;
  stalled: boolean;
  rng: Rng;
}

const occupied = (g: Game, c: Cell, upto: number) => g.body.slice(0, upto).some((b) => same(b, c));

function placeFood(g: Game) {
  let k = g.rng.below(CELLS - g.body.length);
  for (let y = 0; y < N; y++)
    for (let x = 0; x < N; x++) {
      const c = { x, y };
      if (!occupied(g, c, g.body.length) && k-- === 0) {
        g.food = c;
        return;
      }
    }
}

export function newGame(seed: number): Game {
  const g: Game = {
    body: [{ x: 3, y: 4 }, { x: 2, y: 4 }, { x: 1, y: 4 }], dir: 1, food: { x: -1, y: -1 },
    score: 0, moves: 0, hunger: 0, over: false, won: false, stalled: false, rng: new Rng(seed >>> 0 || 1),
  };
  placeFood(g);
  return g;
}

export function survives(g: Game, d: number): boolean {
  const n = ahead(g.body[0], d);
  if (!inside(n)) return false;
  return !occupied(g, n, same(n, g.food) ? g.body.length : g.body.length - 1);
}

export function step(g: Game, d: Dir): boolean {
  if (g.over) return false;
  if (!survives(g, d)) {
    g.over = true;
    return false;
  }
  const n = ahead(g.body[0], d);
  const eats = same(n, g.food);
  if (!eats) g.body.pop();
  g.body.unshift(n);
  g.dir = d;
  g.moves++;
  if (!eats) {
    if (++g.hunger >= STALLED) g.over = g.stalled = true;
    return true;
  }
  g.score++;
  g.hunger = 0;
  if (g.body.length === CELLS) {
    g.over = g.won = true;
    g.food = { x: -1, y: -1 };
  } else placeFood(g);
  return true;
}

export interface View {
  alive: boolean[];
  bits: number;
}

function reachesTail(body: Cell[]): boolean {
  if (body.length >= CELLS) return true;
  const blocked = new Uint8Array(CELLS);
  const seen = new Uint8Array(CELLS);
  for (const b of body) blocked[b.y * N + b.x] = 1;
  const tail = body[body.length - 1];
  const queue = [body[0]];
  for (let h = 0; h < queue.length; h++)
    for (let d = 0; d < 4; d++) {
      const q = ahead(queue[h], d);
      if (!inside(q)) continue;
      if (same(q, tail)) return true;
      if (blocked[q.y * N + q.x] || seen[q.y * N + q.x]) continue;
      seen[q.y * N + q.x] = 1;
      queue.push(q);
    }
  return false;
}

function oneRegion(body: Cell[]): boolean {
  const blocked = new Uint8Array(CELLS);
  const seen = new Uint8Array(CELLS);
  for (const b of body.slice(0, -1)) blocked[b.y * N + b.x] = 1;
  const free = CELLS - (body.length - 1);
  const first = blocked.indexOf(0);
  if (first < 0) return free === 0;
  const queue: Cell[] = [{ x: first % N, y: Math.floor(first / N) }];
  seen[first] = 1;
  for (let h = 0; h < queue.length; h++)
    for (let d = 0; d < 4; d++) {
      const q = ahead(queue[h], d);
      if (!inside(q) || blocked[q.y * N + q.x] || seen[q.y * N + q.x]) continue;
      seen[q.y * N + q.x] = 1;
      queue.push(q);
    }
  return queue.length === free;
}

// The nine facts for the next move, and which moves survive at all.
export function look(g: Game): View {
  const v: View = { alive: [false, false, false], bits: 0 };
  if (g.over) return v;
  const FAR = 255;
  const dist = new Uint8Array(CELLS).fill(FAR);
  dist[g.food.y * N + g.food.x] = 0;
  const queue = [g.food];
  for (let h = 0; h < queue.length; h++)
    for (let d = 0; d < 4; d++) {
      const q = ahead(queue[h], d);
      if (!inside(q) || dist[q.y * N + q.x] !== FAR) continue;
      if (occupied(g, q, g.body.length - 1)) continue;
      dist[q.y * N + q.x] = dist[queue[h].y * N + queue[h].x] + 1;
      queue.push(q);
    }
  let headDist = FAR;
  for (let d = 0; d < 4; d++) {
    const q = ahead(g.body[0], d);
    if (inside(q) && dist[q.y * N + q.x] + 1 < headDist) headDist = dist[q.y * N + q.x] + 1;
  }
  for (let m = 0; m < MOVES; m++) {
    const d = turn(g.dir, m);
    v.alive[m] = survives(g, d);
    if (!v.alive[m]) continue;
    const n = ahead(g.body[0], d);
    const len = same(n, g.food) ? g.body.length + 1 : g.body.length;
    const after = [n, ...g.body.slice(0, len - 1)];
    if (reachesTail(after)) v.bits |= 1 << bitOf(SAFE, m);
    if (headDist < FAR && dist[n.y * N + n.x] + 1 === headDist) v.bits |= 1 << bitOf(GAIN, m);
    if (oneRegion(after)) v.bits |= 1 << bitOf(TIDY, m);
  }
  return v;
}

export interface Profile {
  name: string;
  weight: number[]; // SAFE, GAIN, TIDY
}

export const PROFILES: Profile[] = [
  { name: "BAL", weight: [96, 32, 16] },
  { name: "SAFE", weight: [96, 16, 32] },
  { name: "GREED", weight: [32, 96, 16] },
];
const GREEDY = 2;

export const profileFor = (g: Game, chosen: number) => PROFILES[g.hunger >= HUNGRY ? GREEDY : chosen];

const PRIORITY = [0, 2, 1]; // ties go straight, then right, then left

// "Does move a beat move b?" as twelve wiper codes.
export function pairProgram(p: Profile, a: number, b: number): number[] {
  const codes = Array(12).fill(128);
  for (let f = 0; f < FACTS; f++) {
    codes[bitOf(f, a)] = 128 + p.weight[f];
    codes[bitOf(f, b)] = 128 - p.weight[f];
  }
  codes[9] = PRIORITY[a] > PRIORITY[b] ? 129 : 127;
  return codes;
}

export const modelBeats = (codes: Codes, bits: number) => nodeSteps(codes, bits) > 0;

// The knockout: straight, right, left; each surviving move challenges the
// one holding. At most two questions; -1 when no move survives.
export function choose(v: View, ask: (a: number, b: number) => boolean): number {
  let best = -1;
  for (const m of [STRAIGHT, TURN_RIGHT, TURN_LEFT]) {
    if (!v.alive[m]) continue;
    if (best < 0 || ask(m, best)) best = m;
  }
  return best;
}

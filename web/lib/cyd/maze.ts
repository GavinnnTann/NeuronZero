// A maze flooded by the neuron (cyd/include/maze.h): a cell is reached
// when it is open and a neighbour was reached the generation before. P1 N,
// P3 W, P4 the cell open, P5 E, P7 S; 24 a neighbour, 112 the cell, bias
// -124. A generation asks the cells beside the newest wave, walls too.
import { build } from "./neuron.ts";

export const N = 15;
export const CELLS = N * N;
export const START = 1 * N + 1;
export const GOAL = (N - 2) * N + (N - 2);
export const FAR = 255;
export const KIND_NAMES = ["PERFECT", "LOOPS"];
const NORTH = 1;
const WEST = 3;
const SELF = 4;
const EAST = 5;
const SOUTH = 7;

export interface Maze {
  wall: Uint8Array; // 1: a wall
  dist: Uint8Array; // the generation that reached it, or FAR
  gen: number;
}

function xorshift(s: { v: number }): number {
  s.v ^= s.v << 13;
  s.v ^= s.v >>> 17;
  s.v ^= s.v << 5;
  s.v >>>= 0;
  return s.v;
}

// A depth-first carve over the rooms (the odd cells); LOOPS knocks a few
// walls between rooms through.
export function carve(kind: number, seed: number): Maze {
  const s = { v: seed >>> 0 || 1 };
  const wall = new Uint8Array(CELLS).fill(1);
  const R = (N - 1) / 2;
  const seen = new Uint8Array(R * R);
  const stack = [0];
  seen[0] = 1;
  wall[START] = 0;
  const STEP = [[0, -1], [1, 0], [0, 1], [-1, 0]];
  while (stack.length) {
    const room = stack[stack.length - 1];
    const rx = room % R;
    const ry = Math.floor(room / R);
    const options = STEP.map((_, d) => d).filter((d) => {
      const nx = rx + STEP[d][0];
      const ny = ry + STEP[d][1];
      return nx >= 0 && nx < R && ny >= 0 && ny < R && !seen[ny * R + nx];
    });
    if (!options.length) {
      stack.pop();
      continue;
    }
    const d = options[xorshift(s) % options.length];
    const nx = rx + STEP[d][0];
    const ny = ry + STEP[d][1];
    wall[(2 * ry + 1 + STEP[d][1]) * N + 2 * rx + 1 + STEP[d][0]] = 0;
    wall[(2 * ny + 1) * N + 2 * nx + 1] = 0;
    seen[ny * R + nx] = 1;
    stack.push(ny * R + nx);
  }
  if (kind === 1)
    for (let k = 0, tries = 0; k < 10 && tries < 500; tries++) {
      const x = 1 + (xorshift(s) % (N - 2));
      const y = 1 + (xorshift(s) % (N - 2));
      if (x % 2 === y % 2 || !wall[y * N + x]) continue;
      wall[y * N + x] = 0;
      k++;
    }
  const m = { wall, dist: new Uint8Array(CELLS), gen: 0 };
  restart(m);
  return m;
}

export function restart(m: Maze) {
  m.dist.fill(FAR);
  m.dist[START] = 0;
  m.gen = 0;
}

const reached = (m: Maze, x: number, y: number, before: number) =>
  x >= 0 && x < N && y >= 0 && y < N && m.dist[y * N + x] <= before;

// The nine inputs for cell i in generation g.
export function inputs(m: Maze, i: number, g: number): number {
  const x = i % N;
  const y = Math.floor(i / N);
  let bits = 0;
  if (reached(m, x, y - 1, g - 1)) bits |= 1 << NORTH;
  if (reached(m, x - 1, y, g - 1)) bits |= 1 << WEST;
  if (!m.wall[i]) bits |= 1 << SELF;
  if (reached(m, x + 1, y, g - 1)) bits |= 1 << EAST;
  if (reached(m, x, y + 1, g - 1)) bits |= 1 << SOUTH;
  return bits;
}

// Asked in generation g: not reached, beside the wave of generation g - 1.
export function asked(m: Maze, i: number, g: number): boolean {
  if (m.dist[i] !== FAR) return false;
  const x = i % N;
  const y = Math.floor(i / N);
  return [[0, -1], [-1, 0], [1, 0], [0, 1]].some(([dx, dy]) => {
    const nx = x + dx;
    const ny = y + dy;
    return nx >= 0 && nx < N && ny >= 0 && ny < N && m.dist[ny * N + nx] === g - 1;
  });
}

export const program = () => {
  const w = Array(9).fill(0);
  w[NORTH] = w[WEST] = w[EAST] = w[SOUTH] = 24;
  w[SELF] = 112;
  return build(w, -124);
};

// Goal back to start, down the generation numbers; [] if not reached.
export function trace(m: Maze): number[] {
  if (m.dist[GOAL] === FAR) return [];
  const path = [GOAL];
  let i = GOAL;
  while (i !== START) {
    const x = i % N;
    const y = Math.floor(i / N);
    const d = m.dist[i];
    for (const [dx, dy] of [[0, -1], [1, 0], [0, 1], [-1, 0]]) {
      const nx = x + dx;
      const ny = y + dy;
      if (nx >= 0 && nx < N && ny >= 0 && ny < N && m.dist[ny * N + nx] === d - 1) {
        i = ny * N + nx;
        break;
      }
    }
    path.push(i);
  }
  return path;
}

export const reachedCount = (m: Maze) => m.dist.reduce((a, d) => a + (d !== FAR ? 1 : 0), 0);

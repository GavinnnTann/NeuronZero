// Flappy Bird on the CYD's 240 x 240 field, the relay neuron deciding every
// frame whether to flap (cyd/include/flappy.h, line for line). Integer
// physics in 1/16 px, so the page plays the CYD's game frame for frame.
import { Rng } from "./snake.ts";

export const Q = 16;
export const W = 240;
export const H = 224; // a 16 px floor strip below
export const BIRD_X = 64;
export const BIRD_R = 6;
const GRAVITY = 16;
const FLAP_V = -128;
const MAX_FALL = 160;
export const PIPE_W = 28;
export const GAP = 64;
const SPACING = 120;
export const SPEED = 4;
const GAP_MIN = 52;
const GAP_MAX = 172;
const GAP_STEP = 88;
export const PIPES = 3;
const FIRST_PIPE = W + 24;
export const WIN = 250;

export interface Pipe {
  x: number; // left edge, px
  gap: number; // centre of the opening, px
}

export interface Game {
  y: number; // bird centre, q
  vy: number;
  pipes: Pipe[];
  score: number;
  frames: number;
  flaps: number;
  over: boolean;
  won: boolean;
  rng: Rng;
}

function nextGap(g: Game, previous: number) {
  const c = previous + g.rng.below(2 * GAP_STEP + 1) - GAP_STEP;
  return Math.min(Math.max(c, GAP_MIN), GAP_MAX);
}

export function newGame(seed: number): Game {
  const g: Game = {
    y: (H / 2) * Q, vy: 0, pipes: [], score: 0, frames: 0, flaps: 0, over: false, won: false, rng: new Rng(seed >>> 0 || 1),
  };
  let gap = (GAP_MIN + GAP_MAX) / 2;
  for (let i = 0; i < PIPES; i++) {
    gap = nextGap(g, gap);
    g.pipes.push({ x: FIRST_PIPE + i * SPACING, gap });
  }
  return g;
}

export function hits(p: Pipe, y: number): boolean {
  if (p.x >= BIRD_X + BIRD_R || p.x + PIPE_W <= BIRD_X - BIRD_R) return false;
  return y - BIRD_R * Q < (p.gap - GAP / 2) * Q || y + BIRD_R * Q > (p.gap + GAP / 2) * Q;
}

const fall = (vy: number) => Math.min(vy + GRAVITY, MAX_FALL);

export function step(g: Game, flap: boolean) {
  if (g.over) return;
  g.frames++;
  if (flap) {
    g.vy = FLAP_V;
    g.flaps++;
  } else g.vy = fall(g.vy);
  g.y += g.vy;
  if (g.y < BIRD_R * Q) {
    g.y = BIRD_R * Q;
    g.vy = 0;
  }
  for (const p of g.pipes) {
    const before = p.x + PIPE_W >= BIRD_X - BIRD_R;
    p.x -= SPEED;
    if (before && p.x + PIPE_W < BIRD_X - BIRD_R) g.score++;
  }
  if (g.pipes[0].x + PIPE_W < 0) {
    const last = g.pipes[PIPES - 1];
    g.pipes.shift();
    g.pipes.push({ x: last.x + SPACING, gap: nextGap(g, last.gap) });
  }
  if (g.y + BIRD_R * Q >= H * Q) g.over = true;
  if (g.pipes.some((p) => hits(p, g.y))) g.over = true;
  if (!g.over && g.score >= WIN) g.over = g.won = true;
}

export const target = (g: Game) => g.pipes.find((p) => p.x + PIPE_W >= BIRD_X - BIRD_R) ?? g.pipes[PIPES - 1];

// The nine facts, laid out as the 3x3 pixels are.
export const INPUT_NAMES = ["LOW-8", "LOW 4", "LOW 12", "LOW 20", "LOW 28", "SINK", "HIT TOP", "HIT BOT", "CLOSE"];
const LOW_PX = [-8, 4, 12, 20, 28];
const SINKING_V = 2 * Q;
const CLOSE_PX = 40;
const LOOK = 4;

function touches(p: Pipe, y: number, vy: number, flap: boolean, upper: boolean): boolean {
  for (let k = 1; k <= LOOK; k++) {
    vy = flap && k === 1 ? FLAP_V : fall(vy);
    y += vy;
    const x = p.x - k * SPEED;
    const level = x < BIRD_X + BIRD_R && x + PIPE_W > BIRD_X - BIRD_R;
    if (upper && level && y - BIRD_R * Q < (p.gap - GAP / 2) * Q) return true;
    if (!upper && ((level && y + BIRD_R * Q > (p.gap + GAP / 2) * Q) || y + BIRD_R * Q >= H * Q)) return true;
  }
  return false;
}

export function sense(g: Game): number {
  const p = target(g);
  const dy = g.y - p.gap * Q;
  const dx = p.x - (BIRD_X + BIRD_R);
  let bits = 0;
  LOW_PX.forEach((px, i) => {
    if (dy > px * Q) bits |= 1 << i;
  });
  if (g.vy > SINKING_V) bits |= 1 << 5;
  if (touches(p, g.y, g.vy, true, true)) bits |= 1 << 6;
  if (touches(p, g.y, g.vy, false, false)) bits |= 1 << 7;
  if (dx < CLOSE_PX) bits |= 1 << 8;
  return bits;
}

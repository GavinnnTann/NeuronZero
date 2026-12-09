// Four in a row against the neuron (cyd/include/four.h): O ranks the open
// columns with a knockout of "does column a beat column b?". a's facts on
// P0-P3, b's on P4-P7, P8 a nearer the middle; 112, 64, 32, 16 on the
// facts, the same negated, 16 on P8, bias -8.
import { build } from "./neuron.ts";

export const COLS = 7;
export const ROWS = 6; // row 0 is the top
export const CELLS = COLS * ROWS;
export const EMPTY = 0;
export const X = 1;
export const O = 2;
export const DRAW = 3;
export const FACT_NAMES = ["WIN", "BLK", "SAFE", "3"];
const WEIGHT = [112, 64, 32, 16];
const MIDDLE = 16;
const BIAS = -8;
const WIN = 1;
const BLOCK = 2;
const SAFE = 4;
const THREE = 8;

export interface Game {
  cell: number[];
  moves: number;
  winner: number; // EMPTY while playing, X, O, or DRAW
  line: number[]; // the winning four
}

export const newGame = (): Game => ({ cell: Array(CELLS).fill(EMPTY), moves: 0, winner: EMPTY, line: [] });

const inside = (r: number, c: number) => r >= 0 && r < ROWS && c >= 0 && c < COLS;
const DIRS = [[0, 1], [1, 0], [1, 1], [1, -1]];

export function landing(g: Game, c: number): number {
  for (let r = ROWS - 1; r >= 0; r--) if (g.cell[r * COLS + c] === EMPTY) return r;
  return -1;
}

// Would `who` at (r, c) make four?
export function completes(g: Game, r: number, c: number, who: number): boolean {
  return DIRS.some(([dr, dc]) => {
    let run = 1;
    for (const s of [-1, 1])
      for (let k = 1; k < 4; k++) {
        const rr = r + s * k * dr;
        const cc = c + s * k * dc;
        if (!inside(rr, cc) || g.cell[rr * COLS + cc] !== who) break;
        run++;
      }
    return run >= 4;
  });
}

// Would `who` at (r, c) make three in a window of four whose last cell is empty?
export function makesThree(g: Game, r: number, c: number, who: number): boolean {
  return DIRS.some(([dr, dc]) => {
    for (let start = -3; start <= 0; start++) {
      let mine = 0;
      let empty = 0;
      let fits = true;
      for (let k = 0; k < 4 && fits; k++) {
        const rr = r + (start + k) * dr;
        const cc = c + (start + k) * dc;
        if (!inside(rr, cc)) fits = false;
        else if (start + k === 0) continue;
        else if (g.cell[rr * COLS + cc] === who) mine++;
        else if (g.cell[rr * COLS + cc] === EMPTY) empty++;
        else fits = false;
      }
      if (fits && mine === 2 && empty === 1) return true;
    }
    return false;
  });
}

// O's four facts for column c, in bits 0-3 (0 if it is full).
export function facts(g: Game, c: number): number {
  const r = landing(g, c);
  if (r < 0) return 0;
  let f = 0;
  if (completes(g, r, c, O)) f |= WIN | SAFE | THREE;
  if (completes(g, r, c, X)) f |= BLOCK;
  if (r === 0 || !completes(g, r - 1, c, X)) f |= SAFE;
  if (makesThree(g, r, c, O)) f |= THREE;
  return f;
}

export const fromMiddle = (c: number) => Math.abs(c - Math.floor(COLS / 2));

// "Does a beat b?": a's facts on P0-P3, b's on P4-P7, P8 a nearer the middle.
export const pairInputs = (g: Game, a: number, b: number) =>
  facts(g, a) | (facts(g, b) << 4) | (fromMiddle(a) < fromMiddle(b) ? 1 << 8 : 0);

export const program = () => build([...WEIGHT, ...WEIGHT.map((w) => -w), MIDDLE], BIAS);

// Drop a disc for `who` in column c; the cell it landed on, -1 if full.
export function play(g: Game, c: number, who: number): number {
  const r = landing(g, c);
  if (r < 0) return -1;
  g.cell[r * COLS + c] = who;
  g.moves++;
  for (const [dr, dc] of DIRS) {
    let cells: number[] = [];
    for (let k = -3; k <= 3; k++) {
      const rr = r + k * dr;
      const cc = c + k * dc;
      if (inside(rr, cc) && g.cell[rr * COLS + cc] === who) {
        cells.push(rr * COLS + cc);
        if (cells.length === 4) break;
      } else if (k >= 0) break;
      else cells = [];
    }
    if (cells.length === 4) {
      g.winner = who;
      g.line = cells;
      return r * COLS + c;
    }
  }
  if (g.moves === CELLS) g.winner = DRAW;
  return r * COLS + c;
}

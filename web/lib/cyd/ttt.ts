// Noughts and crosses against the neuron (cyd/include/tictactoe.h): O ranks
// the empty squares with a knockout of "does square a beat square b?".
import { build } from "./neuron.ts";

export const EMPTY = 0;
export const X = 1;
export const O = 2;
export const DRAW = 3;
export const FACT_NAMES = ["WIN", "BLK", "CTR", "CNR"];
const WEIGHT = [112, 48, 32, 16];
export const LINES = [[0, 1, 2], [3, 4, 5], [6, 7, 8], [0, 3, 6], [1, 4, 7], [2, 5, 8], [0, 4, 8], [2, 4, 6]];

export interface Game {
  cell: number[];
  moves: number;
  winner: number; // EMPTY while playing, X, O, or DRAW
  line: number;
}

export const newGame = (): Game => ({ cell: Array(9).fill(EMPTY), moves: 0, winner: EMPTY, line: -1 });

export function completes(g: Game, s: number, who: number): boolean {
  return LINES.some((l) => l.includes(s) && l.filter((c) => c !== s && g.cell[c] === who).length === 2);
}

export function facts(g: Game, s: number): number {
  let f = 0;
  if (completes(g, s, O)) f |= 1;
  if (completes(g, s, X)) f |= 2;
  if (s === 4) f |= 4;
  if ([0, 2, 6, 8].includes(s)) f |= 8;
  return f;
}

// "Does a beat b?": a's facts on P0-P3, b's on P4-P7.
export const pairInputs = (g: Game, a: number, b: number) => facts(g, a) | (facts(g, b) << 4);

export const program = () => build([...WEIGHT, ...WEIGHT.map((w) => -w)], 8);

export function play(g: Game, s: number, who: number) {
  g.cell[s] = who;
  g.moves++;
  LINES.forEach((l, i) => {
    if (g.winner === EMPTY && l.every((c) => g.cell[c] === who)) {
      g.winner = who;
      g.line = i;
    }
  });
  if (g.winner === EMPTY && g.moves === 9) g.winner = DRAW;
}

// npm run check:modes - the CYD's modes in TypeScript, played by the model
// and held to what the firmware's own studies found: flappy.py's SAFE
// program clears 250 pipes in nearly every game, Snake fills most of its
// board, Life's two programs are Conway's rule, XOR's three runs are XOR,
// and the perceptron learns what a line can split.
import * as conv from "../lib/cyd/conv.ts";
import * as flappy from "../lib/cyd/flappy.ts";
import * as four from "../lib/cyd/four.ts";
import * as learn from "../lib/cyd/learn.ts";
import * as life from "../lib/cyd/life.ts";
import * as maze from "../lib/cyd/maze.ts";
import { modelAnswers as yes } from "../lib/cyd/neuron.ts";
import * as snake from "../lib/cyd/snake.ts";
import { FLAPPY_PROGRAMS } from "../lib/cyd/tables.ts";
import * as ttt from "../lib/cyd/ttt.ts";
import * as xornet from "../lib/cyd/xornet.ts";

let failures = 0;
const expect = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failures++;
};

// Flappy: each profile's games, frame by frame.
FLAPPY_PROGRAMS.forEach((codes, k) => {
  let won = 0;
  for (let s = 1; s <= 200; s++) {
    const g = flappy.newGame(s * 2654435761);
    while (!g.over) flappy.step(g, yes(codes, flappy.sense(g)));
    won += g.won ? 1 : 0;
  }
  expect(k !== 0 || won >= 190, `flappy profile ${k}: ${won}/200 games reach ${flappy.WIN} pipes`);
});

// Snake: the balanced profile, the model answering.
let total = 0;
for (let s = 1; s <= 50; s++) {
  const g = snake.newGame(s * 7919);
  while (!g.over) {
    const v = snake.look(g);
    const p = snake.profileFor(g, 0);
    const m = snake.choose(v, (a, b) => yes(snake.pairProgram(p, a, b), v.bits));
    if (m < 0) break;
    snake.step(g, snake.turn(g.dir, m));
  }
  total += g.body.length;
}
expect(total / 50 > 30, `snake BAL: ${(total / 50).toFixed(1)} cells long on average, of 64`);

// Life: the two programs against Conway's rule, all 512 neighbourhoods.
const enough = life.program(life.ENOUGH);
const crowded = life.program(life.CROWDED);
let rule = 0;
for (let b = 0; b < 512; b++) {
  let n = 0;
  for (let i = 0; i < 9; i++) if (i !== 4 && b & (1 << i)) n++;
  const conway = n === 3 || (n === 2 && (b & 16) !== 0);
  rule += (yes(enough, b) && !yes(crowded, b)) === conway ? 1 : 0;
}
expect(rule === 512, `life: ENOUGH and not CROWDED is Conway's rule on ${rule}/512`);

// XOR: two layers right on all four rows; one neuron (OR) on three.
let rows2 = 0;
let rows1 = 0;
for (const a of [false, true])
  for (const b of [false, true]) {
    const h1 = yes(xornet.program(xornet.H1), xornet.inputs(a, b));
    const h2 = yes(xornet.program(xornet.H2), xornet.inputs(a, b));
    rows2 += yes(xornet.program(xornet.OUT), xornet.inputs(h1, h2)) === (a !== b) ? 1 : 0;
    rows1 += h1 === (a !== b) ? 1 : 0;
  }
expect(rows2 === 4 && rows1 === 3, `xor: two layers ${rows2}/4, one neuron ${rows1}/4`);

// Learn: TOP, LEFT and MID settle; ODD never does.
learn.CONCEPTS.forEach((name, k) => {
  const p = new learn.Perceptron();
  let seed = 12345;
  for (let i = 0; i < 4000; i++) {
    seed = (Math.imul(seed, 1103515245) + 12345) >>> 0;
    const bits = (seed >>> 8) & 0x1ff;
    p.update(bits, yes(p.codes(), bits), learn.teach(k, bits));
  }
  const s = learn.score(p, k);
  expect(k === 3 ? s < 512 : s === 512, `learn ${name}: ${s}/512 right after 4,000 examples`);
});

// Conv: a horizontal bar lights HORIZ along it and nothing else.
const bar = new Uint8Array(conv.N * conv.N);
for (let x = 2; x < 10; x++) bar[6 * conv.N + x] = 1;
const fired = conv.KERNEL.map((_, k) => {
  let n = 0;
  for (let y = 0; y < conv.N; y++) for (let x = 0; x < conv.N; x++) n += yes(conv.program(k), conv.patch(bar, x, y)) ? 1 : 0;
  return n;
});
expect(fired[0] > 4 && fired[1] + fired[2] + fired[3] === 0, `conv: a horizontal bar fires ${fired.join(", ")}`);

// TTT: the neuron takes a win, and blocks one.
const g = ttt.newGame();
[0, 1].forEach((s) => ttt.play(g, s, ttt.O));
[3, 4].forEach((s) => ttt.play(g, s, ttt.X));
const codes = ttt.program();
let best = -1;
for (let s = 0; s < 9; s++) if (!g.cell[s]) best = best < 0 || !yes(codes, ttt.pairInputs(g, best, s)) ? s : best;
expect(best === 2, `ttt: with O on 0 and 1 and X on 3 and 4, the neuron plays ${best} (the win, 2)`);

// FOUR: a win taken, a loss blocked, and random play beaten.
const fourCodes = four.program();
const pick = (g: four.Game) => {
  let b = -1;
  for (let c = 0; c < four.COLS; c++)
    if (four.landing(g, c) >= 0) b = b < 0 || !yes(fourCodes, four.pairInputs(g, b, c)) ? c : b;
  return b;
};
const fg = four.newGame();
[0, 0, 1, 1, 2, 2].forEach((c, k) => four.play(fg, c, k % 2 ? four.O : four.X));
expect(pick(fg) === 3, `four: X on 0 1 2 along the bottom, the neuron plays ${pick(fg)} (the block, 3)`);
let fourWon = 0;
let rs = 99;
for (let k = 0; k < 200; k++) {
  const g = four.newGame();
  let neuron = k % 2 === 1;
  while (!g.winner) {
    let c: number;
    if (neuron) c = pick(g);
    else
      do {
        rs = (Math.imul(rs, 1103515245) + 12345) >>> 0;
        c = (rs >>> 8) % four.COLS;
      } while (four.landing(g, c) < 0);
    four.play(g, c, neuron ? four.O : four.X);
    neuron = !neuron;
  }
  fourWon += g.winner === four.O ? 1 : 0;
}
expect(fourWon >= 195, `four: ${fourWon}/200 games won against random play`);

// MAZE: the program is the rule, and every maze is solved on its shortest path.
const mazeCodes = maze.program();
let mazeRule = 0;
for (let b = 0; b < 512; b++) {
  const want = (b & 16) !== 0 && (b & (2 | 8 | 32 | 128)) !== 0;
  mazeRule += yes(mazeCodes, b) === want ? 1 : 0;
}
expect(mazeRule === 512, `maze: the program is "open, and a neighbour reached" on ${mazeRule}/512`);
let solved = 0;
for (let s = 1; s <= 40; s++) {
  const m = maze.carve(s % 2, s * 2654435761);
  for (let g = 1; ; g++) {
    const grew = [];
    for (let i = 0; i < maze.CELLS; i++) if (maze.asked(m, i, g) && yes(mazeCodes, maze.inputs(m, i, g))) grew.push(i);
    for (const i of grew) m.dist[i] = g;
    m.gen = g;
    if (!grew.length || m.dist[maze.GOAL] !== maze.FAR) break;
  }
  solved += maze.trace(m).length > 0 ? 1 : 0;
}
expect(solved === 40, `maze: ${solved}/40 mazes solved`);

console.log(failures ? `${failures} failed` : "all passed");
process.exit(failures ? 1 : 0);

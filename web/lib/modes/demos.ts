// The demo screens, one question a step: Life's generations cell by cell,
// a conv layer patch by patch, the perceptron learning, XOR layer by layer,
// and noughts and crosses square against square.
import * as conv from "../cyd/conv.ts";
import * as learn from "../cyd/learn.ts";
import * as life from "../cyd/life.ts";
import * as ttt from "../cyd/ttt.ts";
import * as xornet from "../cyd/xornet.ts";
import type { Stroke } from "../sensor.ts";
import { Base, randomSeed } from "./engine.ts";

const LIFE_GEN_MS = 400; // a pause between generations
const LEARN_TICK_MS = 60;
const LEARNED = 40; // right in a row, and right on all 512
const XOR_DWELL_MS = 300;
const TTT_DWELL_MS = 150;
const READING = ["NW", "N", "NE", "W", "self", "E", "SW", "S", "SE"];

export class LifeEngine extends Base {
  labels = READING;
  world: Uint8Array = life.seed(0, 1);
  next = new Uint8Array(life.CELLS);
  pattern = 0;
  running = false;
  gen = 0;
  pass = 0; // 0: ENOUGH?, 1: CROWDED?
  cursor = 0;
  asking = -1; // the cell being asked
  born = 0;
  died = 0;
  note = "tap cells to edit, START to run";
  private pause = false;

  seed(k = this.pattern) {
    this.pattern = k;
    this.world = life.seed(k, randomSeed());
    this.gen = this.pass = this.cursor = 0;
    this.asking = -1;
    this.born = this.died = 0;
    this.note = "tap cells to edit, START to run";
    this.relay.count();
    this.relay.park();
    this.changed();
  }

  edit(i: number) {
    if (this.running) return;
    this.world[i] ^= 1;
    this.pass = this.cursor = 0;
    this.asking = -1;
    this.changed();
  }

  toggle() {
    this.running = !this.running;
    if (!this.running) this.relay.park();
    this.note = this.running ? "two programs a generation" : "stopped";
    this.changed();
  }

  tick(): number | null {
    if (!this.running) return null;
    if (this.pause) {
      this.pause = false;
      return LIFE_GEN_MS;
    }
    while (this.cursor < life.CELLS) {
      const i = this.cursor++;
      const bits = life.neighbourhood(this.world, i % life.N, Math.floor(i / life.N));
      if (this.pass === 0 && !bits) {
        this.next[i] = 0;
        continue;
      }
      if (this.pass === 1 && !this.next[i]) continue;
      this.asking = i;
      this.relay.program = this.pass ? "CROWDED: v >= 8" : "ENOUGH: v >= 5";
      const fired = this.relay.ask(life.program(this.pass ? life.CROWDED : life.ENOUGH), bits);
      if (this.pass === 0) this.next[i] = fired ? 1 : 0;
      else if (fired) this.next[i] = 0;
      this.changed();
      return this.relay.ms;
    }
    if (this.pass === 0) {
      this.pass = 1;
      this.cursor = 0;
      return 0;
    }
    this.commit();
    return 0;
  }

  // The CYD's own world: "life gen running pattern cells", and each
  // question of a generation, "lifeq cell pass fired".
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    if (w[0] === "life") {
      this.world = Uint8Array.from(w[4] ?? "", (c) => (c === "1" ? 1 : 0));
      this.next = new Uint8Array(life.CELLS);
      [this.gen, this.pattern] = [n[0], n[2]];
      this.running = n[1] === 1;
      this.asking = -1;
      this.pass = this.cursor = 0;
      this.note = this.running ? `generation ${this.gen}` : "tap cells on the CYD, START to run";
    } else if (w[0] === "lifeq") {
      const [i, pass, fired] = n;
      this.running = true;
      this.asking = i;
      this.pass = pass;
      this.cursor = i + 1;
      if (pass === 0) this.next[i] = fired;
      else if (fired) this.next[i] = 0;
    }
    this.changed();
  }

  // The new generation, all at once, as Life has it.
  private commit() {
    this.born = this.died = 0;
    for (let i = 0; i < life.CELLS; i++) {
      if (this.next[i] === this.world[i]) continue;
      if (this.next[i]) this.born++;
      else this.died++;
    }
    this.world = this.next.slice();
    this.gen++;
    this.pass = this.cursor = 0;
    this.asking = -1;
    this.pause = true;
    const alive = life.population(this.world);
    if (alive && this.born + this.died) this.note = `gen ${this.gen}: ${this.born} born, ${this.died} died`;
    else {
      this.running = false;
      this.relay.park();
      this.note = `${alive ? "still life" : "died out"} at generation ${this.gen}`;
    }
    this.changed();
  }
}

export class ConvEngine extends Base {
  labels = READING;
  strokes: Stroke[] = [];
  image: Uint8Array = new Uint8Array(conv.N * conv.N);
  out = Array.from({ length: conv.KERNELS }, () => new Int8Array(conv.N * conv.N).fill(-1)); // -1 unasked
  running = false;
  cursor = 0;
  kernel = 0;
  patches = 0;
  note = "draw anything, then GO";

  start(strokes: Stroke[], image: Uint8Array) {
    this.strokes = strokes;
    if (!image.some((v) => v)) {
      this.note = "draw something first";
      this.changed();
      return;
    }
    this.image = image;
    for (const o of this.out) o.fill(-1);
    this.cursor = this.kernel = this.patches = 0;
    this.running = true;
    this.note = "four kernels, patch by patch";
    this.relay.count();
    this.changed();
  }

  clear() {
    this.strokes = [];
    this.image = new Uint8Array(conv.N * conv.N);
    for (const o of this.out) o.fill(-1);
    this.running = false;
    this.cursor = this.kernel = this.patches = 0;
    this.note = "draw anything, then GO";
    this.relay.park();
    this.changed();
  }

  get at() {
    return { x: this.cursor % conv.N, y: Math.floor(this.cursor / conv.N) };
  }

  // The CYD's own layer: "convin cells", "convq patch kernel fired",
  // "convdone patches", "convclear".
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    if (w[0] === "convin") {
      this.image = Uint8Array.from(w[1] ?? "", (c) => (c === "1" ? 1 : 0));
      for (const o of this.out) o.fill(-1);
      this.cursor = this.kernel = this.patches = 0;
      this.running = true;
      this.note = "four kernels, patch by patch, on the CYD";
    } else if (w[0] === "convq") {
      const [at, k, fired] = n;
      for (let i = 0; i < at; i++) for (const o of this.out) if (o[i] === -1) o[i] = 0; // blank, unasked
      this.out[k][at] = fired;
      this.cursor = at;
      this.kernel = (k + 1) % conv.KERNELS;
      if (k === 0) this.patches++;
    } else if (w[0] === "convdone") {
      for (const o of this.out) for (let i = 0; i < o.length; i++) if (o[i] === -1) o[i] = 0;
      this.running = false;
      this.note = `${n[0] * conv.KERNELS} answers from the board`;
    } else if (w[0] === "convclear") {
      this.image = new Uint8Array(conv.N * conv.N);
      for (const o of this.out) o.fill(-1);
      this.running = false;
    }
    this.changed();
  }

  tick(): number | null {
    if (!this.running) return null;
    while (this.cursor < conv.N * conv.N) {
      const { x, y } = this.at;
      const bits = conv.patch(this.image, x, y);
      if (!bits) {
        for (const o of this.out) o[this.cursor] = 0;
        this.cursor++;
        continue;
      }
      if (this.kernel === 0) this.patches++;
      const k = this.kernel;
      this.relay.program = conv.KERNEL[k].name;
      this.out[k][this.cursor] = this.relay.ask(conv.program(k), bits) ? 1 : 0;
      if (++this.kernel === conv.KERNELS) {
        this.kernel = 0;
        this.cursor++;
      }
      this.changed();
      return this.relay.ms;
    }
    this.running = false;
    this.relay.park();
    this.note = `${this.patches * conv.KERNELS} answers from the board`;
    this.changed();
    return null;
  }
}

export class LearnEngine extends Base {
  labels = ["P0", "P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8"];
  brain = new learn.Perceptron();
  concept = 0;
  ai = true;
  running = false;
  bits = 0;
  seen = 0;
  wrong = 0;
  streak = 0;
  score = 0; // of 512, by the model
  curve: number[] = []; // mistakes per 20 examples
  verdict: { want: boolean | null; said: boolean; moved: boolean } | null = null;
  moved = -1; // the version the weights last moved at
  note = "START: random patterns, the concept's answer";
  private block = { seen: 0, wrong: 0 };

  reset() {
    this.brain.reset();
    this.seen = this.wrong = this.streak = 0;
    this.curve = [];
    this.block = { seen: 0, wrong: 0 };
    this.verdict = null;
    this.score = learn.score(this.brain, this.concept);
    this.running = false;
    this.note = this.ai ? "START: random patterns, the concept's answer" : "set a pattern, then YES or NO";
    this.relay.count();
    this.relay.park();
    this.changed();
  }

  toggle() {
    this.running = !this.running;
    if (!this.running) this.relay.park();
    this.changed();
  }

  setBit(i: number) {
    this.bits ^= 1 << i;
    this.verdict = null;
    this.changed();
  }

  // One example: the board's answer, and the rule.
  example(want: boolean) {
    this.relay.program = `bias ${this.brain.bias}`;
    const said = this.relay.ask(this.brain.codes(), this.bits);
    const moved = this.brain.update(this.bits, said, want);
    this.seen++;
    this.wrong += moved ? 1 : 0;
    this.streak = moved ? 0 : this.streak + 1;
    this.block.wrong += moved ? 1 : 0;
    if (++this.block.seen === 20) {
      this.curve = [...this.curve.slice(-23), this.block.wrong];
      this.block = { seen: 0, wrong: 0 };
    }
    if (moved) this.moved = this.version + 1;
    this.verdict = { want, said, moved };
    this.score = learn.score(this.brain, this.concept);
    this.changed();
  }

  // The CYD's own lesson: "learn concept ai seen wrong streak bits want
  // said moved bias w0..w8" (want -1: asked, not taught).
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    const [concept, ai, seen, wrong, streak, bits, want, said, moved, bias] = n;
    if (seen > this.seen) {
      this.block.seen++;
      this.block.wrong += moved;
      if (this.block.seen === 20) {
        this.curve = [...this.curve.slice(-23), this.block.wrong];
        this.block = { seen: 0, wrong: 0 };
      }
    } else if (seen < this.seen) {
      this.curve = [];
      this.block = { seen: 0, wrong: 0 };
    }
    // AI teaching only while it runs: an example taught is a run going.
    Object.assign(this, { concept, ai: ai === 1, seen, wrong, streak, bits, running: ai === 1 && want >= 0 });
    this.brain.bias = bias;
    this.brain.w = n.slice(10, 19);
    this.verdict = said < 0 ? null : { want: want < 0 ? null : want === 1, said: said === 1, moved: moved === 1 };
    if (moved) this.moved = this.version + 1;
    this.score = learn.score(this.brain, concept);
    this.note = `${learn.CONCEPTS[concept]}: ${streak} right in a row, on the CYD`;
    this.changed();
  }

  // YOU: what the board says now, nothing learned.
  ask() {
    this.relay.program = `bias ${this.brain.bias}`;
    this.verdict = { want: null, said: this.relay.ask(this.brain.codes(), this.bits), moved: false };
    this.changed();
  }

  tick(): number | null {
    if (!this.running || !this.ai) return null;
    this.bits = randomSeed() & 0x1ff;
    this.example(learn.teach(this.concept, this.bits));
    const name = learn.CONCEPTS[this.concept];
    if (this.streak >= LEARNED && this.score === 512) {
      this.running = false;
      this.relay.park();
      this.note = `learned ${name} in ${this.seen} examples`;
    } else this.note = `${name}: ${this.streak} right in a row`;
    this.changed();
    return LEARN_TICK_MS + this.relay.ms;
  }
}

export class XorEngine extends Base {
  labels = ["A / H1", "B / H2", "", "", "", "", "", "", ""];
  a = false;
  b = false;
  twoLayer = true;
  fired = [false, false, false];
  asking = -1; // the node on the pots
  table: (boolean | null)[] = [null, null, null, null]; // OUT per row (A B)
  note = "tap A and B, RUN; or GO for the whole table";
  private queue: (() => number)[] = [];

  get busy() {
    return this.queue.length > 0;
  }

  setInputs(a: boolean, b: boolean) {
    if (this.busy) return;
    this.a = a;
    this.b = b;
    this.changed();
  }

  layers(two: boolean) {
    if (this.busy) return;
    this.twoLayer = two;
    this.table = [null, null, null, null];
    this.fired = [false, false, false];
    this.changed();
  }

  // The network for (a, b), node by node.
  private row(a: boolean, b: boolean) {
    this.queue.push(() => {
      this.a = a;
      this.b = b;
      this.fired = [false, false, false];
      return 0;
    });
    const ask = (node: number, bits: () => number) =>
      this.queue.push(() => {
        const shown = this.twoLayer ? node : xornet.OUT;
        this.asking = shown;
        this.relay.program = `${this.twoLayer ? xornet.NODE_NAMES[node] : "OR"} on pots`;
        this.fired[shown] = this.relay.ask(xornet.program(node), bits());
        return this.relay.ms + XOR_DWELL_MS;
      });
    if (this.twoLayer) {
      ask(xornet.H1, () => xornet.inputs(a, b));
      ask(xornet.H2, () => xornet.inputs(a, b));
      ask(xornet.OUT, () => xornet.inputs(this.fired[0], this.fired[1]));
    } else ask(xornet.H1, () => xornet.inputs(a, b));
    this.queue.push(() => {
      this.asking = -1;
      const out = this.fired[xornet.OUT];
      this.table[(a ? 2 : 0) + (b ? 1 : 0)] = out;
      this.note = `${+a} XOR ${+b} = ${+(a !== b)}, board says ${+out}`;
      return 0;
    });
  }

  // The CYD's own network: "xor a b two node fired", "xortable row out",
  // "xorclear two".
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    if (w[0] === "xor") {
      const [a, b, two, node, fired] = n;
      Object.assign(this, { a: a === 1, b: b === 1, twoLayer: two === 1, asking: node });
      if (node === 0 || !two) this.fired = [false, false, false];
      this.fired[node] = fired === 1;
    } else if (w[0] === "xortable") {
      this.table[n[0]] = n[1] === 1;
      this.asking = -1;
      this.note = `${n[0] >> 1} XOR ${n[0] & 1} = ${+((n[0] >> 1) !== (n[0] & 1))}, board says ${n[1]}`;
    } else if (w[0] === "xorclear") {
      this.twoLayer = n[0] === 1;
      this.table = [null, null, null, null];
      this.fired = [false, false, false];
      this.a = this.b = false;
    }
    this.changed();
  }

  run() {
    if (this.busy) return;
    this.row(this.a, this.b);
    this.queue.push(() => (this.relay.park(), 0));
  }

  truthTable() {
    if (this.busy) return;
    for (const r of [0, 1, 2, 3]) this.row(r >= 2, (r & 1) === 1);
    this.queue.push(() => {
      const right = this.table.filter((out, r) => out === ((r >> 1) !== (r & 1))).length;
      this.note = this.twoLayer ? `${right}/4: XOR from one neuron, run 3 times` : `${right}/4: no single line splits XOR`;
      this.relay.park();
      return 0;
    });
  }

  tick(): number | null {
    const step = this.queue.shift();
    if (!step) return null;
    const ms = step();
    this.changed();
    return ms;
  }
}

export class TttEngine extends Base {
  labels = ["a WIN", "a BLK", "a CTR", "a CNR", "b WIN", "b BLK", "b CTR", "b CNR", ""];
  game = ttt.newGame();
  youFirst = true;
  wins = 0;
  draws = 0;
  losses = 0;
  comparing: [number, number] | null = null; // "does a beat b?" on the board
  note = "your move - you are X";
  private ko: { start: number; k: number; best: number } | null = null;

  newGame() {
    this.game = ttt.newGame();
    this.comparing = null;
    this.ko = null;
    this.relay.park();
    if (!this.youFirst) this.neuronsTurn();
    else this.note = "your move - you are X";
    this.changed();
  }

  get thinking() {
    return this.ko !== null;
  }

  play(s: number) {
    if (this.ko || this.game.winner || this.game.cell[s]) return;
    ttt.play(this.game, s, ttt.X);
    if (!this.settled()) this.neuronsTurn();
    this.changed();
  }

  private neuronsTurn() {
    this.ko = { start: randomSeed() % 9, k: 0, best: -1 };
    this.note = "the neuron is choosing ...";
  }

  // One question of the knockout, or the move once it is done.
  tick(): number | null {
    const ko = this.ko;
    if (!ko) return null;
    while (ko.k < 9) {
      const s = (ko.start + ko.k++) % 9;
      if (this.game.cell[s]) continue;
      if (ko.best < 0) {
        ko.best = s;
        continue;
      }
      this.comparing = [ko.best, s];
      this.relay.program = "a beats b?";
      if (!this.relay.ask(ttt.program(), ttt.pairInputs(this.game, ko.best, s))) ko.best = s;
      this.changed();
      return this.relay.ms + TTT_DWELL_MS;
    }
    this.ko = null;
    this.comparing = null;
    this.relay.park();
    if (ko.best >= 0) ttt.play(this.game, ko.best, ttt.O);
    if (!this.settled()) this.note = "your move - you are X";
    this.changed();
    return 0;
  }

  // The CYD's own game: "ttt c0..c8 winner line wins draws losses a b".
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    this.game.cell = n.slice(0, 9);
    this.game.moves = this.game.cell.filter((c) => c).length;
    [this.game.winner, this.game.line, this.wins, this.draws, this.losses] = n.slice(9, 14);
    this.comparing = n[14] >= 0 ? [n[14], n[15]] : null;
    const win = this.game.winner;
    this.note = win === ttt.X ? "you win - it cannot see a fork" : win === ttt.O ? "the neuron wins"
      : win === ttt.DRAW ? "a draw" : this.comparing ? "the neuron is choosing ..." : "your move, on the CYD";
    this.changed();
  }

  private settled(): boolean {
    const w = this.game.winner;
    if (w === ttt.EMPTY) return false;
    if (w === ttt.X) {
      this.wins++;
      this.note = "you win - it cannot see a fork";
    } else if (w === ttt.O) {
      this.losses++;
      this.note = "the neuron wins - NEW to play again";
    } else {
      this.draws++;
      this.note = "a draw - NEW to play again";
    }
    return true;
  }
}

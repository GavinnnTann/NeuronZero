// Two searches on one neuron, one question a step: four in a row, looking
// one move ahead column against column, and a maze, flooded breadth first
// a generation at a time.
import * as four from "../cyd/four.ts";
import * as maze from "../cyd/maze.ts";
import { Base, randomSeed } from "./engine.ts";

const FOUR_DWELL_MS = 150;
const MAZE_GEN_MS = 150; // a pause between generations

export class FourEngine extends Base {
  labels = ["a WIN", "a BLK", "a SAFE", "a 3", "b WIN", "b BLK", "b SAFE", "b 3", "a mid"];
  game = four.newGame();
  youFirst = true;
  wins = 0;
  draws = 0;
  losses = 0;
  comparing: [number, number] | null = null; // "does a beat b?" on the board
  note = "your move - you are yellow";
  private ko: { start: number; k: number; best: number } | null = null;

  newGame() {
    this.game = four.newGame();
    this.comparing = null;
    this.ko = null;
    this.relay.park();
    if (!this.youFirst) this.neuronsTurn();
    else this.note = "your move - you are yellow";
    this.changed();
  }

  resetScore() {
    this.wins = this.draws = this.losses = 0;
    this.newGame();
  }

  get thinking() {
    return this.ko !== null;
  }

  drop(c: number) {
    if (this.ko || this.game.winner || four.landing(this.game, c) < 0) return;
    four.play(this.game, c, four.X);
    if (!this.settled()) this.neuronsTurn();
    this.changed();
  }

  private neuronsTurn() {
    this.ko = { start: randomSeed() % four.COLS, k: 0, best: -1 };
    this.note = "the neuron is choosing ...";
  }

  // One question of the knockout, or the move once it is done.
  tick(): number | null {
    const ko = this.ko;
    if (!ko) return null;
    while (ko.k < four.COLS) {
      const c = (ko.start + ko.k++) % four.COLS;
      if (four.landing(this.game, c) < 0) continue;
      if (ko.best < 0) {
        ko.best = c;
        continue;
      }
      this.comparing = [ko.best, c];
      this.relay.program = "a beats b?";
      if (!this.relay.ask(four.program(), four.pairInputs(this.game, ko.best, c))) ko.best = c;
      this.changed();
      return this.relay.ms + FOUR_DWELL_MS;
    }
    this.ko = null;
    this.comparing = null;
    this.relay.park();
    if (ko.best >= 0) four.play(this.game, ko.best, four.O);
    if (!this.settled()) this.note = "your move";
    this.changed();
    return 0;
  }

  // The CYD's own game: "four cells(42) winner wins draws losses a b l0..l3".
  live(w: string[]) {
    this.game.cell = [...(w[1] ?? "")].map(Number);
    this.game.moves = this.game.cell.filter((c) => c).length;
    const n = w.slice(2).map(Number);
    [this.game.winner, this.wins, this.draws, this.losses] = n;
    this.comparing = n[4] >= 0 ? [n[4], n[5]] : null;
    this.game.line = n.slice(6, 10).filter((i) => i >= 0);
    const win = this.game.winner;
    this.note = win === four.X ? "you win - it only looks one move ahead" : win === four.O ? "the neuron wins"
      : win === four.DRAW ? "a draw" : this.comparing ? "the neuron is choosing ..." : "your move, on the CYD";
    this.changed();
  }

  private settled(): boolean {
    const w = this.game.winner;
    if (w === four.EMPTY) return false;
    if (w === four.X) {
      this.wins++;
      this.note = "you win - it only looks one move ahead";
    } else if (w === four.O) {
      this.losses++;
      this.note = "the neuron wins - NEW to play again";
    } else {
      this.draws++;
      this.note = "a draw - NEW to play again";
    }
    return true;
  }
}

export class MazeEngine extends Base {
  labels = ["", "N", "", "W", "open", "E", "", "S", ""];
  kind = 0;
  m: maze.Maze = maze.carve(0, 1);
  next = new Uint8Array(maze.CELLS); // this generation's answers
  running = false;
  cursor = 0;
  asking = -1; // the cell being asked
  questions = 0;
  path: number[] = [];
  note = "START: the board floods the maze from the start";
  private pause = false;

  carve(kind = this.kind) {
    this.kind = kind;
    this.m = maze.carve(kind, randomSeed());
    this.restart();
    this.note = "START: the board floods the maze from the start";
  }

  restart() {
    maze.restart(this.m);
    this.next.fill(0);
    this.cursor = this.questions = 0;
    this.asking = -1;
    this.path = [];
    this.running = false;
    this.relay.count();
    this.relay.park();
    this.changed();
  }

  // Between runs a click knocks a wall down or puts one up.
  edit(i: number) {
    const x = i % maze.N;
    const y = Math.floor(i / maze.N);
    if (this.running || i === maze.START || i === maze.GOAL || x === 0 || y === 0 || x === maze.N - 1 || y === maze.N - 1) return;
    this.m.wall[i] ^= 1;
    this.restart();
    this.note = "START: the board floods the maze from the start";
  }

  toggle() {
    if (!this.running && (this.path.length || this.m.gen)) this.restart();
    this.running = !this.running;
    if (!this.running) this.relay.park();
    this.note = this.running ? "the wave spreads: open, and beside the wave?" : "stopped";
    this.changed();
  }

  tick(): number | null {
    if (!this.running) return null;
    if (this.pause) {
      this.pause = false;
      return MAZE_GEN_MS;
    }
    const g = this.m.gen + 1;
    while (this.cursor < maze.CELLS) {
      const i = this.cursor++;
      if (!maze.asked(this.m, i, g)) continue;
      this.asking = i;
      this.relay.program = "open, by the wave?";
      this.next[i] = this.relay.ask(maze.program(), maze.inputs(this.m, i, g)) ? 1 : 0;
      this.questions++;
      this.changed();
      return this.relay.ms;
    }
    this.commit(g);
    return 0;
  }

  // The generation, all at once: the cells the board said yes to.
  private commit(g: number) {
    let grew = 0;
    for (let i = 0; i < maze.CELLS; i++)
      if (this.next[i]) {
        this.m.dist[i] = g;
        grew++;
      }
    this.next.fill(0);
    this.m.gen = g;
    this.cursor = 0;
    this.asking = -1;
    this.pause = true;
    if (this.m.dist[maze.GOAL] !== maze.FAR) this.finish(maze.trace(this.m));
    else if (!grew) {
      this.running = false;
      this.relay.park();
      this.note = `no way through: the wave stopped at generation ${g}`;
    } else this.note = `generation ${g}: ${grew} reached`;
    this.changed();
  }

  private finish(path: number[]) {
    this.path = path;
    this.running = false;
    this.relay.park();
    this.note = `the goal at generation ${this.m.gen}: a path of ${path.length - 1} steps, ${this.questions} questions`;
  }

  // The CYD's own maze: "maze kind running gen walls(225)" when it is carved,
  // edited or started; "mazeq cell fired" a question; "mazegen gen" a
  // generation decided; "mazepath n cells..." the path.
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    if (w[0] === "maze") {
      this.kind = n[0];
      this.m.wall = Uint8Array.from(w[4] ?? "", (c) => (c === "1" ? 1 : 0));
      maze.restart(this.m);
      this.next.fill(0);
      this.cursor = this.questions = 0;
      this.asking = -1;
      this.path = [];
      this.running = n[1] === 1;
      this.note = this.running ? "the wave spreads, on the CYD" : "tap walls on the CYD, START to run";
    } else if (w[0] === "mazeq") {
      const [i, fired] = n;
      this.running = true;
      this.asking = i;
      this.cursor = i + 1;
      this.next[i] = fired;
      this.questions++;
    } else if (w[0] === "mazegen") {
      const g = n[0];
      for (let i = 0; i < maze.CELLS; i++) if (this.next[i]) this.m.dist[i] = g;
      this.next.fill(0);
      this.m.gen = g;
      this.cursor = 0;
      this.asking = -1;
      this.note = `generation ${g}, on the CYD`;
    } else if (w[0] === "mazepath") {
      this.finish(n.slice(1));
    } else if (w[0] === "mazestop") {
      this.running = false;
      this.asking = -1;
      if (!this.path.length) this.note = n[0] ? `no way through: the wave stopped at generation ${this.m.gen}` : "stopped";
    }
    this.changed();
  }
}

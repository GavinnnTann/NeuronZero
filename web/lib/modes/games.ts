// The two games: the relay neuron plays Snake, ranking the moves it could
// make two questions a move, and Flappy Bird, one question a frame. AI:
// the board decides; YOU: the arrow keys steer the snake, and space (or a
// click) flaps.
import * as flappy from "../cyd/flappy.ts";
import * as snake from "../cyd/snake.ts";
import { FLAPPY_NAMES, FLAPPY_PROGRAMS } from "../cyd/tables.ts";
import { Base, randomSeed } from "./engine.ts";

const AI_TICK_MS = 150;
const YOU_TICK_MS = 400;
const FLAPPY_FRAME_MS = 50;

export const SNAKE_LABELS = snake.FACT_NAMES.flatMap((f) => snake.MOVE_NAMES.map((m) => `${f} ${m}`));

export class SnakeEngine extends Base {
  labels = SNAKE_LABELS;
  game = snake.newGame(randomSeed());
  ai = true;
  profile = 0;
  running = false;
  best = 0;
  view: snake.View = snake.look(this.game);
  chosen = -1; // the move the board chose, as a column
  asked: { a: number; b: number; yes: boolean }[] = [];
  note = "START: the board plays";
  want: snake.Dir = 1; // YOU: where the last key pointed

  reset() {
    this.game = snake.newGame(randomSeed());
    this.view = snake.look(this.game);
    this.running = false;
    this.chosen = -1;
    this.asked = [];
    this.want = this.game.dir;
    this.note = "START: the board plays";
    this.relay.count();
    this.relay.park();
    this.changed();
  }

  toggle() {
    if (this.game.over) this.reset();
    this.running = !this.running;
    if (!this.running) this.relay.park();
    this.note = this.running ? (this.ai ? "the board is playing" : "arrow keys steer") : "stopped";
    this.changed();
  }

  get profileName() {
    return (this.ai ? snake.profileFor(this.game, this.profile) : snake.PROFILES[this.profile]).name;
  }

  tick(): number | null {
    if (!this.running) return null;
    const g = this.game;
    const v = snake.look(g);
    this.view = v;
    this.asked = [];
    let board = 0;
    let m = snake.STRAIGHT;
    if (this.ai) {
      const p = snake.profileFor(g, this.profile);
      m = snake.choose(v, (a, b) => {
        this.relay.program = `${snake.MOVE_NAMES[a]} beats ${snake.MOVE_NAMES[b]}? ${p.name}`;
        const yes = this.relay.ask(snake.pairProgram(p, a, b), v.bits);
        board += this.relay.ms;
        this.asked.push({ a, b, yes });
        return yes;
      });
      if (m < 0) return this.over("boxed in");
    } else {
      for (let k = 0; k < snake.MOVES; k++) if (snake.turn(g.dir, k) === this.want) m = k;
    }
    this.chosen = m;
    if (!snake.step(g, snake.turn(g.dir, m))) return this.over("crashed");
    this.best = Math.max(this.best, g.score);
    if (g.over) return this.over(g.won ? "the board is full: won" : "it only loops: called off");
    this.changed();
    return (this.ai ? AI_TICK_MS : YOU_TICK_MS) + board;
  }

  // The CYD's own game: "snake dir score best over won fx fy bits alive
  // chosen ai profile len x0 y0 ...".
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    const [dir, score, best, over, won, fx, fy, bits, alive, chosen, ai, profile, len] = n;
    const body = Array.from({ length: len }, (_, i) => ({ x: n[13 + 2 * i], y: n[14 + 2 * i] }));
    Object.assign(this.game, { body, dir, food: { x: fx, y: fy }, score, over: over === 1, won: won === 1 });
    this.best = best;
    this.view = { alive: [alive & 1, alive & 2, alive & 4].map(Boolean), bits };
    this.chosen = chosen;
    this.ai = ai === 1;
    this.profile = profile;
    this.running = chosen >= 0 && !over;
    this.asked = [];
    this.note = over ? `game over - score ${score}` : this.running ? "the board is playing, on the CYD" : "START on the CYD";
    this.changed();
  }

  private over(why: string): number {
    this.game.over = true;
    this.running = false;
    this.note = `${why} - score ${this.game.score}`;
    this.relay.park();
    this.changed();
    return 0;
  }
}

export class FlappyEngine extends Base {
  labels = flappy.INPUT_NAMES;
  game = flappy.newGame(randomSeed());
  ai = true;
  profile = 0;
  running = false;
  best = 0;
  bits = 0;
  flap = false; // this frame's decision
  youFlap = false;
  note = "START: the board flies";

  get profileName() {
    return FLAPPY_NAMES[this.profile];
  }

  reset() {
    this.game = flappy.newGame(randomSeed());
    this.running = false;
    this.bits = 0;
    this.flap = false;
    this.note = "START: the board flies";
    this.relay.count();
    this.relay.park();
    this.changed();
  }

  toggle() {
    if (this.game.over) this.reset();
    this.running = !this.running;
    if (!this.running) this.relay.park();
    this.note = this.running ? (this.ai ? "the board decides every frame" : "space or click to flap") : "stopped";
    this.changed();
  }

  tick(): number | null {
    if (!this.running) return null;
    const g = this.game;
    this.bits = flappy.sense(g);
    if (this.ai) {
      this.relay.program = `${this.profileName}: flap?`;
      this.flap = this.relay.ask(FLAPPY_PROGRAMS[this.profile], this.bits);
    } else {
      this.flap = this.youFlap;
      this.youFlap = false;
    }
    flappy.step(g, this.flap);
    this.best = Math.max(this.best, g.score);
    if (g.over) {
      this.running = false;
      this.note = g.won ? `${flappy.WIN} pipes: won` : `crashed at ${g.score} pipes`;
      this.relay.park();
    }
    this.changed();
    return FLAPPY_FRAME_MS;
  }

  // The CYD's own flight: "flappy y vy score best frames over won ai
  // profile bits flap", then each pipe's x and gap.
  live(w: string[]) {
    const n = w.slice(1).map(Number);
    const [y, vy, score, best, frames, over, won, ai, profile, bits, flap] = n;
    Object.assign(this.game, { y, vy, score, frames, over: over === 1, won: won === 1 });
    this.game.pipes = Array.from({ length: flappy.PIPES }, (_, i) => ({ x: n[11 + 2 * i], gap: n[12 + 2 * i] }));
    Object.assign(this, { best, ai: ai === 1, profile, bits, flap: flap === 1, running: frames > 0 && !over });
    this.note = over ? (won ? `${flappy.WIN} pipes: won` : `crashed at ${score} pipes`) : "flying on the CYD";
    this.changed();
  }
}

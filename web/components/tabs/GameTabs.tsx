"use client";
// The games: the relay neuron plays Snake (two questions a move: does this
// way beat that one?) and Flappy Bird (one a frame: flap?). AI, the board
// decides; YOU, the arrow keys steer and space flaps.
import { useEffect, useMemo } from "react";
import { AMBER, box, CYAN, DIM, disc, ease, EDGE, glow, GREEN, line, OFF, RED, SOFT, text, YELLOW, type Ctx } from "@/components/flat/kit";
import { BOARD_H, BOARD_W, RelayBoard } from "@/components/flat/relayboard";
import View2D from "@/components/flat/View2D";
import * as flappy from "@/lib/cyd/flappy";
import * as snake from "@/lib/cyd/snake";
import { FLAPPY_NAMES } from "@/lib/cyd/tables";
import { FlappyEngine, SnakeEngine } from "@/lib/modes/games";
import { act, cycle, ModeTab, type TabProps, useMode } from "./ModeTab";

const C = 56; // a snake cell
const KEYS: Record<string, snake.Dir> = { ArrowUp: 0, ArrowRight: 1, ArrowDown: 2, ArrowLeft: 3 };
const DX = [0, 1, 0, -1];
const DY = [-1, 0, 1, 0];
const FACT_COLOUR = [GREEN, YELLOW, CYAN];

function snakeScene(engine: SnakeEngine) {
  return () => {
    const side = snake.N * C;
    const bx = side + 32;
    const board = new RelayBoard(engine.labels);
    const shown: { x: number; y: number }[] = [];
    const at = (c: snake.Cell) => ({ x: (c.x + 0.5) * C, y: (c.y + 0.5) * C });

    // An arrow from the head one cell along d, its move's name at the tip.
    const arrow = (g: Ctx, hx: number, hy: number, d: number, colour: string, dead: boolean, name: string) => {
      const ex = hx + DX[d] * C * 0.95;
      const ey = hy + DY[d] * C * 0.95;
      const sx = hx + DX[d] * C * 0.38;
      const sy = hy + DY[d] * C * 0.38;
      line(g, [[sx, sy], [ex, ey]], colour, 4, dead ? [5, 5] : []);
      const a = Math.atan2(ey - sy, ex - sx);
      line(g, [[ex - 11 * Math.cos(a - 0.5), ey - 11 * Math.sin(a - 0.5)], [ex, ey], [ex - 11 * Math.cos(a + 0.5), ey - 11 * Math.sin(a + 0.5)]], colour, 4);
      if (dead) text(g, "x", ex + DX[d] * 10, ey + DY[d] * 10, 14, RED, "center", 700);
      else text(g, name, ex + DX[d] * 12 + DY[d] * 0, ey + DY[d] * 12, 13, colour, "center", 700);
    };

    return {
      size: [bx + BOARD_W, side] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const game = engine.game;
        for (let y = 0; y < snake.N; y++)
          for (let x = 0; x < snake.N; x++) {
            g.fillStyle = (x + y) % 2 ? "#141b3c" : "#18204a";
            g.fillRect(x * C, y * C, C, C);
          }
        box(g, -2, -2, side + 4, side + 4, 4, undefined, EDGE, 3);

        // The food, pulsing.
        if (game.food.x >= 0) {
          const f = at(game.food);
          glow(g, RED, 16, () => disc(g, f.x, f.y, C * (0.26 + 0.03 * Math.sin(t * 5)), RED));
        }

        // The body: a thick line through its cells, then each cell, fading
        // to the tail; the head larger, with eyes the way it faces.
        const body = game.body;
        while (shown.length < body.length) shown.push(at(body[shown.length]));
        shown.length = body.length;
        body.forEach((c, i) => {
          const p = at(c);
          const k = 1 - Math.exp(-dt * 24);
          shown[i].x += (p.x - shown[i].x) * k;
          shown[i].y += (p.y - shown[i].y) * k;
        });
        const dead = game.over && !game.won;
        if (shown.length > 1) line(g, shown.map((p) => [p.x, p.y] as [number, number]), "#2f7d3a", C * 0.5);
        for (let i = shown.length - 1; i >= 0; i--) {
          const p = shown[i];
          const head = i === 0;
          const s = head ? C * 0.84 : C * (0.72 - (0.18 * i) / snake.CELLS);
          const fade = head ? 1 : 1 - (0.45 * i) / body.length;
          g.globalAlpha = fade;
          box(g, p.x - s / 2, p.y - s / 2, s, s, s * 0.3, head ? (dead ? RED : "#7dff8a") : GREEN);
          g.globalAlpha = 1;
        }
        if (shown.length) {
          const h = shown[0];
          const d = game.dir;
          const fx = DX[d];
          const fy = DY[d];
          for (const side of [-1, 1]) {
            const ex = h.x + fx * C * 0.16 + -fy * side * C * 0.17;
            const ey = h.y + fy * C * 0.16 + fx * side * C * 0.17;
            disc(g, ex, ey, 5, "#0b0f24");
            disc(g, ex + fx * 1.5, ey + fy * 1.5, 2, "#ffffff");
          }
          // The three ways it could go, from its head.
          if (!game.over)
            [0, 1, 2].forEach((m) => {
              const alive = engine.view.alive[m];
              const chosen = engine.chosen === m && engine.running;
              arrow(g, h.x, h.y, snake.turn(d, m), !alive ? "#7a2a3a" : chosen ? YELLOW : "#6a7ab8", !alive, snake.MOVE_NAMES[m]);
            });
        }

        board.draw(g, bx, 0, engine.relay.last, dt);

        // The nine facts on the relays, as a table: a row per move.
        const ty = BOARD_H + 22;
        const cw = 52;
        const tx = bx + BOARD_W - 3 * cw;
        snake.FACT_NAMES.forEach((f, k) => text(g, f, tx + (k + 0.5) * cw, ty, 11, FACT_COLOUR[k]));
        snake.MOVE_NAMES.forEach((m, r) => {
          const y = ty + 22 + r * 24;
          const chosen = engine.chosen === r && engine.running;
          text(g, m === "L" ? "left" : m === "S" ? "straight" : "right", tx - 10, y, 12, chosen ? YELLOW : SOFT, "right", chosen ? 700 : 500);
          snake.FACT_NAMES.forEach((_, k) => {
            const on = (engine.view.bits >> snake.bitOf(k, r)) & 1;
            const cx = tx + (k + 0.5) * cw;
            if (on) glow(g, FACT_COLOUR[k], 8, () => disc(g, cx, y, 7, FACT_COLOUR[k]));
            else disc(g, cx, y, 7, OFF, "#3b4a85", 1);
          });
        });
      },
      caption: () => {
        const q = engine.asked.map((a) => `${snake.MOVE_NAMES[a.a]} beats ${snake.MOVE_NAMES[a.b]}? ${a.yes ? "yes" : "no"}`).join(", ");
        return `${engine.note}${q ? `  -  ${q}` : ""}`;
      },
    };
  };
}

export function SnakeTab(props: TabProps<SnakeEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => snakeScene(engine), [engine]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const d = KEYS[e.key];
      if (d === undefined || engine.ai) return;
      e.preventDefault();
      if ((d + 2) % 4 !== engine.game.dir) engine.want = d; // not a reversal
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [engine]);
  const g = engine.game;
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="Every move is two questions to the neuron: does this way beat that one? SAFE, GAIN and TIDY for left, straight and right.">
      <div className="score"><b>{g.score}</b> eaten <span>best {engine.best}</span></div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.toggle())}>{engine.running ? "STOP" : "START"}</button>
        <button onClick={act(remote, "n", () => engine.reset())}>RESET</button>
      </div>
      <div className="buttons">
        <div className="toggle">
          <button className={engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "" : "a", () => engine.set({ ai: true }))}>AI</button>
          <button className={!engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "a" : "", () => engine.set({ ai: false, want: g.dir }))}>YOU</button>
        </div>
        <select value={engine.profile} aria-label="Profile"
          onChange={(e) => cycle(remote, "p", engine.profile, Number(e.target.value), snake.PROFILES.length, () => engine.set({ profile: Number(e.target.value) }))}>
          {snake.PROFILES.map((p, i) => (
            <option key={p.name} value={i}>{p.name}: {p.weight.join(", ")}</option>
          ))}
        </select>
      </div>
      <p className="note">
        {engine.ai ? `Profile ${engine.profileName}` : "Arrow keys steer"}. Weights are SAFE, GAIN and TIDY in wiper steps; a snake
        that goes {snake.HUNGRY} moves without food switches to GREED.
      </p>
    </ModeTab>
  );
}

const K = 2; // a flappy pixel, in world units

function flappyScene(engine: FlappyEngine) {
  return () => {
    const W = flappy.W * K;
    const H = flappy.H * K;
    const FLOOR = 16 * K;
    const bx = W + 32;
    const board = new RelayBoard(engine.labels);
    let by = -1;
    let flapAt = -1;
    let shownFrame = -1;
    return {
      size: [bx + BOARD_W, H + FLOOR] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const game = engine.game;
        g.save();
        g.beginPath();
        g.rect(0, 0, W, H + FLOOR);
        g.clip();
        g.fillStyle = "#0f1734";
        g.fillRect(0, 0, W, H);
        g.fillStyle = "#3a2f1a";
        g.fillRect(0, H, W, FLOOR);
        g.fillStyle = "#5a4826";
        g.fillRect(0, H, W, 4);

        // The pipes, each with a lip at the gap.
        for (const p of game.pipes) {
          const x = p.x * K;
          const pw = flappy.PIPE_W * K;
          const top = (p.gap - flappy.GAP / 2) * K;
          const bottom = (p.gap + flappy.GAP / 2) * K;
          g.fillStyle = "#2f9e4f";
          g.fillRect(x, 0, pw, top);
          g.fillRect(x, bottom, pw, H - bottom);
          g.fillStyle = "#3fc266";
          g.fillRect(x - 4, top - 14, pw + 8, 14);
          g.fillRect(x - 4, bottom, pw + 8, 14);
          g.fillStyle = "#1f6e36";
          g.fillRect(x + pw - 8, 0, 8, top - 14);
          g.fillRect(x + pw - 8, bottom + 14, 8, H - bottom - 14);
        }

        // The ruler the bird is measured with: the gap's centre, and the LOW
        // lines below it, lit once the bird is under them.
        const tp = flappy.target(game);
        const bxp = flappy.BIRD_X * K;
        line(g, [[bxp - 60, tp.gap * K], [bxp + 60, tp.gap * K]], AMBER, 2);
        [-8, 4, 12, 20, 28].forEach((px, i) => {
          const on = (engine.bits >> i) & 1;
          g.globalAlpha = on ? 0.95 : 0.25;
          line(g, [[bxp - 46, (tp.gap + px) * K], [bxp + 46, (tp.gap + px) * K]], CYAN, 1.5);
          g.globalAlpha = 1;
        });

        // The bird, tipped as it climbs or falls, and a puff when it flaps.
        const target = (game.y / flappy.Q) * K;
        by = by < 0 ? target : ease(by, target, dt, 30);
        if (game.frames !== shownFrame) {
          shownFrame = game.frames;
          if (engine.flap && engine.running) flapAt = t;
        }
        const age = t - flapAt;
        if (age < 0.35) {
          g.globalAlpha = 0.5 * (1 - age / 0.35);
          disc(g, bxp - 18, by + 12 + age * 50, 10 + age * 40, "#ffffff");
          g.globalAlpha = 1;
        }
        const r = flappy.BIRD_R * K * 1.3;
        g.save();
        g.translate(bxp, by);
        g.rotate(Math.max(-0.5, Math.min(0.6, game.vy / 300)));
        glow(g, YELLOW, 10, () => disc(g, 0, 0, r, YELLOW));
        const wing = engine.flap ? Math.sin(t * 40) * 6 : 2;
        g.beginPath();
        g.ellipse(-4, 2 + wing, 8, 4.5, 0, 0, 2 * Math.PI);
        g.fillStyle = "#ffd24a";
        g.fill();
        disc(g, 6, -5, 4, "#ffffff");
        disc(g, 7, -5, 2, "#111111");
        g.beginPath();
        g.moveTo(r - 2, -1);
        g.lineTo(r + 7, 2);
        g.lineTo(r - 2, 5);
        g.fillStyle = AMBER;
        g.fill();
        g.restore();
        g.restore();
        box(g, -2, -2, W + 4, H + FLOOR + 4, 4, undefined, EDGE, 3);

        board.draw(g, bx, 0, engine.relay.last, dt);
        const s = !engine.running ? "" : engine.flap ? "FLAP" : "wait";
        if (s === "FLAP") glow(g, YELLOW, 14, () => text(g, s, bx + BOARD_W / 2, BOARD_H + 50, 40, YELLOW, "center", 800));
        else if (s) text(g, s, bx + BOARD_W / 2, BOARD_H + 50, 40, DIM, "center", 800);
      },
      click: (x: number, y: number) => {
        if (!engine.ai && x >= 0 && x <= W && y >= 0 && y <= H + FLOOR) engine.youFlap = true;
      },
      caption: () => `${engine.note}  -  ${engine.game.score} pipes`,
    };
  };
}

export function FlappyTab(props: TabProps<FlappyEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => flappyScene(engine), [engine]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== " " || engine.ai) return;
      e.preventDefault();
      if (remote) remote("f");
      else engine.youFlap = true;
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [engine, remote]);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="One question a frame: nine facts about the bird and the pipe ahead on the relays, and MATCH is a flap.">
      <div className="score"><b>{engine.game.score}</b> pipes <span>best {engine.best}</span></div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.toggle())}>{engine.running ? "STOP" : "START"}</button>
        <button onClick={act(remote, "n", () => engine.reset())}>RESET</button>
      </div>
      <div className="buttons">
        <div className="toggle">
          <button className={engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "" : "a", () => engine.set({ ai: true }))}>AI</button>
          <button className={!engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "a" : "", () => engine.set({ ai: false }))}>YOU</button>
        </div>
        <select value={engine.profile} aria-label="Program"
          onChange={(e) => cycle(remote, "p", engine.profile, Number(e.target.value), FLAPPY_NAMES.length, () => engine.set({ profile: Number(e.target.value) }))}>
          {FLAPPY_NAMES.map((n, i) => (
            <option key={n} value={i}>{n}</option>
          ))}
        </select>
      </div>
      <p className="note">
        {engine.ai ? `The ${engine.profileName} program flies. ` : "Space, or a click on the field, flaps. "}
        LOW lines: the bird is that far below the gap&apos;s centre; HIT TOP and HIT BOT look four frames ahead.
      </p>
    </ModeTab>
  );
}


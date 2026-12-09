"use client";
// Two searches on one neuron: four in a row against it, looking one move
// ahead column by column, and a maze it floods breadth first, cell by cell.
import { useMemo } from "react";
import { AMBER, BG, box, type Ctx, CYAN, disc, ease, EDGE, glow, GREEN, line, RED, text, YELLOW } from "@/components/flat/kit";
import { BOARD_H, BOARD_W, RelayBoard } from "@/components/flat/relayboard";
import View2D from "@/components/flat/View2D";
import * as four from "@/lib/cyd/four";
import * as maze from "@/lib/cyd/maze";
import type { FourEngine, MazeEngine } from "@/lib/modes/search";
import { act, cycle, ModeTab, type TabProps, useMode } from "./ModeTab";

// --- FOUR ---------------------------------------------------------------

const P = 60; // a cell
const TOP = 44; // room above the board for a and b

function fourScene(engine: FourEngine) {
  return () => {
    const W = four.COLS * P;
    const H = four.ROWS * P;
    const bx = W + 32;
    const board = new RelayBoard(engine.labels);
    const at = (cell: number) => ({ x: ((cell % four.COLS) + 0.5) * P, y: TOP + (Math.floor(cell / four.COLS) + 0.5) * P });
    const fall = Array(four.CELLS).fill(0);
    const glowA = Array(four.COLS).fill(0);
    return {
      size: [bx + BOARD_W, TOP + H + 8] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const game = engine.game;
        const cmp = engine.comparing;
        box(g, -6, TOP - 6, W + 12, H + 12, 12, "#1b2a6b", "#2c3f8f", 2);
        // The two columns being weighed: a amber, b cyan.
        for (let c = 0; c < four.COLS; c++) {
          const which = cmp?.[0] === c ? AMBER : cmp?.[1] === c ? CYAN : "";
          glowA[c] = ease(glowA[c], which ? 1 : 0, dt, 12);
          if (glowA[c] > 0.02 && which) {
            g.globalAlpha = 0.28 * glowA[c];
            box(g, c * P + 3, TOP - 3, P - 6, H + 6, 8, which);
            g.globalAlpha = 1;
          }
        }
        for (let i = 0; i < four.CELLS; i++) {
          const { x, y } = at(i);
          const mark = game.cell[i];
          disc(g, x, y, P * 0.38, BG);
          fall[i] = mark ? ease(fall[i], 1, dt, 9) : 0;
          if (!mark) continue;
          const row = Math.floor(i / four.COLS);
          const yy = y - (1 - fall[i]) * (row + 1.5) * P;
          const colour = mark === four.O ? RED : YELLOW;
          disc(g, x, yy, P * 0.38, colour);
          disc(g, x, yy, P * 0.26, undefined, mark === four.O ? "#c04848" : "#c9b41a", 3);
        }
        if (cmp) {
          text(g, "a", (cmp[0] + 0.5) * P, TOP / 2 - 4, 22, AMBER, "center", 700);
          text(g, "b", (cmp[1] + 0.5) * P, TOP / 2 - 4, 22, CYAN, "center", 700);
        }
        if (game.line.length === 4) {
          const p = at(game.line[0]);
          const q = at(game.line[3]);
          glow(g, GREEN, 12 + 6 * Math.sin(t * 6), () => line(g, [[p.x, p.y], [q.x, q.y]], GREEN, 8));
        }
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      click(x: number, y: number) {
        const c = Math.floor(x / P);
        if (c >= 0 && c < four.COLS && y >= 0 && y <= TOP + H) engine.drop(c);
      },
      caption: () => engine.note,
    };
  };
}

export function FourTab(props: TabProps<FourEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => fourScene(engine), [engine]);
  const over = engine.game.winner !== four.EMPTY;
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="Four in a row: you are yellow. For each pair of open columns the board answers: does column a beat column b? WIN, BLOCK, SAFE, THREE, and the middle.">
      <div className="score">
        you <b>{engine.wins}</b> <span>neuron {engine.losses}, draws {engine.draws}</span>
      </div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.newGame())} disabled={!remote && engine.thinking}>NEW</button>
        <button onClick={act(remote, "n", () => engine.resetScore())} disabled={!remote && engine.thinking}>RESET</button>
        <div className="toggle">
          <button className={engine.youFirst ? "on" : ""} onClick={act(remote, engine.youFirst ? "" : "a", () => engine.set({ youFirst: true }))}>you first</button>
          <button className={!engine.youFirst ? "on" : ""} onClick={act(remote, engine.youFirst ? "a" : "", () => engine.set({ youFirst: false }))}>it first</button>
        </div>
      </div>
      <div className="columns">
        {Array.from({ length: four.COLS }, (_, c) => (
          <button key={c} disabled={over || engine.thinking || four.landing(engine.game, c) < 0}
            onClick={act(remote, String(c), () => engine.drop(c))} title={`drop a disc in column ${c + 1}`}>
            {c + 1}
          </button>
        ))}
      </div>
      <p className="note">
        Click a column, here or on the board. Weights 112, 64, 32, 16 on a&apos;s facts, the same negated on b&apos;s, 16 when a is
        nearer the middle, bias -8: each fact outranks everything below it, and every answer is 8 steps clear. It looks one move
        ahead, so two threats at once beat it.
      </p>
    </ModeTab>
  );
}

// --- MAZE ---------------------------------------------------------------

const M = 26; // a maze cell

function mazeScene(engine: MazeEngine) {
  return () => {
    const n = maze.CELLS;
    const side = maze.N * M;
    const bx = side + 32;
    const board = new RelayBoard(engine.labels);
    let onPath = new Set<number>();
    let pathSeen: number[] = [];
    return {
      size: [bx + BOARD_W, Math.max(side, BOARD_H)] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const m = engine.m;
        if (engine.path !== pathSeen) {
          pathSeen = engine.path;
          onPath = new Set(engine.path);
        }
        const top = Math.max(1, m.gen);
        box(g, -3, -3, side + 6, side + 6, 4, undefined, EDGE, 2);
        for (let i = 0; i < n; i++) {
          const x = (i % maze.N) * M;
          const y = Math.floor(i / maze.N) * M;
          const d = m.dist[i];
          const wall = m.wall[i] === 1;
          let fill: string;
          if (wall) fill = "#3b4a85";
          else if (onPath.has(i)) fill = `hsl(54, 98%, ${50 + 8 * Math.sin(t * 5 - d * 0.4)}%)`;
          else if (d !== maze.FAR) fill = `hsl(${180 + 108 * (d / top)}, 70%, 42%)`;
          else if (engine.next[i]) fill = "#2c5a3a";
          else fill = "#141c3f";
          g.fillStyle = fill;
          g.fillRect(x + 1, y + 1, M - 2, M - 2);
          if (wall) {
            g.fillStyle = "#4e5fa3";
            g.fillRect(x + 1, y + 1, M - 2, 4);
          }
          if (!wall && d !== maze.FAR && !onPath.has(i) && i !== maze.START && i !== maze.GOAL)
            text(g, String(d), x + M / 2, y + M / 2 + 1, 10, "rgba(255,255,255,0.55)", "center", 500);
        }
        if (engine.asking >= 0) {
          const i = engine.asking;
          const x = (i % maze.N) * M;
          const y = Math.floor(i / maze.N) * M;
          const c = m.wall[i] ? RED : AMBER;
          glow(g, c, 12, () => box(g, x, y, M, M, 4, undefined, c, 3));
        }
        for (const [i, name, c] of [[maze.START, "S", GREEN], [maze.GOAL, "G", RED]] as const) {
          const x = (i % maze.N) * M + M / 2;
          const y = Math.floor(i / maze.N) * M + M / 2;
          disc(g, x, y, M * 0.42, c);
          text(g, name, x, y + 1, 14, "#0b0f24", "center", 800);
        }
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      click(x: number, y: number) {
        const cx = Math.floor(x / M);
        const cy = Math.floor(y / M);
        if (cx >= 0 && cy >= 0 && cx < maze.N && cy < maze.N) engine.edit(cy * maze.N + cx);
      },
      caption: () => engine.note,
    };
  };
}

export function MazeTab(props: TabProps<MazeEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => mazeScene(engine), [engine]);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="A maze flooded by the board, a generation at a time: a cell is reached when it is open and a neighbour was reached. Then the shortest path runs back down the generations.">
      <div className="score">
        <b>{engine.m.gen}</b> generations <span>{maze.reachedCount(engine.m)} reached, {engine.questions} questions</span>
      </div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.toggle())}>{engine.running ? "STOP" : "START"}</button>
        <button onClick={act(remote, "n", () => engine.carve())} title="a new maze">NEW</button>
        <select value={engine.kind} aria-label="Maze" title="PERFECT: one way through; LOOPS: several, so the shortest matters"
          onChange={(e) => cycle(remote, "p", engine.kind, Number(e.target.value), maze.KIND_NAMES.length, () => engine.carve(Number(e.target.value)))}>
          {maze.KIND_NAMES.map((k, i) => (
            <option key={k} value={i}>{k}</option>
          ))}
        </select>
      </div>
      <p className="note">
        Inputs N, W, E, S: that neighbour was reached; the centre: this cell is open. 24 a neighbour, 112 the cell, bias -124, so
        a wall with all four neighbours reached still says no, 28 steps clear. Only cells beside the newest wave are asked, walls
        too: the board tells them apart. Click a cell between runs to knock a wall down or put one up.
      </p>
    </ModeTab>
  );
}

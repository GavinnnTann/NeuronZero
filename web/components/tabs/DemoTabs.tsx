"use client";
// The demo screens: Life on a torus (drawn flat), a convolution layer, the perceptron
// learning on the board, XOR from three runs of the neuron, and noughts and
// crosses against it. Each asks the relay neuron one question at a time.
import { useMemo } from "react";
import DrawPad from "@/components/DrawPad";
import { AMBER, box, type Ctx, CYAN, DIM, disc, ease, EDGE, glow, GREEN, line, OFF, PANEL, RED, SOFT, text, TEXT, YELLOW } from "@/components/flat/kit";
import { BOARD_H, BOARD_W, RelayBoard } from "@/components/flat/relayboard";
import View2D from "@/components/flat/View2D";
import * as conv from "@/lib/cyd/conv";
import { convCells, screenInk } from "@/lib/cyd/features";
import * as learn from "@/lib/cyd/learn";
import * as life from "@/lib/cyd/life";
import * as ttt from "@/lib/cyd/ttt";
import * as xornet from "@/lib/cyd/xornet";
import { ConvEngine, LearnEngine, LifeEngine, TttEngine, XorEngine } from "@/lib/modes/demos";
import { PAD } from "./DigitTabs";
import { act, cycle, ModeTab, type TabProps, useMode } from "./ModeTab";

// --- LIFE ---------------------------------------------------------------

const L = 36; // a Life cell

// The 10 x 10 world flat, with a ring of the far edges' cells, faint,
// around it: the world is a torus, so they are its neighbours too.
function lifeScene(engine: LifeEngine) {
  return () => {
    const N = life.N;
    const side = (N + 2) * L;
    const bx = side + 32;
    const board = new RelayBoard(engine.labels);
    const colourOf = (i: number) => {
      const pending = engine.running && engine.pass === 0 && i < engine.cursor && engine.next[i];
      if (engine.asking === i) return engine.pass ? RED : AMBER;
      return engine.world[i] ? "#7dff8a" : pending ? "#2c5a3a" : "#222b58";
    };
    return {
      size: [bx + BOARD_W, Math.max(side, BOARD_H)] as [number, number],
      draw(g: Ctx, _t: number, dt: number) {
        for (let gy = -1; gy <= N; gy++)
          for (let gx = -1; gx <= N; gx++) {
            const ghost = gx < 0 || gy < 0 || gx >= N || gy >= N;
            const i = life.at(gx, gy);
            const x = (gx + 1) * L;
            const y = (gy + 1) * L;
            g.globalAlpha = ghost ? 0.25 : 1;
            const c = colourOf(i);
            const lit = engine.world[i] || engine.asking === i;
            if (lit && !ghost) glow(g, c, 10, () => box(g, x + 2, y + 2, L - 4, L - 4, 6, c));
            else box(g, x + 2, y + 2, L - 4, L - 4, 6, c);
          }
        g.globalAlpha = 1;
        box(g, L - 1, L - 1, N * L + 2, N * L + 2, 4, undefined, EDGE, 2);
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      click(x: number, y: number) {
        const cx = Math.floor(x / L) - 1;
        const cy = Math.floor(y / L) - 1;
        if (cx >= 0 && cy >= 0 && cx < N && cy < N) engine.edit(life.at(cx, cy));
      },
      caption: () => `generation ${engine.gen}, ${life.population(engine.world)} alive - ${engine.running ? (engine.pass ? "CROWDED?" : "ENOUGH?") : "click cells to edit"}`,
    };
  };
}

export function LifeTab(props: TabProps<LifeEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => lifeScene(engine), [engine]);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="Conway's Life on a 10 x 10 torus: every cell of every generation is decided by the board, two programs a generation.">
      <div className="score"><b>{engine.gen}</b> generations <span>{life.population(engine.world)} alive</span></div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.toggle())}>{engine.running ? "STOP" : "START"}</button>
        <button onClick={act(remote, "n", () => engine.seed())} title={remote ? "CLR on the CYD: an empty world" : "the pattern again"}>
          {remote ? "CLR" : "NEW"}
        </button>
        <select value={engine.pattern} aria-label="Pattern"
          onChange={(e) => cycle(remote, "p", engine.pattern, Number(e.target.value), life.PATTERN_NAMES.length, () => engine.seed(Number(e.target.value)))}>
          {life.PATTERN_NAMES.map((p, i) => (
            <option key={p} value={i}>{p}</option>
          ))}
        </select>
      </div>
      <p className="note">
        v = 2 x neighbours + the cell. ENOUGH fires at v &gt;= 5, CROWDED at v &gt;= 8; a cell lives on if ENOUGH
        and not CROWDED. A cell with nothing around it stays dead unasked. Amber: ENOUGH asked; red: CROWDED. The faint ring
        is the far edges: the world wraps round.
      </p>
    </ModeTab>
  );
}

// --- CONV ---------------------------------------------------------------

const MAP_COLOUR = ["#fde725", "#5ec962", "#38c6ff", "#ff8a80"];

function convScene(engine: ConvEngine) {
  return () => {
    const N = conv.N;
    const IC = 22; // an input cell
    const MC = 10; // a map cell
    const mapAt = (k: number) => ({ x: 300 + (k % 2) * 190, y: 24 + Math.floor(k / 2) * 160 });
    const bx = 300 + 190 + 164 + 32;
    const board = new RelayBoard(engine.labels);
    const grid = (g: Ctx, x0: number, y0: number, c: number, colour: (i: number) => string) => {
      for (let i = 0; i < N * N; i++) {
        g.fillStyle = colour(i);
        g.fillRect(x0 + (i % N) * c + 0.5, y0 + Math.floor(i / N) * c + 0.5, c - 1, c - 1);
      }
      box(g, x0 - 2, y0 - 2, N * c + 4, N * c + 4, 3, undefined, EDGE, 1.5);
    };
    return {
      size: [bx + BOARD_W, Math.max(24 + 160 + N * MC, BOARD_H)] as [number, number],
      draw(g: Ctx, _t: number, dt: number) {
        text(g, "the drawing, 12 x 12", (N * IC) / 2, 10, 12, SOFT);
        grid(g, 0, 24, IC, (i) => (engine.image[i] ? TEXT : OFF));
        conv.KERNEL.forEach((k, m) => {
          const { x, y } = mapAt(m);
          text(g, k.name, x + (N * MC) / 2, y - 12, 12, MAP_COLOUR[m]);
          grid(g, x, y, MC, (i) => (engine.out[m][i] === 1 ? MAP_COLOUR[m] : engine.out[m][i] === 0 ? OFF : "#10162e"));
          // The kernel's nine weights beside its map.
          k.k.forEach((v, j) => {
            box(g, x + N * MC + 10 + (j % 3) * 14, y + Math.floor(j / 3) * 14, 12, 12, 2, v > 0 ? GREEN : v < 0 ? RED : "#26305a");
          });
        });
        if (engine.running) {
          const { x, y } = engine.at;
          const wx = (x - 1) * IC;
          const wy = 24 + (y - 1) * IC;
          const k = engine.kernel === 0 ? conv.KERNELS - 1 : engine.kernel - 1;
          const mp = mapAt(k);
          g.globalAlpha = 0.6;
          line(g, [[wx + 1.5 * IC, wy + 1.5 * IC], [mp.x + (x + 0.5) * MC, mp.y + (y + 0.5) * MC]], YELLOW, 1.5);
          g.globalAlpha = 1;
          glow(g, YELLOW, 8, () => box(g, wx, wy, 3 * IC, 3 * IC, 3, undefined, YELLOW, 2.5));
          box(g, mp.x + x * MC - 1, mp.y + y * MC - 1, MC + 2, MC + 2, 2, undefined, YELLOW, 2);
        }
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      caption: () => engine.running ? `patch ${engine.at.x + 1}, ${engine.at.y + 1} through ${conv.KERNEL[engine.kernel].name}` : engine.note,
    };
  };
}

export function ConvTab(props: TabProps<ConvEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => convScene(engine), [engine]);
  const fired = engine.out.map((o) => o.reduce((a, v) => a + (v === 1 ? 1 : 0), 0));
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="A conv layer on one neuron: four 3x3 edge kernels slide over the drawing, every output pixel one question.">
      <DrawPad size={PAD} strokes={engine.strokes} sample={null} grid={12} disabled={engine.running || remote !== null}
        onStroke={(s) => engine.set({ strokes: s })} />
      <div className="buttons">
        <button className="primary" disabled={!remote && (engine.running || !engine.strokes.length)}
          onClick={act(remote, "g", () => engine.start(engine.strokes, convCells(screenInk(engine.strokes, PAD))))}>
          {remote && engine.running ? "STOP" : "GO"}
        </button>
        <button disabled={!remote && engine.running} onClick={act(remote, "n", () => engine.clear())}>CLR</button>
      </div>
      <p className="note">
        {conv.KERNEL.map((k, i) => `${k.name} ${fired[i]}`).join(", ")}. A stroke fires its kernel: its line weighs +1, the cells
        across it -1, and the neuron fires at 2. Blank patches stay dark unasked.
      </p>
    </ModeTab>
  );
}

// --- LEARN --------------------------------------------------------------

function learnScene(engine: LearnEngine) {
  return () => {
    const T = 56; // a pattern tile
    const wx = 3 * T + 44;
    const pitch = 36;
    const mid = 24 + 1.5 * T;
    const half = 1.5 * T - 6;
    const bx = wx + 10 * pitch + 32;
    const board = new RelayBoard(engine.labels);
    const sizes = Array(10).fill(0);
    let glowing = 0;
    let movedSeen = -1;
    return {
      size: [bx + BOARD_W, BOARD_H] as [number, number],
      draw(g: Ctx, _t: number, dt: number) {
        text(g, "the pattern", 1.5 * T, 10, 12, SOFT);
        for (let i = 0; i < 9; i++) {
          const on = (engine.bits >> i) & 1;
          const x = (i % 3) * T;
          const y = 24 + Math.floor(i / 3) * T;
          if (on) glow(g, CYAN, 10, () => box(g, x + 3, y + 3, T - 6, T - 6, 8, CYAN));
          else box(g, x + 3, y + 3, T - 6, T - 6, 8, OFF, EDGE, 1);
          text(g, `P${i}`, x + T / 2, y + T / 2, 12, on ? "#06202e" : DIM);
        }
        // The weights, and the bias: up for +, down for -.
        text(g, "the weights, and the bias", wx + 5 * pitch, 10, 12, SOFT);
        if (engine.moved !== movedSeen) {
          movedSeen = engine.moved;
          glowing = 1;
        }
        glowing = Math.max(0, glowing - dt * 2);
        line(g, [[wx - 6, mid], [wx + 10 * pitch, mid]], EDGE, 1.5);
        const values = [...engine.brain.w, engine.brain.bias / 4];
        values.forEach((v, i) => {
          sizes[i] = ease(sizes[i], v / learn.MAX_W, dt, 10);
          const x = wx + i * pitch + 6;
          const h = Math.max(Math.abs(sizes[i]) * half, 1);
          const colour = sizes[i] < 0 ? RED : GREEN;
          const hit = glowing > 0 && (i === 9 || (engine.bits >> i) & 1);
          const paint = () => box(g, x, sizes[i] < 0 ? mid : mid - h, pitch - 12, h, 3, colour);
          if (hit) glow(g, YELLOW, 16 * glowing, paint);
          else paint();
          text(g, i < 9 ? `P${i}` : "bias", x + (pitch - 12) / 2, mid + half + 14, 11, i < 9 && (engine.bits >> i) & 1 ? CYAN : DIM);
          const raw = i < 9 ? engine.brain.w[i] : engine.brain.bias;
          text(g, raw > 0 ? `+${raw}` : `${raw}`, x + (pitch - 12) / 2, mid + half + 30, 10, raw < 0 ? RED : SOFT, "center", 500);
        });
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      click(x: number, y: number) {
        if (engine.ai) return;
        const cx = Math.floor(x / T);
        const cy = Math.floor((y - 24) / T);
        if (cx >= 0 && cx < 3 && cy >= 0 && cy < 3) engine.setBit(cy * 3 + cx);
      },
      caption: () => engine.note,
    };
  };
}

export function LearnTab(props: TabProps<LearnEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => learnScene(engine), [engine]);
  const v = engine.verdict;
  const top = Math.max(20, ...engine.curve);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="The perceptron rule on the board: every weight starts at 0 and moves 16 steps when the board's own answer is wrong.">
      <div className="buttons">
        <div className="toggle">
          <button className={engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "" : "a", () => engine.set({ ai: true }))}>AI</button>
          <button className={!engine.ai ? "on" : ""} onClick={act(remote, engine.ai ? "a" : "", () => engine.set({ ai: false, running: false }))}>YOU</button>
        </div>
        <select value={engine.concept} aria-label="Concept"
          onChange={(e) => cycle(remote, "p", engine.concept, Number(e.target.value), learn.CONCEPTS.length, () => {
            engine.set({ concept: Number(e.target.value) });
            engine.reset();
          })}>
          {learn.CONCEPTS.map((c, i) => (
            <option key={c} value={i}>{c}: {learn.CONCEPT_NOTES[i]}</option>
          ))}
        </select>
      </div>
      {engine.ai ? (
        <div className="buttons">
          <button className="primary" onClick={act(remote, "g", () => engine.toggle())}>{engine.running ? "STOP" : "START"}</button>
          <button onClick={act(remote, "n", () => engine.reset())}>RESET</button>
        </div>
      ) : (
        <>
          <div className="nine pick">
            {Array.from({ length: 9 }, (_, i) => (
              <button key={i} className={(engine.bits >> i) & 1 ? "on" : ""} disabled={remote !== null} onClick={() => engine.setBit(i)}>P{i}</button>
            ))}
          </div>
          <div className="buttons">
            <button className="primary" disabled={remote !== null} onClick={() => engine.example(true)}>YES</button>
            <button className="primary" disabled={remote !== null} onClick={() => engine.example(false)}>NO</button>
            <button onClick={act(remote, "g", () => engine.ask())}>ASK</button>
            <button onClick={act(remote, "n", () => engine.reset())}>RESET</button>
          </div>
        </>
      )}
      <div className="score">
        <b>{engine.score}</b>/512 right <span>{engine.seen} examples, {engine.wrong} mistakes</span>
      </div>
      {v && (
        <p className="note">
          The board said {v.said ? "yes" : "no"}{v.want !== null && <>; the answer is {v.want ? "yes" : "no"}{v.moved ? ": the weights moved" : ""}</>}.
        </p>
      )}
      <svg className="curve" viewBox="0 0 240 48" aria-label="Mistakes per 20 examples">
        {engine.curve.map((n, i) => (
          <rect key={i} x={i * 10} y={48 - (44 * n) / top} width={8} height={(44 * n) / top} fill="#ff8a80" />
        ))}
        <text x="238" y="11" textAnchor="end">mistakes per 20</text>
      </svg>
    </ModeTab>
  );
}

// --- XOR ----------------------------------------------------------------

function xorScene(engine: XorEngine) {
  return () => {
    const pos = { A: [40, 80], B: [40, 230], H1: [200, 80], H2: [200, 230], OUT: [350, 155] } as const;
    const S = 200;
    const sx = 440;
    const sy = 82;
    const bx = sx + S + 64;
    const board = new RelayBoard(engine.labels);
    const edge = (g: Ctx, a: readonly number[], b: readonly number[], w: number) =>
      line(g, [[a[0], a[1]], [b[0], b[1]]], w > 0 ? GREEN : RED, 4);
    const node = (g: Ctx, p: readonly number[], name: string, on: boolean, asking: boolean, t: number) => {
      const r = asking ? 26 + 2 * Math.sin(t * 10) : 26;
      const c = asking ? AMBER : on ? YELLOW : OFF;
      if (on || asking) glow(g, c, 14, () => disc(g, p[0], p[1], r, c));
      else disc(g, p[0], p[1], r, c, "#3b4a85", 2);
      text(g, name, p[0], p[1] - 40, 14, TEXT);
      text(g, on ? "1" : "0", p[0], p[1] + 1, 16, on || asking ? "#0b0f24" : DIM, "center", 700);
    };
    // A neuron's line through the input square: A w0 + B w1 + bias = 0.
    const cut = (g: Ctx, k: number, colour: string, name: string) => {
      const [w0, w1] = xornet.WEIGHT[k];
      const bias = xornet.BIAS[k];
      const lo = -0.12;
      const hi = 1.12;
      const ends = [
        ...[lo, hi].map((a) => [a, -(bias + w0 * a) / w1]),
        ...[lo, hi].map((b) => [-(bias + w1 * b) / w0, b]),
      ].filter(([a, b]) => a >= lo - 1e-9 && a <= hi + 1e-9 && b >= lo - 1e-9 && b <= hi + 1e-9).slice(0, 2);
      const pts = ends.map(([a, b]) => [sx + a * S, sy + (1 - b) * S] as [number, number]);
      line(g, pts, colour, 2.5);
      const [ex, ey] = pts[0][0] > pts[1][0] ? pts[0] : pts[1];
      text(g, name, ex + 6, ey, 11, colour, "left");
    };
    return {
      size: [bx + BOARD_W, BOARD_H] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const two = engine.twoLayer;
        if (two) {
          edge(g, pos.A, pos.H1, 1);
          edge(g, pos.B, pos.H1, 1);
          edge(g, pos.A, pos.H2, 1);
          edge(g, pos.B, pos.H2, 1);
          edge(g, pos.H1, pos.OUT, 1);
          edge(g, pos.H2, pos.OUT, -1);
        } else {
          edge(g, pos.A, pos.OUT, 1);
          edge(g, pos.B, pos.OUT, 1);
        }
        node(g, pos.A, "A", engine.a, false, t);
        node(g, pos.B, "B", engine.b, false, t);
        if (two) {
          node(g, pos.H1, "OR", engine.fired[0], engine.asking === 0, t);
          node(g, pos.H2, "AND", engine.fired[1], engine.asking === 1, t);
        }
        node(g, pos.OUT, "OUT", engine.fired[2], engine.asking === 2, t);
        text(g, "green +, red -", 200, 290, 11, DIM);

        // The input square: XOR's yes corners can't be cut off by one line.
        text(g, "inputs A, B: one line can't cut off XOR's yes corners", sx + S / 2, 16, 11, SOFT);
        text(g, "yellow: XOR is 1", sx + S / 2, 34, 11, YELLOW, "center", 500);
        box(g, sx, sy, S, S, 2, undefined, EDGE, 1.5);
        for (let k = 0; k < 4; k++) {
          const a = k >> 1;
          const b = k & 1;
          const here = a === +engine.a && b === +engine.b;
          disc(g, sx + a * S, sy + (1 - b) * S, here ? 13 : 9, a !== b ? YELLOW : "#4a5a90", here ? TEXT : undefined, 2);
          text(g, `A${a} B${b}`, sx + a * S + (a ? 22 : -22), sy + (1 - b) * S + (b ? -18 : 18), 10, DIM, "center", 500);
        }
        cut(g, xornet.H1, two ? CYAN : YELLOW, two ? "OR" : "one line");
        if (two) cut(g, xornet.H2, AMBER, "AND");
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      caption: () => engine.note,
    };
  };
}

export function XorTab(props: TabProps<XorEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => xorScene(engine), [engine]);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="No single neuron computes XOR: one line can't split its corners. The board run three times, as two layers, can.">
      <div className="buttons">
        <button className={engine.a ? "primary" : ""} disabled={remote !== null} onClick={() => engine.setInputs(!engine.a, engine.b)}>A = {+engine.a}</button>
        <button className={engine.b ? "primary" : ""} disabled={remote !== null} onClick={() => engine.setInputs(engine.a, !engine.b)}>B = {+engine.b}</button>
        <button onClick={() => engine.run()} disabled={engine.busy || remote !== null}>RUN</button>
        <button className="primary" onClick={act(remote, "g", () => engine.truthTable())} disabled={!remote && engine.busy}>GO: all four</button>
      </div>
      <div className="toggle">
        <button className={engine.twoLayer ? "on" : ""} onClick={act(remote, engine.twoLayer ? "" : "p", () => engine.layers(true))}>two layers</button>
        <button className={!engine.twoLayer ? "on" : ""} onClick={act(remote, engine.twoLayer ? "p" : "", () => engine.layers(false))}>one neuron</button>
      </div>
      <table className="truth">
        <thead><tr><th>A</th><th>B</th><th>XOR</th><th>board</th></tr></thead>
        <tbody>
          {[0, 1, 2, 3].map((row) => {
            const out = engine.table[row];
            const want = (row >> 1) !== (row & 1);
            return (
              <tr key={row}>
                <td>{row >> 1}</td><td>{row & 1}</td><td>{+want}</td>
                <td className={out === null ? "" : out === want ? "yes" : "no"}>{out === null ? "-" : +out}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </ModeTab>
  );
}

// --- TTT ----------------------------------------------------------------

function tttScene(engine: TttEngine) {
  return () => {
    const C = 110;
    const bx = 3 * C + 32;
    const board = new RelayBoard(engine.labels);
    const drop = Array(9).fill(0);
    const at = (s: number) => ({ x: (s % 3) * C + C / 2, y: Math.floor(s / 3) * C + C / 2 });
    return {
      size: [bx + BOARD_W, Math.max(3 * C, BOARD_H)] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        const game = engine.game;
        const cmp = engine.comparing;
        for (let s = 0; s < 9; s++) {
          const { x, y } = at(s);
          const which = cmp?.[0] === s ? AMBER : cmp?.[1] === s ? CYAN : "";
          box(g, x - C / 2 + 4, y - C / 2 + 4, C - 8, C - 8, 10, which ? (which === AMBER ? "#4a3a10" : "#10384a") : PANEL, which || EDGE, which ? 3 : 1);
          if (which) text(g, which === AMBER ? "a" : "b", x - C / 2 + 18, y - C / 2 + 20, 16, which, "center", 700);
          const mark = game.cell[s];
          drop[s] = ease(drop[s], mark ? 1 : 0, dt, 10);
          if (!mark) continue;
          const k = 1.4 - 0.4 * drop[s];
          const r = C * 0.28 * k;
          g.globalAlpha = drop[s];
          if (mark === ttt.X) {
            line(g, [[x - r, y - r], [x + r, y + r]], GREEN, 10);
            line(g, [[x + r, y - r], [x - r, y + r]], GREEN, 10);
          } else disc(g, x, y, r, undefined, RED, 10);
          g.globalAlpha = 1;
        }
        if (game.line >= 0) {
          const [a, , c] = ttt.LINES[game.line];
          const p = at(a);
          const q = at(c);
          const ux = Math.sign(q.x - p.x) * 30;
          const uy = Math.sign(q.y - p.y) * 30;
          glow(g, YELLOW, 12 + 6 * Math.sin(t * 6), () => line(g, [[p.x - ux, p.y - uy], [q.x + ux, q.y + uy]], YELLOW, 8));
        }
        board.draw(g, bx, 0, engine.relay.last, dt);
      },
      click(x: number, y: number) {
        const cx = Math.floor(x / C);
        const cy = Math.floor(y / C);
        if (cx >= 0 && cx < 3 && cy >= 0 && cy < 3) engine.play(cy * 3 + cx);
      },
      caption: () => engine.note,
    };
  };
}

export function TttTab(props: TabProps<TttEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => tttScene(engine), [engine]);
  return (
    <ModeTab {...props} note={engine.note} scene={<View2D setup={setup} />}
      lede="You are X. For each pair of empty squares the board answers: does square a beat square b? WIN, BLOCK, CENTRE, CORNER.">
      <div className="score">
        you <b>{engine.wins}</b> <span>neuron {engine.losses}, draws {engine.draws}</span>
      </div>
      <div className="buttons">
        <button className="primary" onClick={act(remote, "g", () => engine.newGame())} disabled={!remote && engine.thinking}>NEW</button>
        <div className="toggle">
          <button className={engine.youFirst ? "on" : ""} onClick={act(remote, engine.youFirst ? "" : "a", () => engine.set({ youFirst: true }))}>you first</button>
          <button className={!engine.youFirst ? "on" : ""} onClick={act(remote, engine.youFirst ? "a" : "", () => engine.set({ youFirst: false }))}>it first</button>
        </div>
      </div>
      <div className="nine pick ttt">
        {engine.game.cell.map((c, s) => (
          <button key={s} disabled={remote !== null || c !== ttt.EMPTY || engine.thinking || engine.game.winner !== ttt.EMPTY} onClick={() => engine.play(s)}>
            {c === ttt.X ? "X" : c === ttt.O ? "O" : ""}
          </button>
        ))}
      </div>
      <p className="note">
        Click a square, here or on the board. Weights 112, 48, 32, 16 on a&apos;s facts and the same negated on b&apos;s: each
        fact outweighs all below it. It cannot see a fork coming.
      </p>
    </ModeTab>
  );
}


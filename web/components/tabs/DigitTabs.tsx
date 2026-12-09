"use client";
// SCAN, 3x3 and FEAT: draw a digit, and the relay neuron reads it. SCAN
// holds the drawing's nine features on the relays while the ten digit
// programs take turns on the pots, then settles any ties head to head;
// 3x3 and FEAT ask one digit's detector, on the pixels or the features.
import { useMemo } from "react";
import DrawPad from "@/components/DrawPad";
import { drawChips, drawSensor, Thirds } from "@/components/flat/digits";
import { AMBER, box, type Ctx, DIM, ease, EDGE, glow, GREEN, line, PANEL, RED, SOFT, text, TEXT, YELLOW } from "@/components/flat/kit";
import { BOARD_H, BOARD_W, RelayBoard } from "@/components/flat/relayboard";
import View2D from "@/components/flat/View2D";
import { ClassifyEngine, type Lamp, ScanEngine } from "@/lib/modes/digits";
import { act, ModeTab, type TabProps, useMode } from "./ModeTab";

export const PAD = 200; // the mode tabs' drawing pads, px

const LAMP: Record<Lamp, string> = {
  idle: PANEL,
  yes: GREEN,
  no: "#4a2030",
  challenging: AMBER,
  won: YELLOW,
  lost: "#6a4a10",
};
const BRIGHT: Record<Lamp, boolean> = { idle: false, yes: true, no: false, challenging: true, won: true, lost: false };

function scanScene(engine: ScanEngine) {
  return () => {
    const board = new RelayBoard(engine.labels);
    const CW = 56;
    const CH = 76;
    const cx0 = 256;
    const lift = Array(10).fill(0);
    const cardAt = (d: number) => ({ x: cx0 + (d % 5) * (CW + 10), y: 24 + Math.floor(d / 5) * (CH + 14) });
    return {
      size: [cx0 + 5 * CW + 40 + 32 + BOARD_W, BOARD_H] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        drawSensor(g, 0, 24, 224, engine.sensed);
        drawChips(g, 0, 264, 224, engine.labels, engine.sensed?.bits ?? 0);
        text(g, "ten digit programs, one neuron", cx0 + (5 * CW + 40) / 2, 12, 12, SOFT);
        const pair = engine.pair;
        for (let d = 0; d < 10; d++) {
          const asked = engine.asking === d || (pair !== null && pair.includes(d));
          const lamp = engine.lamps[d];
          const won = lamp === "won" && engine.answer !== null;
          lift[d] = ease(lift[d], asked ? 1 : 0, dt, 9);
          const { x, y } = cardAt(d);
          const yy = y - 6 * lift[d] - (won ? 3 + 3 * Math.sin(t * 5) : 0);
          const paint = () => box(g, x, yy, CW, CH, 8, LAMP[lamp], asked ? AMBER : EDGE, asked ? 3 : 1);
          if (won || asked) glow(g, won ? YELLOW : AMBER, 16, paint);
          else paint();
          text(g, String(d), x + CW / 2, yy + CH / 2 + 2, 40, BRIGHT[lamp] ? "#0b0f24" : TEXT, "center", 700);
        }
        if (pair) {
          const a = cardAt(pair[0]);
          const b = cardAt(pair[1]);
          const top = Math.min(a.y, b.y) - 10;
          line(g, [[a.x + CW / 2, a.y - 8], [(a.x + b.x) / 2 + CW / 2, top - 6], [b.x + CW / 2, b.y - 8]], AMBER, 2, [6, 4]);
        }
        const ay = 24 + 2 * CH + 14 + 44;
        const ax = cx0 + (5 * CW + 40) / 2;
        if (engine.answer !== null)
          text(g, engine.answer >= 0 ? `it's a ${engine.answer}` : "no digit", ax, ay, 26, engine.answer >= 0 ? YELLOW : RED, "center", 700);
        else if (pair) text(g, `"${pair[0]}" or "${pair[1]}"?`, ax, ay, 22, AMBER, "center", 700);
        else if (engine.asking >= 0) text(g, `is it a ${engine.asking}?`, ax, ay, 22, SOFT, "center", 600);
        board.draw(g, cx0 + 5 * CW + 40 + 32, 0, engine.relay.last, dt);
      },
      caption: () => engine.note,
    };
  };
}

export function ScanTab(props: TabProps<ScanEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => scanScene(engine), [engine]);
  const busy = engine.busy;
  return (
    <ModeTab {...props} lede="One neuron reads any digit: the ten programs take turns on the pots." note={engine.note}
      scene={<View2D setup={setup} />}>
      <DrawPad size={PAD} strokes={engine.strokes} sample={null} grid={16} disabled={busy || remote !== null}
        onStroke={(s) => engine.preview(s)} />
      <div className="buttons">
        <button className="primary" disabled={!remote && (busy || !engine.strokes.length)}
          onClick={act(remote, "g", () => engine.go(engine.strokes))}>GO</button>
        <button disabled={!remote && busy} onClick={act(remote, "n", () => engine.clear())}>CLR</button>
      </div>
      <div className="digits">
        {engine.lamps.map((lamp, d) => (
          <span key={d} className={`lamp ${lamp}`}>{d}</span>
        ))}
      </div>
      <div className="answer">
        {engine.answer !== null && (engine.answer >= 0 ? <>it&apos;s a <b>{engine.answer}</b></> : "no digit")}
      </div>
    </ModeTab>
  );
}

function classifyScene(engine: ClassifyEngine) {
  return () => {
    const board = new RelayBoard(engine.labels);
    const thirds = engine.kind === 0 ? new Thirds() : null;
    const vx = 270;
    return {
      size: [vx + 150 + 32 + BOARD_W, BOARD_H] as [number, number],
      draw(g: Ctx, t: number, dt: number) {
        if (thirds) thirds.draw(g, 0, 24, 240, engine.coverage, engine.bits, dt);
        else {
          drawSensor(g, 0, 24, 224, engine.sensed);
          drawChips(g, 0, 264, 224, engine.labels, engine.bits);
        }
        // The digit asked for, and the board's verdict on it.
        const v = engine.verdict;
        const colour = !v ? TEXT : v.match ? GREEN : RED;
        text(g, "the detector for", vx + 75, 40, 12, SOFT);
        const paint = () => box(g, vx, 56, 150, 150, 14, PANEL, !v ? EDGE : colour, !v ? 1 : 3);
        if (v?.match) glow(g, GREEN, 18, paint);
        else paint();
        text(g, String(engine.selected), vx + 75, 134 + (v?.match ? 3 * Math.sin(t * 5) : 0), 110, colour, "center", 700);
        text(g, !v ? "press GO" : v.match ? "MATCH" : "no match", vx + 75, 236, 22, !v ? DIM : colour, "center", 700);
        board.draw(g, vx + 150 + 32, 0, engine.relay.last, dt);
      },
      caption: () => engine.note,
    };
  };
}

export function ClassifyTab(props: TabProps<ClassifyEngine>) {
  const { engine, remote } = props;
  useMode(engine, props);
  const setup = useMemo(() => classifyScene(engine), [engine]);
  const feat = engine.kind === 1;
  return (
    <ModeTab {...props} note={engine.note}
      lede={feat ? "One digit's detector on nine features: draw at any size." : "One digit's detector on the drawing's 3x3 pixels: a perceptron on raw ink."}
      scene={<View2D setup={setup} />}>
      <DrawPad size={PAD} strokes={engine.strokes} sample={null} grid={16} disabled={remote !== null} thirds={!feat}
        onStroke={(s) => engine.read(s, PAD)} />
      <div className="buttons">
        <button className="primary" disabled={!remote && !engine.strokes.length}
          onClick={act(remote, "g", () => engine.go(engine.strokes, PAD))}>GO</button>
        <button onClick={act(remote, "n", () => engine.clear())}>CLR</button>
      </div>
      <div className="digits pick" role="group" aria-label="The digit to detect">
        {Array.from({ length: 10 }, (_, d) => (
          <button key={d} className={engine.selected === d ? (engine.verdict ? (engine.verdict.match ? "yes" : "no") : "on") : ""}
            onClick={act(remote, String(d), () => engine.select(d))}>{d}</button>
        ))}
      </div>
    </ModeTab>
  );
}

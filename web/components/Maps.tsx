"use client";
// Every layer's maps, a row each: the ink grid, each conv layer's maps (a
// pass a map), the dense layers' neurons and the readout's bar. In "sums"
// a cell is coloured by the node its question summed - every window the
// board was asked at - and in "answers" by MATCH, pooled.
import { useEffect, useRef } from "react";
import { css, DIM, layerColour, OFF, type RGB, sumColour, TEXT, YELLOW } from "@/lib/colour";
import type { ConvTap } from "@/lib/net";
import type { Scene, View } from "@/lib/scene";

const GAP = 6;
const TITLE = 22;

interface Box {
  x: number;
  y: number;
  cell: number;
  res: number; // cells across
}

export default function Maps({ scene, view }: { scene: Scene; view: View }) {
  const wrap = useRef<HTMLDivElement>(null);
  const ref = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    let raf = 0;
    let seen = -1;
    let width = 0;
    const loop = () => {
      const w = (wrap.current?.clientWidth ?? 0) - 20; // inside the padding
      if (scene.version !== seen || w !== width) {
        seen = scene.version;
        width = w;
        draw(ref.current!, scene, view, w);
      }
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);
    return () => cancelAnimationFrame(raf);
  }, [scene, view]);

  return (
    <div ref={wrap} className="maps">
      <canvas ref={ref} />
    </div>
  );
}

function draw(canvas: HTMLCanvasElement, scene: Scene, view: View, width: number) {
  const net = scene.net;
  const dpr = window.devicePixelRatio || 1;
  if (!net || width < 50) return;
  const depth = 1 + net.convs.length + net.denses.length;
  const plan: (() => void)[] = [];
  const ctxRef: { ctx: CanvasRenderingContext2D | null } = { ctx: null };
  const ctx = () => ctxRef.ctx!;
  let y = 0;

  const fill = (c: RGB, x: number, yy: number, w: number, h: number) => {
    ctx().fillStyle = css(c);
    ctx().fillRect(x, yy, w, h);
  };
  const title = (text: string, sub: string, x: number, yy: number) =>
    plan.push(() => {
      ctx().font = "600 13px system-ui, sans-serif";
      ctx().fillStyle = TEXT;
      ctx().fillText(text, x, yy + 14);
      const w = ctx().measureText(text).width;
      ctx().font = "12px system-ui, sans-serif";
      ctx().fillStyle = DIM;
      ctx().fillText(sub, x + w + 8, yy + 14);
    });
  const frame = (b: Box, colour: string, line = 1) =>
    plan.push(() => {
      ctx().strokeStyle = colour;
      ctx().lineWidth = line;
      ctx().strokeRect(b.x - 2, b.y - 2, b.cell * b.res + 3, b.cell * b.res + 3);
    });
  const cells = (b: Box, colourAt: (i: number) => RGB) =>
    plan.push(() => {
      const gap = b.cell >= 5 ? 1 : 0;
      for (let i = 0; i < b.res * b.res; i++)
        fill(colourAt(i), b.x + (i % b.res) * b.cell, b.y + Math.floor(i / b.res) * b.cell, b.cell - gap, b.cell - gap);
    });
  const outline = (b: Box, r0: number, c0: number, n: number, colour = css(YELLOW), line = 2) =>
    plan.push(() => {
      ctx().strokeStyle = colour;
      ctx().lineWidth = line;
      ctx().strokeRect(b.x + c0 * b.cell - 1, b.y + r0 * b.cell - 1, n * b.cell + 1, n * b.cell + 1);
    });

  // The input, and the readout beside it when there is room.
  const g = net.grid;
  const inBox: Box = { x: 0, y: y + TITLE, cell: Math.max(3, Math.floor(168 / g)), res: g };
  title("input", `${g} x ${g} ink grid`, 0, y);
  cells(inBox, (i) => (scene.grid[i] ? layerColour(0, depth) : OFF));
  const readoutW = Math.min(360, width - inBox.cell * g - 40);
  const readoutBeside = readoutW >= 220;
  const readoutAt = readoutBeside ? { x: inBox.cell * g + 40, y } : { x: 0, y: 0 };
  y += TITLE + inBox.cell * g + 18;

  // The conv layers: a map a pass.
  const convBoxes: Box[][] = [];
  net.convs.forEach((conv, li) => {
    const side = scene.sides[li];
    const res = view === "sums" ? side : side / 2;
    const target = li === 0 ? 112 : 80;
    const cell = Math.max(2, Math.floor(target / res));
    const px = cell * res;
    const perRow = Math.max(1, Math.floor((width + GAP + 4) / (px + GAP + 4)));
    title(conv.name, `${conv.neurons.length} passes, the window ${view === "sums" ? "at every place asked" : "pooled"}`, 0, y);
    const boxes: Box[] = conv.neurons.map((_, k) => ({
      x: 2 + (k % perRow) * (px + GAP + 4),
      y: y + TITLE + 2 + Math.floor(k / perRow) * (px + GAP + 4),
      cell,
      res,
    }));
    boxes.forEach((b, k) => {
      const ne = conv.neurons[k];
      if (view === "sums") {
        const sums = scene.convSums[li][k];
        cells(b, (i) => (Number.isNaN(sums[i]) ? OFF : sumColour(ne, sums[i])));
      } else {
        const pooled = scene.convPooled[li][k];
        cells(b, (i) => (pooled[i] ? layerColour(li + 1, depth) : OFF));
      }
    });
    convBoxes.push(boxes);
    y += TITLE + 2 + Math.ceil(conv.neurons.length / perRow) * (px + GAP + 4) + 12;
  });

  // The dense layers: a cell a neuron.
  const denseAt: { x: number; y: number }[][] = [];
  net.denses.forEach((dense, li) => {
    const per = Math.max(1, Math.floor(width / 12));
    title(dense.name, `${dense.neurons.length} neurons, nine inputs each`, 0, y);
    const at = dense.neurons.map((_, j) => ({ x: (j % per) * 12, y: y + TITLE + Math.floor(j / per) * 12 }));
    plan.push(() => {
      dense.neurons.forEach((ne, j) => {
        const z = scene.denseSums[li][j];
        const c =
          view === "sums"
            ? Number.isNaN(z) ? OFF : sumColour(ne, z)
            : scene.denseBits[li][j] ? layerColour(1 + net.convs.length + li, depth) : OFF;
        fill(c, at[j].x, at[j].y, 10, 10);
      });
    });
    denseAt.push(at);
    y += TITLE + Math.ceil(dense.neurons.length / per) * 12 + 12;
  });

  // The readout: each digit's track, the bars it was asked at, its sum.
  const ro = readoutBeside ? readoutAt : { x: 0, y };
  const roW = readoutBeside ? readoutW : Math.min(360, width);
  const rowH = 17;
  title("readout", "the bar rises until one digit is left", ro.x, ro.y);
  const ns = net.readout.neurons;
  const barLo = Math.min(...ns.map((ne) => ne.lo + ne.b));
  const barHi = Math.max(...ns.map((ne) => ne.hi + ne.b));
  const trackX = ro.x + 20;
  const trackW = roW - 24;
  const at = (v: number) => trackX + (trackW * (v - barLo)) / Math.max(barHi - barLo, 1);
  plan.push(() => {
    for (let c = 0; c < 10; c++) {
      const ty = ro.y + TITLE + c * rowH;
      ctx().font = "600 12px system-ui, sans-serif";
      const asking = scene.cursor?.kind === "readout" && scene.cursor.index === c;
      ctx().fillStyle = scene.digit === c || asking ? css(YELLOW) : TEXT;
      ctx().fillText(String(c), ro.x + 4, ty + 12);
      fill(OFF, trackX, ty + 2, trackW, rowH - 5);
      if (scene.scores) {
        fill(scene.digit === c ? YELLOW : layerColour(depth - 1, depth), trackX, ty + 2,
          Math.max(2, at(scene.scores[c]) - trackX), rowH - 5);
      }
    }
    for (const t of scene.ticks) {
      ctx().fillStyle = t.yes ? css(YELLOW) : DIM;
      ctx().fillRect(Math.round(at(t.bar)), ro.y + TITLE + t.c * rowH, t.yes ? 3 : 1, rowH - 1);
    }
  });
  if (!readoutBeside) y += TITLE + 10 * rowH + 8;

  // Where the board is: the window, the map it fills, the inputs it reads.
  const cur = scene.cursor;
  if (cur?.kind === "conv") {
    frame(convBoxes[cur.li][cur.index], css(YELLOW), 2);
    const ker = net.convs[cur.li].neurons[cur.index];
    if (cur.li === 0) {
      outline(inBox, cur.y - 1, cur.x - 1, 3);
    } else {
      const scale = view === "sums" ? 2 : 1; // the maps below are shown unpooled
      const chans = new Set(ker.taps.map((t) => (t as ConvTap)[0]));
      for (const ch of chans) outline(convBoxes[cur.li - 1][ch], (cur.y - 1) * scale, (cur.x - 1) * scale, 3 * scale);
    }
    const out = convBoxes[cur.li][cur.index];
    const s = view === "sums" ? 1 : 2;
    outline(out, Math.floor(cur.y / s), Math.floor(cur.x / s), 1, css(YELLOW), 1);
  } else if (cur?.kind === "dense") {
    const me = denseAt[cur.li][cur.index];
    plan.push(() => {
      ctx().strokeStyle = css(YELLOW);
      ctx().lineWidth = 2;
      ctx().strokeRect(me.x - 1, me.y - 1, 12, 12);
    });
    for (const t of net.denses[cur.li].neurons[cur.index].taps as number[]) {
      if (cur.li === 0) {
        const last = convBoxes[convBoxes.length - 1];
        const side = scene.sides[scene.sides.length - 1] / 2;
        const c = Math.floor(t / (side * side));
        const r = Math.floor((t % (side * side)) / side);
        const s = view === "sums" ? 2 : 1;
        outline(last[c], r * s, (t % side) * s, s, css(YELLOW), 1);
      } else {
        const p = denseAt[cur.li - 1][t];
        plan.push(() => {
          ctx().strokeStyle = css(YELLOW);
          ctx().lineWidth = 1;
          ctx().strokeRect(p.x - 1, p.y - 1, 12, 12);
        });
      }
    }
  }

  const height = Math.max(y, readoutBeside ? readoutAt.y + TITLE + 10 * rowH + 8 : 0);
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
  }
  ctxRef.ctx = canvas.getContext("2d")!;
  ctx().setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx().clearRect(0, 0, width, height);
  for (const step of plan) step();
}

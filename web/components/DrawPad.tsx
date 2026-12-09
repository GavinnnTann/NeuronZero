"use client";
// Draw with a mouse, a finger or a pen. The strokes go to the sensor
// (lib/sensor.ts) exactly as the CYD's touch strokes do; an MNIST sample
// arrives as a grid and is shown as one.
import { useEffect, useRef } from "react";
import { BRUSH, CANVAS, type Stroke } from "@/lib/sensor";

interface Props {
  size: number;
  strokes: Stroke[];
  sample: Uint8Array | null; // a grid to show instead of strokes
  grid: number;
  disabled: boolean;
  onStroke: (strokes: Stroke[]) => void;
  thirds?: boolean; // 3x3: the CYD's dashed grid, where the pixels are cut
}

export default function DrawPad({ size, strokes, sample, grid, disabled, onStroke, thirds }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const live = useRef<Stroke[]>([]);
  const drawing = useRef(false);
  const brush = (BRUSH * size) / CANVAS;

  useEffect(() => {
    if (drawing.current) return; // mid-stroke, the pad's own strokes rule
    live.current = strokes.map((s) => [...s]);
    paint();
  });

  function context() {
    const canvas = ref.current!;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(size * dpr)) {
      canvas.width = Math.round(size * dpr);
      canvas.height = Math.round(size * dpr);
    }
    const ctx = canvas.getContext("2d")!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return ctx;
  }

  function paint() {
    const ctx = context();
    ctx.fillStyle = "#121836";
    ctx.fillRect(0, 0, size, size);
    if (thirds) {
      ctx.strokeStyle = "#39466f";
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      for (const k of [1, 2]) {
        ctx.moveTo((k * size) / 3, 0);
        ctx.lineTo((k * size) / 3, size);
        ctx.moveTo(0, (k * size) / 3);
        ctx.lineTo(size, (k * size) / 3);
      }
      ctx.stroke();
      ctx.setLineDash([]);
    }
    if (sample && !drawing.current) {
      const c = size / grid;
      ctx.fillStyle = "#e6ecf5";
      for (let i = 0; i < sample.length; i++)
        if (sample[i]) ctx.fillRect((i % grid) * c, Math.floor(i / grid) * c, c - 0.5, c - 0.5);
      return;
    }
    ctx.strokeStyle = ctx.fillStyle = "#e6ecf5";
    ctx.lineWidth = 2 * brush;
    ctx.lineCap = ctx.lineJoin = "round";
    for (const s of live.current) {
      ctx.beginPath();
      s.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      if (s.length === 1) ctx.arc(s[0][0], s[0][1], brush, 0, 2 * Math.PI);
      if (s.length === 1) ctx.fill();
      else ctx.stroke();
    }
  }

  function point(e: React.PointerEvent): [number, number] {
    const r = ref.current!.getBoundingClientRect();
    return [Math.round(((e.clientX - r.left) * size) / r.width), Math.round(((e.clientY - r.top) * size) / r.height)];
  }

  return (
    <canvas
      ref={ref}
      className="pad"
      style={{ width: size, height: size, cursor: disabled ? "not-allowed" : "crosshair" }}
      onPointerDown={(e) => {
        if (disabled) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        drawing.current = true;
        if (sample) live.current = [];
        live.current.push([point(e)]);
        paint();
      }}
      onPointerMove={(e) => {
        if (!drawing.current) return;
        const s = live.current[live.current.length - 1];
        const p = point(e);
        const [x, y] = s[s.length - 1];
        if (p[0] === x && p[1] === y) return;
        s.push(p);
        paint();
      }}
      onPointerUp={() => {
        if (!drawing.current) return;
        drawing.current = false;
        onStroke(live.current.map((s) => [...s]));
      }}
    />
  );
}

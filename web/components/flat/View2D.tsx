"use client";
// A flat stage for one mode: a canvas, and a draw loop. The mode lays its
// world out in world units, `size` wide and tall; the stage fits that box to
// the canvas and draws it each frame. A click reaches the mode's `click` in
// the same units.
import { type ReactNode, useEffect, useRef } from "react";
import type { Ctx } from "./kit";

export interface Act {
  size: [number, number];
  draw(g: Ctx, t: number, dt: number): void;
  click?(x: number, y: number): void;
  caption?(): string;
}

interface Props {
  setup: () => Act;
  children?: ReactNode;
}

const TOP = 40; // room for the caption, in screen px
const PAD = 16;

export default function View2D({ setup, children }: Props) {
  const wrap = useRef<HTMLDivElement>(null);
  const caption = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = wrap.current!;
    const canvas = document.createElement("canvas");
    el.prepend(canvas);
    const g = canvas.getContext("2d")!;
    const act = setup();
    if (act.click) canvas.style.cursor = "pointer";

    // World to screen: a scale and an offset, in CSS px.
    let s = 1;
    let ox = 0;
    let oy = 0;
    let dpr = 1;
    const resize = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      canvas.style.width = `${w}px`;
      canvas.style.height = `${h}px`;
      const [ww, wh] = act.size;
      s = Math.max(0.05, Math.min((w - 2 * PAD) / ww, (h - TOP - PAD) / wh));
      ox = (w - ww * s) / 2;
      oy = TOP + (h - TOP - PAD - wh * s) / 2;
    };
    const observer = new ResizeObserver(resize);
    observer.observe(el);
    resize();

    const onClick = (e: MouseEvent) => {
      if (!act.click) return;
      const r = canvas.getBoundingClientRect();
      act.click((e.clientX - r.left - ox) / s, (e.clientY - r.top - oy) / s);
    };
    canvas.addEventListener("click", onClick);

    let raf = 0;
    let last = performance.now();
    let said = "";
    const loop = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.1);
      last = now;
      g.setTransform(1, 0, 0, 1, 0, 0);
      g.clearRect(0, 0, canvas.width, canvas.height);
      g.setTransform(dpr * s, 0, 0, dpr * s, dpr * ox, dpr * oy);
      act.draw(g, now / 1000, dt);
      const t = act.caption?.() ?? "";
      if (t !== said && caption.current) caption.current.textContent = said = t;
      raf = requestAnimationFrame(loop);
    };
    raf = requestAnimationFrame(loop);

    return () => {
      cancelAnimationFrame(raf);
      observer.disconnect();
      canvas.removeEventListener("click", onClick);
      canvas.remove();
    };
  }, [setup]);

  return (
    <div ref={wrap} className="stack flat">
      <div ref={caption} className="caption" />
      {children}
    </div>
  );
}

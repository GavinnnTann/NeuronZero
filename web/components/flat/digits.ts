// The digit screens' pieces, flat: the feature sensor's 16 x 16 grid, ink
// white and the paper a loop closes off marked; the nine feature chips the
// MCP23017 is about to present; and the 3x3 pixels, each filling with its
// third's ink against the 12% that lights it.
import { GRID, type Sensed } from "@/lib/cyd/features";
import { box, CYAN, DIM, ease, EDGE, glow, line, OFF, PANEL, SOFT, text, TEXT, YELLOW, type Ctx } from "./kit";

export function drawSensor(g: Ctx, x0: number, y0: number, side: number, sensed: Sensed | null) {
  const c = side / GRID;
  text(g, "the sensor: 16 x 16", x0 + side / 2, y0 - 12, 12, SOFT);
  box(g, x0 - 3, y0 - 3, side + 6, side + 6, 4, undefined, EDGE);
  for (let i = 0; i < GRID * GRID; i++) {
    const ink = sensed?.ink[i] ?? 0;
    const hole = sensed?.hole[i] ?? 0;
    g.fillStyle = ink ? TEXT : hole ? "#1f6f94" : OFF;
    g.fillRect(x0 + (i % GRID) * c + 0.5, y0 + Math.floor(i / GRID) * c + 0.5, c - 1, c - 1);
  }
}

// Nine chips in a row, lit as the bits are.
export function drawChips(g: Ctx, x0: number, y0: number, width: number, names: string[], bits: number) {
  const pitch = width / 9;
  names.forEach((n, i) => {
    const on = (bits >> i) & 1;
    const x = x0 + i * pitch;
    if (on) glow(g, CYAN, 10, () => box(g, x + 1, y0, pitch - 2, 26, 4, CYAN));
    else box(g, x + 1, y0, pitch - 2, 26, 4, PANEL, EDGE, 1);
    text(g, n, x + pitch / 2, y0 + 13, Math.min(10, pitch / 3.2), on ? "#06202e" : DIM, "center", 600);
  });
}

// 3x3: each third's ink filling its square, the 12% the CYD cuts at a line
// a third of the way up.
export class Thirds {
  private h = Array(9).fill(0);

  draw(g: Ctx, x0: number, y0: number, side: number, coverage: number[], bits: number, dt: number) {
    const p = side / 3;
    text(g, "the drawing in thirds", x0 + side / 2, y0 - 12, 12, SOFT);
    for (let i = 0; i < 9; i++) {
      const x = x0 + (i % 3) * p + 3;
      const y = y0 + Math.floor(i / 3) * p + 3;
      const s = p - 6;
      const on = (bits >> i) & 1;
      this.h[i] = ease(this.h[i], Math.min(coverage[i] / 0.36, 1), dt, 8);
      box(g, x, y, s, s, 6, OFF, on ? CYAN : EDGE, on ? 2 : 1);
      g.save();
      g.beginPath();
      g.roundRect(x, y, s, s, 6);
      g.clip();
      g.fillStyle = on ? CYAN : "#3b4a85";
      g.fillRect(x, y + s * (1 - this.h[i]), s, s * this.h[i]);
      g.restore();
      line(g, [[x + 4, y + s * (2 / 3)], [x + s - 4, y + s * (2 / 3)]], YELLOW, 1.5, [4, 3]);
      glow(g, "#06102a", 6, () => text(g, `${Math.round(coverage[i] * 100)}%`, x + s / 2, y + 18, 14, TEXT, "center", 700));
    }
    text(g, "- - 12% ink lights a pixel", x0 + side / 2, y0 + side + 16, 11, YELLOW, "center", 500);
  }
}

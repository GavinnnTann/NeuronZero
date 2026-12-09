// The relay board, small and flat, in every mode's scene: the nine input
// relays KI1-KI9 in the 3x3 of the inputs, each lamp lit when its input is
// and its armature pulled in, a weight bar beside it (up for +, down for -),
// the summing node on a track against the threshold, and K10 - MATCH - lit
// when the board says yes. It follows whatever the mode last asked.
import { type Asked, weightsOf } from "@/lib/cyd/neuron";
import { box, CYAN, DIM, disc, ease, EDGE, glow, GREEN, line, OFF, PANEL, RED, SOFT, text, TEXT, YELLOW, type Ctx } from "./kit";

export const BOARD_W = 220;
export const BOARD_H = 300;
const PITCH = 68;

export class RelayBoard {
  private press = Array(9).fill(0);
  private bar = Array(9).fill(0);
  private gaugeAt = -1;
  private match = 0;

  constructor(private names: string[]) {}

  draw(g: Ctx, x0: number, y0: number, asked: Asked | null, dt: number) {
    g.save();
    g.translate(x0, y0);
    text(g, "relay board", BOARD_W / 2, 9, 12, DIM);
    box(g, 0, 22, BOARD_W, BOARD_H - 22, 10, PANEL, EDGE);
    const w = asked ? weightsOf(asked.codes) : Array(9).fill(0);
    for (let i = 0; i < 9; i++) {
      const x = 8 + (i % 3) * PITCH;
      const y = 32 + Math.floor(i / 3) * PITCH;
      const on = asked ? (asked.bits >> i) & 1 : 0;
      this.press[i] = ease(this.press[i], on, dt, 18);
      this.bar[i] = ease(this.bar[i], w[i] / 128, dt, 12);
      // The coil, and its armature pulled down onto it.
      box(g, x + 6, y + 24, 26, 22, 3, "#2a3566", "#3b4a85", 1);
      box(g, x + 4, y + 16 + 5 * this.press[i], 30, 4, 2, on ? "#7c8bc4" : "#4a5a90");
      if (on) glow(g, CYAN, 12, () => disc(g, x + 19, y + 8, 6, CYAN));
      else disc(g, x + 19, y + 8, 6, OFF, "#3b4a85", 1);
      // The weight: up from the midline for +, down for -.
      const mid = y + 30;
      line(g, [[x + 42, mid - 24], [x + 42, mid + 24]], "#26305a", 1);
      const h = Math.max(Math.abs(this.bar[i]) * 24, 1);
      box(g, x + 39, this.bar[i] < 0 ? mid : mid - h, 6, h, 1.5, this.bar[i] < 0 ? RED : GREEN);
      text(g, w[i] ? (w[i] > 0 ? `+${w[i]}` : `${w[i]}`) : "", x + 56, mid, 9, w[i] < 0 ? RED : SOFT, "center", 500);
      text(g, this.names[i] ?? "", x + 30, y + 58, 10, on ? TEXT : DIM, "center", 500);
    }

    // K10, and the node against the threshold: +-160 steps fills the track.
    // Parked, every pot at 0, the node sits far under it.
    const by = 32 + 3 * PITCH + 4;
    this.match = ease(this.match, asked?.match ? 1 : 0, dt, 20);
    if (asked?.match) glow(g, YELLOW, 18, () => disc(g, 38, by + 18, 13, YELLOW));
    else disc(g, 38, by + 18, 13, OFF, "#3b4a85", 1.5);
    text(g, "K10 MATCH", 38, by + 46, 10, asked?.match ? YELLOW : SOFT);
    const z = asked ? asked.z : -160;
    this.gaugeAt = ease(this.gaugeAt, Math.max(-1, Math.min(1, z / 160)), dt, 12);
    const left = 82;
    const right = BOARD_W - 14;
    const c = (left + right) / 2;
    line(g, [[left, by + 18], [right, by + 18]], EDGE, 4);
    line(g, [[c, by + 6], [c, by + 30]], YELLOW, 2);
    const off = asked !== null && asked.match !== asked.model;
    disc(g, c + this.gaugeAt * (right - c), by + 18, 7, asked ? (off ? RED : CYAN) : OFF, asked ? undefined : "#3b4a85");
    text(g, asked ? `node z ${z > 0 ? "+" : ""}${z}` : "node z", c, by + 46, 10, SOFT);
    g.restore();
  }
}

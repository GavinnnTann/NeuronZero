// What the 2D mode scenes share: the page's colours, an eased value, and a
// few strokes on a canvas (rounded boxes, discs, text) in world units.

export const BG = "#0b0f24";
export const EDGE = "#2a3566";
export const PANEL = "#172045";
export const TEXT = "#e6ecf5";
export const DIM = "#8a96b8";
export const SOFT = "#aab4d4";
export const GREEN = "#5ec962";
export const YELLOW = "#fde725";
export const AMBER = "#ffb020";
export const RED = "#ff6e6e";
export const CYAN = "#38c6ff";
export const OFF = "#1a2348";

export type Ctx = CanvasRenderingContext2D;

// A value that eases towards where it is told to go.
export const ease = (from: number, to: number, dt: number, rate = 10) => from + (to - from) * (1 - Math.exp(-dt * rate));

export function box(g: Ctx, x: number, y: number, w: number, h: number, r: number, fill?: string, stroke?: string, line = 1.5) {
  g.beginPath();
  g.roundRect(x, y, w, h, Math.min(r, w / 2, h / 2));
  if (fill) {
    g.fillStyle = fill;
    g.fill();
  }
  if (stroke) {
    g.strokeStyle = stroke;
    g.lineWidth = line;
    g.stroke();
  }
}

export function disc(g: Ctx, x: number, y: number, r: number, fill?: string, stroke?: string, line = 1.5) {
  g.beginPath();
  g.arc(x, y, r, 0, 2 * Math.PI);
  if (fill) {
    g.fillStyle = fill;
    g.fill();
  }
  if (stroke) {
    g.strokeStyle = stroke;
    g.lineWidth = line;
    g.stroke();
  }
}

export function line(g: Ctx, pts: [number, number][], stroke: string, width = 2, dash: number[] = []) {
  g.beginPath();
  pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.strokeStyle = stroke;
  g.lineWidth = width;
  g.lineCap = "round";
  g.lineJoin = "round";
  g.setLineDash(dash);
  g.stroke();
  g.setLineDash([]);
}

export function text(g: Ctx, s: string, x: number, y: number, size: number, color = SOFT,
  align: CanvasTextAlign = "center", weight = 600) {
  g.font = `${weight} ${size}px system-ui, "Segoe UI", sans-serif`;
  g.fillStyle = color;
  g.textAlign = align;
  g.textBaseline = "middle";
  g.fillText(s, x, y);
}

// A glow behind something lit.
export function glow(g: Ctx, color: string, blur: number, draw: () => void) {
  g.save();
  g.shadowColor = color;
  g.shadowBlur = blur;
  draw();
  g.restore();
}

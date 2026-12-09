// A drawing becomes the G x G ink grid exactly as the CYD and the Python
// make it (src/features.py render_strokes, cnn/data.py crop_cells): the
// strokes scaled so their longer side fills the 240 px sensor canvas,
// redrawn with a 29 px round brush, cropped to the ink - a centred square
// whose side is a multiple of G - and a cell ink when 30% of it is. Integer
// arithmetic throughout, so the grids match bit for bit (scripts/check.ts).

export const CANVAS = 240;
export const BRUSH = 14; // radius: a 29 px stroke, MNIST's at this size
const REACH = CANVAS - 1 - 2 * BRUSH;

export type Point = [number, number];
export type Stroke = Point[];

const DISC: Point[] = [];
for (let dy = -BRUSH; dy <= BRUSH; dy++)
  for (let dx = -BRUSH; dx <= BRUSH; dx++) if (dx * dx + dy * dy <= BRUSH * BRUSH) DISC.push([dx, dy]);

export function renderStrokes(strokes: Stroke[]): Uint8Array {
  const ink = new Uint8Array(CANVAS * CANVAS);
  const points = strokes.flat().map(([x, y]) => [Math.trunc(x), Math.trunc(y)] as Point);
  if (!points.length) return ink;
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const x0 = Math.min(...xs);
  const y0 = Math.min(...ys);
  const w = Math.max(...xs) - x0;
  const h = Math.max(...ys) - y0;
  const span = Math.max(w, h, 1);
  const offX = BRUSH + Math.floor((REACH - Math.floor((w * REACH) / span)) / 2);
  const offY = BRUSH + Math.floor((REACH - Math.floor((h * REACH) / span)) / 2);
  const toCanvas = (x: number, y: number): Point => [
    offX + Math.floor(((Math.trunc(x) - x0) * REACH) / span),
    offY + Math.floor(((Math.trunc(y) - y0) * REACH) / span),
  ];

  // The brush stamped at each stroke's first point, then every third pixel
  // along each segment, as the CYD paints a stroke.
  const centres = new Uint8Array(CANVAS * CANVAS);
  for (const stroke of strokes) {
    let last: Point | null = null;
    for (const [x, y] of stroke) {
      const [bx, by] = toCanvas(x, y);
      if (!last) {
        centres[by * CANVAS + bx] = 1;
      } else {
        const [ax, ay] = last;
        const steps = Math.floor(Math.max(Math.abs(bx - ax), Math.abs(by - ay)) / 3) + 1;
        for (let i = 1; i <= steps; i++) {
          const cx = Math.floor((ax * (steps - i) + bx * i) / steps);
          const cy = Math.floor((ay * (steps - i) + by * i) / steps);
          centres[cy * CANVAS + cx] = 1;
        }
      }
      last = [bx, by];
    }
  }
  for (let i = 0; i < centres.length; i++) {
    if (!centres[i]) continue;
    const cx = i % CANVAS;
    const cy = (i - cx) / CANVAS;
    for (const [dx, dy] of DISC) ink[(cy + dy) * CANVAS + cx + dx] = 1;
  }
  return ink;
}

export function cropCells(ink: Uint8Array, g: number, size = CANVAS): Uint8Array {
  const cells = new Uint8Array(g * g);
  let top = size;
  let bottom = 0;
  let left = size;
  let right = 0;
  for (let y = 0; y < size; y++)
    for (let x = 0; x < size; x++)
      if (ink[y * size + x]) {
        top = Math.min(top, y);
        bottom = Math.max(bottom, y + 1);
        left = Math.min(left, x);
        right = Math.max(right, x + 1);
      }
  if (bottom === 0) return cells;
  const h = bottom - top;
  const w = right - left;
  const k = Math.max(Math.ceil(Math.max(h, w) / g), 1);
  const side = g * k;
  const row0 = top - Math.floor((side - h) / 2);
  const col0 = left - Math.floor((side - w) / 2);
  const counts = new Uint32Array(g * g);
  for (let y = top; y < bottom; y++)
    for (let x = left; x < right; x++)
      if (ink[y * size + x]) counts[Math.floor((y - row0) / k) * g + Math.floor((x - col0) / k)]++;
  for (let i = 0; i < counts.length; i++) cells[i] = 10 * counts[i] >= 3 * k * k ? 1 : 0;
  return cells;
}

export const gridOf = (strokes: Stroke[], g: number) => cropCells(renderStrokes(strokes), g);

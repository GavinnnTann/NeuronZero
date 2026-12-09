// A drawing to nine bits, as the CYD makes them. FEAT and SCAN measure the
// strokes redrawn on the sensor canvas (cyd/include/features.h, here line
// for line); 3x3 and CONV read the drawing as it lies on the screen.
import { CANVAS, renderStrokes, type Stroke } from "../sensor.ts";
import { type Spec, SPECS } from "./tables.ts";

export const GRID = 16;

export interface Sensed {
  blank: boolean;
  bits: number;
  value: number[];
  box: { row0: number; col0: number; k: number; width: number; height: number };
  counts: Uint16Array; // GRID x GRID ink pixels per cell
  ink: Uint8Array; // a cell is ink at >= 30%
  hole: Uint8Array; // paper a loop closes off
  holes: number;
}

export const FEATURE_NAMES = SPECS.map((s) => s.name);

// Mark the paper 4-connected to (r, c).
function flood(ink: Uint8Array, seen: Uint8Array, r: number, c: number) {
  const stack = [r * GRID + c];
  seen[r * GRID + c] = 1;
  while (stack.length) {
    const cell = stack.pop()!;
    const cr = Math.floor(cell / GRID);
    const cc = cell % GRID;
    for (const [dr, dc] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const nr = cr + dr;
      const nc = cc + dc;
      if (nr < 0 || nc < 0 || nr >= GRID || nc >= GRID) continue;
      const i = nr * GRID + nc;
      if (ink[i] || seen[i]) continue;
      seen[i] = 1;
      stack.push(i);
    }
  }
}

function measure(s: Spec, r: Sensed): number {
  const ink = (row: number, c: number) => r.ink[row * GRID + c];
  let v = 0;
  switch (s.kind) {
    case "DENSITY": {
      let px = 0;
      for (let row = s.r0; row < s.r1; row++) for (let c = s.c0; c < s.c1; c++) px += r.counts[row * GRID + c];
      return Math.floor((1000 * px) / ((s.r1 - s.r0) * (s.c1 - s.c0) * r.box.k * r.box.k));
    }
    case "HOLES":
      return r.holes;
    case "HOLE_AREA":
      for (let row = s.r0; row < s.r1; row++) for (let c = s.c0; c < s.c1; c++) v += r.hole[row * GRID + c];
      return v;
    case "OPEN_LEFT":
    case "OPEN_RIGHT":
      for (let row = s.r0; row < s.r1; row++) {
        let d = GRID;
        for (let k = 0; k < GRID; k++) {
          const c = s.kind === "OPEN_LEFT" ? k : GRID - 1 - k;
          if (ink(row, c)) {
            d = k;
            break;
          }
        }
        v += d;
      }
      return v;
    case "OPEN_TOP":
    case "OPEN_BOTTOM":
      for (let c = s.c0; c < s.c1; c++) {
        let d = GRID;
        for (let k = 0; k < GRID; k++) {
          const row = s.kind === "OPEN_TOP" ? k : GRID - 1 - k;
          if (ink(row, c)) {
            d = k;
            break;
          }
        }
        v += d;
      }
      return v;
    case "CROSS_ROW":
      for (let c = 0; c < GRID; c++) v += ink(s.r0, c) && (c === 0 || !ink(s.r0, c - 1)) ? 1 : 0;
      return v;
    case "CROSS_COL":
      for (let row = 0; row < GRID; row++) v += ink(row, s.c0) && (row === 0 || !ink(row - 1, s.c0)) ? 1 : 0;
      return v;
    case "CENTRE_ROW":
    case "CENTRE_COL": {
      let total = 0;
      let moment = 0;
      for (let row = 0; row < GRID; row++)
        for (let c = 0; c < GRID; c++) {
          const n = r.counts[row * GRID + c];
          total += n;
          moment += (s.kind === "CENTRE_ROW" ? row : c) * n;
        }
      return Math.floor((100 * moment) / (total > 0 ? total : 1));
    }
    case "ASPECT":
      return Math.floor((100 * r.box.width) / (r.box.height > 0 ? r.box.height : 1));
  }
  return 0;
}

// The nine features of a drawing: redrawn to fill the sensor canvas,
// cropped to a centred square of 16 x 16 cells, measured.
export function sense(strokes: Stroke[]): Sensed {
  const canvas = renderStrokes(strokes);
  const r: Sensed = {
    blank: true, bits: 0, value: Array(9).fill(0), box: { row0: 0, col0: 0, k: 1, width: 0, height: 0 },
    counts: new Uint16Array(GRID * GRID), ink: new Uint8Array(GRID * GRID), hole: new Uint8Array(GRID * GRID), holes: 0,
  };
  let top = CANVAS;
  let bottom = 0;
  let left = CANVAS;
  let right = 0;
  for (let y = 0; y < CANVAS; y++)
    for (let x = 0; x < CANVAS; x++)
      if (canvas[y * CANVAS + x]) {
        top = Math.min(top, y);
        bottom = y + 1;
        left = Math.min(left, x);
        right = Math.max(right, x + 1);
      }
  r.blank = bottom === 0;
  if (r.blank) return r;
  const h = bottom - top;
  const w = right - left;
  const k = Math.floor((Math.max(h, w) + GRID - 1) / GRID);
  const square = GRID * k;
  r.box = { row0: top - Math.floor((square - h) / 2), col0: left - Math.floor((square - w) / 2), k, width: w, height: h };
  for (let y = top; y < bottom; y++)
    for (let x = left; x < right; x++)
      if (canvas[y * CANVAS + x]) r.counts[Math.floor((y - r.box.row0) / k) * GRID + Math.floor((x - r.box.col0) / k)]++;
  for (let i = 0; i < GRID * GRID; i++) r.ink[i] = 10 * r.counts[i] >= 3 * k * k ? 1 : 0;

  const outside = new Uint8Array(GRID * GRID);
  for (let i = 0; i < GRID; i++)
    for (const [er, ec] of [[0, i], [GRID - 1, i], [i, 0], [i, GRID - 1]])
      if (!r.ink[er * GRID + ec] && !outside[er * GRID + ec]) flood(r.ink, outside, er, ec);
  const counted = new Uint8Array(GRID * GRID);
  for (let i = 0; i < GRID * GRID; i++) {
    r.hole[i] = !r.ink[i] && !outside[i] ? 1 : 0;
    if (r.hole[i] && !counted[i]) {
      r.holes++;
      flood(r.ink, counted, Math.floor(i / GRID), i % GRID);
    }
  }
  SPECS.forEach((s, i) => {
    r.value[i] = measure(s, r);
    if (r.value[i] >= s.threshold) r.bits |= 1 << i;
  });
  return r;
}

// What the CYD's sensor saw, as it reports it: "sensed bits ink holes",
// the grids as 256 characters of 0 and 1.
export function sensedFrom(words: string[]): Sensed {
  const cells = (s: string) => Uint8Array.from(s ?? "", (c) => (c === "1" ? 1 : 0));
  return {
    blank: false, bits: Number(words[1]), value: Array(9).fill(0), box: { row0: 0, col0: 0, k: 1, width: 0, height: 0 },
    counts: new Uint16Array(GRID * GRID), ink: cells(words[2]), hole: cells(words[3]), holes: 0,
  };
}

// The drawing as the CYD's screen holds it: the strokes from a pad `size`
// px across, stamped with the 14 px brush every third pixel along, on 240.
const SCREEN = 240;
const BRUSH = 14;

export function screenInk(strokes: Stroke[], size: number): Uint8Array {
  const ink = new Uint8Array(SCREEN * SCREEN);
  const stamp = (cx: number, cy: number) => {
    for (let dy = -BRUSH; dy <= BRUSH; dy++)
      for (let dx = -BRUSH; dx <= BRUSH; dx++) {
        const x = cx + dx;
        const y = cy + dy;
        if (dx * dx + dy * dy <= BRUSH * BRUSH && x >= 0 && y >= 0 && x < SCREEN && y < SCREEN) ink[y * SCREEN + x] = 1;
      }
  };
  for (const s of strokes) {
    let last: [number, number] | null = null;
    for (const [px, py] of s) {
      const x = Math.round((px * SCREEN) / size);
      const y = Math.round((py * SCREEN) / size);
      if (!last) stamp(x, y);
      else {
        const steps = Math.floor(Math.max(Math.abs(x - last[0]), Math.abs(y - last[1])) / 3) + 1;
        for (let i = 1; i <= steps; i++)
          stamp(last[0] + Math.trunc(((x - last[0]) * i) / steps), last[1] + Math.trunc(((y - last[1]) * i) / steps));
      }
      last = [x, y];
    }
  }
  return ink;
}

// 3x3: the block mean of each third, a pixel at 12% ink. Returns the bits
// and each block's coverage.
export function pixels(ink: Uint8Array): { bits: number; coverage: number[] } {
  const cell = SCREEN / 3;
  const coverage: number[] = [];
  let bits = 0;
  for (let r = 0; r < 3; r++)
    for (let c = 0; c < 3; c++) {
      let n = 0;
      for (let y = r * cell; y < (r + 1) * cell; y++) for (let x = c * cell; x < (c + 1) * cell; x++) n += ink[y * SCREEN + x];
      const cov = n / (cell * cell);
      coverage.push(cov);
      if (cov >= 0.12) bits |= 1 << (r * 3 + c);
    }
  return { bits, coverage };
}

// CONV: 12 x 12 cells of 20 px, a cell ink at a fifth.
export function convCells(ink: Uint8Array, n = 12): Uint8Array {
  const cell = SCREEN / n;
  const out = new Uint8Array(n * n);
  for (let cy = 0; cy < n; cy++)
    for (let cx = 0; cx < n; cx++) {
      let count = 0;
      for (let y = cy * cell; y < (cy + 1) * cell; y++) for (let x = cx * cell; x < (cx + 1) * cell; x++) count += ink[y * SCREEN + x];
      out[cy * n + cx] = count >= (cell * cell) / 5 ? 1 : 0;
    }
  return out;
}

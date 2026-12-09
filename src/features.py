"""
features.py
===========

The **sensor stage** of the reprogrammable neuron: a drawing in, nine bits
out. In feature mode the ESP32 runs this before anything reaches the
relays; the nine bits are what the MCP23017 presents to input relays
KI1-KI9, exactly where the 3x3 pixels go in pixel mode. The relays, the
pots, the summing node, the FPGA and LTspice do not change - they see nine
bits either way, and the CYD and the app switch between the two.

Why not pixels
--------------
Nine block-mean pixels throw away most of a digit: the commonest "2" and
the commonest "3" are the same nine pixels, and no weights can separate
them. The report in :mod:`digits` measured it - on average 15 of the 17
points the pixel detectors miss are lost to that resolution, not to the
single neuron. So the nine inputs are spent on what separates digits
instead: whether the stroke closes a loop and where, which sides of the
digit are open, where its weight sits. Each bit is a fixed measurement with
a threshold, like the 0.12 the pixels are cut at. No weights live here -
every trained number is still on the pots - and the same nine bits serve
all ten programs, so reprogramming the board is still twelve registers.

The pipeline
------------
0. **Redraw.** A finger's drawing arrives as the strokes it made. They are
   scaled so the longer side of their bounding box fills a 240 px canvas,
   and redrawn there with a round 29 px brush - the size MNIST was drawn at
   for training, and MNIST's median stroke width at that size. A digit
   drawn small, or with the app's soft brush, reaches the grid with the
   same stroke width as one drawn full size on the CYD: a small "0" still
   closes its loops.
1. **Crop.** The bounding box of the ink, grown to a centred square whose
   side is a multiple of 16, so that every cell of the next step covers the
   same ``k x k`` pixels.
2. **Grid.** Count the ink pixels in each of 16 x 16 cells. A cell is
   *ink* when at least 30% of it is covered.
3. **Measure** the nine features below, each an integer compared with an
   integer threshold - so this module and ``cyd/include/features.h`` agree
   bit for bit, which ``python src/features.py --check-cpp`` proves by compiling
   the C++ and running both on real handwriting and on random strokes.

A blank canvas gives nine zeros, and every program's bias is negative, so
nothing drawn reads as no digit.

Which nine, and why these
-------------------------
Chosen by ``feature_study.py`` from 365 candidates (ink densities of 42
regions, loops and where they sit, open sides, stroke crossings, the
centroid, the aspect, each at a few thresholds) by forward selection, one
feature at a time, keeping whichever most raised the mean score of all ten
detectors on the MNIST *training* set - the test set only scores the
result. The study also scores the alternatives - tuned pixels, the density
features, region pooling, learned features - on the test set.

Usage::

    python src/features.py              # the nine features, as the CYD sees them
    python src/features.py --rates      # how often each lights, per digit
    python src/features.py --check-cpp  # compile features.h, compare on MNIST
    python src/features.py --ring       # what the CYD's boot check should print
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Sequence

import numpy as np

#: The normalised grid is GRID x GRID cells.
GRID = 16

#: A cell is ink when ``INK_NUM / INK_DEN`` of its pixels are.
INK_NUM, INK_DEN = 3, 10

#: A grey pixel (the app's soft brush, a rendered MNIST digit) is ink here.
INK_CUT = 0.5

#: The sensor canvas is CANVAS x CANVAS pixels: the size MNIST is drawn at
#: for training (``digits.CANVAS_SIZE``), so a redrawn digit matches it.
CANVAS = 240

#: Brush radius on the sensor canvas. A 29 px stroke is MNIST's median
#: stroke width at 240 px, and the CYD's fingertip brush.
BRUSH = 14

#: The strokes' longer side is stretched to this, so the brush stays inside.
REACH = CANVAS - 1 - 2 * BRUSH

#: Feature kinds. Every value is an integer; see :func:`values`.
DENSITY = "density"        # per-mille of a region's pixels that are ink
HOLES = "holes"            # closed loops: background cells cut off from the edge
HOLE_AREA = "hole_area"    # enclosed cells inside a region: where the loop is
OPEN_LEFT = "open_left"    # summed depth of empty cells from the left edge
OPEN_RIGHT = "open_right"  # ... from the right edge
OPEN_TOP = "open_top"      # ... from the top, summed over columns
OPEN_BOTTOM = "open_bottom"
CROSS_ROW = "cross_row"    # strokes a horizontal line crosses
CROSS_COL = "cross_col"    # strokes a vertical line crosses
CENTRE_ROW = "centre_row"  # the ink's centroid row, in hundredths of a cell
CENTRE_COL = "centre_col"
ASPECT = "aspect"          # ink width / height, in hundredths

KINDS = (DENSITY, HOLES, HOLE_AREA, OPEN_LEFT, OPEN_RIGHT, OPEN_TOP, OPEN_BOTTOM,
         CROSS_ROW, CROSS_COL, CENTRE_ROW, CENTRE_COL, ASPECT)


@dataclass(frozen=True)
class Feature:
    """One input: an integer measurement and the threshold that lights it.

    ``rows`` and ``cols`` are half-open cell ranges on the 16 x 16 grid:
    the region a density covers, the rows (or columns) a profile is summed
    over, or the single line a crossing count runs along.
    """

    name: str                  # short label: LEDs, the CYD, the relay board
    kind: str
    rows: tuple[int, int]
    cols: tuple[int, int]
    threshold: int             # the bit is value >= threshold
    text: str                  # what a lit bit means, for the exhibit

    @property
    def cells(self) -> int:
        return (self.rows[1] - self.rows[0]) * (self.cols[1] - self.cols[0])

    def describe(self, value: int) -> str:
        """The value in the units a person reads: %, cells, strokes."""
        return format_value(self, value)


def format_value(f: Feature, value: int | float) -> str:
    if f.kind == DENSITY:
        # One decimal: 21.9% must not read as the 22% it fails to reach.
        return f"{value / 10:.1f}%"
    if f.kind in (OPEN_LEFT, OPEN_RIGHT):
        return f"{value / (f.rows[1] - f.rows[0]):.1f}"
    if f.kind in (OPEN_TOP, OPEN_BOTTOM):
        return f"{value / (f.cols[1] - f.cols[0]):.1f}"
    if f.kind in (CENTRE_ROW, CENTRE_COL, ASPECT):
        return f"{value / 100:.2f}"
    return f"{int(value)}"


#: The nine inputs, in relay order: bit i drives KI(i+1) and weight W(i+1).
#: Chosen and thresholded by ``feature_study.py``; see the module docstring.
FEATURES: tuple[Feature, ...] = (
    Feature("base", DENSITY, (12, 16), (0, 16), 220,
            "heavy base: 22% of the bottom quarter is ink"),
    Feature("topO", HOLE_AREA, (0, 8), (0, 16), 1,
            "a closed loop in the top half - 0, 8, 9"),
    Feature("opR", OPEN_RIGHT, (4, 8), (0, 16), 23,
            "open on the right, upper middle - 1, 5, 6"),
    Feature("opL", OPEN_LEFT, (4, 8), (0, 16), 26,
            "open on the left, upper middle - 1, 2, 3, 7"),
    Feature("low", CENTRE_ROW, (0, 16), (0, 16), 690,
            "the ink's centre sits below row 6.9 of 16"),
    Feature("botO", HOLE_AREA, (8, 16), (0, 16), 1,
            "a closed loop in the bottom half - 0, 6, 8"),
    Feature("low+", CENTRE_ROW, (0, 16), (0, 16), 840,
            "the ink's centre sits below row 8.4 of 16"),
    Feature("3bar", CROSS_COL, (0, 16), (8, 9), 3,
            "three strokes cross the centre column - 3, 5, 8"),
    Feature("midL", DENSITY, (8, 12), (4, 8), 150,
            "ink left of centre, just below the middle"),
)

N_FEATURES = 9
assert len(FEATURES) == N_FEATURES


# --------------------------------------------------------------------------
# Stage 0: strokes -> the sensor canvas
# --------------------------------------------------------------------------

#: One stroke: the touch points from finger down to finger up, in the
#: drawing's own pixels.
Stroke = Sequence[tuple[int, int]]

#: The CYD's boot check: a "0" drawn small, 60 px across. Redrawn to fill
#: the canvas it closes a loop in both halves; ``--ring`` prints the twin's
#: bits for the same points.
RING: tuple[tuple[int, int], ...] = (
    (120, 70), (141, 79), (150, 100), (141, 121), (120, 130), (99, 121),
    (90, 100), (99, 79), (120, 70))


@dataclass(frozen=True)
class Frame:
    """Where a drawing's strokes land on the sensor canvas.

    A point ``(x, y)`` goes to ``off_x + (x - x0) * REACH // span`` across
    and the same down: the longer side of the strokes' bounding box spans
    REACH, the shorter is centred. Integer and never negative, so floor and
    C++'s truncation agree.
    """

    x0: int
    y0: int
    span: int
    off_x: int
    off_y: int

    def to_canvas(self, x: int, y: int) -> tuple[int, int]:
        return (self.off_x + (x - self.x0) * REACH // self.span,
                self.off_y + (y - self.y0) * REACH // self.span)

    @property
    def scale(self) -> float:
        """Drawing pixels per canvas pixel."""
        return self.span / REACH

    def to_drawing(self, cx: float, cy: float) -> tuple[float, float]:
        """A canvas point back on the drawing - for overlays only."""
        return (self.x0 + (cx - self.off_x) * self.scale,
                self.y0 + (cy - self.off_y) * self.scale)


def frame(strokes: Sequence[Stroke]) -> Frame | None:
    """Scale and place *strokes* on the canvas; ``None`` when there are none."""
    points = [(int(x), int(y)) for stroke in strokes for x, y in stroke]
    if not points:
        return None
    xs, ys = zip(*points)
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    span = max(w, h, 1)
    return Frame(min(xs), min(ys), span,
                 BRUSH + (REACH - w * REACH // span) // 2,
                 BRUSH + (REACH - h * REACH // span) // 2)


_DISC = np.add.outer(np.arange(-BRUSH, BRUSH + 1) ** 2,
                     np.arange(-BRUSH, BRUSH + 1) ** 2) <= BRUSH ** 2


def render_strokes(strokes: Sequence[Stroke]) -> tuple[np.ndarray, Frame | None]:
    """*strokes* redrawn to fill the sensor canvas: ``(ink, frame)``.

    The brush is stamped at each stroke's first point, then every third
    pixel along each segment - the way the CYD paints a stroke on its
    screen, so a fast stroke leaves no gaps. Every stamp lies inside the
    canvas.
    """
    ink = np.zeros((CANVAS, CANVAS), dtype=bool)
    f = frame(strokes)
    if f is None:
        return ink, None
    centres = set()
    for stroke in strokes:
        last = None
        for x, y in stroke:
            bx, by = f.to_canvas(int(x), int(y))
            if last is None:
                centres.add((bx, by))
            else:
                ax, ay = last
                steps = max(abs(bx - ax), abs(by - ay)) // 3 + 1
                for i in range(1, steps + 1):
                    centres.add(((ax * (steps - i) + bx * i) // steps,
                                 (ay * (steps - i) + by * i) // steps))
            last = (bx, by)
    for cx, cy in centres:
        ink[cy - BRUSH:cy + BRUSH + 1, cx - BRUSH:cx + BRUSH + 1] |= _DISC
    return ink, f


# --------------------------------------------------------------------------
# Stage 1-2: canvas -> 16 x 16 cell counts
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Box:
    """The crop square: top-left corner and cell size ``k``, in pixels."""

    row0: int
    col0: int
    k: int
    width: int                 # the ink's own bounding box, for the aspect
    height: int

    @property
    def side(self) -> int:
        return GRID * self.k


def crop_box(ink: np.ndarray) -> Box | None:
    """The square the grid covers, or ``None`` for a blank canvas.

    The side is the larger of the ink's width and height, rounded up to a
    multiple of 16, and the square is centred on the ink - rounding down
    when the slack is odd. All integer, as the firmware does it.
    """
    ink = np.asarray(ink, dtype=bool)
    rows = np.flatnonzero(ink.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(ink.any(axis=0))
    top, bottom = int(rows[0]), int(rows[-1]) + 1
    left, right = int(cols[0]), int(cols[-1]) + 1
    height, width = bottom - top, right - left
    k = -(-max(height, width) // GRID)
    side = GRID * k
    return Box(top - (side - height) // 2, left - (side - width) // 2, k,
               width, height)


def cell_counts(ink: np.ndarray, box: Box) -> np.ndarray:
    """``(16, 16)`` ink pixels per cell. Every ink pixel lies in the square."""
    ys, xs = np.nonzero(np.asarray(ink, dtype=bool))
    r = (ys - box.row0) // box.k
    c = (xs - box.col0) // box.k
    return np.bincount(r * GRID + c, minlength=GRID * GRID).reshape(GRID, GRID)


# --------------------------------------------------------------------------
# Stage 3: counts -> integer measurements, batched
# --------------------------------------------------------------------------

def ink_cells(counts: np.ndarray, k: np.ndarray) -> np.ndarray:
    """``(N, 16, 16)`` bool: cells at least 30% covered."""
    area = (np.asarray(k, dtype=np.int64) ** 2)[:, None, None]
    return INK_DEN * counts >= INK_NUM * area


def _shift(a: np.ndarray, dr: int, dc: int, fill) -> np.ndarray:
    """*a* moved by (dr, dc) cells along its last two axes, edges filled."""
    out = np.full_like(a, fill)
    g = a.shape[-1]
    src_r = slice(max(-dr, 0), g - max(dr, 0))
    dst_r = slice(max(dr, 0), g - max(-dr, 0))
    src_c = slice(max(-dc, 0), g - max(dc, 0))
    dst_c = slice(max(dc, 0), g - max(-dc, 0))
    out[..., dst_r, dst_c] = a[..., src_r, src_c]
    return out


_STEPS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def enclosed(ink: np.ndarray) -> np.ndarray:
    """Paper cells no 4-connected path of paper joins to the grid's edge."""
    paper = ~ink
    edge = np.zeros(ink.shape[-2:], dtype=bool)
    edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
    outside = paper & edge
    while True:
        grown = outside.copy()
        for dr, dc in _STEPS:
            grown |= paper & _shift(outside, dr, dc, False)
        if np.array_equal(grown, outside):
            return paper & ~outside
        outside = grown


def count_holes(ink: np.ndarray) -> np.ndarray:
    """``(N,)`` closed loops: 4-connected components of enclosed paper."""
    # Every enclosed cell starts with its own id and takes the smallest id
    # among its neighbours until nothing changes; a component's root is the
    # one cell still holding its own id. Paper outside is never a neighbour.
    inside = enclosed(ink)
    g = ink.shape[-1]
    ids = np.arange(1, g * g + 1).reshape(g, g)
    big = g * g + 1
    label = np.where(inside, ids, big)
    while True:
        low = label.copy()
        for dr, dc in _STEPS:
            low = np.minimum(low, _shift(label, dr, dc, big))
        low = np.where(inside, low, big)
        if np.array_equal(low, label):
            return ((label == ids) & inside).sum(axis=(1, 2))
        label = low


def _profile(ink: np.ndarray, axis: int, reverse: bool) -> np.ndarray:
    """Empty cells from one edge to the first ink, per row (axis 2) or
    column (axis 1); 16 where the line holds no ink."""
    a = np.flip(ink, axis=axis) if reverse else ink
    return np.where(a.any(axis=axis), a.argmax(axis=axis), GRID)


def _runs(line: np.ndarray) -> np.ndarray:
    """Ink runs along the last axis."""
    before = np.concatenate([np.zeros(line.shape[:-1] + (1,), bool),
                             line[..., :-1]], axis=-1)
    return (line & ~before).sum(axis=-1)


def measure(f: Feature, counts: np.ndarray, k: np.ndarray, ink: np.ndarray,
            holes: np.ndarray | None, width: np.ndarray,
            height: np.ndarray, inside: np.ndarray | None = None) -> np.ndarray:
    """``(N,)`` integer value of feature *f* - the thing the threshold cuts."""
    (r0, r1), (c0, c1) = f.rows, f.cols
    k = np.asarray(k, dtype=np.int64)
    if f.kind == DENSITY:
        # Per-mille of the region's pixels, rounded down.
        ink_px = counts[:, r0:r1, c0:c1].sum(axis=(1, 2))
        return (1000 * ink_px) // (f.cells * k * k)
    if f.kind == HOLES:
        return holes if holes is not None else count_holes(ink)
    if f.kind == HOLE_AREA:
        inside = enclosed(ink) if inside is None else inside
        return inside[:, r0:r1, c0:c1].sum(axis=(1, 2))
    if f.kind == OPEN_LEFT:
        return _profile(ink, 2, False)[:, r0:r1].sum(axis=1)
    if f.kind == OPEN_RIGHT:
        return _profile(ink, 2, True)[:, r0:r1].sum(axis=1)
    if f.kind == OPEN_TOP:
        return _profile(ink, 1, False)[:, c0:c1].sum(axis=1)
    if f.kind == OPEN_BOTTOM:
        return _profile(ink, 1, True)[:, c0:c1].sum(axis=1)
    if f.kind == CROSS_ROW:
        return _runs(ink[:, r0, :])
    if f.kind == CROSS_COL:
        return _runs(ink[:, :, c0])
    if f.kind in (CENTRE_ROW, CENTRE_COL):
        axis = 2 if f.kind == CENTRE_ROW else 1
        line = counts.sum(axis=axis).astype(np.int64)
        total = line.sum(axis=1)
        moment = (line * np.arange(GRID)).sum(axis=1)
        return (100 * moment) // np.maximum(total, 1)
    if f.kind == ASPECT:
        return (100 * np.asarray(width)) // np.maximum(np.asarray(height), 1)
    raise ValueError(f"unknown feature kind {f.kind!r}")


@dataclass
class Grids:
    """A batch of canvases reduced to what the features read."""

    counts: np.ndarray         # (N, 16, 16) ink pixels per cell
    k: np.ndarray              # (N,) cell size in pixels, 0 for a blank canvas
    width: np.ndarray          # (N,) the ink's bounding box
    height: np.ndarray

    @property
    def blank(self) -> np.ndarray:
        return self.k == 0

    def ink(self) -> np.ndarray:
        return ink_cells(self.counts, np.maximum(self.k, 1)) & ~self.blank[:, None, None]

    def values(self, features: Sequence[Feature] = FEATURES, *,
               ink: np.ndarray | None = None,
               inside: np.ndarray | None = None) -> np.ndarray:
        """``(N, len(features))`` integer values. *ink* and *inside* are
        :meth:`ink` and its :func:`enclosed` cells, when already at hand."""
        ink = self.ink() if ink is None else ink
        holes = (count_holes(ink) if any(f.kind == HOLES for f in features)
                 else None)
        if inside is None and any(f.kind == HOLE_AREA for f in features):
            inside = enclosed(ink)
        k = np.maximum(self.k, 1)
        out = np.stack([measure(f, self.counts, k, ink, holes, self.width,
                                self.height, inside) for f in features], axis=1)
        out[self.blank] = 0             # a blank canvas measures nothing
        return out

    def bits(self, features: Sequence[Feature] = FEATURES) -> np.ndarray:
        """``(N, len(features))`` 0/1, all zero for a blank canvas."""
        on = threshold(self.values(features), features)
        return on & ~self.blank[:, None]


def threshold(values: np.ndarray,
              features: Sequence[Feature] = FEATURES) -> np.ndarray:
    """Integer values to 0/1 bits: each feature's ``value >= threshold``."""
    return (values >= np.array([f.threshold for f in features])).astype(np.int64)


def grids(canvases: Sequence[np.ndarray]) -> Grids:
    """Reduce binary canvases (any size, not necessarily equal) to grids."""
    n = len(canvases)
    counts = np.zeros((n, GRID, GRID), dtype=np.int64)
    k = np.zeros(n, dtype=np.int64)
    width = np.zeros(n, dtype=np.int64)
    height = np.zeros(n, dtype=np.int64)
    for i, canvas in enumerate(canvases):
        box = crop_box(canvas)
        if box is None:
            continue
        counts[i] = cell_counts(canvas, box)
        k[i], width[i], height[i] = box.k, box.width, box.height
    return Grids(counts, k, width, height)


# --------------------------------------------------------------------------
# One drawing, with everything the GUI shows
# --------------------------------------------------------------------------

@dataclass
class Extraction:
    """One canvas through the sensor stage."""

    bits: np.ndarray           # (9,) the relay inputs
    values: np.ndarray         # (9,) the integer measurements behind them
    box: Box | None            # the crop square, None when blank
    ink: np.ndarray            # (16, 16) bool: cells that count as ink
    holes: np.ndarray          # (16, 16) bool: enclosed paper
    #: How strokes were placed on the sensor canvas, so the crop square can
    #: be drawn back over them; ``None`` when a canvas was measured as is.
    frame: Frame | None = None

    def lines(self) -> list[str]:
        """``name  value >= threshold  bit`` for each feature."""
        out = []
        for f, v, b in zip(FEATURES, self.values, self.bits):
            out.append(f"{f.name:<8} {f.describe(int(v)):>6} >= "
                       f"{f.describe(f.threshold):<6} {int(b)}")
        return out


def binarise(canvas: np.ndarray) -> np.ndarray:
    """A grey drawing (the app's soft brush, a rendered MNIST digit) as ink."""
    return np.asarray(canvas) >= INK_CUT


def extract(canvas: np.ndarray) -> Extraction:
    """Nine bits from one canvas: bool ink, or grey in [0, 1] (cut at 0.5).

    The canvas is measured as it is - a rendered MNIST digit, or a drawing
    that did not come from strokes. A finger's drawing goes through
    :func:`extract_strokes`.
    """
    canvas = np.asarray(canvas)
    ink = canvas if canvas.dtype == bool else binarise(canvas)
    box = crop_box(ink)
    if box is None:
        zeros = np.zeros(N_FEATURES, dtype=np.int64)
        paper = np.zeros((GRID, GRID), dtype=bool)
        return Extraction(bits=zeros, values=zeros.copy(), box=None,
                          ink=paper, holes=paper.copy())
    g = Grids(cell_counts(ink, box)[None], np.array([box.k]),
              np.array([box.width]), np.array([box.height]))
    cells = g.ink()
    inside = enclosed(cells)
    values = g.values(ink=cells, inside=inside)[0]
    return Extraction(bits=threshold(values), values=values, box=box,
                      ink=cells[0], holes=inside[0])


def extract_strokes(strokes: Sequence[Stroke]) -> Extraction:
    """Nine bits from a finger's drawing, as the CYD reads one: the strokes
    redrawn to fill the sensor canvas (:func:`render_strokes`), then
    measured."""
    ink, f = render_strokes(strokes)
    return replace(extract(ink), frame=f)


def bits_of(canvas: np.ndarray) -> np.ndarray:
    return extract(canvas).bits


# --------------------------------------------------------------------------
# Python == C++
# --------------------------------------------------------------------------

ROOT = Path(__file__).resolve().parent.parent      # the repository; this file is in src/
HEADER = ROOT / "cyd" / "include" / "features.h"
TABLE = HEADER.with_name("feature_table.h")

_KIND_CPP = {DENSITY: "DENSITY", HOLES: "HOLES", HOLE_AREA: "HOLE_AREA",
             OPEN_LEFT: "OPEN_LEFT",
             OPEN_RIGHT: "OPEN_RIGHT", OPEN_TOP: "OPEN_TOP",
             OPEN_BOTTOM: "OPEN_BOTTOM", CROSS_ROW: "CROSS_ROW",
             CROSS_COL: "CROSS_COL", CENTRE_ROW: "CENTRE_ROW",
             CENTRE_COL: "CENTRE_COL", ASPECT: "ASPECT"}


def cpp_table(features: Sequence[Feature] = FEATURES) -> str:
    """``feature_table.h``: :data:`FEATURES` as the firmware's spec table."""
    lines = [
        "// feature_table.h - generated by host_export.py from features.py.",
        "// Do not edit: change FEATURES there, retrain, rerun host_export.py.",
        "// Included inside namespace features by features.h. Bit i drives",
        "// input relay KI(i+1) and meets weight W(i+1).",
        "static const Spec SPECS[N] = {",
    ]
    for i, f in enumerate(features):
        lines.append(f"    {{{_KIND_CPP[f.kind]}, {f.rows[0]}, {f.rows[1]}, "
                     f"{f.cols[0]}, {f.cols[1]}, {f.threshold}, "
                     f"\"{f.name}\"}},   // F{i}: {f.text}")
    return "\n".join(lines + ["};", ""])


_HARNESS = r"""
// Reads drawings from stdin and prints what features.h makes of each, the
// way the CYD computes it. Two kinds of line:
//   C h w <h*w '0'/'1'>    a canvas, packed into bits as the CYD holds its
//                          ink (width padded to a whole byte), measured
//   S n x y s x y s ...    n touch points, s = 1 where a stroke starts,
//                          redrawn onto the sensor canvas, then measured
// Out, one line each: the bits and the nine values; a drawing adds the
// redrawn canvas's ink pixel count and the sum of their y * CANVAS + x.
#include <cstdio>
#include <vector>
#include "features.h"

static features::Result r;                  // as on the CYD: off the stack
static uint8_t canvas[features::CANVAS_BYTES];

static void print(const features::Result &res) {
    std::printf("%u", unsigned(res.bits));
    for (int i = 0; i < features::N; i++) std::printf(" %ld", long(res.value[i]));
}

int main() {
    char tag;
    while (std::scanf(" %c", &tag) == 1) {
        if (tag == 'C') {
            int h, w;
            if (std::scanf("%d %d", &h, &w) != 2) return 1;
            std::vector<char> buf(size_t(h) * w + 1);
            if (std::scanf("%s", buf.data()) != 1) return 1;
            int padded = (w + 7) / 8 * 8;
            std::vector<uint8_t> ink(size_t(h) * padded / 8, 0);
            for (int y = 0; y < h; y++)
                for (int x = 0; x < w; x++)
                    if (buf[size_t(y) * w + x] == '1')
                        ink[(size_t(y) * padded + x) >> 3] |= uint8_t(1u << (x & 7));
            features::extract(ink.data(), padded, h, r);
            print(r);
        } else {
            int n;
            if (std::scanf("%d", &n) != 1) return 1;
            std::vector<features::Point> path(n > 0 ? n : 1);
            for (int i = 0; i < n; i++) {
                int x, y, s;
                if (std::scanf("%d %d %d", &x, &y, &s) != 3) return 1;
                path[i] = {int16_t(x), int16_t(y), s != 0};
            }
            features::render(path.data(), n, canvas);
            features::extract(canvas, features::CANVAS, features::CANVAS, r);
            print(r);
            unsigned long count = 0, where = 0;
            for (int y = 0; y < features::CANVAS; y++)
                for (int x = 0; x < features::CANVAS; x++)
                    if (canvas[(y * features::CANVAS + x) >> 3] >> (x & 7) & 1) {
                        count++;
                        where += unsigned(y * features::CANVAS + x);
                    }
            std::printf(" %lu %lu", count, where);
        }
        std::printf("\n");
    }
}
"""


def _answer(e: Extraction) -> list[int]:
    """What the harness prints for *e*: the bits as one integer, the values."""
    return [sum(int(b) << j for j, b in enumerate(e.bits))] + [int(v) for v in e.values]


def check_cpp(canvases: Sequence[np.ndarray] = (),
              drawings: Sequence[Sequence[Stroke]] = (),
              compiler: str = "g++") -> tuple[int, list[int]]:
    """Compile features.h natively and compare it with this module.

    *canvases* are measured as they are; *drawings* are strokes, redrawn
    onto the sensor canvas first, and the redrawn canvases must match too.
    Returns ``(agree, disagreeing indices)``, canvases first, then drawings:
    bits *and* values must match, and a case the harness never answered
    counts as a disagreement.
    """
    lines, want = [], []
    for canvas in canvases:
        ink = np.asarray(canvas)
        ink = ink if ink.dtype == bool else binarise(ink)
        h, w = ink.shape
        lines.append(f"C {h} {w} "
                     + (ink.reshape(-1).astype(np.uint8) + 48).tobytes().decode())
        want.append(_answer(extract(ink)))
    for strokes in drawings:
        ink, _ = render_strokes(strokes)
        where = np.flatnonzero(ink)
        points = [f"{int(x)} {int(y)} {int(i == 0)}"
                  for stroke in strokes for i, (x, y) in enumerate(stroke)]
        lines.append(f"S {len(points)} " + " ".join(points))
        want.append(_answer(extract(ink)) + [len(where), int(where.sum())])
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "harness.cpp"
        exe = Path(tmp) / ("harness.exe" if sys.platform == "win32" else "harness")
        src.write_text(_HARNESS, encoding="utf-8")
        subprocess.run([compiler, "-std=c++17", "-O2", "-I", str(HEADER.parent),
                        str(src), "-o", str(exe)], check=True)
        out = subprocess.run([str(exe)], input="\n".join(lines) + "\n",
                             capture_output=True, text=True).stdout
    rows = out.splitlines()
    bad = [i for i, (row, expect) in enumerate(zip(rows, want))
           if [int(v) for v in row.split()] != expect]
    bad += list(range(len(rows), len(want)))
    return len(want) - len(bad), bad


def _test_drawings(count: int, seed: int = 1) -> list[list[list[tuple[int, int]]]]:
    """Strokes for ``--check-cpp``: the corner cases, the boot ring at three
    sizes, and random scribbles at every size and place on the CYD's
    240 x 199 FEAT canvas."""
    drawings = [
        [],                                      # nothing drawn
        [[(5, 5)]],                              # one touch
        [[(100, 100), (100, 100)]],              # a finger that did not move
        [[(0, 50), (239, 50)]],                  # flat: no height at all
        [[(120, 0), (120, 198)]],                # upright: no width
        [[(0, 0)], [(239, 198)]],                # two dots in opposite corners
    ]
    for scale in (1, 2, 3):                      # 60, 120 and 180 px across
        drawings.append([[(120 + (x - 120) * scale, 100 + (y - 100) * scale)
                          for x, y in RING]])
    rng = np.random.default_rng(seed)
    for _ in range(count):
        w, h = int(rng.integers(1, 240)), int(rng.integers(1, 199))
        x0, y0 = int(rng.integers(0, 240 - w + 1)), int(rng.integers(0, 199 - h + 1))
        drawings.append([
            [(x0 + int(rng.integers(0, w + 1)), y0 + int(rng.integers(0, h + 1)))
             for _ in range(int(rng.integers(1, 40)))]
            for _ in range(int(rng.integers(1, 4)))])
    return drawings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--check-cpp", action="store_true",
                        help="compile cyd/include/features.h and compare")
    parser.add_argument("--images", type=int, default=2000,
                        help="MNIST test digits to compare (--check-cpp)")
    parser.add_argument("--ring", action="store_true",
                        help="the CYD's boot check: a small drawn ring, as "
                             "the twin sees it")
    parser.add_argument("--rates", action="store_true",
                        help="how often each feature lights, per digit (MNIST test)")
    args = parser.parse_args(argv)

    if args.rates:
        from digits import DIGITS, mnist_grids

        grids, labels = mnist_grids(False)
        bits = grids.bits()
        print("% of each digit's test images that light each input\n")
        print("         " + "".join(f"{d:>5}" for d in DIGITS))
        for i, f in enumerate(FEATURES):
            rates = [bits[labels == d, i].mean() * 100 for d in DIGITS]
            print(f"F{i} {f.name:<5} " + "".join(f"{r:5.0f}" for r in rates))
        return 0

    if args.ring:
        # The same points the firmware draws at boot (sensorCheck).
        e = extract_strokes([RING])
        print("feature sensor: bits " + "".join(str(int(b)) for b in e.bits)
              + " values " + " ".join(str(int(v)) for v in e.values))
        return 0

    if not args.check_cpp:
        print("The nine inputs, in relay order (bit i drives KI(i+1)):\n")
        for i, f in enumerate(FEATURES):
            print(f"  F{i}  {f.name:<8} {f.kind:<11} >= "
                  f"{f.describe(f.threshold):<6} {f.text}")
        return 0

    from digits import load_mnist, render

    images, _labels = load_mnist(False, download=False)
    # In batches: one render of 2,000 canvases would need gigabytes.
    canvases = [c for start in range(0, args.images, 100)
                for c in binarise(render(images[start:min(start + 100, args.images)]))]
    # The edge cases no digit exercises: blank, one pixel, a full canvas,
    # ink touching every border, and a canvas that is not square.
    blank = np.zeros((240, 240), bool)
    dot = blank.copy(); dot[7, 200] = True
    full = np.ones((240, 240), bool)
    border = blank.copy(); border[[0, -1], :] = True; border[:, [0, -1]] = True
    wide = np.zeros((100, 300), bool); wide[40:60, 10:290] = True   # 300: not a byte multiple
    canvases += [blank, dot, full, border, wide]
    drawings = _test_drawings(args.images // 10)
    if not TABLE.exists() or TABLE.read_text(encoding="utf-8") != cpp_table():
        print(f"{TABLE.relative_to(ROOT)} is not FEATURES - run host_export.py")
        return 1
    agree, bad = check_cpp(canvases, drawings)
    total = len(canvases) + len(drawings)
    print(f"features.h vs features.py: {agree}/{total} agree - {len(canvases)} "
          f"canvases (bits and all nine values), {len(drawings)} drawings "
          "(the redrawn canvas too)")
    if bad:
        print("  first disagreements:", bad[:10])
        return 1
    print("PASS - the CYD computes the same nine bits as the twin")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

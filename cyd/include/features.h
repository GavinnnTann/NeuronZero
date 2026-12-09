// features.h - the sensor stage: a drawing in, nine bits out.
//
// The C++ twin of features.py, line for line and all in integers, so the
// CYD and the Python app turn the same drawing into the same nine bits.
// `python src/features.py --check-cpp` compiles this header on the PC and
// compares the two on real handwriting and random strokes, bits and values.
//
//   0. redraw the strokes, scaled so their longer side fills a 240 px
//             canvas and drawn with a 29 px brush - MNIST's size and stroke
//             width in training - so a digit drawn small or large reaches
//             the grid with the same stroke width
//   1. crop   the ink's bounding box, grown to a centred square whose side
//             is a multiple of 16, so every cell covers k x k pixels
//   2. grid   ink pixels per cell, 16 x 16; a cell is ink at >= 30%
//   3. measure nine integers and compare each with its threshold
//
// The nine features and their thresholds are generated into
// feature_table.h from features.py; bit i drives input relay KI(i+1).
// No Arduino dependency, so the same file builds for the host check.
#pragma once
#include <stdint.h>

namespace features {

constexpr int GRID = 16;
constexpr int N = 9;
constexpr int INK_NUM = 3, INK_DEN = 10;    // a cell is ink at >= 30%

constexpr int CANVAS = 240;                 // the sensor canvas, square
constexpr int BRUSH = 14;                   // brush radius on it
constexpr int REACH = CANVAS - 1 - 2 * BRUSH;   // the strokes' longer side
constexpr int CANVAS_BYTES = CANVAS * CANVAS / 8;

enum Kind : uint8_t {
    DENSITY,      // per-mille of the region's pixels that are ink
    HOLES,        // closed loops: paper cut off from the grid's edge
    HOLE_AREA,    // enclosed cells inside the region: where the loop is
    OPEN_LEFT,    // empty cells from the left edge to the ink, summed over rows
    OPEN_RIGHT,
    OPEN_TOP,     // ... from the top, summed over columns
    OPEN_BOTTOM,
    CROSS_ROW,    // ink runs along row r0
    CROSS_COL,    // ink runs along column c0
    CENTRE_ROW,   // centroid row of the ink, in hundredths of a cell
    CENTRE_COL,
    ASPECT,       // ink width / height, in hundredths
};

struct Spec {
    Kind kind;
    uint8_t r0, r1, c0, c1;    // half-open cell ranges
    int32_t threshold;         // the bit is value >= threshold
    const char *name;          // short label for the screen
};

#include "feature_table.h"     // static const Spec SPECS[N]

// One touch point, in the drawing's pixels; start marks where the finger
// came down, the first point of a stroke.
struct Point {
    int16_t x, y;
    bool start;
};

// Where the strokes land on the sensor canvas: x goes to
// offX + (x - x0) * REACH / span, y likewise. Never negative, so the
// division rounds as Python's // does.
struct Frame {
    int x0, y0, span, offX, offY;
    int canvasX(int x) const { return offX + (x - x0) * REACH / span; }
    int canvasY(int y) const { return offY + (y - y0) * REACH / span; }
    // ... and back, to draw the sensor's view over the strokes.
    int drawingX(int cx) const { return x0 + (cx - offX) * span / REACH; }
    int drawingY(int cy) const { return y0 + (cy - offY) * span / REACH; }
    int drawingLength(int c) const { return c * span / REACH; }
};

struct Box {
    int row0, col0, k;         // the crop square: corner and cell size
    int width, height;         // the ink's own bounding box
};

struct Result {
    bool blank;
    uint16_t bits;             // bit i is feature i
    int32_t value[N];
    Box box;
    uint16_t counts[GRID][GRID];
    bool ink[GRID][GRID];
    bool hole[GRID][GRID];
    int holes;
};

namespace detail {

// Mark every paper cell 4-connected to `seed`'s component, from a stack.
inline void flood(const bool ink[GRID][GRID], bool seen[GRID][GRID], int r,
                  int c) {
    uint8_t stack[GRID * GRID];
    int top = 0;
    seen[r][c] = true;
    stack[top++] = uint8_t(r * GRID + c);
    static const int8_t DR[4] = {1, -1, 0, 0}, DC[4] = {0, 0, 1, -1};
    while (top) {
        int cell = stack[--top];
        int cr = cell / GRID, cc = cell % GRID;
        for (int d = 0; d < 4; d++) {
            int nr = cr + DR[d], nc = cc + DC[d];
            if (nr < 0 || nc < 0 || nr >= GRID || nc >= GRID) continue;
            if (ink[nr][nc] || seen[nr][nc]) continue;
            seen[nr][nc] = true;
            stack[top++] = uint8_t(nr * GRID + nc);
        }
    }
}

// Empty cells from one edge to the first ink cell; GRID when there is none.
inline int32_t fromLeft(const Result &r, int row) {
    for (int c = 0; c < GRID; c++) if (r.ink[row][c]) return c;
    return GRID;
}
inline int32_t fromRight(const Result &r, int row) {
    for (int c = GRID - 1; c >= 0; c--) if (r.ink[row][c]) return GRID - 1 - c;
    return GRID;
}
inline int32_t fromTop(const Result &r, int col) {
    for (int row = 0; row < GRID; row++) if (r.ink[row][col]) return row;
    return GRID;
}
inline int32_t fromBottom(const Result &r, int col) {
    for (int row = GRID - 1; row >= 0; row--)
        if (r.ink[row][col]) return GRID - 1 - row;
    return GRID;
}

inline int32_t measure(const Spec &s, const Result &r) {
    int32_t v = 0;
    switch (s.kind) {
    case DENSITY: {
        int32_t px = 0;
        for (int row = s.r0; row < s.r1; row++)
            for (int c = s.c0; c < s.c1; c++) px += r.counts[row][c];
        int32_t cells = (s.r1 - s.r0) * (s.c1 - s.c0);
        return (1000 * px) / (cells * r.box.k * r.box.k);
    }
    case HOLES: return r.holes;
    case HOLE_AREA:
        for (int row = s.r0; row < s.r1; row++)
            for (int c = s.c0; c < s.c1; c++) v += r.hole[row][c];
        return v;
    case OPEN_LEFT:
        for (int row = s.r0; row < s.r1; row++) v += fromLeft(r, row);
        return v;
    case OPEN_RIGHT:
        for (int row = s.r0; row < s.r1; row++) v += fromRight(r, row);
        return v;
    case OPEN_TOP:
        for (int c = s.c0; c < s.c1; c++) v += fromTop(r, c);
        return v;
    case OPEN_BOTTOM:
        for (int c = s.c0; c < s.c1; c++) v += fromBottom(r, c);
        return v;
    case CROSS_ROW:
        for (int c = 0; c < GRID; c++)
            v += r.ink[s.r0][c] && (c == 0 || !r.ink[s.r0][c - 1]);
        return v;
    case CROSS_COL:
        for (int row = 0; row < GRID; row++)
            v += r.ink[row][s.c0] && (row == 0 || !r.ink[row - 1][s.c0]);
        return v;
    case CENTRE_ROW:
    case CENTRE_COL: {
        int32_t total = 0, moment = 0;
        for (int row = 0; row < GRID; row++)
            for (int c = 0; c < GRID; c++) {
                total += r.counts[row][c];
                moment += (s.kind == CENTRE_ROW ? row : c) * r.counts[row][c];
            }
        return (100 * moment) / (total > 0 ? total : 1);
    }
    case ASPECT:
        return (100 * r.box.width) / (r.box.height > 0 ? r.box.height : 1);
    }
    return 0;
}

}  // namespace detail

// 0. Scale and place n touch points: the longer side of their bounding box
//    spans REACH and the shorter is centred.
inline Frame frame(const Point *p, int n) {
    if (n == 0) return {0, 0, 1, 0, 0};
    int x0 = p[0].x, x1 = p[0].x, y0 = p[0].y, y1 = p[0].y;
    for (int i = 1; i < n; i++) {
        if (p[i].x < x0) x0 = p[i].x;
        if (p[i].x > x1) x1 = p[i].x;
        if (p[i].y < y0) y0 = p[i].y;
        if (p[i].y > y1) y1 = p[i].y;
    }
    int w = x1 - x0, h = y1 - y0;
    int span = w > h ? w : h;
    if (span < 1) span = 1;
    return {x0, y0, span, BRUSH + (REACH - w * REACH / span) / 2,
            BRUSH + (REACH - h * REACH / span) / 2};
}

// 0. Redraw n touch points onto canvas (CANVAS_BYTES, one bit per pixel as
//    extract() reads it): the brush at each stroke's first point, then every
//    third pixel along each segment, as the CYD paints its screen. Every
//    stamp lies inside the canvas. Returns where the strokes landed.
inline Frame render(const Point *p, int n, uint8_t *canvas) {
    for (int i = 0; i < CANVAS_BYTES; i++) canvas[i] = 0;
    Frame f = frame(p, n);
    // The brush row by row: the widest dx with dx^2 + dy^2 <= BRUSH^2.
    int8_t half[2 * BRUSH + 1];
    for (int dy = -BRUSH; dy <= BRUSH; dy++) {
        int w = 0;
        while ((w + 1) * (w + 1) + dy * dy <= BRUSH * BRUSH) w++;
        half[dy + BRUSH] = int8_t(w);
    }
    auto stamp = [&](int cx, int cy) {
        for (int dy = -BRUSH; dy <= BRUSH; dy++) {
            uint8_t *row = canvas + (cy + dy) * (CANVAS / 8);
            for (int x = cx - half[dy + BRUSH]; x <= cx + half[dy + BRUSH]; x++)
                row[x >> 3] |= uint8_t(1u << (x & 7));
        }
    };
    int ax = 0, ay = 0;
    for (int i = 0; i < n; i++) {
        int bx = f.canvasX(p[i].x), by = f.canvasY(p[i].y);
        if (i == 0 || p[i].start) {
            stamp(bx, by);
        } else {
            int dx = bx > ax ? bx - ax : ax - bx;
            int dy = by > ay ? by - ay : ay - by;
            int steps = (dx > dy ? dx : dy) / 3 + 1;
            for (int s = 1; s <= steps; s++)
                stamp((ax * (steps - s) + bx * s) / steps,
                      (ay * (steps - s) + by * s) / steps);
        }
        ax = bx;
        ay = by;
    }
    return f;
}

// 1-3. The nine bits of a canvas held one bit per pixel, as the CYD holds
// its ink: row-major, pixel (x, y) is bit x & 7 of byte (y * width + x) >> 3,
// and width a multiple of 8 so every row starts on a byte. It is read a
// byte at a time - a drawing is mostly paper, so most bytes are zero and
// skipped whole. Everything the screen shows about the decision goes into
// r, which the caller keeps off the stack: it is ~1.1 kB. extract() itself
// uses under 1 kB of stack for the flood fill's maps.
inline void extract(const uint8_t *canvas, int width, int height, Result &r) {
    r = Result();
    const int stride = width / 8;
    int top = height, bottom = 0, left = width, right = 0;
    for (int y = 0; y < height; y++) {
        const uint8_t *row = canvas + y * stride;
        for (int b = 0; b < stride; b++) {
            if (!row[b]) continue;
            int x0 = b * 8 + __builtin_ctz(row[b]);          // lowest set bit
            int x1 = b * 8 + 31 - __builtin_clz(row[b]);     // highest
            if (y < top) top = y;
            bottom = y + 1;
            if (x0 < left) left = x0;
            if (x1 + 1 > right) right = x1 + 1;
        }
    }
    r.blank = bottom == 0;
    if (r.blank) return;

    // 1. The crop square: side a multiple of 16, centred, slack rounded down.
    int h = bottom - top, w = right - left;
    int side = h > w ? h : w;
    int k = (side + GRID - 1) / GRID;
    int square = GRID * k;
    r.box = {top - (square - h) / 2, left - (square - w) / 2, k, w, h};

    // 2. Ink pixels per cell, set bit by set bit. Every ink pixel lies
    //    inside the square.
    for (int y = top; y < bottom; y++) {
        const uint8_t *row = canvas + y * stride;
        uint16_t *cells = r.counts[(y - r.box.row0) / k];
        for (int b = left / 8; b <= (right - 1) / 8; b++)
            for (unsigned v = row[b]; v; v &= v - 1)
                cells[(b * 8 + __builtin_ctz(v) - r.box.col0) / k]++;
    }
    for (int row = 0; row < GRID; row++)
        for (int c = 0; c < GRID; c++)
            r.ink[row][c] = INK_DEN * int32_t(r.counts[row][c]) >=
                            INK_NUM * int32_t(k) * k;

    // Loops: paper the edge cannot reach, counted as components.
    bool outside[GRID][GRID] = {};
    for (int i = 0; i < GRID; i++) {
        const int edge[4][2] = {{0, i}, {GRID - 1, i}, {i, 0}, {i, GRID - 1}};
        for (auto &e : edge)
            if (!r.ink[e[0]][e[1]] && !outside[e[0]][e[1]])
                detail::flood(r.ink, outside, e[0], e[1]);
    }
    bool counted[GRID][GRID] = {};
    for (int row = 0; row < GRID; row++)
        for (int c = 0; c < GRID; c++) {
            r.hole[row][c] = !r.ink[row][c] && !outside[row][c];
            if (r.hole[row][c] && !counted[row][c]) {
                r.holes++;
                detail::flood(r.ink, counted, row, c);
            }
        }

    // 3. Measure and compare.
    for (int i = 0; i < N; i++) {
        r.value[i] = detail::measure(SPECS[i], r);
        if (r.value[i] >= SPECS[i].threshold) r.bits |= uint16_t(1u << i);
    }
}

}  // namespace features

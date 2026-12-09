// life.h - Conway's Game of Life on a 10 x 10 torus, with the relay neuron
// deciding every cell of every generation.
//
// A cell's 3x3 neighbourhood is exactly the board's nine inputs, laid out
// like the 3x3 pixels: P4 is the cell, the rest its neighbours. The rule -
// born with three neighbours, survives with two or three - is not one
// threshold, so it takes two programs, each one neuron:
//
//   v = 2 x neighbours + cell      (a neighbour weighs 112 steps, the cell 56)
//   ENOUGH:   v >= 5               enough life around
//   CROWDED:  v >= 8               too much
//   alive next = ENOUGH and not CROWDED
//
// v moves in steps of 56 and each threshold sits half way between two of
// them, so every answer clears it by 28 steps - the most two thresholds on
// one sum allow, with the cell weighing half a neighbour. A neighbourhood
// with nothing alive in it stays dead without asking: v = 0.
//
// No Arduino dependency, so the rule can be checked on the PC.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace life {

constexpr int N = 10;                    // the world is N x N, wrapping
constexpr int CELLS = N * N;
constexpr int NEIGHBOUR = 112, SELF = 56;
constexpr int ENOUGH = 5, CROWDED = 8;   // thresholds on v

struct World {
    uint8_t cell[CELLS];                 // 1 alive
};

inline int at(int x, int y) { return ((y + N) % N) * N + (x + N) % N; }

// The nine inputs for cell (x, y), in reading order.
inline uint16_t neighbourhood(const World &w, int x, int y) {
    uint16_t bits = 0;
    for (int dy = -1; dy <= 1; dy++)
        for (int dx = -1; dx <= 1; dx++)
            if (w.cell[at(x + dx, y + dy)])
                bits |= uint16_t(1u << ((dy + 1) * 3 + dx + 1));
    return bits;
}

// "v >= threshold": the bias sits half a cell's weight below it.
inline void program(int threshold, uint16_t codes[12]) {
    int weight[9];
    for (int i = 0; i < 9; i++) weight[i] = i == 4 ? SELF : NEIGHBOUR;
    neuron::build(weight, -(threshold * SELF - SELF / 2), codes);
}

// Conway's rule straight, for checking the two programs against.
inline bool rule(uint16_t bits) {
    int n = __builtin_popcount(bits & ~0x10u);
    return n == 3 || (n == 2 && (bits & 0x10));
}

// Patterns to start from, as rows of '#' placed at (x, y).
struct Pattern {
    const char *name;
    int x, y;
    const char *rows[4];
};

constexpr int PATTERNS = 5;              // the last is random
static const Pattern PATTERN[PATTERNS - 1] = {
    {"GLIDE", 1, 1, {".#.", "..#", "###"}},
    {"SHIP", 1, 3, {".#..#", "#....", "#...#", "####."}},
    {"OSC", 1, 1, {"###"}},              // a blinker; seed() adds a toad
    {"RPENT", 4, 4, {".##", "##.", ".#."}},
};
static const char *const PATTERN_NAMES[PATTERNS] = {"GLIDE", "SHIP", "OSC",
                                                    "RPENT", "RAND"};

inline void clear(World &w) {
    for (int i = 0; i < CELLS; i++) w.cell[i] = 0;
}

inline void place(World &w, const Pattern &p) {
    for (int r = 0; r < 4 && p.rows[r]; r++)
        for (int c = 0; p.rows[r][c]; c++)
            if (p.rows[r][c] == '#') w.cell[at(p.x + c, p.y + r)] = 1;
}

// Pattern k, or for the last a random third of the cells, from `seed`.
inline void seed(World &w, int k, uint32_t seed) {
    clear(w);
    if (k < PATTERNS - 1) {
        place(w, PATTERN[k]);
        if (k == 2) place(w, {"", 4, 6, {".###", "###."}});
        return;
    }
    uint32_t s = seed ? seed : 1;
    for (int i = 0; i < CELLS; i++) {
        s ^= s << 13;
        s ^= s >> 17;
        s ^= s << 5;
        w.cell[i] = s % 3 == 0;
    }
}

inline int population(const World &w) {
    int n = 0;
    for (int i = 0; i < CELLS; i++) n += w.cell[i];
    return n;
}

}  // namespace life

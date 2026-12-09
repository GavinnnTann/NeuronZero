// conv.h - a convolution layer on the relay neuron: four 3x3 kernels slid
// over a 12 x 12 drawing, one feature map each.
//
// A 3x3 kernel is nine weights, which is what the board holds; a binary
// CNN's first layer then thresholds each sum. So every output pixel of every
// map is one question: the 3x3 patch under it on the relays, the kernel on
// the pots, MATCH the feature. Each kernel finds strokes in one direction -
// its line weighs +1, the two cells across the line -1, and it fires at 2:
//
//   HORIZ      VERT       DIAG \     DIAG /
//   . - .      . + .      + . -      - . +
//   + + +      - + -      . + .      . + .
//   . - .      . + .      - . +      + . -
//
// A stroke two cells thick still fires (3 - 1), a solid blob does not
// (3 - 2), and a stroke the other way gives 1 at most. +1 is 112 steps and
// the threshold sits half way between 1 and 2, so every answer clears it by
// 56 steps. Patches with nothing in them are left dark without asking.
//
// No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace conv {

constexpr int N = 12;                    // the drawing, as N x N cells
constexpr int KERNELS = 4;
constexpr int UNIT = 112, FIRE_AT = 2;

struct Kernel {
    const char *name;
    int8_t k[9];
};

static const Kernel KERNEL[KERNELS] = {
    {"HORIZ", {0, -1, 0, 1, 1, 1, 0, -1, 0}},
    {"VERT", {0, 1, 0, -1, 1, -1, 0, 1, 0}},
    {"DIAG \\", {1, 0, -1, 0, 1, 0, -1, 0, 1}},
    {"DIAG /", {-1, 0, 1, 0, 1, 0, 1, 0, -1}},
};

inline void program(int kernel, uint16_t codes[12]) {
    int weight[9];
    for (int i = 0; i < 9; i++) weight[i] = KERNEL[kernel].k[i] * UNIT;
    neuron::build(weight, -(FIRE_AT * UNIT - UNIT / 2), codes);
}

struct Image {
    uint8_t px[N][N];                    // [y][x], 1 ink
};

// The patch centred on (x, y), in reading order; outside the drawing is
// blank paper.
inline uint16_t patch(const Image &im, int x, int y) {
    uint16_t bits = 0;
    for (int dy = -1; dy <= 1; dy++)
        for (int dx = -1; dx <= 1; dx++) {
            int u = x + dx, v = y + dy;
            if (u >= 0 && v >= 0 && u < N && v < N && im.px[v][u])
                bits |= uint16_t(1u << ((dy + 1) * 3 + dx + 1));
        }
    return bits;
}

}  // namespace conv

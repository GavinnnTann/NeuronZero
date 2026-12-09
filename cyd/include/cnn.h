// cnn.h - the relay CNN, run by the CYD itself on the relay board.
//
// cnn/net.py (and web/lib/net.ts) question for question: every weighted
// sum is one question to the relay neuron - up to nine 0/1 inputs, a
// program on the pots, MATCH the answer - and the CYD only moves bits
// between layers. The networks are cnn_net.h's, written by cnn/cyd_export.py.
//
//   conv   a pass a kernel; each 2x2 block of windows asked until the
//          kernel says yes (max-pooling the answers), so a pooled cell
//          costs one to four questions
//   dense  one question a neuron, its nine taps from the layer below
//   readout the bar rises: every digit asked at its own bias, then while
//          more than one says yes the bar goes up for those (down for all
//          if none did), halving the range until one is left
//
// A window none of whose weighted inputs is lit is not asked: the bias
// answers. With a drift model, each question's bias is moved by where the
// board is expected to flip for its lit weights' sizes and count, so it flips
// where the model does: the model the CYD measures (drift.h), or cnn_net.h's
// DRIFT table by lit count, baked in, until it has.
//
// Who does what: this code - on the CYD, or on the PC - is the network's
// control flow. It picks each question's program and inputs and moves the
// answers from layer to layer. Every weighted sum and every threshold is
// the relay board's: nine input relays, the pots, the summing node and the
// comparator, MATCH the answer.
//
// No Arduino dependency: cnn/cyd_check.py compiles this on the PC and
// holds it to net.py's answers.
#pragma once
#include <stdint.h>

#include "cnn_net.h"
#include "drift.h"
#include "neuron.h"

namespace cnn {

constexpr int UNIT = 16;                // wiper steps a weight unit
constexpr int B_MIN = -28, B_MAX = 7;   // the bias units the pots can hold

enum Kind : uint8_t { CONV_Q, DENSE_Q, READOUT_Q };

// One question, as it happened - for the screen and the PC to follow.
struct Question {
    Kind kind;
    uint8_t li;          // which layer of its kind
    uint16_t index;      // which kernel or neuron
    int8_t y, x;         // conv: the window's centre on the layer's input
    uint16_t bits;       // the nine inputs
    int8_t b;            // the bias it was asked with, in units
    bool asked;          // false: nothing weighted was lit, the bias answered
    bool pending;        // on the board now, not yet answered
    bool answer;
    int16_t z;           // the node the model sums, in steps
};

inline int popcount9(uint16_t v) {
    int n = 0;
    for (; v; v &= v - 1) n++;
    return n;
}

// The twelve codes for weights `w` (units) and bias `b` (units), the bias
// moved `shift` steps.
inline void codes(const int8_t *w, int taps, int b, int shift, uint16_t out[12]) {
    int weight[9] = {};
    for (int i = 0; i < taps; i++) weight[i] = UNIT * w[i];
    neuron::build(weight, UNIT * b + UNIT / 2 + shift, out);
}

inline int sum(const int8_t *w, int taps, uint16_t bits) {
    int z = 0;
    for (int i = 0; i < taps; i++)
        if (bits & (1u << i)) z += w[i];
    return z;
}

// The lit weights' sizes, summed: what the board's error grows with.
inline int size(const int8_t *w, int taps, uint16_t bits) {
    int s = 0;
    for (int i = 0; i < taps; i++)
        if (bits & (1u << i)) s += w[i] < 0 ? -w[i] : w[i];
    return s;
}

inline uint16_t live(const int8_t *w, int taps) {
    uint16_t m = 0;
    for (int i = 0; i < taps; i++)
        if (w[i]) m |= uint16_t(1u << i);
    return m;
}

// The G x G ink grid of a sensor canvas (features::render, one bit a
// pixel): cropped to the ink - a centred square whose side is a multiple of
// G - and a cell ink once 30% of it is (cnn/data.py crop_cells).
inline void grid(const uint8_t *canvas, int size, int g, uint8_t *cells) {
    for (int i = 0; i < g * g; i++) cells[i] = 0;
    const int stride = size / 8;
    auto ink = [&](int x, int y) { return (canvas[y * stride + (x >> 3)] >> (x & 7)) & 1; };
    int top = size, bottom = 0, left = size, right = 0;
    for (int y = 0; y < size; y++)
        for (int x = 0; x < size; x++)
            if (ink(x, y)) {
                if (y < top) top = y;
                bottom = y + 1;
                if (x < left) left = x;
                if (x + 1 > right) right = x + 1;
            }
    if (bottom == 0) return;
    int h = bottom - top, w = right - left;
    int k = ((h > w ? h : w) + g - 1) / g;
    if (k < 1) k = 1;
    int side = g * k;
    int row0 = top - (side - h) / 2, col0 = left - (side - w) / 2;
    static uint16_t counts[48 * 48];
    for (int i = 0; i < g * g; i++) counts[i] = 0;
    for (int y = top; y < bottom; y++)
        for (int x = left; x < right; x++)
            if (ink(x, y)) counts[(y - row0) / k * g + (x - col0) / k]++;
    for (int i = 0; i < g * g; i++) cells[i] = 10 * counts[i] >= 3 * k * k;
}

// ask(codes, bits) is MATCH: 1 or 0, or < 0 to stop the run. watch(q)
// hears every question - an asked one twice, pending as it goes to the
// board and again answered. `drift` (nullptr for none) moves each bias.
// Returns the digit `net` reads, or -1 if stopped.
template <class Ask, class Watch>
int run(const Net &net, const uint8_t *input, const drift::Model *drift, Ask ask, Watch watch) {
    static uint8_t bufA[4096], bufB[4096];
    bool stop = false;
    auto question = [&](Kind kind, int li, int index, const int8_t *w, int taps, int b,
                        uint16_t bits, int y, int x) -> bool {
        Question q = {kind, uint8_t(li), uint16_t(index), int8_t(y), int8_t(x), bits, int8_t(b),
                      (bits & live(w, taps)) != 0, false, false,
                      int16_t(UNIT * (sum(w, taps, bits) + b) + UNIT / 2)};
        if (stop) return false;
        if (q.asked) {
            uint16_t c[12];
            codes(w, taps, b, drift ? drift->shift(UNIT * size(w, taps, bits), popcount9(bits)) : 0, c);
            q.pending = true;
            watch(q);
            q.pending = false;
            int m = ask(c, bits);
            if (m < 0) {
                stop = true;
                return false;
            }
            q.answer = m;
        } else {
            q.answer = b >= 0;
        }
        watch(q);
        return q.answer;
    };

    const uint8_t *maps = input;
    uint8_t *out = bufA;
    int side = net.grid;
    for (int li = 0; li < CONVS; li++) {
        int half = side / 2, kernels = net.kernels[li];
        for (int i = 0; i < kernels * half * half; i++) out[i] = 0;
        for (int k = 0; k < kernels; k++) {
            const ConvKernel &ker = net.conv[li][k];
            uint8_t *o = out + k * half * half;
            for (int wy = 0; wy < half; wy++)
                for (int wx = 0; wx < half; wx++)
                    for (int y = 2 * wy; y < 2 * wy + 2 && !o[wy * half + wx]; y++)
                        for (int x = 2 * wx; x < 2 * wx + 2 && !o[wy * half + wx]; x++) {
                            uint16_t bits = 0;
                            for (int t = 0; t < ker.taps; t++) {
                                int yy = y + ker.dy[t], xx = x + ker.dx[t];
                                if (yy >= 0 && yy < side && xx >= 0 && xx < side &&
                                    maps[ker.ch[t] * side * side + yy * side + xx])
                                    bits |= uint16_t(1u << t);
                            }
                            o[wy * half + wx] = question(CONV_Q, li, k, ker.w, ker.taps, ker.b, bits, y, x);
                            if (stop) return -1;
                        }
        }
        maps = out;
        out = out == bufA ? bufB : bufA;
        side = half;
    }

    for (int li = 0; li < net.denses; li++) {
        for (int j = 0; j < net.neurons[li]; j++) {
            const DenseNeuron &ne = net.dense[li][j];
            uint16_t bits = 0;
            for (int t = 0; t < ne.taps; t++)
                if (maps[ne.tap[t]]) bits |= uint16_t(1u << t);
            out[j] = question(DENSE_Q, li, j, ne.w, ne.taps, ne.b, bits, -1, -1);
            if (stop) return -1;
        }
        maps = out;
        out = out == bufA ? bufB : bufA;
    }

    // The bar.
    uint16_t bits[10];
    int lo[10], hi[10];
    for (int c = 0; c < 10; c++) {
        const DenseNeuron &ne = net.readout[c];
        bits[c] = 0;
        lo[c] = hi[c] = 0;
        for (int t = 0; t < ne.taps; t++) {
            if (maps[ne.tap[t]]) bits[c] |= uint16_t(1u << t);
            if (ne.w[t] < 0) lo[c] += ne.w[t];
            else hi[c] += ne.w[t];
        }
    }
    auto reaches = [&](int c, int bar) -> bool {
        const DenseNeuron &ne = net.readout[c];
        int need = bar - ne.b;                      // w . x >= need
        if (need <= lo[c]) return true;
        if (need > hi[c]) return false;
        int b = -need;
        b = b < B_MIN ? B_MIN : b > B_MAX ? B_MAX : b;
        return question(READOUT_Q, 0, c, ne.w, ne.taps, b, bits[c], -1, -1);
    };
    int cands[10], n = 0;
    for (int c = 0; c < 10; c++) {
        if (reaches(c, 0)) cands[n++] = c;
        if (stop) return -1;
    }
    if (n == 1) return cands[0];
    int barLo, barHi;
    if (n) {
        barLo = 0;
        barHi = -1000;
        for (int i = 0; i < n; i++) {
            int top = hi[cands[i]] + net.readout[cands[i]].b;
            if (top > barHi) barHi = top;
        }
    } else {
        for (int c = 0; c < 10; c++) cands[c] = c;
        n = 10;
        barLo = -1000;
        for (int c = 0; c < 10; c++) {
            int bottom = lo[c] + net.readout[c].b;
            if (bottom > barLo) barLo = bottom;
        }
        barHi = -1;
    }
    while (n > 1 && barLo < barHi) {
        int s = barLo + barHi + 1;
        int bar = s >= 0 ? s / 2 : -((-s + 1) / 2);  // floor((lo + hi + 1) / 2)
        int up[10], m = 0;
        for (int i = 0; i < n; i++) {
            if (reaches(cands[i], bar)) up[m++] = cands[i];
            if (stop) return -1;
        }
        if (m) {
            for (int i = 0; i < m; i++) cands[i] = up[i];
            n = m;
            barLo = bar;
        } else {
            barHi = bar - 1;
        }
    }
    return cands[0];
}

}  // namespace cnn

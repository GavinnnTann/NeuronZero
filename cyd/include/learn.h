// learn.h - the perceptron learning rule, run on the board.
//
// Every other program the board holds was trained on a PC. Here it starts
// knowing nothing - every weight 0 - and learns from examples on the 3x3
// inputs: the pattern goes on the relays, the board answers on MATCH, and
// if the answer was wrong each lit input's weight moves 16 steps toward the
// right one, and the bias with them. The update uses the board's own answer,
// not the model's, so whatever the board's threshold really is, it learns
// around it.
//
// Weights move in 16s and the bias starts at -8, so the node always sits
// 8 steps from the threshold, the margin every other program keeps. Weights
// stop at +-112, where the calibration keeps them.
//
// The teacher: you, tapping YES or NO, or one of the concepts below, asked
// of random patterns. The first three a single neuron can learn; ODD - an
// odd number of inputs lit - it cannot, and never settles, which is the XOR
// screen's point made nine inputs wide.
//
// No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace learn {

constexpr int STEP = 16, MAX_W = 112;
constexpr int BIAS_MIN = -8 - 27 * STEP, BIAS_MAX = -8 + 8 * STEP;  // -440..120

struct Perceptron {
    int w[9];
    int bias;

    void reset() {
        for (int i = 0; i < 9; i++) w[i] = 0;
        bias = -STEP / 2;
    }
    void codes(uint16_t out[12]) const { neuron::build(w, bias, out); }

    // The learning rule. Returns whether anything changed.
    bool update(uint16_t bits, bool said, bool want) {
        if (said == want) return false;
        int d = want ? STEP : -STEP;
        for (int i = 0; i < 9; i++)
            if (bits & (1u << i)) {
                int v = w[i] + d;
                w[i] = v < -MAX_W ? -MAX_W : v > MAX_W ? MAX_W : v;
            }
        int b = bias + d;
        bias = b < BIAS_MIN ? BIAS_MIN : b > BIAS_MAX ? BIAS_MAX : b;
        return true;
    }
};

constexpr int CONCEPTS = 4;
static const char *const CONCEPT_NAMES[CONCEPTS] = {"TOP", "LEFT", "MID", "ODD"};

// The teacher's answer for concept k.
inline bool teach(int k, uint16_t bits) {
    int count = __builtin_popcount(bits);
    switch (k) {
    case 0: return bits & 0x007;                         // any of the top row
    case 1: {                                            // more left than right
        int left = __builtin_popcount(bits & 0x049);
        int right = __builtin_popcount(bits & 0x124);
        return left > right;
    }
    case 2: return __builtin_popcount(bits & 0x038) >= 2;  // two of the middle row
    default: return count & 1;                           // parity: not learnable
    }
}

// How many of the 512 patterns the weights get right for concept k, by the
// model: how far the learning has got. A run of right answers on random
// patterns can miss the rare ones; this cannot.
inline int score(const Perceptron &p, int k) {
    uint16_t codes[12];
    p.codes(codes);
    int right = 0;
    for (uint16_t b = 0; b < 512; b++)
        right += (neuron::nodeSteps(codes, b) > 0) == teach(k, b);
    return right;
}

}  // namespace learn

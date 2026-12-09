// xornet.h - XOR, which no single neuron can compute, from the one neuron
// run three times as a two-layer network.
//
// A neuron draws one straight line through its inputs' space; XOR's two
// "yes" corners, (0, 1) and (1, 0), sit across from each other, and no line
// cuts them off from (0, 0) and (1, 1). Minsky and Papert's 1969 point. Two
// layers do it:
//
//   H1 = A OR B         H2 = A AND B        OUT = H1 AND NOT H2
//
// The board holds one program at a time, so the network is the board three
// times: H1's program with A and B on P0 and P1, then H2's, then OUT's with
// H1 and H2 on P0 and P1. On one layer the board holds OR, the best a
// single neuron gets: three rows of the truth table out of four.
//
// Weights are +-112, biases half way between the sums, so every answer
// clears the threshold by 56 steps. No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace xornet {

constexpr int W = 112;

enum Node { H1, H2, OUT, NODES };
static const char *const NODE_NAMES[NODES] = {"OR", "AND", "OUT"};

// The program for a node: weights on P0 and P1, the other seven 0.
inline void program(int node, uint16_t codes[12]) {
    static const int WEIGHT[NODES][2] = {{W, W}, {W, W}, {W, -W}};
    static const int BIAS[NODES] = {-W / 2, -3 * W / 2, -W / 2};
    int weight[9] = {WEIGHT[node][0], WEIGHT[node][1]};
    neuron::build(weight, BIAS[node], codes);
}

inline uint16_t inputs(bool a, bool b) { return uint16_t(a | b << 1); }

// The network: ask(node, bits) is one answer, from the board or the model.
// fired[] gets every node's output; returns OUT. On one layer only OUT is
// asked, holding OR's program.
template <class Ask>
bool run(bool a, bool b, bool twoLayer, Ask ask, bool fired[NODES]) {
    if (!twoLayer) {
        fired[H1] = fired[H2] = false;
        return fired[OUT] = ask(H1, inputs(a, b));
    }
    fired[H1] = ask(H1, inputs(a, b));
    fired[H2] = ask(H2, inputs(a, b));
    return fired[OUT] = ask(OUT, inputs(fired[H1], fired[H2]));
}

}  // namespace xornet

// neuron.h - the arithmetic the board's summing node and comparator perform.
//
// Twelve wiper codes (W1-W9, then the bias channels BC, BM, BF on R/8, R/2
// and R) and nine input bits give the node's z in wiper steps; the board
// lights MATCH when z > 0. The FPGA emulator and host_export.py's golden
// vectors use the same sum. No Arduino dependency, so the snake agent's
// host simulation (python src/snake.py) runs exactly what the CYD runs.
#pragma once
#include <stdint.h>

namespace neuron {

// The node the board's comparator reads, in wiper steps: the neuron's z.
inline int nodeSteps(const uint16_t codes[12], uint16_t bits) {
    int z = 8 * (int(codes[9]) - 128) + 2 * (int(codes[10]) - 128)
            + (int(codes[11]) - 128);
    for (int i = 0; i < 9; i++)
        if (bits & (1u << i)) z += int(codes[i]) - 128;
    return z;
}

// The twelve codes for nine weights and a bias, all in wiper steps. BC
// takes the bias in eights, held to 84-132 where calib.h measures it; BM
// the rest in twos, and BF the last step.
inline void build(const int weight[9], int bias, uint16_t codes[12]) {
    for (int i = 0; i < 9; i++) codes[i] = uint16_t(128 + weight[i]);
    int bc = bias / 8;
    bc = bc < -44 ? -44 : bc > 4 ? 4 : bc;
    int rest = bias - 8 * bc;
    codes[9] = uint16_t(128 + bc);
    codes[10] = uint16_t(128 + rest / 2);
    codes[11] = uint16_t(128 + rest % 2);
}

}  // namespace neuron

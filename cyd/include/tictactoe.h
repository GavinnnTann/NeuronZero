// tictactoe.h - noughts and crosses against the relay neuron.
//
// You are X; the neuron is O. For each empty square the CYD works out four
// facts about O playing there:
//
//   WIN     it completes a line of O's
//   BLOCK   X would complete a line there next
//   CENTRE  it is the centre
//   CORNER  it is a corner
//
// and the board picks the move the way the snake picks its way - a
// knockout of "does square a beat square b?". a's four facts go on P0-P3,
// b's on P4-P7; the weights are +112, +48, +32, +16 on a's and the same
// negated on b's, with a bias of +8 so a holds a tie. Each fact outweighs
// everything below it (112 > 48 + 32, 48 > 32), so the knockout's winner is
// the best square, and every sum is a multiple of 16 plus 8 - 8 steps clear
// of the threshold, the margin the snake's and digit programs keep.
//
// It cannot see a fork coming, so it can be beaten - set up two threats at
// once. One program serves every question: only the inputs change.
//
// No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace ttt {

enum Mark : uint8_t { EMPTY, X, O };
constexpr int FACTS = 4;
enum Fact { WIN, BLOCK, CENTRE, CORNER };
static const char *const FACT_NAMES[FACTS] = {"WIN", "BLK", "CTR", "CNR"};
static const int WEIGHT[FACTS] = {112, 48, 32, 16};

static const uint8_t LINES[8][3] = {{0, 1, 2}, {3, 4, 5}, {6, 7, 8},
                                    {0, 3, 6}, {1, 4, 7}, {2, 5, 8},
                                    {0, 4, 8}, {2, 4, 6}};

struct Game {
    uint8_t cell[9];
    int moves;
    int winner;                          // EMPTY while playing, X, O, or 3: draw
    int line;                            // the winning line, or -1
};

inline void reset(Game &g) {
    for (int i = 0; i < 9; i++) g.cell[i] = EMPTY;
    g.moves = 0;
    g.winner = EMPTY;
    g.line = -1;
}

// Would `who` playing square s complete a line?
inline bool completes(const Game &g, int s, uint8_t who) {
    for (const auto &l : LINES) {
        int mine = 0;
        bool here = false;
        for (int k = 0; k < 3; k++) {
            if (l[k] == s) here = true;
            else if (g.cell[l[k]] == who) mine++;
        }
        if (here && mine == 2) return true;
    }
    return false;
}

// O's four facts for square s, in bits 0-3.
inline uint16_t facts(const Game &g, int s) {
    uint16_t f = 0;
    if (completes(g, s, O)) f |= 1u << WIN;
    if (completes(g, s, X)) f |= 1u << BLOCK;
    if (s == 4) f |= 1u << CENTRE;
    if (s == 0 || s == 2 || s == 6 || s == 8) f |= 1u << CORNER;
    return f;
}

// "Does a beat b?": a's facts on P0-P3, b's on P4-P7.
inline uint16_t pairInputs(const Game &g, int a, int b) {
    return uint16_t(facts(g, a) | facts(g, b) << FACTS);
}

inline void program(uint16_t codes[12]) {
    int weight[9] = {};
    for (int f = 0; f < FACTS; f++) {
        weight[f] = WEIGHT[f];
        weight[FACTS + f] = -WEIGHT[f];
    }
    neuron::build(weight, 8, codes);
}

// The knockout over the empty squares, starting from `start` so equal
// squares are not always taken in the same order. ask(a, b) answers "does
// a beat b?" - the board, or the model. Returns the square, -1 if none.
template <class Ask>
int choose(const Game &g, int start, Ask ask) {
    int best = -1;
    for (int k = 0; k < 9; k++) {
        int s = (start + k) % 9;
        if (g.cell[s] != EMPTY) continue;
        if (best < 0) best = s;
        else if (!ask(best, s)) best = s;
    }
    return best;
}

// Play square s for `who`, and settle the game if that ends it.
inline void play(Game &g, int s, uint8_t who) {
    g.cell[s] = who;
    g.moves++;
    for (int i = 0; i < 8; i++) {
        const uint8_t *l = LINES[i];
        if (g.cell[l[0]] == who && g.cell[l[1]] == who && g.cell[l[2]] == who) {
            g.winner = who;
            g.line = i;
            return;
        }
    }
    if (g.moves == 9) g.winner = 3;
}

}  // namespace ttt

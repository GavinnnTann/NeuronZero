// four.h - four in a row against the relay neuron.
//
// Seven columns, six rows, discs dropped from the top. You are X; the
// neuron is O. For each column it could play, the CYD works out four facts
// about O's disc landing there:
//
//   WIN     it makes four in a row
//   BLOCK   X would make four there next
//   SAFE    it does not hand X a win on the cell above
//   THREE   it makes three in a window of four whose last cell is empty
//
// and the board picks the column the way it picks a square in TTT - a
// knockout of "does column a beat column b?". a's facts go on P0-P3, b's on
// P4-P7, and P8 is lit when a is nearer the middle column than b. The
// weights are +112, +64, +32, +16 on a's facts, the same negated on b's,
// +16 on P8, and the bias -8, so every sum is a multiple of 16 less 8:
// 8 steps clear of the threshold, the margin the other programs keep.
//
// Each fact outranks everything below it once WIN is taken to bring SAFE
// and THREE with it (a winning disc ends the game, and four holds three):
// 64 > 32 + 16 + 8, 32 > 16 + 8, 16 > 8, and WIN's 112 then only has to
// beat BLOCK and the middle. The middle breaks a tie; a tie with neither
// nearer goes to b.
//
// It looks one move ahead and no further, so two threats at once beat it.
// One program serves every question: only the inputs change.
//
// No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace four {

constexpr int COLS = 7, ROWS = 6, CELLS = COLS * ROWS;   // row 0 is the top
enum Mark : uint8_t { EMPTY, X, O };
constexpr int DRAW = 3;                  // Game::winner when the board fills
constexpr int FACTS = 4;
enum Fact { WIN, BLOCK, SAFE, THREE };
static const char *const FACT_NAMES[FACTS] = {"WIN", "BLK", "SAFE", "3"};
static const int WEIGHT[FACTS] = {112, 64, 32, 16};
constexpr int MIDDLE = 16, BIAS = -8;
constexpr int MIDDLE_BIT = 2 * FACTS;    // P8

struct Game {
    uint8_t cell[CELLS];
    int moves;
    int winner;                          // EMPTY while playing, X, O, or DRAW
    int line[4];                         // the winning four, or -1s
};

inline void reset(Game &g) {
    for (int i = 0; i < CELLS; i++) g.cell[i] = EMPTY;
    g.moves = 0;
    g.winner = EMPTY;
    for (int k = 0; k < 4; k++) g.line[k] = -1;
}

inline bool inside(int r, int c) { return r >= 0 && r < ROWS && c >= 0 && c < COLS; }

// The row a disc dropped in column c lands on, or -1 if it is full.
inline int landing(const Game &g, int c) {
    for (int r = ROWS - 1; r >= 0; r--)
        if (g.cell[r * COLS + c] == EMPTY) return r;
    return -1;
}

static const int DIRS[4][2] = {{0, 1}, {1, 0}, {1, 1}, {1, -1}};   // (dr, dc)

// Would `who` at (r, c) make four? The cell itself is taken as `who`'s.
inline bool completes(const Game &g, int r, int c, uint8_t who) {
    for (const auto &d : DIRS) {
        int run = 1;
        for (int s = -1; s <= 1; s += 2)
            for (int k = 1; k < 4; k++) {
                int rr = r + s * k * d[0], cc = c + s * k * d[1];
                if (!inside(rr, cc) || g.cell[rr * COLS + cc] != who) break;
                run++;
            }
        if (run >= 4) return true;
    }
    return false;
}

// Would `who` at (r, c) make three in some window of four whose fourth
// cell is empty?
inline bool makesThree(const Game &g, int r, int c, uint8_t who) {
    for (const auto &d : DIRS)
        for (int start = -3; start <= 0; start++) {
            int mine = 0, empty = 0;
            bool fits = true;
            for (int k = 0; k < 4 && fits; k++) {
                int rr = r + (start + k) * d[0], cc = c + (start + k) * d[1];
                if (!inside(rr, cc)) fits = false;
                else if (start + k == 0) continue;
                else if (g.cell[rr * COLS + cc] == who) mine++;
                else if (g.cell[rr * COLS + cc] == EMPTY) empty++;
                else fits = false;
            }
            if (fits && mine == 2 && empty == 1) return true;
        }
    return false;
}

// O's four facts for column c, in bits 0-3 (0 if c is full).
inline uint16_t facts(const Game &g, int c) {
    int r = landing(g, c);
    if (r < 0) return 0;
    uint16_t f = 0;
    if (completes(g, r, c, O)) f |= 1u << WIN | 1u << SAFE | 1u << THREE;
    if (completes(g, r, c, X)) f |= 1u << BLOCK;
    if (r == 0 || !completes(g, r - 1, c, X)) f |= 1u << SAFE;
    if (makesThree(g, r, c, O)) f |= 1u << THREE;
    return f;
}

inline int fromMiddle(int c) { return c < COLS / 2 ? COLS / 2 - c : c - COLS / 2; }

// "Does a beat b?": a's facts on P0-P3, b's on P4-P7, P8 a nearer the middle.
inline uint16_t pairInputs(const Game &g, int a, int b) {
    uint16_t bits = uint16_t(facts(g, a) | facts(g, b) << FACTS);
    if (fromMiddle(a) < fromMiddle(b)) bits |= 1u << MIDDLE_BIT;
    return bits;
}

inline void program(uint16_t codes[12]) {
    int weight[9] = {};
    for (int f = 0; f < FACTS; f++) {
        weight[f] = WEIGHT[f];
        weight[FACTS + f] = -WEIGHT[f];
    }
    weight[MIDDLE_BIT] = MIDDLE;
    neuron::build(weight, BIAS, codes);
}

// The knockout over the open columns, from `start` so equal columns are
// not always taken in the same order. ask(a, b) answers "does a beat b?" -
// the board, or the model. Returns the column, -1 if the board is full.
template <class Ask>
int choose(const Game &g, int start, Ask ask) {
    int best = -1;
    for (int k = 0; k < COLS; k++) {
        int c = (start + k) % COLS;
        if (landing(g, c) < 0) continue;
        if (best < 0) best = c;
        else if (!ask(best, c)) best = c;
    }
    return best;
}

// Drop a disc for `who` in column c, and settle the game if that ends it.
// Returns the cell it landed on, -1 if the column is full.
inline int play(Game &g, int c, uint8_t who) {
    int r = landing(g, c);
    if (r < 0) return -1;
    g.cell[r * COLS + c] = who;
    g.moves++;
    for (const auto &d : DIRS) {
        int cells[7], n = 0;             // the run through (r, c), in order
        for (int k = -3; k <= 3; k++) {
            int rr = r + k * d[0], cc = c + k * d[1];
            if (inside(rr, cc) && g.cell[rr * COLS + cc] == who) {
                cells[n++] = rr * COLS + cc;
                if (n == 4) break;
            } else if (k >= 0) {
                break;
            } else {
                n = 0;
            }
        }
        if (n == 4) {
            g.winner = who;
            for (int k = 0; k < 4; k++) g.line[k] = cells[k];
            return r * COLS + c;
        }
    }
    if (g.moves == CELLS) g.winner = DRAW;
    return r * COLS + c;
}

}  // namespace four

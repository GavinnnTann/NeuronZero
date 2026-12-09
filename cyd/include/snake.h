// snake.h - Snake on an 8 x 8 board, with the relay neuron choosing moves.
//
// The CYD runs the game and describes each move the snake could make next
// with three yes/no facts. The nine bits reach the relays laid out like the
// 3x3 pixels - one row per fact, one column per move:
//
//            LEFT  STRAIGHT  RIGHT
//   SAFE      P0      P1       P2    after the move the head can still reach
//                                    the tail, so following it always escapes
//   GAIN      P3      P4       P5    the move eats, or is a first step on a
//                                    shortest path to the food
//   TIDY      P6      P7       P8    the free cells stay one connected region
//
// A move that kills the snake is never a candidate: that is the rules of
// the game, not a decision. Between the others the board answers one
// question at a time - "does move a beat move b?" - because that is a
// weighted sum of the nine bits against a threshold, which is what the
// neuron computes: +w on a's facts, -w on b's, and a bias of 8 steps for a
// fixed tie-break. Two questions pick the best of three moves; the answers
// come from one ranking, so the knockout's winner is the best move.
// Weights are multiples of 16 and the bias is 8, so every sum sits at least
// 8 steps from the threshold - the digit programs' margin rule.
//
// No Arduino dependency: `python src/snake.py` compiles this header on the PC
// and plays thousands of games with the same decisions.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace snake {

constexpr int N = 8;                     // the board is N x N cells
constexpr int CELLS = N * N;
constexpr int MOVES = 3, FACTS = 3;

enum Dir : uint8_t { UP, RIGHT, DOWN, LEFT };              // clockwise
enum Move : uint8_t { TURN_LEFT, STRAIGHT, TURN_RIGHT };   // the columns
enum Fact : uint8_t { SAFE, GAIN, TIDY };                  // the rows

// Relay input P(fact * 3 + move), in the 3x3 pixels' reading order.
inline int bitOf(int fact, int move) { return fact * MOVES + move; }

// Where a move points: directions run clockwise, so a right turn is +1.
inline Dir turn(Dir d, int move) { return Dir((d + move + 3) % 4); }

struct Cell {
    int8_t x, y;
};

inline bool same(Cell a, Cell b) { return a.x == b.x && a.y == b.y; }
inline bool inside(Cell c) { return c.x >= 0 && c.y >= 0 && c.x < N && c.y < N; }

inline Cell ahead(Cell c, Dir d) {
    static const int8_t DX[4] = {0, 1, 0, -1}, DY[4] = {-1, 0, 1, 0};
    return {int8_t(c.x + DX[d]), int8_t(c.y + DY[d])};
}

// xorshift32: the same food on the CYD and in the host simulation.
struct Rng {
    uint32_t s;
    uint32_t next() {
        s ^= s << 13;
        s ^= s >> 17;
        s ^= s << 5;
        return s;
    }
    int below(int n) { return int(next() % uint32_t(n)); }
};

// Moves without food before the snake chases it whatever the profile says,
// and before a game that only loops is called off.
constexpr int HUNGRY = 2 * CELLS;
constexpr int STALLED = 6 * CELLS;

struct Game {
    Cell body[CELLS];                    // head first
    int len;
    Dir dir;
    Cell food;                           // (-1, -1) once the board is full
    int score;                           // food eaten
    int moves;
    int hunger;                          // moves since the last food
    bool over, won, stalled;
    Rng rng;
};

inline bool occupied(const Game &g, Cell c, int upto) {
    for (int i = 0; i < upto; i++)
        if (same(g.body[i], c)) return true;
    return false;
}

inline void placeFood(Game &g) {
    int k = g.rng.below(CELLS - g.len);
    for (int8_t y = 0; y < N; y++)
        for (int8_t x = 0; x < N; x++) {
            Cell c = {x, y};
            if (!occupied(g, c, g.len) && k-- == 0) {
                g.food = c;
                return;
            }
        }
}

inline void reset(Game &g, uint32_t seed) {
    g.len = 3;
    g.dir = RIGHT;
    g.body[0] = {3, 4};
    g.body[1] = {2, 4};
    g.body[2] = {1, 4};
    g.score = g.moves = g.hunger = 0;
    g.over = g.won = g.stalled = false;
    g.rng.s = seed ? seed : 1;
    placeFood(g);
}

// Does the head survive moving in d? The tail moves out of the way unless
// the move eats.
inline bool survives(const Game &g, Dir d) {
    Cell n = ahead(g.body[0], d);
    if (!inside(n)) return false;
    return !occupied(g, n, same(n, g.food) ? g.len : g.len - 1);
}

// Make the move. Returns false, and ends the game, if it kills the snake.
inline bool step(Game &g, Dir d) {
    if (g.over) return false;
    if (!survives(g, d)) {
        g.over = true;
        return false;
    }
    Cell n = ahead(g.body[0], d);
    bool eats = same(n, g.food);
    int keep = eats ? g.len : g.len - 1;
    for (int i = keep; i > 0; i--) g.body[i] = g.body[i - 1];
    g.body[0] = n;
    g.len = keep + 1;
    g.dir = d;
    g.moves++;
    if (!eats) {
        if (++g.hunger >= STALLED) g.over = g.stalled = true;
        return true;
    }
    g.score++;
    g.hunger = 0;
    if (g.len == CELLS) {
        g.over = g.won = true;
        g.food = {-1, -1};
    } else {
        placeFood(g);
    }
    return true;
}

// ------------------------------------------------------------------------
// The nine facts
// ------------------------------------------------------------------------

struct View {
    bool alive[MOVES];
    uint16_t bits;                       // the relay inputs, P0-P8
    bool fact(int f, int m) const { return bits >> bitOf(f, m) & 1; }
};

namespace detail {

// After the move the snake is body[0..len): can the head reach the tail
// through free cells? Then it can always escape by following it.
inline bool reachesTail(const Cell *body, int len) {
    if (len >= CELLS) return true;
    bool blocked[N][N] = {}, seen[N][N] = {};
    for (int i = 0; i < len; i++) blocked[body[i].y][body[i].x] = true;
    Cell tail = body[len - 1], queue[CELLS];
    int head = 0, end = 0;
    queue[end++] = body[0];
    while (head < end) {
        Cell p = queue[head++];
        for (int d = 0; d < 4; d++) {
            Cell q = ahead(p, Dir(d));
            if (!inside(q)) continue;
            if (same(q, tail)) return true;
            if (blocked[q.y][q.x] || seen[q.y][q.x]) continue;
            seen[q.y][q.x] = true;
            queue[end++] = q;
        }
    }
    return false;
}

// Are the free cells one 4-connected region? The tail counts as free: it
// moves on the next step.
inline bool oneRegion(const Cell *body, int len) {
    bool blocked[N][N] = {}, seen[N][N] = {};
    for (int i = 0; i < len - 1; i++) blocked[body[i].y][body[i].x] = true;
    int free = CELLS - (len - 1), reached = 0;
    Cell queue[CELLS];
    int head = 0, end = 0;
    for (int8_t y = 0; y < N && end == 0; y++)
        for (int8_t x = 0; x < N && end == 0; x++)
            if (!blocked[y][x]) {
                seen[y][x] = true;
                queue[end++] = {x, y};
            }
    while (head < end) {
        Cell p = queue[head++];
        reached++;
        for (int d = 0; d < 4; d++) {
            Cell q = ahead(p, Dir(d));
            if (!inside(q) || blocked[q.y][q.x] || seen[q.y][q.x]) continue;
            seen[q.y][q.x] = true;
            queue[end++] = q;
        }
    }
    return reached == free;
}

}  // namespace detail

// The relay inputs for the next move, and which moves survive at all.
inline View look(const Game &g) {
    View v = {};
    if (g.over) return v;

    // Steps from every cell to the food through cells the snake leaves free
    // (the tail moves on). A move gains if it lands one step nearer than the
    // head's own distance - the first step of some shortest path.
    const int FAR = 255;
    uint8_t dist[N][N];
    for (int y = 0; y < N; y++)
        for (int x = 0; x < N; x++) dist[y][x] = FAR;
    Cell queue[CELLS];
    int head = 0, end = 0;
    dist[g.food.y][g.food.x] = 0;
    queue[end++] = g.food;
    while (head < end) {
        Cell p = queue[head++];
        for (int d = 0; d < 4; d++) {
            Cell q = ahead(p, Dir(d));
            if (!inside(q) || dist[q.y][q.x] != FAR) continue;
            if (occupied(g, q, g.len - 1)) continue;
            dist[q.y][q.x] = uint8_t(dist[p.y][p.x] + 1);
            queue[end++] = q;
        }
    }
    int headDist = FAR;
    for (int d = 0; d < 4; d++) {
        Cell q = ahead(g.body[0], Dir(d));
        if (inside(q) && dist[q.y][q.x] + 1 < headDist)
            headDist = dist[q.y][q.x] + 1;
    }

    Cell after[CELLS];
    for (int m = 0; m < MOVES; m++) {
        Dir d = turn(g.dir, m);
        v.alive[m] = survives(g, d);
        if (!v.alive[m]) continue;
        Cell n = ahead(g.body[0], d);
        int len = same(n, g.food) ? g.len + 1 : g.len;
        after[0] = n;
        for (int i = 1; i < len; i++) after[i] = g.body[i - 1];
        if (detail::reachesTail(after, len)) v.bits |= 1u << bitOf(SAFE, m);
        if (headDist < FAR && dist[n.y][n.x] + 1 == headDist)
            v.bits |= 1u << bitOf(GAIN, m);
        if (detail::oneRegion(after, len)) v.bits |= 1u << bitOf(TIDY, m);
    }
    return v;
}

// ------------------------------------------------------------------------
// Programs and the decision
// ------------------------------------------------------------------------

// How much each fact is worth, in wiper steps. Each weight is more than the
// ones below it together, so the profile is a strict order of priorities:
// a linear neuron can weigh them exactly. Multiples of 16, and at most 96,
// so no wiper goes near the ends of its track, where the pots are least
// accurate.
struct Profile {
    const char *name;
    int8_t weight[FACTS];                // SAFE, GAIN, TIDY
};

static const Profile PROFILES[] = {
    {"BAL", {96, 32, 16}},               // survive, then eat, then keep tidy
    {"SAFE", {96, 16, 32}},              // survive, then keep tidy, then eat
    {"GREED", {32, 96, 16}},             // eat first
};
constexpr int PROFILE_COUNT = 3;
constexpr int GREEDY = 2;                // what a hungry snake switches to

// The profile that decides this move: a snake that has gone HUNGRY moves
// without food chases it until it eats, so a careful profile cannot loop
// forever. Switching programs is the only nonlinearity.
inline const Profile &profileFor(const Game &g, int chosen) {
    return PROFILES[g.hunger >= HUNGRY ? GREEDY : chosen];
}

// Ties go straight, then right, then left.
static const int8_t PRIORITY[MOVES] = {0, 2, 1};

// "Does move a beat move b?" as the board's twelve wiper codes: +w on a's
// facts, -w on b's, 0 on the third move's, and the tie-break as one code on
// the coarse bias channel BC (x8: 8 steps). BM and BF stay at zero.
inline void pairProgram(const Profile &p, int a, int b, uint16_t codes[12]) {
    for (int i = 0; i < 12; i++) codes[i] = 128;
    for (int f = 0; f < FACTS; f++) {
        codes[bitOf(f, a)] = uint16_t(128 + p.weight[f]);
        codes[bitOf(f, b)] = uint16_t(128 - p.weight[f]);
    }
    codes[9] = PRIORITY[a] > PRIORITY[b] ? 129 : 127;
}

// The model's answer: what the board should say.
inline bool modelBeats(const Profile &p, uint16_t bits, int a, int b) {
    uint16_t codes[12];
    pairProgram(p, a, b, codes);
    return neuron::nodeSteps(codes, bits) > 0;
}

// The knockout: the first surviving move in straight, right, left order
// holds, and each other surviving move challenges it. ask(a, b) answers
// "does a beat b?" - the relay board, or the model. At most two questions;
// -1 when no move survives.
template <class Ask>
int choose(const View &v, Ask ask) {
    static const int ORDER[MOVES] = {STRAIGHT, TURN_RIGHT, TURN_LEFT};
    int best = -1;
    for (int m : ORDER) {
        if (!v.alive[m]) continue;
        if (best < 0 || ask(m, best)) best = m;
    }
    return best;
}

}  // namespace snake

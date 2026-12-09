// maze.h - a maze solved by a wave the relay neuron spreads, cell by cell.
//
// A 15 x 15 grid of cells, each open or a wall, carved by the CYD from a
// seed. From the start, the board floods the maze a generation at a time,
// the way Life runs: a cell is reached when it is open and a neighbour was
// reached the generation before. Its 3x3 neighbourhood is the board's nine
// inputs in reading order, the corners left dark (no diagonal moves):
//
//   P1 north reached, P3 west, P4 the cell is open, P5 east, P7 south
//   weights 24 each neighbour, 112 the cell; bias -124
//
// So an open cell with a reached neighbour sums 12 or more, an open cell
// with none -12, and a wall at most 4 x 24 - 124 = -28: every answer 12
// steps or more clear of the threshold. One program does it all.
//
// A generation asks only the cells beside the newest wave that it has not
// reached - walls too, so the board, not the CYD, tells the wall from the
// open cell. Every other cell would answer as it did last time. The number
// of a cell's generation is its distance from the start, so once the goal
// is reached the shortest path runs back down the numbers.
//
// No Arduino dependency.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace maze {

constexpr int N = 15, CELLS = N * N;
constexpr int START = 1 * N + 1, GOAL = (N - 2) * N + (N - 2);
constexpr uint8_t FAR = 255;             // dist[] of a cell not reached
constexpr int NEIGHBOUR = 24, SELF = 112, BIAS = -124;
constexpr int NORTH = 1, WEST = 3, SELF_BIT = 4, EAST = 5, SOUTH = 7;

// How the maze is carved: one path between any two cells, or a few walls
// knocked through so there are loops and the shortest path matters.
constexpr int KINDS = 2;
static const char *const KIND_NAMES[KINDS] = {"PERFECT", "LOOPS"};

struct Maze {
    uint8_t wall[CELLS];                 // 1: a wall
    uint8_t dist[CELLS];                 // the generation that reached it, or FAR
    int gen;                             // generations run
};

inline uint32_t xorshift(uint32_t &s) {
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    return s;
}

// A depth-first carve over the rooms (the odd cells), then for LOOPS a few
// of the walls between two rooms knocked out.
inline void carve(Maze &m, int kind, uint32_t seed) {
    uint32_t s = seed ? seed : 1;
    for (int i = 0; i < CELLS; i++) m.wall[i] = 1;
    constexpr int R = (N - 1) / 2;       // rooms a side
    uint8_t seen[R * R] = {};
    int stack[R * R], top = 0;
    stack[top++] = 0;
    seen[0] = 1;
    m.wall[START] = 0;
    static const int STEP[4][2] = {{0, -1}, {1, 0}, {0, 1}, {-1, 0}};
    while (top) {
        int room = stack[top - 1], rx = room % R, ry = room / R;
        int options[4], n = 0;
        for (int d = 0; d < 4; d++) {
            int nx = rx + STEP[d][0], ny = ry + STEP[d][1];
            if (nx >= 0 && nx < R && ny >= 0 && ny < R && !seen[ny * R + nx]) options[n++] = d;
        }
        if (!n) {
            top--;
            continue;
        }
        int d = options[xorshift(s) % n];
        int nx = rx + STEP[d][0], ny = ry + STEP[d][1];
        m.wall[(2 * ry + 1 + STEP[d][1]) * N + 2 * rx + 1 + STEP[d][0]] = 0;
        m.wall[(2 * ny + 1) * N + 2 * nx + 1] = 0;
        seen[ny * R + nx] = 1;
        stack[top++] = ny * R + nx;
    }
    if (kind == 1)
        for (int k = 0, tries = 0; k < 10 && tries < 500; tries++) {
            int x = 1 + int(xorshift(s) % (N - 2)), y = 1 + int(xorshift(s) % (N - 2));
            bool between = (x % 2) != (y % 2);   // a wall between two rooms
            if (!between || !m.wall[y * N + x]) continue;
            m.wall[y * N + x] = 0;
            k++;
        }
}

// Back to the start: nothing reached but the start itself.
inline void restart(Maze &m) {
    for (int i = 0; i < CELLS; i++) m.dist[i] = FAR;
    m.dist[START] = 0;
    m.gen = 0;
}

// Reached at generation `before` or earlier?
inline bool reached(const Maze &m, int x, int y, int before) {
    return x >= 0 && x < N && y >= 0 && y < N && m.dist[y * N + x] <= before;
}

// The nine inputs for cell i in generation g: its four neighbours reached
// before g, and whether it is open.
inline uint16_t inputs(const Maze &m, int i, int g) {
    int x = i % N, y = i / N;
    uint16_t bits = 0;
    if (reached(m, x, y - 1, g - 1)) bits |= 1u << NORTH;
    if (reached(m, x - 1, y, g - 1)) bits |= 1u << WEST;
    if (!m.wall[i]) bits |= 1u << SELF_BIT;
    if (reached(m, x + 1, y, g - 1)) bits |= 1u << EAST;
    if (reached(m, x, y + 1, g - 1)) bits |= 1u << SOUTH;
    return bits;
}

// Is cell i asked in generation g: not reached yet, and beside a cell the
// wave reached in generation g - 1?
inline bool asked(const Maze &m, int i, int g) {
    if (m.dist[i] != FAR) return false;
    int x = i % N, y = i / N;
    static const int D[4][2] = {{0, -1}, {-1, 0}, {1, 0}, {0, 1}};
    for (const auto &d : D) {
        int nx = x + d[0], ny = y + d[1];
        if (nx >= 0 && nx < N && ny >= 0 && ny < N && m.dist[ny * N + nx] == g - 1) return true;
    }
    return false;
}

inline void program(uint16_t codes[12]) {
    int weight[9] = {};
    weight[NORTH] = weight[WEST] = weight[EAST] = weight[SOUTH] = NEIGHBOUR;
    weight[SELF_BIT] = SELF;
    neuron::build(weight, BIAS, codes);
}

// The rule straight, for checking the program against.
inline bool rule(uint16_t bits) {
    return (bits >> SELF_BIT & 1) &&
           (bits & (1u << NORTH | 1u << WEST | 1u << EAST | 1u << SOUTH));
}

// The shortest path, goal to start, down the generation numbers: its
// cells into `path`, their count returned (0 if the goal was not reached).
inline int trace(const Maze &m, int path[CELLS]) {
    if (m.dist[GOAL] == FAR) return 0;
    int n = 0, i = GOAL;
    path[n++] = i;
    while (i != START) {
        int x = i % N, y = i / N, d = m.dist[i];
        static const int D[4][2] = {{0, -1}, {1, 0}, {0, 1}, {-1, 0}};
        for (const auto &s : D) {
            int nx = x + s[0], ny = y + s[1];
            if (nx >= 0 && nx < N && ny >= 0 && ny < N && m.dist[ny * N + nx] == d - 1) {
                i = ny * N + nx;
                break;
            }
        }
        path[n++] = i;
    }
    return n;
}

inline int reachedCount(const Maze &m) {
    int n = 0;
    for (int i = 0; i < CELLS; i++) n += m.dist[i] != FAR;
    return n;
}

}  // namespace maze

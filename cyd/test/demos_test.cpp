// demos_test.cpp - the seven demos' programs, checked on every input.
//
// The firmware's own headers, without the board: each program's decision
// through neuron::nodeSteps against the rule it stands for, on all 512
// inputs, and the margin every answer keeps from the threshold. Then the
// codes stay where calib.h measures the pots, the perceptron learns the
// three concepts it can and not the one it cannot, the noughts and crosses
// and four in a row knockouts never miss a win or a block, and the maze's
// wave finds the shortest path through every maze it is given.
//
// Build and run from the repository root (any C++17 compiler):
//
//   g++ -std=c++17 -O2 -I cyd/include cyd/test/demos_test.cpp \
//       -o demos_test && ./demos_test
#include <stdio.h>
#include <stdlib.h>

#include "conv.h"
#include "four.h"
#include "learn.h"
#include "life.h"
#include "maze.h"
#include "neuron.h"
#include "tictactoe.h"
#include "xornet.h"

static int failures = 0;

static void check(bool ok, const char *what) {
    if (!ok) {
        failures++;
        printf("FAIL %s\n", what);
    }
}

// Weights inside 16-240, BC inside 84-132, BM inside 80-176: where the
// calibration measured each pot.
static bool inRange(const uint16_t codes[12]) {
    for (int i = 0; i < 9; i++)
        if (codes[i] < 16 || codes[i] > 240) return false;
    return codes[9] >= 84 && codes[9] <= 132 && codes[10] >= 80 &&
           codes[10] <= 176 && codes[11] >= 127 && codes[11] <= 129;
}

// The smallest |z| over every input.
static int margin(const uint16_t codes[12], uint16_t inputs = 512) {
    int m = 1 << 30;
    for (uint16_t b = 0; b < inputs; b++) {
        int z = abs(neuron::nodeSteps(codes, b));
        if (z < m) m = z;
    }
    return m;
}

static void testBuild() {
    int weight[9] = {};
    bool ok = true;
    for (int bias = learn::BIAS_MIN; bias <= learn::BIAS_MAX; bias++) {
        uint16_t codes[12];
        neuron::build(weight, bias, codes);
        ok &= neuron::nodeSteps(codes, 0) == bias && inRange(codes);
    }
    check(ok, "build: every bias in the perceptron's range sums back, in range");
}

static void testLife() {
    uint16_t enough[12], crowded[12];
    life::program(life::ENOUGH, enough);
    life::program(life::CROWDED, crowded);
    bool ok = true;
    for (uint16_t b = 0; b < 512; b++) {
        bool alive = neuron::nodeSteps(enough, b) > 0 &&
                     !(neuron::nodeSteps(crowded, b) > 0);
        ok &= alive == life::rule(b);
    }
    check(ok, "life: ENOUGH and not CROWDED is Conway's rule on all 512");
    check(life::rule(0) == false, "life: an empty neighbourhood stays dead");
    check(margin(enough) >= 28 && margin(crowded) >= 28, "life: 28-step margin");
    check(inRange(enough) && inRange(crowded), "life: codes in range");

    // A glider on the torus comes back, moved one cell, after 4 generations.
    life::World w, next;
    life::seed(w, 0, 1);
    for (int g = 0; g < 4; g++) {
        for (int i = 0; i < life::CELLS; i++)
            next.cell[i] = life::rule(life::neighbourhood(w, i % life::N, i / life::N));
        w = next;
    }
    life::World moved;
    life::clear(moved);
    life::place(moved, {"", 2, 2, {".#.", "..#", "###"}});
    bool same = true;
    for (int i = 0; i < life::CELLS; i++) same &= w.cell[i] == moved.cell[i];
    check(same, "life: the glider glides");
    printf("life: margins %d %d steps\n", margin(enough), margin(crowded));
}

static void testConv() {
    for (int k = 0; k < conv::KERNELS; k++) {
        uint16_t codes[12];
        conv::program(k, codes);
        bool ok = true;
        for (uint16_t b = 0; b < 512; b++) {
            int sum = 0;
            for (int i = 0; i < 9; i++)
                if (b & (1u << i)) sum += conv::KERNEL[k].k[i];
            ok &= (neuron::nodeSteps(codes, b) > 0) == (sum >= conv::FIRE_AT);
        }
        check(ok, "conv: each kernel fires at 2 on all 512");
        check(margin(codes) >= 56 && inRange(codes), "conv: 56-step margin, in range");
        check(neuron::nodeSteps(codes, 0x1FF) <= 0, "conv: a solid blob does not fire");
    }
}

static void testXor() {
    for (int two = 0; two < 2; two++) {
        int right = 0;
        for (int r = 0; r < 4; r++) {
            bool a = r >> 1, b = r & 1, fired[xornet::NODES];
            bool out = xornet::run(a, b, two, [](int node, uint16_t bits) {
                uint16_t codes[12];
                xornet::program(node, codes);
                return neuron::nodeSteps(codes, bits) > 0;
            }, fired);
            right += out == (a != b);
        }
        check(right == (two ? 4 : 3), two ? "xor: two layers get 4/4"
                                          : "xor: one neuron gets 3/4");
    }
    for (int n = 0; n < xornet::NODES; n++) {
        uint16_t codes[12];
        xornet::program(n, codes);
        check(margin(codes, 4) >= 56 && inRange(codes), "xor: 56-step margin, in range");
    }
}

// Two squares' facts: CENTRE and CORNER never together.
static bool possible(uint16_t f) {
    return !((f >> ttt::CENTRE) & 1 && (f >> ttt::CORNER) & 1);
}

static int score(uint16_t f) {
    int s = 0;
    for (int k = 0; k < ttt::FACTS; k++)
        if (f & (1u << k)) s += ttt::WEIGHT[k];
    return s;
}

static void testTtt() {
    uint16_t codes[12];
    ttt::program(codes);
    check(inRange(codes), "ttt: codes in range");
    bool ok = true, lex = true;
    int m = 1 << 30;
    for (uint16_t fa = 0; fa < 16; fa++)
        for (uint16_t fb = 0; fb < 16; fb++) {
            if (!possible(fa) || !possible(fb)) continue;
            int z = neuron::nodeSteps(codes, uint16_t(fa | fb << 4));
            m = abs(z) < m ? abs(z) : m;
            ok &= (z > 0) == (score(fa) >= score(fb));
            // the highest fact that differs decides
            for (int k = 0; k < ttt::FACTS; k++) {
                int a = (fa >> k) & 1, b = (fb >> k) & 1;
                if (a == b) continue;
                lex &= (z > 0) == (a > b);
                break;
            }
        }
    check(ok && m >= 8, "ttt: a beats b by score, 8-step margin");
    check(lex, "ttt: each fact outweighs everything below it");

    // Every position reachable with X to have moved and O to play: the
    // knockout takes a win when there is one, else a block.
    long positions = 0;
    bool wins = true;
    for (int code = 0; code < 19683; code++) {
        ttt::Game g;
        ttt::reset(g);
        int c = code, xs = 0, os = 0;
        for (int i = 0; i < 9; i++, c /= 3) {
            g.cell[i] = uint8_t(c % 3);
            xs += g.cell[i] == ttt::X;
            os += g.cell[i] == ttt::O;
        }
        if (xs + os == 9 || (xs != os && xs != os + 1)) continue;
        bool anyWin = false, anyBlock = false;
        for (int s = 0; s < 9; s++) {
            if (g.cell[s] != ttt::EMPTY) continue;
            anyWin |= ttt::completes(g, s, ttt::O);
            anyBlock |= ttt::completes(g, s, ttt::X);
        }
        int s = ttt::choose(g, code % 9, [&](int a, int b) {
            return neuron::nodeSteps(codes, ttt::pairInputs(g, a, b)) > 0;
        });
        positions++;
        if (anyWin) wins &= ttt::completes(g, s, ttt::O);
        else if (anyBlock) wins &= ttt::completes(g, s, ttt::X);
    }
    check(wins, "ttt: takes every win, else every block");
    printf("ttt: %ld positions\n", positions);
}

// The rule as the CYD runs it, with the model as the board: random
// patterns until 40 in a row are right and the weights are right on all
// 512, over 50 seeds.
static void testLearn() {
    for (int k = 0; k < learn::CONCEPTS; k++) {
        int learned = 0, most = 0, worst = 1 << 30;
        bool inside = true;
        for (uint32_t seed = 1; seed <= 50; seed++) {
            learn::Perceptron p;
            p.reset();
            uint32_t s = seed * 2654435761u;
            int streak = 0, seen = 0;
            bool done = false;
            while (!done && seen < 5000) {
                s ^= s << 13;
                s ^= s >> 17;
                s ^= s << 5;
                uint16_t bits = s & 0x1FF;
                uint16_t codes[12];
                p.codes(codes);
                inside &= inRange(codes);
                int z = neuron::nodeSteps(codes, bits);
                worst = abs(z) < worst ? abs(z) : worst;
                bool moved = p.update(bits, z > 0, learn::teach(k, bits));
                streak = moved ? 0 : streak + 1;
                seen++;
                done = streak >= 40 && learn::score(p, k) == 512;
            }
            if (done) {
                learned++;
                most = seen > most ? seen : most;
            }
        }
        printf("learn: %s learned on %d/50 seeds, in %d examples at most\n",
               learn::CONCEPT_NAMES[k], learned, most);
        check(learned == (k == 3 ? 0 : 50), "learn: TOP, LEFT, MID learned; ODD not");
        check(worst >= 8, "learn: every answer 8 steps from the threshold");
        check(inside, "learn: codes in range");
    }
}

// FOUR's facts as a rank, highest first: WIN, BLOCK, SAFE, THREE.
static int fourRank(int f) {
    return (f & 1) << 3 | (f >> 1 & 1) << 2 | (f >> 2 & 1) << 1 | (f >> 3 & 1);
}

static void testFour() {
    uint16_t codes[12];
    four::program(codes);
    check(inRange(codes), "four: codes in range");
    // Every pair of fact sets that can occur (WIN brings SAFE and THREE),
    // either way the middle falls.
    bool lex = true;
    int m = 1 << 30;
    for (int fa = 0; fa < 16; fa++)
        for (int fb = 0; fb < 16; fb++)
            for (int mid = 0; mid < 2; mid++) {
                if (((fa & 1) && (fa & 0xC) != 0xC) || ((fb & 1) && (fb & 0xC) != 0xC)) continue;
                int z = neuron::nodeSteps(codes, uint16_t(fa | fb << 4 | mid << 8));
                m = abs(z) < m ? abs(z) : m;
                bool want = fourRank(fa) > fourRank(fb) || (fourRank(fa) == fourRank(fb) && mid);
                lex &= (z > 0) == want;
            }
    check(lex && m >= 8, "four: each fact outranks everything below it, then the middle; 8-step margin");

    // Positions from random games, O to play: the knockout takes a win when
    // there is one, else a block; and it beats random play.
    auto pick = [&](const four::Game &g, int start) {
        return four::choose(g, start, [&](int a, int b) {
            return neuron::nodeSteps(codes, four::pairInputs(g, a, b)) > 0;
        });
    };
    uint32_t s = 7;
    auto rnd = [&]() { return int(maze::xorshift(s) % four::COLS); };
    long positions = 0;
    bool wins = true;
    int won = 0;
    for (int game = 0; game < 400; game++) {
        four::Game g;
        four::reset(g);
        bool oToPlay = game % 2;
        while (g.winner == four::EMPTY) {
            int c;
            if (oToPlay) {
                bool anyWin = false, anyBlock = false;
                for (int k = 0; k < four::COLS; k++) {
                    int r = four::landing(g, k);
                    if (r < 0) continue;
                    anyWin |= four::completes(g, r, k, four::O);
                    anyBlock |= four::completes(g, r, k, four::X);
                }
                c = pick(g, game % four::COLS);
                int r = four::landing(g, c);
                positions++;
                if (anyWin) wins &= four::completes(g, r, c, four::O);
                else if (anyBlock) wins &= four::completes(g, r, c, four::X);
            } else {
                do c = rnd(); while (four::landing(g, c) < 0);
            }
            four::play(g, c, oToPlay ? four::O : four::X);
            oToPlay = !oToPlay;
        }
        won += g.winner == four::O;
    }
    check(wins, "four: takes every win, else every block");
    check(won >= 390, "four: beats random play");
    printf("four: %ld positions; %d of 400 games won against random play\n", positions, won);
}

static void testMaze() {
    uint16_t codes[12];
    maze::program(codes);
    bool ok = true;
    for (uint16_t b = 0; b < 512; b++) ok &= (neuron::nodeSteps(codes, b) > 0) == maze::rule(b);
    check(ok, "maze: open and a neighbour reached, on all 512");
    check(margin(codes) >= 12 && inRange(codes), "maze: 12-step margin, in range");

    // Every maze carved is solved, on a path as short as a plain
    // breadth-first search finds.
    for (int kind = 0; kind < maze::KINDS; kind++) {
        int solved = 0, shortest = 0;
        long questions = 0;
        for (uint32_t seed = 1; seed <= 100; seed++) {
            maze::Maze m;
            maze::carve(m, kind, seed * 2654435761u);
            maze::restart(m);
            for (int g = 1;; g++) {
                uint8_t next[maze::CELLS] = {};
                int grew = 0;
                for (int i = 0; i < maze::CELLS; i++) {
                    if (!maze::asked(m, i, g)) continue;
                    questions++;
                    next[i] = neuron::nodeSteps(codes, maze::inputs(m, i, g)) > 0;
                }
                for (int i = 0; i < maze::CELLS; i++)
                    if (next[i]) m.dist[i] = uint8_t(g), grew++;
                m.gen = g;
                if (!grew || m.dist[maze::GOAL] != maze::FAR) break;
            }
            int path[maze::CELLS];
            int n = maze::trace(m, path);
            solved += n > 0;
            int dist[maze::CELLS], queue[maze::CELLS], head = 0, tail = 0;
            for (int i = 0; i < maze::CELLS; i++) dist[i] = -1;
            dist[maze::START] = 0;
            queue[tail++] = maze::START;
            while (head < tail) {
                int i = queue[head++], x = i % maze::N, y = i / maze::N;
                const int D[4][2] = {{0, -1}, {1, 0}, {0, 1}, {-1, 0}};
                for (const auto &d : D) {
                    int nx = x + d[0], ny = y + d[1], j = ny * maze::N + nx;
                    if (nx < 0 || nx >= maze::N || ny < 0 || ny >= maze::N || m.wall[j] || dist[j] >= 0)
                        continue;
                    dist[j] = dist[i] + 1;
                    queue[tail++] = j;
                }
            }
            shortest += n == dist[maze::GOAL] + 1;
        }
        check(solved == 100 && shortest == 100, "maze: every maze solved on its shortest path");
        printf("maze %s: %d/100 solved, %d shortest, %ld questions a maze\n", maze::KIND_NAMES[kind],
               solved, shortest, questions / 100);
    }
}

int main() {
    testBuild();
    testLife();
    testConv();
    testXor();
    testTtt();
    testLearn();
    testFour();
    testMaze();
    printf(failures ? "%d FAILED\n" : "all passed\n", failures);
    return failures != 0;
}

// drift_test.cpp - drift.h against model boards whose error is known.
//
// A model board says yes once the node z reaches eps * (the lit weights'
// sizes, summed) + mu[lit] + noise - the summing node loaded by each lit
// input and the more by a larger weight - and now and then says yes whatever
// the node, as a summing node touching VCC through a bad joint would. On
// random questions like the CNN's (weights of both signs), drift.h's
// correction must put the board's flip within 2 steps of where it is, and
// keep every question's bias inside the pots' reach.
//
// Build and run from the repository root (any C++17 compiler):
//
//   g++ -std=c++17 -O2 -I cyd/include cyd/test/drift_test.cpp \
//       -o drift_test && ./drift_test
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include "drift.h"

static int failures = 0;

struct Board {
    double eps;                           // steps per step of the lit weights' sizes
    double mu[10];                        // and a drift by lit count, steps
    double noise;                         // the threshold's spread, steps
    double shorted;                       // chance a question reads yes regardless
    uint32_t s = 12345;
    int unreachable = 0;                  // codes outside 0..256

    double uniform() { return (drift::xorshift(s) >> 8) / 16777216.0; }
    double gaussian() { return sqrt(-2 * log(1 - uniform())) * cos(6.283185307 * uniform()); }

    static int litSize(const uint16_t codes[12], uint16_t bits) {
        int size = 0;
        for (int i = 0; i < 9; i++)
            if (bits >> i & 1) size += abs(int(codes[i]) - 128);
        return size;
    }

    double flip(int size, int lit) const { return eps * size + mu[lit]; }

    int fires(const uint16_t codes[12], uint16_t bits) {
        for (int i = 0; i < 12; i++)
            if (codes[i] > 256) unreachable++;
        if (uniform() < shorted) return 1;
        int n = __builtin_popcount(bits);
        return neuron::nodeSteps(codes, bits) >= flip(litSize(codes, bits), n) + noise * gaussian();
    }
};

static void run(const char *name, Board b) {
    static const int8_t none[10] = {};
    drift::Model m = drift::measure([&](const uint16_t c[12], uint16_t bits) { return b.fires(c, bits); }, none);
    // The correction against the board's true flip point, on CNN-like
    // questions: 1-9 inputs lit, weights -7..+7 units of 16.
    uint32_t s = 99;
    int worst = 0;
    for (int q = 0; q < 2000; q++) {
        int lit = 1 + int(drift::xorshift(s) % 9), size = 0;
        for (int i = 0; i < lit; i++) size += 16 * abs(int(drift::xorshift(s) % 15) - 7);
        int err = abs(m.shift(size, lit) + 1 - int(lround(b.flip(size, lit))));
        if (err > worst) worst = err;
    }
    bool ok = m.fitted && worst <= 2 && b.unreachable == 0;
    printf("%s %s: %d questions, flip = %.3f size %+.2f lit %+.1f (rms %.1f, %d kept); worst %d steps off\n",
           ok ? "ok  " : "FAIL", name, m.asked, m.a, m.b, m.c, m.spread, m.kept, worst);
    if (!ok) failures++;
}

int main() {
    Board gain = {0.08, {0, 1.5, 2, 2.5, 3, 3.5, 4, 4.5, 5, 5.5}, 1.5, 0};   // as 3 Nov's fit
    Board none = {0, {0, 1, 1, 1, 1, 1, 1, 1, 1, 1}, 0, 0};
    Board lit = {0, {0, -1, 1.5, 4, 6.5, 9, 11.5, 14, 16.5, 19}, 1.5, 0};   // 2.5 steps an input
    run("0.08 a step of weight size, 0.5 steps an input", gain);
    run("no error (the model)", none);
    run("2.5 steps an input, nothing by size", lit);
    Board shorts = gain;
    shorts.shorted = 0.02;
    run("the same, 2% of answers shorted to yes", shorts);
    printf(failures ? "%d failed\n" : "all passed\n", failures);
    return failures != 0;
}

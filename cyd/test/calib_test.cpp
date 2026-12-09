// calib_test.cpp - the CYD's calibration against boards with bad pots.
//
// Runs calib.h - the code the firmware runs - against a simulated board,
// then checks every program the firmware can load on all 512 inputs: the
// board's decision through the corrected codes must equal the model's.
//
//   1. the emulator's error table (pot_errors.py, generated pot_errors.h):
//      the board the CMOD A7 bitstream builds
//   2. 2000 random boards, every channel's zero- and full-scale error
//      anywhere in the datasheet's range and the comparator offset in
//      +-1.5 mV
//   3. the same, plus INL: a bow of up to +-1 LSB on every channel, which
//      no two-point fit can see - the floor of what calibration can do
//
// Build and run from the repository root (any C++17 compiler):
//
//   g++ -std=c++17 -O2 -I cyd/include -I cyd/test cyd/test/calib_test.cpp \
//       -o calib_test && ./calib_test
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

#include <random>
#include <vector>

#include "calib.h"
#include "conv.h"
#include "flappy_programs.h"
#include "life.h"
#include "neuron.h"
#include "pot_errors.h"
#include "programs.h"
#include "tictactoe.h"
#include "xornet.h"

namespace {

constexpr double PI = 3.14159265358979323846;
constexpr int GAIN[12] = {1, 1, 1, 1, 1, 1, 1, 1, 1, 8, 2, 1};

// The emulator's board, in 1/16 LSB, as relay_board_model.v computes it.
struct Board {
    int z16[12], f16[12];
    int vos16 = 0;
    double inl[12] = {}, phase[12] = {};   // a bow: inl * sin(pi*c/256 + phase)

    static int floordiv(int a, int b) { return a / b - ((a % b != 0) && ((a < 0) != (b < 0))); }

    int effective16(int ch, int c) const {
        int e = 16 * c + z16[ch] + floordiv((f16[ch] - z16[ch]) * c, 256);
        if (inl[ch] != 0)
            e += int(lround(16 * inl[ch] * sin(PI * c / 256.0 + phase[ch])
                            * sin(PI * c / 256.0)));
        return e;
    }

    bool fires(const uint16_t codes[12], uint16_t bits) const {
        long total = 0;
        int lit = 0;
        for (int ch = 0; ch < 12; ch++) {
            if (ch < 9 && !(bits & (1u << ch))) continue;
            if (ch < 9) lit++;
            total += GAIN[ch] * (effective16(ch, codes[ch]) - 16 * 128);
        }
        return total > long(vos16) * (lit + 11);
    }
};

std::vector<const uint16_t *> allPrograms() {
    std::vector<const uint16_t *> p;
    for (int m = 0; m < 2; m++)
        for (int d = 0; d < 10; d++) p.push_back(PROGRAMS[m][d]);
    for (int k = 0; k < 45; k++) p.push_back(PAIR_PROGRAMS[k]);
    for (int k = 0; k < FLAPPY_PROFILES; k++) p.push_back(FLAPPY_PROGRAMS[k]);
    // The demos' fixed programs, built as the firmware builds them. LEARN's
    // change as it learns, so they are not here.
    static uint16_t demos[2 + conv::KERNELS + xornet::NODES + 1][12];
    int n = 0;
    life::program(life::ENOUGH, demos[n++]);
    life::program(life::CROWDED, demos[n++]);
    for (int k = 0; k < conv::KERNELS; k++) conv::program(k, demos[n++]);
    for (int k = 0; k < xornet::NODES; k++) xornet::program(k, demos[n++]);
    ttt::program(demos[n++]);
    for (int k = 0; k < n; k++) p.push_back(demos[k]);
    return p;
}

// Decisions where the board disagrees with the model, with and without
// the calibration.
struct Score {
    long raw = 0, calibrated = 0, total = 0;
    int probes = 0, failed = 0;
};

Score run(const Board &board) {
    auto fires = [&](const uint16_t codes[12], uint16_t bits) {
        return board.fires(codes, bits);
    };
    calib::Cal cal = calib::calibrate(fires);
    Score s;
    s.probes = cal.probes;
    s.failed = cal.failed + (cal.valid ? 0 : 1000);
    uint16_t fixed[12];
    for (const uint16_t *p : allPrograms()) {
        cal.apply(p, fixed);
        for (uint16_t bits = 0; bits < 512; bits++) {
            bool model = neuron::nodeSteps(p, bits) > 0;
            s.raw += board.fires(p, bits) != model;
            s.calibrated += board.fires(fixed, bits) != model;
            s.total++;
        }
    }
    return s;
}

Board randomBoard(std::mt19937 &rng, double inl) {
    std::uniform_int_distribution<int> z(2, 96), f(-96, -2), vos(-1, 1);
    std::uniform_real_distribution<double> ph(-1.0, 1.0), amp(-1.0, 1.0);
    Board b;
    for (int ch = 0; ch < 12; ch++) {
        b.z16[ch] = z(rng);
        b.f16[ch] = f(rng);
        b.inl[ch] = inl * amp(rng);
        b.phase[ch] = ph(rng);
    }
    b.vos16 = vos(rng);
    return b;
}

}  // namespace

int main() {
    Board emulator;
    for (int ch = 0; ch < 12; ch++) {
        emulator.z16[ch] = pot_errors::ERRORS16[ch][0];
        emulator.f16[ch] = pot_errors::ERRORS16[ch][1];
    }
    emulator.vos16 = pot_errors::VOS16;
    Score e = run(emulator);
    printf("emulator's pots: %ld of %ld decisions wrong uncalibrated, %ld "
           "calibrated (%d MATCH reads)\n", e.raw, e.total, e.calibrated,
           e.probes);
    int fails = e.calibrated != 0 || e.failed != 0;

    std::mt19937 rng(20261004);
    for (double inl : {0.0, 1.0}) {
        long worstRaw = 0, worstCal = 0, boardsWrong = 0, sumCal = 0;
        int maxProbes = 0, failed = 0;
        const int N = 2000;
        for (int k = 0; k < N; k++) {
            Score s = run(randomBoard(rng, inl));
            worstRaw = s.raw > worstRaw ? s.raw : worstRaw;
            worstCal = s.calibrated > worstCal ? s.calibrated : worstCal;
            boardsWrong += s.calibrated != 0;
            sumCal += s.calibrated;
            maxProbes = s.probes > maxProbes ? s.probes : maxProbes;
            failed += s.failed != 0;
        }
        printf("%d random boards, INL %.0f LSB: worst %ld wrong uncalibrated; "
               "calibrated, %ld boards with any wrong (worst %ld, mean %.2f); "
               "%d calibrations incomplete; up to %d MATCH reads\n",
               N, inl, worstRaw, boardsWrong, worstCal, double(sumCal) / N,
               failed, maxProbes);
        if (inl == 0.0) fails |= boardsWrong != 0 || failed != 0;
    }
    puts(fails ? "FAIL" : "PASS - calibrated, every board gives the model's "
                          "answer on every program and input");
    return fails;
}

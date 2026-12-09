// calib.h - measure the pots through MATCH, and correct every program.
//
// The 5 kOhm MCP4461 is up to 6 LSB high at code 0 and 6 LSB low at code
// 256 (zero- and full-scale error): each channel is off by an offset and a
// gain error, the coarse bias BC multiplies its share by 8, and the
// comparator adds its own offset. Uncorrected, that flips a few percent of
// the board's decisions (python src/pot_errors.py). This finds them the only
// way the host can - by asking the board, through MATCH - and rewrites each
// program so the node carries the sum it was trained to.
//
// The instrument is the fine bias BF. With everything else held, the board
// fires once BF passes a balance point, and a binary search finds it to
// one code. Every measurement is a balance point, so everything is in BF
// steps - BF's own gain error is then a common scale on every channel,
// which a comparison against zero cannot see.
//
//   b0       blank frame, BC = 128, BM trimmed so BF balances near 128
//   W1..W9   each input alone, its weight at 16, 72, 128, 184 and 240
//   BM       at m0 - 48 and m0 + 48
//   BC       at 84, 92 ... 132, balanced by BM and BF
//
// Each channel becomes a curve of measured contribution against code,
// straight between the points; five points per weight follow a bowed
// (INL) channel better than a straight fit through its ends. BC is measured
// at every eighth code outright, since its x8 would magnify any guess.
//
// Then for a program: each weight's code is moved so its measured
// contribution equals the intended one, and BF absorbs whatever BC, BM and
// the comparator add to the blank node. No Arduino here, so cyd/test runs
// this same code against the emulator's error model.
#pragma once
#include <math.h>
#include <stdint.h>
#include <stdlib.h>

namespace calib {

constexpr int MID = 128, TOP = 256;
constexpr int W_N = 5;
constexpr int W_CODES[W_N] = {16, 72, 128, 184, 240};
constexpr int BM_SPAN = 48;
constexpr int BC_LO = 84, BC_STEP = 8, BC_N = 7;   // 84 .. 132

// Measured points, straight between them and on beyond the ends.
template <int N>
struct Curve {
    int n = 0;
    float x[N], y[N];

    void add(float xi, float yi) {          // kept in order of x
        int k = n++;
        while (k > 0 && x[k - 1] > xi) { x[k] = x[k - 1]; y[k] = y[k - 1]; k--; }
        x[k] = xi;
        y[k] = yi;
    }
    float at(float c) const {
        int k = 0;
        while (k < n - 2 && c > x[k + 1]) k++;
        return y[k] + (c - x[k]) * (y[k + 1] - y[k]) / (x[k + 1] - x[k]);
    }
    // The code whose contribution is v; the curve rises with the code.
    float inverse(float v) const {
        int k = 0;
        while (k < n - 2 && v > y[k + 1]) k++;
        return x[k] + (v - y[k]) * (x[k + 1] - x[k]) / (y[k + 1] - y[k]);
    }
    // Rising, with every segment's slope near its ideal (1 per code times
    // the channel's resistor gain): anything else is a measurement gone wrong.
    bool sane(float ideal) const {
        if (n < 2) return false;
        for (int k = 0; k + 1 < n; k++) {
            float s = (y[k + 1] - y[k]) / (x[k + 1] - x[k]) / ideal;
            if (s < 0.8f || s > 1.2f) return false;
        }
        return true;
    }
};

struct Cal {
    bool valid = false;
    float b0 = MID;                  // the blank balance, in BF codes
    int m0 = MID;                    // BM's code for it
    bool wOk[9] = {};
    Curve<W_N> w[9];                 // each weight's contribution, BF steps
    bool bmOk = false;
    Curve<3> bm;                     // BM's contribution vs m0
    Curve<BC_N + 1> bc;              // BC's contribution vs code 128
    int probes = 0, failed = 0;

    float bmAt(int m) const { return bmOk ? bm.at(m) : 2.0f * (m - m0); }
    float bcAt(int x) const { return bc.n >= 2 ? bc.at(x) : 8.0f * (x - MID); }

    // The codes to write for a program, so the node sums what it intends.
    void apply(const uint16_t in[12], uint16_t out[12]) const {
        for (int i = 0; i < 12; i++) out[i] = in[i];
        if (!valid) return;
        for (int i = 0; i < 9; i++) {
            if (!wOk[i]) continue;
            int c = MID + int(lroundf(w[i].inverse(float(int(in[i]) - MID))));
            out[i] = uint16_t(c < 0 ? 0 : c > TOP ? TOP : c);
        }
        // The blank node, intended vs measured, both against the balance
        // at (128, m0, b0): BF makes up the difference, and BM takes what
        // BF cannot reach.
        int bcCode = in[9], bmCode = in[10];
        float intended = 8.0f * (bcCode - MID) + 2.0f * (bmCode - MID)
                         + (int(in[11]) - MID);
        for (int tries = 0; tries < 4; tries++) {
            int f = int(lroundf(b0 + intended - bcAt(bcCode) - bmAt(bmCode)));
            if (f >= 0 && f <= TOP) {
                out[10] = uint16_t(bmCode);
                out[11] = uint16_t(f);
                return;
            }
            int over = f < 0 ? f : f - TOP;
            bmCode += over / 2 + (over > 0 ? 1 : -1);
            if (bmCode < 0 || bmCode > TOP) break;
        }
    }
};

// fires(codes, bits) must write the twelve codes as given, present the
// inputs, wait for K10 and return MATCH. Returns the balance point between
// the last BF code that holds and the first that fires, or -1 if BF
// cannot reach it.
template <class Fires>
float balance(Fires &fires, uint16_t codes[12], uint16_t bits, Cal &cal) {
    int lo = -1, hi = TOP + 1;               // lo holds, hi fires
    while (hi - lo > 1) {
        int mid = (lo + hi) / 2;
        codes[11] = uint16_t(mid);
        cal.probes++;
        if (fires(codes, bits)) hi = mid; else lo = mid;
    }
    if (lo < 0 || hi > TOP) return -1.0f;
    return hi - 0.5f;
}

template <class Fires>
Cal calibrate(Fires &fires) {
    Cal cal;
    uint16_t codes[12];
    auto reset = [&]() {
        for (int i = 0; i < 12; i++) codes[i] = MID;
        codes[10] = uint16_t(cal.m0);
    };

    // b0: trim BM until the blank node balances near BF = 128, so the
    // weights' +-112 swings stay inside BF's range.
    reset();
    float b = balance(fires, codes, 0, cal);
    for (int k = 0; k < 3 && b >= 0 && fabsf(b - MID) > 4; k++) {
        // Held inside the pot's range: a faulty board can ask for more, and
        // a code outside 0-256 would wrap in the 16-bit register value.
        int m = cal.m0 + int(lroundf((b - MID) / 2.0f));
        cal.m0 = m < 0 ? 0 : m > TOP ? TOP : m;
        reset();
        b = balance(fires, codes, 0, cal);
    }
    if (b < 0) return cal;                  // no balance: no board?
    cal.b0 = b;

    // The weights: each input alone, at five codes across the trained range.
    for (int i = 0; i < 9; i++) {
        bool ok = true;
        for (int e = 0; e < W_N && ok; e++) {
            reset();
            codes[i] = uint16_t(W_CODES[e]);
            float bi = balance(fires, codes, uint16_t(1u << i), cal);
            ok = bi >= 0;
            if (ok) cal.w[i].add(W_CODES[e] - MID, cal.b0 - bi);
        }
        cal.wOk[i] = ok && cal.w[i].sane(1.0f);
        if (!cal.wOk[i]) cal.failed++;
    }

    // BM: either side of m0.
    cal.bm.add(cal.m0, 0.0f);
    bool ok = true;
    for (int e = -1; e <= 1 && ok; e += 2) {
        reset();
        int m = cal.m0 + e * BM_SPAN;
        codes[10] = uint16_t(m < 0 ? 0 : m > TOP ? TOP : m);
        float bi = balance(fires, codes, 0, cal);
        ok = bi >= 0;
        if (ok) cal.bm.add(codes[10], cal.b0 - bi);
    }
    cal.bmOk = ok && cal.bm.sane(2.0f);
    if (!cal.bmOk) cal.failed++;

    // BC: each grid code, with BM taking the bulk and BF the rest.
    cal.bc.add(MID, 0.0f);
    for (int k = 0; k < BC_N; k++) {
        int x = BC_LO + k * BC_STEP;
        if (x == MID) continue;
        reset();
        codes[9] = uint16_t(x);
        int m = int(lroundf(cal.m0 - 8.0f * (x - MID) / 2.0f));
        m = m < 0 ? 0 : m > TOP ? TOP : m;
        codes[10] = uint16_t(m);
        float bi = balance(fires, codes, 0, cal);
        if (bi < 0) { cal.failed++; continue; }
        cal.bc.add(x, cal.b0 - bi - cal.bmAt(m));
    }
    if (!cal.bc.sane(8.0f)) {               // a bad point: use none
        cal.bc.n = 0;
        cal.failed++;
    }
    cal.valid = true;
    return cal;
}

}  // namespace calib

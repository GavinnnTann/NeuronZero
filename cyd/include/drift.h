// drift.h - where the board's threshold really sits, measured by the CYD.
//
// The calibration (calib.h) measures each pot channel alone, with one input
// lit, so it cannot see how the summing node behaves with many lit at once:
// the board's threshold sits higher the more inputs are lit - about 8.5
// steps an input on 1 November 2026, 2.6 on 3 November, 1.5-2.2 that
// evening. (A larger error, seen as the board saying no far above its
// threshold just after many relays switch, is settling time, not this:
// answerMatch in main.cpp reads such a no again, and
// docs/repeatability_report.md. Measured here with the inputs held, it
// does not show.)
//
// So the CYD measures it: random programs, a few for each count of lit
// inputs, their weights of both signs; for each, the smallest node z the
// board says yes to, by binary search on the bias; then a least-squares fit
//
//   flip = a * (sum of the lit weights' sizes, in steps) + b * (inputs lit) + c
//
// (On the board, a came out at -0.003: the weights' size barely matters.
// The term stays so a board where it does is corrected too.)
//
// with the worst points (over 4 x their median deviation, plus 2 steps)
// dropped once, so an answer upset by a bad joint does not move it. The
// search reaches as far up as the pots allow (up to +160), so a program
// that flips far above the model's threshold is measured, not dropped. A question is corrected
// by moving its bias round(flip) - 1 steps, so the board flips where the
// model does - the model flips at z = +1.
//
// About 9 counts x PROGRAMS x 7 questions, each moving only the pots once
// the inputs are presented: some 6-8 s.
//
// No Arduino dependency: cyd/test/drift_test.cpp runs it against model
// boards with a known gain error and drift.
#pragma once
#include <math.h>
#include <stdint.h>

#include "neuron.h"

namespace drift {

constexpr int PROGRAMS = 6;              // per count of lit inputs
constexpr int POINTS = 9 * PROGRAMS;
constexpr int LO = -64, HI = 160;        // the flip point is searched in (LO, HI]
constexpr int BIAS_MAX = 276;            // the most positive bias the pots reach

// What a question needs: where its flip point is expected.
struct Model {
    float a, b, c;                       // flip = a * size + b * lit + c
    bool fitted;                         // false: table[] by lit count stands in
    int8_t table[10];                    // a fixed shift by lit count (cnn_net.h's)
    int asked;                           // questions the measurement took
    float spread;                        // the fit's residual, steps (rms)
    int kept;                            // points the fit kept

    // Steps to move the bias of a question whose lit weights' sizes sum to
    // `size` steps, with `lit` inputs lit.
    int shift(int size, int lit) const {
        if (!fitted) return table[lit];
        return int(lroundf(a * size + b * lit + c)) - 1;
    }
};

inline Model fixed(const int8_t table[10]) {
    Model m = {};
    for (int i = 0; i < 10; i++) m.table[i] = table[i];
    return m;
}

inline uint32_t xorshift(uint32_t &s) {
    s ^= s << 13;
    s ^= s >> 17;
    s ^= s << 5;
    return s;
}

// Least squares for flip = a*sum + b*lit + c over the points `use` marks.
inline bool fit(const float *sum, const float *lit, const float *flip, const bool *use, int n,
                float &a, float &b, float &c) {
    double s[3][4] = {};
    for (int i = 0; i < n; i++) {
        if (!use[i]) continue;
        double x[3] = {sum[i], lit[i], 1};
        for (int r = 0; r < 3; r++) {
            for (int k = 0; k < 3; k++) s[r][k] += x[r] * x[k];
            s[r][3] += x[r] * flip[i];
        }
    }
    for (int col = 0; col < 3; col++) {      // Gauss-Jordan, partial pivoting
        int piv = col;
        for (int r = col + 1; r < 3; r++)
            if (fabs(s[r][col]) > fabs(s[piv][col])) piv = r;
        if (fabs(s[piv][col]) < 1e-9) return false;
        for (int k = 0; k < 4; k++) {
            double t = s[col][k];
            s[col][k] = s[piv][k];
            s[piv][k] = t;
        }
        for (int r = 0; r < 3; r++) {
            if (r == col) continue;
            double f = s[r][col] / s[col][col];
            for (int k = col; k < 4; k++) s[r][k] -= f * s[col][k];
        }
    }
    a = float(s[0][3] / s[0][0]);
    b = float(s[1][3] / s[1][1]);
    c = float(s[2][3] / s[2][2]);
    return true;
}

// fires(codes, bits) is MATCH for one question; -1 if the board stopped
// answering (the model returned is then not fitted). The weights are -112
// to +112 steps, as the CNN's are, and the lit ones' sum is held to
// -180..+300, so every bias the search needs (-364 to +276) stays inside
// the pots' reach.
template <class Fires>
Model measure(Fires fires, const int8_t fallback[10], uint32_t seed = 0x5EED) {
    Model m = fixed(fallback);
    uint32_t s = seed ? seed : 1;
    float sum[POINTS], lit[POINTS], flip[POINTS];
    bool use[POINTS];
    int n = 0;
    for (int count = 1; count <= 9; count++)
        for (int p = 0; p < PROGRAMS; p++) {
            uint16_t bits = 0;
            while (__builtin_popcount(bits) < count) bits |= uint16_t(1u << (xorshift(s) % 9));
            int weight[9], total, size;
            do {
                total = size = 0;
                for (int i = 0; i < 9; i++) {
                    int units = int(xorshift(s) % 15) - 7;             // -7..7, as the CNN's
                    if (bits >> i & 1 && units == 0) units = 1;
                    weight[i] = 16 * units;
                    if (bits >> i & 1) {
                        total += weight[i];
                        size += weight[i] < 0 ? -weight[i] : weight[i];
                    }
                }
            } while (total < -180 || total > 300);
            // as high as the pots reach for this program: bias = z - total
            int top = BIAS_MAX + total < HI ? BIAS_MAX + total : HI;
            int lo = LO, hi = top;
            while (hi - lo > 1) {
                int mid = (lo + hi) / 2;
                uint16_t codes[12];
                neuron::build(weight, mid - total, codes);
                int ans = fires(codes, bits);
                m.asked++;
                if (ans < 0) return m;
                if (ans) hi = mid;
                else lo = mid;
            }
            sum[n] = float(size);
            lit[n] = float(count);
            flip[n] = float(hi);
            use[n] = hi > LO + 1 && hi < top;                      // not at the search's ends
            n++;
        }
    float a, b, c;
    if (!fit(sum, lit, flip, use, n, a, b, c)) return m;
    // Once: drop the points over 3 x the median absolute residual, refit.
    float dev[POINTS], sorted[POINTS];
    int k = 0;
    for (int i = 0; i < n; i++) {
        dev[i] = fabsf(flip[i] - (a * sum[i] + b * lit[i] + c));
        if (use[i]) sorted[k++] = dev[i];
    }
    for (int i = 1; i < k; i++)
        for (int j = i; j > 0 && sorted[j] < sorted[j - 1]; j--) {
            float t = sorted[j];
            sorted[j] = sorted[j - 1];
            sorted[j - 1] = t;
        }
    float limit = 4 * (k ? sorted[k / 2] : 0) + 2;
    for (int i = 0; i < n; i++) use[i] = use[i] && dev[i] <= limit;
    if (!fit(sum, lit, flip, use, n, a, b, c)) return m;
    double rss = 0;
    m.kept = 0;
    for (int i = 0; i < n; i++)
        if (use[i]) {
            double r = flip[i] - (a * sum[i] + b * lit[i] + c);
            rss += r * r;
            m.kept++;
        }
    m.a = a, m.b = b, m.c = c;
    m.spread = float(sqrt(rss / (m.kept ? m.kept : 1)));
    m.fitted = true;
    return m;
}

}  // namespace drift

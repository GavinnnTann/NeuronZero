// flappy.h - Flappy Bird on the CYD's 240 x 240 drawing area, with the
// relay neuron deciding every frame whether to flap.
//
// Snake asked the neuron to rank three moves; Flappy Bird asks it the
// question a single neuron is: w.x + b > 0 - flap, or wait. Every frame the
// CYD measures nine yes/no facts about the bird and the pipe ahead, puts
// them on the relays' nine inputs, and MATCH is the decision: lit, flap;
// dark, fall. The weights are a trained program (flappy_programs.h,
// written by flappy.py) on the same twelve wipers, with the digit
// programs' 8-step margin. A frame with nothing lit is a wait, so a board
// at rest never flaps.
//
// Integer physics in 1/16 px, so the CYD and `python src/flappy.py`, which
// compiles this header, play the same game frame for frame.
#pragma once
#include <stdint.h>

#include "neuron.h"

namespace flappy {

// --- the field -------------------------------------------------------------
constexpr int Q = 16;                    // sub-pixel units per pixel
constexpr int W = 240, H = 224;          // px; a 16 px floor strip below H
constexpr int BIRD_X = 64, BIRD_R = 6;   // centre column and half-size, px
constexpr int GRAVITY = 16;              // q / frame^2: 1 px / frame^2
constexpr int FLAP_V = -128;             // q / frame: a flap sets this
constexpr int MAX_FALL = 160;            // q / frame
constexpr int PIPE_W = 28;               // px
constexpr int GAP = 64;                  // opening, px
constexpr int SPACING = 120;             // pipe to pipe, px
constexpr int SPEED = 4;                 // px / frame
constexpr int GAP_MIN = 52, GAP_MAX = 172;   // where a gap's centre can be
constexpr int GAP_STEP = 88;             // most one gap moves from the last
constexpr int PIPES = 3;                 // on screen at once
constexpr int FIRST_PIPE = W + 24;       // frames of open sky at the start
constexpr int WIN = 250;                 // a game ends here, if nothing else

// xorshift32: the same pipes on the CYD and in the host simulation.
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

struct Pipe {
    int x;                               // left edge, px (may be negative)
    int gap;                             // centre of the opening, px
};

struct Game {
    int y, vy;                           // bird centre and velocity, q
    Pipe pipes[PIPES];                   // pipes[i + 1] is right of pipes[i]
    int score;                           // pipes passed
    int frames, flaps;
    bool over, won;
    Rng rng;
};

inline int nextGap(Game &g, int previous) {
    int c = previous + g.rng.below(2 * GAP_STEP + 1) - GAP_STEP;
    return c < GAP_MIN ? GAP_MIN : c > GAP_MAX ? GAP_MAX : c;
}

inline void reset(Game &g, uint32_t seed) {
    g.y = (H / 2) * Q;
    g.vy = 0;
    g.score = g.frames = g.flaps = 0;
    g.over = g.won = false;
    g.rng.s = seed ? seed : 1;
    int gap = (GAP_MIN + GAP_MAX) / 2;
    for (int i = 0; i < PIPES; i++) {
        gap = nextGap(g, gap);
        g.pipes[i] = {FIRST_PIPE + i * SPACING, gap};
    }
}

// Does the bird, centred at y (q), touch pipe p or the floor?
inline bool hits(const Pipe &p, int y) {
    if (p.x >= BIRD_X + BIRD_R || p.x + PIPE_W <= BIRD_X - BIRD_R) return false;
    return y - BIRD_R * Q < (p.gap - GAP / 2) * Q
           || y + BIRD_R * Q > (p.gap + GAP / 2) * Q;
}

// One frame: flap or fall, the pipes move on, and the game may end.
inline void step(Game &g, bool flap) {
    if (g.over) return;
    g.frames++;
    if (flap) {
        g.vy = FLAP_V;
        g.flaps++;
    } else {
        g.vy = g.vy + GRAVITY > MAX_FALL ? MAX_FALL : g.vy + GRAVITY;
    }
    g.y += g.vy;
    if (g.y < BIRD_R * Q) {              // the sky is a ceiling, not a wall
        g.y = BIRD_R * Q;
        g.vy = 0;
    }
    for (int i = 0; i < PIPES; i++) {
        Pipe &p = g.pipes[i];
        bool ahead = p.x + PIPE_W >= BIRD_X - BIRD_R;
        p.x -= SPEED;
        if (ahead && p.x + PIPE_W < BIRD_X - BIRD_R) g.score++;
    }
    if (g.pipes[0].x + PIPE_W < 0) {     // off screen: recycle to the right
        Pipe last = g.pipes[PIPES - 1];
        for (int i = 0; i + 1 < PIPES; i++) g.pipes[i] = g.pipes[i + 1];
        g.pipes[PIPES - 1] = {last.x + SPACING, nextGap(g, last.gap)};
    }
    if (g.y + BIRD_R * Q >= H * Q) g.over = true;
    for (int i = 0; i < PIPES; i++)
        if (hits(g.pipes[i], g.y)) g.over = true;
    if (!g.over && g.score >= WIN) g.over = g.won = true;
}

// The pipe the bird has to get through next: the first it has not passed.
inline const Pipe &target(const Game &g) {
    for (int i = 0; i < PIPES; i++)
        if (g.pipes[i].x + PIPE_W >= BIRD_X - BIRD_R) return g.pipes[i];
    return g.pipes[PIPES - 1];
}

// ---------------------------------------------------------------------------
// The nine facts
// ---------------------------------------------------------------------------
//
// Laid out as the 3x3 pixels are:
//
//              0             1             2
//   row 0    LOW -8        LOW 4         LOW 12       how far below the gap's
//   row 1    LOW 20        LOW 28        SINKING      centre, as a thermometer;
//   row 2    HIT_TOP       HIT_BOTTOM    CLOSE        falling faster than
//                                                     2 px / frame; the pipe
//
// LOW n: the bird's centre is more than n px below the centre of the gap
// it has to get through next (LOW -8: no more than 8 px above it).
// HIT_TOP: a flap now would take its top past the pipe's upper lip within
// four frames; HIT_BOTTOM: four frames of falling would take its bottom past
// the lower lip, or into the floor - counted only in a frame when the pipe,
// moving on, is level with the bird. CLOSE: the pipe's mouth is within 40 px.
//
// A single neuron can only flap at a line its inputs draw, so five of the
// nine bits are depth: flappy.py's feature study scored this layout against
// others - three depths and three speeds, and the two proposed sets - and
// this is the one that reaches 250 pipes in 996 games of 1,000.

// Prefixed: Arduino already defines LOW and RISING as macros.
enum Input : uint8_t {
    IN_LOW_M8, IN_LOW_4, IN_LOW_12,
    IN_LOW_20, IN_LOW_28, IN_SINKING,
    IN_HIT_TOP, IN_HIT_BOTTOM, IN_CLOSE,
};
constexpr int INPUTS = 9;

// Where the bird will be after `frames` frames of not flapping, q.
inline int coast(int y, int vy, int frames) {
    for (int k = 0; k < frames; k++) {
        vy = vy + GRAVITY > MAX_FALL ? MAX_FALL : vy + GRAVITY;
        y += vy;
    }
    return y;
}

// The thresholds: px below the gap centre, q / frame, px to the pipe.
constexpr int LOW_PX[5] = {-8, 4, 12, 20, 28};
constexpr int SINKING_V = 2 * Q;
constexpr int CLOSE_PX = 40;
constexpr int LOOK = 4;                  // frames HIT_TOP and HIT_BOTTOM look ahead

// Over the next LOOK frames - flapping now, or not - does the bird's top
// pass the upper lip, or its bottom the lower lip or the floor, in a frame
// where the pipe, moving on, is level with it?
inline bool touches(const Pipe &p, int y, int vy, bool flap, bool upper) {
    for (int k = 1; k <= LOOK; k++) {
        vy = flap && k == 1 ? FLAP_V : vy + GRAVITY > MAX_FALL ? MAX_FALL : vy + GRAVITY;
        y += vy;
        int x = p.x - k * SPEED;
        bool level = x < BIRD_X + BIRD_R && x + PIPE_W > BIRD_X - BIRD_R;
        if (upper && level && y - BIRD_R * Q < (p.gap - GAP / 2) * Q) return true;
        if (!upper && ((level && y + BIRD_R * Q > (p.gap + GAP / 2) * Q)
                       || y + BIRD_R * Q >= H * Q)) return true;
    }
    return false;
}

inline uint16_t sense(const Game &g) {
    const Pipe &p = target(g);
    int dy = g.y - p.gap * Q;            // + is below the centre
    int dx = p.x - (BIRD_X + BIRD_R);    // px to the pipe's mouth; < 0 inside
    uint16_t bits = 0;
    for (int i = 0; i < 5; i++)
        if (dy > LOW_PX[i] * Q) bits |= 1u << (IN_LOW_M8 + i);
    if (g.vy > SINKING_V) bits |= 1u << IN_SINKING;
    if (touches(p, g.y, g.vy, true, true)) bits |= 1u << IN_HIT_TOP;
    if (touches(p, g.y, g.vy, false, false)) bits |= 1u << IN_HIT_BOTTOM;
    if (dx < CLOSE_PX) bits |= 1u << IN_CLOSE;
    return bits;
}

// The board's answer, from its twelve wiper codes: MATCH is a flap.
inline bool flaps(const uint16_t codes[12], uint16_t bits) {
    return neuron::nodeSteps(codes, bits) > 0;
}

}  // namespace flappy

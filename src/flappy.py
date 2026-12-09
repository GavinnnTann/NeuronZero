"""
flappy.py
=========

Flappy Bird with the relay neuron deciding every frame: the CYD's
``cyd/include/flappy.h``, trained, checked and played on the PC.

Snake asked the neuron to rank moves; Flappy Bird asks it the one question
a single neuron is - ``w.x + b > 0`` - flap, or wait. Every frame the CYD
measures nine yes/no facts about the bird and the pipe ahead and puts them
on the relays' nine inputs; MATCH is the decision. The weights are a
*trained* program on the twelve wipers, through the digit programs' flow:

    game states  ->  a reference policy labels them flap / wait
                 ->  one neuron trained on the 512-pattern counts
                 ->  weights on the 16-step grid, bias an odd multiple of 8
                 ->  twelve wiper codes, every input 8 steps from the threshold

The reference policy (the *teacher*) is a flap-below-a-line rule with a
lookahead search behind it that overrides any flap or wait that would crash
within 32 frames. Training runs DAgger: the neuron plays, the teacher labels
the frames the neuron actually reached, and the neuron is retrained on
everything so far - so it learns to recover from its own mistakes, not just
to copy the teacher's clean flights. The last step scores quantised
candidates in closed-loop play and keeps the best per profile, because the
game, not label accuracy, is what counts.

Three profiles, each a different weight set on the same relays, taught by
teachers that look ahead differently. Nine bits allow only a few distinct
ways to fly, and each profile is one of them, with its price measured:

* **SAFE**  - flaps a frame ahead: the most games won
* **CALM**  - the human-like one: looks two frames ahead and flaps least,
  and loses more games for it
* **EAGER** - the aggressive one: flaps on the spot, with no look-ahead,
  about 9% more often

The module is also ``flappy.h`` in Python, frame for frame, for the app's
Flappy tab, and ``--check-py`` holds the two to each other.

Usage::

    python src/flappy.py             # the checks, and 1,000 seeded games per profile
    python src/flappy.py --train     # retrain the profiles; rewrites the programs
    python src/flappy.py --study     # five ways to fill the nine inputs, compared
    python src/flappy.py --check-py  # the Python twin against flappy.h
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent      # the repository; this file is in src/
INCLUDE = ROOT / "cyd" / "include"
PROGRAMS_JSON = ROOT / "models" / "flappy_programs.json"
PROGRAMS_HEADER = INCLUDE / "flappy_programs.h"

# ---------------------------------------------------------------------------
# flappy.h in Python, frame for frame
# ---------------------------------------------------------------------------

Q = 16
W, H = 240, 224
BIRD_X, BIRD_R = 64, 6
GRAVITY, FLAP_V, MAX_FALL = 16, -128, 160
PIPE_W, GAP, SPACING, SPEED = 28, 64, 120, 4
GAP_MIN, GAP_MAX, GAP_STEP = 52, 172, 88
PIPES = 3
FIRST_PIPE = W + 24
WIN = 250

LOW_PX = (-8, 4, 12, 20, 28)
SINKING_V = 2 * Q
CLOSE_PX = 40
LOOK = 4

#: The nine inputs, in the 3x3 pixels' reading order.
INPUT_NAMES = ("LOW -8", "LOW 4", "LOW 12", "LOW 20", "LOW 28", "SINKING",
               "HIT TOP", "HIT BOT", "CLOSE")

_MASK = 0xFFFFFFFF


class Rng:
    """xorshift32: the same pipes on the CYD and here."""

    def __init__(self, seed: int) -> None:
        self.s = seed & _MASK

    def next(self) -> int:
        s = self.s
        s ^= (s << 13) & _MASK
        s ^= s >> 17
        s ^= (s << 5) & _MASK
        self.s = s
        return s

    def below(self, n: int) -> int:
        return self.next() % n


@dataclass
class Pipe:
    x: int                               # left edge, px
    gap: int                             # centre of the opening, px


@dataclass
class Game:
    y: int = (H // 2) * Q                # bird centre, q
    vy: int = 0                          # q / frame
    pipes: list[Pipe] = field(default_factory=list)
    score: int = 0
    frames: int = 0
    flaps: int = 0
    over: bool = False
    won: bool = False
    rng: Rng = field(default_factory=lambda: Rng(1))


def _next_gap(g: Game, previous: int) -> int:
    c = previous + g.rng.below(2 * GAP_STEP + 1) - GAP_STEP
    return GAP_MIN if c < GAP_MIN else GAP_MAX if c > GAP_MAX else c


def reset(seed: int) -> Game:
    g = Game(rng=Rng((seed & _MASK) or 1))
    gap = (GAP_MIN + GAP_MAX) // 2
    for i in range(PIPES):
        gap = _next_gap(g, gap)
        g.pipes.append(Pipe(FIRST_PIPE + i * SPACING, gap))
    return g


def hits(p: Pipe, y: int) -> bool:
    """Does the bird, centred at *y* (q), touch pipe *p*?"""
    if p.x >= BIRD_X + BIRD_R or p.x + PIPE_W <= BIRD_X - BIRD_R:
        return False
    return (y - BIRD_R * Q < (p.gap - GAP // 2) * Q
            or y + BIRD_R * Q > (p.gap + GAP // 2) * Q)


def step(g: Game, flap: bool) -> None:
    """One frame: flap or fall, the pipes move on, and the game may end."""
    if g.over:
        return
    g.frames += 1
    if flap:
        g.vy = FLAP_V
        g.flaps += 1
    else:
        g.vy = min(g.vy + GRAVITY, MAX_FALL)
    g.y += g.vy
    if g.y < BIRD_R * Q:
        g.y, g.vy = BIRD_R * Q, 0
    for p in g.pipes:
        ahead = p.x + PIPE_W >= BIRD_X - BIRD_R
        p.x -= SPEED
        if ahead and p.x + PIPE_W < BIRD_X - BIRD_R:
            g.score += 1
    if g.pipes[0].x + PIPE_W < 0:
        last = g.pipes[-1]
        g.pipes = g.pipes[1:] + [Pipe(last.x + SPACING, _next_gap(g, last.gap))]
    if g.y + BIRD_R * Q >= H * Q:
        g.over = True
    if any(hits(p, g.y) for p in g.pipes):
        g.over = True
    if not g.over and g.score >= WIN:
        g.over = g.won = True


def target(g: Game) -> Pipe:
    """The pipe the bird has to get through next."""
    for p in g.pipes:
        if p.x + PIPE_W >= BIRD_X - BIRD_R:
            return p
    return g.pipes[-1]


def touches(p: Pipe, y: int, vy: int, flap: bool, upper: bool) -> bool:
    """Over the next LOOK frames - flapping now, or not - does the bird pass
    the upper lip, or the lower lip or the floor, while the pipe is level?"""
    for k in range(1, LOOK + 1):
        vy = FLAP_V if flap and k == 1 else min(vy + GRAVITY, MAX_FALL)
        y += vy
        x = p.x - k * SPEED
        level = x < BIRD_X + BIRD_R and x + PIPE_W > BIRD_X - BIRD_R
        if upper and level and y - BIRD_R * Q < (p.gap - GAP // 2) * Q:
            return True
        if not upper and ((level and y + BIRD_R * Q > (p.gap + GAP // 2) * Q)
                          or y + BIRD_R * Q >= H * Q):
            return True
    return False


def sense(g: Game) -> int:
    """The nine inputs, bit i = P(i)."""
    p = target(g)
    dy = g.y - p.gap * Q
    dx = p.x - (BIRD_X + BIRD_R)
    on = [dy > n * Q for n in LOW_PX] + [
        g.vy > SINKING_V,
        touches(p, g.y, g.vy, True, True),
        touches(p, g.y, g.vy, False, False),
        dx < CLOSE_PX]
    return sum(1 << i for i, b in enumerate(on) if b)


def bit_list(bits: int) -> list[int]:
    return [bits >> i & 1 for i in range(9)]


# ---------------------------------------------------------------------------
# Programs
# ---------------------------------------------------------------------------

#: Weights on the grid digits.py uses, and a bias half a grid off it, so no
#: input can come within 8 steps of the threshold.
GRID = 16
#: Largest weight code: wipers stay within 32-224, where the pots are most
#: linear - the snake programs' rule.
TOP = 96


@dataclass(frozen=True)
class Profile:
    name: str
    blurb: str
    look: int                            # the teacher's anticipation, frames
    offset: int                          # its flap line, px below the centre
    #: What the closed-loop pick keeps: the most pipes, or the fewest flaps
    #: among candidates within 10% of the best.
    objective: str = "pipes"


PROFILES = (
    Profile("SAFE", "flaps a frame ahead: most wins", 1, 22),
    Profile("CALM", "two frames ahead: fewest flaps", 2, 26, "flaps"),
    Profile("EAGER", "flaps on the spot: 9% more", 0, 20),
)


@dataclass
class Program:
    """One profile's neuron: trained, on the pots, and how it played."""

    profile: str
    trained: list[float]                 # w0..w8, b as trained
    codes: list[int]                     # signed steps: w0..w8
    bias: int                            # signed steps, an odd multiple of 8
    stats: dict                          # closed-loop play, 1,000 games

    @property
    def pots(self):
        from digits import PotProgram, split_bias
        return PotProgram(tuple(self.codes), split_bias(self.bias), 1.0)

    def registers(self) -> list[int]:
        return self.pots.registers()

    def node(self, bits: int) -> int:
        """The summing node in steps - the neuron's z."""
        return self.bias + sum(c for i, c in enumerate(self.codes) if bits >> i & 1)

    def flaps(self, bits: int) -> bool:
        return self.node(bits) > 0


def load_programs(path: Path = PROGRAMS_JSON) -> list[Program]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Program(**p) for p in data["programs"]]


def save_programs(programs: list[Program], path: Path = PROGRAMS_JSON) -> None:
    path.write_text(json.dumps({
        "source": "flappy.py --train: DAgger on the teacher, closed-loop "
                  "quantisation; the neuron flaps when the node is above zero",
        "inputs": list(INPUT_NAMES),
        "programs": [p.__dict__ for p in programs],
    }, indent=2) + "\n", encoding="utf-8")


def programs_header(programs: list[Program]) -> str:
    lines = [
        "// flappy_programs.h - generated by flappy.py --train from",
        "// flappy_programs.json. Do not edit: retrain with flappy.py.",
        "//",
        "// Each profile's twelve wiper registers, W1-W9 then BC, BM, BF",
        "// (0-256, 128 = zero), for the nine inputs of flappy.h's sense().",
        "// MATCH lit is a flap. Every input clears the threshold by 8 steps,",
        "// and a frame with nothing lit is a wait.",
        "#pragma once",
        "#include <stdint.h>",
        "",
        f"constexpr int FLAPPY_PROFILES = {len(programs)};",
        "static const char *const FLAPPY_NAMES[FLAPPY_PROFILES] = {"
        + ", ".join(f'"{p.profile}"' for p in programs) + "};",
        "static const uint16_t FLAPPY_PROGRAMS[FLAPPY_PROFILES][12] = {",
    ]
    for p in programs:
        lines.append("    {" + ", ".join(f"{r:3d}" for r in p.registers())
                     + f"}},   // {p.profile}")
    lines += ["};", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# flappy.h itself, compiled: the teacher, data, closed-loop play
# ---------------------------------------------------------------------------

_HARNESS = r"""
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <unordered_set>
#include <vector>
#include "flappy.h"
using namespace flappy;

// ---- the four feature sets of the study; 0 is flappy.h's own ------------
// The lip checks of flappy.h's touches(), over any number of frames.
static bool lip(const Game &g, const Pipe &p, int look, bool flap, bool upper) {
    int y = g.y, vy = g.vy;
    for (int k = 1; k <= look; k++) {
        vy = flap && k == 1 ? FLAP_V : std::min(vy + GRAVITY, MAX_FALL);
        y += vy;
        int x = p.x - k * SPEED;
        bool level = x < BIRD_X + BIRD_R && x + PIPE_W > BIRD_X - BIRD_R;
        if (upper && level && y - BIRD_R * Q < (p.gap - GAP / 2) * Q) return true;
        if (!upper && ((level && y + BIRD_R * Q > (p.gap + GAP / 2) * Q) || y + BIRD_R * Q >= H * Q))
            return true;
    }
    return false;
}
static bool blockedUp(const Game &g, const Pipe &p, int look) { return lip(g, p, look, true, true); }
static bool blockedDn(const Game &g, const Pipe &p, int look) { return lip(g, p, look, false, false); }
static uint16_t features(int set, const Game &g) {
    if (set == 0) return sense(g);
    const Pipe &p = target(g);
    int dy = g.y - p.gap * Q, dx = p.x - (BIRD_X + BIRD_R);
    uint16_t b = 0;
    auto s = [&](int i, bool on) { if (on) b |= 1u << i; };
    if (set == 1) {        // geometry, velocity, distance, risk
        s(0, dy < -8 * Q); s(1, dy > 8 * Q);
        s(2, g.y - BIRD_R * Q > (p.gap - GAP / 2) * Q && g.y + BIRD_R * Q < (p.gap + GAP / 2) * Q);
        s(3, g.vy < 0); s(4, g.vy > 6 * Q); s(5, std::abs(g.vy) <= 2 * Q);
        s(6, dx < 16); s(7, dx < 60); s(8, blockedDn(g, p, 3));
    } else if (set == 2) { // SAFE / CENTERED / PIPE / MOTION / IMMINENT
        s(0, !blockedUp(g, p, 4)); s(1, !blockedDn(g, p, 4));
        s(2, dy >= -16 * Q && dy < 0); s(3, dy >= 0 && dy <= 16 * Q);
        s(4, dx < 40); s(5, dx > 100); s(6, g.vy < 0); s(7, g.vy > 2 * Q);
        s(8, blockedDn(g, p, 2));
    } else if (set == 3 || set == 4) { // three depths, three speeds, the pipe
        int d = set == 3 ? 6 : 12;
        s(0, dy > d * Q); s(1, dy > (d + 8) * Q); s(2, dy > (d + 16) * Q);
        s(3, g.vy < -3 * Q); s(4, g.vy > 2 * Q); s(5, g.vy > 6 * Q);
        s(6, dx < 32); s(7, blockedUp(g, p, 4)); s(8, blockedDn(g, p, 4));
    }
    return b;
}

// ---- the teacher: a flap line, and a search that vetoes crashes ----------
static const int DEPTH = 32;
struct Search {
    std::unordered_set<uint64_t> dead;
    bool alive(const Game &g, int depth) {
        if (g.over) return g.won;
        if (depth == 0) return true;
        uint64_t key = (uint64_t(depth) << 40) ^ (uint64_t(uint32_t(g.y)) << 12)
                       ^ uint64_t(uint32_t(g.vy + 1024));
        if (dead.count(key)) return false;
        for (int a = 0; a < 2; a++) {
            Game n = g;
            step(n, a == 1);
            if (alive(n, depth - 1)) return true;
        }
        dead.insert(key);
        return false;
    }
};
static bool survives(const Game &g, bool flap) {
    Search s;
    Game n = g;
    step(n, flap);
    return s.alive(n, DEPTH - 1);
}
struct Teacher { int look, offset; };
static bool teach(const Game &g, const Teacher &t) {
    const Pipe &p = target(g);
    bool want = coast(g.y, g.vy, t.look) > (p.gap + t.offset) * Q;
    bool sw = survives(g, false), sf = survives(g, true);
    if (want && !sf && sw) want = false;
    if (!want && !sw && sf) want = true;
    return want;
}

// ---- play -------------------------------------------------------------------
struct Neuron { double w[9], b; };
static bool decide(const Neuron &n, uint16_t bits) {
    double z = n.b;
    for (int i = 0; i < 9; i++) if (bits >> i & 1) z += n.w[i];
    return z > 0;
}
struct Stats {
    long score = 0, frames = 0, flaps = 0, wins = 0, games = 0, shaves = 0, inside = 0;
    double offset = 0, clearance = 0; long crossings = 0;
    std::vector<int> scores;
};
static void play(int set, const Neuron *n, const Teacher *t, int games, uint32_t seed,
                 int cap, Stats &st, long (*counts)[2], const Teacher *label) {
    for (int k = 0; k < games; k++) {
        Game g;
        reset(g, seed + 7919u * uint32_t(k + 1));
        while (!g.over && g.score < cap) {
            uint16_t bits = features(set, g);
            bool act = n ? decide(*n, bits) : teach(g, *t);
            if (counts) counts[bits][teach(g, *label) ? 1 : 0]++;
            int before = g.score, gap = target(g).gap;
            step(g, act);
            if (g.score > before) { st.offset += double(g.y) / Q - gap; st.crossings++; }
            for (int i = 0; i < PIPES && !g.over; i++) {
                const Pipe &q = g.pipes[i];
                if (q.x >= BIRD_X + BIRD_R || q.x + PIPE_W <= BIRD_X - BIRD_R) continue;
                int c = std::min(g.y - BIRD_R * Q - (q.gap - GAP / 2) * Q,
                                 (q.gap + GAP / 2) * Q - g.y - BIRD_R * Q);
                st.clearance += double(c) / Q; st.inside++;
                if (c < 3 * Q) st.shaves++;
            }
        }
        st.score += g.score; st.frames += g.frames; st.flaps += g.flaps;
        st.wins += g.won || g.score >= cap; st.games++;
        st.scores.push_back(g.score);
    }
}
static void report(const Stats &st) {
    std::vector<int> s = st.scores;
    std::sort(s.begin(), s.end());
    std::printf("stats %.3f %d %ld %.4f %.3f %ld %.3f %.5f\n", double(st.score) / st.games,
                s[s.size() / 2], st.wins, st.score ? double(st.flaps) / st.score : 0.0,
                st.crossings ? st.offset / st.crossings : 0.0, st.frames,
                st.inside ? st.clearance / st.inside : 0.0,
                st.inside ? double(st.shaves) / st.inside : 0.0);
}
static bool readNeuron(Neuron &n) {
    for (int i = 0; i < 9; i++) if (std::scanf("%lf", &n.w[i]) != 1) return false;
    return std::scanf("%lf", &n.b) == 1;
}

int main(int argc, char **argv) {
    std::string cmd = argv[1];
    if (cmd == "collect") {                      // collect SET GAMES SEED CAP LOOK OFFSET [<neuron]
        int set = atoi(argv[2]), games = atoi(argv[3]), cap = atoi(argv[5]);
        uint32_t seed = uint32_t(atoi(argv[4]));
        Teacher t{atoi(argv[6]), atoi(argv[7])};
        static long counts[512][2];
        std::memset(counts, 0, sizeof counts);
        Stats st;
        Neuron n;
        if (argc > 8 && readNeuron(n)) play(set, &n, nullptr, games, seed, cap, st, counts, &t);
        else play(set, nullptr, &t, games, seed, cap, st, counts, &t);
        for (int i = 0; i < 512; i++) std::printf("%ld %ld\n", counts[i][0], counts[i][1]);
        report(st);
    } else if (cmd == "eval") {                  // eval SET GAMES SEED CAP < neurons
        int set = atoi(argv[2]), games = atoi(argv[3]), cap = atoi(argv[5]);
        uint32_t seed = uint32_t(atoi(argv[4]));
        Neuron n;
        while (readNeuron(n)) {
            Stats st;
            play(set, &n, nullptr, games, seed, cap, st, nullptr, nullptr);
            report(st);
            std::fflush(stdout);
        }
    } else if (cmd == "teacher") {               // teacher GAMES SEED CAP LOOK OFFSET
        int games = atoi(argv[2]), cap = atoi(argv[4]);
        uint32_t seed = uint32_t(atoi(argv[3]));
        Teacher t{atoi(argv[5]), atoi(argv[6])};
        Stats st;
        play(0, nullptr, &t, games, seed, cap, st, nullptr, nullptr);
        report(st);
    } else if (cmd == "nodes") {                 // nodes < registers: z for all 512 inputs
        uint16_t codes[12];
        while (true) {
            for (int i = 0; i < 12; i++) {
                unsigned v;
                if (std::scanf("%u", &v) != 1) return 0;
                codes[i] = uint16_t(v);
            }
            for (int bits = 0; bits < 512; bits++)
                std::printf("%d%c", neuron::nodeSteps(codes, uint16_t(bits)), bits == 511 ? '\n' : ' ');
            std::printf("flaps");
            for (int bits = 0; bits < 512; bits++) std::printf("%c", flaps(codes, uint16_t(bits)) ? '1' : '0');
            std::printf("\n");
        }
    } else if (cmd == "trace") {                 // trace GAMES SEED < neuron: per-game fingerprints
        int games = atoi(argv[2]);
        uint32_t seed = uint32_t(atoi(argv[3]));
        Neuron n;
        readNeuron(n);
        for (int k = 0; k < games; k++) {
            Game g;
            reset(g, seed + 7919u * uint32_t(k + 1));
            uint32_t hash = 2166136261u;
            while (!g.over) {
                uint16_t bits = sense(g);
                hash = (hash ^ bits) * 16777619u;
                hash = (hash ^ uint32_t(g.y)) * 16777619u;
                step(g, decide(n, bits));
            }
            std::printf("trace %d %d %d %d %u\n", k, g.score, g.frames, g.flaps, hash);
        }
    }
    return 0;
}
"""


class Harness:
    """flappy.h and the harness above, compiled once per session."""

    def __init__(self, compiler: str = "g++") -> None:
        self._tmp = tempfile.TemporaryDirectory()
        src = Path(self._tmp.name) / "flappy_harness.cpp"
        self.exe = Path(self._tmp.name) / ("flappy_harness.exe"
                                           if sys.platform == "win32" else "flappy_harness")
        src.write_text(_HARNESS, encoding="utf-8")
        subprocess.run([compiler, "-std=c++17", "-O2", "-Wall", "-I", str(INCLUDE),
                        str(src), "-o", str(self.exe)], check=True)

    def run(self, *args, stdin: str = "") -> list[str]:
        return subprocess.run([str(self.exe), *map(str, args)], input=stdin,
                              capture_output=True, text=True,
                              check=True).stdout.splitlines()

    @staticmethod
    def _neurons(neurons) -> str:
        return "\n".join(" ".join(f"{v:.6f}" for v in n) for n in neurons) + "\n"

    def collect(self, set_: int, games: int, seed: int, cap: int, teacher: Profile,
                neuron=None) -> tuple[np.ndarray, dict]:
        args = ["collect", set_, games, seed, cap, teacher.look, teacher.offset]
        if neuron is not None:
            args.append("neuron")
        lines = self.run(*args, stdin=self._neurons([neuron]) if neuron is not None else "")
        counts = np.array([[int(v) for v in line.split()] for line in lines[:512]])
        return counts, _stats(lines[512])

    def evaluate(self, set_: int, neurons, games: int, seed: int, cap: int = WIN
                 ) -> list[dict]:
        return [_stats(line) for line in
                self.run("eval", set_, games, seed, cap, stdin=self._neurons(neurons))]

    def teacher(self, profile: Profile, games: int, seed: int, cap: int = WIN) -> dict:
        return _stats(self.run("teacher", games, seed, cap, profile.look,
                               profile.offset)[0])


def _stats(line: str) -> dict:
    _tag, mean, median, wins, fpp, offset, frames, clearance, shaves = line.split()
    return {"mean": float(mean), "median": int(median), "wins": int(wins),
            "flaps_per_pipe": float(fpp), "offset_px": float(offset),
            "frames": int(frames), "clearance_px": float(clearance),
            "shaves": float(shaves)}


# ---------------------------------------------------------------------------
# Training
# ---------------------------------------------------------------------------

def train_counts(counts: np.ndarray, *, epochs: int = 2500, seed: int = 3) -> np.ndarray:
    """One neuron on the 512-pattern flap / wait counts, as digits.py trains.

    Each frame weighs the same - flaps and waits in the proportion the game
    produces them, since a missed wait crashes as surely as a missed flap.
    The bias is held below zero, so a frame with nothing lit is a wait and a
    board at rest never flaps.
    """
    import torch

    from model import RelayNeuron

    torch.manual_seed(seed)
    x = torch.tensor([[(n >> i) & 1 for i in range(9)] for n in range(512)],
                     dtype=torch.float32)       # row n: bit i is P(i)
    wait = torch.tensor(counts[:, 0], dtype=torch.float32)
    flap = torch.tensor(counts[:, 1], dtype=torch.float32)
    total = wait.sum() + flap.sum()
    wait, flap = wait / total, flap / total
    neuron = RelayNeuron()
    optimiser = torch.optim.Adam(neuron.parameters(), lr=0.05)
    for _ in range(epochs):
        optimiser.zero_grad()
        z = neuron(x)
        loss = ((flap * torch.nn.functional.softplus(-z)).sum()
                + (wait * torch.nn.functional.softplus(z)).sum())
        (loss + 1e-4 * neuron.linear.weight.pow(2).sum()).backward()
        optimiser.step()
        with torch.no_grad():
            neuron.linear.bias.clamp_(max=-0.5)
    return np.concatenate([neuron.weights, [neuron.bias]])


def dagger(h: Harness, set_: int, teacher: Profile, *, rounds: int = 6,
           games: int = 150, cap: int = 60, log=print) -> tuple[np.ndarray, np.ndarray]:
    """Train on the teacher's flights, then on the neuron's own, labelled."""
    counts, _ = h.collect(set_, games, 1, cap, teacher)
    neuron = train_counts(counts)
    for r in range(rounds):
        more, stats = h.collect(set_, games, 100 + r, cap, teacher, neuron)
        counts = counts + more
        neuron = train_counts(counts)
        log(f"    round {r + 1}: the neuron flew {stats['mean']:5.1f} of {cap} pipes")
    return neuron, counts


def candidates(neuron: np.ndarray) -> list[tuple[list[int], int]]:
    """Every way to put a trained neuron on the pots: weights scaled so the
    largest is 48-96 steps and rounded to the 16-step grid, and every bias
    that is an odd multiple of 8, negative, and within the bias channels."""
    w, b = neuron[:9], neuron[9]
    peak = float(np.abs(w).max()) or 1.0
    out = []
    for top in (96, 80, 64, 48):
        lsb = peak / top
        codes = [int(np.clip(round(v / lsb / GRID) * GRID, -TOP, TOP)) for v in w]
        centre = b / lsb
        for k in range(-12, 13):
            bias = int(round(centre / GRID) * GRID) + GRID * k - GRID // 2
            if bias < 0 and bias >= -11 * 128:
                out.append((codes, bias))
    return list({(tuple(c), b): (c, b) for c, b in out}.values())


def choose(profile: Profile, scored: list[tuple[tuple[list[int], int], dict]]):
    """Each profile's pick from the scored candidates."""
    if profile.objective == "flaps":     # the fewest flaps that still flies
        best = max(s["mean"] for _c, s in scored)
        good = [cs for cs in scored if cs[1]["mean"] >= 0.9 * best]
        return min(good, key=lambda cs: (cs[1]["flaps_per_pipe"], -cs[1]["mean"]))
    # the most pipes, then the most room between the bird and the lips
    return max(scored, key=lambda cs: (cs[1]["mean"], cs[1]["clearance_px"]))


def train_profiles(h: Harness, *, log=print) -> list[Program]:
    programs = []
    for profile in PROFILES:
        log(f"{profile.name}: teacher flaps below {profile.offset} px, looking "
            f"{profile.look} frame{'s' * (profile.look != 1)} ahead")
        neuron, _counts = dagger(h, 0, profile, log=log)
        options = candidates(neuron)
        scored = list(zip(options, h.evaluate(
            0, [list(c) + [b] for c, b in options], games=300, seed=5000)))
        (codes, bias), _ = choose(profile, scored)
        stats = h.evaluate(0, [list(codes) + [bias]], games=1000, seed=90000)[0]
        log(f"  {len(options)} quantised candidates scored; kept "
            f"{codes} bias {bias}: {stats['mean']:.1f} pipes, "
            f"{stats['wins']}/1000 to {WIN}")
        programs.append(Program(profile.name, [round(float(v), 4) for v in neuron],
                                list(codes), bias, stats))
    return programs


# ---------------------------------------------------------------------------
# Checks
# ---------------------------------------------------------------------------

def check_programs(h: Harness, programs: list[Program], log=print) -> bool:
    """Margin, wiper range, a dark blank frame, and the CYD's arithmetic
    (neuron.h, compiled) against this module's, on all 512 inputs."""
    ok = True
    lines = h.run("nodes", stdin="\n".join(" ".join(map(str, p.registers()))
                                           for p in programs) + "\n")
    for k, p in enumerate(programs):
        cpp = [int(v) for v in lines[2 * k].split()]
        cpp_flaps = lines[2 * k + 1][len("flaps"):]
        py = [p.node(bits) for bits in range(512)]
        on_pots = p.pots
        pots = [on_pots.node_steps(bit_list(bits)) for bits in range(512)]
        agree = sum(a == b == c and (a > 0) == (f == "1")
                    for a, b, c, f in zip(cpp, py, pots, cpp_flaps))
        margin = min(abs(z) for z in py)
        regs = p.registers()
        in_range = all(32 <= r <= 224 for r in regs[:9])
        blank = p.node(0) < 0
        good = agree == 512 and margin >= GRID // 2 and in_range and blank
        ok &= good
        log(f"  {p.profile:<7} registers {' '.join(f'{r:3d}' for r in regs)}  "
            f"neuron.h = python = pots on {agree}/512, margin {margin} steps, "
            f"wipers {min(regs[:9])}-{max(regs[:9])}, blank frame "
            f"{'waits' if blank else 'FLAPS'}" + ("" if good else "  - FAILED"))
    return ok


def check_twin(h: Harness, programs: list[Program], games: int = 30,
               seed: int = 424242, log=print) -> bool:
    """Play the same seeded games in flappy.h and here, frame for frame."""
    total = agree = frames = 0
    for p in programs:
        neuron = list(p.codes) + [p.bias]
        theirs = h.run("trace", games, seed, stdin=Harness._neurons([neuron]))
        for line in theirs:
            _tag, k, score, played, flaps, digest = line.split()
            g = reset(seed + 7919 * (int(k) + 1))
            hsh = 2166136261
            while not g.over:
                bits = sense(g)
                hsh = ((hsh ^ bits) * 16777619) & _MASK
                hsh = ((hsh ^ (g.y & _MASK)) * 16777619) & _MASK
                step(g, p.flaps(bits))
            mine = (g.score, g.frames, g.flaps, hsh)
            total += 1
            frames += g.frames
            agree += mine == (int(score), int(played), int(flaps), int(digest))
    log(f"python twin: {agree}/{total} games identical to flappy.h, {frames:,} "
        "frames - every frame's nine inputs and height hashed")
    return agree == total


def baselines(h: Harness, log=print) -> None:
    """What the neuron is up against: the teacher, and the best any single
    input does alone - flap exactly when it is lit."""
    singles = [[1.0 if j == i else 0.0 for j in range(9)] + [-0.5] for i in range(9)]
    played = h.evaluate(0, singles, games=1000, seed=90000)
    i = max(range(9), key=lambda k: played[k]["mean"])
    s = played[i]
    label = f"best single input: {INPUT_NAMES[i]}"
    log(f"  {label:<31} {s['mean']:6.1f}  {s['wins']:5d}   "
        f"{s['flaps_per_pipe']:5.2f}  {s['offset_px']:+6.1f}  {s['clearance_px']:5.1f}")
    s = h.teacher(PROFILES[0], games=200, seed=90000)
    log(f"  {'teacher (with search), 200 games':<31} {s['mean']:6.1f}  "
        f"{s['wins']:5d}   {s['flaps_per_pipe']:5.2f}  {s['offset_px']:+6.1f}  "
        f"{s['clearance_px']:5.1f}")


# ---------------------------------------------------------------------------
# The feature study
# ---------------------------------------------------------------------------

STUDY = (
    (1, "proposal: geometry / velocity / distance / risk"),
    (2, "proposal: SAFE / CENTERED / PIPE / MOTION"),
    (3, "3 depths (6/14/22), 3 speeds, close, 2 lips"),
    (4, "3 depths (12/20/28), 3 speeds, close, 2 lips"),
    (0, "flappy.h: 5 depths, sinking, 2 lips, close"),
)


def study(h: Harness, log=print) -> None:
    log(f"{'feature set':<50} {'float':>6} {'pots':>6} {'won':>5}   (mean of "
        f"{WIN} pipes, 300 games; teachers flapping 14 px low, and 22 px "
        "low a frame ahead)")
    for set_, label in STUDY:
        row = []
        for teacher in (Profile("", "", 0, 14), Profile("", "", 1, 22)):
            neuron, _ = dagger(h, set_, teacher, log=lambda *_a: None)
            options = candidates(neuron)
            scored = h.evaluate(set_, [neuron] + [list(c) + [b] for c, b in options],
                                games=300, seed=5000)
            best = max(scored[1:], key=lambda s: s["mean"])
            row.append((scored[0]["mean"], best["mean"], best["wins"]))
        text = "   ".join(f"{f:6.1f} {q:6.1f} {w:5d}" for f, q, w in row)
        log(f"  {label:<48} {text}")


# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--train", action="store_true",
                        help="retrain the profiles and rewrite the programs")
    parser.add_argument("--study", action="store_true",
                        help="compare five ways to fill the nine inputs")
    parser.add_argument("--check-py", action="store_true",
                        help="only the Python twin against flappy.h")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    h = Harness()
    if args.study:
        study(h)
        return 0
    if args.train:
        programs = train_profiles(h)
        save_programs(programs)
        PROGRAMS_HEADER.write_text(programs_header(programs), encoding="utf-8")
        print(f"wrote {PROGRAMS_JSON.name} and "
              f"{PROGRAMS_HEADER.relative_to(ROOT).as_posix()}")
    programs = load_programs()
    if args.check_py:
        return 0 if check_twin(h, programs) else 1

    print("programs")
    ok = check_programs(h, programs)
    print(f"\n1,000 seeded games per policy, {WIN} pipes ends a game")
    print(f"  {'policy':<31} {'mean':>6}  {'won':>5}  flaps/  offset  clear")
    print(f"  {'':<31} {'':>6}  {'':>5}   pipe      px     px")
    played = h.evaluate(0, [list(p.codes) + [p.bias] for p in programs],
                        games=1000, seed=90000)
    for p, s in zip(programs, played):
        if s != p.stats:
            ok = False
            print(f"  ({p.profile} now plays differently from what "
                  f"flappy_programs.json recorded - retrain with --train)")
        blurb = next(pr.blurb for pr in PROFILES if pr.name == p.profile)
        print(f"  {p.profile + ' - ' + blurb:<31.31} {s['mean']:6.1f}  {s['wins']:5d}   "
              f"{s['flaps_per_pipe']:5.2f}  {s['offset_px']:+6.1f}  {s['clearance_px']:5.1f}")
    baselines(h)
    print()
    ok &= check_twin(h, programs)
    print("\nPASS - the programs keep their margin, the CYD computes what the "
          "model does, and the twin plays flappy.h's game" if ok else "\nFAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

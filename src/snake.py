"""
snake.py
========

The CYD's snake agent, run on the PC: this compiles the firmware's own
``cyd/include/snake.h`` with g++ and plays it, so every number below is
what the CYD and the relay board would do.

The relay neuron chooses the snake's moves. The CYD describes each move it
could make next with three yes/no facts - SAFE (the head can still reach
the tail afterwards), GAIN (it eats, or steps along a shortest path to the
food) and TIDY (the free cells stay one region) - nine bits on the relays'
nine inputs, one row per fact and one column per move. The board then
answers "does move a beat move b?", a weighted sum of those bits against a
threshold: two such questions pick the best of three moves. See the header
comment in snake.h.

Two checks:

* **programs** - every "a beats b" program keeps the digit programs' margin
  (each sum at least 8 steps from the threshold, all 512 inputs), no wiper
  goes near the ends of its track, and the knockout picks the best move for
  every input and every set of surviving moves;
* **games** - each profile's score over many seeded games, against a snake
  that only obeys the rules (a random move that does not kill it).

The module is also ``snake.h`` in Python, move for move - the game, the
nine facts, the programs and the knockout - which the app's Snake tab
plays through the animated neuron. ``--check-py`` holds it to the header:
the same seeded games in both, compared move by move and by a hash of every
step's nine facts.

Usage::

    python src/snake.py                  # both checks, 2,000 games per profile
    python src/snake.py --games 500 --seed 7
    python src/snake.py --check-py       # the Python twin against snake.h
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, NamedTuple

ROOT = Path(__file__).resolve().parent.parent      # the repository; this file is in src/
INCLUDE = ROOT / "cyd" / "include"


# ---------------------------------------------------------------------------
# snake.h in Python, move for move
# ---------------------------------------------------------------------------

N = 8                                   # the board is N x N cells
CELLS = N * N
MOVES = FACTS = 3
UP, RIGHT, DOWN, LEFT = range(4)        # clockwise
TURN_LEFT, STRAIGHT, TURN_RIGHT = range(3)   # the columns
SAFE, GAIN, TIDY = range(3)             # the rows
MOVE_NAMES = ("L", "S", "R")
FACT_NAMES = ("SAFE", "GAIN", "TIDY")
#: The nine relay inputs, in the 3x3 pixels' reading order.
INPUT_NAMES = tuple(f"{FACT_NAMES[f]} {MOVE_NAMES[m]}"
                    for f in range(FACTS) for m in range(MOVES))

#: Moves without food before the snake chases it whatever the profile says,
#: and before a game that only loops is called off.
HUNGRY = 2 * CELLS
STALLED = 6 * CELLS

_DX = (0, 1, 0, -1)
_DY = (-1, 0, 1, 0)
_FAR = 255
_MASK = 0xFFFFFFFF

Cell = tuple[int, int]


def bit_of(fact: int, move: int) -> int:
    """Relay input P(fact * 3 + move), in the 3x3 pixels' reading order."""
    return fact * MOVES + move


def turn(d: int, move: int) -> int:
    """Where a move points: directions run clockwise, so a right turn is +1."""
    return (d + move + 3) % 4


def ahead(c: Cell, d: int) -> Cell:
    return c[0] + _DX[d], c[1] + _DY[d]


def inside(c: Cell) -> bool:
    return 0 <= c[0] < N and 0 <= c[1] < N


class Rng:
    """xorshift32: the same food on the CYD and here."""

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
class Game:
    body: list[Cell]                    # head first
    dir: int = RIGHT
    food: Cell = (-1, -1)               # (-1, -1) once the board is full
    score: int = 0                      # food eaten
    moves: int = 0
    hunger: int = 0                     # moves since the last food
    over: bool = False
    won: bool = False
    stalled: bool = False
    rng: Rng = field(default_factory=lambda: Rng(1))


def place_food(g: Game) -> None:
    k = g.rng.below(CELLS - len(g.body))
    taken = set(g.body)
    for y in range(N):
        for x in range(N):
            if (x, y) in taken:
                continue
            if k == 0:
                g.food = (x, y)
                return
            k -= 1


def reset(seed: int) -> Game:
    g = Game(body=[(3, 4), (2, 4), (1, 4)], rng=Rng((seed & _MASK) or 1))
    place_food(g)
    return g


def survives(g: Game, d: int) -> bool:
    """Does the head survive moving in *d*? The tail moves out of the way
    unless the move eats."""
    n = ahead(g.body[0], d)
    if not inside(n):
        return False
    upto = len(g.body) if n == g.food else len(g.body) - 1
    return n not in g.body[:upto]


def step(g: Game, d: int) -> bool:
    """Make the move. Returns False, and ends the game, if it kills the snake."""
    if g.over:
        return False
    if not survives(g, d):
        g.over = True
        return False
    n = ahead(g.body[0], d)
    eats = n == g.food
    keep = len(g.body) if eats else len(g.body) - 1
    g.body = [n] + g.body[:keep]
    g.dir = d
    g.moves += 1
    if not eats:
        g.hunger += 1
        if g.hunger >= STALLED:
            g.over = g.stalled = True
        return True
    g.score += 1
    g.hunger = 0
    if len(g.body) == CELLS:
        g.over = g.won = True
        g.food = (-1, -1)
    else:
        place_food(g)
    return True


@dataclass(frozen=True)
class View:
    """Which moves survive at all, and the nine relay inputs, P0-P8."""

    alive: tuple[bool, bool, bool]
    bits: int

    def fact(self, f: int, m: int) -> bool:
        return bool(self.bits >> bit_of(f, m) & 1)

    def bit_list(self) -> list[int]:
        return [self.bits >> i & 1 for i in range(FACTS * MOVES)]


def _reaches_tail(body: list[Cell]) -> bool:
    """After the move the snake is *body*: can the head reach the tail
    through free cells? Then it can always escape by following it."""
    if len(body) >= CELLS:
        return True
    blocked, seen = set(body), set()
    tail = body[-1]
    queue = deque([body[0]])
    while queue:
        p = queue.popleft()
        for d in range(4):
            q = ahead(p, d)
            if not inside(q):
                continue
            if q == tail:
                return True
            if q in blocked or q in seen:
                continue
            seen.add(q)
            queue.append(q)
    return False


def _one_region(body: list[Cell]) -> bool:
    """Are the free cells one 4-connected region? The tail counts as free:
    it moves on the next step."""
    blocked = set(body[:-1])
    free = CELLS - (len(body) - 1)
    start = next((x, y) for y in range(N) for x in range(N)
                 if (x, y) not in blocked)
    seen, queue, reached = {start}, deque([start]), 0
    while queue:
        p = queue.popleft()
        reached += 1
        for d in range(4):
            q = ahead(p, d)
            if inside(q) and q not in blocked and q not in seen:
                seen.add(q)
                queue.append(q)
    return reached == free


def look(g: Game) -> View:
    """The relay inputs for the next move, and which moves survive at all."""
    if g.over:
        return View((False, False, False), 0)
    # Steps from every cell to the food through cells the snake leaves free
    # (the tail moves on). A move gains if it lands one step nearer than the
    # head's own distance - the first step of some shortest path.
    moving = set(g.body[:-1])
    dist = {g.food: 0}
    queue = deque([g.food])
    while queue:
        p = queue.popleft()
        for d in range(4):
            q = ahead(p, d)
            if inside(q) and q not in dist and q not in moving:
                dist[q] = dist[p] + 1
                queue.append(q)
    head = g.body[0]
    head_dist = _FAR
    for d in range(4):
        q = ahead(head, d)
        if inside(q) and dist.get(q, _FAR) + 1 < head_dist:
            head_dist = dist.get(q, _FAR) + 1

    alive, bits = [], 0
    for m in range(MOVES):
        d = turn(g.dir, m)
        alive.append(survives(g, d))
        if not alive[-1]:
            continue
        n = ahead(head, d)
        size = len(g.body) + 1 if n == g.food else len(g.body)
        after = [n] + g.body[:size - 1]
        if _reaches_tail(after):
            bits |= 1 << bit_of(SAFE, m)
        if head_dist < _FAR and dist.get(n, _FAR) + 1 == head_dist:
            bits |= 1 << bit_of(GAIN, m)
        if _one_region(after):
            bits |= 1 << bit_of(TIDY, m)
    return View((alive[0], alive[1], alive[2]), bits)


class Profile(NamedTuple):
    """How much each fact is worth, in wiper steps: a strict priority order."""

    name: str
    weight: tuple[int, int, int]        # SAFE, GAIN, TIDY


PROFILES: tuple[Profile, ...] = (
    Profile("BAL", (96, 32, 16)),       # survive, then eat, then keep tidy
    Profile("SAFE", (96, 16, 32)),      # survive, then keep tidy, then eat
    Profile("GREED", (32, 96, 16)),     # eat first
)
GREEDY = 2                              # what a hungry snake switches to

#: Ties go straight, then right, then left.
PRIORITY = (0, 2, 1)
#: The knockout's order: the first surviving move holds.
ORDER = (STRAIGHT, TURN_RIGHT, TURN_LEFT)


def profile_for(g: Game, chosen: int) -> Profile:
    """A snake gone HUNGRY moves without food chases it until it eats."""
    return PROFILES[GREEDY if g.hunger >= HUNGRY else chosen]


def pair_program(p: Profile, a: int, b: int) -> list[int]:
    """"Does move a beat move b?" as the board's twelve wiper codes: +w on
    a's facts, -w on b's, and the tie-break on the coarse bias channel."""
    codes = [128] * 12
    for f in range(FACTS):
        codes[bit_of(f, a)] = 128 + p.weight[f]
        codes[bit_of(f, b)] = 128 - p.weight[f]
    codes[9] = 129 if PRIORITY[a] > PRIORITY[b] else 127
    return codes


def node_steps(codes: list[int], bits: int) -> int:
    """neuron.h: the node the comparator reads, in wiper steps."""
    z = 8 * (codes[9] - 128) + 2 * (codes[10] - 128) + (codes[11] - 128)
    return z + sum(codes[i] - 128 for i in range(9) if bits >> i & 1)


def model_beats(p: Profile, bits: int, a: int, b: int) -> bool:
    return node_steps(pair_program(p, a, b), bits) > 0


def knockout(v: View, ask: Callable[[int, int], bool]
             ) -> tuple[int, list[tuple[int, int, bool]]]:
    """The best surviving move, and the questions asked: ``(a, b, a beats b)``.

    The first surviving move in straight, right, left order holds and each
    other surviving move challenges it: at most two questions, and -1 when
    no move survives.
    """
    best, asked = -1, []
    for m in ORDER:
        if not v.alive[m]:
            continue
        if best < 0:
            best = m
            continue
        yes = bool(ask(m, best))
        asked.append((m, best, yes))
        if yes:
            best = m
    return best, asked


def _fnv(h: int, bits: int) -> int:
    return ((h ^ bits) * 16777619) & _MASK


def play_traced(seed: int, profile: int) -> tuple[int, int, str]:
    """One seeded game with the model answering: score, facts hash, moves."""
    g = reset(seed)
    h, moves = 2166136261, []
    while not g.over:
        v = look(g)
        h = _fnv(h, v.bits)
        p = profile_for(g, profile)
        m, _asked = knockout(v, lambda a, b: model_beats(p, v.bits, a, b))
        if m < 0:
            g.over = True
            break
        moves.append(MOVE_NAMES[m])
        step(g, turn(g.dir, m))
    return g.score, h, "".join(moves)


# ---------------------------------------------------------------------------
# snake.h itself, compiled
# ---------------------------------------------------------------------------

_HARNESS = r"""
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>
#include "snake.h"
using namespace snake;

static int score(const Profile &p, const View &v, int m) {
    int s = 0;
    for (int f = 0; f < FACTS; f++) s += p.weight[f] * v.fact(f, m);
    return s;
}

// Programs: margin, wiper range, and knockout == best move, exhaustively.
static void checkPrograms() {
    int worst = 1 << 30, lo = 256, hi = 0, wrong = 0, cases = 0;
    for (int p = 0; p < PROFILE_COUNT; p++) {
        const Profile &pr = PROFILES[p];
        for (int a = 0; a < MOVES; a++)
            for (int b = 0; b < MOVES; b++) {
                if (a == b) continue;
                uint16_t codes[12];
                pairProgram(pr, a, b, codes);
                for (int i = 0; i < 12; i++) {
                    lo = std::min(lo, int(codes[i]));
                    hi = std::max(hi, int(codes[i]));
                }
                for (int bits = 0; bits < 512; bits++)
                    worst = std::min(worst, std::abs(neuron::nodeSteps(codes, bits)));
            }
        for (int bits = 0; bits < 512; bits++)
            for (int mask = 1; mask < 8; mask++) {
                View v = {};
                v.bits = uint16_t(bits);
                for (int m = 0; m < MOVES; m++) v.alive[m] = mask >> m & 1;
                int got = choose(v, [&](int a, int b) {
                    return modelBeats(pr, v.bits, a, b);
                });
                int best = -1, key = 0;
                for (int m = 0; m < MOVES; m++) {
                    if (!v.alive[m]) continue;
                    int k = score(pr, v, m) + PRIORITY[m];   // scores step by 16
                    if (best < 0 || k > key) { best = m; key = k; }
                }
                wrong += got != best;
                cases++;
            }
    }
    std::printf("programs %d %d %d %d %d\n", worst, lo, hi, wrong, cases);
}

// Games: policy -1 is a random surviving move; otherwise a profile.
static void play(int policy, int games, uint32_t seed) {
    std::vector<int> scores;
    int wins = 0, stalls = 0, deaths = 0;
    long moves = 0;
    Rng pick = {seed * 2654435761u + 1};
    for (int n = 0; n < games; n++) {
        Game g;
        reset(g, seed + 7919u * uint32_t(n + 1));
        while (!g.over) {
            View v = look(g);
            int m;
            if (policy < 0) {
                int alive[MOVES], count = 0;
                for (int k = 0; k < MOVES; k++) if (v.alive[k]) alive[count++] = k;
                m = count ? alive[pick.below(count)] : -1;
            } else {
                const Profile &pr = profileFor(g, policy);
                m = choose(v, [&](int a, int b) { return modelBeats(pr, v.bits, a, b); });
            }
            if (m < 0) { g.over = true; break; }            // boxed in
            step(g, turn(g.dir, m));
        }
        scores.push_back(g.score);
        moves += g.moves;
        if (g.won) wins++;
        else if (g.stalled) stalls++;
        else deaths++;
    }
    std::sort(scores.begin(), scores.end());
    double mean = 0;
    for (int s : scores) mean += s;
    mean /= games;
    std::printf("play %s %.2f %d %d %d %d %d %.1f\n",
                policy < 0 ? "RULES" : PROFILES[policy].name, mean,
                scores[games / 2], scores.back(), wins, stalls, deaths,
                double(moves) / games);
}

// Trace: every game's moves, and an FNV-1a hash of every step's nine facts,
// for the Python twin to match.
static void traceGames(int games, uint32_t seed) {
    for (int p = 0; p < PROFILE_COUNT; p++)
        for (int n = 0; n < games; n++) {
            Game g;
            reset(g, seed + 7919u * uint32_t(n + 1));
            std::string moves;
            uint32_t hash = 2166136261u;
            while (!g.over) {
                View v = look(g);
                hash = (hash ^ v.bits) * 16777619u;
                const Profile &pr = profileFor(g, p);
                int m = choose(v, [&](int a, int b) { return modelBeats(pr, v.bits, a, b); });
                if (m < 0) { g.over = true; break; }
                moves += "LSR"[m];
                step(g, turn(g.dir, m));
            }
            std::printf("trace %d %d %d %u %s\n", p, n, g.score, hash, moves.c_str());
        }
}

int main(int argc, char **argv) {
    int games = std::atoi(argv[1]);
    uint32_t seed = uint32_t(std::atoi(argv[2]));
    if (argc > 3 && std::string(argv[3]) == "trace") {
        traceGames(games, seed);
        return 0;
    }
    checkPrograms();
    play(-1, games, seed);
    for (int p = 0; p < PROFILE_COUNT; p++) play(p, games, seed);
}
"""


def run(games: int, seed: int, compiler: str = "g++", *mode: str) -> str:
    """Compile snake.h with the harness and return its output."""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "snake_harness.cpp"
        exe = Path(tmp) / ("snake_harness.exe" if sys.platform == "win32"
                           else "snake_harness")
        src.write_text(_HARNESS, encoding="utf-8")
        subprocess.run([compiler, "-std=c++17", "-O2", "-Wall", "-I", str(INCLUDE),
                        str(src), "-o", str(exe)], check=True)
        return subprocess.run([str(exe), str(games), str(seed), *mode],
                              check=True, capture_output=True, text=True).stdout


def check_py(games: int, seed: int) -> bool:
    """Play the same seeded games in snake.h and here; they must agree."""
    out = run(games, seed, "g++", "trace")
    total = agree = moves = 0
    first_bad = None
    for line in out.splitlines():
        _kind, p, n, score, digest, *rest = line.split()
        profile, index = int(p), int(n)
        theirs = (int(score), int(digest), rest[0] if rest else "")
        mine = play_traced(seed + 7919 * (index + 1), profile)
        total += 1
        moves += len(theirs[2])
        if mine == theirs:
            agree += 1
        elif first_bad is None:
            first_bad = (PROFILES[profile].name, index, theirs, mine)
    print(f"python twin: {agree}/{total} games identical to snake.h, "
          f"{games} per profile - {moves:,} moves, every step's nine facts "
          "hashed")
    if first_bad is not None:
        name, index, theirs, mine = first_bad
        at = next((k for k, (a, b) in enumerate(zip(theirs[2], mine[2]))
                   if a != b), min(len(theirs[2]), len(mine[2])))
        print(f"  first difference: {name} game {index}, move {at}: "
              f"snake.h scored {theirs[0]}, python {mine[0]}")
    return agree == total


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--games", type=int, default=None,
                        help="seeded games per profile (default 2000, or 40 "
                             "with --check-py)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--check-py", action="store_true",
                        help="check the Python twin against snake.h, game "
                             "for game")
    args = parser.parse_args(argv)
    if args.check_py:
        ok = check_py(args.games or 40, args.seed)
        print("PASS" if ok else "FAIL")
        return 0 if ok else 1
    args.games = args.games or 2000

    out = run(args.games, args.seed)
    ok = True
    for line in out.splitlines():
        kind, *fields = line.split()
        if kind == "programs":
            worst, lo, hi, wrong, cases = map(int, fields)
            ok &= worst >= 8 and wrong == 0 and 32 <= lo and hi <= 224
            print(f"programs: every sum >= {worst} steps from the threshold "
                  f"(512 inputs, 18 programs); wipers {lo}-{hi}; knockout picks "
                  f"the best move in {cases - wrong}/{cases} cases")
            print(f"\n{args.games} games per policy on {8}x{8} "
                  "(61 food fills the board)\n")
            print("policy   mean  median  best   won  stalled  boxed in  moves/game")
        elif kind == "play":
            name, mean, median, best, wins, stalls, deaths, moves = fields
            print(f"{name:<7} {float(mean):5.1f}  {int(median):5d}  {int(best):4d}  "
                  f"{int(wins):4d}  {int(stalls):7d}  {int(deaths):8d}  "
                  f"{float(moves):9.0f}")
    print("\nPASS - the programs keep their margin and choose correctly"
          if ok else "\nFAIL - see the programs line")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""
board.py
========

The relay board, asked from the PC. The CYD's host link (cyd/src/main.cpp,
``hostCommand``) carries each question - twelve wiper codes and nine input
bits - to the board exactly as the CYD's own screens ask one, through its
calibration, and brings MATCH back. With it the relay CNN runs on the real
relays while the PC does what the CYD would: moving bits between layers.
Every answer is the board's, and the next layer is built from it.

Usage::

    python cnn/board.py --port COM6 --check            # the link: known answers
    python cnn/board.py NAME --port COM6               # one test digit of each kind
    python cnn/board.py NAME --port COM6 --digits 30   # 30 random test digits
    python cnn/board.py NAME --port COM6 --digits 1000 --csv run.csv   # resumable
    python cnn/board.py --report run.csv [LOG ...]     # the summary of runs so far

A run reports what it measured: the accuracy with its 95% interval, the
confusion matrix, each question's latency (median and tail, by what it had
to move), the relays' operations, and the energy, worked out from the
inputs each question lit - an estimate, not a measurement at the supply.
With ``--csv`` every digit is appended as it is read, and a run started
again with the same file skips the digits already done, so a thousand
digits can be read over several sittings.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
import time
from pathlib import Path

import numpy as np

import data
import net as relay

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"


class Board:
    """The CYD's host link: ``ask`` puts one question to the relay board."""

    def __init__(self, port: str, baud: int = 115200, echo=print):
        import serial

        self.s = serial.Serial()
        self.s.port, self.s.baudrate, self.s.timeout = port, baud, 2.0
        self.s.dtr = self.s.rts = False     # opening the port must not reset the ESP32
        self.s.open()
        self.echo = echo
        # Each question: (program changed, bits changed, ms, bits, MATCH).
        self.log: list[tuple[bool, bool, int, int, bool]] = []
        self.asked = self.disagreed = 0
        # Noes the CYD read again after a longer settle (main.cpp's
        # answerMatch), those that turned yes, and the last question's.
        self.looked = self.turned = self.again = 0
        self._last: tuple[list[int], int] | None = None
        self.drift: np.ndarray | None = None
        self.present = self._start()
        self.name = f"relay board on {port}"

    def _command(self, text: str, reply: str) -> list[str]:
        self.s.write(f"?{text}\n".encode())
        while True:
            line = self.s.readline().decode(errors="replace").strip()
            if not line:
                raise TimeoutError(f"the CYD did not answer ?{text}")
            if line.startswith("=" + reply):
                return line.split()[1:]
            if line == "=E":
                raise ValueError(f"the CYD could not read ?{text}")
            if not line.startswith("="):
                self.echo(f"  cyd: {line}")

    def _start(self, seconds: float = 40) -> bool:
        """Open a session, waiting out a reboot and the board's calibration."""
        deadline = time.time() + seconds
        while True:
            try:
                return self._command("R", "R")[0] == "1"
            except TimeoutError:
                if time.time() > deadline:
                    raise

    def ask_codes(self, codes: list[int], bits: int) -> tuple[bool, int]:
        """Twelve codes and nine bits: ``(MATCH, z)``, z as the CYD sums it."""
        match, _model, z, ms, ok, *again = self._command(
            "Q " + " ".join(map(str, codes)) + f" {bits}", "Q")
        if not int(ok):
            raise RuntimeError("the board stopped answering")
        self.again = int(again[0]) if again else 0      # older firmware: never
        self.looked += self.again > 0
        self.turned += self.again == 2
        last, self._last = self._last, (codes, bits)
        self.log.append((last is None or last[0] != codes, last is None or last[1] != bits,
                         int(ms), bits, match == "1"))
        return match == "1", int(z)

    def ask(self, neuron: relay.Neuron, bits: int, b: int) -> bool:
        """One question of the network. With ``drift`` fitted (fit_drift),
        the bias is moved by where this board's threshold is expected to
        sit for these inputs, so the board flips where the model does."""
        weight = [relay.UNIT * v for v in neuron.w] + [0] * (relay.FAN_IN - len(neuron.w))
        shift = 0
        if self.drift is not None:
            shift = round(float(np.dot(features_of(weight, bits), self.drift))) - 1
        match, z = self.ask_codes(relay.build(weight, relay.UNIT * b + relay.UNIT // 2 + shift),
                                  bits)
        z -= shift
        if z != neuron.node_steps(bits, b):
            raise RuntimeError(f"the CYD sums z={z}, net.py {neuron.node_steps(bits, b)}")
        model = z > 0
        self.asked += 1
        self.disagreed += match != model
        if match != model:
            self.echo(f"  board said {int(match)}, model {int(model)}: z={z:+d} steps, "
                      f"{bin(bits).count('1')} lit")
        return match

    def close(self) -> None:
        try:
            self._command("X", "X")
        finally:
            self.s.close()

    def timing(self) -> str:
        """Measured milliseconds a question, by what it had to move."""
        out = []
        for prog, bits, name in ((True, True, "program and inputs"),
                                 (False, True, "inputs only"),
                                 (True, False, "program only")):
            ms = [q[2] for q in self.log if q[0] == prog and q[1] == bits]
            if ms:
                out.append(f"{name} {np.mean(ms):.0f} ms (x{len(ms)})")
        return ", ".join(out)

    def latency(self) -> str:
        """Each question's time, as a distribution: median, 90th and 99th
        percentile, and the worst, by what it had to move."""
        out = []
        for prog, bits, name in ((True, True, "program and inputs"), (False, True, "inputs only")):
            ms = np.array([q[2] for q in self.log if q[0] == prog and q[1] == bits])
            if len(ms):
                p50, p90, p99 = np.percentile(ms, [50, 90, 99])
                out.append(f"{name}: median {p50:.0f} ms, p90 {p90:.0f}, p99 {p99:.0f}, "
                           f"worst {ms.max()} (x{len(ms)})")
        return "; ".join(out)

    def operations(self) -> dict[str, int]:
        """What moved: input relays operated or released (one each a bit
        that changed), K10 (each change of MATCH), programs written."""
        ops = {"input relays": 0, "K10": 0, "programs": 0}
        bits, match = 0, False
        for prog, _, _, b, m in self.log:
            ops["input relays"] += bin(b ^ bits).count("1")
            ops["K10"] += m != match
            ops["programs"] += prog
            bits, match = b, m
        return ops

    def energy(self) -> float:
        """Joules, worked out: a lit input closes two relays - its input
        relay and its weight relay - each a 28.1 mA coil and a 3 mA LED at
        5 V, and MATCH lit holds K10's; for the question's time. The board's
        quiescent draw is left out; nothing is measured here."""
        relay = 0.0281 + 0.003
        return sum(5 * relay * (2 * bin(b).count("1") + m) * ms / 1000 for _, _, ms, b, m in self.log)


def check(board: Board, count: int = 60, seed: int = 1) -> int:
    """Random programs on random inputs, every answer against the model;
    returns how many the board got wrong."""
    rng = random.Random(seed)
    wrong = 0
    for _ in range(count):
        w = [rng.randint(-relay.W_MAX, relay.W_MAX) for _ in range(relay.FAN_IN)]
        ne = relay.Neuron(list(range(relay.FAN_IN)), w, rng.randint(relay.B_MIN, relay.B_MAX))
        bits = rng.randrange(1 << relay.FAN_IN)
        wrong += board.ask(ne, bits, ne.b) != ne.fires(bits)
    return wrong


def threshold(board: Board, reps: int = 3, seed: int = 2) -> dict[tuple[int, int], float]:
    """Where this board's threshold sits: for each count of lit inputs, how
    often it says yes at each node z (in steps). The node is 2.5 V plus z
    over (lit + 11) - the more inputs lit, the fewer millivolts a step."""
    rng = random.Random(seed)
    quiet, board.echo = board.echo, lambda _s: None
    table = {}
    try:
        for n in range(1, relay.FAN_IN + 1):
            for z in range(-56, 57, 16):
                yes = 0
                for _ in range(reps):
                    lit = rng.sample(range(relay.FAN_IN), n)
                    while True:
                        w = [rng.randint(-relay.W_MAX, relay.W_MAX) for _ in range(relay.FAN_IN)]
                        b = (z - 8) // relay.UNIT - sum(w[i] for i in lit)
                        if relay.B_MIN <= b <= relay.B_MAX:
                            break
                    ne = relay.Neuron(list(range(relay.FAN_IN)), w, b)
                    yes += board.ask(ne, sum(1 << i for i in lit), b)
                table[n, z] = yes / reps
    finally:
        board.echo = quiet
    zs = sorted({z for _, z in table})
    print("lit  " + "".join(f"{z:+6d}" for z in zs) + "   (yes rate by z, in steps)")
    for n in range(1, relay.FAN_IN + 1):
        print(f"{n:3d}  " + "".join(f"{table[n, z]:6.0%}" for z in zs))
    return table


def flip_points(board: Board, programs: int = 6, seed: int = 3) -> dict[int, list[int]]:
    """For each count of lit inputs, the node z (in steps) at which the
    board starts saying yes, for *programs* random programs: the bias is
    walked one step at a time by binary search (only BF moves, so only the
    pots click). The model flips at z = 1."""
    rng = random.Random(seed)
    out: dict[int, list[int]] = {}
    for n in range(1, relay.FAN_IN + 1):
        out[n] = []
        for _ in range(programs):
            lit = rng.sample(range(relay.FAN_IN), n)
            while True:
                w = [rng.randint(-relay.W_MAX, relay.W_MAX) for _ in range(relay.FAN_IN)]
                total = relay.UNIT * sum(w[i] for i in lit)
                if 32 <= total <= 384:
                    break
            weight = [relay.UNIT * v for v in w]
            bits = sum(1 << i for i in lit)
            lo, hi = -64, 160                   # no at lo, yes at hi (assumed)
            while hi - lo > 1:
                mid = (lo + hi) // 2
                if board.ask_codes(relay.build(weight, mid - total), bits)[0]:
                    hi = mid
                else:
                    lo = mid
            out[n].append(hi)
    print("lit   flips at z (steps; the model flips at +1)")
    for n, zs in out.items():
        print(f"{n:3d}   mean {np.mean(zs):+6.1f}  spread {np.std(zs):4.1f}   {sorted(zs)}")
    return out


def flip_point(board: Board, weight: list[int], bits: int, lo: int = -96,
               hi: int = 192) -> int:
    """The smallest node z (in steps) the board says yes to, for these
    weights (in steps) on these inputs: a binary search on the bias, so
    only the pots move. The model's is +1."""
    total = sum(w for i, w in enumerate(weight) if bits >> i & 1)
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if board.ask_codes(relay.build(weight, mid - total), bits)[0]:
            hi = mid
        else:
            lo = mid
    return hi


def features_of(weight: list[int], bits: int) -> list[float]:
    """What the drift is fitted on: a constant, each input lit, and each
    lit input's weight (in units)."""
    lit = [bits >> i & 1 for i in range(relay.FAN_IN)]
    return [1.0, *lit, *(x * w / relay.UNIT for x, w in zip(lit, weight))]


def fit_drift(board: Board, samples: int = 300, seed: int = 4) -> np.ndarray:
    """Where the board's threshold sits, as a linear function of which
    inputs are lit and their weights: random programs on random inputs,
    each flip point found, a least-squares fit. Prints each input's share
    and how much the fit leaves unexplained."""
    rng = random.Random(seed)
    xs, ys = [], []
    for _ in range(samples):
        n = rng.randint(1, relay.FAN_IN)
        bits = sum(1 << i for i in rng.sample(range(relay.FAN_IN), n))
        while True:
            weight = [relay.UNIT * rng.randint(-relay.W_MAX, relay.W_MAX)
                      for _ in range(relay.FAN_IN)]
            total = sum(w for i, w in enumerate(weight) if bits >> i & 1)
            if -320 <= total <= 400:
                break
        xs.append(features_of(weight, bits))
        ys.append(flip_point(board, weight, bits))
    x, y = np.array(xs), np.array(ys, dtype=float)
    coef, *_ = np.linalg.lstsq(x, y, rcond=None)
    resid = y - x @ coef
    lit = x[:, 1:1 + relay.FAN_IN].sum(axis=1)
    print(f"flip points: {len(y)} programs; the model's is +1")
    print(f"  raw:      mean {y.mean():+.1f}, spread {y.std():.1f} steps")
    print(f"  fitted:   unexplained spread {resid.std():.1f} steps "
          f"(worst {np.abs(resid).max():.0f})")
    print("  input     " + "".join(f"{f'P{i + 1}':>7}" for i in range(relay.FAN_IN)))
    print("  when lit  " + "".join(f"{c:+7.1f}" for c in coef[1:1 + relay.FAN_IN]))
    print("  x weight  " + "".join(f"{c:+7.2f}" for c in coef[1 + relay.FAN_IN:]))
    print(f"  constant  {coef[0]:+.1f}")
    for n in range(1, relay.FAN_IN + 1):
        sel = lit == n
        if sel.any():
            print(f"  {n} lit: raw {y[sel].mean():+6.1f} +- {y[sel].std():4.1f}, "
                  f"after the fit +- {resid[sel].std():4.1f}")
    return coef


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The 95% interval on a proportion k of n."""
    if n == 0:
        return 0.0, 1.0
    p, d = k / n, 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


FIELDS = ["index", "label", "read", "model", "questions", "off", "seconds"]


def rows_from(paths: list[Path]) -> list[dict[str, int | float]]:
    """Every digit read so far: from --csv files, or from the lines a run
    prints ("[n/N] test #i: drawn d, the board read r (model m); ...")."""
    line = re.compile(r"test #(\d+): drawn (\d), the board read (-?\d) \(model (\d)\); "
                      r"(\d+) questions, (\d+) answers off the model, (\d+) s")
    rows = []
    for path in paths:
        if path.suffix == ".csv":
            with path.open() as f:
                rows += [{k: float(v) if k == "seconds" else int(v) for k, v in r.items()}
                         for r in csv.DictReader(f)]
        else:
            for m in line.finditer(path.read_text(errors="replace")):
                rows.append(dict(zip(FIELDS, [int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]),
                                              int(m[6]), float(m[7])])))
    return rows


def summarise(rows: list[dict[str, int | float]]) -> str:
    """Accuracy with its interval, the model's on the same digits, where
    they differ, the confusion matrix, and the time and questions a digit."""
    n = len(rows)
    if not n:
        return "no digits yet"
    right = sum(r["read"] == r["label"] for r in rows)
    model = sum(r["model"] == r["label"] for r in rows)
    same = sum(r["read"] == r["model"] for r in rows)
    lo, hi = wilson(right, n)
    questions = sum(r["questions"] for r in rows)
    off = sum(r["off"] for r in rows)
    secs = np.array([r["seconds"] for r in rows])
    out = [f"{n} digits: the board read {right} right ({right / n:.1%}, 95% interval {lo:.1%} to {hi:.1%});",
           f"  the model alone {model}; the board's digit = the model's on {same};",
           f"  {off:,} of {questions:,} answers off the model ({off / questions:.2%});",
           f"  {np.median(secs):.0f} s a digit (median; {secs.min():.0f} to {secs.max():.0f}), "
           f"{questions / n:,.0f} questions.",
           "", "confusion: drawn (rows) against read (columns), -1 stopped"]
    cols = sorted({r["read"] for r in rows} | set(range(10)))
    out.append("      " + "".join(f"{c:>5}" for c in cols) + "   right")
    for d in range(10):
        mine = [r for r in rows if r["label"] == d]
        cells = "".join(f"{sum(r['read'] == c for r in mine):>5}" for c in cols)
        ok = sum(r["read"] == d for r in mine)
        out.append(f"  {d:>2}  {cells}   {ok}/{len(mine)}")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", nargs="?", help="a network in cnn/models/, without .json")
    ap.add_argument("--port", help="the CYD's serial port, e.g. COM6")
    ap.add_argument("--check", action="store_true", help="test the link with random programs")
    ap.add_argument("--digits", type=int, default=0,
                    help="random test digits (default: the first of each kind)")
    ap.add_argument("--trace", type=Path, help="save each run's serial trace here")
    ap.add_argument("--csv", type=Path, help="append each digit here; a run again skips those done")
    ap.add_argument("--report", nargs="+", type=Path, metavar="FILE",
                    help="no board: summarise runs so far, from --csv files or run logs")
    ap.add_argument("--drift", type=Path, metavar="JSON",
                    help="correct the board's threshold drift: fitted here, or measured "
                         "now (~1 min) and saved here")
    args = ap.parse_args(argv)
    if args.report:
        print(summarise(rows_from(args.report)))
        return 0
    if not args.port:
        ap.error("--port is needed to ask the board")

    board = Board(args.port)
    print(f"CYD on {args.port}: {'relay board answering' if board.present else 'NO BOARD'}")
    if not board.present:
        board.close()
        return 1
    try:
        if args.drift:
            if args.drift.exists():
                board.drift = np.array(json.loads(args.drift.read_text())["coef"])
            else:
                board.drift = fit_drift(board)
                args.drift.write_text(json.dumps({"coef": board.drift.tolist()}) + "\n")
            board.log.clear()
        if args.check or not args.name:
            start = time.time()
            wrong = check(board)
            print(f"link check: {board.asked - wrong}/{board.asked} answers right "
                  f"in {time.time() - start:.1f} s; {board.timing()}")
            if not args.name:
                return int(wrong > 0)
        rn = relay.Net.load(MODELS / f"{args.name}.json")
        grids, labels = data.load(False, rn.meta["grid"])
        picks = (np.random.default_rng(1).choice(len(grids), args.digits, replace=False)
                 if args.digits else [int(np.flatnonzero(labels == d)[0]) for d in range(10)])
        right = 0
        done = {int(r["index"]) for r in rows_from([args.csv])} if args.csv and args.csv.exists() else set()
        if done:
            print(f"{args.csv}: {len(done)} digits already read; carrying on")
        for n, i in enumerate(picks, 1):
            if int(i) in done:
                continue
            asked0, wrong0 = board.asked, board.disagreed
            start = time.time()
            run = rn.run(grids[i], ask=board.ask)
            took = time.time() - start
            model = rn.run(grids[i]).digit
            right += run.digit == labels[i]
            print(f"[{n}/{len(picks)}] test #{i}: drawn {labels[i]}, the board read "
                  f"{run.digit} (model {model}); {board.asked - asked0} questions, "
                  f"{board.disagreed - wrong0} answers off the model, {took:.0f} s "
                  f"(estimate {run.ms(rn) / 1000:.0f} s)", flush=True)
            if args.csv:
                new = not args.csv.exists()
                with args.csv.open("a", newline="") as f:
                    w = csv.writer(f)
                    if new:
                        w.writerow(FIELDS)
                    w.writerow([int(i), int(labels[i]), run.digit, model, board.asked - asked0,
                                board.disagreed - wrong0, f"{took:.1f}"])
            if args.trace:
                args.trace.mkdir(parents=True, exist_ok=True)
                (args.trace / f"{args.name}_{i}.trace").write_text(
                    "\n".join(run.trace(args.name, grids[i])) + "\n")
        print(f"\n{right}/{len(picks) - len(done)} read right on the relay board this sitting; "
              f"{board.disagreed} of {board.asked} answers off the model")
        print(f"read again after a longer settle: {board.looked:,} noes, {board.turned:,} turned yes")
        print(f"timing: {board.timing()}")
        print(f"latency: {board.latency()}")
        ops = board.operations()
        print(f"operations: {ops['input relays']:,} input-relay operations, {ops['K10']:,} of K10, "
              f"{ops['programs']:,} programs written")
        print(f"energy, worked out from the inputs lit (not measured): {board.energy():.0f} J, "
              f"{board.energy() / max(board.asked, 1) * 1000:.1f} mJ a question")
        if args.csv:
            print("\n" + summarise(rows_from([args.csv])))
        return 0
    finally:
        board.close()


if __name__ == "__main__":
    sys.exit(main())

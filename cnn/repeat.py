"""
repeat.py
=========

Is the physical computation repeatable? Three ways of asking the relay
board the same thing again, through the CYD's host link (board.py):

* **questions**: random programs on random inputs, spread across the
  margin, each asked several times in a shuffled order. Does the same
  weighted sum get the same MATCH every time, and how does that depend on
  how near the node is to the threshold and how many inputs are lit?
* **digits**: a few MNIST test digits, each read several times by the
  relay CNN, the rounds shuffled so a digit's readings are spread in time.
  Does the same drawing read as the same digit, and does every question
  that comes up again get the same answer?
* **compare**: two runs already made (``board.py --trace`` folders) on the
  same digits, a session apart: the same digits read, the same answers to
  the questions both asked?

A question here is identified by everything that decides it: the layer,
the neuron, the window, the nine inputs and the bias. Two readings of one
digit ask the same questions until an answer differs; after that they may
ask different ones, so only questions both asked are compared.

Usage::

    python cnn/repeat.py questions --port COM6 [--programs 300 --repeats 10] [--signs mixed] [--correct]
                                   [--settle MS] [--slow MS]
    python cnn/repeat.py digits NAME --port COM6 [--digits 20 --repeats 5] [--drift JSON]
    python cnn/repeat.py compare TRACES_A TRACES_B
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

import board as bd
import data
import net as relay

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"


def questions(b: bd.Board, programs: int, repeats: int, seed: int, signs: str = "positive",
              gain: tuple[float, float, float] | None = None) -> dict:
    """Random programs and inputs, z spread from -64 to +64 steps, each
    asked `repeats` times in a shuffled order. The lit weights are positive
    (16 to 48 steps), or with `signs` "mixed" -48 to +48 with their sum held
    to -180..+300. With `gain` (the CYD's drift model, a b c), each bias is
    moved as the CYD moves it, so the board should flip at z = +1."""
    rng = random.Random(seed)
    qs = []
    for _ in range(programs):
        n = rng.randint(1, relay.FAN_IN)
        bits = sum(1 << i for i in rng.sample(range(relay.FAN_IN), n))
        while True:
            if signs == "positive":
                weight = [relay.UNIT * rng.randint(1, 3) if bits >> i & 1 else relay.UNIT * rng.randint(-3, 3)
                          for i in range(relay.FAN_IN)]
            else:
                weight = [relay.UNIT * (rng.choice([-3, -2, -1, 1, 2, 3]) if bits >> i & 1 else rng.randint(-3, 3))
                          for i in range(relay.FAN_IN)]
            total = sum(w for i, w in enumerate(weight) if bits >> i & 1)
            if signs == "positive" or -180 <= total <= 300:
                break
        z = rng.randint(-64, 64)                 # the node the model sums, in steps
        size = sum(abs(w) for i, w in enumerate(weight) if bits >> i & 1)
        shift = round(gain[0] * size + gain[1] * n + gain[2]) - 1 if gain else 0
        qs.append({"codes": relay.build(weight, z - total + shift), "bits": bits, "lit": n, "z": z,
                   "sum": total, "answers": [], "again": []})
    order = [i for i in range(len(qs)) for _ in range(repeats)]
    rng.shuffle(order)
    t0 = time.time()
    for k, i in enumerate(order, 1):
        q = qs[i]
        q["answers"].append(int(b.ask_codes(q["codes"], q["bits"])[0]))
        q["again"].append(b.again)
        if k % 500 == 0:
            print(f"  {k}/{len(order)} asked, {time.time() - t0:.0f} s", flush=True)
    return {"programs": programs, "repeats": repeats, "seconds": time.time() - t0, "questions": qs}


def report_questions(r: dict) -> str:
    qs = r["questions"]
    same = [len(set(q["answers"])) == 1 for q in qs]
    asked = len(qs) * r["repeats"]
    out = [f"{len(qs)} questions x {r['repeats']} repeats ({asked:,} asked, "
           f"{r['seconds']:.0f} s, {r['seconds'] / asked * 1000:.0f} ms a question): "
           f"{sum(same)} answered the same every time ({sum(same) / len(qs):.1%})"]
    again = [a for q in qs for a in q.get("again", [])]
    if any(again):
        out.append(f"read again after a longer settle: {sum(a > 0 for a in again):,} noes, "
                   f"{again.count(2):,} turned yes")
    clear = [q for q in qs if abs(q["z"]) >= 17]
    wrong = sum(sum(a != (q["z"] > 0) for a in q["answers"]) for q in clear)
    out.append(f"against the model where |z| >= 17: {wrong} of {len(clear) * r['repeats']:,} "
               f"({wrong / max(len(clear) * r['repeats'], 1):.1%})")
    out.append("\nby the node z, in steps (the model flips at +1):")
    out.append("  z           questions  always the same  answers that went the other way")
    for lo, hi in [(-64, -33), (-32, -17), (-16, -9), (-8, -1), (0, 8), (9, 16), (17, 32), (33, 64)]:
        sel = [q for q in qs if lo <= q["z"] <= hi]
        if not sel:
            continue
        steady = sum(len(set(q["answers"])) == 1 for q in sel)
        minority = sum(min(q["answers"].count(0), q["answers"].count(1)) for q in sel)
        out.append(f"  {lo:+4d}..{hi:+4d}  {len(sel):>9}  {steady:>9} ({steady / len(sel):5.1%})  "
                   f"{minority} of {len(sel) * r['repeats']}")
    out.append("\nby the lit weights' sum, steps (answers against the sign of z, where |z| >= 17):")
    out.append("  sum          questions  against the model")
    for lo, hi in [(-180, -101), (-100, -1), (0, 99), (100, 199), (200, 299), (300, 450)]:
        sel = [q for q in qs if lo <= q.get("sum", 0) <= hi and abs(q["z"]) >= 17]
        if sel:
            wrong = sum(sum(a != (q["z"] > 0) for a in q["answers"]) for q in sel)
            out.append(f"  {lo:+5d}..{hi:+5d}  {len(sel):>9}  {wrong} of {len(sel) * r['repeats']}")
    out.append("\nby the inputs lit:")
    out.append("  lit  questions  always the same")
    for n in range(1, 10):
        sel = [q for q in qs if q["lit"] == n]
        if sel:
            steady = sum(len(set(q["answers"])) == 1 for q in sel)
            out.append(f"  {n:>3}  {len(sel):>9}  {steady:>9} ({steady / len(sel):5.1%})")
    return "\n".join(out)


def key(q: relay.Question) -> tuple:
    return (q.layer, q.index, tuple(q.at), q.bits, q.b)


def digits(b: bd.Board, name: str, count: int, repeats: int, seed: int) -> dict:
    rn = relay.Net.load(MODELS / f"{name}.json")
    grids, labels = data.load(False, rn.meta["grid"])
    picks = [int(i) for i in np.random.default_rng(seed).choice(len(grids), count, replace=False)]
    rng = random.Random(seed)
    readings = []
    t0 = time.time()
    for rnd in range(repeats):
        order = picks[:]
        rng.shuffle(order)
        for i in order:
            start = time.time()
            run = rn.run(grids[i], ask=b.ask)
            readings.append({"index": i, "label": int(labels[i]), "round": rnd, "read": run.digit,
                             "model": rn.run(grids[i]).digit, "seconds": round(time.time() - start, 1),
                             "answers": [[*key(q), int(q.answer)] for q in run.questions]})
            print(f"  round {rnd + 1}/{repeats}, test #{i}: drawn {labels[i]}, read {run.digit}, "
                  f"{readings[-1]['seconds']:.0f} s", flush=True)
    return {"name": name, "repeats": repeats, "seconds": time.time() - t0, "readings": readings}


def report_readings(readings: list[dict], repeats: int) -> str:
    by = defaultdict(list)
    for r in readings:
        by[r["index"]].append(r)
    out = ["  test   drawn  model  read each time"]
    steady = right = 0
    for i, rs in by.items():
        reads = [r["read"] for r in rs]
        steady += len(set(reads)) == 1
        right += sum(r == rs[0]["label"] for r in reads)
        out.append(f"  #{i:<5} {rs[0]['label']:>5}  {rs[0]['model']:>5}  {' '.join(map(str, reads))}")
    # every question asked in more than one reading of the same digit
    asked = same = 0
    for rs in by.values():
        answers = defaultdict(list)
        for r in rs:
            for *k, a in r["answers"]:
                answers[tuple(map(lambda v: tuple(v) if isinstance(v, list) else v, k))].append(a)
        for a in answers.values():
            if len(a) > 1:
                asked += 1
                same += len(set(a)) == 1
    head = [f"{len(by)} digits x {repeats} readings: {steady} read the same digit every time "
            f"({steady / len(by):.0%}); {right} of {len(readings)} readings right",
            f"questions asked in more than one reading of a digit: {asked:,}, "
            f"{same:,} answered the same every time ({same / max(asked, 1):.2%})", ""]
    return "\n".join(head + out)


def load_traces(folder: Path) -> list[dict]:
    """A board.py --trace folder: each reading's digit and answers."""
    readings = []
    for path in sorted(folder.glob("*.trace")):
        lines = path.read_text().splitlines()
        begin = lines[0].split()
        end = [l for l in lines if l.startswith("CNN END")]
        answers = []
        for l in lines:
            if l.startswith("CNN Q"):
                q = relay.Question.parse(l)
                if q.asked:
                    answers.append([*key(q), int(q.answer)])
        readings.append({"index": int(path.stem.rsplit("_", 1)[1]), "round": 0,
                         "read": int(end[0].split()[2]) if end else -1, "answers": answers, "net": begin[2]})
    # what was drawn, and what the model alone reads, from the test set
    nets: dict[str, tuple] = {}
    for r in readings:
        if r["net"] not in nets:
            rn = relay.Net.load(MODELS / f"{r['net']}.json")
            nets[r["net"]] = (rn, *data.load(False, rn.meta["grid"]))
        rn, grids, labels = nets[r["net"]]
        r["label"] = int(labels[r["index"]])
        r["model"] = rn.run(grids[r["index"]]).digit
    return readings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["questions", "digits", "compare"])
    ap.add_argument("args", nargs="*", help="digits: the network; compare: two trace folders")
    ap.add_argument("--port")
    ap.add_argument("--programs", type=int, default=300)
    ap.add_argument("--digits", type=int, default=20)
    ap.add_argument("--repeats", type=int)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--drift", type=Path, metavar="JSON", help="digits: board.py --drift's fit, to correct by")
    ap.add_argument("--signs", choices=["positive", "mixed"], default="positive",
                    help="questions: the lit weights' signs")
    ap.add_argument("--settle", type=int, metavar="MS",
                    help="the CYD's settling time for new inputs (?T; its own is 24 ms)")
    ap.add_argument("--slow", type=int, metavar="MS",
                    help="when the CYD reads a no again, with 5+ inputs lit (?T; its own is "
                         "96 ms; 0 never)")
    ap.add_argument("--correct", action="store_true",
                    help="questions: move each bias by the drift model the CYD measured (its !G drift)")
    ap.add_argument("--out", type=Path, help="keep every answer here (JSON)")
    args = ap.parse_args(argv)

    if args.what == "compare":
        a, b = (load_traces(Path(f)) for f in args.args)
        common = {r["index"] for r in a} & {r["index"] for r in b}
        both = [r for r in a + b if r["index"] in common]
        print(f"{len(common)} digits read in both sessions")
        print(report_readings(both, 2))
        return 0

    if not args.port:
        ap.error("--port is needed to ask the board")
    heard: list[str] = []
    b = bd.Board(args.port, echo=heard.append)
    if not b.present:
        print("no relay board answers")
        return 1
    try:
        if args.settle or args.slow is not None:
            command = f"T {args.settle or 0}" + ("" if args.slow is None else f" {args.slow}")
            settle, *slow = b._command(command, "T")
            print(f"the inputs' settling time: {settle} ms"
                  + (f"; a no read again at {slow[0]} ms" if slow else ""))
        if args.what == "questions":
            gain = None
            if args.correct:
                line = next((l for l in reversed(heard) if "!G drift 1 " in l), None)
                if not line:
                    print("the CYD has not measured its drift (?D, or d)")
                    return 1
                gain = tuple(map(float, line.split("!G drift 1 ")[1].split()[:3]))
                print(f"correcting by the CYD's model: flip = {gain[0]} sum + {gain[1]} lit + {gain[2]}")
            r = questions(b, args.programs, args.repeats or 10, args.seed, args.signs, gain)
            print(report_questions(r))
        else:
            if args.drift:
                b.drift = np.array(json.loads(args.drift.read_text())["coef"])
            r = digits(b, args.args[0], args.digits, args.repeats or 5, args.seed)
            print(report_readings(r["readings"], r["repeats"]))
        if args.out:
            args.out.write_text(json.dumps(r))
    finally:
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

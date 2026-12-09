"""How few bits does the ASIC neuron need to run every shipped program?

Every program the project ships - 10 pixel digits, 10 feature digits, 45
feature head-to-heads, 3 Flappy pilots, and the ladder's "0" - is already an
integer neuron: it fires when ``W . x + B > 0`` for integer pot codes ``W``
and integer bias steps ``B``. So the chip need not approximate anything. With
``g = gcd(W)``, ``W . x`` is a multiple of ``g``, and

    W . x + B > 0   <=>   a . x + k >= 0,   a = W / g,   k = ceil(B / g + eps)

where ``k`` is the smallest integer with that property. ``k`` is then clipped to
the range ``a . x`` can reach, which changes no answer. The resulting ``(a, k)``
is the program in its smallest exact form; this script finds it for every
program, checks it against the original on all 512 inputs, and reports the
register widths the chip must have.

    python asic/weight_study.py            # the table and the widths
    python asic/weight_study.py --json F   # also write every reduced program
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from digits import (DIGITS, MODE_FEATURES, MODE_PIXELS,  # noqa: E402
                    DigitLibrary, load_pairs)
from model import all_patterns  # noqa: E402

X = all_patterns().astype(np.int64)                     # (512, 9)


def signed_bits(lo: int, hi: int) -> int:
    """Two's-complement width that holds every integer in [lo, hi]."""
    n = 1
    while not (-(1 << (n - 1)) <= lo and hi <= (1 << (n - 1)) - 1):
        n += 1
    return n


def reduce(weights, bias: int) -> tuple[np.ndarray, int]:
    """The smallest exact (a, k) with  a.x + k >= 0  <=>  W.x + B > 0."""
    w = np.asarray(weights, dtype=np.int64)
    g = math.gcd(*map(int, w)) or 1
    a = w // g
    # W.x + B > 0  <=>  a.x > -B/g  <=>  a.x >= floor(-B/g) + 1
    k = -(math.floor(-bias / g) + 1)
    sums = X @ a
    # Below -max(sum) it never fires; above -min(sum) it always does.
    k = int(np.clip(k, -int(sums.max()) - 1, -int(sums.min())))
    return a, k


def programs() -> list[tuple[str, list[int], int]]:
    """Every shipped program as (name, weight codes, bias steps): fires on W.x+B > 0."""
    out = []
    for mode, tag in ((MODE_PIXELS, "px"), (MODE_FEATURES, "ft")):
        lib = DigitLibrary.load(inputs=mode)
        for d in DIGITS:
            p = lib[d].pots
            out.append((f"{tag}-digit-{d}", list(p.weight_codes), p.bias_steps))
    for (a, b), p in sorted(load_pairs().items()):
        out.append((f"ft-pair-{a}v{b}", list(p.weight_codes), p.bias_steps))
    flappy = json.loads((ROOT / "models" / "flappy_programs.json").read_text(encoding="utf-8"))
    for p in flappy["programs"]:
        out.append((f"flappy-{p['profile'].lower()}", list(p["codes"]), int(p["bias"])))
    # The ladder's integer form: border +1, centre -2, fire at 7 or more.
    out.append(("ladder-zero", [1, 1, 1, 1, -2, 1, 1, 1, 1], -6))
    return out


REDUCED = Path(__file__).resolve().parent / "programs_reduced.json"
CELL_WEIGHTS, CELL_BIAS = (-8, 7), (-128, 127)     # nz_neuron.v's registers


def self_check() -> tuple[str, list[str]]:
    """For main.py --self-test: every shipped program, reduced, is exact on
    all 512 inputs and fits the ASIC cell's registers, and
    programs_reduced.json - what the chip's testbenches are built from -
    is still those programs (a retrain must regenerate it)."""
    failures = []
    live = {}
    for name, w, b in programs():
        a, k = reduce(w, b)
        if ((X @ np.asarray(w, dtype=np.int64) + b > 0) != (X @ a + k >= 0)).any():
            failures.append(f"ASIC: {name} is not exact in reduced form")
        if not (CELL_WEIGHTS[0] <= a.min() and a.max() <= CELL_WEIGHTS[1]
                and CELL_BIAS[0] <= k <= CELL_BIAS[1]):
            failures.append(f"ASIC: {name} does not fit the cell's 4-bit weights / 8-bit bias")
        live[name] = (a.tolist(), k)
    try:
        saved = {p["name"]: (p["weights"], p["bias"])
                 for p in json.loads(REDUCED.read_text(encoding="utf-8"))["programs"]}
    except (OSError, ValueError, KeyError):
        saved = {}
    if saved != live:
        failures.append("ASIC: asic/programs_reduced.json is stale - run "
                        "python asic/weight_study.py --json asic/programs_reduced.json")
    return (f"{len(live)} programs, exact on 512/512 in a.x + k >= 0, fit 4-bit "
            f"weights / 8-bit bias, programs_reduced.json current"), failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", type=Path, help="write the reduced programs here")
    args = ap.parse_args(argv)

    rows, failures = [], 0
    for name, w, b in programs():
        a, k = reduce(w, b)
        before = X @ np.asarray(w, dtype=np.int64) + b > 0
        after = X @ a + k >= 0
        same = int((before == after).sum())
        failures += same != len(X)
        sums = X @ a + k
        rows.append({"name": name, "weights": a.tolist(), "bias": k,
                     "agree": same, "node_min": int(sums.min()),
                     "node_max": int(sums.max())})

    print(f"{'program':<18} {'a (weights)':<36} {'k':>5}  agree  node range")
    for r in rows:
        ws = " ".join(f"{v:+d}" for v in r["weights"])
        print(f"{r['name']:<18} {ws:<36} {r['bias']:>+5d}  {r['agree']:>3}/512"
              f"  [{r['node_min']:+d}, {r['node_max']:+d}]")

    w_all = [v for r in rows for v in r["weights"]]
    k_all = [r["bias"] for r in rows]
    lo = min(r["node_min"] for r in rows)
    hi = max(r["node_max"] for r in rows)
    wb, kb = signed_bits(min(w_all), max(w_all)), signed_bits(min(k_all), max(k_all))
    # The accumulator must hold any node a full-scale program can make, not
    # just the shipped ones: nine weights at either rail plus the bias.
    wmin, wmax = -(1 << (wb - 1)), (1 << (wb - 1)) - 1
    kmin, kmax = -(1 << (kb - 1)), (1 << (kb - 1)) - 1
    ab = signed_bits(9 * wmin + kmin, 9 * wmax + kmax)
    print()
    print(f"programs           {len(rows)}, {len(rows) - failures} exact on all 512 inputs")
    print(f"weights            {min(w_all):+d} .. {max(w_all):+d}  -> {wb}-bit signed")
    print(f"bias               {min(k_all):+d} .. {max(k_all):+d}  -> {kb}-bit signed")
    print(f"node (shipped)     {lo:+d} .. {hi:+d}")
    print(f"accumulator        {ab}-bit signed (any {wb}/{kb}-bit program)")
    print(f"program register   9 x {wb} + {kb} = {9 * wb + kb} bits per neuron")

    if args.json:
        args.json.write_text(json.dumps(
            {"source": "asic/weight_study.py: every shipped program in its "
                       "smallest exact form, fires on a.x + k >= 0",
             "weight_bits": wb, "bias_bits": kb, "acc_bits": ab,
             "programs": rows}, indent=1), encoding="utf-8")
        print(f"wrote {args.json}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

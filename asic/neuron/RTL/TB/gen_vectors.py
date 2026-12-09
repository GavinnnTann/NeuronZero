#!/usr/bin/env python3
"""Test vectors for tb_nz_neuron: every program, every one of the 512 frames.

Runs on the Cadence server (Python 3.6, standard library only). Reads
asic/programs_reduced.json (asic/sync.sh push sends it up) - every shipped
program in its smallest exact form, from asic/weight_study.py - and adds full-scale programs the shipped ones
never reach (weights at -8 and +7, the bias at both rails, and random ones),
so the whole register range is exercised.

Writes, next to this script:

  programs.mem   six bytes per program, in the cell's register order
  expected.mem   per program, per frame: the 9-bit node a . x + k, in hex
  names.txt      one name per program, for the testbench's messages
  vectors.svh    `define N_PROG

Frame f is the value the testbench drives on pixel_i: it lights pixel j
when bit j of f is set, so frame 0x1EF is the ideal "0".
"""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# asic/programs_reduced.json: asic/neuron/RTL/TB -> asic
SRC = HERE.parents[2] / "programs_reduced.json"
N, FRAMES = 9, 512


def node(a, k, f):
    return k + sum(a[j] for j in range(N) if (f >> j) & 1)


def program_bytes(a, k):
    nib = [w & 0xF for w in a]
    return [nib[0] | nib[1] << 4, nib[2] | nib[3] << 4, nib[4] | nib[5] << 4,
            nib[6] | nib[7] << 4, nib[8], k & 0xFF]


def extra_programs(count=29, seed=2026):
    out = [("full-neg", [-8] * N, -128), ("full-pos", [7] * N, 127),
           ("alt-rails", [-8, 7] * 4 + [-8], 0)]
    rng = random.Random(seed)
    for i in range(count):
        out.append(("random-%02d" % i, [rng.randint(-8, 7) for _ in range(N)],
                    rng.randint(-128, 127)))
    return out


def main():
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else SRC
    data = json.loads(src.read_text())
    progs = [(p["name"], p["weights"], p["bias"]) for p in data["programs"]]
    progs += extra_programs()

    mem, exp, names = [], [], []
    for name, a, k in progs:
        assert len(a) == N and all(-8 <= w <= 7 for w in a) and -128 <= k <= 127, name
        mem += ["%02x" % b for b in program_bytes(a, k)]
        exp += ["%03x" % (node(a, k, f) & 0x1FF) for f in range(FRAMES)]
        names.append(name)

    (HERE / "programs.mem").write_text("\n".join(mem) + "\n")
    (HERE / "expected.mem").write_text("\n".join(exp) + "\n")
    (HERE / "names.txt").write_text("\n".join(names) + "\n")
    (HERE / "vectors.svh").write_text("`define N_PROG %d\n" % len(progs))
    print("%d programs (%d shipped), %d checks" %
          (len(progs), len(data["programs"]), len(progs) * FRAMES))


if __name__ == "__main__":
    main()

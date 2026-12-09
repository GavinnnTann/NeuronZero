#!/usr/bin/env python3
"""Test vectors for tb_nz_chip: ten digit detectors at once, every frame.

Runs on the Cadence server (Python 3.6, standard library only). Takes two
sets of ten programs from programs_reduced.json (asic/weight_study.py):
the ten feature-digit detectors, then the ten pixel-digit detectors - one
per neuron, neuron n detecting digit n - and writes, next to this script:

  chip_programs.mem   per set, the 80 bytes the host writes from register
                      0x00: neuron n's six program bytes at 8n..8n+5,
                      zeros at 8n+6 and 8n+7 (no register there)
  chip_expected.mem   per set, per frame, per neuron: the 9-bit node
  chip_vectors.svh    `define N_SETS, and the set names

Frame f lights pixel j when bit j of f is set, as in gen_vectors.py.
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parents[2] / "programs_reduced.json"   # asic/, as in gen_vectors.py
SETS = [("ft-digit", "feature digits 0-9"), ("px-digit", "pixel digits 0-9")]
N, FRAMES = 10, 512


def program_bytes(a, k):
    nib = [w & 0xF for w in a]
    return [nib[0] | nib[1] << 4, nib[2] | nib[3] << 4, nib[4] | nib[5] << 4,
            nib[6] | nib[7] << 4, nib[8], k & 0xFF]


def main():
    progs = {p["name"]: p for p in json.loads(SRC.read_text())["programs"]}
    mem, exp, names = [], [], []
    for prefix, label in SETS:
        chosen = [progs["%s-%d" % (prefix, d)] for d in range(N)]
        for p in chosen:
            mem += ["%02x" % b for b in program_bytes(p["weights"], p["bias"]) + [0, 0]]
        for f in range(FRAMES):
            for p in chosen:
                node = p["bias"] + sum(w for j, w in enumerate(p["weights"]) if (f >> j) & 1)
                exp.append("%03x" % (node & 0x1FF))
        names.append(label)
    (HERE / "chip_programs.mem").write_text("\n".join(mem) + "\n")
    (HERE / "chip_expected.mem").write_text("\n".join(exp) + "\n")
    (HERE / "chip_vectors.svh").write_text(
        "`define N_SETS %d\n" % len(SETS) +
        "".join('`define SET%d_NAME "%s"\n' % (i, n) for i, n in enumerate(names)))
    print("%d sets x %d neurons x %d frames" % (len(SETS), N, FRAMES))


if __name__ == "__main__":
    main()

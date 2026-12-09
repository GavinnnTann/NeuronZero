"""
cyd_check.py
============

The CYD's own relay CNNs, run on the PC: this compiles the firmware's
cyd/include/cnn.h (with the networks cyd_export.py wrote) with g++ and holds
each to net.py - the same digit and the same questions counted on MNIST
test digits, the model answering - and its grid to the Python sensor's on
random drawings, strokes to cells.

Usage::

    python cnn/cyd_check.py [--digits 500]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "src"))

import data  # noqa: E402
import features  # noqa: E402
import net as relay  # noqa: E402

HARNESS = r"""
#include <cstdio>
#include <cstdlib>
#include "cnn.h"
#include "features.h"

int main() {
    static char line[1 << 16];
    static uint8_t cells[64 * 64], canvas[features::CANVAS_BYTES];
    static features::Point pts[4096];
    int bad = 0, runs = 0, grids = 0;
    while (fgets(line, sizeof line, stdin)) {
        char *p;
        const cnn::Net &net = cnn::NETS[line[2] - '0'];
        p = line + 4;
        if (line[0] == 'G') {               // G net cells digit questions
            for (int i = 0; i < net.grid * net.grid; i++) cells[i] = *p++ - '0';
            int digit = strtol(p, &p, 10), questions = strtol(p, &p, 10), asked = 0;
            int got = cnn::run(net, cells, nullptr,
                [](const uint16_t c[12], uint16_t b) { return int(neuron::nodeSteps(c, b) > 0); },
                [&](const cnn::Question &q) { asked += q.asked && !q.pending; });
            runs++;
            if (got != digit || asked != questions) {
                if (bad++ < 5) printf("digit %d/%d, questions %d/%d\n", got, digit, asked, questions);
            }
        } else if (line[0] == 'S') {        // S net n x y start ... cells
            int n = strtol(p, &p, 10);
            for (int i = 0; i < n; i++) {
                pts[i].x = int16_t(strtol(p, &p, 10));
                pts[i].y = int16_t(strtol(p, &p, 10));
                pts[i].start = strtol(p, &p, 10);
            }
            while (*p == ' ') p++;
            features::render(pts, n, canvas);
            cnn::grid(canvas, features::CANVAS, net.grid, cells);
            grids++;
            for (int i = 0; i < net.grid * net.grid; i++)
                if (cells[i] != p[i] - '0') {
                    if (bad++ < 5) printf("grid %d differs at cell %d\n", grids, i);
                    break;
                }
        }
    }
    printf("RESULT %d %d %d\n", runs, grids, bad);
    return bad != 0;
}
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--digits", type=int, default=500)
    ap.add_argument("--compiler", default="g++")
    args = ap.parse_args(argv)

    text = (ROOT / "cyd/include/cnn_net.h").read_text()
    names = re.findall(r'^    \{"([^"]+)", \d+,', text, re.M)
    drawings = features._test_drawings(200, seed=5)
    lines = []
    for n, name in enumerate(names):
        rn = relay.Net.load(HERE / "models" / f"{name}.json")
        g = rn.meta["grid"]
        grids, _labels = data.load(False, g)
        picks = np.random.default_rng(3).choice(len(grids), args.digits, replace=False)
        for i in picks:
            r = rn.run(grids[i])
            lines.append(f"G {n} " + "".join(str(int(v)) for v in grids[i].ravel()) + f" {r.digit} {len(r.questions)}")
        for d in drawings:
            pts = [(int(x), int(y), int(k == 0)) for s in d for k, (x, y) in enumerate(s)]
            if not pts:
                continue
            cells = data.grid_of(features.render_strokes(d)[0], g)
            lines.append(f"S {n} {len(pts)} " + " ".join(f"{x} {y} {s}" for x, y, s in pts)
                         + " " + "".join(str(int(v)) for v in np.asarray(cells).ravel()))

    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "check.cpp"
        exe = Path(tmp) / "check.exe"
        src.write_text(HARNESS)
        subprocess.run([args.compiler, "-std=c++17", "-O2", "-Wall", "-I", str(ROOT / "cyd/include"), str(src), "-o", str(exe)],
                       check=True)
        out = subprocess.run([str(exe)], input="\n".join(lines) + "\n", capture_output=True, text=True).stdout
    print(out.strip())
    runs, drawn, bad = map(int, out.split("RESULT")[1].split())
    print(f"{', '.join(names)}: {runs} digits and {drawn} drawings through cnn.h; "
          f"{bad} differ from net.py and the sensor")
    return int(bad > 0)


if __name__ == "__main__":
    sys.exit(main())

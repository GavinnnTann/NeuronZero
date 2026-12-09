"""
web_export.py
=============

Everything the web viewer (web/) loads, written to web/public/:

* ``models/<name>.json`` - the networks it offers, and ``models/index.json``
  listing them;
* ``board_model.json`` - the relay board's measured drift (sim.py);
* ``mnist_<G>.json`` - 30 test digits of each kind as G x G ink grids;

and, for ``npm run check`` in web/, ``web/scripts/expected.json``: what
net.py and the sensor give, so the TypeScript port can be checked against
them - every digit read and every question counted, and random drawings
through the stroke-to-grid pipeline.

Usage::

    python cnn/web_export.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

import data
import net as relay
from data import features

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"
PUBLIC = WEB / "public"

#: The networks the viewer offers, best first.
NETWORKS = [
    ("g24_c8-16_d128-64_corrected", "24 x 24, for a drift-corrected board",
     "93.6% on the simulated board with the drift corrected"),
    ("g24_c8-16_d128-64_measured", "24 x 24, for the board as it is",
     "93.1% on the simulated board as measured; leans on its drift"),
    ("g12_c8-16_d128-64_corrected", "12 x 12, the CYD's own",
     "The one the CYD runs on its CNN screen, its drift corrected"),
    ("g12_c8-16_d128-64", "12 x 12, the one that ran on the relays",
     "8 of 10 test digits right on the relay board"),
    ("g16_c4-8_d64_edges", "16 x 16, CONV's edge kernels first",
     "The quickest, and sturdy on the board"),
]
SAMPLES = 30                       # test digits of each kind


def hex_rows(grid: np.ndarray) -> list[str]:
    """A grid as one hex number a row, the first column the top bit."""
    return [format(int("".join("1" if v else "0" for v in row), 2), "x") for row in grid]


def main() -> int:
    (PUBLIC / "models").mkdir(parents=True, exist_ok=True)
    (WEB / "scripts").mkdir(parents=True, exist_ok=True)
    index, expected = [], {"networks": {}, "sensor": {}}
    picks: dict[int, np.ndarray] = {}
    for name, title, note in NETWORKS:
        rn = relay.Net.load(HERE / "models" / f"{name}.json")
        g = rn.meta["grid"]
        doc = rn.to_json()
        (PUBLIC / "models" / f"{name}.json").write_text(json.dumps(doc, separators=(",", ":")))
        res = rn.meta.get("results", {})
        index.append({"name": name, "title": title, "note": note, "grid": g,
                      "convs": [len(c.kernels) for c in rn.convs],
                      "dense": [len(d.neurons) for d in rn.denses],
                      "accuracy": res.get("board"), "questions": res.get("questions", {}).get("mean"),
                      "seconds": res.get("seconds", {}).get("mean")})
        grids, labels = data.load(False, g)
        if g not in picks:
            picks[g] = np.concatenate([np.flatnonzero(labels == d)[:SAMPLES] for d in range(10)])
            (PUBLIC / f"mnist_{g}.json").write_text(json.dumps(
                {"grid": g, "digits": [{"label": int(labels[i]), "rows": hex_rows(grids[i])}
                                       for i in picks[g]]}, separators=(",", ":")))
        runs = [rn.run(grids[i]) for i in picks[g]]
        expected["networks"][name] = [
            {"digit": r.digit, "questions": len(r.questions), "ms": r.ms(rn)} for r in runs]
        right = sum(r.digit == labels[i] for r, i in zip(runs, picks[g]))
        print(f"{name}: {right}/{len(runs)} samples read right")
    (PUBLIC / "models" / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    board = json.loads((HERE / "board_model.json").read_text())
    (PUBLIC / "board_model.json").write_text(json.dumps(
        {"mu": board["mu"], "sigma": board["sigma"]}, indent=1) + "\n")

    drawings = features._test_drawings(60, seed=7)
    for g in sorted(picks):
        expected["sensor"][g] = [hex_rows(data.grid_of(features.render_strokes(d)[0], g))
                                 for d in drawings]
    expected["drawings"] = drawings
    (WEB / "scripts" / "expected.json").write_text(json.dumps(expected, separators=(",", ":")))
    print(f"wrote {len(NETWORKS)} networks, {len(picks)} sample sets, "
          f"{len(drawings)} drawings to check the sensor with")
    return 0


if __name__ == "__main__":
    sys.exit(main())

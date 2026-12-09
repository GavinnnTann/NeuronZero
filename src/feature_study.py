"""
feature_study.py
================

Which nine inputs should the relays see? Every candidate below turns a
drawing into nine bits, so each one collapses MNIST into the same 512 x 10
table of counts the pixels did, and goes through the same training, the same
4-bit pot quantisation and the same 8-step margin as :mod:`digits`. The
relays, the pots, the FPGA and LTspice see nine bits in every case; only
the sensor stage in front of them differs.

=====  ============================================================
A0     the pixels as shipped before: 3x3 block mean at 0.12
A1     the same nine cells, each with its own tuned threshold
B      the density features: top, bottom, left, right, centre,
       both diagonals, upper and lower half, each at its median
C      region pooling: nine regions, picked from 42 on the 16x16 grid
D      structure and regions: loops, open sides, crossings, centroid,
       aspect and the 42 densities - the set :mod:`features` ships
E'     nine hyperplanes from PCA, cut at the median (unsupervised)
E      nine hyperplanes *trained* with the ten detectors, through a
       straight-through step: a hidden layer on the ESP32
F      a different nine features per digit (``--per-digit``)
ref    one neuron per digit on all 256 grey cells, no 9-bit limit
=====  ============================================================

C, D and F pick greedily: start from nothing and add whichever candidate
most raises the mean training score of all ten detectors (for F, of one),
nine times. The score during the search is a fast stand-in - a weighted
logistic fit on the count table, threshold swept - and every reported
number is the real pipeline on the test split.

Usage::

    python src/feature_study.py              # the table (~10 min, needs MNIST)
    python src/feature_study.py --per-digit  # also F (~8 min more)
"""

from __future__ import annotations

import argparse
import time
from itertools import product

import numpy as np
import torch

import features as fx
from digits import (DIGITS, INK_THRESHOLD, DigitLibrary, _score, load_mnist,
                    mnist_grids, pattern_counts, program, to_coverage,
                    train_digit)

#: Training-set quantiles a candidate's threshold is drawn from.
QUANTILES = (0.15, 0.3, 0.5, 0.7, 0.85)


# --------------------------------------------------------------------------
# Counting and a fast stand-in score
# --------------------------------------------------------------------------

def _patterns(k: int) -> np.ndarray:
    return np.array(list(product((0, 1), repeat=k)), dtype=np.float64)


def fast_score(counts: np.ndarray, digit: int | None = None,
               ridge: float = 1e-4) -> float:
    """Balanced accuracy of a linear detector on a count table (train).

    Per digit: logistic regression by Newton's method with each pattern
    weighted by its balanced share, then the threshold swept for the best
    balanced accuracy. The mean over digits, or one digit's.
    """
    k = int(np.log2(counts.shape[0]))
    x = np.hstack([_patterns(k), np.ones((2 ** k, 1))])
    scores = []
    for d in DIGITS if digit is None else (digit,):
        p = counts[:, d] / counts[:, d].sum()
        rest = counts.sum(axis=1) - counts[:, d]
        q = rest / rest.sum()
        a = p + q
        keep = a > 0
        xs, ak, y = x[keep], a[keep], p[keep] / a[keep]
        w = np.zeros(k + 1)
        for _ in range(25):
            s = 1 / (1 + np.exp(-(xs @ w)))
            grad = xs.T @ (ak * (s - y)) + ridge * w
            hess = (xs * (ak * s * (1 - s))[:, None]).T @ xs + ridge * np.eye(k + 1)
            w -= np.linalg.solve(hess, grad)
        order = np.argsort(-(x @ w))
        scores.append((0.5 * (np.cumsum(p[order]) + 1 - np.cumsum(q[order]))).max())
    return float(np.mean(scores))


def greedy(columns: dict, labels: np.ndarray, *, k: int = 9,
           digit: int | None = None, verbose: bool = False) -> list:
    """Forward selection over candidate bit columns ``{key: (N,) 0/1}``."""
    chosen: list = []
    for step in range(k):
        best = None
        for key, col in columns.items():
            if key in chosen:
                continue
            bits = np.stack([columns[c] for c in chosen] + [col], axis=1)
            score = fast_score(pattern_counts(bits, labels), digit)
            if best is None or score > best[0]:
                best = (score, key)
        chosen.append(best[1])
        if verbose:
            print(f"    +{step + 1}: {_label(best[1]):<32} train {best[0] * 100:5.1f}%",
                  flush=True)
    return chosen


def _label(key) -> str:
    return (f"{key.name} {key.kind} {key.rows}x{key.cols} >= {key.threshold}"
            if isinstance(key, fx.Feature) else str(key))


# --------------------------------------------------------------------------
# Candidates
# --------------------------------------------------------------------------

def _parts(n: int) -> list[tuple[int, int]]:
    return [(i * fx.GRID // n, (i + 1) * fx.GRID // n) for i in range(n)]


def regions() -> list[tuple[tuple[int, int], tuple[int, int]]]:
    """The 42 rectangles a density can cover."""
    full = (0, fx.GRID)
    out = [(r, full) for n in (2, 4) for r in _parts(n)]
    out += [(full, c) for n in (2, 4) for c in _parts(n)]
    out += [(r, c) for n in (2, 3, 4) for r in _parts(n) for c in _parts(n)]
    out.append(((4, 12), (4, 12)))
    return out


def candidates(grids: fx.Grids, *, structural: bool = True) -> list[fx.Feature]:
    """Every candidate feature, thresholds from training-set quantiles."""
    full = (0, fx.GRID)
    shapes: list[tuple[str, tuple, tuple, int]] = [   # kind, rows, cols, round to
        (fx.DENSITY, r, c, 10) for r, c in regions()]
    if structural:
        halves, quarters = _parts(2), _parts(4)
        for band in halves + quarters:
            shapes += [(fx.OPEN_LEFT, band, full, 1), (fx.OPEN_RIGHT, band, full, 1),
                       (fx.OPEN_TOP, full, band, 1), (fx.OPEN_BOTTOM, full, band, 1)]
        for line in (3, 5, 8, 10, 12):
            shapes += [(fx.CROSS_ROW, (line, line + 1), full, 1),
                       (fx.CROSS_COL, full, (line, line + 1), 1)]
        shapes += [(fx.HOLES, full, full, 1), (fx.CENTRE_ROW, full, full, 5),
                   (fx.CENTRE_COL, full, full, 5), (fx.ASPECT, full, full, 5)]
        shapes += [(fx.HOLE_AREA, r, full, 1) for r in halves]
        shapes += [(fx.HOLE_AREA, full, c, 1) for c in halves]

    probes = [fx.Feature("?", kind, rows, cols, 0, "") for kind, rows, cols, _ in shapes]
    values = grids.values(probes)
    out = []
    for (kind, rows, cols, step), v in zip(shapes, values.T):
        if kind in (fx.HOLES, fx.CROSS_ROW, fx.CROSS_COL):
            cuts = [t for t in (1, 2, 3) if 0.02 < (v >= t).mean() < 0.98]
        elif kind == fx.HOLE_AREA:
            cuts = [t for t in (1, 4, 10) if 0.02 < (v >= t).mean() < 0.98]
        else:
            cuts = {max(int(round(t / step)) * step, step)
                    for t in np.quantile(v, QUANTILES)}
        for t in sorted(cuts):
            out.append(fx.Feature(_name(kind, rows, cols), kind, rows, cols, int(t), ""))
    return out


def _name(kind: str, rows, cols) -> str:
    where = f"r{rows[0]}-{rows[1]}c{cols[0]}-{cols[1]}"
    return {fx.DENSITY: "ink", fx.HOLES: "loops", fx.HOLE_AREA: "loop@",
            fx.OPEN_LEFT: "openL", fx.OPEN_RIGHT: "openR", fx.OPEN_TOP: "openT",
            fx.OPEN_BOTTOM: "openB", fx.CROSS_ROW: "crossR", fx.CROSS_COL: "crossC",
            fx.CENTRE_ROW: "cy", fx.CENTRE_COL: "cx", fx.ASPECT: "aspect"}[kind] + ":" + where


# --------------------------------------------------------------------------
# The real pipeline
# --------------------------------------------------------------------------

def evaluate(train_bits: np.ndarray, test_bits: np.ndarray, ytr: np.ndarray,
             yte: np.ndarray) -> dict:
    """Train all ten detectors on 9-bit counts, quantise, score on test."""
    lib = DigitLibrary.train(pattern_counts(train_bits, ytr),
                             pattern_counts(test_bits, yte))
    return {"pots": np.array([lib[d].balanced for d in DIGITS]),
            "limit": np.array([lib[d].limit for d in DIGITS]),
            "agree": min(lib[d].check.agree for d in DIGITS),
            "margin": min(lib[d].check.margin_steps for d in DIGITS)}


def row(label: str, r: dict) -> str:
    pots = r["pots"]
    limit = f"{r['limit'].mean() * 100:5.1f}%" if "limit" in r else "    - "
    return (f"{label:<40} {pots.mean() * 100:5.1f}%  {pots.min() * 100:5.1f}%  "
            f"{limit}   " + " ".join(f"{v * 100:4.1f}" for v in pots))


def learned_bits(xtr: np.ndarray, xte: np.ndarray, ytr: np.ndarray, *,
                 seed: int = 0, epochs: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """E: nine binary hyperplanes trained jointly with ten linear heads."""
    torch.manual_seed(seed)
    xt, yt = torch.from_numpy(xtr.astype(np.float32)), torch.from_numpy(ytr)
    onehot = torch.nn.functional.one_hot(yt, 10).float()
    npos = onehot.sum(0)
    wpos, wneg = 0.5 / npos, 0.5 / (len(yt) - npos)
    enc, head = torch.nn.Linear(xtr.shape[1], 9), torch.nn.Linear(9, 10)
    opt = torch.optim.Adam([*enc.parameters(), *head.parameters()], lr=5e-3)
    for _ in range(epochs):
        for idx in torch.randperm(len(yt)).split(512):
            a = enc(xt[idx])
            soft = torch.sigmoid(a)
            h = (a >= 0).float() + soft - soft.detach()     # straight through
            z, y = head(h), onehot[idx]
            loss = (y * wpos * torch.nn.functional.softplus(-z)
                    + (1 - y) * wneg * torch.nn.functional.softplus(z)).sum()
            opt.zero_grad()
            (loss * len(yt) / len(idx)).backward()
            opt.step()
    with torch.no_grad():
        return ((enc(xt) >= 0).int().numpy(),
                (enc(torch.from_numpy(xte.astype(np.float32))) >= 0).int().numpy())


def one_neuron_grey(xtr, xte, ytr, yte, epochs: int = 300) -> np.ndarray:
    """ref: one balanced logistic neuron per digit on 256 grey cells."""
    xt = torch.from_numpy(xtr.astype(np.float32))
    xe = torch.from_numpy(xte.astype(np.float32))
    out = []
    for d in DIGITS:
        y = torch.from_numpy((ytr == d).astype(np.float32))
        wpos, wneg = 0.5 / y.sum(), 0.5 / (1 - y).sum()
        lin = torch.nn.Linear(xt.shape[1], 1)
        opt = torch.optim.Adam(lin.parameters(), lr=0.05)
        for _ in range(epochs):
            z = lin(xt).squeeze(1)
            loss = (y * wpos * torch.nn.functional.softplus(-z)
                    + (1 - y) * wneg * torch.nn.functional.softplus(z)).sum()
            opt.zero_grad(); loss.backward(); opt.step()
        with torch.no_grad():
            fires = (lin(xe).squeeze(1) > 0).numpy()
        out.append(0.5 * (fires[yte == d].mean() + 1 - fires[yte != d].mean()))
    return np.array(out)


# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--per-digit", action="store_true",
                        help="also pick nine features per digit (F)")
    parser.add_argument("--quiet", action="store_true",
                        help="don't print the greedy steps")
    args = parser.parse_args(argv)
    verbose = not args.quiet

    t0 = time.time()
    gtr, ytr = mnist_grids(True)
    gte, yte = mnist_grids(False)
    # Grey coverage of each cell, for the approaches that pool or project.
    cov_tr = gtr.counts / np.maximum(gtr.k, 1)[:, None, None] ** 2
    cov_te = gte.counts / np.maximum(gte.k, 1)[:, None, None] ** 2
    results: dict[str, dict] = {}

    # A0 and A1 run the pixel path exactly as it shipped: MNIST's own grey
    # image, cropped and block-averaged to 3x3.
    images_tr, _ = load_mnist(True, download=False)
    images_te, _ = load_mnist(False, download=False)
    px_tr, px_te = to_coverage(images_tr), to_coverage(images_te)
    results["A0  3x3 pixels at 0.12 (before)"] = evaluate(
        (px_tr >= INK_THRESHOLD).astype(int), (px_te >= INK_THRESHOLD).astype(int),
        ytr, yte)

    cuts = np.full(9, INK_THRESHOLD)
    for _sweep in range(2):
        for i in range(9):
            best = None
            for t in np.round(np.arange(0.04, 0.62, 0.02), 2):
                trial = cuts.copy()
                trial[i] = t
                s = fast_score(pattern_counts((px_tr >= trial).astype(int), ytr))
                if best is None or s > best[0]:
                    best = (s, t)
            cuts[i] = best[1]
    results["A1  3x3 pixels, per-cell thresholds"] = evaluate(
        (px_tr >= cuts).astype(int), (px_te >= cuts).astype(int), ytr, yte)

    # B: the density features, each cut at its training median.
    g = fx.GRID
    ii, jj = np.indices((g, g))
    masks = [ii < g // 4, ii >= 3 * g // 4, jj < g // 4, jj >= 3 * g // 4,
             (abs(ii - 7.5) < 4) & (abs(jj - 7.5) < 4), abs(ii - jj) <= 2,
             abs(ii + jj - (g - 1)) <= 2, ii < g // 2, ii >= g // 2]
    dens_tr = np.stack([cov_tr[:, m].mean(axis=1) for m in masks], axis=1)
    dens_te = np.stack([cov_te[:, m].mean(axis=1) for m in masks], axis=1)
    med = np.median(dens_tr, axis=0)
    results["B   density features at their medians"] = evaluate(
        (dens_tr >= med).astype(int), (dens_te >= med).astype(int), ytr, yte)

    # C and D: greedy over the candidate features.
    for key, structural in (("C   region pooling (greedy)", False),
                            ("D   structure + regions (greedy)", True)):
        if verbose:
            print(key)
        cands = candidates(gtr, structural=structural)
        vtr = gtr.bits(cands)
        cols = {f: vtr[:, i] for i, f in enumerate(cands)}
        chosen = greedy(cols, ytr, verbose=verbose)
        results[key] = evaluate(gtr.bits(chosen), gte.bits(chosen), ytr, yte)
        results[key]["features"] = chosen

    results["    shipped: features.FEATURES"] = evaluate(
        gtr.bits(), gte.bits(), ytr, yte)

    # E' and E: hyperplanes on the grey 16 x 16 grid.
    ftr, fte = cov_tr.reshape(len(ytr), -1), cov_te.reshape(len(yte), -1)
    mu = ftr.mean(axis=0)
    _, _, vt = np.linalg.svd(ftr[:20000] - mu, full_matrices=False)
    ptr, pte = (ftr - mu) @ vt[:9].T, (fte - mu) @ vt[:9].T
    med = np.median(ptr, axis=0)
    results["E'  PCA, nine hyperplanes (unsupervised)"] = evaluate(
        (ptr >= med).astype(int), (pte >= med).astype(int), ytr, yte)
    btr, bte = learned_bits(ftr, fte, ytr)
    results["E   nine trained hyperplanes (hidden layer)"] = evaluate(btr, bte, ytr, yte)

    if args.per_digit:
        pots, limits = [], []
        cands = candidates(gtr)
        vtr = gtr.bits(cands)
        cols = {f: vtr[:, i] for i, f in enumerate(cands)}
        for d in DIGITS:
            chosen = greedy(cols, ytr, digit=d)
            ctr = pattern_counts(gtr.bits(chosen), ytr)
            cte = pattern_counts(gte.bits(chosen), yte)
            w, b, h = train_digit(ctr, d)
            n = _score(d, w, b, h, program(w, ctr, d), ctr, cte)
            pots.append(n.balanced)
            limits.append(n.limit)
        results["F   nine features per digit (greedy)"] = {
            "pots": np.array(pots), "limit": np.array(limits)}

    results["ref one neuron on 256 grey cells"] = {
        "pots": one_neuron_grey(ftr, fte, ytr, yte)}

    print()
    print("MNIST test split, balanced accuracy of the neuron as the pots realise it")
    print()
    print(f"{'nine inputs':<40} {'mean':>6} {'worst':>6} {'9-bit':>6}   "
          "per digit 0-9")
    print(f"{'':<40} {'':>6} {'':>6} {'limit':>6}")
    print("-" * 106)
    for label, r in results.items():
        print(row(label, r))
    print()
    print("A '9-bit limit' is the best any function of those nine bits could do;")
    print("every row but ref is a 512/512-verified pot program with an 8-step margin.")

    chosen = results["D   structure + regions (greedy)"]["features"]
    shipped = [(f.kind, f.rows, f.cols, f.threshold) for f in fx.FEATURES]
    found = [(f.kind, f.rows, f.cols, f.threshold) for f in chosen]
    print()
    print("D picked, in order:")
    for f in chosen:
        print(f"    {_label(f)}")
    print("features.FEATURES is " + ("exactly this set" if found == shipped
                                     else "NOT this set - update it"))
    print(f"({time.time() - t0:.0f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

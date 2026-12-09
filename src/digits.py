"""
digits.py
=========

The **reprogrammable neuron**: one set of nine relays, retargeted to detect
any digit by loading new weights into digital potentiometers.

The ladder in :mod:`circuit_export` is wired for one function - "is this a
0?" - and its weights came from a small curated dataset built around that
rule, which is why they come out perfectly symmetric. This module learns the
weights from real handwriting instead, one neuron per digit, and turns each
into the register codes an ESP32 writes over I2C.

Data, and two ways to see it
----------------------------
MNIST: 70,000 handwritten digits, 60,000 to train and 10,000 to test. The
relays take nine bits, and there are two libraries, one for each way of
turning a drawing into them - the CYD and the app switch between the two:

* **pixels** (``digit_neurons.json``) - the drawing itself, 3x3. The CYD
  grid is fixed to the drawing area and assumes the digit fills it, while
  MNIST digits sit in a 20x20 box with a margin, so each image is cropped to
  its ink, padded to a square (keeping the aspect ratio, so a "1" stays a
  thin stroke down the middle), block-averaged to 3x3 with exact area
  weights - the same block mean
  :meth:`visualizer.DrawingCanvas.cell_coverage` takes - and thresholded at
  the UI's 0.12. A perceptron on raw input.
* **features** (``digit_neurons_features.json``) - each image is drawn onto
  a 240 x 240 canvas as the CYD would hold it, cut to binary ink at 0.5, and
  put through :mod:`features`: a 16 x 16 grid of the ink, and nine bits that
  say whether the stroke closes a loop, which sides are open, where the
  weight sits. Same relays, same pots, same nine bits on the wire; more
  resolution, and measurements chosen to separate digits.

``feature_study.py`` compares these two with the other candidates.

With only 512 possible inputs, the whole dataset collapses into a table of
how many times each pattern was each digit. Training runs on that table,
weighted by the counts, which is exactly equivalent to training on all 60,000
images and takes a fraction of a second.

Two limits, measured separately
-------------------------------
For each digit the report gives three numbers on the test set:

* **neuron** - what the trained single neuron scores;
* **9-bit limit** - the best *any* function of the nine inputs could score
  (the Bayes-optimal rule, read from the training counts);
* the gap to 100% above the limit is lost to **resolution** - different
  digits that land on the same nine bits - and the gap between neuron and
  limit is lost to **linearity**, what one neuron cannot express.

Scores are balanced accuracy - the mean of the hit rate on the digit and the
reject rate on the other nine - because a detector that never fires would
otherwise score 90%.

Digipot mapping
---------------
Each weight is one channel of an 8-bit divider-mode digipot (257 taps across
0-5 V) with 2.5 V as zero, so one channel carries a signed weight in
-128..+128 steps. A relay contact switches the wiper through a resistor ``R``
into a passive summing node, and a comparator against 2.5 V takes the sign.
With equal resistors the node sits at ``2.5 V + sum / (n + G)`` - the
divisor is always positive, so the sign is exactly the neuron's.

The bias needs more range than a weight - up to the sum of all nine - so it
gets three channels on resistors ``R/8``, ``R/2`` and ``R`` (gains 8, 2, 1):
coarse, medium and fine, reaching 11x a weight's full scale in 1-step
resolution. Nine weights plus three bias channels is twelve channels, three
quad MCP4461s.

Rounding to steps can leave an input exactly on the threshold, where the
comparator decides by noise. So weights are rounded to multiples of 16 steps
and the bias sits half a grid off them: no input can come within 8 steps of
zero. Weights also stay at codes 16-240, off the pots' end codes, so the
CYD's calibration has room to trim them (``WEIGHT_LIMIT``). That leaves 15
levels per weight, which on MNIST costs almost nothing. The app runs the neuron the pots realise, not
the float one it was trained as, so the two can never disagree.

Usage::

    python src/digits.py                    # both libraries, side by side
    python src/digits.py --inputs features  # one library's full report
    python src/digits.py --retrain          # rebuild both from MNIST
    python src/digits.py --digit 5 --inputs features   # one detector in detail
    python src/digits.py --scan             # the CYD's SCAN: ten programs in turn
    python src/digits.py --train-pairs      # SCAN's head-to-head programs
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Sequence

import numpy as np
import torch

import features
from model import GRID_SIZE, N_INPUTS, NeuronInference, RelayNeuron, all_patterns

#: Where torchvision caches MNIST. Ignored by git - it is a download.
ROOT = Path(__file__).resolve().parent.parent      # the repository; this file is in src/
MNIST_ROOT = ROOT / "data"

#: The two ways a drawing becomes the relays' nine inputs.
MODE_PIXELS = "pixels"      # the 3x3 block mean of the drawing, cut at 0.12
MODE_FEATURES = "features"  # features.py: 16x16 ink grid, nine measurements
INPUTS: tuple[str, ...] = (MODE_PIXELS, MODE_FEATURES)

#: The trained libraries: weights, pot codes and statistics for all ten
#: digits, one per input mode. Tracked, like ``relay_neuron.pt``, so the app
#: works without the download.
LIBRARY_PATHS: dict[str, Path] = {
    MODE_PIXELS: ROOT / "models" / "digit_neurons.json",
    MODE_FEATURES: ROOT / "models" / "digit_neurons_features.json",
}
LIBRARY_PATH = LIBRARY_PATHS[MODE_PIXELS]

DIGITS: tuple[int, ...] = tuple(range(10))

#: Binarisation threshold on block coverage - the UI's default.
INK_THRESHOLD = 0.12

#: A pixel counts as ink when finding a digit's bounding box above this.
BBOX_THRESHOLD = 0.1

#: MNIST is drawn onto a canvas this size before the features read it - the
#: sensor canvas a finger's strokes are redrawn onto, so the two match.
CANVAS_SIZE = features.CANVAS

#: 8-bit digipot: 257 taps (codes 0..256), 2.5 V at code 128.
POT_MID = 128
POT_SUPPLY_V = 5.0
POT_LSB_V = POT_SUPPLY_V / 256

#: Gains of the three bias channels (summing resistors R/8, R/2, R).
BIAS_GAINS: tuple[int, ...] = (8, 2, 1)

#: Weights sit on multiples of this many steps, and the bias half a grid off
#: them, so every input clears the threshold by at least 8 steps - room for
#: the pots' nonlinearity and 0.1% summing resistors. With WEIGHT_LIMIT that
#: is 15 levels per weight; the report shows what it costs. See :func:`program`.
WEIGHT_GRID = 16

#: The largest weight, in steps from mid-scale: codes 16-240, never 0 or 256.
#: The 5 kOhm MCP4461 is up to 6 LSB off at its ends (zero- and full-scale
#: error), and the CYD's calibration trims a channel by moving its code -
#: which a code already at 0 or 256 has no room to do. 15 levels per weight.
WEIGHT_LIMIT = POT_MID - WEIGHT_GRID

#: How far below zero training holds the bias, in logit units.
BLANK_MARGIN = 0.5

#: Loss curve points kept per digit - enough to draw, small enough to track.
HISTORY_POINTS = 200


# --------------------------------------------------------------------------
# MNIST -> the CYD's canvas -> nine bits
# --------------------------------------------------------------------------

def pattern_index(bits: Sequence[int] | np.ndarray) -> int:
    """Row of *bits* in :func:`model.all_patterns` - P0 is the high bit."""
    value = 0
    for bit in np.asarray(bits, dtype=int).reshape(-1):
        value = (value << 1) | int(bit)
    return value


def _area_weights(start: np.ndarray, side: np.ndarray, size: int) -> np.ndarray:
    """Overlap of each pixel with each third of ``[start, start + side)``.

    Shape ``(N, 3, size)``: row ``k`` holds, for every pixel ``[p, p + 1)``,
    how much of it falls inside the ``k``-th third. Contracting an image with
    these on both axes gives the exact area mean of each block, including the
    fractional pixels at the edges - so no resampling step blurs the strokes.
    """
    pixels = np.arange(size, dtype=np.float64)
    third = side / GRID_SIZE
    weights = np.empty((len(start), GRID_SIZE, size))
    for k in range(GRID_SIZE):
        lo = (start + k * third)[:, None]
        hi = (start + (k + 1) * third)[:, None]
        weights[:, k, :] = np.clip(np.minimum(hi, pixels + 1)
                                   - np.maximum(lo, pixels), 0.0, 1.0)
    return weights


def _ink_squares(images: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``(row0, col0, side)`` per image: the centred square around its ink."""
    height, width = images.shape[1:]
    ink = images > BBOX_THRESHOLD
    rows, cols = ink.any(axis=2), ink.any(axis=1)
    top = rows.argmax(axis=1)
    bottom = height - rows[:, ::-1].argmax(axis=1)
    left = cols.argmax(axis=1)
    right = width - cols[:, ::-1].argmax(axis=1)
    side = np.maximum(bottom - top, right - left).astype(np.float64)
    return (top + bottom) / 2 - side / 2, (left + right) / 2 - side / 2, side


def to_coverage(images: np.ndarray) -> np.ndarray:
    """Reduce ``(N, H, W)`` images in [0, 1] to ``(N, 9)`` block coverage.

    Each image is cropped to its ink and padded to a centred square, then
    block-averaged - the drawing the CYD would see if the digit filled it.
    """
    images = np.asarray(images, dtype=np.float64)
    n, height, width = images.shape
    row0, col0, side = _ink_squares(images)
    wr = _area_weights(row0, side, height)
    wc = _area_weights(col0, side, width)
    sums = np.einsum("nah,nhw,nbw->nab", wr, images, wc)
    return (sums / (side[:, None, None] / GRID_SIZE) ** 2).reshape(n, N_INPUTS)


def to_canvas(image: np.ndarray, size: int = CANVAS_SIZE) -> np.ndarray:
    """One image drawn as the CYD would see it: its ink square filling *size*.

    Used to put real handwriting on the drawing panel; it is :func:`render`,
    so a sample lands on the features it was counted under.
    """
    return render(np.asarray(image)[None], size)[0]


def render(images: np.ndarray, size: int = CANVAS_SIZE) -> np.ndarray:
    """``(N, H, W)`` images -> ``(N, size, size)`` canvases, ink filling them.

    The same crop and padding as :func:`to_coverage`, resampled bilinearly,
    so a canvas's block mean lands on the 3x3 pattern the dataset counted.
    """
    images = np.asarray(images, dtype=np.float64)
    n = len(images)
    row0, col0, side = _ink_squares(images)
    centres = (np.arange(size) + 0.5) / size * side[:, None] - 0.5
    # A one-pixel zero border, so taps just outside the image read as paper.
    padded = np.pad(images, ((0, 0), (1, 1), (1, 1)))

    def taps(coords: np.ndarray, limit: int) -> tuple[np.ndarray, np.ndarray]:
        base = np.floor(coords)
        return np.clip(base.astype(int) + 1, 0, limit - 2), coords - base

    r, fr = taps(row0[:, None] + centres, padded.shape[1])
    c, fc = taps(col0[:, None] + centres, padded.shape[2])
    n_ = np.arange(n)[:, None, None]
    rr, cc = r[:, :, None], c[:, None, :]
    fc_, fr_ = fc[:, None, :], fr[:, :, None]
    top_ = padded[n_, rr, cc] * (1 - fc_) + padded[n_, rr, cc + 1] * fc_
    bottom_ = padded[n_, rr + 1, cc] * (1 - fc_) + padded[n_, rr + 1, cc + 1] * fc_
    return np.clip(top_ * (1 - fr_) + bottom_ * fr_, 0.0, 1.0)


def mnist_grids(train: bool, *, download: bool = True,
                batch: int = 100) -> tuple[features.Grids, np.ndarray]:
    """One MNIST split as the CYD would see it: ``(grids, labels)``.

    Every image is drawn onto a 240 x 240 canvas filling it, cut at 0.5 to
    the binary ink the CYD's touch canvas holds, and reduced to the 16 x 16
    cell counts the features read. Rendering 70,000 canvases takes a few
    minutes, so the counts are cached next to the download, with the
    constants they depend on: a cache made under others is rebuilt.
    """
    cache = MNIST_ROOT / f"grids_{'train' if train else 'test'}_{CANVAS_SIZE}.npz"
    made_under = np.array(json.dumps(grid_constants(), sort_keys=True))
    if cache.exists():
        z = np.load(cache)
        if "constants" in z.files and z["constants"] == made_under:
            return (features.Grids(z["counts"].astype(np.int64), z["k"],
                                   z["width"], z["height"]), z["labels"])
    images, labels = load_mnist(train, download=download)
    parts = []
    for start in range(0, len(images), batch):
        canvases = features.binarise(render(images[start:start + batch]))
        parts.append(features.grids(canvases))
    g = features.Grids(*(np.concatenate([getattr(p, f) for p in parts])
                         for f in ("counts", "k", "width", "height")))
    # A cell holds up to k * k ink pixels: 225 at 240 px, more on a bigger
    # canvas, where uint8 would wrap.
    counts = g.counts.astype(np.uint8 if g.counts.max() < 256 else np.uint16)
    np.savez_compressed(cache, counts=counts, k=g.k, width=g.width,
                        height=g.height, labels=labels, constants=made_under)
    return g, labels


def grid_constants() -> dict:
    """Everything the cached MNIST cell counts depend on."""
    return {"canvas": CANVAS_SIZE, "bbox_threshold": BBOX_THRESHOLD,
            "ink_cut": features.INK_CUT, "grid": features.GRID}


def sample_image(digit: int, bits: Sequence[int], *, size: int = CANVAS_SIZE,
                 threshold: float = INK_THRESHOLD,
                 inputs: str = MODE_PIXELS) -> np.ndarray | None:
    """A real test-set *digit* whose nine inputs are *bits*, drawn at *size*.

    Picks the first one that lands on *bits* both as counted and as the
    canvas will reduce it, so the drawing and the dataset agree.
    """
    want = np.asarray(bits, dtype=int)
    if inputs == MODE_FEATURES:
        grids, labels = mnist_grids(False)
        hits = np.flatnonzero((labels == digit)
                              & (grids.bits() == want).all(axis=1))
        images, _ = load_mnist(False)
        for index in hits[:20]:
            canvas = to_canvas(images[index], size)
            if np.array_equal(features.bits_of(canvas), want):
                return canvas
        return None
    images, labels = load_mnist(False)
    for image in images[labels == digit]:
        canvas = to_canvas(image, size)
        cell = size // GRID_SIZE
        blocks = canvas[:cell * GRID_SIZE, :cell * GRID_SIZE].reshape(
            GRID_SIZE, cell, GRID_SIZE, cell).mean(axis=(1, 3)).reshape(-1)
        if np.array_equal((blocks >= threshold).astype(int), want):
            return canvas
    return None


def mnist_bits(train: bool, inputs: str, *,
               download: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """``(bits, labels)``: one MNIST split as the relays would see it."""
    if inputs == MODE_FEATURES:
        grids, labels = mnist_grids(train, download=download)
        return grids.bits(), labels
    images, labels = load_mnist(train, download=download)
    return (to_coverage(images) >= INK_THRESHOLD).astype(int), labels


def load_mnist(train: bool, *, download: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """``(images, labels)`` for one MNIST split, images scaled to [0, 1]."""
    from torchvision.datasets import MNIST

    split = MNIST(str(MNIST_ROOT), train=train, download=download)
    return split.data.numpy().astype(np.float64) / 255.0, split.targets.numpy()


def pattern_counts(bits: np.ndarray, labels: np.ndarray) -> np.ndarray:
    """``(2**k, 10)`` table: how many images of each digit land on each pattern.

    *bits* is ``(N, k)``, one row of inputs per image - ``(N, 9)`` for the
    relays. Rows follow :func:`model.all_patterns` and :func:`pattern_index`:
    the first bit is the high one.
    """
    bits = np.asarray(bits, dtype=np.int64)
    k = bits.shape[1]
    index = bits @ (1 << np.arange(k - 1, -1, -1))
    counts = np.zeros((2 ** k, len(DIGITS)), dtype=np.int64)
    np.add.at(counts, (index, labels), 1)
    return counts


# --------------------------------------------------------------------------
# Training on the count table
# --------------------------------------------------------------------------

def train_digit(counts: np.ndarray, digit: int, *, epochs: int = 3000,
                lr: float = 0.05, weight_decay: float = 1e-3,
                seed: int = 7) -> tuple[np.ndarray, float, list[float]]:
    """Train the one-vs-rest neuron for *digit* on the pattern counts.

    The loss is binary cross-entropy over every image, grouped by pattern:
    each of the 512 rows is weighted by how many positives and negatives
    landed on it. Positives and negatives each carry half the total weight,
    which makes the loss target balanced accuracy - the digit is one in ten,
    and an unweighted loss would learn to never fire.

    The bias is held below zero. MNIST has no blank images, so nothing in
    the data stops a detector firing on an empty canvas - the "1" learned
    to fire *unless* ink lands outside the middle column, which a blank
    canvas satisfies - and on the bench that is a lamp lit with nothing
    drawn. With the bias negative, a blank frame always reads as no digit.
    """
    torch.manual_seed(seed + digit)
    x = torch.from_numpy(all_patterns())
    pos = torch.from_numpy(counts[:, digit].astype(np.float32))
    neg = torch.from_numpy((counts.sum(axis=1) - counts[:, digit]).astype(np.float32))
    pos, neg = pos / pos.sum(), neg / neg.sum()

    model = RelayNeuron()
    optimiser = torch.optim.Adam(model.parameters(), lr=lr)
    history: list[float] = []
    for _ in range(epochs):
        optimiser.zero_grad()
        z = model(x)
        loss = 0.5 * ((pos * torch.nn.functional.softplus(-z)).sum()
                      + (neg * torch.nn.functional.softplus(z)).sum())
        # Decay the weights, not the bias: small weights are what fit the
        # digipot's range, and the bias has three channels of its own.
        (loss + weight_decay * model.linear.weight.pow(2).sum()).backward()
        optimiser.step()
        with torch.no_grad():
            model.linear.bias.clamp_(max=-BLANK_MARGIN)
        history.append(float(loss.item()))

    stride = max(len(history) // HISTORY_POINTS, 1)
    return model.weights, model.bias, history[::stride]


# --------------------------------------------------------------------------
# Digipot codes
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class PotProgram:
    """What the ESP32 writes: nine weight channels and three bias channels.

    Codes are *signed* steps from mid-scale, -128..+128; :meth:`registers`
    gives the 0..256 values the MCP4461 actually takes. ``lsb`` is the weight
    one step is worth, so ``code * lsb`` recovers the weight.
    """

    weight_codes: tuple[int, ...]
    bias_codes: tuple[int, ...]
    lsb: float

    def registers(self) -> list[int]:
        """Wiper registers in channel order: W1..W9, then the bias channels."""
        return [POT_MID + c for c in self.weight_codes + self.bias_codes]

    @property
    def bias_steps(self) -> int:
        """The bias in weight steps, after the channel gains."""
        return sum(g * c for g, c in zip(BIAS_GAINS, self.bias_codes))

    def node_steps(self, bits: Sequence[int] | np.ndarray) -> int:
        """Current into the summing node, in weight steps: the neuron's ``z``."""
        x = np.asarray(bits, dtype=int).reshape(-1)
        return int(np.dot(x, self.weight_codes)) + self.bias_steps

    def node_mv(self, bits: Sequence[int] | np.ndarray) -> float:
        """Node voltage minus 2.5 V, in mV, for the passive summing node.

        Every connected channel's resistor loads the node, so the divisor is
        the lit weights plus the bias gains - always positive, which is why
        the sign survives.
        """
        x = np.asarray(bits, dtype=int).reshape(-1)
        load = int(x.sum()) + sum(BIAS_GAINS)
        return self.node_steps(x) * POT_LSB_V * 1000.0 / load

    def fires(self, bits: Sequence[int] | np.ndarray) -> bool:
        return self.node_steps(bits) > 0


    @property
    def weights(self) -> np.ndarray:
        """The weights this program realises - what the app should run."""
        return np.array(self.weight_codes, dtype=np.float64) * self.lsb

    @property
    def bias(self) -> float:
        return self.bias_steps * self.lsb


def split_bias(steps: int) -> tuple[int, ...]:
    """Spread a bias across the coarse, medium and fine channels.

    Each channel rounds what the one above could not reach, so the fine
    channel ends within one step and any bias up to 11 x 128 is exact.
    """
    remaining, codes = steps, []
    for gain in BIAS_GAINS:
        code = int(np.clip(round(remaining / gain), -POT_MID, POT_MID))
        codes.append(code)
        remaining -= gain * code
    return tuple(codes)


def program(weights: Sequence[float], counts: np.ndarray, digit: int, *,
            grid: int = WEIGHT_GRID) -> PotProgram:
    """Quantise a trained neuron into pot codes with a guaranteed margin.

    Rounding a neuron to integer steps can leave an input sitting exactly on
    the threshold, and a comparator at 0 V decides that input by noise. So
    the weights are rounded to multiples of *grid* steps and the bias to an
    odd multiple of half a grid step: every sum of weights is then a multiple
    of *grid*, and no input can come within ``grid / 2`` steps of zero.

    The scale and the bias are then chosen on the training counts: a few
    scales for the weights, and every representable bias, keeping whichever
    scores best. That tunes the threshold on the metric that matters rather
    than on the cross-entropy the training minimised.
    """
    w = np.asarray(weights, dtype=np.float64)
    x = all_patterns().astype(int)
    peak = float(np.abs(w).max()) or 1.0
    reach = sum(BIAS_GAINS) * POT_MID
    offsets = np.arange(-reach // grid, reach // grid) * grid + grid // 2
    # A blank frame sums to the bias alone: keep it negative, so the lamp
    # stays dark when nothing is drawn (see train_digit).
    offsets = offsets[offsets < 0]

    best = None
    for top in range(WEIGHT_LIMIT, POT_MID // 2 - 1, -grid):
        lsb = peak / top
        codes = np.clip(np.round(w / lsb / grid) * grid,
                        -WEIGHT_LIMIT, WEIGHT_LIMIT).astype(int)
        sums = x @ codes
        for offset in offsets:
            score = balanced(fire_table(sums + offset > 0, counts), digit)
            if best is None or score > best[0] + 1e-12:
                best = (score, lsb, codes, int(offset))
    _score, lsb, codes, offset = best
    return PotProgram(tuple(int(c) for c in codes), split_bias(offset), lsb)


@dataclass(frozen=True)
class ProgramCheck:
    """A pot program's node, taken over all 512 inputs."""

    agree: int                 # node sign vs the realised float neuron
    margin_steps: int          # smallest |node| in weight steps
    margin_mv: float           # the same at the passive node, in mV
    tightest: tuple[int, ...]  # the input that sets it


def check_program(prog: PotProgram) -> ProgramCheck:
    """Does the integer node give the realised neuron's answer everywhere?

    The float side is :attr:`PotProgram.weights` - what the app runs - so a
    disagreement would mean the twin shows a verdict the pots cannot give.
    """
    w, b = prog.weights, prog.bias
    agree, best = 0, None
    for bits in product((0, 1), repeat=N_INPUTS):
        agree += prog.fires(bits) == (float(np.dot(w, bits)) + b > 0)
        steps = abs(prog.node_steps(bits))
        if best is None or steps < best[0]:
            best = (steps, abs(prog.node_mv(bits)), bits)
    return ProgramCheck(agree, best[0], best[1], tuple(best[2]))


# --------------------------------------------------------------------------
# Scoring
# --------------------------------------------------------------------------

def fire_table(fires: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """Fraction of each digit's images the detector fires on, shape ``(10,)``."""
    return (counts * fires[:, None]).sum(axis=0) / counts.sum(axis=0)


def balanced(rates: np.ndarray, digit: int) -> float:
    """Mean of the hit rate on *digit* and the reject rate on the rest.

    The rest are weighted by their share of the split, not equally.
    """
    return 0.5 * (rates[digit] + 1.0 - float(np.delete(rates, digit).mean()))


def bayes_fires(train: np.ndarray, digit: int) -> np.ndarray:
    """The best possible detector of the nine bits for *digit*, from the counts.

    Fire on a pattern exactly when it is more typical of the digit than of
    the rest - each side normalised by its own total, matching the balanced
    score. No function of the nine inputs can do better on these data.
    """
    pos = train[:, digit] / train[:, digit].sum()
    rest = train.sum(axis=1) - train[:, digit]
    return pos > rest / rest.sum()


def pair_separability(counts: np.ndarray) -> np.ndarray:
    """``(10, 10)``: best balanced accuracy telling digit *i* from digit *j*.

    0.5 means the two digits land on the nine bits identically, 1.0 that
    they never share a pattern. This is resolution alone - it holds for any
    classifier, not just a neuron.
    """
    p = counts / counts.sum(axis=0)
    out = np.ones((len(DIGITS), len(DIGITS)))
    for i in DIGITS:
        for j in DIGITS:
            if i != j:
                out[i, j] = 0.5 * np.maximum(p[:, i], p[:, j]).sum()
    return out


# --------------------------------------------------------------------------
# The library
# --------------------------------------------------------------------------

@dataclass
class DigitNeuron:
    """One detector: as trained, as the pots realise it, and how both score.

    The app runs the *realised* neuron - :attr:`weights` and :attr:`bias`
    are the pot codes scaled back - so the twin, the pots and the verdict
    agree by construction. The trained float neuron is kept to show what
    quantisation cost.
    """

    digit: int
    trained_weights: np.ndarray
    trained_bias: float
    loss_history: list[float]
    pots: PotProgram
    check: ProgramCheck
    fire_rates: np.ndarray      # realised neuron, test split, per digit
    balanced: float             # realised neuron, test split
    trained_balanced: float     # float neuron, test split
    limit: float                # Bayes-optimal 9-bit detector, test split

    @property
    def weights(self) -> np.ndarray:
        return self.pots.weights

    @property
    def bias(self) -> float:
        return self.pots.bias

    def inference(self) -> NeuronInference:
        """This neuron as the app's inference engine."""
        model = RelayNeuron()
        with torch.no_grad():
            model.linear.weight.copy_(torch.tensor(self.weights, dtype=torch.float32)
                                      .reshape(1, -1))
            model.linear.bias.fill_(self.bias)
        engine = NeuronInference(model, target=str(self.digit))
        engine.training = {
            "loss_history": list(self.loss_history),
            "epochs": len(self.loss_history),
            "final_loss": self.loss_history[-1],
            "balanced": self.balanced,
            "limit": self.limit,
        }
        return engine


@dataclass
class DigitLibrary:
    """Ten detectors, the counts they were trained on, and how they compare.

    *inputs* says what the nine bits mean - :data:`MODE_PIXELS` or
    :data:`MODE_FEATURES` - and so how a drawing must be reduced before these
    weights see it.
    """

    neurons: dict[int, DigitNeuron]
    train_counts: np.ndarray
    test_counts: np.ndarray
    inputs: str = MODE_PIXELS

    @property
    def input_names(self) -> tuple[str, ...]:
        return input_names(self.inputs)

    def __getitem__(self, digit: int) -> DigitNeuron:
        return self.neurons[digit]

    def pattern_split(self, bits: Sequence[int]) -> tuple[int, np.ndarray]:
        """How the training images on these nine bits divide among digits."""
        row = self.train_counts[pattern_index(bits)]
        total = int(row.sum())
        return total, row / max(total, 1)

    def requantize(self) -> None:
        """Quantise every stored neuron's trained weights again."""
        for digit, n in self.neurons.items():
            self.neurons[digit] = _score(
                digit, n.trained_weights, n.trained_bias, n.loss_history,
                program(n.trained_weights, self.train_counts, digit),
                self.train_counts, self.test_counts)

    def retrain(self, digit: int) -> DigitNeuron:
        """Retrain one detector from the stored counts - no download needed."""
        weights, bias, history = train_digit(self.train_counts, digit)
        self.neurons[digit] = _score(
            digit, weights, bias, history,
            program(weights, self.train_counts, digit),
            self.train_counts, self.test_counts)
        return self.neurons[digit]

    @property
    def separability(self) -> np.ndarray:
        return pair_separability(self.train_counts + self.test_counts)

    # -- persistence -----------------------------------------------------

    def to_json(self) -> dict:
        if self.inputs == MODE_FEATURES:
            head = {"dataset": "MNIST (60k train / 10k test)",
                    "inputs": MODE_FEATURES,
                    "preprocess": "features.py: 240 px canvas, 16x16 ink grid, "
                                  "9 features",
                    **feature_signature()}
        else:
            head = {"dataset": "MNIST (60k train / 10k test)",
                    "preprocess": "crop to ink, pad to square, 3x3 area mean",
                    "ink_threshold": INK_THRESHOLD}
        return {
            **head,
            "bias_gains": list(BIAS_GAINS),
            "weight_grid": WEIGHT_GRID,
            "train_counts": self.train_counts.tolist(),
            "test_counts": self.test_counts.tolist(),
            "neurons": [{
                "digit": n.digit,
                "trained_weights": [float(v) for v in n.trained_weights],
                "trained_bias": n.trained_bias,
                "loss_history": n.loss_history,
                "weight_codes": list(n.pots.weight_codes),
                "bias_codes": list(n.pots.bias_codes),
                "lsb": n.pots.lsb,
            } for n in self.neurons.values()],
        }

    def save(self, path: Path | None = None) -> None:
        path = LIBRARY_PATHS[self.inputs] if path is None else path
        path.write_text(json.dumps(self.to_json(), separators=(",", ":")),
                        encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None = None, *,
             inputs: str = MODE_PIXELS) -> "DigitLibrary":
        path = LIBRARY_PATHS[inputs] if path is None else path
        data = json.loads(path.read_text(encoding="utf-8"))
        stored = data.get("inputs", MODE_PIXELS)
        if stored != inputs:
            # Fed the other mode's nine bits, these weights would be wrong.
            raise ValueError(f"{path.name} is a {stored} library, not {inputs}")
        if inputs == MODE_FEATURES and any(
                data.get(key) != value for key, value in feature_signature().items()):
            # Weights trained on other features would run - and be wrong.
            raise ValueError(f"{path.name} was not trained on features.FEATURES "
                             "and this sensor; run python src/digits.py --retrain "
                             "--inputs features")
        train = np.array(data["train_counts"], dtype=np.int64)
        test = np.array(data["test_counts"], dtype=np.int64)
        neurons = {}
        for entry in data["neurons"]:
            pots = PotProgram(tuple(entry["weight_codes"]),
                              tuple(entry["bias_codes"]), entry["lsb"])
            neurons[entry["digit"]] = _score(
                entry["digit"], np.array(entry["trained_weights"]),
                entry["trained_bias"], entry["loss_history"], pots, train, test)
        return cls(neurons, train, test, inputs)

    @classmethod
    def build(cls, inputs: str = MODE_PIXELS, *, download: bool = True,
              verbose: bool = False) -> "DigitLibrary":
        """Reduce MNIST to pattern counts and train all ten detectors."""
        if verbose:
            print(f"Reducing MNIST to nine {inputs} ...")
        train = pattern_counts(*mnist_bits(True, inputs, download=download))
        test = pattern_counts(*mnist_bits(False, inputs, download=download))
        return cls.train(train, test, inputs=inputs, verbose=verbose)

    @classmethod
    def train(cls, train: np.ndarray, test: np.ndarray, *, inputs: str = MODE_PIXELS,
              verbose: bool = False) -> "DigitLibrary":
        """Train all ten detectors on existing counts - no download needed."""
        neurons = {}
        for digit in DIGITS:
            weights, bias, history = train_digit(train, digit)
            neurons[digit] = _score(digit, weights, bias, history,
                                    program(weights, train, digit), train, test)
            if verbose:
                print(f"  trained {digit}: balanced "
                      f"{neurons[digit].balanced * 100:.1f}%")
        return cls(neurons, train, test, inputs)

    @classmethod
    def load_or_build(cls, inputs: str = MODE_PIXELS, *, rebuild: bool = False,
                      verbose: bool = True) -> "DigitLibrary":
        path = LIBRARY_PATHS[inputs]
        if path.exists() and not rebuild:
            return cls.load(inputs=inputs)
        library = cls.build(inputs, verbose=verbose)
        library.save()
        return library


def _score(digit: int, weights: np.ndarray, bias: float, history: list[float],
           pots: PotProgram, train: np.ndarray, test: np.ndarray) -> DigitNeuron:
    x = all_patterns().astype(np.float64)
    rates = fire_table(x @ pots.weights + pots.bias > 0, test)
    trained = fire_table(x @ weights + bias > 0, test)
    return DigitNeuron(
        digit=digit, trained_weights=np.asarray(weights, dtype=np.float64),
        trained_bias=float(bias), loss_history=list(history), pots=pots,
        check=check_program(pots), fire_rates=rates,
        balanced=balanced(rates, digit),
        trained_balanced=balanced(trained, digit),
        limit=balanced(fire_table(bayes_fires(train, digit), test), digit))


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def feature_signature() -> dict:
    """What a feature library records about its inputs, to refuse stale
    weights: every feature and its threshold, and the constants that turn
    a canvas into the grid they read."""
    return {
        "features": [[f.name, f.kind, list(f.rows), list(f.cols), f.threshold]
                     for f in features.FEATURES],
        "sensor": {**grid_constants(),
                   "ink_cell": [features.INK_NUM, features.INK_DEN]},
    }


def input_names(inputs: str) -> tuple[str, ...]:
    """What each of the nine bits is called in this input mode."""
    if inputs == MODE_FEATURES:
        return tuple(f.name for f in features.FEATURES)
    return tuple(f"P{i}" for i in range(N_INPUTS))


def format_grid(values: Sequence[float], fmt: str = "{:+6.2f}") -> list[str]:
    return ["  ".join(fmt.format(values[r * GRID_SIZE + c])
                      for c in range(GRID_SIZE)) for r in range(GRID_SIZE)]


def format_report(library: DigitLibrary) -> str:
    what = ("the nine features" if library.inputs == MODE_FEATURES
            else "3x3 pixels")
    lines = [
        f"MNIST through {what}, one detector per digit (test split, balanced)",
        "",
        "        trained  on pots  9-bit limit lost to    lost to     pots   margin",
        "digit   (float)  (4-bit)  any model   resolution linearity  vs float  steps",
        "-" * 76,
    ]
    for n in library.neurons.values():
        lines.append(
            f"  {n.digit}     {n.trained_balanced * 100:5.1f}%   {n.balanced * 100:5.1f}%"
            f"    {n.limit * 100:5.1f}%     {(1 - n.limit) * 100:5.1f}%"
            f"     {max(n.limit - n.balanced, 0) * 100:5.1f}%    "
            f"{n.check.agree}/512   {n.check.margin_steps:3d}")
    sep = library.separability
    pairs = sorted(((sep[i, j], i, j) for i in DIGITS for j in DIGITS if i < j))
    lines += ["", "Hardest pairs to tell apart on nine bits (best possible, any classifier):"]
    lines += [f"  {i} vs {j}   {s * 100:5.1f}%" for s, i, j in pairs[:6]]
    return "\n".join(lines)


def format_digit(library: DigitLibrary, digit: int) -> str:
    n = library[digit]
    lines = [f'Detector for "{digit}" ({library.inputs})', "",
             "input          trained  on pots  code (steps from 2.5 V)"]
    for i, name in enumerate(library.input_names):
        lines.append(f"  {i}  {name:<9} {n.trained_weights[i]:+7.2f}  "
                     f"{n.weights[i]:+7.2f}  {n.pots.weight_codes[i]:+5d}")
    lines += [f"  bias         {n.trained_bias:+7.2f}  {n.bias:+7.2f}"]
    lines += [f"  bias x8 {n.pots.bias_codes[0]:+d}  x2 {n.pots.bias_codes[1]:+d}"
              f"  x1 {n.pots.bias_codes[2]:+d}  = {n.pots.bias_steps:+d} steps",
              f"  registers {' '.join(f'{r:3d}' for r in n.pots.registers())}",
              "",
              f"512 inputs     {n.check.agree}/512 node sign = realised neuron",
              f"tightest input {''.join(map(str, n.check.tightest))}: "
              f"{n.check.margin_steps} steps from the threshold"
              f" ({n.check.margin_mv:.1f} mV at a passive node)",
              "",
              f"test, balanced  float {n.trained_balanced * 100:.1f}%  "
              f"pots {n.balanced * 100:.1f}%  9-bit limit {n.limit * 100:.1f}%",
              "", "fires on (test split)"]
    lines += [f"  {d}  {'#' * round(r * 40):<40} {r * 100:5.1f}%"
              for d, r in enumerate(n.fire_rates)]
    return "\n".join(lines)


def format_comparison(pixels: DigitLibrary, feats: DigitLibrary) -> str:
    """The two libraries side by side: same relays, different nine bits."""
    lines = [
        "The same nine relays, two ways of filling them (MNIST test, balanced)",
        "",
        "         3x3 pixels         nine features",
        "digit   neuron  limit      neuron  limit     gain",
        "-" * 52,
    ]
    for d in DIGITS:
        a, b = pixels[d], feats[d]
        lines.append(f"  {d}     {a.balanced * 100:5.1f}%  {a.limit * 100:5.1f}%"
                     f"     {b.balanced * 100:5.1f}%  {b.limit * 100:5.1f}%"
                     f"    {(b.balanced - a.balanced) * 100:+5.1f}")
    mean = lambda lib, key: np.mean([getattr(lib[d], key) for d in DIGITS]) * 100
    worst = lambda lib: min(lib[d].balanced for d in DIGITS) * 100
    lines += ["-" * 52,
              f"  mean  {mean(pixels, 'balanced'):5.1f}%  {mean(pixels, 'limit'):5.1f}%"
              f"     {mean(feats, 'balanced'):5.1f}%  {mean(feats, 'limit'):5.1f}%"
              f"    {mean(feats, 'balanced') - mean(pixels, 'balanced'):+5.1f}",
              f"  worst {worst(pixels):5.1f}%             {worst(feats):5.1f}%",
              "",
              "'limit' is the best any function of those nine bits could score."]
    return "\n".join(lines)


# --------------------------------------------------------------------------
# SCAN: the ten programs in turn, and head-to-heads between them
# --------------------------------------------------------------------------

#: The head-to-head programs SCAN settles more than one MATCH with, trained
#: on the feature library's counts. Tracked, like the libraries.
PAIRS_PATH = ROOT / "models" / "digit_pairs_features.json"

#: Every pair of digits, ``a < b``, in the order ``programs.h`` lists them.
PAIRS: tuple[tuple[int, int], ...] = tuple(
    (a, b) for a in DIGITS for b in DIGITS if a < b)


def train_pair(counts: np.ndarray, a: int, b: int) -> PotProgram:
    """The head-to-head program "*a* rather than *b*": MATCH lit for *a*.

    Trained and quantised exactly as a detector is, with *a* the digit and
    *b* the rest, on the two digits' counts alone: it is only ever asked
    about a drawing both their detectors matched.
    """
    pair = counts[:, [a, b]]
    weights, _bias, _history = train_digit(pair, 0)
    return program(weights, pair, 0)


def train_pairs(library: DigitLibrary) -> dict[tuple[int, int], PotProgram]:
    return {(a, b): train_pair(library.train_counts, a, b) for a, b in PAIRS}


def save_pairs(pairs: dict[tuple[int, int], PotProgram],
               path: Path = PAIRS_PATH) -> None:
    path.write_text(json.dumps({
        "source": "digits.py --train-pairs: a detector for a against b, "
                  "trained on the feature library's counts of the two",
        **feature_signature(),
        "pairs": [{"digits": [a, b], "weight_codes": list(p.weight_codes),
                   "bias_codes": list(p.bias_codes), "lsb": p.lsb}
                  for (a, b), p in pairs.items()],
    }, separators=(",", ":")), encoding="utf-8")


def load_pairs(path: Path = PAIRS_PATH) -> dict[tuple[int, int], PotProgram]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if any(data.get(key) != value for key, value in feature_signature().items()):
        # Head-to-heads trained on other features would run - and be wrong.
        raise ValueError(f"{path.name} was not trained on features.FEATURES "
                         "and this sensor; run python src/digits.py --train-pairs")
    return {(e["digits"][0], e["digits"][1]):
            PotProgram(tuple(e["weight_codes"]), tuple(e["bias_codes"]), e["lsb"])
            for e in data["pairs"]}


def pots_fire(pots: PotProgram) -> np.ndarray:
    """``(512,)``: where *pots* lights MATCH, in :func:`model.all_patterns`
    order - the pots' integer sum, as the CYD and the board compute it."""
    x = all_patterns().astype(int)
    return x @ np.array(pots.weight_codes) + pots.bias_steps > 0


def program_fires(library: DigitLibrary) -> np.ndarray:
    """``(512, 10)``: which digit programs light MATCH on each pattern."""
    return np.stack([pots_fire(library[d].pots) for d in DIGITS], axis=1)


def scan_answers(fires: np.ndarray,
                 pair_fires: dict[tuple[int, int], np.ndarray] | None = None,
                 order: Sequence[int] = DIGITS) -> np.ndarray:
    """``(512,)``: what the CYD's SCAN reads on each pattern, -1 for no digit.

    All ten programs are asked. The first match in *order* holds, and each
    later one challenges it through their head-to-head program in
    *pair_fires*; without them, the first match is the answer.
    """
    answers = np.full(len(fires), -1)
    for p, row in enumerate(fires):
        for d in order:
            if not row[d]:
                continue
            if answers[p] < 0:
                answers[p] = d
            elif pair_fires is None:
                break
            else:
                a, b = sorted((int(answers[p]), d))
                answers[p] = a if pair_fires[(a, b)][p] else b
    return answers


def format_scan(library: DigitLibrary,
                pairs: dict[tuple[int, int], PotProgram]) -> str:
    """SCAN on the CYD: the ten programs through one neuron in turn, and the
    head-to-heads when more than one matches."""
    fires = program_fires(library)
    answers = scan_answers(fires, {k: pots_fire(p) for k, p in pairs.items()})
    first = scan_answers(fires)
    test = library.test_counts
    total, n = test.sum(axis=0), test.sum()
    right = lambda ans: np.array([test[ans == d, d].sum() for d in DIGITS])
    ok, ok_first = right(answers), right(first)
    none = test[answers == -1].sum(axis=0)
    share = lambda part, whole: f"{part / whole * 100:5.1f}%"
    lines = [
        "SCAN through the nine features (MNIST test split): all ten programs",
        "asked, and head-to-head programs settle more than one MATCH",
        "",
        "        with head-to-heads                  first MATCH",
        "digit   read right  as another  no digit    alone",
        "-" * 50,
    ]
    for d in DIGITS:
        lines.append(f"  {d}       {share(ok[d], total[d])}      "
                     f"{share(total[d] - ok[d] - none[d], total[d])}      "
                     f"{share(none[d], total[d])}     {share(ok_first[d], total[d])}")
    lines += ["-" * 50,
              f"  all     {share(ok.sum(), n)}      "
              f"{share(n - ok.sum() - none.sum(), n)}      "
              f"{share(none.sum(), n)}     {share(ok_first.sum(), n)}"]
    # The best any rule of the nine bits can do reading all ten at once:
    # each pattern called for its commonest digit in training.
    best = test[np.arange(len(test)), library.train_counts.argmax(axis=1)].sum()
    matched = fires.sum(axis=1)
    duels = np.maximum(matched - 1, 0)
    lines += ["",
              f"{share(test[matched > 1].sum(), n).strip()} of the digits light "
              f"more than one program:",
              f"{(test.sum(axis=1) * duels).sum() / n:.2f} head-to-heads a digit "
              f"on average, at most {duels.max()}.",
              f"The best any rule of these nine bits can do, all ten digits at "
              f"once: {share(best, n).strip()}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--inputs", choices=(*INPUTS, "both"), default="both",
                        help="which library: 3x3 pixels, features, or both")
    parser.add_argument("--retrain", action="store_true",
                        help="rebuild the library (or both) from MNIST")
    parser.add_argument("--digit", type=int, choices=DIGITS,
                        help="print one detector in detail")
    parser.add_argument("--scan", action="store_true",
                        help="the CYD's SCAN on MNIST: all ten feature programs "
                             "in turn, head-to-heads when more than one matches")
    parser.add_argument("--requantize", action="store_true",
                        help="re-run the pot quantiser on the stored trained "
                             "weights (after a change to program()), without "
                             "retraining")
    parser.add_argument("--train-pairs", action="store_true",
                        help=f"train SCAN's head-to-head programs into "
                             f"{PAIRS_PATH.name}")
    args = parser.parse_args(argv)

    if args.scan or args.train_pairs:
        library = DigitLibrary.load_or_build(MODE_FEATURES, rebuild=args.retrain)
        if args.train_pairs:
            save_pairs(train_pairs(library))
            print(f"  {PAIRS_PATH.name}: {len(PAIRS)} head-to-head programs")
        if args.scan:
            print(format_scan(library, load_pairs()))
        return 0

    modes = INPUTS if args.inputs == "both" else (args.inputs,)
    if args.requantize:
        for m in modes:
            library = DigitLibrary.load(inputs=m)
            library.requantize()
            library.save()
            print(f"  {LIBRARY_PATHS[m].name}: requantised")
    libraries = {m: DigitLibrary.load_or_build(m, rebuild=args.retrain)
                 for m in modes}
    for m, library in libraries.items():
        if args.digit is not None:
            print(format_digit(library, args.digit) + "\n")
        elif len(modes) == 1:
            print(format_report(library))
    if args.digit is None and len(modes) == 2:
        print(format_comparison(libraries[MODE_PIXELS], libraries[MODE_FEATURES]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

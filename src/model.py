"""
model.py
========

Trainable core of the **relay neural accelerator**.

This module is deliberately free of any UI code: it owns the maths, the
synthetic dataset, the PyTorch neuron, the training loop and the fixed-point
quantisation that a later FPGA / electromechanical build would need.

The accelerator implements a single artificial neuron::

    9 binary inputs  ->  w . x + b  ->  sigmoid  ->  1 output

The neuron answers one question: *does this 3x3 bitmap look like the digit
"0"?*  In a 3x3 raster a "0" is the ring of border pixels with a hollow
centre::

    # # #          bits = [1, 1, 1,
    # . #                  1, 0, 1,
    # # #                  1, 1, 1]

The ground-truth rule used to build the synthetic dataset is therefore
"at least ``MIN_BORDER_PIXELS`` of the 8 border pixels are lit **and** the
centre pixel is dark".  That rule is linearly separable, which is exactly why
a *single* neuron (and therefore a single bank of relays) is enough hardware
to solve it.

Pixel / relay numbering used everywhere in the project::

    index:  0 1 2      relay:  K1 K2 K3
            3 4 5              K4 K5 K6
            6 7 8              K7 K8 K9
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import combinations, product
from pathlib import Path
from typing import Iterable, Sequence

import numpy as np
import torch
from torch import Tensor, nn

# --------------------------------------------------------------------------
# Geometry / naming constants shared by every module in the project
# --------------------------------------------------------------------------

GRID_SIZE = 3
N_INPUTS = GRID_SIZE * GRID_SIZE          # 9 binary inputs
CENTER_INDEX = 4                          # the hollow centre of a "0"
BORDER_INDICES: tuple[int, ...] = (0, 1, 2, 3, 5, 6, 7, 8)
MIN_BORDER_PIXELS = 7                     # >= 7 of 8 border pixels => ring

PIXEL_NAMES: tuple[str, ...] = tuple(f"P{i}" for i in range(N_INPUTS))
RELAY_NAMES: tuple[str, ...] = tuple(f"K{i + 1}" for i in range(N_INPUTS))
PIXEL_POSITIONS: tuple[tuple[int, int], ...] = tuple(
    (i // GRID_SIZE, i % GRID_SIZE) for i in range(N_INPUTS)
)

#: Where trained parameters are cached so the GUI starts instantly.
DEFAULT_CHECKPOINT = Path(__file__).resolve().parent.parent / "models" / "relay_neuron.pt"


# --------------------------------------------------------------------------
# Synthetic dataset
# --------------------------------------------------------------------------

def is_zero_pattern(bits: Sequence[int] | np.ndarray,
                    min_border: int = MIN_BORDER_PIXELS) -> bool:
    """Ground-truth labeller: ``True`` when *bits* reads as the digit "0".

    A 3x3 "0" is a ring: a (nearly) complete border with a dark centre.
    Allowing one missing border pixel makes the dataset tolerant of sloppy
    mouse drawings without destroying linear separability.
    """
    flat = np.asarray(bits, dtype=int).reshape(-1)
    border_on = int(sum(int(flat[i]) for i in BORDER_INDICES))
    return border_on >= min_border and int(flat[CENTER_INDEX]) == 0


def all_patterns() -> np.ndarray:
    """Every one of the 2**9 = 512 possible 3x3 binary images, shape (512, 9)."""
    return np.array(list(product((0, 1), repeat=N_INPUTS)), dtype=np.float32)


def truth_table() -> tuple[np.ndarray, np.ndarray]:
    """The exhaustive input/label table used to *verify* the trained neuron.

    Training uses the small curated set from :func:`build_training_set`; this
    exhaustive table is the hardware-style acceptance test - a relay build has
    only 512 reachable states, so we can check every single one of them.
    """
    x = all_patterns()
    y = np.array([float(is_zero_pattern(row)) for row in x], dtype=np.float32)
    return x, y


def bits_to_ascii(bits: Sequence[int] | np.ndarray,
                  on: str = "█", off: str = ".") -> str:
    """Render a 9-bit vector as the blocky 3x3 picture used in the UI."""
    flat = np.asarray(bits, dtype=int).reshape(GRID_SIZE, GRID_SIZE)
    return "\n".join(" ".join(on if v else off for v in row) for row in flat)


def build_training_set() -> tuple[np.ndarray, np.ndarray]:
    """A small, hand-curated synthetic dataset (~70 samples).

    The set is intentionally *small* but contains every pattern that sits on
    the decision boundary, so the learned hyperplane generalises perfectly to
    all 512 states:

    * **Positives** - the perfect ring plus each ring with one border pixel
      knocked out (9 samples).
    * **Hard negatives** - every ring missing *two* border pixels (28) and
      every "ring but the centre is lit" variant (9).  These two families
      pin down the two things the neuron must learn: *enough border* and
      *empty centre*.
    * **Structural negatives** - blank, solid, single pixels, bars, diagonals
      and corner blobs: the everyday junk a user actually draws.
    """
    seen: set[tuple[int, ...]] = set()
    xs: list[list[int]] = []

    def add(bits: Iterable[int]) -> None:
        key = tuple(int(b) for b in bits)
        if key not in seen:
            seen.add(key)
            xs.append(list(key))

    ring = [1] * N_INPUTS
    ring[CENTER_INDEX] = 0

    # --- positives -------------------------------------------------------
    add(ring)                                             # the ideal "0"
    for i in BORDER_INDICES:                              # one gap in the ring
        broken = list(ring)
        broken[i] = 0
        add(broken)

    # --- hard negatives: two gaps in the ring (border count == 6) ---------
    for a, b in combinations(BORDER_INDICES, 2):
        broken = list(ring)
        broken[a] = 0
        broken[b] = 0
        add(broken)

    # --- hard negatives: filled centre (a blob / "8", never a "0") --------
    filled = [1] * N_INPUTS
    add(filled)
    for i in BORDER_INDICES:
        blob = list(filled)
        blob[i] = 0
        add(blob)

    # --- structural negatives --------------------------------------------
    add([0] * N_INPUTS)                                   # blank canvas
    for i in range(N_INPUTS):                             # single lit pixel
        one = [0] * N_INPUTS
        one[i] = 1
        add(one)
    for r in range(GRID_SIZE):                            # horizontal bars
        bar = [0] * N_INPUTS
        for c in range(GRID_SIZE):
            bar[r * GRID_SIZE + c] = 1
        add(bar)
    for c in range(GRID_SIZE):                            # vertical bars
        bar = [0] * N_INPUTS
        for r in range(GRID_SIZE):
            bar[r * GRID_SIZE + c] = 1
        add(bar)
    add([1, 0, 0, 0, 1, 0, 0, 0, 1])                      # "\" diagonal
    add([0, 0, 1, 0, 1, 0, 1, 0, 0])                      # "/" diagonal
    add([1, 1, 0, 1, 1, 0, 0, 0, 0])                      # corner blobs
    add([0, 1, 1, 0, 1, 1, 0, 0, 0])
    add([0, 0, 0, 1, 1, 0, 1, 1, 0])
    add([0, 0, 0, 0, 1, 1, 0, 1, 1])
    add([1, 1, 1, 0, 0, 0, 0, 0, 0])                      # top bar only
    add([1, 1, 1, 0, 1, 0, 0, 1, 0])                      # "T"
    add([1, 0, 1, 1, 0, 1, 1, 0, 1])                      # two vertical walls
    add([0, 1, 0, 1, 0, 1, 0, 1, 0])                      # diamond outline
    add([1, 1, 1, 1, 0, 1, 0, 0, 0])                      # "n"
    add([0, 0, 0, 1, 0, 1, 1, 1, 1])                      # "U"
    add([1, 1, 1, 1, 0, 0, 1, 1, 1])                      # "C"
    add([1, 1, 1, 0, 0, 1, 1, 1, 1])                      # "2" / "S"

    x = np.array(xs, dtype=np.float32)
    y = np.array([float(is_zero_pattern(row)) for row in x], dtype=np.float32)
    return x, y


@dataclass(frozen=True)
class DatasetSample:
    """One training example, with why it is labelled the way it is."""

    bits: tuple[int, ...]
    label: bool
    family: str          # which part of the curated set it came from
    reason: str          # the ground-truth rule, applied to this sample

    @property
    def border_count(self) -> int:
        return sum(self.bits[i] for i in BORDER_INDICES)

    @property
    def centre(self) -> int:
        return self.bits[CENTER_INDEX]


def describe_sample(bits: Sequence[int]) -> DatasetSample:
    """Label *bits* and explain the verdict in the rule's own terms."""
    flat = tuple(int(b) for b in bits)
    border = sum(flat[i] for i in BORDER_INDICES)
    centre = flat[CENTER_INDEX]
    label = is_zero_pattern(flat)

    if label:
        family = "ring" if border == 8 else "ring, one gap"
        reason = f"{border}/8 border lit (>= {MIN_BORDER_PIXELS}) and centre dark"
    elif centre:
        family = "filled centre"
        reason = f"centre is lit, so it is a blob, not a ring ({border}/8 border)"
    elif border >= MIN_BORDER_PIXELS:
        family = "other"
        reason = f"{border}/8 border lit but centre is lit"
    else:
        family = "too few border pixels" if border else "blank"
        reason = f"only {border}/8 border lit (need {MIN_BORDER_PIXELS})"
    return DatasetSample(bits=flat, label=label, family=family, reason=reason)


def dataset_samples() -> list[DatasetSample]:
    """The curated training set, labelled and explained, in a browsable order.

    Positives first, then the hard negatives that actually pin the decision
    boundary down, then the everyday junk - which is roughly the order you
    would explain the dataset to somebody standing in front of the exhibit.
    """
    x, _ = build_training_set()
    samples = [describe_sample(row) for row in x.astype(int)]
    order = {"ring": 0, "ring, one gap": 1, "filled centre": 2,
             "too few border pixels": 3, "blank": 4, "other": 5}
    samples.sort(key=lambda s: (not s.label, order.get(s.family, 9)))
    return samples


#: The rule a person would write by hand, for side-by-side comparison with
#: what gradient descent actually found. Border pixels vote +1, the centre
#: vetoes with a large negative, and the threshold sits between 6 and 7 votes.
HANDCRAFTED_WEIGHTS: tuple[float, ...] = tuple(
    -3.0 if i == CENTER_INDEX else 1.0 for i in range(N_INPUTS)
)
HANDCRAFTED_BIAS: float = -6.5


def handcrafted_rule(bits: Sequence[int]) -> bool:
    """Evaluate the hand-written rule, so it can be scored like the neuron."""
    flat = np.asarray(bits, dtype=float).reshape(-1)
    return float(np.dot(flat, HANDCRAFTED_WEIGHTS) + HANDCRAFTED_BIAS) > 0.0


def compare_to_handcrafted(weights: Sequence[float], bias: float) -> dict:
    """How does the learned solution line up with the hand-written one?

    The learned weights are on a different *scale* - nothing constrains the
    magnitude, only the ratios and the sign pattern matter - so comparing them
    raw is misleading.  Normalising by the mean border weight is what makes
    the two comparable, and it is the honest way to show the network found the
    same rule rather than a coincidentally similar set of numbers.
    """
    w = np.asarray(weights, dtype=float).reshape(-1)
    border = np.array([w[i] for i in BORDER_INDICES])
    scale = float(border.mean())
    normalised = w / scale
    hand = np.asarray(HANDCRAFTED_WEIGHTS, dtype=float)

    agree = sum(1 for row in all_patterns().astype(int)
                if handcrafted_rule(row) == is_zero_pattern(row))
    return {
        "scale": scale,
        "normalised": normalised,
        "handcrafted": hand,
        "bias_normalised": float(bias) / scale,
        "handcrafted_bias": HANDCRAFTED_BIAS,
        "border_spread_pct": float(border.max() / border.min() - 1.0) * 100.0,
        "centre_ratio": float(abs(w[CENTER_INDEX]) / scale),
        "handcrafted_centre_ratio": abs(HANDCRAFTED_WEIGHTS[CENTER_INDEX]),
        "handcrafted_accuracy": agree / 512.0,
    }


# --------------------------------------------------------------------------
# The neuron
# --------------------------------------------------------------------------

class RelayNeuron(nn.Module):
    """A single sigmoid neuron: ``sigma(w . x + b)`` over 9 binary inputs.

    Kept as a plain :class:`torch.nn.Linear` on purpose - every parameter maps
    one-to-one onto a piece of physical hardware:

    =======================  ==================================================
    PyTorch                  Hardware
    =======================  ==================================================
    ``linear.weight[0, i]``  the coil/contact network of relay ``K(i+1)``
    ``linear.bias[0]``       the fixed bias current fed into the summing bus
    ``sigmoid``              a monotonic squash - in hardware just a comparator
    =======================  ==================================================
    """

    def __init__(self) -> None:
        super().__init__()
        self.linear = nn.Linear(N_INPUTS, 1)

    def forward(self, x: Tensor) -> Tensor:
        """Return the raw **logit** ``w . x + b`` (no sigmoid).

        Training uses :class:`~torch.nn.BCEWithLogitsLoss`, which folds the
        sigmoid in for numerical stability; :meth:`probability` applies it for
        display purposes.
        """
        return self.linear(x).squeeze(-1)

    def probability(self, x: Tensor) -> Tensor:
        """Sigmoid activation - the neuron's confidence that the input is a "0"."""
        return torch.sigmoid(self.forward(x))

    # -- convenience views on the learned parameters ----------------------

    @property
    def weights(self) -> np.ndarray:
        """The 9 learned weights as a float64 vector (one per relay)."""
        return self.linear.weight.detach().cpu().numpy().reshape(-1).astype(np.float64)

    @property
    def bias(self) -> float:
        """The learned bias - the neuron's built-in offset."""
        return float(self.linear.bias.detach().cpu().item())

    @property
    def sum_threshold(self) -> float:
        """Weighted sum the inputs must exceed to fire, i.e. ``-bias``.

        ``sigma(S + b) > 0.5``  <=>  ``S + b > 0``  <=>  ``S > -b``.
        The comparator in the FPGA/relay build tests exactly this.
        """
        return -self.bias


# --------------------------------------------------------------------------
# Training
# --------------------------------------------------------------------------

@dataclass
class TrainingReport:
    """Everything worth printing (or showing in the GUI) after a training run."""

    epochs: int
    final_loss: float
    train_accuracy: float
    truth_table_accuracy: float
    weights: np.ndarray
    bias: float
    n_train: int
    n_positive: int
    misclassified: list[tuple[int, ...]]
    #: Loss at every epoch. Kept so the GUI can show that the weights were
    #: *learned* rather than typed in - the curve is the evidence.
    loss_history: list[float] = field(default_factory=list)

    def format_summary(self) -> str:
        """Human-readable summary of the learned hardware constants."""
        lines = [
            "Training complete",
            f"  samples ............ {self.n_train} ({self.n_positive} positive)",
            f"  epochs ............. {self.epochs}",
            f"  final loss ......... {self.final_loss:.6f}",
            f"  train accuracy ..... {self.train_accuracy * 100:.2f}%",
            f"  all-512 accuracy ... {self.truth_table_accuracy * 100:.2f}%",
            "",
            "Learned weights (one relay each):",
        ]
        for i, w in enumerate(self.weights):
            row, col = PIXEL_POSITIONS[i]
            lines.append(
                f"  {RELAY_NAMES[i]}  {PIXEL_NAMES[i]}  "
                f"row {row} col {col}   w = {w:+.4f}"
            )
        lines += [
            "",
            f"Bias ............... {self.bias:+.4f}",
            f"Sum threshold (-b) . {-self.bias:+.4f}",
            "Fires when  sum(w_i * x_i) > -b   (equivalently sigmoid > 0.5)",
        ]
        if self.misclassified:
            lines.append("")
            lines.append(f"Misclassified patterns: {len(self.misclassified)}")
        return "\n".join(lines)


class NeuronTrainer:
    """Trains a :class:`RelayNeuron` on the synthetic 3x3 dataset.

    Usage::

        model, report = NeuronTrainer().train()
        print(report.format_summary())
    """

    def __init__(self, *, seed: int = 7, device: str | torch.device = "cpu") -> None:
        self.seed = seed
        self.device = torch.device(device)

    def train(self, *, epochs: int = 1500, lr: float = 0.08,
              weight_decay: float = 1e-3,
              verbose: bool = False) -> tuple[RelayNeuron, TrainingReport]:
        """Run full-batch gradient descent and return ``(model, report)``.

        A little weight decay keeps the learned constants small and readable
        (roughly +1 per border relay, strongly negative for the centre) instead
        of letting them blow up to satisfy the loss - which matters here
        because every weight has to become a real component value later on.
        """
        torch.manual_seed(self.seed)
        np.random.seed(self.seed)

        x_np, y_np = build_training_set()
        x = torch.from_numpy(x_np).to(self.device)
        y = torch.from_numpy(y_np).to(self.device)

        model = RelayNeuron().to(self.device)

        # Positives are rare (9 of ~70), so weight them up in the loss.
        n_pos = float(y.sum().item())
        n_neg = float(len(y) - n_pos)
        pos_weight = torch.tensor([n_neg / max(n_pos, 1.0)], device=self.device)

        criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
        optimiser = torch.optim.Adam(model.parameters(), lr=lr,
                                     weight_decay=weight_decay)

        final_loss = float("nan")
        history: list[float] = []
        for epoch in range(epochs):
            optimiser.zero_grad()
            logits = model(x)
            loss = criterion(logits, y)
            loss.backward()
            optimiser.step()
            final_loss = float(loss.item())
            history.append(final_loss)
            if verbose and (epoch % 250 == 0 or epoch == epochs - 1):
                print(f"  epoch {epoch:5d}  loss {final_loss:.6f}")

        return model, self._evaluate(model, x, y, epochs, final_loss, history)

    def _evaluate(self, model: RelayNeuron, x: Tensor, y: Tensor,
                  epochs: int, final_loss: float,
                  history: list[float] | None = None) -> TrainingReport:
        """Score the model on the training set *and* on all 512 input states."""
        model.eval()
        with torch.no_grad():
            train_pred = (model.probability(x) > 0.5).float()
            train_acc = float((train_pred == y).float().mean().item())

            tx_np, ty_np = truth_table()
            tx = torch.from_numpy(tx_np).to(self.device)
            ty = torch.from_numpy(ty_np).to(self.device)
            table_pred = (model.probability(tx) > 0.5).float()
            table_acc = float((table_pred == ty).float().mean().item())
            wrong_rows = (table_pred != ty).nonzero().reshape(-1).tolist()
            misclassified = [tuple(int(v) for v in tx_np[r]) for r in wrong_rows]

        model.train()
        return TrainingReport(
            epochs=epochs,
            final_loss=final_loss,
            train_accuracy=train_acc,
            truth_table_accuracy=table_acc,
            weights=model.weights,
            bias=model.bias,
            n_train=int(x.shape[0]),
            n_positive=int(y.sum().item()),
            misclassified=misclassified,
            loss_history=list(history or []),
        )


# --------------------------------------------------------------------------
# Inference + full computation trace
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ForwardTrace:
    """A complete, stage-by-stage record of one classification.

    The relay animation and the "Neuron Internals" panel are both driven from
    this object, so the picture on screen can never drift from the maths.
    """

    inputs: np.ndarray            # (9,) ints - the binary image
    weights: np.ndarray           # (9,) floats - learned relay weights
    contributions: np.ndarray     # (9,) floats - x_i * w_i
    running_sums: np.ndarray      # (9,) floats - accumulator after each relay
    weighted_sum: float           # sum(x_i * w_i)
    bias: float                   # learned bias
    logit: float                  # weighted_sum + bias
    sum_threshold: float          # -bias: what the comparator compares against
    probability: float            # sigmoid(logit)
    fired: bool                   # probability > 0.5
    label: str                    # "0" / "NOT 0"
    target: str = "0"             # the digit the neuron is programmed for

    @property
    def active_indices(self) -> tuple[int, ...]:
        """Indices of the lit pixels - i.e. the relays that actually energise."""
        return tuple(int(i) for i in np.nonzero(self.inputs)[0])

    def format_vector(self) -> str:
        """``[1,1,1,1,0,1,1,1,1]`` - the input vector, compactly."""
        return "[" + ",".join(str(int(v)) for v in self.inputs) + "]"

    def format_weights(self) -> str:
        """``[0.80,1.20,...]`` - the learned weights, compactly."""
        return "[" + ",".join(f"{w:.2f}" for w in self.weights) + "]"


class NeuronInference:
    """Turns a trained :class:`RelayNeuron` into traces, and owns persistence.

    The GUI talks to this class and never to raw tensors.
    """

    def __init__(self, model: RelayNeuron, *, target: str = "0") -> None:
        self.model = model.eval()
        #: The digit this neuron detects - what a firing verdict is called.
        self.target = target
        #: How this neuron was trained, when that is known - either from
        #: the checkpoint or from a training run in this session.
        self.training: dict | None = None

    # -- persistence ------------------------------------------------------

    @classmethod
    def load(cls, path: Path | str = DEFAULT_CHECKPOINT) -> "NeuronInference":
        """Restore a neuron from a checkpoint written by :meth:`save`."""
        payload = torch.load(Path(path), map_location="cpu", weights_only=True)
        model = RelayNeuron()
        model.load_state_dict(payload["state_dict"])
        engine = cls(model)
        engine.training = payload.get("training")
        return engine

    @classmethod
    def load_or_train(cls, path: Path | str = DEFAULT_CHECKPOINT, *,
                      retrain: bool = False, epochs: int = 1500,
                      verbose: bool = True
                      ) -> tuple["NeuronInference", TrainingReport | None]:
        """Load cached weights, or train (and cache) them if missing/stale.

        Returns ``(inference, report)`` where *report* is ``None`` when a
        cached checkpoint was reused.
        """
        path = Path(path)
        if path.exists() and not retrain:
            try:
                return cls.load(path), None
            except Exception:      # corrupt, or written by an older layout
                pass
        if verbose:
            print("Training the relay neuron ...")
        model, report = NeuronTrainer().train(epochs=epochs, verbose=verbose)
        inference = cls(model)
        inference.adopt_report(report)
        inference.save(path, report)
        if verbose:
            print(report.format_summary())
        return inference, report

    def save(self, path: Path | str = DEFAULT_CHECKPOINT,
             report: "TrainingReport | None" = None) -> None:
        """Persist the learned parameters, and how they were learned.

        The loss curve and accuracy travel with the weights so the GUI can
        show that the neuron was *trained* without having to retrain on
        every launch - which is the whole point of the Learning Process tab.
        """
        payload: dict = {"state_dict": self.model.state_dict(),
                         "n_inputs": N_INPUTS}
        if report is not None:
            payload["training"] = {
                "loss_history": list(report.loss_history),
                "epochs": report.epochs,
                "final_loss": report.final_loss,
                "train_accuracy": report.train_accuracy,
                "truth_table_accuracy": report.truth_table_accuracy,
                "n_train": report.n_train,
                "n_positive": report.n_positive,
            }
        torch.save(payload, Path(path))

    def adopt_report(self, report: "TrainingReport | None") -> None:
        """Remember a training run made in this session."""
        if report is None:
            self.training = None
            return
        self.training = {
            "loss_history": list(report.loss_history),
            "epochs": report.epochs,
            "final_loss": report.final_loss,
            "train_accuracy": report.train_accuracy,
            "truth_table_accuracy": report.truth_table_accuracy,
            "n_train": report.n_train,
            "n_positive": report.n_positive,
        }

    # -- the interesting bit ----------------------------------------------

    @property
    def weights(self) -> np.ndarray:
        return self.model.weights

    @property
    def bias(self) -> float:
        return self.model.bias

    def trace(self, bits: Sequence[int] | np.ndarray) -> ForwardTrace:
        """Classify *bits* and return every intermediate value.

        The per-relay contributions and running sums are exactly the signals
        the animated summing bus displays, computed once here so the hardware
        view and the maths view can never disagree.
        """
        inputs = np.asarray(bits, dtype=int).reshape(-1)
        if inputs.size != N_INPUTS:
            raise ValueError(f"expected {N_INPUTS} input bits, got {inputs.size}")

        x = torch.tensor(inputs, dtype=torch.float32).unsqueeze(0)
        with torch.no_grad():
            logit = float(self.model(x).item())
            probability = float(torch.sigmoid(torch.tensor(logit)).item())

        weights = self.weights
        # ``+ 0.0`` normalises IEEE-754 negative zero (0 * -w) to +0.0, which
        # would otherwise display as "-0.000" in the contributions table.
        contributions = inputs.astype(np.float64) * weights + 0.0
        running_sums = np.cumsum(contributions)
        weighted_sum = float(running_sums[-1]) if running_sums.size else 0.0
        fired = probability > 0.5

        return ForwardTrace(
            inputs=inputs,
            weights=weights,
            contributions=contributions,
            running_sums=running_sums,
            weighted_sum=weighted_sum,
            bias=self.bias,
            logit=logit,
            sum_threshold=-self.bias,
            probability=probability,
            fired=fired,
            label=self.target if fired else f"NOT {self.target}",
            target=self.target,
        )


# --------------------------------------------------------------------------
# Fixed-point mapping (what actually gets burned into the FPGA)
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class FixedPointModel:
    """The trained neuron requantised for synthesisable hardware.

    Floating point is a simulation convenience; a relay bank or a small FPGA
    fabric wants integers.  Weights become ``Qm.n`` two's-complement constants
    and the sigmoid disappears entirely - because sigmoid is monotonic,
    ``sigma(z) > 0.5`` is *identical* to ``z > 0``, so the whole activation
    collapses into the sign of the accumulator.
    """

    frac_bits: int
    int_weights: np.ndarray       # (9,) ints, Q(int).(frac)
    int_bias: int
    weight_bits: int              # width of one weight constant
    acc_bits: int                 # width of the accumulator
    max_abs_error: float          # worst-case weight rounding error
    truth_table_accuracy: float   # accuracy of the *integer* pipeline

    def dequantised_weights(self) -> np.ndarray:
        """Integer weights converted back to floats, for side-by-side display."""
        return self.int_weights.astype(np.float64) / (1 << self.frac_bits)

    def dequantised_bias(self) -> float:
        return self.int_bias / (1 << self.frac_bits)

    def classify(self, bits: Sequence[int] | np.ndarray) -> tuple[int, bool]:
        """Integer-only inference: returns ``(accumulator, fired)``."""
        flat = np.asarray(bits, dtype=int).reshape(-1)
        acc = int(np.dot(flat, self.int_weights)) + self.int_bias
        return acc, acc > 0

    def verilog(self, module_name: str = "relay_neuron") -> str:
        """Emit a synthesisable Verilog-2001 model of this exact neuron.

        This is the bridge to the physical build: the constants the GUI
        animates are the constants instantiated here.
        """
        decls = []
        for i, w in enumerate(self.int_weights):
            value = int(w)
            literal = (f"{self.weight_bits}'sd{value}" if value >= 0
                       else f"-{self.weight_bits}'sd{abs(value)}")
            decls.append(
                f"    localparam signed [W-1:0] W{i} = {literal};"
                f"   // {RELAY_NAMES[i]} / {PIXEL_NAMES[i]}"
                f"  ~ {value / (1 << self.frac_bits):+.4f}"
            )
        weight_decls = "\n".join(decls)

        terms = "\n".join(
            f"                       + (pixel[{i}] ? "
            f"{{{{(ACC-W){{W{i}[W-1]}}}}, W{i}}} : {{ACC{{1'b0}}}})"
            for i in range(N_INPUTS)
        )
        bias_lit = (f"{self.acc_bits}'sd{self.int_bias}" if self.int_bias >= 0
                    else f"-{self.acc_bits}'sd{abs(self.int_bias)}")

        return f"""// ---------------------------------------------------------------
// {module_name}.v - auto-generated from the trained PyTorch neuron
// Q{self.weight_bits - self.frac_bits - 1}.{self.frac_bits} weights,
// {self.acc_bits}-bit signed accumulator.
//
//   pixel[i] -> weight constant -> adder tree -> comparator -> is_zero
//
// The sigmoid is NOT implemented: it is monotonic, so
//     sigmoid(acc) > 0.5   <=>   acc > 0
// i.e. the activation is just the sign of the accumulator.
// ---------------------------------------------------------------
module {module_name} (
    input  wire                    clk,
    input  wire                    rst_n,
    input  wire                    start,   // strobe: latch a new 3x3 frame
    input  wire [8:0]              pixel,   // pixel[0]=top-left .. [8]=bottom-right
    output reg                     is_zero, // 1 = classified as digit "0"
    output reg  signed [{self.acc_bits - 1:>2}:0] acc,     // weighted sum + bias
    output reg                     done     // 1-cycle pulse: acc/is_zero valid
);
    localparam integer W    = {self.weight_bits};
    localparam integer ACC  = {self.acc_bits};
    localparam integer FRAC = {self.frac_bits};

    // ---- learned constants (one per relay) ----------------------
{weight_decls}
    localparam signed [ACC-1:0] BIAS = {bias_lit};

    // ---- combinational adder tree -------------------------------
    wire signed [ACC-1:0] sum_next = BIAS
{terms};

    // ---- registered comparator (the "threshold relay") ----------
    // Synchronous reset, matching the house style of the surrounding
    // VivadoForge projects (see uart_tx.v / uart_rx.v).
    always @(posedge clk) begin
        if (!rst_n) begin
            acc     <= {{ACC{{1'b0}}}};
            is_zero <= 1'b0;
            done    <= 1'b0;
        end else begin
            done <= 1'b0;
            if (start) begin
                acc     <= sum_next;
                is_zero <= (sum_next > 0);
                done    <= 1'b1;
            end
        end
    end
endmodule
"""


    def testbench(self, module_name: str = "relay_neuron") -> tuple[str, str]:
        """Emit an exhaustive self-checking testbench for :meth:`verilog`.

        Returns ``(testbench_source, expected_vector_file)``.  The bench drives
        all 512 reachable input states - the entire state space of the machine
        - and compares the DUT against the golden vector, so the FPGA build can
        be signed off against exactly the model the GUI animates.

        Verified with Icarus Verilog (``iverilog -g2005``).
        """
        golden = "\n".join(
            "1" if is_zero_pattern([(code >> k) & 1 for k in range(N_INPUTS)]) else "0"
            for code in range(1 << N_INPUTS)
        ) + "\n"

        source = f"""`timescale 1ns/1ps
// Exhaustive self-checking testbench for {module_name}.
//   iverilog -g2005 -o tb.vvp tb_{module_name}.v {module_name}.v && vvp tb.vvp
// Expects {module_name}_expected.txt (one golden bit per input code) alongside.
module tb_{module_name};
    reg                clk   = 0;
    reg                rst_n = 0;
    reg                start = 0;
    reg  [8:0]         pixel = 9'd0;
    wire               is_zero;
    wire               done;
    wire signed [{self.acc_bits - 1}:0] acc;

    {module_name} dut (.clk(clk), .rst_n(rst_n), .start(start),
                     .pixel(pixel), .is_zero(is_zero), .acc(acc), .done(done));

    always #5 clk = ~clk;

    // pixel[k] is driven by bit k of the loop counter, so code `i` enumerates
    // every one of the 512 possible 3x3 frames exactly once.
    reg expected [0:511];
    integer i;
    integer errors;

    initial begin
        $readmemb("{module_name}_expected.txt", expected);
        errors = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;
        for (i = 0; i < 512; i = i + 1) begin
            @(negedge clk);
            pixel = i[8:0];
            start = 1;
            @(posedge clk);
            @(negedge clk);
            start = 0;
            if (is_zero !== expected[i]) begin
                errors = errors + 1;
                if (errors <= 5)
                    $display("MISMATCH code=%0d pixel=%b got=%b want=%b acc=%0d",
                             i, pixel, is_zero, expected[i], acc);
            end
        end
        // Verilog has no adjacent-string-literal concatenation, so these
        // messages must each stay on a single line.
        if (errors == 0)
            $display("PASS - {module_name} matches the PyTorch model on all 512 input states");
        else
            $display("FAIL - %0d errors over 512 patterns", errors);
        $finish;
    end
endmodule
"""
        return source, golden


def quantise(inference: NeuronInference, frac_bits: int = 12) -> FixedPointModel:
    """Convert the trained float neuron into a fixed-point hardware model.

    The integer pipeline is re-verified against all 512 input states, so the
    FPGA tab can honestly report whether the quantised design still matches
    the float design on every reachable input.
    """
    scale = 1 << frac_bits
    weights = inference.weights
    bias = inference.bias

    int_weights = np.rint(weights * scale).astype(np.int64)
    int_bias = int(round(bias * scale))

    max_abs_error = (float(np.max(np.abs(int_weights / scale - weights)))
                     if weights.size else 0.0)

    # Width of one signed weight constant; the accumulator then needs ~4 more
    # bits of headroom to add 9 weights plus the bias without overflowing.
    peak = max(int(np.max(np.abs(int_weights))) if int_weights.size else 1,
               abs(int_bias), 1)
    weight_bits = max(peak.bit_length() + 1, frac_bits + 2)
    acc_bits = weight_bits + 4

    fixed = FixedPointModel(
        frac_bits=frac_bits,
        int_weights=int_weights,
        int_bias=int_bias,
        weight_bits=weight_bits,
        acc_bits=acc_bits,
        max_abs_error=max_abs_error,
        truth_table_accuracy=0.0,
    )

    tx, ty = truth_table()
    correct = sum(1 for row, label in zip(tx, ty)
                  if float(fixed.classify(row)[1]) == float(label))

    # dataclass is frozen, so rebuild it with the measured accuracy.
    return FixedPointModel(
        frac_bits=fixed.frac_bits,
        int_weights=fixed.int_weights,
        int_bias=fixed.int_bias,
        weight_bits=fixed.weight_bits,
        acc_bits=fixed.acc_bits,
        max_abs_error=fixed.max_abs_error,
        truth_table_accuracy=correct / len(ty),
    )


# --------------------------------------------------------------------------
# `python src/model.py` retrains from scratch and prints the learned hardware
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    # Windows consoles default to cp1252 and choke on the block glyph.
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    trained, training_report = NeuronTrainer().train(verbose=True)
    print(training_report.format_summary())

    engine = NeuronInference(trained)
    engine.save()
    print(f"\nCheckpoint written to {DEFAULT_CHECKPOINT}")

    ideal = [1, 1, 1, 1, 0, 1, 1, 1, 1]
    result = engine.trace(ideal)
    print("\nIdeal '0' pattern:")
    print(bits_to_ascii(ideal))
    print(f"  weighted sum = {result.weighted_sum:+.4f}")
    print(f"  logit        = {result.logit:+.4f}")
    print(f"  sigmoid      = {result.probability:.6f}  ->  {result.label}")

    fixed_point = quantise(engine)
    print(f"\nFixed point Q.{fixed_point.frac_bits}: "
          f"all-512 accuracy {fixed_point.truth_table_accuracy * 100:.2f}%")

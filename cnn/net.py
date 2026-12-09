"""
net.py
======

The relay CNN as the board runs it: integer arithmetic, no PyTorch. This is
what train.py exports to, what the CYD would run question by question, and
what a board's answers can be checked against.

Every weighted sum in the network is one question to the one relay neuron:
up to nine 0/1 inputs on the input relays, a program on the pots, MATCH the
answer. A program here is nine integer weights in -7..+7 and an integer
bias in -28..+7, and the neuron fires when

    w . x + b >= 0

On the pots a weight unit is 16 wiper steps (codes 16-240) and the bias
sits half a unit off, at 16 b + 8 steps, so every answer clears the
threshold by at least 8 steps - the margin every program in the project
keeps. The bias range is what the CYD's calibration measures (BC 84-132).
Between questions the CYD only moves bits, from one layer's answers to the
next layer's inputs.

The network::

    G x G ink grid             the drawing cropped to its ink (data.py)
      | conv: K1 passes        a 3x3 window swept over the grid, once per
      | OR-pool 2x2            kernel, each pass its own weights: K1 maps
    K1 maps, G/2 x G/2
      | conv: K2 passes        each kernel's nine taps: any of K1 x 3 x 3
      | OR-pool 2x2
      ...
      | dense, H neurons       each picks nine of the bits below it
      ...
      | readout, 10 neurons    each picks nine of the last H bits
    the digit                  the highest sum, found by raising the bar

A pass keeps one kernel's program on the pots while the window sweeps, so
each question only moves the input relays. Two things keep the count down:
a window none of whose weighted inputs is lit is not asked - the answer is
the bias alone - and pooling is an OR, so in each 2 x 2 block the window
stops at the first yes.

The readout. Each digit's neuron sums nine hidden bits and the highest sum
wins, but MATCH only says whether a sum clears the bias. So the bias is the
bar: every digit is asked first at its own bias - which digits say yes? -
and while more than one does, the bar is raised for those (or lowered for
all, if none did), halving the range each time, until one digit is left.
That reads the arg-max exactly; a tie goes to the lower digit.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

W_MAX = 7                 # weight units: 16 wiper steps each, codes 16-240
B_MIN, B_MAX = -28, 7     # bias units: 16 b + 8 steps, BC codes 84-132
UNIT = 16                 # wiper steps in a unit
FAN_IN = 9                # the input relays

#: Board time per question, measured on the relay board through the CYD's
#: host link (board.py): 38 ms when the program and the inputs both change,
#: 13 ms when only the program does.
WRITE_MS = 2              # twelve codes onto the pots, no read-back
PRESENT_MS = 48           # new bits through the input relays (inputSettleMs)
SETTLE_MS = 12            # K10 follows the comparator (settledMatch)

#: The board: ``ask(neuron, bits, bias) -> MATCH``.
Ask = Callable[["Neuron", int, int], bool]


def build(weight: list[int], bias: int) -> list[int]:
    """``neuron::build`` in cyd/include/neuron.h: steps in, twelve codes out."""
    bc = max(-44, min(4, int(bias / 8)))        # C++ truncates toward zero
    rest = bias - 8 * bc
    bm = int(rest / 2)
    return [128 + w for w in weight] + [128 + bc, 128 + bm, 128 + rest - 2 * bm]


@dataclass
class Neuron:
    """One program: what each input relay carries, its weight, the bias.

    ``taps`` are ``(channel, dy, dx)`` for a conv kernel and flat indices
    for the dense layers; tap i goes on input relay P(i+1), bit i.
    """

    taps: list
    w: list[int]
    b: int

    @property
    def live(self) -> int:
        """The inputs with a weight: if none is lit, the bias answers."""
        return sum(1 << i for i, v in enumerate(self.w) if v)

    def fires(self, bits: int, b: int | None = None) -> bool:
        z = sum(v for i, v in enumerate(self.w) if bits >> i & 1)
        return z + (self.b if b is None else b) >= 0

    def codes(self, b: int | None = None) -> list[int]:
        weight = [UNIT * v for v in self.w] + [0] * (FAN_IN - len(self.w))
        return build(weight, UNIT * (self.b if b is None else b) + UNIT // 2)

    def node_steps(self, bits: int, b: int | None = None) -> int:
        """The summing node in wiper steps, as ``neuron::nodeSteps`` reads it."""
        c = self.codes(b)
        z = 8 * (c[9] - 128) + 2 * (c[10] - 128) + c[11] - 128
        return z + sum(c[i] - 128 for i in range(FAN_IN) if bits >> i & 1)

    def span(self) -> tuple[int, int]:
        """The smallest and largest ``w . x`` any input can make."""
        return (sum(v for v in self.w if v < 0), sum(v for v in self.w if v > 0))

    def to_json(self) -> dict:
        return {"taps": [list(t) if isinstance(t, tuple) else t for t in self.taps],
                "w": self.w, "b": self.b}

    @classmethod
    def from_json(cls, d: dict) -> Neuron:
        return cls([tuple(t) if isinstance(t, list) else t for t in d["taps"]],
                   list(d["w"]), int(d["b"]))


def model_ask(neuron: Neuron, bits: int, b: int) -> bool:
    """The board as it should answer: the integer neuron."""
    return neuron.fires(bits, b)


# --------------------------------------------------------------------------
# A run: the questions one drawing puts to the board
# --------------------------------------------------------------------------

@dataclass
class Question:
    layer: str
    index: int                 # which neuron of the layer
    bits: int
    b: int                     # the bias it was asked with
    answer: bool
    asked: bool = True         # False: nothing weighted was lit, the bias answered
    at: tuple[int, int] = (-1, -1)   # conv: the window's centre on the layer's input

    def line(self) -> str:
        """The serial trace line: what the CYD prints for a question."""
        return (f"CNN Q {self.layer} {self.index} {self.at[0]} {self.at[1]} "
                f"{self.bits} {self.b} {int(self.answer)} {int(self.asked)}")

    @classmethod
    def parse(cls, line: str) -> Question:
        _cnn, _q, layer, *n = line.split()
        index, y, x, bits, b, answer, asked = map(int, n)
        return cls(layer, index, bits, b, bool(answer), bool(asked), (y, x))


@dataclass
class Run:
    digit: int
    events: list[Question] = field(default_factory=list)
    clamped: int = 0           # bar questions the bias range could not ask exactly
    maps: list[np.ndarray] = field(default_factory=list)

    @property
    def questions(self) -> list[Question]:
        """What the board was asked: the events the bias did not answer."""
        return [q for q in self.events if q.asked]

    def trace(self, name: str, grid: np.ndarray) -> list[str]:
        """The whole run as the CYD's serial trace: the grid, every question
        and every yes the bias gave unasked (an unasked no changes nothing),
        then the answer."""
        rows = " ".join(f"{int(''.join('1' if v else '0' for v in r), 2):x}" for r in grid)
        return ([f"CNN BEGIN {name} {len(grid)} {rows}"]
                + [q.line() for q in self.events if q.asked or q.answer]
                + [f"CNN END {self.digit}"])

    def ms(self, net: Net) -> int:
        """Board time: a write when the program changes, a settle when the
        inputs do, and K10 every time."""
        t, program, bits = 0, None, None
        for q in self.questions:
            codes = net.neuron(q.layer, q.index).codes(q.b)
            if codes != program:
                t += WRITE_MS
                program = codes
            if q.bits != bits:
                t += PRESENT_MS
                bits = q.bits
            t += SETTLE_MS
        return t


class Asker:
    """Puts questions to the board for one run, skipping those whose answer
    is the bias alone, and keeps the trace - handing each event to
    *on_event* too, as it happens."""

    def __init__(self, run: Run, ask: Ask,
                 on_event: Callable[[Question], None] | None = None):
        self.run, self.ask, self.on_event = run, ask, on_event

    def __call__(self, layer: str, index: int, neuron: Neuron, bits: int,
                 b: int | None = None, at: tuple[int, int] = (-1, -1)) -> bool:
        b = neuron.b if b is None else b
        asked = bool(bits & neuron.live)
        answer = self.ask(neuron, bits, b) if asked else b >= 0
        q = Question(layer, index, bits, b, answer, asked, at)
        self.run.events.append(q)
        if self.on_event:
            self.on_event(q)
        return answer


# --------------------------------------------------------------------------
# Layers
# --------------------------------------------------------------------------

@dataclass
class ConvPool:
    """3x3 kernels over the maps, zero padded, then a 2 x 2 OR."""

    name: str
    kernels: list[Neuron]

    def forward(self, x: np.ndarray) -> np.ndarray:
        """``(N, C, H, W)`` bool -> ``(N, K, H/2, W/2)``."""
        n, _c, h, w = x.shape
        p = np.pad(x, ((0, 0), (0, 0), (1, 1), (1, 1)))
        out = np.empty((n, len(self.kernels), h, w), dtype=bool)
        for k, ker in enumerate(self.kernels):
            z = np.full((n, h, w), ker.b, dtype=np.int16)
            for (ch, dy, dx), v in zip(ker.taps, ker.w):
                z += v * p[:, ch, 1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
            out[:, k] = z >= 0
        return out.reshape(n, len(self.kernels), h // 2, 2, w // 2, 2).any(axis=(3, 5))

    def run(self, x: np.ndarray, ask: Asker) -> np.ndarray:
        """One drawing's maps ``(C, H, W)``: a pass a kernel, 2 x 2 block by
        block, each block asked until the kernel says yes."""
        _c, h, w = x.shape
        p = np.pad(x, ((0, 0), (1, 1), (1, 1)))
        out = np.zeros((len(self.kernels), h // 2, w // 2), dtype=bool)
        for k, ker in enumerate(self.kernels):
            for wy in range(h // 2):
                for wx in range(w // 2):
                    for y in (2 * wy, 2 * wy + 1):
                        for xx in (2 * wx, 2 * wx + 1):
                            if out[k, wy, wx]:
                                break
                            bits = 0
                            for i, (ch, dy, dx) in enumerate(ker.taps):
                                if p[ch, y + 1 + dy, xx + 1 + dx]:
                                    bits |= 1 << i
                            out[k, wy, wx] = ask(self.name, k, ker, bits, at=(y, xx))
        return out


@dataclass
class Dense:
    """Neurons on the flattened bits, nine taps each."""

    name: str
    neurons: list[Neuron]

    def sums(self, x: np.ndarray) -> np.ndarray:
        """``(N, F)`` bool -> ``(N, neurons)`` of ``w . x``, bias not added."""
        out = np.zeros((len(x), len(self.neurons)), dtype=np.int16)
        for j, ne in enumerate(self.neurons):
            for t, v in zip(ne.taps, ne.w):
                out[:, j] += v * x[:, t]
        return out

    def bias(self) -> np.ndarray:
        return np.array([ne.b for ne in self.neurons])

    def forward(self, x: np.ndarray) -> np.ndarray:
        return self.sums(x) + self.bias() >= 0

    def run(self, x: np.ndarray, ask: Asker) -> np.ndarray:
        return np.array([ask(self.name, j, ne, self.bits(ne, x))
                         for j, ne in enumerate(self.neurons)], dtype=bool)

    @staticmethod
    def bits(ne: Neuron, x: np.ndarray) -> int:
        return sum(1 << i for i, t in enumerate(ne.taps) if x[t])


@dataclass
class Readout(Dense):
    """Ten digit neurons; the digit is the highest ``w . x + b``."""

    def decide(self, x: np.ndarray, ask: Asker) -> tuple[int, int]:
        """Raise (or lower) the bar until one digit is left: ``(digit,
        clamped)``. A question the bias range cannot hold is asked at the
        nearest bias it can, or not at all when the answer is certain -
        ``clamped`` counts the ones that might then differ."""
        clamped = 0
        bits = [self.bits(ne, x) for ne in self.neurons]
        lows, highs = zip(*(ne.span() for ne in self.neurons))

        def reaches(c: int, bar: int) -> bool:
            nonlocal clamped
            ne = self.neurons[c]
            need = bar - ne.b               # w . x >= need
            if need <= lows[c]:
                return True
            if need > highs[c]:
                return False
            b = -need
            if not B_MIN <= b <= B_MAX:
                clamped += 1
                b = min(B_MAX, max(B_MIN, b))
            return ask(self.name, c, ne, bits[c], b)

        cands = [c for c in range(len(self.neurons)) if reaches(c, 0)]
        if len(cands) == 1:
            return cands[0], clamped
        if cands:
            lo, hi = 0, max(highs[c] + self.neurons[c].b for c in cands)
        else:
            cands = list(range(len(self.neurons)))
            lo = max(lows[c] + self.neurons[c].b for c in cands)
            hi = -1
        while len(cands) > 1 and lo < hi:
            bar = (lo + hi + 1) // 2
            up = [c for c in cands if reaches(c, bar)]
            if up:
                cands, lo = up, bar
            else:
                hi = bar - 1
        return cands[0], clamped


# --------------------------------------------------------------------------
# The network
# --------------------------------------------------------------------------

@dataclass
class Net:
    convs: list[ConvPool]
    denses: list[Dense]
    readout: Readout
    meta: dict = field(default_factory=dict)

    @property
    def layers(self) -> list:
        return [*self.convs, *self.denses, self.readout]

    @staticmethod
    def group(lay) -> list[Neuron]:
        return lay.kernels if isinstance(lay, ConvPool) else lay.neurons

    def neuron(self, layer: str, index: int) -> Neuron:
        for lay in self.layers:
            if lay.name == layer:
                return self.group(lay)[index]
        raise KeyError(layer)

    @property
    def programs(self) -> int:
        return sum(len(self.group(lay)) for lay in self.layers)

    def hidden(self, grids: np.ndarray, batch: int = 2000) -> np.ndarray:
        """``(N, G, G)`` bool -> ``(N, H)``: everything before the readout."""
        out = []
        for i in range(0, len(grids), batch):
            x = np.asarray(grids[i:i + batch], dtype=bool)[:, None]
            for conv in self.convs:
                x = conv.forward(x)
            x = x.reshape(len(x), -1)
            for dense in self.denses:
                x = dense.forward(x)
            out.append(x)
        return np.concatenate(out)

    def scores(self, grids: np.ndarray) -> np.ndarray:
        """``(N, 10)``: each digit's ``w . x + b``."""
        return self.readout.sums(self.hidden(grids)) + self.readout.bias()

    def predict(self, grids: np.ndarray) -> np.ndarray:
        """The arg-max; ties to the lower digit, as the bar breaks them."""
        return self.scores(grids).argmax(axis=1)

    def predict_board(self, grids: np.ndarray) -> tuple[np.ndarray, int]:
        """The digit the bar reads, from the model's own answers, and how
        many drawings had a question clamped to the bias range."""
        h = self.hidden(grids)
        out, clamped = np.empty(len(h), dtype=int), 0
        for i, row in enumerate(h):
            out[i], c = self.readout.decide(row, Asker(Run(-1), model_ask))
            clamped += c > 0
        return out, clamped

    def run(self, grid: np.ndarray, ask: Ask = model_ask,
            on_event: Callable[[Question], None] | None = None) -> Run:
        """One drawing, question by question, in the firmware's order."""
        run = Run(-1)
        a = Asker(run, ask, on_event)
        x = np.asarray(grid, dtype=bool)[None]
        for conv in self.convs:
            x = conv.run(x, a)
            run.maps.append(x)
        x = x.reshape(-1)
        for dense in self.denses:
            x = dense.run(x, a)
            run.maps.append(x)
        run.digit, run.clamped = self.readout.decide(x, a)
        return run

    # ----------------------------------------------------------------------

    def to_json(self) -> dict:
        def layer(lay):
            if isinstance(lay, ConvPool):
                return {"type": "conv", "name": lay.name,
                        "kernels": [k.to_json() for k in lay.kernels]}
            return {"type": "readout" if isinstance(lay, Readout) else "dense",
                    "name": lay.name, "neurons": [n.to_json() for n in lay.neurons]}
        return {"meta": self.meta, "layers": [layer(lay) for lay in self.layers]}

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_json(), indent=1) + "\n")

    @classmethod
    def load(cls, path: Path) -> Net:
        d = json.loads(Path(path).read_text())
        convs, denses, readout = [], [], None
        for lay in d["layers"]:
            if lay["type"] == "conv":
                convs.append(ConvPool(lay["name"],
                                      [Neuron.from_json(k) for k in lay["kernels"]]))
                continue
            ns = [Neuron.from_json(n) for n in lay["neurons"]]
            if lay["type"] == "dense":
                denses.append(Dense(lay["name"], ns))
            else:
                readout = Readout(lay["name"], ns)
        return cls(convs, denses, readout, d.get("meta", {}))


def check_codes(net: Net) -> list[str]:
    """Every program within the pots' and the calibration's ranges, and
    every input at least 8 steps clear of the threshold. Empty when sound."""
    bad = []
    for lay in net.layers:
        biases = range(B_MIN, B_MAX + 1) if isinstance(lay, Readout) else None
        for j, ne in enumerate(net.group(lay)):
            if len(ne.taps) > FAN_IN or any(abs(v) > W_MAX for v in ne.w):
                bad.append(f"{lay.name}[{j}]: weights")
            for b in biases or [ne.b]:
                if not B_MIN <= b <= B_MAX:
                    bad.append(f"{lay.name}[{j}]: bias {b}")
                    continue
                c = ne.codes(b)
                if not (all(16 <= v <= 240 for v in c[:FAN_IN])
                        and 84 <= c[9] <= 132 and abs(c[10] - 128) <= 48):
                    bad.append(f"{lay.name}[{j}]: codes {c}")
                if biases is None or b == ne.b:
                    for bits in range(1 << len(ne.w)):
                        z = ne.node_steps(bits, b)
                        if abs(z) < UNIT // 2 or (z > 0) != ne.fires(bits, b):
                            bad.append(f"{lay.name}[{j}]: input {bits:09b} z={z}")
                            break
    return bad

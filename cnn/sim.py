"""
sim.py
======

The relay board as it was measured, in Python, so a network can be tried
on all 10,000 test digits rather than the ten the board had time for.

On the bench the board's threshold rises with the number of inputs lit:
the more weight channels join the summing node, the higher the node has to
go before MATCH lights. The calibration measures each channel alone, so it
cannot see it. The model here is the simplest that fits the board's own
answers: with n inputs lit, the board says yes when the node z (in steps)
reaches a threshold drawn from a normal distribution whose mean (the
drift) and spread are fitted per n, by maximum likelihood, from every
question in the board's traces (``board.py --trace``).

A simulated board draws each program's threshold for each input pattern
once and keeps it, so it is deterministic, like the real one: the same
question always gets the same answer. Different seeds are different boards
with the same statistics.

The correction the CYD could make: the bias moved by the mean drift for
the number of inputs lit, so the board flips, on average, where the model
does. ``--correct`` tries it.

Usage::

    python cnn/sim.py fit TRACE... --net NAME      # fit the board model -> cnn/board_model.json
    python cnn/sim.py NAME                         # a network on simulated boards
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from math import erf, sqrt
from pathlib import Path

import numpy as np

import data
import net as relay

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"
BOARD_MODEL = HERE / "board_model.json"


def phi(x: np.ndarray) -> np.ndarray:
    return 0.5 * (1 + np.vectorize(erf)(np.asarray(x) / sqrt(2)))


def fit(traces: list[Path], rn: relay.Net) -> dict:
    """Per count of lit inputs, the threshold's mean and spread (steps)."""
    lit, zs, yes = [], [], []
    for path in traces:
        for line in path.read_text().splitlines():
            if not line.startswith("CNN Q"):
                continue
            q = relay.Question.parse(line)
            if q.asked:
                lit.append(bin(q.bits).count("1"))
                zs.append(rn.neuron(q.layer, q.index).node_steps(q.bits, q.b))
                yes.append(q.answer)
    lit, zs, yes = np.array(lit), np.array(zs, dtype=float), np.array(yes)
    mus, sigmas = np.arange(-40, 100.5, 0.5), np.arange(2, 40.5, 0.5)
    mu, sigma, count = [0.0] * 10, [1.0] * 10, [0] * 10
    for n in range(1, 10):
        sel = lit == n
        count[n] = int(sel.sum())
        if count[n] < 50:
            continue
        z, y = zs[sel], yes[sel]
        best = None
        for s in sigmas:
            p = np.clip(phi((z[None, :] - mus[:, None]) / s), 1e-6, 1 - 1e-6)
            ll = np.where(y[None, :], np.log(p), np.log(1 - p)).sum(axis=1)
            i = int(ll.argmax())
            if best is None or ll[i] > best[0]:
                best = (ll[i], mus[i], s)
        mu[n], sigma[n] = float(best[1]), float(best[2])
    # Too few questions light every input to fit; carry the trend on.
    for n in range(2, 10):
        if count[n] < 50:
            mu[n] = mu[n - 1] + (mu[n - 1] - mu[n - 2])
            sigma[n] = sigma[n - 1]
    off = int((yes != (zs > 0)).sum())
    return {"mu": mu, "sigma": sigma, "count": count, "questions": len(zs),
            "off_the_model": off,
            "source": [p.name for p in traces], "net": rn.meta.get("config", {})}


class SimBoard:
    """A board with the measured drift: deterministic, one threshold per
    program and input pattern, drawn when first asked."""

    def __init__(self, model: dict, seed: int = 0, correct: bool = False):
        self.mu, self.sigma = np.array(model["mu"]), np.array(model["sigma"])
        self.correct = correct
        self.rng = np.random.default_rng(seed)
        self.tables: dict[int, np.ndarray] = {}

    def table(self, ne: relay.Neuron) -> np.ndarray:
        """Thresholds for every pattern of this neuron's inputs, in steps."""
        key = id(ne)
        if key not in self.tables:
            lit = np.array([bin(p).count("1") for p in range(1 << len(ne.w))])
            t = self.mu[lit] + self.sigma[lit] * self.rng.standard_normal(len(lit))
            if self.correct:                 # the bias moved by the mean drift
                t -= np.round(self.mu[lit]) - 1
            self.tables[key] = t
        return self.tables[key]

    def ask(self, ne: relay.Neuron, bits: int, b: int) -> bool:
        return ne.node_steps(bits, b) >= self.table(ne)[bits]

    def answers(self, ne: relay.Neuron, z: np.ndarray, pattern: np.ndarray) -> np.ndarray:
        """Vectorised: node steps and input patterns -> MATCH. A pattern
        with nothing lit is not asked: the bias alone answers."""
        return np.where(pattern == 0, z > 0, z >= self.table(ne)[pattern])


class SimLink:
    """A SimBoard behind board.Board's interface: the measured board's
    answers at the measured pace, so the viewer runs live without one."""

    name = "the simulated relay board"
    present = True

    def __init__(self, model: dict, seed: int = 0, correct: bool = False):
        self.board = SimBoard(model, seed, correct)
        self.last: tuple[list[int] | None, int | None] = (None, None)

    def ask(self, ne: relay.Neuron, bits: int, b: int) -> bool:
        codes = ne.codes(b)
        ms = relay.SETTLE_MS + (relay.WRITE_MS if codes != self.last[0] else 0) \
            + (relay.PRESENT_MS if bits != self.last[1] else 0)
        self.last = (codes, bits)
        time.sleep(ms / 1000)
        return self.board.ask(ne, bits, b)

    def close(self) -> None:
        pass


def hidden(rn: relay.Net, grids: np.ndarray, board: SimBoard | None) -> np.ndarray:
    """The network up to the readout on many drawings at once, every
    question answered by *board* (None: the model)."""
    x = np.asarray(grids, dtype=bool)[:, None]
    for conv in rn.convs:
        n, _c, h, w = x.shape
        p = np.pad(x, ((0, 0), (0, 0), (1, 1), (1, 1)))
        out = np.empty((n, len(conv.kernels), h, w), dtype=bool)
        for k, ker in enumerate(conv.kernels):
            z = np.full((n, h, w), ker.b, dtype=np.int32)
            pattern = np.zeros((n, h, w), dtype=np.int32)
            for i, ((ch, dy, dx), v) in enumerate(zip(ker.taps, ker.w)):
                lit = p[:, ch, 1 + dy:1 + dy + h, 1 + dx:1 + dx + w]
                z += v * lit
                pattern |= lit.astype(np.int32) << i
            steps = relay.UNIT * z + relay.UNIT // 2
            out[:, k] = steps > 0 if board is None else board.answers(ker, steps, pattern)
        x = out.reshape(n, len(conv.kernels), h // 2, 2, w // 2, 2).any(axis=(3, 5))
    x = x.reshape(len(x), -1)
    for dense in rn.denses:
        out = np.empty((len(x), len(dense.neurons)), dtype=bool)
        for j, ne in enumerate(dense.neurons):
            z = np.full(len(x), ne.b, dtype=np.int32)
            pattern = np.zeros(len(x), dtype=np.int32)
            for i, (t, v) in enumerate(zip(ne.taps, ne.w)):
                z += v * x[:, t]
                pattern |= x[:, t].astype(np.int32) << i
            steps = relay.UNIT * z + relay.UNIT // 2
            out[:, j] = steps > 0 if board is None else board.answers(ne, steps, pattern)
        x = out
    return x


def read(rn: relay.Net, grids: np.ndarray, board: SimBoard | None) -> np.ndarray:
    """The digits the board reads: the network, then the bar."""
    h = hidden(rn, grids, board)
    ask = relay.model_ask if board is None else board.ask
    return np.array([rn.readout.decide(row, relay.Asker(relay.Run(-1), ask))[0] for row in h])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", help="'fit', or a network in cnn/models/")
    ap.add_argument("traces", nargs="*", type=Path)
    ap.add_argument("--net", help="fit: the network the traces ran")
    ap.add_argument("--boards", type=int, default=3, help="simulated boards to average")
    args = ap.parse_args(argv)

    if args.what == "fit":
        rn = relay.Net.load(MODELS / f"{args.net}.json")
        model = fit(args.traces, rn)
        BOARD_MODEL.write_text(json.dumps(model, indent=1) + "\n")
        print(f"{model['questions']} questions, {model['off_the_model']} off the model")
        print("lit   drift  spread   questions")
        for n in range(1, 10):
            print(f"{n:3d}  {model['mu'][n]:+6.1f}  {model['sigma'][n]:6.1f}   {model['count'][n]:6d}")
        return 0

    model = json.loads(BOARD_MODEL.read_text())
    rn = relay.Net.load(MODELS / f"{args.what}.json")
    grids, labels = data.load(False, rn.meta["grid"])
    exact = (read(rn, grids, None) == labels).mean()
    print(f"{args.what}: the model {exact:.2%}")
    for correct in (False, True):
        accs = [(read(rn, grids, SimBoard(model, seed, correct)) == labels).mean()
                for seed in range(args.boards)]
        print(f"  simulated board{', drift corrected' if correct else ''}: "
              f"{np.mean(accs):.2%} (boards: {', '.join(f'{a:.1%}' for a in accs)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

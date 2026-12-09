"""
train.py
========

Trains the relay CNN on MNIST as the CYD sees it (data.py) and exports it
to the integer network in net.py: nine inputs a neuron, weights the pots
can hold, every threshold a bias the calibration covers.

How a network of steps and nine-input neurons trains
----------------------------------------------------
1. Wide. Every neuron sees everything it could - a conv kernel all the
   maps' 3 x 3 taps, a dense neuron every bit - with float weights. The
   activations are already the relay's 0/1, trained through a
   straight-through gradient, with batch norm in front of each.
2. Prune. Each epoch every neuron keeps fewer inputs, its largest weights,
   until it has nine.
3. Quantise. Weights are rounded to -7..+7 units in the forward pass, each
   neuron on its own scale, coarse enough that its threshold fits the bias
   range too; the readout shares one scale, so the digits' sums compare.
   Batch norm's statistics are then frozen, so the network trained is the
   network exported, and the epoch kept is the best on 5,000 training
   digits held out - the test set only scores the result.
4. Export. Batch norm then a step is a threshold, so it folds into the
   integer bias exactly; the integer network gives the trained network's
   answers - this checks it does - and net.py runs it.

Usage::

    python cnn/train.py                          # the default network
    python cnn/train.py --grid 24 --convs 8 16 --dense 128 64
    python cnn/train.py --edges                  # conv 1: the CONV screen's kernels
    python cnn/train.py --sweep                  # several sizes, tabulated
    python cnn/train.py --report NAME            # a saved network's results, refreshed
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

import data
import net as relay
from net import B_MAX, B_MIN, W_MAX

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"

#: SCAN on the same 10,000 test digits (README: nine features, ten
#: detectors and head-to-heads), and the best any rule of its nine bits does.
SCAN_ACCURACY, SCAN_LIMIT = 0.768, 0.786

#: The CONV screen's kernels (cyd/include/conv.h): +-1 is 7 units, and the
#: bias -168 steps is 16 x -11 + 8 - fire when the line beats its sides by 2.
EDGES = {"HORIZ": [0, -1, 0, 1, 1, 1, 0, -1, 0],
         "VERT": [0, 1, 0, -1, 1, -1, 0, 1, 0],
         "DIAG \\": [1, 0, -1, 0, 1, 0, -1, 0, 1],
         "DIAG /": [-1, 0, 1, 0, 1, 0, 1, 0, -1]}
EDGE_W, EDGE_B = 7, -11

#: A conv tap ``(channel, dy, dx)`` from its index in ``(C, 3, 3)``; tap i
#: is relay P(i+1), so conv 1's patch is in reading order, as in conv.h.
def conv_tap(i: int) -> tuple[int, int, int]:
    return (i // 9, i % 9 // 3 - 1, i % 3 - 1)


HELD_OUT = 5000           # training digits kept back to pick the epoch


@dataclass(frozen=True)
class Config:
    grid: int = 16
    convs: tuple[int, ...] = (4, 8)          # kernels (passes) per conv layer
    dense: tuple[int, ...] = (64,)           # neurons per dense layer
    edges: bool = False                      # conv 1: the CONV screen's kernels
    wide: int = 8                            # epochs with every input
    prune: int = 10                          # epochs shrinking fan-ins to nine
    quant: int = 14                          # epochs on the pots' levels
    batch: int = 256
    lr: float = 3e-3
    seed: int = 1
    board: str = ""                          # "", "measured" or "corrected": see board_step

    @property
    def name(self) -> str:
        return (f"g{self.grid}_c{'-'.join(map(str, self.convs))}"
                f"_d{'-'.join(map(str, self.dense))}{'_edges' if self.edges else ''}"
                f"{'_' + self.board if self.board else ''}")

    def describe(self) -> str:
        convs = " -> ".join(f"{k} passes" for k in self.convs)
        edges = " (the first: CONV's edges)" if self.edges else ""
        dense = " -> ".join(map(str, self.dense))
        board = f", trained on the {self.board} board" if self.board else ""
        return (f"{self.grid}x{self.grid} grid, conv {convs}{edges}, dense {dense}, "
                f"readout 10{board}")


# --------------------------------------------------------------------------
# The network, trainable
# --------------------------------------------------------------------------

class Step(torch.autograd.Function):
    """MATCH: 1 when z >= 0. Backward, straight through where batch norm
    puts z within one of the threshold."""

    @staticmethod
    def forward(ctx, z):
        ctx.save_for_backward(z)
        return (z >= 0).to(z.dtype)

    @staticmethod
    def backward(ctx, grad):
        (z,) = ctx.saved_tensors
        return grad * (z.abs() <= 1).to(grad.dtype)


step = Step.apply


def round_ste(x: torch.Tensor) -> torch.Tensor:
    """Round going forward, the identity coming back."""
    return x + (torch.round(x) - x).detach()


class Sparse(nn.Module):
    """A layer of neurons: weights, a fan-in mask and, once ``quant`` is
    set, integer weights on a scale.

    A hidden layer ends in batch norm and a step, whose threshold has to
    fit the bias range as well, so each neuron's scale is the coarser of
    what its largest weight and its threshold need. The readout has no
    norm and one scale for all ten digits.
    """

    def __init__(self, shape: tuple[int, ...], norm: bool):
        super().__init__()
        self.full = math.prod(shape[1:])
        self.weight = nn.Parameter(torch.randn(shape) / math.sqrt(self.full))
        self.register_buffer("mask", torch.ones(shape))
        bn = nn.BatchNorm2d if len(shape) == 4 else nn.BatchNorm1d
        self.norm = bn(shape[0]) if norm else None
        self.quant = False

    def rows(self, t: torch.Tensor) -> torch.Tensor:
        return t.reshape(t.shape[0], -1)

    def threshold(self) -> tuple[torch.Tensor, torch.Tensor]:
        """Per neuron, the threshold batch norm puts on ``sign * z`` and
        the sign of its gain: the neuron fires when ``sign * z >= t``."""
        bn = self.norm
        g = bn.weight.detach()
        sign = torch.where(g >= 0, 1.0, -1.0)
        sigma = (bn.running_var + bn.eps).sqrt()
        t = bn.running_mean - bn.bias.detach() * sigma / (sign * g.abs().clamp_min(1e-4))
        return sign * t, sign

    def scale(self) -> torch.Tensor:
        peak = self.rows(self.weight.detach() * self.mask).abs().amax(1)
        if self.norm is None:
            return (peak.max() / W_MAX).clamp_min(1e-8)
        t, _ = self.threshold()
        s = torch.maximum(peak / W_MAX, torch.maximum(t.clamp_min(0) / (-B_MIN - 0.01),
                                                      (-t).clamp_min(0) / (B_MAX - 0.01)))
        return s.clamp_min(1e-8)

    def effective(self) -> torch.Tensor:
        w = self.weight * self.mask
        if not self.quant:
            return w
        s = self.scale()
        if s.dim():
            s = s.reshape((-1,) + (1,) * (w.dim() - 1))
        return s * torch.clamp(round_ste(w / s), -W_MAX, W_MAX)

    def prune(self, keep: int) -> None:
        w = self.rows((self.weight.detach() * self.mask).abs())
        if keep >= w.shape[1]:
            return
        m = torch.zeros_like(w).scatter_(1, w.topk(keep, dim=1).indices, 1.0)
        self.mask.copy_(m.reshape(self.mask.shape))


class RelayCNN(nn.Module):
    def __init__(self, cfg: Config):
        super().__init__()
        if cfg.grid % 2 ** len(cfg.convs):
            raise ValueError(f"a {cfg.grid} grid cannot be pooled {len(cfg.convs)} times")
        self.fixed = cfg.edges
        convs, chans = [], 1
        for i, k in enumerate(cfg.convs):
            if i == 0 and cfg.edges:
                if k != len(EDGES):
                    raise ValueError(f"--edges is {len(EDGES)} kernels, not {k}")
                w = torch.tensor(list(EDGES.values()), dtype=torch.float32) * EDGE_W
                self.register_buffer("edge_w", w.reshape(k, 1, 3, 3))
            else:
                convs.append(Sparse((k, chans, 3, 3), norm=True))
            chans = k
        self.convs = nn.ModuleList(convs)
        fan = chans * (cfg.grid // 2 ** len(cfg.convs)) ** 2
        denses = []
        for h in cfg.dense:
            denses.append(Sparse((h, fan), norm=True))
            fan = h
        self.denses = nn.ModuleList(denses)
        self.readout = Sparse((10, fan), norm=False)
        self.readout_bias = nn.Parameter(torch.zeros(10))
        self.log_temp = nn.Parameter(torch.tensor(math.log(0.25)))
        # The measured board (sim.py): where its threshold sits, and how far
        # it strays, for each count of lit inputs - drift corrected or not.
        self.board, self.noisy_eval = bool(cfg.board), False
        if cfg.board:
            import sim

            m = json.loads(sim.BOARD_MODEL.read_text())
            mu = torch.tensor(m["mu"])
            if cfg.board == "corrected":
                mu = mu - (torch.round(mu) - 1)
            self.register_buffer("board_mu", mu)
            self.register_buffer("board_sigma", torch.tensor(m["sigma"]))

    def layers(self) -> list[Sparse]:
        return [*self.convs, *self.denses, self.readout]

    def noisy(self) -> bool:
        return self.board and (self.training or self.noisy_eval)

    def board_answer(self, steps: torch.Tensor, lit: torch.Tensor) -> torch.Tensor:
        """MATCH as the measured board gives it: the node in *steps* against
        a threshold drawn for the count of *lit* inputs. Nothing lit is not
        asked: the bias alone answers."""
        n = lit.round().long().clamp(0, relay.FAN_IN)
        threshold = self.board_mu[n] + self.board_sigma[n] * torch.randn_like(steps)
        return torch.where(n == 0, steps > 0, steps >= threshold).float()

    def board_step(self, lay: Sparse, z: torch.Tensor, x: torch.Tensor) -> torch.Tensor:
        """A hidden layer's answers. Once batch norm is frozen and the board
        is being trained on, forward is what the board would say, from each
        neuron's integer margin; backward is the step's straight-through
        gradient either way."""
        y = step(lay.norm(z))
        if not (self.noisy() and lay.quant and not lay.norm.training):
            return y
        with torch.no_grad():
            conv = z.dim() == 4
            shape = (1, -1, 1, 1) if conv else (1, -1)
            s = lay.scale()
            t, sign = lay.threshold()
            margin = (sign.view(shape) * torch.round(z / s.view(shape))
                      - torch.ceil(t / s).view(shape))
            live = (lay.effective() != 0).float()
            lit = F.conv2d(x, live, padding=1) if conv else F.linear(x, live)
            yes = self.board_answer(relay.UNIT * margin + relay.UNIT // 2, lit)
        return y + (yes - y).detach()

    def hidden(self, x: torch.Tensor) -> torch.Tensor:
        if self.fixed:
            z = F.conv2d(x, self.edge_w, padding=1) + EDGE_B
            y = (z >= 0).float()
            if self.noisy():
                y = self.board_answer(relay.UNIT * z + relay.UNIT // 2,
                                      F.conv2d(x, (self.edge_w != 0).float(), padding=1))
            x = F.max_pool2d(y, 2)
        for lay in self.convs:
            x = F.max_pool2d(self.board_step(lay, F.conv2d(x, lay.effective(), padding=1), x), 2)
        x = x.flatten(1)
        for lay in self.denses:
            x = self.board_step(lay, F.linear(x, lay.effective()), x)
        return x

    def scores(self, h: torch.Tensor) -> torch.Tensor:
        """Each digit's ``w . x + b`` in weight units - the integers the
        board sums, once quantised."""
        s = self.readout.scale()
        b = self.readout_bias
        if self.readout.quant:
            b = s * torch.clamp(round_ste(b / s), B_MIN, B_MAX)
        return (F.linear(h, self.readout.effective()) + b) / s

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.scores(self.hidden(x)) * self.log_temp.exp()


# --------------------------------------------------------------------------
# Training
# --------------------------------------------------------------------------

def kept(full: int, t: float) -> int:
    """Inputs a neuron keeps at fraction *t* of the pruning: cubic, so most
    go early, while the network still has room to adapt."""
    return round(relay.FAN_IN + (full - relay.FAN_IN) * (1 - t) ** 3)


@torch.no_grad()
def predict(model: RelayCNN, x: torch.Tensor, batch: int = 2000) -> torch.Tensor:
    """The arg-max. Once quantised the scores are integers; rounded, so a
    tie goes to the lower digit, as on the board."""
    model.eval()
    out = []
    for i in range(0, len(x), batch):
        z = model.scores(model.hidden(x[i:i + batch]))
        out.append((z.round() if model.readout.quant else z).argmax(1))
    return torch.cat(out)


def train(cfg: Config, sets, device: str) -> RelayCNN:
    (xtr, ytr), (xte, yte) = sets
    torch.manual_seed(cfg.seed)
    order = np.random.default_rng(cfg.seed).permutation(len(xtr))
    held, fit = order[:HELD_OUT], order[HELD_OUT:]

    def tensors(x, y):
        return (torch.tensor(x, dtype=torch.float32, device=device)[:, None],
                torch.tensor(y, dtype=torch.long, device=device))

    X, Y = tensors(xtr[fit], ytr[fit])
    Xh, Yh = tensors(xtr[held], ytr[held])
    Xt, Yt = tensors(xte, yte)

    model = RelayCNN(cfg).to(device)
    epochs = cfg.wide + cfg.prune + cfg.quant
    steps = epochs * math.ceil(len(X) / cfg.batch)
    opt = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda i: 0.02 + 0.98 * 0.5 * (1 + math.cos(math.pi * min(i / steps, 1))))
    best, kept_state = -1.0, None
    for epoch in range(epochs):
        phase, frozen = "wide", False
        if cfg.wide <= epoch < cfg.wide + cfg.prune:
            phase = "prune"
            t = (epoch - cfg.wide + 1) / cfg.prune
            for lay in model.layers():
                lay.prune(kept(lay.full, t))
        elif epoch >= cfg.wide + cfg.prune:
            phase = "quant"
            frozen = epoch >= cfg.wide + cfg.prune + cfg.quant // 3
            for lay in model.layers():
                lay.quant = True
        model.train()
        if frozen:
            for lay in model.layers():
                if lay.norm is not None:
                    lay.norm.eval()
        start, total = time.time(), 0.0
        for idx in torch.randperm(len(X), device=device).split(cfg.batch):
            loss = F.cross_entropy(model(X[idx]), Y[idx])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
            sched.step()
            total += loss.item() * len(idx)
        model.noisy_eval = model.board        # pick the epoch as the board would read
        held_acc = (predict(model, Xh) == Yh).float().mean().item()
        model.noisy_eval = False
        test_acc = (predict(model, Xt) == Yt).float().mean().item()
        mark = ""
        if frozen and held_acc > best:
            best, kept_state, mark = held_acc, copy.deepcopy(model.state_dict()), " *"
        fan = max(int(lay.rows(lay.mask).sum(1).max()) for lay in model.layers())
        print(f"  epoch {epoch + 1:2d}/{epochs} {phase:<5}{'/frozen' if frozen else '       '}"
              f" fan-in {fan:4d}  loss {total / len(X):.3f}  held out {held_acc:6.2%}"
              f"  test {test_acc:6.2%}  ({time.time() - start:.1f} s){mark}", flush=True)
    model.load_state_dict(kept_state)
    model.eval()
    return model


# --------------------------------------------------------------------------
# Export: the trained network as integers
# --------------------------------------------------------------------------

def _neurons(lay: Sparse, tap) -> list[relay.Neuron]:
    """A hidden layer's neurons, batch norm folded into the bias: weights
    rounded exactly as the forward pass rounds them, and each neuron firing
    when ``sign * z >= t``, z being its scale times the integer sum."""
    w = lay.rows(lay.weight.detach() * lay.mask)
    mask = lay.rows(lay.mask)
    s = lay.scale()
    t, sign = lay.threshold()
    q = torch.clamp(torch.round(w / s[:, None]), -W_MAX, W_MAX) * sign[:, None]
    b = -torch.ceil(t.double() / s.double())
    out = []
    for j in range(len(w)):
        idx = [i for i in range(w.shape[1]) if mask[j, i] and q[j, i] != 0]
        out.append(relay.Neuron([tap(i) for i in idx], [int(q[j, i]) for i in idx],
                                int(min(B_MAX, max(B_MIN, b[j])))))
    return out


def export(model: RelayCNN, cfg: Config) -> relay.Net:
    convs = []
    if model.fixed:
        convs.append(relay.ConvPool("conv1", [
            relay.Neuron([conv_tap(i) for i in range(9) if k[i]],
                         [EDGE_W * v for v in k if v], EDGE_B) for k in EDGES.values()]))
    for lay in model.convs:
        convs.append(relay.ConvPool(f"conv{len(convs) + 1}", _neurons(lay, conv_tap)))
    denses = [relay.Dense(f"dense{i + 1}", _neurons(lay, int))
              for i, lay in enumerate(model.denses)]

    lay = model.readout
    w = lay.rows(lay.weight.detach() * lay.mask)
    s = lay.scale()
    q = torch.clamp(torch.round(w / s), -W_MAX, W_MAX)
    bias = torch.clamp(torch.round(model.readout_bias.detach() / s), B_MIN, B_MAX)
    readout = []
    for c in range(10):
        idx = [i for i in range(w.shape[1]) if lay.mask[c, i] and q[c, i] != 0]
        readout.append(relay.Neuron(idx, [int(q[c, i]) for i in idx], int(bias[c])))
    meta = {"config": asdict(cfg), "grid": cfg.grid,
            "input": f"{cfg.grid} x {cfg.grid} ink grid (cnn/data.py)",
            "conv1_names": list(EDGES) if cfg.edges else None}
    return relay.Net(convs, denses, relay.Readout("readout", readout), meta)


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def evaluate(rn: relay.Net, sets, runs: int = 200) -> dict:
    """Accuracy on the test set, as the arg-max and as the bar reads it on
    the board, and the questions and board time a drawing takes (on *runs*
    test digits, question by question)."""
    (xtr, ytr), (xte, yte) = sets
    pred = rn.predict(xte)
    board, clamped = rn.predict_board(xte)
    per = [float((board[yte == d] == d).mean()) for d in range(10)]
    pick = np.random.default_rng(0).choice(len(xte), size=min(runs, len(xte)),
                                           replace=False)
    counts, ms, by_layer = [], [], {}
    for i in pick:
        r = rn.run(xte[i])
        assert r.digit == board[i], "the question-by-question run disagrees"
        counts.append(len(r.questions))
        ms.append(r.ms(rn))
        for q in r.questions:
            by_layer[q.layer] = by_layer.get(q.layer, 0) + 1
    return {"test": float((pred == yte).mean()),
            "board": float((board == yte).mean()),
            "train": float((rn.predict(xtr) == ytr).mean()),
            "clamped": int(clamped),
            "per_digit": per,
            "questions": {"mean": float(np.mean(counts)),
                          "median": float(np.median(counts)),
                          "max": int(np.max(counts)),
                          "by_layer": {k: v / len(pick) for k, v in by_layer.items()}},
            "seconds": {"mean": float(np.mean(ms)) / 1000,
                        "p90": float(np.percentile(ms, 90)) / 1000,
                        "max": float(np.max(ms)) / 1000},
            "programs": rn.programs}


def print_report(name: str, rn: relay.Net, ev: dict) -> None:
    q, s = ev["questions"], ev["seconds"]
    print(f"\n{name}: {rn.programs} programs")
    print(f"  test accuracy   {ev['board']:6.2%} as the board reads it "
          f"(arg-max {ev['test']:.2%}, train {ev['train']:.2%}; "
          f"{ev['clamped']} drawings with a clamped bar)")
    print(f"  SCAN            {SCAN_ACCURACY:6.2%} (the best rule of its nine features: "
          f"{SCAN_LIMIT:.1%})")
    print("  per digit       " + "  ".join(f"{d}:{a:.0%}"
                                          for d, a in enumerate(ev["per_digit"])))
    print(f"  questions       {q['mean']:.0f} a drawing (median {q['median']:.0f}, "
          f"max {q['max']}): " + ", ".join(f"{k} {v:.0f}" for k, v in q["by_layer"].items()))
    print(f"  board time      {s['mean']:.0f} s a drawing (90% within {s['p90']:.0f} s, "
          f"max {s['max']:.0f} s)", flush=True)


def make(cfg: Config, device: str) -> tuple[relay.Net, dict]:
    sets = (data.load(True, cfg.grid), data.load(False, cfg.grid))
    print(f"\n{cfg.name}: {cfg.describe()}", flush=True)
    model = train(cfg, sets, device)
    rn = export(model, cfg)
    xte = sets[1][0]
    agree = (predict(model, torch.tensor(xte, dtype=torch.float32,
                                         device=device)[:, None]).cpu().numpy()
             == rn.predict(xte)).mean()
    bad = relay.check_codes(rn)
    print(f"  the integer network agrees with the trained one on {agree:.2%} of the "
          f"test set; {'every program sound' if not bad else f'{len(bad)} unsound: {bad[:3]}'}")
    ev = evaluate(rn, sets)
    ev["agree"] = float(agree)
    rn.meta["results"] = ev
    rn.save(MODELS / f"{cfg.name}.json")
    print_report(cfg.name, rn, ev)
    return rn, ev


SWEEP = [Config(grid=12, convs=(8, 16), dense=(128, 64)),
         Config(grid=16, convs=(4, 8), dense=(64,)),
         Config(grid=16, convs=(4, 8), dense=(64,), edges=True),
         Config(grid=16, convs=(8, 16), dense=(128, 64)),
         Config(grid=16, convs=(8, 16, 32), dense=(128, 64)),
         Config(grid=24, convs=(8, 16), dense=(128, 64)),
         Config(grid=24, convs=(8, 16, 32), dense=(128, 64)),
         Config(grid=32, convs=(4, 8, 16), dense=(128, 64)),
         Config(grid=32, convs=(8, 16, 32), dense=(128, 64))]


def table(rows: list[tuple[Config, dict]]) -> None:
    print(f"\n{'network':<26}{'programs':>9}{'accuracy':>10}{'questions':>11}"
          f"{'board time':>12}")
    print(f"{'SCAN (nine features)':<26}{65:>9}{SCAN_ACCURACY:>10.1%}{11:>11}"
          f"{'0.25 s':>12}")
    for cfg, ev in rows:
        print(f"{cfg.name:<26}{ev['programs']:>9}{ev['board']:>10.1%}"
              f"{ev['questions']['mean']:>11.0f}{ev['seconds']['mean']:>10.0f} s")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", type=int, default=Config.grid, choices=data.SIZES)
    ap.add_argument("--convs", type=int, nargs="+", default=list(Config.convs),
                    help="kernels (passes) in each conv layer")
    ap.add_argument("--dense", type=int, nargs="+", default=list(Config.dense),
                    help="neurons in each dense layer")
    ap.add_argument("--edges", action="store_true", help="conv 1: the CONV screen's kernels")
    ap.add_argument("--board", choices=("measured", "corrected"), default="",
                    help="train on the measured board's answers (sim.py), drift corrected or not")
    ap.add_argument("--seed", type=int, default=Config.seed)
    ap.add_argument("--sweep", action="store_true", help="train several sizes, tabulate")
    ap.add_argument("--report", metavar="NAME", help="report a saved network")
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args(argv)

    device = "cuda" if torch.cuda.is_available() and not args.cpu else "cpu"
    if args.report:
        path = MODELS / f"{args.report}.json"
        rn = relay.Net.load(path)
        g = rn.meta["grid"]
        ev = evaluate(rn, (data.load(True, g), data.load(False, g)))
        ev["agree"] = rn.meta.get("results", {}).get("agree")
        rn.meta["results"] = ev                 # refreshed: timing, accuracy
        rn.save(path)
        print_report(args.report, rn, ev)
        return 0
    if not args.sweep:
        make(Config(grid=args.grid, convs=tuple(args.convs), dense=tuple(args.dense),
                    edges=args.edges, seed=args.seed, board=args.board), device)
        return 0
    rows = []
    for cfg in SWEEP:
        rows.append((cfg, make(cfg, device)[1]))
        table(rows)
    return 0


if __name__ == "__main__":
    sys.exit(main())

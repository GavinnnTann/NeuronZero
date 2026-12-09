"""
dashboard.py
============

The overview's widgets: the neuron drawn as a dataflow graph, and the panels
that read it out.

:mod:`visualizer` draws the machine - relays, contacts, the ladder. These
draw the computation the machine performs, so a classification reads as a
programmable neural accelerator first and a relay board second. They are
passive renderers like the rest: they are handed a
:class:`~relay.RelayNetwork`, a :class:`~model.ForwardTrace` or a list of
checks, and draw it. The only clock they know is the ``now`` they are
given, so the live app (wall time) and the recorder (a virtual clock) move
the same particles.

Contents
--------
``PipelineBar``         the storyboard, each equivalence check under the
                        stage it vouches for, and MATCH under OUTPUT
``NeuronGraphView``     inputs -> weights -> sum -> comparator -> MATCH, with
                        the signal flowing along the edges as it propagates
``NeuronParamsView``    the weights, bias, threshold, weighted sum and margin
``ClassificationCard``  the verdict, its confidence and the MATCH line
``EquivalenceMap``      all 512 inputs, and any one where an implementation
                        disagrees
``MarginHistogram``     how far each of the 512 inputs lands from the
                        threshold
``CheckList``           the checks spelled out on the Verification tab

The graph and the parameter panel take any neuron of nine named inputs -
a digit detector on pixels or features, or the snake's "does move a beat
move b?" on the Snake tab.
"""

from __future__ import annotations

import bisect
import math
import tkinter as tk
from tkinter import font as tkfont
from typing import Callable, Iterable, Sequence

import numpy as np

from model import GRID_SIZE, N_INPUTS, PIXEL_NAMES, ForwardTrace
from visualizer import (
    MONO_PREFERENCE,
    SANS_PREFERENCE,
    Palette,
    pick_font,
    rounded_rect,
)


def blend(a: str, b: str, t: float) -> str:
    """Mix two ``#rrggbb`` colours: ``t = 0`` is *a*, ``t = 1`` is *b*.

    Tk has no alpha, so a fading ring is drawn by walking its colour toward
    the background instead.
    """
    t = min(max(t, 0.0), 1.0)
    ca = [int(a[k:k + 2], 16) for k in (1, 3, 5)]
    cb = [int(b[k:k + 2], 16) for k in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))


# --------------------------------------------------------------------------
# The storyboard
# --------------------------------------------------------------------------

#: The journey from a training set to a machine that clicks: key, box label,
#: and a caption short enough to sit inside the box. The keys are what the
#: checks and the animation refer to.
PIPELINE_STAGES: tuple[tuple[str, str, str], ...] = (
    ("data", "DATA", "72 examples"),
    ("torch", "PyTorch", "1 neuron, SGD"),
    ("quant", "QUANT", "float -> Q4.12"),
    ("rtl", "Verilog", "adder + sign"),
    ("fpga", "FPGA", "CMOD A7 35T"),
    ("relay", "RELAYS", "19 coils"),
    ("out", "OUTPUT", 'is it a "0"?'),
)


class PipelineBar(tk.Canvas):
    """The storyboard, the equivalence checks and the MATCH line in one strip.

    Seven stages hand one model down from a training set to copper. Each
    check sits under the stage it vouches for - the trained neuron under
    PyTorch, the RTL under Verilog, the netlist under RELAYS - and OUTPUT
    carries the MATCH line of the classification on screen. Read left to
    right it is one sentence: this model, handed down, still computes the
    same function, and this is what it just answered.

    A check reads "..." until it has run, and the summary says CHECKING, so
    the strip never claims a match nobody checked.
    """

    HEIGHT = 66
    CHIP_W = 124

    def __init__(self, master: tk.Misc, *, width: int = 1240, **kwargs) -> None:
        super().__init__(master, width=width, height=self.HEIGHT, bg=Palette.BG,
                         highlightthickness=0, **kwargs)
        self.w = width
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)
        self._small = tkfont.Font(family=self.mono, size=7)
        self._small_bold = tkfont.Font(family=self.mono, size=7, weight="bold")
        self.stages: tuple[tuple[str, str, str], ...] = PIPELINE_STAGES
        self.active: str | None = None
        self.done: set[str] = set()
        #: Stage key -> (name, value, ok); ``ok`` is ``None`` until run.
        self.checks: dict[str, tuple[str, str, bool | None]] = {}
        #: The MATCH line: ``None`` before a verdict, else the output bit.
        self.output: bool | None = None
        self.render()

    # -- state ------------------------------------------------------------

    def set_active(self, key: str | None, *, mark_done: bool = True) -> None:
        """Light one stage; earlier stages stay lit so the path is visible."""
        if key is not None and mark_done:
            order = [k for k, _l, _d in self.stages]
            if key in order:
                self.done = set(order[:order.index(key) + 1])
        self.active = key
        self.render()

    def reset(self) -> None:
        self.active = None
        self.done = set()
        self.output = None
        self.render()

    def set_stages(self, stages: Sequence[tuple[str, str, str]]) -> None:
        """Relabel the stages - same keys, different hardware underneath."""
        self.stages = tuple(stages)
        self.render()

    def set_checks(self, rows: Sequence[tuple[str, str, str, bool | None]]) -> None:
        """``(stage key, name, value, ok)`` for each check."""
        self.checks = {key: (name, value, ok) for key, name, value, ok in rows}
        self.render()

    def set_output(self, fired: bool | None) -> None:
        self.output = fired
        self.render()

    # -- drawing ----------------------------------------------------------

    def render(self) -> None:
        self.delete("all")
        n = len(self.stages)
        margin, arrow = 2, 18
        span = self.w - self.CHIP_W - 12
        box_w = (span - margin - (n - 1) * arrow) / n
        y0, y1 = 14, 46
        badge_y = 57

        self.create_text(margin, 1, anchor="nw",
                         text="FROM MACHINE LEARNING TO HARDWARE",
                         fill=Palette.TEXT_FAINT, font=(self.sans, 7, "bold"))

        for i, (key, label, detail) in enumerate(self.stages):
            x0 = margin + i * (box_w + arrow)
            x1 = x0 + box_w
            live = key == self.active
            passed = key in self.done
            if live:
                fill, edge, text = "#243a2c", Palette.LED_ON, Palette.LED_ON
            elif passed:
                fill, edge, text = Palette.PANEL, Palette.AMBER, Palette.AMBER
            else:
                fill, edge, text = Palette.PANEL_ALT, Palette.EDGE, Palette.TEXT_DIM
            rounded_rect(self, x0, y0, x1, y1, radius=6, fill=fill, outline=edge,
                         width=2 if live else 1)
            self.create_text((x0 + x1) / 2, y0 + 10, text=label, fill=text,
                             font=(self.sans, 9, "bold"))
            self.create_text((x0 + x1) / 2, y0 + 23, text=detail,
                             fill=Palette.TEXT_DIM if (live or passed)
                             else Palette.TEXT_FAINT, font=(self.mono, 7))
            if i < n - 1:
                ay = (y0 + y1) / 2
                self.create_line(x1 + 3, ay, x1 + arrow - 3, ay,
                                 fill=Palette.AMBER if passed else Palette.EDGE,
                                 width=2, arrow=tk.LAST)

            cx = (x0 + x1) / 2
            if key == "out":
                self._draw_output(cx, badge_y)
            elif key in self.checks:
                self._draw_check(cx, badge_y, *self.checks[key])

        self._draw_summary(self.w - self.CHIP_W, y0, y1, badge_y)

    def _draw_badge(self, cx: float, y: float, name: str, value: str,
                    colour: str) -> None:
        """A dot, a dim name and a bright value, centred on *cx*."""
        name_w = self._small.measure(name + " ")
        value_w = self._small_bold.measure(value)
        x = cx - (name_w + value_w + 10) / 2
        self.create_oval(x, y - 3, x + 6, y + 3, fill=colour, outline="")
        self.create_text(x + 10, y, anchor="w", text=name,
                         fill=Palette.TEXT_DIM, font=self._small)
        self.create_text(x + 10 + name_w, y, anchor="w", text=value,
                         fill=colour, font=self._small_bold)

    def _draw_check(self, cx: float, y: float, name: str, value: str,
                    ok: bool | None) -> None:
        colour = (Palette.LED_ON if ok else
                  Palette.RED if ok is False else Palette.TEXT_FAINT)
        self._draw_badge(cx, y, name, value, colour)

    def _draw_output(self, cx: float, y: float) -> None:
        if self.output is None:
            self._draw_badge(cx, y, "MATCH", "-", Palette.TEXT_FAINT)
        elif self.output:
            self._draw_badge(cx, y, "MATCH", "= 1", Palette.LED_ON)
        else:
            self._draw_badge(cx, y, "MATCH", "= 0", Palette.RED)

    def _draw_summary(self, x0: float, y0: float, y1: float, badge_y: float) -> None:
        """Every check at once: MATCH only when all of them have passed."""
        states = [ok for _n, _v, ok in self.checks.values()]
        if states and any(ok is False for ok in states):
            text, colour, fill = "MISMATCH  ✗", Palette.RED, "#26181a"
        elif states and all(ok for ok in states):
            text, colour, fill = "MATCH  ✓", Palette.LED_ON, "#16261d"
        else:
            text, colour, fill = "CHECKING", Palette.TEXT_FAINT, Palette.PANEL
        x1 = self.w - 2
        self.create_text(x0, 1, anchor="nw", text="EQUIVALENCE",
                         fill=Palette.TEXT_FAINT, font=(self.sans, 7, "bold"))
        rounded_rect(self, x0, y0, x1, y1, radius=6, fill=fill, outline=colour)
        self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=text, fill=colour,
                         font=(self.mono, 11, "bold"))
        passed = sum(1 for ok in states if ok)
        self.create_text((x0 + x1) / 2, badge_y,
                         text=f"{passed}/{len(states)} checks, all 512 inputs",
                         fill=Palette.TEXT_FAINT, font=self._small)


# --------------------------------------------------------------------------
# The neuron as a graph
# --------------------------------------------------------------------------


class _Path:
    """A polyline an edge's particles travel along, measured by length."""

    def __init__(self, points: Sequence[tuple[float, float]]) -> None:
        self.points = list(points)
        self.cum = [0.0]
        for (x0, y0), (x1, y1) in zip(self.points, self.points[1:]):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.length = self.cum[-1]

    def at(self, s: float) -> tuple[float, float]:
        """The point *s* pixels along the path."""
        i = min(max(bisect.bisect_right(self.cum, s) - 1, 0), len(self.points) - 2)
        seg = (self.cum[i + 1] - self.cum[i]) or 1.0
        t = (s - self.cum[i]) / seg
        (x0, y0), (x1, y1) = self.points[i], self.points[i + 1]
        return x0 + (x1 - x0) * t, y0 + (y1 - y0) * t

    def flat(self) -> list[float]:
        return [c for point in self.points for c in point]


def _bezier(p0, p1, p2, p3, steps: int = 22) -> list[tuple[float, float]]:
    """Sample a cubic Bezier into a polyline."""
    points = []
    for k in range(steps + 1):
        t = k / steps
        u = 1.0 - t
        points.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0]
                       + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                       u ** 3 * p0[1] + 3 * u * u * t * p1[1]
                       + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))
    return points


class NeuronGraphView(tk.Canvas):
    """One neuron as a dataflow graph, with the signal flowing through it.

    Left to right, one column per stage of a classification::

        inputs x_i  ->  weights w_i  ->  Σ w·x  ->  Σ > θ ?  ->  MATCH
                                                       ^
                                                   θ = -b

    Each input feeds exactly one weight; all nine weights fan into the
    summing node, drawn thicker the larger the weight, blue for positive and
    red for negative. The bias enters the comparator as its threshold. That
    is the neuron every build computes - the FPGA's adder tree, the relay
    ladder, the digipot summing node - so the hardware is one backend of
    this picture rather than the picture itself.

    The view reads the :class:`~relay.RelayNetwork` it is synced with: an
    input lights when its bit is latched, a weight when its relay closes,
    its edge into Σ when that contribution has settled, and so on, so the
    graph can never run ahead of the machine. Signal travels as particles
    at a fixed on-screen speed whatever pace the relays keep, and a node
    rings when the first of them arrives.
    """

    #: Pixels per second the signal travels along an edge, and between two
    #: particles on it: fixed, so the flow reads the same at any relay pace.
    SPEED = 150.0
    SPACING = 24.0
    #: Seconds a node rings when the signal first reaches it.
    PULSE_S = 0.45

    #: Column titles, numbered by the stage that fills them.
    COLUMNS = ("INPUTS", "WEIGHTS", "SUM", "COMPARE", "OUTPUT")

    def __init__(self, master: tk.Misc, *, width: int = 632, height: int = 492,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.BG,
                         highlightthickness=0, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)

        # What the neuron is: set by set_program.
        self.names: tuple[str, ...] = PIXEL_NAMES
        self.glyphs = True
        self.weights = np.zeros(N_INPUTS)
        self.bias = 0.0
        self.caption = ""
        self.question = 'is it a "0"?'
        #: How weights, sums and thresholds are written: floats for a
        #: trained neuron, whole pot steps for a hand-set program.
        self.fmt = "{:+.3f}"
        #: What the lamp says lit, and latched dark - and the dark colour:
        #: red where a dark lamp is a rejection.
        self.labels = ("MATCH", "NO MATCH")
        self.no_colour = Palette.RED

        self.show_path = False
        self.path: set[int] = set()
        #: The master clock's beat lamp: ``None`` when free-running.
        self.beat: bool | None = None

        self._pools: dict[tuple, list[tuple[int, int]]] = {}
        self._rings: dict[tuple, int] = {}
        self._clear_state()
        self._layout()
        self.render()
        self.bind("<Configure>", self._on_resize)

    def _on_resize(self, event: tk.Event) -> None:
        """Lay the graph out again for the new size; the flow carries on."""
        if (event.width, event.height) == (self.w, self.h):
            return
        self.w, self.h = event.width, event.height
        self.delete("flow")
        self.delete("ring")
        self._pools, self._rings = {}, {}
        self._layout()
        self.render()

    # -- state ------------------------------------------------------------

    def _clear_state(self) -> None:
        self.bits = np.zeros(len(self.names), dtype=int)
        self.started = False            # a classification is on the machine
        self.stage = 0
        self.lit: set[int] = set()
        self.energised: set[int] = set()
        self.summed: set[int] = set()
        self.sum_value: float | None = None
        self.evaluated = False
        self.margin = 0.0
        self.latched = False
        self.lamp = False
        #: When each live edge started carrying signal, on the caller's clock.
        self._activated: dict[tuple, float] = {}

    def set_program(self, names: Sequence[str], weights: Sequence[float],
                    bias: float, *, glyphs: bool, caption: str,
                    question: str, fmt: str = "{:+.3f}",
                    labels: tuple[str, str] = ("MATCH", "NO MATCH"),
                    no_colour: str = Palette.RED) -> None:
        """Show a neuron: its input names, weights and bias.

        *glyphs* draws each input's place in the 3x3 image beside it - for
        pixels, where the position is the meaning; features are named.
        *question* is what a lit lamp answers, and *labels* what the lamp is
        called lit and dark - a digit detector, or a snake's move against
        another: anything that is nine named inputs and twelve codes.
        """
        self.names = tuple(names)
        self.glyphs = glyphs
        self.weights = np.asarray(weights, dtype=float).reshape(-1)
        self.bias = float(bias)
        self.caption = caption
        self.question = question
        self.fmt = fmt
        self.labels = labels
        self.no_colour = no_colour
        self.reset()

    def reset(self) -> None:
        """Nothing on the machine: every edge quiet, every node dark."""
        self._clear_state()
        self.show_path = False
        self.path = set()
        self.delete("flow")
        self.delete("ring")
        self._pools = {}
        self._rings = {}
        self._layout()
        self.render()

    def show_preview(self, bits: Sequence[int] | None) -> None:
        """The drawing's nine bits waiting at the inputs, before a run."""
        if self.started:
            return
        self.bits = (np.zeros(len(self.names), dtype=int) if bits is None
                     else np.asarray(bits, dtype=int).reshape(-1))
        self.render()

    def sync(self, network, now: float) -> None:
        """Adopt the machine's state; *now* stamps any edge that just went live."""
        bits = np.array([r.input_bit for r in network.relays], dtype=int)
        self.bits = bits
        self.started = True
        self.stage = network.current_stage
        self.lit = {i for i, tap in enumerate(network.input_taps)
                    if tap and bits[i]}
        self.energised = {i for i, r in enumerate(network.relays)
                          if r.energized}
        self.summed = {i for i in network.bus.settled if bits[i]}
        self.sum_value = network.bus.total if network.bus.active else None
        self.evaluated = network.verdict.evaluated
        self.margin = network.verdict.logit
        self.latched = network.output_lamp.latched
        self.lamp = network.output_lamp.lit

        live = self._live_edges()
        for key in live:
            self._activated.setdefault(key, now)
        for key in [k for k in self._activated if k not in live]:
            del self._activated[key]
            self._hide(key)
        self.render()

    def set_path(self, visible: bool, indices: Iterable[int] = ()) -> None:
        """Educational Mode: ring the path the live signal took."""
        self.show_path = bool(visible)
        self.path = set(indices)
        self.render()

    def set_stage(self, stage: int) -> None:
        if stage != self.stage:
            self.stage = stage
            self.render()

    def set_beat(self, on: bool | None) -> None:
        """Light the clock's beat lamp; ``None`` hides it (free-running)."""
        if on != self.beat:
            self.beat = on
            self.render()

    def _live_edges(self) -> set[tuple]:
        keys = {("in", i) for i in self.lit}
        keys |= {("w", i) for i in self.summed}
        if self.evaluated:
            keys |= {("sum",), ("theta",)}
        if self.latched and self.lamp:
            keys.add(("out",))
        return keys

    # -- geometry ---------------------------------------------------------

    def _layout(self) -> None:
        n = len(self.names)
        self.top, self.bottom = 54, self.h - 50
        pitch = (self.bottom - self.top) / max(n - 1, 1)
        self.rows = [self.top + i * pitch for i in range(n)]
        self.yc = (self.top + self.bottom) / 2

        self.x_in, self.r_in = 70, 12
        self.x_w, self.w_half, self.w_h = 174, 36, 12
        self.x_sum, self.r_sum = round(self.w * 0.53), 36
        self.x_cmp, self.cmp_hw, self.cmp_hh = round(self.w * 0.745), 48, 40
        self.x_out, self.r_out = self.w - 50, 24
        self.theta = (self.x_cmp, self.yc + 122)
        self.theta_hw, self.theta_hh = 50, 19

        paths: dict[tuple, _Path] = {}
        for i, y in enumerate(self.rows):
            paths[("in", i)] = _Path([(self.x_in + self.r_in, y),
                                      (self.x_w - self.w_half, y)])
            # Fan into the left of the summing node, each edge arriving
            # along a radius, like spokes.
            spread = (i - (n - 1) / 2) / max((n - 1) / 2, 1)
            angle = math.pi - spread * math.radians(58)
            ex = self.x_sum + self.r_sum * math.cos(angle)
            ey = self.yc + self.r_sum * math.sin(angle)
            sx, sy = self.x_w + self.w_half, y
            paths[("w", i)] = _Path(_bezier(
                (sx, sy), (sx + (ex - sx) * 0.45, sy),
                (ex + math.cos(angle) * 46, ey + math.sin(angle) * 46),
                (ex, ey)))
        paths[("sum",)] = _Path([(self.x_sum + self.r_sum, self.yc),
                                 (self.x_cmp - self.cmp_hw, self.yc)])
        tx, ty = self.theta
        paths[("theta",)] = _Path([(tx, ty - self.theta_hh),
                                   (tx, self.yc + self.cmp_hh)])
        paths[("out",)] = _Path([(self.x_cmp + self.cmp_hw, self.yc),
                                 (self.x_out - self.r_out, self.yc)])
        self.paths = paths

    @staticmethod
    def _target(key: tuple) -> tuple:
        """The node an edge delivers to - the one that rings on arrival."""
        kind = key[0]
        if kind == "in":
            return ("w", key[1])
        if kind == "w":
            return ("sum",)
        if kind in ("sum", "theta"):
            return ("cmp",)
        return ("out",)

    def _ring_coords(self, node: tuple, grow: float) -> list[float]:
        """The outline of *node*, pushed *grow* pixels outward."""
        if node[0] == "w":
            y = self.rows[node[1]]
            return [self.x_w - self.w_half - grow, y - self.w_h - grow,
                    self.x_w + self.w_half + grow, y + self.w_h + grow]
        if node[0] == "cmp":
            x, y = self.x_cmp, self.yc
            hw, hh = self.cmp_hw + grow * 1.2, self.cmp_hh + grow
            return [x - hw, y, x, y - hh, x + hw, y, x, y + hh]
        x, r = ((self.x_sum, self.r_sum) if node[0] == "sum"
                else (self.x_out, self.r_out))
        r += grow
        return [x - r, self.yc - r, x + r, self.yc + r]

    # -- colours ----------------------------------------------------------

    @property
    def _peak(self) -> float:
        return float(np.abs(self.weights).max()) or 1.0

    def _edge_style(self, key: tuple) -> tuple[str, float, str | None]:
        """``(line colour, width, particle colour or None)`` for an edge."""
        kind = key[0]
        if kind == "in":
            i = key[1]
            if i in self.lit:
                return Palette.LED_ON, 2, Palette.LED_ON_EDGE
            if self.bits[i]:
                return Palette.LED_DIM, 2, None
            return Palette.WIRE, 1, None
        if kind == "w":
            i = key[1]
            weight = float(self.weights[i])
            negative = weight < 0
            width = 1 + 3 * abs(weight) / self._peak
            if weight == 0:
                return Palette.WIRE, 1, None      # a zero weight adds nothing
            if i in self.summed:
                return ((Palette.RED, width, Palette.RED_BRIGHT) if negative
                        else (Palette.BLUE, width, Palette.BLUE_BRIGHT))
            if self.started and not self.bits[i]:
                return Palette.WIRE, 1, None       # a 0 carries nothing
            return (Palette.RED_DIM if negative else Palette.BLUE_DIM), width, None
        if kind == "sum":
            return ((Palette.AMBER, 3, Palette.AMBER_EDGE) if self.evaluated
                    else (Palette.WIRE, 2, None))
        if kind == "theta":
            return ((Palette.VIOLET, 2, Palette.VIOLET_BRIGHT) if self.evaluated
                    else (Palette.VIOLET_DIM, 2, None))
        if self.latched and self.lamp:
            return Palette.LED_ON, 3, Palette.LED_ON_EDGE
        return Palette.WIRE, 2, None

    def _on_path(self, key: tuple) -> bool:
        if not self.show_path:
            return False
        if key[0] in ("in", "w"):
            return key[1] in self.path
        if key[0] == "out":
            return self.latched and self.lamp
        return self.evaluated

    # -- static layer -----------------------------------------------------

    def render(self) -> None:
        """Redraw edges and nodes; the particles above them are left alone."""
        self.delete("static")
        self._draw_header()
        self._draw_edges()
        self._draw_nodes()
        self._draw_footer()
        # Edges at the bottom, particles on the edges, nodes over the
        # particles - so a particle disappears into the node it reaches.
        self.tag_lower("edge")
        self.tag_raise("node")
        self.tag_raise("ring")

    def _draw_header(self) -> None:
        columns = (self.x_in, self.x_w, self.x_sum, self.x_cmp, self.x_out)
        finished = self.latched
        for n, (x, title) in enumerate(zip(columns, self.COLUMNS), start=1):
            reached = self.stage >= n
            current = reached and self.stage == n and not finished
            colour = (Palette.LED_ON if current else
                      Palette.AMBER if reached else Palette.TEXT_FAINT)
            self.create_text(x, 12, text=f"{n}  {title}", fill=colour,
                             font=(self.sans, 8, "bold"), tags=("static", "node"))
            self.create_line(x - 26, 24, x + 26, 24,
                             fill=colour if reached else Palette.EDGE, width=2,
                             tags=("static", "node"))
        if self.beat is not None:
            x = self.w - 8
            self.create_oval(x - 5, 7, x + 5, 17,
                             fill=Palette.AMBER_EDGE if self.beat else Palette.LED_OFF,
                             outline=Palette.AMBER if self.beat else Palette.LED_OFF_EDGE,
                             tags=("static", "node"))

    def _draw_edges(self) -> None:
        for key, path in self.paths.items():
            colour, width, _glow = self._edge_style(key)
            if self._on_path(key):
                self.create_line(*path.flat(), fill=Palette.CYAN_DIM,
                                 width=width + 7, capstyle=tk.ROUND,
                                 tags=("static", "edge"))
            self.create_line(*path.flat(), fill=colour, width=width,
                             capstyle=tk.ROUND, tags=("static", "edge"))

    def _draw_nodes(self) -> None:
        for i, y in enumerate(self.rows):
            self._draw_input(i, y)
            self._draw_weight(i, y)
        self._draw_sum()
        self._draw_theta()
        self._draw_comparator()
        self._draw_output()

    def _node(self, draw, *args, **kwargs) -> int:
        """Create a node-layer item."""
        kwargs["tags"] = ("static", "node")
        return draw(*args, **kwargs)

    def _draw_glyph(self, x: float, y: float, index: int, lit: bool) -> None:
        """The input's place in the 3x3 image, as a tiny 3x3."""
        cell = 3
        for k in range(GRID_SIZE * GRID_SIZE):
            r, c = divmod(k, GRID_SIZE)
            cx = x + c * (cell + 1)
            cy = y - 5 + r * (cell + 1)
            fill = ((Palette.LED_ON if lit else Palette.TEXT_DIM) if k == index
                    else Palette.EDGE)
            self._node(self.create_rectangle, cx, cy, cx + cell, cy + cell,
                       fill=fill, outline="")

    def _draw_input(self, i: int, y: float) -> None:
        x, r = self.x_in, self.r_in
        bit = int(self.bits[i]) if i < len(self.bits) else 0
        lit = i in self.lit
        label_x = 8
        if self.glyphs:
            self._draw_glyph(8, y, i, lit)
            label_x = 24
        self._node(self.create_text, label_x, y, anchor="w", text=self.names[i],
                   fill=(Palette.TEXT if lit else
                         Palette.TEXT_DIM if bit else Palette.TEXT_FAINT),
                   font=(self.mono, 8))
        if self._on_path(("in", i)):
            self._node(self.create_oval, x - r - 5, y - r - 5, x + r + 5, y + r + 5,
                       outline=Palette.CYAN, width=2, dash=(3, 3))
        if lit:
            self._node(self.create_oval, x - r - 4, y - r - 4, x + r + 4, y + r + 4,
                       fill=Palette.LED_HALO, outline="")
        self._node(self.create_oval, x - r, y - r, x + r, y + r,
                   fill=(Palette.LED_ON if lit else
                         Palette.PANEL if bit else Palette.LED_OFF),
                   outline=(Palette.LED_ON_EDGE if lit else
                            Palette.LED_ON if bit else Palette.LED_OFF_EDGE),
                   width=2)
        self._node(self.create_text, x, y, text=str(bit),
                   fill=(Palette.BG if lit else
                         Palette.LED_ON if bit else Palette.TEXT_FAINT),
                   font=(self.mono, 9, "bold"))

    def _draw_weight(self, i: int, y: float) -> None:
        x, hw, hh = self.x_w, self.w_half, self.w_h
        weight = float(self.weights[i])
        negative = weight < 0
        bit = bool(self.bits[i]) if i < len(self.bits) else False
        closed = bit and i in self.energised
        dead = (self.started and not bit) or weight == 0
        if self._on_path(("w", i)):
            rounded_rect(self, x - hw - 5, y - hh - 5, x + hw + 5, y + hh + 5,
                         radius=hh + 5, fill="", outline=Palette.CYAN, width=2,
                         tags=("static", "node"))
        if closed:
            fill = "#3a1c1c" if negative else "#16304f"
            edge = Palette.RED if negative else Palette.BLUE
            text = Palette.RED_BRIGHT if negative else Palette.BLUE_BRIGHT
        elif dead:
            fill, edge, text = Palette.PANEL_ALT, Palette.EDGE, Palette.TEXT_FAINT
        else:
            fill = Palette.PANEL
            edge = Palette.RED_DIM if negative else Palette.BLUE_DIM
            text = Palette.RED if negative else Palette.BLUE
        rounded_rect(self, x - hw, y - hh, x + hw, y + hh, radius=hh, fill=fill,
                     outline=edge, width=2 if closed else 1,
                     tags=("static", "node"))
        self._node(self.create_text, x, y, text=self.fmt.format(weight), fill=text,
                   font=(self.mono, 9, "bold"))

    def _draw_sum(self) -> None:
        x, y, r = self.x_sum, self.yc, self.r_sum
        active = self.sum_value is not None
        if self._on_path(("sum",)):
            self._node(self.create_oval, x - r - 6, y - r - 6, x + r + 6, y + r + 6,
                       outline=Palette.CYAN, width=2, dash=(3, 3))
        if active:
            self._node(self.create_oval, x - r - 5, y - r - 5, x + r + 5, y + r + 5,
                       fill="#2a2418", outline="")
        self._node(self.create_oval, x - r, y - r, x + r, y + r,
                   fill=Palette.PANEL,
                   outline=Palette.AMBER if active else Palette.EDGE_BRIGHT, width=2)
        self._node(self.create_text, x, y - 14, text="Σ w·x",
                   fill=Palette.AMBER if active else Palette.TEXT_DIM,
                   font=(self.sans, 9, "bold"))
        self._node(self.create_text, x, y + 4,
                   text="—" if not active else self.fmt.format(self.sum_value),
                   fill=Palette.TEXT if active else Palette.TEXT_FAINT,
                   font=(self.mono, 10, "bold"))
        expected = int(np.asarray(self.bits).sum())
        if self.started:
            note = f"{len(self.summed)} of {expected}" if expected else "none lit"
            self._node(self.create_text, x, y + 21, text=note,
                       fill=Palette.TEXT_FAINT, font=(self.mono, 7))

    def _draw_theta(self) -> None:
        x, y = self.theta
        hw, hh = self.theta_hw, self.theta_hh
        live = self.evaluated
        rounded_rect(self, x - hw, y - hh, x + hw, y + hh, radius=7,
                     fill=Palette.PANEL,
                     outline=Palette.VIOLET if live else Palette.VIOLET_DIM,
                     width=2 if live else 1, tags=("static", "node"))
        self._node(self.create_text, x, y - 7, text="threshold  θ = −b",
                   fill=Palette.TEXT_DIM, font=(self.mono, 7))
        self._node(self.create_text, x, y + 8, text=self.fmt.format(-self.bias),
                   fill=Palette.VIOLET, font=(self.mono, 9, "bold"))

    def _draw_comparator(self) -> None:
        x, y, hw, hh = self.x_cmp, self.yc, self.cmp_hw, self.cmp_hh
        live = self.evaluated
        if self._on_path(("sum",)):
            self._node(self.create_polygon,
                       x - hw - 7, y, x, y - hh - 6, x + hw + 7, y, x, y + hh + 6,
                       fill="", outline=Palette.CYAN, width=2, dash=(3, 3))
        self._node(self.create_polygon, x - hw, y, x, y - hh, x + hw, y, x, y + hh,
                   fill=Palette.PANEL,
                   outline=Palette.VIOLET if live else Palette.EDGE_BRIGHT, width=2)
        self._node(self.create_text, x, y - 10, text="Σ > θ ?",
                   fill=Palette.TEXT if live else Palette.TEXT_DIM,
                   font=(self.mono, 8, "bold"))
        if live:
            self._node(self.create_text, x, y + 9, text=self.fmt.format(self.margin),
                       fill=Palette.LED_ON if self.margin > 0 else Palette.RED,
                       font=(self.mono, 10, "bold"))
            self._node(self.create_text, x - 8, y + hh + 10, anchor="e",
                       text="margin Σ − θ", fill=Palette.TEXT_FAINT,
                       font=(self.mono, 7))
        else:
            self._node(self.create_text, x, y + 9, text="?",
                       fill=Palette.TEXT_FAINT, font=(self.mono, 10, "bold"))

    def _draw_output(self) -> None:
        x, y, r = self.x_out, self.yc, self.r_out
        lit = self.latched and self.lamp
        self._node(self.create_text, x, y - r - 14, text=self.question,
                   fill=Palette.TEXT_DIM if self.latched else Palette.TEXT_FAINT,
                   font=(self.mono, 7))
        if self._on_path(("out",)):
            self._node(self.create_oval, x - r - 8, y - r - 8, x + r + 8, y + r + 8,
                       outline=Palette.CYAN, width=2, dash=(3, 3))
        if lit:
            self._node(self.create_oval, x - r - 7, y - r - 7, x + r + 7, y + r + 7,
                       fill=Palette.LED_HALO, outline="")
        if lit:
            fill, edge = Palette.LED_ON, Palette.LED_ON_EDGE
        elif self.latched:
            fill, edge = Palette.LED_OFF, self.no_colour
        else:
            fill, edge = Palette.LED_OFF, Palette.LED_OFF_EDGE
        self._node(self.create_oval, x - r, y - r, x + r, y + r, fill=fill,
                   outline=edge, width=2)
        if lit:
            self._node(self.create_oval, x - r * 0.45, y - r * 0.6,
                       x - r * 0.05, y - r * 0.2, fill=Palette.LED_ON_EDGE,
                       outline="")
        if not self.latched:
            label, colour = self.labels[0], Palette.TEXT_FAINT
        elif lit:
            label, colour = self.labels[0], Palette.LED_ON
        else:
            label, colour = self.labels[1], self.no_colour
        self._node(self.create_text, x, y + r + 12, text=label, fill=colour,
                   font=(self.sans, 9, "bold"))

    def _draw_footer(self) -> None:
        y = self.h - 12
        self.create_line(0, y - 14, self.w, y - 14, fill=Palette.EDGE,
                         tags=("static", "node"))
        self._node(self.create_text, 4, y, anchor="w", text=self.caption,
                   fill=Palette.TEXT_DIM, font=(self.mono, 8))
        legend = ((Palette.LED_ON, "x = 1"), (Palette.BLUE, "+w"),
                  (Palette.RED, "−w"), (Palette.AMBER, "Σ"),
                  (Palette.VIOLET, "θ"))
        x = self.w - 4
        for colour, text in reversed(legend):
            self._node(self.create_text, x, y, anchor="e", text=text,
                       fill=Palette.TEXT_FAINT, font=(self.mono, 7))
            x -= len(text) * 5 + 6
            self._node(self.create_line, x - 14, y, x, y, fill=colour, width=3)
            x -= 24

    # -- particles --------------------------------------------------------

    def _pool(self, key: tuple, glow: str) -> list[tuple[int, int]]:
        """Particle items for an edge: a bright head and a dimmer tail each."""
        pool = self._pools.get(key)
        if pool is None:
            count = int(self.paths[key].length // self.SPACING) + 2
            tail = self._edge_style(key)[0]
            pool = [(self.create_oval(-9, -9, -9, -9, fill=glow, outline="",
                                      tags=("flow",)),
                     self.create_oval(-9, -9, -9, -9, fill=tail, outline="",
                                      tags=("flow",)))
                    for _ in range(count)]
            self._pools[key] = pool
            self.tag_raise("node")
            self.tag_raise("ring")
        return pool

    def _hide(self, key: tuple) -> None:
        for head, tail in self._pools.pop(key, []):
            self.delete(head)
            self.delete(tail)

    @property
    def flowing(self) -> bool:
        """Is any edge carrying signal - drawn or not?"""
        return bool(self._activated)

    def animate(self, now: float) -> bool:
        """Move the signal along every live edge; ``True`` while any flows."""
        rings: dict[tuple, tuple[float, str]] = {}
        for key, t0 in self._activated.items():
            _colour, _width, glow = self._edge_style(key)
            if glow is None:
                continue
            path = self.paths[key]
            travelled = (now - t0) * self.SPEED
            first = max(0, math.ceil((travelled - path.length) / self.SPACING))
            last = math.floor(travelled / self.SPACING)
            for j, (head, tail) in enumerate(self._pool(key, glow)):
                k = first + j
                s = travelled - k * self.SPACING
                if k > last or s < 0:
                    self.coords(head, -9, -9, -9, -9)
                    self.coords(tail, -9, -9, -9, -9)
                    continue
                x, y = path.at(s)
                self.coords(head, x - 3, y - 3, x + 3, y + 3)
                tx, ty = path.at(max(s - 6, 0.0))
                self.coords(tail, tx - 2, ty - 2, tx + 2, ty + 2)
            # The node this edge feeds rings once, when the signal arrives.
            arrived = t0 + path.length / self.SPEED
            node = self._target(key)
            if now >= arrived and (node not in rings or arrived > rings[node][0]):
                rings[node] = (arrived, glow)
        self._draw_rings(rings, now)
        return bool(self._activated)

    def _draw_rings(self, rings: dict[tuple, tuple[float, str]], now: float) -> None:
        for node in list(self._rings):
            if node not in rings:
                self.delete(self._rings.pop(node))
        for node, (arrived, colour) in rings.items():
            phase = (now - arrived) / self.PULSE_S
            item = self._rings.get(node)
            if phase >= 1.0:
                if item is not None:
                    self.coords(item, *([-9] * len(self._ring_coords(node, 0))))
                continue
            points = self._ring_coords(node, 3 + 10 * phase)
            shade = blend(colour, Palette.BG, phase)
            if item is None:
                if node[0] == "cmp":
                    item = self.create_polygon(*points, fill="", outline=shade,
                                               width=2, tags=("ring",))
                elif node[0] == "w":
                    item = self.create_rectangle(*points, outline=shade, width=2,
                                                 tags=("ring",))
                else:
                    item = self.create_oval(*points, outline=shade, width=2,
                                            tags=("ring",))
                self._rings[node] = item
            else:
                self.coords(item, *points)
                self.itemconfigure(item, outline=shade)


# --------------------------------------------------------------------------
# The numbers
# --------------------------------------------------------------------------


class NeuronParamsView(tk.Canvas):
    """The neuron's numbers: nine weights, the bias, and what they sum to.

    The weights and bias are the program, so they are always shown. The
    input bits, the contributions, the weighted sum and the margin are the
    classification, so each appears with the stage that produces it - the
    sum grows term by term while the contacts settle.
    """

    ROW = 15
    TOP = 34

    def __init__(self, master: tk.Misc, *, width: int = 292, height: int = 238,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.names: tuple[str, ...] = PIXEL_NAMES
        self.weights = np.zeros(N_INPUTS)
        self.bias = 0.0
        self.caption = ""
        self.fmt = "{:+.3f}"
        self.trace: ForwardTrace | None = None
        self.stage = 0
        self.summed: set[int] = set()
        self.sum_value: float | None = None
        self.highlight: set[int] = set()
        self.render()

    def set_program(self, names: Sequence[str], weights: Sequence[float],
                    bias: float, caption: str, fmt: str = "{:+.3f}") -> None:
        self.names = tuple(names)
        self.weights = np.asarray(weights, dtype=float).reshape(-1)
        self.bias = float(bias)
        self.caption = caption
        self.fmt = fmt
        self.trace = None
        self.stage = 0
        self.summed = set()
        self.sum_value = None
        self.highlight = set()
        self.render()

    def show(self, trace: ForwardTrace | None, network=None,
             highlight: Iterable[int] = ()) -> None:
        """Reveal *trace* as far as *network* has got; ``None`` clears it."""
        self.trace = trace
        if network is None or trace is None:
            self.stage, self.summed, self.sum_value = 0, set(), None
        else:
            self.stage = network.current_stage
            self.summed = set(network.bus.settled)
            self.sum_value = network.bus.total if network.bus.active else None
        self.highlight = set(highlight)
        self.render()

    def render(self) -> None:
        self.delete("all")
        w = self.w
        trace, stage = self.trace, self.stage
        peak = float(np.abs(self.weights).max()) or 1.0
        x_val, x_bar, x_bit, x_term = 102, 150, 206, w - 8
        bar_half = 36

        self.create_text(8, 9, anchor="w", text=self.caption,
                         fill=Palette.TEXT_DIM, font=(self.mono, 8))
        head_y = self.TOP - 12
        for x, text, anchor in ((8, "input", "w"), (x_val, "weight", "e"),
                                (x_bar, "|w|", "center"), (x_bit, "x", "center"),
                                (x_term, "w·x", "e")):
            self.create_text(x, head_y, anchor=anchor, text=text,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))

        for i, name in enumerate(self.names):
            y = self.TOP + i * self.ROW
            weight = float(self.weights[i])
            colour = Palette.RED if weight < 0 else Palette.BLUE
            bit = int(trace.inputs[i]) if trace is not None else None
            counted = bit and stage >= 3 and i in self.summed
            if i in self.highlight:
                self.create_rectangle(2, y - 7, w - 2, y + 7,
                                      fill=Palette.CYAN_DIM, outline="")
            self.create_text(8, y, anchor="w", text=name,
                             fill=Palette.TEXT if bit else Palette.TEXT_DIM,
                             font=(self.mono, 8))
            self.create_text(x_val, y, anchor="e", text=self.fmt.format(weight),
                             fill=colour, font=(self.mono, 8))
            length = abs(weight) / peak * bar_half
            live = bit and stage >= 2
            bar = (colour if live else
                   (Palette.RED_DIM if weight < 0 else Palette.BLUE_DIM))
            x0, x1 = ((x_bar - length, x_bar) if weight < 0
                      else (x_bar, x_bar + length))
            self.create_line(x_bar, y - 5, x_bar, y + 5, fill=Palette.EDGE)
            if length >= 0.5:
                self.create_rectangle(x0, y - 3, x1, y + 3, fill=bar, outline="")
            if bit is None or stage < 1:
                continue
            self.create_text(x_bit, y, text=str(bit),
                             fill=Palette.LED_ON if bit else Palette.TEXT_FAINT,
                             font=(self.mono, 8, "bold"))
            if stage >= 2:
                term = self.fmt.format(weight * bit) if bit else "·"
                self.create_text(x_term, y, anchor="e", text=term,
                                 fill=(Palette.AMBER if counted else
                                       Palette.TEXT if bit else Palette.TEXT_FAINT),
                                 font=(self.mono, 8))

        y = self.TOP + len(self.names) * self.ROW - 2
        self.create_line(8, y, w - 8, y, fill=Palette.EDGE)
        fmt = self.fmt.format
        rows = [("bias", "b", fmt(self.bias), Palette.TEXT),
                ("threshold", "θ = −b", fmt(-self.bias), Palette.VIOLET)]
        if trace is not None and stage >= 3 and self.sum_value is not None:
            done = stage >= 4
            rows.append(("weighted sum", "Σ w·x" if done else "Σ so far",
                         fmt(trace.weighted_sum if done else self.sum_value),
                         Palette.AMBER))
        else:
            rows.append(("weighted sum", "Σ w·x", "—", Palette.TEXT_FAINT))
        if trace is not None and stage >= 4:
            margin = trace.weighted_sum - trace.sum_threshold
            rows.append(("margin", "Σ − θ", fmt(margin),
                         Palette.LED_ON if margin > 0 else Palette.RED))
        else:
            rows.append(("margin", "Σ − θ", "—", Palette.TEXT_FAINT))
        for k, (label, symbol, value, colour) in enumerate(rows):
            ry = y + 12 + k * 15
            self.create_text(8, ry, anchor="w", text=label,
                             fill=Palette.TEXT_DIM, font=(self.mono, 8))
            self.create_text(x_bar - 10, ry, anchor="w", text=symbol,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 8))
            self.create_text(x_term, ry, anchor="e", text=value, fill=colour,
                             font=(self.mono, 9, "bold"))


class ClassificationCard(tk.Canvas):
    """The verdict in large type: what the neuron answered, and how surely.

    ``σ(z)`` is shown as a confidence, with the 0.5 mark the decision turns
    on - although no hardware computes it: the comparator takes the sign of
    ``z``, and ``σ(z) > 0.5`` exactly when ``z > 0``.
    """

    def __init__(self, master: tk.Misc, *, width: int = 292, height: int = 204,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)
        self._trace: ForwardTrace | None = None
        self._population = None
        self._hardware: tuple[str, str] | None = None
        self.show_message("AWAITING INPUT", "draw on the canvas, then CLASSIFY")

    def show_message(self, headline: str, detail: str = "",
                     colour: str = Palette.TEXT_DIM) -> None:
        self._trace, self._hardware = None, None
        self.delete("all")
        self.create_text(self.w / 2, 42, text=headline, fill=colour,
                         font=(self.sans, 14, "bold"))
        self.create_text(self.w / 2, 68, text=detail, fill=Palette.TEXT_FAINT,
                         font=(self.mono, 8), width=self.w - 20, justify=tk.CENTER)
        self._draw_meter(None, 104)

    def show_computing(self, stage: int, name: str) -> None:
        self._trace, self._hardware = None, None
        self.delete("all")
        self.create_text(self.w / 2, 42, text="COMPUTING …", fill=Palette.AMBER,
                         font=(self.sans, 14, "bold"))
        self.create_text(self.w / 2, 68, text=f"stage {stage} of 5  ·  {name}",
                         fill=Palette.TEXT_DIM, font=(self.mono, 8))
        self._draw_meter(None, 104)

    def show_result(self, trace: ForwardTrace,
                    population: tuple[int, Sequence[float]] | None = None) -> None:
        self._trace, self._population = trace, population
        self._render_result()

    def set_hardware(self, text: str | None, colour: str = Palette.TEXT) -> None:
        """A line comparing the verdict with the FPGA's, or ``None``."""
        self._hardware = None if text is None else (text, colour)
        if self._trace is not None:
            self._render_result()

    def _render_result(self) -> None:
        trace, population = self._trace, self._population
        self.delete("all")
        target = f'"{trace.target}"'
        if trace.fired:
            headline, colour = f"DIGIT {target} DETECTED", Palette.LED_ON
            sub = f"MATCH = 1   ·   z = {trace.logit:+.3f} > 0"
        else:
            headline, colour = "NO MATCH", Palette.RED
            sub = f"not a {target}   ·   MATCH = 0   ·   z = {trace.logit:+.3f}"
        self.create_text(self.w / 2, 26, text=headline, fill=colour,
                         font=(self.sans, 15, "bold"))
        self.create_text(self.w / 2, 50, text=sub, fill=Palette.TEXT_DIM,
                         font=(self.mono, 8))
        self._draw_meter(trace.probability, 76, colour)
        self.create_text(self.w / 2, 102,
                         text="decision:  σ > 0.5  ⇔  z > 0   (no sigmoid in hardware)",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        y = 124
        if population is not None:
            images, shares = population
            if images:
                ranked = sorted(enumerate(shares), key=lambda kv: -kv[1])
                parts = [f"{d}: {s * 100:.1f}%" for d, s in ranked[:3] if s >= 0.005]
                self.create_text(8, y, anchor="w",
                                 text=f"MNIST on this pattern  ({images} images)",
                                 fill=Palette.TEXT_DIM, font=(self.mono, 7))
                self.create_text(8, y + 14, anchor="w", text="   ".join(parts),
                                 fill=Palette.TEXT, font=(self.mono, 8))
            else:
                self.create_text(8, y, anchor="w",
                                 text="MNIST: no training image lands on this pattern",
                                 fill=Palette.TEXT_FAINT, font=(self.mono, 7))
            y += 34
        if self._hardware is not None:
            text, hw_colour = self._hardware
            self.create_text(8, y, anchor="w", text=text, fill=hw_colour,
                             font=(self.mono, 8, "bold"))

    def _draw_meter(self, value: float | None, y: float,
                    colour: str = Palette.TEXT_DIM) -> None:
        """σ as a bar from 0 to 1, with the 0.5 the decision turns on."""
        x0, x1 = 30, self.w - 62
        self.create_text(8, y, anchor="w", text="σ", fill=Palette.TEXT_DIM,
                         font=(self.mono, 10, "bold"))
        rounded_rect(self, x0, y - 7, x1, y + 7, radius=6, fill=Palette.PANEL_ALT,
                     outline=Palette.EDGE)
        if value is not None:
            fill_x = x0 + (x1 - x0) * float(value)
            if fill_x - x0 > 3:
                rounded_rect(self, x0, y - 7, fill_x, y + 7, radius=6,
                             fill=colour, outline="")
        mid = (x0 + x1) / 2
        self.create_line(mid, y - 10, mid, y + 10, fill=Palette.TEXT_DIM, dash=(2, 2))
        self.create_text(x1 + 6, y, anchor="w",
                         text="—" if value is None else f"{value:.4f}",
                         fill=Palette.TEXT if value is not None else Palette.TEXT_FAINT,
                         font=(self.mono, 9, "bold"))


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------


class CheckList(tk.Canvas):
    """The equivalence checks spelled out: what each compares, and its count."""

    ROW = 40

    def __init__(self, master: tk.Misc, *, width: int = 640, rows: int = 3,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=rows * self.ROW + 4,
                         bg=Palette.PANEL, highlightthickness=0, **kwargs)
        self.w = width
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)
        self.rows: list[tuple[str, str, str, bool | None]] = []

    def set_rows(self, rows: Sequence[tuple[str, str, str, bool | None]]) -> None:
        """``(name, what it checks, value, ok)`` for each check."""
        self.rows = list(rows)
        self.render()

    def render(self) -> None:
        self.delete("all")
        for k, (name, detail, value, ok) in enumerate(self.rows):
            y = 4 + k * self.ROW
            colour = (Palette.LED_ON if ok else
                      Palette.RED if ok is False else Palette.TEXT_FAINT)
            mark = "✓" if ok else "✗" if ok is False else "…"
            rounded_rect(self, 2, y, self.w - 2, y + self.ROW - 5, radius=6,
                         fill=Palette.PANEL_ALT, outline=Palette.EDGE)
            self.create_text(16, y + 17, text=mark, fill=colour,
                             font=(self.sans, 13, "bold"))
            self.create_text(34, y + 11, anchor="w", text=name, fill=Palette.TEXT,
                             font=(self.sans, 9, "bold"))
            self.create_text(34, y + 25, anchor="w", text=detail,
                             fill=Palette.TEXT_DIM, font=(self.mono, 7))
            self.create_text(self.w - 12, y + 17, anchor="e", text=value,
                             fill=colour, font=(self.mono, 11, "bold"))


class EquivalenceMap(tk.Canvas):
    """All 512 inputs, one cell each: what the neuron answers, and where any
    implementation disagrees with it.

    Cell ``n`` is the pattern whose bits spell ``n`` with P0 as the high
    bit - :func:`digits.pattern_index` - so row is P0-P3 and column P4-P8.
    Green cells fire, dark cells hold, and a red cell is an input some
    implementation answers differently. The input on screen is ringed in
    cyan; the one being inspected in amber.
    """

    COLS, ROWS = 32, 16

    def __init__(self, master: tk.Misc, *, cell: int = 16,
                 on_select: Callable[[int], None] | None = None,
                 **kwargs) -> None:
        self.cell = cell
        self.pad = 2
        width = self.COLS * cell + 2 * self.pad
        height = self.ROWS * cell + 2 * self.pad
        super().__init__(master, width=width, height=height, bg=Palette.BG,
                         highlightthickness=0, **kwargs)
        self.on_select = on_select
        self.fires = np.zeros(self.COLS * self.ROWS, dtype=bool)
        self.agree = np.ones(self.COLS * self.ROWS, dtype=bool)
        self.current: int | None = None
        self.selected: int | None = None
        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda _e: self.delete("hover"))
        self.render()

    def origin(self, index: int) -> tuple[float, float]:
        r, c = divmod(index, self.COLS)
        return self.pad + c * self.cell, self.pad + r * self.cell

    def index_at(self, x: float, y: float) -> int | None:
        c = int((x - self.pad) // self.cell)
        r = int((y - self.pad) // self.cell)
        if 0 <= c < self.COLS and 0 <= r < self.ROWS:
            return r * self.COLS + c
        return None

    def set_data(self, fires: Sequence[bool], agree: Sequence[bool]) -> None:
        self.fires = np.asarray(fires, dtype=bool)
        self.agree = np.asarray(agree, dtype=bool)
        self.render()

    def set_current(self, index: int | None) -> None:
        self.current = index
        self._draw_marks()

    def set_selected(self, index: int | None) -> None:
        self.selected = index
        self._draw_marks()

    def render(self) -> None:
        self.delete("all")
        c = self.cell
        for n in range(self.COLS * self.ROWS):
            x, y = self.origin(n)
            if not self.agree[n]:
                fill = Palette.RED
            elif self.fires[n]:
                fill = "#1f6b3e"
            else:
                fill = Palette.LED_OFF
            self.create_rectangle(x + 1, y + 1, x + c - 1, y + c - 1, fill=fill,
                                  outline="")
        self._draw_marks()

    def _draw_marks(self) -> None:
        self.delete("mark")
        for index, colour in ((self.selected, Palette.AMBER),
                              (self.current, Palette.CYAN)):
            if index is None:
                continue
            x, y = self.origin(index)
            self.create_rectangle(x - 1, y - 1, x + self.cell + 1, y + self.cell + 1,
                                  outline=colour, width=2, tags="mark")

    def _on_motion(self, event: tk.Event) -> None:
        self.delete("hover")
        index = self.index_at(event.x, event.y)
        if index is None:
            return
        x, y = self.origin(index)
        self.create_rectangle(x, y, x + self.cell, y + self.cell,
                              outline=Palette.TEXT, tags="hover")

    def _on_click(self, event: tk.Event) -> None:
        index = self.index_at(event.x, event.y)
        if index is None:
            return
        self.set_selected(index)
        if callable(self.on_select):
            self.on_select(index)


class MarginHistogram(tk.Canvas):
    """How far every one of the 512 inputs lands from the threshold.

    A comparator decides an input near zero by noise, so the gap either side
    of zero is the margin the hardware gets. The digit programs are built so
    that no input comes within half a weight grid of it; this draws that
    empty band, and where the input on screen falls.
    """

    def __init__(self, master: tk.Misc, *, width: int = 516, height: int = 150,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.PANEL_ALT,
                         highlightthickness=1, highlightbackground=Palette.EDGE,
                         **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.values = np.zeros(0)
        self.unit = ""
        self.band: float | None = None
        self.current: float | None = None
        self.render()

    def set_values(self, values: Sequence[float], *, unit: str,
                   band: float | None = None) -> None:
        self.values = np.asarray(values, dtype=float)
        self.unit = unit
        self.band = band
        self.render()

    def set_current(self, value: float | None) -> None:
        self.current = value
        self.render()

    def render(self) -> None:
        self.delete("all")
        if not len(self.values):
            return
        pad_l, pad_r, pad_t, pad_b = 10, 10, 18, 22
        plot_w = self.w - pad_l - pad_r
        plot_h = self.h - pad_t - pad_b
        reach = float(np.abs(self.values).max()) or 1.0
        bins = 60
        edges = np.linspace(-reach, reach, bins + 1)
        counts, _ = np.histogram(self.values, bins=edges)
        top = max(int(counts.max()), 1)

        def to_x(v: float) -> float:
            return pad_l + (v + reach) / (2 * reach) * plot_w

        base = pad_t + plot_h
        if self.band:
            self.create_rectangle(to_x(-self.band), pad_t, to_x(self.band), base,
                                  fill=Palette.PANEL, outline="")
        for k, count in enumerate(counts):
            if not count:
                continue
            x0, x1 = to_x(edges[k]) + 0.5, to_x(edges[k + 1]) - 0.5
            height = count / top * plot_h
            centre = (edges[k] + edges[k + 1]) / 2
            self.create_rectangle(x0, base - height, x1, base,
                                  fill="#1f6b3e" if centre > 0 else Palette.RED_DIM,
                                  outline="")
        self.create_line(pad_l, base, pad_l + plot_w, base, fill=Palette.EDGE)
        self.create_line(to_x(0), pad_t - 4, to_x(0), base + 4,
                         fill=Palette.TEXT_DIM, dash=(3, 2))
        self.create_text(to_x(0), base + 12, text="0 = threshold",
                         fill=Palette.TEXT_DIM, font=(self.mono, 7))
        self.create_text(pad_l, base + 12, anchor="w", text=f"{-reach:+.0f}",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        self.create_text(pad_l + plot_w, base + 12, anchor="e",
                         text=f"{reach:+.0f} {self.unit}", fill=Palette.TEXT_FAINT,
                         font=(self.mono, 7))
        near = float(np.abs(self.values).min())
        self.create_text(pad_l, 9, anchor="w",
                         text=f"z over all 512 inputs  ·  closest to the "
                              f"threshold: {near:.3g} {self.unit}",
                         fill=Palette.TEXT_DIM, font=(self.mono, 7))
        self.create_text(self.w - pad_r, 9, anchor="e", text="<- hold | fire ->",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        if self.current is not None:
            x = to_x(float(np.clip(self.current, -reach, reach)))
            self.create_line(x, pad_t - 2, x, base, fill=Palette.CYAN, width=2)

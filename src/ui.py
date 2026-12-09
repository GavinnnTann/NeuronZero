"""
ui.py
=====

The application shell: the window, its seven tabs and the animation clock.

Layout
------
::

    +-----------------------------------------------------------------------+
    | DATA > PyTorch > QUANT > Verilog > FPGA > RELAYS > OUTPUT  EQUIVALENCE |
    |        PyTorch 512/512   Verilog 512/512  Relays 512/512  MATCH = 1   |
    +-----------------------------------------------------------------------+
    | Overview | Neuron | Relay | FPGA | Verification | Snake | Flappy     |
    +--------------------+---------------------------+----------------------+
    | INPUT              | NEURON GRAPH              | PARAMETERS           |
    |   the CYD canvas   |  x -- [w] \               |   w1..w9, bias,      |
    |   CLEAR / CLASSIFY |  x -- [w] -- (Σ) -<>- (●) |   threshold, Σ,      |
    |                    |  x -- [w] /       θ       |   margin             |
    | INPUT VECTOR       |                           | CLASSIFICATION       |
    |   the nine bits    |  speed  trace  sound ...  |   verdict, σ, MATCH  |
    +--------------------+---------------------------+----------------------+
    | status: the event the machine is on                                   |
    +-----------------------------------------------------------------------+

The overview is the neuron: what goes in, what it weighs, what it sums,
what it compares and what comes out. The relay board, the FPGA datapath and
the 512-input checks each have a tab of their own - backends of the same
computation, and the evidence that they compute it. The Snake and Flappy
tabs are the same neuron in other jobs: choosing a snake's moves, one
question at a time (:mod:`snake_view`), and flapping or not, every frame
(:mod:`flappy_view`).

Animation
---------
:class:`RelayNeuronApp` is the only place that owns time. It asks the
:class:`~relay.RelayNetwork` for a :class:`~relay.PropagationPlan`, schedules
every event with ``Tk.after``, and on each tick applies the event to the
network and refreshes the views, which read the network. A separate frame
loop moves the graph's particles on :attr:`RelayNeuronApp.clock`, so the
recorder can swap in a virtual clock and drive the same picture frame by
frame. Cancelling is cancelling the outstanding ``after`` handles.
"""

from __future__ import annotations

import contextlib
import io
import re
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import font as tkfont
from tkinter import messagebox, ttk
from typing import Callable, Sequence

import numpy as np

from circuit_export import (
    LadderCircuit,
    energised,
    single_pin_nets,
    unclamped_coils,
)
from dashboard import (
    PIPELINE_STAGES,
    CheckList,
    ClassificationCard,
    EquivalenceMap,
    MarginHistogram,
    NeuronGraphView,
    NeuronParamsView,
    PipelineBar,
)
from model import (
    CENTER_INDEX,
    GRID_SIZE,
    HANDCRAFTED_BIAS,
    HANDCRAFTED_WEIGHTS,
    N_INPUTS,
    NeuronInference,
    NeuronTrainer,
    PIXEL_NAMES,
    RELAY_NAMES,
    all_patterns,
    compare_to_handcrafted,
    dataset_samples,
    is_zero_pattern,
    quantise,
)
import features
from digits import (DIGITS, INPUTS, MODE_FEATURES, MODE_PIXELS, WEIGHT_GRID,
                    DigitLibrary, format_grid, pattern_index)
from fpga_link import LinkError, RelayHardwareLink
from flappy_view import FlappyTab
from snake_view import SnakeTab
from relay import (
    DEFAULT_SPEED,
    DEFAULT_TIMING,
    RELAY_FAMILIES,
    board_stats,
    RelayEvent,
    RelayNetwork,
    RelaySoundEngine,
    RelayTiming,
    SOUND_RELEASE,
    integer_form,
)
from visualizer import (
    BitmapView,
    BlockDiagramView,
    DatasetBrowser,
    DrawingCanvas,
    FeatureGridView,
    FeatureLedPanel,
    LossCurve,
    MONO_PREFERENCE,
    NeuronInternalsView,
    Palette,
    RelayBoardView,
    SANS_PREFERENCE,
    WeightHeatmap,
    pick_font,
)

#: Slow-motion factors offered in the GUI. 1x is true hardware pace - about
#: 16 ms for the signal relays the BOM specifies, which is a blur.
SPEED_CHOICES: tuple[tuple[str, float, float | None], ...] = (
    ("real time (1x)", 1.0, None),
    ("10x slower", 10.0, None),
    ("100x slower", 100.0, None),
    ("500x slower", 500.0, None),
    ("clocked 8 Hz", 1.0, 8.0),
    ("clocked 4 Hz", 1.0, 4.0),
    ("clocked 2 Hz", 1.0, 2.0),
    ("clocked 1 Hz", 1.0, 1.0),
)

#: Two handy demo patterns, so the app is usable without drawing anything.
PRESET_ZERO = [1, 1, 1, 1, 0, 1, 1, 1, 1]
PRESET_BLOB = [1, 1, 1, 1, 1, 1, 1, 1, 1]

#: What Museum Mode cycles through, with the point each one makes. Chosen so
#: a visitor sees a yes, a near-miss and a clear no without touching anything.
MUSEUM_PATTERNS: tuple[tuple[list[int], str], ...] = (
    ([1, 1, 1, 1, 0, 1, 1, 1, 1], 'a clean "0" - eight positive weights, the centre stays out'),
    ([1, 1, 1, 1, 1, 1, 1, 1, 1], "filled in - the centre's negative weight vetoes it"),
    ([1, 1, 1, 1, 0, 1, 1, 1, 0], 'one gap - still a "0", seven terms clear the threshold'),
    ([1, 1, 1, 1, 0, 1, 1, 0, 0], "two gaps - six terms fall short of the threshold"),
    ([1, 0, 0, 0, 1, 0, 0, 0, 1], "a diagonal - nothing like a ring"),
    ([1, 1, 1, 1, 0, 0, 1, 1, 1], 'a "C" - seven of eight is enough'),
)

#: Seconds Museum Mode lingers on a finished verdict before moving on.
MUSEUM_DWELL_MS = 3200

#: Slow-motion factor Museum Mode runs at, so propagation takes ~2 s.
MUSEUM_SPEED = 140.0

#: What each of the five stages does, in the neuron's terms rather than the
#: relays' - the classification card names the stage the machine is in.
STAGE_NAMES = {0: "loading the frame", 1: "inputs latched",
               2: "weights switched in", 3: "summing", 4: "comparing",
               5: "output"}

#: Milliseconds between frames of the particle animation (25 fps).
FRAME_MS = 40


def program_stages(target: str, inputs: str = MODE_PIXELS
                   ) -> tuple[tuple[str, str, str], ...]:
    """The storyboard for the reprogrammed build: same stages, new hardware.

    The weights reach the relays over I2C instead of through a bitstream, so
    the Verilog and FPGA steps become the register write and the pots.
    """
    return (
        ("data", "DATA", "MNIST, 9 features" if inputs == MODE_FEATURES
         else "MNIST, 3x3"),
        ("torch", "PyTorch", "1 neuron / digit"),
        ("quant", "QUANT", "4-bit + sign"),
        ("rtl", "I2C", "12 registers"),
        ("fpga", "DIGIPOTS", "3x MCP4461"),
        ("relay", "RELAYS", "19 coils"),
        ("out", "OUTPUT", f'is it a "{target}"?'),
    )


#: The RTL the FPGA was built from - the live export, see fpga/README.md.
RTL_PATH = Path(__file__).resolve().parent.parent / "fpga" / "src_main" / "relay_neuron.v"


# --------------------------------------------------------------------------
# Equivalence: every implementation, over all 512 inputs
# --------------------------------------------------------------------------


@dataclass
class Equivalence:
    """Every implementation of the neuron on screen, over all 512 inputs.

    Pattern ``n`` is :func:`model.all_patterns` row ``n`` - P0 is the high
    bit, as :func:`digits.pattern_index` counts.
    """

    #: ``(stage key, name, what is checked, value, ok)`` - the stage key
    #: puts the check under its storyboard stage.
    rows: list[tuple[str, str, str, str, bool | None]]
    fires: np.ndarray                  # (512,) the neuron's answer
    agree: np.ndarray                  # (512,) every implementation agrees
    answers: dict[str, np.ndarray]     # each implementation's answer
    notes: dict[str, list[str]]        # the value behind an answer, per input
    margin: np.ndarray                 # (512,) z, in *unit*
    unit: str
    band: float | None                 # the band either side of 0 kept empty

    def bar_rows(self) -> list[tuple[str, str, str, bool | None]]:
        return [(key, name, value, ok) for key, name, _what, value, ok in self.rows]

    def check_rows(self) -> list[tuple[str, str, str, bool | None]]:
        return [(name, what, value, ok) for _key, name, what, value, ok in self.rows]


def equivalence(inference: NeuronInference) -> Equivalence:
    """The ladder's checks, each over all 512 inputs.

    * **PyTorch** - the trained neuron against the labelling rule.
    * **Verilog** - the constants in the RTL on disk, evaluated as the
      integer pipeline the module implements, against the neuron. A retrain
      that is not re-exported shows up here.
    * **Relays** - the relay build's component list, evaluated contact by
      contact, against the neuron; plus its wiring checks.

    The last two are models of the hardware, not the hardware: the Icarus
    testbench, the board sweep and LTspice check those.
    """
    states = all_patterns().astype(int)
    traces = [inference.trace(list(s)) for s in states]
    fires = np.array([bool(t.fired) for t in traces])
    logits = np.array([t.logit for t in traces])
    rule = np.array([is_zero_pattern(s) for s in states])
    agree = rule == fires
    rows = [("torch", "PyTorch", "the trained neuron against the labelling rule "
             "(a ring, at most one gap, dark centre)",
             f"{int((rule == fires).sum())}/512", bool((rule == fires).all()))]
    answers = {'rule: a "0"': rule, "PyTorch": fires}
    notes = {"PyTorch": [f"z {z:+.3f}" for z in logits]}

    what = "the RTL's constants on disk, run as the module's integer pipeline"
    try:
        source = RTL_PATH.read_text(encoding="utf-8")
        consts = {m.group(1): (-1 if m.group(2) else 1) * int(m.group(3))
                  for m in re.finditer(r"localparam\s+signed\s+\[[^\]]+\]\s+"
                                       r"(W\d|BIAS)\s*=\s*(-?)\d+'sd(\d+)\s*;",
                                       source)}
        weights = np.array([consts[f"W{i}"] for i in range(N_INPUTS)])
        acc = states @ weights + consts["BIAS"]
        verilog = acc > 0
        agree &= verilog == fires
        answers["Verilog"] = verilog
        notes["Verilog"] = [f"acc {int(a):+d}" for a in acc]
        rows.append(("rtl", "Verilog", what,
                     f"{int((verilog == fires).sum())}/512",
                     bool((verilog == fires).all())))
    except (OSError, KeyError):
        rows.append(("rtl", "Verilog", what, "no RTL", False))

    circuit = LadderCircuit()
    netlist = np.array(["K10" in energised(circuit, s) for s in states])
    wired = not single_pin_nets(circuit) and not unclamped_coils(circuit)
    agree &= netlist == fires
    answers["relay netlist"] = netlist
    notes["relay netlist"] = ["K10 pulls in" if k else "K10 stays out"
                              for k in netlist]
    rows.append(("relay", "Relays", "the relay netlist, contact by contact, "
                 "and its wiring (no open nets, every coil clamped)",
                 f"{int((netlist == fires).sum())}/512" if wired else "unwired",
                 bool((netlist == fires).all()) and wired))
    return Equivalence(rows, fires, agree, answers, notes, logits, "", None)


def program_equivalence(neuron) -> Equivalence:
    """A digit program's checks: what can go wrong on the bench.

    There is no RTL or ladder for a program, so the card checks its score
    against the best any model of those nine bits could reach, the pots
    against the neuron over all 512 inputs, and the margin the comparator
    gets.
    """
    states = all_patterns().astype(int)
    pots = neuron.pots
    z = states @ neuron.weights + neuron.bias
    fires = z > 0
    steps = states @ np.array(pots.weight_codes) + pots.bias_steps
    node = steps > 0
    mv = np.array([pots.node_mv(s) for s in states])
    agree = node == fires
    margin_ok = neuron.check.margin_steps >= WEIGHT_GRID // 2
    rows = [
        ("torch", "MNIST", "balanced accuracy on the test split, against the "
         "best any model of these nine bits can reach",
         f"{neuron.balanced * 100:.1f}% of {neuron.limit * 100:.1f}%", True),
        ("fpga", "Pots", "the twelve wiper codes' node sign against the neuron",
         f"{int(agree.sum())}/512", bool(agree.all())),
        ("relay", "Margin", f"closest any input comes to the threshold; "
         f"{WEIGHT_GRID // 2} steps keeps the comparator clear of noise",
         f"{neuron.check.margin_steps} steps", margin_ok),
    ]
    notes = {"neuron": [f"z {v:+.3f}" for v in z],
             "pots": [f"node {int(n):+d} steps, {m:+.1f} mV"
                      for n, m in zip(steps, mv)]}
    return Equivalence(rows, fires, agree, {"neuron": fires, "pots": node},
                       notes, steps.astype(float), "steps", WEIGHT_GRID / 2)


# --------------------------------------------------------------------------
# Geometry of the target display: an ESP32 "Cheap Yellow Display" - a 240x320
# ILI9341 with an XPT2046 resistive touch layer. The drawing area is the top
# square; the strip left over carries the on-screen buttons. The input panel
# mirrors this exactly, so the Python simulation downsamples the same pixel
# blocks the firmware will.
CYD_WIDTH = 240
CYD_HEIGHT = 320
CYD_DRAW_SIZE = 240          # the drawing area is exact; the button strip
CYD_STRIP = 64               # is drawn a little shorter than the real 80 px
                             # so the whole exhibit fits the screen
CYD_BRUSH = 14               # ~28 px stroke: a fingertip on resistive touch


class RelayNeuronApp(tk.Tk):
    """The main window: a programmable neural accelerator dashboard."""

    #: Width the header, and every tab, is laid out for.
    CONTENT_W = 1236

    def __init__(self, inference: NeuronInference, *,
                 timing: RelayTiming = DEFAULT_TIMING,
                 speed: float = DEFAULT_SPEED,
                 clock_hz: float | None = None,
                 sound: bool = True,
                 digit: int | None = None,
                 inputs: str = MODE_PIXELS) -> None:
        super().__init__()
        self.title("Relay Neural Accelerator  -  3x3 digit \"0\" detector")
        self.configure(bg=Palette.BG)

        self.inference = inference
        #: The ladder's own neuron, kept while the board is reprogrammed.
        self._ladder_inference = inference
        #: Ten MNIST-trained detectors per input mode - 3x3 pixels and the
        #: nine features - or ``None`` where the library file is missing.
        self.libraries = {mode: self._load_library(mode) for mode in INPUTS}
        #: How the drawing becomes nine bits for the digit programs. The
        #: ladder is wired for pixels, so it always reads pixels.
        self.inputs = MODE_PIXELS
        #: What the feature sensor made of the drawing, for the overlays.
        self._extraction: features.Extraction | None = None
        #: The digit the relays are programmed for; ``None`` is the ladder.
        self.program: int | None = None
        self.network = RelayNetwork(inference.weights, inference.bias)
        self.sounds = RelaySoundEngine(enabled=sound)
        self.timing = timing
        # A clocked machine already runs at a watchable pace, so asking
        # for a clock implies real time unless the caller overrides it.
        self.speed = 1.0 if clock_hz else speed
        self.clock_hz: float | None = clock_hz
        #: Seconds, for the graph's particles. The recorder replaces it with
        #: a virtual clock so frames are timed by the frame counter.
        self.clock: Callable[[], float] = time.perf_counter

        self.mono = pick_font(MONO_PREFERENCE, self)
        self.sans = pick_font(SANS_PREFERENCE, self)

        # --- animation state ---------------------------------------------
        self._handles: list[str] = []
        self._running = False
        self._trace = None
        self._plan = None
        self._frame_handle: str | None = None
        #: The storyboard's build-time walk is over for this run.
        self._walked = False

        # --- the input on screen -------------------------------------------
        #: Where the drawing came from, for the input vector panel.
        self._source = "blank"
        #: Nine bits presented as they are, bypassing the drawing - an input
        #: picked on the Verification tab in feature mode, where no drawing
        #: would measure to exactly those bits.
        self._pinned: np.ndarray | None = None

        # --- museum mode ---------------------------------------------------
        self.museum = False
        self._museum_index = 0
        self._museum_handle: str | None = None
        self._saved_speed: tuple[float, float | None] | None = None

        # --- live hardware ------------------------------------------------
        self.link: RelayHardwareLink | None = None
        self._ports: list[tuple[str, str]] = []
        self._hw_reply = None

        # --- verification -------------------------------------------------
        self._equivalence: Equivalence | None = None
        #: Checks already run, by (program, inputs): 512 traces and a netlist
        #: sweep are worth not repeating on every program switch. A retrain
        #: empties it.
        self._checked: dict[tuple[int | None, str], Equivalence] = {}
        self._inspected: int | None = None

        # --- tk variables --------------------------------------------------
        # 0.12 calibrated against drawn shapes: a circle only clips the
        # corner blocks, so a small "0" lands near 0.15 coverage there.
        # Negatives reject at every threshold anyway - they fail the
        # border-count rule, not the binarisation - so the safe direction
        # is down. See the sweep in the README.
        self.threshold_var = tk.DoubleVar(value=0.12)
        self.sound_var = tk.BooleanVar(value=sound)
        self.path_var = tk.BooleanVar(value=False)
        self.wiring_var = tk.BooleanVar(value=True)
        self.museum_var = tk.BooleanVar(value=False)

        self._configure_style()
        self._build_layout()
        self._apply_geometry()
        if inputs == MODE_FEATURES and self.libraries[MODE_FEATURES] is not None:
            self.inputs = MODE_FEATURES
            digit = 0 if digit is None else digit
        # Selecting the program sets every view that shows the neuron,
        # including the equivalence checks - the ladder is a program too.
        self.select_program(digit)
        self._set_status("ready - draw on the canvas, or load a preset, "
                         "then CLASSIFY")

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Return>", lambda _e: self.classify())
        self.bind("<space>", lambda _e: self.flappy.tap())
        self.bind("<Escape>", lambda _e: self.clear())
        self.bind("<Delete>", lambda _e: self.clear())

    # ------------------------------------------------------------------
    # Styling and layout
    # ------------------------------------------------------------------

    def _configure_style(self) -> None:
        """Force the 'clam' theme, which (unlike 'vista') honours colours."""
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure(".", background=Palette.PANEL, foreground=Palette.TEXT,
                        fieldbackground=Palette.PANEL_ALT,
                        bordercolor=Palette.EDGE, font=(self.sans, 9))
        style.configure("TFrame", background=Palette.PANEL)
        style.configure("Root.TFrame", background=Palette.BG)
        style.configure("TLabel", background=Palette.PANEL, foreground=Palette.TEXT)
        style.configure("Root.TLabel", background=Palette.BG)
        style.configure("Dim.TLabel", foreground=Palette.TEXT_DIM)
        style.configure("Faint.TLabel", foreground=Palette.TEXT_FAINT,
                        font=(self.mono, 8))
        style.configure("RootFaint.TLabel", foreground=Palette.TEXT_FAINT,
                        background=Palette.BG, font=(self.sans, 7, "bold"))
        style.configure("Mono.TLabel", font=(self.mono, 9),
                        foreground=Palette.TEXT_DIM)
        style.configure("Head.TLabel", background=Palette.PANEL,
                        foreground=Palette.AMBER, font=(self.sans, 9, "bold"))

        style.configure("TLabelframe", background=Palette.PANEL,
                        bordercolor=Palette.EDGE, relief=tk.SOLID, borderwidth=1)
        style.configure("TLabelframe.Label", background=Palette.PANEL,
                        foreground=Palette.AMBER, font=(self.sans, 9, "bold"))

        style.configure("TButton", background=Palette.EDGE,
                        foreground=Palette.TEXT, borderwidth=0, padding=(10, 5),
                        font=(self.sans, 9))
        style.map("TButton",
                  background=[("active", Palette.EDGE_BRIGHT),
                              ("disabled", Palette.PANEL_ALT)],
                  foreground=[("disabled", Palette.TEXT_FAINT)])
        style.configure("Accent.TButton", background="#2f7d4f",
                        foreground="#eafff1", font=(self.sans, 9, "bold"))
        style.map("Accent.TButton",
                  background=[("active", "#37a066"),
                              ("disabled", Palette.PANEL_ALT)])
        # The program selector and the input-mode toggle: small, and lit
        # green on the one that is loaded.
        style.configure("Program.TButton", padding=(3, 1), font=(self.mono, 8))
        style.configure("ProgramOn.TButton", padding=(3, 1),
                        font=(self.mono, 8, "bold"), background="#2f7d4f",
                        foreground="#eafff1")
        style.map("ProgramOn.TButton", background=[("active", "#37a066")])

        # The combobox popup is a plain Tk listbox, not a ttk widget, so its
        # colours have to be set through the option database.
        style.configure("TCombobox", fieldbackground=Palette.PANEL_ALT,
                        background=Palette.EDGE, foreground=Palette.TEXT,
                        arrowcolor=Palette.TEXT_DIM,
                        selectbackground=Palette.PANEL_ALT,
                        selectforeground=Palette.TEXT)
        style.map("TCombobox",
                  fieldbackground=[("readonly", Palette.PANEL_ALT)],
                  foreground=[("readonly", Palette.TEXT)])
        self.option_add("*TCombobox*Listbox.background", Palette.PANEL_ALT)
        self.option_add("*TCombobox*Listbox.foreground", Palette.TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", Palette.EDGE_BRIGHT)
        self.option_add("*TCombobox*Listbox.selectForeground", Palette.TEXT)

        style.configure("TCheckbutton", background=Palette.PANEL,
                        foreground=Palette.TEXT)
        style.map("TCheckbutton", background=[("active", Palette.PANEL)])
        style.configure("TScale", background=Palette.PANEL,
                        troughcolor=Palette.PANEL_ALT)

        style.configure("TNotebook", background=Palette.BG, borderwidth=0)
        style.configure("TNotebook.Tab", background=Palette.PANEL_ALT,
                        foreground=Palette.TEXT_DIM, padding=(14, 5),
                        font=(self.sans, 9, "bold"))
        style.map("TNotebook.Tab",
                  background=[("selected", Palette.PANEL)],
                  foreground=[("selected", Palette.AMBER)])

    def _build_layout(self) -> None:
        root = ttk.Frame(self, style="Root.TFrame", padding=6)
        root.pack(fill=tk.BOTH, expand=True)

        # --- the storyboard, outside the notebook so it never leaves ------
        self.banner = PipelineBar(root, width=self.CONTENT_W)
        self.banner.pack(fill=tk.X, pady=(0, 4))

        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True)
        tabs = {}
        for key, title in (("overview", "Overview"), ("neuron", "Neuron"),
                           ("relay", "Relay Hardware"), ("fpga", "FPGA"),
                           ("verify", "Verification"), ("snake", "Snake"),
                           ("flappy", "Flappy")):
            tabs[key] = ttk.Frame(self.notebook, style="Root.TFrame", padding=6)
            self.notebook.add(tabs[key], text=f"  {title}  ")

        self._build_program_bar(root)
        self._build_overview_tab(tabs["overview"])
        self._build_neuron_tab(tabs["neuron"])
        self._build_relay_tab(tabs["relay"])
        self._build_fpga_tab(tabs["fpga"])
        self._build_verification_tab(tabs["verify"])
        self.snake = SnakeTab(tabs["snake"], self)
        self.snake.pack(fill=tk.BOTH, expand=True)
        self.flappy = FlappyTab(tabs["flappy"], self)
        self.flappy.pack(fill=tk.BOTH, expand=True)
        self._games = {"snake": self.snake, "flappy": self.flappy}
        self._tab_keys = list(tabs)
        self._build_statusbar(root)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_change)

    def _build_program_bar(self, root: ttk.Frame) -> None:
        """What the neuron is programmed to detect, beside the tabs.

        It is global - every tab shows the loaded neuron - so it sits in the
        tab row's empty right-hand end rather than inside any one tab, and
        costs no height.
        """
        bar = self.program_bar = ttk.Frame(root, style="Root.TFrame")
        self._place_program_bar()
        ttk.Label(bar, text="NEURON PROGRAM", style="RootFaint.TLabel").pack(
            side=tk.LEFT, padx=(0, 6))
        self.program_buttons: dict[int | None, ttk.Button] = {}
        for key in (None, *DIGITS):
            button = ttk.Button(
                bar, text='ladder "0"' if key is None else str(key),
                width=10 if key is None else 2, style="Program.TButton",
                command=lambda k=key: self.select_program(k))
            button.pack(side=tk.LEFT, padx=(0, 2) if key is None else (1, 0))
            self.program_buttons[key] = button

    def _place_program_bar(self) -> None:
        self.program_bar.place(in_=self.notebook, relx=1.0, x=-2, y=2,
                               anchor="ne")

    def _on_tab_change(self, _event=None) -> None:
        """A game plays only while it is watched, and the digit program
        selector has nothing to say on the game tabs."""
        key = self._tab_keys[self.notebook.index("current")]
        for name, game in self._games.items():
            if name != key:
                game.pause()
        if key in self._games:
            self.program_bar.place_forget()
        else:
            self._place_program_bar()

    #: Height of the window title bar, which ``geometry`` does *not* include:
    #: it sizes the client area but positions the frame.
    TITLE_BAR = 32

    def _usable_area(self) -> tuple[int, int, int, int]:
        """Return the desktop work area as ``(x, y, width, height)``.

        On Windows this asks the OS for the area excluding the taskbar; every
        other platform (and any failure) falls back to the full screen minus a
        conservative allowance for a dock or panel.
        """
        try:
            import ctypes
            from ctypes import wintypes

            class RECT(ctypes.Structure):
                _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                            ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

            rect = RECT()
            spi_getworkarea = 0x0030
            if ctypes.windll.user32.SystemParametersInfoW(
                    spi_getworkarea, 0, ctypes.byref(rect), 0):
                return (rect.left, rect.top,
                        rect.right - rect.left, rect.bottom - rect.top)
        except Exception:
            pass
        return (0, 0, self.winfo_screenwidth(), self.winfo_screenheight() - 64)

    def _apply_geometry(self) -> None:
        """Size the window to its content, clamped to the desktop work area."""
        self.update_idletasks()
        area_x, area_y, area_w, area_h = self._usable_area()

        width = min(self.winfo_reqwidth(), area_w - 16)
        height = min(self.winfo_reqheight(), area_h - self.TITLE_BAR - 8)
        x = area_x + max((area_w - width) // 2, 0)
        y = area_y + max((area_h - height - self.TITLE_BAR) // 2, 0)

        self.geometry(f"{width}x{height}+{x}+{y}")
        self.minsize(960, 520)

    # ------------------------------------------------------------------
    # Tab 1 - Overview
    # ------------------------------------------------------------------

    def _build_overview_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)

        left = ttk.Frame(parent, style="Root.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self._build_input_panel(left)
        self._build_vector_panel(left)

        centre = ttk.LabelFrame(parent, text="NEURON  -  ONE PERCEPTRON, "
                                "NINE INPUTS", padding=(6, 4))
        centre.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        self._build_graph_panel(centre)

        right = ttk.Frame(parent, style="Root.TFrame")
        right.grid(row=0, column=2, sticky="nsew")
        params = ttk.LabelFrame(right, text="PARAMETERS", padding=(4, 2))
        params.pack(fill=tk.X)
        self.params = NeuronParamsView(params)
        self.params.pack()
        result = ttk.LabelFrame(right, text="CLASSIFICATION", padding=(4, 2))
        result.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.card = ClassificationCard(result)
        self.card.pack(fill=tk.BOTH, expand=True)

    def _build_input_panel(self, parent: ttk.Frame) -> None:
        """The drawing: a stand-in for the ESP32 CYD touch panel.

        Sized and laid out like the real target - a 240x320 ILI9341 with the
        top 240x240 given to drawing and the buttons in the strip below - so
        what is drawn here is exactly what the firmware will downsample. The
        title carries the input-mode switch, which is the CYD's MODE button.
        """
        title = ttk.Frame(parent)
        ttk.Label(title, text="INPUT", style="Head.TLabel").pack(side=tk.LEFT)
        self.input_buttons: dict[str, ttk.Button] = {}
        for mode, label in ((MODE_FEATURES, "9 features"),
                            (MODE_PIXELS, "3x3 pixels")):
            button = ttk.Button(title, text=label, style="Program.TButton",
                                command=lambda m=mode: self.select_inputs(m))
            button.pack(side=tk.RIGHT, padx=(3, 0))
            if self.libraries[mode] is None:
                button.state(["disabled"])
            self.input_buttons[mode] = button
        panel = ttk.LabelFrame(parent, labelwidget=title, padding=6)
        panel.pack(fill=tk.X, pady=(0, 6))

        self.drawing = DrawingCanvas(
            panel, size=CYD_DRAW_SIZE, brush=CYD_BRUSH,
            button_height=CYD_STRIP,
            buttons=(("CLEAR", self.clear), ("CLASSIFY", self.classify)),
            on_stroke=self._on_stroke,
        )
        self.drawing.pack()

        # Threshold and the two demo presets share one row.
        thresh = ttk.Frame(panel)
        thresh.pack(fill=tk.X, pady=(5, 0))
        # A fixed width: the label changes with the input mode, and the
        # column - and so the graph beside it - must not.
        self.threshold_label = ttk.Label(thresh, text="thresh ≥ 0.12",
                                         style="Mono.TLabel", width=13)
        self.threshold_label.pack(side=tk.LEFT)
        ttk.Button(thresh, text="■", width=2,
                   command=lambda: self._load_preset(PRESET_BLOB)).pack(
                       side=tk.RIGHT, padx=(4, 0))
        ttk.Button(thresh, text="0", width=2,
                   command=lambda: self._load_preset(PRESET_ZERO)).pack(
                       side=tk.RIGHT, padx=(4, 0))
        scale = ttk.Scale(thresh, from_=0.04, to=0.60, orient=tk.HORIZONTAL,
                          length=76, variable=self.threshold_var,
                          command=self._on_threshold_change)
        scale.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(6, 0))
        self.threshold_scale = scale

    def _build_vector_panel(self, parent: ttk.Frame) -> None:
        """The nine bits the drawing became, and where the drawing came from.

        Pixels: the 3x3 block means, each cell showing its own pre-threshold
        coverage. Features: the 16x16 grid the sensor read and the nine
        named measurements against their thresholds. Only one pair is packed
        at a time.
        """
        panel = ttk.LabelFrame(parent, text="INPUT VECTOR  x", padding=6)
        panel.pack(fill=tk.BOTH, expand=True)
        row = ttk.Frame(panel)
        row.pack(fill=tk.X)
        self.bitmap_view = BitmapView(row, cell=26, gap=4)
        # Fixed width: its text changes, and the column must not.
        self.vector_label = ttk.Label(row, text="", style="Faint.TLabel",
                                      justify=tk.LEFT, width=21)
        self.feature_grid = FeatureGridView(row, cell=5)
        self.feature_leds = FeatureLedPanel(row, width=150)
        self._pack_input_views()
        self.bitmap_view.set_bits(None, np.zeros(N_INPUTS))

    def _build_graph_panel(self, parent: ttk.LabelFrame) -> None:
        self.graph = NeuronGraphView(parent)
        self.graph.pack(fill=tk.BOTH, expand=True)

        controls = ttk.Frame(parent)
        controls.pack(fill=tk.X, pady=(4, 0))
        ttk.Label(controls, text="speed", style="Faint.TLabel").pack(side=tk.LEFT)
        self.speed_combo = ttk.Combobox(
            controls, state="readonly", width=12, font=(self.mono, 8),
            values=[label for label, _s, _c in SPEED_CHOICES])
        self.speed_combo.current(
            next((n for n, (_l, value, clock) in enumerate(SPEED_CHOICES)
                  if (clock == self.clock_hz
                      and (clock is not None or value == self.speed))), 2))
        self.speed_combo.bind("<<ComboboxSelected>>", self._on_pace_change)
        self.speed_combo.pack(side=tk.LEFT, padx=(4, 6))
        self.pace_label = ttk.Label(controls, text="", style="Faint.TLabel")
        self.pace_label.pack(side=tk.LEFT)

        ttk.Button(controls, text="Retrain", command=self.retrain).pack(side=tk.RIGHT)
        self.museum_button = ttk.Checkbutton(
            controls, text="Museum", variable=self.museum_var,
            command=self._on_museum_toggle)
        self.museum_button.pack(side=tk.RIGHT, padx=(0, 8))
        ttk.Checkbutton(controls, text="Sound", variable=self.sound_var,
                        command=self._on_sound_toggle).pack(side=tk.RIGHT,
                                                            padx=(0, 6))
        self.path_button = ttk.Checkbutton(
            controls, text="Trace path", variable=self.path_var,
            command=self._on_path_toggle)
        self.path_button.pack(side=tk.RIGHT, padx=(0, 6))

    # ------------------------------------------------------------------
    # Tab 2 - Neuron: the arithmetic, and how the weights were learned
    # ------------------------------------------------------------------

    def _build_neuron_tab(self, parent: ttk.Frame) -> None:
        """The computation stage by stage, and evidence the weights were
        learned, not chosen.

        The learned solution looks like a rule somebody would write by hand,
        which is exactly why it needs showing: the dataset, the loss curve and
        the side-by-side comparison are what separate "trained" from "typed
        in", and without them a visitor is entitled to assume the latter.
        """
        parent.columnconfigure(2, weight=1)
        parent.rowconfigure(0, weight=1)

        trace = ttk.LabelFrame(parent, text="COMPUTATION, STAGE BY STAGE",
                               padding=6)
        trace.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.internals = NeuronInternalsView(trace)
        self.internals.text.configure(width=47)
        self.internals.pack(fill=tk.BOTH, expand=True)

        # --- the teaching signal -----------------------------------------
        data = ttk.LabelFrame(parent, text="TRAINING DATA", padding=8)
        data.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        samples = dataset_samples()
        self.dataset_label = ttk.Label(
            data, text=f"{len(samples)} labelled examples  •  "
                       f"{sum(s.label for s in samples)} positive",
            style="Faint.TLabel")
        self.dataset_label.pack(anchor="w")
        self.dataset_browser = DatasetBrowser(data, samples)
        self.dataset_browser.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(data,
                  text="The neuron never sees the rule - only these\n"
                       "examples and their labels. Everything else\n"
                       "was inferred from them by gradient descent.",
                  style="Faint.TLabel", justify=tk.LEFT).pack(anchor="w",
                                                              pady=(8, 0))

        self.loss_curve = LossCurve(data, width=336, height=150)
        self.loss_curve.pack(pady=(10, 0))
        self.training_summary = ttk.Label(data, text="", style="Mono.TLabel",
                                          justify=tk.LEFT)
        self.training_summary.pack(anchor="w", pady=(4, 0))

        # --- what it learned, and learned vs hand-written ------------------
        learned = ttk.LabelFrame(parent, text="LEARNED WEIGHTS", padding=8)
        learned.grid(row=0, column=2, sticky="nsew")
        ttk.Label(learned, text="green excites  •  red inhibits  •  "
                                "intensity = magnitude",
                  style="Faint.TLabel").pack(anchor="w")
        top = ttk.Frame(learned)
        top.pack(fill=tk.X, pady=(4, 0))
        self.weight_heatmap = WeightHeatmap(top, cell=48, gap=5)
        self.weight_heatmap.pack(side=tk.LEFT)
        side = ttk.Frame(top)
        side.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))
        self.learned_bias = ttk.Label(side, text="", style="Mono.TLabel",
                                      justify=tk.LEFT)
        self.learned_bias.pack(anchor="w")
        self.heatmap_note = ttk.Label(side, text="", style="Faint.TLabel",
                                      justify=tk.LEFT)
        self.heatmap_note.pack(anchor="w", pady=(8, 0))

        self.compare_title = ttk.Label(learned, text="", style="Head.TLabel")
        self.compare_title.pack(anchor="w", pady=(8, 2))
        compare = ttk.Frame(learned)
        compare.pack(fill=tk.BOTH, expand=True)
        self.compare_text = self._make_text(compare, width=46, height=12)

    def _refresh_learning_tab(self) -> None:
        """Repopulate the learning views from the current model."""
        weights, bias = self.inference.weights, self.inference.bias
        self.weight_heatmap.set_weights(
            weights, self.library.input_names if self._feature_mode else None)
        self.learned_bias.configure(
            text=f"bias       {bias:+8.4f}\n"
                 f"threshold  {-bias:+8.4f}\n"
                 f"fires when  Σ w·x > {-bias:+.3f}")

        story = self.inference.training
        self.loss_curve.set_history((story or {}).get("loss_history"))
        samples = dataset_samples()
        if self.program is not None:
            neuron = self.library[self.program]
            self.dataset_label.configure(
                text=f'the ladder\'s curated set - "{self.program}" was '
                     "trained on MNIST")
            self.heatmap_note.configure(
                text="Learned from 60,000\nhandwritten digits, then\n"
                     "rounded onto the pots\n(4 bits + sign).")
            self.training_summary.configure(
                text=f"MNIST as 512 patterns  •  loss {story['final_loss']:.4f}\n"
                     f"test {neuron.balanced * 100:.1f}% balanced  •  "
                     f"9-bit limit {neuron.limit * 100:.1f}%")
            self.compare_title.configure(
                text="WHAT NINE FEATURES CAN SEE" if self._feature_mode
                else "WHAT NINE PIXELS CAN SEE")
            self._set_text(self.compare_text, self._program_report(neuron))
            return
        self.compare_title.configure(text="LEARNED vs HAND-WRITTEN")
        self.dataset_label.configure(
            text=f"{len(samples)} labelled examples  •  "
                 f"{sum(s.label for s in samples)} positive")
        self.heatmap_note.configure(
            text="No rule named the centre.\nIt learned it from rings\n"
                 "that differ only there.")
        if story:
            self.training_summary.configure(
                text=f"{story['epochs']} epochs  •  "
                     f"loss {story['final_loss']:.4f}\n"
                     f"train {story['train_accuracy'] * 100:.1f}%  •  "
                     f"all 512 states "
                     f"{story['truth_table_accuracy'] * 100:.1f}%")
        else:
            self.training_summary.configure(
                text="loaded from checkpoint\npress Retrain to watch it learn")

        self._set_text(self.compare_text, self._comparison_report(weights, bias))

    def _program_report(self, neuron) -> str:
        """What a reprogrammed neuron learned, and what its inputs can see."""
        separability = self.library.separability[neuron.digit]
        rivals = sorted((separability[d], d) for d in DIGITS if d != neuron.digit)
        feat = self._feature_mode
        what = "nine features" if feat else "3x3 pixels"
        lines = [
            f'DETECTOR FOR "{neuron.digit}"  -  MNIST, {what}',
            "",
        ]
        if feat:
            lines += ["input     trained   on the pots", "-" * 44]
            lines += [f"  {name:<6} {t:+7.2f}   {r:+7.2f}"
                      for name, t, r in zip(self.library.input_names,
                                            neuron.trained_weights,
                                            neuron.weights)]
            lines.append(f"  {'bias':<6} {neuron.trained_bias:+7.2f}   "
                         f"{neuron.bias:+7.2f}")
        else:
            lines += ["Trained (float)          On the pots", "-" * 44]
            trained = format_grid(neuron.trained_weights, "{:+5.2f}")
            realised = format_grid(neuron.weights, "{:+5.2f}")
            lines += [f"{a}    {b}" for a, b in zip(trained, realised)]
            lines.append(f"bias {neuron.trained_bias:+6.2f}              "
                         f"bias {neuron.bias:+6.2f}")
        lines += [
            "",
            "TEST SET, BALANCED ACCURACY",
            "-" * 44,
            f"  float neuron          {neuron.trained_balanced * 100:5.1f}%",
            f"  on the pots           {neuron.balanced * 100:5.1f}%",
            f"  best any 9-bit model  {neuron.limit * 100:5.1f}%",
            f"  lost to resolution    {(1 - neuron.limit) * 100:5.1f}%",
            f"  lost to one neuron    "
            f"{max(neuron.limit - neuron.balanced, 0) * 100:5.1f}%",
            "",
            "FIRES ON (test images of each digit)",
            "-" * 44,
        ]
        lines += [f"  {d}  {'█' * round(r * 26):<26} {r * 100:5.1f}%"
                  for d, r in enumerate(neuron.fire_rates)]
        other = self.libraries[MODE_PIXELS if feat else MODE_FEATURES]
        if other is not None:
            a, b = (other[neuron.digit], neuron) if feat else (neuron, other[neuron.digit])
            lines += [
                "",
                "SAME RELAYS, OTHER INPUTS",
                "-" * 44,
                f"  3x3 pixels            {a.balanced * 100:5.1f}%   "
                f"(limit {a.limit * 100:4.1f}%)",
                f"  nine features         {b.balanced * 100:5.1f}%   "
                f"(limit {b.limit * 100:4.1f}%)",
                "  One neuron, twelve registers either way;",
                "  only what the nine bits measure changed.",
            ]
        lines += [
            "",
            f"HARDEST TO TELL APART ON {what.upper()}",
            "-" * 44,
            "  best possible, for any classifier:",
        ]
        lines += [f'  "{neuron.digit}" vs "{d}"   {sep * 100:5.1f}%'
                  for sep, d in rivals[:3]]
        lines += (["  50% would mean identical on the nine bits.",
                   "  A loop, an open side, where the ink sits:",
                   "  what nine pixels blur, these measure."] if feat else
                  ["  50% would mean identical at nine pixels.",
                   "  No weights can separate what the grid",
                   "  cannot see - only better inputs can:",
                   "  switch the inputs to 9 features."])
        return "\n".join(lines)

    def _comparison_report(self, weights, bias: float) -> str:
        """Put the learned solution beside the one a person would write."""
        c = compare_to_handcrafted(weights, bias)
        normalised = c["normalised"]
        lines = [
            "Both solve the same problem. The question is",
            "whether the network was told the answer.",
            "",
            "Raw learned weights are on an arbitrary scale -",
            "nothing pins their magnitude, only their ratios",
            "and signs matter. Dividing by the mean border",
            "weight is what makes them comparable:",
            "",
            "            learned      hand-written",
            "            (normalised)",
            "-" * 44,
        ]
        for i in range(N_INPUTS):
            tag = "centre" if i == CENTER_INDEX else "border"
            lines.append(f"  {RELAY_NAMES[i]:<4} {tag:<7} "
                         f"{normalised[i]:+8.3f}     "
                         f"{HANDCRAFTED_WEIGHTS[i]:+6.1f}")
        lines += [
            "-" * 44,
            f"  bias          {c['bias_normalised']:+8.3f}     "
            f"{HANDCRAFTED_BIAS:+6.1f}",
            "",
            "SAME",
            "-" * 44,
            "  * all eight border weights positive and equal",
            f"    (spread {c['border_spread_pct']:.2f}% - it found the",
            "     symmetry without being given it)",
            "  * centre strongly negative, vetoing the ring",
            "  * threshold between 6 and 7 border votes",
            "",
            "DIFFERENT",
            "-" * 44,
            f"  * centre/border ratio {c['centre_ratio']:.2f} learned vs "
            f"{c['handcrafted_centre_ratio']:.1f} by hand",
            "    Any ratio above 2.0 works, so gradient descent",
            "    stopped at the first value that separated the",
            "    data rather than at a round number.",
            "  * the learned weights are not exactly equal -",
            "    they carry the fingerprint of the training",
            "    order, which a hand-written rule never would.",
            "",
            "BOTH SCORE",
            "-" * 44,
            "  learned       100.00%  over all 512 states",
            f"  hand-written  {c['handcrafted_accuracy'] * 100:6.2f}%  "
            f"over all 512 states",
        ]
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Tab 3 - Relay Hardware: one backend of the neuron
    # ------------------------------------------------------------------

    def _build_relay_tab(self, parent: ttk.Frame) -> None:
        """The relay board, drawn as machinery, and how the weights map
        onto it.

        Coils, contacts, the ladder or the digipot summing node, the output
        relay and its lamp: everything the overview abstracts away is here,
        animated by the same events.
        """
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)

        board = ttk.LabelFrame(parent, text="THE NEURON IN RELAYS  -  COILS, "
                               "CONTACTS, SUMMING", padding=4)
        board.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.board = RelayBoardView(board, self.network)
        self.board.pack(fill=tk.BOTH, expand=True)
        self.board.set_wiring(self.wiring_var.get())

        right = ttk.Frame(parent, style="Root.TFrame")
        right.grid(row=0, column=1, sticky="nsew")

        pace = ttk.LabelFrame(right, text="RELAY TIMING", padding=8)
        pace.pack(fill=tk.X)
        row = ttk.Frame(pace)
        row.pack(fill=tk.X)
        ttk.Label(row, text="relay family", style="Faint.TLabel").pack(side=tk.LEFT)
        self.timing_combo = ttk.Combobox(
            row, state="readonly", width=12, font=(self.mono, 8),
            values=[t.label.replace(" relay", "") for t in RELAY_FAMILIES.values()])
        self.timing_combo.current(
            list(RELAY_FAMILIES).index(self.timing.key))
        self.timing_combo.bind("<<ComboboxSelected>>", self._on_pace_change)
        self.timing_combo.pack(side=tk.LEFT, padx=(6, 12))
        ttk.Checkbutton(row, text="Wiring", variable=self.wiring_var,
                        command=self._on_wiring_toggle).pack(side=tk.LEFT)
        self.relay_pace_label = ttk.Label(pace, text="", style="Faint.TLabel")
        self.relay_pace_label.pack(anchor="w", pady=(6, 0))
        ttk.Label(pace, text="Every timestamp comes from the relay's operate "
                             "and bounce times. The\nspeed setting on the "
                             "Overview is slow motion, and says so.",
                  style="Faint.TLabel", justify=tk.LEFT).pack(anchor="w",
                                                              pady=(4, 0))

        notes = ttk.LabelFrame(right, text="WEIGHTS  ->  RELAYS", padding=6)
        notes.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.relay_notes_text = self._make_text(notes, width=62, height=10)

    def _on_wiring_toggle(self) -> None:
        self.board.set_wiring(self.wiring_var.get())

    # ------------------------------------------------------------------
    # Tab 4 - FPGA
    # ------------------------------------------------------------------

    def _build_fpga_tab(self, parent: ttk.Frame) -> None:
        parent.rowconfigure(1, weight=1)
        parent.columnconfigure(0, weight=1)

        diagram_panel = ttk.LabelFrame(parent, text="BLOCK DIAGRAM", padding=6)
        diagram_panel.grid(row=0, column=0, sticky="ew")
        self.diagram = BlockDiagramView(diagram_panel)
        self.diagram.pack(fill=tk.BOTH, expand=True)

        lower = ttk.Frame(parent, style="Root.TFrame")
        lower.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        # Notes and HDL earn more room than the hardware log; no uniform
        # group, so each column keeps its own requested width.
        for column, weight in enumerate((3, 3, 2)):
            lower.columnconfigure(column, weight=weight)
        lower.rowconfigure(0, weight=1)

        notes_panel = ttk.LabelFrame(
            lower, text="WEIGHTS  ->  FIXED POINT", padding=6)
        notes_panel.grid(row=0, column=0, sticky="nsew", padx=(0, 4))
        self.fpga_notes_text = self._make_text(notes_panel, height=6)

        hdl_panel = ttk.LabelFrame(lower, text="GENERATED VERILOG", padding=6)
        hdl_panel.grid(row=0, column=1, sticky="nsew", padx=(4, 4))
        self.hdl_text = self._make_text(hdl_panel, height=6)

        hw_panel = ttk.LabelFrame(lower, text="LIVE HARDWARE", padding=6)
        hw_panel.grid(row=0, column=2, sticky="nsew", padx=(4, 0))
        self._build_hardware_panel(hw_panel)

    # -- live hardware ----------------------------------------------------

    def _build_hardware_panel(self, panel: ttk.LabelFrame) -> None:
        """Controls for talking to the real FPGA over USB."""
        picker = ttk.Frame(panel)
        picker.pack(fill=tk.X)
        self.port_var = tk.StringVar()
        self.port_combo = ttk.Combobox(picker, textvariable=self.port_var,
                                       state="readonly", width=22,
                                       font=(self.mono, 8))
        self.port_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(picker, text="↻", width=3,
                   command=self._refresh_ports).pack(side=tk.LEFT, padx=(4, 0))

        buttons = ttk.Frame(panel)
        buttons.pack(fill=tk.X, pady=(6, 0))
        self.connect_button = ttk.Button(buttons, text="Connect",
                                         command=self._toggle_link)
        self.connect_button.pack(side=tk.LEFT)
        self.hw_test_button = ttk.Button(buttons, text="Self-test",
                                         command=self._hardware_self_test,
                                         state=tk.DISABLED)
        self.hw_test_button.pack(side=tk.LEFT, padx=(4, 0))

        self.hw_status = ttk.Label(panel, text="not connected",
                                   style="Faint.TLabel", anchor="w")
        self.hw_status.pack(fill=tk.X, pady=(6, 2))

        self.hw_log = self._make_text(panel, width=32, height=3)
        self._set_text(self.hw_log, self._hardware_help())
        self._refresh_ports()

    def _hardware_help(self) -> str:
        return (
            "Connect the CMOD A7 and pick its port.\n\n"
            "Digilent boards expose the FT2232H as a D2XX\n"
            "device (ftdi:...B) rather than a COM port,\n"
            "because the JTAG driver claims the chip. Both\n"
            "are supported; the ftdi: entry is the UART.\n\n"
            "Once connected, every CLASSIFY is run on the\n"
            "board as well as in simulation and the two\n"
            "answers are compared, accumulator included.\n"
        )

    def _refresh_ports(self) -> None:
        """Re-enumerate serial / D2XX devices, preferring an obvious board."""
        self._ports = RelayHardwareLink.available_ports()
        labels = [f"{identifier}  {description}"
                  for identifier, description in self._ports]
        self.port_combo.configure(values=labels)
        if not labels:
            self.port_var.set("")
            self.hw_status.configure(text="no serial or FTDI devices found")
            return
        # Default to the first FTDI channel-B device, which is the board.
        preferred = next((n for n, (ident, _) in enumerate(self._ports)
                          if ident.startswith("ftdi:")), 0)
        if not self.port_var.get():
            self.port_combo.current(preferred)

    def _selected_port(self) -> str | None:
        index = self.port_combo.current()
        if index is None or index < 0 or index >= len(self._ports):
            return None
        return self._ports[index][0]

    def _toggle_link(self) -> None:
        if self.link is not None:
            self._disconnect()
        else:
            self._connect()

    def _connect(self) -> None:
        port = self._selected_port()
        if port is None:
            self.hw_status.configure(text="pick a port first")
            return
        link = RelayHardwareLink(port)
        try:
            link.open()
        except LinkError as error:
            self.hw_status.configure(text=str(error))
            self._append_hardware_log(f"connect failed: {error}")
            return

        self.link = link
        self.connect_button.configure(text="Disconnect")
        self.hw_test_button.configure(state=tk.NORMAL)
        self.hw_status.configure(text=f"connected: {port}")
        self._set_text(self.hw_log, f"connected to {port}\n")
        self._set_status(f"hardware connected on {port}")

    def _disconnect(self) -> None:
        if self.link is not None:
            self.link.close()
            self.link = None
        self.connect_button.configure(text="Connect")
        self.hw_test_button.configure(state=tk.DISABLED)
        self.hw_status.configure(text="not connected")
        self._append_hardware_log("disconnected")

    def _append_hardware_log(self, line: str) -> None:
        self.hw_log.configure(state=tk.NORMAL)
        self.hw_log.insert(tk.END, line + "\n")
        self.hw_log.see(tk.END)
        self.hw_log.configure(state=tk.DISABLED)

    def _hardware_self_test(self) -> None:
        """Round-trip a handful of patterns and report agreement."""
        if self.link is None:
            return
        patterns = [
            ([1, 1, 1, 1, 0, 1, 1, 1, 1], "ideal 0"),
            ([1] * 9, "solid"),
            ([0] * 9, "blank"),
            ([1, 1, 1, 1, 0, 1, 1, 1, 0], "one gap"),
            ([1, 1, 1, 1, 0, 1, 1, 0, 0], "two gaps"),
        ]
        # The bitstream carries the ladder's neuron whatever the relays are
        # programmed for, so that is the neuron the board is checked against.
        fixed = quantise(self._ladder_inference)
        self._append_hardware_log("--- self-test ---")
        agreed = 0
        for bits, name in patterns:
            expected_acc, expected_fired = fixed.classify(bits)
            try:
                reply = self.link.classify(bits)
            except LinkError as error:
                self._append_hardware_log(f"{name:<9} FAILED: {error}")
                continue
            match = (reply.is_zero == expected_fired
                     and reply.accumulator == expected_acc)
            agreed += int(match)
            self._append_hardware_log(
                f"{name:<9} hw={int(reply.is_zero)} acc={reply.accumulator:+6d}"
                f"  {'ok' if match else 'MISMATCH'}")
        self._append_hardware_log(f"{agreed}/{len(patterns)} agree with the model")
        self._set_status(f"hardware self-test: {agreed}/{len(patterns)} agree")

    def _make_text(self, parent: ttk.Widget, *, width: int = 54,
                   height: int = 10) -> tk.Text:
        """A read-only monospace text pane with a scrollbar.

        Width and height are explicit because tk.Text defaults to 80x24,
        which would blow a tab past the usable screen width once three of
        them sit side by side.
        """
        widget = tk.Text(parent, width=width, height=height, bg=Palette.PANEL_ALT, fg=Palette.TEXT,
                         relief=tk.FLAT, wrap=tk.NONE, font=(self.mono, 8),
                         padx=8, pady=6, insertwidth=0, cursor="arrow")
        scroll = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=widget.yview)
        widget.configure(yscrollcommand=scroll.set, state=tk.DISABLED)
        widget.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        return widget

    @staticmethod
    def _set_text(widget: tk.Text, content: str) -> None:
        widget.configure(state=tk.NORMAL)
        widget.delete("1.0", tk.END)
        widget.insert("1.0", content)
        widget.configure(state=tk.DISABLED)

    def _refresh_hardware_tabs(self) -> None:
        """Regenerate the diagram, both sets of notes and the Verilog.

        All come from one :func:`~model.quantise` call, so the datapath
        widths in the picture always match the generated HDL.
        """
        fixed = quantise(self.inference)
        self.diagram.set_parameters(self.inference.weights, self.inference.bias,
                                    fixed, target=self.inference.target,
                                    programmable=self.program is not None)
        self._set_text(self.fpga_notes_text, self._fpga_notes(fixed))
        self._set_text(self.hdl_text, fixed.verilog())
        self._set_text(self.relay_notes_text,
                       self._relay_notes() if self.program is None
                       else self._pot_notes(self.library[self.program]))

    def _input_names(self) -> tuple[str, ...]:
        return self.library.input_names if self._feature_mode else PIXEL_NAMES

    def _fpga_notes(self, fixed) -> str:
        """How this neuron becomes fixed-point hardware."""
        weights = self.inference.weights
        bias = self.inference.bias
        names = self._input_names()
        if self.program is None:
            intro = ["Press Retrain and every number below, the diagram",
                     "above and the Verilog beside it are regenerated."]
        else:
            intro = [f'Digit "{self.program}" as fixed-point RTL: what an FPGA',
                     "build of this neuron would synthesise. On the bench",
                     "the CMOD A7 emulates the digipot board instead",
                     "(fpga_cyd/), taking the pot codes over I2C."]
        lines = [
            "PYTORCH  ->  FIXED POINT  ->  FPGA",
            "=" * 50,
            f"generated {time.strftime('%H:%M:%S')} from the live model.",
            *intro,
            "",
            f"Format          Q{fixed.weight_bits - fixed.frac_bits - 1}."
            f"{fixed.frac_bits}  ({fixed.weight_bits}-bit signed weights)",
            f"Accumulator     {fixed.acc_bits}-bit signed",
            f"Rounding error  {fixed.max_abs_error:.3e}  (worst case)",
            f"Integer pipeline over all 512 inputs: "
            f"{fixed.truth_table_accuracy * 100:.2f}%",
            "",
            "input      float weight    fixed point",
            "-" * 50,
        ]
        for i in range(N_INPUTS):
            lines.append(f"{names[i]:<8} {weights[i]:+13.5f}   "
                         f"{int(fixed.int_weights[i]):+11d}")
        lines += [
            "-" * 50,
            f"bias     {bias:+13.5f}   {fixed.int_bias:+11d}",
            "",
            "WHY THERE IS NO SIGMOID IN THE HARDWARE",
            "-" * 50,
            "  sigmoid is strictly monotonic, so",
            "      sigma(z) > 0.5   <=>   z > 0",
            "  The activation collapses into the sign bit of the",
            "  accumulator. The GUI shows sigma(z) as a confidence",
            "  readout, but no silicon or copper computes it.",
            "",
            "RESOURCES",
            "-" * 50,
            f"  ~{N_INPUTS * fixed.weight_bits} LUT-bits of constants, "
            f"1 x {fixed.acc_bits}-bit adder",
            "  tree, 1 comparator, 2 registers. No multipliers:",
            "  every input is 1 bit, so each product is a gated",
            "  constant. Latency ~1 clock.",
        ]
        return "\n".join(lines)

    def _relay_notes(self) -> str:
        """How the ladder's relays encode the neuron: its integer form."""
        weights = self.inference.weights
        bias = self.inference.bias
        ladder, fire_at = integer_form(weights, bias)
        lines = [
            "THE CONTACT LADDER  -  THE NEURON IN INTEGER FORM",
            "=" * 58,
            "relay   pixel   float weight   ladder",
            "-" * 58,
        ]
        for i in range(N_INPUTS):
            role = "NC contact: veto" if i == CENTER_INDEX else "border contact"
            lines.append(f"{RELAY_NAMES[i]:<7} {PIXEL_NAMES[i]:<7} "
                         f"{weights[i]:+12.5f}   {ladder[i]:+4d}   {role}")
        lines += [
            "-" * 58,
            f"bias    -       {bias:+12.5f}   fire at {fire_at} or more",
            "",
            "SIGNAL CHAIN",
            "-" * 58,
            "  1. Input bit      the host shifts the frame out and the input",
            "                    rank KI1-KI9 latches it.",
            "  2. Weight         divide by the mean border weight and the",
            f"                    border is +1, the centre {ladder[CENTER_INDEX]:+d}. "
            "Each is a",
            "                    contact position in the ladder.",
            "  3. Sum            the ladder counts border misses on two",
            "                    rails, A = none and B = one. No current is",
            "                    summed; on FPGA this is a 4-level adder tree.",
            "  4. Threshold      the wiring: only rails A and B exist, so it",
            f"                    fires at {fire_at} or more of 8, and K5's NC",
            "                    contact breaks it if the centre is lit.",
            "  5. Output         K10 pulls in and lights the lamp.",
            "",
            "  The ladder is wired for these integers, not generated from",
            "  them: `python main.py --self-test` fails if a retrain ever",
            "  changes the function it computes. The literal translation -",
            "  a resistor per weight into a summing node and a comparator",
            "  relay - is costed in `python src/relay.py --bom`; a relay coil",
            "  makes a poor comparator, since pull-in varies unit to unit",
            "  and with heat.",
            "",
            "RESOURCES",
            "-" * 58,
            f"  {self.network.relay_count} coils: {N_INPUTS} input + "
            f"{N_INPUTS} weight + 1 output.",
            "  No resistors, no bias source, no calibration.",
            "  Latency ~16 ms electromechanical; the GUI stretches this",
            "  to ~1.6 s so a human can watch it.",
        ]
        return "\n".join(lines)

    def _pot_notes(self, neuron) -> str:
        """How a reprogrammed neuron becomes twelve wiper registers."""
        pots = neuron.pots
        registers = pots.registers()
        lines = [
            "PYTORCH  ->  DIGIPOT CODES  ->  RELAYS",
            "=" * 58,
            f'Digit "{neuron.digit}", trained on MNIST as '
            + ("nine features." if self._feature_mode else "3x3 pixels."),
            "A code is signed steps from mid-rail: 2.5 V is zero and one",
            "step is 19.5 mV at the wiper, so one pot holds either sign.",
            f"Weights sit on multiples of {WEIGHT_GRID} steps and the bias half",
            "a grid off them, so no input can come within "
            f"{WEIGHT_GRID // 2} steps",
            "of the threshold - the comparator never has to guess.",
            "",
            "relay   input   trained   realised   code   register",
            "-" * 58,
        ]
        names = self.library.input_names
        for i in range(N_INPUTS):
            lines.append(
                f"{RELAY_NAMES[i]:<7} {names[i]:<7} "
                f"{neuron.trained_weights[i]:+7.3f}   {neuron.weights[i]:+7.3f}"
                f"   {pots.weight_codes[i]:+5d}   {registers[i]:4d}")
        lines += [
            "-" * 58,
            f"bias    -       {neuron.trained_bias:+7.3f}   {neuron.bias:+7.3f}"
            f"   {pots.bias_steps:+5d}",
            f"  split  x8 {pots.bias_codes[0]:+d}   x2 {pots.bias_codes[1]:+d}"
            f"   x1 {pots.bias_codes[2]:+d}     registers "
            + " ".join(str(r) for r in registers[N_INPUTS:]),
            "",
            f"512 inputs: node sign = neuron on {neuron.check.agree}/512,"
            f" tightest {neuron.check.margin_steps} steps",
            "",
            "SIGNAL CHAIN - THE DIGIPOT BUILD",
            "-" * 58,
            "  1. Input bit      KI1-KI9 latch the frame, as in the ladder -",
            "                    pixels, or the ESP32's nine features.",
            "  2. Weight         each weight relay's contact joins its pot's",
            "                    wiper to the summing node through R.",
            "  3. Sum            Kirchhoff's current law: the node settles at",
            "                    2.5 V + (sum of codes) / (lit channels + 11).",
            "  4. Threshold      the divisor is always positive, so a",
            "                    comparator against 2.5 V reads the sign.",
            "  5. Output         the comparator drives K10 through a spare",
            "                    sink-driver channel and lights the lamp.",
            "",
            "REPROGRAMMING",
            "-" * 58,
            "  The ESP32 writes these twelve registers over I2C to three",
            "  MCP4461s, whose EEPROM keeps them through a power cycle.",
            "  Same relays, same wiring - only the numbers change.",
        ]
        return "\n".join(lines)

    # ------------------------------------------------------------------
    # Tab 5 - Verification
    # ------------------------------------------------------------------

    def _build_verification_tab(self, parent: ttk.Frame) -> None:
        """Every input, every implementation: the claim the project rests on.

        The storyboard carries the counts; this tab shows the 512 inputs
        they count, lets any one be inspected or run on the overview, and
        runs the full command-line self-test.
        """
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(0, weight=1)

        left = ttk.LabelFrame(parent, text="ALL 512 INPUTS  -  ONE CELL EACH",
                              padding=8)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.verify_caption = ttk.Label(left, text="", style="Faint.TLabel",
                                        justify=tk.LEFT, wraplength=512)
        self.verify_caption.pack(anchor="w")
        self.equiv_map = EquivalenceMap(left, cell=16,
                                        on_select=self._inspect_pattern)
        self.equiv_map.pack(pady=(4, 0))
        legend = tk.Canvas(left, width=516, height=18, bg=Palette.PANEL,
                           highlightthickness=0)
        legend.pack(pady=(4, 0))
        legend_font = tkfont.Font(family=self.mono, size=8)
        x = 2
        for fill, outline, text in (("#1f6b3e", "", "fires"),
                                    (Palette.LED_OFF, "", "holds"),
                                    (Palette.RED, "", "disagrees"),
                                    ("", Palette.CYAN, "on screen"),
                                    ("", Palette.AMBER, "inspected")):
            legend.create_rectangle(x, 4, x + 11, 15, fill=fill,
                                    outline=outline, width=2)
            legend.create_text(x + 16, 10, anchor="w", text=text,
                               fill=Palette.TEXT_DIM, font=legend_font)
            x += 16 + legend_font.measure(text) + 16
        self.margin_hist = MarginHistogram(left, width=516, height=172)
        self.margin_hist.pack(pady=(8, 0))

        right = ttk.Frame(parent, style="Root.TFrame")
        right.grid(row=0, column=1, sticky="nsew")
        checks = ttk.LabelFrame(right, text="EACH IMPLEMENTATION AGAINST THE "
                                "NEURON", padding=6)
        checks.pack(fill=tk.X)
        self.check_list = CheckList(checks, width=660)
        self.check_list.pack(fill=tk.X)

        inspect = ttk.LabelFrame(right, text="INSPECT AN INPUT  -  click a cell",
                                 padding=6)
        inspect.pack(fill=tk.X, pady=(6, 0))
        body = ttk.Frame(inspect)
        body.pack(fill=tk.X)
        self.inspect_text = self._make_text(body, width=70, height=9)
        self.run_pattern_button = ttk.Button(
            inspect, text="Run it on the Overview", command=self._run_inspected,
            state=tk.DISABLED)
        self.run_pattern_button.pack(anchor="e", pady=(6, 0))

        selftest = ttk.LabelFrame(right, text="FULL SELF-TEST  -  "
                                  "python main.py --self-test", padding=6)
        selftest.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        ttk.Button(selftest, text="Run self-test",
                   command=self._run_self_test).pack(anchor="w")
        output = ttk.Frame(selftest)
        output.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.selftest_text = self._make_text(output, width=70, height=5)
        self._set_text(self.selftest_text,
                       "The model, the twin, the relay netlists, the twenty "
                       "digit programs, the\nthree Flappy Bird programs and "
                       "the feature sensor - the same checks as on\nthe "
                       "command line (~1 s).")

    def _refresh_verification(self) -> None:
        """Recheck every implementation against the live neuron."""
        key = (self.program, self.inputs)
        if key not in self._checked:
            self._checked[key] = (
                equivalence(self.inference) if self.program is None
                else program_equivalence(self.library[self.program]))
        eq = self._equivalence = self._checked[key]
        self.banner.set_checks(eq.bar_rows())
        self.check_list.set_rows(eq.check_rows())
        self.equiv_map.set_data(eq.fires, eq.agree)
        self.margin_hist.set_values(eq.margin, unit=eq.unit, band=eq.band)
        what = ("the ladder's neuron" if self.program is None
                else f'the "{self.program}" program on '
                     f"{'nine features' if self._feature_mode else '3x3 pixels'}")
        self.verify_caption.configure(
            text=f"{what}\n{int(eq.fires.sum())} of 512 fire,  "
                 f"{int((~eq.agree).sum())} disagree   "
                 "·   rows P0-P3, columns P4-P8")
        self._inspected = None
        self.equiv_map.set_selected(None)
        self.run_pattern_button.configure(state=tk.DISABLED)
        self._set_text(self.inspect_text, "Click any cell to see what every "
                                          "implementation answers for it.")

    def _mark_current(self, bits) -> None:
        """Ring the input on screen in the map and the histogram."""
        if self._equivalence is None or bits is None:
            return
        index = pattern_index(bits)
        self.equiv_map.set_current(index)
        self.margin_hist.set_current(float(self._equivalence.margin[index]))

    def _inspect_pattern(self, index: int) -> None:
        """Spell out one input: its bits and every implementation's answer."""
        eq = self._equivalence
        if eq is None:
            return
        self._inspected = index
        self.equiv_map.set_selected(index)
        bits = [int(b) for b in all_patterns()[index]]
        names = self._input_names()
        # The nine bits as the 3x3 they are laid out in - named, for
        # features - beside each implementation's answer.
        mark = {1: "■", 0: "·"}
        if self._feature_mode:
            grid = ["  ".join(f"{names[i]:<4} {mark[bits[i]]}"
                              for i in range(r * 3, r * 3 + 3))
                    for r in range(GRID_SIZE)]
        else:
            grid = [" ".join(mark[b] for b in bits[r * 3:r * 3 + 3])
                    for r in range(GRID_SIZE)]
        answers = [f"{name:<15} {'fires' if values[index] else 'holds'}   "
                   + (eq.notes[name][index] if name in eq.notes else "")
                   for name, values in eq.answers.items()]
        width = max(len(g) for g in grid)
        lines = [f"INPUT {index} of 512    x = "
                 + " ".join("".join(str(b) for b in bits[r * 3:r * 3 + 3])
                            for r in range(GRID_SIZE)), ""]
        for k in range(max(len(grid), len(answers))):
            left = grid[k] if k < len(grid) else ""
            right = answers[k] if k < len(answers) else ""
            lines.append(f"  {left:<{width}}    {right}")
        lines.append("")
        lines.append("  every implementation agrees" if eq.agree[index]
                     else "  DISAGREEMENT")
        if self.library is not None:
            images, shares = self.library.pattern_split(bits)
            ranked = sorted(enumerate(shares), key=lambda kv: -kv[1])
            lines.append(f"  MNIST: {images} training images" + (
                "  -  " + ", ".join(f"{d}: {s * 100:.0f}%"
                                    for d, s in ranked[:3] if s >= 0.01)
                if images else ""))
        self._set_text(self.inspect_text, "\n".join(lines))
        self.run_pattern_button.configure(state=tk.NORMAL)

    def _run_inspected(self) -> None:
        """Present the inspected input on the overview and classify it."""
        if self._inspected is None:
            return
        bits = [int(b) for b in all_patterns()[self._inspected]]
        self.notebook.select(0)
        if self._feature_mode:
            # No drawing measures to an arbitrary nine features, so the bits
            # are presented as they are.
            self.clear()
            self._pinned = np.array(bits)
            self._source = f"Verification #{self._inspected}"
            self._preview_bitmap()
        else:
            self._load_preset(bits)
            self._source = f"Verification #{self._inspected}"
            self._preview_bitmap()
        self.classify()

    def _run_self_test(self) -> None:
        """Run the command-line self-test and show its report."""
        from main import run_self_test

        self._set_text(self.selftest_text, "running ...")
        self._set_status("running the full self-test ...")
        self.update_idletasks()
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = run_self_test(self._ladder_inference)
        self._set_text(self.selftest_text, buffer.getvalue())
        self._set_status("self-test passed" if code == 0 else "self-test FAILED")

    # ------------------------------------------------------------------
    # Status bar
    # ------------------------------------------------------------------

    def _build_statusbar(self, parent: ttk.Frame) -> None:
        bar = ttk.Frame(parent, style="Root.TFrame")
        bar.pack(fill=tk.X, pady=(4, 0))
        self.status = ttk.Label(bar, text="ready", style="Mono.TLabel",
                                background=Palette.BG, anchor="w")
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

    def _set_status(self, message: str) -> None:
        self.status.configure(text=message)

    # ------------------------------------------------------------------
    # Pipeline, museum mode
    # ------------------------------------------------------------------

    def _light_pipeline(self, key: str | None) -> None:
        """Move the storyboard highlight."""
        self.banner.set_active(key)

    def _refresh_board_stats(self, *, redraw: bool = True) -> None:
        plan = self._plan
        self.board.set_stats(board_stats(
            self.network, self.timing,
            plan.real_ms if plan else 0.0,
            plan.total_ms if plan else 0.0), redraw=redraw)

    def _on_museum_toggle(self) -> None:
        if self.museum_var.get():
            self._start_museum()
        else:
            self._stop_museum()

    def _start_museum(self) -> None:
        """Run unattended: cycle patterns, narrate, and slow the propagation.

        Museum Mode keeps its own pace so the exhibit reads at walking speed
        whatever the speed selector was left on, and restores the visitor's
        choice when it stops.
        """
        if self.program is not None:
            self.select_program(None)
        self.museum = True
        self._saved_speed = (self.speed, self.clock_hz)
        self.speed, self.clock_hz = MUSEUM_SPEED, None
        self._refresh_beat()
        self._museum_index = 0
        self.wiring_var.set(True)
        self.board.set_wiring(True)
        self._set_status("museum mode - cycling through examples")
        self._museum_step()

    def _stop_museum(self) -> None:
        self.museum = False
        if self._museum_handle is not None:
            try:
                self.after_cancel(self._museum_handle)
            except Exception:
                pass
            self._museum_handle = None
        if self._saved_speed is not None:
            self.speed, self.clock_hz = self._saved_speed
            self._saved_speed = None
            self._refresh_beat()
        self.museum_var.set(False)
        self._set_status("museum mode off")

    def _museum_step(self) -> None:
        """Load the next exhibit pattern and classify it."""
        if not self.museum:
            return
        bits, caption = MUSEUM_PATTERNS[self._museum_index % len(MUSEUM_PATTERNS)]
        self._museum_index += 1
        self._load_preset(bits)
        self.museum_caption = caption
        self._set_status(f"museum: {caption}")
        self.after(600, self.classify)

    def _museum_advance(self) -> None:
        """Called once a classification settles; wait, then show the next.

        The computation path is switched on here rather than at the start of
        the run: it needs a finished trace to draw, so lighting it now is what
        makes the dwell worth watching.
        """
        if not self.museum:
            return
        if self._trace is not None:
            self.path_var.set(True)
            self._on_path_toggle()
            self._set_status(f"museum: {self.museum_caption}")
        self._museum_handle = self.after(MUSEUM_DWELL_MS, self._museum_step)

    # ------------------------------------------------------------------
    # Input handling
    # ------------------------------------------------------------------

    @property
    def library(self) -> DigitLibrary | None:
        """The digit library for the current input mode."""
        return self.libraries[self.inputs]

    @property
    def _feature_mode(self) -> bool:
        """Is a digit program reading the nine features?"""
        return self.program is not None and self.inputs == MODE_FEATURES

    def _pack_input_views(self) -> None:
        """Show the pixel pair or the feature pair in the input vector panel."""
        for widget in (self.bitmap_view, self.vector_label,
                       self.feature_grid, self.feature_leds):
            widget.pack_forget()
        if self._feature_mode:
            self.feature_grid.pack(side=tk.LEFT, anchor="n")
            self.feature_leds.pack(side=tk.RIGHT, anchor="n")
        else:
            self.bitmap_view.pack(side=tk.LEFT, anchor="n")
            self.vector_label.pack(side=tk.LEFT, anchor="n", padx=(10, 0))

    def _apply_input_mode(self) -> None:
        """Make every input-side view match :attr:`inputs`."""
        feat = self._feature_mode
        self._pack_input_views()
        self.drawing.set_guides(not feat)
        self.internals.set_input_names(self.library.input_names if feat else None)
        self.threshold_label.configure(
            text="16x16 sensor" if feat
            else f"thresh ≥ {self.threshold_var.get():.2f}")
        self.threshold_scale.state(["disabled"] if feat else ["!disabled"])
        self._style_program_buttons()
        self._extraction = None
        if not self._running:
            self._preview_bitmap()

    def select_inputs(self, inputs: str) -> None:
        """Switch how the drawing reaches the neuron, keeping the digit.

        On the bench this is the CYD's MODE button: another reduction, and
        the same digit's program for it - twelve registers either way.
        """
        if self.libraries.get(inputs) is None:
            return
        self.inputs = inputs
        # The ladder is wired for pixels: features need a digit program.
        digit = 0 if (inputs == MODE_FEATURES and self.program is None) else self.program
        self.select_program(digit)

    def _on_stroke(self) -> None:
        """Live-preview the nine inputs while the user draws."""
        if self._running:
            return
        self._pinned = None
        self._source = "drawn on the CYD"
        self._discard_result()
        self._preview_bitmap()

    def _on_threshold_change(self, _value: str) -> None:
        if self._feature_mode:
            return
        self.threshold_label.configure(
            text=f"thresh ≥ {self.threshold_var.get():.2f}")
        if not self._running:
            self._discard_result()
            self._preview_bitmap()

    def _preview_bitmap(self) -> np.ndarray:
        """Reduce the current input to nine bits and show how.

        Pixels: block mean and threshold. Features: the sensor stage the
        CYD runs - the pen's strokes redrawn onto the sensor canvas with the
        CYD's brush, then measured in the same integers - so the same
        strokes give the same nine bits on both, whatever the app's brush
        looks like. A preset has no strokes; its ink is measured as it is.
        """
        if self._pinned is not None:
            bits = self._pinned
            if self._feature_mode:
                self.feature_grid.set_extraction(None)
                self.feature_leds.set_values(None)
                self.feature_leds.set_bits(bits)
            else:
                self.bitmap_view.set_bits(bits, None)
        elif self._feature_mode:
            strokes = self.drawing.sensor_strokes()
            e = (features.extract(self.drawing.ink) if strokes is None
                 else features.extract_strokes(strokes))
            self._extraction = e
            self.feature_grid.set_extraction(e)
            self.feature_leds.set_values(None if e.box is None else e.values)
            self.feature_leds.set_bits(e.bits)
            self.drawing.show_extraction(e)
            bits = e.bits
        else:
            bits, coverage = self.drawing.to_bitmap(self.threshold_var.get())
            self.bitmap_view.set_bits(bits, coverage)
        bits = np.asarray(bits, dtype=int)
        self._show_vector(bits)
        self.graph.show_preview(bits)
        self._mark_current(bits)
        return bits

    def _show_vector(self, bits: np.ndarray) -> None:
        """The pixel-mode readout beside the 3x3: the vector, and its source."""
        rows = "  ".join("".join(str(int(b)) for b in bits[r * 3:r * 3 + 3])
                         for r in range(GRID_SIZE))
        if self.program is None:
            neuron = 'the ladder\'s "0"'
        else:
            neuron = f'digit "{self.program}" program'
        self.vector_label.configure(
            text=f"x = {rows}\n"
                 f"{int(bits.sum())} of 9 inputs lit\n\n"
                 f"source\n  {self._source}\n"
                 f"neuron\n  {neuron}")

    def _load_preset(self, bits: Sequence[int]) -> None:
        self.clear()
        self.drawing.load_bits(bits)
        self._source = "preset pattern"
        self._preview_bitmap()
        self._set_status("preset loaded - press CLASSIFY")

    def _on_sound_toggle(self) -> None:
        self.sounds.set_enabled(self.sound_var.get())

    def _on_pace_change(self, _event=None) -> None:
        """Adopt a new relay family / slow-motion factor."""
        self.timing = list(RELAY_FAMILIES.values())[self.timing_combo.current()]
        _label, self.speed, self.clock_hz = SPEED_CHOICES[self.speed_combo.current()]
        self._refresh_pace_label()
        self._refresh_beat()

    def _refresh_beat(self) -> None:
        """Show the clock's beat lamp only when there is a clock."""
        self.graph.set_beat(False if self.clock_hz else None)

    def _refresh_pace_label(self) -> None:
        """Show what the chosen relay would really take, and what we show.

        The point of the readout is that the hardware is *fast*: the relay
        stack settles in about 16 ms. Everything slower on screen is
        deliberate magnification, and saying so keeps the demo honest. The
        figure is the twin's own plan for a clean "0", so it cannot drift
        from what the animation does.

        Off the master clock the beat, not the relays, sets the pace, and the
        clocked duration is real time rather than slow motion, so it is shown
        as such instead of scaling the free-running figure.
        """
        trace = self.inference.trace(PRESET_ZERO)
        real = self.network.build_plan(trace, timing=self.timing,
                                       speed=1.0).real_ms
        if self.clock_hz:
            clocked = self.network.build_plan(trace, timing=self.timing,
                                              clock_hz=self.clock_hz).real_ms
            short = f"~{real:.0f} ms free  →  {clocked / 1000:.2f} s clocked"
            full = (f"{self.timing.part}: ~{real:.0f} ms free-running  →  "
                    f"{clocked / 1000:.2f} s at {self.clock_hz:g} Hz")
        else:
            shown = real * self.speed
            short = f"~{real:.0f} ms real  →  {shown / 1000:.2f} s shown"
            full = (f"{self.timing.part}: ~{real:.0f} ms real  →  "
                    f"{shown / 1000:.2f} s on screen")
        self.pace_label.configure(text=short)
        self.relay_pace_label.configure(text=full)

    def _on_path_toggle(self) -> None:
        """Educational Mode: trace the live signal path across every view."""
        show = self.path_var.get()
        if show and self._trace is None:
            self.path_var.set(False)
            self._set_status("classify something first, then trace its path")
            return
        indices = self._trace.active_indices if (show and self._trace) else ()
        self.board.set_path(show, indices)
        self.graph.set_path(show, indices)
        if self._feature_mode:
            self.feature_leds.set_highlight(indices)
        if self._trace is not None:
            self.params.show(self._trace, self.network, indices)
            self.internals.render(self._trace, self.network.current_stage,
                                  self.network.bus.running, indices,
                                  population=self._population(self._trace))
        if show:
            self._set_status(
                "computation path: input → weight → contribution "
                "→ sum → threshold → output")
        else:
            self._set_status("path tracing off")

    # ------------------------------------------------------------------
    # The classification animation
    # ------------------------------------------------------------------

    def _reset_views(self) -> None:
        """Every view back to a machine at rest, the program kept."""
        self.network.reset()
        self._trace = None
        self.path_var.set(False)
        self.board.set_path(False)
        self.board.refresh()
        self.graph.reset()
        self.params.show(None)
        self.internals.show_placeholder()
        self.banner.reset()
        self.feature_leds.set_highlight(())

    def _discard_result(self) -> None:
        """The drawing changed under a verdict: the verdict no longer holds."""
        if self._trace is None or self._running:
            return
        self._reset_views()
        self.card.show_message("READY", "the input changed - CLASSIFY to run it")
        self._refresh_board_stats()

    def clear(self) -> None:
        """Abort any running animation and reset every panel."""
        self._cancel_pending()
        self.drawing.clear()
        self._pinned = None
        self._source = "blank"
        self._reset_views()
        self.feature_leds.set_bits(None)
        # Keep the zeroed coverage on the cells rather than blanking them: the
        # label must never change line count, or the window resizes under us.
        self.bitmap_view.set_bits(None, np.zeros(N_INPUTS))
        self._show_vector(np.zeros(N_INPUTS, dtype=int))
        self._extraction = None
        self.feature_grid.set_extraction(None)
        self.feature_leds.set_values(None)
        self.card.show_message("AWAITING INPUT", "draw on the canvas, then CLASSIFY")
        self._refresh_board_stats()
        self.sounds.play(SOUND_RELEASE)
        self._set_status("cleared")

    def classify(self) -> None:
        """Run one full classification, animated across the five stages."""
        if self._running:
            return
        bits = self._preview_bitmap()

        if not bits.any():
            self._set_status("canvas is blank - draw something first")

        trace = self.inference.trace(bits)
        self._trace = trace
        self._hw_reply = None

        # Reset the machine and present the new frame to the input rank.
        self._cancel_pending()
        self.network.reset()
        self.network.load_inputs(bits)
        if self._feature_mode:
            self.feature_leds.set_bits(bits)
            self.feature_leds.set_highlight(())
        self.path_var.set(False)
        self.board.set_path(False)
        self.graph.reset()
        self.graph.set_beat(False if self.clock_hz else None)
        self._refresh_live()
        self.card.show_computing(0, STAGE_NAMES[0])

        plan = self.network.build_plan(trace, timing=self.timing,
                                       speed=self.speed,
                                       clock_hz=self.clock_hz)
        self._plan = plan
        self._refresh_board_stats()

        # The same model, handed down through the abstraction levels. The
        # first four are instant in reality - they happened at build time -
        # so they are stepped quickly before the hardware takes over.
        self.banner.reset()
        self._walked = False
        for delay, key in ((0, "data"), (90, "torch"), (180, "quant"),
                           (270, "rtl"), (360, "fpga")):
            self._handles.append(
                self.after(delay, lambda k=key: self._light_pipeline(k)))
        self._handles.append(self.after(400, self._end_walk))
        self._running = True

        for event in plan:
            handle = self.after(event.time_ms, self._fire, event)
            self._handles.append(handle)
        self._handles.append(
            self.after(plan.total_ms + 40, self._finish))
        self._start_frames()

    def _refresh_live(self) -> None:
        """Bring every view of the running machine up to date."""
        trace = self._trace
        self.graph.sync(self.network, self.clock())
        self.params.show(trace, self.network)
        if trace is not None:
            self.internals.render(trace, self.network.current_stage,
                                  self.network.bus.running,
                                  population=self._population(trace))

    def _fire(self, event: RelayEvent) -> None:
        """Apply one scheduled hardware event and refresh the affected views."""
        self.network.apply(event)
        self.sounds.play(event.sound)
        # Energised count and coil power have to track the board as it closes,
        # not just its start and end states - every branch below repaints, so
        # this only stages the numbers for the repaint that is already coming.
        self._refresh_board_stats(redraw=False)
        self._set_status(f"stage {event.stage}/5  -  {event.detail}")

        # The board repaints only while its tab is on screen.
        if event.kind == "clock":
            self._pulse_beat()
            self.board.refresh()
        elif event.kind == "input_tap":
            if self._feature_mode:
                self.feature_leds.light(event.target)
            self.board.refresh()
        elif event.kind == "input_coil":
            self.board.flash_input(event.target)
        elif event.kind == "coil":
            self.board.flash_relay(event.target)
        elif event.kind == "threshold":
            self.board.flash_threshold()
        else:
            self.board.refresh()

        # Walk the storyboard in step with the hardware it describes. Until
        # the build-time walk is over only a new stage takes the highlight,
        # so a fast machine still shows the walk; after it, every event does,
        # so a clocked machine's early stages are not left behind on FPGA.
        if event.kind == "stage_begin" or self._walked:
            self._light_pipeline("out" if event.stage >= 5 else "relay")
        if event.kind == "stage_begin":
            self.card.show_computing(event.stage, STAGE_NAMES[event.stage])
        self._refresh_live()

    def _end_walk(self) -> None:
        """The build-time stages have been shown; the machine takes over."""
        self._walked = True
        stage = self.network.current_stage
        if stage:
            self._light_pipeline("out" if stage >= 5 else "relay")

    def _pulse_beat(self) -> None:
        """Flash the beat lamp - one blink per clock tick."""
        self.graph.set_beat(True)
        self.after(90, lambda: self.graph.set_beat(
            False if self.clock_hz else None))

    def _finish(self) -> None:
        """Settle the machine and announce the verdict."""
        self._running = False
        trace = self._trace
        if trace is None:
            return

        if self._feature_mode:
            self.feature_leds.light_all()
        self.board.refresh()
        self._refresh_live()
        self.card.show_result(trace, self._population(trace))
        self.banner.set_output(bool(trace.fired))
        self._light_pipeline("out")
        self._refresh_board_stats()
        self._mark_current(trace.inputs)
        pace = (self._plan.format_pace() if self._plan is not None
                else "done")
        self._set_status(
            f"{pace}  -  Σ = {trace.weighted_sum:+.3f}, "
            f"b = {trace.bias:+.3f}, z = {trace.logit:+.3f}, "
            f"σ = {trace.probability:.4f}  →  {trace.label}")

        self._run_on_hardware(trace)
        self._museum_advance()

    def _start_frames(self) -> None:
        """Start the particle loop, if it is not already running."""
        if self._frame_handle is None:
            self._frame_handle = self.after(FRAME_MS, self._frame)

    def _frame(self) -> None:
        """One frame of signal flow; the loop stops once nothing flows.

        Only a graph on screen is moved - a hidden one keeps its flow and
        picks it up where the clock has got to when its tab comes back.
        """
        self._frame_handle = None
        now = self.clock()
        flowing = False
        for graph in (self.graph, self.snake.graph, self.flappy.graph):
            if graph.winfo_ismapped():
                graph.animate(now)
            flowing |= graph.flowing
        if (flowing or self._running or self.snake.busy or self.flappy.busy
                or self.flappy.running):
            self._frame_handle = self.after(FRAME_MS, self._frame)

    def _run_on_hardware(self, trace) -> None:
        """Re-run the same frame on the board and compare the two answers.

        The board is the authority on what the *hardware* does; the model is
        the authority on what it *should* do. Showing both, accumulator
        included, is what turns the simulation into a twin rather than a
        picture of one.
        """
        if self.link is None or not self.link.is_open:
            return
        if self.program is not None:
            self._append_hardware_log(
                f'"{self.program}" not compared - the FPGA holds the ladder\'s '
                'neuron')
            return

        fixed = quantise(self.inference)
        expected_acc, expected_fired = fixed.classify(trace.inputs)
        try:
            reply = self.link.classify(trace.inputs)
        except LinkError as error:
            self._hw_reply = None
            self._append_hardware_log(f"round trip failed: {error}")
            self.card.set_hardware("FPGA: round trip failed - see the FPGA tab",
                                   Palette.RED)
            self._set_status(f"hardware: {error}")
            return

        self._hw_reply = reply
        match = (reply.is_zero == expected_fired
                 and reply.accumulator == expected_acc)

        bits = "".join(str(int(b)) for b in trace.inputs)
        self._append_hardware_log(
            f"{bits}  hw={int(reply.is_zero)} acc={reply.accumulator:+6d}"
            f"  model={int(expected_fired)} acc={expected_acc:+6d}"
            f"  {'ok' if match else 'MISMATCH'}")

        sim_label = '"0"' if trace.fired else 'NOT "0"'
        hw_label = '"0"' if reply.is_zero else 'NOT "0"'
        if match:
            self.card.set_hardware(
                f"FPGA:  SIM {sim_label}  =  HW {hw_label}   "
                f"acc {reply.accumulator:+d}", Palette.LED_ON)
        else:
            self.card.set_hardware(f"FPGA:  SIM {sim_label}  ≠  HW {hw_label}",
                                   Palette.RED)
        self._set_status(
            f"hardware: acc = {reply.accumulator:+d} "
            f"({reply.dequantised():+.4f}), model acc = {expected_acc:+d}"
            f"  →  {'match' if match else 'MISMATCH'}")

    def _cancel_pending(self) -> None:
        """Cancel every outstanding ``after`` callback."""
        for handle in self._handles:
            try:
                self.after_cancel(handle)
            except Exception:
                pass
        self._handles.clear()
        self._running = False

    # ------------------------------------------------------------------
    # Retraining from the GUI
    # ------------------------------------------------------------------

    def retrain(self) -> None:
        """Retrain the neuron and push the new constants into the hardware.

        Training is short (~1 s full-batch), so it runs on the main thread;
        the status bar is updated first so the pause is explained.
        """
        self._cancel_pending()
        if self.program is not None:
            self._retrain_program()
            return
        self._set_status("retraining the neuron ...")
        self.update_idletasks()

        try:
            model, report = NeuronTrainer().train()
        except Exception as error:                      # pragma: no cover
            messagebox.showerror("Retraining failed", str(error))
            self._set_status("retraining failed")
            return

        self.inference = NeuronInference(model)
        self.inference.adopt_report(report)
        self._ladder_inference = self.inference
        self.inference.save()
        self._checked.pop((None, MODE_PIXELS), None)
        self.select_program(None)
        self.card.show_message("RETRAINED", "classify again", Palette.AMBER)
        self._set_status(
            f"retrained: {report.epochs} epochs, loss {report.final_loss:.4f}, "
            f"all-512 accuracy {report.truth_table_accuracy * 100:.2f}%")

    def _retrain_program(self) -> None:
        """Retrain the programmed digit from the MNIST counts and reload it.

        The counts travel in the library file, so this needs no download.
        """
        digit = self.program
        self._set_status(f'retraining "{digit}" on MNIST ...')
        self.update_idletasks()
        self.library.retrain(digit)
        self.library.save()
        self._checked.pop((digit, self.inputs), None)
        self.select_program(digit)
        neuron = self.library[digit]
        self._set_status(
            f'retrained "{digit}": test {neuron.balanced * 100:.1f}% balanced, '
            f"pots {neuron.check.agree}/512, margin "
            f"{neuron.check.margin_steps} steps")

    # ------------------------------------------------------------------
    # Reprogramming
    # ------------------------------------------------------------------

    @staticmethod
    def _load_library(inputs: str) -> DigitLibrary | None:
        try:
            return DigitLibrary.load(inputs=inputs)
        except (OSError, ValueError, KeyError) as error:
            print(f"no {inputs} library: {error}")
            return None

    def _population(self, trace) -> tuple[int, np.ndarray] | None:
        """How MNIST's training images on this pattern divide by digit."""
        if self.library is None:
            return None
        return self.library.pattern_split(trace.inputs)

    def _style_program_buttons(self) -> None:
        # The digits are programs from the current mode's library: without
        # that file there is nothing to load, even if the other mode has one.
        digits_state = ["!disabled"] if self.library is not None else ["disabled"]
        for key, button in self.program_buttons.items():
            button.configure(style="ProgramOn.TButton" if key == self.program
                             else "Program.TButton")
            if key is not None:
                button.state(digits_state)
        for mode, button in self.input_buttons.items():
            button.configure(style="ProgramOn.TButton" if mode == self.inputs
                             else "Program.TButton")

    def select_program(self, digit: int | None) -> None:
        """Reprogram the neuron for *digit*, or restore the ladder (``None``).

        On the bench this is the ESP32 writing twelve wiper registers; here it
        swaps the weights under the same nineteen relays and redraws every
        view that shows them.
        """
        if digit is not None and self.library is None:
            return
        self._cancel_pending()
        if digit is not None and self.museum:
            self._stop_museum()
        if digit is None:
            self.inputs = MODE_PIXELS       # the ladder reads pixels
        self.program = digit
        if digit is None:
            self.inference, pots = self._ladder_inference, None
        else:
            neuron = self.library[digit]
            self.inference, pots = neuron.inference(), neuron.pots
        target = self.inference.target

        self.network.update_parameters(self.inference.weights, self.inference.bias)
        self.board.set_program(target, pots)
        self.banner.set_stages(PIPELINE_STAGES if pots is None
                               else program_stages(target, self.inputs))
        feat = self._feature_mode
        view = "9-feature" if feat else "3x3"
        self.title(f'Relay Neural Accelerator  -  {view} digit "{target}" detector'
                   + ("  (reprogrammed)" if pots is not None else ""))

        # The neuron the overview draws: names, weights, bias and what a
        # firing verdict means. Anything that loads nine named inputs and
        # twelve codes - another classifier, a game's move comparison - is
        # shown by the same calls.
        names = self.library.input_names if feat else PIXEL_NAMES
        if pots is None:
            caption = 'ladder  -  the hard-wired "0", learned weights'
        else:
            caption = (f'digit "{target}"  -  MNIST, '
                       f"{'9 features' if feat else '3x3 pixels'}, on the pots")
        self.graph.set_program(names, self.inference.weights, self.inference.bias,
                               glyphs=not feat, caption=caption,
                               question=f'is it a "{target}"?')
        self.params.set_program(
            names, self.inference.weights, self.inference.bias,
            'learned weights  -  ladder "0"' if pots is None
            else f'weights on the pots  -  digit "{target}"')
        self._refresh_beat()

        self._reset_views()
        self.card.show_message(
            f'PROGRAMMED FOR "{target}"' if pots is not None else 'LADDER "0"',
            "twelve wiper registers written - classify"
            if pots is not None else "the hard-wired detector - classify",
            Palette.AMBER)
        self._style_program_buttons()
        self._apply_input_mode()
        self._refresh_pace_label()
        self._refresh_hardware_tabs()
        self._refresh_learning_tab()
        self._refresh_verification()
        self._refresh_board_stats()
        self._mark_current(self._preview_bits())
        if pots is None:
            self._set_status("ladder: nineteen relays wired to detect a \"0\"")
        else:
            self._set_status(
                f'programmed for "{target}" on {self.inputs}: wrote registers '
                + " ".join(str(r) for r in pots.registers()))

    def _preview_bits(self) -> np.ndarray | None:
        """The nine bits on screen now, without redrawing anything."""
        if self._pinned is not None:
            return self._pinned
        if self._feature_mode:
            return None if self._extraction is None else self._extraction.bits
        return self.drawing.to_bitmap(self.threshold_var.get())[0]

    # ------------------------------------------------------------------

    def _on_close(self) -> None:
        self._cancel_pending()
        self._stop_museum()
        self._disconnect()
        self.destroy()

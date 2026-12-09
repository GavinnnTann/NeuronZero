"""
snake_view.py
=============

The Snake tab: the relay neuron playing Snake, one decision at a time.

This is the CYD's snake screen (``cyd/include/snake.h``, played here by its
Python twin in :mod:`snake`) with the neuron opened up. For every move the
game works out nine facts - SAFE, GAIN and TIDY for turning left, going
straight and turning right - and the neuron answers "does move *a* beat
move *b*?" with a program of +w on *a*'s facts, -w on *b*'s and an 8-step
tie-break. Each question runs through the same relay network and the same
animated graph as the digit detectors: the facts light the inputs, the
weights switch in, the sum settles, the comparator decides, and MATCH says
whether the challenger takes the move. Two questions pick the best of
three.

The network is simulated, as on the overview; its answer is compared with
the model's (``snake.model_beats``) on every question, as the CYD compares
the board's.
"""

from __future__ import annotations

import math
import random
import tkinter as tk
from tkinter import ttk

import numpy as np

import snake
from dashboard import NeuronGraphView, NeuronParamsView
from model import ForwardTrace
from relay import RelayNetwork
from visualizer import (
    MONO_PREFERENCE,
    SANS_PREFERENCE,
    Palette,
    pick_font,
    rounded_rect,
)

#: What each stage does to a question, for the status line.
STAGE_NAMES = {1: "facts latched", 2: "weights switched in", 3: "summing",
               4: "comparing", 5: "answer"}

#: The pace choices: label, relay slow-motion factor, and the pause after a
#: verdict and between moves, in milliseconds.
SNAKE_SPEEDS: tuple[tuple[str, float, int], ...] = (
    ("watch   100x", 100.0, 700),
    ("steady   30x", 30.0, 300),
    ("fast      5x", 5.0, 90),
    ("real time 1x", 1.0, 40),
)

MOVE_WORDS = ("left", "straight", "right")


def question_trace(weights: np.ndarray, bias: float, bits: np.ndarray,
                   target: str) -> ForwardTrace:
    """One question as the trace the relay network plays out.

    Everything is in pot steps. ``probability`` is only a readout - the
    comparator takes the sign - scaled so an 8-step margin reads as sure.
    """
    x = np.asarray(bits, dtype=int)
    terms = weights * x
    total = float(terms.sum())
    z = total + bias
    return ForwardTrace(inputs=x, weights=weights, contributions=terms,
                        running_sums=np.cumsum(terms), weighted_sum=total,
                        bias=bias, logit=z, sum_threshold=-bias,
                        probability=1.0 / (1.0 + math.exp(-z / 4.0)),
                        fired=z > 0, label=target if z > 0 else f"not {target}",
                        target=target)


class SnakeBoardView(tk.Canvas):
    """The 8 x 8 board as the CYD draws it, with the three candidate moves
    marked where the head would go: amber holds, cyan challenges, green is
    chosen, red cannot be taken."""

    CELL = 30

    def __init__(self, master: tk.Misc, **kwargs) -> None:
        size = snake.N * self.CELL
        super().__init__(master, width=size, height=size, bg=Palette.BG,
                         highlightthickness=1, highlightbackground=Palette.EDGE,
                         **kwargs)
        self.size = size
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)

    def _centre(self, c: tuple[int, int]) -> tuple[float, float]:
        return (c[0] + 0.5) * self.CELL, (c[1] + 0.5) * self.CELL

    def show(self, game: snake.Game, view: snake.View | None,
             roles: dict[int, str]) -> None:
        self.delete("all")
        cell = self.CELL
        for k in range(1, snake.N):
            self.create_line(k * cell, 0, k * cell, self.size, fill=Palette.PANEL)
            self.create_line(0, k * cell, self.size, k * cell, fill=Palette.PANEL)
        if not game.won and game.food != (-1, -1):
            x, y = self._centre(game.food)
            self.create_oval(x - 8, y - 8, x + 8, y + 8, fill=Palette.RED,
                             outline="")
        body = game.body
        for i in range(len(body) - 1, -1, -1):
            x0, y0 = body[i][0] * cell, body[i][1] * cell
            head = i == 0
            rounded_rect(self, x0 + 3, y0 + 3, x0 + cell - 3, y0 + cell - 3,
                         radius=7, fill=Palette.LED_ON if head else "#2a9d5c",
                         outline="")
        if view is not None and not game.over:
            head = body[0]
            for m in range(snake.MOVES):
                c = snake.ahead(head, snake.turn(game.dir, m))
                if snake.inside(c):
                    self._mark(c, m, view.alive[m], roles.get(m))
        if game.over:
            self._overlay(game)

    def _mark(self, c, m: int, alive: bool, role: str | None) -> None:
        x, y = self._centre(c)
        r = 9
        name = snake.MOVE_NAMES[m]
        if not alive:
            self.create_text(x, y, text="x", fill=Palette.RED,
                             font=(self.mono, 11, "bold"))
            return
        if role == "chosen":
            self.create_oval(x - r, y - r, x + r, y + r, fill=Palette.LED_ON,
                             outline=Palette.LED_ON_EDGE, width=2)
            self.create_text(x, y, text=name, fill=Palette.BG,
                             font=(self.mono, 9, "bold"))
            return
        colour = {"challenger": Palette.CYAN,
                  "holder": Palette.AMBER}.get(role, Palette.TEXT_FAINT)
        self.create_oval(x - r, y - r, x + r, y + r, fill=Palette.BG,
                         outline=colour, width=2 if role else 1,
                         dash=() if role else (2, 2))
        self.create_text(x, y, text=name, fill=colour if role else Palette.TEXT_DIM,
                         font=(self.mono, 9, "bold"))

    def _overlay(self, game: snake.Game) -> None:
        what = ("BOARD FULL" if game.won else "LOOPING" if game.stalled
                else "GAME OVER")
        colour = Palette.LED_ON if game.won else Palette.AMBER
        mid = self.size / 2
        rounded_rect(self, 24, mid - 36, self.size - 24, mid + 36, radius=8,
                     fill=Palette.PANEL, outline=colour, width=2)
        self.create_text(mid, mid - 14, text=what, fill=colour,
                         font=(self.sans, 14, "bold"))
        self.create_text(mid, mid + 12,
                         text=f"score {game.score} of {snake.CELLS - 3}",
                         fill=Palette.TEXT, font=(self.mono, 9))


class SnakeDecisionView(tk.Canvas):
    """This move: the nine facts as the 3x3 they reach the relays in, the
    knockout's questions and answers, and the move chosen."""

    def __init__(self, master: tk.Misc, *, width: int = 292, height: int = 246,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)

    def show(self, *, game: snake.Game, profile: snake.Profile,
             view: snake.View | None, holder: int | None,
             current: tuple[int, int] | None,
             asked: list[tuple[int, int, bool, bool]], chosen: int | None,
             agree: int, total: int, note: str) -> None:
        self.delete("all")
        hungry = game.hunger >= snake.HUNGRY
        self.create_text(8, 10, anchor="w", text=f"MOVE {game.moves + 1}",
                         fill=Palette.TEXT, font=(self.sans, 9, "bold"))
        self.create_text(self.w - 8, 10, anchor="e",
                         text=f"profile {profile.name}"
                              + ("  (hungry)" if hungry else ""),
                         fill=Palette.AMBER if hungry else Palette.TEXT_DIM,
                         font=(self.mono, 8))

        cols = (116, 176, 236)
        roles = {}
        if current is not None:
            roles = {current[0]: Palette.CYAN, current[1]: Palette.AMBER}
        elif chosen is not None:
            roles = {chosen: Palette.LED_ON}
        elif holder is not None:
            roles = {holder: Palette.AMBER}
        for m, x in enumerate(cols):
            alive = view is not None and view.alive[m]
            colour = roles.get(m, Palette.TEXT_DIM if alive else Palette.RED)
            self.create_text(x, 30, text=f"{snake.MOVE_NAMES[m]}  {MOVE_WORDS[m]}",
                             fill=colour, font=(self.mono, 7, "bold"))
            if m in roles:
                self.create_rectangle(x - 26, 38, x + 26, 118, outline=colour,
                                      width=2)
        for f, name in enumerate(snake.FACT_NAMES):
            y = 52 + f * 26
            self.create_text(8, y, anchor="w", text=name, fill=Palette.TEXT_DIM,
                             font=(self.mono, 8, "bold"))
            for m, x in enumerate(cols):
                if view is None:
                    fill, outline = Palette.PANEL_ALT, Palette.EDGE
                elif not view.alive[m]:
                    self.create_text(x, y, text="x", fill=Palette.RED_DIM,
                                     font=(self.mono, 10, "bold"))
                    continue
                else:
                    on = view.fact(f, m)
                    fill = Palette.CYAN if on else Palette.LED_OFF
                    outline = Palette.CYAN if on else Palette.EDGE
                self.create_rectangle(x - 20, y - 9, x + 20, y + 9, fill=fill,
                                      outline=outline)
                if view is not None:
                    self.create_text(x, y, text=f"P{snake.bit_of(f, m)}",
                                     fill=Palette.BG if view.fact(f, m)
                                     else Palette.TEXT_FAINT, font=(self.mono, 7))

        y = 134
        self.create_text(8, y, anchor="w", text="KNOCKOUT", fill=Palette.AMBER,
                         font=(self.sans, 8, "bold"))
        if holder is not None or asked:
            first = asked[0][1] if asked else holder
            self.create_text(80, y, anchor="w",
                             text=f"{snake.MOVE_NAMES[first]} holds first",
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        for k, (a, b, twin, model) in enumerate(asked):
            ty = y + 18 + k * 16
            A, B = snake.MOVE_NAMES[a], snake.MOVE_NAMES[b]
            winner = A if twin else B
            self.create_text(8, ty, anchor="w",
                             text=f"{A} v {B} ?   {winner} {'takes it' if twin else 'holds'}",
                             fill=Palette.TEXT, font=(self.mono, 8))
            self.create_text(self.w - 8, ty, anchor="e",
                             text="twin = model" if twin == model else "twin ≠ model",
                             fill=Palette.LED_ON if twin == model else Palette.RED,
                             font=(self.mono, 7))
        if current is not None:
            ty = y + 18 + len(asked) * 16
            self.create_text(8, ty, anchor="w",
                             text=f"{snake.MOVE_NAMES[current[0]]} v "
                                  f"{snake.MOVE_NAMES[current[1]]} ?   on the relays …",
                             fill=Palette.CYAN, font=(self.mono, 8))
        if note:
            self.create_text(8, y + 52, anchor="w", text=note,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))

        y = 204
        if chosen is not None:
            self.create_text(8, y, anchor="w",
                             text=f"MOVE  {snake.MOVE_NAMES[chosen]}  -  "
                                  f"{MOVE_WORDS[chosen]}",
                             fill=Palette.LED_ON, font=(self.sans, 11, "bold"))
        self.create_text(8, y + 26, anchor="w",
                         text=f"relay twin = model on {agree}/{total} questions"
                         if total else "relay twin vs model: no questions yet",
                         fill=(Palette.LED_ON if agree == total and total else
                               Palette.RED if total else Palette.TEXT_FAINT),
                         font=(self.mono, 7))


class SnakeTab(ttk.Frame):
    """The Snake tab: the game, the neuron deciding, and the program it runs.

    Owns its own :class:`~relay.RelayNetwork`, separate from the digit
    detector's, and schedules each question's propagation plan the way the
    app schedules a classification. The graph's particles run on the app's
    frame loop and clock.
    """

    def __init__(self, master: tk.Misc, app) -> None:
        super().__init__(master, style="Root.TFrame")
        self.app = app
        self.mono = pick_font(MONO_PREFERENCE, self)
        self.net = RelayNetwork(np.zeros(snake.FACTS * snake.MOVES), 0.0)
        self.game = snake.reset(random.getrandbits(32))
        self.best = 0
        self.profile = 0
        #: Playing on after this move; *busy* while a move is on the relays.
        self.running = False
        self.busy = False
        self._handles: list[str] = []
        self._trace: ForwardTrace | None = None
        self.view: snake.View | None = None
        self.prof = snake.PROFILES[0]
        self.holder: int | None = None
        self.challengers: list[int] = []
        self.current: tuple[int, int] | None = None
        self.asked: list[tuple[int, int, bool, bool]] = []
        self.chosen: int | None = None
        self.note = ""
        self.agree = self.total = 0
        self.speed_var = tk.StringVar(value=SNAKE_SPEEDS[1][0])
        self._build()
        self._preview()

    # -- layout -----------------------------------------------------------

    def _build(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self, style="Root.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        panel = ttk.LabelFrame(left, text="SNAKE  -  8 x 8, AS ON THE CYD",
                               padding=6)
        panel.pack(fill=tk.X)
        self.board = SnakeBoardView(panel)
        self.board.pack()
        self.score_label = ttk.Label(panel, text="", style="Faint.TLabel")
        self.score_label.pack(anchor="w", pady=(4, 0))

        buttons = ttk.Frame(panel)
        buttons.pack(fill=tk.X, pady=(4, 0))
        self.play_button = ttk.Button(buttons, text="▶  Play", width=8,
                                      style="Accent.TButton",
                                      command=self.toggle_play)
        self.play_button.pack(side=tk.LEFT)
        ttk.Button(buttons, text="Step", width=5,
                   command=self.step_once).pack(side=tk.LEFT, padx=(4, 0))
        # RESET, as the CYD's snake screen calls it: a new game.
        ttk.Button(buttons, text="Reset", width=6,
                   command=self.new_game).pack(side=tk.RIGHT)

        row = ttk.Frame(panel)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="profile", style="Faint.TLabel").pack(side=tk.LEFT)
        self.profile_buttons = []
        for k, profile in enumerate(snake.PROFILES):
            button = ttk.Button(row, text=profile.name, width=6,
                                style="Program.TButton",
                                command=lambda i=k: self.set_profile(i))
            button.pack(side=tk.LEFT, padx=(4, 0))
            self.profile_buttons.append(button)

        row = ttk.Frame(panel)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="pace", style="Faint.TLabel").pack(side=tk.LEFT)
        speed = ttk.Combobox(row, state="readonly", width=14, font=(self.mono, 8),
                             textvariable=self.speed_var,
                             values=[label for label, _s, _g in SNAKE_SPEEDS])
        speed.pack(side=tk.LEFT, padx=(6, 0))

        facts = ttk.LabelFrame(left, text="THE NINE INPUTS", padding=6)
        facts.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        ttk.Label(facts, style="Faint.TLabel", justify=tk.LEFT,
                  text="Per move - L, S, R - three facts:\n"
                       "SAFE  the head can still reach the tail\n"
                       "GAIN  it eats, or steps toward the food\n"
                       "TIDY  the free cells stay one region\n\n"
                       "A question loads +w on a's facts,\n"
                       "-w on b's, and 8 steps of tie-break\n"
                       "(straight > right > left).").pack(anchor="w")

        centre = ttk.LabelFrame(self, text="THE NEURON DECIDING  -  DOES MOVE "
                                "a BEAT MOVE b?", padding=(6, 4))
        centre.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        self.graph = NeuronGraphView(centre, width=632, height=516)
        self.graph.pack(fill=tk.BOTH, expand=True)

        right = ttk.Frame(self, style="Root.TFrame")
        right.grid(row=0, column=2, sticky="nsew")
        move = ttk.LabelFrame(right, text="THIS MOVE", padding=(4, 2))
        move.pack(fill=tk.X)
        self.decision = SnakeDecisionView(move)
        self.decision.pack()
        program = ttk.LabelFrame(right, text="THE PROGRAM ON THE POTS",
                                 padding=(4, 2))
        program.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.params = NeuronParamsView(program)
        self.params.pack()
        self._style_buttons()

    def _style_buttons(self) -> None:
        for k, button in enumerate(self.profile_buttons):
            button.configure(style="ProgramOn.TButton" if k == self.profile
                             else "Program.TButton")
        self.play_button.configure(text="❚❚ Pause" if self.running
                                   else "▶  Play")

    # -- controls ---------------------------------------------------------

    @property
    def _pace(self) -> tuple[float, int]:
        for label, speed, gap in SNAKE_SPEEDS:
            if label == self.speed_var.get():
                return speed, gap
        return SNAKE_SPEEDS[1][1:]

    def toggle_play(self) -> None:
        if self.running:
            self.pause()
            return
        if self.game.over:
            self.new_game()
        self.running = True
        self._style_buttons()
        if not self.busy:
            self._begin_move()

    def pause(self) -> None:
        """Stop after the move on the relays; it finishes first."""
        self.running = False
        self._style_buttons()

    def step_once(self) -> None:
        if self.busy:
            return
        if self.game.over:
            self.new_game()
        self.running = False
        self._style_buttons()
        self._begin_move()

    def new_game(self) -> None:
        self._cancel()
        self.running = self.busy = False
        self.game = snake.reset(random.getrandbits(32))
        self.agree = self.total = 0
        self._style_buttons()
        self._preview()

    def set_profile(self, index: int) -> None:
        self.profile = index
        self._style_buttons()
        if not self.busy:
            self._preview()

    # -- one move ---------------------------------------------------------

    def _after(self, ms: float, fn) -> None:
        self._handles.append(self.after(max(int(ms), 0), fn))

    def _cancel(self) -> None:
        for handle in self._handles:
            try:
                self.after_cancel(handle)
            except Exception:
                pass
        self._handles.clear()

    def _preview(self) -> None:
        """The next move's facts, waiting at the inputs of its first question."""
        g = self.game
        self.view = None if g.over else snake.look(g)
        self.prof = snake.profile_for(g, self.profile)
        self.current, self.asked, self.chosen, self.note = None, [], None, ""
        order = ([m for m in snake.ORDER if self.view.alive[m]]
                 if self.view is not None else [])
        self.holder = order[0] if order else None
        if len(order) > 1:
            self._load_question(order[1], order[0])
            self.graph.show_preview(self.view.bit_list())
            self.current = None
        self._refresh()

    # The steps of one move. The live tab runs them on Tk timers (below);
    # record_demo.py runs the same steps on its virtual clock.

    def setup_move(self) -> bool:
        """Look at the board and line up the knockout; False once the game
        is over, including a snake boxed in with no move that survives."""
        g = self.game
        if g.over:
            return False
        self.view = snake.look(g)
        self.prof = snake.profile_for(g, self.profile)
        order = [m for m in snake.ORDER if self.view.alive[m]]
        self.asked, self.current, self.chosen, self.note = [], None, None, ""
        if not order:
            g.over = True
            return False
        self.holder, self.challengers = order[0], order[1:]
        if not self.challengers:
            self.note = "one way out - nothing to ask"
        self._refresh()
        return True

    def pose(self) -> tuple[int, int, ForwardTrace]:
        """Load the next question onto the pots: the challenger against the
        move holding."""
        a, b = self.challengers.pop(0), self.holder
        trace = self._trace = self._load_question(a, b)
        self.graph.sync(self.net, self.app.clock())
        self.params.show(trace, self.net)
        self._refresh()
        return a, b, trace

    def apply_event(self, event) -> None:
        """One relay event of the question on the machine."""
        self.net.apply(event)
        self.graph.sync(self.net, self.app.clock())
        self.params.show(self._trace, self.net)

    def take_answer(self, a: int, b: int) -> None:
        """The relays have answered: compare with the model, and keep the
        winner holding."""
        twin = bool(self.net.verdict.fired)
        model = snake.model_beats(self.prof, self.view.bits, a, b)
        self.total += 1
        self.agree += twin == model
        self.asked.append((a, b, twin, model))
        if twin:
            self.holder = a
        self.current = None
        self._refresh()

    def choose(self) -> None:
        """The move left holding is the move."""
        self.chosen = self.holder
        self._refresh()
        self.app._set_status(
            f"snake: move {self.game.moves + 1} - "
            f"{MOVE_WORDS[self.chosen]} ({len(self.asked)} question"
            f"{'' if len(self.asked) == 1 else 's'})")

    def commit(self) -> None:
        """Make the move on the board."""
        g = self.game
        snake.step(g, snake.turn(g.dir, self.chosen))
        self.best = max(self.best, g.score)
        self._refresh()

    # -- ... and on Tk timers -------------------------------------------

    def _begin_move(self) -> None:
        if not self.setup_move():
            self._game_over()
            return
        self.busy = True
        if self.challengers:
            self._ask_next()
        else:
            self._after(self._pace[1], self._decide)

    def _load_question(self, a: int, b: int) -> ForwardTrace:
        """Put "does a beat b?" on the pots and the nine facts on the inputs."""
        codes = snake.pair_program(self.prof, a, b)
        weights = np.array([c - 128 for c in codes[:9]], dtype=float)
        bias = float(8 * (codes[9] - 128) + 2 * (codes[10] - 128)
                     + (codes[11] - 128))
        bits = np.array(self.view.bit_list())
        A, B = snake.MOVE_NAMES[a], snake.MOVE_NAMES[b]
        trace = question_trace(weights, bias, bits, f"{A} beats {B}")
        self.net.update_parameters(weights, bias)
        self.net.load_inputs(bits)
        tie = "+8" if bias > 0 else "-8"
        self.graph.set_program(
            snake.INPUT_NAMES, weights, bias, glyphs=False,
            caption=f"{self.prof.name}  -  +w on {A}'s facts, -w on {B}'s, "
                    f"tie-break {tie} steps",
            question=f"does {A} beat {B}?", fmt="{:+.0f}",
            labels=(f"{A} BEATS {B}", f"{B} HOLDS"), no_colour=Palette.AMBER)
        self.params.set_program(snake.INPUT_NAMES, weights, bias,
                                f"{self.prof.name}:  does {A} beat {B}?  "
                                "(pot steps)", fmt="{:+.0f}")
        self.current = (a, b)
        return trace

    def _ask_next(self) -> None:
        a, b, trace = self.pose()
        speed, gap = self._pace
        plan = self.net.build_plan(trace, timing=self.app.timing, speed=speed)
        for event in plan:
            self._after(event.time_ms, lambda e=event: self._fire(e))
        self._after(plan.total_ms + gap, lambda: self._answered(a, b))
        self.app._start_frames()

    def _fire(self, event) -> None:
        self.apply_event(event)
        if self.winfo_ismapped():
            self.app.sounds.play(event.sound)
        if event.kind == "stage_begin" and self.current is not None:
            A, B = (snake.MOVE_NAMES[m] for m in self.current)
            self.app._set_status(f"snake: does {A} beat {B}?  -  stage "
                                 f"{event.stage}/5, {STAGE_NAMES[event.stage]}")

    def _answered(self, a: int, b: int) -> None:
        self.take_answer(a, b)
        self._after(self._pace[1] // 2,
                    self._ask_next if self.challengers else self._decide)

    def _decide(self) -> None:
        self.choose()
        self._after(self._pace[1], self._move)

    def _move(self) -> None:
        self.commit()
        self.busy = False
        if self.game.over:
            self._game_over()
        elif self.running:
            self._after(self._pace[1] // 2, self._begin_move)

    def _game_over(self) -> None:
        self.running = self.busy = False
        self._style_buttons()
        g = self.game
        self.best = max(self.best, g.score)
        self._refresh()
        what = ("filled the board" if g.won else "stopped looping" if g.stalled
                else "boxed in")
        self.app._set_status(f"snake: {what} - score {g.score} in {g.moves} "
                             f"moves; relay twin = model on "
                             f"{self.agree}/{self.total} questions")

    # -- drawing ----------------------------------------------------------

    def _refresh(self) -> None:
        g = self.game
        roles: dict[int, str] = {}
        if self.chosen is not None:
            roles = {self.chosen: "chosen"}
        elif self.current is not None:
            roles = {self.current[0]: "challenger", self.current[1]: "holder"}
        elif self.holder is not None:
            roles = {self.holder: "holder"}
        self.board.show(g, self.view, roles)
        self.decision.show(game=g, profile=self.prof, view=self.view,
                           holder=self.holder, current=self.current,
                           asked=self.asked, chosen=self.chosen,
                           agree=self.agree, total=self.total, note=self.note)
        self.score_label.configure(
            text=f"score {g.score}   best {self.best}   moves {g.moves}   "
                 f"{'HUNGRY' if g.hunger >= snake.HUNGRY else 'hunger'} "
                 f"{g.hunger}")

"""
flappy_view.py
==============

The Flappy tab: the relay neuron playing Flappy Bird, one frame at a time.

This is the CYD's Flappy screen (``cyd/include/flappy.h``, played here by
its Python twin in :mod:`flappy`) with the neuron opened up. Every frame the
game measures nine facts - how far below the gap the bird is (five depths),
whether it is sinking, whether a flap or a fall would hit the pipe, whether
the pipe is close - and the trained program on the pots answers the only
question a single neuron is: ``w.x + b > 0``, flap or wait.

As on the CYD, the facts go to the relays only when they change; the relays
hold them, so otherwise MATCH is already the answer. So the graph lights up
- inputs, weights, the sum, the comparator - exactly when the bird's
situation changes, and holds its answer in between. Each answer is compared
with the model's, as the CYD compares the board's.
"""

from __future__ import annotations

import random
import tkinter as tk
from tkinter import ttk

import numpy as np

import flappy
from dashboard import NeuronGraphView, NeuronParamsView
from relay import RelayNetwork
from snake_view import question_trace
from visualizer import (
    MONO_PREFERENCE,
    SANS_PREFERENCE,
    Palette,
    pick_font,
    rounded_rect,
)

#: Pace choices: label, relay slow-motion factor (None: the relays answer
#: at once), and milliseconds between frames.
FLAPPY_SPEEDS: tuple[tuple[str, float | None, int], ...] = (
    ("watch   30x", 30.0, 60),
    ("steady   6x", 6.0, 40),
    ("real time", None, 50),
)

STAGE_NAMES = {1: "facts latched", 2: "weights switched in", 3: "summing",
               4: "comparing", 5: "answer"}


class FlappyField(tk.Canvas):
    """The 240 x 240 field as the CYD draws it: sky, pipes, floor, bird."""

    def __init__(self, master: tk.Misc, **kwargs) -> None:
        super().__init__(master, width=flappy.W, height=240, bg=Palette.BG,
                         highlightthickness=1, highlightbackground=Palette.EDGE,
                         **kwargs)
        self.sans = pick_font(SANS_PREFERENCE, master)
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.create_rectangle(0, flappy.H, flappy.W, 240, fill="#4a4400",
                              outline="")

    def show(self, g: flappy.Game, flap: bool | None) -> None:
        self.delete("dyn")
        top_lip, lip = "#1c8a44", "#1f6b3e"
        for p in g.pipes:
            if p.x >= flappy.W or p.x + flappy.PIPE_W <= 0:
                continue
            top = p.gap - flappy.GAP // 2
            bottom = p.gap + flappy.GAP // 2
            x0, x1 = p.x, p.x + flappy.PIPE_W
            self.create_rectangle(x0, 0, x1, top, fill=top_lip, outline=lip,
                                  tags="dyn")
            self.create_rectangle(x0, bottom, x1, flappy.H, fill=top_lip,
                                  outline=lip, tags="dyn")
            self.create_rectangle(x0 - 2, top - 6, x1 + 2, top, fill=lip,
                                  outline="", tags="dyn")
            self.create_rectangle(x0 - 2, bottom, x1 + 2, bottom + 6, fill=lip,
                                  outline="", tags="dyn")
        y = g.y / flappy.Q
        r = flappy.BIRD_R
        colour = Palette.RED if g.over and not g.won else Palette.AMBER
        self.create_oval(flappy.BIRD_X - r, y - r, flappy.BIRD_X + r, y + r,
                         fill=colour, outline=Palette.AMBER_EDGE, tags="dyn")
        self.create_oval(flappy.BIRD_X + 2, y - 3, flappy.BIRD_X + 4, y - 1,
                         fill=Palette.BG, outline="", tags="dyn")
        if flap:
            self.create_text(flappy.BIRD_X - r - 4, y, anchor="e", text="flap",
                             fill=Palette.LED_ON, font=(self.mono, 7, "bold"),
                             tags="dyn")
        self.create_text(8, 10, anchor="w", text=str(g.score),
                         fill=Palette.TEXT, font=(self.sans, 14, "bold"),
                         tags="dyn")
        if g.over:
            what = "250 PIPES!" if g.won else "GAME OVER"
            colour = Palette.LED_ON if g.won else Palette.AMBER
            mid = flappy.W / 2
            rounded_rect(self, 24, 84, flappy.W - 24, 148, radius=8,
                         fill=Palette.PANEL, outline=colour, width=2, tags="dyn")
            self.create_text(mid, 104, text=what, fill=colour,
                             font=(self.sans, 14, "bold"), tags="dyn")
            self.create_text(mid, 128, text=f"score {g.score}  -  "
                             f"{g.flaps} flaps", fill=Palette.TEXT,
                             font=(self.mono, 9), tags="dyn")


class FlappyFrameView(tk.Canvas):
    """This frame: the nine facts as the 3x3 they reach the relays in, the
    node and the decision, and how the relays have agreed with the model."""

    def __init__(self, master: tk.Misc, *, width: int = 292, height: int = 246,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)

    def show(self, *, game: flappy.Game, profile: str, bits: int, z: int | None,
             flap: bool | None, pending: bool, agree: int, total: int,
             best: int, you: bool) -> None:
        self.delete("all")
        self.create_text(8, 10, anchor="w", text=f"FRAME {game.frames + 1}",
                         fill=Palette.TEXT, font=(self.sans, 9, "bold"))
        self.create_text(self.w - 8, 10, anchor="e",
                         text="you fly" if you else f"profile {profile}",
                         fill=Palette.TEXT_DIM, font=(self.mono, 8))
        for i, name in enumerate(flappy.INPUT_NAMES):
            r, c = divmod(i, 3)
            x0, y0 = 8 + c * 94, 26 + r * 26
            on = bits >> i & 1
            self.create_rectangle(x0, y0, x0 + 88, y0 + 20,
                                  fill=Palette.CYAN if on else Palette.LED_OFF,
                                  outline=Palette.CYAN if on else Palette.EDGE)
            self.create_text(x0 + 44, y0 + 10, text=name,
                             fill=Palette.BG if on else Palette.TEXT_FAINT,
                             font=(self.mono, 8, "bold" if on else "normal"))
        y = 118
        if pending:
            self.create_text(8, y, anchor="w", text="on the relays …",
                             fill=Palette.CYAN, font=(self.sans, 11, "bold"))
        elif flap is not None:
            self.create_text(8, y, anchor="w", text="FLAP" if flap else "WAIT",
                             fill=Palette.LED_ON if flap else Palette.AMBER,
                             font=(self.sans, 16, "bold"))
        if z is not None:
            self.create_text(self.w - 8, y, anchor="e",
                             text=f"node z = {z:+d} steps",
                             fill=Palette.TEXT_DIM, font=(self.mono, 8))
        self.create_text(8, y + 26, anchor="w",
                         text="MATCH lit is a flap; nothing lit is a wait",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        stats = (f"score {game.score}   best {best}   flaps {game.flaps}"
                 f"   {game.frames} frames")
        self.create_text(8, y + 50, anchor="w", text=stats, fill=Palette.TEXT,
                         font=(self.mono, 8))
        self.create_text(8, y + 70, anchor="w",
                         text=(f"relay twin = model on {agree}/{total} frames"
                               if total else "relay twin vs model: no frames yet"),
                         fill=(Palette.LED_ON if total and agree == total else
                               Palette.RED if total else Palette.TEXT_FAINT),
                         font=(self.mono, 7))
        self.create_text(8, y + 90, anchor="w",
                         text="the relays re-run only when the facts change",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))


class FlappyTab(ttk.Frame):
    """The Flappy tab: the game, the neuron flapping, and its program.

    Owns its own :class:`~relay.RelayNetwork`, loaded with the profile's
    program, and runs a frame loop on Tk timers. The graph's particles run
    on the app's frame loop and clock. A frame is :meth:`present`, then the
    relays (:meth:`run_at_once`, or :meth:`show_running` and
    :meth:`apply_event` in slow motion), :meth:`take_answer` and
    :meth:`decide`; the demo recorder drives the same steps on its own clock.

    Its buttons do not take the keyboard focus, so the space bar is always a
    flap rather than a press of whichever button was clicked last.
    """

    def __init__(self, master: tk.Misc, app) -> None:
        super().__init__(master, style="Root.TFrame")
        self.app = app
        self.mono = pick_font(MONO_PREFERENCE, self)
        self.programs = flappy.load_programs()
        self.profile = 0                  # the program on the pots
        self._profile_next = 0            # the one asked for, loaded between frames
        self.net = RelayNetwork(np.zeros(9), 0.0)
        self.game = flappy.reset(random.getrandbits(32))
        self.best = 0
        self.running = False
        self.busy = False                 # a decision is on the relays
        self.you = False
        self._you_flap = False
        self._handles: set[str] = set()   # Tk timers not yet fired
        self._next: str | None = None     # the frame queued after the last
        self.presented: int | None = None  # what the input relays hold
        self.answer: bool | None = None    # MATCH, as last settled
        self.agree = self.total = 0
        self.speed_var = tk.StringVar(value=FLAPPY_SPEEDS[1][0])
        self._build()
        self._load_program()
        self._refresh()

    # -- layout -----------------------------------------------------------

    def _build(self) -> None:
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)

        left = ttk.Frame(self, style="Root.TFrame")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        panel = ttk.LabelFrame(left, text="FLAPPY BIRD  -  AS ON THE CYD",
                               padding=6)
        panel.pack(fill=tk.X)
        self.field = FlappyField(panel)
        self.field.pack()
        self.field.bind("<Button-1>", lambda _e: self.tap())

        buttons = ttk.Frame(panel)
        buttons.pack(fill=tk.X, pady=(6, 0))
        self.play_button = ttk.Button(buttons, text="▶  Play", width=8,
                                      style="Accent.TButton", takefocus=False,
                                      command=self.toggle_play)
        self.play_button.pack(side=tk.LEFT)
        ttk.Button(buttons, text="Step", width=5, takefocus=False,
                   command=self.step_once).pack(side=tk.LEFT, padx=(4, 0))
        ttk.Button(buttons, text="Reset", width=6, takefocus=False,
                   command=self.new_game).pack(side=tk.RIGHT)

        row = ttk.Frame(panel)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="profile", style="Faint.TLabel").pack(side=tk.LEFT)
        self.profile_buttons = []
        for k, program in enumerate(self.programs):
            button = ttk.Button(row, text=program.profile, width=6,
                                style="Program.TButton", takefocus=False,
                                command=lambda i=k: self.set_profile(i))
            button.pack(side=tk.LEFT, padx=(4, 0))
            self.profile_buttons.append(button)

        row = ttk.Frame(panel)
        row.pack(fill=tk.X, pady=(6, 0))
        ttk.Label(row, text="pace", style="Faint.TLabel").pack(side=tk.LEFT)
        ttk.Combobox(row, state="readonly", width=12, font=(self.mono, 8),
                     textvariable=self.speed_var, takefocus=False,
                     values=[label for label, _s, _g in FLAPPY_SPEEDS]).pack(
                         side=tk.LEFT, padx=(6, 8))
        self.you_button = ttk.Button(row, text="AI flies", width=8,
                                     style="Program.TButton", takefocus=False,
                                     command=self.toggle_you)
        self.you_button.pack(side=tk.RIGHT)

        notes = ttk.LabelFrame(left, text="THE NINE INPUTS", padding=6)
        notes.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        ttk.Label(notes, style="Faint.TLabel", justify=tk.LEFT,
                  text="LOW n: more than n px below the gap's\n"
                       "centre - a thermometer, -8 to 28 px\n"
                       "SINKING: falling faster than 2 px/frame\n"
                       "HIT TOP / BOT: a flap / a fall would\n"
                       "pass a lip within 4 frames\n"
                       "CLOSE: the pipe within 40 px").pack(anchor="w")

        centre = ttk.LabelFrame(self, text="THE NEURON DECIDING  -  FLAP, OR "
                                "WAIT?", padding=(6, 4))
        centre.grid(row=0, column=1, sticky="nsew", padx=(0, 6))
        self.graph = NeuronGraphView(centre, width=632, height=516)
        self.graph.pack(fill=tk.BOTH, expand=True)

        right = ttk.Frame(self, style="Root.TFrame")
        right.grid(row=0, column=2, sticky="nsew")
        frame = ttk.LabelFrame(right, text="THIS FRAME", padding=(4, 2))
        frame.pack(fill=tk.X)
        self.frame_view = FlappyFrameView(frame)
        self.frame_view.pack()
        program = ttk.LabelFrame(right, text="THE PROGRAM ON THE POTS",
                                 padding=(4, 2))
        program.pack(fill=tk.BOTH, expand=True, pady=(6, 0))
        self.params = NeuronParamsView(program)
        self.params.pack()
        self._style_buttons()

    def _style_buttons(self) -> None:
        for k, button in enumerate(self.profile_buttons):
            button.configure(style="ProgramOn.TButton" if k == self._profile_next
                             else "Program.TButton")
        self.play_button.configure(text="❚❚ Pause" if self.running
                                   else "▶  Play")
        self.you_button.configure(text="you fly" if self.you else "AI flies",
                                  style="ProgramOn.TButton" if self.you
                                  else "Program.TButton")

    # -- controls ---------------------------------------------------------

    @property
    def program(self) -> flappy.Program:
        return self.programs[self.profile]

    @property
    def _pace(self) -> tuple[float | None, int]:
        for label, speed, gap in FLAPPY_SPEEDS:
            if label == self.speed_var.get():
                return speed, gap
        return FLAPPY_SPEEDS[1][1:]

    def toggle_play(self) -> None:
        if self.running:
            self.pause()
            return
        if self.game.over:
            self.new_game()
        self.running = True
        self._style_buttons()
        if not self.busy:
            self._frame()

    def pause(self) -> None:
        """Stop after the frame on the relays; it finishes first."""
        self.running = False
        self._cancel_next()
        self._style_buttons()

    def step_once(self) -> None:
        if self.busy:
            return
        if self.game.over:
            self.new_game()
        self.running = False
        self._cancel_next()
        self._style_buttons()
        self._frame()

    def new_game(self, game: flappy.Game | None = None) -> None:
        """A new game - or *game* as it stands - with nothing on the relays."""
        self._cancel()
        self.running = self.busy = False
        self._switch_profile()
        self.game = game if game is not None else flappy.reset(
            random.getrandbits(32))
        self.agree = self.total = 0
        self.presented = None
        self.answer = None
        self.net.reset()
        self.graph.reset()
        self._style_buttons()
        self._refresh()

    def set_profile(self, index: int) -> None:
        """Load a profile's program - once the frame on the relays has
        settled, if one is, so its answer is scored against the program that
        gave it."""
        self._profile_next = index
        self._style_buttons()
        if not self.busy:
            self._switch_profile()
            self._refresh()

    def _switch_profile(self) -> None:
        if self._profile_next != self.profile:
            self.profile = self._profile_next
            self._load_program()

    def toggle_you(self) -> None:
        self.you = not self.you
        self._style_buttons()
        self._refresh()

    def tap(self) -> None:
        """YOU: a click on the field, or the space bar, is a flap."""
        if self.you:
            self._you_flap = True

    # -- one frame ----------------------------------------------------------

    def _after(self, ms: float, fn) -> str:
        """A Tk timer, forgotten once it has fired."""
        def fire() -> None:
            self._handles.discard(handle)
            fn()
        handle = self.after(max(int(ms), 0), fire)
        self._handles.add(handle)
        return handle

    def _cancel(self) -> None:
        for handle in self._handles:
            try:
                self.after_cancel(handle)
            except Exception:
                pass
        self._handles.clear()
        self._next = None

    def _cancel_next(self) -> None:
        """Drop the frame queued after the last, so that Play or Step starts
        the only frame loop."""
        if self._next in self._handles:
            self.after_cancel(self._next)
            self._handles.discard(self._next)
        self._next = None

    def _load_program(self) -> None:
        """Twelve codes on the pots: the graph and the panel show them."""
        p = self.program
        weights = np.array(p.codes, dtype=float)
        self.net.update_parameters(weights, float(p.bias))
        self.graph.set_program(
            flappy.INPUT_NAMES, weights, float(p.bias), glyphs=False,
            caption=f"{p.profile}  -  the nine facts, and the trained program "
                    "on the pots",
            question="flap?", fmt="{:+.0f}", labels=("FLAP", "WAIT"),
            no_colour=Palette.AMBER)
        self.params.set_program(flappy.INPUT_NAMES, weights, float(p.bias),
                                f"{p.profile}:  flap when w.x + b > 0  "
                                "(pot steps)", fmt="{:+.0f}")
        self.presented = None

    def _trace(self, bits: int):
        p = self.program
        return question_trace(np.array(p.codes, dtype=float), float(p.bias),
                              np.array(flappy.bit_list(bits)), "flap")

    def _frame(self) -> None:
        """One frame: the facts, the relays if they changed, the answer."""
        self._next = None
        if self.game.over:
            self._game_over()
            return
        bits, trace = self.present()
        if trace is None:
            self.decide(bits)
            return
        self.busy = True
        speed, _gap = self._pace
        if speed is None:
            self.run_at_once(trace)
            self._settled(bits, self.app.clock())
            return
        self.show_running(self.app.clock())
        plan = self.net.build_plan(trace, timing=self.app.timing, speed=speed)
        for event in plan:
            self._after(event.time_ms, lambda e=event: self.apply_event(e))
        self._after(plan.total_ms, lambda: self._settled(bits, self.app.clock()))
        self.app._start_frames()

    def _settled(self, bits: int, now: float) -> None:
        self.take_answer(now)
        self.app._start_frames()
        self.decide(bits)

    def present(self) -> tuple[int, object | None]:
        """Measure this frame's facts. If the neuron is flying and they have
        changed, they go to the input relays: returns them and the trace to
        run. Otherwise the trace is None - MATCH already holds the answer."""
        bits = flappy.sense(self.game)
        if self.you or bits == self.presented:
            return bits, None
        self.presented = bits
        trace = self._trace_now = self._trace(bits)
        self.net.reset()
        self.net.load_inputs(trace.inputs)
        return bits, trace

    def run_at_once(self, trace) -> None:
        """Real time: the relays settle at once."""
        for event in self.net.build_plan(trace, timing=self.app.timing,
                                         speed=1.0):
            self.net.apply(event)
        self.app._set_status(f"flappy: frame {self.game.frames + 1} - real "
                             "time, the relays re-ran on new facts")

    def show_running(self, now: float) -> None:
        """Slow motion: the graph from the start of the run."""
        self.graph.reset()
        self.graph.sync(self.net, now)
        self.params.show(self._trace_now, self.net)
        self._refresh(pending=True)

    def apply_event(self, event) -> None:
        """One relay event of the run on the machine."""
        self.net.apply(event)
        if self.winfo_ismapped():
            self.app.sounds.play(event.sound)
        self.graph.sync(self.net, self.app.clock())
        self.params.show(self._trace_now, self.net)
        if event.kind == "stage_begin":
            self.app._set_status(f"flappy: frame {self.game.frames + 1} - "
                                 f"stage {event.stage}/5, "
                                 f"{STAGE_NAMES[event.stage]}")

    def take_answer(self, now: float) -> None:
        """The relays have settled: MATCH lit is a flap."""
        self.graph.sync(self.net, now)
        self.params.show(self._trace_now, self.net)
        self.answer = bool(self.net.output_lamp.lit)

    def decide(self, bits: int) -> None:
        """Flap or wait on the relays' answer, or yours, and move the game
        on; then load a profile asked for during the frame."""
        if self.you:
            flap = self._you_flap
            self._you_flap = False
        else:
            flap = bool(self.answer)
            self.total += 1
            self.agree += flap == self.program.flaps(bits)
        flappy.step(self.game, flap)
        self.best = max(self.best, self.game.score)
        self.busy = False
        self._switch_profile()
        self._refresh(flap=flap)
        if self.game.over:
            self._game_over()
        elif self.running:
            self._next = self._after(self._pace[1], self._frame)

    def _game_over(self) -> None:
        self.running = self.busy = False
        self._style_buttons()
        self._refresh()
        g = self.game
        self.app._set_status(
            f"flappy: {'250 pipes' if g.won else 'game over'} - score "
            f"{g.score} in {g.frames} frames, {g.flaps} flaps; relay twin = "
            f"model on {self.agree}/{self.total} frames")

    # -- drawing ----------------------------------------------------------

    def _refresh(self, *, flap: bool | None = None, pending: bool = False) -> None:
        g = self.game
        # What the input relays hold - or, with nothing there or you flying,
        # the facts as they stand - and the node the program makes of them.
        held = self.presented is not None and not self.you
        bits = self.presented if held else flappy.sense(g)
        if self.presented is None and not self.busy:
            self.graph.show_preview(flappy.bit_list(bits))   # waiting to run
        self.field.show(g, flap)
        self.frame_view.show(
            game=g, profile=self.program.profile, bits=bits,
            z=self.program.node(bits),
            flap=None if pending else (self.answer if flap is None else flap),
            pending=pending, agree=self.agree, total=self.total,
            best=self.best, you=self.you)

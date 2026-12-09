"""
viewer.py
=========

Watch the relay CNN think. Draw a digit with the mouse (or take one from
MNIST) and press SCAN: the ink grid, then every layer's maps lighting as
the 3x3 window sweeps them, a pass a kernel; the dense layers' neurons, one
question each, with the nine bits each one reads; then the bar rising
through the ten digits until one is left.

With --port the questions go to the relay board through the CYD's host
link (board.py) and the picture follows the board's own answers as they
come back, at the board's own pace. Without it, net.py answers as the
board should, paced at the board's measured speed - sped up as you like.
--replay plays a trace saved by ``board.py --trace``.

Usage::

    python cnn/viewer.py NAME                 # the model as the board
    python cnn/viewer.py NAME --port COM6     # the relay board, through the CYD
    python cnn/viewer.py NAME --port sim      # the measured board, simulated (sim.py)
    python cnn/viewer.py NAME --replay FILE   # a saved run

Keys: Enter scans, Esc clears, S takes an MNIST test digit.
"""

from __future__ import annotations

import argparse
import queue
import sys
import threading
import time
import tkinter as tk
from collections import deque
from pathlib import Path

import numpy as np

import data
import net as relay
from data import digits, features

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"

# Blue -> green -> yellow: viridis, deeper layers further along it.
VIRIDIS = ["#440154", "#482878", "#3e4989", "#31688e", "#26828e",
           "#1f9e89", "#35b779", "#6ece58", "#b5de2b", "#fde725"]
BG, PANEL, OFF, EDGE = "#0b0f24", "#121836", "#1a2348", "#2a3566"
TEXT, DIM, YELLOW = "#e6ecf5", "#8a96b8", "#fde725"
FONT = "Segoe UI"
SPEEDS = {"x1 (board)": 1, "x2": 2, "x4": 4, "x8": 8, "x16": 16, "x64": 64, "instant": 0}
FLASH_S = 0.12


def viridis(t: float) -> str:
    t = min(max(t, 0.0), 1.0) * (len(VIRIDIS) - 1)
    i = min(int(t), len(VIRIDIS) - 2)
    a, b = VIRIDIS[i], VIRIDIS[i + 1]
    f = t - i
    rgb = [round(int(a[k:k + 2], 16) * (1 - f) + int(b[k:k + 2], 16) * f) for k in (1, 3, 5)]
    return "#" + "".join(f"{v:02x}" for v in rgb)


def work_area(root: tk.Tk) -> tuple[int, int]:
    """The desktop's usable width and height, without the taskbar."""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            return rect.right - rect.left, rect.bottom - rect.top
    except Exception:
        pass
    return root.winfo_screenwidth(), root.winfo_screenheight() - 64


class Stopped(Exception):
    pass


class Viewer:
    def __init__(self, root: tk.Tk, rn: relay.Net, board=None, replay: Path | None = None):
        self.root, self.rn, self.board, self.replay = root, rn, board, replay
        self.g = rn.meta["grid"]
        self.strokes: list[list[tuple[int, int]]] = []
        self.grid = np.zeros((self.g, self.g), dtype=bool)
        self.events: queue.Queue = queue.Queue()
        self.pending: deque = deque()
        self.flashes: list[tuple[float, int, str]] = []
        self.running = self.stop = False
        self.mnist = None

        aw, ah = work_area(root)
        width, height = min(1280, aw - 16), min(760, ah - 48)
        root.geometry(f"{width}x{height}+{max((aw - width) // 2, 0)}+0")
        root.title(f"relay CNN - {rn.meta.get('input', '')}")
        root.configure(bg=BG)

        left = tk.Frame(root, bg=BG, width=300)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(12, 6), pady=10)
        self.draw = min(280, height - 300)
        self.brush = max(4, round(14 * self.draw / 240))
        self.canvas = tk.Canvas(left, width=self.draw, height=self.draw, bg=PANEL,
                                highlightthickness=1, highlightbackground=EDGE,
                                cursor="pencil")
        self.canvas.pack(anchor="w")
        self.canvas.bind("<ButtonPress-1>", self.press)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", lambda _e: self.sense())

        buttons = tk.Frame(left, bg=BG)
        buttons.pack(anchor="w", pady=8)
        style = dict(bg=PANEL, fg=TEXT, activebackground=EDGE, activeforeground=YELLOW,
                     relief=tk.FLAT, font=(FONT, 10, "bold"), width=8, pady=4)
        self.scan_button = tk.Button(buttons, text="SCAN", command=self.scan, **style)
        self.scan_button.pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(buttons, text="CLEAR", command=self.clear, **style).pack(side=tk.LEFT, padx=6)
        tk.Button(buttons, text="MNIST", command=self.sample, **style).pack(side=tk.LEFT, padx=6)

        speed_row = tk.Frame(left, bg=BG)
        speed_row.pack(anchor="w")
        tk.Label(speed_row, text="speed", fg=DIM, bg=BG, font=(FONT, 10)).pack(side=tk.LEFT)
        self.speed = tk.StringVar(value="x1 (board)" if board else "x4")
        menu = tk.OptionMenu(speed_row, self.speed, *SPEEDS)
        menu.configure(bg=PANEL, fg=TEXT, activebackground=EDGE, highlightthickness=0,
                       relief=tk.FLAT, font=(FONT, 10))
        menu.pack(side=tk.LEFT, padx=8)
        if board:
            menu.configure(state=tk.DISABLED)

        self.answer = tk.Label(left, text="draw a digit", fg=TEXT, bg=BG,
                               font=(FONT, 30, "bold"))
        self.answer.pack(anchor="w", pady=(14, 0))
        source = (board.name if board
                  else f"replaying {replay.name}" if replay else "the model as the board")
        self.status = tk.Label(left, text=source, fg=DIM, bg=BG, justify=tk.LEFT,
                               font=(FONT, 10), wraplength=280)
        self.status.pack(anchor="w", pady=(6, 0))
        self.source = source

        self.view = tk.Canvas(root, bg=BG, highlightthickness=0)
        self.view.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 12), pady=10)
        self.plan(width - 330, height - 20)
        self.reset()

        root.bind("<Return>", lambda _e: self.scan())
        root.bind("<Escape>", lambda _e: self.clear())
        root.bind("<Key-s>", lambda _e: self.sample())
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(15, self.tick)
        if replay:
            root.after(300, self.play_replay)

    # ------------------------------------------------------------------
    # Layout: one column a layer, left to right
    # ------------------------------------------------------------------

    def plan(self, width: int, height: int) -> None:
        v, rn = self.view, self.rn
        top, gap = 46, 16
        avail = height - top - 12
        n_layers = 1 + len(rn.convs) + len(rn.denses)
        self.colour = [viridis(0.3 + 0.6 * i / max(n_layers - 1, 1)) for i in range(n_layers)]

        sides, side = [], self.g
        for _conv in rn.convs:
            side //= 2
            sides.append(side)
        kernels = [len(c.kernels) for c in rn.convs]
        dense_n = [len(d.neurons) for d in rn.denses]
        in_cell = max(3, min(16, 200 // self.g))
        readout_w = 190

        def title(x: int, name: str, detail: str) -> None:
            v.create_text(x, 2, text=name, fill=TEXT, anchor="nw", font=(FONT, 10, "bold"))
            v.create_text(x, 21, text=detail, fill=DIM, anchor="nw", font=(FONT, 9))

        def conv_shape(k: int, s: int, cell: int) -> tuple[int, int]:
            cols = -(-k // max(1, min(k, avail // (s * cell + 8))))
            return cols, -(-k // cols)               # as even as the height allows

        dense_cell, dense_rows = 10, max(1, min(16, avail // 12))
        dense_w = [max(76, -(-n // dense_rows) * (dense_cell + 2)) for n in dense_n]
        fixed = (self.g * in_cell + sum(dense_w) + readout_w + gap * (n_layers + 1))
        for cell in range(14, 1, -1):
            widths = [max(76, conv_shape(k, s, cell)[0] * (s * cell + 8))
                      for k, s in zip(kernels, sides)]
            if fixed + sum(widths) <= width:
                break

        x = 0
        title(x, "input", f"{self.g} x {self.g} ink grid")
        self.input_ids = self.cells(x, top, self.g, self.g, in_cell)
        self.input_cell, self.input_origin = in_cell, (x, top)
        x += self.g * in_cell + gap

        self.conv_ids, self.conv_frames, self.conv_geom = [], [], []
        for li, (k, s) in enumerate(zip(kernels, sides)):
            cols, rows = conv_shape(k, s, cell)
            title(x, rn.convs[li].name, f"{k} passes, {s} x {s}")
            ids, frames, geom = [], [], []
            for kk in range(k):
                mx = x + (kk // rows) * (s * cell + 8)
                my = top + (kk % rows) * (s * cell + 8)
                frames.append(v.create_rectangle(mx - 2, my - 2, mx + s * cell + 1,
                                                 my + s * cell + 1, outline=EDGE, width=1))
                ids.append(self.cells(mx, my, s, s, cell))
                geom.append((mx, my))
            self.conv_ids.append(ids)
            self.conv_frames.append(frames)
            self.conv_geom.append((geom, cell, s))
            x += max(76, cols * (s * cell + 8)) + gap

        self.dense_ids, self.dense_geom = [], []
        for li, n in enumerate(dense_n):
            title(x, rn.denses[li].name, f"{n} neurons")
            ids, geom = [], []
            for j in range(n):
                bx = x + (j // dense_rows) * (dense_cell + 2)
                by = top + (j % dense_rows) * (dense_cell + 2)
                ids.append(v.create_rectangle(bx, by, bx + dense_cell, by + dense_cell,
                                              fill=OFF, outline=""))
                geom.append((bx, by))
            self.dense_ids.append(ids)
            self.dense_geom.append(geom)
            x += dense_w[li] + gap

        title(x, "readout", "the bar rises until one digit is left")
        lows, highs = zip(*(ne.span() for ne in rn.readout.neurons))
        self.bar_lo = min(lo + ne.b for lo, ne in zip(lows, rn.readout.neurons))
        self.bar_hi = max(hi + ne.b for hi, ne in zip(highs, rn.readout.neurons))
        row_h = min(44, avail // 10)
        self.readout_geom = (x + 22, top, readout_w - 40, row_h)
        self.readout_ids = []
        for c in range(10):
            y = top + c * row_h
            v.create_text(x, y + row_h // 2 - 2, text=str(c), fill=TEXT, anchor="w",
                          font=(FONT, 13, "bold"))
            v.create_rectangle(x + 22, y + 4, x + readout_w - 18, y + row_h - 8,
                               fill=PANEL, outline="")
            bar = v.create_rectangle(x + 22, y + 4, x + 22, y + row_h - 8, fill=OFF,
                                     outline="")
            self.readout_ids.append(bar)

        # The window, the nine taps a dense neuron reads, and its own square.
        self.window = [v.create_rectangle(0, 0, 0, 0, outline=YELLOW, width=2,
                                          state=tk.HIDDEN) for _ in range(max([1] + kernels))]
        self.taps = [v.create_rectangle(0, 0, 0, 0, outline=YELLOW, width=1,
                                        state=tk.HIDDEN) for _ in range(relay.FAN_IN)]
        self.focus = v.create_rectangle(0, 0, 0, 0, outline=YELLOW, width=2, state=tk.HIDDEN)

    def cells(self, x: int, y: int, h: int, w: int, cell: int) -> list[list[int]]:
        gapped = 1 if cell >= 4 else 0
        return [[self.view.create_rectangle(x + c * cell, y + r * cell,
                                            x + (c + 1) * cell - gapped,
                                            y + (r + 1) * cell - gapped,
                                            fill=OFF, outline="")
                 for c in range(w)] for r in range(h)]

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def press(self, e: tk.Event) -> None:
        if self.running:
            return
        self.strokes.append([(e.x, e.y)])
        r = self.brush
        self.canvas.create_oval(e.x - r, e.y - r, e.x + r, e.y + r, fill=TEXT, outline="")

    def drag(self, e: tk.Event) -> None:
        if self.running or not self.strokes:
            return
        x0, y0 = self.strokes[-1][-1]
        self.strokes[-1].append((e.x, e.y))
        self.canvas.create_line(x0, y0, e.x, e.y, fill=TEXT, width=2 * self.brush,
                                capstyle=tk.ROUND)

    def sense(self) -> None:
        if self.running or not self.strokes:
            return
        ink, _frame = features.render_strokes(self.strokes)
        self.grid = data.grid_of(ink, self.g)
        self.reset()

    def clear(self) -> None:
        if self.running:
            self.stop = True
            return
        self.strokes.clear()
        self.canvas.delete("all")
        self.grid[:] = False
        self.reset()
        self.answer.configure(text="draw a digit", fg=TEXT)
        self.status.configure(text=self.source)

    def sample(self, index: int | None = None) -> None:
        if self.running:
            return
        from PIL import Image, ImageTk

        if self.mnist is None:
            self.mnist = (digits.load_mnist(False, download=False)[0],
                          *data.load(False, self.g))
        images, grids, labels = self.mnist
        i = int(np.random.default_rng().integers(len(grids)) if index is None else index)
        self.strokes.clear()
        self.canvas.delete("all")
        pic = (digits.to_canvas(images[i], self.draw) * 230).astype(np.uint8)
        self.photo = ImageTk.PhotoImage(Image.fromarray(pic))
        self.canvas.create_image(0, 0, image=self.photo, anchor="nw")
        self.grid = grids[i].copy()
        self.reset()
        self.answer.configure(text=f"MNIST: a {labels[i]}", fg=DIM)

    # ------------------------------------------------------------------
    # A run
    # ------------------------------------------------------------------

    def reset(self) -> None:
        v = self.view
        for r in range(self.g):
            for c in range(self.g):
                v.itemconfigure(self.input_ids[r][c],
                                fill=self.colour[0] if self.grid[r, c] else OFF)
        for maps in self.conv_ids:
            for m in maps:
                for row in m:
                    for item in row:
                        v.itemconfigure(item, fill=OFF)
        for frames in self.conv_frames:
            for f in frames:
                v.itemconfigure(f, outline=EDGE, width=1)
        for ids in self.dense_ids:
            for item in ids:
                v.itemconfigure(item, fill=OFF)
        for item in self.readout_ids:
            x0, y0, _x1, y1 = v.coords(item)
            v.coords(item, x0, y0, x0, y1)
            v.itemconfigure(item, fill=OFF)
        v.delete("tick")
        for item in [*self.window, *self.taps, self.focus]:
            v.itemconfigure(item, state=tk.HIDDEN)
        self.maps = [np.zeros((len(c.kernels),) + (self.g >> (i + 1),) * 2, dtype=bool)
                     for i, c in enumerate(self.rn.convs)]
        self.bits = [np.zeros(len(d.neurons), dtype=bool) for d in self.rn.denses]
        self.asked, self.board_ms, self.last = 0, 0, (None, None)
        self.layer_now = ""

    def scan(self) -> None:
        if self.running or not self.grid.any():
            return
        self.reset()
        self.running, self.stop = True, False
        self.scan_button.configure(state=tk.DISABLED)
        self.answer.configure(text="reading...", fg=DIM)
        self.started = time.perf_counter()
        if self.board:
            threading.Thread(target=self.live, args=(self.grid.copy(),), daemon=True).start()
            return
        run = self.rn.run(self.grid)
        self.pending = deque(run.events)
        self.pending.append(("end", run.digit))
        self.next_at = time.perf_counter()

    def live(self, grid: np.ndarray) -> None:
        def ask(neuron, bits, b):
            if self.stop:
                raise Stopped
            return self.board.ask(neuron, bits, b)

        try:
            run = self.rn.run(grid, ask=ask, on_event=lambda q: self.events.put(q))
            self.events.put(("end", run.digit))
        except Stopped:
            self.events.put(("stopped", None))
        except Exception as e:                      # the board went away
            self.events.put(("error", str(e)))

    def play_replay(self) -> None:
        lines = [ln for ln in self.replay.read_text().splitlines() if ln.startswith("CNN")]
        head = lines[0].split()
        self.grid = np.array([[c == "1" for c in format(int(h, 16), f"0{self.g}b")]
                              for h in head[4:]], dtype=bool)
        self.reset()
        self.running, self.stop = True, False
        self.scan_button.configure(state=tk.DISABLED)
        self.answer.configure(text="reading...", fg=DIM)
        self.started = time.perf_counter()
        self.pending = deque(relay.Question.parse(ln) for ln in lines if ln.startswith("CNN Q"))
        end = [ln for ln in lines if ln.startswith("CNN END")]
        self.pending.append(("end", int(end[0].split()[2]) if end else -1))
        self.next_at = time.perf_counter()

    def tick(self) -> None:
        now = time.perf_counter()
        v = self.view
        while self.flashes and self.flashes[0][0] <= now:
            _t, item, colour = self.flashes.pop(0)
            v.itemconfigure(item, fill=colour)
        if self.board:
            for _ in range(400):
                try:
                    self.apply(self.events.get_nowait())
                except queue.Empty:
                    break
        else:
            speed = SPEEDS[self.speed.get()]
            budget = 4000
            while self.pending and budget and (speed == 0 or self.next_at <= now):
                if self.stop:
                    self.pending.clear()
                    self.finish(None, "stopped")
                    break
                ev = self.pending.popleft()
                ms = self.apply(ev)
                budget -= 1
                if speed:
                    self.next_at = max(self.next_at, now - 0.05) + ms / 1000 / speed
        self.root.after(15, self.tick)

    def apply(self, ev) -> int:
        """One event onto the picture; returns its board time in ms."""
        if isinstance(ev, tuple):
            kind, value = ev
            if kind == "end":
                self.finish(value)
            else:
                self.finish(None, value)
            return 0
        q: relay.Question = ev
        if not q.asked and not q.answer:
            return 0
        ms = 0
        ne = self.rn.neuron(q.layer, q.index)
        if q.asked:
            codes = ne.codes(q.b)
            ms = relay.SETTLE_MS
            ms += relay.WRITE_MS if codes != self.last[0] else 0
            ms += relay.PRESENT_MS if q.bits != self.last[1] else 0
            self.last = (codes, q.bits)
            self.asked += 1
            self.board_ms += ms
        names = [c.name for c in self.rn.convs]
        if q.layer in names:
            self.show_conv(names.index(q.layer), q)
        elif q.layer == self.rn.readout.name:
            self.show_bar(q)
        else:
            self.show_dense([d.name for d in self.rn.denses].index(q.layer), q)
        if q.asked and self.asked % 7 == 0:
            self.update_status()
        return ms

    def show_conv(self, li: int, q: relay.Question) -> None:
        v = self.view
        k, (y, x) = q.index, q.at
        if self.layer_now != (q.layer, k):
            for frames in self.conv_frames:
                for f in frames:
                    v.itemconfigure(f, outline=EDGE, width=1)
            v.itemconfigure(self.conv_frames[li][k], outline=YELLOW, width=2)
            self.layer_now = (q.layer, k)
            self.pass_text = f"{q.layer}: pass {k + 1} of {len(self.rn.convs[li].kernels)}"
        # The window, on the maps this kernel reads.
        ker = self.rn.convs[li].kernels[k]
        chans = sorted({t[0] for t in ker.taps})
        for i, item in enumerate(self.window):
            if q.asked and i < len(chans):
                if li == 0:
                    (ox, oy), cell = self.input_origin, self.input_cell
                else:
                    geom, cell, _s = self.conv_geom[li - 1]
                    ox, oy = geom[chans[i]]
                v.coords(item, ox + (x - 1) * cell - 1, oy + (y - 1) * cell - 1,
                         ox + (x + 2) * cell, oy + (y + 2) * cell)
                v.itemconfigure(item, state=tk.NORMAL)
            else:
                v.itemconfigure(item, state=tk.HIDDEN)
        if q.answer and not self.maps[li][k, y // 2, x // 2]:
            self.maps[li][k, y // 2, x // 2] = True
            self.flash(self.conv_ids[li][k][y // 2][x // 2], self.colour[li + 1])
        for item in [*self.taps, self.focus]:
            v.itemconfigure(item, state=tk.HIDDEN)

    def show_dense(self, li: int, q: relay.Question) -> None:
        v = self.view
        if self.layer_now != (q.layer, 0):
            for item in self.window:
                v.itemconfigure(item, state=tk.HIDDEN)
            for frames in self.conv_frames:
                for f in frames:
                    v.itemconfigure(f, outline=EDGE, width=1)
            self.layer_now = (q.layer, 0)
        self.pass_text = f"{q.layer}: neuron {q.index + 1} of {len(self.dense_ids[li])}"
        bx, by = self.dense_geom[li][q.index]
        v.coords(self.focus, bx - 2, by - 2, bx + 12, by + 12)
        v.itemconfigure(self.focus, state=tk.NORMAL)
        ne = self.rn.denses[li].neurons[q.index]
        for i, item in enumerate(self.taps):
            if i < len(ne.taps):
                x0, y0, x1, y1 = self.source_box(li, ne.taps[i])
                v.coords(item, x0 - 1, y0 - 1, x1 + 1, y1 + 1)
                v.itemconfigure(item, state=tk.NORMAL)
            else:
                v.itemconfigure(item, state=tk.HIDDEN)
        if q.answer:
            self.bits[li][q.index] = True
            self.flash(self.dense_ids[li][q.index], self.colour[1 + len(self.rn.convs) + li])

    def source_box(self, li: int, tap: int) -> tuple[int, int, int, int]:
        """Where a dense neuron's input sits: a pooled map cell, or a bit."""
        if li == 0:
            geom, cell, s = self.conv_geom[-1]
            c, rest = divmod(tap, s * s)
            y, x = divmod(rest, s)
            ox, oy = geom[c]
            return ox + x * cell, oy + y * cell, ox + (x + 1) * cell, oy + (y + 1) * cell
        bx, by = self.dense_geom[li - 1][tap]
        return bx, by, bx + 10, by + 10

    def show_bar(self, q: relay.Question) -> None:
        v = self.view
        for item in [*self.taps, self.focus, *self.window]:
            v.itemconfigure(item, state=tk.HIDDEN)
        self.pass_text = "readout: raising the bar"
        ne = self.rn.readout.neurons[q.index]
        bar = ne.b - q.b
        x0, top, w, row_h = self.readout_geom
        x = x0 + w * (bar - self.bar_lo) / max(self.bar_hi - self.bar_lo, 1)
        y = top + q.index * row_h
        v.create_line(x, y + 1, x, y + row_h - 5, fill=YELLOW if q.answer else DIM,
                      width=3 if q.answer else 1, tags="tick")

    def flash(self, item: int, colour: str) -> None:
        self.view.itemconfigure(item, fill=YELLOW)
        self.flashes.append((time.perf_counter() + FLASH_S, item, colour))

    def update_status(self) -> None:
        board = (f"{self.board_ms / 1000:.1f} s of board time"
                 if not self.board else f"{time.perf_counter() - self.started:.1f} s")
        self.status.configure(text=f"{self.source}\n{getattr(self, 'pass_text', '')}\n"
                                   f"{self.asked} questions, {board}")

    def finish(self, digit: int | None, why: str = "") -> None:
        self.running = False
        self.scan_button.configure(state=tk.NORMAL)
        self.update_status()
        if digit is None:
            self.answer.configure(text=why if len(why) < 16 else "error", fg="#f05a5a")
            if len(why) >= 16:
                self.status.configure(text=why)
            return
        # The ten sums the bar was reading, from the bits the board gave.
        v = self.view
        scores = self.rn.readout.sums(self.bits[-1][None])[0] + self.rn.readout.bias()
        x0, top, w, row_h = self.readout_geom
        for c, s in enumerate(scores):
            x1 = x0 + w * (s - self.bar_lo) / max(self.bar_hi - self.bar_lo, 1)
            y = top + c * row_h
            v.coords(self.readout_ids[c], x0, y + 4, max(x1, x0 + 2), y + row_h - 8)
            v.itemconfigure(self.readout_ids[c], fill=YELLOW if c == digit else self.colour[-1])
        v.tag_raise("tick")
        for item in [*self.taps, self.focus, *self.window]:
            v.itemconfigure(item, state=tk.HIDDEN)
        self.answer.configure(text=f"it's a {digit}", fg=YELLOW)

    def snapshot(self, path: Path, index: int, at: float | None = None) -> None:
        """Scan MNIST test digit *index* and save the window as a PNG - when
        the run ends, or *at* that fraction of its questions."""
        from PIL import ImageGrab

        self.speed.set("instant")
        if not self.replay:                 # a replay starts on its own
            self.sample(index)
            self.scan()
        if at is not None and not self.replay:
            asked = [e for e in self.pending if isinstance(e, relay.Question) and e.asked]
            cut = self.pending.index(asked[int(len(asked) * at)])
            self.pending = deque(list(self.pending)[:cut])

        def grab() -> None:
            if self.pending or (self.running and at is None):
                self.root.after(100, grab)
                return
            self.root.attributes("-topmost", True)    # nothing else in the picture
            self.root.lift()
            self.root.update()
            time.sleep(0.3)
            self.root.update()
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            hwnd = wintypes.HWND(int(self.root.wm_frame(), 16))
            rect = wintypes.RECT()
            # The frame as drawn, in physical pixels, without the invisible
            # resize border GetWindowRect includes.
            if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect),
                                                          ctypes.sizeof(rect)):
                old = user32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                user32.SetThreadDpiAwarenessContext(old)
            ImageGrab.grab(bbox=(rect.left, rect.top, rect.right, rect.bottom)).save(path)
            print(path)
            self.close()

        self.root.after(300, grab)

    def close(self) -> None:
        self.stop = True
        if self.board:
            try:
                self.board.close()
            except Exception:
                pass
        self.root.destroy()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("name", help="a network in cnn/models/, without .json")
    ap.add_argument("--port", help="the CYD's serial port: the relay board answers "
                                   "('sim': the simulated board, at its pace)")
    ap.add_argument("--replay", type=Path, help="play a trace saved by board.py --trace")
    ap.add_argument("--snapshot", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--index", type=int, default=0, help=argparse.SUPPRESS)
    ap.add_argument("--at", type=float, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    rn = relay.Net.load(MODELS / f"{args.name}.json")
    board = None
    if args.port == "sim":
        import json

        import sim

        board = sim.SimLink(json.loads(sim.BOARD_MODEL.read_text()))
    elif args.port:
        from board import Board

        board = Board(args.port)
        if not board.present:
            print("the CYD answers, but no relay board does")
    root = tk.Tk()
    viewer = Viewer(root, rn, board, args.replay)
    if args.snapshot:
        root.after(500, lambda: viewer.snapshot(args.snapshot, args.index, args.at))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""
visualizer.py
=============

Every pixel the user sees, as reusable Tkinter widgets.

The widgets here are **passive renderers**: they are handed state (a bitmap, a
:class:`~relay.RelayNetwork`, a :class:`~model.ForwardTrace`) and draw it.  They
never run the animation clock and never touch PyTorch - :mod:`ui` owns the
sequencing, :mod:`model` owns the maths.  That means any view can be redrawn at
any instant and will show a physically consistent machine.

Contents
--------
``Palette``              the shared industrial-console colour scheme
``DrawingCanvas``        the CYD's drawing area, with a numpy ink buffer
``BitmapView``           the 3x3 binary result of downsampling
``FeatureGridView``      the 16x16 grid the feature sensor reads
``FeatureLedPanel``      the nine inputs in feature mode, named
``RelayBoardView``       the Relay Hardware tab - the animated relay board
``NeuronInternalsView``  the Neuron tab - the arithmetic, stage by stage
``BlockDiagramView``     the FPGA tab's datapath block diagram
``WeightHeatmap``, ``LossCurve``, ``DatasetBrowser``
                         the Neuron tab's evidence that the weights were learned

The overview's own widgets - the pipeline bar, the neuron graph and the
panels that read it out - are in :mod:`dashboard`.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk
from typing import Iterable, Mapping, Sequence

import numpy as np

from model import (
    BORDER_INDICES,
    CENTER_INDEX,
    GRID_SIZE,
    N_INPUTS,
    RELAY_NAMES,
    ForwardTrace,
    bits_to_ascii,
)
from relay import RelayNetwork, RelayState, integer_form, ladder_rails
import features


# --------------------------------------------------------------------------
# Shared styling
# --------------------------------------------------------------------------


class Palette:
    """Colour scheme: a dark instrument panel with illuminated indicators."""

    BG = "#11151b"
    PANEL = "#1a212b"
    PANEL_ALT = "#151b24"
    EDGE = "#2b3543"
    EDGE_BRIGHT = "#3d4b5d"

    TEXT = "#d8dfe9"
    TEXT_DIM = "#8794a6"
    TEXT_FAINT = "#5c6676"

    LED_OFF = "#1f2a33"
    LED_OFF_EDGE = "#33414f"
    LED_ON = "#32e070"
    LED_ON_EDGE = "#8bffb8"
    LED_HALO = "#0f4a27"          # soft bloom drawn behind a lit LED

    RELAY_IDLE = "#333e4c"
    RELAY_IDLE_EDGE = "#4a5868"

    AMBER = "#ffd23f"
    AMBER_DIM = "#7a6118"
    AMBER_EDGE = "#fff0a8"

    RED = "#ff5f56"
    RED_DIM = "#7c2b28"
    CYAN = "#48d9e6"
    BLUE = "#5aa9ff"
    VIOLET = "#b48bff"

    WIRE = "#3a4653"
    WIRE_HOT = "#ffd23f"
    WIRE_PATH = "#48d9e6"

    # The neuron graph: a dim tint for an edge that is wired but carries
    # nothing yet, and a bright one for the signal travelling along it.
    LED_DIM = "#1d5c35"
    BLUE_DIM = "#284a6c"
    VIOLET_DIM = "#4a3b70"
    CYAN_DIM = "#123840"
    BLUE_BRIGHT = "#b9dcff"
    RED_BRIGHT = "#ffc2bd"
    VIOLET_BRIGHT = "#e2d4ff"


def pick_font(preferred: Sequence[str], root: tk.Misc | None = None) -> str:
    """Return the first installed family from *preferred* (else a safe default)."""
    try:
        available = set(tkfont.families(root))
    except Exception:
        return preferred[0] if preferred else "TkDefaultFont"
    for family in preferred:
        if family in available:
            return family
    return "Courier New"


MONO_PREFERENCE = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono",
                   "Menlo", "Courier New")
SANS_PREFERENCE = ("Segoe UI", "Helvetica Neue", "DejaVu Sans", "Arial")


def rounded_rect(canvas: tk.Canvas, x0: float, y0: float, x1: float, y1: float,
                 radius: float = 8, **kwargs) -> int:
    """Draw a rounded rectangle (Tk has no native primitive for one).

    Implemented as a smoothed polygon whose corner points are doubled up, which
    gives clean quarter-circle corners at any radius.
    """
    radius = min(radius, abs(x1 - x0) / 2, abs(y1 - y0) / 2)
    points = [
        x0 + radius, y0, x1 - radius, y0, x1, y0,
        x1, y0 + radius, x1, y1 - radius, x1, y1,
        x1 - radius, y1, x0 + radius, y1, x0, y1,
        x0, y1 - radius, x0, y0 + radius, x0, y0,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


# --------------------------------------------------------------------------
# The drawing surface
# --------------------------------------------------------------------------


class DrawingCanvas(tk.Canvas):
    """A stand-in for the ESP32 CYD's touch panel.

    The target hardware is an ESP32 "Cheap Yellow Display" - a 240x320 ILI9341
    with an XPT2046 resistive touch layer.  The plan for the real build is to
    give the top ``size`` x ``size`` pixels to drawing and put the buttons in
    the strip underneath, so this widget is shaped the same way: **one** touch
    surface, with presses routed by their y coordinate rather than a separate
    widget per control.  What you draw here is what the firmware will see.

    Tkinter cannot read pixels back out of a canvas, and the project may not
    depend on Pillow, so every brush stamp is written into a parallel
    ``(resolution, resolution)`` float array.  That array *is* the framebuffer;
    the canvas is only the on-screen echo of it.  At the default
    ``resolution == size`` the mapping is 1:1, so the block mean that produces
    the 3x3 bitmap averages exactly the pixel blocks the ESP32 will average.
    """

    def __init__(self, master: tk.Misc, *, size: int = 240,
                 resolution: int | None = None, brush: int = 14,
                 button_height: int = 0, buttons: Sequence[tuple[str, object]] = (),
                 on_stroke=None, **kwargs) -> None:
        resolution = size if resolution is None else resolution
        super().__init__(master, width=size, height=size + button_height,
                         bg=Palette.PANEL_ALT, highlightthickness=1,
                         highlightbackground=Palette.EDGE, **kwargs)
        self.size = size
        self.resolution = resolution
        self.brush = brush
        self.on_stroke = on_stroke

        #: Touch buttons living in the strip below the drawing area.
        self.button_height = button_height
        self.buttons = list(buttons)
        self._pressed: int | None = None
        self._in_button = False

        #: Ink coverage in [0, 1]; index [row, col] in buffer space.
        self.ink = np.zeros((resolution, resolution), dtype=np.float32)
        self._last: tuple[int, int] | None = None
        self._scale = resolution / size
        #: The pen's path, one list of canvas points per stroke - what the
        #: feature sensor redraws, as the CYD does.
        self.strokes: list[list[tuple[int, int]]] = []
        #: Ink that did not come from the pen: a preset or a loaded image.
        self._foreign_ink = False

        # Pre-compute the round brush stamp once (a soft-edged disc).
        self._stamp = self._make_stamp(brush)

        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

        self._draw_guides()
        self._draw_buttons()

    # -- what the sensor stage saw -------------------------------------

    def set_guides(self, visible: bool) -> None:
        """The 3x3 sampling grid: shown for pixels, hidden for features,
        which crop to the ink wherever it is."""
        if visible:
            self._draw_guides()
        else:
            self.delete("guide")
        self.delete("sensor")

    def show_extraction(self, extraction: "features.Extraction | None") -> None:
        """Overlay the feature sensor's view of the drawing.

        The crop square the 16 x 16 grid was laid over, its quarter lines -
        the bands the densities and profiles are measured on - and a dot on
        every cell of paper a closed loop cuts off from the edge. Strokes
        were measured on the sensor canvas, so their overlay is drawn back
        through the frame that placed them there.
        """
        self.delete("sensor")
        if extraction is None or extraction.box is None:
            return
        box = extraction.box
        if extraction.frame is None:
            scale = self.size / self.resolution
            x0, y0 = box.col0 * scale, box.row0 * scale
        else:
            scale = extraction.frame.scale
            x0, y0 = extraction.frame.to_drawing(box.col0, box.row0)
        side = box.side * scale
        cell = side / features.GRID
        for q in (4, 8, 12):
            self.create_line(x0 + q * cell, y0, x0 + q * cell, y0 + side,
                             fill=Palette.EDGE_BRIGHT, dash=(2, 4), tags="sensor")
            self.create_line(x0, y0 + q * cell, x0 + side, y0 + q * cell,
                             fill=Palette.EDGE_BRIGHT, dash=(2, 4), tags="sensor")
        self.create_rectangle(x0, y0, x0 + side, y0 + side, outline=Palette.CYAN,
                              dash=(5, 3), width=1, tags="sensor")
        radius = max(cell / 4, 2)
        for r, c in zip(*np.nonzero(extraction.holes)):
            cx, cy = x0 + (c + 0.5) * cell, y0 + (r + 0.5) * cell
            self.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                             fill=Palette.CYAN, outline="", tags="sensor")
        # Never over the touch strip: the buttons stay where they were.
        self.tag_raise("sensor")
        self.tag_raise("touchui")

    # -- touch buttons ----------------------------------------------------

    def _button_bounds(self, index: int) -> tuple[float, float, float, float]:
        """Pixel rectangle of button *index* within the strip."""
        count = max(len(self.buttons), 1)
        gap = 6
        width = (self.size - gap * (count + 1)) / count
        x0 = gap + index * (width + gap)
        y0 = self.size + gap
        return x0, y0, x0 + width, self.size + self.button_height - gap

    def _draw_buttons(self) -> None:
        """Render the touch strip; the pressed button gets an inverted fill."""
        if not self.button_height:
            return
        self.delete("touchui")
        self.create_rectangle(0, self.size, self.size,
                              self.size + self.button_height,
                              fill=Palette.BG, outline=Palette.EDGE,
                              tags="touchui")
        for index, (label, _action) in enumerate(self.buttons):
            x0, y0, x1, y1 = self._button_bounds(index)
            held = self._pressed == index
            accent = Palette.LED_ON if index == len(self.buttons) - 1 else Palette.EDGE_BRIGHT
            rounded_rect(self, x0, y0, x1, y1, radius=6,
                         fill=accent if held else Palette.PANEL,
                         outline=accent, width=2, tags="touchui")
            self.create_text((x0 + x1) / 2, (y0 + y1) / 2, text=label,
                             fill=Palette.BG if held else accent,
                             font=(pick_font(SANS_PREFERENCE, self), 10, "bold"),
                             tags="touchui")

    def _button_at(self, x: float, y: float) -> int | None:
        if not self.button_height or y < self.size:
            return None
        for index in range(len(self.buttons)):
            x0, y0, x1, y1 = self._button_bounds(index)
            if x0 <= x <= x1 and y0 <= y <= y1:
                return index
        return None

    # -- brush ------------------------------------------------------------

    @staticmethod
    def _make_stamp(radius: int) -> np.ndarray:
        """A soft circular brush: 1.0 in the core, feathered at the rim."""
        span = np.arange(-radius, radius + 1, dtype=np.float32)
        yy, xx = np.meshgrid(span, span, indexing="ij")
        dist = np.sqrt(xx ** 2 + yy ** 2)
        stamp = np.clip((radius - dist) / max(radius * 0.45, 1.0), 0.0, 1.0)
        return stamp.astype(np.float32)

    def _draw_guides(self) -> None:
        """Draw the 3x3 cell guides so the user can see the sampling grid."""
        self.delete("guide")
        third = self.size / GRID_SIZE
        for i in range(1, GRID_SIZE):
            self.create_line(i * third, 0, i * third, self.size,
                             fill=Palette.EDGE, dash=(3, 4), tags="guide")
            self.create_line(0, i * third, self.size, i * third,
                             fill=Palette.EDGE, dash=(3, 4), tags="guide")
        self.tag_lower("guide")

    # -- painting ---------------------------------------------------------

    def _stamp_at(self, x: float, y: float) -> None:
        """Blend the brush into the ink buffer at canvas coordinates (x, y)."""
        cx = int(x * self._scale)
        cy = int(y * self._scale)
        r = self.brush
        y0, y1 = cy - r, cy + r + 1
        x0, x1 = cx - r, cx + r + 1

        # Clip the stamp against the buffer edges.
        sy0, sx0 = max(0, -y0), max(0, -x0)
        y0, x0 = max(0, y0), max(0, x0)
        y1, x1 = min(self.resolution, y1), min(self.resolution, x1)
        if y1 <= y0 or x1 <= x0:
            return
        patch = self._stamp[sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
        target = self.ink[y0:y1, x0:x1]
        np.maximum(target, patch, out=target)

    def _paint_segment(self, x0: float, y0: float, x1: float, y1: float) -> None:
        """Stamp along a line so fast mouse movement leaves no gaps."""
        distance = max(abs(x1 - x0), abs(y1 - y0))
        steps = max(int(distance / 2), 1)
        for i in range(steps + 1):
            t = i / steps
            self._stamp_at(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)

    # -- events -----------------------------------------------------------

    def _on_press(self, event: tk.Event) -> None:
        # A press in the strip is a button, not ink - the same hit test the
        # firmware will do on the XPT2046's raw coordinates.
        index = self._button_at(event.x, event.y)
        if index is not None:
            self._pressed = index
            self._in_button = True
            self._draw_buttons()
            return
        if event.y >= self.size:
            self._in_button = True       # dead space in the strip
            return

        self._in_button = False
        self._last = (event.x, event.y)
        self.strokes.append([(int(event.x), int(event.y))])
        self._stamp_at(event.x, event.y)
        radius = self.brush / self._scale / 2
        self.create_oval(event.x - radius, event.y - radius,
                         event.x + radius, event.y + radius,
                         fill=Palette.TEXT, outline="", tags="ink")

    def _on_drag(self, event: tk.Event) -> None:
        if self._in_button:
            # Let the finger slide off a button to cancel it, as touch UIs do.
            index = self._button_at(event.x, event.y)
            if index != self._pressed:
                self._pressed = None
                self._draw_buttons()
            return
        if self._last is None:
            self._last = (event.x, event.y)
            self.strokes.append([])
        # Clamp to the drawing area so a stroke cannot bleed into the strip.
        x = min(max(event.x, 0), self.size)
        y = min(max(event.y, 0), self.size)
        x0, y0 = self._last
        self.strokes[-1].append((int(x), int(y)))
        self._paint_segment(x0, y0, x, y)
        width = self.brush / self._scale
        self.create_line(x0, y0, x, y, fill=Palette.TEXT,
                         width=width, capstyle=tk.ROUND, smooth=True, tags="ink")
        self._last = (x, y)

    def _on_release(self, event: tk.Event) -> None:
        if self._in_button:
            index = self._pressed
            self._pressed = None
            self._in_button = False
            self._draw_buttons()
            if index is not None:
                action = self.buttons[index][1]
                if callable(action):
                    action()
            return
        self._last = None
        if callable(self.on_stroke):
            self.on_stroke()

    # -- public API -------------------------------------------------------

    def clear(self) -> None:
        """Wipe both the visible strokes and the ink buffer."""
        self.delete("ink")
        self.delete("sensor")
        self.ink[:] = 0.0
        self._last = None
        self.strokes = []
        self._foreign_ink = False

    def sensor_strokes(self) -> list[list[tuple[int, int]]] | None:
        """The pen's strokes for the feature sensor, or ``None`` when some
        ink did not come from the pen - then the ink buffer is measured as
        it is."""
        return None if self._foreign_ink else self.strokes

    def load_bits(self, bits: Sequence[int]) -> None:
        """Paint a 3x3 pattern onto the canvas (used by the preset buttons).

        Handy for demos and for testing the pipeline without a mouse.
        """
        self.clear()
        self._foreign_ink = True
        cell = self.resolution // GRID_SIZE
        view = np.asarray(bits, dtype=np.float32).reshape(GRID_SIZE, GRID_SIZE)
        for r in range(GRID_SIZE):
            for c in range(GRID_SIZE):
                if view[r, c]:
                    self.ink[r * cell:(r + 1) * cell, c * cell:(c + 1) * cell] = 1.0
                    step = self.size / GRID_SIZE
                    pad = step * 0.12
                    self.create_rectangle(
                        c * step + pad, r * step + pad,
                        (c + 1) * step - pad, (r + 1) * step - pad,
                        fill=Palette.TEXT, outline="", tags="ink")

    def load_image(self, ink: np.ndarray) -> None:
        """Put a grayscale drawing on the panel - real handwriting, say.

        *ink* is a ``(resolution, resolution)`` array in [0, 1]; it becomes
        the ink buffer as-is, so the 3x3 downsample reads it exactly as it
        would a finger's strokes. Shown as a Tk photo, built as a PPM so the
        app still needs no imaging library.
        """
        self.clear()
        self._foreign_ink = True
        self.ink[:] = np.clip(ink, 0.0, 1.0)
        paper = np.array(self.winfo_rgb(Palette.PANEL_ALT)) / 257.0
        pen = np.array(self.winfo_rgb(Palette.TEXT)) / 257.0
        rgb = (paper + (pen - paper) * self.ink[..., None]).astype(np.uint8)
        height, width = self.ink.shape
        self._photo = tk.PhotoImage(
            width=width, height=height,
            data=f"P6 {width} {height} 255\n".encode("ascii") + rgb.tobytes(),
            format="PPM")
        if self.resolution != self.size:
            factor = max(round(self.size / self.resolution), 1)
            self._photo = self._photo.zoom(factor)
        self.create_image(0, 0, anchor="nw", image=self._photo, tags="ink")
        # The sampling grid over the handwriting shows which blocks it fills.
        self.tag_raise("guide")

    def cell_coverage(self) -> np.ndarray:
        """Mean ink coverage of each of the 9 cells, as a (9,) float array.

        This is the "grayscale downsample" step: a block mean over the ink
        buffer, which is exactly what averaging a photodiode array would give.
        """
        cell = self.resolution // GRID_SIZE
        usable = self.ink[:cell * GRID_SIZE, :cell * GRID_SIZE]
        blocks = usable.reshape(GRID_SIZE, cell, GRID_SIZE, cell)
        return blocks.mean(axis=(1, 3)).reshape(-1).astype(np.float64)

    def to_bitmap(self, threshold: float = 0.18) -> tuple[np.ndarray, np.ndarray]:
        """Downsample and binarise.

        Returns ``(bits, coverage)`` where *bits* is the 9-element binary
        vector fed to the neuron and *coverage* is the pre-threshold grayscale,
        which the UI shows so the threshold decision stays inspectable.
        """
        coverage = self.cell_coverage()
        bits = (coverage >= threshold).astype(int)
        return bits, coverage

    def is_blank(self) -> bool:
        return not bool(self.ink.any())


# --------------------------------------------------------------------------
# The 3x3 bitmap readout
# --------------------------------------------------------------------------


class BitmapView(tk.Canvas):
    """The downsampled 3x3 image, with each block's grey value on its face.

    Showing the pre-threshold coverage *inside* the cell it came from keeps
    the binarisation decision inspectable without a separate readout: you can
    see at a glance which blocks were marginal, and what moving the threshold
    slider would change.
    """

    def __init__(self, master: tk.Misc, *, cell: int = 32, gap: int = 4,
                 **kwargs) -> None:
        span = GRID_SIZE * cell + (GRID_SIZE + 1) * gap
        super().__init__(master, width=span, height=span, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.cell = cell
        self.gap = gap
        self.bits: np.ndarray | None = None
        self.coverage: np.ndarray | None = None
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.render()

    def set_bits(self, bits: Sequence[int] | None,
                 coverage: Sequence[float] | None = None) -> None:
        """Load the binarised bits and, optionally, the grey values behind them."""
        self.bits = None if bits is None else np.asarray(bits, dtype=int).reshape(-1)
        self.coverage = (None if coverage is None
                         else np.asarray(coverage, dtype=float).reshape(-1))
        self.render()

    def render(self) -> None:
        self.delete("all")
        for i in range(N_INPUTS):
            r, c = divmod(i, GRID_SIZE)
            x0 = self.gap + c * (self.cell + self.gap)
            y0 = self.gap + r * (self.cell + self.gap)
            on = self.bits is not None and bool(self.bits[i])
            rounded_rect(self, x0, y0, x0 + self.cell, y0 + self.cell, radius=4,
                         fill=Palette.TEXT if on else Palette.LED_OFF,
                         outline=Palette.EDGE_BRIGHT if on else Palette.EDGE)
            if self.coverage is not None:
                # Dark ink on a lit block, pale ink on a dark one.
                self.create_text(x0 + self.cell / 2, y0 + self.cell / 2,
                                 text=f"{self.coverage[i]:.2f}".lstrip("0"),
                                 fill=Palette.PANEL_ALT if on else Palette.TEXT_FAINT,
                                 font=(self.mono, 7))


# --------------------------------------------------------------------------
# Feature mode - the input vector panel
# --------------------------------------------------------------------------


class FeatureGridView(tk.Canvas):
    """The drawing as the feature sensor reads it: 16 x 16 cells.

    Ink cells light, paper a loop closes off shows cyan - the grid every one
    of the nine features is measured on, so a surprising bit can be traced
    to what the ESP32 actually saw.
    """

    def __init__(self, master: tk.Misc, *, cell: int = 6, **kwargs) -> None:
        span = features.GRID * cell
        super().__init__(master, width=span + 2, height=span + 16,
                         bg=Palette.PANEL, highlightthickness=0, **kwargs)
        self.cell = cell
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.extraction: features.Extraction | None = None
        self.render()

    def set_extraction(self, extraction: "features.Extraction | None") -> None:
        self.extraction = extraction
        self.render()

    def render(self) -> None:
        self.delete("all")
        e = self.extraction
        blank = e is None or e.box is None
        for r in range(features.GRID):
            for c in range(features.GRID):
                if not blank and e.ink[r, c]:
                    fill = Palette.TEXT
                elif not blank and e.holes[r, c]:
                    fill = Palette.CYAN
                else:
                    fill = Palette.LED_OFF
                x0, y0 = 1 + c * self.cell, 1 + r * self.cell
                self.create_rectangle(x0, y0, x0 + self.cell - 1,
                                      y0 + self.cell - 1, fill=fill, outline="")
        caption = ("16x16 - nothing drawn" if blank
                   else f"16x16 - cell {e.box.k} px")
        self.create_text(1, features.GRID * self.cell + 9, anchor="w",
                         text=caption, fill=Palette.TEXT_FAINT,
                         font=(self.mono, 7))


class FeatureLedPanel(tk.Canvas):
    """The nine input LEDs in feature mode: named, with what each measured.

    ``set_bits`` loads the frame dark and ``light`` turns one on as stage 1
    latches it, in step with the neuron graph's inputs. A row reads
    ``name  value >= threshold``.
    """

    PITCH = 13

    def __init__(self, master: tk.Misc, *, width: int = 150, **kwargs) -> None:
        super().__init__(master, width=width,
                         height=features.N_FEATURES * self.PITCH + 8,
                         bg=Palette.PANEL, highlightthickness=0, **kwargs)
        self.width = width
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.bits = np.zeros(N_INPUTS, dtype=int)
        self.values: np.ndarray | None = None
        self.on_states = [False] * N_INPUTS
        self.highlighted: set[int] = set()
        self.render()

    def set_values(self, values: Sequence[int] | None) -> None:
        self.values = None if values is None else np.asarray(values, dtype=int)
        self.render()

    def set_bits(self, bits: Sequence[int] | None) -> None:
        self.bits = (np.zeros(N_INPUTS, dtype=int) if bits is None
                     else np.asarray(bits, dtype=int).reshape(-1))
        self.on_states = [False] * N_INPUTS
        self.render()

    def light(self, index: int) -> None:
        self.on_states[index] = True
        self.render()

    def light_all(self) -> None:
        self.on_states = [bool(b) for b in self.bits]
        self.render()

    def set_highlight(self, indices: Iterable[int]) -> None:
        self.highlighted = set(indices)
        self.render()

    def render(self) -> None:
        self.delete("all")
        r = 4
        for i, f in enumerate(features.FEATURES):
            y = 6 + i * self.PITCH + r
            on = self.on_states[i]
            if i in self.highlighted:
                self.create_rectangle(1, y - r - 2, self.width - 1, y + r + 2,
                                      outline=Palette.CYAN, dash=(3, 3))
            self.create_oval(6 - r, y - r, 6 + r, y + r,
                             fill=Palette.LED_ON if on else Palette.LED_OFF,
                             outline=Palette.LED_ON_EDGE if on else Palette.LED_OFF_EDGE)
            self.create_text(16, y, anchor="w", text=f.name,
                             fill=Palette.TEXT if on else Palette.TEXT_DIM,
                             font=(self.mono, 8))
            if self.values is not None:
                reading = (f"{f.describe(int(self.values[i]))} >= "
                           f"{f.describe(f.threshold)}")
                self.create_text(self.width - 3, y, anchor="e", text=reading,
                                 fill=Palette.TEXT_DIM if self.bits[i]
                                 else Palette.TEXT_FAINT,
                                 font=(self.mono, 7))


# --------------------------------------------------------------------------
# The relay board - the Relay Hardware tab
# --------------------------------------------------------------------------


class RelayBoardView(tk.Canvas):
    """The relay hardware: nineteen relays in three ranks, drawn as machinery.

    Signal order, top to bottom::

        9 input relays   latch the frame the host shifts out
        9 weight relays  one per pixel; their contacts form the ladder
        contact ladder   no coil - the rails a border miss moves current
                         between, and the centre relay's NC veto
        output relay     pulls in if current gets through; drives the lamp

    Every relay is drawn as a real device - coil, pivoted armature, moving
    contact, fixed contacts - because "a relay" as an abstract box teaches
    nothing about why the machine clicks.  Colour carries state:

    ==============  ===============================================
    grey            de-energised, contact open
    amber           energised, contact closed
    red             energised inhibitory relay (negative weight)
    cyan            part of the highlighted computation path
    ==============  ===============================================

    The view owns no timing. :mod:`ui` applies an event to the
    :class:`~relay.RelayNetwork` and calls :meth:`refresh`.
    """

    WIDTH = 556

    # -- input rank ------------------------------------------------------
    IN_Y = 26
    IN_H = 42
    IN_GAP = 4

    # -- weight rank -----------------------------------------------------
    CARD_W = 170
    CARD_H = 68
    CARD_GAP_X = 9
    CARD_GAP_Y = 6
    GRID_X = 12

    # -- stages below ----------------------------------------------------
    LADDER_GAP, LADDER_H = 12, 96
    LAMP_GAP, LAMP_R = 30, 18
    #: Strip at the bottom of the canvas carrying the board statistics,
    #: kept inside the canvas so it costs no extra widget height.
    STATS_H = 34

    def __init__(self, master: tk.Misc, network: RelayNetwork, **kwargs) -> None:
        self.grid_y = self.IN_Y + self.IN_H + 18
        grid_bottom = (self.grid_y + GRID_SIZE * self.CARD_H
                       + (GRID_SIZE - 1) * self.CARD_GAP_Y)
        self.ladder_y0 = grid_bottom + self.LADDER_GAP
        self.ladder_y1 = self.ladder_y0 + self.LADDER_H
        self.out_y = self.ladder_y1 + self.LAMP_GAP
        self.stats_y = self.out_y + self.LAMP_R + 22
        self.height = self.stats_y + self.STATS_H

        super().__init__(master, width=self.WIDTH, height=self.height,
                         bg=Palette.BG, highlightthickness=0, **kwargs)
        self.network = network
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)

        self._flashing: set[int] = set()
        self._flashing_inputs: set[int] = set()
        self._threshold_flash = False
        self.stats = None
        self.show_path = False
        self.show_wiring = False
        self.path_indices: tuple[int, ...] = ()
        #: The digit the output lamp answers for.
        self.target = "0"
        #: The digipot program when the board is reprogrammed, else ``None``
        #: for the hard-wired ladder. It only changes what is drawn between
        #: the weight rank and the output relay.
        self.pots = None

        # The board lives on a tab of its own: while it is hidden, refresh()
        # skips the work, and it catches up the moment it is shown.
        self.bind("<Map>", lambda _e: self.refresh())
        self.refresh()

    # -- geometry ---------------------------------------------------------

    def card_origin(self, index: int) -> tuple[float, float]:
        r, c = divmod(index, GRID_SIZE)
        x = self.GRID_X + c * (self.CARD_W + self.CARD_GAP_X)
        y = self.grid_y + r * (self.CARD_H + self.CARD_GAP_Y)
        return x, y

    def input_origin(self, index: int) -> tuple[float, float]:
        span = self.WIDTH - 2 * self.GRID_X
        width = (span - (N_INPUTS - 1) * self.IN_GAP) / N_INPUTS
        return self.GRID_X + index * (width + self.IN_GAP), self.IN_Y

    @property
    def input_width(self) -> float:
        span = self.WIDTH - 2 * self.GRID_X
        return (span - (N_INPUTS - 1) * self.IN_GAP) / N_INPUTS

    # -- transient effects ------------------------------------------------

    def flash_relay(self, index: int) -> None:
        """Briefly highlight a weight relay as its armature slams shut."""
        self._flashing.add(index)
        self.after(120, lambda: (self._flashing.discard(index), self.refresh()))
        self.refresh()

    def flash_input(self, index: int) -> None:
        self._flashing_inputs.add(index)
        self.after(120, lambda: (self._flashing_inputs.discard(index),
                                 self.refresh()))
        self.refresh()

    def flash_threshold(self) -> None:
        self._threshold_flash = True
        self.after(200, lambda: (setattr(self, "_threshold_flash", False),
                                 self.refresh()))
        self.refresh()

    def set_path(self, visible: bool, indices: Iterable[int] = ()) -> None:
        """Educational Mode: trace the live signal path."""
        self.show_path = bool(visible)
        self.path_indices = tuple(indices)
        self.refresh()

    def set_stats(self, stats, *, redraw: bool = True) -> None:
        """Adopt fresh board statistics for the strip along the bottom.

        Pass ``redraw=False`` when the caller is about to repaint the board
        anyway - during propagation the stats are updated on every event, and
        a second full render per event would be wasted work.
        """
        self.stats = stats
        if redraw:
            self.refresh()

    def set_program(self, target: str, pots=None) -> None:
        """Show the ladder (``pots=None``) or a digipot program for *target*."""
        self.target = target
        self.pots = pots
        self.refresh()

    def set_wiring(self, visible: bool) -> None:
        """Show the copper between ranks, lit where current is flowing."""
        self.show_wiring = bool(visible)
        self.refresh()

    # -- a relay, drawn as machinery --------------------------------------

    def _draw_relay_body(self, x0: float, y0: float, w: float, h: float, *,
                         energised: bool, accent: str, flashing: bool,
                         compact: bool = False) -> None:
        """Coil, pivoted armature, moving contact, fixed contacts.

        Proportional to the box, so the input rank can be drawn small and the
        weight rank large from the same code and they still read as the same
        kind of object.
        """
        edge = Palette.AMBER_EDGE if flashing else accent
        idle = Palette.RELAY_IDLE_EDGE

        # --- coil: a bobbin with windings -------------------------------
        cx0 = x0 + 0.06 * w
        cx1 = cx0 + 0.20 * w
        cy0 = y0 + 0.16 * h
        cy1 = cy0 + 0.44 * h
        self.create_rectangle(cx0, cy0, cx1, cy1,
                              fill=Palette.AMBER_DIM if energised else Palette.PANEL_ALT,
                              outline=accent if energised else idle)
        turns = 2 if compact else 3
        for k in range(turns):
            wy = cy0 + (cy1 - cy0) * (k + 0.5) / turns
            self.create_arc(cx0 + 1, wy - 3, cx1 - 1, wy + 3,
                            start=0, extent=180, style=tk.ARC,
                            outline=Palette.AMBER if energised else idle)

        # --- pivot post and armature ------------------------------------
        pivot_x = x0 + 0.40 * w
        pivot_y = y0 + 0.62 * h
        self.create_line(pivot_x, pivot_y, pivot_x, y0 + 0.88 * h,
                         fill=Palette.WIRE, width=1)
        self.create_oval(pivot_x - 2, pivot_y - 2, pivot_x + 2, pivot_y + 2,
                         fill=Palette.WIRE, outline="")

        fixed_x = x0 + 0.72 * w
        far_x = x0 + 0.92 * w
        contact_y = y0 + 0.22 * h
        open_y = y0 + 0.44 * h

        # The armature swings up onto the fixed contact when the coil pulls.
        tip_y = contact_y if energised else open_y
        self.create_line(pivot_x, pivot_y, fixed_x, tip_y,
                         fill=edge if energised else idle,
                         width=3 if energised else 2)

        # --- fixed contacts ---------------------------------------------
        for px in (fixed_x, far_x):
            self.create_oval(px - 2.5, contact_y - 2.5, px + 2.5, contact_y + 2.5,
                             fill=accent if energised else idle, outline="")
        if energised:
            self.create_line(fixed_x, contact_y, far_x, contact_y,
                             fill=edge, width=3)

        # --- current flow, as beads on the wire --------------------------
        if energised and not compact:
            for k in range(3):
                bx = fixed_x + (far_x - fixed_x) * (k + 0.5) / 3
                self.create_oval(bx - 1.4, contact_y - 1.4,
                                 bx + 1.4, contact_y + 1.4,
                                 fill=Palette.AMBER_EDGE, outline="")

    # -- drawing ----------------------------------------------------------

    def refresh(self) -> None:
        """Redraw the whole board from :attr:`network` state.

        Nothing is drawn while the board is off screen - it is the most
        expensive view, and it redraws on being mapped.
        """
        if not self.winfo_ismapped():
            return
        self.delete("all")
        self._draw_header()
        if self.show_wiring:
            self._draw_wiring()
        for i in range(N_INPUTS):
            self._draw_input_relay(i)
        for i in range(N_INPUTS):
            self._draw_weight_relay(i)
        if self.pots is None:
            self._draw_ladder()
        else:
            self._draw_summing_node()
        self._draw_output()
        self._draw_stats()

    def _draw_header(self) -> None:
        self.create_text(self.GRID_X, 12, anchor="w",
                         text=f"RELAY BOARD  -  {self.network.relay_count} RELAYS",
                         fill=Palette.TEXT_DIM, font=(self.sans, 9, "bold"))
        stage = self.network.current_stage
        self.create_text(self.WIDTH - self.GRID_X, 12, anchor="e",
                         text=f"STAGE {stage}/5" if stage else "IDLE",
                         fill=Palette.AMBER if stage else Palette.TEXT_FAINT,
                         font=(self.mono, 9, "bold"))
        self.create_text(self.GRID_X, self.IN_Y - 7, anchor="w",
                         text="INPUT RANK  KI1..KI9",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        self.create_text(self.GRID_X, self.grid_y - 9, anchor="w",
                         text="WEIGHT RANK  K1..K9",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))

    def _draw_wiring(self) -> None:
        """Copper between the ranks, lit where current is actually flowing."""
        live = Palette.WIRE_PATH
        dead = Palette.WIRE
        width_in = self.input_width

        for i in range(N_INPUTS):
            ix, iy = self.input_origin(i)
            cx, cy = self.card_origin(i)
            energised = self.network.input_relays[i].energized
            self.create_line(ix + width_in / 2, iy + self.IN_H,
                             ix + width_in / 2, iy + self.IN_H + 9,
                             cx + self.CARD_W * 0.15, self.grid_y - 5,
                             cx + self.CARD_W * 0.15, cy,
                             fill=live if energised else dead,
                             width=2 if energised else 1, smooth=True)

        for i in range(N_INPUTS):
            cx, cy = self.card_origin(i)
            closed = self.network.relays[i].energized
            self.create_line(cx + self.CARD_W - 10, cy + self.CARD_H,
                             cx + self.CARD_W - 10, self.ladder_y0,
                             fill=live if closed else dead,
                             width=2 if closed else 1)

    def _draw_input_relay(self, index: int) -> None:
        relay = self.network.input_relays[index]
        x0, y0 = self.input_origin(index)
        w, h = self.input_width, self.IN_H
        energised = relay.energized
        flashing = index in self._flashing_inputs
        on_path = self.show_path and index in self.path_indices

        accent = Palette.LED_ON if energised else Palette.RELAY_IDLE
        body = "#18271e" if energised else Palette.PANEL

        if on_path:
            rounded_rect(self, x0 - 2, y0 - 2, x0 + w + 2, y0 + h + 2,
                         radius=6, fill="", outline=Palette.CYAN, width=2)
        rounded_rect(self, x0, y0, x0 + w, y0 + h, radius=5, fill=body,
                     outline=Palette.AMBER_EDGE if flashing else accent,
                     width=2 if energised else 1)
        self._draw_relay_body(x0, y0 - 6, w, h, energised=energised,
                              accent=accent, flashing=flashing, compact=True)
        self.create_text(x0 + w / 2, y0 + h - 8,
                         text=f"KI{index + 1}",
                         fill=Palette.TEXT if energised else Palette.TEXT_FAINT,
                         font=(self.mono, 7, "bold"))

    def _draw_weight_relay(self, index: int) -> None:
        relay = self.network.relays[index]
        x0, y0 = self.card_origin(index)
        x1, y1 = x0 + self.CARD_W, y0 + self.CARD_H

        energised = relay.energized
        inhibiting = relay.state is RelayState.INHIBITED
        flashing = index in self._flashing
        on_path = self.show_path and index in self.path_indices

        if energised:
            accent = Palette.RED if inhibiting else Palette.AMBER
            body = "#2a1c1c" if inhibiting else "#2a2418"
        else:
            accent = Palette.RELAY_IDLE
            body = Palette.PANEL

        if on_path:
            rounded_rect(self, x0 - 3, y0 - 3, x1 + 3, y1 + 3, radius=9,
                         fill="", outline=Palette.CYAN, width=2)
        rounded_rect(self, x0, y0, x1, y1, radius=7, fill=body,
                     outline=Palette.AMBER_EDGE if flashing else
                     (accent if energised else Palette.EDGE),
                     width=2 if energised else 1)

        self._draw_relay_body(x0, y0 - 2, self.CARD_W, self.CARD_H * 0.66,
                              energised=energised, accent=accent,
                              flashing=flashing)

        self.create_text(x0 + 10, y1 - 26, anchor="w", text=relay.name,
                         fill=Palette.TEXT if energised else Palette.TEXT_DIM,
                         font=(self.mono, 11, "bold"))
        self.create_text(x0 + 44, y1 - 25, anchor="w",
                         text=f"/{relay.pixel_name}",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 8))
        self.create_text(x0 + 10, y1 - 10, anchor="w",
                         text=f"w {relay.weight:+.3f}",
                         fill=Palette.RED if relay.weight < 0 else Palette.BLUE,
                         font=(self.mono, 9))
        self.create_text(x1 - 10, y1 - 26, anchor="e",
                         text="CLOSED" if energised else "OPEN",
                         fill=accent if energised else Palette.TEXT_FAINT,
                         font=(self.mono, 8, "bold"))
        self.create_text(x1 - 10, y1 - 10, anchor="e",
                         text=f"{relay.contribution:+.3f}",
                         fill=Palette.TEXT if energised else Palette.TEXT_FAINT,
                         font=(self.mono, 8))

    def _draw_ladder(self) -> None:
        """The contact ladder: which rail is live after each border stage.

        Nothing here has a coil. Each cell is one border relay's two poles,
        and its letter is the rail still carrying current after it: A (no
        miss yet), B (one miss) or nothing. A relay that has not pulled in
        reads as a miss - which is what the copper sees - so the rails come
        alive one by one as the weight rank lands. The centre relay's NC
        contact sits after the last stage. The wiring, not a comparator, is
        the threshold.
        """
        relays = self.network.relays
        verdict = self.network.verdict
        rails = ladder_rails([r.energized for r in relays])
        centre_open = relays[CENTER_INDEX].energized
        through = bool(rails[-1]) and not centre_open
        settling = any(r.energized for r in self.network.all_relays)

        x0, x1 = self.GRID_X, self.WIDTH - self.GRID_X
        y0, y1 = self.ladder_y0, self.ladder_y1
        if self._threshold_flash:
            rounded_rect(self, x0 - 6, y0 - 6, x1 + 6, y1 + 6, radius=12,
                         fill="", outline=Palette.AMBER_EDGE, width=3)
        if self.show_path and verdict.evaluated:
            rounded_rect(self, x0 - 3, y0 - 3, x1 + 3, y1 + 3, radius=9,
                         fill="", outline=Palette.CYAN, width=2)
        rounded_rect(self, x0, y0, x1, y1, radius=7, fill=Palette.PANEL,
                     outline=Palette.EDGE, width=1)
        self.create_text(x0 + 12, y0 + 12, anchor="w", text="CONTACT LADDER",
                         fill=Palette.TEXT_DIM, font=(self.sans, 9, "bold"))
        self.create_text(x1 - 12, y0 + 12, anchor="e",
                         text="no coil  -  the wiring is the threshold",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))

        # Eight border stages, then the centre relay's veto.
        names = [RELAY_NAMES[i] for i in BORDER_INDICES] + [RELAY_NAMES[CENTER_INDEX]]
        gap = 6
        width = (x1 - x0 - 24 - (len(names) - 1) * gap) / len(names)
        cy0, cy1 = y0 + 22, y0 + 58
        for k, name in enumerate(names):
            cx0 = x0 + 12 + k * (width + gap)
            if k < len(BORDER_INDICES):
                rail = rails[k]
                colour = (Palette.LED_ON if rail == "A" else
                          Palette.AMBER if rail == "B" else None)
                letter = rail or "·"
                caption = name
            else:
                colour = Palette.RED if centre_open else Palette.LED_ON
                letter = "open" if centre_open else "shut"
                caption = f"{name} NC"
            rounded_rect(self, cx0, cy0, cx0 + width, cy1, radius=5,
                         fill=Palette.PANEL_ALT,
                         outline=colour or Palette.EDGE,
                         width=2 if colour else 1)
            self.create_text(cx0 + width / 2, cy0 + 8, text=caption,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))
            self.create_text(cx0 + width / 2, cy0 + 23, text=letter,
                             fill=colour or Palette.TEXT_FAINT,
                             font=(self.mono, 12 if len(letter) == 1 else 8,
                                   "bold"))

        # What the settled contacts say, in the neuron's integer form.
        if verdict.evaluated:
            ints, fire_at = integer_form([r.weight for r in relays],
                                         self.network.bias)
            total = sum(w * r.input_bit for w, r in zip(ints, relays))
            reason = (f"rail {rails[-1]} reaches K10" if through else
                      "centre lit: K5's NC contact is open" if centre_open else
                      "two border misses: no rail survives")
            text = (f"{reason}   •   integer form Σ = {total} "
                    f"{'≥' if total >= fire_at else '<'} {fire_at}   →   "
                    f"{'FIRE' if verdict.fired else 'HOLD'}")
            colour = Palette.LED_ON if verdict.fired else Palette.RED
        elif settling:
            text = "settling  -  a contact that has not closed counts as a miss"
            colour = Palette.TEXT_DIM
        else:
            text, colour = "at rest", Palette.TEXT_FAINT
        self.create_text((x0 + x1) / 2, y1 - 17, text=text, fill=colour,
                         font=(self.mono, 8, "bold"))

    def _draw_summing_node(self) -> None:
        """The reprogrammed build: digipot wipers summed into one node.

        Each cell is one pot channel, showing its signed code - steps from
        the 2.5 V mid-rail, so the sign is the weight's sign. A weight
        channel reaches the node only through its relay's contact, so it
        lights when that relay closes; the bias channels are always in. The
        comparator then takes the sign of the sum.
        """
        pots = self.pots
        relays = self.network.relays
        verdict = self.network.verdict
        closed = [r.energized for r in relays]
        settling = any(r.energized for r in self.network.all_relays)

        x0, x1 = self.GRID_X, self.WIDTH - self.GRID_X
        y0, y1 = self.ladder_y0, self.ladder_y1
        if self._threshold_flash:
            rounded_rect(self, x0 - 6, y0 - 6, x1 + 6, y1 + 6, radius=12,
                         fill="", outline=Palette.AMBER_EDGE, width=3)
        if self.show_path and verdict.evaluated:
            rounded_rect(self, x0 - 3, y0 - 3, x1 + 3, y1 + 3, radius=9,
                         fill="", outline=Palette.CYAN, width=2)
        rounded_rect(self, x0, y0, x1, y1, radius=7, fill=Palette.PANEL,
                     outline=Palette.EDGE, width=1)
        self.create_text(x0 + 12, y0 + 12, anchor="w",
                         text="DIGIPOT SUMMING NODE",
                         fill=Palette.TEXT_DIM, font=(self.sans, 9, "bold"))
        self.create_text(x1 - 12, y0 + 12, anchor="e",
                         text="3x MCP4461  -  comparator at 2.5 V",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))

        cells = [(RELAY_NAMES[i], pots.weight_codes[i], closed[i])
                 for i in range(N_INPUTS)]
        cells.append(("BIAS", pots.bias_steps, True))
        gap = 5
        width = (x1 - x0 - 24 - (len(cells) - 1) * gap) / len(cells)
        cy0, cy1 = y0 + 22, y0 + 58
        for k, (name, code, live) in enumerate(cells):
            cx0 = x0 + 12 + k * (width + gap)
            sign = Palette.RED if code < 0 else Palette.BLUE
            rounded_rect(self, cx0, cy0, cx0 + width, cy1, radius=5,
                         fill=Palette.PANEL_ALT,
                         outline=sign if live else Palette.EDGE,
                         width=2 if live else 1)
            self.create_text(cx0 + width / 2, cy0 + 8, text=name,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))
            self.create_text(cx0 + width / 2, cy0 + 23, text=f"{code:+d}",
                             fill=sign if live else Palette.TEXT_FAINT,
                             font=(self.mono, 10 if abs(code) < 1000 else 8,
                                   "bold"))

        # The node as it stands: what the closed contacts put on it so far.
        steps = pots.node_steps(closed)
        mv = pots.node_mv(closed)
        if verdict.evaluated:
            text = (f"node  Σ = {steps:+d} steps  ({mv:+.1f} mV)   →   "
                    f"comparator {'FIRE' if verdict.fired else 'HOLD'}")
            colour = Palette.LED_ON if verdict.fired else Palette.RED
        elif settling:
            text = f"settling  -  Σ = {steps:+d} steps so far, bias included"
            colour = Palette.TEXT_DIM
        else:
            text = "wipers set over I2C  -  a closed contact joins the node"
            colour = Palette.TEXT_FAINT
        self.create_text((x0 + x1) / 2, y1 - 17, text=text, fill=colour,
                         font=(self.mono, 8, "bold"))

    def _draw_output(self) -> None:
        lamp = self.network.output_lamp
        mid = self.WIDTH / 2
        y = self.out_y
        r = self.LAMP_R

        self.create_line(mid, self.ladder_y1, mid, y - r - 5,
                         fill=Palette.LED_ON if lamp.lit else Palette.WIRE,
                         width=3, arrow=tk.LAST)

        # The output relay sits beside its lamp, so the nineteenth relay is
        # visible rather than implied.
        self._draw_relay_body(mid - 148, y - 26, 70, 52,
                              energised=lamp.lit,
                              accent=Palette.LED_ON if lamp.lit
                              else Palette.RELAY_IDLE,
                              flashing=False, compact=True)
        self.create_text(mid - 113, y + 22, text="K10",
                         fill=Palette.TEXT_DIM if lamp.lit else Palette.TEXT_FAINT,
                         font=(self.mono, 7, "bold"))

        if self.show_path and lamp.latched:
            self.create_oval(mid - r - 9, y - r - 9, mid + r + 9, y + r + 9,
                             outline=Palette.CYAN, width=2, dash=(3, 3))
        if lamp.lit:
            self.create_oval(mid - r - 7, y - r - 7, mid + r + 7, y + r + 7,
                             fill=Palette.LED_HALO, outline="")
        self.create_oval(mid - r, y - r, mid + r, y + r,
                         fill=Palette.LED_ON if lamp.lit else Palette.LED_OFF,
                         outline=Palette.LED_ON_EDGE if lamp.lit
                         else Palette.LED_OFF_EDGE, width=2)

        if lamp.latched:
            text = (f'OUTPUT = 1   "{self.target}" DETECTED' if lamp.lit
                    else f'OUTPUT = 0   NOT A "{self.target}"')
            colour = Palette.LED_ON if lamp.lit else Palette.TEXT_DIM
        else:
            text, colour = "OUTPUT LAMP", Palette.TEXT_FAINT
        self.create_text(mid, y + r + 13, text=text, fill=colour,
                         font=(self.mono, 10, "bold"))


    def _draw_stats(self) -> None:
        """Board statistics along the bottom edge of the canvas."""
        y = self.stats_y
        self.create_line(self.GRID_X, y - 6, self.WIDTH - self.GRID_X, y - 6,
                         fill=Palette.EDGE)
        if self.stats is None:
            self.create_text(self.GRID_X, y + 12, anchor="w",
                             text="board idle  -  press CLASSIFY to energise it",
                             fill=Palette.TEXT_FAINT, font=(self.mono, 8))
            return
        rows = self.stats.rows()
        columns = 4
        span = (self.WIDTH - 2 * self.GRID_X) / columns
        for n, (label, value) in enumerate(rows):
            col, row = n % columns, n // columns
            x = self.GRID_X + col * span
            ty = y + 4 + row * 17
            self.create_text(x, ty, anchor="w", text=label.upper(),
                             fill=Palette.TEXT_FAINT, font=(self.mono, 6))
            # Right-aligned to the column edge, so a wider value grows back
            # towards its own label instead of over the next column.
            self.create_text(x + span - 12, ty, anchor="e", text=value,
                             fill=Palette.AMBER, font=(self.mono, 7, "bold"))


# --------------------------------------------------------------------------
# The arithmetic, stage by stage - the Neuron tab
# --------------------------------------------------------------------------


class NeuronInternalsView(ttk.Frame):
    """Live arithmetic readout, revealed stage by stage.

    What is visible is tied to the animation stage, so the numbers appear in
    step with the relays that produce them:

    ======  ==================================================
    stage   revealed
    ======  ==================================================
    1       input vector
    2       weights and per-relay weighted contributions
    3       the running sum, one term at a time
    4       bias, threshold and final score
    5       sigmoid output and the classification
    ======  ==================================================
    """

    def __init__(self, master: tk.Misc, **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.mono = pick_font(MONO_PREFERENCE, master)

        # 16 lines requested; it stretches to whatever the column allows.
        self.text = tk.Text(self, width=38, height=16, bg=Palette.PANEL_ALT,
                            fg=Palette.TEXT, relief=tk.FLAT, wrap=tk.NONE,
                            font=(self.mono, 9), padx=10, pady=8,
                            insertwidth=0, cursor="arrow")
        scroll = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)

        self.text.tag_configure("head", foreground=Palette.TEXT_DIM,
                                font=(self.mono, 9, "bold"), spacing1=6)
        self.text.tag_configure("dim", foreground=Palette.TEXT_FAINT)
        self.text.tag_configure("value", foreground=Palette.TEXT)
        self.text.tag_configure("pos", foreground=Palette.BLUE)
        self.text.tag_configure("neg", foreground=Palette.RED)
        self.text.tag_configure("amber", foreground=Palette.AMBER)
        self.text.tag_configure("green", foreground=Palette.LED_ON,
                                font=(self.mono, 10, "bold"))
        self.text.tag_configure("red", foreground=Palette.RED,
                                font=(self.mono, 10, "bold"))
        self.text.tag_configure("path", background="#123840")
        self.text.configure(state=tk.DISABLED)

        #: What each input is called when it is not a pixel: the features.
        self.input_names: Sequence[str] | None = None
        self.show_placeholder()

    def set_input_names(self, names: Sequence[str] | None) -> None:
        """Name the nine inputs (feature mode), or ``None`` for the pixels."""
        self.input_names = None if names is None else tuple(names)

    # -- helpers ----------------------------------------------------------

    def _write(self, content: str, *tags: str) -> None:
        self.text.insert(tk.END, content, tags if tags else ())

    def show_placeholder(self) -> None:
        """Idle message shown before the first classification."""
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)
        self._write("NEURON INTERNALS\n", "head")
        self._write("\nDraw a pattern and press CLASSIFY.\n\n", "dim")
        self._write("Every number below appears in step with the\n"
                    "relay stage that physically produces it.\n", "dim")
        self.text.configure(state=tk.DISABLED)

    # -- main render ------------------------------------------------------

    def render(self, trace: ForwardTrace, stage: int,
               settled: Mapping[int, float] | None = None,
               highlight: Iterable[int] = (),
               population: tuple[int, Sequence[float]] | None = None) -> None:
        """Redraw the readout for *trace* at animation *stage*.

        *settled* maps each relay whose contact has settled to what the
        running sum read as it landed.  It is a mapping rather than a count
        because real coils do not pull in together, so contacts arrive out of
        index order.

        *population* is ``(images, share per digit)`` for this 3x3 pattern
        in real handwriting. Shown with the verdict, it is the resolution
        limit made concrete: when two digits share the pattern, no weights
        can separate them.
        """
        settled = dict(settled or {})
        highlight = set(highlight)
        self.text.configure(state=tk.NORMAL)
        self.text.delete("1.0", tk.END)

        # --- stage 1: input vector ---------------------------------------
        self._write("INPUT VECTOR  x\n", "head")
        names = self.input_names
        if stage >= 1:
            self._write("  " + trace.format_vector() + "\n", "value")
            if names is not None:
                # Features are not a picture: say which ones fired.
                lit = [n for n, b in zip(names, trace.inputs) if b]
                self._write("  lit: " + (", ".join(lit) or "none") + "\n", "dim")
            else:
                # The same nine bits as a picture, so the vector and the frame
                # the user drew can be compared without counting commas.
                for line in bits_to_ascii(trace.inputs).splitlines():
                    self._write("    " + line + "\n", "dim")
        else:
            self._write("  awaiting latch\n", "dim")

        # --- stage 2: weights --------------------------------------------
        self._write("WEIGHTS  w\n", "head")
        if stage >= 2 and names is not None:
            for r in range(GRID_SIZE):
                row = "  ".join(f"{names[i]:<5}{trace.weights[i]:+5.2f}"
                                for i in range(r * GRID_SIZE, (r + 1) * GRID_SIZE))
                self._write("  " + row + "\n", "value")
        elif stage >= 2:
            # Laid out on the pixel grid rather than as a flat 49-character
            # vector: narrower, and it shows the ring-around-a-veto shape.
            for r in range(GRID_SIZE):
                row = "  ".join(f"{trace.weights[r * GRID_SIZE + c]:+6.3f}"
                                for c in range(GRID_SIZE))
                self._write("   " + row + "\n", "value")
        else:
            self._write("  relays not yet energised\n", "dim")

        # --- stage 2/3: contributions and running sum --------------------
        self._write("WEIGHTED CONTRIBUTIONS\n", "head")
        if stage >= 2:
            self._write("  relay  x   ×  w        =  term      Σ\n", "dim")
            for i in range(N_INPUTS):
                bit = int(trace.inputs[i])
                weight = trace.weights[i]
                term = trace.contributions[i]
                summed = stage >= 3 and i in settled
                row_tag = "path" if i in highlight else None

                label = RELAY_NAMES[i] if names is None else names[i]
                prefix = f"  {label:<5} {bit}   × "
                self._write(prefix, *(t for t in (row_tag,) if t))
                self._write(f"{weight:+7.3f}",
                            *(t for t in ("neg" if weight < 0 else "pos", row_tag) if t))
                self._write(f"  = {term:+8.3f}",
                            *(t for t in ("value" if bit else "dim", row_tag) if t))
                if summed:
                    self._write(f"  {settled[i]:+8.3f}\n",
                                *(t for t in ("amber", row_tag) if t))
                else:
                    self._write("  " + "-" * 8 + "\n",
                                *(t for t in ("dim", row_tag) if t))
        else:
            self._write("  relays not yet energised\n", "dim")

        # --- stage 3: totals ---------------------------------------------
        self._write("RUNNING SUM\n", "head")
        if stage >= 3:
            partial = max(settled.values(), key=abs, default=0.0) if settled else 0.0
            expected = int(trace.inputs.sum())
            complete = stage > 3 or len(settled) >= expected
            label = ("Σ w·x" if complete
                     else f"Σ ({len(settled)} of {expected} contacts)")
            self._write(f"  {label:<16} {partial:+9.4f}\n", "amber")
        else:
            self._write("  no contacts settled yet\n", "dim")

        # --- stage 4: bias / threshold / score ---------------------------
        self._write("BIAS & THRESHOLD\n", "head")
        if stage >= 4:
            self._write(f"  bias  b          {trace.bias:+9.4f}\n", "value")
            self._write(f"  threshold  -b    {trace.sum_threshold:+9.4f}\n", "value")
            self._write(f"  fires when Σ >  {trace.sum_threshold:+9.4f}\n", "dim")
            self._write("FINAL SCORE  z = Σ + b\n", "head")
            self._write(f"  z                {trace.logit:+9.4f}\n",
                        "green" if trace.logit > 0 else "red")
            margin = trace.weighted_sum - trace.sum_threshold
            self._write(f"  margin over θ   {margin:+9.4f}\n",
                        "pos" if margin > 0 else "neg")
        else:
            self._write("  ladder not yet settled\n", "dim")

        # --- stage 5: activation and verdict -----------------------------
        self._write("SIGMOID OUTPUT\n", "head")
        if stage >= 5:
            self._write(f"  σ(z) = 1/(1+e^-z)  {trace.probability:.6f}\n", "amber")
            self._write("  " + self._bar(trace.probability) + "\n",
                        "green" if trace.fired else "red")
            self._write("CLASSIFICATION\n", "head")
            target = f'"{trace.target}"'
            if trace.fired:
                self._write(f"  DIGIT {target} DETECTED    σ = {trace.probability:.4f}\n",
                            "green")
            else:
                self._write(f"  NOT A {target:<17} σ = {trace.probability:.4f}\n",
                            "red")
            self._write("  decision rule: σ > 0.5  ⇔  z > 0\n", "dim")
            if population is not None:
                self._write_population(*population)
        else:
            self._write("  output relay not yet latched\n", "dim")

        # Keep the newest revealed section in view: as stages 4 and 5
        # add lines, the pane follows the computation down to the verdict.
        self.text.see(tk.END)
        self.text.configure(state=tk.DISABLED)

    def _write_population(self, images: int, shares: Sequence[float]) -> None:
        """How real handwriting that lands on this pattern divides by digit."""
        self._write("MNIST ON THIS PATTERN\n", "head")
        if not images:
            self._write("  no training image lands here\n", "dim")
            return
        self._write(f"  {images} training images:\n", "dim")
        ranked = sorted(enumerate(shares), key=lambda kv: -kv[1])
        for digit, share in ranked[:4]:
            if share < 0.01:
                break
            bar = "█" * max(int(round(share * 20)), 1)
            self._write(f"   {digit}  {bar:<20} {share * 100:5.1f}%\n", "value")

    @staticmethod
    def _bar(value: float, width: int = 26) -> str:
        """A little ASCII meter for the sigmoid, with the 0.5 mark shown.

        Kept short enough to fit the pane without wrapping: two leading spaces
        plus brackets, bar and caption must stay inside the Text widget width.
        """
        filled = int(round(value * width))
        cells = ["█" if i < filled else "·" for i in range(width)]
        midpoint = width // 2
        if cells[midpoint] == "·":
            cells[midpoint] = "|"
        return "[" + "".join(cells) + "]  | = 0.5"


# --------------------------------------------------------------------------
# The datapath block diagram - the FPGA tab
# --------------------------------------------------------------------------


class BlockDiagramView(tk.Canvas):
    """Static block diagram of the datapath, for the FPGA tab.

    Shows the pipeline every implementation shares::

        Input bit -> Weight -> Sum -> Comparator -> Output

    and annotates each block with its PyTorch, FPGA and relay realisation.
    """

    WIDTH = 1180
    HEIGHT = 322

    def __init__(self, master: tk.Misc, **kwargs) -> None:
        super().__init__(master, width=self.WIDTH, height=self.HEIGHT,
                         bg=Palette.BG, highlightthickness=0, **kwargs)
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.sans = pick_font(SANS_PREFERENCE, master)
        self.weights: np.ndarray | None = None
        self.bias: float = 0.0
        self.fixed = None
        self.target = "0"
        self.programmable = False
        self.render()

    def set_parameters(self, weights: Sequence[float], bias: float,
                       fixed=None, *, target: str = "0",
                       programmable: bool = False) -> None:
        """Label the diagram with the actual learned constants.

        *fixed* is an optional :class:`~model.FixedPointModel`; when given, the
        datapath widths shown are the ones really produced by quantisation
        rather than nominal placeholders. *programmable* switches the relay
        realisation from the hard-wired ladder to the digipot build.
        """
        self.weights = np.asarray(weights, dtype=float).reshape(-1)
        self.bias = float(bias)
        self.fixed = fixed
        self.target = target
        self.programmable = programmable
        self.render()

    # -- primitives -------------------------------------------------------

    def _block(self, x0: float, y0: float, x1: float, y1: float, title: str,
               lines: Sequence[str], accent: str) -> None:
        rounded_rect(self, x0, y0, x1, y1, radius=9, fill=Palette.PANEL,
                     outline=accent, width=2)
        self.create_text((x0 + x1) / 2, y0 + 14, text=title, fill=accent,
                         font=(self.sans, 10, "bold"))
        for n, line in enumerate(lines):
            self.create_text((x0 + x1) / 2, y0 + 32 + n * 14, text=line,
                             fill=Palette.TEXT_DIM, font=(self.mono, 8))

    def _arrow(self, x0: float, y: float, x1: float, label: str = "") -> None:
        self.create_line(x0, y, x1, y, fill=Palette.AMBER, width=2, arrow=tk.LAST)
        if label:
            self.create_text((x0 + x1) / 2, y - 12, text=label,
                             fill=Palette.TEXT_FAINT, font=(self.mono, 8))

    # -- layout -----------------------------------------------------------

    def render(self) -> None:
        self.delete("all")
        block_top, block_bottom = 56, 200
        pots = self.programmable
        target = f'"{self.target}"'
        centre_y = (block_top + block_bottom) / 2

        self.create_text(24, 18, anchor="w",
                         text="DATAPATH:  Input Bit → Weight → Sum "
                              "→ Comparator → Output",
                         fill=Palette.TEXT, font=(self.sans, 12, "bold"))
        self.create_text(24, 38, anchor="w",
                         text="One pipeline, three realisations: PyTorch today, "
                              "FPGA fabric next, electromechanical relays finally.",
                         fill=Palette.TEXT_FAINT, font=(self.sans, 9))

        # --- 1. input register -------------------------------------------
        self._block(24, block_top, 194, block_bottom, "INPUT REGISTER",
                    ["pixel[8:0]", "latched on `start`"],
                    Palette.LED_ON)
        for i in range(N_INPUTS):                      # the nine bit cells
            r, c = divmod(i, GRID_SIZE)
            bx = 66 + c * 30
            by = 108 + r * 20
            self.create_rectangle(bx, by, bx + 22, by + 16,
                                  fill=Palette.LED_OFF, outline=Palette.LED_OFF_EDGE)
            self.create_text(bx + 11, by + 8, text=str(i),
                             fill=Palette.TEXT_DIM, font=(self.mono, 8))

        # --- 2. weight stage ----------------------------------------------
        self._arrow(194, centre_y, 256, "9 bits")
        if self.fixed is not None:
            int_bits = self.fixed.weight_bits - self.fixed.frac_bits - 1
            weight_format = f"Q{int_bits}.{self.fixed.frac_bits} fixed point"
            acc_format = f"{self.fixed.acc_bits}-bit signed accumulator"
        else:
            weight_format = "fixed point"
            acc_format = "signed accumulator"

        self._block(256, block_top, 452, block_bottom, "WEIGHT STAGE",
                    ["9 x signed constant", weight_format,
                     "FPGA: LUT, no DSP",
                     "relay: a digipot wiper" if pots else "relay: a ladder contact"],
                    Palette.BLUE)
        if self.weights is not None:
            for i in range(3):
                self.create_text(354, 148 + i * 13,
                                 text=f"W{i} = {self.weights[i]:+.3f}",
                                 fill=Palette.TEXT_FAINT, font=(self.mono, 8))
            self.create_text(354, 148 + 3 * 13, text="...",
                             fill=Palette.TEXT_FAINT, font=(self.mono, 8))

        # --- 3. adder tree -------------------------------------------------
        self._arrow(452, centre_y, 514, "9 terms")
        self._block(514, block_top, 700, block_bottom, "ADDER TREE + BIAS",
                    ["Σ w_i · x_i  + b", "4-level carry-save tree",
                     acc_format,
                     "relay: one summing node" if pots else "relay: A/B miss rails",
                     (f"bias = {self.bias:+.3f}" if self.weights is not None
                      else "bias = b")],
                    Palette.AMBER)

        # --- 4. comparator -------------------------------------------------
        self._arrow(700, centre_y, 762, "acc")
        self._block(762, block_top, 948, block_bottom, "COMPARATOR",
                    ["acc > 0  ?", "sigmoid is monotonic, so",
                     "σ(acc) > 0.5  ⇔  acc > 0",
                     "→ just the sign bit",
                     "no sigmoid in hardware",
                     "relay: comparator IC" if pots else "relay: the ladder's wiring"],
                    Palette.VIOLET)

        # --- 5. output -----------------------------------------------------
        self._arrow(948, centre_y, 1010, "1 bit")
        self._block(1010, block_top, 1156, block_bottom, "OUTPUT REG",
                    ["is_zero", f"1 = digit {target}", f"0 = not a {target}",
                     "drives the lamp"],
                    Palette.LED_ON)

        # --- footer: the three-way mapping ---------------------------------
        y = block_bottom + 20
        rounded_rect(self, 24, y, 1156, y + 96, radius=9,
                     fill=Palette.PANEL_ALT, outline=Palette.EDGE)
        rows = [
            ("stage", "PyTorch", "FPGA (Verilog)", "Electromechanical relay"),
            ("input", "x : Tensor[9]", "reg [8:0] pixel",
             "input rank KI1-KI9"),
            ("weight", "nn.Linear.weight", "signed Q4.12 localparam",
             "digipot code, switched in by K1-K9" if pots
             else "ladder contact: border +1, centre -2"),
            ("sum", "torch.matmul", "carry-save adder tree",
             "wiper currents meet at one node" if pots
             else "A/B rails count border misses"),
            ("bias", "nn.Linear.bias", "constant added into the tree",
             "3 pot channels, gains 8 / 2 / 1" if pots
             else "only two rails wired: fire at 7"),
            ("activation", "torch.sigmoid", "acc > 0 (sign bit)",
             "comparator at 2.5 V drives K10" if pots
             else "current reaches K10, or it does not"),
            ("output", "prob > 0.5", "reg is_zero", "K10 + indicator lamp"),
        ]
        cols = (44, 232, 470, 760)
        for n, row in enumerate(rows):
            ry = y + 12 + n * 12
            head = n == 0
            for cx, cell in zip(cols, row):
                self.create_text(cx, ry, anchor="w", text=cell,
                                 fill=Palette.TEXT_DIM if head else Palette.TEXT_FAINT,
                                 font=(self.mono, 8, "bold") if head else (self.mono, 8))


# --------------------------------------------------------------------------
# The Neuron tab - evidence that the weights were trained, not typed in
# --------------------------------------------------------------------------


class WeightHeatmap(tk.Canvas):
    """The nine learned weights, laid out as the 3x3 image they read.

    Green for excitatory, red for inhibitory, intensity by magnitude.  Drawn
    on the pixel grid rather than as a list because the *shape* of the
    solution - a ring of positives around one strong negative - is the thing
    worth seeing, and nine numbers in a row hide it completely.
    """

    def __init__(self, master: tk.Misc, *, cell: int = 62, gap: int = 6,
                 **kwargs) -> None:
        span = GRID_SIZE * cell + (GRID_SIZE + 1) * gap
        super().__init__(master, width=span, height=span, bg=Palette.PANEL,
                         highlightthickness=0, **kwargs)
        self.cell, self.gap = cell, gap
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.weights: np.ndarray | None = None
        self.labels: Sequence[str] = RELAY_NAMES
        self.render()

    def set_weights(self, weights: Sequence[float] | None,
                    labels: Sequence[str] | None = None) -> None:
        """*labels* name the inputs - the relays by default, or the features."""
        self.weights = (None if weights is None
                        else np.asarray(weights, dtype=float).reshape(-1))
        self.labels = RELAY_NAMES if labels is None else labels
        self.render()

    @staticmethod
    def _shade(value: float, peak: float) -> str:
        """Blend from the dark panel toward green or red by magnitude."""
        if peak <= 0:
            return Palette.LED_OFF
        t = min(abs(value) / peak, 1.0)
        base = (0x1f, 0x2a, 0x33)
        tint = (0x32, 0xe0, 0x70) if value >= 0 else (0xff, 0x5f, 0x56)
        rgb = tuple(int(b + (c - b) * t) for b, c in zip(base, tint))
        return "#%02x%02x%02x" % rgb

    def render(self) -> None:
        self.delete("all")
        peak = (float(np.max(np.abs(self.weights)))
                if self.weights is not None else 0.0)
        for i in range(N_INPUTS):
            r, c = divmod(i, GRID_SIZE)
            x0 = self.gap + c * (self.cell + self.gap)
            y0 = self.gap + r * (self.cell + self.gap)
            value = float(self.weights[i]) if self.weights is not None else 0.0
            rounded_rect(self, x0, y0, x0 + self.cell, y0 + self.cell, radius=6,
                         fill=self._shade(value, peak),
                         outline=Palette.EDGE_BRIGHT)
            if self.weights is None:
                continue
            self.create_text(x0 + self.cell / 2, y0 + self.cell / 2 - 7,
                             text=f"{value:+.2f}", fill=Palette.TEXT,
                             font=(self.mono, 10, "bold"))
            self.create_text(x0 + self.cell / 2, y0 + self.cell / 2 + 10,
                             text=self.labels[i], fill=Palette.TEXT_DIM,
                             font=(self.mono, 7))


class LossCurve(tk.Canvas):
    """Training loss over epochs, drawn natively.

    Linear axis from zero, not log: a log scale would flatter the curve, and
    the honest shape - a fast drop then a long plateau where weight decay
    balances the fit - is the interesting part.
    """

    def __init__(self, master: tk.Misc, *, width: int = 330, height: int = 152,
                 **kwargs) -> None:
        super().__init__(master, width=width, height=height,
                         bg=Palette.PANEL_ALT, highlightthickness=1,
                         highlightbackground=Palette.EDGE, **kwargs)
        self.w, self.h = width, height
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.history: list[float] = []
        self.render()

    def set_history(self, history: Sequence[float] | None) -> None:
        self.history = [float(v) for v in (history or [])]
        self.render()

    def render(self) -> None:
        self.delete("all")
        pad_l, pad_r, pad_t, pad_b = 48, 12, 14, 22
        plot_w = self.w - pad_l - pad_r
        plot_h = self.h - pad_t - pad_b

        for k in range(5):
            y = pad_t + plot_h * k / 4
            self.create_line(pad_l, y, pad_l + plot_w, y,
                             fill=Palette.EDGE, dash=(2, 4))

        if len(self.history) < 2:
            self.create_text(self.w / 2, self.h / 2,
                             text="no training history recorded\n"
                                  "press Retrain to watch it learn",
                             fill=Palette.TEXT_FAINT, font=(self.mono, 8),
                             justify=tk.CENTER)
            return

        top = max(self.history)
        n = len(self.history)
        step = max(n // max(int(plot_w), 1), 1)
        points: list[float] = []
        for x in range(int(plot_w) + 1):
            k = min(int(x / plot_w * (n - 1)), n - 1)
            chunk = self.history[k:k + step] or [self.history[k]]
            value = sum(chunk) / len(chunk)
            points.append(pad_l + x)
            points.append(pad_t + plot_h * (1.0 - value / top))
        self.create_line(*points, fill=Palette.AMBER, width=2)

        for k in range(5):
            value = top * (1 - k / 4)
            self.create_text(pad_l - 6, pad_t + plot_h * k / 4,
                             text=f"{value:.2f}", anchor="e",
                             fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        self.create_text(pad_l, self.h - 7, text="epoch 0", anchor="w",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        self.create_text(pad_l + plot_w, self.h - 7, text=f"{n}", anchor="e",
                         fill=Palette.TEXT_FAINT, font=(self.mono, 7))
        self.create_text(pad_l + plot_w, pad_t + 4,
                         text=f"final {self.history[-1]:.4f}", anchor="e",
                         fill=Palette.AMBER, font=(self.mono, 8, "bold"))


class DatasetBrowser(ttk.Frame):
    """Browse the curated training set one sample at a time.

    Each sample carries the rule that produced its label, so a visitor can
    check the teaching signal instead of taking the labels on trust - which
    is the whole argument that the neuron was taught rather than programmed.
    """

    def __init__(self, master: tk.Misc, samples: Sequence[object],
                 **kwargs) -> None:
        super().__init__(master, **kwargs)
        self.samples = list(samples)
        self.index = 0
        self.mono = pick_font(MONO_PREFERENCE, master)
        self.only_positive: bool | None = None

        self.bitmap = BitmapView(self, cell=32, gap=4)
        self.bitmap.pack(side=tk.LEFT, anchor="n")

        right = ttk.Frame(self)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0))

        self.verdict = ttk.Label(right, text="", style="Verdict.TLabel",
                                 anchor="w")
        self.verdict.pack(fill=tk.X)
        self.family = ttk.Label(right, text="", style="Mono.TLabel", anchor="w")
        self.family.pack(fill=tk.X)
        self.reason = ttk.Label(right, text="", style="Faint.TLabel",
                                anchor="w", justify=tk.LEFT, wraplength=260)
        self.reason.pack(fill=tk.X, pady=(2, 0))

        nav = ttk.Frame(right)
        nav.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(nav, text="◀", width=3,
                   command=lambda: self.step(-1)).pack(side=tk.LEFT)
        ttk.Button(nav, text="▶", width=3,
                   command=lambda: self.step(1)).pack(side=tk.LEFT, padx=(4, 0))
        self.counter = ttk.Label(nav, text="", style="Faint.TLabel")
        self.counter.pack(side=tk.LEFT, padx=(8, 0))
        ttk.Button(nav, text="neg", width=4,
                   command=lambda: self.filter(False)).pack(side=tk.RIGHT)
        ttk.Button(nav, text="pos", width=4,
                   command=lambda: self.filter(True)).pack(side=tk.RIGHT, padx=(0, 4))

        self.show()

    def _visible(self) -> list[object]:
        if self.only_positive is None:
            return self.samples
        return [s for s in self.samples if s.label is self.only_positive]

    def filter(self, positive: bool | None) -> None:
        # Pressing the active filter again clears it, so the buttons toggle.
        self.only_positive = None if self.only_positive is positive else positive
        self.index = 0
        self.show()

    def step(self, delta: int) -> None:
        pool = self._visible()
        if pool:
            self.index = (self.index + delta) % len(pool)
        self.show()

    def show(self) -> None:
        pool = self._visible()
        if not pool:
            return
        sample = pool[self.index % len(pool)]
        self.bitmap.set_bits(sample.bits)
        if sample.label:
            self.verdict.configure(text='LABEL:  "0"', foreground=Palette.LED_ON)
        else:
            self.verdict.configure(text='LABEL:  NOT "0"', foreground=Palette.RED)
        self.family.configure(text=sample.family)
        self.reason.configure(text=sample.reason)
        scope = ("all" if self.only_positive is None
                 else "positives" if self.only_positive else "negatives")
        self.counter.configure(
            text=f"{self.index % len(pool) + 1}/{len(pool)} {scope}")

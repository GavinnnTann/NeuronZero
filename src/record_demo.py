"""
record_demo.py
==============

Record the simulation to an MP4 - what a classification looks like *and*
sounds like.

The obvious approach, screen-recording the live app, fights three things at
once: DPI scaling, capture latency, and audio/video drift from trying to grab
the system mixer.  So this does not screen-record.  Instead it drives the
machine on a **virtual clock**:

* every output frame, it applies the :class:`~relay.RelayEvent` s whose
  timestamps have passed, refreshes the views, moves the neuron graph's
  particles to the frame's time, and grabs the window - so the animation is
  timed by the frame counter, not by how fast the grab was;
* the audio track is mixed from the *same* event timestamps using the same
  WAV cues :class:`~relay.RelaySoundEngine` synthesises, so a relay's click
  lands on the exact frame its armature closes.

Result: deterministic, frame-accurate, and in sync by construction.

Usage::

    python src/record_demo.py                # writes media/relay_demo.mp4
    python src/record_demo.py --out clip.mp4 --fps 30
    python src/record_demo.py --scene ring   # just one scene
    python src/record_demo.py --digits       # reprogram through 0-9
    python src/record_demo.py --tour         # every tab of the dashboard
    python src/record_demo.py --snake        # the neuron playing Snake
    python src/record_demo.py --flappy       # the neuron playing Flappy Bird

``--digits`` records the reprogrammable neuron instead of the ladder: for
each digit the neuron is reprogrammed, a real handwritten MNIST sample of
that digit - the commonest 3x3 shape it takes - is put on the drawing panel,
and the machine classifies it. Two closing takes show the resolution limit:
a "2" that the "3" detector accepts - the commonest 2 at 3x3 is pixel for
pixel the commonest 3 - and an "8" that the "5" detector accepts, one pixel
away from the commonest 5.

``--tour`` walks the dashboard: the overview classifying a "0" and a blob,
the same "0" run again on the Relay Hardware tab so the relays are seen
moving, the Neuron, FPGA and Verification tabs, a digit program on MNIST
handwriting and one on the nine features, and the Snake tab deciding a few
moves.

``--snake`` records the Snake tab alone: every question of a dozen moves
through the neuron, relay clicks and all.

``--flappy`` records the Flappy tab: the relays re-running each time the
bird's nine facts change, in slow motion, then the game at full speed.
"""

from __future__ import annotations

import argparse
import importlib.util
import math
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

import flappy
import snake
from digits import DIGITS, MODE_FEATURES, MODE_PIXELS, DigitLibrary, sample_image
from model import NeuronInference, all_patterns, bits_to_ascii
from relay import CLOCK_TICKS, RelaySoundEngine, board_stats
from flappy_view import FLAPPY_SPEEDS
from snake_view import SNAKE_SPEEDS
from ui import STAGE_NAMES, RelayNeuronApp

SAMPLE_RATE = 44_100

#: Notebook tabs, by position.
OVERVIEW, NEURON, RELAY, FPGA, VERIFY, SNAKE, FLAPPY = range(7)


# --------------------------------------------------------------------------
# Scenes
# --------------------------------------------------------------------------


@dataclass
class Scene:
    """One take: draw something, classify it, hold on the verdict.

    *caption* may name ``{sum}``, ``{theta}``, ``{margin}``, ``{deficit}``,
    ``{lit}`` and ``{verdict}``; they are filled from the trace, so a
    retrain never leaves a caption quoting stale numbers. The caption is
    green when the neuron fires and red when it does not.
    """

    key: str
    caption: str
    stroke: str                      # how to paint it: circle / disc / arc / image
    radius: float = 86.0
    brush: int | None = None
    gap_degrees: float = 0.0
    pre_hold: float = 1.0            # seconds showing the drawing
    post_hold: float = 2.0           # seconds holding the result
    bits: list[int] = field(default_factory=list)
    #: What the neuron is programmed for: ``None`` is the ladder's "0".
    program: int | None = None
    #: How the drawing reaches the neuron, for a digit program.
    inputs: str = MODE_PIXELS
    #: A grayscale drawing for ``stroke="image"``, at the canvas resolution.
    image: np.ndarray | None = None
    #: The tab on screen while it runs.
    tab: int = OVERVIEW


@dataclass
class Visit:
    """A pause on one tab - nothing runs, the particles keep flowing."""

    tab: int
    seconds: float
    caption: str
    #: Something to do once the tab is up, e.g. inspect a cell.
    action: Callable[[RelayNeuronApp], None] | None = None


@dataclass
class SnakePlay:
    """The Snake tab: the neuron deciding *moves* moves, relays and all.

    The game is seeded and played *warmup* moves off camera first, so the
    snake on screen is long enough for its decisions to be interesting.
    """

    moves: int
    caption: str
    pace: int = 1                    # which of SNAKE_SPEEDS, as on the tab
    gap: float = 0.4                 # seconds held on each verdict
    seed: int = 20260927
    warmup: int = 61
    profile: int = 0

    @property
    def speed(self) -> float:
        return SNAKE_SPEEDS[self.pace][1]

    @property
    def seconds(self) -> float:
        """A generous estimate, for sizing the audio track."""
        per_question = 0.016 * self.speed + 0.2 + self.gap
        return 1.0 + self.moves * (2 * per_question + 2 * self.gap)


@dataclass
class FlappyPlay:
    """The Flappy tab: *frames* frames of play, the relays re-running when
    the facts change. The game is seeded and flown *warmup* frames off
    camera first."""

    frames: int
    caption: str
    pace: int = 1                        # which of FLAPPY_SPEEDS, as on the tab
    seed: int = 20260927
    warmup: int = 45
    profile: int = 0

    @property
    def seconds(self) -> float:
        """A generous estimate, for sizing the audio track."""
        speed, gap = FLAPPY_SPEEDS[self.pace][1:]
        per_run = 0.016 * (speed or 1.0) + 0.15
        return 1.0 + self.frames * (gap / 1000 + per_run)


SCENES: tuple[Scene, ...] = (
    Scene("ring",
          'CORRECT  -  a clean "0": eight positive weights sum to Σ = {sum:+.2f}, '
          'clear the threshold θ = {theta:.2f} by {margin:.2f}, and MATCH lights',
          "circle", radius=86),
    Scene("solid",
          "REJECTED  -  filled in: the centre's negative weight pulls Σ down to "
          "{sum:+.2f}, short of θ = {theta:.2f}, so MATCH stays dark",
          "disc", radius=96),
    Scene("broken",
          'REJECTED  -  a sloppy "0": only {lit} inputs lit, and Σ = {sum:+.2f} '
          "falls {deficit:.2f} short of θ",
          "arc", radius=86, gap_degrees=150),
)


def paint(canvas, scene: Scene) -> None:
    """Draw the scene onto the 240x240 surface the way a finger would."""
    centre = canvas.size / 2

    class _Event:
        x = 0.0
        y = 0.0

    def stroke(points) -> None:
        event = _Event()
        event.x, event.y = points[0]
        canvas._on_press(event)
        for x, y in points[1:]:
            event = _Event()
            event.x, event.y = x, y
            canvas._on_drag(event)
        event = _Event()
        event.x, event.y = points[-1]
        canvas._on_release(event)

    if scene.stroke == "image":
        canvas.load_image(scene.image)
    elif scene.stroke == "circle":
        n = 64
        stroke([(centre + scene.radius * math.cos(i * 2 * math.pi / n),
                 centre + scene.radius * math.sin(i * 2 * math.pi / n))
                for i in range(n + 1)])
    elif scene.stroke == "arc":
        span = math.radians(360.0 - scene.gap_degrees)
        start = math.radians(scene.gap_degrees / 2.0)
        n = 56
        stroke([(centre + scene.radius * math.cos(start + span * i / n),
                 centre + scene.radius * math.sin(start + span * i / n))
                for i in range(n + 1)])
    elif scene.stroke == "disc":
        # Concentric rings, so the whole box fills including the centre.
        for ring in np.linspace(scene.radius, 6, 14):
            n = 48
            stroke([(centre + ring * math.cos(i * 2 * math.pi / n),
                     centre + ring * math.sin(i * 2 * math.pi / n))
                    for i in range(n + 1)])


def modal_pattern(library: DigitLibrary, digit: int) -> list[int]:
    """The nine-bit pattern the most training images of *digit* land on."""
    row = int(library.train_counts[:, digit].argmax())
    return [int(b) for b in all_patterns()[row]]


def digit_scenes(library: DigitLibrary) -> list[Scene]:
    """Reprogram through 0-9, then two takes where 3x3 cannot tell digits apart.

    Each digit is shown as real handwriting on its commonest 3x3 shape, so
    the take is typical of the digit rather than picked to flatter the
    detector.
    """
    scenes = []
    for digit in DIGITS:
        bits = modal_pattern(library, digit)
        neuron = library[digit]
        fires = neuron.pots.fires(bits)
        verdict = "DETECTED" if fires else "MISSED"
        scenes.append(Scene(
            f"digit{digit}",
            f'Programmed for "{digit}"  -  a handwritten {digit}: {verdict}'
            f'   (this detector: {neuron.balanced * 100:.0f}% on the MNIST '
            f"test set, 3x3 limit {neuron.limit * 100:.0f}%)",
            "image", pre_hold=1.2, post_hold=1.8,
            program=digit, image=sample_image(digit, bits)))

    for program, shown in ((3, 2), (5, 8)):
        bits = modal_pattern(library, shown)
        # Say exactly how close the two digits come, from the counts - the
        # commonest 2 *is* the commonest 3, but the commonest 8 is only one
        # pixel off the commonest 5.
        differ = sum(a != b for a, b in zip(bits, modal_pattern(library, program)))
        likeness = (f"is pixel for pixel the commonest {program}" if not differ
                    else f"is the commonest {program} plus {differ} pixel"
                         + ("s" if differ > 1 else ""))
        _images, shares = library.pattern_split(bits)
        scenes.append(Scene(
            f"alias{shown}as{program}",
            f'FALSE ALARM  -  programmed for "{program}", shown a handwritten '
            f"{shown}: the commonest {shown} at 3x3 {likeness}, and MNIST has "
            f"{shares[program] * 100:.0f}% {program}s on it",
            "image", pre_hold=1.4, post_hold=3.0,
            program=program, image=sample_image(shown, bits)))
    return scenes


def tour_scenes(pixels: DigitLibrary, feats: DigitLibrary | None) -> list:
    """Every tab of the dashboard, with the neuron running on the way."""
    ring, solid = SCENES[0], SCENES[1]
    steps: list = [
        ring,
        solid,
        Scene("relay-ring",
              "THE SAME NEURON IN RELAYS  -  input rank, weight relays, the "
              "contact ladder and K10: one backend of the graph",
              "circle", radius=86, tab=RELAY, post_hold=2.5),
        Visit(NEURON, 3.0, "THE NEURON TAB  -  the arithmetic stage by stage, "
                           "the training data, and the weights it learned"),
        Visit(FPGA, 2.5, "THE FPGA TAB  -  the datapath, the fixed-point "
                         "weights and the Verilog generated from them"),
        Visit(VERIFY, 3.5, "VERIFICATION  -  all 512 inputs, every "
                           "implementation against the neuron: 512/512",
              action=lambda app: app._inspect_pattern(495)),
        SnakePlay(4, "THE SNAKE TAB  -  the same neuron choosing moves: SAFE, "
                     "GAIN, TIDY for L, S, R, and does a beat b? on the relays"),
        FlappyPlay(70, "THE FLAPPY TAB  -  nine facts every frame, a trained "
                       "program on the pots: MATCH lit is a flap"),
    ]
    three = modal_pattern(pixels, 3)
    image = sample_image(3, three)
    if image is not None:
        fires = pixels[3].pots.fires(three)
        steps.append(Scene(
            "tour-digit3",
            f'REPROGRAMMED FOR "3"  -  twelve wiper registers, new weights; '
            f"a handwritten 3 from MNIST: "
            f"{'DETECTED' if fires else 'MISSED'}",
            "image", program=3, image=image, pre_hold=1.2,
            post_hold=2.2))
    if feats is not None:
        steps.append(Scene(
            "tour-features",
            "NINE FEATURES  -  the same relays read measurements instead of "
            'pixels, and the "0" program answers {verdict}',
            "circle", radius=70, program=0,
            inputs=MODE_FEATURES, pre_hold=1.2, post_hold=2.5))
    return steps


# --------------------------------------------------------------------------
# Audio
# --------------------------------------------------------------------------


class AudioTrack:
    """Mixes the relay cues onto a timeline at sample accuracy."""

    def __init__(self, duration_s: float) -> None:
        self.samples = np.zeros(int(duration_s * SAMPLE_RATE) + SAMPLE_RATE,
                                dtype=np.float64)
        self.cues: dict[str, np.ndarray] = {}

    def load_cues(self, engine: RelaySoundEngine) -> None:
        """Read back the WAVs the engine synthesised, as float arrays."""
        for name, path in engine.files.items():
            with wave.open(str(path), "rb") as handle:
                raw = handle.readframes(handle.getnframes())
            self.cues[name] = (np.frombuffer(raw, dtype="<i2")
                               .astype(np.float64) / 32768.0)

    def add(self, cue: str | None, at_seconds: float) -> None:
        if not cue or cue not in self.cues:
            return
        clip = self.cues[cue]
        start = int(at_seconds * SAMPLE_RATE)
        end = min(start + len(clip), len(self.samples))
        if start >= len(self.samples) or end <= start:
            return
        self.samples[start:end] += clip[:end - start]

    def write(self, path: Path) -> None:
        peak = float(np.max(np.abs(self.samples))) or 1.0
        # Leave a little headroom rather than normalising to full scale.
        pcm = np.clip(self.samples / max(peak, 1.0) * 0.89, -1.0, 1.0)
        with wave.open(str(path), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(SAMPLE_RATE)
            handle.writeframes((pcm * 32767.0).astype("<i2").tobytes())


# --------------------------------------------------------------------------
# Recorder
# --------------------------------------------------------------------------


class DemoRecorder:
    """Drives the app on a virtual clock and writes frames + audio."""

    #: Height of the caption bar added under each captured frame.
    CAPTION_BAR = 70

    def __init__(self, app: RelayNeuronApp, work: Path, fps: int = 30) -> None:
        self.app = app
        self.work = work
        self.fps = fps
        self.frame_index = 0
        self.caption = ""
        self.caption_colour = "#d8dfe9"
        self.scale = 1.0
        self.font = self._load_font()
        self._caption_fonts: dict[tuple[str, int], object] = {}
        # The app times the graph's particles by this clock, not the wall.
        app.clock = lambda: self.now

    @property
    def now(self) -> float:
        """Seconds of video recorded so far - the virtual clock."""
        return self.frame_index / self.fps

    def _caption_font(self, text: str, width: int):
        """The largest caption font that still fits the frame width.

        Frame width depends on how the window was captured and on the display
        it was captured from, so a fixed size either clips the longest caption
        or wastes the bar on the shortest. Measure instead.
        """
        key = (text, width)
        if key in self._caption_fonts:
            return self._caption_fonts[key]
        from PIL import ImageDraw, Image

        probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
        font = self.font
        for size in range(30, 13, -2):
            font = self._load_font(size)
            if probe.textlength(text, font=font) <= width:
                break
        self._caption_fonts[key] = font
        return font

    @staticmethod
    def _load_font(size: int = 30):
        """A readable caption font; PIL's built-in bitmap font is far too small.

        The default 11 px bitmap font is unreadable once the video is scaled
        to fit a slide.
        """
        from PIL import ImageFont

        for name in ("seguisb.ttf", "segoeui.ttf", "calibrib.ttf", "arial.ttf"):
            try:
                return ImageFont.truetype(f"C:/Windows/Fonts/{name}", size)
            except Exception:
                continue
        return ImageFont.load_default()

    def _measure_scale(self) -> None:
        """Tk reports logical pixels; the capture works in physical ones."""
        from PIL import ImageGrab

        grab = ImageGrab.grab()
        self.scale = grab.width / self.app.winfo_screenwidth()

    def _window_handle(self) -> int:
        """The top-level HWND, not the Tk child window."""
        import ctypes

        hwnd = self.app.winfo_id()
        parent = ctypes.windll.user32.GetParent(hwnd)
        return parent or hwnd

    def _print_window(self):
        """Ask the window to draw itself, rather than scraping the screen.

        A region grab records whatever happens to be on those pixels - a
        notification, a dialog, or a lock screen if the machine locks partway
        through a fourteen-second take. ``PrintWindow`` with
        ``PW_RENDERFULLCONTENT`` asks the window for its own contents, so the
        recording is of the app whatever is sitting on top of it.
        """
        import ctypes

        import win32gui
        import win32ui
        from PIL import Image

        hwnd = self._window_handle()
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        width, height = right - left, bottom - top
        dc = win32gui.GetWindowDC(hwnd)
        src = win32ui.CreateDCFromHandle(dc)
        mem = src.CreateCompatibleDC()
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(src, width, height)
        mem.SelectObject(bitmap)
        try:
            ok = ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 2)
            info, bits = bitmap.GetInfo(), bitmap.GetBitmapBits(True)
            image = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                                     bits, "raw", "BGRX", 0, 1)
        finally:
            win32gui.DeleteObject(bitmap.GetHandle())
            mem.DeleteDC()
            src.DeleteDC()
            win32gui.ReleaseDC(hwnd, dc)
        return image if ok else None

    def grab_frame(self) -> None:
        """Move the signal to this frame's time, capture, write one PNG."""
        from PIL import Image, ImageDraw, ImageGrab

        app = self.app
        for graph in (app.graph, app.snake.graph, app.flappy.graph):
            graph.animate(self.now)
        app.update()
        image = None
        if sys.platform == "win32":
            try:
                image = self._print_window()
            except Exception:
                image = None
        if image is None:
            x0 = int(app.winfo_rootx() * self.scale)
            y0 = int(app.winfo_rooty() * self.scale)
            x1 = x0 + int(app.winfo_width() * self.scale)
            y1 = y0 + int(app.winfo_height() * self.scale)
            image = ImageGrab.grab(bbox=(x0, y0, x1, y1))
        image = image.convert("RGB")

        # h.264 needs even dimensions.
        width, height = image.size
        width -= width % 2
        height -= height % 2
        bar = self.CAPTION_BAR
        canvas = Image.new("RGB", (width, height + bar), "#11151b")
        canvas.paste(image.crop((0, 0, width, height)), (0, 0))
        if self.caption:
            draw = ImageDraw.Draw(canvas)
            draw.line((24, height + 6, width - 24, height + 6), fill="#2b3543")
            draw.text((26, height + bar // 2 - 4), self.caption,
                      fill=self.caption_colour,
                      font=self._caption_font(self.caption, width - 52),
                      anchor="lm")
        canvas.save(self.work / f"frame{self.frame_index:05d}.png")
        self.frame_index += 1

    def play_events(self, plan, apply: Callable, track: "AudioTrack",
                    offset: float) -> float:
        """Step a plan out a frame at a time through *apply*, clicks on the
        track; return the audio time after it."""
        pending = list(plan)
        frames = int((plan.total_ms + 120) / 1000.0 * self.fps)
        for frame in range(frames + 1):
            now_ms = frame * 1000.0 / self.fps
            while pending and pending[0].time_ms <= now_ms:
                event = pending.pop(0)
                apply(event)
                track.add(event.sound, offset + event.time_ms / 1000.0)
            self.grab_frame()
        return offset + (frames + 1) / self.fps

    def hold(self, seconds: float) -> None:
        for _ in range(int(seconds * self.fps)):
            self.grab_frame()

    def hold_until(self, seconds: float) -> None:
        """Hold until the video reaches *seconds*, to the nearest frame."""
        while self.now + 0.5 / self.fps < seconds:
            self.grab_frame()

    def hold_with_intro(self, seconds: float) -> None:
        """Hold, walking the storyboard through its build-time stages.

        DATA through FPGA all happened before the machine was switched on, so
        they belong to the pre-roll: by the time the machine starts, the
        banner has already handed the model down to RELAYS.
        """
        keys = ("data", "torch", "quant", "rtl", "fpga")
        frames = int(seconds * self.fps)
        self.app.banner.reset()
        for frame in range(frames):
            # Spread the five stages over the first two thirds of the hold,
            # so the last third sits still on FPGA before propagation starts.
            step = int(frame / max(1, frames * 0.66) * len(keys))
            if step < len(keys):
                self.app.banner.set_active(keys[step])
            self.grab_frame()

    def play_plan(self, plan, track: AudioTrack, audio_offset: float) -> None:
        """Step the propagation plan out one video frame at a time."""
        app = self.app
        board = app.board
        pending = list(plan)
        total_ms = plan.total_ms + 120
        frames = int(total_ms / 1000.0 * self.fps)

        # Transient highlights, decayed by frame rather than by Tk timers.
        flash_until: dict[int, float] = {}
        input_flash_until: dict[int, float] = {}
        threshold_flash_until = 0.0
        beat_until = 0.0

        # The banner's first five stages are build-time work, so they are
        # walked through during the pre-roll rather than during propagation.
        stage_to_banner = {1: "relay", 2: "relay", 3: "relay",
                           4: "relay", 5: "out"}

        for frame in range(frames + 1):
            now_ms = frame * 1000.0 / self.fps

            while pending and pending[0].time_ms <= now_ms:
                event = pending.pop(0)
                app.network.apply(event)
                track.add(event.sound, audio_offset + event.time_ms / 1000.0)

                if event.kind == "clock":
                    # The live app blinks the beat lamp on a Tk timer, which
                    # runs on wall-clock time and would blur across
                    # virtual-clock frames. Drive the lamp directly.
                    beat_until = now_ms + 90
                elif event.kind == "input_tap":
                    if app._feature_mode:
                        app.feature_leds.light(event.target)
                elif event.kind == "input_coil":
                    input_flash_until[event.target] = now_ms + 120
                elif event.kind == "coil":
                    flash_until[event.target] = now_ms + 120
                elif event.kind == "threshold":
                    threshold_flash_until = now_ms + 200

                if event.kind == "stage_begin":
                    app.banner.set_active(stage_to_banner.get(event.stage))
                    app.card.show_computing(event.stage, STAGE_NAMES[event.stage])
                app._set_status(f"stage {event.stage}/5  -  {event.detail}")
                app._refresh_live()

            board._flashing = {i for i, until in flash_until.items()
                               if until > now_ms}
            board._flashing_inputs = {i for i, until in input_flash_until.items()
                                      if until > now_ms}
            board._threshold_flash = threshold_flash_until > now_ms
            if app.clock_hz:
                app.graph.set_beat(beat_until > now_ms)
            # The board only draws while its tab is on screen.
            board.set_stats(board_stats(app.network, app.timing, plan.real_ms,
                                        plan.total_ms), redraw=False)
            board.refresh()
            self.grab_frame()


#: Seconds held on screen after reprogramming, before the drawing appears.
REPROGRAM_HOLD = 1.0


def _fill_caption(caption: str, trace) -> str:
    """Put the trace's own numbers into a scene caption."""
    return caption.format(sum=trace.weighted_sum, theta=trace.sum_threshold,
                          margin=trace.weighted_sum - trace.sum_threshold,
                          deficit=trace.sum_threshold - trace.weighted_sum,
                          lit=int(trace.inputs.sum()),
                          verdict="MATCH" if trace.fired else "NO MATCH")


def _run_scene(app: RelayNeuronApp, recorder: DemoRecorder, track: AudioTrack,
               scene: Scene, elapsed: float) -> float:
    """Record one take; return the audio time after it."""
    if scene.program != app.program or (scene.program is not None
                                        and scene.inputs != app.inputs):
        # The reprogramming itself is worth a beat on screen: the weights
        # change under a machine that has not moved.
        app.clear()
        if scene.program is not None and scene.inputs != app.inputs:
            app.inputs = scene.inputs
        app.select_program(scene.program)
        recorder.caption = (f'Writing 12 wiper registers: new weights, now a '
                            f'"{scene.program}" detector'
                            + (" on nine features" if scene.inputs == MODE_FEATURES
                               else "")
                            if scene.program is not None
                            else "Back to the hard-wired ladder")
        recorder.caption_colour = "#f0b43c"
        recorder.hold(REPROGRAM_HOLD)
        elapsed += REPROGRAM_HOLD
    app.notebook.select(scene.tab)
    app.clear()
    app.banner.reset()
    paint(app.drawing, scene)
    app._source = "MNIST test image" if scene.stroke == "image" else "drawn on the CYD"
    bits = app._preview_bitmap()
    scene.bits = [int(b) for b in bits]
    print(f"  {scene.key:<14} -> {' '.join(str(b) for b in scene.bits)}",
          flush=True)

    trace = app.inference.trace(bits)
    recorder.caption = _fill_caption(scene.caption, trace)
    recorder.caption_colour = "#32e070" if trace.fired else "#ff5f56"
    recorder.hold_with_intro(scene.pre_hold)
    elapsed += scene.pre_hold

    # What classify() does, minus the Tk timers: the recorder is the clock.
    app._trace = trace
    app.network.reset()
    app.network.load_inputs(bits)
    if app._feature_mode:
        app.feature_leds.set_bits(bits)
    app.board.set_path(False)
    app.graph.reset()
    app._refresh_beat()
    app._refresh_live()
    app.card.show_computing(0, STAGE_NAMES[0])

    plan = app.network.build_plan(trace, timing=app.timing,
                                  speed=app.speed,
                                  clock_hz=app.clock_hz)
    app._plan = plan
    recorder.play_plan(plan, track, elapsed)
    elapsed += (plan.total_ms + 120) / 1000.0

    app._finish()
    recorder.hold(scene.post_hold)
    return elapsed + scene.post_hold


def _play_snake(app: RelayNeuronApp, recorder: DemoRecorder, track: AudioTrack,
                step: SnakePlay, elapsed: float) -> float:
    """Record the Snake tab deciding *step.moves* moves."""
    tab = app.snake
    app.notebook.select(SNAKE)
    tab.game = snake.reset(step.seed)
    tab.profile = step.profile
    for _ in range(step.warmup):
        view = snake.look(tab.game)
        prof = snake.profile_for(tab.game, tab.profile)
        move, _asked = snake.knockout(
            view, lambda a, b: snake.model_beats(prof, view.bits, a, b))
        if move < 0:
            break
        snake.step(tab.game, snake.turn(tab.game.dir, move))
    tab.agree = tab.total = 0
    tab.speed_var.set(SNAKE_SPEEDS[step.pace][0])
    tab._style_buttons()
    tab._preview()
    recorder.caption = step.caption
    recorder.caption_colour = "#d8dfe9"
    recorder.hold(0.8)
    elapsed += 0.8
    for _ in range(step.moves):
        if not tab.setup_move():
            break
        while tab.challengers:
            a, b, trace = tab.pose()
            plan = tab.net.build_plan(trace, timing=app.timing, speed=step.speed)
            elapsed = recorder.play_events(plan, tab.apply_event, track, elapsed)
            tab.take_answer(a, b)
            recorder.hold(step.gap)
            elapsed += step.gap
        tab.choose()
        recorder.hold(step.gap)
        tab.commit()
        recorder.hold(step.gap)
        elapsed += 2 * step.gap
    return elapsed


def _play_flappy(app: RelayNeuronApp, recorder: DemoRecorder,
                 track: AudioTrack, step: FlappyPlay, elapsed: float) -> float:
    """Record the Flappy tab for *step.frames* frames."""
    tab = app.flappy
    app.notebook.select(FLAPPY)
    tab.set_profile(step.profile)
    tab.speed_var.set(FLAPPY_SPEEDS[step.pace][0])
    game = flappy.reset(step.seed)
    for _ in range(step.warmup):
        flappy.step(game, tab.program.flaps(flappy.sense(game)))
    tab.new_game(game)
    recorder.caption = step.caption
    recorder.caption_colour = "#d8dfe9"
    recorder.hold(0.8)
    elapsed += 0.8
    # Earlier scenes leave the video a frame or so off the audio; the gaps
    # are held against this scene's own clock, so that offset is carried
    # through rather than taken out of the first few gaps.
    lag = recorder.now - elapsed
    speed, gap = FLAPPY_SPEEDS[step.pace][1:]
    for _ in range(step.frames):
        if tab.game.over:
            break
        bits, trace = tab.present()
        if trace is not None:            # the facts changed: the relays re-run
            if speed is None:
                tab.run_at_once(trace)
            else:
                tab.show_running(recorder.now)
                plan = tab.net.build_plan(trace, timing=app.timing, speed=speed)
                elapsed = recorder.play_events(plan, tab.apply_event, track,
                                               elapsed)
            tab.take_answer(recorder.now)
        tab.decide(bits)
        # A gap is shorter than two video frames: hold until the video has
        # caught up with the audio, so the gaps add up to their real time.
        elapsed += gap / 1000
        recorder.hold_until(elapsed + lag)
    recorder.hold(1.0)
    return elapsed + 1.0


def record(app: RelayNeuronApp, scenes, work: Path, out: Path,
           fps: int) -> Path:
    """Record *scenes* (takes and tab visits) and mux the result into *out*."""
    recorder = DemoRecorder(app, work, fps=fps)
    recorder._measure_scale()

    engine = RelaySoundEngine(enabled=False)   # only needed for its WAV files
    # A clocked run is much longer than a free-running one, so the audio
    # buffer has to be sized for whichever is in play.
    run_s = (CLOCK_TICKS / app.clock_hz + 0.5) if app.clock_hz else 1.8
    total = sum(s.seconds if isinstance(s, (Visit, SnakePlay, FlappyPlay))
                else s.pre_hold + run_s + s.post_hold + REPROGRAM_HOLD
                for s in scenes) + 2.0
    track = AudioTrack(total)
    track.load_cues(engine)

    elapsed = 0.0
    app.board.set_wiring(True)
    for scene in scenes:
        if isinstance(scene, SnakePlay):
            elapsed = _play_snake(app, recorder, track, scene, elapsed)
            continue
        if isinstance(scene, FlappyPlay):
            elapsed = _play_flappy(app, recorder, track, scene, elapsed)
            continue
        if isinstance(scene, Visit):
            app.notebook.select(scene.tab)
            if scene.action is not None:
                scene.action(app)
            recorder.caption = scene.caption
            recorder.caption_colour = "#d8dfe9"
            recorder.hold(scene.seconds)
            elapsed += scene.seconds
            continue
        elapsed = _run_scene(app, recorder, track, scene, elapsed)

    audio_path = work / "track.wav"
    track.write(audio_path)

    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-framerate", str(fps), "-i", str(work / "frame%05d.png"),
         "-i", str(audio_path),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-c:a", "aac", "-b:a", "128k", "-shortest", str(out)],
        check=True)
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=None,
                        help="default: relay_demo.mp4, ui_tour.mp4 with "
                             "--tour, snake_demo.mp4 with --snake, "
                             "flappy_demo.mp4 with --flappy")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--clock", type=float, metavar="HZ", default=None,
                        help="record with a master clock at HZ, so every "
                             "beat ticks (try 4)")
    parser.add_argument("--scene", choices=[s.key for s in SCENES],
                        help="record just one scene")
    parser.add_argument("--digits", action="store_true",
                        help="record the reprogrammable neuron: each digit "
                             "0-9 on real handwriting, then two false alarms")
    parser.add_argument("--tour", action="store_true",
                        help="walk every tab of the dashboard, with the neuron "
                             "running on the way")
    parser.add_argument("--snake", action="store_true",
                        help="the Snake tab: the neuron deciding a dozen moves")
    parser.add_argument("--flappy", action="store_true",
                        help="the Flappy tab: slow motion, then full speed")
    args = parser.parse_args()
    if args.out is None:
        args.out = Path("media") / ("ui_tour.mp4" if args.tour else
                                    "snake_demo.mp4" if args.snake else
                                    "flappy_demo.mp4" if args.flappy else "relay_demo.mp4")

    if shutil.which("ffmpeg") is None:
        print("ffmpeg is not on PATH - install it to record.", file=sys.stderr)
        return 1
    if importlib.util.find_spec("PIL") is None:
        print("Pillow is required to record (pip install pillow).",
              file=sys.stderr)
        return 1

    if args.digits:
        scenes = digit_scenes(DigitLibrary.load())
        missing = [s.key for s in scenes if s.image is None]
        if missing:
            print(f"no MNIST sample lands on the pattern for {missing}",
                  file=sys.stderr)
            return 1
    elif args.flappy:
        scenes = [
            FlappyPlay(36, "FLAPPY BIRD  -  when the bird's nine facts change, "
                           "they go to the relays; MATCH lit is a flap",
                       pace=0),
            FlappyPlay(420, "Full speed: the trained SAFE program - 996 games "
                            "of 1,000 reach 250 pipes", pace=2, warmup=81),
        ]
    elif args.snake:
        scenes = [
            SnakePlay(4, "SNAKE  -  each move: nine facts on the inputs, then "
                         '"does a beat b?" on the relays, up to twice', pace=0,
                      gap=0.7),
            SnakePlay(10, "Faster, the same game: the relays at 30x - the "
                          "knockout keeps whichever move wins", pace=1,
                      gap=0.3, warmup=65),
        ]
    elif args.tour:
        try:
            feats = DigitLibrary.load(inputs=MODE_FEATURES)
        except (OSError, ValueError):
            feats = None
        scenes = tour_scenes(DigitLibrary.load(), feats)
    else:
        scenes = [s for s in SCENES if args.scene is None or s.key == args.scene]

    inference, _ = NeuronInference.load_or_train(verbose=False)
    app = RelayNeuronApp(inference, clock_hz=args.clock, sound=False)
    # audio is rendered from the plan, never played live
    app.update()
    app.lift()
    app.focus_force()
    # Keep the window clear of anything that would land in the grab. The
    # frame rect is re-read every frame, so if the WM nudges it, the
    # capture simply follows.
    app.attributes("-topmost", True)
    app.update()

    work = Path(args.out).resolve().parent / "_record_frames"
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    takes = [s for s in scenes if isinstance(s, Scene)]
    print(f"Recording {len(takes)} take(s) at {args.fps} fps ...")
    try:
        out = record(app, scenes, work, args.out.resolve(), args.fps)
    finally:
        app.destroy()
        shutil.rmtree(work, ignore_errors=True)

    size_mb = out.stat().st_size / 1e6
    print(f"\nWrote {out}  ({size_mb:.1f} MB)")
    for scene in takes:
        print(f"  {scene.key}")
        print("    " + bits_to_ascii(scene.bits).replace("\n", "\n    "))
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())

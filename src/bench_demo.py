"""
bench_demo.py
=============

A film of the relay board as the CYD drives it, in real time and with every
relay click - before the board exists.

The relay board is not built yet, so nothing here is a camera. It is the CYD
firmware's own sequence of I2C writes, waits and MATCH reads
(``cyd/src/main.cpp``), replayed against the relay board the CMOD A7
emulates (``fpga_cyd/src/relay_board_model.v``), and rendered at 1x:

* **Host.** Every I2C transaction at 100 kHz: an input relay's line changes
  when its byte lands, a wiper when its data byte does. Each transaction
  carries 0.15 ms of ESP32 overhead, which makes one SCAN question 22.1 ms,
  as the bench measured. The firmware's waits are read out of main.cpp.
* **Relays.** KI, K and K10 with the emulator's operate and release times
  (the LTspice coil model's): a contact follows its coil only after the
  coil has been driven that long, so a shorter pulse never closes it. Each
  unit's times are scattered +-15% (``relay.unit_jitter``), as real coils
  are.
* **The node.** The closed weight contacts and the twelve wipers, through
  the emulator's pots: each channel carries the MCP4461's end errors, and
  the comparator its offset (``pot_errors.py``, as ``relay_board_model.v``
  with ``POT_ERRORS = 1``). K10's coil is the comparator.
* **Calibration.** At boot the CYD measures every pot channel through MATCH
  (``cyd/include/calib.h``, ported below probe for probe), and from then on
  every program it writes is corrected, as ``board::program`` does. After new
  wiper codes it reads MATCH as ``settledMatch()`` does: once K10 has been
  still for 3 ms, but not before 10 ms.
* **Sound.** ``relay.RelaySoundEngine``'s click on every contact that closes
  and its release on every one that opens, each unit slightly re-pitched,
  mixed at the sample the contact moves. Nothing else on the board makes a
  sound: the pots and the MCP23017 are silent.

The film runs the CYD's screens in order: boot and calibration, SCAN on ten of the bench's
own drawings (their nine feature bits, shown with an MNIST digit that has
exactly those bits), 3x3, FEAT, SNAKE and FLAPPY. Every MATCH the simulated
CYD reads is checked against the model; the closing card says how many
agreed, and how often each relay operated.

Usage::

    python src/bench_demo.py                  # writes media/relay_bench_demo.mp4
    python src/bench_demo.py --out clip.mp4 --fps 30
"""

from __future__ import annotations

import argparse
import bisect
import math
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

import flappy
import pot_errors
import snake
from digits import MODE_FEATURES, MODE_PIXELS, sample_image
from features import FEATURES
from relay import SOUND_CLICK, SOUND_RELEASE, RelaySoundEngine, unit_jitter

ROOT = Path(__file__).resolve().parent.parent      # the repository; this file is in src/
SAMPLE_RATE = 44_100

# --------------------------------------------------------------------------
# What the film is built from, read out of the firmware and the emulator
# --------------------------------------------------------------------------


def firmware_ms() -> dict[str, int]:
    """Every ``NAME_MS = n`` constant in the CYD firmware."""
    text = (ROOT / "cyd/src/main.cpp").read_text(encoding="utf-8")
    return {k: int(v) for k, v in re.findall(r"\b([A-Z0-9_]+_MS)\s*=\s*(\d+)", text)}


def scan_order() -> list[int]:
    text = (ROOT / "cyd/src/main.cpp").read_text(encoding="utf-8")
    body = re.search(r"SCAN_ORDER\[10\]\s*=\s*\{([^}]*)\}", text).group(1)
    return [int(v) for v in body.split(",")]


def relay_times() -> dict[str, float]:
    """The emulator's operate and release times, in ms."""
    text = (ROOT / "fpga_cyd/src/relay_board_model.v").read_text(encoding="utf-8")
    return {k: int(v) / 1000 for k, v in
            re.findall(r"\b(K\w*_(?:ON|OFF)_US)\s*=\s*(\d+)", text)}


def cyd_programs() -> tuple[dict[str, list[list[int]]], list[list[int]]]:
    """programs.h: the digit programs per mode, and SCAN's head-to-heads."""
    text = (ROOT / "cyd/include/programs.h").read_text(encoding="utf-8")
    rows = [[int(x) for x in row.split(",")] for row in
            re.findall(r"\{\s*(\d+(?:\s*,\s*\d+){11})\s*\}", text)]
    assert len(rows) == 20 + 45, "programs.h changed shape"
    return {"3x3": rows[:10], "FEAT": rows[10:20]}, rows[20:]


def pair_index(a: int, b: int) -> int:
    return a * 9 - a * (a - 1) // 2 + b - a - 1


def node(codes: list[int], bits: int) -> int:
    """neuron.h's nodeSteps: z in wiper steps."""
    z = 8 * (codes[9] - 128) + 2 * (codes[10] - 128) + (codes[11] - 128)
    return z + sum(codes[i] - 128 for i in range(9) if bits >> i & 1)


def bits_of(text: str) -> int:
    """A bench log's bits, P0 first, as the CYD's bit i = P(i)."""
    return sum(int(c) << i for i, c in enumerate(text))


FW = firmware_ms()
RT = relay_times()
PROGRAMS, PAIRS = cyd_programs()
ORDER = scan_order()

BYTE_MS = 0.09          # 8 bits and an ACK at 100 kHz
OVERHEAD_MS = 0.15      # ESP32 Wire per transaction: a question is 22.1 ms
LOOP_MS = 5.2           # loop(): touch and serial checks, then delay(5)
BUTTON_MS = 1.5         # drawing one button on the TFT
SPREAD_PCT = 15.0

# --------------------------------------------------------------------------
# The calibration: cyd/include/calib.h, ported line for line
# --------------------------------------------------------------------------

CAL_MID, CAL_TOP = 128, 256
W_CODES = (16, 72, 128, 184, 240)
BM_SPAN = 48
BC_LO, BC_STEP, BC_N = 84, 8, 7


def lround(x: float) -> int:
    """C's lroundf: halves round away from zero."""
    return int(math.floor(abs(x) + 0.5)) * (1 if x >= 0 else -1)


class Curve:
    """Measured points, straight between them and on beyond the ends."""

    def __init__(self) -> None:
        self.x: list[float] = []
        self.y: list[float] = []

    def add(self, xi: float, yi: float) -> None:
        k = bisect.bisect_right(self.x, xi)
        self.x.insert(k, xi)
        self.y.insert(k, yi)

    def at(self, c: float) -> float:
        x, y, k = self.x, self.y, 0
        while k < len(x) - 2 and c > x[k + 1]:
            k += 1
        return y[k] + (c - x[k]) * (y[k + 1] - y[k]) / (x[k + 1] - x[k])

    def inverse(self, v: float) -> float:
        x, y, k = self.x, self.y, 0
        while k < len(x) - 2 and v > y[k + 1]:
            k += 1
        return x[k] + (v - y[k]) * (x[k + 1] - x[k]) / (y[k + 1] - y[k])

    def sane(self, ideal: float) -> bool:
        if len(self.x) < 2:
            return False
        return all(0.8 <= (self.y[k + 1] - self.y[k]) / (self.x[k + 1] - self.x[k])
                   / ideal <= 1.2 for k in range(len(self.x) - 1))


class Cal:
    def __init__(self) -> None:
        self.valid = False
        self.b0, self.m0 = float(CAL_MID), CAL_MID
        self.w_ok = [False] * 9
        self.w = [Curve() for _ in range(9)]
        self.bm_ok = False
        self.bm, self.bc = Curve(), Curve()
        self.probes = self.failed = 0

    def bm_at(self, m: int) -> float:
        return self.bm.at(m) if self.bm_ok else 2.0 * (m - self.m0)

    def bc_at(self, x: int) -> float:
        return self.bc.at(x) if len(self.bc.x) >= 2 else 8.0 * (x - CAL_MID)

    def apply(self, codes: list[int]) -> list[int]:
        """The codes to write for a program, so the node sums what it intends."""
        out = list(codes)
        if not self.valid:
            return out
        for i in range(9):
            if self.w_ok[i]:
                c = CAL_MID + lround(self.w[i].inverse(float(codes[i] - CAL_MID)))
                out[i] = min(max(c, 0), CAL_TOP)
        bc_code, bm_code = codes[9], codes[10]
        intended = 8.0 * (bc_code - CAL_MID) + 2.0 * (bm_code - CAL_MID) + (codes[11] - CAL_MID)
        for _ in range(4):
            f = lround(self.b0 + intended - self.bc_at(bc_code) - self.bm_at(bm_code))
            if 0 <= f <= CAL_TOP:
                out[10], out[11] = bm_code, f
                return out
            over = f if f < 0 else f - CAL_TOP
            bm_code += int(over / 2) + (1 if over > 0 else -1)
            if not 0 <= bm_code <= CAL_TOP:
                break
        return out


def balance(fires, codes: list[int], bits: int, cal: Cal) -> float:
    """The BF balance point by binary search, or -1 if BF cannot reach it."""
    lo, hi = -1, CAL_TOP + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        codes[11] = mid
        cal.probes += 1
        if fires(list(codes), bits):
            hi = mid
        else:
            lo = mid
    if lo < 0 or hi > CAL_TOP:
        return -1.0
    return hi - 0.5


def calibrate(fires) -> Cal:
    cal = Cal()
    codes = [CAL_MID] * 12

    def reset() -> None:
        codes[:] = [CAL_MID] * 12
        codes[10] = cal.m0

    reset()
    b = balance(fires, codes, 0, cal)
    k = 0
    while k < 3 and b >= 0 and abs(b - CAL_MID) > 4:
        m = cal.m0 + lround((b - CAL_MID) / 2.0)
        cal.m0 = min(max(m, 0), CAL_TOP)
        reset()
        b = balance(fires, codes, 0, cal)
        k += 1
    if b < 0:
        return cal
    cal.b0 = b

    for i in range(9):
        ok = True
        for e in range(len(W_CODES)):
            if not ok:
                break
            reset()
            codes[i] = W_CODES[e]
            bi = balance(fires, codes, 1 << i, cal)
            ok = bi >= 0
            if ok:
                cal.w[i].add(W_CODES[e] - CAL_MID, cal.b0 - bi)
        cal.w_ok[i] = ok and cal.w[i].sane(1.0)
        if not cal.w_ok[i]:
            cal.failed += 1

    cal.bm.add(cal.m0, 0.0)
    ok = True
    for e in (-1, 1):
        if not ok:
            break
        reset()
        codes[10] = min(max(cal.m0 + e * BM_SPAN, 0), CAL_TOP)
        bi = balance(fires, codes, 0, cal)
        ok = bi >= 0
        if ok:
            cal.bm.add(codes[10], cal.b0 - bi)
    cal.bm_ok = ok and cal.bm.sane(2.0)
    if not cal.bm_ok:
        cal.failed += 1

    cal.bc.add(CAL_MID, 0.0)
    for k in range(BC_N):
        x = BC_LO + k * BC_STEP
        if x == CAL_MID:
            continue
        reset()
        codes[9] = x
        codes[10] = min(max(lround(cal.m0 - 8.0 * (x - CAL_MID) / 2.0), 0), CAL_TOP)
        bi = balance(fires, codes, 0, cal)
        if bi < 0:
            cal.failed += 1
            continue
        cal.bc.add(x, cal.b0 - bi - cal.bm_at(codes[10]))
    if not cal.bc.sane(8.0):
        cal.bc = Curve()
        cal.failed += 1
    cal.valid = True
    return cal


# --------------------------------------------------------------------------
# The board: relay_board_model.v, event by event
# --------------------------------------------------------------------------

RANKS = [("KI", i) for i in range(9)] + [("K", i) for i in range(9)] + [("K10", 0)]
NAMES = [f"KI{i + 1}" for i in range(9)] + [f"K{i + 1}" for i in range(9)] + ["K10"]
K10 = 18


class Relay:
    """relay_timer: the contact follows the coil after the operate or
    release time; a change back before then restarts the wait."""

    def __init__(self, index: int, on_ms: float, off_ms: float) -> None:
        j = unit_jitter(index, SPREAD_PCT)
        self.index, self.on_ms, self.off_ms = index, on_ms * j, off_ms * j
        self.drive = self.closed = False
        self.due: float | None = None

    def set_drive(self, t: float, drive: bool) -> bool:
        if drive == self.drive:
            return False
        self.drive = drive
        self.due = None if drive == self.closed else \
            t + (self.on_ms if drive else self.off_ms)
        return True


class Board:
    def __init__(self) -> None:
        times = {"KI": (RT["KI_ON_US"], RT["KI_OFF_US"]),
                 "K": (RT["K_ON_US"], RT["K_OFF_US"]),
                 "K10": (RT["K10_ON_US"], RT["K10_OFF_US"])}
        self.relays = [Relay(n, *times[rank]) for n, (rank, _i) in enumerate(RANKS)]
        # The MCP4461's volatile wipers power up at mid-scale: z = 0, K10 open.
        self.codes = [128] * 12
        self.pixels = 0
        self.drive_log: list[list[tuple[float, bool]]] = [[(0.0, False)] for _ in RANKS]
        self.contact_log: list[list[tuple[float, bool]]] = [[(0.0, False)] for _ in RANKS]
        self.z_log: list[tuple[float, float]] = [(0.0, 0.0)]
        self.codes_log: list[tuple[float, tuple[int, ...]]] = [(0.0, tuple(self.codes))]

    def z(self) -> int:
        c = self.codes
        z = 8 * (c[9] - 128) + 2 * (c[10] - 128) + (c[11] - 128)
        return z + sum(c[i] - 128 for i in range(9) if self.relays[9 + i].closed)

    def _drive(self, r: Relay, t: float, drive: bool) -> None:
        if r.set_drive(t, drive):
            self.drive_log[r.index].append((t, drive))

    def node16(self) -> int:
        """The real node through the emulator's pots, in 1/16 steps."""
        bits = [int(self.relays[9 + i].closed) for i in range(9)]
        return pot_errors.node16(self.codes, bits)

    def _compare(self, t: float) -> None:
        z = self.node16() / pot_errors.SCALE
        if z != self.z_log[-1][1]:
            self.z_log.append((t, z))
        self._drive(self.relays[K10], t, z > 0)

    def run_until(self, t: float) -> None:
        while True:
            due = [r for r in self.relays if r.due is not None and r.due <= t]
            if not due:
                return
            r = min(due, key=lambda r: (r.due, r.index))
            now, r.closed, r.due = r.due, r.drive, None
            self.contact_log[r.index].append((now, r.closed))
            if r.index < 9:                           # KI drives K
                self._drive(self.relays[9 + r.index], now, r.closed)
            elif r.index < 18:                        # K moves the node
                self._compare(now)

    def set_pixels(self, t: float, bits: int, mask: int) -> None:
        self.run_until(t)
        self.pixels = (self.pixels & ~mask) | (bits & mask)
        for i in range(9):
            if mask >> i & 1:
                self._drive(self.relays[i], t, bool(bits >> i & 1))

    def set_wiper(self, t: float, channel: int, code: int) -> None:
        self.run_until(t)
        self.codes[channel] = code
        self.codes_log.append((t, tuple(self.codes)))
        self._compare(t)

    def k10(self, t: float) -> bool:
        self.run_until(t)
        return self.relays[K10].closed


# --------------------------------------------------------------------------
# The CYD: main.cpp's board traffic and waits, and what its screen shows
# --------------------------------------------------------------------------

CYD_BLACK, PANEL, GRID, INK = 0x0000, 0x10A2, 0x39E7, 0xE71C
AMBER, GREEN, RED, TEXT, CYAN, HEAD = 0xFD20, 0x2E6A, 0xE8E4, 0xCE59, 0x2D7F, 0x07E0


def rgb(c565: int) -> tuple[int, int, int]:
    r, g, b = c565 >> 11 & 31, c565 >> 5 & 63, c565 & 31
    return (r * 255 // 31, g * 255 // 63, b * 255 // 31)


class Host:
    def __init__(self, board: Board) -> None:
        self.board = board
        self.t = 0.0
        self.bus: list[tuple[float, float, str]] = []
        self.reads: list[tuple[float, bool, bool]] = []      # t, board, model
        self.probes: list[tuple[float, bool]] = []            # calibration: t, MATCH
        self.cal = Cal()
        self.state: dict = {"screen": "card", "caption": "", "program": "",
                            "buttons": [PANEL] * 10}
        self.snaps: list[tuple[float, dict]] = []
        self.segments: list[tuple[str, float]] = []

    # -- time --------------------------------------------------------------
    def wait(self, ms: float) -> None:
        self.t += ms

    def loop_until(self, target: float) -> None:
        while self.t < target:
            self.t += LOOP_MS

    # -- the screen ----------------------------------------------------------
    def ui(self, **changes) -> None:
        self.state.update(changes)
        self.snaps.append((self.t, dict(self.state)))

    def button(self, d: int, colour: int) -> None:
        buttons = list(self.state["buttons"])
        buttons[d] = colour
        self.wait(BUTTON_MS)
        self.ui(buttons=buttons)

    def segment(self, name: str) -> None:
        self.segments.append((name, self.t))

    # -- I2C -------------------------------------------------------------------
    def _txn(self, nbytes: int, kind: str) -> float:
        t0 = self.t
        self.t += nbytes * BYTE_MS
        self.bus.append((t0, self.t, kind))
        self.t += OVERHEAD_MS
        return t0

    def present(self, bits: int) -> None:
        """board::present: GPIOA then GPIOB in one transaction."""
        t0 = self.t
        self.board.set_pixels(t0 + 3 * BYTE_MS, bits, 0xFF)
        self.board.set_pixels(t0 + 4 * BYTE_MS, bits, 0x100)
        self._txn(4, "inputs")

    def program(self, codes: list[int]) -> None:
        """board::program: the codes corrected by the calibration, then written."""
        self.program_raw(self.cal.apply(codes))

    def program_raw(self, codes: list[int]) -> None:
        """board::programRaw: one transaction per pot, a wiper per data byte."""
        for chip in range(3):
            t0 = self.t
            for ch in range(4):
                n = chip * 4 + ch
                self.board.set_wiper(t0 + (3 + 2 * ch) * BYTE_MS, n, codes[n])
            self._txn(9, "pots")

    def program_verified(self, codes: list[int]) -> None:
        self.program(codes)
        for _ in range(12):                           # command, then 2 bytes back
            self._txn(5, "read")

    def read_match(self, model: bool) -> bool:
        match = self.board.k10(self.t)
        self.reads.append((self.t, match, model))
        return match

    def settle(self) -> None:
        """settledMatch()'s wait: poll MATCH every 0.2 ms until K10 has been
        still for K10_QUIET_MS, but not before K10_FLOOR_MS, nor after
        K10_TIMEOUT_MS."""
        t0 = changed = self.t
        m = self.board.k10(self.t)
        while True:
            now = self.board.k10(self.t)
            if now != m:
                m, changed = now, self.t
            if self.t - t0 >= FW["K10_FLOOR_MS"] and self.t - changed >= FW["K10_QUIET_MS"]:
                return
            if self.t - t0 >= FW["K10_TIMEOUT_MS"]:
                return
            self.t += 0.2

    def settled_match(self, model: bool) -> bool:
        self.settle()
        return self.read_match(model)

    def calibrate(self) -> None:
        """calibrateBoard(): calib::calibrate, its probes written raw and
        answered by MATCH once settled; the inputs change only when a probe
        needs different ones, and then the relays get SETTLE_MS."""
        shown = [-1]

        def fires(codes: list[int], bits: int) -> bool:
            if bits != shown[0]:
                self.present(bits)
                shown[0] = bits
                self.wait(FW["SETTLE_MS"])
            self.program_raw(codes)
            self.settle()
            match = self.board.k10(self.t)
            self.probes.append((self.t, match))
            return match

        self.cal = calibrate(fires)
        self.present(0)


# --------------------------------------------------------------------------
# The demo: the firmware's flows, in the order a visitor would see them
# --------------------------------------------------------------------------

BENCH = [  # your drawings, read right on the bench: digit, nine bits (P0 first)
    (0, "110011000"), (1, "001110001"), (2, "100010101"), (3, "100010010"),
    (4, "010010001"), (5, "101010010"), (6, "101011111"), (7, "000100000"),
    (8, "111011001"), (9, "010000001"),
]
RING = "111101111"                   # a "0" at 3x3


class Demo:
    def __init__(self) -> None:
        self.board = Board()
        self.host = Host(self.board)
        self.images: dict[tuple[int, str, str], np.ndarray] = {}

    def image(self, digit: int, bits: str, inputs: str) -> np.ndarray:
        key = (digit, bits, inputs)
        if key not in self.images:
            self.images[key] = sample_image(digit, [int(c) for c in bits],
                                            inputs=inputs)
        return self.images[key]

    # -- screens ---------------------------------------------------------------
    def card(self, lines: list[str], seconds: float) -> None:
        h = self.host
        h.ui(screen="card", card=lines, caption="")
        h.wait(seconds * 1000)

    def boot(self) -> None:
        h = self.host
        h.segment("boot")
        h.ui(screen="scan", mode="MODE SCAN", buttons=[PANEL] * 10, image=None,
             chips=None, chip_colour=None, banner=("", TEXT), program="",
             caption="Boot: the CYD sets up the MCP23017 and writes the \"0\" feature "
                     "program to the pots - silent, no relay moves")
        h.wait(25)                                     # the sensor's boot check
        h._txn(4, "setup")                             # IODIRA/B
        h._txn(4, "setup")                             # OLATA/B
        h.segment("CALIB")
        h.ui(banner=("calibrating the pots through MATCH (~7 s)", AMBER),
             program="calibration probes",
             caption="Calibration: each pot channel, alone, is balanced against "
                     "the fine bias by binary search - K10 answers every probe")
        h.calibrate()
        h.segment("boot")
        h.ui(caption="Calibrated: every program from now on is corrected for "
                     "these pots on its way to them")
        h.ui(program='"0" detector (FEAT)')
        h.program_verified(PROGRAMS["FEAT"][0])
        h.ui(banner=("draw any digit, then GO", AMBER))
        h.wait(1500)

    def scan(self, digit: int, bits_text: str) -> None:
        h, bits = self.host, bits_of(bits_text)
        h.ui(image=self.image(digit, bits_text, MODE_FEATURES), chips=None,
             caption=f"SCAN: a drawing from your bench log (read as \"{digit}\"), "
                     "shown as an MNIST digit with the same nine features")
        h.wait(900)                                    # the finger
        h.ui(caption="GO: the nine features go onto the input relays - KI, then "
                     "K about 4 ms later, and they stay there")
        h.wait(25)                                     # senseFeatures
        h.ui(buttons=[PANEL] * 10, chips=bits, chip_colour=AMBER,
             banner=("asking all ten programs ...", AMBER))
        h.wait(12 * BUTTON_MS + 6)
        h.present(0)
        h.wait(FW["BLANK_MS"])
        h.present(bits)
        h.wait(FW["SETTLE_MS"])
        h.ui(caption="Ten programs take turns on the pots under the held inputs - "
                     "only K10 moves, and only when the answer changes")
        matched = []
        for d in ORDER:
            codes = PROGRAMS["FEAT"][d]
            h.button(d, AMBER)
            h.ui(program=f'"{d}" detector')
            h.program_verified(codes)
            m = h.settled_match(node(codes, bits) > 0)
            h.button(d, GREEN if m else RED)
            if m:
                matched.append(d)
            h.wait(FW["SCAN_DWELL_MS"])
        found, beat = (matched[0] if matched else -1), []
        for c in matched[1:]:
            a, b = min(found, c), max(found, c)
            h.button(found, AMBER)
            h.button(c, AMBER)
            h.ui(banner=(f'"{a}" or "{b}"?', AMBER), program=f'"{a}" or "{b}" head-to-head',
                 caption=f"More than one matched: the \"{a}\" or \"{b}\" head-to-head "
                         f"goes onto the same pots - K10 lit means \"{a}\"")
            codes = PAIRS[pair_index(a, b)]
            h.program_verified(codes)
            m = h.settled_match(node(codes, bits) > 0)
            winner = a if m else b
            beat.append(b if m else a)
            found = winner
            h.button(found, GREEN)
            h.wait(FW["SCAN_DWELL_MS"])
        h.wait(5)
        text = ("MATCH " + f'"{found}"' + (", beat " + " ".join(f'"{x}"' for x in beat)
                                          if beat else "")) if found >= 0 else "no digit"
        h.ui(chip_colour=GREEN if found >= 0 else RED,
             banner=(text, GREEN if found >= 0 else RED),
             caption=f"Read as \"{found}\". The inputs stay on the relays, so the "
                     "lamp holds the last program's answer")
        h.wait(1300)
        h.ui(caption="CLR: the inputs come off - KI, then K, drop out")
        h.wait(12 * BUTTON_MS)
        h.present(0)
        h.ui(image=None, chips=None, buttons=[PANEL] * 10,
             banner=("draw any digit, then GO", TEXT))
        h.wait(500)

    def switch_mode(self, screen: str, mode: str, label: str) -> None:
        """switchMode between the classifier screens: clear, blank the
        inputs, and load the selected digit's program for the new mode."""
        h = self.host
        h.ui(screen=screen, mode=label, image=None, chips=None, cells=None,
             buttons=[AMBER if d == 0 else PANEL for d in range(10)],
             banner=("", TEXT),
             caption=f"MODE -> {label[5:]}: the inputs are blanked and \"0\"'s "
                     f"{mode} program goes onto the pots")
        h.wait(12 * BUTTON_MS + 8)
        h.present(0)
        h.ui(program=f'"0" detector ({mode})')
        h.program_verified(PROGRAMS[mode][0])
        h.ui(banner=(f'"0" {mode}', AMBER))
        h.wait(900)

    def select(self, mode: str, digit: int, caption: str) -> None:
        h = self.host
        h.ui(buttons=[AMBER if d == digit else PANEL for d in range(10)],
             caption=caption)
        h.wait(12 * BUTTON_MS)
        h.ui(program=f'"{digit}" detector ({mode})')
        h.program_verified(PROGRAMS[mode][digit])
        h.ui(banner=(f'"{digit}" {mode}', AMBER))

    def classify(self, mode: str, digit: int, image: np.ndarray, bits: int,
                 caption: str) -> bool:
        h = self.host
        h.ui(image=image, cells=None, chips=None, caption=caption)
        h.wait(900)
        h.wait(25 if mode == "FEAT" else 4)            # the reduction
        if mode == "FEAT":
            h.ui(chips=bits, chip_colour=AMBER)
        h.present(0)
        h.wait(FW["BLANK_MS"])
        h.present(bits)
        h.wait(FW["SETTLE_MS"])
        codes = PROGRAMS[mode][digit]
        m = h.read_match(node(codes, bits) > 0)
        colour = GREEN if m else RED
        h.wait(12 * BUTTON_MS + 6)
        h.ui(buttons=[colour if d == digit else PANEL for d in range(10)],
             cells=(bits, colour) if mode == "3x3" else None,
             chip_colour=colour if mode == "FEAT" else None,
             banner=((f'MATCH "{digit}"' if m else f'no match "{digit}"'), colour))
        return m

    def pixels_and_features(self) -> None:
        h = self.host
        h.segment("3x3")
        self.switch_mode("3x3", "3x3", "MODE 3x3")
        ring = bits_of(RING)
        self.classify("3x3", 0, self.image(0, RING, MODE_PIXELS), ring,
                      "3x3: a \"0\" - GO blanks the inputs for 30 ms, presents the "
                      "nine pixels and reads MATCH 40 ms later")
        h.wait(1400)
        self.select("3x3", 1, "Tap \"1\" with the frame still on the relays: only the "
                              "pots change, and K10 follows the new answer")
        h.wait(1400)
        self.select("3x3", 0, "Tap \"0\" again: K10 pulls back in")
        h.wait(1400)
        h.segment("FEAT")
        self.switch_mode("feat", "FEAT", "MODE FEAT")
        self.select("FEAT", 5, "FEAT: tap \"5\" - its feature program goes onto the pots")
        h.wait(400)
        five = BENCH[5][1]
        self.classify("FEAT", 5, self.image(5, five, MODE_FEATURES), bits_of(five),
                      "Your bench \"5\": the nine features go onto the relays and "
                      "the lamp answers")
        h.wait(1600)

    def snake_game(self, seconds: float, seed: int) -> None:
        h = self.host
        h.segment("SNAKE")
        g = snake.reset(seed)
        h.ui(screen="snake", mode="MODE SNAKE", snake=self._snake(g), running=False,
             inputs=0, alive=(True, True, True), chosen=-1, questions=[],
             caption="MODE -> SNAKE: a new game, inputs blanked")
        h.wait(20)
        h.present(0)
        h.wait(1000)
        h.ui(running=True, caption="START: every move the three facts of each way "
                                   "go onto the inputs, then up to two \"does a beat "
                                   "b?\" programs - K10 answers each")
        last = h.t
        end = h.t + seconds * 1000
        while h.t < end and not g.over:
            h.loop_until(last + FW["AI_TICK_MS"])
            v = snake.look(g)
            p = snake.profile_for(g, 0)
            h.present(v.bits)
            h.wait(FW["SETTLE_MS"])

            def ask(a: int, b: int) -> bool:
                codes = snake.pair_program(p, a, b)
                h.ui(program=f"snake: does {snake.MOVE_NAMES[a]} beat "
                             f"{snake.MOVE_NAMES[b]}?")
                h.program(codes)
                return h.settled_match(node(codes, v.bits) > 0)

            m, asked = snake.knockout(v, ask)
            if m >= 0:
                snake.step(g, snake.turn(g.dir, m))
            else:
                g.over = True
            h.wait(5)
            h.ui(snake=self._snake(g), inputs=v.bits, alive=v.alive, chosen=m,
                 questions=asked)
            last = h.t
        h.wait(300)
        h.ui(running=False, caption="STOP: the inputs come off")
        h.present(0)
        h.wait(1200)

    @staticmethod
    def _snake(g: snake.Game) -> tuple:
        return tuple(g.body), g.food, g.score, g.over

    def flappy_game(self, seconds: float, seed: int) -> None:
        h = self.host
        h.segment("FLAPPY")
        g = flappy.reset(seed)
        program = flappy.load_programs()[0]
        codes = program.registers()
        h.ui(screen="flappy", mode="MODE FLAPPY", bird=self._bird(g), running=False,
             inputs=0, flap=False, z=node(codes, 0),
             caption="MODE -> FLAPPY: a new flight, inputs blanked, and the SAFE "
                     "program goes onto the pots once")
        h.wait(20)
        h.present(0)
        h.ui(program=f"flappy {program.profile}")
        h.program_verified(codes)
        h.wait(1000)
        h.ui(running=True, caption="START: a frame every 50 ms - when the nine facts "
                                   "change they go onto the inputs, and after 24 ms "
                                   "K10 lit is a flap")
        presented, last = 0, h.t
        end = h.t + seconds * 1000
        while h.t < end and not g.over:
            h.loop_until(last + FW["FLAPPY_FRAME_MS"])
            last = h.t
            bits = flappy.sense(g)
            z = node(codes, bits)
            if bits != presented:
                h.present(bits)
                presented = bits
                h.wait(FW["FLAPPY_SETTLE_MS"])
            flap = h.read_match(z > 0)
            flappy.step(g, flap)
            h.wait(6)
            h.ui(bird=self._bird(g), inputs=bits, flap=flap, z=z)
        h.wait(300)
        h.ui(running=False, caption="STOP: the inputs come off")
        h.present(0)
        h.wait(1200)

    @staticmethod
    def _bird(g: flappy.Game) -> tuple:
        return g.y, tuple((p.x, p.gap) for p in g.pipes), g.score, g.over

    def run(self) -> None:
        h = self.host
        self.card(["NeuronZero - the relay board, as the CYD drives it",
                   "",
                   "Real time (1x). Every click is a relay contact moving.",
                   "",
                   "SIMULATED: the relay board is not built yet.",
                   "Host: the CYD firmware's own I2C traffic and waits (main.cpp).",
                   "Relays: the CMOD A7 emulator's model - LTspice coil operate",
                   "4.00-4.09 ms, release 4.53-4.57 ms - with +-15% unit spread.",
                   "Pots: the emulator's end errors, which the CYD calibrates",
                   "away at boot, through MATCH, as the firmware does.",
                   "Sound: synthesised clicks, at the sample each contact moves."], 6.0)
        self.boot()
        h.segment("SCAN")
        for digit, bits in BENCH:
            self.scan(digit, bits)
        self.pixels_and_features()
        self.snake_game(14.0, seed=20260929)
        self.flappy_game(16.0, seed=7)
        h.segment("end")
        h.ui(screen="scan", mode="MODE SCAN", image=None, chips=None, cells=None,
             buttons=[PANEL] * 10, banner=("draw any digit, then GO", TEXT),
             caption="MODE -> SCAN", program="")
        h.wait(800)
        self.board.run_until(h.t)
        self.card(self.summary(), 9.0)

    # -- the closing card --------------------------------------------------------
    def summary(self) -> list[str]:
        h, board = self.host, self.board
        agree = sum(m == model for _t, m, model in h.reads)
        closes = [sum(1 for _t, c in log[1:] if c) for log in board.contact_log]
        bounds = h.segments + [("", h.t)]
        lines = ["What the board did", "",
                 f"Calibration: {len(h.probes)} MATCH probes "
                 f"({'valid' if h.cal.valid else 'NO BALANCE'}, "
                 f"{h.cal.failed} part(s) not measured).",
                 f"Then MATCH read {len(h.reads)} times; the board gave the "
                 f"model's answer {agree}/{len(h.reads)}.", ""]
        for (name, t0), (_n, t1) in zip(bounds, bounds[1:]):
            if name in ("boot", "end"):
                continue
            ops = [sum(1 for t, c in log[1:] if c and t0 <= t < t1)
                   for log in board.contact_log]
            secs = (t1 - t0) / 1000
            lines.append(f"{name:<7} {secs:5.1f} s   input KI {sum(ops[:9]):4d}   "
                         f"weight K {sum(ops[9:18]):4d}   output K10 {ops[18]:4d}")
        busiest = max(range(19), key=lambda n: closes[n])
        lines += ["",
                  f"Busiest relay: {NAMES[busiest]}, {closes[busiest]} operations "
                  f"in {h.t / 1000:.0f} s."]
        return lines


# --------------------------------------------------------------------------
# Pictures
# --------------------------------------------------------------------------

W, H = 1280, 720
BG = (10, 12, 14)
FG = (220, 222, 226)
DIM = (110, 116, 124)
COIL_ON = (255, 166, 0)
CLOSED = (60, 210, 110)
LAMP = (90, 255, 140)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default()


class Renderer:
    WINDOW_MS = 400.0

    def __init__(self, demo: Demo) -> None:
        self.demo, self.board, self.host = demo, demo.board, demo.host
        self.snap_t = [t for t, _s in self.host.snaps]
        self.drive_t = [[t for t, _v in log] for log in self.board.drive_log]
        self.contact_t = [[t for t, _v in log] for log in self.board.contact_log]
        self.z_t = [t for t, _z in self.board.z_log]
        self.codes_t = [t for t, _c in self.board.codes_log]
        self.close_t = [[t for t, c in log[1:] if c] for log in self.board.contact_log]
        self.f = {k: font(*v) for k, v in {
            "title": ("arialbd.ttf", 22), "caption": ("arial.ttf", 17),
            "small": ("arial.ttf", 13), "mono": ("consola.ttf", 13),
            "tiny": ("consola.ttf", 11), "big": ("arialbd.ttf", 26),
            "lane": ("consola.ttf", 9),
            "cyd1": ("arial.ttf", 11), "cyd2": ("arial.ttf", 16),
            "cyd4": ("arialbd.ttf", 26), "card": ("consola.ttf", 22),
            "cardh": ("arialbd.ttf", 34)}.items()}
        self._image_cache: dict[int, Image.Image] = {}

    @staticmethod
    def _at(times: list[float], log: list, t: float):
        return log[max(bisect.bisect_right(times, t) - 1, 0)][1]

    def frame(self, t: float) -> Image.Image:
        s = self._at(self.snap_t, self.host.snaps, t)
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        if s["screen"] == "card":
            self._card(d, s["card"])
            return img
        d.text((20, 12), "NeuronZero relay board - simulated, real time (1x)",
               font=self.f["title"], fill=FG)
        d.text((W - 20, 14), f"t = {t / 1000:7.3f} s", font=self.f["mono"],
               fill=DIM, anchor="ra")
        d.text((20, 46), s["caption"], font=self.f["caption"], fill=COIL_ON)
        self._cyd(img, d, s, 20, 84)
        self._relays(d, s, t, 530, 84)
        self._analyser(d, t, 20, 464)
        return img

    # -- title and closing cards -------------------------------------------------
    def _card(self, d: ImageDraw.ImageDraw, lines: list[str]) -> None:
        y = 150
        for n, line in enumerate(lines):
            f = self.f["cardh"] if n == 0 else self.f["card"]
            d.text((W // 2, y), line, font=f, fill=FG if n else COIL_ON, anchor="ma")
            y += 56 if n == 0 else 34

    # -- the CYD ---------------------------------------------------------------------
    def _drawing(self, image: np.ndarray, side: int) -> Image.Image:
        key = (id(image), side)
        if key not in self._image_cache:
            ink = np.clip(image, 0, 1)
            colour = np.array(rgb(INK), dtype=np.float32)
            rgbimg = (ink[..., None] * colour).astype(np.uint8)
            self._image_cache[key] = Image.fromarray(rgbimg).resize((side, side))
        return self._image_cache[key]

    def _cyd(self, img: Image.Image, d: ImageDraw.ImageDraw, s: dict,
             ox: int, oy: int) -> None:
        k = 1.5

        def box(x, y, w, h, fill=None, outline=None, width=1):
            d.rectangle([ox + x * k, oy + y * k, ox + (x + w) * k - 1,
                         oy + (y + h) * k - 1], fill=fill, outline=outline, width=width)

        def text(x, y, msg, colour, f="cyd2", anchor="mm"):
            d.text((ox + x * k, oy + y * k), msg, font=self.f[f], fill=colour,
                   anchor=anchor)

        d.rectangle([ox - 10, oy - 10, ox + 320 * k + 9, oy + 240 * k + 9],
                    fill=(40, 36, 20), outline=(90, 80, 40), width=2)
        box(0, 0, 320, 240, fill=(0, 0, 0))
        screen = s["screen"]
        if screen in ("scan", "3x3", "feat"):
            self._classifier(img, d, s, box, text, ox, oy, k)
        elif screen == "snake":
            self._snake(d, s, box, text)
        elif screen == "flappy":
            self._flappy(d, s, box, text, ox, oy, k)

    def _classifier(self, img, d, s, box, text, ox, oy, k) -> None:
        feat = s["screen"] in ("scan", "feat")
        bottom = 199 if feat else 240
        if s.get("image") is not None:
            side = int(bottom * k)
            pic = self._drawing(s["image"], side)
            img.paste(pic, (int(ox + (240 * k - side) / 2), int(oy)))
        if not feat:
            for i in (1, 2):
                for tt in range(0, 240, 8):
                    box(tt, i * 80, 4, 1, fill=rgb(GRID))
                    box(i * 80, tt, 1, 4, fill=rgb(GRID))
            if s.get("cells"):
                bits, colour = s["cells"]
                for i in range(9):
                    if bits >> i & 1:
                        box((i % 3) * 80 + 2, (i // 3) * 80 + 2, 76, 76,
                            outline=rgb(colour), width=2)
        else:
            box(0, 199, 240, 1, fill=rgb(GRID))
            chips = s.get("chips")
            for i, f in enumerate(FEATURES):
                on = chips is not None and chips >> i & 1
                fill = rgb(CYAN) if on else rgb(PANEL)
                box(3 + i * 26 + 1, 201, 24, 14, fill=fill)
                text(3 + i * 26 + 13, 208, f.name, rgb(0) if on else rgb(TEXT), "cyd1")
            if s.get("chip_colour") and s.get("image") is not None:
                box(26, 4, 188, 188, outline=rgb(s["chip_colour"]), width=2)
        banner, colour = s.get("banner", ("", TEXT))
        text(4, 229, banner, rgb(colour), "cyd2", "lm")
        # the column
        mode_fill = CYAN if feat else PANEL
        box(240, 0, 80, 26, fill=rgb(mode_fill), outline=rgb(GRID))
        text(280, 13, s.get("mode", ""), rgb(0) if feat else rgb(TEXT), "cyd2")
        for dgt in range(10):
            x, y = 240 + (dgt % 2) * 40, 26 + (dgt // 2) * 30
            fill = s["buttons"][dgt]
            box(x + 1, y + 1, 38, 28, fill=rgb(fill))
            box(x, y, 40, 30, outline=rgb(GRID))
            text(x + 20, y + 15, str(dgt), rgb(TEXT) if fill == PANEL else rgb(0), "cyd4")
        for n, label in enumerate(("CLR", "GO")):
            box(240 + n * 40 + 1, 177, 38, 62, fill=rgb(PANEL))
            box(240 + n * 40, 176, 40, 64, outline=rgb(GRID))
            text(260 + n * 40, 208, label, rgb(TEXT), "cyd2")

    def _game_column(self, s, box, text, score: int, rows: list[str],
                     bits: int, header: str, header_on: bool, status: str) -> None:
        box(240, 0, 80, 26, fill=rgb(GREEN), outline=rgb(GRID))
        text(280, 13, s["mode"], rgb(0), "cyd2")
        text(243, 34, f"SCORE {score}", rgb(TEXT), "cyd2", "lm")
        for n, label in enumerate(("AI", "SAFE" if s["screen"] == "flappy" else "BAL")):
            box(240 + n * 40 + 1, 59, 38, 22, fill=rgb(PANEL))
            text(260 + n * 40, 70, label, rgb(TEXT), "cyd2")
        if header_on:
            box(242, 86, 76, 12, fill=rgb(GREEN))
        text(244, 92, header, rgb(0) if header_on else rgb(TEXT), "cyd1", "lm")
        for r, name in enumerate(rows):
            y = 102 + r * 16
            text(243, y + 6, name, rgb(TEXT), "cyd1", "lm")
            for c in range(3):
                on = bits >> (3 * r + c) & 1
                box(272 + c * 16, y, 14, 12, fill=rgb(CYAN if on else PANEL))
        text(243, 160, status, rgb(GREEN), "cyd1", "lm")
        box(241, 177, 38, 62, fill=rgb(PANEL))
        text(260, 208, "RESET", rgb(TEXT), "cyd1")
        running = s.get("running")
        box(281, 177, 38, 62, fill=rgb(AMBER if running else PANEL))
        text(300, 208, "STOP" if running else "START", rgb(0) if running else rgb(TEXT),
             "cyd1")

    def _snake(self, d, s, box, text) -> None:
        body, food, score, over = s["snake"]
        cell = 30
        for i in range(1, 8):
            box(0, i * cell, 240, 1, fill=rgb(PANEL))
            box(i * cell, 0, 1, 240, fill=rgb(PANEL))
        for n, (x, y) in enumerate(reversed(body)):
            head = n == len(body) - 1
            box(x * cell + 2, y * cell + 2, cell - 4, cell - 4,
                fill=rgb(HEAD if head else GREEN))
        if food[0] >= 0:
            box(food[0] * cell + 7, food[1] * cell + 7, 16, 16, fill=rgb(RED))
        # rows are facts (SAFE, GAIN, TIDY), columns are moves (L, S, R):
        # bit f * 3 + m, as the relays take them
        chosen = s.get("chosen", -1)
        header = "move " + ("LSR"[chosen] if chosen >= 0 else "-")
        qs = s.get("questions", [])
        status = "  ".join(f"{'LSR'[a]}v{'LSR'[b]}:{'y' if y else 'n'}" for a, b, y in qs)
        self._game_column(s, box, text, score, ["SAFE", "GAIN", "TIDY"], s["inputs"],
                          header, chosen >= 0, status or "board=model")

    def _flappy(self, d, s, box, text, ox, oy, k) -> None:
        y, pipes, score, over = s["bird"]
        box(0, 224, 240, 16, fill=(74, 68, 0))
        for x, gap in pipes:
            x0, x1 = max(x, 0), min(x + flappy.PIPE_W, 240)
            if x1 <= x0:
                continue
            top, bottom = gap - flappy.GAP // 2, gap + flappy.GAP // 2
            box(x0, 0, x1 - x0, top, fill=rgb(GREEN))
            box(x0, bottom, x1 - x0, 224 - bottom, fill=rgb(GREEN))
        by = y / flappy.Q
        r = flappy.BIRD_R
        d.ellipse([ox + (flappy.BIRD_X - r) * k, oy + (by - r) * k,
                   ox + (flappy.BIRD_X + r) * k, oy + (by + r) * k],
                  fill=rgb(RED if over else AMBER))
        flap, z = s.get("flap"), s.get("z", 0)
        self._game_column(s, box, text, score, ["LOW", "LOW", "PIPE"], s["inputs"],
                          f"{'FLAP' if flap else 'wait'}  z{z:+d}", bool(flap),
                          "12/12 pots")

    # -- the relay board -------------------------------------------------------------
    def _state(self, n: int, t: float) -> tuple[bool, bool]:
        drive = self._at(self.drive_t[n], self.board.drive_log[n], t)
        closed = self._at(self.contact_t[n], self.board.contact_log[n], t)
        return drive, closed

    def _relay(self, d, x, y, n, t, label) -> None:
        drive, closed = self._state(n, t)
        w, h = 52, 58
        outline = COIL_ON if drive != closed else (70, 76, 84)
        d.rounded_rectangle([x, y, x + w, y + h], 6, fill=(22, 26, 30), outline=outline,
                            width=2 if drive != closed else 1)
        # coil
        d.rectangle([x + 10, y + 8, x + w - 10, y + 22],
                    fill=COIL_ON if drive else (48, 52, 58))
        for cx in range(x + 13, x + w - 10, 5):
            d.line([cx, y + 8, cx, y + 22], fill=(30, 30, 30) if drive else (70, 74, 80))
        # contact
        if closed:
            d.line([x + 8, y + 36, x + w - 8, y + 36], fill=CLOSED, width=4)
        else:
            d.line([x + 8, y + 36, x + w - 12, y + 28], fill=(120, 126, 134), width=3)
        d.ellipse([x + 5, y + 33, x + 11, y + 39], fill=(160, 160, 160))
        d.ellipse([x + w - 11, y + 33, x + w - 5, y + 39], fill=(160, 160, 160))
        d.text((x + w // 2, y + h - 9), label, font=self.f["tiny"], fill=FG, anchor="mm")

    def _relays(self, d, s, t, ox, oy) -> None:
        d.rounded_rectangle([ox - 10, oy - 10, W - 20, oy + 366], 10,
                            fill=(16, 19, 22), outline=(50, 56, 62))
        d.text((ox, oy - 2), "Relay board: 19 x Omron G6S-2 DC5", font=self.f["small"],
               fill=DIM)
        for r, (rank, label) in enumerate((("KI", "input rank (from the MCP23017)"),
                                           ("K", "weight rank (switches the pots in)"))):
            y = oy + 20 + r * 88
            d.text((ox, y), label, font=self.f["small"], fill=DIM)
            for i in range(9):
                self._relay(d, ox + i * 62, y + 18, r * 9 + i, t, f"{rank}{i + 1}")
        # pots
        codes = self._at(self.codes_t, self.board.codes_log, t)
        py = oy + 200
        d.text((ox, py), "3 x MCP4461 digipots (silent)", font=self.f["small"], fill=DIM)
        d.text((ox + 250, py), s.get("program", ""), font=self.f["small"], fill=COIL_ON)
        labels = [f"W{i + 1}" for i in range(9)] + ["BC", "BM", "BF"]
        for i, c in enumerate(codes):
            x = ox + i * 40
            d.rectangle([x, py + 22, x + 30, py + 82], outline=(60, 66, 72))
            mid = py + 52
            top = mid - (c - 128) * 30 / 128
            d.rectangle([x + 3, min(mid, top), x + 27, max(mid, top)],
                        fill=(90, 160, 255) if c >= 128 else (255, 110, 90))
            d.text((x + 15, py + 92), labels[i], font=self.f["tiny"], fill=DIM, anchor="mm")
        # node, comparator, K10 and the lamp
        z = self._at(self.z_t, self.board.z_log, t)
        ny = oy + 312
        d.text((ox, ny), f"summing node z = {z:+.1f} steps", font=self.f["mono"], fill=FG)
        d.text((ox, ny + 20), f"comparator {'HIGH: K10 coil on' if z > 0 else 'low: K10 coil off'}",
               font=self.f["mono"], fill=COIL_ON if z > 0 else DIM)
        self._relay(d, ox + 400, oy + 298, K10, t, "K10")
        _drive, closed = self._state(K10, t)
        lx, ly = ox + 520, oy + 326
        d.ellipse([lx - 22, ly - 22, lx + 22, ly + 22],
                  fill=LAMP if closed else (30, 40, 34), outline=(80, 90, 84), width=2)
        d.text((lx + 34, ly - 8), "MATCH", font=self.f["big"], fill=LAMP if closed else DIM)
        ops = [bisect.bisect_right(ct, t) for ct in self.close_t]
        d.text((ox, oy + 346), f"operations so far: KI {sum(ops[:9])}  "
                               f"K {sum(ops[9:18])}  K10 {ops[18]}",
               font=self.f["tiny"], fill=DIM)

    # -- the logic analyser -------------------------------------------------------------
    def _lanes(self, d, x0, x1, y, h, times, log, t, colour, thin=False) -> None:
        t0 = t - self.WINDOW_MS
        scale = (x1 - x0) / self.WINDOW_MS
        state = self._at(times, log, t0)
        start = t0
        i = bisect.bisect_right(times, t0)
        edges = [(tt, v) for tt, v in log[i:] if tt <= t] + [(t, None)]
        for tt, v in edges:
            if state:
                xa, xb = x0 + (start - t0) * scale, x0 + (tt - t0) * scale
                if thin:
                    d.line([xa, y + h - 2, xb, y + h - 2], fill=colour, width=2)
                else:
                    d.rectangle([xa, y + 1, max(xb, xa + 1), y + h - 1], fill=colour)
            if v is not None:
                state, start = v, tt

    def _analyser(self, d, t, ox, oy) -> None:
        x0, x1 = ox + 90, W - 30
        d.rectangle([ox - 10, oy - 8, W - 20, H - 12], fill=(14, 16, 18),
                    outline=(50, 56, 62))
        d.text((ox, oy - 4), "the last 400 ms: coil driven (amber line), contact closed "
                             "(green bar)", font=self.f["small"], fill=DIM)
        lane, y = 10, oy + 16
        # I2C
        d.text((ox, y), "I2C", font=self.f["lane"], fill=DIM)
        colours = {"inputs": (41, 174, 255), "pots": (255, 166, 0),
                   "read": (120, 120, 140), "setup": (120, 120, 140)}
        scale = (x1 - x0) / self.WINDOW_MS
        for a, b, kind in self.host.bus:
            if b < t - self.WINDOW_MS or a > t:
                continue
            xa = x0 + (max(a, t - self.WINDOW_MS) - (t - self.WINDOW_MS)) * scale
            xb = x0 + (min(b, t) - (t - self.WINDOW_MS)) * scale
            d.rectangle([xa, y + 1, max(xb, xa + 1), y + lane - 1], fill=colours[kind])
        y += lane + 3
        for n in range(19):
            if n in (9, 18):
                y += 2
            d.text((ox, y), NAMES[n], font=self.f["lane"], fill=DIM)
            d.line([x0, y + lane - 1, x1, y + lane - 1], fill=(30, 34, 38))
            self._lanes(d, x0, x1, y, lane, self.contact_t[n], self.board.contact_log[n],
                        t, CLOSED)
            self._lanes(d, x0, x1, y, lane, self.drive_t[n], self.board.drive_log[n],
                        t, COIL_ON, thin=True)
            y += lane
        # MATCH reads
        y += 3
        d.text((ox, y), "MATCH read", font=self.f["lane"], fill=DIM)
        for rt, m in [(rt, m) for rt, m, _model in self.host.reads] + self.host.probes:
            if t - self.WINDOW_MS <= rt <= t:
                xr = x0 + (rt - (t - self.WINDOW_MS)) * scale
                d.line([xr, y, xr, y + lane], fill=LAMP if m else (238, 28, 33), width=2)
        y += lane + 2
        for ms in range(0, int(self.WINDOW_MS) + 1, 50):
            xr = x1 - ms * scale
            d.line([xr, y, xr, y + 3], fill=DIM)
            d.text((xr, y + 5), f"-{ms}" if ms else "now", font=self.f["tiny"],
                   fill=DIM, anchor="ma")


# --------------------------------------------------------------------------
# Sound
# --------------------------------------------------------------------------


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return data.astype(np.float32) / 32768.0


def soundtrack(board: Board, seconds: float) -> np.ndarray:
    """Every contact that moved, at the sample it moved."""
    engine = RelaySoundEngine(enabled=False)
    cues = {True: load_wav(engine.files[SOUND_CLICK]),
            False: load_wav(engine.files[SOUND_RELEASE])}
    track = np.zeros(int((seconds + 1) * SAMPLE_RATE), dtype=np.float32)
    for n, log in enumerate(board.contact_log):
        # Each unit rings at its own pitch and level, as real ones do.
        pitch = 1.0 + (unit_jitter(n + 40, 8.0) - 1.0)
        gain = unit_jitter(n + 80, 12.0)
        shaped = {}
        for closed, cue in cues.items():
            src = np.arange(0, len(cue) - 1, pitch)
            shaped[closed] = np.interp(src, np.arange(len(cue)), cue) * gain
        for t, closed in log[1:]:
            i = int(round(t / 1000 * SAMPLE_RATE))
            cue = shaped[closed]
            end = min(i + len(cue), len(track))
            track[i:end] += cue[:end - i]
    # A soft limiter: a whole rank closing within a millisecond is louder
    # than one relay, but never past full scale.
    return np.tanh(track * 1.4) * 0.9


def write_wav(path: Path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--out", type=Path, default=ROOT / "media" / "relay_bench_demo.mp4")
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument("--frame", type=float, metavar="SECONDS",
                        help="write one frame at this time to a PNG, and stop")
    args = parser.parse_args(argv)
    if shutil.which("ffmpeg") is None and args.frame is None:
        print("ffmpeg is not on PATH - install it to record.", file=sys.stderr)
        return 1

    demo = Demo()
    demo.run()
    seconds = demo.host.t / 1000
    reads = demo.host.reads
    agree = sum(m == model for _t, m, model in reads)
    print(f"{seconds:.1f} s, {len(reads)} MATCH reads, {agree} agree with the model")
    renderer = Renderer(demo)
    if args.frame is not None:
        out = args.out.with_suffix(".png")
        renderer.frame(args.frame * 1000).save(out)
        print(f"  {out}")
        return 0

    audio = args.out.with_suffix(".wav")
    write_wav(audio, soundtrack(demo.board, seconds))
    frames = int(seconds * args.fps) + 1
    video = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-framerate", str(args.fps), "-i", "-",
         "-i", str(audio),
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
         "-c:a", "aac", "-b:a", "160k", "-shortest", str(args.out)],
        stdin=subprocess.PIPE)
    for n in range(frames):
        video.stdin.write(renderer.frame(n * 1000 / args.fps).tobytes())
        if n % (args.fps * 10) == 0:
            print(f"  {n / args.fps:5.0f} s of {seconds:.0f}", flush=True)
    video.stdin.close()
    video.wait()
    audio.unlink()
    print(f"  {args.out}")
    return 0 if video.returncode == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

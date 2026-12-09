"""
ltspice_screens.py
==================

Regenerate the LTspice screenshots in ``circuit/digipot/screens/`` - the
schematic views and every digit's waveforms - from LTspice itself.

Windows only (it drives the LTspice GUI). For each image it starts its *own*
LTspice process, waits for the window, captures it with ``PrintWindow`` and
terminates that process by PID, so LTspice windows you already have open are
never touched. ``PrintWindow`` asks the window to draw itself, so nothing on
top of it - a notification, another window - can end up in an image.

Steps
-----
1. **Schematic views.** :func:`digipot_export.ltspice_schematic` draws the
   whole circuit, and subsets of it: the weight channels, the bias channels
   with the comparator, the output stage, and the relay ranks. Each is opened
   in LTspice and zoomed to fit with the toolbar's Zoom Extents button.
2. **Waveforms.** Each digit's transient (three frames) is run in batch; a
   ``.plt`` file beside the ``.raw`` tells LTspice which traces to plot:
   the comparator input in mV, the comparator output, the K10 coil current
   and the lamp current. Trace IDs in a ``.plt`` index the ``.raw`` file's
   variables, so they are read from its header rather than assumed.
3. **Captions.** Each waveform gets the measured node voltage and verdict per
   frame, read from that run's own log, then everything is tiled into two
   contact sheets.

Usage::

    python src/ltspice_screens.py
    python src/ltspice_screens.py --digit 5 --zoom-button 754 97

``--zoom-button`` is where LTspice's Zoom Extents button sits on screen, in
physical pixels; it depends on display scaling. The default suits a
maximised window at 150% scaling.
"""

from __future__ import annotations

import argparse
import ctypes
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from digipot_export import (
    DigipotCircuit,
    frame_times,
    frames_for,
    ltspice_schematic,
    parse_measures,
    run,
    transient_netlist,
)
from digits import DIGITS, DigitLibrary

EXE = Path.home() / "AppData/Local/Programs/ADI/LTspice/LTspice.exe"

#: Schematic views: file stem, the sections drawn, and the caption.
VIEWS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("schematic_0_overview", ("core", "output", "relays"),
     "The whole simulated circuit: every element of the netlist, drawn"),
    ("schematic_1_weights", ("weights",),
     "Weight channels W1-W9: pot (two halves + wiper), relay contact, "
     "1 MOhm into the summing node"),
    ("schematic_2_bias", ("bias",),
     "Bias channels (x8 buffered, x2, x1), the node, the LT1716 and the "
     "buffered 2.5 V reference"),
    ("schematic_3_output", ("output",),
     "Output: comparator -> TBD62083 sink channel -> K10 coil -> contact "
     "-> lamp"),
    ("schematic_4_relays_a", ("relays_a",),
     "Relay ranks, pixels P0-P4: sink channel, input relay KI, weight relay "
     "K, clamps"),
    ("schematic_5_relays_b", ("relays_b",),
     "Relay ranks, pixels P5-P8, and supply decoupling"),
)

#: Waveform panes as (trace, y min, y tick, y max). LTspice stacks panes
#: bottom-up, so the decision - the comparator input - is listed last.
PANES = (("V(ma_lamp)", 0, 2, 12), ("V(ma_k10)", 0, 5, 35),
         ("V(cmp_out)", 0, 1, 6), ("V(margin_mv)", -400, 100, 400))


# --------------------------------------------------------------------------
# Driving LTspice
# --------------------------------------------------------------------------


def _win32():
    import win32con
    import win32gui
    import win32process
    import win32ui
    return win32con, win32gui, win32process, win32ui


def _windows_of(pid: int) -> list[int]:
    _con, gui, process, _ui = _win32()
    found: list[int] = []

    def visit(hwnd, _extra):
        if gui.IsWindowVisible(hwnd):
            _thread, owner = process.GetWindowThreadProcessId(hwnd)
            if owner == pid and gui.GetWindowText(hwnd).startswith("LTspice"):
                found.append(hwnd)
    gui.EnumWindows(visit, None)
    return found


def _capture(hwnd: int):
    """The window, drawn by itself - never whatever happens to cover it."""
    from PIL import Image

    _con, gui, _process, ui = _win32()
    left, top, right, bottom = gui.GetWindowRect(hwnd)
    width, height = right - left, bottom - top
    dc = gui.GetWindowDC(hwnd)
    src = ui.CreateDCFromHandle(dc)
    mem = src.CreateCompatibleDC()
    bitmap = ui.CreateBitmap()
    bitmap.CreateCompatibleBitmap(src, width, height)
    mem.SelectObject(bitmap)
    try:
        ctypes.windll.user32.PrintWindow(hwnd, mem.GetSafeHdc(), 2)
        info, bits = bitmap.GetInfo(), bitmap.GetBitmapBits(True)
        return Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]),
                                bits, "raw", "BGRX", 0, 1)
    finally:
        gui.DeleteObject(bitmap.GetHandle())
        mem.DeleteDC()
        src.DeleteDC()
        gui.ReleaseDC(hwnd, dc)


def grab(path: Path, out: Path, *, click: tuple[int, int] | None = None,
         wait: float = 5.0, settle: float = 2.5) -> None:
    """Open *path* in a fresh LTspice, maximise it, capture it to *out*."""
    con, gui, _process, _ui = _win32()
    user32 = ctypes.windll.user32
    proc = subprocess.Popen([str(EXE), str(path)])
    try:
        deadline, hwnd = time.time() + 60, None
        while time.time() < deadline and hwnd is None:
            windows = _windows_of(proc.pid)
            hwnd = windows[0] if windows else None
            time.sleep(0.5)
        if hwnd is None:
            raise RuntimeError(f"LTspice never opened {path.name}")
        time.sleep(wait)
        gui.ShowWindow(hwnd, con.SW_MAXIMIZE)
        time.sleep(1.5)
        if click is not None:
            gui.SetForegroundWindow(hwnd)
            time.sleep(0.3)
            user32.SetCursorPos(*click)
            user32.mouse_event(2, 0, 0, 0, 0)       # left down
            user32.mouse_event(4, 0, 0, 0, 0)       # left up
        time.sleep(settle)
        _capture(hwnd).save(out)
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


# --------------------------------------------------------------------------
# Waveform plots
# --------------------------------------------------------------------------


def raw_variables(raw: Path) -> dict[str, int]:
    """Variable name -> index, from a binary .raw file's UTF-16 header."""
    data = raw.read_bytes()
    header = data[:data.find("Binary:".encode("utf-16-le"))].decode(
        "utf-16-le", errors="replace")
    found: dict[str, int] = {}
    # "No. Variables:" comes first; the list follows the line-start one.
    for line in header.split("\nVariables:")[1].splitlines():
        match = re.match(r"\s*(\d+)\s+(\S+)\s+(\S+)", line)
        if match:
            found[match.group(2).lower()] = int(match.group(1))
    return found


def plot_settings(raw: Path, stop_s: float) -> bytes:
    """A .plt for LTspice's waveform viewer: one trace per pane."""
    index = raw_variables(raw)
    panes = []
    for trace, lo, tick, hi in PANES:
        panes.append(
            "   {\n"
            f"      traces: 1 {{{524288 + index[trace.lower()]},0,\"{trace}\"}}\n"
            f"      X: ('m',0,0,{stop_s / 10:g},{stop_s:g})\n"
            f"      Y[0]: (' ',0,{lo},{tick},{hi})\n"
            "      Y[1]: ('_',0,1e+308,0,-1e+308)\n"
            f"      Volts: (' ',0,0,0,{lo},{tick},{hi})\n"
            "      Log: 0 0 0\n"
            "      GridStyle: 1\n"
            "   }")
    text = ("[Transient Analysis]\n{\n"
            f"   Npanes: {len(PANES)}\n   Active Pane: 0\n"
            + ",\n".join(panes) + "\n}\n")
    return text.encode("utf-16-le")


def _log(path: Path) -> str:
    raw = path.read_bytes()
    return (raw.decode("utf-16-le", errors="replace") if raw[1:2] == bytes(1)
            else raw.decode("utf-8", errors="replace"))


# --------------------------------------------------------------------------
# Captions and sheets
# --------------------------------------------------------------------------


def _captioned(image, lines):
    from PIL import Image, ImageDraw

    bar = 20 + 40 * len(lines)
    canvas = Image.new("RGB", (image.width, image.height + bar), "white")
    canvas.paste(image, (0, 0))
    draw = ImageDraw.Draw(canvas)
    for n, (text, colour, font) in enumerate(lines):
        draw.text((24, image.height + 12 + 40 * n), text, fill=colour, font=font)
    return canvas


def _tile(images, columns: int, path: Path) -> None:
    from PIL import Image

    w = max(i.width for i in images)
    h = max(i.height for i in images)
    rows = (len(images) + columns - 1) // columns
    sheet = Image.new("RGB", (w * columns + 24 * (columns - 1),
                              h * rows + 24 * (rows - 1)), "#dddddd")
    for n, image in enumerate(images):
        sheet.paste(image, ((n % columns) * (w + 24), (n // columns) * (h + 24)))
    sheet.save(path, optimize=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--out", type=Path,
                        default=Path("circuit/digipot/screens"))
    parser.add_argument("--digit", type=int, choices=DIGITS, default=5,
                        help="digit the schematic views are programmed for")
    parser.add_argument("--zoom-button", type=int, nargs=2, default=(754, 97),
                        metavar=("X", "Y"),
                        help="screen position of LTspice's Zoom Extents "
                             "button, physical pixels")
    args = parser.parse_args(argv)
    if sys.platform != "win32" or not EXE.exists():
        print("needs Windows and LTspice at " + str(EXE), file=sys.stderr)
        return 1

    from PIL import ImageFont

    # Physical pixels throughout: at 150% scaling an unaware process gets a
    # scaled-down capture and clicks that land somewhere else.
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    title = ImageFont.truetype("C:/Windows/Fonts/seguisb.ttf", 30)
    body = ImageFont.truetype("C:/Windows/Fonts/segoeui.ttf", 26)
    grey, green, red = "#333333", "#1f9d4c", "#d23b30"

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    library = DigitLibrary.load()
    circuit = DigipotCircuit()

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        frames = frames_for(library, args.digit)
        sheets = []
        for stem, sections, caption in VIEWS:
            asc = work / f"{stem}.asc"
            asc.write_text(ltspice_schematic(circuit, library[args.digit].pots,
                                             args.digit, frames,
                                             sections=sections),
                           encoding="utf-8")
            grab(asc, work / f"{stem}.png", click=tuple(args.zoom_button))
            from PIL import Image
            image = _captioned(Image.open(work / f"{stem}.png").convert("RGB"),
                               [(caption, grey, title)])
            image.save(out / f"{stem}.png")
            sheets.append(image)
            print(f"  {stem}.png")

        waves = []
        for digit in DIGITS:
            frames = frames_for(library, digit)
            pots = library[digit].pots
            cir = work / f"wave_{digit}.cir"
            cir.write_text(transient_netlist(circuit, pots, digit, frames),
                           encoding="utf-8")
            measured = parse_measures(run(cir))
            raw = cir.with_suffix(".raw")
            stop = (frame_times(frames)[-1][1] + 30.0) / 1000.0
            cir.with_suffix(".plt").write_bytes(plot_settings(raw, stop))
            grab(raw, work / f"wave_{digit}.png")

            lines = [(f'Programmed for "{digit}"   -   wiper registers '
                      + " ".join(map(str, pots.registers())), grey, title)]
            for k, (frame, (start, _end)) in enumerate(
                    zip(frames, frame_times(frames))):
                fired = abs(measured.get(f"k10_{k}") or 0.0) > 0.0211
                note = ("" if fired == pots.fires(frame.bits) else "   MISMATCH")
                if fired and k > 0:
                    note += ("   (false alarm: at 3x3 this digit looks like "
                             "the target)")
                node = (measured.get(f"node{k}") or 0.0) * 1000.0
                lines.append((f"{start:4.0f} ms  {frame.text}  "
                              f"{frame.label:<24}  node {node:+7.1f} mV  ->  "
                              f"{'FIRE' if fired else 'hold'}{note}",
                              green if fired else red, body))
            from PIL import Image
            image = _captioned(Image.open(work / f"wave_{digit}.png")
                               .convert("RGB"), lines)
            image.save(out / f"waveform_{digit}.png")
            waves.append(image)
            print(f"  waveform_{digit}.png")

    _tile(sheets, 2, out / "sheet_schematic.png")
    _tile(waves, 2, out / "sheet_waveforms.png")
    print(f"Wrote {len(sheets) + len(waves) + 2} images to {out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

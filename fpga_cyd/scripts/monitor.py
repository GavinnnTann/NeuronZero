"""
monitor.py - watch the FPGA relay board's status lines on the PC.

The CMOD A7 prints a line over its USB-UART (115200 8N1) whenever a frame
settles or the program changes:

    F=010010010 Z=+0055 M=1
    W=040 070 060 040 0D0 050 080 080 050 07D 080 080

This decodes them: programs as the digit and input mode whose codes they
are (from digit_neurons.json and digit_neurons_features.json), and frames
with the verdict - as a 3x3 picture after a pixel program, or as the names
of the features that are lit after a feature program. The board itself
cannot tell the two apart; the last program it was sent can.

    python fpga_cyd/scripts/monitor.py                     # D2XX, this board
    python fpga_cyd/scripts/monitor.py --port COM7         # or a COM port

Digilent's FT2232 usually exposes no COM port on Windows, so the default is
D2XX by serial number (pip install ftd2xx); see fpga_link.py.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fpga_link import FTDI_PREFIX, LinkError, _D2xxTransport, _SerialTransport  # noqa: E402

DEFAULT_PORT = "ftdi:210328B99660B"


def program_names() -> dict[tuple[int, ...], tuple[int, str]]:
    """Twelve wiper codes -> (digit, input mode), for both libraries."""
    from digits import DIGITS, INPUTS, DigitLibrary
    names = {}
    for mode in INPUTS:
        try:
            library = DigitLibrary.load(inputs=mode)
        except (OSError, ValueError):
            continue
        names.update({tuple(library[d].pots.registers()): (d, mode)
                      for d in DIGITS})
    return names


def describe(line: str, programs: dict[tuple[int, ...], tuple[int, str]],
             state: dict) -> str:
    """One status line, decoded; *state* remembers the last program's mode."""
    if line.startswith("F=") and len(line) >= 11:
        bits = line[2:11]              # P0 first, as the board prints them
        verdict = "MATCH" if line.rstrip().endswith("M=1") else "no match"
        from digits import MODE_FEATURES
        if state.get("mode") == MODE_FEATURES:
            import features
            lit = [f.name for f, b in zip(features.FEATURES, bits) if b == "1"]
            return f"{line}   {' '.join(lit) or '(none)':<34} {verdict}"
        rows = ["".join("#" if b == "1" else "." for b in bits[r * 3:r * 3 + 3])
                for r in range(3)]
        return f"{line}   {' '.join(rows)}   {verdict}"
    if line.startswith("W="):
        try:
            codes = tuple(int(c, 16) for c in line[2:].split())
        except ValueError:
            return line
        known = programs.get(codes)
        state["mode"] = known[1] if known else None
        name = (f'program for "{known[0]}" ({known[1]})' if known
                else "custom program")
        return f"{line}   {name}"
    return line


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", default=DEFAULT_PORT,
                        help=f"COMx, or ftdi:<serial> (default {DEFAULT_PORT})")
    args = parser.parse_args()

    try:
        link = (_D2xxTransport(args.port, 115200, 0.2)
                if args.port.startswith(FTDI_PREFIX)
                else _SerialTransport(args.port, 115200, 0.2))
    except LinkError as error:
        print(error, file=sys.stderr)
        return 1

    programs = program_names()
    state: dict = {}
    print(f"listening on {args.port} - Ctrl+C to stop")
    buffer = b""
    try:
        while True:
            buffer += link.read(64)
            while b"\n" in buffer:
                raw, buffer = buffer.split(b"\n", 1)
                line = raw.decode("ascii", errors="replace").strip()
                if line:
                    print(describe(line, programs, state), flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        link.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

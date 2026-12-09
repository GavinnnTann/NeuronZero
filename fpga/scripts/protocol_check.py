#!/usr/bin/env python3
"""Verify the board's wire protocol without a board.

Runs the exported top level through Icarus Verilog, driving its UART receive
pin with a byte stream produced by the real host encoder and decoding whatever
comes back off its transmit pin with the real host decoder.

That closes the loop the hardware would otherwise have to:

    fpga_link.RelayLinkProtocol.encode  ->  tb_stimulus.txt
                                        ->  uart_rx (bit by bit)
                                        ->  frame FSM -> relay_neuron
                                        ->  uart_tx  (bit by bit)
                                        ->  tb_replies.txt
    fpga_link.RelayLinkProtocol.decode  ->  compared against the PyTorch model

A mismatch anywhere - byte order, sign extension, checksum, FSM off-by-one -
shows up here rather than on the bench.

Usage:
    python scripts/protocol_check.py [--patterns N] [--all]
"""

from __future__ import annotations

import argparse
import random
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FPGA_ROOT = HERE.parent
PROJECT_ROOT = FPGA_ROOT.parent

# The host protocol and the trained model both live in the parent project.
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from fpga_link import RelayLinkProtocol                      # noqa: E402
from model import NeuronInference, all_patterns, quantise    # noqa: E402

CORE = "relay_neuron"
TOP = f"{CORE}_top"


def build_patterns(count: int, use_all: bool) -> list[list[int]]:
    """Pick the frames to exercise, always including the interesting ones."""
    every = all_patterns().astype(int).tolist()
    if use_all:
        return every

    ring = [1, 1, 1, 1, 0, 1, 1, 1, 1]
    chosen = [
        ring,                                 # the ideal "0"
        [1] * 9,                              # solid: centre relay inhibits
        [0] * 9,                              # blank
        [1, 1, 1, 1, 0, 1, 1, 1, 0],          # ring with one gap: still a "0"
        [1, 1, 1, 1, 0, 1, 1, 0, 0],          # two gaps: no longer a "0"
        [1, 0, 0, 0, 1, 0, 0, 0, 1],          # diagonal
    ]
    rng = random.Random(20260923)
    pool = [p for p in every if p not in chosen]
    chosen += rng.sample(pool, max(count - len(chosen), 0))
    return chosen[:max(count, len(chosen))]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patterns", type=int, default=24,
                        help="how many frames to exercise (default: 24)")
    parser.add_argument("--all", action="store_true",
                        help="exercise all 512 frames (slower)")
    parser.add_argument("--keep", action="store_true",
                        help="keep the simulation artefacts for inspection")
    args = parser.parse_args()

    if shutil.which("iverilog") is None or shutil.which("vvp") is None:
        print("SKIP: Icarus Verilog (iverilog/vvp) is not on PATH.")
        print("      Install it to run the protocol check, or use the")
        print("      exhaustive core bench in testbench/ under any simulator.")
        return 0

    work = FPGA_ROOT / "sim_work"
    work.mkdir(parents=True, exist_ok=True)

    patterns = build_patterns(args.patterns, args.all)
    print(f"Protocol check: {len(patterns)} frames through {TOP}")

    # ---- stimulus, straight from the host encoder ----------------------
    stimulus = RelayLinkProtocol.encode_many(patterns)
    (work / "tb_stimulus.txt").write_text(
        "\n".join(f"{b:02X}" for b in stimulus) + "\n", encoding="ascii")

    # ---- compile + run --------------------------------------------------
    sources = [
        FPGA_ROOT / "testbench" / f"tb_{TOP}.v",
        FPGA_ROOT / "src_main" / f"{TOP}.v",
        FPGA_ROOT / "src_main" / f"{CORE}.v",
        FPGA_ROOT / "src_main" / "uart_rx.v",
        FPGA_ROOT / "src_main" / "uart_tx.v",
    ]
    missing = [s for s in sources if not s.exists()]
    if missing:
        print("FAIL: missing sources:")
        for path in missing:
            print(f"  {path}")
        return 1

    compile_cmd = ["iverilog", "-g2005", "-o", "tb.vvp"] + [str(s) for s in sources]
    result = subprocess.run(compile_cmd, cwd=work, capture_output=True, text=True)
    if result.returncode != 0:
        print("FAIL: compilation error")
        print(result.stdout + result.stderr)
        return 1

    # Tell the bench exactly how many stimulus bytes to read, so $readmemh
    # reads a precise range instead of warning about a short file.
    result = subprocess.run(["vvp", "tb.vvp", f"+nbytes={len(stimulus)}"],
                            cwd=work, capture_output=True, text=True)
    print("  " + result.stdout.strip().replace("\n", "\n  "))
    if result.returncode != 0:
        print(result.stderr)
        return 1

    # ---- decode with the host decoder ----------------------------------
    replies_path = work / "tb_replies.txt"
    if not replies_path.exists():
        print("FAIL: the testbench produced no replies")
        return 1
    captured = bytes(int(line, 16) for line in
                     replies_path.read_text(encoding="ascii").split())

    try:
        replies = RelayLinkProtocol.decode_stream(captured)
    except Exception as error:
        print(f"FAIL: could not decode the reply stream: {error}")
        return 1

    if len(replies) != len(patterns):
        print(f"FAIL: sent {len(patterns)} frames but got {len(replies)} replies")
        return 1

    # ---- compare against the model --------------------------------------
    inference, _ = NeuronInference.load_or_train(verbose=False)
    fixed = quantise(inference)

    errors = 0
    for pattern, reply in zip(patterns, replies):
        expected_acc, expected_fired = fixed.classify(pattern)
        if reply.is_zero != expected_fired or reply.accumulator != expected_acc:
            errors += 1
            if errors <= 5:
                bits = "".join(str(b) for b in pattern)
                print(f"  MISMATCH {bits}: board is_zero={int(reply.is_zero)} "
                      f"acc={reply.accumulator:+d}  |  model "
                      f"is_zero={int(expected_fired)} acc={expected_acc:+d}")

    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)

    if errors:
        print(f"\nFAIL: {errors} of {len(patterns)} frames disagreed")
        return 1

    print(f"\nPASS - {TOP} agrees with the PyTorch model on all "
          f"{len(patterns)} frames,")
    print("       end to end through the real UART framing.")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())

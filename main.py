"""
main.py
=======

Entry point for the relay neural accelerator digital twin.

Typical use::

    python main.py                 # load cached weights, open the GUI
    python main.py --retrain       # retrain from scratch, then open the GUI
    python main.py --demo          # no GUI: print a full trace to the console
    python main.py --self-test     # verify the model and the plan generator
    python main.py --verilog out.v # dump synthesisable HDL for the FPGA build

Options::

    --timing FAM   relay family setting the real pace (signal/power/reed/...)
    --speed N      slow-motion factor; 1 = true hardware speed (~11 ms)
    --clock HZ     run off a master clock instead, with an audible tick
    --no-sound     start with relay click sounds muted
    --epochs N     training epochs when retraining
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Every module but this entry point lives in src/.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import features  # noqa: E402
from model import (  # noqa: E402
    DEFAULT_CHECKPOINT,
    N_INPUTS,
    NeuronInference,
    bits_to_ascii,
    is_zero_pattern,
    quantise,
    truth_table,
)
from circuit_export import LadderCircuit, check_circuit, coil_drives  # noqa: E402
from digits import MODE_FEATURES, MODE_PIXELS, WEIGHT_GRID, DigitLibrary  # noqa: E402
from relay import RELAY_FAMILIES, RelayNetwork, describe_plan  # noqa: E402


def _make_console_unicode_safe() -> None:
    """Windows consoles default to cp1252 and cannot print block glyphs."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# --------------------------------------------------------------------------
# Headless modes
# --------------------------------------------------------------------------


def run_demo(inference: NeuronInference, bits: list[int],
             timing, speed: float | None, clock_hz: float | None) -> None:
    """Print the 3x3 image, the full propagation plan and the arithmetic.

    Useful for checking the pipeline over SSH, and as the stimulus reference
    for an FPGA testbench.
    """
    trace = inference.trace(bits)
    network = RelayNetwork(inference.weights, inference.bias)
    network.load_inputs(trace.inputs)
    plan = network.build_plan(trace, timing=timing, speed=speed,
                              clock_hz=clock_hz)

    print("INPUT BITMAP")
    print(bits_to_ascii(trace.inputs))
    print(f"\ninput vector   {trace.format_vector()}")
    print(f"weights        {trace.format_weights()}")

    print("\nWEIGHTED CONTRIBUTIONS")
    for i in range(N_INPUTS):
        print(f"  {int(trace.inputs[i])} x {trace.weights[i]:+7.3f} "
              f"= {trace.contributions[i]:+8.3f}   "
              f"Σ = {trace.running_sums[i]:+8.3f}")

    print(f"\nweighted sum   {trace.weighted_sum:+.4f}")
    print(f"bias           {trace.bias:+.4f}")
    print(f"threshold (-b) {trace.sum_threshold:+.4f}")
    print(f"final score z  {trace.logit:+.4f}")
    print(f"sigmoid(z)     {trace.probability:.6f}")
    print(f"classification {trace.label}"
          f"   (ground truth: {'0' if is_zero_pattern(trace.inputs) else 'NOT 0'})")

    print()
    print(describe_plan(plan))


def run_self_test(inference: NeuronInference) -> int:
    """Exercise the model, the trace and the plan generator; return an exit code.

    Checks the things that would silently ruin the demo:

    1. the neuron reproduces the ground-truth rule on all 512 inputs,
    2. the trace arithmetic agrees with the neuron's own logit,
    3. the propagation plan is ordered, complete and ~5 stages long,
    4. the fixed-point pipeline still matches the float one,
    5. the relay build's component list - the thing the BOM, SPICE and
       Altium are generated from - is fully wired, clamped, and computes
       the neuron's answer on all 512 inputs, contact by contact,
    6. every digit in both reprogrammable libraries - 3x3 pixels and the
       nine features: its pot codes give its neuron's answer on all 512
       inputs, clear of the threshold;
    7. the three Flappy Bird programs, the same way;
    8. SCAN's head-to-heads, the same way;
    9. the ASIC: every program in the chip cell's integer form, and the
       vectors the chip's testbenches use still current.
    """
    failures: list[str] = []

    # 1. exhaustive accuracy
    x, y = truth_table()
    wrong = [row for row, label in zip(x, y)
             if float(inference.trace(row).fired) != float(label)]
    print(f"[1] exhaustive accuracy .... "
          f"{(len(x) - len(wrong)) / len(x) * 100:.2f}%  "
          f"({len(wrong)} wrong of {len(x)})")
    if wrong:
        failures.append(f"{len(wrong)} of 512 patterns misclassified")

    # 2. trace arithmetic self-consistency
    worst = 0.0
    for row in x[::7]:
        trace = inference.trace(row)
        recomputed = float(trace.contributions.sum()) + trace.bias
        worst = max(worst, abs(recomputed - trace.logit))
    print(f"[2] trace vs logit ......... max error {worst:.2e}")
    if worst > 1e-4:
        failures.append(f"trace arithmetic disagrees with the model ({worst:.2e})")

    # 3. propagation plan structure
    network = RelayNetwork(inference.weights, inference.bias)
    trace = inference.trace([1, 1, 1, 1, 0, 1, 1, 1, 1])
    network.load_inputs(trace.inputs)
    plan = network.build_plan(trace)
    times = [e.time_ms for e in plan]
    stages = {e.stage for e in plan}
    kinds = {e.kind for e in plan}
    print(f"[3] plan ................... {len(plan)} events, "
          f"{plan.total_ms} ms, stages {sorted(stages)}")
    if times != sorted(times):
        failures.append("plan events are not in chronological order")
    if stages != {1, 2, 3, 4, 5}:
        failures.append(f"expected 5 stages, got {sorted(stages)}")
    for required in ("input_tap", "coil", "sum_step", "threshold", "output"):
        if required not in kinds:
            failures.append(f"plan is missing '{required}' events")

    # 3b. replaying the plan must reproduce the trace
    for event in plan:
        network.apply(event)
    if abs(network.bus.total - trace.weighted_sum) > 1e-6:
        failures.append("replaying the plan does not reproduce the weighted sum")
    if network.output_lamp.lit != trace.fired:
        failures.append("replaying the plan does not reproduce the verdict")
    print(f"[4] plan replay ............ sum {network.bus.total:+.4f} "
          f"vs trace {trace.weighted_sum:+.4f}, "
          f"lamp {'lit' if network.output_lamp.lit else 'dark'}")

    # 4. fixed point
    fixed = quantise(inference)
    print(f"[5] fixed point Q.{fixed.frac_bits} ....... "
          f"{fixed.truth_table_accuracy * 100:.2f}% over all 512 inputs")
    if fixed.truth_table_accuracy < 1.0:
        failures.append("fixed-point pipeline diverges from the float model")

    # 5. the relay netlist, every build variant, against the neuron itself
    def neuron(bits) -> bool:
        return bool(inference.trace(list(bits)).fired)

    variants = [(rank, drive) for rank in (True, False)
                for drive in ("serial", "direct")]
    for rank, drive in variants:
        problems = check_circuit(LadderCircuit(input_rank=rank, drive=drive),
                                 reference=neuron)
        failures += [f"relay netlist ({'input rank' if rank else 'no rank'}, "
                     f"{drive}): {problem}" for problem in problems]
    print(f"[6] relay netlist .......... {len(variants)} builds, "
          f"512/512 contact by contact"
          + ("" if not any("relay netlist" in f for f in failures)
             else "  - FAILED"))

    # 6. every coil has to pull in at the nominal supply
    drives = coil_drives(LadderCircuit())
    print("[7] coil margin ............ " + ", ".join(
        f"{d['rank']} {d['margin'] * 100:+.1f}%" for d in drives))
    failures += [f"{d['rank']} coils never pull in at the nominal supply"
                 for d in drives if d["margin"] <= 0]

    # 7. the reprogrammable neuron: every digit's pots against its neuron,
    #    for both ways of filling the nine inputs.
    for tag, inputs in (("[8] pixel library ..........", MODE_PIXELS),
                        ("[9] feature library ........", MODE_FEATURES)):
        try:
            library = DigitLibrary.load(inputs=inputs)
        except OSError:
            failures.append(f"no {inputs} library - run python src/digits.py")
            continue
        except ValueError as error:
            failures.append(str(error))
            continue
        # A blank frame is the machine at rest: no digit may light the lamp.
        bad = [n.digit for n in library.neurons.values()
               if n.check.agree != 512 or n.check.margin_steps < WEIGHT_GRID // 2
               or n.pots.fires([0] * N_INPUTS)]
        print(f"{tag} {len(library.neurons)} digits, pots "
              f"512/512, margin >= "
              f"{min(n.check.margin_steps for n in library.neurons.values())} steps, "
              "dark on a blank frame"
              + (f"  - FAILED on {bad}" if bad else ""))
        failures += [f'{inputs} "{d}": pots disagree, sit on the threshold, or '
                     "fire on a blank frame" for d in bad]

    # 8. the feature sensor reads a finger at any size: the CYD's boot ring
    #    drawn 60, 120 and 180 px across lands on the same nine bits, with a
    #    loop in each half.
    rings = [features.extract_strokes(
                 [[(120 + (x - 120) * s, 100 + (y - 100) * s)
                   for x, y in features.RING]]).bits
             for s in (1, 2, 3)]
    loops = [i for i, f in enumerate(features.FEATURES)
             if f.kind == features.HOLE_AREA]
    sized = all((r == rings[0]).all() for r in rings) and rings[0][loops].all()
    print("[10] sensor at any size .... a \"0\" drawn 60, 120, 180 px across: "
          + "".join(str(int(b)) for b in rings[0])
          + ("" if sized else "  - FAILED"))
    if not sized:
        failures.append("the feature sensor reads one \"0\" differently at "
                        "different sizes, or misses its loops")

    # 9. Flappy Bird: the three trained programs on the pots - the node the
    #    pots make is the neuron's, clear of the threshold on all 512 inputs,
    #    and a frame with nothing lit is a wait.
    import flappy

    try:
        games = flappy.load_programs()
    except OSError:
        failures.append("no flappy_programs.json - run python src/flappy.py --train")
        games = []
    bad = []
    for p in games:
        nodes = [p.node(bits) for bits in range(512)]
        on_pots = p.pots
        pots = [on_pots.node_steps(flappy.bit_list(bits)) for bits in range(512)]
        regs = p.registers()
        if (nodes != pots or min(abs(z) for z in nodes) < WEIGHT_GRID // 2
                or p.node(0) >= 0 or not all(32 <= r <= 224 for r in regs[:9])):
            bad.append(p.profile)
    if games:
        print(f"[11] flappy programs ....... {len(games)} profiles "
              f"({', '.join(p.profile for p in games)}), pots 512/512, margin "
              f">= {WEIGHT_GRID // 2} steps, a blank frame waits"
              + (f"  - FAILED on {bad}" if bad else ""))
    failures += [f"flappy {name}: pots disagree, sit on the threshold, leave "
                 "32-224, or flap on a blank frame" for name in bad]

    # 10. SCAN's head-to-heads: every pair program's pots against its neuron,
    #     clear of the threshold on all 512 inputs, one for every pair.
    from digits import PAIRS, check_program, load_pairs

    try:
        pairs = load_pairs()
    except OSError:
        failures.append("no digit_pairs_features.json - run python src/digits.py "
                        "--train-pairs")
        pairs = {}
    except ValueError as error:
        failures.append(str(error))
        pairs = {}
    checks = {k: check_program(p) for k, p in pairs.items()}
    bad = [k for k, c in checks.items()
           if c.agree != 512 or c.margin_steps < WEIGHT_GRID // 2]
    if pairs:
        print(f"[12] scan head-to-heads .... {len(pairs)} pairs, pots 512/512, "
              f"margin >= {min(c.margin_steps for c in checks.values())} steps"
              + (f"  - FAILED on {bad}" if bad else ""))
        if sorted(pairs) != list(PAIRS):
            failures.append("digit_pairs_features.json does not hold every pair")
    failures += [f'head-to-head "{a}" or "{b}": pots disagree or sit on the '
                 "threshold" for a, b in bad]

    # 11. the ASIC: every program above in the chip cell's integer form,
    #     and the vectors the chip's testbenches use still current.
    sys.path.insert(0, str(Path(__file__).resolve().parent / "asic"))
    import weight_study

    summary, bad = weight_study.self_check()
    print(f"[13] asic programs ......... {summary}" + ("  - FAILED" if bad else ""))
    failures += bad

    print()
    if failures:
        print("SELF TEST FAILED")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("SELF TEST PASSED")
    return 0


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="main.py",
        description="Relay neural accelerator - a digital twin of a 3x3 "
                    'digit-"0" detector built from electromechanical relays.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--retrain", action="store_true",
                        help="retrain the neuron instead of loading the checkpoint")
    parser.add_argument("--epochs", type=int, default=1500,
                        help="training epochs (default: 1500)")
    parser.add_argument("--checkpoint", type=Path, default=DEFAULT_CHECKPOINT,
                        help="where the learned parameters live")
    parser.add_argument("--timing", choices=sorted(RELAY_FAMILIES),
                        default="signal",
                        help="relay family whose real switching times pace "
                             "the animation (default: signal)")
    parser.add_argument("--speed", type=float, default=None,
                        help="slow-motion factor; 1 = true hardware pace "
                             "(~11 ms for signal relays). Default: 100")
    parser.add_argument("--clock", type=float, metavar="HZ", default=None,
                        help="pace the machine off a master clock at HZ "
                             "instead, the way a relay computer does "
                             "(try 4). Adds an audible tick on every beat")
    parser.add_argument("--digit", type=int, choices=range(10), metavar="N",
                        help="start with the relays reprogrammed to detect "
                             "digit N (weights from digits.py, trained on "
                             "MNIST) instead of the ladder's \"0\"")
    parser.add_argument("--features", action="store_true",
                        help="feed the digit programs the nine features "
                             "(features.py) instead of 3x3 pixels; with no "
                             "--digit, starts on \"0\"")
    parser.add_argument("--no-sound", action="store_true",
                        help="start with relay sounds muted")
    parser.add_argument("--demo", nargs="?", const="111101111", metavar="BITS",
                        help="print a console trace for a 9-bit pattern "
                             "(default: 111101111, the ideal '0') and exit")
    parser.add_argument("--self-test", action="store_true",
                        help="verify model, trace and propagation plan, then exit")
    parser.add_argument("--verilog", type=Path, metavar="FILE",
                        help="write synthesisable Verilog for the trained "
                             "neuron, plus an exhaustive testbench, and exit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    _make_console_unicode_safe()
    args = parse_args(argv)

    inference, report = NeuronInference.load_or_train(
        args.checkpoint, retrain=args.retrain, epochs=args.epochs,
        verbose=True,
    )
    if report is not None and not args.retrain:
        pass  # a first-run training report was already printed

    # ---- headless modes -------------------------------------------------
    if args.self_test:
        return run_self_test(inference)

    if args.verilog:
        fixed = quantise(inference)
        name = args.verilog.stem
        if args.verilog.parent != Path(""):
            args.verilog.parent.mkdir(parents=True, exist_ok=True)
        hdl = fixed.verilog(module_name=name)
        args.verilog.write_text(hdl, encoding="utf-8")
        print(f"Wrote {args.verilog} ({len(hdl.splitlines())} lines)")

        # The HDL is only useful with something to prove it against, so the
        # exhaustive testbench and its golden vector ship alongside it.
        bench_source, golden = fixed.testbench(module_name=name)
        bench_path = args.verilog.with_name(f"tb_{name}.v")
        golden_path = args.verilog.with_name(f"{name}_expected.txt")
        bench_path.write_text(bench_source, encoding="utf-8")
        golden_path.write_text(golden, encoding="utf-8")
        print(f"Wrote {bench_path} and {golden_path}")
        print(f"  iverilog -g2005 -o tb.vvp {bench_path.name} "
              f"{args.verilog.name} && vvp tb.vvp")
        return 0

    if args.demo:
        text = args.demo.strip()
        if len(text) != N_INPUTS or any(ch not in "01" for ch in text):
            print(f"--demo expects {N_INPUTS} characters of 0/1, got {text!r}",
                  file=sys.stderr)
            return 2
        run_demo(inference, [int(ch) for ch in text],
                 RELAY_FAMILIES[args.timing], args.speed, args.clock)
        return 0

    # ---- the GUI --------------------------------------------------------
    try:
        from ui import RelayNeuronApp
    except ImportError as error:                       # pragma: no cover
        print(f"Cannot start the GUI: {error}", file=sys.stderr)
        print("Try a headless mode: --demo or --self-test", file=sys.stderr)
        return 1

    app = RelayNeuronApp(inference, timing=RELAY_FAMILIES[args.timing],
                         speed=args.speed or 100.0,
                         clock_hz=args.clock, sound=not args.no_sound,
                         digit=args.digit,
                         inputs=MODE_FEATURES if args.features else MODE_PIXELS)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

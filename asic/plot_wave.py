"""Draw tb_nz_neuron's waveform of the ladder's "0" as a PNG.

The testbench records one program (ladder-zero) to a VCD at every level - RTL,
Genus's gates, Innovus's layout - and this draws two windows of it: the six
program bytes going in and being read back, and the frames around the ideal
"0" (0x1EF), where the neuron should fire on the ring and on nothing else.

    python asic/plot_wave.py asic/neuron/LOG/wave_rtl.vcd asic/neuron/img/wave_rtl.png
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

TOP = "tb_nz_neuron"
SIGNALS = ["clk_i", "rstn_i", "we_i", "addr_i", "data_i", "rdata_o",
           "pixel_i", "node_o", "fire_o"]
SIGNED = {"node_o": 9}


def read_vcd(path: Path) -> dict[str, list[tuple[int, str]]]:
    """Top-level testbench signals as (time, value-bits) change lists."""
    ids, scope, changes, t = {}, [], {}, 0
    with path.open() as f:
        for line in f:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == "$scope":
                scope.append(tok[2])
            elif tok[0] == "$upscope":
                scope.pop()
            elif tok[0] == "$var" and scope == [TOP]:
                name = tok[4]
                if name in SIGNALS:
                    ids.setdefault(tok[3], []).append(name)
                    changes[name] = []
            elif tok[0].startswith("#"):
                t = int(tok[0][1:])
            elif tok[0][0] in "bB" and len(tok) == 2 and tok[1] in ids:
                for n in ids[tok[1]]:
                    changes[n].append((t, tok[0][1:]))
            elif tok[0][0] in "01xXzZ" and tok[0][1:] in ids:
                for n in ids[tok[0][1:]]:
                    changes[n].append((t, tok[0][0]))
    return changes


def value_at(ch: list[tuple[int, str]], t: int) -> str:
    v = "x"
    for tt, vv in ch:
        if tt > t:
            break
        v = vv
    return v


def as_int(bits: str, name: str) -> int | None:
    if re.search("[xXzZ]", bits):
        return None
    v = int(bits, 2)
    w = SIGNED.get(name)
    if w and v >= 1 << (w - 1):
        v -= 1 << w
    return v


def draw(ax, changes, t0: int, t1: int, title: str, scale: float) -> None:
    rows = SIGNALS
    for i, name in enumerate(rows):
        y = len(rows) - 1 - i
        ch = [(t0, value_at(changes[name], t0))] + [
            (t, v) for t, v in changes[name] if t0 < t < t1]
        ch.append((t1, ch[-1][1]))
        bus = name not in ("clk_i", "rstn_i", "we_i", "fire_o")
        for (ta, va), (tb, _) in zip(ch, ch[1:]):
            xa, xb = (ta - t0) / scale, (tb - t0) / scale
            if not bus:
                lv = 0.15 if va == "0" else 0.75 if va == "1" else 0.45
                colour = "#c0392b" if name == "fire_o" and va == "1" else "#1f4e79"
                ax.plot([xa, xb], [y + lv] * 2, color=colour, lw=1.6)
                ax.plot([xb, xb], [y + 0.15, y + 0.75], color="#1f4e79", lw=0.6, alpha=0.4)
                if name == "fire_o" and va == "1":
                    ax.fill_between([xa, xb], y + 0.15, y + 0.75, color="#c0392b", alpha=0.18)
            else:
                ax.fill_between([xa, xb], y + 0.15, y + 0.75, color="#d6e4f0",
                                edgecolor="#1f4e79", lw=0.8)
                v = as_int(va, name)
                text = "x" if v is None else (f"{v:+d}" if name in SIGNED
                                               else f"{v:03x}" if name == "pixel_i"
                                               else f"{v:02x}")
                if xb - xa > 0.9:
                    ax.text((xa + xb) / 2, y + 0.45, text, ha="center", va="center",
                            fontsize=7, family="monospace")
        ax.text(-0.4, y + 0.45, name, ha="right", va="center", fontsize=8,
                family="monospace")
    ax.set_xlim(0, (t1 - t0) / scale)
    ax.set_ylim(-0.2, len(rows))
    ax.set_yticks([])
    ax.set_xlabel("clock cycles (20 ns)")
    ax.set_title(title, fontsize=10, loc="left")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vcd", type=Path)
    ap.add_argument("png", type=Path)
    ap.add_argument("--label", default=None, help="RTL, gates or layout")
    args = ap.parse_args(argv)

    ch = read_vcd(args.vcd)
    period = 20_000 if max(t for t, _ in ch["clk_i"]) > 10**7 else 20
    scale = period                                   # VCD ticks per cycle
    start = min(t for t, _ in ch["we_i"] if t > 0)   # first program write
    # The frames around the ideal "0": pixel_i from 0x1E8 to 0x1FF.
    frames = [t for t, v in ch["pixel_i"] if as_int(v, "pixel_i") == 0x1E8]
    f0 = frames[0] if frames else start
    label = args.label or args.vcd.stem.replace("wave_", "").upper()

    fig, (a, b) = plt.subplots(2, 1, figsize=(15, 9.5),
                               gridspec_kw={"height_ratios": [1, 1]})
    draw(a, ch, start - period, start + 26 * period,
         f"{label}: ladder \"0\" program written (we_i, addr_i, data_i) and read back (rdata_o)",
         scale)
    draw(b, ch, f0 - period // 2, f0 + 2 * 24 * period,
         f"{label}: frames 0x1E8-0x1FF - fires (red) only where node_o >= 0: "
         "the full ring 0x1EF and the rings with one gap", scale)
    fig.tight_layout()
    args.png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.png, dpi=110)
    print(f"wrote {args.png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

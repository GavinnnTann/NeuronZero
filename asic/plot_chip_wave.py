"""Draw tb_nz_chip's waveforms - the chip seen from its pins - as a PNG.

The chip testbench records three windows of its first program set to a VCD
(chip/RTL/TB/tb_nz_chip.sv, under DUMP_VCD), at RTL and on Innovus's layout
with SDF, and this draws each with the I2C traffic decoded into bytes:

  1. the host reads the ID register: START, 0x30+W, 0x7F, repeated START,
     0x30+R, then 0x4E ("N") back from the chip and a NACK;
  2. frames 0x1EB-0x1F3 on the pixel pins (the ten pixel-digit detectors
     loaded, neuron n detecting digit n), five clocks apart, and the ten
     fire pins answering three clock edges later (two to synchronise, one
     into the neurons);
  3. the ideal "0" (0x1EF) written to the FRAME register over I2C and FIRE
     read back, with the pixel pins holding its complement to show they no
     longer matter.

    python asic/plot_chip_wave.py asic/chip/LOG/wave_rtl.vcd asic/chip/img/chip_wave_rtl.png
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

TOP = "tb_nz_chip"
BLUE, RED, FILL = "#1f4e79", "#c0392b", "#d6e4f0"


def read_vcd(path: Path):
    """Signals by name -> [(t, bits)], plus the dumped windows [(t0, t1)]."""
    ids, scope, ch, t = {}, [], {}, 0
    windows, on, unit = [], None, 1
    with path.open() as f:
        lines = iter(f)
        for line in lines:
            tok = line.split()
            if not tok:
                continue
            if tok[0] == "$timescale":
                spec = "".join(tok[1:]) if len(tok) > 1 else next(lines).strip()
                spec = spec.replace("$end", "").strip()
                unit = {"1ps": 1, "1ns": 1000, "10ps": 10, "100ps": 100}.get(spec, 1)
            elif tok[0] == "$scope":
                scope.append(tok[2])
            elif tok[0] == "$upscope":
                scope.pop()
            elif tok[0] == "$var" and scope == [TOP]:
                name = tok[4]
                if name == "fire" and tok[5].startswith("["):
                    name = "fire" + tok[5]           # one wire per bit
                ids.setdefault(tok[3], []).append(name)
                ch.setdefault(name, [])
            elif tok[0] == "$enddefinitions":
                on = 0
            elif tok[0] == "$dumpoff":
                if on is not None:
                    windows.append((on, t))
                on = None
            elif tok[0] == "$dumpon":
                on = t
            elif tok[0].startswith("#"):
                t = int(tok[0][1:]) * unit           # in ps
            elif tok[0][0] in "bB" and len(tok) == 2 and tok[1] in ids:
                for n in ids[tok[1]]:
                    ch[n].append((t, tok[0][1:]))
            elif tok[0][0] in "01xXzZ" and tok[0][1:] in ids:
                for n in ids[tok[0][1:]]:
                    ch[n].append((t, tok[0][0]))
    if on is not None:
        windows.append((on, t))
    # fire as one 10-bit bus, fire[9] first
    times = sorted({tt for b in range(10) for tt, _ in ch.get("fire[%d]" % b, [])})
    bus = []
    for tt in times:
        bits = "".join(value_at(ch["fire[%d]" % b], tt) for b in range(9, -1, -1))
        if not bus or bus[-1][1] != bits:
            bus.append((tt, bits))
    ch["fire"] = bus
    return ch, windows


def value_at(changes, t):
    v = "x"
    for tt, vv in changes:
        if tt > t:
            break
        v = vv
    return v


def i2c_decode(ch, t0, t1):
    """(t_start, t_end, label) for each START, byte+ACK and STOP in [t0, t1]."""
    times = sorted({t for n in ("scl", "sda") for t, _ in ch[n] if t0 <= t <= t1})
    out, bits, tb, prev = [], [], None, (value_at(ch["scl"], t0), value_at(ch["sda"], t0))
    sda_rd = 0
    for t in times:
        scl, sda = value_at(ch["scl"], t), value_at(ch["sda"], t)
        pscl, psda = prev
        if scl == "1" and pscl == "1" and psda == "1" and sda == "0":
            out.append((t, t, "S" if not out or out[-1][2] == "P" else "Sr"))
            bits, tb, sda_rd = [], None, 0
        elif scl == "1" and pscl == "1" and psda == "0" and sda == "1":
            out.append((t, t, "P"))
            bits = []
        elif scl == "1" and pscl == "0":
            if tb is None:
                tb = t
            bits.append(sda)
            if len(bits) == 9:
                v = int("".join(b if b in "01" else "0" for b in bits[:8]), 2)
                ack = "A" if bits[8] == "0" else "N"
                if sda_rd == 0:                          # the address byte
                    lab = "%02X+%s" % (v >> 1, "R" if v & 1 else "W")
                    sda_rd = 1
                else:
                    lab = "%02X" % v
                out.append((tb, t, "%s %s" % (lab, ack)))
                bits, tb = [], None
        prev = (scl, sda)
    return out


def draw(ax, ch, t0, t1, rows, title, unit, unit_name, i2c=False):
    for i, name in enumerate(rows):
        y = len(rows) - 1 - i
        seq = [(t0, value_at(ch[name], t0))] + [(t, v) for t, v in ch[name] if t0 < t < t1]
        seq.append((t1, seq[-1][1]))
        bus = name in ("pixel", "fire")
        for (ta, va), (tb, _) in zip(seq, seq[1:]):
            xa, xb = (ta - t0) / unit, (tb - t0) / unit
            if not bus:
                lv = 0.15 if va == "0" else 0.75 if va == "1" else 0.45
                ax.plot([xa, xb], [y + lv] * 2, color=BLUE, lw=1.4)
                ax.plot([xb, xb], [y + 0.15, y + 0.75], color=BLUE, lw=0.5, alpha=0.35)
            else:
                lit = name == "fire" and "1" in va
                ax.fill_between([xa, xb], y + 0.15, y + 0.75, color="#f6d5d1" if lit else FILL,
                                edgecolor=BLUE, lw=0.8)
                if "x" in va.lower() or "z" in va.lower():
                    text = "x"
                elif name == "pixel":
                    text = "%03X" % int(va, 2)
                else:
                    text = va                            # fire[9:0], bit 9 first
                width = 0.55 * len(text) * (t1 - t0) / unit / 230
                if xb - xa > width:
                    ax.text((xa + xb) / 2, y + 0.45, text, ha="center", va="center",
                            fontsize=7, family="monospace",
                            color=RED if lit else "black")
        label = {"fire": "fire[9:0]", "pixel": "pixel[8:0]"}.get(name, name)
        ax.text(-0.01 * (t1 - t0) / unit, y + 0.45, label, ha="right", va="center",
                fontsize=8, family="monospace")
    if i2c:
        ytop = len(rows) + 0.05
        for ta, tb, lab in i2c_decode(ch, t0, t1):
            xa, xb = (ta - t0) / unit, (tb - t0) / unit
            if lab in ("S", "Sr", "P"):
                ax.axvline(xa, color="#7f8c8d", lw=0.8, ls=":")
                ax.text(xa, ytop + 0.35, lab, ha="center", fontsize=8, color="#7f8c8d")
            else:
                ax.annotate("", (xa, ytop), (xb, ytop),
                            arrowprops=dict(arrowstyle="<->", color="#2c3e50", lw=0.8))
                ax.text((xa + xb) / 2, ytop + 0.12, lab, ha="center", fontsize=8,
                        family="monospace", color="#2c3e50")
    ax.set_xlim(0, (t1 - t0) / unit)
    ax.set_ylim(-0.2, len(rows) + (1.0 if i2c else 0.2))
    ax.set_yticks([])
    ax.set_xlabel(unit_name)
    ax.set_title(title, fontsize=10, loc="left")
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("vcd", type=Path)
    ap.add_argument("png", type=Path)
    ap.add_argument("--label", default=None, help="RTL or layout")
    a = ap.parse_args(argv)
    ch, win = read_vcd(a.vcd)
    if len(win) < 3:
        raise SystemExit("expected three dumped windows, found %d" % len(win))
    label = a.label or a.vcd.stem.replace("wave_", "").upper()
    us, clk = 1_000_000, 20_000                      # ps per us, per 50 MHz clock

    fig, axs = plt.subplots(3, 1, figsize=(16, 13), gridspec_kw={"height_ratios": [1, 1.6, 1.2]})
    (w0, w1), (f0, f1), (r0, r1) = win[:3]
    # 1. the ID read: from just before the first START
    s0 = min(t for t, v in ch["sda"] if t > w0 and v == "0") - 2 * us
    draw(axs[0], ch, s0, w1, ["rstn", "scl", "sda"],
         f"{label}: the host reads ID (0x7F) over I2C, 400 kHz - the chip answers 0x4E (\"N\")",
         us, "microseconds", i2c=True)
    # 2. frames on the pins
    draw(axs[1], ch, f0, f1, ["clk", "pixel", "fire"],
         f"{label}: frames 0x1EB-0x1F3 on the pixel pins; fire[9:0] answers three clock "
         "edges later (pixel-digit detectors; fire[0], the \"0\", lights for the ring 0x1EF)",
         clk, "clock cycles (20 ns)")
    # 3. a frame through the FRAME register, FIRE read back
    draw(axs[2], ch, r0, r1, ["scl", "sda", "pixel", "fire"],
         f"{label}: 0x1EF written to FRAME (0x50, 0x51) over I2C, then FIRE (0x58, 0x59) read "
         "back; the pixel pins hold 0x010, its complement",
         us, "microseconds", i2c=True)
    fig.tight_layout()
    a.png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(a.png, dpi=110)
    print(f"wrote {a.png}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

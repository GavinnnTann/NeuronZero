#!/usr/bin/env python3
"""Write RTL/SDC/pads.io: the chip's pad ring, gaps the AMS rules accept.

Each side of the die runs 340.4 um of corner, the pads (100 um each), and
the gaps between them, which Innovus fills with PERI_SPACER cells. Two AMS
DRC rules shape those gaps:

  * a 0.1 um spacer (PERI_SPACER_01_P) breaks diffusion and MET3 spacing
    against a pad or corner - so every gap is whole microns, on a die held
    at 2290.8 x 1580.8 um (1610 and 900 um between corners);
  * MET3 wider than 35 um must be slotted (AMW0). The pad ring's supply
    rails are slotted inside every pad and every 100 um spacer, but not in
    the last ~15 um of each, nor anywhere in the small spacers - so a gap
    of small spacers leaves an unslotted run of 15 + gap + 15 um. So every
    gap is a whole number of 100 um spacers plus at most 4 um, and the pads
    that are left over abut one another.

    python3 TCL/gen_pads_io.py      (run from the chip folder; prints the gaps)
"""
from pathlib import Path

DIE_W, DIE_H, CORNER, PAD = 2290.8, 1580.8, 340.4, 100.0
UNIT, MAX_REST = 100, 4
TOP = ([f"g_pixel[{i}].u_pad" for i in range(4)] + ["u_pad_vdd0", "u_pad_gnd0"]
       + [f"g_pixel[{i}].u_pad" for i in range(4, 9)])
BOTTOM = ([f"g_fire[{i}].u_pad" for i in range(5)] + ["u_pad_vdd1", "u_pad_gnd1"]
          + [f"g_fire[{i}].u_pad" for i in range(5, 10)])
LEFT = ["u_pad_rstn", "u_pad_clk"]
RIGHT = ["u_pad_scl", "u_pad_sda"]


def offsets(side_len, pads):
    """Gaps before, between and after the pads - each a whole number of
    100 um spacers plus at most 4 um, spread along the side - and offsets."""
    span = round(side_len - 2 * CORNER - PAD * len(pads))
    n_gaps = len(pads) + 1
    units, rest = divmod(span, UNIT)
    # Spread the 100 um units over the gaps as evenly as they go...
    gaps = [UNIT * (units * (i + 1) // n_gaps - units * i // n_gaps) for i in range(n_gaps)]
    # ...and the odd microns over gaps that hold a unit, at most 4 um each.
    for i in sorted(range(n_gaps), key=lambda i: -gaps[i]):
        take = min(MAX_REST, rest)
        if gaps[i] and take:
            gaps[i] += take
            rest -= take
    if rest:
        raise SystemExit(f"{rest} um left over on a side of {side_len} um: change the die")
    pos, out = CORNER, []
    for i, name in enumerate(pads):
        pos += gaps[i]
        out.append((name, pos))
        pos += PAD
    assert abs(pos + gaps[-1] - (side_len - CORNER)) < 1e-6
    return out, gaps


def main():
    lines = ["# nz_chip pad ring (Innovus read_io_file), written by TCL/gen_pads_io.py.",
             f"# Die {DIE_W} x {DIE_H} um; every pad at a whole-micron offset from the",
             "# side's start, so the PERI_SPACER fillers between them are whole microns.",
             "(globals", "    version = 3", "    io_order = default", ")", "(iopad",
             '    (topleft (inst name="corner_tl" cell="CORNERP" ))',
             '    (topright (inst name="corner_tr" cell="CORNERP" ))',
             '    (bottomleft (inst name="corner_bl" cell="CORNERP" ))',
             '    (bottomright (inst name="corner_br" cell="CORNERP" ))']
    for side, pads, length in (("top", TOP, DIE_W), ("bottom", BOTTOM, DIE_W),
                               ("left", LEFT, DIE_H), ("right", RIGHT, DIE_H)):
        placed, gaps = offsets(length, pads)
        print(f"{side:6} gaps {gaps}")
        lines.append(f"    ({side}")
        lines += [f'        (inst name="{n}" offset={o:.1f} )' for n, o in placed]
        lines.append("    )")
    lines.append(")")
    out = Path(__file__).resolve().parent.parent / "RTL" / "SDC" / "pads.io"
    out.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()

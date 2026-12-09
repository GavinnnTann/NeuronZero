"""The chip's pin-out: a page for the report.

    python Report/scripts/build_pinout.py

Reads where every pad and neuron macro sits from Innovus's placed layout
(asic/chip/PNR/nz_chip.def), draws the die to scale with each pad named and
numbered, and writes:

    Report/05_asic_cadence/chip/pinout/nz_chip_pinout.png
    Report/NeuronZero_Pinout.docx     one A4 page, in build_docx.py's style

With `--into REPORT.docx` it also appends the page to that report's
appendix, on a new page, numbering its figure after the report's last.

The chip has no package, so the pins are numbered here as a package would
number them: pin 1 at the top of the left side, then anticlockwise.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, Rectangle

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_docx import (TEXT_W, WD_ALIGN_PARAGRAPH, Cm, Document, Pt, cell_borders,  # noqa: E402
                        cell_margins, fmt, heading, img_stream, para, run, setup)
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
DEF = REPO / "asic/chip/PNR/nz_chip.def"
PNG = REPO / "Report/05_asic_cadence/chip/pinout/nz_chip_pinout.png"
DOCX = REPO / "Report/NeuronZero_Pinout.docx"

PAD_W, PAD_D, MACRO = 100.0, 340.4, (266.0, 262.6)   # um

# What each pad instance carries: signal, AMS IOLIB cell, kind.
KINDS = {
    "in": ("#2e6fbf", "input"),
    "out": ("#d9730d", "output"),
    "io": ("#7b3fb5", "bidirectional (open-drain)"),
    "vdd": ("#c0392b", "supply, 3.3 V"),
    "gnd": ("#333333", "supply, 0 V"),
}


def pad_signal(inst: str) -> tuple[str, str]:
    """(signal name, kind) for a pad instance."""
    if m := re.fullmatch(r"g_pixel\[(\d)\]\.u_pad", inst):
        return f"pixel[{m[1]}]", "in"
    if m := re.fullmatch(r"g_fire\[(\d)\]\.u_pad", inst):
        return f"fire[{m[1]}]", "out"
    name = inst.removeprefix("u_pad_")
    if name.startswith("vdd"):
        return "VDD", "vdd"
    if name.startswith("gnd"):
        return "GND", "gnd"
    return name, "io" if name == "sda" else "in"


def read_def():
    """Die size, pads [(inst, cell, x, y)] and neuron macros [(n, x, y)], in um."""
    text = DEF.read_text()
    die = re.search(r"DIEAREA \( 0 0 \) \( (\d+) (\d+) \)", text)
    W, H = int(die[1]) / 1000, int(die[2]) / 1000
    place = re.compile(r"- (\S+) (\S+) \+ (?:SOURCE \S+ \+ )?FIXED \( (\d+) (\d+) \)")
    pads, macros = [], []
    for inst, cell, x, y in place.findall(text):
        inst = inst.replace("\\", "")
        x, y = int(x) / 1000, int(y) / 1000
        if m := re.fullmatch(r"u_core/g_neuron\[(\d)\]\.u_neuron", inst):
            macros.append((int(m[1]), x, y))
        elif "u_pad" in inst:
            pads.append((inst, cell, x, y))
    return W, H, pads, sorted(macros)


def number(pads, W, H):
    """Pins numbered as on a package: 1 at the top of the left side, anticlockwise."""
    def side(x, y):
        if x == 0:
            return "left"
        if y == 0:
            return "bottom"
        if x >= W - PAD_D - 1:
            return "right"
        return "top"
    order = {"left": 0, "bottom": 1, "right": 2, "top": 3}
    key = {"left": lambda x, y: -y, "bottom": lambda x, y: x,
           "right": lambda x, y: y, "top": lambda x, y: -x}
    placed = [(inst, cell, x, y, side(x, y)) for inst, cell, x, y in pads]
    placed.sort(key=lambda p: (order[p[4]], key[p[4]](p[2], p[3])))
    return [(i + 1, *p) for i, p in enumerate(placed)]


def draw(W, H, pins, macros):
    fig, ax = plt.subplots(figsize=(7.4, 5.9), dpi=300)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.add_patch(Rectangle((0, 0), W, H, fc="#f4f4f4", ec="black", lw=1.2))
    for x, y in ((0, 0), (W - PAD_D, 0), (0, H - PAD_D), (W - PAD_D, H - PAD_D)):
        ax.add_patch(Rectangle((x, y), PAD_D, PAD_D, fc="#d0d0d0", ec="#888888", lw=0.5))
    # The core: the ten neuron macros where Innovus put them.
    for n, x, y in macros:
        ax.add_patch(Rectangle((x, y), *MACRO, fc="#dbe8d4", ec="#5b8a4a", lw=0.6))
        ax.text(x + MACRO[0] / 2, y + MACRO[1] / 2, f"neuron {n}", ha="center", va="center",
                fontsize=5.5, color="#2f5226")
    xs = [x for _, x, _ in macros]
    ys = [y for _, _, y in macros]
    # In the channel between the two rows of macros.
    ax.text((min(xs) + max(xs) + MACRO[0]) / 2, (min(ys) + MACRO[1] + max(ys)) / 2,
            "nz_core: I²C target (0x30), register file, pixel synchroniser, 10 × nz_neuron",
            ha="center", va="center", fontsize=6.5, color="#333333")
    for num, inst, cell, x, y, side in pins:
        name, kind = pad_signal(inst)
        colour = KINDS[kind][0]
        if side in ("top", "bottom"):
            rect, cx = (x, y, PAD_W, PAD_D), x + PAD_W / 2
            cy = y + PAD_D / 2
        else:
            rect, cy = (x, y, PAD_D, PAD_W), y + PAD_W / 2
            cx = x + PAD_D / 2
        ax.add_patch(Rectangle(rect[:2], *rect[2:], fc=colour, ec="white", lw=0.6))
        ax.text(cx, cy, str(num), ha="center", va="center", fontsize=6.5, color="white",
                fontweight="bold", rotation=90 if side in ("top", "bottom") else 0)
        gap = 25
        if side == "top":
            ax.text(cx, H + gap, name, ha="center", va="bottom", rotation=90, fontsize=7)
        elif side == "bottom":
            ax.text(cx, -gap, name, ha="center", va="top", rotation=90, fontsize=7)
        elif side == "left":
            ax.text(-gap, cy, name, ha="right", va="center", fontsize=7)
        else:
            ax.text(W + gap, cy, name, ha="left", va="center", fontsize=7)
    ax.set_xlim(-330, W + 330)
    ax.set_ylim(-330, H + 330)
    ax.legend(handles=[Patch(fc=c, label=label) for c, label in KINDS.values()]
              + [Patch(fc="#d0d0d0", ec="#888888", label="corner cell (no pin)")],
              loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=3, fontsize=6.5, frameon=False)
    ax.text(W / 2, -260, f"die {W} × {H} µm, drawn to scale from the placed DEF; "
            "pad numbers in white", ha="center", va="top", fontsize=6, color="#555555")
    fig.tight_layout(pad=0.2)
    PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(PNG, dpi=300, facecolor="white")
    plt.close(fig)


def shade(cell, hex_fill):
    pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear"), shd.set(qn("w:color"), "auto"), shd.set(qn("w:fill"), hex_fill)
    pr.append(shd)


def pins_of(pins, prefix):
    """'27-24, 21-17' style list of pin numbers for a signal group."""
    nums = sorted(n for n, inst, *_ in pins if pad_signal(inst)[0].startswith(prefix))
    runs, start = [], nums[0]
    for a, b in zip(nums, nums[1:] + [None]):
        if b != a + 1:
            runs.append(str(start) if start == a else f"{start}–{a}")
            start = b
    return ", ".join(runs)


TITLE = "H. ASIC: the chip's pin-out"


def add_page(doc, pins, fig_label="Fig. A25. ", new_page=False):
    """The page, added at the end of `doc` - on a page of its own if `new_page`."""
    h = heading(doc, TITLE, before=0)
    h.paragraph_format.page_break_before = new_page
    para(doc, [
        ("The ten-neuron chip (nz_chip) has ", ""), ("27 pads", "b"), (": ", ""),
        ("23 signal pins and 4 supply pins", "b"),
        (" (two VDD, two GND). The two VDD pads are joined on the chip, and so are the two GND pads, "
         "so LVS counts 25 distinct pins. Every pad is a cell from the AMS C35 3.3 V IOLIB pad library, "
         "picked for what its pin has to do. The chip has no package, so the pins are numbered here as "
         "a package would number them: pin 1 at the top of the left side, then anticlockwise.", ""),
    ], after=3, align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    p = fmt(doc.add_paragraph(), after=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    p.add_run().add_picture(img_stream(PNG, max_w=2200, trim=True), width=Cm(15.5))
    para(doc, [(fig_label, "b"), ("The pad ring of nz_chip, to scale, from the Innovus layout. Inputs "
               "along the top and left, outputs along the bottom, I²C on the right; the ten neuron macros "
               "sit in the core where they were placed.", "i")],
         after=4, align=WD_ALIGN_PARAGRAPH.CENTER)

    rows = [
        (pins_of(pins, "clk"), "clk", "ICP", "input",
         "System clock, 50 MHz (timed at 20 ns: +5.83 ns setup slack). Clocks the I²C target, the "
         "register file, the pixel synchroniser and the ten neurons."),
        (pins_of(pins, "rstn"), "rstn", "ICUP\n(pull-up)", "input,\nactive low",
         "Reset. Sets every weight to 0 and every bias to −1, so no neuron fires until it is "
         "programmed. Asserts at once, releases on the clock. Left open, the pull-up keeps the chip running."),
        (pins_of(pins, "scl"), "scl", "ISP\n(Schmitt)", "input",
         "I²C clock from the host (the CYD). The chip is I²C target 0x30. The Schmitt trigger cleans the "
         "slow edges of a pulled-up bus."),
        (pins_of(pins, "sda"), "sda", "BBC4P", "bidirectional,\nopen-drain",
         "I²C data. The chip only ever pulls it low; the board's pull-up makes the 1. Loads the ten "
         "programs (registers 0x00–0x4F) and reads back FIRE, NODE and ID."),
        (pins_of(pins, "pixel"), "pixel[0]–[8]", "ICDP\n(pull-down)", "input",
         "The nine binary inputs (a 3 × 3 frame, or nine features), shared by all ten neurons. Each "
         "passes two flip-flops, as it is asynchronous to clk. An open pin reads 0. With CTRL bit 0 set, "
         "the frame comes from the FRAME register over I²C instead."),
        (pins_of(pins, "fire"), "fire[0]–[9]", "BU4P\n(4 mA)", "output",
         "One per neuron: fire[n] is 1 when neuron n's node = a·x + k ≥ 0. Valid three clock edges "
         "after a frame on the pixel pins. Drives an LED or a logic input; also readable over I²C "
         "at 0x58–0x59."),
        (pins_of(pins, "VDD"), "VDD", "VDD3ALLP", "supply",
         "3.3 V, to both the core and the pad ring. Two pads share the current: 20.6 mW at 50 MHz, "
         "10.6 mW of it in the pads."),
        (pins_of(pins, "GND"), "GND", "GND3ALLP", "supply", "0 V, for the core and the pad ring."),
    ]
    head = ("Pin", "Signal", "Pad cell", "Type", "What it is for")
    widths = (2.3, 2.1, 1.9, 2.1, TEXT_W - 8.4)
    t = doc.add_table(rows=len(rows) + 1, cols=5)
    cell_borders(t)
    cell_margins(t, 0.1)
    for r, values in enumerate([head] + rows):
        for c, (value, w) in enumerate(zip(values, widths)):
            cell = t.cell(r, c)
            cell.width = Cm(w)
            lines = value.split("\n")
            p = fmt(cell.paragraphs[0], after=0)
            for i, line in enumerate(lines):
                rr = run(p, line, bold=r == 0 or c == 1)
                rr.font.size = Pt(9)
                if i < len(lines) - 1:
                    rr.add_break()
            if r == 0:
                shade(cell, "E6E6E6")

    para(doc, [("How the pins work together. ", "b"),
               ("A host writes ten programs over scl/sda, then presents a frame on pixel[0]–[8]. Three "
                "clock edges later every neuron has answered on its own fire pin, so ten detectors (one per "
                "digit, say) run on the same frame in the same clock. Without the pixel pins, the whole "
                "chip can be driven over I²C alone: write FRAME, set CTRL, read FIRE.", "")],
         before=4, align=WD_ALIGN_PARAGRAPH.JUSTIFY)


def write_docx(pins):
    doc = Document()
    setup(doc)
    add_page(doc, pins)
    doc.core_properties.title = "NeuronZero chip: pin-out"
    doc.save(DOCX)


def add_to_report(pins, path: Path):
    """Append the page to the report's appendix, on a new page after the
    last section, with the next figure number. Refuses to add it twice."""
    doc = Document(path)
    if any(p.text == TITLE for p in doc.paragraphs):
        raise SystemExit(f"{path.name} already has '{TITLE}'")
    figs = [int(m[1]) for p in doc.paragraphs if (m := re.match(r"Fig\. A(\d+)\. ", p.text))]
    add_page(doc, pins, fig_label=f"Fig. A{max(figs, default=0) + 1}. ", new_page=True)
    doc.save(path)
    print(f"added '{TITLE}' to {path.name}, its figure Fig. A{max(figs, default=0) + 1}")


def main():
    W, H, pads, macros = read_def()
    pins = number(pads, W, H)
    assert len(pins) == 27, f"{len(pins)} pads in the DEF, expected 27"
    assert len(macros) == 10, f"{len(macros)} neuron macros in the DEF, expected 10"
    for num, inst, cell, *_ in pins:
        print(f"{num:2}  {pad_signal(inst)[0]:9} {cell}")
    draw(W, H, pins, macros)
    write_docx(pins)
    print(f"wrote {PNG.relative_to(REPO)} and {DOCX.relative_to(REPO)}")
    # python Report/scripts/build_pinout.py --into Report/2D2_Group5_Report.docx
    if len(sys.argv) == 3 and sys.argv[1] == "--into":
        add_to_report(pins, Path(sys.argv[2]))


if __name__ == "__main__":
    main()

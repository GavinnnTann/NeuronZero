"""Write the one-page report, with the Report/ figures as its appendix.

    python Report/scripts/build_docx.py

Output: Report/NeuronZero_Report.docx. Page 1 is the report (A4, Arial 10,
1.27 cm margins); the appendix starts on page 2. Images are downscaled to
at most 1800 px wide before they go in, to keep the file small.
"""
from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_COLOR_INDEX
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from PIL import Image, ImageChops

REP = Path(__file__).resolve().parents[1]
OUT = REP / "NeuronZero_Report.docx"
FONT, SIZE = "Arial", Pt(10)
TEXT_W = 21.0 - 2 * 1.27          # cm, A4 minus the margins

MEMBERS = [("Gavin Tan", None), (None, None), (None, None), (None, None)]


# ------------------------------------------------------------ helpers
def img_stream(path: Path, max_w: int = 1800, trim: bool = False) -> io.BytesIO:
    im = Image.open(path).convert("RGB")
    if trim:  # cut the white border off renders
        bg = Image.new("RGB", im.size, (255, 255, 255))
        box = ImageChops.difference(im, bg).getbbox()
        if box:
            pad = 10
            im = im.crop((max(box[0] - pad, 0), max(box[1] - pad, 0),
                          min(box[2] + pad, im.width), min(box[3] + pad, im.height)))
    if im.width > max_w:
        im = im.resize((max_w, round(im.height * max_w / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True)
    buf.seek(0)
    return buf


def fmt(p, before=0, after=2, align=None, keep=False):
    pf = p.paragraph_format
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    pf.line_spacing = 1.0
    if align is not None:
        p.alignment = align
    if keep:
        pf.keep_with_next = True
    return p


def run(p, text, bold=False, italic=False, highlight=False):
    r = p.add_run(text)
    r.bold, r.italic = bold, italic
    r.font.name, r.font.size = FONT, SIZE
    if highlight:
        r.font.highlight_color = WD_COLOR_INDEX.YELLOW
    return r


def para(doc, parts, **kw):
    """parts: a string, or a list of (text, style) with style in '', 'b', 'i'."""
    p = fmt(doc.add_paragraph(), **kw)
    if isinstance(parts, str):
        parts = [(parts, "")]
    for text, st in parts:
        run(p, text, bold="b" in st, italic="i" in st)
    return p


def heading(doc, text, before=3):
    p = fmt(doc.add_paragraph(style="Heading 1"), before=before, after=1, keep=True)
    run(p, text, bold=True)
    return p


def cell_borders(table):
    tbl = table._tbl
    pr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "single"), e.set(qn("w:sz"), "4"), e.set(qn("w:color"), "999999")
        borders.append(e)
    pr.append(borders)


def cell_margins(table, cm=0.08):
    mar = OxmlElement("w:tblCellMar")
    for side in ("top", "bottom", "left", "right"):
        e = OxmlElement(f"w:{side}")
        e.set(qn("w:w"), str(int(cm * 567 if side in ("left", "right") else 0)))
        e.set(qn("w:type"), "dxa")
        mar.append(e)
    table._tbl.tblPr.append(mar)


def setup(doc):
    st = doc.styles["Normal"]
    st.font.name, st.font.size = FONT, SIZE
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    h = doc.styles["Heading 1"]
    h.font.name, h.font.size, h.font.bold = FONT, SIZE, True
    h.font.color.rgb = RGBColor(0, 0, 0)
    h.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    h.element.rPr.rFonts.set(qn("w:ascii"), FONT)
    h.element.rPr.rFonts.set(qn("w:hAnsi"), FONT)
    for s in doc.sections:
        s.page_width, s.page_height = Cm(21.0), Cm(29.7)
        for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
            setattr(s, side, Cm(1.27))
    doc.core_properties.title = "NeuronZero: one neuron, from relays to a ten-neuron CMOS chip"


# ------------------------------------------------------------ page 1
def page_one(doc):
    p = fmt(doc.add_paragraph(), after=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    run(p, "NeuronZero: One Reprogrammable Neuron, from a Relay Board to a Ten-Neuron CMOS Chip", bold=True)
    p = fmt(doc.add_paragraph(), after=1, align=WD_ALIGN_PARAGRAPH.CENTER)
    run(p, "Design of Intelligent Digital Integrated Circuits and Systems, Group 5", italic=True)
    p = fmt(doc.add_paragraph(), after=3, align=WD_ALIGN_PARAGRAPH.CENTER)
    for i, (name, sid) in enumerate(MEMBERS):
        if i:
            run(p, ";  ")
        run(p, name or "[Member name]", highlight=name is None)
        run(p, " (")
        run(p, sid or "[Student ID]", highlight=sid is None)
        run(p, ")")

    heading(doc, "1. Background / Introduction", before=0)
    para(doc, [
        ("Every layer of a convolutional network is built from one operation: a neuron that weighs its "
         "inputs, adds a bias and fires if the sum is positive. NeuronZero takes that single neuron (nine "
         "binary inputs from a 3 × 3 pixel patch, nine signed weights, a bias, ", ""),
        ("fire when w·x + b ≥ 0", "i"),
        (") and builds it on every substrate in the course: a Python model, an LTspice circuit, a 19-relay "
         "PCB, an FPGA and a CMOS ASIC. The relays are deliberately slow, so each weighted sum can be "
         "seen and heard; the ASIC is the other extreme. Throughout, the neuron is treated as a ", ""),
        ("reprogrammable unit cell", "b"),
        (": it is designed and verified once, its program (weights and bias) is loaded over I²C, "
         "and it is then replicated like a standard cell to build an array. The aim was to show that "
         "this cell scales to a ten-neuron chip with little extra design work.", ""),
    ], align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    heading(doc, "2. Method")
    items = [
        ("Model and sizing. ", "PyTorch trains the neuron on MNIST (20 digit detectors, 45 head-to-heads, "
         "3 Flappy Bird pilots). All 69 programs reduce exactly to 4-bit signed weights and an 8-bit bias, "
         "which fixed the hardware word widths."),
        ("Relay circuit and PCB. ", "The relay neuron (input relays, weight relays, three MCP4461 digital "
         "potentiometers as weights, a resistive summing node and an LT1716 comparator) was simulated coil "
         "by coil in LTspice, drawn and placed in Altium with 3D component models, then built and driven "
         "by an ESP32 touchscreen host over I²C."),
        ("FPGA. ", "The same RTL ran on a CMOD A7 (Vivado); a second design emulated the relay board for host development."),
        ("ASIC: the neuron as a macro. ", "nz_neuron.v (weight and bias registers, a NAND gating stage, a "
         "carry-save adder tree, sign-bit threshold) was taken through the AMS C35B3 0.35 µm flow: "
         "Xcelium simulation, Genus synthesis, Innovus place and route as a hard macro (LEF and timing "
         "views), Virtuoso GDS, PVS DRC/LVS, Quantus extraction and Spectre transistor-level simulation."),
        ("ASIC: scaling to ten. ", "The unchanged macro was instantiated ten times in nz_chip, with only an "
         "I²C target (address 0x30), a program register file, input synchronisers and a 27-pad IOLIB "
         "ring added. The chip went through the same flow, plus dummy fill."),
        ("Device design and 3D views. ", "The 23 CORELIB cells used were examined at transistor level and the "
         "macro simulated in Spectre with extracted parasitics. 3D models were built from the sign-off GDS by "
         "extruding each layer (DIFF, POLY1, CONT, MET1–3); the PCB was viewed in Altium 3D (Fig. 1)."),
    ]
    for head, body in items:
        p = para(doc, [("• ", ""), (head, "b"), (body, "")], after=1, align=WD_ALIGN_PARAGRAPH.JUSTIFY)
        p.paragraph_format.left_indent = Cm(0.35)
        p.paragraph_format.first_line_indent = Cm(-0.35)

    # Figure 1: the scaling story in three pictures
    strip = [(REP / "07_3d/altium_pcb_3d.png", "(a) relay PCB (Altium 3D)"),
             (REP / "07_3d/nz_neuron_3d.png", "(b) nz_neuron macro, 266 × 263 µm"),
             (REP / "07_3d/nz_chip_3d.png", "(c) nz_chip: the macro × 10")]
    t = doc.add_table(rows=2, cols=3)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell_margins(t, 0.05)
    h = Cm(3.2)
    for i, (path, cap) in enumerate(strip):
        c = t.cell(0, i)
        p = fmt(c.paragraphs[0], after=0, align=WD_ALIGN_PARAGRAPH.CENTER)
        p.add_run().add_picture(img_stream(path, 1400, trim=True), height=h)
        p = fmt(t.cell(1, i).paragraphs[0], after=0, align=WD_ALIGN_PARAGRAPH.CENTER)
        run(p, cap, italic=True)
    p = para(doc, [("Fig. 1. ", "b"), ("One neuron, three scales: the same w·x + b ≥ 0 cell as "
              "relays on a PCB, as a hard macro rendered in 3D from its GDS, and placed ten times on the chip "
              "(blue: the ten macros).", "i")], before=1, after=2, align=WD_ALIGN_PARAGRAPH.CENTER)

    heading(doc, "3. Results")
    rows = [
        ("Neuron macro", "237 cells, 266.0 × 262.6 µm (0.070 mm²); 50 MHz with +6.19 ns setup and "
         "+0.60 ns hold slack; 101 programs × 512 inputs pass at RTL, gate and layout level (52,319 checks); "
         "LVS match (3,652 devices); Spectre post-layout 0 errors at 50 MHz, 1.30 mW."),
        ("Ten-neuron chip", "2290.8 × 1580.8 µm, 27 pads; 50 MHz, +5.83 ns setup, +0.04 ns hold, "
         "20.6 mW (10.6 mW in the pads); 1,622 I²C checks pass at RTL, gate and layout level; LVS match "
         "(24,955 devices); filled DRC leaves only guideline/INFO and pad-cell results."),
        ("FPGA / LTspice", "FPGA: 212 LUTs and 195 registers (1% of an XC7A35T), +73.1 ns slack, 512/512 inputs "
         "correct. LTspice: 20 programs at 512/512 inputs, worst margin 7.45 mV."),
        ("Relay board", "Built and running since 1 Nov 2026: a 12 × 12 CNN evaluated neuron by neuron on "
         "the relays read 93 of 100 MNIST test digits; 35 ms and about 49 mJ a decision, against 20 ns "
         "and 26 pJ for the ASIC macro."),
    ]
    t = doc.add_table(rows=len(rows), cols=2)
    cell_borders(t)
    cell_margins(t, 0.1)
    for i, (k, v) in enumerate(rows):
        a, b = t.cell(i, 0), t.cell(i, 1)
        a.width, b.width = Cm(2.9), Cm(TEXT_W - 2.9)
        run(fmt(a.paragraphs[0], after=0), k, bold=True)
        run(fmt(b.paragraphs[0], after=0), v)
    para(doc, "Scaling cost: the ten macros take 0.70 mm² of the 3.62 mm² die (19%); the rest is pads, I²C "
              "and routing. The neuron's verification carried over: the chip's layout simulation re-uses the "
              "macro's timing on all ten instances.",
         before=2, align=WD_ALIGN_PARAGRAPH.JUSTIFY)

    heading(doc, "4. Conclusion")
    para(doc, "One neuron was designed once and verified against the same 512-input truth table on every "
              "substrate. Built as a reprogrammable hard macro, it behaved like a standard cell: the "
              "ten-neuron chip needed only instantiation plus I²C, registers and pads, and it signed off "
              "LVS-clean with the macro's timing intact. The relay board makes the computation visible but "
              "shows why silicon wins: about 1.8 million times slower, 2 billion times the energy, and its "
              "analogue threshold drifts, which the digital sign-bit threshold removes. The chip is "
              "designed to GDS but not fabricated; next steps are a larger array and running the CNN's "
              "layers on-chip, where loading programs over I²C, not the neurons, sets the speed.",
         align=WD_ALIGN_PARAGRAPH.JUSTIFY)


# ------------------------------------------------------------ appendix
APPENDIX = [
    ("A. Python model and digital twin", [
        ("01_python_simulation/app/01_overview_zero_detected.png", "The Relay Neural Accelerator app: a '0' classified, the signal flowing through the neuron graph.", 15),
        ("01_python_simulation/app/06_verification_tab.png", "Verification tab: every implementation checked against the model on all 512 inputs (512/512).", 15),
        ("01_python_simulation/analysis/asic_program_sizing.png", "Program sizing: all 69 trained programs fit 4-bit signed weights and an 8-bit bias exactly.", 9),
    ]),
    ("B. LTspice circuit simulation", [
        ("02_ltspice/schematic_all_views.png", "The reprogrammable relay neuron in LTspice: whole circuit, weights, bias, output and both relay ranks.", 16),
        ("02_ltspice/waveforms_all_digits.png", "Transients for all ten digit programs: node margin over VREF, comparator output, K10 coil and lamp currents.", 14),
    ]),
    ("C. Altium schematic and PCB", [
        ("03_altium/altium_schematic.png", "NeuronZero schematic: MCP23017 expander, three MCP4461 pots, TBD62083 drivers, 19 relays, comparator, LEDs.", 16),
        ("07_3d/altium_pcb_3d_detail.png", "NeuronZero PCB in Altium's 3D view: the relay ranks, driver ICs and indicator LEDs with their 3D models.", 16),
    ]),
    ("D. FPGA (Vivado, XC7A35T)", [
        ("04_fpga_vivado/relay_neuron/device/device_modules.png", "The neuron RTL placed on the XC7A35T, cells coloured by module.", 16),
    ]),
    ("E. ASIC: the nz_neuron macro (AMS C35B3)", [
        ("05_asic_cadence/neuron/01_simulation/wave_pnr.png", "Post-layout (SDF) simulation: the '0' program written and read back, then input frames 0x1E8-0x1FF.", 16),
        ("05_asic_cadence/neuron/03_place_route/innovus_placement_by_block.png", "Innovus placement of the macro, cells coloured by functional block.", 11),
        ("05_asic_cadence/neuron/04_schematic/nz_neuron_schematic_full.png", "Virtuoso schematic of the neuron built from standard cells, sorted into functional blocks; PVS LVS of the layout against it: MATCH.", 18),
        ("05_asic_cadence/neuron/05_layout/virtuoso_full.png", "The macro's layout in Virtuoso.", 11),
        ("07_3d/nz_neuron_3d.png", "3D model of the macro built from its sign-off GDS (heights not to scale).", 15),
        ("07_3d/nz_neuron_3d_zoom.png", "3D close-up of a 16 x 13 um region: diffusion, polysilicon gates, contacts and metal 1 of the transistors.", 15),
        ("05_asic_cadence/neuron/06_signoff/p4_signoff_summary.png", "Sign-off summary of the macro: LVS, DRC and Quantus extraction.", 16),
        ("05_asic_cadence/neuron/07_spectre/spectre_transient_postlayout.png", "Spectre transient of the extracted layout at 50 MHz: 518 checks, 0 errors.", 14),
    ]),
    ("F. ASIC: the ten-neuron chip", [
        ("05_asic_cadence/chip/03_place_route/innovus_placement_by_role.png", "Innovus placement of nz_chip by role: the ten neuron macros, pads, I2C target, registers and glue.", 12),
        ("05_asic_cadence/chip/04_layout/virtuoso_full.png", "The chip's layout in Virtuoso, 2290.8 x 1580.8 um.", 15),
        ("07_3d/nz_chip_3d.png", "3D model of the chip from its GDS (metal layers): the same macro placed ten times inside the pad ring.", 16),
        ("05_asic_cadence/chip/01_simulation/wave_pnr.png", "Chip post-layout simulation from its pins: I2C ID read, frames on the pixel pins and the ten fire outputs.", 16),
        ("05_asic_cadence/chip/05_signoff/p5_chip_summary.png", "Chip sign-off summary: LVS MATCH (24,955 devices), filled DRC.", 16),
    ]),
    ("G. The same neuron across substrates", [
        ("06_comparison/schematics_ltspice_altium_cadence.png", "The LTspice, Altium and Cadence schematics of the neuron, one above the other.", 13),
        ("06_comparison/inputs_and_weights_cadence_vs_ltspice.png", "Inputs and weights: a NAND per weight bit (CMOS) against a relay contact per weight channel.", 12),
        ("06_comparison/sum_and_threshold_cadence_vs_ltspice.png", "Sum and threshold: an adder tree and sign bit (CMOS) against a summing node and comparator (relays).", 12),
    ]),
]


def appendix(doc):
    p = fmt(doc.add_paragraph(style="Heading 1"), after=4)
    p.paragraph_format.page_break_before = True
    run(p, "Appendix: Figures", bold=True)
    n = 0
    for title, figs in APPENDIX:
        heading(doc, title, before=6)
        for rel, cap, width in figs:
            n += 1
            path = REP / rel
            trim = rel.startswith("07_3d/nz_")
            p = fmt(doc.add_paragraph(), before=2, after=0, align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)
            im = Image.open(path)
            w = Cm(min(width, TEXT_W))
            # keep tall figures inside the page
            max_h = 23.0
            if im.height / im.width * min(width, TEXT_W) > max_h:
                w = Cm(max_h * im.width / im.height)
            p.add_run().add_picture(img_stream(path, trim=trim), width=w)
            p = para(doc, [(f"Fig. A{n}. ", "b"), (cap, "i")], after=4, align=WD_ALIGN_PARAGRAPH.CENTER)


def main():
    doc = Document()
    setup(doc)
    page_one(doc)
    appendix(doc)
    doc.save(OUT)
    print("wrote", OUT, f"{OUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()

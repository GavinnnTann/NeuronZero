"""Assemble Report/ from what the project has produced.

    python Report/scripts/build_report.py

Copies every figure into a numbered folder, renders the tools' text reports
(Genus, Innovus, PVS, Vivado) as images a document can take, turns the
Vivado schematic PDFs into PNGs, crops the GUI captures to the drawing,
adds colour legends, pulls stills out of the app's recordings, and draws
the three-way schematic comparison.

Inputs outside the repo (made by the other scripts in this folder, in
C:/vrep because Vivado needs a short path):
    C:/vrep/rep_neuron, C:/vrep/rep_cyd    vivado_report.tcl output
    C:/vrep/shots_neuron, C:/vrep/shots_cyd vivado_gui_shots.py output
and the two Altium captures named in ALTIUM below.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import fitz                      # PyMuPDF
from PIL import Image, ImageDraw, ImageFont, ImageOps

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "Report"
VREP = Path("C:/vrep")
ASIC = REPO / "asic"
FONT = "C:/Windows/Fonts/consola.ttf"
FONT_B = "C:/Windows/Fonts/consolab.ttf"
SANS = "C:/Windows/Fonts/segoeui.ttf"
SANS_B = "C:/Windows/Fonts/segoeuib.ttf"
TOOL = Path.home() / (".claude/projects/c--Users-gavin-OneDrive-Desktop-SUTD-Term-7-Design-of-"
                      "Intelligent-Digital-Integrated-Circuits-and-Systems-Digit-Recognition-CNN/"
                      "6c261e0e-ecb6-45ea-a7de-fd7d336bd7aa/tool-results")
ALTIUM = {   # Altium window captures (get_screenshot), cropped to the drawing
    "altium_schematic.png": ("mcp-altium-blob-1796023242397-uj5fao.png", (527, 128, 1838, 1060)),
    "altium_pcb_placement.png": ("mcp-altium-blob-1796023272235-tidbki.png", (482, 175, 1884, 1020)),
}
made: list[Path] = []


# ---------------------------------------------------------------- helpers
def dest(rel: str) -> Path:
    p = OUT / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    made.append(p)
    return p


def copy(src: Path, rel: str) -> None:
    if not src.exists():
        print("  missing:", src)
        return
    shutil.copy2(src, dest(rel))


def font(path: str, size: int):
    return ImageFont.truetype(path, size)


def render_text(lines: list[str], title: str, rel: str, note: str = "") -> None:
    """A tool's text report as a picture: monospace, a title bar, light."""
    lines = [l.rstrip("\n").replace("\t", "    ") for l in lines]
    while lines and not lines[-1].strip():
        lines.pop()
    if len(lines) > 170:
        lines = lines[:165] + ["", "... (%d more lines in the .rpt file)" % (len(lines) - 165)]
    f, fb = font(FONT, 20), font(FONT_B, 24)
    cw = f.getbbox("M")[2]
    w = max(900, 40 + cw * max([len(l) for l in lines] + [len(title) * 24 // 20]))
    w = min(w, 40 + cw * 200)
    lh = 25
    h = 70 + lh * len(lines) + (34 if note else 0) + 24
    im = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, 52], fill="#1f4e79")
    d.text((20, 12), title, font=fb, fill="white")
    y = 64
    for l in lines:
        colour = "#1d1d1d"
        if re.search(r"\b(MATCH|PASS|MET|clean|0 errors?|No .*violations?|0 Violations)\b", l, re.I):
            colour = "#1e7b34"
        if re.search(r"\b(FAIL|VIOLATED|mismatch(?!.*\b0\b))", l):
            colour = "#b03a2e"
        d.text((20, y), l[:200], font=f, fill=colour)
        y += lh
    if note:
        d.text((20, y + 8), note, font=font(SANS, 20), fill="#555555")
    im.save(dest(rel))


def lines_of(path: Path) -> list[str]:
    return path.read_text(errors="replace").splitlines() if path.exists() else ["(missing: %s)" % path]


def section(path: Path, start: str, end: str | None = None, last: bool = True) -> list[str]:
    """Lines from the (last) line matching start up to the next matching end."""
    ls = lines_of(path)
    hits = [i for i, l in enumerate(ls) if re.search(start, l)]
    if not hits:
        return ls
    i = hits[-1] if last else hits[0]
    j = len(ls)
    if end:
        for k in range(i + 1, len(ls)):
            if re.search(end, ls[k]):
                j = k
                break
    return ls[i:j]


def pdf_png(pdf: Path, rel: str, dpi: int = 400) -> None:
    if not pdf.exists():
        print("  missing:", pdf)
        return
    doc = fitz.open(pdf)
    page = doc[0]
    page.set_rotation(0)                      # Vivado tags its landscape pages 270
    pix = page.get_pixmap(dpi=dpi)
    tmp = dest(rel)
    pix.save(tmp)
    im = Image.open(tmp).convert("RGB")
    bb = ImageOps.invert(im).getbbox()
    if bb:
        im = im.crop((max(bb[0] - 20, 0), max(bb[1] - 20, 0), bb[2] + 20, bb[3] + 20))
    im.save(tmp)
    copy(pdf, rel.replace(".png", ".pdf"))


def legend(img: Path, items: list[tuple[str, str]], rel: str, title: str = "") -> None:
    """The picture with a legend strip under it: (colour, label) pairs."""
    im = Image.open(img).convert("RGB")
    w = im.size[0]
    f = font(SANS, max(18, w // 90))
    sz = f.size
    rows, x, y, pos = [], 20, 0, []
    for c, lab in items:
        tw = f.getbbox(lab)[2] + sz + 40
        if x + tw > w - 20:
            x, y = 20, y + int(sz * 1.6)
        pos.append((x, y, c, lab))
        x += tw
    h = y + int(sz * 1.6) + 30 + (int(sz * 1.5) if title else 0)
    out = Image.new("RGB", (w, im.size[1] + h), "white")
    out.paste(im, (0, 0))
    d = ImageDraw.Draw(out)
    y0 = im.size[1] + 14
    if title:
        d.text((20, y0), title, font=font(SANS_B, sz), fill="#222222")
        y0 += int(sz * 1.5)
    for x, y, c, lab in pos:
        d.rectangle([x, y0 + y + 4, x + sz - 4, y0 + y + sz], fill=c, outline="#333333")
        d.text((x + sz + 6, y0 + y - 2), lab, font=f, fill="#222222")
    out.save(dest(rel))


def canvas_crop(png: Path, rel: str, legend_items=None, title="") -> None:
    """A Vivado capture cropped to the Device view's black canvas."""
    if not png.exists():
        print("  missing:", png)
        return
    im = Image.open(png).convert("RGB")
    g = im.convert("L").point(lambda v: 255 if v < 8 else 0)
    w, h = im.size
    cols = [sum(1 for y in range(160, h - 40, 6) if g.getpixel((x, y))) for x in range(w)]
    rows = [sum(1 for x in range(0, w, 6) if g.getpixel((x, y))) for y in range(h)]
    xs = [x for x, n in enumerate(cols) if n > (h - 200) / 6 * 0.25]
    ys = [y for y, n in enumerate(rows) if n > w / 6 * 0.25]
    box = (min(xs), min(ys), max(xs), max(ys)) if xs and ys else (0, 0, w, h)
    tmp = OUT / "_tmp.png"
    im.crop(box).save(tmp)
    if legend_items:
        legend(tmp, legend_items, rel, title)
    else:
        shutil.copy2(tmp, dest(rel))
    tmp.unlink()


def frame(video: Path, t: float, rel: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(video),
                    "-frames:v", "1", str(dest(rel))], check=True)


def stack(parts: list[tuple[str, Image.Image]], rel: str, width: int = 2600, title: str = "") -> None:
    """Pictures one above the other, each under its own heading."""
    fh, ft = font(SANS_B, 40), font(SANS_B, 56)
    blocks = []
    for head, im in parts:
        im = im.convert("RGB")
        im = im.resize((width, int(im.size[1] * width / im.size[0])), Image.LANCZOS)
        blocks.append((head, im))
    h = (100 if title else 0) + sum(80 + im.size[1] + 30 for _, im in blocks)
    out = Image.new("RGB", (width + 80, h), "white")
    d = ImageDraw.Draw(out)
    y = 20
    if title:
        d.text((40, y), title, font=ft, fill="#1f4e79")
        y += 100
    for head, im in blocks:
        d.text((40, y + 14), head, font=fh, fill="#222222")
        y += 80
        out.paste(im, (40, y))
        d.rectangle([39, y - 1, 40 + width, y + im.size[1]], outline="#999999")
        y += im.size[1] + 30
    out.save(dest(rel))


def side(parts: list[Image.Image], height: int) -> Image.Image:
    ims = [p.convert("RGB").resize((int(p.size[0] * height / p.size[1]), height), Image.LANCZOS)
           for p in parts]
    out = Image.new("RGB", (sum(i.size[0] for i in ims) + 20 * (len(ims) - 1), height), "white")
    x = 0
    for i in ims:
        out.paste(i, (x, 0))
        x += i.size[0] + 20
    return out


def sim_summary(log: Path) -> list[str]:
    keep = [l for l in lines_of(log)
            if re.search(r"\[(INFO|ERROR)\]|TB PASS|TB FAIL|checks|Simulation complete|xcelium>|"
                         r"Annotated|Timing checks", l)]
    return keep[-40:]


# ---------------------------------------------------------------- sections
def python_sim() -> None:
    print("01 python")
    media = REPO / "media"
    tour = [(2, "overview_zero_detected"), (6, "overview_filled_rejected"),
            (10, "relay_hardware_tab"), (14, "relay_hardware_tab_firing"),
            (18, "fpga_tab"), (22, "verification_tab"), (26, "snake_tab"),
            (34, "flappy_tab"), (50, "reprogrammed_for_3"), (54, "reprogramming_wipers"),
            (58, "nine_features_mode")]
    for i, (t, name) in enumerate(tour, 1):
        frame(media / "ui_tour.mp4", t, "01_python_simulation/app/%02d_%s.png" % (i, name))
    for i, t in enumerate((8, 38, 70, 104), 1):
        frame(media / "relay_bench_demo.mp4", t, "01_python_simulation/relay_board_twin/bench_%d.png" % i)
    for i, t in enumerate((6, 26, 46, 66), 1):
        frame(media / "relay_demo_digits.mp4", t, "01_python_simulation/reprogramming/digits_%d.png" % i)
    frame(media / "relay_demo.mp4", 8, "01_python_simulation/ladder_zero/ladder_zero.png")
    frame(media / "snake_demo.mp4", 18, "01_python_simulation/games/snake.png")
    frame(media / "flappy_demo.mp4", 20, "01_python_simulation/games/flappy.png")
    for f in ("overview", "snake", "flappy"):
        copy(REPO / "docs/ui" / (f + ".png"), "01_python_simulation/app/ui_%s.png" % f)
    copy(REPO / "cnn/img/viewer_read.png", "01_python_simulation/cnn/cnn_viewer_read.png")
    copy(REPO / "cnn/img/viewer_scan.png", "01_python_simulation/cnn/cnn_viewer_scan.png")
    copy(REPO / "web/img/reading.png", "01_python_simulation/web_viewer/web_reading.png")
    copy(REPO / "web/img/read.png", "01_python_simulation/web_viewer/web_read.png")
    copy(ASIC / "neuron/img/p1_programs.png", "01_python_simulation/analysis/asic_program_sizing.png")


def ltspice() -> None:
    print("02 ltspice")
    s = REPO / "circuit/digipot/screens"
    copy(s / "sheet_schematic.png", "02_ltspice/schematic_all_views.png")
    for f in sorted(s.glob("schematic_*.png")):
        copy(f, "02_ltspice/schematic/" + f.name)
    copy(s / "sheet_waveforms.png", "02_ltspice/waveforms_all_digits.png")
    for f in sorted(s.glob("waveform_*.png")):
        copy(f, "02_ltspice/waveforms/digit_" + f.stem.split("_")[1] + ".png")
    copy(REPO / "circuit/digipot/digipot.asc", "02_ltspice/source/digipot.asc")
    copy(REPO / "circuit/relay_ladder.asc", "02_ltspice/source/relay_ladder.asc")


def board() -> None:
    print("03 board schematic")
    for name, (blob, box) in ALTIUM.items():
        src = TOOL / blob
        if src.exists():
            Image.open(src).convert("RGB").crop(box).save(dest("03_altium/" + name))
        else:
            print("  missing:", src)
    out = REPO / "altium/NeuronZero/Project Outputs for NeuronZero"
    copy(out / "NeuronZero_Schematic.REP", "03_altium/reports/NeuronZero_Schematic.REP")
    copy(out / "Status Report.Txt", "03_altium/reports/Status Report.txt")
    copy(out / "NeuronZero_BOM_Rev A.xlsx", "03_altium/bom/NeuronZero_BOM_Rev_A.xlsx")
    copy(REPO / "NeuronZero_BOM_Rev_B.xlsx", "03_altium/bom/NeuronZero_BOM_Rev_B.xlsx")
    sch = REPO / "circuit/digipot/schematic"
    for f in sorted(sch.glob("sheet*.png")):
        copy(f, "03_altium/build_schematic_python/" + f.name)
    copy(sch / "digipot_schematic.pdf", "03_altium/build_schematic_python/digipot_schematic.pdf")
    copy(REPO / "circuit/digipot/digipot_bom.md", "03_altium/bom/digipot_bom.md")


def vivado() -> None:
    print("04 vivado")
    designs = {
        "relay_neuron": (VREP / "rep_neuron", VREP / "shots_neuron",
                         [("red", "core_inst (relay_neuron: the neuron)"), ("#00c000", "rx_inst (uart_rx)"),
                          ("blue", "tx_inst (uart_tx)")]),
        "cyd_emulator": (VREP / "rep_cyd", VREP / "shots_cyd",
                         [("red", "pot[0] (MCP4461 model)"), ("#00c000", "pot[1]"), ("blue", "pot[2]"),
                          ("yellow", "u_board (relay_board_model)"), ("cyan", "u_gpio (MCP23017 model)"),
                          ("magenta", "u_i2c (i2c_target)"), ("orange", "u_report (status_reporter)")]),
    }
    for name, (rep, shots, items) in designs.items():
        base = "04_fpga_vivado/%s/" % name
        for pdf in sorted(rep.glob("sch_*.pdf")):
            pdf_png(pdf, base + "schematic/" + pdf.stem.replace("sch_", "") + ".png")
        for f in sorted(rep.glob("*.rpt")):
            copy(f, base + "reports/" + f.name)
        top = "relay_neuron_top" if name == "relay_neuron" else "cyd_neuron_top"
        render_text(section(rep / "utilization.rpt", r"^1\. Slice Logic$", r"^3\. Memory$") +
                    [""] + section(rep / "utilization.rpt", r"^5\. IO and GT Specific$", r"^7\. Specific") +
                    [""] + section(rep / "utilization.rpt", r"^8\. Primitives$", r"^9\. Black"),
                    "Vivado report_utilization - %s (XC7A35T, routed)" % top,
                    base + "report_utilization.png")
        render_text(lines_of(rep / "utilization_hier.rpt")[8:],
                    "Vivado report_utilization -hierarchical - %s" % top, base + "report_utilization_hier.png")
        render_text(section(rep / "power.rpt", r"^1\. Summary$", r"^1\.3 Confidence"),
                    "Vivado report_power - %s (vectorless, 25 C)" % top, base + "report_power.png")
        render_text(section(rep / "timing_summary.rpt", r"Design Timing Summary", r"^\| Clock Summary"),
                    "Vivado report_timing_summary - %s" % top, base + "report_timing_summary.png")
        render_text(lines_of(rep / "timing_worst_path.rpt")[8:],
                    "Vivado report_timing - %s, worst setup path" % top, base + "report_timing_worst_path.png")
        render_text(lines_of(rep / "drc.rpt")[8:], "Vivado report_drc - %s" % top, base + "report_drc.png")
        render_text(lines_of(rep / "route_status.rpt")[8:], "Vivado report_route_status - %s" % top,
                    base + "report_route_status.png")
        canvas_crop(shots / "vivado_device.png", base + "device/device_die.png")
        canvas_crop(shots / "vivado_device_modules.png", base + "device/device_modules.png", items,
                    "Placed cells, coloured by module")
        canvas_crop(shots / "vivado_device_zoom.png", base + "device/device_modules_zoom.png", items,
                    "Placed cells, coloured by module (zoomed)")
    cy = REPO / "fpga_cyd/img"
    for f in ("placement.png", "resources.png", "relay_timing.png"):
        copy(cy / f, "04_fpga_vivado/cyd_emulator/readme_figures/" + f)
    for f in sorted(cy.glob("*.svg")):
        copy(f, "04_fpga_vivado/cyd_emulator/readme_figures/" + f.name)
    for f in sorted((cy / "schematic").glob("*.svg")):
        copy(f, "04_fpga_vivado/cyd_emulator/rtl_schematic_yosys/" + f.name)


def asic() -> None:
    print("05 asic")
    for blk in ("neuron", "chip"):
        L = ASIC / blk / "LOG"
        base = "05_asic_cadence/%s/" % blk
        nm = "nz_" + blk
        # simulation
        if blk == "neuron":
            for k in ("rtl", "syn", "pnr"):
                copy(ASIC / ("neuron/img/wave_%s.png" % k), base + "01_simulation/wave_%s.png" % k)
        else:
            for k in ("rtl", "pnr"):
                copy(ASIC / ("chip/img/chip_wave_%s.png" % k), base + "01_simulation/wave_%s.png" % k)
        for k in ("rtl", "syn", "pnr"):
            render_text(sim_summary(L / ("SIM_%s.log" % k)),
                        "Xcelium - tb_%s on the %s" % (nm, {"rtl": "RTL", "syn": "Genus netlist (SDF)",
                                                            "pnr": "Innovus layout (SDF)"}[k]),
                        base + "01_simulation/log_%s.png" % k)
        # synthesis
        for r in ("area", "qor", "timing", "power", "gates"):
            render_text(lines_of(L / ("SYN_report_%s.rpt" % r)), "Genus report_%s - %s" % (r, nm),
                        base + "02_synthesis/genus_report_%s.png" % r)
            copy(L / ("SYN_report_%s.rpt" % r), base + "02_synthesis/reports/SYN_report_%s.rpt" % r)
        copy(L / "SYN_check_design.rpt", base + "02_synthesis/reports/SYN_check_design.rpt")
        if blk == "neuron":
            copy(ASIC / "neuron/img/p3_neuron.png", base + "02_synthesis/p3_neuron_summary.png")
        # place and route
        pr = base + "03_place_route/"
        img = L / "report_img"
        for f in sorted(img.glob("*.png")):
            if f.stem.endswith("_blocks") or f.stem.endswith("_roles") or "zoom_core_roles" in f.stem:
                continue
            copy(f, pr + "innovus_" + f.stem.replace(nm + "_", "") + ".png")
        if blk == "neuron":
            items = [("orange", "write-enable decode"), ("royalblue", "weight registers w0-w8"),
                     ("cyan", "bias register k"), ("magenta", "readback mux"),
                     ("green", "input gating (pixel AND weight)"), ("red", "adder tree"),
                     ("yellow", "node and fire registers"), ("#555555", "filler cells (unhighlighted)")]
            legend(img / "nz_neuron_blocks.png", items, pr + "innovus_placement_by_block.png",
                   "Placed cells, coloured by the report schematic's blocks")
        else:
            items = [("purple", "the ten nz_neuron hard macros"), ("gray", "IOLIB pad ring"),
                     ("orange", "I2C target"), ("royalblue", "register file and control flops"),
                     ("green", "glue logic (decode, readback mux)"), ("yellow", "pixel and reset synchronisers"),
                     ("white", "hold-fix buffers (FE_PHC)"), ("cyan", "clock tree buffers")]
            legend(img / "nz_chip_roles.png", items, pr + "innovus_placement_by_role.png",
                   "Placed cells, coloured by role")
            legend(img / "nz_chip_zoom_core_roles.png", items, pr + "innovus_zoom_core_by_role.png",
                   "The core's standard cells between the macro rows, coloured by role")
        for f in ("layout", "placement", "clock"):
            copy(ASIC / blk / "img" / ("%s_%s.png" % (nm, f)), pr + "make_snap_%s.png" % f)
        copy(img / (nm + "_worst_path.txt"), pr + "reports/innovus_worst_path.txt")
        for r, t in (("report_timing", "report_timing"), ("report_power", "report_power"),
                     ("report_area", "report_area"), ("check_drc", "check_drc"),
                     ("check_connectivity", "check_connectivity"), ("check_antenna", "check_antenna")):
            render_text(lines_of(L / ("PNR_%s.rpt" % r)), "Innovus %s - %s" % (t, nm),
                        pr + "innovus_%s.png" % r)
            copy(L / ("PNR_%s.rpt" % r), pr + "reports/PNR_%s.rpt" % r)
        for f in sorted((L / "PNR_timing").glob("*.txt")):
            render_text(lines_of(f), "Innovus timing - %s - %s" % (nm, f.stem), pr + "innovus_" + f.stem + ".png")
        render_text(lines_of(img / (nm + "_worst_path.txt")), "Innovus report_timing - %s, worst setup path" % nm,
                    pr + "innovus_worst_path_report.png")

    V = ASIC / "virtuoso"
    vi = V / "img"
    n = "05_asic_cadence/neuron/"
    # the neuron's schematic
    s = n + "04_schematic/"
    copy(vi / "doc_nz_neuron_sch.png", s + "nz_neuron_schematic_full.png")
    copy(vi / "doc_nz_neuron_sch_dark.png", s + "virtuoso_colours/nz_neuron_schematic_full_dark.png")
    for part in ("decode", "registers", "readback", "gating", "adder", "adder_a", "adder_b",
                 "outregs", "fill"):
        copy(vi / ("doc_nz_neuron_sch_%s.png" % part), s + "sections/%s.png" % part)
        copy(vi / ("doc_nz_neuron_sch_%s_dark.png" % part), s + "virtuoso_colours/%s_dark.png" % part)
    copy(vi / "nz_neuron_schematic.png", s + "ihdl_import_unsorted.png")
    for f in sorted((vi / "cells").glob("*_sch.png")):
        copy(f, s + "cells_transistor_level/" + f.name)
    render_text(lines_of(V / "LOG/doc_check.txt"), "Virtuoso schCheck - NZ_DOC/nz_neuron/schematic",
                s + "schcheck_report.png",
                note="The two warnings are in Genus's netlist itself: bias_reg_7.Q drives bias<7>, which nothing "
                     "reads (the logic uses QN).")
    # layout
    l = n + "05_layout/"
    copy(vi / "nz_neuron_virtuoso.png", l + "virtuoso_full.png")
    copy(vi / "nz_neuron_virtuoso_zoom.png", l + "virtuoso_corner.png")
    for f in sorted(vi.glob("nz_neuron_lay_*.png")):
        copy(f, l + "cells_in_place/" + f.name.replace("nz_neuron_lay_", ""))
    for f in sorted((vi / "cells").glob("*_lay.png")):
        copy(f, l + "cells_layout/" + f.name)
    # signoff
    g = n + "06_signoff/"
    copy(vi / "p4_signoff.png", g + "p4_signoff_summary.png")
    cls_end = r"LVS RULES"
    render_text(section(V / "lvs/nz_neuron.lvs.rep.cls", r"PVS LVS COMPARISON", cls_end, last=False),
                "PVS LVS - nz_neuron GDS vs ihdl schematic", g + "lvs_neuron.png")
    render_text(section(V / "lvs_doc/nz_neuron_doc.lvs.rep.cls", r"PVS LVS COMPARISON", cls_end, last=False),
                "PVS LVS - nz_neuron GDS vs the report schematic (NZ_DOC)", g + "lvs_neuron_vs_report_schematic.png")
    render_text(lines_of(V / "drc/nz_neuron.drc.summary.txt"), "PVS DRC - nz_neuron (block, before chip fill)",
                g + "drc_neuron.png",
                note="All fill and density rules (MET3 blocks, die ratios) or INFO: die-level rules, handled by "
                     "the chip's dummy fill.")
    pex = V / "pex/nz_neuron_rc.stats.json"
    if pex.exists():
        render_text(json.dumps(json.loads(pex.read_text()), indent=2).splitlines(),
                    "Quantus extraction - nz_neuron", g + "quantus_extraction.png")
    for f in ("lvs/nz_neuron.lvs.rep", "lvs/nz_neuron.lvs.rep.cls", "lvs_doc/nz_neuron_doc.lvs.rep",
              "lvs_doc/nz_neuron_doc.lvs.rep.cls", "drc/nz_neuron.drc.summary.txt", "LOG/doc_check.txt"):
        copy(V / f, g + "reports/" + Path(f).name)
    sp = n + "07_spectre/"
    for f in ("spectre_transient", "spectre_transient_postlayout", "spectre_sweep"):
        copy(vi / (f + ".png"), sp + f + ".png")
    copy(V / "spectre/results.json", sp + "results.json")

    c = "05_asic_cadence/chip/"
    copy(vi / "nz_chip_virtuoso.png", c + "04_layout/virtuoso_full.png")
    copy(vi / "nz_chip_virtuoso_zoom.png", c + "04_layout/virtuoso_zoom.png")
    for f in sorted(vi.glob("nz_chip_lay_*.png")):
        copy(f, c + "04_layout/" + f.name.replace("nz_chip_lay_", ""))
    g = c + "05_signoff/"
    copy(ASIC / "chip/img/p5_chip.png", g + "p5_chip_summary.png")
    render_text(section(V / "lvs_chip/nz_chip.lvs.rep.cls", r"PVS LVS COMPARISON", cls_end, last=False),
                "PVS LVS - nz_chip GDS vs schematic", g + "lvs_chip.png")
    render_text(lines_of(V / "drc_chip/nz_chip.drc.summary.txt"), "PVS DRC - nz_chip, before fill",
                g + "drc_chip_unfilled.png")
    render_text(lines_of(V / "drc_chip/nz_chip_filled.drc.summary.txt"), "PVS DRC - nz_chip with dummy fill",
                g + "drc_chip_filled.png",
                note="What remains is explained in asic/README.md, 'What the DRC still reports': guidelines, INFO, "
                     "and IOLIB pad-cell edges.")
    for f in ("lvs_chip/nz_chip.lvs.rep", "lvs_chip/nz_chip.lvs.rep.cls", "drc_chip/nz_chip.drc.summary.txt",
              "drc_chip/nz_chip_filled.drc.summary.txt"):
        copy(V / f, g + "reports/" + Path(f).name)


def comparison() -> None:
    print("06 comparison")
    s = REPO / "circuit/digipot/screens"
    lt = side([Image.open(s / "schematic_1_weights.png"), Image.open(s / "schematic_2_bias.png")], 1210)
    parts = [("LTspice - the relay and digipot neuron (weights into the summing node; bias, comparator)", lt)]
    alt = OUT / "03_altium/altium_schematic.png"
    if alt.exists():
        parts.append(("Altium - the NeuronZero board as built (relays, MCP4461 pots, comparator, I/O)",
                      Image.open(alt)))
    parts.append(("Cadence Virtuoso - the CMOS neuron macro, AMS C35 gates (LVS-matched to its layout)",
                  Image.open(ASIC / "virtuoso/img/doc_nz_neuron_sch.png")))
    stack(parts, "06_comparison/schematics_ltspice_altium_cadence.png",
          title="One neuron, three schematics: node = w . x + b, fire when node >= 0")
    stack([("Cadence - pixel AND weight: one NAND per weight bit (the relays' input rank)",
            Image.open(ASIC / "virtuoso/img/doc_nz_neuron_sch_gating.png")),
           ("LTspice - weight channel: pot wiper, weight relay contact, 1 MOhm into the node",
            Image.open(s / "schematic_1_weights.png"))],
          "06_comparison/inputs_and_weights_cadence_vs_ltspice.png", width=2000)
    stack([("Cadence - adder tree: the node as a binary sum (carry-save, then carry chain)",
            Image.open(ASIC / "virtuoso/img/doc_nz_neuron_sch_adder_a.png")),
           ("LTspice - the summing node and comparator: the node as a voltage",
            Image.open(s / "schematic_2_bias.png"))],
          "06_comparison/sum_and_threshold_cadence_vs_ltspice.png", width=2000)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    python_sim()
    ltspice()
    board()
    vivado()
    asic()
    comparison()
    print("%d files written under %s" % (len(made), OUT))


if __name__ == "__main__":
    main()

"""
readme_figures.py - draw the generated figures in fpga_cyd/README.md.

    python fpga_cyd/scripts/readme_figures.py schematics   # Yosys + netlistsvg
    python fpga_cyd/scripts/readme_figures.py timing       # Icarus, one frame
    python fpga_cyd/scripts/readme_figures.py build        # from Vivado's reports
    python fpga_cyd/scripts/readme_figures.py              # all three

schematics: one RTL schematic per module, the same kind TerosHDL draws
(Yosys's `proc; opt`, laid out by netlistsvg), into img/schematic/. It
works around the three things that stop TerosHDL drawing this design: the
`include files, uart_tx.v living in fpga/src_main/, and netlistsvg refusing
an inout port. Needs `pip install yowasp-yosys` and Node with netlistsvg
(`npm install netlistsvg` here or globally, or NETLISTSVG_JS pointing at
its bin/netlistsvg.js).

timing: tb/tb_relay_timing.v in Icarus, one frame through the three relay
ranks with the real operate and release times, into img/relay_timing.png.

build: the placement map and the resources per module, into img/, from
what build.tcl and readme_figures.tcl leave in build/.
Needs matplotlib.
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                      # fpga_cyd/
REPO = ROOT.parent
SRC = ROOT / "src"
BUILD = ROOT / "build"
IMG = ROOT / "img"
SOURCES = sorted(SRC.glob("*.v")) + [REPO / "fpga" / "src_main" / "uart_tx.v"]
MODULES = ["cyd_neuron_top", "i2c_target", "mcp23017_model", "mcp4461_model",
           "relay_board_model", "relay_timer", "status_reporter", "uart_tx"]

# One colour per top-level block, shared by every chart.
BLOCKS = [
    ("u_board", "relay board model", "#2a78d6"),
    ("u_report", "status reporter + UART", "#e8890c"),
    ("pot", "3 x MCP4461 model", "#1f9e6e"),
    ("u_gpio", "MCP23017 model", "#8a5cd1"),
    ("u_i2c", "I2C target", "#d64b6b"),
    ("top", "top-level glue", "#7a8590"),
]


# --- schematics ---------------------------------------------------------
def netlistsvg_js() -> Path:
    if os.environ.get("NETLISTSVG_JS"):
        return Path(os.environ["NETLISTSVG_JS"])
    tail = Path("netlistsvg") / "bin" / "netlistsvg.js"
    for base in (Path.cwd() / "node_modules", REPO / "node_modules"):
        if (base / tail).exists():
            return base / tail
    npm = shutil.which("npm")
    if npm:
        root = subprocess.run([npm, "root", "-g"], capture_output=True,
                              text=True).stdout.strip()
        if root and (Path(root) / tail).exists():
            return Path(root) / tail
    sys.exit("netlistsvg not found: npm install netlistsvg, or set NETLISTSVG_JS")


def clean_netlist(path: Path) -> None:
    """Make Yosys's JSON drawable: no inout ports, no 'z' bits, and the
    parameterised module names ($paramod$<hash>\\i2c_target) shortened."""
    data = json.loads(path.read_text())

    def fix(o):
        if isinstance(o, list):
            return ["x" if v == "z" else fix(v) for v in o]
        if isinstance(o, dict):
            return {k: fix(v) for k, v in o.items()}
        return o

    data = fix(data)
    for mod in data["modules"].values():
        for port in mod["ports"].values():
            if port["direction"] == "inout":
                port["direction"] = "output"
        for cell in mod["cells"].values():
            cell["type"] = re.sub(r"^\$paramod\$[0-9a-f]+\\", "", cell["type"])
            cell["type"] = re.sub(r"^\$paramod\\([A-Za-z_0-9]+)\\.*", r"\1", cell["type"])
    path.write_text(json.dumps(data))


def white_background(svg: Path) -> None:
    """netlistsvg draws black on transparent; give it a white sheet so it
    reads in a dark-themed viewer too."""
    text = svg.read_text(encoding="utf-8")
    text = re.sub(r"(<svg[^>]*>)", r'\1<rect width="100%" height="100%" fill="#ffffff"/>',
                  text, count=1)
    svg.write_text(text, encoding="utf-8")


def schematics() -> None:
    from yowasp_yosys import run_yosys
    js = netlistsvg_js()
    out = IMG / "schematic"
    out.mkdir(parents=True, exist_ok=True)
    # Yosys runs as WebAssembly and sees only its working directory, so the
    # sources go to a scratch copy with short names.
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for f in SOURCES + sorted(SRC.glob("*.vh")):
            shutil.copy(f, tmp / f.name)
        reads = " ".join(f.name for f in SOURCES)
        cwd = os.getcwd()
        os.chdir(tmp)
        try:
            for m in MODULES:
                script = (f"read_verilog -I. {reads}; hierarchy -top {m}; proc; "
                          f"opt -full; memory -nomap; opt_clean; write_json {m}.json")
                if run_yosys(["-q", "-p", script]) != 0:
                    sys.exit(f"yosys failed on {m}")
                clean_netlist(tmp / f"{m}.json")
                svg = out / f"{m}.svg"
                subprocess.run(["node", "--stack-size=60000", str(js),
                                str(tmp / f"{m}.json"), "-o", str(svg)], check=True)
                white_background(svg)
                print(f"  {svg.relative_to(REPO)}")
        finally:
            os.chdir(cwd)


# --- figures from the build -------------------------------------------------
def block_key(name: str) -> str:
    for key, _, _ in BLOCKS:
        if name.startswith(key):
            return key
    return "top"


def placement_map(plt) -> None:
    sites = list(csv.DictReader(open(BUILD / "sites.csv")))
    cells = list(csv.DictReader(open(BUILD / "placement.csv")))
    regions = list(csv.DictReader(open(BUILD / "clock_regions.csv")))
    pins = list(csv.DictReader(open(BUILD / "pins.csv")))

    fig, ax = plt.subplots(figsize=(7.2, 9.6), dpi=150)
    slices = [s for s in sites if s["type"].startswith("SLICE")]
    ax.scatter([int(s["x"]) for s in slices], [int(s["y"]) for s in slices],
               s=1.2, c="#e3e6ea", marker="s", linewidths=0)
    for r in regions:
        x0, y0, x1, y1 = (int(r[k]) for k in ("x0", "y0", "x1", "y1"))
        ax.add_patch(plt.Rectangle((x0 - 1, y0 - 1), x1 - x0 + 2, y1 - y0 + 2,
                                   fill=False, ec="#b4bac2", lw=0.6, ls="--"))
        ax.text(x0, y1 + 1, r["region"], fontsize=6, color="#8a929c", va="bottom")

    # One dot per occupied slice, coloured by the block with most cells in it.
    per_site: dict[tuple[int, int], Counter] = defaultdict(Counter)
    for c in cells:
        if c["site"].startswith("SLICE"):
            per_site[(int(c["x"]), int(c["y"]))][block_key(c["block"])] += 1
    for key, label, colour in BLOCKS:
        pts = [xy for xy, cnt in per_site.items() if cnt.most_common(1)[0][0] == key]
        if pts:
            ax.scatter([p[0] for p in pts], [p[1] for p in pts], s=5, c=colour,
                       marker="s", linewidths=0, label=f"{label} ({len(pts)})")

    used = sorted((p for p in pins if p["x"]), key=lambda p: int(p["y"]))
    ax.scatter([int(p["x"]) for p in used], [int(p["y"]) for p in used], s=18,
               facecolors="none", edgecolors="#1b1f24", linewidths=0.8)
    # Labels to the left of the die, nudged apart where pins sit close.
    last = -1e9
    for p in used:
        y = max(int(p["y"]), last + 7)
        last = y
        ax.annotate(f"{p['port']} ({p['pin']})", (int(p["x"]), int(p["y"])),
                    xytext=(-14, y), textcoords="data", fontsize=5.5, ha="right",
                    va="center", color="#1b1f24",
                    arrowprops=dict(arrowstyle="-", color="#9aa3ad", lw=0.5))

    ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_xlim(-75, max(int(s["x"]) for s in slices) + 4)
    ax.set_title(f"cyd_neuron_top on the XC7A35T: {len(per_site)} of "
                 f"{len(slices)} slices occupied", fontsize=9)
    ax.legend(loc="lower left", bbox_to_anchor=(0, -0.09), ncol=2, fontsize=6.5,
              frameon=False, markerscale=2.5, title="slices, by the block with most cells in each",
              title_fontsize=6.5)
    fig.tight_layout()
    fig.savefig(IMG / "placement.png", facecolor="white")
    plt.close(fig)
    print(f"  {(IMG / 'placement.png').relative_to(REPO)}")


def hier_utilization(report: str) -> dict[str, dict[str, int]]:
    """Per top-level block: LUTs, FFs, from report_utilization -hierarchical."""
    rows = {}
    head = None
    for line in (BUILD / report).read_text().splitlines():
        if not line.startswith("|"):
            continue
        cols = [c.strip() for c in line.strip("|").split("|")]
        if cols[0] == "Instance":
            head = cols
            continue
        if head is None:
            continue
        raw = line.strip("|").split("|")[0]
        depth = (len(raw) - len(raw.lstrip())) // 2
        rec = dict(zip(head, cols))
        if depth == 1:          # the children of the top
            rows[rec["Instance"].strip("()")] = {
                "LUT": int(rec["Total LUTs"]), "FF": int(rec["FFs"])}
        elif depth == 0:
            rows["(total)"] = {"LUT": int(rec["Total LUTs"]), "FF": int(rec["FFs"])}
    return rows


def resources_chart(plt) -> None:
    # Per RTL module, from the synthesis that keeps every boundary
    # (readme_figures.tcl); the shipped build moves logic across them.
    rows = hier_utilization("utilization_modules.rpt")
    total = rows.pop("(total)")
    per = defaultdict(lambda: {"LUT": 0, "FF": 0})
    for inst, v in rows.items():
        k = block_key(inst)
        per[k]["LUT"] += v["LUT"]; per[k]["FF"] += v["FF"]
    per["top"] = {"LUT": total["LUT"] - sum(v["LUT"] for k, v in per.items() if k != "top"),
                  "FF": total["FF"] - sum(v["FF"] for k, v in per.items() if k != "top")}

    fig, axes = plt.subplots(1, 2, figsize=(8, 2.8), dpi=150, sharey=True)
    labels = [lab for key, lab, _ in BLOCKS]
    colours = [c for _, _, c in BLOCKS]
    for ax, kind in zip(axes, ("LUT", "FF")):
        vals = [per[key][kind] for key, _, _ in BLOCKS]
        bars = ax.barh(labels, vals, color=colours, height=0.6)
        ax.bar_label(bars, labels=[f"{v:,}" for v in vals], padding=3, fontsize=7)
        ax.set_title(f"{'LUTs' if kind == 'LUT' else 'Flip-flops'} ({total[kind]:,} in all, "
                     f"hierarchy kept)", fontsize=9)
        ax.invert_yaxis()
        ax.tick_params(labelsize=7.5)
        ax.set_xlim(0, max(vals) * 1.2)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.tight_layout()
    fig.savefig(IMG / "resources.png", facecolor="white")
    plt.close(fig)
    print(f"  {(IMG / 'resources.png').relative_to(REPO)}")


def pyplot():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    IMG.mkdir(exist_ok=True)
    return plt


def build_figures() -> None:
    plt = pyplot()
    placement_map(plt)
    resources_chart(plt)


# --- one frame through the relays (Icarus) ------------------------------
def timing_figure() -> None:
    tb = ROOT / "tb"
    with tempfile.TemporaryDirectory() as tmp:
        vvp = Path(tmp) / "timing.vvp"
        subprocess.run(["iverilog", "-g2005", "-I", str(SRC), "-o", str(vvp),
                        str(tb / "tb_relay_timing.v"), str(SRC / "relay_board_model.v")],
                       check=True)
        lines = subprocess.run(["vvp", "-n", str(vvp)], capture_output=True, text=True,
                               check=True).stdout.splitlines()
    rows = []
    for line in lines:
        f = line.split(",")
        if len(f) == 7 and f[0].isdigit():
            rows.append((int(f[0]) / 1000, f[1], f[2].count("1"), f[3].count("1"),
                         int(f[4]), int(f[5]), int(f[6])))
    end = 56.0

    def steps(col):
        xs, ys = [0.0], [rows[0][col]]
        for r in rows:
            xs.append(r[0]); ys.append(r[col])
        xs.append(end); ys.append(ys[-1])
        return xs, ys

    plt = pyplot()
    fig, axes = plt.subplots(5, 1, figsize=(8, 5.2), dpi=150, sharex=True,
                             gridspec_kw={"height_ratios": [1, 1, 1, 0.7, 1.2]})
    traces = [(2, "KI rank\n(contacts closed)", "#2a78d6"),
              (3, "K rank\n(contacts closed)", "#1f9e6e"),
              (4, "K10\n(MATCH)", "#d64b6b"),
              (5, "settled", "#7a8590"),
              (6, "summing node z\n(steps)", "#8a5cd1")]
    for ax, (col, label, colour) in zip(axes, traces):
        xs, ys = steps(col)
        ax.step(xs, ys, where="post", color=colour, lw=1.4)
        ax.set_ylabel(label, fontsize=7, rotation=0, ha="right", va="center")
        ax.tick_params(labelsize=7)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        if col in (4, 5):
            ax.set_yticks([0, 1])
            ax.set_ylim(-0.2, 1.3)
        elif col in (2, 3):
            ax.set_ylim(-0.5, 9.5)
            ax.set_yticks([0, 9])
    axes[-1].axhline(0, color="#9aa3ad", lw=0.6, ls="--")
    axes[-1].set_xlabel("time (ms)", fontsize=8)
    axes[-1].set_xlim(0, end)

    # The frames, and the times between the edges.
    frames = [(r[0], r[1]) for i, r in enumerate(rows)
              if i == 0 or r[1] != rows[i - 1][1]]
    names = {"111101111": 'pixels: a "0"', "000000000": "blank",
             "010010010": 'pixels: a "1"'}
    for t, pix in frames:
        for ax in axes:
            ax.axvline(t, color="#c9ced4", lw=0.6, zorder=0)
        if t > 0.5:
            axes[0].text(t + 0.3, 10.2, names.get(pix, pix), fontsize=7, va="bottom")
    t_on = next(r[0] for r in rows if r[1] == "111101111")
    t_ki = next(r[0] for r in rows if r[2] == 8)
    t_k = next(r[0] for r in rows if r[3] == 8)
    t_10 = next(r[0] for r in rows if r[4] == 1)
    axes[2].annotate("", xy=(t_10, 0.5), xytext=(t_on, 0.5),
                     arrowprops=dict(arrowstyle="<->", color="#1b1f24", lw=0.8))
    axes[2].text((t_on + t_10) / 2, 0.62, f"MATCH {t_10 - t_on:.2f} ms after the frame",
                 fontsize=7, ha="center", va="bottom")
    axes[0].text(t_ki + 0.3, 4.5, f"+{t_ki - t_on:.2f} ms", fontsize=7, va="center")
    axes[1].text(t_k + 0.3, 4.5, f"+{t_k - t_ki:.2f} ms", fontsize=7, va="center")
    fig.align_ylabels(axes)
    fig.tight_layout()
    fig.savefig(IMG / "relay_timing.png", facecolor="white")
    plt.close(fig)
    print(f"  {(IMG / 'relay_timing.png').relative_to(REPO)}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("schematics", "all"):
        schematics()
    if what in ("timing", "all"):
        timing_figure()
    if what in ("build", "all"):
        build_figures()

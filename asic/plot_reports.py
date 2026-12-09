"""Pictures of the ASIC flow's results, for the README and the phase reports.

    python asic/plot_reports.py

Draws, into asic/neuron/img/:

  p1_programs.png   every shipped program in the 4-bit form the cell holds
                    (asic/programs_reduced.json, from weight_study.py)
  p3_neuron.png     the neuron cell after Genus and Innovus: area by cell
                    type, timing slack and power, read from the reports that
                    asic/sync.sh pulled into asic/neuron/LOG

and into asic/chip/img/:

  p5_chip.png       the ten-neuron chip: its layout in Virtuoso, and its
                    sign-off from Innovus, Xcelium, PVS LVS and PVS DRC
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
LOG = HERE / "neuron" / "LOG"
IMG = HERE / "neuron" / "img"


def programs_png() -> Path:
    data = json.loads((HERE / "programs_reduced.json").read_text(encoding="utf-8"))
    rows = data["programs"]
    w = np.array([r["weights"] for r in rows])
    k = np.array([r["bias"] for r in rows])
    names = [r["name"] for r in rows]

    fig, (a, b) = plt.subplots(1, 2, figsize=(9, 15), sharey=True,
                               gridspec_kw={"width_ratios": [9, 1.6]})
    im = a.imshow(w, cmap="RdBu_r", vmin=-8, vmax=8, aspect="auto")
    for (i, j), v in np.ndenumerate(w):
        a.text(j, i, f"{v:+d}" if v else "0", ha="center", va="center", fontsize=6,
               color="white" if abs(v) >= 5 else "black")
    a.set_xticks(range(9), [f"a{j}" for j in range(9)])
    a.set_yticks(range(len(names)), names, fontsize=6.5)
    a.xaxis.tick_top()
    a.set_title(f"weights: 4-bit signed (-8..+7)\nall {len(rows)} programs exact on all 512 inputs",
                fontsize=9)
    b.imshow(k[:, None], cmap="Purples_r", aspect="auto", vmin=-32, vmax=0)
    for i, v in enumerate(k):
        b.text(0, i, f"{v:+d}", ha="center", va="center", fontsize=6.5,
               color="white" if v < -14 else "black")
    b.set_xticks([0], ["k"])
    b.xaxis.tick_top()
    b.set_title("bias\n(8-bit)", fontsize=9)
    fig.colorbar(im, ax=[a, b], orientation="horizontal", fraction=0.025, pad=0.01,
                 label="weight a_i (fires when a.x + k >= 0)")
    fig.suptitle("Phase 1 - every NeuronZero program, as the ASIC neuron stores it",
                 fontsize=11, y=0.995)
    out = IMG / "p1_programs.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    return out


def _gates(path: Path) -> list[tuple[str, int, float]]:
    rows = []
    for line in path.read_text().splitlines():
        m = re.match(r"^(\w+)\s+(\d+)\s+([\d.]+)\s+c35_", line)
        if m:
            rows.append((m[1], int(m[2]), float(m[3])))
    return rows


def _summary(path: Path, mode: str) -> dict[str, str]:
    out = {}
    for line in path.read_text().splitlines():
        if re.search(r"\|\s*(WNS|TNS|Violating)", line):
            cells = [c.strip() for c in line.split("|") if c.strip()]
            out[cells[0].rstrip(":")] = cells[1]
    return out


def _first(pattern: str, text: str, default: str = "?") -> str:
    m = re.search(pattern, text)
    return m[1] if m else default


def neuron_png() -> Path:
    gates = _gates(LOG / "SYN_report_gates.rpt")
    family = {}
    for name, count, area in gates:
        key = ("flip-flops" if name.startswith("DF") else
               "adders" if name.startswith(("ADD", "MAJ", "IMAJ", "XOR", "XNR")) else
               "inverters/buffers" if name.startswith(("INV", "CLKIN", "BUF", "CLKBU")) else
               "logic gates")
        c, a = family.get(key, (0, 0.0))
        family[key] = (c + count, a + area)

    setup = _summary(LOG / "PNR_timing" / "setup.summary.txt", "setup")
    hold = _summary(LOG / "PNR_timing" / "hold_hold.summary.txt", "hold")
    crit = (LOG / "PNR_timing" / "setup_reg2reg_top.txt").read_text()
    path_ns = float(_first(r"Data Path:\+\s+([\d.]+)", crit, "nan"))
    power = (LOG / "PNR_report_power.rpt").read_text()
    p_total = float(_first(r"Total Power:\s+([\d.]+)", power, "nan"))
    lef = (HERE / "neuron" / "PNR" / "nz_neuron.lef").read_text()
    w, h = map(float, re.search(r"SIZE ([\d.]+) BY ([\d.]+)", lef).groups())
    drc = (LOG / "PNR_check_drc.rpt").read_text()
    conn = (LOG / "PNR_check_connectivity.rpt").read_text()
    ant = (LOG / "PNR_check_antenna.rpt").read_text()
    sims = {k: "PASS" if "TB PASS" in (LOG / f"SIM_{k}.log").read_text() else "FAIL"
            for k in ("rtl", "syn", "pnr")}
    cell_area = sum(a for _, _, a in gates)

    fig = plt.figure(figsize=(13, 6.2))
    ax = fig.add_axes([0.17, 0.12, 0.30, 0.72])
    keys = sorted(family, key=lambda k: family[k][1])
    ax.barh(keys, [family[k][1] / 1000 for k in keys], color="#1f4e79")
    for i, k in enumerate(keys):
        ax.text(family[k][1] / 1000 + 0.2, i, f"{family[k][0]} cells, "
                f"{100 * family[k][1] / cell_area:.0f}%", va="center", fontsize=9)
    ax.set_xlabel("cell area (1000 um^2)")
    ax.set_xlim(0, max(a for _, a in family.values()) / 1000 * 1.45)
    ax.set_title(f"Genus: {sum(c for _, c, _ in gates)} AMS C35 cells, "
                 f"{cell_area:,.0f} um^2", fontsize=10, loc="left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    ok = lambda good: "OK" if good else "FAIL"  # noqa: E731
    lines = [
        ("Innovus macro", f"{w:.1f} x {h:.1f} um  ({w * h / 1e6:.3f} mm^2)"),
        ("clock", "50 MHz constraint (20 ns)"),
        ("setup slack (WC)", f"{setup.get('WNS (ns)', '?')} ns   "
                             f"reg-to-reg path {path_ns:.2f} ns -> fmax ~{1000 / path_ns:.0f} MHz"),
        ("hold slack (BC)", f"{hold.get('WNS (ns)', '?')} ns"),
        ("power @ 50 MHz", f"{p_total:.2f} mW (20% activity)"),
        ("DRC", ok("No DRC violations" in drc)),
        ("connectivity", ok("Found no problems" in conn)),
        ("antenna", ok("No Violations Found" in ant)),
        ("512-frame sims", f"RTL {sims['rtl']} | gates {sims['syn']} | layout {sims['pnr']}"),
        ("", "101 programs x 512 frames, 52,319 checks each"),
    ]
    tx = fig.add_axes([0.53, 0.06, 0.46, 0.82])
    tx.axis("off")
    tx.set_title("Innovus sign-off", fontsize=10, loc="left")
    for i, (k, v) in enumerate(lines):
        y = 0.97 - i * 0.097
        tx.text(0.0, y, k, fontsize=10, weight="bold", va="top")
        colour = "#c0392b" if "FAIL" in v else "#1e8449" if v in ("OK",) or "PASS" in v else "black"
        tx.text(0.33, y, v, fontsize=10, va="top", color=colour, family="monospace", wrap=True)
    fig.suptitle("Phase 3 - nz_neuron, the reusable neuron cell (AMS C35B3, 0.35 um, 3.3 V)",
                 fontsize=12)
    out = IMG / "p3_neuron.png"
    fig.savefig(out, dpi=110)
    plt.close(fig)
    return out


# Where each chip-level DRC rule that still reports comes from.
KIT_RULES = {
    "SPAC_SUBDEFAREA_CONN": "SUBDEFAREA (pad edges)",
    "ILL_FLOATING_NET_ERC": "FLOATING_NET (pad edges)",
    "LENGTH_M2SLOT_AML1": "M2SLOT (inside VDD3ALLP)",
    "SHORTED_PADS_EQ2_SERC": "SHORTED_PADS (twin supply pads)",
}


def chip_png() -> Path:
    """Phase 5: the chip in Virtuoso, and every sign-off result."""
    C, V = HERE / "chip", HERE / "virtuoso"
    log = C / "LOG"
    setup = _summary(log / "PNR_timing" / "setup.summary.txt", "setup")
    hold = _summary(log / "PNR_timing" / "hold_hold.summary.txt", "hold")
    rpt = (log / "PNR_report_power.rpt").read_text()
    power = float(_first(r"Total Power:\s+([\d.]+)", rpt, "nan"))
    io = float(re.search(r"^IO(?:\s+\S+){3}\s+(\S+)", rpt, re.M)[1])   # the Total column
    sims = {k: "PASS" if "TB PASS" in (log / f"SIM_{k}.log").read_text() else "FAIL"
            for k in ("rtl", "syn", "pnr")}
    checks = _first(r"\[INFO\] (\d+) checks", (log / "SIM_pnr.log").read_text())
    clean = all(t in (log / f).read_text() for f, t in (
        ("PNR_check_drc.rpt", "No DRC violations"),
        ("PNR_check_connectivity.rpt", "Found no problems"),
        ("PNR_check_antenna.rpt", "No Violations Found")))
    cls = (V / "lvs_chip" / "nz_chip.lvs.rep.cls").read_text()
    lvs = re.search(r"Run Result\s+:\s+(\w+)", cls)[1]
    dev = re.search(r"^Total\s+\|(?:[^|]*\|){2}\s*([\d,]+)\s+:\s+([\d,]+)", cls, re.M)
    nets = re.search(r"^Nets\s+\|.*?\|\s+\*?([\d,]+)\s+:\s+([\d,]+)", cls, re.M)
    drc = (V / "drc_chip" / "nz_chip_filled.drc.summary.txt").read_text()
    counts = [(int(n), r) for n, r in re.findall(r"^\s+(\d+) (\S+)", drc, re.M)]
    rec = sum(n for n, r in counts if r.endswith("_REC"))
    info = sum(n for n, r in counts if r.startswith("INFO"))
    kit = [(n, r) for n, r in counts if r in KIT_RULES]
    other = [(n, r) for n, r in counts
             if not (r.endswith("_REC") or r.startswith("INFO") or r in KIT_RULES)]
    density = "ratio_" not in drc

    fig = plt.figure(figsize=(15, 7.2))
    im = fig.add_axes([0.0, 0.04, 0.47, 0.86])
    im.imshow(plt.imread(V / "img" / "nz_chip_virtuoso.png"))
    im.axis("off")
    im.set_title("nz_chip.gds in Virtuoso: 2290.8 x 1580.8 um, 27 pads, ten neuron macros",
                 fontsize=10)
    ok, bad, grey = "#1e8449", "#c0392b", "black"
    rows = [
        ("I2C chip tests", f"RTL {sims['rtl']} | gates {sims['syn']} | layout+SDF {sims['pnr']}"
                           f"  ({checks} checks)", ok if set(sims.values()) == {"PASS"} else bad),
        ("Timing @ 50 MHz", f"setup {setup.get('WNS (ns)', '?')} ns (WC), "
                            f"hold {hold.get('WNS (ns)', '?')} ns (BC)", grey),
        ("Power", f"{power:.1f} mW, of which {io:.1f} mW the pad ring", grey),
        ("Innovus checks", "DRC, connectivity, antenna: clean" if clean else "FAIL",
         ok if clean else bad),
        ("LVS (PVS)", f"{lvs}: {dev[1]} : {dev[2]} devices, {nets[1]} : {nets[2]} nets, 25 pins",
         ok if lvs == "MATCH" else bad),
        ("DRC, filled", f"density MET2/POLY1 {'met' if density else 'SHORT'} | "
                        f"{rec} guideline (_REC) | {info} INFO", ok if density else bad),
        ("  from the kit", ", ".join(f"{n} {KIT_RULES[r]}" for n, r in kit), grey),
        ("  open", ", ".join(f"{n} {r}" for n, r in other) or "none",
         grey if all(r == "ILL_MISS_MET3BLOCK_AMTS1" for _, r in other) else bad),
    ]
    if any(r == "ILL_MISS_MET3BLOCK_AMTS1" for _, r in other):
        rows.append(("", "(slivers <= 1 um tall where the pad rows meet the core)", grey))
    tx = fig.add_axes([0.49, 0.06, 0.50, 0.84])
    tx.axis("off")
    for i, (k, v, colour) in enumerate(rows):
        y = 0.97 - i * 0.105
        tx.text(0.0, y, k, fontsize=10.5, weight="bold", va="top")
        tx.text(0.25, y, v, fontsize=9.5, va="top", family="monospace", color=colour, wrap=True)
    fig.suptitle("Phase 5 - nz_chip: ten reprogrammable neurons behind I2C, in an AMS "
                 "IOLIB pad ring (C35B3, 0.35 um, 3.3 V)", fontsize=12)
    out = C / "img" / "p5_chip.png"
    fig.savefig(out, dpi=105)
    plt.close(fig)
    return out


def main() -> int:
    IMG.mkdir(parents=True, exist_ok=True)
    for f in (programs_png(), neuron_png(), chip_png()):
        print(f"wrote {f.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

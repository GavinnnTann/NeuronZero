"""Draw the neuron's transistor-level Spectre run as analogue waveforms.

Reads the windows asic/virtuoso/spectre/check.py cut from the run (the
program going in, and frames 0x1E8-0x1FF) and draws real voltages - the
clock, fire_o and the node's sign bit swinging between 0 and 3.3 V - over
the buses decoded at 1.65 V, and the current the cell draws from VDD.

    python asic/plot_spectre.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
SP = HERE / "virtuoso" / "spectre"
IMG = HERE / "virtuoso" / "img"
VDD = 3.3


def load(path: Path) -> dict[str, np.ndarray]:
    with path.open() as f:
        rows = list(csv.reader(f))
    head, body = rows[0], np.array(rows[1:], dtype=float)
    return {h: body[:, i] for i, h in enumerate(head)}


def bus(d, prefix: str, n: int, signed: bool = False) -> np.ndarray:
    v = sum((d[f"{prefix}_{j}"] > VDD / 2).astype(int) << j for j in range(n))
    if signed:
        v = np.where(v >= 1 << (n - 1), v - (1 << n), v)
    return v


def bus_row(ax, t, values, y, fmt, colour="#d6e4f0"):
    edges = np.flatnonzero(np.diff(values)) + 1
    starts = np.r_[0, edges]
    ends = np.r_[edges, len(values) - 1]
    for s, e in zip(starts, ends):
        ax.fill_between([t[s], t[e]], y + 0.1, y + 0.8, color=colour,
                        edgecolor="#1f4e79", lw=0.6)
        if t[e] - t[s] > (t[-1] - t[0]) / 70:
            ax.text((t[s] + t[e]) / 2, y + 0.45, fmt(values[s]), ha="center",
                    va="center", fontsize=7, family="monospace")


def panel(fig, spec, d, title, buses):
    t = d["t_ns"] - d["t_ns"][0]
    gs = spec.subgridspec(3, 1, height_ratios=[1.5, 0.35 * len(buses) + 0.3, 0.9], hspace=0.08)
    a = fig.add_subplot(gs[0])
    a.plot(t, d["clk_i"], color="#95a5a6", lw=0.9, label="clk_i")
    a.plot(t, d["node_o_8"], color="#1f4e79", lw=1.2, label="node_o[8] (sign)")
    a.plot(t, d["fire_o"], color="#c0392b", lw=1.6, label="fire_o")
    a.set_ylabel("V")
    a.set_ylim(-0.3, 3.6)
    a.legend(loc="upper right", fontsize=8, ncol=3, framealpha=0.9)
    a.set_title(title, fontsize=10, loc="left")
    plt.setp(a.get_xticklabels(), visible=False)
    b = fig.add_subplot(gs[1], sharex=a)
    for i, (label, values, fmt) in enumerate(buses):
        y = len(buses) - 1 - i
        bus_row(b, t, values, y, fmt)
        b.text(-0.01, y + 0.45, label, ha="right", va="center", fontsize=8,
               family="monospace", transform=b.get_yaxis_transform())
    b.set_ylim(-0.1, len(buses))
    b.set_yticks([])
    plt.setp(b.get_xticklabels(), visible=False)
    c = fig.add_subplot(gs[2], sharex=a)
    c.plot(t, d["I_VDD_mA"], color="#7d3c98", lw=0.7)
    c.set_ylabel("I(VDD) mA")
    c.set_xlabel("ns")
    for ax in (a, b, c):
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)


def sweep_png() -> Path | None:
    """The speed sweep (sweep.sh): pass/fail and power against clock rate."""
    path = SP / "sweep" / "summary.txt"
    if not path.exists():
        return None
    rows = [ln.split() for ln in path.read_text().splitlines()[1:] if ln.strip()]
    fig, (a, b) = plt.subplots(1, 2, figsize=(13, 4.6))
    names = {"cmostm": "typical", "cmosws": "worst speed"}
    for i, corner in enumerate(("cmostm", "cmosws")):
        pts = [(float(r[2]), r[3].startswith("PASS"), float(r[-1]))
               for r in rows if r[0] == corner and r[3] != "NO"]
        pts.sort()
        for mhz, ok, _ in pts:
            a.scatter(mhz, i, s=110, marker="o" if ok else "X",
                      color="#1e8449" if ok else "#c0392b", zorder=3)
        best = max((m for m, ok, _ in pts if ok), default=None)
        first_fail = min((m for m, ok, _ in pts if not ok and (best is None or m > best)), default=None)
        if best:
            a.text(best, i + 0.22, f"passes {best:.0f} MHz", ha="center", fontsize=9, color="#1e8449")
        if first_fail:
            a.text(first_fail, i - 0.32, f"fails {first_fail:.0f}", ha="center", fontsize=9, color="#c0392b")
        b.plot([m for m, _, _ in pts], [p for _, _, p in pts], "o-",
               label=names[corner], color=("#1f4e79", "#7d3c98")[i])
    a.axvline(50, color="#95a5a6", ls="--", lw=1)
    a.text(52, 1.45, "design clock 50 MHz", fontsize=8, color="#7f8c8d")
    a.set_yticks([0, 1], ["typical\n(cmostm)", "worst speed\n(cmosws)"])
    a.set_ylim(-0.6, 1.6)
    a.set_xlabel("clock (MHz)")
    a.set_title("All 518 checks at transistor level, per clock rate", fontsize=10, loc="left")
    b.set_xlabel("clock (MHz)")
    b.set_ylabel("average power (mW)")
    b.set_title("Power rises with clock: ~17 pJ per cycle", fontsize=10, loc="left")
    b.legend(fontsize=9)
    for ax in (a, b):
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    fig.suptitle("Phase 4 - nz_neuron's speed in Spectre (inputs launched 1 ns after the "
                 "rising edge, as from a register)", fontsize=11)
    fig.tight_layout()
    out = IMG / "spectre_sweep.png"
    fig.savefig(out, dpi=105)
    plt.close(fig)
    return out


def signoff_png() -> Path:
    """Phase 4 sign-off: LVS, DRC, extraction, and Spectre before/after layout."""
    import re
    V = HERE / "virtuoso"
    cls = (V / "lvs" / "nz_neuron.lvs.rep.cls").read_text()
    result = re.search(r"Run Result\s+:\s+(\w+)", cls).group(1)
    dev = re.search(r"^Total\s+\|\s+([\d,]+)\s+:\s+([\d,]+)\s+\|\s+([\d,]+)\s+:\s+([\d,]+)", cls, re.M)
    nets = re.search(r"^Nets\s+\|.*?\|\s+\*?([\d,]+)\s+:\s+([\d,]+)", cls, re.M)
    drc = (V / "drc" / "nz_neuron.drc.summary.txt").read_text()
    counts = [(int(n), r) for n, r in re.findall(r"^\s+(\d+) (\S+)", drc, re.M)]
    info = sum(n for n, r in counts if r.startswith("INFO"))
    fill = sum(n for n, r in counts if "MET3BLOCK" in r or "DIE_RATIO" in r)
    other = sum(n for n, r in counts) - info - fill
    st = json.loads((V / "pex" / "nz_neuron_rc.stats.json").read_text())
    runs = {"schematic": SP / "results.json", "post-layout": SP / "postlayout" / "results.json"}
    res = {k: json.loads(p.read_text()) for k, p in runs.items() if p.exists()}

    fig = plt.figure(figsize=(13, 6.6))
    tx = fig.add_axes([0.03, 0.05, 0.94, 0.85])
    tx.axis("off")
    ok = "#1e8449"
    rows = [
        ("GDS", "nz_neuron.gds - 266.0 x 262.6 um, every CORELIB cell's real layout", "black"),
        ("LVS (PVS)", f"{result}: {dev.group(3)} : {dev.group(4)} devices, {nets.group(1)} : "
                      f"{nets.group(2)} nets, 43 : 43 pins (layout's extra "
                      f"{int(dev.group(1).replace(',', '')) - int(dev.group(3).replace(',', ''))}"
                      " = n-well diodes the deck filters)", ok if result == "MATCH" else "#c0392b"),
        ("DRC (PVS)", f"{other} errors in the block | {fill} chip-level fill/density "
                      f"(MET3 dummy blocks, die ratios: Phase 5) | {info} INFO",
         ok if other == 0 else "#c0392b"),
        ("Extraction", f"Quantus rc_coupled: {st['resistors']:,} R, {st['capacitors']:,} C "
                       f"({st['total_parasitic_cap_pf']} pF) on {st['mosfets']:,} transistors", "black"),
    ]
    for name, r in res.items():
        q, p = r["clk_to_q_ns"], r["power_mw"]
        rows.append((f"Spectre {name}",
                     f"{r['checks']} checks, {r['errors']} errors | clk->q {q['min']}-{q['max']} ns | "
                     f"{p['average']} mW @ {1000 / r['period_ns']:.0f} MHz ({r['corner']})",
                     ok if r["errors"] == 0 else "#c0392b"))
    if "post-layout" not in res:
        rows.append(("Spectre post-layout", "running", "#7f8c8d"))
    sw = SP / "sweep" / "summary.txt"
    if sw.exists():
        lines = [ln.split() for ln in sw.read_text().splitlines()[1:] if ln.strip()]
        best = {c: max((float(l[2]) for l in lines if l[0] == c and l[3] == "PASS"), default=0)
                for c in ("cmostm", "cmosws")}
        rows.append(("Speed (schematic)", f"passes {best['cmostm']:.0f} MHz typical, "
                                          f"{best['cmosws']:.0f} MHz worst-speed (all 518 checks)", "black"))
    for i, (k, v, colour) in enumerate(rows):
        y = 0.95 - i * 0.12
        tx.text(0.0, y, k, fontsize=11, weight="bold", va="top")
        tx.text(0.2, y, v, fontsize=10.5, va="top", family="monospace", color=colour, wrap=True)
    fig.suptitle("Phase 4 - nz_neuron as a standard cell: layout, verification and "
                 "transistor-level simulation (AMS C35B3)", fontsize=12)
    out = IMG / "p4_signoff.png"
    fig.savefig(out, dpi=105)
    plt.close(fig)
    return out


def transient_png(run: Path, name: str, what: str) -> Path:
    """One run's two windows - program load, frames 0x1E8-0x1FF - as a PNG."""
    res = json.loads((run / "results.json").read_text())
    load_w = load(run / "window_load.csv")
    frames_w = load(run / "window_frames.csv")
    hx = lambda w: (lambda v: f"{v:0{w}x}")  # noqa: E731
    fig = plt.figure(figsize=(15, 13))
    outer = fig.add_gridspec(2, 1, hspace=0.25)
    panel(fig, outer[0], load_w,
          'Writing the ladder "0" (11 11 1e 11 01 f9) and reading it back - no pixels lit, '
          "so node_o is the bias alone: -1 from reset, -7 once byte 5 lands",
          [("we_i", (load_w["we_i"] > VDD / 2).astype(int), str),
           ("addr_i", bus(load_w, "addr_i", 3), str),
           ("data_i", bus(load_w, "data_i", 8), hx(2)),
           ("rdata_o", bus(load_w, "rdata_o", 8), hx(2)),
           ("node_o", bus(load_w, "node_o", 9, True), lambda v: f"{v:+d}")])
    panel(fig, outer[1], frames_w,
          "Frames 0x1E8-0x1FF: fire_o rises only for the ring 0x1EF and the rings "
          "with one gap; every lit-centre frame (0x1F0+) stays low",
          [("pixel_i", bus(frames_w, "pixel_i", 9), hx(3)),
           ("node_o", bus(frames_w, "node_o", 9, True), lambda v: f"{v:+d}")])
    q, p = res["clk_to_q_ns"], res["power_mw"]
    fig.suptitle(
        f"Phase 4 - nz_neuron in Spectre, {what} (AMS C35 BSIM3v3, "
        f"{res['corner']}, {1000 / res['period_ns']:.0f} MHz): {res['checks']} checks, "
        f"{res['errors']} errors | clk->q {q['min']}-{q['max']} ns | "
        f"{p['average']} mW average", fontsize=11)
    IMG.mkdir(parents=True, exist_ok=True)
    out = IMG / name
    fig.savefig(out, dpi=105, bbox_inches="tight")
    plt.close(fig)
    return out


def main() -> int:
    print(f"wrote {transient_png(SP, 'spectre_transient.png', 'transistor level').relative_to(HERE.parent)}")
    post = SP / "postlayout"
    if (post / "results.json").exists():
        out = transient_png(post, "spectre_transient_postlayout.png",
                            "post-layout (transistors + Quantus RC)")
        print(f"wrote {out.relative_to(HERE.parent)}")
    sw = sweep_png()
    if sw:
        print(f"wrote {sw.relative_to(HERE.parent)}")
    print(f"wrote {signoff_png().relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

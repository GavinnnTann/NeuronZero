"""A readable Virtuoso schematic of the neuron macro, for the report.

ihdl's schematic of nz_neuron (setup.sh, step 4) is correct but unreadable:
it routes every net as a wire across one sheet. This script draws the same
netlist again, sorted into the neuron's functional blocks and wired by net
label, as the Altium relay_ladder schematic is:

    top row:    write-enable decode -> program registers -> readback mux
    bottom row: pixel AND weight (the "input relays") -> adder tree
                -> node and fire registers

It reads Innovus's LVS netlist (neuron/PNR/nz_neuron_pnr_lvs.v: the logic
plus the FILL cells that hold dummy transistors), sorts every instance into
a block by tracing the netlist, places it, and writes doc_schematic.il. On
the server, from asic/virtuoso:

    python3 doc_schematic.py                           # -> doc_schematic.il
    xvfb-run -a virtuoso -replay doc_schematic.il      # NZ_DOC/nz_neuron/schematic
    python3 doc_schematic.py --check LOG/doc_conn.txt  # drawn nets == netlist
    (cd lvs_doc && bash run_lvs.sh)                    # layout vs this schematic

doc_schematic.il builds the cellview, runs schCheck, dumps the drawn
connectivity, and exports the pictures to img/doc_*.png.

Display names: long Genus names are shortened on the sheet. Instances
csa_tree_ADD_TC_OP_8_groupi_gN become csa_gN and their nets
csa_tree_..._n_N become t_N; w_reg[3][2] becomes w_reg_3_2; the weight
bus \\w[3] [2] becomes w3<2>. Connectivity is unchanged (--check, LVS).
"""
import argparse
import collections
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
NETLIST = os.path.join(HERE, "..", "neuron", "PNR", "nz_neuron_pnr_lvs.v")

OUTPUT_PINS = {"Q", "QN", "S", "CO"}   # S is an output on ADD*, the select on IMUX21

# CORELIB symbol bounding boxes (x0, y0, x1, y1), queried from Virtuoso.
SYM = {
    "INV3": (-0.15, -0.0875, 0.65, 0.19375), "INV2": (-0.15, -0.0875, 0.65, 0.19375),
    "INV0": (-0.15, -0.0875, 0.65, 0.19375), "CLKIN3": (-0.15, -0.0875, 0.65, 0.19375),
    "NAND22": (-0.15, -0.0375, 0.65, 0.25625), "NAND41": (-0.01875, -0.025, 0.8375, 0.31875),
    "NOR21": (-0.0375, -0.0375, 0.775, 0.25625), "NOR22": (-0.0375, -0.0375, 0.775, 0.25625),
    "NOR31": (-0.0875, -0.0375, 0.7125, 0.25625), "AOI221": (-0.05, -0.075, 1.025, 0.45),
    "AOI211": (-0.05, -0.0875, 0.9625, 0.325), "OAI2111": (-0.05, -0.075, 1.15, 0.38125),
    "ADD32": (-0.06875, -0.0625, 0.73125, 0.40625), "ADD22": (-0.06875, -0.0625, 0.73125, 0.28125),
    "MAJ31": (-0.06875, -0.0625, 0.73125, 0.40625), "IMAJ31": (-0.06875, -0.0625, 0.73125, 0.40625),
    "XNR31": (-0.0375, -0.0375, 0.8375, 0.19375), "XOR21": (-0.0375, -0.0375, 0.8375, 0.25625),
    "IMUX21": (-0.15, -0.0625, 0.65, 0.31875), "DFEC1": (-0.01875, -0.20625, 0.8375, 0.38125),
    "DFEP1": (-0.01875, -0.0625, 0.8375, 0.45625), "DFP3": (-0.01875, -0.0625, 0.8375, 0.45625),
    "DFC3": (-0.01875, -0.20625, 0.8375, 0.38125),
    "FILL2": (0.1375, -0.2125, 0.9375, 0.51875), "FILL5": (0.1375, -0.2125, 0.9375, 0.51875),
    "FILL10": (0.1375, -0.2125, 0.9375, 0.51875),
}
P = 2.5          # column pitch, schematic units
MAXCOL = 12      # cells per column before it wraps into another


def is_out(cell, pin):
    return pin in OUTPUT_PINS and not (pin == "S" and not cell.startswith("ADD"))


def parse(path):
    text = open(path).read()
    body = text[text.index(");", text.index("module nz_neuron")) + 2:]
    insts = []
    for m in re.finditer(r"^\s+([A-Z][A-Z0-9]*)\s+(\\\S+|\S+)\s*\((.*?)\);",
                         body, re.M | re.S):
        cell, name, conns = m.group(1), m.group(2), m.group(3)
        pins = {}
        for p in re.finditer(r"\.(\w+)\(\s*(\\\S+\s*(?:\[\d+\])?|[^)]*?)\s*\)", conns):
            pins[p.group(1)] = p.group(2).strip()
        insts.append({"cell": cell, "name": name.lstrip("\\").strip(), "pins": pins})
    return insts


def vnet(n):
    """Verilog net expression -> the net name drawn on the sheet."""
    n = n.strip()
    m = re.fullmatch(r"\\w\[(\d+)\]\s*\[(\d+)\]", n)
    if m:
        return "w%s<%s>" % m.groups()
    m = re.fullmatch(r"csa_tree_ADD_TC_OP_8_groupi_n_(\d+)", n)
    if m:
        return "t_" + m.group(1)
    m = re.fullmatch(r"(\w+)\[(\d+)\]", n)
    if m:
        return "%s<%s>" % m.groups()
    if n.startswith("UNCONNECTED"):
        return None
    return n


def vinst(n):
    """Instance name -> the name drawn on the sheet."""
    n = re.sub(r"^csa_tree_ADD_TC_OP_8_groupi_", "csa_", n)
    return re.sub(r"[\[\]]+", "_", n).strip("_")


def classify(insts):
    logic = [i for i in insts if not i["cell"].startswith("FILL")]
    fill = [i for i in insts if i["cell"].startswith("FILL")]
    driver = {}
    for i in logic:
        for p, n in i["pins"].items():
            vn = vnet(n)
            if vn is not None and is_out(i["cell"], p):
                driver[vn] = i
    sec = {}

    def is_flop(i):
        return i["cell"].startswith("DF")

    def cone(nets, tag):
        """Claim the unclaimed combinational fan-in cone of nets for tag."""
        todo = list(nets)
        while todo:
            d = driver.get(todo.pop())
            if d is None or is_flop(d) or id(d) in sec:
                continue
            sec[id(d)] = tag
            todo += [vnet(x) for p, x in d["pins"].items()
                     if not is_out(d["cell"], p) and vnet(x)]

    for i in logic:
        nm = i["name"]
        if nm.startswith("w_reg"):
            sec[id(i)] = "wreg"
        elif nm.startswith("bias_reg"):
            sec[id(i)] = "breg"
        elif nm.startswith("node_o_reg") or nm.startswith("fire_o_reg"):
            sec[id(i)] = "out"
    # Write-enable decode: the program registers' E pins.
    cone([vnet(i["pins"]["E"]) for i in logic if sec.get(id(i)) in ("wreg", "breg")], "dec")
    # Readback: the rdata_o outputs.
    cone(["rdata_o<%d>" % b for b in range(8)], "rd")
    # Input gating: a NAND of a pixel and a weight bit, and an inverter on it.
    for i in logic:
        if id(i) not in sec and any(vnet(n) and vnet(n).startswith("pixel_i")
                                    for n in i["pins"].values()):
            sec[id(i)] = "gate"
    for i in logic:
        if id(i) in sec or not i["cell"].startswith("INV"):
            continue
        d = driver.get(vnet(i["pins"]["A"]))
        if d is not None and sec.get(id(d)) == "gate":
            sec[id(i)] = "gate"
    # The adder tree: everything left in the node and fire flops' fan-in.
    cone([vnet(i["pins"]["D"]) for i in logic if sec.get(id(i)) == "out"], "add")
    left = [i["name"] for i in logic if id(i) not in sec]
    if left:
        sys.exit("unclassified: %s" % left)
    for i in logic:
        i["sec"] = sec[id(i)]
    return logic, fill, driver


def depth_in(cells, driver):
    """Logic depth of each cell, counted inside its own block."""
    ids = {id(c) for c in cells}
    memo = {}

    def d(c):
        if id(c) in memo:
            return memo[id(c)]
        memo[id(c)] = 0
        best = 0
        for p, n in c["pins"].items():
            if is_out(c["cell"], p):
                continue
            src = driver.get(vnet(n) or "")
            if src is not None and id(src) in ids:
                best = max(best, d(src) + 1)
        memo[id(c)] = best
        return best

    return {id(c): d(c) for c in cells}


def bitkey(name):
    return [int(x) for x in re.findall(r"\d+", name)] or [0]


class Sheet:
    def __init__(self):
        self.place, self.frames, self.pins, self.notes = [], [], [], []

    def column(self, x, ytop, cells, gap=0.2):
        """Stack cells downward from ytop; return the bottom y."""
        y = ytop
        for c in cells:
            if c is None:
                y -= 0.3 + gap
                continue
            x0, y0, x1, y1 = SYM[c["cell"]]
            oy = y - y1                       # origin so the symbol's top is at y
            self.place.append((c, x, oy))
            y = oy + y0 - gap
        return y

    def columns(self, x, ytop, groups, gap=0.2):
        """One column per group, wrapping groups longer than MAXCOL."""
        bottom, k = ytop, 0
        for g in groups:
            for s in range(0, max(len(g), 1), MAXCOL):
                bottom = min(bottom, self.column(x + k * P, ytop, g[s:s + MAXCOL], gap))
                k += 1
        return x + k * P, bottom

    def frame(self, title, sub, x0, x1, ytop, ybot):
        self.frames.append((title, sub, (x0 - 0.9, ybot - 0.35, x1 - P + 1.75, ytop + 0.35)))


def layout(logic, fill, driver):
    by = collections.defaultdict(list)
    for i in logic:
        by[i["sec"]].append(i)
    s = Sheet()

    def by_depth(cells, key=lambda c: c["name"]):
        d = depth_in(cells, driver)
        lv = collections.defaultdict(list)
        for c in cells:
            lv[d[id(c)]].append(c)
        return [sorted(lv[k], key=key) for k in sorted(lv)]

    # ---------------- top row: the program path ----------------------
    top = 0.0
    s.pins += [("clk_i", "input", 0.0, -0.5), ("rstn_i", "input", 0.0, -1.0),
               ("we_i", "input", 0.0, -1.5), ("addr_i<2:0>", "input", 0.0, -2.0),
               ("data_i<7:0>", "input", 0.0, -2.5)]
    x = 2.2
    xe, yb = s.columns(x, top, by_depth(by["dec"]))
    s.frame("WRITE-ENABLE DECODE", "we_i, addr_i<2:0> -> a load enable for each program byte",
            x, xe, top, yb)
    x = xe + 0.6
    rows = [sorted([c for c in by["wreg"] if bitkey(c["name"])[0] == r],
                   key=lambda c: bitkey(c["name"])[1]) for r in range(9)]
    b = sorted(by["breg"], key=lambda c: bitkey(c["name"]))
    groups = [[row[bit] for row in rows] + [b[bit], b[bit + 4]] for bit in range(4)]
    xe, yb2 = x, top
    for bit, g in enumerate(groups):
        yb2 = min(yb2, s.column(x + bit * P, top, g, gap=0.22))
    xe = x + 4 * P
    s.frame("PROGRAM REGISTERS", "rows w0..w8: 4-bit signed weights (bit 0 left); "
            "bottom two rows: the bias k<3:0>, k<7:4>", x, xe, top, yb2)
    for r in range(9):
        s.notes.append(("w%d" % r, x - 0.75, None, rows[r][0]))
    s.notes.append(("k lo", x - 0.75, None, b[0]))
    s.notes.append(("k hi", x - 0.75, None, b[4]))
    x = xe + 0.6
    xe, yb3 = s.columns(x, top, by_depth(by["rd"]), gap=0.18)
    s.frame("READBACK MUX", "rdata_o = the program byte at addr_i", x, xe, top, yb3)
    s.pins += [("rdata_o<7:0>", "output", xe - P + 2.2, -0.5)]
    x_fill = xe + 1.6
    row1_bottom = min(yb, yb2, yb3)

    # ---------------- bottom row: the datapath -----------------------
    top2 = row1_bottom - 1.6
    s.pins += [("pixel_i<8:0>", "input", 0.0, top2 - 0.5)]
    x = 2.2
    gates = by["gate"]
    nands = [c for c in gates if c["cell"].startswith("NAND")]
    inv_of = {}
    for c in gates:
        if c["cell"].startswith("INV"):
            inv_of[id(driver.get(vnet(c["pins"]["A"])))] = c

    def pix_w(c):
        p = w = (99, 99)
        for n in c["pins"].values():
            v = vnet(n) or ""
            if v.startswith("pixel_i"):
                p = int(v[8:-1])
            if re.fullmatch(r"w\d<\d>", v):
                w = (int(v[1]), int(v[3]))
        return (p, w)

    nands.sort(key=pix_w)
    half = (len(nands) + 1) // 2
    yb = top2
    for k, chunk in enumerate((nands[:half], nands[half:])):
        yb = min(yb, s.column(x + 2 * k * P, top2, chunk, gap=0.09))
        # each NAND's inverter (if any) beside it, at the same height
        for c, cx, cy in [p for p in s.place if p[0] in chunk]:
            inv = inv_of.get(id(c))
            if inv is not None:
                s.place.append((inv, x + (2 * k + 1) * P - 0.6, cy + 0.03))
    xe = x + 4 * P
    s.frame("INPUT GATING: pixel AND weight", "a lit pixel passes its weight, a dark one passes 0 "
            "(the board's input relays)", x, xe, top2, yb)
    x = xe + 0.6
    s.adder_split = x + 5 * P - 0.55          # the adder's two pictures: levels 0-4, 5-10
    xe, yb2 = s.columns(x, top2, by_depth(by["add"]), gap=0.16)
    s.frame("ADDER TREE: node = a . x + k", "carry-save reduction, then the carry chain; one "
            "column per logic level", x, xe, top2, yb2)
    x = xe + 0.6
    outs = sorted([c for c in by["out"] if c["name"].startswith("node")],
                  key=lambda c: -bitkey(c["name"])[0])
    fire = [c for c in by["out"] if c["name"] == "fire_o_reg"]
    yb3 = s.column(x, top2, outs, gap=0.2)
    yb3 = min(yb3, s.column(x + P, top2, fire, gap=0.2))
    xe = x + 2 * P
    s.frame("NODE AND FIRE REGISTERS", "fire_o <= node >= 0: the adder's sign carry is the "
            "comparator", x, xe, top2, yb3)
    s.pins += [("node_o<8:0>", "output", xe - P + 2.2, top2 - 0.5),
               ("fire_o", "output", xe - P + 2.2, top2 - 1.0)]

    # ---------------- fillers: top row, right ------------------------
    fill = sorted(fill, key=lambda c: (c["cell"], bitkey(c["name"])))
    per = 11
    yb = top
    for k in range(0, len(fill), per):
        for j, c in enumerate(fill[k:k + per]):
            s.place.append((c, x_fill + (k // per) * 0.95, top - 0.75 - j * 0.78))
            yb = min(yb, top - 0.75 - j * 0.78 - 0.25)
    xr = x_fill + ((len(fill) - 1) // per) * 0.95 + 1.0
    s.frames.append(("FILL CELLS (physical only)", "FILL2/5/10: dummy transistors on vdd!/gnd!, "
                     "no signal pins", (x_fill - 0.2, yb - 0.1, xr, top + 0.35)))
    return s


def il_str(t):
    return '"%s"' % t.replace("\\", "\\\\").replace('"', '\\"')


def emit(s, out):
    L = [";; Generated by doc_schematic.py from neuron/PNR/nz_neuron_pnr_lvs.v - do not edit."]
    L.append("nzPlace = list(")
    for c, x, y in s.place:
        pins = " ".join("list(%s %s)" % (il_str(p), il_str(vnet(n) or ""))
                        for p, n in sorted(c["pins"].items()))
        L.append("  list(%s %s %.5f:%.5f list(%s))" % (il_str(c["cell"]), il_str(vinst(c["name"])),
                                                        x, y, pins))
    L.append(")")
    L.append("nzFrames = list(")
    for t, sub, (x0, y0, x1, y1) in s.frames:
        L.append("  list(%s %s list(%.4f:%.4f %.4f:%.4f))" % (il_str(t), il_str(sub), x0, y0, x1, y1))
    L.append(")")
    L.append("nzViews = list(")
    names = ["decode", "registers", "readback", "gating", "adder", "outregs", "fill"]
    for name, (t, sub, (x0, y0, x1, y1)) in zip(names, s.frames):
        view = (x0 - 0.3, y0 - 0.3, x1 + 0.3, y1 + 1.0)
        views = [(name, view)]
        if name == "adder":
            views += [("adder_a", (view[0], view[1], s.adder_split, view[3])),
                      ("adder_b", (s.adder_split - 0.3, view[1], view[2], view[3]))]
        for n, (a, b, c, d) in views:
            L.append("  list(%s list(%.4f:%.4f %.4f:%.4f))" % (il_str(n), a, b, c, d))
    L.append(")")
    L.append("nzPins = list(")
    for n, d, x, y in s.pins:
        L.append("  list(%s %s %.4f:%.4f)" % (il_str(n), il_str(d), x, y))
    L.append(")")
    pos = {id(c): (x, y) for c, x, y in s.place}
    L.append("nzNotes = list(")
    for t, x, _, c in s.notes:
        L.append("  list(%s %.4f:%.4f)" % (il_str(t), x, pos[id(c)][1] + 0.1))
    L.append(")")
    L.append(open(os.path.join(HERE, "doc_schematic_body.il")).read())
    open(out, "w", newline="\n").write("\n".join(L) + "\n")


def check(insts, conn_file):
    """The drawn schematic's connectivity (dumped by SKILL) == the netlist's."""
    want = collections.defaultdict(set)
    for i in insts:
        for p, n in i["pins"].items():
            # an UNCONNECTED net (an unused QN) is drawn as a bare pin: a
            # net of its own, with one pin
            vn = vnet(n) or n.strip()
            want[vn].add((vinst(i["name"]), p))
    got = collections.defaultdict(set)
    for line in open(conn_file):
        parts = line.split()
        if parts and parts[0] == "NET":
            for t in parts[2:]:
                inst, pin = t.rsplit(".", 1)
                got[parts[1]].add((inst, pin))
    a = {frozenset(v) for v in want.values() if v}
    b = {frozenset(v) for v in got.values() if v}
    print("netlist: %d nets with pins; schematic: %d" % (len(a), len(b)))
    for t in list(a - b)[:10]:
        print("  only in netlist:", sorted(t))
    for t in list(b - a)[:10]:
        print("  only in schematic:", sorted(t))
    same = sum(1 for n, v in want.items() if got.get(n) == v)
    print("nets identical by name and pins: %d of %d" % (same, len(want)))
    ok = a == b
    print("CONNECTIVITY %s" % ("MATCH" if ok else "MISMATCH"))
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", metavar="CONN", help="compare a doc_conn.txt dump with the netlist")
    ap.add_argument("--stats", action="store_true")
    a = ap.parse_args()
    insts = parse(NETLIST)
    logic, fill, driver = classify(insts)
    if a.check:
        sys.exit(0 if check(logic, a.check) else 1)
    cnt = collections.Counter(i["sec"] for i in logic)
    print("instances: %d logic, %d fill; %s" % (len(logic), len(fill), dict(cnt)))
    if a.stats:
        for k in cnt:
            cells = [i for i in logic if i["sec"] == k]
            d = depth_in(cells, driver)
            print(k, sorted(collections.Counter(d.values()).items()),
                  dict(collections.Counter(i["cell"] for i in cells)))
        return
    s = layout(logic, fill, driver)
    emit(s, os.path.join(HERE, "doc_schematic.il"))
    # The same blocks for Innovus's pictures (neuron/TCL/report_snap.tcl).
    with open(os.path.join(HERE, "..", "neuron", "TCL", "groups.tcl"), "w", newline="\n") as f:
        f.write("# Generated by asic/virtuoso/doc_schematic.py: each cell's block,\n"
                "# as the report schematic draws it.\narray set nz_group {\n")
        for i in sorted(logic, key=lambda i: i["name"]):
            f.write("    {%s} %s\n" % (i["name"], i["sec"]))
        f.write("}\n")
    xs = [x for _, x, _ in s.place]
    ys = [y for _, _, y in s.place]
    print("wrote doc_schematic.il: %d instances, %d frames, x %.1f..%.1f, y %.1f..%.1f"
          % (len(s.place), len(s.frames), min(xs), max(xs), min(ys), max(ys)))


if __name__ == "__main__":
    main()

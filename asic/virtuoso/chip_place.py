#!/usr/bin/env python3
"""Where every instance of the chip goes in Virtuoso, from Innovus's DEF.

Runs on the server (Python 3.6, standard library). def2oa places a cell by
the bounding box of the view it binds, and neither the CORELIB layouts, the
IOLIB_3M pads (whose LEF puts the layout origin 5.4 um inside the box) nor
the neuron macro has a bounding box equal to its LEF outline - so instead of
trusting it, this computes each instance's OA origin and orientation from
the DEF placement and the LEF SIZE and ORIGIN, for place_chip.il to apply:

  DEF location (X, Y) is the lower-left of the oriented LEF box (w x h);
  the OA origin sits at (ox, oy) = LEF ORIGIN inside the unoriented box.

    N  R0    (X + ox,     Y + oy)        S  R180  (X + w - ox, Y + h - oy)
    FN MY    (X + w - ox, Y + oy)        FS MX    (X + ox,     Y + h - oy)
    W  R90   (X + h - oy, Y + ox)        E  R270  (X + oy,     Y + w - ox)

It also writes where each chip port's name goes: the centre of its pad's
PAD pin (the MET3 bond area), which the AMS LVS deck reads as PADPIN text.

    python3 chip_place.py ../chip/PNR/nz_chip.def LOG/chip_place.txt LOG/chip_labels.txt
"""
import re
import sys

LEF_DIR = "/home/usr/cad_tools/PDK/AMS410/cds/HK_C35/LEF/c35b3"
LEFS = {"CORELIB": LEF_DIR + "/CORELIB.lef", "IOLIB_3M": LEF_DIR + "/IOLIB_3M.lef",
        "NZ_NEURON": "../neuron/PNR/nz_neuron.lef"}
ORIENT = {"N": "R0", "S": "R180", "FN": "MY", "FS": "MX", "W": "R90", "E": "R270"}
# The pad's PAD pin, in its own OA coordinates (IOLIB_3M.lef: RECT 2.5 0 97.5 95).
PAD_CENTRE = (50.0, 47.5)
PORTS = {"u_pad_clk": "clk", "u_pad_rstn": "rstn", "u_pad_scl": "scl", "u_pad_sda": "sda"}
PORTS.update({"g_pixel[%d].u_pad" % i: "pixel<%d>" % i for i in range(9)})
PORTS.update({"g_fire[%d].u_pad" % i: "fire<%d>" % i for i in range(10)})


def lef_macros():
    cells = {}
    for lib, path in LEFS.items():
        text = open(path).read()
        for name, body in re.findall(r"^\s*MACRO (\S+)\s*\n(.*?)^\s*END \1", text, re.S | re.M):
            size = re.search(r"SIZE ([\d.]+) BY ([\d.]+)", body)
            origin = re.search(r"ORIGIN (-?[\d.]+) (-?[\d.]+)", body)
            cells[name] = (lib, float(size.group(1)), float(size.group(2)),
                           float(origin.group(1)) if origin else 0.0,
                           float(origin.group(2)) if origin else 0.0)
    return cells


def oa_origin(orient, x, y, w, h, ox, oy):
    return {"N": (x + ox, y + oy), "S": (x + w - ox, y + h - oy),
            "FN": (x + w - ox, y + oy), "FS": (x + ox, y + h - oy),
            "W": (x + h - oy, y + ox), "E": (x + oy, y + w - ox)}[orient]


def rotate(orient, px, py):
    return {"N": (px, py), "S": (-px, -py), "FN": (-px, py), "FS": (px, -py),
            "W": (-py, px), "E": (py, -px)}[orient]


def main():
    def_path, place_out, label_out = sys.argv[1:4]
    cells = lef_macros()
    d = open(def_path).read()
    unit = float(re.search(r"UNITS DISTANCE MICRONS (\d+)", d).group(1))
    comps = re.findall(r"-\s+(\S+)\s+(\w+)[^;]*?\+\s+(?:PLACED|FIXED)\s+"
                       r"\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\w+)", d)
    places, labels, missing = [], [], set()
    for name, cell, x, y, orient in comps:
        # DEF escapes [] with \; OpenAccess stores the hierarchy's "/" as #2f.
        name = name.replace("\\", "").replace("/", "#2f")
        if cell not in cells:
            missing.add(cell)
            continue
        lib, w, h, ox, oy = cells[cell]
        X, Y = oa_origin(orient, int(x) / unit, int(y) / unit, w, h, ox, oy)
        places.append("%s %s %s %s %.4f %.4f" % (name, lib, cell, ORIENT[orient], X, Y))
        if name in PORTS:
            dx, dy = rotate(orient, *PAD_CENTRE)
            labels.append("%s %.4f %.4f" % (PORTS[name], X + dx, Y + dy))
    if missing:
        sys.exit("cells with no LEF: %s" % " ".join(sorted(missing)))
    open(place_out, "w").write("\n".join(places) + "\n")
    open(label_out, "w").write("\n".join(labels) + "\n")
    print("%d instances placed, %d port labels" % (len(places), len(labels)))


if __name__ == "__main__":
    main()

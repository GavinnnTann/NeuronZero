"""
block_diagrams.py - the hand-laid block diagrams in fpga_cyd/README.md.

    python fpga_cyd/scripts/block_diagrams.py

writes img/block_*.svg and img/wiring.svg. Each diagram is laid out by hand
below - every box, port and wire at a coordinate - so it can show every
interconnect with its signal name and width and still read cleanly. After
an RTL change, update the matching diagram here; the generated gate-level
schematics (readme_figures.py schematics) follow the RTL by themselves.
"""

from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

IMG = Path(__file__).resolve().parents[1] / "img"

# One colour per block, as in readme_figures.py.
C = {
    "i2c": "#d64b6b", "gpio": "#8a5cd1", "pot": "#1f9e6e", "board": "#2a78d6",
    "report": "#e8890c", "glue": "#7a8590", "ext": "#3b4048",
}
INK = "#2b3036"
WIRE = "#3b4048"
SANS = "Segoe UI, Helvetica, Arial, sans-serif"
MONO = "Consolas, Menlo, monospace"


def tint(hex_colour: str, a: float) -> str:
    """hex_colour mixed with white, a = share of the colour."""
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    mix = lambda c: round(255 + (c - 255) * a)
    return f"#{mix(r):02x}{mix(g):02x}{mix(b):02x}"


class Diagram:
    def __init__(self, w: int, h: int, title: str = ""):
        self.w, self.h = w, h
        self.el: list[str] = []
        self.top: list[str] = []      # labels drawn over the wires
        if title:
            self.text(24, 34, title, size=19, weight=600)

    # --- primitives -------------------------------------------------
    def text(self, x, y, s, size=12, anchor="start", weight=400, fill=INK,
             mono=False, italic=False, halo=False, layer=None):
        style = ' font-style="italic"' if italic else ""
        h = (' stroke="#ffffff" stroke-width="4" paint-order="stroke" '
             'stroke-linejoin="round"') if halo else ""
        (layer if layer is not None else self.el).append(
            f'<text x="{x}" y="{y}" font-family="{MONO if mono else SANS}" '
            f'font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
            f'fill="{fill}"{style}{h}>{escape(s)}</text>')

    def rect(self, x, y, w, h, fill="none", stroke=INK, sw=1.2, rx=6, dash=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" '
                       f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}/>')

    def box(self, x, y, w, h, title, sub="", colour=C["glue"], left=(), right=(),
            top=(), bottom=(), pitch=None):
        """A block with a coloured header. left/right are lists of
        (port name, y offset from the box top); returns {name: (x, y)} of
        each port's outer end."""
        self.rect(x, y, w, h, fill=tint(colour, 0.10), stroke=colour, sw=1.6, rx=8)
        self.el.append(f'<path d="M{x} {y + 8} a8 8 0 0 1 8 -8 h{w - 16} a8 8 0 0 1 8 8 '
                       f'v{22 if sub else 18} h{-w} z" fill="{tint(colour, 0.85)}"/>')
        self.text(x + w / 2, y + 17, title, size=13, anchor="middle", weight=600,
                  fill="#ffffff")
        if sub:
            self.text(x + w / 2, y + 28, sub, size=9.5, anchor="middle", fill="#ffffff")
        pts = {}
        for name, dy in left:
            self.text(x + 7, y + dy + 4, name, size=11, mono=True)
            pts[name] = (x, y + dy)
        for name, dy in right:
            self.text(x + w - 7, y + dy + 4, name, size=11, anchor="end", mono=True)
            pts[name] = (x + w, y + dy)
        for name, dx in top:
            self.text(x + dx, y + 46, name, size=11, anchor="middle", mono=True)
            pts[name] = (x + dx, y)
        for name, dx in bottom:
            self.text(x + dx, y + h - 8, name, size=11, anchor="middle", mono=True)
            pts[name] = (x + dx, y + h)
        return pts

    def note(self, x, y, lines, size=11, anchor="start", fill="#4a525c", mono=False):
        for i, s in enumerate(lines):
            self.text(x, y + i * (size + 4), s, size=size, anchor=anchor, fill=fill, mono=mono)

    def wire(self, pts, label=None, at=0, side="above", width=None, arrow=True,
             start_arrow=False, colour=WIRE, dots=(), dx=0):
        """An orthogonal wire through pts. width marks a bus: a thicker line
        with a slash and its width. label goes on segment `at`."""
        bus = width is not None
        sw = 2.8 if bus else 1.3
        d = "M" + " L".join(f"{px} {py}" for px, py in pts)
        mk = ' marker-end="url(#arrow)"' if arrow else ""
        if start_arrow:
            mk += ' marker-start="url(#arrowr)"'
        self.el.append(f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{sw}" '
                       f'stroke-linejoin="round"{mk}/>')
        for px, py in dots:
            self.el.append(f'<circle cx="{px}" cy="{py}" r="3.4" fill="{colour}"/>')
        (x0, y0), (x1, y1) = pts[at], pts[at + 1]
        mx, my = (x0 + x1) / 2 + dx, (y0 + y1) / 2
        if bus and width:
            if y0 == y1:      # horizontal: slash and width
                sx = mx - 26 if label else mx
                self.top.append(f'<path d="M{sx - 5} {my + 7} L{sx + 5} {my - 7}" '
                                f'stroke="{colour}" stroke-width="1.4"/>')
                self.text(sx, my + 18, str(width), size=10, anchor="middle",
                          fill=colour, halo=True, layer=self.top)
            else:
                self.top.append(f'<path d="M{mx - 7} {my + 5} L{mx + 7} {my - 5}" '
                                f'stroke="{colour}" stroke-width="1.4"/>')
                self.text(mx + 10, my + 14, str(width), size=10, fill=colour,
                          halo=True, layer=self.top)
        if label:
            if y0 == y1:
                ty = my - 6 if side == "above" else my + 15
                self.text(mx, ty, label, size=11, anchor="middle", mono=True,
                          halo=True, layer=self.top)
            else:
                anchor = "start" if side != "left" else "end"
                tx = mx + 7 if side != "left" else mx - 7
                self.text(tx, my + 4, label, size=11, anchor=anchor, mono=True,
                          halo=True, layer=self.top)

    def pin(self, x, y, name, side="left", sub=""):
        """A package pin: a pentagon on the chip's edge, the name outside."""
        if side == "left":
            self.el.append(f'<path d="M{x - 16} {y - 8} h11 l8 8 l-8 8 h-11 z" '
                           f'fill="#ffffff" stroke="{INK}" stroke-width="1.3"/>')
            self.text(x - 22, y + 4, name, size=12, anchor="end", mono=True, weight=600)
            if sub:
                self.text(x - 22, y + 17, sub, size=9.5, anchor="end", fill="#6b737d")
        else:
            self.el.append(f'<path d="M{x} {y - 8} h11 l8 8 l-8 8 h-11 z" '
                           f'fill="#ffffff" stroke="{INK}" stroke-width="1.3"/>')
            self.text(x + 24, y + 4, name, size=12, mono=True, weight=600)
            if sub:
                self.text(x + 24, y + 17, sub, size=9.5, fill="#6b737d")

    def mux(self, x, y, h, inputs, colour=C["glue"], label="", sel_from="top"):
        """A trapezoid mux, 34 wide; returns input points, output, select."""
        w = 34
        self.el.append(f'<path d="M{x} {y} L{x + w} {y + 12} L{x + w} {y + h - 12} '
                       f'L{x} {y + h} z" fill="{tint(colour, 0.12)}" stroke="{colour}" '
                       f'stroke-width="1.6"/>')
        pts = {}
        for name, dy in inputs:
            pts[name] = (x, y + dy)
            self.text(x + 4, y + dy + 4, name, size=9.5, mono=True)
        pts["out"] = (x + w, y + h / 2)
        pts["sel"] = (x + w / 2, y + 6) if sel_from == "top" else (x + w / 2, y + h - 6)
        if label:
            self.text(x + w + 6, y + h - 2, label, size=10, fill="#4a525c", halo=True,
                      layer=self.top)
        return pts

    def save(self, name, pad=0):
        defs = (
            '<defs>'
            f'<marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
            f'fill="{WIRE}"/></marker>'
            f'<marker id="arrowr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" '
            f'markerHeight="7" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 z" '
            f'fill="{WIRE}"/></marker>'
            '</defs>')
        w = self.w + 2 * pad
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{self.h}" '
               f'viewBox="0 0 {w} {self.h}">{defs}'
               f'<rect width="100%" height="100%" fill="#ffffff"/>'
               f'<g transform="translate({pad} 0)">'
               + "".join(self.el) + "".join(self.top) + "</g></svg>")
        IMG.mkdir(exist_ok=True)
        (IMG / name).write_text(svg, encoding="utf-8")
        print(f"  fpga_cyd/img/{name}")


# =====================================================================
# cyd_neuron_top: every block and every net between them
# =====================================================================
def top_level():
    d = Diagram(1720, 1230, "cyd_neuron_top: the relay board, inside the XC7A35T")
    d.rect(150, 60, 1390, 1140, fill="#fbfcfd", stroke="#9aa3ad", sw=1.4, rx=14, dash="7 5")
    d.text(1528, 82, "FPGA fabric (12 MHz)", size=11, anchor="end", fill="#6b737d")

    # --- left-hand pins -------------------------------------------------
    d.pin(150, 250, "btn1", sub="B18, demo")
    d.pin(150, 470, "i2c_scl", sub="JA2 / G19")
    d.pin(150, 530, "i2c_sda", sub="JA1 / G17")

    # clock & reset
    rst = d.box(220, 70, 200, 100, "clock & reset", "POR 1 ms, BTN0 synchroniser",
                C["glue"], left=[("clk", 50), ("btn0", 80)], right=[("rst", 65)])
    d.pin(150, 120, "clk", sub="L17, 12 MHz osc")
    d.pin(150, 150, "btn0", sub="A18, reset")
    d.wire([(150, 120), rst["clk"]])
    d.wire([(150, 150), rst["btn0"]])
    d.wire([rst["rst"], (470, 135)], arrow=False)
    d.note(476, 131, ["clk and rst go to every", "block (not drawn)"], size=10.5)

    # --- I2C target -------------------------------------------------------
    i2c = d.box(240, 430, 210, 340, "u_i2c", "i2c_target: 0x20, 0x2C-0x2E", C["i2c"],
                left=[("scl_i", 40), ("sda_i", 100), ("sda_oe_o", 160)],
                right=[("start_o", 50), ("stop_o", 80), ("dev_o[1:0]", 110), ("wr_o", 140),
                       ("first_o", 170), ("wr_data_o[7:0]", 200), ("rd_o", 230),
                       ("rd_data_i[7:0]", 300)])
    d.wire([(150, 470), i2c["scl_i"]])
    d.wire([(150, 530), i2c["sda_i"]], dots=[(196, 530)])
    # open-drain driver: sda_oe pulls SDA low
    bx, by = 196, 590
    d.el.append(f'<path d="M{bx + 14} {by - 11} L{bx - 6} {by} L{bx + 14} {by + 11} z" '
                f'fill="#ffffff" stroke="{INK}" stroke-width="1.3"/>')
    d.wire([i2c["sda_oe_o"], (bx + 14, by)], arrow=False)
    d.wire([(bx - 6, by), (bx - 16, by), (bx - 16, 548), (bx, 548), (bx, 530)], arrow=False)
    d.note(166, 622, ["sda_oe ? 0 : Z", "(open drain)"], size=9.5)

    # --- the byte bus from the target to the four devices -----------------
    T = 520   # trunk: {start, wr, first, wr_data, rd}
    DV = 556  # trunk: dev
    for name in ("start_o", "wr_o", "first_o", "wr_data_o[7:0]", "rd_o"):
        x, y = i2c[name]
        d.wire([(x, y), (T, y)], arrow=False,
               width=8 if name == "wr_data_o[7:0]" else None)
    d.el.append(f'<rect x="{T - 3}" y="{i2c["start_o"][1] - 6}" width="6" '
                f'height="{i2c["rd_o"][1] - i2c["start_o"][1] + 12}" fill="{INK}"/>')
    d.wire([i2c["dev_o[1:0]"], (DV, i2c["dev_o[1:0]"][1])], arrow=False, width=2)

    # devices
    dev_y = [(410, "u_gpio", "mcp23017_model @ 0x20", C["gpio"], "dev==0"),
             (560, "pot[0].u_pot", "mcp4461_model @ 0x2C", C["pot"], "dev==1"),
             (710, "pot[1].u_pot", "mcp4461_model @ 0x2D", C["pot"], "dev==2"),
             (860, "pot[2].u_pot", "mcp4461_model @ 0x2E", C["pot"], "dev==3")]
    devs = []
    for y, inst, mod, col, sel in dev_y:
        if inst == "u_gpio":
            right = [("pixels[8:0]", 46), ("configured", 74), ("rd_data[7:0]", 102)]
        else:
            right = [("wipers[35:0]", 46), ("rd_data[7:0]", 102)]
        p = d.box(620, y, 210, 120, inst, mod, col,
                  left=[("start,wr,first,", 50), ("wr_data,rd", 64), ("sel", 96)],
                  right=right)
        devs.append(p)
        d.wire([(T, y + 57), (620, y + 57)], width=12)
        d.wire([(DV, y + 96), (620, y + 96)], label=sel, dx=8)
    d.wire([(T, i2c["start_o"][1] - 6), (T, 860 + 57)], arrow=False, width=0)
    d.note(470, 800, ["the byte bus, 12 wires:", "start, wr, first,", "wr_data[7:0], rd"],
           size=10.5, anchor="end")
    d.wire([(DV, i2c["dev_o[1:0]"][1]), (DV, 1116)], arrow=False, width=0,
           dots=[(DV, 410 + 96), (DV, 560 + 96), (DV, 710 + 96), (DV, 860 + 96)])
    for y in (560, 710, 860):
        d.el.append(f'<circle cx="{T}" cy="{y + 57}" r="3.4" fill="{WIRE}"/>')
    d.el.append(f'<circle cx="{T}" cy="{410 + 57}" r="3.4" fill="{WIRE}"/>')

    # read-back mux -> rd_data_i
    rm = d.mux(960, 960, 140, [("0", 26), ("1", 54), ("2", 82), ("3", 110)],
               label="rd_data mux", sel_from="bottom")
    for k, (p, lane) in enumerate(zip(devs, (880, 896, 912, 928))):
        x, y = p["rd_data[7:0]"]
        d.wire([(x, y), (lane, y), (lane, rm[str(k)][1]), rm[str(k)]], arrow=True,
               width=8 if k == 0 else None)
    d.wire([(DV, 1116), (rm["sel"][0], 1116), rm["sel"]], label="dev[1:0]",
           at=0, side="above", dx=60)
    d.wire([rm["out"], (1030, 1030), (1030, 1140), (480, 1140), (480, i2c["rd_data_i[7:0]"][1]),
            i2c["rd_data_i[7:0]"]], width=8, label="rd_data[7:0]", at=2, side="above", dx=-60)

    # --- demo control and ROM ----------------------------------------------
    dc = d.box(620, 210, 210, 110, "demo control", "BTN1 debounce 10 ms, step 0-19",
               C["glue"], left=[("btn1", 40), ("wr", 80)], right=[("demo", 40), ("step[4:0]", 80)])
    d.wire([(150, 250), dc["btn1"]])
    d.wire([(T, i2c["start_o"][1] - 6), (T, 290), dc["wr"]], label="wr: the host takes over",
           at=1, side="above", dx=-40)
    rom = d.box(900, 210, 190, 110, "demo_rom.vh", "10 programs x (match, reject)",
                C["glue"], left=[("step", 80)], right=[("pixels[8:0]", 52), ("codes[107:0]", 86)])
    d.wire([dc["step[4:0]"], rom["step"]], width=5)

    # --- host words -> the board's inputs --------------------------------------
    # pixels: the expander's pins, or the demo's
    pm = d.mux(1140, 424, 110, [("host", 32), ("demo", 82)], label="pixel mux")
    d.wire([devs[0]["pixels[8:0]"], pm["host"]], width=9, label="host_pixels", dx=-20)
    d.wire([rom["pixels[8:0]"], (1112, 262), (1112, pm["demo"][1]), pm["demo"]], width=9)
    # codes: the three pots' wipers, stacked
    jx = 960
    d.el.append(f'<rect x="{jx - 3}" y="{devs[1]["wipers[35:0]"][1] - 8}" width="6" '
                f'height="{devs[3]["wipers[35:0]"][1] - devs[1]["wipers[35:0]"][1] + 16}" '
                f'fill="{INK}"/>')
    for p, lab in zip(devs[1:], ("W1-W4", "W5-W8", "W9, BC, BM, BF")):
        d.wire([p["wipers[35:0]"], (jx - 3, p["wipers[35:0]"][1])], width=36, label=lab, dx=28)
    cm = d.mux(1140, 560, 120, [("host", 34), ("demo", 90)], label="code mux")
    d.wire([(jx + 3, 760), (1060, 760), (1060, cm["host"][1]), cm["host"]], width=108,
           label="host_codes", at=0, dx=-4)
    d.wire([rom["codes[107:0]"], (1100, 296), (1100, cm["demo"][1]), cm["demo"]], width=108)
    # select: demo
    d.wire([dc["demo"], (860, 250), (860, 180), (1157, 180), pm["sel"]], label="demo",
           at=2, side="above")
    d.wire([(1157, 180), (1290, 180), (1290, 548), (1157, 548), cm["sel"]], arrow=True,
           dots=[(1157, 180)])

    # --- the relay board ---------------------------------------------------
    bd = d.box(1330, 380, 170, 260, "u_board", "relay_board_model", C["board"],
               left=[("pixels[8:0]", 99), ("codes[107:0]", 240)],
               right=[("k10_closed", 75), ("z[12:0]", 130), ("settled", 180)])
    d.wire([pm["out"], bd["pixels[8:0]"]], width=9, label="pixels", dots=[(1300, 479)])
    d.wire([cm["out"], (1310, 620), bd["codes[107:0]"]], width=108, label="codes", dots=[(1310, 620)])

    # --- outputs ------------------------------------------------------------
    d.pin(1540, 330, "match_n", side="right", sub="JA3 / N18, low = match")
    inv_x, inv_y = 1514, 330
    d.el.append(f'<path d="M{inv_x - 14} {inv_y - 9} L{inv_x} {inv_y} L{inv_x - 14} {inv_y + 9} z" '
                f'fill="#ffffff" stroke="{INK}" stroke-width="1.3"/>'
                f'<circle cx="{inv_x + 3}" cy="{inv_y}" r="3" fill="#ffffff" stroke="{INK}" '
                f'stroke-width="1.3"/>')
    d.wire([(inv_x + 6, inv_y), (1540, inv_y)], arrow=False)
    d.wire([bd["k10_closed"], (1515, 455), (1515, 400), (1470, 400), (1470, 330), (inv_x - 14, 330)],
           dots=[(1515, 455)])

    # lamps
    lp = d.box(1330, 700, 170, 150, "lamps", "PWM, stretch, blink", C["glue"],
               left=[("start", 60), ("demo", 90), ("configured", 120)],
               right=[("rgb", 60), ("led0", 90), ("led1", 120)], top=[("k10", 140)])
    d.pin(1540, 760, "led0_r/g/b", side="right", sub="green = match, red = not")
    d.pin(1540, 790, "led0", side="right", sub="I2C traffic, 100 ms")
    d.pin(1540, 820, "led1", side="right", sub="configured / demo blink")
    d.wire([lp["rgb"], (1540, 760)], width=3)
    d.wire([lp["led0"], (1540, 790)])
    d.wire([lp["led1"], (1540, 820)])
    d.wire([(1515, 455), (1515, 680), (1470, 680), lp["k10"]], arrow=True, dots=[(1515, 680)])
    d.wire([(1290, 548), (1290, 790), lp["demo"]], dots=[(1290, 548)])
    d.wire([devs[0]["configured"], (850, 484), (850, 690), (1270, 690), (1270, 820), lp["configured"]],
           label="configured", at=3, side="left")
    d.wire([(500, i2c["start_o"][1]), (500, 395), (1250, 395), (1250, 760),
            lp["start"]], arrow=True, label="start", at=1, side="above", dx=180,
           dots=[(500, i2c["start_o"][1])])

    # status reporter
    sr = d.box(1330, 900, 170, 230, "u_report", "status_reporter + uart_tx", C["report"],
               left=[("pixels", 34), ("codes", 62), ("settled", 90), ("z[12:0]", 118),
                     ("k10", 146), ("stop", 174), ("demo", 202)],
               right=[("tx", 120)])
    d.note(1500, 1150, ["trig_frame and trig_codes are made", "in the top from these inputs"], size=9.5, anchor="end")
    d.pin(1540, 1020, "uart_rxd_out", side="right", sub="J18, 115200 8N1 to the PC")
    d.wire([sr["tx"], (1540, 1020)])
    d.wire([(1300, 479), (1300, 934), sr["pixels"]])
    d.wire([(1310, 620), (1310, 962), sr["codes"]])
    d.wire([(1515, 680), (1515, 870), (1314, 870), (1314, 1046), sr["k10"]])
    d.wire([bd["z[12:0]"], (1525, 510), (1525, 880), (1319, 880), (1319, 1018), sr["z[12:0]"]], width=13)
    d.wire([bd["settled"], (1535, 560), (1535, 890), (1324, 890), (1324, 990), sr["settled"]])
    d.wire([(1290, 790), (1290, 1102), sr["demo"]], dots=[(1290, 790)])
    d.wire([i2c["stop_o"], (494, 510), (494, 1164), (1270, 1164), (1270, 1074), sr["stop"]],
           label="stop", at=2, side="above", dx=300)

    d.save("block_top.svg")


# =====================================================================
# The bench: PC, CMOD A7 and CYD, and every wire between them
# =====================================================================
def resistor(d, x, y0, y1, name="", colour=INK):
    """A vertical resistor from y0 to y1, zigzag in the middle."""
    m = (y0 + y1) / 2
    zz = " ".join(f"L{x + (6 if i % 2 else -6)} {m - 15 + i * 5}" for i in range(1, 6))
    d.el.append(f'<path d="M{x} {y0} L{x} {m - 15} {zz} L{x} {m + 15} L{x} {y1}" '
                f'fill="none" stroke="{colour}" stroke-width="1.4"/>')
    if name:
        d.text(x + 10, m + 4, name, size=10.5)


def flag(d, x, y, name, colour, side="up"):
    """A net label: a short stub and a tag, joined by name, not by wire."""
    if side == "up":
        d.el.append(f'<path d="M{x - 22} {y - 14} h44" stroke="{colour}" stroke-width="2.2"/>')
        d.text(x, y - 20, name, size=10.5, anchor="middle", weight=600, fill=colour)
    else:
        d.el.append(f'<path d="M{x} {y - 9} v18" stroke="{colour}" stroke-width="2.2"/>')
        d.text(x + 6, y + 4, name, size=10.5, weight=600, fill=colour)


def wiring():
    d = Diagram(1480, 740, "On the bench: the CMOD A7 in place of the relay board")
    SDA, SCL, MAT, GND, V33 = "#2a78d6", "#e8890c", "#1f9e6e", "#2b3036", "#d64b6b"

    # --- the PC -------------------------------------------------------------
    d.box(30, 330, 180, 140, "PC", "", C["ext"])
    d.note(44, 372, ["Vivado: build, program,", "flash (JTAG)", "monitor.py: status lines",
                     "PlatformIO: CYD firmware"], size=11)

    # --- the CMOD A7 ----------------------------------------------------------
    bx, by, bw, bh = 290, 120, 600, 500
    d.rect(bx, by, bw, bh, fill=tint("#3f7d5a", 0.08), stroke="#3f7d5a", sw=2, rx=12)
    d.text(bx + 16, by + 26, "Digilent CMOD A7-35T", size=15, weight=600, fill="#2f5e44")
    d.rect(bx - 14, 383, 28, 34, fill="#c9ced4", stroke=INK, sw=1.2, rx=3)
    d.text(bx + 6, 488, "micro-USB", size=10, fill="#4a525c")
    osc = d.box(340, 190, 150, 64, "12 MHz osc", "", C["glue"], right=[("clk", 44)])
    ft = d.box(340, 330, 150, 140, "FT2232H", "USB to JTAG + UART", C["glue"],
               left=[("USB", 70)], right=[("A: JTAG", 60), ("B: UART", 110)])
    fp = d.box(560, 190, 200, 300, "XC7A35T", "cyd_neuron_top", C["board"],
               left=[("L17 clk", 44), ("JTAG", 200), ("J18 uart", 250), ("A18 B18", 284)],
               right=[("G17", 48), ("G19", 78), ("N18", 108), ("LEDs", 270)])
    d.box(560, 530, 200, 64, "QSPI flash", "MX25L3273F: loads at power-on", C["glue"])
    d.wire([(660, 490), (660, 530)], start_arrow=True)
    d.wire([osc["clk"], fp["L17 clk"]])
    d.wire([(bx + 14, 400), ft["USB"]])
    d.wire([ft["A: JTAG"], fp["JTAG"]], arrow=True, start_arrow=True)
    d.wire([fp["J18 uart"], ft["B: UART"]], label="115200 8N1", side="above")
    # buttons
    for lab, x in (("BTN0 reset", 360), ("BTN1 demo", 440)):
        d.rect(x, 545, 26, 26, fill="#ffffff", stroke=INK, sw=1.2, rx=13)
        d.text(x + 13, 590, lab, size=10, anchor="middle")
    d.wire([(373, 545), (373, 510), (540, 510), (540, 474), (fp["A18 B18"][0], 474)], arrow=True)
    d.wire([(453, 545), (453, 510)], arrow=False, dots=[(453, 510)])
    # LEDs
    for i, (lab, col) in enumerate((("LED0", "#3fb950"), ("LED1", "#3fb950"),
                                    ("RGB LED", "#d64b6b"))):
        cy = 430 + i * 30
        d.el.append(f'<circle cx="812" cy="{cy}" r="8" fill="{col}" stroke="{INK}" stroke-width="1"/>')
        d.text(826, cy + 4, lab, size=10)
    d.wire([fp["LEDs"], (790, 460), (790, 430), (802, 430)], arrow=False)
    d.wire([(790, 460), (802, 460)], arrow=False, dots=[(790, 460)])
    d.wire([(790, 460), (790, 490), (802, 490)], arrow=False)

    # Pmod JA, 2 x 6 on the board's edge: pins 1-6 the outer row
    jx, jy = 830, 214
    d.rect(jx - 10, jy - 14, 50, 6 * 30 + 4, fill="#1b1f24", stroke=INK, sw=1, rx=4)
    d.text(jx + 15, jy - 22, "Pmod JA", size=12, anchor="middle", weight=600)
    ja = {}
    for i in range(6):
        y = jy + i * 30
        d.el.append(f'<rect x="{jx + 18}" y="{y - 7}" width="14" height="14" fill="#d9b44a"/>'
                    f'<rect x="{jx - 4}" y="{y - 7}" width="14" height="14" fill="#7d6e44"/>')
        d.text(jx + 25, y + 4, str(i + 1), size=8.5, anchor="middle", fill="#1b1f24", weight=700)
        d.text(jx + 3, y + 3.5, str(i + 7), size=7.5, anchor="middle", fill="#e6e6e6")
        ja[i + 1] = (jx + 40, y)
    d.text(jx + 15, jy + 6 * 30 + 6, "7-12 unused", size=9.5, anchor="middle", fill="#4a525c")
    d.wire([fp["G17"], (780, 238), (780, ja[1][1]), (jx - 10, ja[1][1])], arrow=False, colour=SDA)
    d.wire([fp["G19"], (790, 268), (790, ja[2][1]), (jx - 10, ja[2][1])], arrow=False, colour=SCL)
    d.wire([fp["N18"], (800, 298), (800, ja[3][1]), (jx - 10, ja[3][1])], arrow=False, colour=MAT)
    for k, name in ((1, "SDA"), (2, "SCL"), (3, "MATCH_N"), (4, "n.c."), (5, "GND")):
        d.text(ja[k][0] + 6, ja[k][1] - 5, name, size=10, mono=True, halo=True, layer=d.top,
               fill={"SDA": SDA, "SCL": SCL, "MATCH_N": MAT, "GND": GND, "3V3": V33}.get(name, "#9aa3ad"))

    # --- the CYD ----------------------------------------------------------------
    cx0, cy0 = 1110, 140
    d.rect(cx0, cy0, 340, 440, fill=tint("#2b3036", 0.05), stroke=INK, sw=2, rx=12)
    d.text(cx0 + 170, cy0 + 26, "CYD: ESP32-2432S028R", size=15, anchor="middle", weight=600)
    d.rect(cx0 + 120, cy0 + 60, 190, 260, fill="#dfe7ef", stroke="#9aa3ad", sw=1.2, rx=4)
    d.note(cx0 + 215, cy0 + 170, ["2.8 inch touch screen:", "draw, SCAN, games;",
                                   "calibrates the pots", "through MATCH at boot"],
           size=11, anchor="middle")
    pins = {}
    for title, rows, y0 in (("CN1", [("GND", GND), ("IO22", SDA), ("IO27", SCL), ("3.3V", V33)], 250),
                            ("P3", [("GND", GND), ("IO35", MAT), ("IO22", SDA), ("IO21", "#9aa3ad")], 420)):
        d.rect(cx0 - 6, y0 - 16, 72, len(rows) * 26 + 6, fill="#f4f1e8", stroke=INK, sw=1, rx=3)
        d.text(cx0 + 30, y0 - 22, title, size=11.5, anchor="middle", weight=600)
        for i, (n, col) in enumerate(rows):
            y = y0 + i * 26
            d.el.append(f'<rect x="{cx0 - 4}" y="{y - 6}" width="12" height="12" fill="{col}"/>')
            d.text(cx0 + 14, y + 4, n, size=11, mono=True)
            pins[(title, n)] = (cx0 - 4, y)

    # --- the cable: SDA, SCL, MATCH_N, GND ------------------------------------------
    d.wire([ja[1], (1010, ja[1][1]), (1010, pins[("CN1", "IO22")][1]), pins[("CN1", "IO22")]],
           colour=SDA, start_arrow=True, dots=[(1010, ja[1][1])])
    d.wire([ja[2], (1040, ja[2][1]), (1040, pins[("CN1", "IO27")][1]), pins[("CN1", "IO27")]],
           colour=SCL, start_arrow=False, dots=[(1040, ja[2][1])])
    d.wire([pins[("P3", "IO35")], (980, pins[("P3", "IO35")][1]), (980, ja[3][1]), ja[3]],
           colour=MAT, label="low = match", at=1, side="right")
    d.wire([ja[5], (950, ja[5][1]), (950, pins[("P3", "GND")][1]), pins[("P3", "GND")]],
           colour=GND, arrow=False)
    d.text(992, 400, "connect GND first", size=11, mono=True)
    # 4.7 kOhm pull-ups to JA6's 3.3 V, joined by net label
    resistor(d, 1010, 150, ja[1][1], colour=SDA)
    resistor(d, 1040, 150, ja[2][1], colour=SCL)
    d.el.append(f'<path d="M1010 150 H1040" stroke="{V33}" stroke-width="1.6"/>')
    flag(d, 1025, 164, "3V3 (JA6)", V33)
    d.text(1056, 196, "4.7 kOhm x 2", size=10.5, weight=600)
    d.text(1056, 210, "fitted at JA6", size=10, fill="#6b737d")
    d.wire([ja[6], (900, ja[6][1])], arrow=False, colour=V33)
    flag(d, 900, ja[6][1], "3V3", V33, side="right")

    # --- the USB cables -----------------------------------------------------------
    d.wire([(210, 400), (bx - 14, 400)], start_arrow=True)
    d.note(30, 312, ["USB to the CMOD: 5 V, JTAG, UART"], size=11)
    d.wire([(cx0 + 340, 540), (1470, 540), (1470, 690), (120, 690), (120, 470)],
           label="USB: the CYD's own 5 V, firmware upload, serial log", at=2, side="above")

    d.note(1110, 610, ["Left open: CN1 3.3V (never tie two 3.3 V regulators),",
                       "P3 IO21 (the backlight) and JA4.",
                       "P3 IO22 is the same net as CN1 IO22."], size=10.5)
    d.save("wiring.svg")


# =====================================================================
# relay_board_model: nineteen relays, the node, the comparator
# =====================================================================
def comparator(d, x, y, plus, colour=INK):
    """A comparator triangle, 50 wide, apex at (x + 50, y)."""
    d.el.append(f'<path d="M{x} {y - 30} L{x + 50} {y} L{x} {y + 30} z" fill="#ffffff" '
                f'stroke="{colour}" stroke-width="1.6"/>')
    d.text(x + 6, y - 11, "+", size=13, weight=700)
    d.text(x + 6, y + 20, "-", size=14, weight=700)
    d.text(x + 18, y - 34, plus, size=10, fill="#4a525c")
    return {"+": (x, y - 15), "-": (x, y + 15), "out": (x + 50, y)}


def board_model():
    d = Diagram(1760, 910, "relay_board_model: nineteen relays, the summing node and the comparator")
    B = C["board"]
    d.pin(200, 150, "pixels[8:0]", sub="P8..P0, from the pixel mux")
    d.pin(200, 800, "codes[107:0]", sub="{BF, BM, BC, W9..W1}")
    d.box(250, 54, 230, 56, "1 us tick", "clk / 12: the tick of every relay timer", C["glue"])

    # the pixel ripper
    d.el.append(f'<rect x="236" y="140" width="6" height="400" fill="{INK}"/>')
    d.wire([(200, 150), (236, 150)], width=9, arrow=False)

    KI, K, G, CB, KD = 290, 560, 860, 820, 790     # columns: KI, K, weight, codes bus, k_closed tap
    rows = [(0, 210), (1, 330), (8, 500)]
    gates = []
    for i, y in rows:
        r = y + 8
        d.wire([(242, r), (KI, r)], label=f"P{i}")
        d.box(KI, y - 38, 170, 76, f"KI{i + 1}", "on 4.09 ms, off 4.53 ms", B,
              left=[("drive", 46)], right=[("closed", 46)])
        d.box(K, y - 38, 170, 76, f"K{i + 1}", "on 4.00 ms, off 4.57 ms", B,
              left=[("drive", 46)], right=[("closed", 46)])
        d.wire([(KI + 170, r), (K, r)], label=f"ki_closed[{i}]", side="below")
        g = d.box(G, y - 30, 150, 66, f"W{i + 1} - 128", "", C["pot"],
                  left=[("W", 16), ("K closed?", 38)])
        d.wire([(K + 170, r), (G, r)], label=f"k_closed[{i}]", side="below", dots=[(KD, r)], dx=-14)
        d.wire([(CB, y - 14), (G, y - 14)], width=9, dots=[(CB, y - 14)])
        gates.append((g, y))
        for bx in (KI + 85, K + 85):
            d.wire([(bx, y + 38), (bx, y + 50)], arrow=False)
            d.text(bx + 5, y + 54, "busy", size=9.5, mono=True, fill="#6b737d")
    d.note(KI, 430, ["...  channels 3-8 the same: Pi -> KI(i+1) -> K(i+1) -> W(i+1)"], size=12)

    # the codes bus; k_closed gathered for the real-pot path
    d.wire([(200, 800), (CB, 800), (CB, 180)], width=108, arrow=False, dots=[(CB, 800)])
    d.wire([(KD, 218), (KD, 870), (1180, 870), (1180, 760)], arrow=True, width=9,
           label="k_closed[8:0]", at=1, side="above", dx=-60, dots=[(KD, 338), (KD, 508)])

    # bias: always connected
    bias = d.box(G, 590, 150, 92, "bias", "8 BC + 2 BM + BF - 11 x 128", C["pot"],
                 left=[("BC, BM, BF", 60)])
    d.wire([(CB, 650), bias["BC, BM, BF"]], width=27, dots=[(CB, 650)])

    # the summing node
    sx, sy = 1110, 380
    d.el.append(f'<circle cx="{sx}" cy="{sy}" r="30" fill="#ffffff" stroke="{INK}" stroke-width="1.6"/>'
                f'<text x="{sx}" y="{sy + 9}" font-family="{SANS}" font-size="28" text-anchor="middle" '
                f'fill="{INK}">&#931;</text>')
    for k, (g, y) in enumerate(gates):
        yy = sy - 14 + k * 8
        d.wire([(G + 150, y), (1040, y), (1040, yy), (sx - 29, yy)])
    d.wire([(G + 150, 636), (1056, 636), (1056, sy + 20), (sx - 25, sy + 20)])
    d.note(sx, sy + 56, ["ideal node:", "z = the closed weights", "+ the bias"], size=10.5,
           anchor="middle")
    d.pin(1640, 250, "z[12:0]", side="right", sub="to the status reporter")
    d.wire([(sx + 30, sy), (1200, sy), (1200, 250), (1640, 250)], width=13,
           label="z (steps)", at=2, dots=[(1200, sy)])
    ideal = comparator(d, 1280, 340, "z > 0")
    d.wire([(1200, 325), ideal["+"]], arrow=True)
    d.wire([(1200, sy), (1200, 325)], arrow=False)
    d.text(1262, 360, "0", size=11, mono=True, anchor="end")
    d.wire([(1266, 355), ideal["-"]], arrow=False)
    d.text(1290, 400, "ideal pots", size=10, fill="#4a525c")

    # the real pots
    rp = d.box(1140, 520, 270, 240, "real pots (POT_ERRORS = 1)", "the MCP4461's end errors",
               C["pot"], left=[("codes", 50), ("k_closed", 220)],
               right=[("sum16", 90), ("offset16", 190)])
    d.note(1152, 610, ["each channel, in 1/16 LSB:", "16c + Z + (F - Z) c / 256",
                       "Z, F from pot_errors.vh", "", "offset16 = VOS16 x",
                       "(closed channels + 11)"], size=10.5)
    d.wire([(CB, 800), (1110, 800), (1110, 570), rp["codes"]], width=108)
    real = comparator(d, 1450, 625, "sum16 > offset16")
    d.wire([rp["sum16"], real["+"]])
    d.wire([rp["offset16"], (1430, 710), (1430, 640), real["-"]])

    # POT_ERRORS picks the comparator; K10 follows it
    mx = d.mux(1540, 390, 120, [("0", 30), ("1", 90)], label="POT_ERRORS")
    d.wire([ideal["out"], (1500, 340), (1500, 420), mx["0"]])
    d.wire([real["out"], (1515, 625), (1515, 480), mx["1"]])
    k10 = d.box(1450, 770, 170, 76, "K10", "on 4.09 ms, off 4.53 ms", B,
                left=[("drive", 46)], right=[("closed", 46)])
    d.wire([mx["out"], (1600, 450), (1600, 740), (1430, 740), (1430, 816), k10["drive"]],
           label="comparator", at=1, side="right")
    d.pin(1650, 816, "k10_closed", side="right", sub="MATCH, lamp")
    d.wire([k10["closed"], (1650, 816)])
    d.wire([(1535, 846), (1535, 858)], arrow=False)
    d.text(1540, 870, "busy", size=9.5, mono=True, fill="#6b737d")

    # settled
    d.box(1290, 54, 250, 56, "settled", "no relay busy: NOR of the 19 busy flags", C["glue"])
    d.pin(1640, 82, "settled", side="right", sub="to the status reporter")
    d.wire([(1540, 82), (1640, 82)])
    d.save("block_board.svg")


# =====================================================================
# i2c_target: the bus side of all four devices
# =====================================================================
def i2c_target():
    d = Diagram(1560, 560, "i2c_target: one I2C target answering at four addresses")
    R = C["i2c"]
    d.pin(110, 170, "scl_i", sub="i2c_scl pin")
    d.pin(110, 250, "sda_i", sub="i2c_sda pin")

    sy = d.box(150, 120, 180, 170, "synchronise + filter", "3 flops, then 3 samples agree",
               C["glue"], left=[("scl_i", 50), ("sda_i", 130)], right=[("scl", 50), ("sda", 130)])
    d.wire([(110, 170), sy["scl_i"]])
    d.wire([(110, 250), (150, 250)])
    ed = d.box(400, 120, 200, 170, "edges", "scl_q, sda_q: last sample",
               C["glue"], left=[("scl", 50), ("sda", 130)],
               right=[("scl_rise", 56), ("scl_fall", 84), ("START", 112), ("STOP", 140)])
    d.wire([(330, 170), (400, 170)])
    d.wire([(330, 250), (400, 250)])
    d.note(160, 318, ["rejects glitches under 250 ns;", "a 400 kHz bit is 30 samples"], size=10.5)
    d.note(410, 318, ["START: SDA falls while SCL is high", "STOP:  SDA rises while SCL is high"],
           size=10.5)

    fsm = d.box(680, 90, 400, 420, "protocol state machine", "IDLE ADDR AACK WRITE WACK READ RACK WAIT",
                R, left=[("scl_rise", 86), ("scl_fall", 114), ("START", 142), ("STOP", 170),
                         ("sda", 230), ("rd_data_i[7:0]", 440 - 90)],
                right=[("sda_oe_o", 60), ("start_o", 100), ("stop_o", 130), ("dev_o[1:0]", 170),
                       ("wr_o", 210), ("first_o", 240), ("wr_data_o[7:0]", 270), ("rd_o", 310)])
    for name in ("scl_rise", "scl_fall", "START", "STOP"):
        x, y = ed[name]
        d.wire([(x, y), (640, y), (640, fsm[name][1]), fsm[name]])
    d.wire([(370, 250), (370, 380), (620, 380), (620, fsm["sda"][1]), fsm["sda"]], dots=[(370, 250)])
    # registers inside the state machine
    for k, (name, sub) in enumerate((("shreg[7:0]", "shifts SDA in on scl_rise, out on scl_fall"),
                                     ("bit_cnt[3:0]", "bits of the byte, 0-8"),
                                     ("rw, first_byte", "read or write; first byte yet?"),
                                     ("address match", "shreg[6:0] = 0x20 / 0x2C / 0x2D / 0x2E ?"))):
        y = 290 + k * 52
        d.rect(785, y, 182, 42, fill="#ffffff", stroke=tint(R, 0.6), sw=1.2, rx=5)
        d.text(794, y + 17, name, size=11.5, mono=True, weight=600)
        d.text(794, y + 33, sub, size=9, fill="#4a525c")
    d.pin(1420, 150, "sda_oe_o", side="right", sub="1 pulls SDA low (open drain)")
    d.wire([fsm["sda_oe_o"], (1420, 150)])
    outs = [("start_o", "START or repeated START"), ("stop_o", "STOP"),
            ("dev_o[1:0]", "which address: 0 = 0x20 ... 3 = 0x2E"),
            ("wr_o", "pulse: a byte from the host"), ("first_o", "with wr_o: the first after the address"),
            ("wr_data_o[7:0]", "that byte"), ("rd_o", "pulse: the device's byte was taken")]
    for name, sub in outs:
        x, y = fsm[name]
        w = {"dev_o[1:0]": 2, "wr_data_o[7:0]": 8}.get(name)
        d.wire([(x, y), (1180, y)], width=w)
        d.text(1188, y + 4, sub, size=10.5, fill="#4a525c")
    d.note(1188, 70 + 20, ["to the device models,", "through the top level"], size=10.5)
    d.pin(110, 440, "rd_data_i[7:0]", sub="the addressed device's byte")
    d.wire([(110, 440), fsm["rd_data_i[7:0]"]], width=8)
    d.save("block_i2c.svg", pad=70)


def i2c_fsm():
    """The state machine as a state diagram."""
    import math
    d = Diagram(1280, 560, "i2c_target's state machine")
    R = C["i2c"]
    st = {"IDLE": (110, 270), "ADDR": (330, 270), "AACK": (560, 270), "WRITE": (800, 150),
          "WACK": (1080, 150), "READ": (800, 400), "RACK": (1080, 400), "WAIT": (560, 470)}
    sub = {"IDLE": "wait for START", "ADDR": "shift in address", "AACK": "ACK the address",
           "WRITE": "shift in a byte", "WACK": "ACK the byte", "READ": "shift out a byte",
           "RACK": "host ACK / NACK", "WAIT": "not us: wait"}
    r = 46
    for name, (x, y) in st.items():
        d.el.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{tint(R, 0.12)}" stroke="{R}" '
                    f'stroke-width="1.8"/>')
        d.text(x, y + 2, name, size=13, anchor="middle", weight=700, mono=True)
        d.text(x, y + 18, sub[name], size=9, anchor="middle", fill="#4a525c")

    def arc(a, b, label, bend=0.0, lx=0, ly=0):
        (x0, y0), (x1, y1) = st[a], st[b]
        dx, dy = x1 - x0, y1 - y0
        L = math.hypot(dx, dy)
        ux, uy = dx / L, dy / L
        mx, my = (x0 + x1) / 2 - uy * bend * L, (y0 + y1) / 2 + ux * bend * L
        # start and end on the circles, aimed at the control point
        def edge(cx, cy, tx, ty):
            vx, vy = tx - cx, ty - cy
            n = math.hypot(vx, vy)
            return cx + vx / n * (r + 2), cy + vy / n * (r + 2)
        sx, sy = edge(x0, y0, mx, my)
        ex, ey = edge(x1, y1, mx, my)
        d.el.append(f'<path d="M{sx:.1f} {sy:.1f} Q{mx:.1f} {my:.1f} {ex:.1f} {ey:.1f}" fill="none" '
                    f'stroke="{WIRE}" stroke-width="1.4" marker-end="url(#arrow)"/>')
        tx, ty = (sx + 2 * mx + ex) / 4 + lx, (sy + 2 * my + ey) / 4 + ly
        for k, line in enumerate(label.split("\n")):
            d.text(tx, ty + k * 13, line, size=10.5, anchor="middle", mono=True, halo=True,
                   layer=d.top)

    arc("IDLE", "ADDR", "START", lx=0, ly=-8)
    arc("ADDR", "AACK", "8th bit:\naddress hit", ly=-24)
    arc("ADDR", "WAIT", "address miss", bend=0.25, lx=-50, ly=10)
    arc("AACK", "WRITE", "R/W = 0", ly=-8, lx=-20)
    arc("AACK", "READ", "R/W = 1", ly=8, lx=-20)
    arc("WRITE", "WACK", "8th bit: wr_o", bend=-0.25, ly=-6)
    arc("WACK", "WRITE", "ACK sent", bend=-0.25, ly=16)
    arc("READ", "RACK", "8th bit sent", bend=-0.25, ly=-6)
    arc("RACK", "READ", "host ACK:\nnext byte, rd_o", bend=-0.25, ly=-34)
    arc("RACK", "WAIT", "host NACK", bend=-0.22, ly=14)
    arc("WAIT", "IDLE", "STOP", bend=-0.3, ly=14)
    d.note(24, 500, ["From any state: START goes to ADDR (a repeated START too), STOP goes to IDLE.",
                     "AACK and WACK pull SDA low from the 8th falling SCL edge to the 9th."],
           size=11.5)
    d.save("fsm_i2c.svg")


# =====================================================================
# status_reporter: events to text lines on the UART
# =====================================================================
def reporter():
    d = Diagram(1660, 600, "status_reporter: one text line per event, out of the USB-UART")
    O = C["report"]
    ins = [("settled", 130), ("pixels[8:0]", 160), ("k10_closed", 190), ("z[12:0]", 220),
           ("codes[107:0]", 280), ("stop", 310), ("demo", 340)]
    for name, _ in ins:
        pass
    tr = d.box(190, 90, 230, 280, "triggers", "in cyd_neuron_top", C["glue"],
               left=[(n, y - 90) for n, y in ins],
               right=[("trig_frame", 70), ("pixels z k10", 110), ("trig_codes", 210), ("codes", 245)])
    for name, y in ins:
        d.pin(150, y, name)
        d.wire([(150, y), (190, y)], width={"pixels[8:0]": 9, "z[12:0]": 13, "codes[107:0]": 108}.get(name))
    d.note(200, 400, ["trig_frame: settled, and the pixels or", "the verdict changed (or the first frame)",
                      "trig_codes: the codes changed, after", "a STOP or in the demo"], size=10.5)

    pend = d.box(500, 90, 230, 280, "pending + newest", "a burst keeps only the latest", O,
                 left=[("trig_frame", 70), ("pixels z k10", 110), ("trig_codes", 210), ("codes", 245)],
                 right=[("pend_f", 70), ("pend_w", 110), ("f_pix f_z f_m", 210), ("w_codes", 245)])
    d.wire([tr["trig_frame"], pend["trig_frame"]])
    d.wire([tr["pixels z k10"], pend["pixels z k10"]], width=23)
    d.wire([tr["trig_codes"], pend["trig_codes"]])
    d.wire([tr["codes"], pend["codes"]], width=108)

    seq = d.box(810, 90, 220, 190, "line sequencer", "W line first if both are pending", O,
                left=[("pend_f", 70), ("pend_w", 110)],
                right=[("kind_w", 60), ("idx[5:0]", 100), ("start", 140), ("done", 170)])
    d.wire([pend["pend_f"], seq["pend_f"]])
    d.wire([pend["pend_w"], seq["pend_w"]])
    snap = d.box(810, 320, 220, 120, "snapshot", "the line being sent reads only this", O,
                 left=[("f_*", 40), ("w_codes", 80)], right=[("s_*", 60)])
    d.wire([pend["f_pix f_z f_m"], (790, 300), (790, 360), snap["f_*"]])
    d.wire([pend["w_codes"], (770, 335), (770, 400), snap["w_codes"]], width=108)

    ch = d.box(1100, 90, 230, 350, "character", "the character at idx", O,
               left=[("kind_w", 60), ("idx", 100), ("s_*", 290)], right=[("ch[7:0]", 140)])
    d.wire([seq["kind_w"], ch["kind_w"]])
    d.wire([seq["idx[5:0]"], ch["idx"]], width=6)
    d.wire([snap["s_*"], ch["s_*"]], width=None)
    d.note(1112, 250, ["F line: 25 characters,", "|z| as 4 decimal digits", "(/1000, /100, /10, %10)",
                       "W line: 52 characters,", "twelve 3-digit hex codes"], size=10.5)
    ux = d.box(1410, 90, 150, 170, "uart_tx", "115200 8N1", C["glue"],
               left=[("start", 60), ("data[7:0]", 140)], right=[("tx", 60)], bottom=[("done", 75)])
    d.wire([ch["ch[7:0]"], ux["data[7:0]"]], width=8)
    d.wire([seq["start"], (1060, 230), (1060, 64), (1385, 64), (1385, 150), ux["start"]])
    d.pin(1600, 150, "tx", side="right", sub="uart_rxd_out, J18")
    d.wire([ux["tx"], (1600, 150)])
    # done: by net label
    d.wire([ux["done"], (1485, 290)], arrow=False)
    d.text(1492, 294, "done", size=10.5, mono=True, weight=600, fill=O)
    d.wire([(1052, 260), seq["done"]], arrow=True)
    d.text(1056, 264, "done", size=10.5, mono=True, weight=600, fill=O)

    d.note(500, 520, ["F=010010010 Z=+0055 M=1                            a frame settled: pixels P0 first, the node, the verdict",
                      "W=060 0B0 0B0 0F0 020 0F0 0E0 0B0 080 057 080 080    the twelve wiper codes in hex, W1-W9, BC, BM, BF"],
           size=11.5, fill=INK, mono=True)
    d.save("block_report.svg", pad=40)


if __name__ == "__main__":
    top_level()
    wiring()
    board_model()
    i2c_target()
    i2c_fsm()
    reporter()

"""
digipot_schematic.py
====================

The reprogrammable relay neuron drawn for a person to read and redraw: six
sheets, one per block, with every chip's real pin numbers.

The LTspice schematic in ``circuit/digipot/digipot.asc`` is drawn for the
simulator. It models each sink driver as switches and each pot as its two
halves, so it is not the board. These sheets are the board: one symbol per
part on the BOM, and a relay drawn the way Altium splits one, as a coil and
a contact per pole, each carrying its pin numbers.

Connectivity is by wire within a block and by **net label** between blocks.
A label with the same name on two sheets is one net. In Altium, set
Project Options > Options > Net Identifier Scope to *Global* so that holds.

Nothing here is drawn by hand from the netlist. Every pin a sheet places is
recorded with the point it lands on, and every wire and label with theirs.
:func:`check_sheets` rebuilds the nets from that geometry - joined points,
wires and labels - and compares them pin for pin with
:class:`digipot_export.DigipotCircuit`. The export refuses to write unless
every connected pin of every part is drawn exactly once, on the right net,
and no two labels are shorted together.

Pin numbers come from the datasheets, not from the package convention:

* G6S-2 (bottom view, p.5): coil 1 (+) and 12 (-); pole 1 COM 4, NO 5,
  NC 3; pole 2 COM 9, NO 8, NC 10. The coil is polarised.
* MCP4461 TSSOP-20 (Table 3-1). MCP23017 SPDIP-28 (Table 2-1).
* TBD62083APG DIP-18 (pin explanations, p.2).
* LT1716 S5 (pin configuration, p.2).
* LTC6078 MS8: the standard dual op-amp order. Not checked against the
  datasheet - confirm it on yours.

Usage::

    python src/digipot_schematic.py        # circuit/digipot/schematic/
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib
import schemdraw
import schemdraw.elements as elm
from matplotlib.backends.backend_pdf import PdfPages

from digipot_export import (BUFFER, COMPARATOR, POT, DigipotCircuit,
                            check_circuit)
from circuit_export import DRIVER
from model import N_INPUTS, PIXEL_NAMES, RELAY_NAMES

schemdraw.use("matplotlib")
# Re-exports should only change when the drawing does: fixed SVG ids, no dates.
matplotlib.rcParams["svg.hashsalt"] = "neuronzero"

OUT = Path("circuit/digipot/schematic")

# --------------------------------------------------------------------------
# Pinouts, from the datasheets (see the module docstring)
# --------------------------------------------------------------------------

RELAY_PINS = {"COIL+": "1", "COIL-": "12",
              "P1_COM": "4", "P1_NO": "5", "P1_NC": "3",
              "P2_COM": "9", "P2_NO": "8", "P2_NC": "10"}

PINOUTS: dict[str, dict[str, str]] = {
    DRIVER: {**{f"I{k}": str(k) for k in range(1, 9)},
             "GND": "9", "COMMON": "10",
             **{f"O{k}": str(19 - k) for k in range(1, 9)}},
    "MCP23017": {**{f"GPB{k}": str(1 + k) for k in range(8)},
                 "VDD": "9", "VSS": "10", "SCL": "12", "SDA": "13",
                 "A0": "15", "A1": "16", "A2": "17", "RESET": "18",
                 "INTB": "19", "INTA": "20",
                 **{f"GPA{k}": str(21 + k) for k in range(8)}},
    POT: {"P3A": "1", "P3W": "2", "P3B": "3", "A0": "4", "SCL": "5",
          "SDA": "6", "VSS": "7", "P1B": "8", "P1W": "9", "P1A": "10",
          "P0A": "11", "P0W": "12", "P0B": "13", "WP": "14", "RESET": "15",
          "A1": "16", "VDD": "17", "P2B": "18", "P2W": "19", "P2A": "20"},
    BUFFER: {"OUTA": "1", "-INA": "2", "+INA": "3", "V-": "4",
             "+INB": "5", "-INB": "6", "OUTB": "7", "V+": "8"},
    COMPARATOR: {"OUT": "1", "V-": "2", "+IN": "3", "-IN": "4", "V+": "5"},
}

#: The analog rail and its ground: the pots, reference, buffer and
#: comparator. AGND meets GND only at NT1 (sheet 6), so it keeps its name.
ANALOG = {"AVCC", "AGND"}
POWER = {"VCC", "GND", "3V3"} | ANALOG

#: Label colours: signal nets blue, supply rails red.
NET, RAIL, GREY = "#0b5394", "#b00000", "#555555"
#: The analog rail, in its own colour so it is never wired to VCC by eye.
ANALOG_COLOR = "#7b2fa6"

#: Pin pitch on every IC and connector, in drawing units.
PITCH = 0.8

#: Drawing scale: at this size the 7-8 pt labels sit clear of the parts.
INCHES_PER_UNIT = 0.42

# --------------------------------------------------------------------------
# A sheet that remembers what it drew
# --------------------------------------------------------------------------

Point = tuple[float, float]


def _pt(p) -> Point:
    return (round(float(p[0]), 3), round(float(p[1]), 3))


@dataclass
class Sheet:
    """One drawing, plus the geometry :func:`check_sheets` nets up."""

    number: int
    name: str
    title: str
    d: schemdraw.Drawing = field(init=False)
    pins: dict[tuple[str, str], Point] = field(default_factory=dict)
    labels: list[tuple[Point, str]] = field(default_factory=list)
    wires: list[tuple[Point, Point]] = field(default_factory=list)
    no_connects: set[tuple[str, str]] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.d = schemdraw.Drawing(show=False)
        self.d.config(fontsize=8, unit=2.5, lw=1.0)

    # -- recording ---------------------------------------------------------

    def pin(self, ref: str, pin: str, at) -> Point:
        key = (ref, pin)
        if key in self.pins:
            raise ValueError(f"{ref}.{pin} drawn twice on sheet {self.number}")
        self.pins[key] = _pt(at)
        return self.pins[key]

    def wire(self, *points) -> None:
        """A wire through *points*, in order; corners join, nothing else."""
        pts = [_pt(p) for p in points]
        for a, b in zip(pts, pts[1:]):
            if a != b:
                self.d.add(elm.Line().at(a).to(b))
                self.wires.append((a, b))

    def dot(self, at) -> None:
        self.d.add(elm.Dot(radius=0.08).at(_pt(at)))

    def text(self, at, s: str, **kw) -> None:
        kw.setdefault("fontsize", 8)
        self.d.add(elm.Label().at(_pt(at)).label(s, **kw))

    # -- net ends ----------------------------------------------------------

    def net(self, at, net: str, side: str = "right", stub: float = 0.6) -> None:
        """End a pin on a net: a short stub, then a power symbol or label."""
        p = _pt(at)
        dx, dy = {"right": (stub, 0), "left": (-stub, 0),
                  "up": (0, stub), "down": (0, -stub)}[side]
        end = _pt((p[0] + dx, p[1] + dy))
        self.wire(p, end)
        self.labels.append((end, net))
        vertical = side in ("up", "down")
        if net == "GND" and vertical:
            self.d.add(elm.Ground(lead=False).at(end))
        elif net == "AGND" and vertical:
            # The signal-ground triangle, named and purple: AGND is not GND
            # until NT1, so it must not look like the power ground's bars.
            self.d.add(elm.GroundSignal(lead=False).at(end)
                       .color(ANALOG_COLOR))
            self.d.add(elm.Label().at((end[0] + 0.45, end[1] - 0.2))
                       .label("AGND", fontsize=7, color=ANALOG_COLOR,
                              halign="left", valign="center"))
        elif net in POWER and vertical:
            color = ANALOG_COLOR if net in ANALOG else RAIL
            self.d.add(elm.Vdd(lead=False).at(end).label(net, fontsize=8,
                                                         color=color))
        else:
            loc = {"right": dict(halign="left", valign="center"),
                   "left": dict(halign="right", valign="center"),
                   "up": dict(halign="center", valign="bottom"),
                   "down": dict(halign="center", valign="top")}[side]
            off = {"right": (0.1, 0), "left": (-0.1, 0),
                   "up": (0, 0.1), "down": (0, -0.1)}[side]
            color = (ANALOG_COLOR if net in ANALOG else
                     RAIL if net in POWER - {"GND"} else
                     "black" if net == "GND" else NET)
            self.d.add(elm.Label().at((end[0] + off[0], end[1] + off[1]))
                       .label(net, fontsize=8, color=color, **loc))

    def tag(self, at, net: str, offset=(0.15, 0.12)) -> None:
        """Name a net at a point on an existing wire, Altium-style."""
        p = _pt(at)
        self.labels.append((p, net))
        self.d.add(elm.Label().at((p[0] + offset[0], p[1] + offset[1]))
                   .label(net, fontsize=7, color=NET,
                          halign="left", valign="bottom"))

    def nc(self, ref: str, pin: str, at, side: str) -> None:
        """A pin left open: a short stub ending in an X."""
        p = _pt(at)
        dx = {"right": 0.35, "left": -0.35}.get(side, 0)
        dy = {"up": 0.35, "down": -0.35}.get(side, 0)
        self.d.add(elm.Line().at(p).to((p[0] + dx, p[1] + dy)))
        self.d.add(elm.Label().at((p[0] + dx, p[1] + dy))
                   .label("×", fontsize=11, halign="center", valign="center"))
        self.no_connects.add((ref, pin))

    # -- parts -------------------------------------------------------------

    def ic(self, ref: str, value: str, at, left: list[str], right: list[str],
           numbers: dict[str, str] | None, nets: dict[str, str],
           width: float = 3.2, sides: dict[str, str] | None = None) -> elm.Ic:
        """A box with named, numbered pins, each ended on its net."""
        pins = []
        # schemdraw stacks a side's pins bottom-up; the lists read top-down.
        for side, names in (("left", left[::-1]), ("right", right[::-1])):
            for name in names:
                pins.append(elm.IcPin(name=name, side=side,
                                      pin=(numbers or {}).get(name, ""),
                                      anchorname=f"p_{name}"))
        n = max(len(left), len(right))
        box = elm.Ic(pins=pins, pinspacing=PITCH, edgepadH=0.4, edgepadW=0.4,
                     leadlen=0.5, size=(width, PITCH * n + 0.4),
                     lsize=7, plblsize=6).at(_pt(at)).anchor("p_" + left[0]
                                                            if left else "center")
        self.d.add(box.label(f"{ref}\n{value}", loc="top", fontsize=8))
        for side, names in (("left", left), ("right", right)):
            for name in names:
                p = box.absanchors[f"p_{name}"]
                net = nets.get(name, "NC")
                where = (sides or {}).get(name, side)
                if net == "NC":
                    self.nc(ref, name, p, where)
                else:
                    self.pin(ref, name, p)
                    if net != "-":          # "-": the caller wires this pin
                        self.net(p, net, where)
        return box

    def two(self, el: elm.Element, ref: str, pins: tuple[str, str], start,
            direction: str, text: str, length: float = 2.0,
            text_loc: str = "top") -> elm.Element:
        """A two-terminal part from *start*: pins[0] at its start.

        A diode symbol's start is its anode, so a diode must name "A" first:
        the net check cannot see a symbol drawn backwards."""
        if isinstance(el, elm.Diode) and pins[0] != "A":
            raise ValueError(f"{ref}: draw diodes anode first")
        e = el.at(_pt(start))
        e = getattr(e, direction)(length)
        self.d.add(e.label(text, loc=text_loc, fontsize=7))
        self.pin(ref, pins[0], e.absanchors["start"])
        self.pin(ref, pins[1], e.absanchors["end"])
        return e

    def coil(self, ref: str, start, length: float = 2.5,
             text_loc: str = "bottom", caption: str = "coil") -> elm.Element:
        """A relay coil, drawn downward: the IEC rectangle, COIL+ on top.

        Pin numbers carry the relay's name: two coils stacked in a column
        are two relays, and a bare "1" reads as one pin shared by both."""
        n = RELAY_PINS
        e = self.two(elm.ResistorIEC(), ref, ("COIL+", "COIL-"), start,
                     "down", f"{ref}\n{caption}", length, text_loc=text_loc)
        top, bottom = e.absanchors["start"], e.absanchors["end"]
        self.text((top[0] + 0.12, top[1] - 0.3), f"{ref}.{n['COIL+']} (+)",
                  fontsize=6, halign="left", valign="top", color=GREY)
        self.text((bottom[0] + 0.12, bottom[1] + 0.3),
                  f"{ref}.{n['COIL-']} (−)", fontsize=6, halign="left",
                  valign="bottom", color=GREY)
        return e

    def outline(self, x0: float, y0: float, x1: float, y1: float,
                text: str) -> None:
        """A dashed box round the symbols of one physical part. Drawing
        only: it is not a wire, so the net check never sees it."""
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        for a, b in zip(corners, corners[1:]):
            self.d.add(elm.Line().at(a).to(b).linestyle("--")
                       .color("#999999"))
        self.text((x0 + 0.15, y0 + 0.15), text, fontsize=7,
                  halign="left", valign="bottom", color="#666666")

    def contact(self, ref: str, pole: int, com):
        """One changeover pole, COM at *com*, drawn at rest (COM-NC made).

        Returns (NO point, NC point). The blade rests on the upper throw, so
        that is NC; every NC throw in this circuit is unused."""
        # .right(): schemdraw otherwise inherits the last part's direction.
        s = (elm.SwitchSpdt2(action=None).right().at(_pt(com)).anchor("a")
             .scale(1.8))
        self.d.add(s)
        com_p = s.absanchors["a"]
        nc_p, no_p = s.absanchors["b"], s.absanchors["c"]
        n = RELAY_PINS
        self.pin(ref, f"P{pole}_COM", com_p)
        self.pin(ref, f"P{pole}_NO", no_p)
        self.text((com_p[0] + 0.2, com_p[1] + 0.75), f"{ref} pole {pole}",
                  fontsize=7, halign="left", valign="bottom")
        self.text((com_p[0] - 0.3, com_p[1] - 0.1),
                  f"{ref}.{n[f'P{pole}_COM']}",
                  fontsize=6, halign="right", valign="top", color=GREY)
        self.text((nc_p[0] + 0.25, nc_p[1]),
                  f"NC {ref}.{n[f'P{pole}_NC']}",
                  fontsize=6, halign="left", valign="center", color=GREY)
        self.text((no_p[0], no_p[1] - 0.25),
                  f"NO {ref}.{n[f'P{pole}_NO']}",
                  fontsize=6, halign="center", valign="top", color=GREY)
        return _pt(no_p), _pt(nc_p)

    # -- page furniture ----------------------------------------------------

    def render(self):
        """The finished figure, at a fixed scale: schemdraw leaves an
        existing figure at matplotlib's default size, which shrinks the parts
        under the text."""
        fig = self.d.draw(show=False).fig
        box = self.d.get_bbox()
        fig.set_size_inches(INCHES_PER_UNIT * (box.xmax - box.xmin + 1),
                            INCHES_PER_UNIT * (box.ymax - box.ymin + 1))
        return fig

    def frame(self, notes: list[str]) -> None:
        bbox = self.d.get_bbox()
        x0, y1 = bbox.xmin, bbox.ymax + 1.6
        self.text((x0, y1),
                  f"Sheet {self.number} of {len(SHEETS)}: {self.title}",
                  fontsize=11, halign="left", valign="bottom")
        self.text((x0, y1 - 0.15),
                  "NeuronZero - reprogrammable relay neuron (digipot build)."
                  " Generated by digipot_schematic.py; every pin checked "
                  "against DigipotCircuit.", fontsize=6.5, halign="left",
                  valign="top", color=GREY)
        y = bbox.ymin - 0.9
        for line in notes:
            self.text((x0, y), line, fontsize=7, halign="left", valign="top")
            y -= 0.45


# --------------------------------------------------------------------------
# The sheets
# --------------------------------------------------------------------------


def _nets(circuit: DigipotCircuit, ref: str) -> dict[str, str]:
    return dict(circuit.part(ref).pins)


def sheet_host(c: DigipotCircuit) -> Sheet:
    s = Sheet(1, "host", "Host connector and I2C level shifter")
    j1 = _nets(c, "J1")
    # J1 is a header: its pins are numbers, so the box shows the signal.
    box = elm.Ic(pins=[elm.IcPin(name=j1[k], pin=k, side="right",
                                 anchorname=f"p{k}") for k in "54321"],
                 pinspacing=PITCH, edgepadH=0.4, leadlen=0.5,
                 size=(2.2, 5 * PITCH + 0.4),
                 lsize=7, plblsize=6).at((0, 0))
    s.d.add(box.label("J1\nto ESP32 CYD", loc="top", fontsize=8))
    p = {k: s.pin("J1", k, box.absanchors[f"p{k}"]) for k in "12345"}
    s.net(p["5"], "MATCH", "right", 2.0)

    # U10's LV side lines up with J1 pins 1-4, so those run straight across.
    u10 = _nets(c, "U10")
    lv = ["GND", "LV1", "LV2", "LV"]
    sh = s.ic("U10", "BSS138 2-ch level shifter (module)", (7.5, p["1"][1]),
              left=lv, right=["HV1", "HV2", "HV"], numbers=None,
              nets={**u10, **{name: "-" for name in lv}}, width=3.4)
    for k, name in zip("1234", lv):
        s.wire(p[k], sh.absanchors[f"p_{name}"])
        s.tag(p[k], j1[k], offset=(0.6, 0.05))

    # Pull-ups: 5 V side on the I2C lines, 3.3 V on MATCH.
    x = 17.0
    for ref, top, bottom in (("R18", "VCC", "SDA"), ("R19", "VCC", "SCL"),
                             ("R20", "3V3", "MATCH")):
        part = c.part(ref)
        r = s.two(elm.Resistor(), ref, ("1", "2"), (x, 1.5), "down",
                  f"{ref}\n{part.value}", 2.0, text_loc="bottom")
        s.net(r.absanchors["start"], top, "up", 0.4)
        s.net(r.absanchors["end"], bottom, "down", 0.4)
        x += 2.4
    s.frame([
        "J1 carries no 5 V: the board has its own supply on J2 (sheet 6).",
        "U10 is a breakout module, so its pins are named for the module's "
        "silkscreen, not numbered. LV = the CYD's 3.3 V side, HV = the 5 V "
        "pots and expander.",
        "MATCH is pulled up to the CYD's 3.3 V because GPIO 35 has no "
        "internal pull-up; K10 pole 2 (sheet 5) grounds it when the board "
        "fires.",
    ])
    return s


def sheet_drive(c: DigipotCircuit) -> Sheet:
    s = Sheet(2, "drive", "Pixel expander and sink drivers")
    u3 = _nets(c, "U3")
    pins = PINOUTS["MCP23017"]
    right = [f"GPA{k}" for k in range(8)] + [f"GPB{k}" for k in range(8)]
    left = ["VDD", "VSS", "SCL", "SDA", "A0", "A1", "A2", "RESET",
            "INTA", "INTB"]
    box = s.ic("U3", "MCP23017-E/SP  (I2C 0x20)", (0, 0), left, right, pins,
               {**u3, **{f"GPA{k}": "-" for k in range(8)}, "GPB0": "-"},
               width=3.6)
    # U1 sits level with U3's GPA pins so the eight pixel lines run straight.
    gpa0 = _pt(box.absanchors["p_GPA0"])
    x_drv = gpa0[0] + 6.0
    u1 = _nets(c, "U1")
    drv = PINOUTS[DRIVER]
    b1 = s.ic("U1", "TBD62083APG", (x_drv, gpa0[1]),
              [f"I{k}" for k in range(1, 9)] + ["GND"],
              [f"O{k}" for k in range(1, 9)] + ["COMMON"], drv,
              {**u1, **{f"I{k}": "-" for k in range(1, 9)}}, width=2.6)
    for k in range(8):
        a = _pt(box.absanchors[f"p_GPA{k}"])
        b = _pt(b1.absanchors[f"p_I{k + 1}"])
        s.wire(a, b)
        s.tag(a, u3[f"GPA{k}"], offset=(0.6, 0.05))
    # U2: P8 from GPB0, and the comparator into channel 2.
    gpb0 = _pt(box.absanchors["p_GPB0"])
    u2 = _nets(c, "U2")
    b2 = s.ic("U2", "TBD62083APG", (x_drv, gpa0[1] - 9 * PITCH - 2.4),
              [f"I{k}" for k in range(1, 9)] + ["GND"],
              [f"O{k}" for k in range(1, 9)] + ["COMMON"], drv,
              {**u2, "I1": "-"}, width=2.6)
    i1 = _pt(b2.absanchors["p_I1"])
    s.wire(gpb0, (gpb0[0] + 2.5, gpb0[1]), (gpb0[0] + 2.5, i1[1]), i1)
    s.tag(gpb0, u3["GPB0"], offset=(0.6, 0.05))
    s.frame([
        "U3 address 0x20: A0, A1, A2 tied to GND. RESET is active low, so "
        "it is tied to VCC.",
        "GPA0-GPA7 set pixels P0-P7 and GPB0 sets P8; a high input turns "
        "the matching TBD62083 channel on, which sinks that KI coil "
        "(sheet 3).",
        "U2 channel 2 is the output: CMP_OUT from the comparator (sheet 5) "
        "sinks K10's coil. U2 channels 3-8 are spare: inputs I3-I8 tied to "
        "GND, outputs O3-O8 open.",
        "COMMON joins every channel's internal clamp diode to VCC - it is "
        "the flyback path for the KI and K10 coils, so it must be "
        "connected.",
        "TBD62083 pinout is the ULN2803A's: inputs 1-8, GND 9, COMMON 10, "
        "outputs 18 (O1) down to 11 (O8).",
    ])
    return s


def sheet_relays(c: DigipotCircuit) -> Sheet:
    s = Sheet(3, "relays", "Input rank KI1-KI9 and weight coils K1-K9")
    pitch = 6.5
    for i in range(N_INPUTS):
        x = i * pitch
        ki, k, d = f"KI{i + 1}", RELAY_NAMES[i], f"D{i + 1}"
        s.text((x + 1.6, 12.4), f"pixel {PIXEL_NAMES[i]}", fontsize=9,
               halign="center", valign="bottom", color="#7f6000")
        # KI coil: VCC -> coil -> SINK_KIn (to the driver, sheet 2)
        coil = s.coil(ki, (x, 11.2), text_loc="top")
        s.net(coil.absanchors["start"], "VCC", "up", 0.3)
        s.net(coil.absanchors["end"], f"SINK_{ki}", "down", 0.4)
        # KI pole 1: VCC -> NO -> DRV_Kn
        com = (x, 5.4)
        no, _nc = s.contact(ki, 1, com)
        s.net(com, "VCC", "up", 0.6)
        s.outline(x - 1.5, 3.75, x + 3.6, 12.05, f"{ki}: one G6S-2")
        # The weight coil and its clamp hang off the NO contact.
        node = _pt((no[0] + 0.8, 2.6))
        s.wire(no, (node[0], no[1]), node)
        s.tag(node, f"DRV_{k}", offset=(-0.15, 0.1))
        s.dot(node)
        kc = s.coil(k, node, text_loc="top",
                    caption="coil\n(contact:\nsheet 4)")
        gnd = _pt(kc.absanchors["end"])
        # The clamp: anode at GND, cathode on the coil's positive end.
        xd = node[0] + 1.6
        dd = s.two(elm.Diode(), d, ("A", "K"), (xd, gnd[1]), "up",
                   f"{d}\n1N4148", 2.5, text_loc="bottom")
        s.wire(dd.absanchors["end"], node)
        s.wire(dd.absanchors["start"], gnd)
        s.dot(gnd)
        s.net(gnd, "GND", "down", 0.3)
    s.frame([
        "Each column is two relays: KI (dashed box, coil and pole 1) and "
        "K, whose coil is here and whose contact is on sheet 4. Pin "
        "numbers carry the relay's name - KI1.1 and K1.1 are different "
        "pins.",
        "The driver (sheet 2) sinks the KI coil; "
        "KI's pole 1 then passes VCC to the K coil, whose pole 1 joins a "
        "pot wiper to the summing node (sheet 4).",
        "Pole 2 of KI1-KI9 and K1-K9 lights each relay's indicator LED "
        "(sheet 7). Contacts are drawn at rest: "
        "COM-NC made.",
        "The G6S coil is polarised: pin 1 (+) to the positive side. "
        "D1-D9 clamp the K coils, which a contact switches; the KI coils "
        "clamp through the TBD62083's COMMON pin.",
        "G6S-2 pins, bottom view: coil 1(+) 12(−); pole 1 COM 4, NO 5, "
        "NC 3; pole 2 COM 9, NO 8, NC 10.",
    ])
    return s


def sheet_weights(c: DigipotCircuit) -> Sheet:
    s = Sheet(4, "weights", "Digipots, weight contacts and summing node")
    # The three pots, stacked on the left.
    pins = PINOUTS[POT]
    y = 0.0
    for ref in ("U5", "U6", "U7"):
        nets = _nets(c, ref)
        left = ["P0A", "P0W", "P0B", "P1A", "P1W", "P1B",
                "P2A", "P2W", "P2B", "P3A", "P3W", "P3B"]
        right = ["VDD", "VSS", "SCL", "SDA", "A0", "A1", "WP", "RESET"]
        addr = f"A1:A0 = {int(nets['A1'] == 'VCC')}{int(nets['A0'] == 'VCC')}"
        s.ic(ref, f"MCP4461-502E/ST  ({addr})", (0, y), left, right, pins,
             nets, width=3.0)
        y -= 12 * PITCH + 3.5

    # Nine weight channels: wiper -> K contact -> 1M -> NODE.
    x0, pitch = 14.0, -3.4
    bus_x = x0 + 9.5
    rows = []
    for i in range(N_INPUTS):
        k, r = RELAY_NAMES[i], f"R{i + 1}"
        yy = 1.0 + i * pitch
        com = (x0, yy)
        s.net(com, f"WIPER_W{i + 1}", "left", 0.6)
        no, _ = s.contact(k, 1, com)
        res_start = (no[0] + 1.6, no[1])
        s.wire(no, res_start)
        s.tag(res_start, f"SUM_W{i + 1}", offset=(-1.45, 0.05))
        rr = s.two(elm.Resistor(), r, ("1", "2"), res_start, "right",
                   f"{r}  1M 0.1%", 3.0)
        end = _pt(rr.absanchors["end"])
        s.wire(end, (bus_x, end[1]))
        rows.append(_pt((bus_x, end[1])))

    # Bias channels, below the weights.
    yb = rows[-1][1] - 4.0
    # BC: WIPER_BC -> U8A follower -> 124k + 1k
    op = elm.Opamp(leads=True).right().at((x0 - 0.2, yb)).anchor("in2")
    s.d.add(op.label("U8A\nLTC6078", loc="center", ofst=(-0.35, 0),
                     fontsize=6))
    nb = PINOUTS[BUFFER]
    plus = s.pin("U8", "+INA", op.absanchors["in2"])
    minus = s.pin("U8", "-INA", op.absanchors["in1"])
    out = s.pin("U8", "OUTA", op.absanchors["out"])
    vp = s.pin("U8", "V+", op.absanchors["vd"])
    vm = s.pin("U8", "V-", op.absanchors["vs"])
    for p, name, ha in ((plus, "+INA", "right"), (minus, "-INA", "right")):
        s.text((p[0] - 0.05, p[1] + 0.05), f"{nb[name]}", fontsize=6,
               halign=ha, valign="bottom")
    s.text((out[0] + 0.05, out[1] + 0.05), nb["OUTA"], fontsize=6,
           halign="left", valign="bottom")
    s.text((vp[0] + 0.1, vp[1]), nb["V+"], fontsize=6, halign="left",
           valign="bottom")
    s.text((vm[0] + 0.1, vm[1]), nb["V-"], fontsize=6, halign="left",
           valign="top")
    s.net(plus, "WIPER_BC", "left", 0.6)
    u8 = _nets(c, "U8")
    s.net(vp, u8["V+"], "up", 0.3)
    s.net(vm, u8["V-"], "down", 0.3)
    # Follower: OUTA back to -INA.
    fb_y = minus[1] + 1.2
    s.wire(out, (out[0] + 0.5, out[1]), (out[0] + 0.5, fb_y),
           (minus[0] - 0.4, fb_y), (minus[0] - 0.4, minus[1]), minus)
    s.dot((out[0] + 0.5, out[1]))
    r10 = s.two(elm.Resistor(), "R10", ("1", "2"), (out[0] + 0.5, out[1]),
                "right", "R10  124k 0.1%", 2.2)
    s.tag((out[0] + 0.5, out[1]), "BUF_BC", offset=(0.1, -0.45))
    r11 = s.two(elm.Resistor(), "R11", ("1", "2"), r10.absanchors["end"],
                "right", "R11  1k 0.1%", 2.0)
    s.tag(r10.absanchors["end"], "BC_1", offset=(-0.2, -0.45))
    e = _pt(r11.absanchors["end"])
    s.wire(e, (bus_x, e[1]))
    rows.append(_pt((bus_x, e[1])))

    # BM: WIPER_BM -> 499k + 1k
    ym = e[1] - 2.6
    start = (x0 + 1.2, ym)
    s.net(start, "WIPER_BM", "left", 0.6)
    r12 = s.two(elm.Resistor(), "R12", ("1", "2"), start, "right",
                "R12  499k 0.1%", 2.6)
    r13 = s.two(elm.Resistor(), "R13", ("1", "2"), r12.absanchors["end"],
                "right", "R13  1k 0.1%", 2.0)
    s.tag(r12.absanchors["end"], "BM_1", offset=(-0.2, -0.45))
    e = _pt(r13.absanchors["end"])
    s.wire(e, (bus_x, e[1]))
    rows.append(_pt((bus_x, e[1])))

    # BF: WIPER_BF -> 1M
    yf = e[1] - 2.6
    start = (x0 + 1.2, yf)
    s.net(start, "WIPER_BF", "left", 0.6)
    r14 = s.two(elm.Resistor(), "R14", ("1", "2"), start, "right",
                "R14  1M 0.1%", 2.6)
    e = _pt(r14.absanchors["end"])
    s.wire(e, (bus_x, e[1]))
    rows.append(_pt((bus_x, e[1])))

    # The node: one vertical bus through every row.
    for a, b in zip(rows, rows[1:]):
        s.wire(a, b)
    for p in rows[1:-1]:
        s.dot(p)
    s.net(rows[0], "NODE", "up", 0.6)
    s.frame([
        "Every pot channel is a divider from VCC to GND, so a wiper sits at "
        "VCC x code/256 and mid-scale (128) is a weight of zero.",
        "K1-K9 pole 1 joins wiper Wn to its 1M summing resistor when pixel "
        "n is lit; NODE settles at the conductance-weighted mean of the "
        "connected wipers.",
        "Bias: BC through U8A and R/8 (125k), BM through R/2 (500k), BF "
        "through R (1M). U8A's other half (U8B) buffers the reference on "
        "sheet 5.",
        "NODE sits at 50-90 kOhm: keep it short, away from coil wiring, and "
        "land all twelve resistors and U9 pin 3 at one point.",
        "LTC6078 MS8 pin numbers are the standard dual op-amp order - "
        "confirm them against the datasheet before laying out.",
    ])
    return s


def sheet_output(c: DigipotCircuit) -> Sheet:
    s = Sheet(5, "output", "Reference, comparator and output relay")
    # Reference divider R15/R16 with C11, buffered by U8B.
    r15 = s.two(elm.Resistor(), "R15", ("1", "2"), (0, 4), "down",
                "R15  10k 0.1%", 2.0, text_loc="bottom")
    s.net(r15.absanchors["start"], _nets(c, "R15")["1"], "up", 0.3)
    mid = _pt(r15.absanchors["end"])
    r16 = s.two(elm.Resistor(), "R16", ("1", "2"), mid, "down",
                "R16  10k 0.1%", 2.0, text_loc="bottom")
    s.net(r16.absanchors["end"], _nets(c, "R16")["2"], "down", 0.3)
    s.dot(mid)
    s.wire(mid, (mid[0] - 1.6, mid[1]))
    c11 = s.two(elm.Capacitor(), "C11", ("1", "2"), (mid[0] - 1.6, mid[1]),
                "down", "C11\n1u", 2.0, text_loc="bottom")
    s.net(c11.absanchors["end"], _nets(c, "C11")["2"], "down", 0.3)
    s.tag(mid, "VREF_DIV", offset=(0.15, 0.1))

    nb = PINOUTS[BUFFER]
    op = elm.Opamp(leads=True).right().at((mid[0] + 3.2, mid[1])).anchor("in2")\
        .scale(0.8)
    s.d.add(op.label("U8B\nLTC6078", loc="center", ofst=(-0.35, 0),
                     fontsize=6))
    plus = s.pin("U8", "+INB", op.absanchors["in2"])
    minus = s.pin("U8", "-INB", op.absanchors["in1"])
    out = s.pin("U8", "OUTB", op.absanchors["out"])
    s.wire(mid, plus)
    for p, name in ((plus, "+INB"), (minus, "-INB")):
        s.text((p[0] - 0.05, p[1] + 0.05), nb[name], fontsize=6,
               halign="right", valign="bottom")
    s.text((out[0] + 0.05, out[1] + 0.05), nb["OUTB"], fontsize=6,
           halign="left", valign="bottom")
    fb_y = minus[1] + 1.2
    s.wire(out, (out[0] + 0.5, out[1]), (out[0] + 0.5, fb_y),
           (minus[0] - 0.4, fb_y), (minus[0] - 0.4, minus[1]), minus)
    s.dot((out[0] + 0.5, out[1]))
    s.text((op.absanchors["vs"][0], op.absanchors["vs"][1] - 0.3),
           "U8 power: pins 8 / 4,\ndrawn on U8A (sheet 4)", fontsize=6,
           halign="center", valign="top", color=GREY)

    # Comparator U9: NODE vs VREF.
    nc = PINOUTS[COMPARATOR]
    vref = _pt((out[0] + 2.0, out[1]))
    s.wire((out[0] + 0.5, out[1]), vref)
    s.tag((out[0] + 0.5, out[1]), "VREF", offset=(0.3, 0.08))
    cmp_ = elm.Opamp(leads=True).right().at(vref).anchor("in1").scale(0.9)
    s.d.add(cmp_.label("U9\nLT1716", loc="center", ofst=(-0.35, 0),
                       fontsize=6))
    c_minus = s.pin("U9", "-IN", cmp_.absanchors["in1"])
    c_plus = s.pin("U9", "+IN", cmp_.absanchors["in2"])
    c_out = s.pin("U9", "OUT", cmp_.absanchors["out"])
    c_vp = s.pin("U9", "V+", cmp_.absanchors["vd"])
    c_vm = s.pin("U9", "V-", cmp_.absanchors["vs"])
    for p, name in ((c_minus, "-IN"), (c_plus, "+IN")):
        s.text((p[0] - 0.05, p[1] + 0.05), nc[name], fontsize=6,
               halign="right", valign="bottom")
    s.text((c_out[0] + 0.05, c_out[1] + 0.05), nc["OUT"], fontsize=6,
           halign="left", valign="bottom")
    s.text((c_vp[0] + 0.1, c_vp[1]), nc["V+"], fontsize=6, halign="left",
           valign="bottom")
    s.text((c_vm[0] + 0.1, c_vm[1]), nc["V-"], fontsize=6, halign="left",
           valign="top")
    s.net(c_plus, "NODE", "left", 0.8)
    u9 = _nets(c, "U9")
    s.net(c_vp, u9["V+"], "up", 0.3)
    s.net(c_vm, u9["V-"], "down", 0.3)
    # R21 pulls CMP_OUT up to VCC, dropping onto the output wire.
    tee = _pt((c_out[0] + 1.4, c_out[1]))
    s.wire(c_out, tee)
    s.dot(tee)
    r21 = s.two(elm.Resistor(), "R21", ("1", "2"), (tee[0], tee[1] + 2.2),
                "down", "R21\n10k", 2.2, text_loc="bottom")
    s.net(r21.absanchors["start"], "VCC", "up", 0.3)
    s.net(tee, "CMP_OUT", "right", 0.8)

    # K10: coil sunk by U2 channel 2, pole 1 lights the lamp, pole 2 MATCH.
    x = c_out[0] + 5.5
    coil = s.coil("K10", (x, 4.6))
    s.net(coil.absanchors["start"], "VCC", "up", 0.3)
    s.net(coil.absanchors["end"], "SINK_K10", "down", 0.4)
    com1 = (x + 3.0, 4.0)
    no1, _ = s.contact("K10", 1, com1)
    s.net(com1, "VCC", "up", 0.6)
    led_top = (no1[0] + 0.6, no1[1])
    s.wire(no1, led_top)
    s.tag(no1, "LED_A", offset=(0.05, 0.08))
    led = s.two(elm.LED(), "D10", ("A", "K"), led_top, "down",
                "D10\ngreen", 1.8, text_loc="bottom")
    r17 = s.two(elm.Resistor(), "R17", ("1", "2"), led.absanchors["end"],
                "down", "R17\n330", 1.8, text_loc="bottom")
    s.tag(led.absanchors["end"], "LED_K", offset=(0.15, 0.0))
    s.net(r17.absanchors["end"], "GND", "down", 0.3)

    com2 = (x + 3.0, -3.0)
    no2, _ = s.contact("K10", 2, com2)
    s.net(com2, "GND", "down", 0.4)
    s.net(no2, "MATCH", "right", 0.6)
    s.frame([
        "VREF is AVCC/2 from R15/R16, buffered by U8B: the pots run from "
        "the same AVCC, so the comparison is ratiometric.",
        "Purple is the analog rail: AVCC and AGND (sheet 6). Wire it "
        "separately from VCC and GND - they meet only at R22 and NT1.",
        "U9 fires (CMP_OUT high) when NODE is above VREF. CMP_OUT drives "
        "U2 I2 (sheet 2), which sinks K10's coil.",
        "K10 pole 1 lights D10; pole 2 grounds MATCH, the host's readback "
        "(pulled up to 3.3 V on sheet 1).",
        "LT1716 S5 pins: 1 OUT, 2 V−, 3 +IN, 4 −IN, 5 V+. Its output high "
        "is an internal pull-up current source (60 µA min).",
        "The TBD62083 input can draw up to 0.1 mA at 2.5 V, more than that "
        "guarantees, so R21 pulls CMP_OUT up to VCC; U9 sinks its 0.5 mA "
        "easily when low.",
    ])
    return s


def sheet_power(c: DigipotCircuit) -> Sheet:
    s = Sheet(6, "power", "Supply and decoupling")
    # J2, the barrel jack: tip through F1 to VCC, D11 across the rail.
    names = {"1": "tip", "2": "sleeve", "3": "switch"}
    j2 = elm.Ic(pins=[elm.IcPin(name=names[k], pin=k, side="right",
                                anchorname=f"p{k}") for k in "231"],
                pinspacing=PITCH, edgepadH=0.4, leadlen=0.5,
                size=(2.2, 3 * PITCH + 0.4), lsize=7, plblsize=6).at((0, 0))
    s.d.add(j2.label("J2  barrel jack\n5.5 x 2.1 mm, 5 V in", loc="top",
                     fontsize=8))
    tip = s.pin("J2", "1", j2.absanchors["p1"])
    s.net(s.pin("J2", "2", j2.absanchors["p2"]), "GND", "right", 0.8)
    s.nc("J2", "3", j2.absanchors["p3"], "right")
    f1 = s.two(elm.Fuse(), "F1", ("1", "2"), (tip[0] + 1.0, tip[1]),
               "right", "F1  MF-R110\n1.1 A PTC", 2.5)
    s.wire(tip, f1.absanchors["start"])
    s.tag(tip, "VIN", offset=(0.15, 0.08))
    rail = _pt((f1.absanchors["end"][0] + 1.6, tip[1]))
    s.wire(f1.absanchors["end"], rail)
    s.dot(rail)
    d11 = s.two(elm.Diode(), "D11", ("A", "K"), (rail[0], rail[1] - 2.5),
                "up", "D11\n1N5822", 2.5, text_loc="bottom")
    s.net(d11.absanchors["start"], "GND", "down", 0.3)
    s.net(rail, "VCC", "up", 0.6)

    # The analog rail: VCC through R22 to AVCC, held up by C12.
    y_a = -5.4
    s.text((-0.2, y_a + 1.6), "Analog rail", fontsize=9, halign="left",
           valign="bottom", color=ANALOG_COLOR)
    start = (1.6, y_a)
    s.net(start, _nets(c, "R22")["1"], "left", 0.6)
    r22 = s.two(elm.Resistor(), "R22", ("1", "2"), start, "right",
                "R22  10 ohm", 2.5)
    avcc = _pt((r22.absanchors["end"][0] + 1.0, y_a))
    s.wire(r22.absanchors["end"], avcc)
    s.dot(avcc)
    c12 = s.two(elm.Capacitor(polar=True), "C12", ("1", "2"), avcc, "down",
                "C12\n100u", 1.8, text_loc="bottom")
    s.net(c12.absanchors["end"], _nets(c, "C12")["2"], "down", 0.3)
    s.net(avcc, _nets(c, "R22")["2"], "right", 1.2)
    # NT1: the star point, the only place AGND meets GND.
    tie = (avcc[0] + 5.0, y_a)
    s.net(tie, _nets(c, "NT1")["1"], "left", 0.6)
    nt1 = s.two(elm.Line().linewidth(3), "NT1", ("1", "2"), tie, "right",
                "NT1  net tie\n(star point)", 1.2)
    s.net(nt1.absanchors["end"], _nets(c, "NT1")["2"], "right", 0.6)

    x = rail[0] + 3.0
    for part in sorted((p for p in c.parts if p.kind == "capacitor"),
                       key=lambda p: int(p.ref[1:])):
        nets = dict(part.pins)
        if nets["1"] not in POWER or part.ref == "C12":
            continue          # C11 is on the reference (sheet 5), C12 above
        cap = s.two(elm.Capacitor(polar=part.value == "470u"), part.ref,
                    ("1", "2"), (x, 1.2), "down",
                    f"{part.ref}\n{part.value}", 1.8, text_loc="bottom")
        s.net(cap.absanchors["start"], nets["1"], "up", 0.3)
        s.net(cap.absanchors["end"], nets["2"], "down", 0.3)
        where = part.description.removeprefix("decoupling at ")
        s.text((x, -1.9), where.replace(", ", "\n"), fontsize=6,
               halign="center", valign="top", color=GREY)
        x += 2.0
    s.frame([
        "Use a regulated 5 V adapter, centre positive. Reversed, D11 "
        "conducts and F1 trips; the right way round D11 is idle, so the "
        "rail keeps the full 5 V (a series diode would cost 0.3-0.4 V).",
        "Jack pin numbers vary by maker: wire the tip to F1 and the sleeve "
        "to GND; leave the switch pin open.",
        "C1 is the bulk reservoir for the coil inrush - mount it by the "
        "relays. C2-C10 go at each IC's supply pin; C10 on U10's 3.3 V "
        "side.",
        "Analog rail (purple): R22 and C12 feed AVCC to the pots' A "
        "terminals, R15, U8 and U9; their B terminals, R16, C11, C8, C9 and "
        "the op-amps' V- return on AGND.",
        "Ground symbols: bars = GND, the power ground the coils return on; "
        "purple triangle = AGND, the analog ground. Same 0 V, separate wires.",
        "NT1 is the star point: AGND meets GND there and nowhere else. On "
        "protoboard it is one short wire at the supply; in Altium, a Net "
        "Tie component keeps the nets apart elsewhere.",
    ])
    return s


def sheet_indicators(c: DigipotCircuit) -> Sheet:
    s = Sheet(7, "indicators", "Relay indicator LEDs, on pole 2")
    leds = {dict(p.pins)["A"]: p for p in c.parts if p.kind == "led"}
    resistors = {dict(p.pins)["1"]: p for p in c.parts
                 if p.kind == "resistor"}
    pitch = 4.6
    rows = ((["KI%d" % (i + 1) for i in range(N_INPUTS)],
             "Input rank KI1-KI9: yellow"),
            (list(RELAY_NAMES), "Weight rank K1-K9: red"))
    for row, (refs, title) in enumerate(rows):
        y0 = -row * 9.0
        s.text((-1.4, y0 + 2.2), title, fontsize=9, halign="left",
               valign="bottom", color="#7f6000")
        for i, ref in enumerate(refs):
            x = i * pitch
            s.text((x + 1.0, y0 + 1.5), f"pixel {PIXEL_NAMES[i]}", fontsize=7,
                   halign="center", valign="bottom", color=GREY)
            # VCC -> pole 2 -> LED -> 1k -> GND
            com = (x, y0)
            no, _nc = s.contact(ref, 2, com)
            s.net(com, "VCC", "up", 0.6)
            anode = c.indicator(ref)
            led, res = leds[anode], resistors[c.indicator(ref, "K")]
            top = _pt((no[0] + 0.7, no[1]))
            s.wire(no, top)
            d = s.two(elm.LED(), led.ref, ("A", "K"), top, "down",
                      f"{led.ref}\n{led.value.split()[-1]}", 1.8,
                      text_loc="bottom")
            r = s.two(elm.Resistor(), res.ref, ("1", "2"),
                      d.absanchors["end"], "down", f"{res.ref}\n1k", 1.8,
                      text_loc="bottom")
            s.net(r.absanchors["end"], "GND", "down", 0.3)
    s.frame([
        "Each input and weight relay lights its own LED through its spare "
        "pole 2: COM to VCC, NO to the LED, 1k to GND - about 3 mA, 54 mA "
        "for all eighteen. K10 has the verdict lamp D10 (sheet 5).",
        "Indicators run on VCC and GND, the coil rails - never AVCC or "
        "AGND - so their current stays out of the analog wiring.",
        "G6S-2 pole 2: COM 9, NO 8, NC 10. The LEDs are not in the LTspice "
        "model, which leaves pole 2 out; they cannot move the node.",
    ])
    return s


SHEETS = (sheet_host, sheet_drive, sheet_relays, sheet_weights, sheet_output,
          sheet_power, sheet_indicators)

# --------------------------------------------------------------------------
# The check: net the drawings up and compare them with the component list
# --------------------------------------------------------------------------


def check_sheets(sheets: list[Sheet], circuit: DigipotCircuit) -> list[str]:
    """Every way the drawings and the component list disagree."""
    problems: list[str] = []
    parent: dict[tuple[int, Point], tuple[int, Point]] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        parent[find(a)] = find(b)

    drawn: dict[tuple[str, str], tuple[int, Point]] = {}
    for s in sheets:
        for a, b in s.wires:
            union((s.number, a), (s.number, b))
        for key, p in s.pins.items():
            if key in drawn:
                problems.append(f"{key[0]}.{key[1]} drawn on two sheets")
            drawn[key] = (s.number, p)
            find((s.number, p))

    # Label each group; two names on one group is a short.
    group_net: dict = {}
    for s in sheets:
        for p, net in s.labels:
            g = find((s.number, p))
            if group_net.setdefault(g, net) != net:
                problems.append(f"sheet {s.number}: {group_net[g]} and {net} "
                                "are shorted")

    expected = {(p.ref, pin): net for p in circuit.parts for pin, net in p.pins}
    # An unlabelled group takes its name from the pins on it, but only if
    # it holds the whole net - otherwise the drawing has split it.
    members: dict = {}
    for key, at in drawn.items():
        members.setdefault(find(at), []).append(key)
    for g, keys in members.items():
        if g in group_net:
            continue
        nets = {expected.get(k) for k in keys}
        net = nets.pop() if len(nets) == 1 else None
        everyone = {k for k, n in expected.items() if n == net}
        if net is None or set(keys) != everyone:
            problems.append("unlabelled wire joins " + ", ".join(
                f"{r}.{p}" for r, p in sorted(keys)) + " - name the net")
        else:
            group_net[g] = net

    for key, at in drawn.items():
        want, got = expected.get(key), group_net.get(find(at))
        if want is None:
            problems.append(f"{key[0]}.{key[1]} is not in the component list")
        elif want == "NC":
            problems.append(f"{key[0]}.{key[1]} is open in the list but "
                            f"drawn on {got}")
        elif got != want:
            problems.append(f"{key[0]}.{key[1]} drawn on {got}, list says "
                            f"{want}")
    opens = set().union(*(s.no_connects for s in sheets))
    for key, net in expected.items():
        if net != "NC" and key not in drawn:
            problems.append(f"{key[0]}.{key[1]} ({net}) is not drawn")
        if net != "NC" and key in opens:
            problems.append(f"{key[0]}.{key[1]} marked open but carries "
                            f"{net}")
    return problems


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--pdf", default="digipot_schematic.pdf",
                        help="the combined PDF's file name, inside --out: "
                             "a viewer holding the usual one open locks it "
                             "on Windows")
    args = parser.parse_args(argv)

    circuit = DigipotCircuit()
    problems = check_circuit(circuit)
    sheets = [make(circuit) for make in SHEETS]
    problems += check_sheets(sheets, circuit)
    if problems:
        print("The sheets do not match the component list:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    pdf_path = args.out / args.pdf
    with PdfPages(pdf_path, metadata={"CreationDate": None}) as pdf:
        for s in sheets:
            fig = s.render()
            fig.savefig(args.out / f"sheet{s.number}_{s.name}.svg",
                        bbox_inches="tight", metadata={"Date": None})
            fig.savefig(args.out / f"sheet{s.number}_{s.name}.png", dpi=150,
                        bbox_inches="tight")
            pdf.savefig(fig, bbox_inches="tight")
    pins = sum(len(s.pins) for s in sheets)
    print(f"Drew the reprogrammable circuit on {len(sheets)} sheets in "
          f"{args.out}/")
    print(f"  {len(circuit.parts)} parts, {pins} connected pins, every one "
          "on the net the component list gives it")
    print(f"  {pdf_path.name}, and sheet<n>_<name>.svg/.png per sheet")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())

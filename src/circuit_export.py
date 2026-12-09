"""
circuit_export.py
=================

Turns the trained neuron into something you can **simulate and then build**:
a SPICE netlist, an LTspice schematic, an Altium-importable netlist and an
itemised bill of materials - all generated from one component list, so the
BOM cannot drift from the circuit it is supposed to describe.

The circuit is the **contact ladder** (see :func:`relay.contact_ladder`), the
topology this project recommends.  It is worth restating why, because it is
what makes the circuit simulatable in the first place:

The trained weights collapse to ``(border >= 7) AND (centre == 0)``, and a
plain contact network implements that exactly - no summing node, no precision
resistors, no comparator sitting on a 15% margin.  Two rails run through the
eight border relays:

* **A** - no border pixel missed so far
* **B** - exactly one missed so far

Each border relay is a DPDT wired ``pole1: common=A_in, NO=A_out, NC=B_out``
and ``pole2: common=B_in, NO=B_out``.  Energised, both rails pass straight
through; released, the A rail spills into B (one miss) and whatever was on B
is dropped (that would be a second miss).  Current on either rail at the end
means at most one border pixel is missing.  The centre relay's NC contact in
series then kills the result if the centre pixel is lit.

The B rail starts *open*, not grounded, so the two rails can never both be
driven and simply join at the end - a wired OR with no diodes in it, which
keeps the full supply across the output coil.

Relay model
-----------
Each coil is a real ``L``/``R`` pair, so pull-in is delayed by the current
ramp rather than by a hand-set delay, and the contacts are current-controlled
switches with hysteresis taken from the datasheet's must-operate and
must-release currents.  That means the simulation shows genuine operate time
and genuine release time, and a coil that is under-driven pulls in late - or
not at all.

The SPICE netlist is generated *from the component list*, part by part, so
what LTspice simulates is what the BOM orders and the schematic draws. The
same list is also checked contact by contact over all 512 inputs by
:func:`check_circuit`, which needs no simulator.

Usage::

    python src/circuit_export.py                  # write everything to circuit/
    python src/circuit_export.py --pattern 111101111
    python src/circuit_export.py --simulate       # ...and run it through LTspice
    python src/circuit_export.py --simulate --vcc 4.75 --coil-rise 30   # a corner
"""

from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from itertools import product
from pathlib import Path
from typing import Callable, Sequence

from model import (
    BORDER_INDICES,
    CENTER_INDEX,
    N_INPUTS,
    PIXEL_NAMES,
    RELAY_NAMES,
    bits_to_ascii,
    is_zero_pattern,
)

# --------------------------------------------------------------------------
# The relay, as a physical part
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class RelaySpec:
    """Datasheet numbers for the coil, and what they imply for SPICE.

    ``inductance_h`` is the one figure relay datasheets almost never print.
    It is solved for here from the quoted operate time instead: the coil
    current follows ``I(t) = I_f (1 - e^(-tR/L))`` and the armature moves when
    it reaches the must-operate current, so

        L = R * t_operate / ln(I_f / (I_f - I_operate))

    which ties the simulation back to a number that *is* on the datasheet.
    """

    part: str
    coil_v: float
    coil_ohm: float
    operate_ms: float
    must_operate_pct: float      # % of nominal coil voltage
    must_release_pct: float
    contact_ohm: float

    @property
    def nominal_a(self) -> float:
        return self.coil_v / self.coil_ohm

    @property
    def operate_a(self) -> float:
        return self.nominal_a * self.must_operate_pct / 100.0

    @property
    def release_a(self) -> float:
        return self.nominal_a * self.must_release_pct / 100.0

    @property
    def inductance_h(self) -> float:
        ratio = self.nominal_a / (self.nominal_a - self.operate_a)
        return self.coil_ohm * (self.operate_ms / 1000.0) / math.log(ratio)

    @property
    def switch_it(self) -> float:
        """Centre current of the hysteresis band, for a SPICE CSW model."""
        return (self.operate_a + self.release_a) / 2.0

    @property
    def switch_ih(self) -> float:
        """Half-width of the hysteresis band."""
        return (self.operate_a - self.release_a) / 2.0

    def coil_ohm_at(self, rise_c: float = 0.0) -> float:
        """Coil resistance *rise_c* degrees above the datasheet's 23 C."""
        return self.coil_ohm * (1.0 + COPPER_TEMPCO * rise_c)

    def settled_a(self, volts: float, rise_c: float = 0.0,
                  series_ohm: float = 0.0) -> float:
        """Steady coil current from *volts*, through *series_ohm* of driver."""
        return volts / (self.coil_ohm_at(rise_c) + series_ohm)

    def margin(self, volts: float, rise_c: float = 0.0,
               series_ohm: float = 0.0) -> float:
        """How far above must-operate the settled current sits, as a fraction.

        Pull-in is set by ampere-turns, so the must-operate *current* stays
        put while a warm coil's resistance rises - which is why heat eats the
        margin from below.
        """
        return self.settled_a(volts, rise_c, series_ohm) / self.operate_a - 1.0

    def pull_in_ms(self, volts: float, rise_c: float = 0.0,
                   series_ohm: float = 0.0) -> float:
        """Time from a step of *volts* until the current reaches must-operate.

        ``inf`` if it never does. At rated voltage this is ``operate_ms`` by
        construction; below it the ramp flattens and the relay is slower.
        """
        ohm = self.coil_ohm_at(rise_c) + series_ohm
        final = volts / ohm
        if final <= self.operate_a:
            return math.inf
        return (self.inductance_h / ohm
                * math.log(final / (final - self.operate_a)) * 1000.0)


#: Resistance of copper rises about 0.393 % per degree C.
COPPER_TEMPCO = 0.00393

#: Omron G6S-2 DC5, from the G6S datasheet's coil table: 178 ohm, 28.1 mA,
#: must-operate 75 % max, must-release 10 % min; operate time 4 ms max and
#: contact resistance 75 mOhm max. Using the maximum operate time makes every
#: timing this module prints the slow corner, not a typical unit.
#: The G6S family is two-pole only, so this one part serves every role - an
#: SPDT job simply leaves pole 2 open.
G6S_2 = RelaySpec(
    part="G6S-2 DC5", coil_v=5.0, coil_ohm=178.0, operate_ms=4.0,
    must_operate_pct=75.0, must_release_pct=10.0, contact_ohm=0.075,
)

#: Through-hole ("PCB terminal") G6S-2: no F or G suffix.
RELAY_FOOTPRINT = "Relay_THT:Relay_DPDT_Omron_G6S-2"

#: The coil driver: Toshiba TBD62083APG, eight DMOS sinks with clamp diodes
#: to COMMON, pin for pin with the ULN2803A in the same DIP-18. Its outputs
#: are resistive - 2.0 ohm typical, 3.25 ohm maximum - so at a coil's 28 mA
#: it drops under 0.1 V. It switches on above 2.5 V in and off below 0.6 V.
DRIVER = "TBD62083APG"
DRIVER_RON = 3.25

#: What the ULN2803A this replaced would cost instead: TI gives 0.9 V
#: collector-emitter saturation, typical, at 100 mA. Kept only so the BOM
#: can say why it is not used.
ULN_VCE_SAT = 0.9

#: Logic high from an ESP32-S3 driving the sink drivers directly. The serial
#: build's 74HCT595s sit on the supply rail and swing to it instead.
GPIO_HIGH = 3.3


# --------------------------------------------------------------------------
# Component list - the single source of truth for netlist and BOM alike
# --------------------------------------------------------------------------


@dataclass
class Part:
    """One line item, with enough detail to net it up and to order it."""

    ref: str                 # K1, R1, D1, U1 ...
    kind: str                # relay / resistor / diode / ic / led / connector
    value: str
    description: str
    footprint: str = ""
    #: (pin name, net name). Pin names follow the part's datasheet, not a
    #: made-up ordering, so the netlist maps onto a real footprint.
    pins: list[tuple[str, str]] = field(default_factory=list)
    manufacturer_part: str = ""


class LadderCircuit:
    """The contact-ladder relay neuron, as parts and nets."""

    #: Logic rail for the ladder and the coils.
    VCC = 5.0

    def __init__(self, spec: RelaySpec = G6S_2, *,
                 input_rank: bool = True, drive: str = "serial") -> None:
        """Build the ladder.

        *input_rank* adds nine relays that latch the pixels and whose contacts
        then energise the weight coils. They compute nothing - the ladder is
        identical without them - but they make the input-latch stage of the
        animation a physical rank you can hear, instead of an implied one.

        *drive* is how the nine coils are reached: "serial" puts two 74HCT595s
        in front of the sink drivers, which is what a CYD needs; "direct" has
        nine GPIO drive the sink drivers straight, which needs a host with the
        pins to spare, such as an ESP32-S3.
        """
        if drive not in ("serial", "direct"):
            raise ValueError(f"drive must be 'serial' or 'direct', got {drive!r}")
        self.spec = spec
        self.border = list(BORDER_INDICES)
        self.input_rank = input_rank
        self.drive = drive
        self.parts: list[Part] = []
        self._build()

    # -- net naming -------------------------------------------------------

    def pixel(self, index: int) -> str:
        """Logic-level pixel *index*, from the host into a sink-driver input."""
        return f"PIX_{PIXEL_NAMES[index]}"

    def input_ref(self, index: int) -> str:
        """Reference designator of the input relay latching pixel *index*."""
        return f"KI{index + 1}"

    def driven_ref(self, index: int) -> str:
        """The relay a sink-driver channel sinks for pixel *index*."""
        return self.input_ref(index) if self.input_rank else RELAY_NAMES[index]

    def sink(self, ref: str) -> str:
        """A sink-driver output: the low side of relay *ref*'s coil."""
        return f"SINK_{ref}"

    def weight_drive(self, index: int) -> str:
        """The high side of a weight coil, fed by its input relay's contact."""
        return f"DRV_{RELAY_NAMES[index]}"

    def rail_a(self, stage: int) -> str:
        """A rail after *stage*; stage 0 is the source end."""
        if stage == 0:
            return "VCC"
        return "ORED" if stage == len(self.border) else f"A{stage}"

    def rail_b(self, stage: int) -> str:
        """B rail after *stage*.

        It starts open ("NC"): nothing can have been missed before the first
        stage. Grounding it instead - which is what the first build did -
        makes the rails fight when they join, and needs diodes to keep them
        apart, which costs the output coil 0.7 V of its drive.
        """
        if stage == 0:
            return "NC"
        return "ORED" if stage == len(self.border) else f"B{stage}"

    # -- construction -----------------------------------------------------

    def _build(self) -> None:
        spec = self.spec
        add = self.parts.append
        unused = ("NC", "NC", "NC")

        def relay(ref: str, description: str, coil: tuple[str, str],
                  pole1: tuple[str, str, str],
                  pole2: tuple[str, str, str] = unused) -> None:
            """One G6S-2; each pole is (COM, NO, NC)."""
            pins = [("COIL+", coil[0]), ("COIL-", coil[1])]
            for n, (com, no, nc) in enumerate((pole1, pole2), start=1):
                pins += [(f"P{n}_COM", com), (f"P{n}_NO", no), (f"P{n}_NC", nc)]
            add(Part(ref=ref, kind="relay", value=spec.part,
                     description=description, footprint=RELAY_FOOTPRINT,
                     manufacturer_part=spec.part, pins=pins))

        def weight_coil(index: int) -> tuple[str, str]:
            """(COIL+, COIL-) for a weight relay.

            With an input rank the input relay's contact switches the high
            side; without one a sink driver takes the low side directly.
            """
            if self.input_rank:
                return self.weight_drive(index), "GND"
            return "VCC", self.sink(RELAY_NAMES[index])

        # --- the input rank: nine relays that latch the frame -------------
        if self.input_rank:
            for index in range(N_INPUTS):
                ref = self.input_ref(index)
                relay(ref,
                      f"DPDT signal relay - input latch for pixel "
                      f"{PIXEL_NAMES[index]}; a sink driver takes its coil, and "
                      f"its NO contact passes VCC to the "
                      f"{RELAY_NAMES[index]} coil",
                      coil=("VCC", self.sink(ref)),
                      pole1=("VCC", self.weight_drive(index), "NC"))

        # --- the eight border relays -------------------------------------
        for stage, index in enumerate(self.border, start=1):
            b_in = self.rail_b(stage - 1)
            relay(RELAY_NAMES[index],
                  f"DPDT signal relay - border pixel {PIXEL_NAMES[index]}, "
                  f"ladder stage {stage}",
                  coil=weight_coil(index),
                  pole1=(self.rail_a(stage - 1), self.rail_a(stage),
                         self.rail_b(stage)),
                  # The first stage has no B rail coming in, so pole 2 idles.
                  pole2=(unused if b_in == "NC"
                         else (b_in, self.rail_b(stage), "NC")))

        # --- the centre relay, whose NC contact vetoes the result --------
        relay(RELAY_NAMES[CENTER_INDEX],
              f"DPDT signal relay - centre pixel {PIXEL_NAMES[CENTER_INDEX]}; "
              f"its pole-1 NC contact breaks the ladder when the centre is lit",
              coil=weight_coil(CENTER_INDEX),
              pole1=("ORED", "NC", "OUT_DRIVE"))

        # --- output relay -------------------------------------------------
        relay("K10",
              "DPDT signal relay - output latch / lamp driver; pole 2 is "
              "spare, and can give the host a readback contact",
              coil=("OUT_DRIVE", "GND"),
              pole1=("VCC", "LED_A", "NC"))

        # --- flyback clamps -----------------------------------------------
        # The sink drivers clamp only the coils they sink, through COMMON. A coil
        # a relay *contact* switches gets nothing from them, and without a
        # diode its collapsing field arcs across that contact on every
        # release - on the ladder, that is the logic eroding itself.
        switched = [p for p in self.parts
                    if p.kind == "relay" and dict(p.pins)["COIL-"] == "GND"]
        for n, part in enumerate(switched, start=1):
            add(Part(ref=f"D{n}", kind="diode", value="1N4148",
                     description=f"flyback clamp - across the {part.ref} coil, "
                                 "which a contact switches",
                     footprint="Diode_THT:D_DO-35_SOD27",
                     manufacturer_part="1N4148",
                     pins=[("A", "GND"), ("K", dict(part.pins)["COIL+"])]))

        add(Part(ref="R1", kind="resistor", value="100k",
                 description="pull-down on the ladder output, so an undriven "
                             "ladder reads as a clean low",
                 footprint="Resistor_THT:R_Axial_DIN0207",
                 pins=[("1", "ORED"), ("2", "GND")]))

        # --- indicator ----------------------------------------------------
        add(Part(ref=f"D{len(switched) + 1}", kind="led", value="LED green",
                 description='indicator - lit = the frame reads as the digit "0"',
                 footprint="LED_THT:LED_D5.0mm",
                 pins=[("A", "LED_A"), ("K", "LED_K")]))
        add(Part(ref="R2", kind="resistor", value="330",
                 description="LED series resistor",
                 footprint="Resistor_THT:R_Axial_DIN0207",
                 pins=[("1", "LED_K"), ("2", "GND")]))

        # --- coil drivers ---------------------------------------------------
        # Nine channels either way: with an input rank the host still
        # energises nine coils, they are just the latches rather than the
        # weights. The rank costs relays, not host pins. Channel n carries
        # pixel n; U2 uses only its first.
        for n in (1, 2):
            channels = [(n - 1) * 8 + k for k in range(8)]
            pins = [(f"I{k + 1}", self.pixel(c) if c < N_INPUTS else "NC")
                    for k, c in enumerate(channels)]
            pins += [(f"O{k + 1}",
                      self.sink(self.driven_ref(c)) if c < N_INPUTS else "NC")
                     for k, c in enumerate(channels)]
            pins += [("COMMON", "VCC"), ("GND", "GND")]
            add(Part(ref=f"U{n}", kind="ic", value=DRIVER,
                     description=f"DMOS sink driver bank {n} of 2 - sinks "
                                 "each coil's low side through at most "
                                 f"{DRIVER_RON:g} ohm; COMMON on VCC returns "
                                 "the flyback through its clamps. Pin for pin "
                                 "with a ULN2803A, without its 0.9 V drop",
                     footprint="Package_DIP:DIP-18_W7.62mm",
                     manufacturer_part=DRIVER, pins=pins))

        if self.drive == "serial":
            # HCT, not HC: the ESP32 drives 3.3 V logic, and a 5 V HC input
            # wants 3.5 V for a guaranteed high. HCT switches at 2 V.
            for n, (ser_in, ser_out) in zip((3, 4), (("SER", "SER_CHAIN"),
                                                     ("SER_CHAIN", "NC"))):
                first = (n - 3) * 8
                outputs = [(f"Q{letter}",
                            self.pixel(first + k) if first + k < N_INPUTS
                            else "NC")
                           for k, letter in enumerate("ABCDEFGH")]
                add(Part(ref=f"U{n}", kind="ic", value="74HCT595",
                         description=f"shift register {n - 2} of 2 - three "
                                     "host pins drive sixteen channels. OE is "
                                     "tied low, so until the host clocks in "
                                     "its first frame the outputs are "
                                     "undefined and a relay may clack at "
                                     "power-on",
                         footprint="Package_DIP:DIP-16_W7.62mm",
                         manufacturer_part="SN74HCT595N",
                         pins=([("SER", ser_in), ("SRCLK", "SRCLK"),
                                ("RCLK", "RCLK"), ("SRCLR", "VCC"),
                                ("OE", "GND")] + outputs
                               + [("QH'", ser_out),
                                  ("VCC", "VCC"), ("GND", "GND")])))

        # --- supply decoupling --------------------------------------------
        add(Part(ref="C1", kind="capacitor", value="470u",
                 description="bulk reservoir - absorbs the coil inrush when "
                             "nine armatures pull in together",
                 footprint="Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
                 pins=[("1", "VCC"), ("2", "GND")]))
        for n in range(2, 6):
            add(Part(ref=f"C{n}", kind="capacitor", value="100n",
                     description="decoupling",
                     footprint="Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
                     pins=[("1", "VCC"), ("2", "GND")]))

        if self.drive == "serial":
            add(Part(ref="J1", kind="connector", value="Conn_01x05",
                     description="host (ESP32 CYD) - VCC, GND and three GPIO: "
                                 "serial data, shift clock, latch clock",
                     footprint="Connector_PinHeader_2.54mm:"
                               "PinHeader_1x05_P2.54mm",
                     pins=[("1", "VCC"), ("2", "GND"), ("3", "SER"),
                           ("4", "SRCLK"), ("5", "RCLK")]))
        else:
            add(Part(ref="J1", kind="connector", value="Conn_01x11",
                     description="host (ESP32-S3) - VCC, GND and nine GPIO, "
                                 "one per pixel, straight into the sink drivers",
                     footprint="Connector_PinHeader_2.54mm:"
                               "PinHeader_1x11_P2.54mm",
                     pins=([("1", "VCC"), ("2", "GND")]
                           + [(str(n + 3), self.pixel(n))
                              for n in range(N_INPUTS)])))
        add(Part(ref="J2", kind="connector", value="Conn_01x02",
                 description="supply - 5 V 2 A input",
                 footprint="TerminalBlock:TerminalBlock_bornier-2_P5.08mm",
                 pins=[("1", "VCC"), ("2", "GND")]))

    # -- summaries --------------------------------------------------------

    def relay_count(self) -> int:
        return sum(1 for p in self.parts if p.kind == "relay")

    def coil_current_ma(self) -> float:
        return self.relay_count() * self.spec.nominal_a * 1000.0

    def by_value(self) -> dict[tuple[str, str], list[Part]]:
        """Group parts for *ordering*: same value and footprint is one line.

        Deliberately not grouped by description - every border relay has a
        different role ("stage 3", "stage 4") but they are all the same part,
        and a BOM that lists them separately is useless at a distributor.
        """
        groups: dict[tuple[str, str], list[Part]] = {}
        for part in self.parts:
            groups.setdefault((part.value, part.footprint), []).append(part)
        return groups

    def nets(self) -> dict[str, list[str]]:
        """Every net and the ``REF-PIN`` endpoints on it; "NC" is not a net."""
        nets: dict[str, list[str]] = {}
        for part in self.parts:
            for pin, net in part.pins:
                if net not in ("NC", ""):
                    nets.setdefault(net, []).append(f"{part.ref}-{pin}")
        return nets

    def relays(self) -> list[Part]:
        return [p for p in self.parts if p.kind == "relay"]

    def drivers(self) -> list[Part]:
        return [p for p in self.parts if p.value == DRIVER]


# --------------------------------------------------------------------------
# Checking the component list - no simulator needed
# --------------------------------------------------------------------------


def single_pin_nets(circuit: LadderCircuit) -> list[str]:
    """Nets with one endpoint: a pin wired to nothing.

    These used to be dropped silently on the way into the Protel netlist,
    which is how eighteen unconnected coils reached the Altium schematic
    looking finished.
    """
    return sorted(net for net, pins in circuit.nets().items() if len(pins) < 2)


def unclamped_coils(circuit: LadderCircuit) -> list[str]:
    """Relays whose coil has no flyback path.

    A coil is covered if a sink driver takes it (the clamp returns through
    COMMON) or if a diode sits across its two terminals.
    """
    sunk = {pins[f"O{k}"] for u in circuit.drivers()
            for pins in [dict(u.pins)] for k in range(1, 9)}
    across = {frozenset((dict(d.pins)["A"], dict(d.pins)["K"]))
              for d in circuit.parts if d.kind == "diode"}
    bare = []
    for relay in circuit.relays():
        pins = dict(relay.pins)
        coil = frozenset((pins["COIL+"], pins["COIL-"]))
        if pins["COIL-"] not in sunk and coil not in across:
            bare.append(relay.ref)
    return bare


class ShortCircuit(RuntimeError):
    """Closed contacts join VCC to GND."""


def energised(circuit: LadderCircuit, bits: Sequence[int]) -> set[str]:
    """Which relays end up energised for *bits*, evaluated contact by contact.

    This reads the component list itself, not a model of it: a sink driver
    whose input is high ties its output to GND, every contact joins its
    common to NO or NC according to the coil, and a coil is energised when
    its two ends reach VCC and GND. Iterated until nothing changes, which
    takes one pass per rank.
    """
    high = {circuit.pixel(i) for i in range(N_INPUTS) if bits[i]}
    relays = circuit.relays()
    on: set[str] = set()
    for _ in range(len(relays) + 2):
        parent: dict[str, str] = {}

        def find(net: str) -> str:
            parent.setdefault(net, net)
            while parent[net] != net:
                parent[net] = parent[parent[net]]
                net = parent[net]
            return net

        def join(a: str, b: str) -> None:
            if "NC" not in (a, b):
                parent[find(a)] = find(b)

        for u in circuit.drivers():
            pins = dict(u.pins)
            for k in range(1, 9):
                if pins[f"I{k}"] in high:
                    join(pins[f"O{k}"], "GND")
        for relay in relays:
            pins = dict(relay.pins)
            throw = "NO" if relay.ref in on else "NC"
            for n in (1, 2):
                join(pins[f"P{n}_COM"], pins[f"P{n}_{throw}"])
        if find("VCC") == find("GND"):
            raise ShortCircuit(
                f"{''.join(map(str, bits))}: closed contacts short VCC to GND")

        now = {r.ref for r in relays
               if find(dict(r.pins)["COIL+"]) == find("VCC")
               and find(dict(r.pins)["COIL-"]) == find("GND")}
        if now == on:
            return on
        on = now
    raise RuntimeError(f"{''.join(map(str, bits))}: the relays never settle")


def check_circuit(circuit: LadderCircuit,
                  reference: Callable[[Sequence[int]], bool] = is_zero_pattern,
                  ) -> list[str]:
    """Everything that makes the component list unbuildable; empty if none.

    One-pin nets, coils with no flyback path, a short through the contacts,
    and - over all 512 inputs - any pattern where the output relay disagrees
    with *reference* (the ground-truth rule by default; ``main.py
    --self-test`` passes the trained neuron).
    """
    problems = [f"one-pin net {net}: {circuit.nets()[net][0]} connects to "
                f"nothing" for net in single_pin_nets(circuit)]
    problems += [f"{ref} coil has no flyback path"
                 for ref in unclamped_coils(circuit)]
    wrong = 0
    for bits in product((0, 1), repeat=N_INPUTS):
        try:
            fired = "K10" in energised(circuit, bits)
        except (ShortCircuit, RuntimeError) as error:
            problems.append(str(error))
            break
        wrong += fired != bool(reference(bits))
    if wrong:
        problems.append(f"output relay disagrees with the reference on "
                        f"{wrong} of 512 inputs")
    return problems


# --------------------------------------------------------------------------
# Drive margin and timing - straight from the coil model
# --------------------------------------------------------------------------


def coil_drives(circuit: LadderCircuit, vcc: float | None = None,
                rise_c: float = 0.0) -> list[dict]:
    """One row per kind of coil drive: what it sees, and how it copes.

    The sink driver costs its on-resistance, taken at the datasheet
    maximum; a contact costs next to nothing (0.075 ohm against 178), so
    contact resistance is left out here - the SPICE netlist includes it.
    """
    vcc = circuit.VCC if vcc is None else vcc
    spec = circuit.spec
    first, last = circuit.driven_ref(0), circuit.driven_ref(N_INPUTS - 1)
    rows = [
        ("sink driver", f"{first}-{last}",
         "input rank" if circuit.input_rank else "weight rank", DRIVER_RON),
    ]
    if circuit.input_rank:
        rows.append(("contact", f"{RELAY_NAMES[0]}-{RELAY_NAMES[-1]}",
                     "weight rank", 0.0))
    rows.append(("ladder", "K10", "output relay", 0.0))
    out = []
    for driver, refs, rank, series in rows:
        amps = spec.settled_a(vcc, rise_c, series)
        out.append({"driver": driver, "refs": refs, "rank": rank,
                    "volts": amps * spec.coil_ohm_at(rise_c),
                    "ma": amps * 1000.0,
                    "margin": spec.margin(vcc, rise_c, series),
                    "pull_in_ms": spec.pull_in_ms(vcc, rise_c, series)})
    return out


def rank_timings(circuit: LadderCircuit, vcc: float | None = None,
                 rise_c: float = 0.0) -> list[tuple[str, float]]:
    """(milestone, ms after the host drives) for each rank, in series.

    Each rank's coil cannot start charging until the rank before it has
    closed, so the delays add. These are the slow-corner figures, because
    the coil inductance is solved from the datasheet's *maximum* operate
    time.
    """
    t = 0.0
    out = []
    for row in coil_drives(circuit, vcc, rise_c):
        t += row["pull_in_ms"]
        label = {"input rank": "Input relays close",
                 "weight rank": "Weight relays close",
                 "output relay": "Output relay pulls in"}[row["rank"]]
        out.append((label, t))
    return out


def format_ms(ms: float) -> str:
    return "never" if math.isinf(ms) else f"{ms:.2f} ms"


# --------------------------------------------------------------------------
# SPICE
# --------------------------------------------------------------------------


def spice_netlist(circuit: LadderCircuit, pattern: Sequence[int],
                  settle_ms: float = 40.0, *, vcc: float | None = None,
                  coil_rise_c: float = 0.0) -> str:
    """Emit a runnable LTspice netlist for *pattern*, part by part.

    Generated from ``circuit.parts``: every relay, diode, resistor, capacitor
    and sink-driver channel in the BOM appears here, and nothing else does
    except the stimulus and the simulator's bookkeeping, each marked as such.
    The 74HCT595s and the connectors are logic and wiring, so the pixel nets
    they would drive become ideal sources instead.

    Each relay coil is an ``L`` + ``R`` whose current, sensed by a 0 V
    source, drives current-controlled contacts with datasheet hysteresis, so
    pull-in *emerges* from the L/R ramp rather than being asserted. *vcc* and
    *coil_rise_c* move the supply and the coil temperature for corner runs;
    the must-operate current stays where the datasheet puts it.
    """
    spec = circuit.spec
    vcc = circuit.VCC if vcc is None else vcc
    coil_ohm = spec.coil_ohm_at(coil_rise_c)
    logic_high = vcc if circuit.drive == "serial" else GPIO_HIGH
    used: set[str] = set()
    lines: list[str] = []
    w = lines.append

    def node(net: str) -> str:
        if net == "GND":
            return "0"
        used.add(net)
        return net

    def element(letter: str, ref: str) -> str:
        """A SPICE name for *ref*: D1 is already a diode, K1 is not."""
        return ref if ref.upper().startswith(letter) else letter + ref

    w("* Relay neural accelerator - contact ladder")
    w(f"* Generated by circuit_export.py from the component list. Pattern: "
      f"{''.join(str(b) for b in pattern)}")
    for row in bits_to_ascii(pattern, on="#", off=".").splitlines():
        w(f"*   {row}")
    w(f"* Expected: {'DIGIT 0' if is_zero_pattern(pattern) else 'NOT a 0'}")
    w("*")
    w(f"* Relay: {spec.part}  coil {coil_ohm:.1f} ohm"
      + (f" (+{coil_rise_c:g} C)" if coil_rise_c else "")
      + f", L = {spec.inductance_h:.4f} H solved from a "
        f"{spec.operate_ms:g} ms operate time")
    w(f"* Supply {vcc:g} V")
    w("")

    # ---- models ---------------------------------------------------------
    # Contacts are voltage-controlled switches driven by a behavioural node
    # carrying the coil current (1 A -> 1 V), so Vt/Vh come straight from
    # the must-operate and must-release currents.
    w(f"* NO closes above {spec.operate_a * 1000:.1f} mA, drops out below "
      f"{spec.release_a * 1000:.1f} mA. NC is the same contact, read inverted.")
    w(".model RLY_NO SW(Ron={0:g} Roff=100Meg Vt={1:.6f} Vh={2:.6f})".format(
        spec.contact_ohm, spec.switch_it, spec.switch_ih))
    w(".model RLY_NC SW(Ron={0:g} Roff=100Meg Vt={1:.6f} Vh={2:.6f})".format(
        spec.contact_ohm, -spec.switch_it, spec.switch_ih))
    w(".model D1N4148 D(Is=2.5n Rs=0.6 N=1.7 Cjo=4p)")
    w(".model DLED D(Is=1e-20 N=2 Rs=5)")
    w(f"* {DRIVER} channel: a DMOS sink, {DRIVER_RON:g} ohm on (datasheet "
      f"max); guaranteed on above 2.5 V in, off below 0.6 V")
    w(f".model DRV_IN SW(Ron={DRIVER_RON:g} Roff=100Meg Vt=1.5 Vh=0.1)")
    w("")
    w(f"VCC VCC 0 DC {vcc:g}")
    w("")

    # ---- stimulus -------------------------------------------------------
    source = ("the 74HCT595 outputs, on the supply rail"
              if circuit.drive == "serial" else "ESP32-S3 GPIO, at 3.3 V")
    w(f"* --- stimulus: the pixel nets step at 1 ms ({source}) ---")
    for i in range(N_INPUTS):
        w(f".param P{i}={int(pattern[i])}")
    for i in range(N_INPUTS):
        net = circuit.pixel(i)
        w(f"V{net} {node(net)} 0 PWL(0 0 1m 0 1.001m {{{logic_high:g}*P{i}}})")
    w("")

    # ---- every part ------------------------------------------------------
    for part in circuit.parts:
        pins = dict(part.pins)
        ref = part.ref
        w(f"* {ref} {part.value} - {part.description}")
        if part.kind == "relay":
            w(f"L{ref} {node(pins['COIL+'])} {ref}_M {spec.inductance_h:.5f}")
            w(f"R{ref} {ref}_M {ref}_S {coil_ohm:.3f}")
            w(f"VS{ref} {ref}_S {node(pins['COIL-'])} 0")
            # Coil current as a voltage, so the contacts can be switched by it.
            w(f"BI{ref} I_{ref} 0 V=I(VS{ref})")
            for n in (1, 2):
                com = pins[f"P{n}_COM"]
                if com == "NC":
                    continue
                for throw, control, model in (("NO", f"I_{ref} 0", "RLY_NO"),
                                              ("NC", f"0 I_{ref}", "RLY_NC")):
                    other = pins[f"P{n}_{throw}"]
                    if other != "NC":
                        w(f"S{ref}_{n}{throw} {node(com)} {node(other)} "
                          f"{control} {model}")
        elif part.kind in ("diode", "led"):
            model = "DLED" if part.kind == "led" else "D1N4148"
            w(f"{element('D', ref)} {node(pins['A'])} {node(pins['K'])} {model}")
        elif part.kind in ("resistor", "capacitor"):
            letter = "R" if part.kind == "resistor" else "C"
            w(f"{element(letter, ref)} {node(pins['1'])} {node(pins['2'])} "
              f"{part.value}")
        elif part.value == DRIVER:
            # Per channel: a resistive switch to GND, and the clamp diode
            # from the output back to COMMON.
            for k in range(1, 9):
                inp, out = pins[f"I{k}"], pins[f"O{k}"]
                if "NC" in (inp, out):
                    continue
                ch = f"{ref}_{k}"
                w(f"S{ch} {node(out)} {node(pins['GND'])} {node(inp)} 0 DRV_IN")
                w(f"D{ch} {node(out)} {node(pins['COMMON'])} D1N4148")
        else:
            w("*   not simulated: "
              + ("logic, stood in for by the pixel sources above"
                 if part.kind == "ic" else "wiring only"))
    w("")

    # ---- bookkeeping ----------------------------------------------------
    w("* --- simulation only: a DC path from every net to ground, so an open")
    w("* contact reads as 0 V rather than wherever 100 Meg of switch leakage")
    w("* happens to divide. 1 Meg is invisible next to a 178 ohm coil.")
    for net in sorted(used - {"VCC"}):
        w(f"RPD_{net} {net} 0 1Meg")
    w("")

    # ---- analysis -------------------------------------------------------
    # Gear integration. Trapezoidal is LTspice's default and rings when an
    # ideal switch slams a voltage across an inductor: closing the ladder
    # produced a one-sample 29 mA spike on the output coil, which is enough
    # to fool a .meas WHEN into reporting pull-in 4.5 ms early.
    at = f"{settle_ms * 0.9:g}m"
    last = RELAY_NAMES[circuit.border[-1]]
    w(".options method=gear")
    w(f".tran 0 {settle_ms:g}m 0 10u")
    w("")
    w("* Verdict, and every coil's settled current.")
    w(f".meas TRAN out_v FIND V(OUT_DRIVE) AT {at}")
    for relay in circuit.relays():
        w(f".meas TRAN i_{relay.ref.lower()} FIND I(VS{relay.ref}) AT {at}")
    w("* Which rail delivered it. The last stage passes A straight on; B is")
    w("* carried forward, or spilled from A by a miss at this very stage.")
    w(f".meas TRAN rail_a FIND I(S{last}_1NO) AT {at}")
    w(f".meas TRAN rail_b1 FIND I(S{last}_1NC) AT {at}")
    w(f".meas TRAN rail_b2 FIND I(S{last}_2NO) AT {at}")
    w("* Timing, rank by rank. RISE=LAST, not RISE=1, so a residual switching")
    w("* transient cannot pass for a coil genuinely reaching pull-in.")
    lit = next((i for i in range(N_INPUTS) if pattern[i]), None)
    if lit is not None:
        if circuit.input_rank:
            w(f".meas TRAN t_input WHEN I(VS{circuit.input_ref(lit)})="
              f"{spec.operate_a:.5f} RISE=LAST")
        w(f".meas TRAN t_weight WHEN I(VS{RELAY_NAMES[lit]})="
          f"{spec.operate_a:.5f} RISE=LAST")
    w(f".meas TRAN t_output WHEN I(VSK10)={spec.operate_a:.5f} RISE=LAST")
    w("")
    w(".end")
    return "\n".join(lines) + "\n"


def run_ltspice(netlist: Path, executable: Path | None = None) -> dict:
    """Run *netlist* through LTspice in batch mode and parse its .log.

    ``.meas`` results land in the log as plain text, which avoids having to
    decode LTspice's binary ``.raw`` format just to read four numbers.
    """
    exe = executable or find_ltspice()
    if exe is None:
        raise FileNotFoundError("LTspice not found")

    log = netlist.with_suffix(".log")
    if log.exists():
        log.unlink()
    subprocess.run([str(exe), "-b", "-Run", str(netlist)],
                   capture_output=True, timeout=300)
    if not log.exists():
        raise RuntimeError(f"LTspice produced no log for {netlist.name}")

    text = log.read_text(encoding="utf-8", errors="replace")
    results: dict[str, float] = {}
    failed: list[str] = []

    # LTspice writes two shapes, and they mean different things:
    #   FIND:  out_v: V(OUT_DRIVE)=4.25 at 0.036     <- want the value
    #   WHEN:  t_settle: I(VSK10)=0.020  AT 0.004    <- want the TIME, and
    #                                                   0.020 is the target
    # Matching naively after the first '=' silently returns the threshold
    # instead of the answer, so the WHEN form is handled first.
    for line in text.splitlines():
        head = re.match(r"^(\w+):\s*(.*)$", line)
        if not head:
            continue
        name, body = head.group(1).lower(), head.group(2)
        when = re.search(r"\bAT\s+([-\d.eE+]+)", body)          # uppercase AT
        if when:
            value = when.group(1)
        else:
            found = re.search(r"=\s*([-\d.eE+]+)", body)
            if not found:
                continue
            value = found.group(1)
        try:
            results[name] = float(value)
        except ValueError:
            continue
    for match in re.finditer(r'Measurement "(\w+)" FAIL', text):
        failed.append(match.group(1).lower())

    if not results and not failed:
        raise RuntimeError(f"no .meas results parsed from {log.name} - "
                           f"did the simulation error out?")
    return {"results": results, "failed": failed, "log": text}


def find_ltspice() -> Path | None:
    """Locate LTspice: the ADI build first, then the older Linear one."""
    candidates = [
        Path.home() / "AppData/Local/Programs/ADI/LTspice/LTspice.exe",
        Path("C:/Program Files/ADI/LTspice/LTspice.exe"),
        Path("C:/Program Files/LTC/LTspiceXVII/XVIIx64.exe"),
        Path("C:/Program Files (x86)/LTC/LTspiceIV/scad3.exe"),
    ]
    for path in candidates:
        if path.exists():
            return path
    found = shutil.which("ltspice") or shutil.which("ngspice")
    return Path(found) if found else None


# --------------------------------------------------------------------------
# LTspice schematic
# --------------------------------------------------------------------------

#: Pin offsets for the stock symbols, read from the installed library when it
#: can be found and falling back to these (stable across LTspice versions).
FALLBACK_PINS: dict[str, dict[str, tuple[int, int]]] = {
    "sw": {"A": (0, 16), "B": (0, 96), "NC+": (-48, 80), "NC-": (-48, 32)},
    "res": {"A": (16, 16), "B": (16, 96)},
    "ind": {"A": (16, 16), "B": (16, 96)},
    "voltage": {"+": (0, 16), "-": (0, 96)},
    "diode": {"+": (16, 0), "-": (16, 64)},
}


def symbol_pins(name: str) -> dict[str, tuple[int, int]]:
    """Pin offsets for a stock LTspice symbol, preferring the real .asy."""
    for root in (Path.home() / "AppData/Local/LTspice/lib/sym",
                 Path.home() / "Documents/LTspice/lib/sym"):
        asy = root / f"{name}.asy"
        if not asy.exists():
            continue
        pins: dict[str, tuple[int, int]] = {}
        pending: tuple[int, int] | None = None
        for line in asy.read_text(errors="replace").splitlines():
            if line.startswith("PIN "):
                parts = line.split()
                pending = (int(parts[1]), int(parts[2]))
            elif line.startswith("PINATTR PinName") and pending is not None:
                pins[line.split(maxsplit=2)[2].strip()] = pending
                pending = None
        if pins:
            return pins
    return FALLBACK_PINS[name]


class AscBuilder:
    """Assembles an LTspice ``.asc`` file with pin-accurate placement."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.max_x = 0
        self.max_y = 0

    def _touch(self, x: int, y: int) -> None:
        self.max_x = max(self.max_x, x)
        self.max_y = max(self.max_y, y)

    def place(self, symbol: str, x: int, y: int, ref: str,
              value: str | None = None) -> dict[str, tuple[int, int]]:
        """Drop *symbol* at (x, y); returns absolute coordinates of its pins."""
        self.lines.append(f"SYMBOL {symbol} {x} {y} R0")
        self.lines.append(f"SYMATTR InstName {ref}")
        if value is not None:
            self.lines.append(f"SYMATTR Value {value}")
        pins = {name: (x + dx, y + dy)
                for name, (dx, dy) in symbol_pins(symbol).items()}
        for px, py in pins.values():
            self._touch(px, py)
        return pins

    def wire(self, a: tuple[int, int], b: tuple[int, int]) -> None:
        self.lines.append(f"WIRE {a[0]} {a[1]} {b[0]} {b[1]}")
        self._touch(*a)
        self._touch(*b)

    def flag(self, at: tuple[int, int], name: str) -> None:
        self.lines.append(f"FLAG {at[0]} {at[1]} {name}")
        self._touch(*at)

    def text(self, at: tuple[int, int], body: str, directive: bool = False) -> None:
        marker = "!" if directive else ";"
        self.lines.append(f"TEXT {at[0]} {at[1]} Left 2 {marker}{body}")
        self._touch(*at)

    def render(self) -> str:
        header = ["Version 4",
                  f"SHEET 1 {self.max_x + 400} {self.max_y + 400}"]
        return "\n".join(header + self.lines) + "\n"


def ltspice_schematic(circuit: LadderCircuit, pattern: Sequence[int],
                      settle_ms: float = 40.0) -> str:
    """Draw the contact ladder as a schematic LTspice can open *and* run.

    Only the contact network is drawn - that is the part you have to look at
    to wire the thing up. The rest of the generated netlist - coils,
    sink drivers, clamps and the output stage - rides along as SPICE
    directives, because drawing two driver arrays would add sixty symbols
    and explain nothing. The drawn switches carry the netlist's own element
    names, which is how the directives know to leave them out.
    """
    asc = AscBuilder()
    x_a, x_c, x_b = 400, 720, 1040
    y_step, y_top = 192, 160

    asc.text((64, 32), "Relay neural accelerator - contact ladder")
    asc.text((64, 64), "A rail = no border pixel missed   "
                       "B rail = exactly one missed")
    asc.text((64, 96), "Coils, drivers, clamps and the output stage are the "
                       "SPICE directives to the right.")

    for stage, index in enumerate(circuit.border, start=1):
        name = RELAY_NAMES[index]
        y = y_top + (stage - 1) * y_step
        sense = f"I_{name}"

        sw_a = asc.place("sw", x_a, y, f"S{name}_1NO", "RLY_NO")
        sw_c = asc.place("sw", x_c, y, f"S{name}_1NC", "RLY_NC")
        controls = [(sw_a, False), (sw_c, True)]

        # A_in feeds pole 1's common, which reaches either A_out or B_out.
        asc.wire(sw_a["A"], sw_c["A"])
        if stage == 1:
            asc.wire(sw_a["A"], (x_a, y - 48))
            asc.flag((x_a, y - 48), "VCC")
            # No B rail enters the first stage, so its pole 2 idles and is
            # not drawn: the spill from A is where B begins.
            asc.wire(sw_c["B"], (x_b, y + 96))
        else:
            sw_b = asc.place("sw", x_b, y, f"S{name}_2NO", "RLY_NO")
            controls.append((sw_b, False))
            # B_out is the junction of "a new miss" and "a miss carried".
            asc.wire(sw_c["B"], sw_b["B"])
            asc.wire((x_a, y - y_step + 96), sw_a["A"])
            asc.wire((x_b, y - y_step + 96), sw_b["A"])

        # Control: NO switches follow the coil current, NC switches invert it.
        for pins, inverted in controls:
            hi, lo = ("NC-", "NC+") if inverted else ("NC+", "NC-")
            asc.flag(pins[hi], sense)
            asc.flag(pins[lo], "0")

        asc.text((x_b + 120, y + 40),
                 f"{name} / {PIXEL_NAMES[index]}  (stage {stage})")

    # --- tail: the two rails are one net, the ladder output --------------
    y_end = y_top + len(circuit.border) * y_step
    for x in (x_a, x_b):
        asc.wire((x, y_end - y_step + 96), (x, y_end - 32))
        asc.flag((x, y_end - 32), circuit.rail_a(len(circuit.border)))

    # --- everything that is not contact logic, as directives -------------
    drawn = tuple(f"S{RELAY_NAMES[i]}_" for i in circuit.border)
    directives = [line.strip() for line in
                  spice_netlist(circuit, pattern, settle_ms).splitlines()
                  if line.strip()
                  and not line.strip().startswith(("*", ".end"))
                  and not line.strip().startswith(drawn)]
    dx, dy = x_b + 480, 160
    for n, directive in enumerate(directives):
        asc.text((dx, dy + n * 24), directive, directive=True)
    return asc.render()


# --------------------------------------------------------------------------
# Bill of materials
# --------------------------------------------------------------------------

#: Supply and coil-temperature corners the BOM reports: nominal, a 5 %
#: low supply, a coil 30 C above the datasheet's 23 C, and both at once.
CORNERS: tuple[tuple[float, float], ...] = (
    (5.0, 0.0), (4.75, 0.0), (5.0, 30.0), (4.75, 30.0))


def relay_breakdown(circuit: LadderCircuit) -> str:
    """Human-readable split of the relay count, counted from the parts."""
    roles = [f"{N_INPUTS} input"] if circuit.input_rank else []
    roles += [f"{len(circuit.border)} border", "1 centre", "1 output"]
    return " + ".join(roles) + f", all {circuit.spec.part}"


def drive_rows(circuit: LadderCircuit) -> list[str]:
    """Markdown rows: what each rank's coils see at the nominal supply."""
    rows = ["| Rank | Driven by | Coil sees | Coil current | Margin | "
            "Pull-in |",
            "|---|---|---:|---:|---:|---:|"]
    for r in coil_drives(circuit):
        rows.append(f"| {r['rank']} ({r['refs']}) | {r['driver']} | "
                    f"{r['volts']:.2f} V | {r['ma']:.1f} mA | "
                    f"{r['margin'] * 100:+.1f} % | "
                    f"{format_ms(r['pull_in_ms'])} |")
    return rows


def corner_rows(circuit: LadderCircuit) -> list[tuple[str, str, str, str]]:
    """(corner, weakest rank, its margin, input to output) per corner."""
    rows = []
    for vcc, rise in CORNERS:
        weakest = min(coil_drives(circuit, vcc, rise),
                      key=lambda r: r["margin"])
        total = rank_timings(circuit, vcc, rise)[-1][1]
        rows.append((f"{vcc:.2f} V, coil {23 + rise:.0f} C", weakest["rank"],
                     f"{weakest['margin'] * 100:+.1f} %", format_ms(total)))
    return rows


def bom_markdown(circuit: LadderCircuit) -> str:
    """Itemised BOM, grouped for ordering, derived from the component list."""
    spec = circuit.spec
    lines = [
        "# Relay Neural Accelerator - Bill of Materials",
        "",
        "Contact-ladder build of a 3x3 digit-\"0\" detector.",
        "Generated by `circuit_export.py` from the same component list that "
        "produces the SPICE netlist, the Protel netlist and the Altium "
        "schematic, so this cannot drift from the circuit.",
        "",
        "## Summary",
        "",
        "| | |",
        "|---|---|",
        f"| Relays | **{circuit.relay_count()}** "
        f"({relay_breakdown(circuit)}) |",
        f"| Logic rail | {circuit.VCC:g} V |",
        f"| Coil current, all relays energised | "
        f"{circuit.coil_current_ma():.0f} mA |",
        "| Recommended supply | 5 V, 2 A |",
        "| Precision resistors | none - the ladder is contacts only |",
        "| Calibration | none |",
        "| Checked | contact by contact over all 512 inputs, no one-pin "
        "nets, every coil clamped - the export refuses to write otherwise |",
        "",
        "## Order list",
        "",
        "| Qty | Value | Part | Refs | Footprint | Purpose |",
        "|----:|-------|------|------|-----------|---------|",
    ]
    for (value, footprint), parts in circuit.by_value().items():
        refs = ", ".join(p.ref for p in parts)
        mpn = parts[0].manufacturer_part or "-"
        role = parts[0].description.split(" - ")[0]
        lines.append(f"| {len(parts)} | `{value}` | {mpn} | {refs} | "
                     f"`{footprint}` | {role} |")

    lines += [
        "",
        "## What each reference designator does",
        "",
        "| Ref | Part | Role |",
        "|-----|------|------|",
    ]
    for part in circuit.parts:
        lines.append(f"| `{part.ref}` | {part.value} | {part.description} |")

    lines += [
        "",
        "## Relay specification",
        "",
        f"`{spec.part}`, from Omron's G6S datasheet - the numbers the SPICE "
        "model is built from:",
        "",
        "| Parameter | Value |",
        "|---|---|",
        f"| Coil voltage | {spec.coil_v:g} V |",
        f"| Coil resistance | {spec.coil_ohm:g} ohm at 23 C |",
        f"| Nominal coil current | {spec.nominal_a * 1000:.1f} mA |",
        f"| Must-operate | {spec.coil_v * spec.must_operate_pct / 100:.2f} V "
        f"= {spec.operate_a * 1000:.1f} mA ({spec.must_operate_pct:g}% max) |",
        f"| Must-release | {spec.release_a * 1000:.1f} mA "
        f"({spec.must_release_pct:g}% min) |",
        f"| Operate time | {spec.operate_ms:g} ms (datasheet maximum) |",
        f"| Coil inductance | {spec.inductance_h * 1000:.0f} mH "
        f"(solved from the operate time - datasheets omit it) |",
        f"| Contact resistance | {spec.contact_ohm * 1000:g} mOhm max |",
        "",
        "## Coil drive",
        "",
        "Computed from the coil model above; `--simulate` measures the same "
        "in LTspice.",
        "",
    ] + drive_rows(circuit) + [
        "",
        f"The sink driver is a {DRIVER}, which costs at most "
        f"{DRIVER_RON:g} ohm: under 0.1 V at this current. It replaces a "
        f"ULN2803A, pin for pin, because a Darlington saturates at "
        f"{ULN_VCE_SAT:g} V instead - which would leave the input rank "
        f"{circuit.spec.margin(circuit.VCC - ULN_VCE_SAT) * 100:+.1f} % above "
        f"must-operate at 5 V, and "
        f"{circuit.spec.margin(circuit.VCC - 0.25 - ULN_VCE_SAT, 30) * 100:+.1f} % "
        "at 4.75 V with a warm coil: it would never pull in. The delays are in "
        "series - each rank has to close before the next sees any current.",
        "",
        "| Corner | Weakest rank | Margin | Input to output |",
        "|---|---|---:|---:|",
    ] + [f"| {a} | {b} | {c} | {d} |" for a, b, c, d in corner_rows(circuit)] + [
        "",
        "Margin is how far the settled coil current sits above must-operate. "
        "A warm coil's resistance rises while the pull-in current does not "
        "move, so heat eats it from below; at a negative margin the coil "
        "never pulls in.",
        "",
        "## Wiring, per border relay",
        "",
        "Each of the eight border relays is a DPDT wired as a one-miss-tolerant",
        "stage. Pole 1 routes the A rail onward or spills it into B; pole 2",
        "carries an existing B forward and drops it if a second miss occurs.",
        "",
        "```",
        "  pole 1:  COM = A_in    NO = A_out    NC = B_out",
        "  pole 2:  COM = B_in    NO = B_out    (NC unused)",
        "```",
        "",
        "No B rail enters the first stage, so its pole 2 is unused. At the",
        "last stage A_out and B_out are the same net: the two rails can never",
        "both be live, so they join without diodes.",
        "",
        "A rail live at the end = no border pixel missing.",
        "B rail live at the end = exactly one missing.",
        "Either is a \"0\", provided the centre relay has not energised.",
    ]
    return "\n".join(lines) + "\n"


def bom_text(circuit: LadderCircuit) -> str:
    """Plain-text BOM for a report appendix or a .rpt file."""
    spec = circuit.spec
    width = 78
    lines = [
        "=" * width,
        "RELAY NEURAL ACCELERATOR - BILL OF MATERIALS".center(width),
        "contact-ladder build, 3x3 digit-\"0\" detector".center(width),
        "=" * width,
        "",
        f"  Relays ................ {circuit.relay_count()}  "
        f"({relay_breakdown(circuit)})",
        f"  Logic rail ............ {circuit.VCC:g} V",
        f"  Coil current (all on) . {circuit.coil_current_ma():.0f} mA",
        "  Supply ................ 5 V, 2 A",
        "  Precision resistors ... none",
        "  Calibration ........... none",
        "",
        "-" * width,
        f"{'QTY':>3}  {'VALUE':<16} {'REFS':<26} {'PURPOSE'}",
        "-" * width,
    ]
    for (value, _footprint), parts in circuit.by_value().items():
        refs = ",".join(p.ref for p in parts)
        if len(refs) > 25:
            refs = refs[:22] + "..."
        role = parts[0].description.split(" - ")[0]
        lines.append(f"{len(parts):>3}  {value:<16} {refs:<26} {role[:28]}")
    lines += [
        "-" * width,
        "",
        f"RELAY: {spec.part}",
        f"  coil {spec.coil_v:g} V / {spec.coil_ohm:g} ohm = "
        f"{spec.nominal_a * 1000:.1f} mA nominal",
        f"  must operate {spec.operate_a * 1000:.1f} mA, "
        f"must release {spec.release_a * 1000:.1f} mA",
        f"  operate {spec.operate_ms:g} ms max, "
        f"coil L {spec.inductance_h * 1000:.0f} mH (solved from operate time)",
        "",
        "PER-STAGE WIRING (each of the 8 border relays, DPDT):",
        "  pole 1:  COM = A_in   NO = A_out   NC = B_out",
        "  pole 2:  COM = B_in   NO = B_out   (NC unused)",
        "",
        "COIL DRIVE (nominal supply):",
    ]
    for r in coil_drives(circuit):
        lines.append(f"  {r['rank']:<13} {r['driver']:<11} {r['volts']:.2f} V "
                     f"{r['ma']:5.1f} mA  margin {r['margin'] * 100:+5.1f} %  "
                     f"pull-in {format_ms(r['pull_in_ms'])}")
    lines += ["", "CORNERS (weakest rank):"]
    for corner, rank, margin, total in corner_rows(circuit):
        lines.append(f"  {corner:<20} {rank:<13} {margin:>8}  "
                     f"input to output {total}")
    lines.append("=" * width)
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Altium / Protel netlist
# --------------------------------------------------------------------------


def protel_netlist(circuit: LadderCircuit) -> str:
    """Protel-format netlist, which Altium imports directly.

    Two sections: components in ``[ ]`` blocks, then nets in ``( )`` blocks
    listing ``<designator>-<pin>``. Pin names are the datasheet's, not an
    invented ordering, so they map onto a real footprint.

    A one-pin net is refused rather than left out. Leaving it out is what
    let eighteen floating coils through looking like a finished netlist.
    """
    lonely = single_pin_nets(circuit)
    if lonely:
        raise ValueError("one-pin nets - these pins connect to nothing: "
                         + ", ".join(f"{net} ({circuit.nets()[net][0]})"
                                     for net in lonely))
    lines: list[str] = []
    for part in circuit.parts:
        lines += ["[", part.ref, part.footprint,
                  part.manufacturer_part or part.value, "", "", "", "]"]
    for net, pins in sorted(circuit.nets().items()):
        lines += ["(", net] + pins + [")"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

#: Patterns the --simulate sweep exercises: the interesting corners first.
SWEEP_PATTERNS: tuple[tuple[str, list[int]], ...] = (
    ("ideal 0", [1, 1, 1, 1, 0, 1, 1, 1, 1]),
    ("one gap", [1, 1, 1, 1, 0, 1, 1, 1, 0]),
    ("two gaps", [1, 1, 1, 1, 0, 1, 1, 0, 0]),
    ("solid", [1] * 9),
    ("blank", [0] * 9),
    ("centre only", [0, 0, 0, 0, 1, 0, 0, 0, 0]),
    ("diagonal", [1, 0, 0, 0, 1, 0, 0, 0, 1]),
    ("C shape", [1, 1, 1, 1, 0, 0, 1, 1, 1]),
)


def simulate_sweep(circuit: LadderCircuit, work: Path, *,
                   vcc: float | None = None, coil_rise_c: float = 0.0) -> int:
    """Run every sweep pattern through LTspice and check it against the rule.

    Besides the verdict it reports which rail delivered the output current
    and the weakest coil that was meant to be on - the one closest to not
    pulling in - because a verdict that is right at nominal says nothing
    about the margin it was right by. Returns the number of disagreements,
    so this can gate a build.
    """
    if find_ltspice() is None:
        print("SKIP: LTspice not found - install it to run the sweep.")
        return 0

    work.mkdir(parents=True, exist_ok=True)
    spec = circuit.spec
    vcc = circuit.VCC if vcc is None else vcc
    operate_ma, release_ma = spec.operate_a * 1000.0, spec.release_a * 1000.0
    print(f"LTspice, {vcc:g} V supply, coils at {23 + coil_rise_c:g} C")
    print(f"{'pattern':<12} {'bits':<10} {'rail':>4} {'out mA':>7} "
          f"{'lamp ms':>8}  {'weakest coil':<19} {'spice':>6} {'rule':>6}")
    print("-" * 80)

    wrong = 0
    timing: dict[str, float] = {}
    for name, bits in SWEEP_PATTERNS:
        netlist = work / "sweep.cir"
        netlist.write_text(spice_netlist(circuit, bits, vcc=vcc,
                                         coil_rise_c=coil_rise_c),
                           encoding="utf-8")
        result = run_ltspice(netlist)["results"]
        out_ma = abs(result.get("i_k10", 0.0)) * 1000.0
        fired = out_ma > operate_ma
        expected = is_zero_pattern(bits)
        wrong += fired != expected

        rail_a = abs(result.get("rail_a", 0.0)) * 1000.0
        rail_b = (abs(result.get("rail_b1", 0.0))
                  + abs(result.get("rail_b2", 0.0))) * 1000.0
        rail = "A" if rail_a > release_ma else "B" if rail_b > release_ma else "-"
        # Coils carrying more than release current were driven: the weakest
        # of them is the one closest to failing.
        driven = {key[2:].upper(): abs(value) * 1000.0
                  for key, value in result.items()
                  if key.startswith("i_") and abs(value) * 1000.0 > release_ma}
        if driven:
            ref = min(driven, key=driven.get)
            weakest = (f"{ref} {driven[ref]:.1f} mA "
                       f"{(driven[ref] / operate_ma - 1) * 100:+.0f}%")
        else:
            weakest = "-"
        lamp = result.get("t_output") if fired else None
        if fired and not timing:
            timing = result
        print(f"{name:<12} {''.join(map(str, bits)):<10} {rail:>4} "
              f"{out_ma:7.2f} "
              f"{(f'{(lamp - 0.001) * 1000:.2f}' if lamp else '-'):>8}  "
              f"{weakest:<19} {str(fired):>6} {str(expected):>6}"
              f"{'' if fired == expected else '   MISMATCH'}")

    # The measured rank timings against the coil model's prediction.
    if timing:
        predicted = dict(rank_timings(circuit, vcc, coil_rise_c))
        measured = [("Input relays close", "t_input"),
                    ("Weight relays close", "t_weight"),
                    ("Output relay pulls in", "t_output")]
        print()
        for label, key in measured:
            if label in predicted and key in timing:
                print(f"  {label:<22} {(timing[key] - 0.001) * 1000:6.2f} ms "
                      f"measured, {predicted[label]:6.2f} ms from the coil "
                      f"model")

    print()
    if wrong:
        print(f"FAIL: {wrong} of {len(SWEEP_PATTERNS)} disagree with the rule")
    else:
        print(f"PASS - the SPICE circuit matches the rule on all "
              f"{len(SWEEP_PATTERNS)} patterns")
    return wrong


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=Path("circuit"),
                        help="destination directory (default: circuit)")
    parser.add_argument("--pattern", default="111101111",
                        help="9-bit pattern the netlist is built around")
    parser.add_argument("--simulate", action="store_true",
                        help="run the patterns through LTspice and check them "
                             "against the rule")
    parser.add_argument("--vcc", type=float, default=LadderCircuit.VCC,
                        help="supply for --simulate, to run a corner "
                             "(default: 5)")
    parser.add_argument("--coil-rise", type=float, default=0.0,
                        help="coil temperature above 23 C for --simulate, in "
                             "degrees (default: 0)")
    parser.add_argument("--no-input-rank", action="store_true",
                        help="omit the nine input-latch relays; the ladder "
                             "computes identically without them")
    parser.add_argument("--drive", choices=("serial", "direct"),
                        default="serial",
                        help="serial: two 74HCT595s in front of the "
                             "sink drivers, for a host short of pins such as "
                             "the CYD. direct: nine GPIO straight in, for a "
                             "host with pins to spare such as an ESP32-S3")
    args = parser.parse_args(argv)

    text = args.pattern.strip()
    if len(text) != N_INPUTS or any(c not in "01" for c in text):
        print(f"--pattern expects {N_INPUTS} characters of 0/1, got {text!r}",
              file=sys.stderr)
        return 2
    pattern = [int(c) for c in text]

    circuit = LadderCircuit(input_rank=not args.no_input_rank,
                            drive=args.drive)
    problems = check_circuit(circuit)
    if problems:
        print("The component list is not buildable - nothing written:",
              file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    written = {
        "relay_ladder.cir": spice_netlist(circuit, pattern),
        "relay_ladder.asc": ltspice_schematic(circuit, pattern),
        # NOT relay_ladder.net: LTspice writes its own netlist to
        # "<schematic>.net" whenever it simulates relay_ladder.asc, which
        # silently destroyed this file the first time the schematic was
        # opened. Altium does not care what the stem is.
        "relay_ladder_protel.net": protel_netlist(circuit),
        "relay_bom.md": bom_markdown(circuit),
        "relay_bom.txt": bom_text(circuit),
    }
    for name, body in written.items():
        (out / name).write_text(body, encoding="utf-8")

    print(f"Exported the relay circuit to {out}/")
    print(f"  pattern {text}  ->  "
          f"{'digit 0' if is_zero_pattern(pattern) else 'not a 0'}")
    print(f"  {circuit.relay_count()} relays, {len(circuit.parts)} parts, "
          f"{circuit.coil_current_ma():.0f} mA of coil")
    print("  checked: 512/512 contact by contact, no one-pin nets, "
          "every coil clamped")
    for name in written:
        print(f"  {name}")

    if args.simulate:
        print()
        return 1 if simulate_sweep(circuit, out / "_sim", vcc=args.vcc,
                                   coil_rise_c=args.coil_rise) else 0
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())

"""
digipot_export.py
=================

The **reprogrammable** relay neuron as a circuit: the component list, an
LTspice netlist and schematic generated from it, and a simulation of every
digit's program through the real parts.

The ladder in :mod:`circuit_export` is wired for one function. This build
keeps the nineteen relays and replaces the ladder with digital pots, so the
weights are twelve wiper registers instead of copper - see :mod:`digits` for
where the codes come from.

Signal path
-----------
::

    host --I2C--> MCP23017 -> TBD62083 -> KI1-KI9 -> K1-K9 coils

    MCP4461 wiper W1..W9 --K1..K9 contact--[1M]--+
    MCP4461 wiper BC -- LTC6078 buffer --[125k]--+
    MCP4461 wiper BM ------------------[500k]----+-- NODE --> LT1716 (+)
    MCP4461 wiper BF ------------------[1M]------+           LT1716 (-) <-- 2.5 V
                                                                  |
                                    TBD62083 channel --> K10 coil --> lamp
                                            K10 pole 2 --> MATCH (to the host)

The host needs two wires and a readback: one I2C bus reaches both the
MCP23017 that sets the pixels and the three pots that hold the weights, and
K10's spare pole pulls MATCH low when the board fires. That fits the CYD's
stock connectors - GPIO 22 and 27 on CN1, input-only GPIO 35 on P3 - and
the FPGA emulator in fpga_cyd/ presents exactly the same interface.

Every pot runs as a divider from VCC to GND, so its wiper sits at
``VCC * code / 256`` and mid-scale is zero: one channel carries a signed
weight. The node settles at the conductance-weighted mean of the connected
wipers, and since the weights are all on equal resistors the comparator
reads the sign of the neuron. The 2.5 V reference is a divider from the
same VCC, buffered by the op-amp's spare half, so a supply that sags moves
the wipers and the threshold together.

Two choices the simulation forced
---------------------------------
**1 MOhm summing resistors.** A divider-mode pot is not an ideal source: its
wiper has up to ``R_AB / 4`` of output resistance in series with the summing
resistor, and it varies with the code, so the weights skew. With 100 kOhm
the skew flips up to 32 of 512 inputs; with 1 MOhm and 5 kOhm pots it is
about 0.1% on a weight.

**A buffer on the coarse bias channel.** The coarse bias sits on R/8, where
the same output resistance is 1%. On a bias of a few hundred steps that is
several steps - most of the 8-step margin :mod:`digits` guarantees. One
op-amp on that one wiper takes it out.

Relays
------
The same coil model as the ladder: an L/R pair solved from the datasheet
operate time, driving current-controlled contacts with must-operate and
must-release hysteresis. Open contacts are 1 GOhm - the G6S insulation
resistance - because on a node carrying microamps the ladder model's
100 MOhm would leak about 1% per open channel.

Usage::

    python src/digipot_export.py                 # write circuit/digipot/ for "5"
    python src/digipot_export.py --digit 3
    python src/digipot_export.py --simulate      # all ten digits through LTspice
    python src/digipot_export.py --simulate --inputs features
                                             # ...the feature programs, into
                                             # circuit/digipot/_sim/features
    python src/digipot_export.py --flappy        # the three Flappy Bird programs,
                                             # into circuit/digipot/_sim/flappy
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Sequence

import numpy as np

from circuit_export import (
    DRIVER,
    DRIVER_RON,
    G6S_2,
    RELAY_FOOTPRINT,
    AscBuilder,
    Part,
    RelaySpec,
    find_ltspice,
    single_pin_nets,
    symbol_pins,
    unclamped_coils,
)
from digits import (BIAS_GAINS, DIGITS, INPUTS, MODE_PIXELS, POT_MID,
                    DigitLibrary, PotProgram)
from model import N_INPUTS, PIXEL_NAMES, RELAY_NAMES, all_patterns, bits_to_ascii

#: The tracked netlists and schematic: the pixel program for "5".
DEFAULT_OUT = Path("circuit/digipot")

# --------------------------------------------------------------------------
# Parts
# --------------------------------------------------------------------------

#: Quad 8-bit digipot, 257 taps, I2C, EEPROM - the 5 kOhm grade. 5k is the
#: lowest R_AB, which is what keeps the wipers' output resistance small.
POT = "MCP4461-502E/ST"
POT_RAB = 5_000.0
#: Wiper resistance, typical at 5 V (datasheet: 75 ohm typ, 160 max).
POT_RW = 75.0

#: Summing resistor for a weight channel and the fine bias; 0.1% thin film.
R_SUM = 1_000_000.0

#: Comparator: precision, rail-to-rail inputs, push-pull output that drives
#: the sink driver directly. SOT-23-5.
COMPARATOR = "LT1716"
#: Buffer for the coarse bias wiper (half A) and the 2.5 V reference
#: (half B): dual precision CMOS rail-to-rail op-amp.
BUFFER = "LTC6078"

#: G6S insulation resistance: 1000 MOhm minimum at 500 VDC.
CONTACT_OFF_OHM = 1e9

#: The twelve pot channels in wiper-register order: nine weights, then the
#: coarse, medium and fine bias. (name, pot ref, pot channel).
CHANNELS: tuple[tuple[str, str, int], ...] = tuple(
    [(f"W{i + 1}", f"U{5 + i // 4}", i % 4) for i in range(N_INPUTS)]
    + [("BC", "U7", 1), ("BM", "U7", 2), ("BF", "U7", 3)])

#: Summing resistance per bias channel: R/8, R/2 and R, built from E96
#: values in series because 125k and 500k are not stocked at 0.1%.
BIAS_RESISTORS: dict[str, tuple[str, ...]] = {
    "BC": ("124k", "1k"), "BM": ("499k", "1k"), "BF": ("1Meg",)}


def ohms(value: str) -> float:
    """``"124k"`` -> 124000.0, the way SPICE reads a value."""
    match = re.fullmatch(r"([\d.]+)\s*(Meg|k|m|u|n|p)?", value)
    if not match:
        raise ValueError(value)
    scale = {"Meg": 1e6, "k": 1e3, "m": 1e-3, "u": 1e-6, "n": 1e-9,
             "p": 1e-12, None: 1.0}[match.group(2)]
    return float(match.group(1)) * scale


class DigipotCircuit:
    """The reprogrammable build, as parts and nets.

    Same interface as :class:`circuit_export.LadderCircuit` where it
    overlaps - ``parts``, ``nets``, ``relays``, ``drivers`` - so its wiring
    checks apply unchanged.
    """

    VCC = 5.0

    def __init__(self, spec: RelaySpec = G6S_2) -> None:
        self.spec = spec
        self.parts: list[Part] = []
        self._build()

    # -- net naming -------------------------------------------------------

    @staticmethod
    def pixel(index: int) -> str:
        return f"PIX_{PIXEL_NAMES[index]}"

    @staticmethod
    def sink(ref: str) -> str:
        return f"SINK_{ref}"

    @staticmethod
    def wiper(channel: str) -> str:
        return f"WIPER_{channel}"

    @staticmethod
    def indicator(ref: str, end: str = "A") -> str:
        """A relay's indicator LED: its anode (A) or cathode (K) net."""
        return f"IND_{end}_{ref}"

    # -- construction -----------------------------------------------------

    def _build(self) -> None:
        spec = self.spec
        add = self.parts.append
        unused = ("NC", "NC", "NC")
        axial = "Resistor_THT:R_Axial_DIN0207"

        def relay(ref, description, coil, pole1, pole2=unused):
            pins = [("COIL+", coil[0]), ("COIL-", coil[1])]
            for n, (com, no, nc) in enumerate((pole1, pole2), start=1):
                pins += [(f"P{n}_COM", com), (f"P{n}_NO", no), (f"P{n}_NC", nc)]
            add(Part(ref=ref, kind="relay", value=spec.part,
                     description=description, footprint=RELAY_FOOTPRINT,
                     manufacturer_part=spec.part, pins=pins))

        def resistor(ref, value, a, b, description, precision=True):
            add(Part(ref=ref, kind="resistor", value=value,
                     description=description + (" - 0.1% thin film"
                                                if precision else ""),
                     footprint=axial, pins=[("1", a), ("2", b)]))

        # --- input rank: latches the frame, as in the ladder -------------
        for i in range(N_INPUTS):
            relay(f"KI{i + 1}",
                  f"input latch for pixel {PIXEL_NAMES[i]}; its NO contact "
                  f"passes VCC to the {RELAY_NAMES[i]} coil",
                  coil=("VCC", self.sink(f"KI{i + 1}")),
                  pole1=("VCC", f"DRV_{RELAY_NAMES[i]}", "NC"),
                  pole2=("VCC", self.indicator(f"KI{i + 1}"), "NC"))

        # --- weight rank: each contact joins a wiper to the node ---------
        for i in range(N_INPUTS):
            channel = f"W{i + 1}"
            relay(RELAY_NAMES[i],
                  f"weight relay for pixel {PIXEL_NAMES[i]}; its NO contact "
                  f"joins pot wiper {channel} to the summing node. Pole 2 "
                  "lights its indicator",
                  coil=(f"DRV_{RELAY_NAMES[i]}", "GND"),
                  pole1=(self.wiper(channel), f"SUM_{channel}", "NC"),
                  pole2=("VCC", self.indicator(RELAY_NAMES[i]), "NC"))

        # --- output relay: sunk by a driver channel the comparator drives
        relay("K10", "output relay / lamp driver; its coil is sunk by a "
                     "TBD62083 channel the comparator drives. Pole 2 grounds "
                     "MATCH, the host's readback of the verdict",
              coil=("VCC", self.sink("K10")),
              pole1=("VCC", "LED_A", "NC"),
              pole2=("GND", "MATCH", "NC"))

        # --- flyback clamps on the coils a contact switches --------------
        for i in range(N_INPUTS):
            add(Part(ref=f"D{i + 1}", kind="diode", value="1N4148",
                     description=f"flyback clamp across the "
                                 f"{RELAY_NAMES[i]} coil",
                     footprint="Diode_THT:D_DO-35_SOD27",
                     manufacturer_part="1N4148",
                     pins=[("A", "GND"), ("K", f"DRV_{RELAY_NAMES[i]}")]))

        # --- summing network ---------------------------------------------
        n = 1
        for i in range(N_INPUTS):
            channel = f"W{i + 1}"
            resistor(f"R{n}", "1Meg", f"SUM_{channel}", "NODE",
                     f"summing resistor, weight {channel}")
            n += 1
        # Coarse bias through the buffer, the others straight from wipers.
        sources = {"BC": "BUF_BC", "BM": self.wiper("BM"), "BF": self.wiper("BF")}
        for channel, values in BIAS_RESISTORS.items():
            gain = {"BC": 8, "BM": 2, "BF": 1}[channel]
            nets = [sources[channel]] + [f"{channel}_{k}" for k in
                                         range(1, len(values))] + ["NODE"]
            for k, value in enumerate(values):
                resistor(f"R{n}", value, nets[k], nets[k + 1],
                         f"bias channel {channel} (gain {gain}): "
                         f"{' + '.join(values)} = R/{gain}")
                n += 1
        # Reference: AVCC/2, so it tracks the pots when the supply moves.
        resistor(f"R{n}", "10k", "AVCC", "VREF_DIV", "reference divider, top")
        resistor(f"R{n + 1}", "10k", "VREF_DIV", "AGND",
                 "reference divider, bottom")
        resistor(f"R{n + 2}", "330", "LED_K", "GND", "LED series resistor",
                 precision=False)
        # The pots run at 5 V, so their I2C bus is pulled up to 5 V - which
        # the ESP32, a 3.3 V part with no 5 V tolerance, must never see. A
        # BSS138 level shifter (U10) sits between the two sides.
        for k, line in enumerate(("SDA", "SCL")):
            resistor(f"R{n + 3 + k}", "4.7k", "VCC", line,
                     f"I2C {line} pull-up, 5 V side", precision=False)
        # MATCH is a relay contact to ground; the CYD reads it on GPIO 35,
        # which is input-only and has no internal pull-up, so the pull-up
        # lives here, to the CYD's own 3.3 V.
        resistor(f"R{n + 5}", "10k", "3V3", "MATCH",
                 "MATCH pull-up to the host's 3.3 V", precision=False)
        # The LT1716's output high is a pull-up current source, 60 uA min,
        # and a TBD62083 input may take 0.1 mA at 2.5 V to switch on. A
        # resistor supplies the rest; the comparator sinks 0.5 mA easily.
        resistor(f"R{n + 6}", "10k", "VCC", "CMP_OUT",
                 "CMP_OUT pull-up, so the comparator can switch the K10 "
                 "driver", precision=False)
        # The analog rail: everything the comparison depends on - the pots'
        # A and B terminals, the reference, the buffer and the comparator -
        # runs from AVCC and returns to AGND, filtered from the coil rail
        # and joined to its ground at one point (NT1). The pots draw about
        # 12 mA, so AVCC sits ~0.12 V low; the comparison is ratiometric,
        # so that costs nothing.
        resistor(f"R{n + 7}", "10", "VCC", "AVCC",
                 "analog rail filter, with C12", precision=False)

        add(Part(ref="D10", kind="led", value="LED green",
                 description="indicator - lit = the programmed digit",
                 footprint="LED_THT:LED_D5.0mm",
                 pins=[("A", "LED_A"), ("K", "LED_K")]))

        # --- coil drivers: U2 channel 2 takes the comparator -------------
        for u in (1, 2):
            inputs, outputs = [], []
            for k in range(8):
                c = (u - 1) * 8 + k
                if c < N_INPUTS:
                    inputs.append(self.pixel(c))
                    outputs.append(self.sink(f"KI{c + 1}"))
                elif u == 2 and k == 1:
                    inputs.append("CMP_OUT")
                    outputs.append(self.sink("K10"))
                else:
                    # A spare input is tied low: the driver pulls it down
                    # internally, but a tie costs nothing and is certain.
                    inputs.append("GND")
                    outputs.append("NC")
            pins = ([(f"I{k + 1}", net) for k, net in enumerate(inputs)]
                    + [(f"O{k + 1}", net) for k, net in enumerate(outputs)]
                    + [("COMMON", "VCC"), ("GND", "GND")])
            add(Part(ref=f"U{u}", kind="ic", value=DRIVER,
                     description=f"DMOS sink driver {u} of 2"
                                 + (" - channel 2 sinks K10 for the "
                                    "comparator" if u == 2 else ""),
                     footprint="Package_DIP:DIP-18_W7.62mm",
                     manufacturer_part=DRIVER, pins=pins))

        # One I2C GPIO expander sets the nine pixels, on the same bus as the
        # pots. It replaces the two 74HCT595s the ladder uses: the CYD has
        # two free outputs, not five. U4 is unused as a result.
        pixel_pins = ([(f"GPA{k}", self.pixel(k)) for k in range(8)]
                      + [("GPB0", self.pixel(8))]
                      + [(f"GPB{k}", "NC") for k in range(1, 8)])
        add(Part(ref="U3", kind="ic", value="MCP23017",
                 description="16-bit I2C GPIO expander at 0x20 - GPA0-GPA7 "
                             "and GPB0 drive the nine pixels into the sink "
                             "drivers",
                 footprint="Package_DIP:DIP-28_W7.62mm",
                 manufacturer_part="MCP23017-E/SP",
                 pins=pixel_pins + [("VDD", "VCC"), ("VSS", "GND"),
                                    ("SCL", "SCL"), ("SDA", "SDA"),
                                    ("A0", "GND"), ("A1", "GND"), ("A2", "GND"),
                                    ("RESET", "VCC"), ("INTA", "NC"),
                                    ("INTB", "NC")]))

        # --- the pots: every channel a divider across the supply ----------
        address = {"U5": ("GND", "GND"), "U6": ("GND", "VCC"),
                   "U7": ("VCC", "GND")}
        for ref in ("U5", "U6", "U7"):
            pins = []
            for k in range(4):
                channel = next((c for c, r, p in CHANNELS
                                if r == ref and p == k), None)
                pins += ([(f"P{k}A", "AVCC"), (f"P{k}W", self.wiper(channel)),
                          (f"P{k}B", "AGND")] if channel
                         else [(f"P{k}A", "NC"), (f"P{k}W", "NC"),
                               (f"P{k}B", "NC")])
            a1, a0 = address[ref]
            pins += [("VDD", "VCC"), ("VSS", "GND"), ("SCL", "SCL"),
                     ("SDA", "SDA"), ("A1", a1), ("A0", a0), ("WP", "GND"),
                     ("RESET", "VCC")]
            add(Part(ref=ref, kind="ic", value=POT,
                     description="quad 8-bit digipot, 5k, I2C, EEPROM - "
                                 f"address A1:A0 = {int(a1 == 'VCC')}"
                                 f"{int(a0 == 'VCC')}; each channel a "
                                 "divider from AVCC to AGND",
                     footprint="Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm",
                     manufacturer_part=POT, pins=pins))

        add(Part(ref="U8", kind="ic", value=BUFFER,
                 description="dual CMOS op-amp - A buffers the coarse bias "
                             "wiper against its R/8 load, B buffers the "
                             "2.5 V reference",
                 footprint="Package_SO:MSOP-8_3x3mm_P0.65mm",
                 manufacturer_part="LTC6078CMS8",
                 pins=[("+INA", self.wiper("BC")), ("-INA", "BUF_BC"),
                       ("OUTA", "BUF_BC"), ("+INB", "VREF_DIV"),
                       ("-INB", "VREF"), ("OUTB", "VREF"),
                       ("V+", "AVCC"), ("V-", "AGND")]))
        add(Part(ref="U9", kind="ic", value=COMPARATOR,
                 description="comparator - fires when the summing node is "
                             "above the 2.5 V reference",
                 footprint="Package_TO_SOT_SMD:SOT-23-5",
                 manufacturer_part="LT1716CS5",
                 pins=[("+IN", "NODE"), ("-IN", "VREF"), ("V+", "AVCC"),
                       ("V-", "AGND"), ("OUT", "CMP_OUT")]))

        # --- decoupling ---------------------------------------------------
        add(Part(ref="C1", kind="capacitor", value="470u",
                 description="bulk reservoir for the coil inrush",
                 footprint="Capacitor_THT:CP_Radial_D8.0mm_P3.50mm",
                 pins=[("1", "VCC"), ("2", "GND")]))
        decoupled = ["U1", "U2", "U3", "U5", "U6", "U7", "U8", "U9", "U10"]
        for k, ref in enumerate(decoupled, start=2):
            rail, ground = {"U10": ("3V3", "GND"), "U8": ("AVCC", "AGND"),
                            "U9": ("AVCC", "AGND")}.get(ref, ("VCC", "GND"))
            add(Part(ref=f"C{k}", kind="capacitor", value="100n",
                     description=f"decoupling at {ref}"
                                 + {"3V3": ", 3.3 V side",
                                    "AVCC": ", analog rail"}.get(rail, ""),
                     footprint="Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
                     pins=[("1", rail), ("2", ground)]))
        add(Part(ref="C11", kind="capacitor", value="1u",
                 description="reference filter",
                 footprint="Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
                 pins=[("1", "VREF_DIV"), ("2", "AGND")]))
        add(Part(ref="C12", kind="capacitor", value="100u",
                 description="analog rail reservoir, with R22",
                 footprint="Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
                 pins=[("1", "AVCC"), ("2", "AGND")]))
        add(Part(ref="NT1", kind="nettie", value="Net tie",
                 description="star point - analog ground meets power ground "
                             "here and nowhere else. A wire on protoboard",
                 footprint="NetTie:NetTie-2_THT_Pad1.0mm",
                 pins=[("1", "AGND"), ("2", "GND")]))

        add(Part(ref="U10", kind="ic", value="BSS138 level shifter, 2-ch",
                 description="bidirectional I2C level shifter: the ESP32's "
                             "3.3 V bus on LV, the pots' 5 V bus on HV",
                 footprint="Module:I2C_LevelShifter_BSS138_2ch",
                 manufacturer_part="BSS138",
                 pins=[("LV", "3V3"), ("HV", "VCC"), ("GND", "GND"),
                       ("LV1", "SDA_3V3"), ("HV1", "SDA"),
                       ("LV2", "SCL_3V3"), ("HV2", "SCL")]))
        add(Part(ref="J1", kind="connector", value="Conn_01x05",
                 description="host (ESP32 CYD) - GND, I2C at 3.3 V, the "
                             "CYD's 3.3 V rail for the level shifter and the "
                             "MATCH pull-up, and MATCH. No 5 V: the board "
                             "has its own supply on J2",
                 footprint="Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm",
                 pins=[("1", "GND"), ("2", "SDA_3V3"), ("3", "SCL_3V3"),
                       ("4", "3V3"), ("5", "MATCH")]))
        # Supply entry: a regulated 5 V adapter on a barrel jack. F1 and D11
        # are the reverse-polarity guard: plugged in backwards, D11 conducts
        # and F1 trips; the right way round D11 is reverse-biased and costs
        # nothing - a series diode would cost 0.3-0.4 V of coil margin.
        add(Part(ref="J2", kind="connector", value="Barrel jack 5.5x2.1",
                 description="supply - regulated 5 V adapter, centre "
                             "positive. Pin 3 is the sleeve switch, unused",
                 footprint="Connector_BarrelJack:BarrelJack_Horizontal",
                 pins=[("1", "VIN"), ("2", "GND"), ("3", "NC")]))
        add(Part(ref="F1", kind="fuse", value="PTC 1.1A",
                 description="resettable fuse, 1.1 A hold - trips if the "
                             "adapter is reversed, or on a short",
                 footprint="radial, 5.1 mm lead pitch",
                 manufacturer_part="MF-R110",
                 pins=[("1", "VIN"), ("2", "VCC")]))
        add(Part(ref="D11", kind="diode", value="1N5822",
                 description="reverse-polarity clamp across the supply - "
                             "conducts only if the adapter is reversed",
                 footprint="Diode_THT:D_DO-201AD_P15.24mm_Horizontal",
                 manufacturer_part="1N5822",
                 pins=[("A", "GND"), ("K", "VCC")]))

        # --- indicators: pole 2 of every input and weight relay ----------
        # VCC through the closed contact, the LED, then 1k to GND: ~3 mA,
        # 54 mA for all eighteen. Coil-side rails, never AVCC or AGND, so
        # none of it flows in the analog wiring. K10 has its own lamp, D10.
        lamps = [(f"KI{i + 1}", "LED yellow", f"input relay KI{i + 1} "
                  f"(pixel {PIXEL_NAMES[i]})") for i in range(N_INPUTS)]
        lamps += [(RELAY_NAMES[i], "LED red", f"weight relay "
                   f"{RELAY_NAMES[i]} (pixel {PIXEL_NAMES[i]})")
                  for i in range(N_INPUTS)]
        for k, (relay_ref, colour, what) in enumerate(lamps):
            add(Part(ref=f"D{12 + k}", kind="led", value=colour,
                     description=f"indicator - lit while {what} is closed",
                     footprint="LED_THT:LED_D3.0mm",
                     pins=[("A", self.indicator(relay_ref)),
                           ("K", self.indicator(relay_ref, "K"))]))
            add(Part(ref=f"R{23 + k}", kind="resistor", value="1k",
                     description=f"indicator resistor for {relay_ref}",
                     footprint="Resistor_THT:R_Axial_DIN0207",
                     pins=[("1", self.indicator(relay_ref, "K")),
                           ("2", "GND")]))

    # -- summaries ---------------------------------------------------------

    def nets(self) -> dict[str, list[str]]:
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

    def part(self, ref: str) -> Part:
        return next(p for p in self.parts if p.ref == ref)


def check_circuit(circuit: DigipotCircuit) -> list[str]:
    """What makes the list unbuildable: floating pins, unclamped coils."""
    problems = [f"one-pin net {net}" for net in single_pin_nets(circuit)]
    problems += [f"{ref} coil has no flyback path"
                 for ref in unclamped_coils(circuit)]
    return problems


# --------------------------------------------------------------------------
# Bill of materials - the one order list for this build
# --------------------------------------------------------------------------

#: What a distributor needs that the component list does not say: the
#: orderable name and the buying notes, keyed by value (with " 0.1%" for the
#: precision resistors, so the 10k reference pair and the 10k pull-up stay
#: separate lines).
ORDER_NOTES: dict[str, tuple[str, str]] = {
    G6S_2.part: (
        "Omron **G6S-2 DC5** relay, through-hole (no F/G suffix)",
        f"DPDT, 5 V, {G6S_2.coil_ohm:g} ohm coil, "
        f"{G6S_2.nominal_a * 1000:.1f} mA"),
    DRIVER: (
        "Toshiba **TBD62083APG**",
        "8-channel DMOS sink driver, DIP-18, pin-compatible with ULN2803A "
        "but without its 0.9 V drop"),
    "MCP23017": (
        "Microchip **MCP23017-E/SP**",
        "16-bit I2C GPIO expander, DIP-28, address 0x20: GPA0-GPA7 and GPB0 "
        "set the nine pixels. (U4 is unused: it was the ladder build's "
        "second shift register)"),
    POT: (
        "Microchip **MCP4461-502E/ST**",
        "Quad 8-bit digipot, 5 kOhm, I2C, EEPROM. TSSOP-20: needs an "
        "adapter (below)"),
    BUFFER: (
        "ADI **LTC6078CMS8**",
        "Dual precision CMOS rail-to-rail op-amp, MSOP-8: needs an adapter "
        "(below)"),
    COMPARATOR: (
        "ADI **LT1716CS5**",
        "Precision comparator, SOT-23-5: needs an adapter (below)"),
    "BSS138 level shifter, 2-ch": (
        "BSS138 I2C level shifter module (2- or 4-channel)",
        "3.3 V to 5 V, bidirectional. The common 4-channel boards work - "
        "leave two channels unused. Most carry 10k pull-ups on both sides, "
        "which sit in parallel with R18/R19 harmlessly"),
    "1Meg 0.1%": ("1 MOhm, 0.1% thin film", "Weight summing and fine bias"),
    "124k 0.1%": ("124 kOhm, 0.1% thin film",
                  "Coarse bias: + 1k = 125k = R/8"),
    "499k 0.1%": ("499 kOhm, 0.1% thin film",
                  "Medium bias: + 1k = 500k = R/2"),
    "1k 0.1%": ("1 kOhm, 0.1% thin film",
                "Series trims to 125k and 500k, which are not stocked at 0.1%"),
    "10k 0.1%": ("10 kOhm, 0.1% (a matched pair or divider network is "
                 "better)", "2.5 V reference divider"),
    "330": ("330 ohm", "LED"),
    "4.7k": ("4.7 kOhm", "I2C pull-ups, 5 V side"),
    "10k": ("10 kOhm", "Pull-ups: MATCH to the CYD's 3.3 V (GPIO 35 has no "
                       "internal pull-up), and CMP_OUT to 5 V so the "
                       "comparator can switch the K10 driver"),
    "1N4148": ("1N4148", "Flyback clamps on the coils a contact switches"),
    "LED green": ("Green LED, 5 mm", "The verdict lamp"),
    "LED yellow": ("Yellow LED, 3 mm diffused",
                   "Input relay indicators: lit while KIn is closed"),
    "LED red": ("Red LED, 3 mm diffused",
                "Weight relay indicators: lit while Kn is closed"),
    "1k": ("1 kOhm", "Indicator LED resistors: ~3 mA each"),
    "470u": ("470 uF, 10 V electrolytic", "Bulk, near the relays"),
    "100n": ("100 nF ceramic", "One at each IC's supply pin; the level "
                               "shifter's on its 3.3 V side"),
    "1u": ("1 uF ceramic", "Reference filter"),
    "100u": ("100 uF, 10 V electrolytic",
             "Analog rail reservoir: with R22, filters AVCC from the coil "
             "rail"),
    "10": ("10 ohm", "Analog rail filter: VCC to AVCC"),
    "Net tie": ("Net tie - nothing to buy",
                "The star point: one short wire from analog ground to power "
                "ground. In Altium, a Net Tie component, so the two nets "
                "stay separate everywhere else"),
    "Conn_01x05": ("5-pin header", "To the ESP32 CYD: GND, SDA, SCL, 3.3 V, "
                                   "MATCH"),
    "Barrel jack 5.5x2.1": (
        "DC barrel jack, 5.5 x 2.1 mm, PCB mount",
        "For a regulated 5 V 3 A adapter, centre positive - check the "
        "adapter's label. Jack pin numbers vary by maker: wire tip to F1, "
        "sleeve to GND, leave the switch pin open"),
    "PTC 1.1A": ("Bourns **MF-R110** resettable fuse",
                 "1.1 A hold, 2.2 A trip. The board draws 0.62 A at most"),
    "1N5822": ("1N5822 Schottky, 3 A 40 V",
               "Reverse-polarity clamp: idle unless the adapter is reversed, "
               "then it conducts until F1 trips"),
}

#: Surface-mount footprints and the adapter each needs on protoboard.
ADAPTERS: dict[str, str] = {
    "Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm": "TSSOP-20 to DIP-20 adapter",
    "Package_SO:MSOP-8_3x3mm_P0.65mm": "MSOP-8 to DIP-8 adapter",
    "Package_TO_SOT_SMD:SOT-23-5": "SOT-23-5 to DIP adapter",
}

#: Through-hole ICs worth socketing, by footprint.
SOCKETS: dict[str, str] = {
    "Package_DIP:DIP-18_W7.62mm": "DIP-18 socket",
    "Package_DIP:DIP-28_W7.62mm": "DIP-28 socket",
}


def _order_key(part: Part) -> str:
    return part.value + (" 0.1%" if "0.1%" in part.description else "")


def _ref_ranges(refs: Sequence[str]) -> str:
    """K1, K2, K3, K5 -> K1-K3, K5: runs of one prefix collapse."""
    runs: list[list[tuple[str, int]]] = []
    for ref in refs:
        prefix, number = re.fullmatch(r"([A-Z]+)(\d+)", ref).groups()
        last = runs[-1][-1] if runs else None
        if last and last[0] == prefix and last[1] + 1 == int(number):
            runs[-1].append((prefix, int(number)))
        else:
            runs.append([(prefix, int(number))])
    return ", ".join(f"{r[0][0]}{r[0][1]}" if len(r) == 1
                     else f"{r[0][0]}{r[0][1]}-{r[-1][0]}{r[-1][1]}"
                     for r in runs)


def bom_extras(circuit: DigipotCircuit) -> list[tuple[int, str, str, str]]:
    """(qty, item, for, notes): what the build needs that is not on the
    netlist. Adapter and socket counts come from the parts' footprints."""
    rows = []
    for table, note in ((ADAPTERS, "Required: these parts are surface-mount"),
                        (SOCKETS, "Optional, so the chip can be swapped")):
        for footprint, item in table.items():
            refs = [p.ref for p in circuit.parts if p.footprint == footprint]
            if refs:
                rows.append((len(refs), item, _ref_ranges(refs), note))
    rows += [
        (2, "JST 1.25 mm 4-pin cable", "J1 to the CYD",
         "One to CN1 (GND, IO22 = SDA, IO27 = SCL, 3.3 V), one to P3 "
         "(IO35 = MATCH). Often supplied with the CYD - see "
         "[hardware_mapping.md](../../docs/hardware_mapping.md)"),
        (1, "Male pin header strip, 2.54 mm, 40-way", "adapters",
         "Legs for the adapter boards, if they don't come with them"),
        (1, "Protoboard", "-", f"{len(circuit.relays())} relay footprints"),
        (1, "Solid-core hookup wire, 22-24 AWG", "-",
         "Point-to-point wiring; keep NODE short (see 9.4)"),
    ]
    return rows


def bom_markdown(circuit: DigipotCircuit) -> str:
    """The order list, grouped for a distributor, from the component list."""
    groups: dict[str, list[Part]] = {}
    for part in circuit.parts:
        groups.setdefault(_order_key(part), []).append(part)
    relays = len(circuit.relays())
    lines = [
        "# Reprogrammable relay neuron - Bill of Materials",
        "",
        "Digipot build: nineteen relays, the weights in three MCP4461 pots.",
        "Generated by `digipot_export.py` from the same component list as the "
        "netlist and the LTspice schematic, so it cannot drift from the "
        "circuit. Edit the list there and re-export; don't edit this file.",
        "",
        "## Summary",
        "",
        "| | |",
        "|---|---|",
        f"| Parts on the netlist | **{len(circuit.parts)}** |",
        f"| Relays | {relays}, all {G6S_2.part} |",
        f"| Coil current, all relays energised | "
        f"{relays * G6S_2.nominal_a * 1000:.0f} mA |",
        "| Supply | regulated 5 V adapter (3 A), barrel jack J2, through "
        "F1 - see the power notes below |",
        "| Checked | no one-pin nets, every coil clamped, schematic netlists "
        "to the .cir - the export refuses to write otherwise |",
        "",
        "## Order list",
        "",
        "| Qty | Part | Refs | Notes |",
        "|---:|---|---|---|",
    ]
    for key, parts in groups.items():
        name, notes = ORDER_NOTES.get(key, (parts[0].value,
                                            parts[0].description))
        lines.append(f"| {len(parts)} | {name} | "
                     f"{_ref_ranges([p.ref for p in parts])} | {notes} |")
    lines += [
        "",
        "## Also needed (not on the netlist)",
        "",
        "| Qty | Item | For | Notes |",
        "|---:|---|---|---|",
    ] + [f"| {q} | {item} | {refs} | {notes} |"
         for q, item, refs, notes in bom_extras(circuit)] + [
        "",
        "**Power.** Use a regulated adapter: the MCP4461, LTC6078 and "
        "MCP23017 are damaged above 5.5 V, and an unregulated \"5 V\" "
        "adapter can idle at 6-7 V. Measure it unloaded before the first "
        "connection. Don't step down from 9 V or 12 V: a linear regulator "
        "would burn about 4 W, and a switcher puts ripple near a node with "
        "7.45 mV of margin. The absolute voltage matters little - the pots "
        "and the reference share the rail, so the comparison is ratiometric "
        "- but noise does, which is what C1, the decoupling and the analog "
        "filter are for.",
        "",
        "**Don't substitute the precision parts casually.** The margin is "
        "7.45 mV worst-case. An LM393 (up to 5 mV offset) or an MCP6002 as the "
        "buffers (up to 4.5 mV offset, which the coarse-bias buffer "
        "multiplies by up to 8/11 at the node) would consume most of it. If "
        "you substitute, check each part's maximum offset against the "
        "[error budget](../../docs/simulation_report.md#98-error-budget), or rely "
        "on the [calibration](../../docs/simulation_report.md#97-calibration) to "
        "absorb it.",
        "",
        "## What each reference designator does",
        "",
        "| Ref | Part | Role |",
        "|-----|------|------|",
    ] + [f"| `{p.ref}` | {p.manufacturer_part or p.value} | {p.description} |"
         for p in circuit.parts]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# Elements - one list, rendered as a netlist and as a schematic
# --------------------------------------------------------------------------


@dataclass
class Element:
    """One SPICE element, with the LTspice symbol that draws it.

    *pins* maps the symbol's pin names to nets in SPICE order, so the same
    element becomes a netlist line or a placed, labelled symbol. *group*
    says which part of the sheet it is drawn in.
    """

    name: str
    symbol: str
    pins: dict[str, str]
    value: str
    group: str
    note: str = ""


#: Nets on the host side of the board - I2C, the CYD's 3.3 V and the MATCH
#: readback. Logic, not simulated: parts touching them stay out of SPICE.
LOGIC_NETS = frozenset({"SDA", "SCL", "SDA_3V3", "SCL_3V3", "3V3", "MATCH"})


def _node(net: str) -> str:
    return "0" if net == "GND" else net


def elements(circuit: DigipotCircuit, *, stimulus: dict[int, str],
             sim_contacts: dict[int, str] | None = None) -> list[Element]:
    """Every simulated element, generated from the component list.

    *stimulus* gives each pixel source's value (a PWL for a transient).
    With *sim_contacts* the relay ranks are left out and each weight contact
    is switched by a control net instead - the analog core alone, for the
    512-input DC sweep.
    """
    spec = circuit.spec
    out: list[Element] = []
    add = out.append

    if sim_contacts is None:
        for i in range(N_INPUTS):
            net = circuit.pixel(i)
            add(Element(f"V{net}", "voltage", {"+": net, "-": "GND"},
                        stimulus[i], "drive", "pixel from the MCP23017"))

    for part in circuit.parts:
        pins = dict(part.pins)
        ref = part.ref
        if part.kind == "relay":
            if sim_contacts is not None:
                if ref in RELAY_NAMES:
                    i = RELAY_NAMES.index(ref)
                    add(Element(f"S{ref}_1NO", "sw",
                                {"A": pins["P1_COM"], "B": pins["P1_NO"],
                                 "NC+": sim_contacts[i], "NC-": "GND"},
                                "BIT", "analog", f"{ref} contact"))
                continue
            group = ("drive" if ref.startswith("KI") else
                     "output" if ref == "K10" else "weights")
            add(Element(f"L{ref}", "ind", {"A": pins["COIL+"], "B": f"{ref}_M"},
                        f"{spec.inductance_h:.5f}", group, f"{ref} coil"))
            add(Element(f"R{ref}", "res", {"A": f"{ref}_M", "B": f"{ref}_S"},
                        f"{spec.coil_ohm:g}", group, f"{ref} coil"))
            add(Element(f"VS{ref}", "voltage",
                        {"+": f"{ref}_S", "-": pins["COIL-"]}, "0", group,
                        f"{ref} coil current"))
            add(Element(f"BI{ref}", "bv", {"+": f"I_{ref}", "-": "GND"},
                        f"V=I(VS{ref})", group, f"{ref} coil current"))
            if ref == "K10":
                add(Element("BMA_K10", "bv", {"+": "MA_K10", "-": "GND"},
                            "V=1000*I(VSK10)", group,
                            "simulation only: K10 coil current in mA, to plot"))
                add(Element("BMARGIN", "bv", {"+": "MARGIN_MV", "-": "GND"},
                            "V=1000*(V(NODE)-V(VREF))", group,
                            "simulation only: the comparator's input, in mV"))
                add(Element("BMA_LAMP", "bv", {"+": "MA_LAMP", "-": "GND"},
                            "V=1000*I(D10)", group,
                            "simulation only: lamp current in mA, to plot"))
            com, no = pins["P1_COM"], pins["P1_NO"]
            add(Element(f"S{ref}_1NO", "sw",
                        {"A": com, "B": no, "NC+": f"I_{ref}", "NC-": "GND"},
                        "RLY_NO", "analog" if ref in RELAY_NAMES else group,
                        f"{ref} contact"))
        elif part.kind in ("diode", "led"):
            if sim_contacts is not None:
                continue                        # clamps and lamp: not analog
            if pins["A"].startswith("IND_"):
                continue                        # indicators: pole 2, unmodelled
            if {pins["A"], pins["K"]} == {"GND", "VCC"}:
                continue                        # supply guard: VCC is ideal
            add(Element(part.ref, "LED" if part.kind == "led" else "diode",
                        {"+": pins["A"], "-": pins["K"]},
                        "DLED" if part.kind == "led" else "D1N4148",
                        "output" if part.kind == "led" else "weights"))
        elif part.kind == "resistor":
            if LOGIC_NETS & set(pins.values()):
                continue                        # host side: not simulated
            if pins["1"].startswith("IND_"):
                continue                        # indicators: pole 2, unmodelled
            group = "output" if "LED" in pins["1"] else "analog"
            if sim_contacts is not None and group == "output":
                continue
            name = ref if ref.startswith("R") else f"R{ref}"
            add(Element(name, "res", {"A": pins["1"], "B": pins["2"]},
                        part.value, group, part.description.split(" - ")[0]))
        elif part.kind == "nettie":
            # A net tie is a wire; SPICE wants a resistance, so 1 mOhm.
            add(Element(f"R{ref}", "res", {"A": pins["1"], "B": pins["2"]},
                        "1m", "analog", part.description.split(" - ")[0]))
        elif part.kind == "capacitor":
            if LOGIC_NETS & set(pins.values()):
                continue
            if part.value == "470u" or sim_contacts is None or part.value == "1u":
                add(Element(ref, "cap", {"A": pins["1"], "B": pins["2"]},
                            part.value, "analog" if part.value == "1u" else "drive"))
        elif part.value == DRIVER:
            if sim_contacts is not None:
                continue
            for k in range(1, 9):
                inp, outp = pins[f"I{k}"], pins[f"O{k}"]
                if "NC" in (inp, outp):
                    continue
                group = "output" if inp == "CMP_OUT" else "drive"
                add(Element(f"S{ref}_{k}", "sw",
                            {"A": outp, "B": "GND", "NC+": inp, "NC-": "GND"},
                            "DRV_IN", group, f"{ref} channel {k}"))
                add(Element(f"D{ref}_{k}", "diode", {"+": outp, "-": "VCC"},
                            "D1N4148", group, f"{ref} clamp {k}"))
        elif part.value == POT:
            for k in range(4):
                wiper = pins[f"P{k}W"]
                if wiper == "NC":
                    continue
                channel = wiper.removeprefix("WIPER_")
                mid = f"{ref}_{k}W"
                code = f"CODE_{channel}"
                add(Element(f"R{ref}_{k}A", "res", {"A": pins[f"P{k}A"], "B": mid},
                            f"{{RA_{channel}}}", "analog", f"{ref} P{k} A-W"))
                add(Element(f"R{ref}_{k}B", "res", {"A": mid, "B": pins[f"P{k}B"]},
                            f"{{RB_{channel}}}", "analog", f"{ref} P{k} W-B"))
                add(Element(f"R{ref}_{k}W", "res", {"A": mid, "B": wiper},
                            "{RW}", "analog", f"{ref} P{k} wiper"))
        elif part.value == BUFFER:
            add(Element(f"X{ref}A", "Opamps\\LTC6078",
                        {"IN+": pins["+INA"], "IN-": pins["-INA"],
                         "VCC": pins["V+"], "VEE": pins["V-"],
                         "OUT": pins["OUTA"]}, BUFFER, "analog",
                        "coarse bias buffer"))
            add(Element(f"X{ref}B", "Opamps\\LTC6078",
                        {"IN+": pins["+INB"], "IN-": pins["-INB"],
                         "VCC": pins["V+"], "VEE": pins["V-"],
                         "OUT": pins["OUTB"]}, BUFFER, "analog",
                        "reference buffer"))
        elif part.value == COMPARATOR:
            add(Element(f"X{ref}", "Comparators\\LT1716",
                        {"In+": pins["+IN"], "In-": pins["-IN"],
                         "V+": pins["V+"], "V-": pins["V-"],
                         "OUT": pins["OUT"]}, COMPARATOR, "analog",
                        "comparator"))
    return out


def models(*, dc: bool = False) -> list[str]:
    spec = G6S_2
    lines = [
        ".lib LT1716.sub",
        ".lib LTC5.lib",
        f".param RAB={POT_RAB:g} RW={POT_RW:g}",
        f".model RLY_NO SW(Ron={spec.contact_ohm:g} Roff={CONTACT_OFF_OHM:g} "
        f"Vt={spec.switch_it:.6f} Vh={spec.switch_ih:.6f})",
    ]
    if dc:
        lines.append(f".model BIT SW(Ron={spec.contact_ohm:g} "
                     f"Roff={CONTACT_OFF_OHM:g} Vt=0.5 Vh=0)")
    else:
        lines += [".model D1N4148 D(Is=2.5n Rs=0.6 N=1.7 Cjo=4p)",
                  ".model DLED D(Is=1e-20 N=2 Rs=5)",
                  f".model DRV_IN SW(Ron={DRIVER_RON:g} Roff=100Meg "
                  "Vt=1.5 Vh=0.1)"]
    return lines


def code_params(pots: PotProgram) -> list[str]:
    """``.param`` lines: the twelve wiper registers, and the two halves of
    each pot they set - R_AB split at the tap, never quite zero."""
    registers = pots.registers()
    names = [c for c, _r, _p in CHANNELS]
    lines = [".param " + " ".join(f"CODE_{n}={r}" for n, r in
                                  zip(names[:6], registers[:6])),
             ".param " + " ".join(f"CODE_{n}={r}" for n, r in
                                  zip(names[6:], registers[6:]))]
    for n in names:
        lines.append(f".param RA_{n}={{RAB*max(1-CODE_{n}/256,1u)}} "
                     f"RB_{n}={{RAB*max(CODE_{n}/256,1u)}}")
    return lines


def element_line(e: Element) -> str:
    nets = " ".join(_node(net) for net in e.pins.values())
    return f"{e.name} {nets} {e.value}"


# --------------------------------------------------------------------------
# Netlists
# --------------------------------------------------------------------------

#: A transient run shows each frame for this long, then blanks the pixels.
FRAME_MS, GAP_MS = 40.0, 30.0


@dataclass
class Frame:
    label: str
    bits: list[int]

    @property
    def text(self) -> str:
        return "".join(map(str, self.bits))


def frame_times(frames: Sequence[Frame]) -> list[tuple[float, float]]:
    """(start, end) in ms of each frame; the pixels blank between them."""
    return [(1.0 + k * (FRAME_MS + GAP_MS),
             1.0 + k * (FRAME_MS + GAP_MS) + FRAME_MS)
            for k in range(len(frames))]


def pixel_pwl(frames: Sequence[Frame], index: int, high: float = 5.0) -> str:
    points = ["0 0"]
    for (start, end), frame in zip(frame_times(frames), frames):
        level = high * frame.bits[index]
        points += [f"{start:g}m 0", f"{start + 0.001:g}m {level:g}",
                   f"{end:g}m {level:g}", f"{end + 0.001:g}m 0"]
    return "PWL(" + " ".join(points) + ")"


def transient_netlist(circuit: DigipotCircuit, pots: PotProgram, digit: int,
                      frames: Sequence[Frame]) -> str:
    """The whole build, relays included, run through a sequence of frames."""
    stimulus = {i: pixel_pwl(frames, i) for i in range(N_INPUTS)}
    parts = elements(circuit, stimulus=stimulus)
    times = frame_times(frames)
    stop = times[-1][1] + GAP_MS
    w: list[str] = []
    w.append(f'* Reprogrammable relay neuron, programmed for "{digit}"')
    w.append("* Generated by digipot_export.py from the component list.")
    for (start, _end), frame in zip(times, frames):
        w.append(f"* {start:5.0f} ms  {frame.text}  {frame.label}")
    w.append("")
    w += models()
    w += code_params(pots)
    w.append(f"VCC VCC 0 DC {circuit.VCC:g}")
    w.append("")
    for e in parts:
        w.append(element_line(e))
    w.append("")
    # plotwinsize=0 keeps every point: compressed flat stretches otherwise
    # render as faint interpolation in LTspice's waveform viewer.
    w.append(".options method=gear plotwinsize=0")
    w.append(f".tran 0 {stop:g}m 0 20u")
    for k, (start, end) in enumerate(times):
        at = f"{end - 1:g}m"
        w.append(f".meas TRAN node{k} FIND V(NODE)-V(VREF) AT {at}")
        w.append(f".meas TRAN cmp{k} FIND V(CMP_OUT) AT {at}")
        w.append(f".meas TRAN k10_{k} FIND I(VSK10) AT {at}")
        w.append(f".meas TRAN lamp{k} FIND I(D10) AT {at}")
        w.append(f".meas TRAN cmpmax{k} MAX V(CMP_OUT) FROM {start:g}m "
                 f"TO {end + GAP_MS:g}m")
        w.append(f".meas TRAN k10max{k} MAX I(VSK10) FROM {start:g}m "
                 f"TO {end + GAP_MS:g}m")
        w.append(f".meas TRAN tcmp{k} WHEN V(CMP_OUT)=2.5 RISE=1 "
                 f"TD={start:g}m")
        w.append(f".meas TRAN tk10_{k} WHEN I(VSK10)={G6S_2.operate_a:.5f} "
                 f"RISE=1 TD={start:g}m")
    w.append(".end")
    return "\n".join(w) + "\n"


def dc_netlist(circuit: DigipotCircuit, pots: PotProgram, digit: int) -> str:
    """The analog core over all 512 inputs: one DC point per pattern.

    The relays are replaced by their contacts, switched by bits decoded from
    the step number, so every pattern sees the real pots, resistors, buffer,
    reference and comparator. Step N is pattern N in model.all_patterns().
    """
    controls = {i: f"BIT{i}" for i in range(N_INPUTS)}
    parts = elements(circuit, stimulus={}, sim_contacts=controls)
    w = [f'* Reprogrammable relay neuron, "{digit}": analog core, 512 inputs',
         "* Generated by digipot_export.py from the component list.", ""]
    w += models(dc=True)
    w += code_params(pots)
    w.append(f"VCC VCC 0 DC {circuit.VCC:g}")
    for i in range(N_INPUTS):
        k = N_INPUTS - 1 - i
        w.append(f"VBIT{i} BIT{i} 0 {{floor(N/{2 ** k})-2*floor(N/{2 ** (k + 1)})}}")
    w.append("VDUMMY DUMMY 0 0")
    for e in parts:
        w.append(element_line(e))
    w.append(".step param N 0 511 1")
    # LTspice refuses a one-point sweep, so sweep an unconnected source over
    # two points and read the first.
    w.append(".dc VDUMMY 0 1 1")
    w.append(".meas DC node FIND V(NODE)-V(VREF) AT 0")
    w.append(".meas DC cmp FIND V(CMP_OUT) AT 0")
    w.append(".meas DC avcc FIND V(AVCC) AT 0")
    w.append(".end")
    return "\n".join(w) + "\n"


# --------------------------------------------------------------------------
# Running LTspice
# --------------------------------------------------------------------------


def run(netlist: Path) -> str:
    exe = find_ltspice()
    if exe is None:
        raise FileNotFoundError("LTspice not found")
    log = netlist.with_suffix(".log")
    if log.exists():
        log.unlink()
    subprocess.run([str(exe), "-b", "-Run", str(netlist)],
                   capture_output=True, timeout=900)
    if not log.exists():
        raise RuntimeError(f"LTspice produced no log for {netlist.name}")
    raw = log.read_bytes()
    # LTspice writes the log as UTF-16 when it contains a stepped run.
    text = (raw.decode("utf-16-le", errors="replace") if raw[1:2] == b"\x00"
            else raw.decode("utf-8", errors="replace"))
    return text


def parse_measures(text: str) -> dict[str, float | None]:
    """Single-run ``.meas`` results; ``None`` for one that failed."""
    out: dict[str, float | None] = {}
    for line in text.splitlines():
        head = re.match(r"^(\w+):\s*(.*)$", line)
        if not head:
            continue
        name, body = head.group(1).lower(), head.group(2)
        # WHEN measurements (named t...) report the time after an upper-case
        # AT; FIND and MAX report the value after the first "=".
        match = (re.search(r"\bAT\s+([-\d.eE+]+)", body) if name.startswith("t")
                 else re.search(r"=\s*([-\d.eE+]+)", body))
        if match:
            out[name] = float(match.group(1))
    for match in re.finditer(r'Measurement "(\w+)" FAIL', text):
        out[match.group(1).lower()] = None
    return out


def parse_stepped(text: str) -> dict[str, list[float]]:
    """``.meas`` results of a stepped run, one list per measurement."""
    out: dict[str, list[float]] = {}
    current = None
    for line in text.splitlines():
        head = re.match(r"^Measurement:\s*(\w+)", line)
        if head:
            current = head.group(1).lower()
            out[current] = []
            continue
        row = re.match(r"^\s*(\d+)\s+([-\d.eE+]+)", line)
        if current and row:
            out[current].append(float(row.group(2)))
        elif current and not line.strip():
            current = None
    return out


# --------------------------------------------------------------------------
# Test frames for each digit
# --------------------------------------------------------------------------


def modal(library: DigitLibrary, digit: int) -> list[int]:
    row = int(library.train_counts[:, digit].argmax())
    return [int(b) for b in all_patterns()[row]]


def frames_for(library: DigitLibrary, digit: int) -> list[Frame]:
    """Three frames: the digit, its hardest rival, and the easiest reject.

    All three are the commonest 3x3 shape of a real handwritten digit, so
    the run shows the detector on typical input rather than hand-picked
    patterns.
    """
    separability = library.separability[digit]
    others = [d for d in DIGITS if d != digit]
    rival = min(others, key=lambda d: separability[d])
    easy = max(others, key=lambda d: separability[d])
    return [Frame(f'a handwritten "{digit}"', modal(library, digit)),
            Frame(f'"{rival}" (hardest rival)', modal(library, rival)),
            Frame(f'"{easy}" (easiest reject)', modal(library, easy))]


# --------------------------------------------------------------------------
# Schematic
# --------------------------------------------------------------------------

#: Which pin is the top and which the bottom when a part is drawn upright.
ENDS: dict[str, tuple[str, str]] = {
    "res": ("A", "B"), "ind": ("A", "B"), "cap": ("A", "B"),
    "voltage": ("+", "-"), "bv": ("+", "-"), "sw": ("A", "B"),
    "diode": ("+", "-"), "LED": ("+", "-")}

#: Channel spacing on the core sheet: room for a pot, its wiper and labels.
CORE_PITCH = 320

#: The three sheets, in the order they sit side by side on the full drawing.
SECTIONS: tuple[str, ...] = ("core", "output", "relays")


class Sheet:
    """Lays elements out as upright chains joined by wires.

    Consecutive elements of a chain share a net - the bottom of one is the
    top of the next - and :meth:`chain` checks that, so the drawing cannot
    connect what the netlist does not. Pins that do not join the chain
    carry their net name as a label, which is also how LTspice connects
    them.
    """

    def __init__(self, parts: Sequence[Element]) -> None:
        self.asc = AscBuilder()
        self.parts = {e.name: e for e in parts}
        self.placed: set[str] = set()

    def element(self, name: str) -> Element:
        return self.parts[name]

    def _put(self, e: Element, x: int, y: int, anchor: str) -> dict:
        dx, dy = symbol_pins(e.symbol)[anchor]
        pins = self.asc.place(e.symbol, x - dx, y - dy, e.name, e.value)
        self.placed.add(e.name)
        return pins

    def label(self, at: tuple[int, int], net: str) -> None:
        self.asc.flag(at, "0" if net == "GND" else net)

    def chain(self, names: Sequence[str], x: int, y: int, *,
              label_top: bool = True, label_bottom: bool = True,
              label_junctions: bool = True,
              gap: int = 16) -> tuple[tuple[int, int], tuple[int, int]]:
        """Stack *names* downwards from (x, y); returns (top, bottom) points."""
        first = last = None
        previous: Element | None = None
        for name in names:
            e = self.element(name)
            top, bottom = ENDS[e.symbol]
            if previous is not None:
                shared = previous.pins[ENDS[previous.symbol][1]]
                if shared != e.pins[top]:
                    raise ValueError(f"{previous.name} -> {name}: "
                                     f"{shared} is not {e.pins[top]}")
            pins = self._put(e, x, y if last is None else last[1] + gap, top)
            if last is not None:
                self.asc.wire(last, pins[top])
                # A wire alone gives the junction an automatic name, so a
                # part elsewhere labelled with this net would not reach it.
                # Label the junction whenever the net leaves the chain.
                if label_junctions and any(
                        n not in names and shared in other.pins.values()
                        for n, other in self.parts.items()):
                    self.label(last, shared)
            for pin, net in e.pins.items():
                if pin not in (top, bottom):
                    self.label(pins[pin], net)
            first = first or pins[top]
            last = pins[bottom]
            previous = e
        if label_top:
            self.label(first, self.element(names[0]).pins[
                ENDS[self.element(names[0]).symbol][0]])
        if label_bottom:
            self.label(last, previous.pins[ENDS[previous.symbol][1]])
        return first, last

    def loose(self, name: str, x: int, y: int) -> dict:
        """Place one element on its own, every pin labelled."""
        e = self.element(name)
        pins = self._put(e, x, y, next(iter(symbol_pins(e.symbol))))
        for pin, net in e.pins.items():
            self.label(pins[pin], net)
        return pins

    def title(self, at: tuple[int, int], text: str) -> None:
        self.asc.text(at, text)


def _draw_core(sheet: Sheet, x0: int, y0: int, *,
               channels: Sequence[str] | None = None,
               comparator: bool = True) -> None:
    """Pots, contacts, summing resistors, the node, reference, comparator.

    *channels* limits which pot channels are drawn and *comparator* whether
    the node's far end is - so a view can show part of the core legibly.
    """
    sheet.title((x0, y0 - 96), "POTS, CONTACTS AND SUMMING NODE  "
                               "(3x MCP4461-502, 1 MOhm 0.1% summing)")
    pitch = CORE_PITCH
    bottoms = []
    drawn = [c for c in CHANNELS if channels is None or c[0] in channels]
    for c, (channel, ref, k) in enumerate(drawn):
        x = x0 + c * pitch
        sheet.title((x - 16, y0 - 48), channel)
        # The pot as its two halves, VCC to GND, and the wiper off the tap.
        # The tap is wired to the wiper resistor below, so it needs no label.
        _top, _bottom = sheet.chain([f"R{ref}_{k}A", f"R{ref}_{k}B"], x, y0,
                                    label_junctions=False)
        tap = (x, y0 + 88)
        signal = x + 144
        sheet.asc.wire(tap, (signal, tap[1]))
        if channel.startswith("W"):
            relay = RELAY_NAMES[int(channel[1:]) - 1]
            names = [f"R{ref}_{k}W", f"S{relay}_1NO",
                     _summing(sheet, f"SUM_{channel}")]
            _t, bottom = sheet.chain(names, signal, tap[1], label_top=False,
                                     label_bottom=False)
            bottoms.append(bottom)
        elif channel == "BC":
            _t, wiper = sheet.chain([f"R{ref}_{k}W"], signal, tap[1],
                                    label_top=False, label_bottom=False)
            # The buffer sits below the wiper, its output running on down
            # through R/8 to the node; IN- takes the output by label.
            # Down beside the op-amp, then in from the side: a wire running
            # straight down to IN+ would pass through IN- on the way, and
            # LTspice joins any pin a wire crosses.
            buffer = sheet.element("XU8A")
            pins = sheet._put(buffer, signal + 48, wiper[1] + 128, "IN+")
            corner = (wiper[0], pins["IN+"][1])
            sheet.asc.wire(wiper, corner)
            sheet.asc.wire(corner, pins["IN+"])
            for pin in ("IN-", "VCC", "VEE"):
                sheet.label(pins[pin], buffer.pins[pin])
            out = pins["OUT"]
            sheet.label(out, "BUF_BC")
            names = _series(sheet, "BUF_BC")
            _t, bottom = sheet.chain(names, out[0] + 48, out[1] + 32,
                                     label_top=False, label_bottom=False)
            sheet.asc.wire(out, (out[0] + 48, out[1]))
            sheet.asc.wire((out[0] + 48, out[1]), _t)
            bottoms.append(bottom)
        else:
            names = [f"R{ref}_{k}W"] + _series(sheet, f"WIPER_{channel}")
            _t, bottom = sheet.chain(names, signal, tap[1], label_top=False,
                                     label_bottom=False)
            bottoms.append(bottom)

    # The summing node: every channel's resistor lands on one bus.
    bus_y = max(b[1] for b in bottoms) + 48
    for b in bottoms:
        sheet.asc.wire(b, (b[0], bus_y))
    x_cmp = x0 + len(drawn) * pitch + 160
    if not comparator:
        sheet.asc.wire((bottoms[0][0], bus_y), (x_cmp, bus_y))
        sheet.label((x_cmp, bus_y), "NODE")
        return
    comparator = sheet.element("XU9")
    pins = sheet._put(comparator, x_cmp, bus_y, "In+")
    sheet.asc.wire((bottoms[0][0], bus_y), pins["In+"])
    sheet.label((bottoms[0][0], bus_y), "NODE")
    for pin in ("In-", "V+", "V-", "OUT"):
        sheet.label(pins[pin], comparator.pins[pin])
    sheet.title((x_cmp - 64, bus_y + 80), "LT1716: fires when NODE > VREF")

    # The reference: VCC/2, buffered, so it tracks the pots' supply.
    x_ref = x_cmp + 256
    sheet.title((x_ref - 32, y0 - 48), "2.5 V REFERENCE")
    divider = [e for e in sheet.parts.values() if e.symbol == "res"]
    top_r = next(e.name for e in divider if e.pins.get("B") == "VREF_DIV")
    bottom_r = next(e.name for e in divider if e.pins.get("A") == "VREF_DIV")
    sheet.chain([top_r, bottom_r], x_ref, y0)
    sheet.loose("C11", x_ref + 96, y0 + 96)
    sheet.title((x_ref + 192, y0 - 48), "ANALOG RAIL")
    sheet.loose("R22", x_ref + 224, y0)                  # VCC -> AVCC
    sheet.loose("RNT1", x_ref + 224, y0 + 192)           # AGND -> GND
    buffer = sheet.element("XU8B")
    pins = sheet._put(buffer, x_ref + 64, y0 + 272, "IN+")
    for pin, net in buffer.pins.items():
        sheet.label(pins[pin], net)


def _summing(sheet: Sheet, net: str) -> str:
    return next(e.name for e in sheet.parts.values()
                if e.symbol == "res" and e.pins.get("A") == net
                and e.pins.get("B") == "NODE")


def _series(sheet: Sheet, start: str) -> list[str]:
    """The resistors from *start* to NODE, in order."""
    names, net = [], start
    while net != "NODE":
        e = next(e for e in sheet.parts.values()
                 if e.symbol == "res" and e.pins.get("A") == net
                 and not e.name.startswith("RU"))
        names.append(e.name)
        net = e.pins["B"]
    return names


def _draw_output(sheet: Sheet, x0: int, y0: int) -> None:
    """The comparator's sink channel, K10 and the lamp."""
    sheet.title((x0 - 32, y0 - 96), "OUTPUT: COMPARATOR -> SINK CHANNEL -> "
                                    "K10 -> LAMP")
    sheet.chain(["LK10", "RK10", "VSK10", "SU2_2"], x0, y0)
    sheet.loose("DU2_2", x0 + 176, y0 + 288)
    sheet.loose("R21", x0 + 176, y0 + 512)          # CMP_OUT pull-up
    lamp =[e.name for e in sheet.parts.values()
            if e.symbol == "res" and e.pins.get("A") == "LED_K"]
    sheet.chain(["SK10_1NO", "D10"] + lamp, x0 + 400, y0)
    sheet.title((x0 + 560, y0 - 16), "coil-current sense (drives the "
                                     "contact) and a mA copy to plot")
    sheet.loose("BIK10", x0 + 640, y0 + 64)
    sheet.loose("BMA_K10", x0 + 640, y0 + 256)
    sheet.title((x0 + 560, y0 + 432), "comparator input, in mV, to plot")
    sheet.loose("BMARGIN", x0 + 640, y0 + 496)
    sheet.loose("BMA_LAMP", x0 + 640, y0 + 688)


def _draw_relays(sheet: Sheet, x0: int, y0: int,
                 pixels: Sequence[int] = range(N_INPUTS)) -> None:
    """Per pixel: sink channel and input relay, then its weight relay.

    Left column: VCC, the input coil, its current sense, the sink channel.
    Right column: the input contact, which feeds the weight coil. Clamps
    and current-sense sources sit beside them; the pixel sources, whose
    PWL values are long, are listed underneath.
    """
    sheet.title((x0 - 32, y0 - 96), "INPUT RANK KI (sunk by 2x TBD62083) "
                                    "AND WEIGHT RANK K")
    pitch = 448
    for n, i in enumerate(pixels):
        x = x0 + n * pitch
        u, channel = (1, i + 1) if i < 8 else (2, 1)
        ki, k = f"KI{i + 1}", RELAY_NAMES[i]
        sheet.title((x - 32, y0 - 48), f"pixel P{i}: {ki} -> {k}")
        sheet.chain([f"L{ki}", f"R{ki}", f"VS{ki}", f"SU{u}_{channel}"],
                    x, y0)
        sheet.chain([f"S{ki}_1NO", f"L{k}", f"R{k}", f"VS{k}"], x + 176, y0)
        sheet.loose(f"DU{u}_{channel}", x + 32, y0 + 480)
        sheet.loose(f"D{i + 1}", x + 208, y0 + 480)
        sheet.loose(f"BI{ki}", x + 16, y0 + 640)
        sheet.loose(f"BI{k}", x + 192, y0 + 640)
        sheet.loose(f"VPIX_P{i}", x0 - 16, y0 + 880 + n * 128)
    if N_INPUTS - 1 in pixels:
        caps = [e.name for e in sheet.parts.values()
                if e.symbol == "cap" and e.name != "C11"]
        x_caps = x0 + len(pixels) * pitch + 64
        sheet.title((x_caps - 32, y0 - 48), "SUPPLY DECOUPLING")
        for n, name in enumerate(caps):
            sheet.loose(name, x_caps + (n % 2) * 128, y0 + (n // 2) * 128)


def ltspice_schematic(circuit: DigipotCircuit, pots: PotProgram, digit: int,
                      frames: Sequence[Frame], *,
                      sections: Sequence[str] = SECTIONS) -> str:
    """Draw the transient netlist - every element, as a laid-out circuit.

    With all *sections* the sheet simulates as it stands: it holds every
    element :func:`transient_netlist` writes, and the analyses as
    directives. A subset draws just those parts, for reading a section at a
    size LTspice can show legibly; such a sheet is a view, not a circuit.
    """
    stimulus = {i: pixel_pwl(frames, i) for i in range(N_INPUTS)}
    parts = elements(circuit, stimulus=stimulus)
    sheet = Sheet(parts)
    registers = pots.registers()
    sheet.title((0, -400), f'Reprogrammable relay neuron - programmed for '
                           f'"{digit}"   (generated by digipot_export.py '
                           "from the component list)")
    sheet.title((0, -352), "Wiper registers  W1-W9: "
                + " ".join(map(str, registers[:9]))
                + "    bias x8 / x2 / x1: " + " ".join(map(str, registers[9:])))

    x = 0
    if "core" in sections:
        _draw_core(sheet, 64, 0)
        x += (len(CHANNELS) + 3) * CORE_PITCH + 256
    if "weights" in sections:
        _draw_core(sheet, 64, 0, channels=[c for c, _r, _k in CHANNELS
                                             if c.startswith("W")],
                   comparator=False)
    if "bias" in sections:
        _draw_core(sheet, 64, 0, channels=("BC", "BM", "BF"))
    if "output" in sections:
        _draw_output(sheet, x + 64, 0)
        x += 1024
    if "relays" in sections:
        _draw_relays(sheet, 64 if x == 0 else x + 64, 0)
    if "relays_a" in sections:
        _draw_relays(sheet, 64, 0, pixels=range(0, 5))
    if "relays_b" in sections:
        _draw_relays(sheet, 64, 0, pixels=range(5, N_INPUTS))

    if tuple(sections) == SECTIONS:
        missing = set(sheet.parts) - sheet.placed
        if missing:
            raise ValueError(f"not drawn: {sorted(missing)}")
        lines = models() + code_params(pots) + [
            f"VCC VCC 0 DC {circuit.VCC:g}", ".options method=gear",
            f".tran 0 {frame_times(frames)[-1][1] + GAP_MS:g}m 0 20u"]
        y = 1400
        for n, line in enumerate(lines):
            sheet.asc.text((64, y + n * 40), line, directive=True)
        for n, ((start, _end), frame) in enumerate(zip(frame_times(frames),
                                                       frames)):
            sheet.asc.text((64, y + (len(lines) + 1 + n) * 40),
                           f"{start:.0f} ms: {frame.text}  {frame.label}")
    else:
        sheet.title((0, -304), "A view of one section: simulate digipot.asc, "
                               "which holds the whole circuit.")
    return sheet.asc.render()


def schematic_mismatches(asc: Path, cir_text: str) -> list[str]:
    """Netlist *asc* with LTspice and compare it to *cir_text*, net for net.

    Element names and values must match, and the nets must map one-to-one -
    a wired junction gets an automatic name, so names alone prove nothing.
    This caught the drawing leaving every flyback clamp unconnected, and a
    wire through an op-amp pin shorting the coarse bias to its buffer.
    """
    exe = find_ltspice()
    if exe is None:
        return []
    subprocess.run([str(exe), "-netlist", str(asc)], capture_output=True,
                   timeout=120)
    raw = asc.with_suffix(".net").read_bytes()
    drawn = (raw.decode("utf-16-le") if raw[1:2] == b"\x00"
             else raw.decode("utf-8", errors="replace"))
    pin_count = {"R": 2, "L": 2, "C": 2, "D": 2, "V": 2, "B": 2, "S": 4, "X": 5}

    def parse(text: str) -> dict[str, tuple[list[str], str]]:
        out = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line[0] in "*.;!":
                continue
            parts = line.split()
            name = parts[0].upper().replace("X\u00a7", "")
            n = pin_count[name[0]]
            # LTspice annotates subcircuit pins after ";" and writes micro
            # as a Greek mu.
            value = (" ".join(parts[1 + n:]).split(";")[0].strip().upper()
                     .replace("\u039c", "U").replace("\u00b5", "U"))
            out[name] = ([p.upper() for p in parts[1:1 + n]], value)
        return out

    want, got = parse(cir_text), parse(drawn)
    problems = [f"only in one: {name}" for name in sorted(set(want) ^ set(got))]
    forward: dict[str, str] = {}
    backward: dict[str, str] = {}
    for name, (nodes, value) in want.items():
        if name not in got:
            continue
        other, drawn_value = got[name]
        if value != drawn_value:
            problems.append(f"{name}: value {value} drawn as {drawn_value}")
        for a, b in zip(nodes, other):
            if forward.setdefault(a, b) != b or backward.setdefault(b, a) != a:
                problems.append(f"{name}: net {a} is split or joined "
                                f"in the drawing")
    return problems


# --------------------------------------------------------------------------
# Simulation of every digit
# --------------------------------------------------------------------------


@dataclass
class DigitResult:
    digit: int | str                     # a digit, or a Flappy Bird profile
    agree: int = 0
    worst_mv: float = 0.0
    worst_pattern: str = ""
    max_skew_mv: float = 0.0
    frames: list[dict] = field(default_factory=list)


def simulate_digit(circuit: DigipotCircuit, library: DigitLibrary, digit: int,
                   work: Path) -> DigitResult:
    return simulate_program(circuit, digit, library[digit].pots,
                            frames_for(library, digit), work)


def simulate_program(circuit: DigipotCircuit, digit: int | str, pots: PotProgram,
                     frames: Sequence[Frame], work: Path) -> DigitResult:
    """DC over all 512 inputs, then the full build through *frames*."""
    result = DigitResult(digit)

    dc = work / f"digipot_dc_{digit}.cir"
    dc.write_text(dc_netlist(circuit, pots, digit), encoding="utf-8")
    stepped = parse_stepped(run(dc))
    node = np.array(stepped["node"]) * 1000.0
    fired = np.array(stepped["cmp"]) > circuit.VCC / 2
    patterns = all_patterns().astype(int)
    expected = np.array([pots.fires(p) for p in patterns])
    # The ideal node is for an exact 5 V pot rail; the real one runs from
    # AVCC, R22 below VCC, and scales with it - a ratio the comparator
    # never sees, so it is taken out before the skew is measured.
    rail = np.array(stepped["avcc"]) / circuit.VCC
    ideal = np.array([pots.node_mv(p) for p in patterns]) * rail
    result.agree = int((fired == expected).sum())
    tight = int(np.abs(node).argmin())
    result.worst_mv = float(abs(node[tight]))
    result.worst_pattern = "".join(map(str, patterns[tight]))
    result.max_skew_mv = float(np.abs(node - ideal).max())

    tran = work / f"digipot_tran_{digit}.cir"
    tran.write_text(transient_netlist(circuit, pots, digit, frames),
                    encoding="utf-8")
    measured = parse_measures(run(tran))
    for k, (frame, (start, _end)) in enumerate(zip(frames, frame_times(frames))):
        fires = pots.fires(frame.bits)
        k10 = measured.get(f"k10_{k}") or 0.0
        t_k10 = measured.get(f"tk10_{k}")
        result.frames.append({
            "label": frame.label, "bits": frame.text, "expected": fires,
            "node_mv": (measured.get(f"node{k}") or 0.0) * 1000.0,
            "cmp_v": measured.get(f"cmp{k}") or 0.0,
            "k10_ma": abs(k10) * 1000.0,
            "lamp_ma": abs(measured.get(f"lamp{k}") or 0.0) * 1000.0,
            "fired": abs(k10) > G6S_2.operate_a,
            "t_lamp_ms": (t_k10 * 1000.0 - start) if t_k10 is not None
            and t_k10 * 1000.0 < start + FRAME_MS + GAP_MS else None,
            "glitch": (not fires and (measured.get(f"k10max{k}") or 0.0)
                       > G6S_2.operate_a),
        })
    return result


def simulate_all(circuit: DigipotCircuit, library: DigitLibrary,
                 work: Path) -> list[DigitResult]:
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for digit in DIGITS:
        print(f"  simulating \"{digit}\" ...", flush=True)
        results.append(simulate_digit(circuit, library, digit, work))
    return results


def flappy_frames(program) -> list[Frame]:
    """Three frames a real game put on the relays: the program's commonest
    flap, its commonest wait, and the frame it met nearest the threshold."""
    import flappy

    seen: dict[int, int] = {}
    g = flappy.reset(90000)
    while not g.over:
        bits = flappy.sense(g)
        seen[bits] = seen.get(bits, 0) + 1
        flappy.step(g, program.flaps(bits))
    flap = max((b for b in seen if program.flaps(b)), key=seen.__getitem__)
    wait = max((b for b in seen if not program.flaps(b)), key=seen.__getitem__)
    tight = min((b for b in seen if b not in (flap, wait)),
                key=lambda b: (abs(program.node(b)), -seen[b]))
    return [Frame("its commonest flap", flappy.bit_list(flap)),
            Frame("its commonest wait", flappy.bit_list(wait)),
            Frame("nearest the threshold", flappy.bit_list(tight))]


def simulate_flappy(circuit: DigipotCircuit, work: Path) -> list[DigitResult]:
    """The Flappy Bird programs: twelve codes each, like a digit's."""
    import flappy

    work.mkdir(parents=True, exist_ok=True)
    results = []
    for program in flappy.load_programs():
        print(f"  simulating {program.profile} ...", flush=True)
        results.append(simulate_program(circuit, program.profile, program.pots,
                                        flappy_frames(program), work))
    return results


def format_results(results: Sequence[DigitResult]) -> str:
    lines = [
        "DC, analog core, all 512 inputs: comparator vs the pot program",
        "",
        "digit   agree    tightest input      margin at node   loading skew",
        "-" * 70,
    ]
    for r in results:
        lines.append(f'  "{r.digit}"   {r.agree}/512   {r.worst_pattern}'
                     f"          {r.worst_mv:6.2f} mV       "
                     f"{r.max_skew_mv:5.2f} mV")
    lines += ["", "Transient, whole build (relays, pots, comparator, K10), "
                  "three frames each", "",
              "digit  frame                     bits       node mV   K10 mA"
              "  lamp ms  verdict",
              "-" * 86]
    for r in results:
        for f in r.frames:
            verdict = "FIRE" if f["fired"] else "hold"
            ok = "ok" if f["fired"] == f["expected"] else "MISMATCH"
            lamp = f"{f['t_lamp_ms']:.2f}" if f["fired"] and f["t_lamp_ms"] else "-"
            glitch = "  GLITCH" if f["glitch"] else ""
            lines.append(f'  "{r.digit}"  {f["label"]:<25} {f["bits"]}  '
                         f"{f['node_mv']:+8.2f}  {f['k10_ma']:6.2f}  "
                         f"{lamp:>7}  {verdict} {ok}{glitch}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    parser.add_argument("--out", type=Path, default=None,
                        help="where to write (default: circuit/digipot for "
                             "pixels; circuit/digipot/_sim/features for "
                             "features, so the tracked pixel files stay)")
    parser.add_argument("--digit", type=int, choices=DIGITS, default=5,
                        help="digit the written netlist and schematic are "
                             "programmed for (default: 5)")
    parser.add_argument("--simulate", action="store_true",
                        help="run all ten digits through LTspice")
    parser.add_argument("--inputs", choices=INPUTS, default=MODE_PIXELS,
                        help="which library's programs: 3x3 pixels (default) "
                             "or the nine features - the circuit is the same")
    parser.add_argument("--flappy", action="store_true",
                        help="run the three Flappy Bird programs through "
                             "LTspice instead - the circuit is the same")
    args = parser.parse_args(argv)

    circuit = DigipotCircuit()
    problems = check_circuit(circuit)
    if problems:
        print("The component list is not buildable:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    if args.flappy:
        results = simulate_flappy(circuit, args.out or DEFAULT_OUT / "_sim" / "flappy")
        print()
        return _report(results, "every Flappy Bird program matches its pots "
                                "in LTspice")

    library = DigitLibrary.load(inputs=args.inputs)
    pots = library[args.digit].pots
    frames = frames_for(library, args.digit)
    out = args.out
    if out is None:
        # circuit/digipot/ is tracked and drawn for the pixel "5": feature
        # programs go to the ignored scratch tree beside it.
        out = (DEFAULT_OUT if args.inputs == MODE_PIXELS
               else DEFAULT_OUT / "_sim" / "features")
    out.mkdir(parents=True, exist_ok=True)
    written = {
        "digipot.cir": transient_netlist(circuit, pots, args.digit, frames),
        "digipot.asc": ltspice_schematic(circuit, pots, args.digit, frames),
        "digipot_dc.cir": dc_netlist(circuit, pots, args.digit),
        "digipot_bom.md": bom_markdown(circuit),
    }
    for name, body in written.items():
        (out / name).write_text(body, encoding="utf-8")
    mismatches = schematic_mismatches(out / "digipot.asc", written["digipot.cir"])
    if mismatches:
        print("digipot.asc does not netlist to digipot.cir:", file=sys.stderr)
        for problem in mismatches[:20]:
            print(f"  - {problem}", file=sys.stderr)
        return 1
    relays = sum(1 for p in circuit.parts if p.kind == "relay")
    print(f"Exported the reprogrammable circuit to {out}/ "
          f'(programmed for "{args.digit}", {args.inputs})')
    print(f"  {relays} relays, {len(circuit.parts)} parts; no one-pin nets, "
          "every coil clamped")
    if find_ltspice() is not None:
        print("  the schematic netlists to the .cir exactly, net for net")
    for name in written:
        print(f"  {name}")

    if args.simulate:
        print()
        results = simulate_all(circuit, library, out / "_sim")
        print()
        return _report(results, "every digit matches its pot program in LTspice")
    return 0


def _report(results: Sequence[DigitResult], passed: str) -> int:
    print(format_results(results))
    bad = sum(r.agree != 512 for r in results) + sum(
        f["fired"] != f["expected"] or f["glitch"]
        for r in results for f in r.frames)
    print()
    print(f"PASS - {passed}" if not bad else f"FAIL: {bad} disagreements")
    return 1 if bad else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())

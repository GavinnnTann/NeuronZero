# Reprogrammable Relay Neuron: Simulation and Build Report

One artificial neuron, built from nineteen relays and three digital
potentiometers, that can be **reprogrammed to detect any digit 0-9** by
writing twelve numbers over I2C. Its nine inputs are either the 3x3 pixels
of the drawing or nine features the host measures from it; there are twenty
programs, one per digit per input mode, and the circuit is the same for all
of them. The same board also plays Snake and Flappy Bird on programs of
the same twelve codes (see the README); nothing in the circuit changes for
them. This report covers the circuit through the pixel programs, which
it was designed and first simulated with; the feature programs, and the
study that chose the features, are in
[feature_extraction.md](feature_extraction.md). It covers:

1. what the circuit is and why it works,
2. how it was simulated in LTspice, part by part, and what the simulation changed,
3. the results for every digit, with the LTspice screenshots,
4. the Python pipeline end to end, from handwriting to register codes,
5. how to build it on breadboard or protoboard, and how to test it as you go.

Everything here is generated from one component list in
[digipot_export.py](../src/digipot_export.py). The netlist LTspice simulates, the
schematic in the screenshots and the wiring tables in section 9 all come
from that list, and every export checks that the schematic and the netlist
are the same circuit, net for net.

**Result in one line:** all twenty programs give their neuron's answer on
all 512 possible inputs in LTspice, with at least **7.45 mV** between the
summing node and the comparator's threshold (7.89 mV for the feature
programs), and the whole board (relays, pots, comparator, output relay)
gives the programmed verdict on every test frame.

---

## Contents

1. [Architecture](#1-architecture)
2. [How a neuron becomes a circuit](#2-how-a-neuron-becomes-a-circuit)
3. [The circuit, block by block](#3-the-circuit-block-by-block)
4. [How it was simulated](#4-how-it-was-simulated)
5. [What the simulation changed](#5-what-the-simulation-changed)
6. [Results](#6-results)
7. [The video](#7-the-video)
8. [The Python pipeline, end to end](#8-the-python-pipeline-end-to-end)
9. [Building it](#9-building-it)
10. [Limits of this simulation](#10-limits-of-this-simulation)
11. [Appendix: register codes and net list](#11-appendix)

---

## 1. Architecture

### Hardware

```mermaid
flowchart TD
    subgraph HOST["ESP32 CYD - the host"]
        TOUCH["Touch panel, 240x240 drawing"] --> GRID["3x3: block mean, threshold 0.12<br/>FEAT: features.h, 9 measurements"]
        LIB["Stored programs:<br/>12 wiper codes per digit, per mode"]
    end

    subgraph PIXELS["Pixel path - which weights take part"]
        SR["U3: MCP23017<br/>I2C pixel expander"] -- "PIX_P0..P8, 5 V" --> DRV["U1, U2: 2x TBD62083APG<br/>sink drivers"]
        DRV -- "sink the coil" --> KI["KI1-KI9<br/>input relays"]
        KI -- "NO contact puts 5 V on the coil" --> K["K1-K9<br/>weight relays"]
    end

    subgraph WEIGHTS["Weight path - what each weight is"]
        LS["U10: BSS138 level shifter"] -- "I2C, 5 V" --> POTS["U5-U7: 3x MCP4461-502<br/>12 channels, 0-5 V, 2.5 V = zero"]
        POTS -- "coarse bias BC" --> BUF["U8A: LTC6078 buffer"]
    end

    subgraph DECIDE["Decision"]
        NODE(("NODE<br/>summing node"))
        REF["R15/R16 divider + U8B<br/>VREF = VCC/2"]
        CMP["U9: LT1716 comparator"]
        K10["K10 output relay"] --> LAMP["D10 lamp:<br/>this is the digit"]
        K10 -- "pole 2" --> MATCH["MATCH readback"]
    end

    GRID -- "I2C, 3.3 V" --> LS
    LIB -- "I2C, 3.3 V" --> LS
    LS -- "I2C, 5 V" --> SR
    MATCH -- "GPIO 35" --> HOST
    POTS -- "wipers W1-W9" --> K
    K -- "contact joins wiper to 1 MOhm" --> NODE
    BUF -- "R/8" --> NODE
    POTS -- "BM via R/2, BF via R" --> NODE
    NODE -- "+IN" --> CMP
    REF -- "-IN" --> CMP
    CMP -- "CMP_OUT, via U2 channel 2" --> K10
```

The pixel path (sink drivers, input relays, weight relays) is the same as
in the fixed-function ladder build, and the host reaches it over the same
I2C bus as the pots: one MCP23017 sets the nine pixels, where the ladder
uses two shift registers, because the CYD has only two free outputs. K10's
spare pole reads the verdict back to the host on MATCH. The whole host
connector is two I2C wires, MATCH and ground, and a CMOD A7 FPGA can stand in
for the entire board behind it - see
[hardware_mapping.md](hardware_mapping.md). What is new is where the weight
relays' contacts go. In the ladder they formed a
hard-wired logic network. Here each one connects a **digipot wiper** to a
shared **summing node**, and a comparator decides.

### Software

```mermaid
flowchart TD
    MNIST["MNIST<br/>60,000 train / 10,000 test"] --> REDUCE["digits.py, pixels<br/>crop to ink, pad square,<br/>3x3 area mean, threshold"]
    MNIST --> FEAT["digits.py + features.py<br/>240 px canvas, 16x16 ink grid,<br/>nine integer features"]
    REDUCE --> COUNTS["512 x 10 table per mode<br/>how often each pattern<br/>was each digit"]
    FEAT --> COUNTS
    COUNTS --> TRAIN["train_digit()<br/>balanced cross-entropy,<br/>bias held below zero"]
    TRAIN --> PROGRAM["program()<br/>16-step weight grid,<br/>bias half a grid off, negative"]
    PROGRAM --> JSON[("digit_neurons.json<br/>digit_neurons_features.json")]

    JSON --> TWIN["main.py --digit N / ui.py<br/>digital twin"]
    JSON --> VIDEO["record_demo.py --digits<br/>the video"]
    JSON --> EXPORT["digipot_export.py<br/>component list"]
    EXPORT --> CIR["digipot.cir<br/>netlist"]
    EXPORT --> ASC["digipot.asc<br/>schematic"]
    ASC -. "checked net for net" .-> CIR
    CIR --> SPICE["LTspice<br/>DC: 512 inputs<br/>transient: 3 frames"]
    SPICE --> SHOTS["ltspice_screens.py<br/>screenshots"]
    JSON --> HOSTX["host_export.py<br/>programs.h, feature_table.h,<br/>FPGA test vectors"]
    HOSTX --> FIRMWARE["ESP32 firmware<br/>writes 12 registers"]
```

---

## 2. How a neuron becomes a circuit

A neuron computes `z = w1*x1 + ... + w9*x9 + b` and fires when `z > 0`.
Each `x` is 0 or 1: one pixel of the 3x3 drawing, or one of the nine
features. The circuit computes exactly that, in three steps.

### 2.1 A signed weight from one pot channel

Each MCP4461 channel is wired as a **voltage divider across the supply**: A
to 5 V, B to ground. With a code `c` from 0 to 256, the wiper sits at

```
V_wiper = 5 V * c / 256
```

Call 2.5 V (code 128) **zero**. Then a code above 128 is a positive weight,
below 128 a negative one, and one channel carries either sign. You don't
need a second pot for negative weights, and you don't need a negative
supply. One code step is 5 V / 256 = **19.5 mV** at the wiper.

### 2.2 The sum is Kirchhoff's current law

Each weight relay's contact connects its wiper, through a 1 MOhm resistor,
to one node. The three bias channels are always connected, through R/8,
R/2 and R, so they count 8, 2 and 1 times as much as a weight. With `n`
pixels lit, the node settles where the currents balance:

```
                   [ sum over lit pixels of (W_i - 128)
                     + 8*(BC - 128) + 2*(BM - 128) + (BF - 128) ]  x  19.5 mV
V_node - 2.5 V  =  ----------------------------------------------------------
                                          n + 11
```

The bracket is the neuron's `z` in code steps: each lit pixel adds its
signed weight, and the bias channels add theirs. The bottom line is always
positive. So the node is above 2.5 V exactly when `z > 0`, and **the sign
survives the division**. No op-amp summer is needed.

### 2.3 The threshold is a comparator

An LT1716 compares the node with a 2.5 V reference and drives the output
relay K10 through a spare sink-driver channel. The reference is half the
same supply the pots use, so if the supply sags, the wipers and the
threshold move together. The design is **ratiometric**.

### 2.4 Two rules that keep it robust

* **The margin grid.** Rounding weights to integer codes can leave an input
  exactly on the threshold, where comparator noise decides. Every weight is
  therefore a multiple of 16 steps, and the bias an odd multiple of 8, so
  every possible sum is at least **8 steps** from zero. Weights also stay
  within 112 steps of zero (codes 16-240), off the pots' end codes, where
  the calibration in 9.7 has room to move them. That leaves 15 levels per
  weight, the equivalent of a 4-bit signed number. On MNIST it costs under
  half a percent on every pixel program except "5" (1.5%), and at most 0.2%
  on the feature programs.
* **A blank canvas is not a digit.** MNIST has no empty images, so nothing
  in the data stops a detector firing on a blank frame. The "1" learned to
  fire unless ink appeared outside the middle column. Training now holds the
  bias negative, so with nothing drawn the lamp is always dark. This cost
  nothing: both "1" and "4" improved by 0.2 points.

Because every bias is an odd multiple of 8, the **coarse bias channel alone
carries it** for all twenty programs, and for the game programs too. In
every stored program the medium and fine bias channels sit at 128 (zero).
That leaves them free for the calibration in [9.7](#97-calibration): on the
board the CYD trims BM and sets BF.

---

## 3. The circuit, block by block

These are LTspice's own renderings of the simulated circuit, programmed
for "5". Every pin carries its net name, and parts joined by a wire share
a net.

### 3.1 The whole circuit

![Whole circuit](../circuit/digipot/screens/schematic_0_overview.png)

From left to right: the twelve pot channels and the summing node, the
reference and comparator, the output stage, then the relay ranks with one
column per pixel, and the decoupling. The text at bottom left is the
simulation setup: models, register codes, and the analysis.

### 3.2 Weight channels W1-W9

![Weight channels](../circuit/digipot/screens/schematic_1_weights.png)

Each column is one weight, read top to bottom:

| Element | What it models |
|---|---|
| `RU5_0A`, `RU5_0B` | The two halves of the pot's resistor track, split at the wiper tap: `{RA_W1} = 5k * (1 - code/256)` above, `{RB_W1} = 5k * code/256` below |
| `RU5_0W` | The wiper resistance, 75 ohm (MCP4461 typical) |
| `SK1_1NO` | K1's normally-open contact, driven by the K1 coil current `I_K1` |
| `R1` | The 1 MOhm, 0.1% summing resistor |
| `NODE` | The bus every channel lands on |

### 3.3 Bias channels, comparator and reference

![Bias, comparator and reference](../circuit/digipot/screens/schematic_2_bias.png)

* **BC (coarse, x8)**: the wiper drives U8A, a unity-gain LTC6078
  buffer, and then R10 + R11 (124k + 1k = 125k = R/8). See
  [5.2](#52-a-buffer-on-the-coarse-bias) for why this one channel is buffered.
* **BM (medium, x2)**: R12 + R13 (499k + 1k = 500k = R/2).
* **BF (fine, x1)**: R14, 1 MOhm.
* **Reference**: R15 and R16 (10k each, 0.1%) halve VCC, C11 filters it,
  and U8B buffers it into the comparator's -IN.
* **Comparator** U9 (LT1716): +IN on NODE, -IN on VREF, output CMP_OUT.

125k and 500k aren't stocked at 0.1%, so each is two standard E96 values
in series.

### 3.4 Output stage

![Output stage](../circuit/digipot/screens/schematic_3_output.png)

CMP_OUT drives channel 2 of U2 (`SU2_2`), which sinks K10's coil to ground.
The coil is `LK10` + `RK10` with `VSK10` measuring its current, and the
driver's internal clamp `DU2_2` catches the flyback. K10's contact puts
5 V on the LED D10 through R17 (330 ohm). `BIK10` turns the coil current
into the voltage that drives the contact switch. `BMA_K10`, `BMARGIN` and
`BMA_LAMP` are **simulation-only instrumentation**: they convert the coil
current, the comparator input and the lamp current into mV and mA for
plotting, and have no counterpart on the board.

### 3.5 Relay ranks

![Relay ranks P0-P4](../circuit/digipot/screens/schematic_4_relays_a.png)

![Relay ranks P5-P8](../circuit/digipot/screens/schematic_5_relays_b.png)

One column per pixel. The left chain is the input relay KIn: VCC, its coil
(`LKIn` + `RKIn` + sense `VSKIn`), then the sink-driver channel `SUx_k`,
switched by the pixel voltage `PIX_Pn`. The right chain is KIn's contact
feeding the weight relay Kn's coil (`LKn` + `RKn` + `VSKn`) to ground.
The diodes are the flyback clamps: `DUx_k` inside the driver, and
`D1`-`D9` across the weight coils. The `VPIX_Pn` sources at the bottom
stand in for the MCP23017's outputs. Their PWL waveforms are the three test
frames described in 4.2.

---

## 4. How it was simulated

### 4.1 Models

| Part | Model | Where the numbers come from |
|---|---|---|
| G6S-2 DC5 relay coil | L + R: 178 ohm, 0.5136 H | Omron datasheet: 178 ohm coil; inductance solved from the 4 ms maximum operate time, `L = R*t / ln(I/(I - I_operate))` |
| G6S-2 contact | Current-controlled switch | Closes above 21.1 mA (75% must-operate), opens below 2.8 mA (10% must-release); 75 mOhm on, **1 GOhm off** (insulation resistance) |
| TBD62083APG channel | Switch 3.25 ohm + clamp diode | Datasheet maximum on-resistance; on above 2.5 V in |
| MCP4461-502 channel | Two resistors split at the tap + 75 ohm wiper | 5k end to end, 257 taps |
| LTC6078 | LTspice's own model (LTC5.lib) | ADI |
| LT1716 | LTspice's own model (LT1716.sub) | ADI |
| Summing and reference resistors | Ideal, nominal value | 0.1% parts on the board |
| MCP23017 | Not simulated: ideal 5 V pixel sources | Logic only |
| I2C bus, level shifter | Not simulated: codes are fixed parameters | Logic only |

### 4.2 Two analyses per digit

**DC, analog core, all 512 inputs.** The relays are replaced by their
contacts, switched directly by the step number. For each of the 512 patterns
LTspice solves the operating point of the real pots, resistors, buffer,
reference and comparator, and records the node voltage and the comparator
output. This proves the analog part gives the neuron's answer for every
possible drawing, with the loading of real parts included.

**Transient, the whole board.** Everything is in: pixel sources, sink
drivers, both relay ranks with their coil ramps, pots, comparator, K10 and
the lamp. Each digit is shown three frames, each the **most common 3x3
shape of real handwriting** of some digit (for the feature programs, the
most common feature pattern):

| Time | Frame |
|---|---|
| 1-41 ms | the digit itself (should fire) |
| 71-111 ms | its hardest rival at 3x3 (may fire: that is a resolution false alarm, not a fault) |
| 141-181 ms | the digit it is easiest to tell apart from (should hold) |

The pixels blank for 30 ms between frames, so the relays release and the
run also checks for a lamp glitch while they do.

### 4.3 The schematic is checked against the netlist

`digipot_export.py` has LTspice netlist the schematic it drew, then
compares the result with the netlist it wrote. Element names and values
must match, and every net must map one-to-one. This is not a formality: on
its first run it found that the drawing had left **every flyback diode
unconnected**, because a wired junction gets an automatic net name that a
labelled part elsewhere never reaches. On its second run it found **a wire
passing through an op-amp pin**, which LTspice treats as a connection, and
which had shorted the coarse bias to its own buffer output. Neither error
was in the netlist, only in the drawing. The export now refuses to write a
schematic that fails.

---

## 5. What the simulation changed

### 5.1 1 MOhm summing resistors

A divider-mode pot is not an ideal voltage source. Its wiper has an output
resistance of up to `R_AB / 4` (about 1.25 kOhm for a 5k pot), in series
with the summing resistor, and it changes with the code. So each weight is
scaled by a slightly different amount.

| Summing resistor | Pots | Inputs that flip | Worst margin |
|---|---|---:|---:|
| 100 kOhm | 5k | up to 32 of 512 | 0.5 mV |
| 1 MOhm | 5k | 0 | 5.2 mV |

At 1 MOhm the error on a weight is about 0.1%.

### 5.2 A buffer on the coarse bias

The coarse bias channel sits on R/8 = 125 kOhm, where the same output
resistance costs about 1%. On a bias of a few hundred steps that is several
steps: most of the 8-step margin. One op-amp on that one wiper recovers it:

| Configuration | Worst margin, all digits |
|---|---:|
| No buffer | 5.22 mV |
| **Buffer on BC (built)** | **7.58 mV** |
| Buffer on all 12 channels | 7.81 mV |
| Ideal node, no loading | 7.81 mV |

These were measured on the programs of the time, while the circuit was
being designed. On the shipped programs the built circuit's worst margin is
7.45 mV (6.1).

### 5.3 Contacts off at 1 GOhm, not 100 MOhm

The ladder's model used 100 MOhm for an open contact, which is harmless when
contacts carry 28 mA. Here a closed channel carries about 2.5 uA, so
100 MOhm would leak about 1% of a channel through every open contact. The
G6S datasheet gives 1000 MOhm minimum insulation resistance, and the model
now uses that.

### 5.4 The blank-canvas rule

The first full run showed the lamp lighting **between** frames for the "1"
and "4" detectors, when every pixel was dark. Their bias had come out
positive (+184 and +40 steps). This led to the training change in 2.4, and
the self-test now checks that no digit fires on a blank frame.

---

## 6. Results

### 6.1 DC: all 512 inputs, analog core

| Digit | Agree | Tightest input | Margin at the node | Worst loading skew |
|---|---:|---|---:|---:|
| 0 | 512/512 | 111111111 | 7.48 mV | 1.12 mV |
| 1 | 512/512 | 011010110 | 9.32 mV | 0.54 mV |
| 2 | 512/512 | 111101111 | 7.91 mV | 0.79 mV |
| 3 | 512/512 | 101011111 | 8.23 mV | 0.93 mV |
| 4 | 512/512 | 111111101 | 7.91 mV | 0.65 mV |
| 5 | 512/512 | 011111111 | 7.85 mV | 1.22 mV |
| 6 | 512/512 | 101111111 | 8.09 mV | 0.77 mV |
| 7 | 512/512 | 111001111 | 8.40 mV | 0.54 mV |
| 8 | 512/512 | 111111111 | 7.45 mV | 0.92 mV |
| 9 | 512/512 | 111111101 | 7.93 mV | 0.66 mV |

* **Agree:** the comparator's verdict equals the pot program's on every input.
* **Margin:** the smallest `|V_node - VREF|` over all 512 inputs. It is the
  room left for everything the simulation does not model (see 9.8). The
  worst case is 7.45 mV, for the "8" with every pixel lit: nine channels
  plus the bias load the node, so one step is smallest there.
* **Loading skew:** the largest difference between LTspice's node voltage
  and the ideal formula in 2.2. It is the pots' output resistance, and it
  is always under 1.3 mV.

### 6.2 Transient: the whole board

| Digit | Frame | Pattern | Node - VREF | K10 | Verdict |
|---|---|---|---:|---:|---|
| 0 | its own "0" | 111101111 | +104.0 mV | 27.6 mA | FIRE |
| 0 | "2" (rival) | 011011111 | -76.2 mV | 0 | hold |
| 0 | "1" (easy) | 010010010 | -446.0 mV | 0 | hold |
| 1 | its own "1" | 010010010 | +54.1 mV | 27.6 mA | FIRE |
| 1 | "8" (rival) | 111110110 | -126.9 mV | 0 | hold |
| 1 | "0" (easy) | 111101111 | -296.6 mV | 0 | hold |
| 2 | its own "2" | 011011111 | +76.1 mV | 27.6 mA | FIRE |
| 2 | "3" (rival) | 011011111 | +76.1 mV | 27.6 mA | FIRE (false alarm) |
| 2 | "1" (easy) | 010010010 | -141.3 mV | 0 | hold |
| 3 | its own "3" | 011011111 | +75.8 mV | 27.6 mA | FIRE |
| 3 | "2" (rival) | 011011111 | +75.8 mV | 27.6 mA | FIRE (false alarm) |
| 3 | "1" (easy) | 010010010 | -76.2 mV | 0 | hold |
| 4 | its own "4" | 011111010 | +98.5 mV | 27.6 mA | FIRE |
| 4 | "9" (rival) | 111111010 | +76.1 mV | 27.6 mA | FIRE (false alarm) |
| 4 | "1" (easy) | 010010010 | -75.9 mV | 0 | hold |
| 5 | its own "5" | 011110110 | +80.4 mV | 27.6 mA | FIRE |
| 5 | "8" (rival) | 111110110 | +109.8 mV | 27.6 mA | FIRE (false alarm) |
| 5 | "1" (easy) | 010010010 | -184.9 mV | 0 | hold |
| 6 | its own "6" | 010111111 | +126.7 mV | 27.6 mA | FIRE |
| 6 | "2" (rival) | 011011111 | -42.3 mV | 0 | hold |
| 6 | "7" (easy) | 111011010 | -277.6 mV | 0 | hold |
| 7 | its own "7" | 111011010 | +80.5 mV | 27.6 mA | FIRE |
| 7 | "9" (rival) | 111111010 | +8.4 mV | 27.6 mA | FIRE (false alarm) |
| 7 | "0" (easy) | 111101111 | -56.0 mV | 0 | hold |
| 8 | its own "8" | 111110110 | +59.0 mV | 27.6 mA | FIRE |
| 8 | "5" (rival) | 011110110 | +26.6 mV | 27.6 mA | FIRE (false alarm) |
| 8 | "0" (easy) | 111101111 | -104.3 mV | 0 | hold |
| 9 | its own "9" | 111111010 | +59.1 mV | 27.6 mA | FIRE |
| 9 | "4" (rival) | 011111010 | +44.6 mV | 27.6 mA | FIRE (false alarm) |
| 9 | "0" (easy) | 111101111 | -104.1 mV | 0 | hold |

All 30 verdicts equal the pot program's, with no lamp glitch while the
relays release between frames. When K10 fires, it pulls in **12.18 ms**
after the frame is presented: about 4 ms each for the input rank, the weight
rank and K10 itself, at the datasheet's maximum operate time.

These are the pixel programs. The feature programs, through the same
circuit, give 30/30 verdicts as programmed with **one** false alarm instead
of seven; their tables are in
[feature_extraction.md](feature_extraction.md#7-equivalence-top-to-bottom).
The three Flappy Bird programs, through the same circuit
(`python src/digipot_export.py --flappy`), agree on 512/512 inputs each with a
worst margin of 7.95 mV, and give 9/9 verdicts on frames from real play,
the lamp lighting 12.18 ms after the facts.

**Every false alarm is the 3x3 resolution, not the circuit.** The commonest
handwritten "2" and "3" land on exactly the same nine pixels (`011 011 111`),
so no weights can separate them. That is why both the "2" and "3" detectors
fire on both. The "8"/"5", "9"/"4" and "9"/"7" pairs are one or two pixels
apart and overlap heavily in real handwriting.

### 6.3 Waveforms, every digit

Each plot has four panes, top to bottom:

1. **V(margin_mv)**: the comparator's input, `V_node - VREF`, in mV. Above
   zero means fire. It steps when the weight relays close and returns to
   the bias-only level, always negative, when the frame blanks.
2. **V(cmp_out)**: the comparator output, 0 or about 5 V.
3. **V(ma_k10)**: K10's coil current in mA. It ramps with the coil's L/R
   time constant, and the contact closes as it crosses 21.1 mA.
4. **V(ma_lamp)**: the lamp current in mA, about 8.5 mA when lit.

LTspice labels every axis in volts because the instrumentation sources are
voltage sources; read panes 3 and 4 as mA. Some trace segments render dim:
that is LTspice drawing 1-pixel lines under 150% display scaling, not a
feature of the waveform.

![Digit 0](../circuit/digipot/screens/waveform_0.png)

![Digit 1](../circuit/digipot/screens/waveform_1.png)

![Digit 2](../circuit/digipot/screens/waveform_2.png)

![Digit 3](../circuit/digipot/screens/waveform_3.png)

![Digit 4](../circuit/digipot/screens/waveform_4.png)

![Digit 5](../circuit/digipot/screens/waveform_5.png)

![Digit 6](../circuit/digipot/screens/waveform_6.png)

![Digit 7](../circuit/digipot/screens/waveform_7.png)

![Digit 8](../circuit/digipot/screens/waveform_8.png)

![Digit 9](../circuit/digipot/screens/waveform_9.png)

Contact sheets of the same images:
[all schematic views](../circuit/digipot/screens/sheet_schematic.png) and
[all waveforms](../circuit/digipot/screens/sheet_waveforms.png).

---

## 7. The video

<video src="../media/relay_demo_digits.mp4" controls width="100%"></video>

[relay_demo_digits.mp4](../media/relay_demo_digits.mp4) (71 s, with the relay sounds)

It's recorded from the digital twin (`python main.py --digit N`), not from
LTspice, in the 3x3 pixel mode. For each digit it:

1. rewrites the twelve wiper registers (the summing-node panel's codes
   change under relays that have not moved),
2. puts a real handwritten MNIST sample of that digit on the drawing panel,
   one that lands on the digit's commonest 3x3 shape,
3. classifies it, with every relay rank animated at 100x slow motion.

It ends with the two false alarms from 6.2: a "2" accepted by the "3"
detector and an "8" accepted by the "5" detector. After each verdict,
the classification panel lists how MNIST's training images on that exact
pattern divide by digit. That readout shows the resolution limit directly: an input the
dataset itself can't separate can't be separated by any weights.

---

## 8. The Python pipeline, end to end

| Step | Command | Module | Produces |
|---|---|---|---|
| 1 | `python src/digits.py --retrain` | `digits.py` | Downloads MNIST (~11 MB, to `data/`), trains ten detectors per input mode, writes `models/digit_neurons.json` and `models/digit_neurons_features.json` |
| 2 | `python src/digits.py --digit 5` | `digits.py` | One detector in detail, in each mode: weights, codes, registers, fire rates |
| 3 | `python main.py --self-test` | `main.py` | Checks the model, the relay twin, the ladder netlist, all twenty digit programs, the three Flappy Bird programs, SCAN's 45 head-to-heads and the ASIC's form of every program |
| 4 | `python main.py --digit 5` (add `--features` for the feature mode) | `ui.py`, `relay.py`, `visualizer.py` | The digital twin, reprogrammed for "5" |
| 5 | `python src/digipot_export.py` | `digipot_export.py` | `circuit/digipot/digipot.cir`, `.asc`, `_dc.cir`, checked against each other |
| 6 | `python src/digipot_export.py --simulate` (add `--inputs features --out circuit/digipot/_sim/features` for the feature programs; `python src/digipot_export.py --flappy` runs the three Flappy Bird programs instead) | `digipot_export.py` | All ten digits through LTspice, DC and transient (~20 min) |
| 7 | `python src/ltspice_screens.py` | `ltspice_screens.py` | The screenshots in this report (Windows, opens LTspice) |
| 8 | `python src/record_demo.py --digits --out media/relay_demo_digits.mp4` | `record_demo.py` | `media/relay_demo_digits.mp4` (needs ffmpeg and Pillow) |

Steps 2-7 need no download: the pattern counts ship in the two library
files. Step 8 does, because the video draws real MNIST test images on the
panel. `python src/host_export.py` then writes both modes' programs for the CYD
and the FPGA testbench, which also gets the Flappy Bird programs.

### 8.0 Two ways to fill the nine inputs

The pixel mode is 8.1 below. The feature mode draws each MNIST image onto
the CYD's 240 px canvas, cuts it to binary ink, and runs `features.py`: crop
to the ink, count it on a 16x16 grid, and take nine integer measurements
(a loop in the top or bottom half, open sides, the centroid, crossings, two
densities). The same nine bits then go through 8.2-8.4 unchanged, and
`features.h` computes them identically on the CYD, which first redraws a
finger's strokes onto the same 240 px canvas at MNIST's stroke width.

### 8.1 From handwriting to 3x3 (`digits.py`)

`to_coverage()` finds each MNIST image's ink, pads it to a centred square
(so a "1" stays a thin stroke down the middle), and takes the exact area
mean of each third. That's the block mean the drawing panel takes on the
CYD, applied to a digit that fills the drawing area. Thresholding at 0.12
gives the nine bits. `pattern_counts()` tallies which of the 512 patterns
each image lands on, so the 70,000 images become a 512 x 10 table.

### 8.2 Training (`train_digit`)

One neuron per digit, one-vs-rest, trained on the table with every row
weighted by its counts. Positives and negatives each carry half the loss,
so the neuron optimises **balanced accuracy**; otherwise "never fire"
would score 90%. After each step the bias is clamped to at most -0.5, which
is the blank-canvas rule.

### 8.3 Quantising to pot codes (`program`)

Weights are scaled so the largest takes up to 112 steps (codes 16-240, off
the pots' end codes), then rounded to multiples of 16. The bias is searched over every odd multiple of 8 below
zero, together with a few scales, keeping whichever scores best on the
training counts. `split_bias()` spreads it across the x8/x2/x1 channels.
`check_program()` then proves, over all 512 inputs, that the integer node
sum gives the neuron's answer and is at least 8 steps from zero.

### 8.4 The limits, measured (`bayes_fires`, `pair_separability`)

For each digit the best possible 3x3 detector is read straight off the
counts: fire on a pattern when it is more typical of the digit than of the
rest. The gap between that and 100% is **lost to resolution**; the gap
between the neuron and that is **lost to having one neuron**:

| Digit | Neuron on the pots | Best any 3x3 model | Lost to resolution | Lost to one neuron |
|---|---:|---:|---:|---:|
| 0 | 92.9% | 93.1% | 6.9% | 0.2% |
| 1 | 93.9% | 94.8% | 5.2% | 0.9% |
| 2 | 79.4% | 83.1% | 16.9% | 3.7% |
| 3 | 80.4% | 82.9% | 17.1% | 2.5% |
| 4 | 86.0% | 87.1% | 12.9% | 1.0% |
| 5 | 69.5% | 76.3% | 23.7% | 6.8% |
| 6 | 87.6% | 89.0% | 11.0% | 1.4% |
| 7 | 86.1% | 87.3% | 12.7% | 1.2% |
| 8 | 69.6% | 76.2% | 23.8% | 6.6% |
| 9 | 81.7% | 82.6% | 17.4% | 1.0% |

(MNIST test set, balanced accuracy, pixel programs. On the nine features
the same detectors average 90.7% against 82.7%, with a 92.6% limit; see
[feature_extraction.md](feature_extraction.md).)

### 8.5 The circuit from the same list (`digipot_export.py`)

`DigipotCircuit` is the component list: every part, its value, its
manufacturer part number and every pin's net. `elements()` turns that list
into SPICE elements. `transient_netlist()` and `dc_netlist()` add stimulus
and analyses. `ltspice_schematic()` draws the same elements, and
`schematic_mismatches()` proves the drawing and the netlist are one
circuit. The wiring tables in section 9 are printed from the same list.

---

## 9. Building it

### 9.1 Bill of materials

The order list is [circuit/digipot/digipot_bom.md](../circuit/digipot/digipot_bom.md).
`python src/digipot_export.py` writes it from the same component list as the
netlist and the schematic, so it is the one place to buy from. It covers the
113 parts on the netlist, plus what a protoboard build needs that the netlist
doesn't have: the surface-mount adapters, the IC sockets and the analog-rail
filter from 9.2. It also has the warning about substituting the precision
parts. Reference designators used below (U5, R15, C10 ...) are the ones it
lists.

### 9.2 Power

* **A regulated 5 V adapter** (3 A) into J2, a 5.5 x 2.1 mm barrel jack,
  centre positive. Nineteen coils at 28.1 mA is 534 mA with everything
  energised; the pots, logic, lamp and the eighteen 3 mA indicator LEDs
  bring the board to about 0.62 A. The
  CYD runs from its own USB port. The MCP4461, LTC6078 and MCP23017 are
  damaged above 5.5 V, so measure the adapter unloaded first: an
  unregulated "5 V" adapter can idle at 6-7 V. Don't step down from 9 V or
  12 V; a linear regulator would burn about 4 W and a switcher adds ripple.
* **Reverse-polarity guard.** F1, a 1.1 A resettable fuse, feeds VCC from
  the jack, and D11, a 1N5822 Schottky, sits across VCC and GND. Plugged in
  backwards, D11 conducts and F1 trips. The right way round D11 is idle, so
  the rail keeps the full 5 V; a series diode would cost 0.3-0.4 V of coil
  margin.
* **A separate analog rail and a star ground.** This matters more on a
  breadboard than anywhere else. The relay coils switch half an amp. A few
  milliohms of shared ground wire put millivolts on the pots' B terminals
  and the reference, which is comparable to the 7.45 mV margin. So:
  * The pots' A and B terminals, R15/R16, C11, the op-amp and the
    comparator run from **AVCC and AGND**, their own nets on the netlist
    and the schematic (purple on the sheets). R22 (10 ohm) and C12
    (100 uF) filter AVCC from VCC.
  * The pots and the reference share AVCC: the circuit is ratiometric
    only if the pots' A terminals and the top of R15 are the same node.
    The pots draw about 12 mA, so AVCC sits about 0.12 V below VCC, which
    the ratio cancels.
  * AGND meets GND at **NT1**, the star point, and nowhere else: one
    short wire at the supply. In Altium, place a Net Tie there so the two
    nets stay separate everywhere else.
  * Return the coil and driver ground currents directly to the supply,
    not through AGND.

The simulation has an ideal 5 V supply, and AGND joins its ground through
NT1 (1 mOhm), so it models the filter and the ratio but no wiring drops.
Shared ground wiring is still the most likely reason a first build
disagrees with it.

### 9.3 Pinouts

Wire by **pin name** from the tables in 9.4, or from the build schematic,
[circuit/digipot/schematic/digipot_schematic.pdf](../circuit/digipot/schematic/digipot_schematic.pdf),
which draws every part with these pin numbers. They come from each
datasheet's pin table, except the LTC6078's, but **check every one against
the datasheet of the exact part you buy** before soldering.

**TBD62083APG (DIP-18)**, same as ULN2803A: pins 1-8 = I1-I8, pin 9 = GND,
pin 10 = COMMON, pins 11-18 = O8 down to O1 (pin 18 is O1, next to I1).

**MCP23017 (DIP-28)**: 1-8 GPB0-GPB7, 9 VDD, 10 VSS, 11 NC, 12 SCL,
13 SDA, 14 NC, 15 A0, 16 A1, 17 A2, 18 RESET (active low: tie to VDD),
19 INTB, 20 INTA, 21-28 GPA0-GPA7.

**LTC6078 (MSOP-8)**, standard dual op-amp: 1 OUTA, 2 -INA, 3 +INA, 4 V-,
5 +INB, 6 -INB, 7 OUTB, 8 V+.

**LT1716 (S5, SOT-23-5)**: 1 OUT, 2 V-, 3 +IN, 4 -IN, 5 V+. SOT-23-5
comparators do not all share one order, so this is the LT1716's own. Its
output high is an internal pull-up current source, 60 uA minimum, not a
push-pull stage like the simulation model's. The TBD62083's input can draw
up to 0.1 mA at 2.5 V, which is more than that guarantees, and the
simulation treats the driver input as drawing nothing. R21, 10 kOhm from
CMP_OUT to 5 V, supplies the difference; the LT1716 sinks its 0.5 mA easily
when the output is low.

**MCP4461 (TSSOP-20)**: 1 P3A, 2 P3W, 3 P3B, 4 A0, 5 SCL, 6 SDA, 7 VSS,
8 P1B, 9 P1W, 10 P1A, 11 P0A, 12 P0W, 13 P0B, 14 WP, 15 RESET, 16 A1,
17 VDD, 18 P2B, 19 P2W, 20 P2A. A0 and A1 give the three pots their
distinct addresses (9.5).

Channels 1 and 2 run B, W, A along the pins, where channels 0 and 3 run A,
W, B. Wire them by name, not by position. The board as built has AVCC on B
for channels 1 and 2, so their wipers fall as the code rises; the firmware
mirrors those channels to match (9.10).

**G6S-2 relay (bottom view)**: coil 1 (+) and 12 (-); pole 1 COM 4, NO 5,
NC 3; pole 2 COM 9, NO 8, NC 10. The coil is polarised, so pin 1 goes to
the positive side. Only pole 1 is used, except on K10, whose pole 2
grounds MATCH so the host can read the verdict.

### 9.4 Wiring, part by part

Every row is printed from the component list. A net name that appears on
two pins means those pins are joined.

**Sink drivers and pixel expander**

| Part | Pin: net |
|---|---|
| U1 TBD62083APG | I1-I8: PIX_P0-PIX_P7 · O1-O8: SINK_KI1-SINK_KI8 · COMMON: VCC · GND: GND |
| U2 TBD62083APG | I1: PIX_P8 · **I2: CMP_OUT** · O1: SINK_KI9 · **O2: SINK_K10** · COMMON: VCC · GND: GND · I3-I8: GND (spare, tied low) · O3-O8 unused |
| U3 MCP23017 | GPA0-GPA7: PIX_P0-PIX_P7 · GPB0: PIX_P8 · GPB1-GPB7 unused · SDA · SCL · A0, A1, A2: GND (address 0x20) · RESET: VCC · INTA, INTB unused · VDD: VCC · VSS: GND |

**Pots, buffer, comparator, level shifter**

| Part | Pin: net |
|---|---|
| U5 MCP4461 | P0A-P3A: AVCC · P0W-P3W: WIPER_W1-WIPER_W4 · P0B-P3B: AGND · VDD: VCC · VSS: GND · SCL · SDA · A1: GND · A0: GND · WP: GND · RESET: VCC |
| U6 MCP4461 | same, wipers WIPER_W5-WIPER_W8 · A1: GND · **A0: VCC** |
| U7 MCP4461 | P0W: WIPER_W9 · P1W: WIPER_BC · P2W: WIPER_BM · P3W: WIPER_BF · **A1: VCC** · A0: GND · rest as U5 |
| U8 LTC6078 | +INA: WIPER_BC · -INA and OUTA: BUF_BC · +INB: VREF_DIV · -INB and OUTB: VREF · V+: AVCC · V-: AGND |
| U9 LT1716 | +IN: NODE · -IN: VREF · V+: AVCC · V-: AGND · OUT: CMP_OUT |
| U10 level shifter | LV: 3V3 (from the CYD) · HV: VCC · LV1: SDA_3V3 · HV1: SDA · LV2: SCL_3V3 · HV2: SCL · GND |

**Relays** (pole 2 lights each KI and K relay's indicator LED; on K10 it grounds MATCH)

| Part | Coil | Pole 1 COM | Pole 1 NO | Pole 2 |
|---|---|---|---|---|
| KI*n* (n = 1-9) | VCC to SINK_KI*n* | VCC | DRV_K*n* | COM: VCC, NO: IND_A_KI*n* (yellow LED D12-D20) |
| K*n* (n = 1-9) | DRV_K*n* to GND | WIPER_W*n* | SUM_W*n* | COM: VCC, NO: IND_A_K*n* (red LED D21-D29) |
| K10 | VCC to SINK_K10 | VCC | LED_A | COM: GND, NO: MATCH |

**Passives and connectors**

| Part | Between |
|---|---|
| D1-D9 1N4148 | anode GND, cathode DRV_K1-DRV_K9 (across each weight coil) |
| R1-R9 1 MOhm | SUM_W1-SUM_W9 to NODE |
| R10 124k, R11 1k | BUF_BC to BC_1 to NODE |
| R12 499k, R13 1k | WIPER_BM to BM_1 to NODE |
| R14 1 MOhm | WIPER_BF to NODE |
| R15, R16 10k | AVCC to VREF_DIV to AGND |
| C11 1 uF | VREF_DIV to AGND |
| D10 LED, R17 330 | LED_A to LED_K to GND |
| D12-D29 LEDs, R23-R40 1k | IND_A_*relay* to IND_K_*relay* to GND: each relay's indicator, on VCC/GND only |
| R18, R19 4.7k | VCC to SDA, VCC to SCL |
| R20 10k | 3V3 (from the CYD) to MATCH |
| R21 10k | VCC to CMP_OUT: the LT1716 alone may not source enough to switch the TBD62083 input |
| C1 470 uF | VCC to GND at the relays |
| C2-C7 100 nF | VCC to GND at U1, U2, U3 and U5-U7 |
| C8, C9 100 nF | AVCC to AGND at U8 and U9 |
| R22 10 ohm, C12 100 uF | VCC to AVCC, and AVCC to AGND: the analog rail filter |
| NT1 net tie | AGND to GND, the star point |
| C10 100 nF | 3V3 to GND at U10 |
| J1 | 1 GND · 2 SDA_3V3 · 3 SCL_3V3 · 4 3V3 · 5 MATCH (no 5 V: the board has its own supply on J2) |
| J2 barrel jack | tip: VIN · sleeve: GND · switch: open |
| F1 MF-R110 | VIN to VCC |
| D11 1N5822 | anode GND, cathode VCC (reverse-polarity clamp) |

**NODE is the one net to wire with care.** It sits at 50-90 kOhm, the
parallel impedance of the summing resistors, so it picks up anything nearby.
Keep it short, route it away from coil and driver wiring, and land all
twelve summing resistors and the comparator's +IN at one point.

### 9.5 Programming the pots from the ESP32

The complete host is the CYD firmware in [cyd/](../cyd), which does 9.5's
volatile writes and all of 9.6 and reads MATCH back (it never writes the
EEPROM); [hardware_mapping.md](hardware_mapping.md)
has the connector. The snippets here show the protocol.

Channel map: U5 P0-P3 = W1-W4, U6 P0-P3 = W5-W8, U7 P0 = W9, U7 P1 = BC,
U7 P2 = BM, U7 P3 = BF.

The sketch below follows the MCP44x1 command format as understood when
writing this report: a 7-bit address of `0101 1 A1 A0`, so 0x2C, 0x2D and
0x2E for U5-U7; volatile wiper registers at 00h, 01h, 06h and 07h, their
EEPROM copies at 02h, 03h, 08h and 09h; and a command byte of
`address << 4 | write (00) << 2 | data bit 8`. **Confirm all three against
the MCP4461 datasheet before relying on them**, and run an I2C bus scan
first: it should find the three pots at 0x2C-0x2E, and the MCP23017 at
0x20 (9.6). The CYD firmware and the FPGA
emulator both use this format and agree on the bench, but the emulator was
written from the same reading of the datasheet, so that agreement does not
confirm it against a real MCP4461. The built board does: the scan finds the
three pots at 0x2C-0x2E and the MCP23017 at 0x20, and all twelve wipers read
back as written.

```cpp
#include <Wire.h>

// U5, U6, U7: A1:A0 = 00, 01, 10.
const uint8_t POT_ADDR[3] = {0x2C, 0x2D, 0x2E};
// Volatile wiper registers for channels 0-3; EEPROM copies are +2.
const uint8_t WIPER_REG[4] = {0x00, 0x01, 0x06, 0x07};

// W1..W9, BC, BM, BF, in that order - the "registers" row in the appendix.
void writeProgram(const uint16_t codes[12], bool toEeprom = false) {
  for (int ch = 0; ch < 12; ch++) {
    uint8_t chip = ch / 4, pot = ch % 4;
    uint8_t reg = WIPER_REG[pot] + (toEeprom ? 2 : 0);
    Wire.beginTransmission(POT_ADDR[chip]);
    Wire.write((reg << 4) | ((codes[ch] >> 8) & 0x01));  // write command
    Wire.write(codes[ch] & 0xFF);
    Wire.endTransmission();
    if (toEeprom) delay(10);   // EEPROM write cycle: check the datasheet
  }
}

// "5", from digit_neurons.json.
const uint16_t FIVE[12] = {160, 240, 160, 224, 224, 48, 208, 160, 144, 81, 128, 128};
```

**Write the EEPROM once.** At power-up the MCP4461 loads its wipers from
EEPROM, and from the factory that is mid-scale on every channel. That puts
the node exactly at VREF, and the lamp can flicker until the host writes a
program. Writing any digit's program to EEPROM once (`toEeprom = true`)
gives a clean power-up. After that, switch digits with volatile writes;
they don't wear the EEPROM.

### 9.6 Presenting a frame

The nine pixels go out through the MCP23017 at 0x20: pixels 0-7 on
GPA0-GPA7, pixel 8 on GPB0. It powers up with every pin an input, so make
the pixel pins outputs once, then write both ports in one transaction:

```cpp
const uint8_t GPIO_ADDR = 0x20;

void configurePixels() {
  Wire.beginTransmission(GPIO_ADDR);
  Wire.write(0x00);   // IODIRA, then IODIRB (the pointer auto-increments)
  Wire.write(0x00);   // GPA0-GPA7 outputs
  Wire.write(0xFE);   // GPB0 output
  Wire.endTransmission();
}

void showFrame(uint16_t pixels) {        // bit i = P(i), P0 top-left
  Wire.beginTransmission(GPIO_ADDR);
  Wire.write(0x12);                      // GPIOA, then GPIOB
  Wire.write(pixels & 0xFF);             // P0-P7
  Wire.write((pixels >> 8) & 0x01);      // P8
  Wire.endTransmission();
}

bool matched() { return digitalRead(35) == LOW; }   // K10's pole 2
```

Until the host configures it, the pixel pins float. The relays stay off
because each TBD62083 input is pulled down inside the chip: the equivalent
circuit (datasheet p.2) shows a resistor from the gate node to ground
after the input resistor, which is also why an input draws up to 0.1 mA
at 2.5 V. U2's spare inputs I3-I8 are tied to GND anyway.

Blank the frame (all zeros) for about 30 ms between classifications, as
the simulation does, so every relay has released before the next frame.

### 9.7 Calibration

**The CYD calibrates the board itself, every time it connects**
([cyd/include/calib.h](../cyd/include/calib.h)). It needs no meter: every
measurement is a balance point, the BF code at which MATCH turns on, found
by a binary search with everything else held. So everything is measured in
BF steps, and BF's own gain error is one common scale that a comparison
against zero cannot see. It measures:

1. **The blank zero:** inputs dark, BC = 128, BM trimmed until BF balances
   near 128. This takes in the comparator, buffer and divider offsets.
2. **Every weight channel:** each input alone, its weight at codes 16, 72,
   128, 184 and 240. Five points follow a bowed (INL) channel better than a
   straight line through its ends.
3. **BM:** either side of its trimmed code.
4. **BC:** outright at 84, 92 ... 132, balanced by BM and BF, since its x8
   would magnify any extrapolation. Codes beyond are extrapolated.

Each channel becomes a curve of measured contribution against code. Then
every program the CYD writes - the digits, SCAN's head-to-heads, the games'
- goes through `board::program`, which moves each weight's code until its
measured contribution is the trained one, and sets BF so the blank node
sums what the program intends. It takes about 460 MATCH reads, ~7 s, and
logs every channel's offset over serial. Trained weights stay at codes
16-240 so there is room to move them.

`cyd/test/calib_test.cpp` runs the same header against simulated boards:
on the emulator's pots it turns 2,574 wrong decisions (of 34,816: 68
programs x 512 inputs) into none, and on 2,000 random boards with every
channel's end errors anywhere in the datasheet's range it leaves none.
With up to +-1 LSB of INL added it leaves 21 of the 2,000 with any wrong
decision, at most 9: INL between the measured codes is the floor.

The manual procedure below is the bench check without a CYD: it cancels
the comparator, buffer and divider offsets, but not the pots' end errors.

Every static error ends up as one offset between the node and the
threshold: the comparator's offset, the buffer's offset, and the mismatch of
R15/R16. The fine bias channel BF (one weight step per code) can measure
and cancel it:

1. Blank the frame, so all weight relays are open and only the bias
   channels reach the node.
2. Write BC = BM = 128. Now the node sits exactly at VCC/2, whatever the
   supply.
3. Sweep BF from about 115 to 141 and find the code where the lamp (or
   CMP_OUT on a meter) switches on. Call it `c0`. With nothing offset,
   `c0` would be 129.
4. For every program, write **BF = 128 + (c0 - 129)** instead of 128.

Each BF code moves a blank node by 19.5 mV / 11 = 1.8 mV. Anything left
after calibration is well inside the 8-step margin.

### 9.8 Error budget

Worst-case margin in simulation: **7.45 mV** at the node. With nine pixels
lit, one wiper step is 19.5 mV / 20, about 1 mV at the node, so that is
about 8 steps. Real parts spend it on:

| Source | Size at the node | After calibration |
|---|---|---|
| Comparator input offset (LT1716 datasheet V_OS) | up to the datasheet maximum | removed |
| Reference divider mismatch, 0.1% resistors | up to 2.5 mV | removed |
| Buffer offsets (LTC6078) | tiny for this part; up to 8/11 of V_OS for BC | removed |
| Pot nonlinearity (MCP4461 INL/DNL) | about 1 mV per LSB per active channel | remains: about 3 mV RSS if every channel is 1 LSB off |
| Pot zero- and full-scale error (5 kOhm: up to +6 LSB at code 0, -6 LSB at 256) | an offset plus a gain error of up to ~4.7% on every channel: ~3 LSB at mid-scale, more toward the ends. BC multiplies its share by 8, so a blank board can sit ~35 steps off | removed by the CYD's calibration (9.7), which measures every channel; not by the manual procedure, which sweeps BF only +-13 codes at BC = 128 |
| Weight contact current | ~2.5 uA through each closed K1-K9 contact (1 MOhm summing) | below Omron's 10 uA / 10 mV failure-rate reference, but that is a reliability figure, not a minimum load; the contacts are gold-alloy bifurcated crossbars. Low risk, and a dead contact shows up in the self-test |
| Summing resistor tolerance, 0.1% | about 0.1 step per channel | remains, negligible |
| Pot R_AB tolerance (+-20%) | scales the loading skew, which is under 1.3 mV | remains, small |
| Comparator input bias current x node impedance | datasheet I_B x 50-90 kOhm | check |
| Ground and supply drops | unbounded if the grounds are shared | avoided by 9.2 |

The pot end errors are the largest item: uncorrected, they can exceed
the whole margin, so the CYD's calibration matters. With a per-channel
calibration and the grounding in 9.2, the build should keep roughly half
its margin.

### 9.9 Build and test order

Test each stage before building the next. The expected values come from
the simulation.

1. **Supply and grounds.** Build the rails and the star ground (NT1)
   first. At VCC: 5.00 V; at AVCC: about 4.88 V once the pots are fitted
   (R22 drops ~0.12 V); across R16: AVCC / 2; at VREF with U8 fitted: the
   same.
2. **Pots and I2C.** Fit U10, U3 and U5-U7. Scan the bus: four devices,
   0x20 and 0x2C-0x2E. Write
   the "5" program and measure each wiper to analog ground:

   | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 | W9 | BC | BM | BF |
   |---|---|---|---|---|---|---|---|---|---|---|---|
   | 3.125 | 4.688 | 3.125 | 4.375 | 4.375 | 0.938 | 4.062 | 3.125 | 2.812 | 1.582 | 2.500 | 2.500 V |

   Each is `AVCC x code / 256`; the table assumes AVCC = 5 V, so scale
   it by your measured AVCC. Check BUF_BC equals WIPER_BC.
3. **Summing node and comparator,** before any relay. Fit R1-R14 and U9.
   With every weight contact open (just leave K1-K9 out), NODE - VREF should
   be the bias alone:

   | Program | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
   |---|---|---|---|---|---|---|---|---|---|---|
   | NODE - VREF, blank (mV), pixels | -568 | -42 | -263 | -457 | -42 | -651 | -180 | -14 | -485 | -180 |
   | NODE - VREF, blank (mV), features | -180 | -291 | -263 | -69 | -42 | -14 | -236 | -14 | -180 | -42 |

   Every value is negative and CMP_OUT is low. To prove the node sums,
   jumper one wiper to its summing resistor by hand. That adds a
   twelfth conductance to the eleven the bias presents, so NODE - VREF
   should move to `(11 x before + (V_wiper - 2.5 V)) / 12`.
4. **Calibrate** (9.7).
5. **Relay ranks.** Fit U1, U2, KI1-KI9, K1-K9 and the clamps. Send a frame
   and check each KI then each K clicks and lights its LED (yellow, then
   red), and DRV_K*n* reaches 5 V for every lit pixel.
6. **Output.** Fit K10, D10 and R17. For the "5" program:

   | Frame | Pattern | NODE - VREF | Lamp |
   |---|---|---:|---|
   | blank | 000000000 | -651 mV | off |
   | a "5" | 011110110 | +80 mV | on |
   | an "8" | 111110110 | +110 mV | on (false alarm) |
   | a "1" | 010010010 | -185 mV | off |

   The other digits' values are in 6.2. The lamp should light about 12 ms
   after the frame, too fast to see a delay.

### 9.10 As built

The board is built and runs every CYD screen. The firmware has three
bench-test builds for bringing up a board like it, stage by stage: `pio run
-e i2cscan` (every address, with SDA and SCL as wired and swapped), `-e
relaytest` (KI1-KI9 in turn) and `-e pottest` (each wiper set and read back
against a multimeter, and where MATCH switches against VREF). What they
found:

* **Pots 1 and 2 the other way round.** The board has AVCC on B for
  channels 1 and 2 of each MCP4461 (9.3), so W2, W3, W6, W7, BC and BM fell
  as their codes rose, and the calibration could not balance. The firmware
  now sends those channels `256 - c` and reads them back the same way
  (`POT_P1_P2_SWAPPED` in `cyd/include/board.h`). The mirror is exact, so no
  resolution is lost. The CMOD A7 emulator models the pots as designed and
  needs the firmware built with `-D POT_P1_P2_SWAPPED=0`.
* **The pots are well inside their datasheet.** The wipers sit +25 to
  +27 mV (about +1.3 LSB) high at zero scale and about 1.1 LSB low at full
  scale, against the 5 kOhm part's ~6 LSB.
* **Calibration** (9.7) finishes in 440 MATCH reads with every channel
  measured. Every weight spans about -112 to +112 steps between codes 16
  and 240, as designed, with mid-scale errors of -8 to +3 steps. BC at 84
  measures -346 steps against an ideal -352.
* **The threshold drifts with the inputs lit.** Measured through the relay
  CNN over 11,009 questions, the node must clear a threshold that rises
  about 8.5 steps for every lit input, with a spread of 11-14 steps. The
  calibration cannot see it, since it measures each channel with one input
  lit. With the 8-step margin, about 4% of answers differ from the model,
  mostly yeses read as no with many inputs lit. Flappy SAFE's self-test
  showed it first: 472/512, every miss a flap read as a wait. The cause is
  not yet found. The first suspect is relay coil current through the
  analog ground, the risk 9.2 describes. The fit, and what it costs the
  CNN, are in [cnn/README.md](../cnn/README.md#the-boards-threshold-drifts-with-the-inputs-lit).
* **The comparator has no hysteresis.** A node left within a few steps of
  the threshold makes K10 chatter, as at the end of a Snake game, where the
  program's bias is 8 steps. The firmware now parks the board between
  runs: every input released and every pot at code 0.
* **The CYD is powered from the board.** Unlike 9.2, J1 pin 4 carries the
  board's 5 V to the CYD's VIN. Never plug the CYD into USB while that wire
  is connected: the two 5 V supplies back-feed each other through the CYD,
  and that burnt one. Unplug it before flashing or opening a serial monitor.

---

## 10. Limits of this simulation

* **Comparator and op-amp offsets** are not modelled: the LT1716 model's
  offset is about 15 uV. The real figure comes out of the 7.45 mV margin.
* **Pot nonlinearity** is not modelled: the taps are ideal.
* **Supply and ground are ideal.** Section 9.2 is how to make the board
  behave the same. The built board does not quite: its threshold drifts
  with the number of inputs lit (9.10), which the simulation cannot show.
* **Relays are identical units and contacts never bounce.** Unit-to-unit
  spread shifts the timing by milliseconds, not the verdict, because the
  node is only read after every contact has settled.
* **The logic side isn't simulated in LTspice.** The MCP23017, I2C and
  level shifter are replaced by their outputs. (The FPGA emulator in
  [fpga_cyd/](../fpga_cyd) does simulate the host protocol, register for
  register, against the same arithmetic.) Their pin-level wiring is in the
  component list and has been checked for floating pins, but not
  simulated.
* **3x3 is the resolution.** The false alarms in 6.2 are the input's
  limit, and they are the point of the exhibit. The feature mode changes
  the input, not the circuit, and cuts them from seven to one.

---

## 11. Appendix

### 11.1 Register codes, every digit

The values to write, in order W1-W9, BC, BM, BF (0-256, 128 = zero).

**3x3 pixel programs:**

| Digit | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 | W9 | BC | BM | BF |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 96 | 176 | 176 | 240 | 32 | 240 | 224 | 176 | 128 | 87 | 128 | 128 |
| 1 | 64 | 112 | 96 | 64 | 208 | 80 | 128 | 128 | 80 | 125 | 128 | 128 |
| 2 | 144 | 128 | 96 | 64 | 160 | 128 | 240 | 144 | 224 | 109 | 128 | 128 |
| 3 | 112 | 176 | 128 | 32 | 224 | 192 | 128 | 192 | 192 | 95 | 128 | 128 |
| 4 | 112 | 64 | 144 | 224 | 192 | 160 | 64 | 96 | 80 | 125 | 128 | 128 |
| 5 | 160 | 240 | 160 | 224 | 224 | 48 | 208 | 160 | 144 | 81 | 128 | 128 |
| 6 | 48 | 80 | 32 | 192 | 160 | 112 | 208 | 192 | 176 | 115 | 128 | 128 |
| 7 | 176 | 176 | 160 | 64 | 96 | 144 | 96 | 96 | 64 | 127 | 128 | 128 |
| 8 | 160 | 192 | 160 | 144 | 240 | 96 | 160 | 176 | 112 | 93 | 128 | 128 |
| 9 | 144 | 208 | 160 | 144 | 192 | 128 | 64 | 80 | 96 | 115 | 128 | 128 |

W1-W9 are the pixels in reading order (W1 top-left, W5 centre, W9
bottom-right).

**Feature programs:**

| Digit | W1 | W2 | W3 | W4 | W5 | W6 | W7 | W8 | W9 | BC | BM | BF |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 176 | 192 | 32 | 64 | 208 | 176 | 112 | 32 | 48 | 115 | 128 | 128 |
| 1 | 64 | 80 | 208 | 224 | 240 | 32 | 64 | 16 | 160 | 107 | 128 | 128 |
| 2 | 192 | 64 | 96 | 176 | 192 | 128 | 144 | 96 | 192 | 109 | 128 | 128 |
| 3 | 208 | 80 | 96 | 160 | 144 | 32 | 80 | 208 | 80 | 123 | 128 | 128 |
| 4 | 80 | 112 | 80 | 64 | 160 | 112 | 128 | 96 | 160 | 125 | 128 | 128 |
| 5 | 160 | 80 | 208 | 48 | 128 | 64 | 48 | 160 | 96 | 127 | 128 | 128 |
| 6 | 144 | 96 | 176 | 80 | 160 | 176 | 224 | 128 | 144 | 111 | 128 | 128 |
| 7 | 112 | 80 | 96 | 192 | 32 | 112 | 112 | 96 | 160 | 127 | 128 | 128 |
| 8 | 144 | 160 | 128 | 96 | 128 | 176 | 64 | 144 | 192 | 115 | 128 | 128 |
| 9 | 64 | 240 | 112 | 80 | 48 | 64 | 112 | 160 | 160 | 125 | 128 | 128 |

W1-W9 meet features F0-F8: `base`, `topO`, `opR`, `opL`, `low`, `botO`,
`low+`, `3bar`, `midL`.

Regenerate either table with `python src/digits.py --digit N` after any
retrain; `python src/host_export.py` writes both into the CYD's `programs.h`.

### 11.2 Files

| File | What it is |
|---|---|
| [circuit/digipot/digipot.cir](../circuit/digipot/digipot.cir) | The transient netlist, programmed for "5" |
| [circuit/digipot/digipot.asc](../circuit/digipot/digipot.asc) | The same circuit as an LTspice schematic: open and run it |
| [circuit/digipot/digipot_dc.cir](../circuit/digipot/digipot_dc.cir) | The 512-input DC sweep of the analog core |
| [circuit/digipot/screens/](../circuit/digipot/screens) | Every image in this report |
| [digit_neurons.json](../models/digit_neurons.json) | The ten pixel detectors, their codes and the MNIST pattern counts |
| [digit_neurons_features.json](../models/digit_neurons_features.json) | The ten feature detectors, the same for the nine features |
| [feature_extraction.md](feature_extraction.md) | The feature mode: the study, the sensor, and its LTspice results |
| [relay_demo_digits.mp4](../media/relay_demo_digits.mp4) | The video |

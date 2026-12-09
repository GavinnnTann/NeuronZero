# NeuronZero in detail

The full write-up: every part of the project, how it was checked, and how to
run it. The short version is the [README](../README.md).

NeuronZero explores neural inference across multiple computational substrates, including software, FPGA, CMOS ASIC, and electromechanical relays. While modern accelerators optimize for performance, the relay implementation acts as a deliberate hardware decelerator, making neural computation visible, audible, and physically observable.

Everything here is **one neuron**: nine binary inputs, nine weights, a bias
and a threshold, `w . x + b > 0`. That same neuron is

* **trained** in PyTorch: first to spot a "0", then as one detector per digit
  on MNIST, as head-to-heads between digits, and as Flappy Bird pilots;
* **built from nineteen relays** in two versions. One is a contact ladder
  wired for the "0". The other has digital potentiometers, so a host can load
  any program over I2C. That one is **built and running**;
* **emitted as Verilog**, verified on a CMOD A7 FPGA over all 512 inputs;
* **laid out as a CMOS chip** in AMS 0.35 µm: one reprogrammable neuron as a
  hard macro, verified down to its extracted transistors, then ten of them
  behind I2C in a pad ring, LVS-matched;
* **simulated in LTspice**, coil by coil, before anything was soldered;
* **driven by an ESP32 CYD** touchscreen with thirteen screens: CNN reads a
  drawn digit with a whole relay CNN, drawing every layer as the board
  answers; SCAN reads any digit with ten programs; 3x3 and FEAT run one
  detector; SNAKE and FLAPPY play a game; LIFE, CONV, LEARN, XOR and TTT
  show what one neuron can and cannot do; and FOUR and MAZE make it search,
  one move ahead and breadth first. FREEZE holds any of them with the
  relays where they stand;
* **run as a convolutional network**: one question to the relays per
  weighted sum, about 750 to 3,100 questions a digit. On the relays the
  12 x 12 network read **93 of 100** MNIST test digits right
  ([cnn/](../cnn/README.md));
* **shown in a web page** with a tab for every CYD screen, the CNN in 3D
  and the rest as flat 2D scenes,
  answered by the model, a simulated board, or the relays, following the
  CYD as it runs ([web/](../web/README.md));
* **shown in the Relay Neural Accelerator**, a Tkinter app that is a digital
  twin of the relay board and a dashboard of the whole pipeline.

![The overview: a "0" classified, the signal still flowing through the graph](ui/overview.png)

**Where things stand.** The neuron, the app, the RTL and the LTspice models
are complete and checked against each other on all 512 inputs. The
reprogrammable relay board is **built** and has run on real relays since
1 November 2026. Before that, a **CMOD A7 emulated it** behind the same
connector, register for register and with the relays' timing. Each
hardware result below says which of the two it was measured on: SCAN,
Snake and Flappy were first measured against the emulator, and the CNN on
the relays themselves. On 3 November the 12 x 12 CNN read 93 of 100 test
digits on the relays, with and without the drift corrected, and the CYD
took over driving the CNN from the PC: it now steps through any of the five
networks itself, while the relays compute every weighted sum, and it
streams every screen to the web page, which follows it.

| | Status |
|---|---|
| PyTorch neuron, 20 digit programs, 45 head-to-heads, 3 Flappy programs | trained, shipped in the repo |
| Relay Neural Accelerator app | complete |
| Ladder relay build ("0" only) | component list, LTspice, BOM, Altium schematic; reference design, not built |
| Reprogrammable relay build (digipots) | **built and running** on the CYD; component list, LTspice, BOM, hand-drawn Altium schematic and PCB layout |
| Neuron RTL on a CMOD A7 | built and verified on hardware, boots from flash |
| CMOD A7 as the relay board | built, run against the CYD on the bench; kept as the reference board |
| ESP32 CYD host | built: CNN (the relay CNN run by the CYD itself, drawn layer by layer), SCAN, 3x3, FEAT, SNAKE, FLAPPY, LIFE, CONV, LEARN, XOR, TTT, FOUR, MAZE; FREEZE and ALL STOP; a host link the web page drives and follows |
| Relay CNN | the 12 x 12 network read 93 of 100 test digits on the relays, with and without the drift corrected; the CYD drives all five networks itself, the relays computing every weighted sum; the 24 x 24 reads 94.3% of MNIST on the model and is not yet tested on the relays |
| Web viewer | built, and live at [neuronzero.vercel.app](https://neuronzero.vercel.app): a tab for every CYD screen, the CNN in Three.js and the rest as flat 2D scenes, answered by the model or a simulated board, or following the CYD on the relays over Web Serial |
| CMOS ASIC, ten neurons (AMS C35B3) | designed to GDS: simulated at every level, LVS-matched, filled; not fabricated |
| Repeatability | the same 100 digits read four times: 368 of 400 right (92.0%, 88.9-94.3%); within a session every digit reads the same and 99.7% of answers repeat, between sessions 99.2-99.3%; the errors were mostly settling time, handled in firmware: from 4 Nov a no with 5+ inputs lit was read again at 96 ms (clear-cut answers wrong 7.7% -> 0.4%; in the CNN, noes far above the threshold 0.1-0.7% of answers -> 0.00-0.02%, 33 of 36 digits read, as the model); since 8 Dec the CYD reads every question once at 48 ms instead (3.3%, about the same time a question), so a run has no pauses ([repeatability_report.md](repeatability_report.md)) |
| Still open | the threshold's few steps of spread and drift (8.5 steps per lit input on 1 Nov, 1.5-2.6 on 3 Nov), measured by the CYD at boot; a few false yeses a thousand, likely a joint touching the summing node; the energy is worked out, not measured. Scoring at scale (1,000+ digits, the 24 x 24 on the relays) is left out of scope: it would not change what the board's flaws show |

Demo videos in the repo:

| File | Shows |
|---|---|
| [relay_bench_demo.mp4](../media/relay_bench_demo.mp4) | the relay board as the CYD firmware drives it, in real time, with every click: a simulation, filmed before the board was built |
| [ui_tour.mp4](../media/ui_tour.mp4) | every tab of the app, the neuron running on the way |
| [relay_demo.mp4](../media/relay_demo.mp4), [relay_demo_clocked.mp4](../media/relay_demo_clocked.mp4) | the ladder "0", free-running and off a 4 Hz master clock |
| [relay_demo_digits.mp4](../media/relay_demo_digits.mp4) | the board reprogrammed through 0-9 on MNIST handwriting |
| [snake_demo.mp4](../media/snake_demo.mp4), [flappy_demo.mp4](../media/flappy_demo.mp4) | the neuron playing the two games |

---

## Contents

1. [Quick start](#quick-start)
2. [The neuron](#the-neuron)
3. [Any digit: the reprogrammable neuron](#any-digit-the-reprogrammable-neuron)
4. [The CYD and its screens](#the-cyd-and-its-screens)
5. [A CNN on one neuron](#a-cnn-on-one-neuron)
6. [The app](#the-app)
7. [The relay hardware](#the-relay-hardware)
8. [The FPGA](#the-fpga)
9. [The ASIC](#the-asic)
10. [One neuron on five substrates](#one-neuron-on-five-substrates)
11. [The Altium schematic](#the-altium-schematic)
12. [Recording demos](#recording-demos)
13. [Verification, top to bottom](#verification-top-to-bottom)
14. [Related work](#related-work)
15. [Code structure](#code-structure)

---

## Quick start

```bash
python main.py                        # open the app
python main.py --digit 5              # start reprogrammed to detect a "5"
python main.py --features --digit 5   # ...fed nine features instead of pixels
python main.py --demo                 # no GUI: print a full trace for the ideal "0"
python main.py --demo 111101111       # ...or for any 9-bit pattern
python main.py --self-test            # verify everything that needs no hardware (below)
python main.py --retrain              # retrain the ladder neuron first
```

`--self-test` checks the model, the twin, the netlists, all 20 digit
programs, the 3 Flappy Bird programs, SCAN's 45 head-to-heads, and every
program in the ASIC's integer form.

Requires Python 3.11+, PyTorch, NumPy and Tkinter. The app uses no web
technologies and no Matplotlib, and needs nothing else. Some extras are
optional: Node.js for the web viewer (`web/`), `pyserial`/`ftd2xx` to talk to the FPGA, `Pillow` and `ffmpeg` to
record demos, PlatformIO for the CYD firmware, Icarus Verilog for the
testbenches, Vivado 2023.1 for the bitstreams, LTspice for the circuits, and
`schemdraw` (with Matplotlib) for the build schematic.

Other flags: `--timing FAMILY` and `--speed N` set how fast the relays are
pretended to be, and `--clock HZ` runs off a master clock. There are also
`--no-sound`, `--epochs N`, `--checkpoint PATH` and `--verilog FILE`.

In the app, **Enter** classifies, **Esc** (or **Delete**) clears, and on the
Flappy tab, when you fly, **Space** flaps.

The rest of the toolchain, by what it builds:

```bash
python src/digits.py                  # the MNIST detectors, pixels vs features
python src/host_export.py             # programs -> CYD headers, FPGA demo ROM, test vectors
python src/fpga_export.py --out fpga  # the neuron's VivadoForge project
python src/circuit_export.py          # the ladder build: netlist, schematic, BOM
python src/digipot_export.py          # the reprogrammable build: netlist, schematic
cd cyd && pio run -t upload           # the CYD firmware (the relay board; see below for the CMOD A7)
python cnn/train.py --sweep           # the relay CNN: every network size, trained and tabulated
python cnn/cyd_export.py NAME ...     # networks into the CYD's firmware (cnn_net.h); cnn/cyd_check.py checks them
cd web && npm install && npm run dev  # every CYD screen in the browser: the model, a simulated board, or the relays
```

---

## The neuron

### What it learns: a "0"

A "0" in a 3x3 raster is a ring: a (nearly) complete border with a hollow
centre.

```
# # #          [1, 1, 1,
# . #     =     1, 0, 1,     ->  "0"
# # #           1, 1, 1]
```

The labelling rule is "at least 7 of the 8 border pixels are lit **and** the
centre is dark". That rule is linearly separable, which is exactly why a
single neuron, and so a single bank of nine relays, is enough hardware to
solve it.

```
9 binary inputs  ->  w . x + b  ->  sigmoid      ->  1 output
   (3x3 image)      (9 relays)    (the ladder's     (lamp)
                                   wiring)
```

Training uses a small, curated synthetic set (~72 patterns) built around the
decision boundary. The positives are the perfect ring and every ring with one
gap. The negatives are every ring with two gaps, every ring with a lit
centre, and bars, diagonals and corner blobs. The trained neuron is then
checked against the **complete truth table** (all 512 possible 3x3 images)
and scores 100%.

Typical learned constants:

```
K1 +2.462   K2 +2.461   K3 +2.462      border relays excite
K4 +2.444   K5 -5.494   K6 +2.444      the centre relay inhibits
K7 +2.462   K8 +2.461   K9 +2.462
bias -15.466      fires when  sum(w.x) > +15.466
```

Divide by the mean border weight, and the border becomes +1, the centre −2.24
and the threshold 6.29. Rounded, that is the **integer form** the ladder is
wired for: border +1, centre −2, fire at 7 or more. Any centre weight of −2
or below gives the same answer on all 512 inputs. A weight of −1 gets one
wrong: the solid blob, 8 − 1 = 7. `relay.integer_form()` derives the integer
form from the live weights. The ladder is wired for those integers rather
than generated from them, so the self-test checks after every retrain that
it still computes the neuron's function.

Retrain from the app ("Retrain"), from the CLI (`--retrain`), or by running
`python src/model.py`.

### There is no sigmoid in the hardware

Sigmoid is strictly monotonic, so

```
sigma(z) > 0.5   <=>   z > 0
```

The activation collapses into the sign of the sum. The app still shows
sigma(z) as a confidence readout, but no silicon or copper ever computes it.
Each build has its own version of that sign test. The FPGA reads the
accumulator's sign bit. In the ladder, current either reaches the output
relay or it does not. On the digipot board, a comparator checks the summing
node against 2.5 V.

---

## Any digit: the reprogrammable neuron

The ladder is wired for one function. Its weights came from a dataset built
around that function, which is why they come out perfectly symmetric. The
reprogrammable build keeps the nineteen relays and replaces the ladder with
digital potentiometers, so the host can load any weights over I2C. A
**program** is twelve wiper codes: nine weights and three bias channels.
Every number trained anywhere in this project ends up as one of those.

```bash
python src/digits.py                  # both libraries side by side: pixels vs features
python src/digits.py --inputs pixels  # the pixel library's full report (the table below)
python src/digits.py --digit 5        # one detector in each mode: weights, pot codes, fire rates
python src/digits.py --retrain        # rebuild both from MNIST (downloads ~11 MB to data/)
```

### Ten detectors on 3x3 pixels

**Data.** The detectors train on MNIST: 60,000 handwritten digits to train
on and 10,000 to test. Each 28x28 image is cropped to its ink, padded to a
square and block-averaged to 3x3 with the app's 0.12 threshold. That is what
the CYD sees when a digit fills its drawing area. With only 512 possible
inputs, the whole set becomes a table of how often each pattern was each
digit. Training on that table is exactly equivalent to training on every
image. The table ships in `models/digit_neurons.json`, so the app and **Retrain**
need no download.

**Two limits, measured separately.** Scores are balanced accuracy on the test
set: the mean of the hit rate on the digit and the reject rate on the other
nine. (Without the balance, a detector that never fired would score 90%.)

| Digit | Neuron, on the pots | Best any 3x3 model | Lost to resolution | Lost to one neuron |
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

"Best any 3x3 model" is the Bayes-optimal rule read off the training counts.
No function of nine pixels beats it. Most of what is lost is
**resolution**. The commonest 3x3 shape of a handwritten "2" is exactly the
commonest "3" (`011 011 111`). "5" against "8" is the hardest pair, at 65%
even for a perfect classifier. The app's classification panel shows this
live: after each verdict, it lists how MNIST's training images on that exact
pattern divide by digit.

### Nine features: better inputs for the same relays

Most of what the pixel detectors lose is resolution, so the second input
mode spends the nine inputs on measurements instead. The sensor first
redraws the strokes to fill a 240 px canvas at MNIST's stroke width. It
crops to the ink, lays a 16x16 grid over it, and measures nine things:

* whether the stroke closes a loop in the top half, and in the bottom half;
* whether the digit is open on the left, and on the right;
* where its weight sits;
* how many strokes cross the centre column;
* two ink densities.

Each measurement is an integer compared with a threshold, and the nine bits
go to KI1-KI9 exactly where the pixels went. The relays, the pots, the FPGA
and the circuit do not change. The sensor holds no trained weights: every
trained number is still a wiper code.

| | 3x3 pixels | nine features |
|---|---:|---:|
| Mean balanced accuracy, 10 detectors | 82.7% | **90.7%** |
| Worst detector | 69.5% | **86.2%** |
| "5" vs "8", best any classifier can do | 65.4% | **96.2%** |
| Pots vs neuron, all 512 inputs | 10/10 | 10/10 |
| LTspice, analog core, all 512 inputs | 10/10 | 10/10 |
| LTspice transient: false alarms in 30 frames | 7 | **1** |

Because the sensor redraws the strokes to fill its own canvas, where the
digit is drawn and how large does not matter. In the pixel mode the 3x3 grid
is fixed to the drawing area, so a digit drawn small in one corner lands in
the wrong blocks.

The CYD's **MODE** button and the app's **3x3 pixels / 9 features** switch
move between the two modes. Each reprograms the board with the same digit's
other program, so the difference can be shown on the bench. The full study is
in [feature_extraction.md](feature_extraction.md). It covers nine candidates,
including tuned pixels, the density features, region pooling and learned
hyperplanes. It also explains why the learned ones are not used, although
they score 4.5 points better.

```bash
python src/features.py                   # the nine features
python src/features.py --check-cpp       # the CYD's C++ against the Python, on MNIST
python src/feature_study.py --per-digit  # every candidate, scored (~20 min)
```

### Putting weights on digipots

**One channel carries either sign.** Each weight is one channel of an 8-bit
divider-mode digipot across 0-5 V, with **2.5 V as zero**. A weight relay's
contact joins its wiper to a passive summing node through a resistor, and a
comparator against 2.5 V takes the sign. The node sits at
2.5 V + sum / (lit channels + 11). The divisor is always positive, so the
sign is exactly the neuron's. The bias needs up to nine weights' worth of
range, so it gets three channels, on R/8, R/2 and R (coarse, medium, fine).
Nine weights plus three bias channels makes twelve: three quad MCP4461s. The
host writes their volatile wipers and loads a program again at every boot.
The pots' EEPROM only needs writing once, so the board powers up quiet
([simulation_report.md](simulation_report.md), 9.5).

**An 8-step margin.** Rounding to integer steps at first left some inputs
exactly on the threshold (0.0 mV), where a comparator decides by noise. Now
the weights are rounded to multiples of 16 steps, with the bias half a grid
off, so **no input comes within 8 steps of the threshold**. Weights also
stay within 112 steps of zero (codes 16-240), off the pots' end codes, so
the CYD's calibration has room to move them. That gives 15 levels per
weight, a 4-bit signed number. It costs under half a percent on every digit
except "5" (1.5%). The bias is then re-tuned on the training
counts, which *gained* 3 points on "3". The app runs the neuron the pots
realise, not the float one, so the twin and the pots cannot disagree. Every
program in the project, digit, head-to-head or game, keeps this margin.

**A blank canvas is not a digit.** MNIST has no empty images, so nothing in
the data stopped the "1" and "4" detectors learning a positive bias. The "1"
fired *unless* ink landed outside the middle column, and a blank canvas
satisfies that. LTspice caught it as the lamp lighting between frames.
Training now holds the bias below zero, and the quantiser keeps it negative,
so a blank frame reads as no digit. It cost nothing (both scores rose by 0.2
points), and `--self-test` checks it.

---

## The CYD and its screens

The host is an ESP32 CYD with resistive touch. It reads the drawing, reduces
it to nine bits, and writes a program's twelve wiper codes over I2C. It
presents the bits on the input relays and reads the verdict back on MATCH.
The board's host side is all-I2C: one MCP23017 sets the inputs, on the same
bus as the pots, because the CYD breaks out only two free outputs. The
output relay K10's spare pole returns the verdict. The CYD retries the board
every 2 s until it answers, so the board can be wired up after boot. If SDA
and SCL are crossed, the CYD says so. When the board answers, the CYD first
calibrates it, under a boot screen with a QR code to this repository. Over about 460 MATCH reads (~7 s), it measures every pot
channel's real contribution ([cyd/include/calib.h](../cyd/include/calib.h)),
and from then on it corrects every program on its way to the pots
([simulation_report.md](simulation_report.md), 9.7). Wiring for the FPGA and for the relay
board is in [hardware_mapping.md](hardware_mapping.md).

The CYD starts on **CNN**. **MODE** then steps through **SCAN**, **3x3**,
**FEAT**, **SNAKE**, **FLAPPY**, **LIFE**, **CONV**, **LEARN**, **XOR**,
**TTT**, **FOUR** and **MAZE**, and back to CNN. No screen changes the hardware: each one uses
the nine inputs, the twelve pots, the comparator and MATCH as they are.

**Between runs the board is parked.** Every input is released and every pot
goes to code 0, so the summing node sits near 0 V, far under the
comparator's 2.5 V. Releasing the inputs alone would leave the node at the
last program's bias. A bias a few steps from the threshold (Snake's is 8)
then leaves the comparator, which has no hysteresis, chattering K10 at the
end of a game. So every run loads its own program as it starts.

**ALL STOP.** Hold MODE for a second on any screen, press `s` on the serial
monitor, or press *All stop* on the web page. Whatever is running stops and
the board parks.

**FREEZE.** The CNN screen's FREEZE button, `z` on the serial monitor, or
*Freeze* on the web page holds whatever is running between two questions,
with the relays holding what they were asked, so a frame can be looked at
on the board, the CYD and the page at once. FREEZE again carries on.

**The page follows.** The CYD tells the web page what it is doing, in
lines that start with `!`: the screen MODE is on, every question it puts
to the board, and each screen's state. The page's tabs follow it, and their
buttons press the CYD's ([web/README.md](../web/README.md)).

**The pots as wired.** On the built board, channels 1 and 2 of each MCP4461
have their ends the other way round from channels 0 and 3, so their wipers
fell as the code rose. `board.h` sends those channels `256 - c` and reads
them back the same way, an exact mirror. The CMOD A7 models the pots as
designed, so build the firmware for it with `-D POT_P1_P2_SWAPPED=0`.

```bash
python src/host_export.py   # writes cyd/include/programs.h and feature_table.h
cd cyd && pio run -t upload # for the relay board
pio run -e i2cscan -t upload    # bench tests: an I2C scan,
pio run -e relaytest -t upload  # each input relay in turn,
pio run -e pottest -t upload    # and the pots, wiper by wiper, against a multimeter
```

### 3x3 and FEAT: one detector

Draw a digit, tap which digit the neuron should detect, and press GO. The
CYD reduces the drawing to nine bits exactly as the app does: 3x3 pixels on
the 3x3 screen, the nine features on FEAT. It loads that digit's program,
presents the bits and shows MATCH, then parks the board; the answer stays on
the screen. Hold GO for the self-test, which runs all 512 inputs through the
board and compares each against the model.

### SCAN: one neuron reads any digit

Draw any digit, anywhere and at any size, and press GO. The CYD measures the
nine features and holds them on the input relays. Meanwhile it writes the
ten digit programs to the pots one after another, "0" first. Each program is
read back, and MATCH answers for it once K10 has followed the comparator
and stopped moving (at least 10 ms, then still for 3 ms). If none of the ten matches, the answer is no digit. If one does,
it is the answer.

More than one MATCH is common. Each detector was trained to tell its digit
from the rest, and half the test digits light more than one. So the neuron
is reprogrammed again to settle it. A **head-to-head** program is trained on
just two digits' counts ("3 or 5?") and quantised as a detector is, with the
same 8-step margin. The first match holds the answer, and each later one
challenges it: their head-to-head goes onto the pots, and MATCH picks the
winner. The 45 pairs are in `models/digit_pairs_features.json` and, as
`PAIR_PROGRAMS`, in `cyd/include/programs.h`.

The digit buttons are the readout: green for a match, red for no match. In a
head-to-head both buttons turn amber, then the winner turns green, so the
loser stays amber. The screen holds each answer for 150 ms (`SCAN_DWELL_MS`)
so the sweep can be followed. The serial log prints every question's z, the
model's answer and the board's, and the scan's time on the board.

Between questions only the weights change, so the classifier is spread over
time instead of over hardware. Ten neurons side by side would share the
input rank, but they would need ten weight ranks, ten comparators, ten output
relays and ten sets of pots: 109 relays and 30 MCP4461s, against 19 and 3.

```bash
python src/digits.py --train-pairs  # the 45 head-to-head programs (~4 min)
python src/digits.py --scan         # the scan on MNIST, per digit
```

| Digit | Read right, with head-to-heads | First MATCH as the answer |
|---|---:|---:|
| 0 | 85.9% | 93.8% |
| 1 | 87.9% | 94.2% |
| 2 | 63.9% | 70.0% |
| 3 | 73.3% | 53.8% |
| 4 | 75.3% | 75.4% |
| 5 | 71.3% | 18.8% |
| 6 | 90.4% | 36.8% |
| 7 | 70.9% | 65.0% |
| 8 | 68.8% | 50.5% |
| 9 | 79.7% | 63.5% |
| **All 10,000 MNIST test digits** | **76.8%** | 63.1% |

The best any rule of these nine bits can do, reading all ten digits at once,
is 78.6%. 2.9% of the digits light no program and read as no digit.

The head-to-heads gain where detectors overlap. The "3" program lights on
58.7% of 5s. So when the first MATCH was the answer, with "3" asked first,
only 18.8% of 5s were read as 5. The "3 or 5?" program calls 89.0% of 3s a
3 and 83.7% of 5s a 5. That is 86.4% balanced, against 86.8% for the best
any rule of the nine bits, and 5s rise to 71.3%. "0" and "1" fall from 94%
to 86-88%, because they can now lose a head-to-head. A drawing takes the ten
detectors plus, on average, 0.65 head-to-heads, and at most 3.

**On the bench**, against the CMOD A7, the board gave the model's answer to
all 171 questions over 16 drawn scans. Eleven of those questions were
head-to-heads. Each scan took 221-268 ms. Drawn 0-9 without care, six of ten
read right. The 2, 4 and 5 landed on nine bits that MNIST mostly gives to 6,
8 and 3. The 5 landed on exactly the bits of the 3, one cell short of
lighting `opR`. So no program could have read those three. The 6 lost its
head-to-head with 8 by 8 steps. The features reward drawing the way MNIST
writes:

* **5**: a flat top, a stroke down the left to halfway, and the bowl below
  the middle, so the upper middle is open on the right.
* **4**: open at the top, with the right-hand stroke the full height. A
  closed top reads as a loop.
* **2**: a round top that comes down on the right, and a short base.
* **6**: a big loop and a short stem, so the ink sits low.

Redrawn that way, the 2, 4, 5 and 6 read right.

Hold GO on SCAN for its self-test. Every one of the 512 inputs is held on
the relays while every question a scan would ask of it goes to the board,
and each answer is compared with the model. That is the ten detectors on
each input plus 243 head-to-heads: 5,363 answers in about two minutes.

### SNAKE: the neuron in a control loop

The CYD runs Snake on an 8x8 board, and the relay neuron chooses every move.
For each move the snake could make (turn left, go straight, turn right), the
CYD works out three yes/no facts. It presents the nine bits as a 3x3
picture, one row per fact and one column per move:

| Fact | True when |
|---|---|
| SAFE | after the move, the head can still reach the tail, so following it always escapes |
| GAIN | the move eats, or is a first step on a shortest path to the food |
| TIDY | the free cells stay one connected region |

A move that kills the snake is never a candidate. That is the rules, not a
decision. Between the other moves, the board answers "does move *a* beat
move *b*?". The program puts +w on *a*'s facts and −w on *b*'s, with a bias
of 8 steps as a fixed tie-break, and MATCH is the answer. That is a weighted
sum against a threshold, which is all the neuron computes. Two such
questions pick the best of three moves.

Each profile weighs the facts as a strict order of priorities, which a
linear neuron represents exactly. Weights are multiples of 16, so every sum
keeps the 8-step margin. A snake that goes 128 moves without food switches
to the GREED program until it eats. A program switch is the only
nonlinearity. 384 moves without food ends the game.

| Profile (priorities) | Mean food, 8x8 (61 fills it) | Boards filled, of 2,000 |
|---|---:|---:|
| BAL (safe, eat, tidy) | 58.9 | 1,047 |
| SAFE (safe, tidy, eat) | 59.1 | 1,429 |
| GREED (eat, safe, tidy) | 23.7 | 0 |
| no neuron: a random move that does not kill | 4.4 | 0 |

```bash
python src/snake.py             # compiles cyd/include/snake.h and plays it: checks + 2,000 games per profile
python src/snake.py --check-py  # the app's Python twin of snake.h, game for game against the header
```

`snake.py` checks every program exhaustively. All 18 programs keep the
8-step margin on all 512 inputs. No wiper goes past 32-224, because the
pots' ends are their least accurate. The knockout picks the best move in
10,752/10,752 cases.

**On the bench**, against the CMOD A7, one full game took 632 moves at
217 ms each and scored 54. The board's answer matched the model's on 455/455
questions.

On the SNAKE screen the digit buttons give way to **AI/YOU** and the
profile. With AI the neuron plays; with YOU, you steer by tapping where the
head should go. CLR becomes **RESET** and GO becomes **START/STOP**. The
panel shows the nine relay inputs lit, the move the board chose and the
questions it was asked.

### FLAPPY: the neuron deciding every frame

The CYD runs Flappy Bird. Every frame, 20 times a second, it measures nine
yes/no facts about the bird and the pipe ahead and puts them on the nine
inputs. MATCH is the decision: lit means flap, dark means wait. Snake had to
rank moves with two questions. This is the one question a single neuron
asks, `w.x + b > 0`. Unlike Snake's, these weights are **trained**, not
written as priorities.

The nine inputs, in the 3x3's reading order:

| Input | Lit when |
|---|---|
| LOW −8, LOW 4, LOW 12, LOW 20, LOW 28 | the bird is more than *n* px below the centre of the gap ahead (−8: no more than 8 px above it). A thermometer: five depths, each lit only if the one before it is |
| SINKING | it is falling faster than 2 px a frame |
| HIT TOP | a flap now would carry it past the upper lip within 4 frames |
| HIT BOT | 4 frames of falling would carry it past the lower lip, or into the floor |
| CLOSE | the pipe's mouth is within 40 px |

HIT TOP and HIT BOT simulate the next four frames with the pipe moving too,
so they light only when the bird will actually be level with a lip.

The game is `cyd/include/flappy.h`. It has a 240x224 field, integer physics
in 1/16 px, and pipes 120 px apart with a 64 px gap. The gap's centre moves
up to 88 px from one pipe to the next. A xorshift32 generator means the CYD
and the PC fly the same pipes from the same seed. Clearing 250 pipes wins.

**Training.** The programs come through the same flow as the digit programs,
with a game in place of MNIST:

```
game frames  ->  a teacher labels each one flap / wait
             ->  one neuron trained on the 512-pattern counts (model.RelayNeuron)
             ->  weights on the 16-step grid, bias an odd multiple of 8
             ->  twelve wiper codes, every input at least 8 steps from the threshold
```

The teacher flaps when the bird is below a line some pixels under the gap's
centre, looking a frame or two ahead. A 32-frame search behind it overrides
any flap or wait that would crash. It won all 200 games it was tested on.
Copying its clean flights is not enough, because the neuron drifts into
states the teacher never visits. So training runs **DAgger**: the neuron
flies, the teacher labels the frames the neuron actually reached, and the
neuron is retrained on everything so far, for six rounds. The bias is held
below zero throughout, so a frame with nothing lit is a wait and a board at
rest never flaps.

Rounding to the pots is scored by the game, not by label accuracy. Every way
of putting the neuron on the grid plays 300 games, and the profile keeps its
best. Those ways cover the largest weight at 48 to 96 steps and every bias
that is an odd multiple of 8. Weights stay within 96 steps of mid-scale, so
no wiper goes past 32-224.

**Choosing the nine inputs.** The first candidates flew badly even before
rounding. One set gave the bird's geometry, velocity, distance and risk as
separate facts; another was SAFE / CENTERED / PIPE / MOTION. Those say
whether the bird is in trouble, not how far it is from where it should be.
What the neuron needs is depth, at several resolutions, so the sum can grow
with it. `python src/flappy.py --study` puts each candidate set through the same
DAgger training and quantisation, and flies each for 300 games under two
teachers:

| Nine inputs | Teacher 1: float | on the pots | won | Teacher 2: float | on the pots | won |
|---|---:|---:|---:|---:|---:|---:|
| geometry / velocity / distance / risk | 16.5 | 20.6 | 0 | 20.6 | 43.5 | 0 |
| SAFE / CENTERED / PIPE / MOTION | 2.8 | 2.9 | 0 | 2.6 | 2.9 | 0 |
| 3 depths (6/14/22 px), 3 speeds, close, 2 lips | 236.7 | 236.7 | 269 | 237.0 | 241.7 | 277 |
| 3 depths (12/20/28 px), 3 speeds, close, 2 lips | 237.0 | 238.9 | 269 | 125.2 | 236.8 | 272 |
| **flappy.h: 5 depths, sinking, 2 lips, close** | 237.6 | 237.6 | 270 | 237.0 | **249.0** | **298** |

The scores are mean pipes of 250, and games won of 300. Teacher 1 flaps
below 14 px with no look-ahead; teacher 2 flaps below 22 px, a frame ahead.
"Float" is the trained neuron before rounding. "On the pots" is the best of
its rounded candidates, which closed-loop scoring can make better than the
float. Three depths fly nearly as well as five for the simple teacher. Only
five let the sum say "a little low, and sinking" finely enough for the
look-ahead teacher: 298 games of 300, against 272-277.

**Profiles.** There are three programs, each taught by a different teacher:

* **SAFE** flaps below 22 px, looking a frame ahead.
* **CALM**, the human-like one, flaps below 26 px, two frames ahead. Of the
  candidates within 10% of the best, it keeps the one that flaps least.
* **EAGER**, the aggressive one, flaps below 20 px with no look-ahead.

Over 1,000 seeded games each:

| Policy | Mean pipes (250 wins) | Games won, of 1,000 | Flaps per pipe | Clearance, px |
|---|---:|---:|---:|---:|
| SAFE | 249.5 | 996 | 2.27 | 14.7 |
| CALM | 236.6 | 885 | 2.25 | 13.6 |
| EAGER | 248.9 | 992 | 2.47 | 14.6 |
| no neuron: the best single input alone (LOW 12) | 232.7 | 866 | 2.67 | 14.0 |
| the teacher, with its search (200 games) | 250.0 | 200 of 200 | 2.27 | 14.8 |

Nine bits leave only a few distinct ways to fly, and the profiles are three
of them. EAGER flaps 9% more for much the same result. CALM flaps only 1%
less, but loses about one game in nine.

The trained weights read as rules. SAFE, in steps, with a bias of −200:

```
LOW -8   0    LOW 4   +32   LOW 12  +96   LOW 20  +32   LOW 28  +64
SINKING +64   HIT TOP   0   HIT BOT +16   CLOSE     0
```

It flaps in three cases, and never when the bird is higher:

* the bird is more than 28 px low (224);
* it is more than 20 px low and sinking (224);
* it is more than 12 px low, sinking and about to hit the lower lip (208).

Height and speed do almost all the work. CLOSE and HIT TOP earn nothing.

**Where one neuron runs out.** HIT TOP should veto a flap, but a linear
neuron can only add. A weight big enough to veto would also cancel the depth
that means "flap now". The trained programs give HIT TOP 0 (SAFE, EAGER) or
−16 (CALM).

The neuron also sees only the pipe ahead. The teacher's search sees the next
pipe coming and stops flapping in time for a big drop. The neuron flies the
gap it is in, and a bird falls at most 10 px a frame. All four of SAFE's
losses in 1,000 games come from this. Each time, the next gap was 87-88 px
below the last, the largest step the game makes, and the bird, still falling
into it, clipped its upper lip. The teacher flies all four of those games to
250. Both failures are limits of one linear threshold on nine local facts,
not of the training.

```bash
python src/flappy.py             # compiles flappy.h: checks, then 1,000 games per profile
python src/flappy.py --check-py  # the app's Python twin of flappy.h, frame for frame
python src/flappy.py --study     # five ways to fill the nine inputs, compared
python src/flappy.py --train     # retrain the three profiles; rewrites the programs
```

`flappy.py` checks every program exhaustively. It compiles `neuron.h`, and
on all 512 inputs the Python neuron and the pot codes give the same node, at
least 8 steps from the threshold. Wipers stay within 32-224, and a blank
frame waits. The Python twin plays 90 seeded games against the compiled
`flappy.h`, hashing every frame's nine inputs and height: 90/90 identical.

**On the bench**, against the CMOD A7, the 512-input self-test passes on all
three profiles, 512/512 each. One full SAFE game flew 250 pipes in 7,529
frames with 555 flaps. The board's MATCH agreed with the model on
7,529/7,529 frames. The facts change on about half of all frames, and only
then does the CYD present them, wait 24 ms and read MATCH. A frame is 50 ms.
In LTspice the relay board answers 12.18 ms after the facts. At the slowest
corner simulated (4.75 V, coils at 53 °C, in the ladder build), the same
relays and drivers take 16.83 ms.

**On the relay board**, the SAFE self-test agreed with the model on 472 of
512 frames. All 40 misses were a flap read as a wait, on inputs whose sum
clears the threshold by only 8 or 24 steps. That was the first sign of the
board's threshold drift, measured later through the CNN
([A CNN on one neuron](#a-cnn-on-one-neuron)): the more inputs are lit, the
higher the threshold sits.

On the FLAPPY screen the digit buttons give way to **AI/YOU** and the
profile. With AI the neuron flies; with YOU, you tap the field to flap. CLR
becomes **RESET** and GO becomes **START/STOP**. Holding START runs the
self-test. The panel lights the nine inputs, shows FLAP or wait, and shows
whether the board has agreed with the model on every frame so far.

### LIFE, CONV, LEARN, XOR, TTT, FOUR and MAZE: what one neuron can and cannot do

Seven more screens follow the games. Each has the games' panel: MODE, a
line of numbers, the nine inputs as the relays hold them, whether the board
has matched the model, CLR and GO. Their logic is in pure headers
(`life.h`, `conv.h`, `learn.h`, `xornet.h`, `tictactoe.h`, `four.h`,
`maze.h`), checked on every input by `cyd/test/demos_test.cpp`.

| Screen | What the board does | Margin |
|---|---|---:|
| **LIFE** | Conway's Game of Life on a 10x10 torus. A cell's 3x3 neighbourhood *is* the nine inputs. The rule takes two programs on `v = 2 · neighbours + cell`, `v >= 5` and `v >= 8`: alive next is the first and not the second | 28 steps |
| **CONV** | Four 3x3 edge kernels (horizontal, vertical and both diagonals) slide over a 12x12 copy of the drawing. Each patch is held on the relays while the four kernels take turns on the pots, and the four feature maps fill in as the board answers | 56 steps |
| **LEARN** | The perceptron rule on the board, from all-zero weights, using the board's own MATCH, so it learns around the board's real threshold. TOP, LEFT and MID are learned on 50 of 50 seeds. ODD (parity) is never learned, as no linear threshold can represent it | 8 steps |
| **XOR** | The one neuron run three times as a two-layer network (OR, AND, then OUT) gets all four rows. One layer gets three | 56 steps |
| **TTT** | Noughts and crosses. The board ranks the empty squares with a knockout of "does *a* beat *b*?" on WIN, BLOCK, CENTRE and CORNER, with one program where only the inputs change. Over 5,920 positions it takes every win and otherwise every block. It cannot see forks coming, so it can be beaten | 8 steps |
| **FOUR** | Four in a row, 7 x 6. The same knockout over the columns, on WIN, BLOCK, SAFE (no win handed over on the cell above) and THREE for each column, plus "a is nearer the middle" on P8: weights 112, 64, 32, 16 and 16, bias -8, so each fact outranks everything below it. Over 2,297 positions from random games it takes every win and otherwise every block, and it wins 400 of 400 games against random play. It looks one move ahead, so two threats at once beat it. Tap a column, or 0-6 on the serial line | 8 steps |
| **MAZE** | A 15 x 15 maze, carved from a seed (PERFECT: one way through; LOOPS: several), flooded from the start a generation at a time, as Life runs: a cell is reached when it is open and a neighbour was reached (24 a neighbour, 112 the cell, bias -124). Only the cells beside the newest wave are asked, walls too, so the board tells walls from open cells. The generation that reaches a cell is its distance, so the shortest path runs back down the numbers. 100 of 100 mazes of each kind solved on the shortest path, in 180-250 questions | 12 steps |

LEARN and XOR are the two halves of the perceptron's story: a single
threshold learns any linearly separable rule from its own mistakes, and no
single threshold can learn parity or XOR. Two layers of the same neuron can.

### CNN: the relay CNN, on the CYD

Draw a digit on the CNN screen and press GO. The CYD drives the whole
relay CNN itself, with no PC, putting every question of every layer to the
board: about 1,100 questions for the 12 x 12 network, 750 for the 16 x 16
and 3,100 for the 24 x 24. It carries all five of the web page's networks
in `cnn_net.h` (`cnn/cyd_export.py`); a tap on the info panel, `p`, or
the page picks one. The one trained on the board as it is runs
uncorrected, the others with each bias moved by the drift, which the CYD
measures itself (`drift.h`): at boot after the pot calibration, about
5 s; before a reading when the last measurement is over 15 minutes old;
and on `d` or `?D`. A table baked into `cnn_net.h` stands in until then. `cnn.h`, the firmware's own copy of `net.py`, runs them. The screen
becomes the network: the input grid with conv1's window on it, conv1's
maps, conv2's, the dense layers and the readout's ten bars. Each cell
turns white as its question goes to the board and takes its layer's colour,
or goes dark, as MATCH answers. FREEZE holds the run with the relays as
they stand; the column counts the questions, the seconds and whether the
board has agreed with the model. The web page's CNN tab plays the same
reading. `python cnn/cyd_check.py` compiles `cnn.h` on the PC and holds
each network to `net.py`: the same digit and the same number of questions
on every MNIST digit tried, and the same grid from the same strokes. See
[A CNN on one neuron](#a-cnn-on-one-neuron).

---

## A CNN on one neuron

SCAN's nine hand-made features cap it at 78.6% on MNIST: no rule of those
nine bits does better. The limit is the features, not the neuron. A
convolutional network learns its own features, and its first layer is the
board's natural shape, since a 3x3 window is nine inputs. So every weighted
sum of a CNN, every feature-map pixel, every hidden neuron and every step of
the readout becomes one question to the board. Between questions, the host
only moves bits from one layer's answers to the next layer's inputs. The
full write-up is [cnn/README.md](../cnn/README.md).

**Who computes what.** The CNN is split between software and the relays.
The host's software - the CYD's firmware, or the PC driving the relays
through the CYD - is the network's control flow: it chooses each
question's program and inputs, pools, and carries the answers from layer
to layer, and it does no arithmetic on the weights. Every weighted sum and
every threshold is computed by the relay board: the input relays, the
digital pots, the summing node and the comparator, MATCH the answer. The
relay board is one neuron, asked about a thousand times a digit; it does
not run the network on its own.

```
G x G ink grid      the drawing, cropped to its ink
  conv + OR-pool    K1 passes of a 3x3 window, each pass one kernel's program
  conv + OR-pool    K2 passes, each kernel picking nine taps from the maps below
  dense, dense      each neuron picking nine of the bits below it
  readout           ten neurons; the highest sum, found by raising the bar
```

Four ideas make a CNN fit nine 0/1 inputs and one threshold:

* **Nine inputs a neuron.** A dense neuron cannot see the whole layer below,
  so training prunes each one, epoch by epoch, to its nine largest weights.
* **Batch norm is folded into the bias.** Batch norm followed by a step is a
  threshold, so the integer bias absorbs it exactly. Every weight is an
  integer from -7 to +7, and every sum keeps the project's 8-step margin.
* **Pooling is an OR**, so in each 2x2 block the window stops at the first
  yes.
* **The readout raises the bar.** MATCH only says whether a sum clears the
  bias, so the bias becomes a bar, raised and lowered by halves until one
  digit is left: the arg-max, exactly, in about 11 questions.

| Grid | Passes | Dense | Programs | MNIST, the model | Questions a digit | On the board |
|---|---|---|---:|---:|---:|---:|
| SCAN: nine features | - | - | 65 | 76.8% | 11 | 0.25 s |
| 12 x 12 | 8, 16 | 128, 64 | 226 | 92.2% | 1,097 | 39 s |
| 16 x 16 | CONV's 4 edges, 8 | 64 | 86 | 92.2% | 757 | 24 s |
| 24 x 24 | 8, 16 | 128, 64 | 226 | 94.2% | 2,986 | 94 s |

**On the relay board.** `cnn/board.py` ran the 12 x 12 network on the relays
through the CYD on 1 November 2026: the PC moved the bits, the relays
answered all 11,009 questions, and each layer was built from the board's own
answers. 58 of 60 random programs answered as the model, and ten test
digits, one of each, read **8 right**. 443 answers (4.0%) differed from the
model's.

**Is it repeatable?** Read four times, those 100 digits gave 93, 93, 88
and 94: 368 of 400 (92.0%). Within a session the board is deterministic -
20 digits read five times each gave the same digit every time, and 99.7% of
the repeated questions the same answer - and between sessions, with the
board moved, 99.2-99.3% of answers repeated. The errors are systematic: the
board hardly ever says yes far below its threshold, but said no far
above it when many inputs had just switched, because MATCH was read before
the board had settled. Given 96 ms instead of 24, those errors fall from
7.7% of clear-cut answers to 1.3%. So the CYD now trusts a yes at once and
reads a no again after 96 ms when five or more inputs are lit: 0.4% wrong,
at 73 ms a question instead of 119. Run again on 36 of the digits, the CNN
read 33, as the model does, with the noes far above the threshold gone
(0.00-0.02% of answers, from 0.1-0.7%), at about 70 s a digit. Since
8 December the CYD reads every question once at 48 ms instead (3.3%
wrong, about the same time a question): the second look held a run dark
on those noes, which showed in a demo. Each of
these flaws has a counterpart on a chip - simultaneous switching noise,
calibrated offset, an intermittent bridging fault - and the report sets
them side by side: [docs/repeatability_report.md](repeatability_report.md).

**A hundred digits.** On 3 November the same 100 random test digits were
read twice on the relays: by the 12 x 12 network trained for the board as
it is, and by the one trained for a corrected board, with each question's
bias moved by the drift measured that day. Both read **93 of 100** right,
where the model alone reads 95: between 86% and 97% (a 95% interval),
against the simulated board's 90.1% and 91.2%. Correcting the drift took
the answers off the model from 2.7% to 1.8%, but on these digits changed
one reading, not the score. A digit took 49 to 51 s, about 1,060
questions.

**The board's threshold drifts.** Those differences are not noise. Fitted
over all 11,009 answers, and confirmed by binary-searching the flip point
of random programs, the threshold rose about **8.5 steps for every input
lit** on 1 November, with a spread of 11-14 steps. On 3 November the same
measurement found about **2.6 steps** per input, spread 2-7: the drift
moves, for reasons not yet known, so the table wants measuring before it is
trusted. The CYD's calibration measures each pot channel alone, with one
input lit, so it cannot see it. `cnn/sim.py` models the board from a fit
and reproduces it: 4.3% of answers off the model, against the board's 4.0%.
Moving each question's bias by the mean drift for its count of lit inputs
is worth 2 to 9 points of accuracy in simulation. Training through the
simulated board helps too: the 24 x 24 network trained that way reads
93.1% on simulated boards with the drift of 1 November. On the relays, so
far, the two networks scored the same (above).

**In the browser.** [web/](../web/README.md) has the same network in its
CNN tab, and every other CYD screen in a tab of its own. Draw a digit and
watch every layer fill in, in 3D or 2D, as its questions are answered by
the model, by the simulated board (either day's drift), or by the relays
over Web Serial: the page driving them, or following the CYD's own
reading. The page can correct the drift question by question. `npm run
check` holds the TypeScript to the Python: 1,500 MNIST readings and 69 test
drawings at three grid sizes, question for question.

![The web viewer reading a 5](../web/img/reading.png)

---

## The app

The **Relay Neural Accelerator** is a digital twin of the relay board, laid
out as a neural-accelerator dashboard. The computation comes first, and the
hardware that performs it is one tab away; the relays are one backend of the
neuron, not the picture itself.

Draw on the canvas, and the app reduces the drawing to nine bits and
classifies it with the loaded program. The overview's graph shows the signal
flowing from nine inputs through nine weights into a summing node and a
comparator, and MATCH lights. The same computation runs, event for event,
through the simulated relay hardware on a tab of its own. There, coils pull
in, contacts close, current finds its way through the ladder or the summing
node, and an output relay lights a lamp.

**Across the top**, always visible, is the storyboard (see
[The storyboard](#the-storyboard)). Beside the tabs sits the **neuron
program** selector, `ladder "0"` or `0`-`9`, because every tab shows the
loaded neuron.

| Tab | Shows |
|---|---|
| **Overview** | **Input:** a mock of the ESP32 CYD: a 240x240 drawing area with CLEAR/CLASSIFY as touch buttons in the strip below, and the `3x3 pixels` / `9 features` switch in its title. Under it are the nine bits the drawing became. **Neuron:** the node-and-edge graph (below). **Parameters:** the nine weights with bars, the bias, the threshold θ = −b, the weighted sum and the margin Σ − θ. **Classification:** the verdict, σ as a confidence with its 0.5 mark, the MATCH line, and how MNIST's images on the same pattern divide by digit. Under the graph: speed, Trace path, Sound, Museum and Retrain |
| **Neuron** | The arithmetic stage by stage: each input's contribution, and the running sum as each contact landed. Beside it, the evidence that the weights were learned: the training data, the loss curve, the weight heatmap, and learned vs hand-written. For a digit program, it shows what nine pixels or features can see |
| **Relay Hardware** | The whole board as machinery: nine input relays and nine weight relays (coil bobbin, pivoted armature, moving and fixed contacts). Then the contact ladder they form, or the digipot summing node for a digit program, and the output relay and its lamp. Each relay is animated independently, with the board statistics along the bottom. Also the relay family, the wiring, and how the weights map onto contacts or wiper registers |
| **FPGA** | The datapath block diagram, the weights in fixed point, the generated Verilog, and the live link to a CMOD A7 |
| **Verification** | All 512 inputs, every implementation against the neuron (see [Verification tab](#verification-tab)) |
| **Snake** | The same neuron choosing a snake's moves |
| **Flappy** | The same neuron, trained, deciding every frame whether to flap |

### The neuron graph

The graph has nine inputs, each feeding one weight. The nine weights fan
into the summing node, drawn thicker the larger the weight: blue for
positive, red for negative. The sum feeds a comparator whose threshold is the
bias, and the comparator drives MATCH. That is the neuron every build
computes: the FPGA's adder tree, the ladder, the digipot summing node.

During a classification, the graph reads the same relay events the Relay
Hardware tab animates:

* an input lights when its bit is latched;
* a weight lights when its relay closes;
* its edge into Σ lights when that contact has settled, so Σ grows term by
  term;
* the comparator and MATCH light when the verdict is in.

The signal travels along each live edge as particles, at a fixed on-screen
speed whatever the relays' pace. A node rings as the first particle arrives.
The column titles light in step: `1 INPUTS`, `2 WEIGHTS`, `3 SUM`,
`4 COMPARE`, `5 OUTPUT`.

In the pixel mode, each input carries a tiny 3x3 showing which pixel it is.
In the feature mode, the inputs are labelled with the features' names. The
graph takes any neuron with nine named inputs and twelve codes, which is how
the Snake and Flappy tabs reuse it. A weight of zero carries nothing, so its
edge and its pill are drawn as dead wire.

### Snake and Flappy tabs

The **Snake** tab plays the CYD's game with the neuron opened up. Each
question runs through the overview's graph. The move's nine facts light the
inputs. The program switches in +w on the challenger's facts and −w on the
holder's (0 on the third move's), and the sum builds. The comparator takes
it against the ±8-step tie-break, and the lamp says whether the challenger
takes the move. Beside the graph, the board marks the move holding (amber),
the one challenging (cyan) and the one chosen (green). The move panel shows
the nine facts as the 3x3 they reach the relays in, and the knockout's
answers. The program panel shows the twelve codes as weights.

![The Snake tab: "does R beat S?" on the relays](ui/snake.png)

The **Flappy** tab flies the CYD's game. The field is on the left and the
graph in the middle. On the right are the frame's nine facts, the answer and
node, and the program as weights. When the facts change, they go through a
simulated relay network, and the graph lights stage by stage: the inputs,
the weights that switch in, the sum, the comparator, MATCH. While the facts
stay the same, the graph holds its answer, as the relays do. You can let the
AI fly, or fly yourself with the space bar or by clicking the field.

![The Flappy tab: a flap on the relays, 208 against a threshold of 200](ui/flappy.png)

Both tabs have Play, Step and Reset, the three profiles, and a pace control.
Snake goes from 100x slow motion to real time, Flappy from 30x. Every answer
goes through a simulated relay network and is compared with the model, as
the CYD compares the board's. Neither tab re-implements its game. Each
plays the CYD's header through a Python twin, and the twins are checked
against the compiled headers. For `snake.py --check-py` that is 120/120
games, 66,983 moves, every move and a hash of every step's facts identical.

### The animation, and how fast this really is

1. **Input latch**: the bitmap is clocked into the input register.
2. **Coil energize**: a weight relay pulls in for every lit pixel.
3. **Summation**: contacts settle into the ladder. The graph's Σ node and
   the parameters show the sum they encode.
4. **Threshold**: no relay. The ladder's wiring either carries current to
   the output coil or it does not, so this stage takes no time.
5. **Output latch**: the output relay pulls in and lights the lamp.

Every timestamp comes from real datasheet numbers, not from what looks good.
Pick a relay family on the Relay Hardware tab, and a slow-motion factor under
the graph. The twin computes this table, and `python main.py --demo --speed
1` prints the whole timeline:

| Family | Part | Operate | Bounce | Input to output |
|---|---|---|---|---|
| Reed | Coto 9007-05 | 0.5 ms | 0.3 ms | **2.49 ms** |
| Signal *(default, matches the BOM)* | Omron G6S-2 DC5 | 4 ms max | 1 ms | **15.90 ms** |
| Power | Songle SRD-05VDC-SL-C | 10 ms | 2 ms | **38.96 ms** |
| Telephone | Bell-type | 15 ms | 3 ms | **59.53 ms** |

Each figure covers three ranks in series: input relays, weight relays and
the output relay. Each rank adds one operate time and one bounce, plus the
unit-to-unit spread. The G6S datasheet gives only a *maximum* operate time,
so the signal row is the slow corner. LTspice, from the same coil, gives
12.11 ms. It models each coil's electrical ramp, but its contacts never
bounce and every unit is identical (see
[Timing, input to output](#timing-input-to-output)).

So the real machine thinks in **about 16 ms**, far too fast to watch. The
app defaults to 100x, which stretches that to ~1.6 s. The status bar always
says which, for example `15.9 ms real (Signal relay) - shown at 100x`.

Two consequences are worth noticing, and both are physically true:

* **Stages 2 and 3 overlap.** The ladder is combinational: the instant a
  contact settles, the rails reflect it, so a relay's clack *is* its
  contribution. Showing them as separate sequential stages would teach the
  wrong thing.
* **The relays don't land together.** Coil resistance, spring tension and
  armature gap all vary, so `spread_pct` scatters the operate times (±15% for
  signal relays). That scatter is why a relay bank sounds like a wave rather
  than one clack. It also means contacts arrive *out of index order*, so the
  ladder's rails come alive in whatever order the coils happen to win.

```bash
python main.py --timing telephone --speed 500   # slow and heavy
python main.py --speed 1                        # true hardware pace
python main.py --demo --speed 1                 # the 16 ms timeline, as text
```

### Running it off a master clock

Pick a `clocked N Hz` speed under the graph, or run `python main.py --clock
4`. A beat lamp at the top right of the graph blinks with the clock. This is
the Z3 / Harvard Mark I arrangement: a free-running oscillator drives a ring
counter that strobes one stage per tick. The machine has a constant audible
heartbeat whether or not it is computing.

The sequencer walks **all nine relay positions**, not just the lit ones. A
dark pixel becomes a rest rather than a skipped beat, which keeps the rhythm
even. That is also what a real commutator does, since it has no idea in
advance which positions will be energised.

A classification takes 13 ticks (latch, nine positions, settle, verdict,
latch):

| Clock | R2 (C=10 µF, R1=10 k) | Duty | Per classification |
|---|---|---|---|
| 1 Hz | 67 kΩ | 53% | 13.0 s |
| 2 Hz | 31 kΩ | 57% | 6.5 s |
| **4 Hz** | **13 kΩ** | **64%** | **3.2 s** |
| 8 Hz | 4.0 kΩ | 78% | 1.6 s |

The duty cycle does not matter, because the counter only advances on a
rising edge. (A 1N4148 across R2 would not give 50% anyway. It shortens the
charge path, so the 4 Hz values run at about 5.3 Hz.) The counter is a
74HC161 with a 74HC154 decoder, not a CD4017: a classification takes
thirteen beats, and a 4017 decodes ten. `python src/relay.py --bom` prints this
table alongside the parts.

Three things to know before building it:

* **The clock only sequences.** It cannot make a coil switch faster or
  slower. Each relay still closes `operate_ms` after its tick, so the tick
  and the clack are two distinct sounds a few milliseconds apart. The period
  must clear operate + bounce, which at 4 Hz is 250 ms against 5 ms: a 50x
  margin, so no race is possible.
* **Nothing here *needs* clocking.** One neuron is combinational: the
  contact ladder answers as soon as the contacts settle. The clock is for
  demonstration, and for the architecture it grows into; computationally it
  buys nothing today. Because of that, you also need an **enable relay** to
  hold the output off until all nine inputs are set. Otherwise the answer
  appears before the sequence finishes.
* **A tick relay wears out.** At 4 Hz continuous it reaches a signal relay's
  ~10⁷ mechanical life in about 29 days of non-stop running. That is fine
  for a demo. For a permanent installation, gate it with the classify
  button, or use a solenoid or buzzer for the heartbeat.

### Slowing down the *physical* build

The relays themselves are essentially unadjustable. You cannot make a coil
pull in slowly without parking it near its threshold, where it chatters,
arcs and eventually welds. Slow it down in firmware instead:

1. **Sequence the stages in software** *(recommended)*. The ESP32 sets the
   input relays, through the ladder build's shift registers or the digipot
   board's MCP23017. So it can energise them one at a time with any delay
   you like: 150 ms apart gives the same wave the app shows. This is free,
   arbitrary and reversible.
2. **Gate the output.** In the contact-ladder topology the answer appears as
   soon as the contacts settle. To sequence it visibly, hold the output
   relay disabled until all nine inputs are set, then release it. That costs
   one extra enable relay (or a transistor).
3. **Choose slower relays.** Telephone-type relays take 15–20 ms and sound
   much heavier than signal relays. This is the only option that changes the
   *sound* rather than just the spacing.
4. **Slug the coils.** A capacitor across the coil, or the copper slug rings
   used in classic time-delay relays, adds tens of milliseconds. It is
   authentic, but fiddly to tune, and it slows release as well as operate.

Avoid dropping the coil voltage to slow pull-in. It looks like it works, and
it will damage contacts.

The parameters, the graph and the Neuron tab reveal their numbers in step
with the stage that physically produces them. So at stage 3 you see the
running sum growing one term at a time, and the margin still blank.

**Trace path** (Educational Mode, a checkbox under the graph) traces the
live signal chain in cyan across the graph, the parameters and the relay
board: input bit → weight → contribution → sum → threshold → output.

### Sound

Relay clicks are synthesised at startup into `sounds/` as short 16-bit WAVs:
filtered noise plus damped resonances, with a contact bounce a few
milliseconds later. There are three cues: a relay click, a quiet latch tick,
and a softer release. The ladder has no coil, so the verdict itself is
silent. The only sound after the weight rank is the output relay, and only
on a detection. Playback uses `winsound` on Windows and `afplay`/`aplay`
elsewhere. If no backend is available, audio becomes a no-op and the
animation still runs.

### The storyboard

The app is also an exhibit: it explains itself to somebody who walks up to
it cold. A permanent strip across the top, **From machine learning to
hardware**, shows the seven stages the same model passes through:

```
DATA -> PyTorch -> QUANT -> Verilog -> FPGA -> RELAYS -> OUTPUT
```

With a digit program selected, the weights reach the relays over I2C instead
of through a bitstream. The middle stages become `I2C` (12 registers) and
`DIGIPOTS` (3x MCP4461), and `DATA` names the input mode (`MNIST, 3x3` or
`MNIST, 9 features`).

During a classification, the banner walks its own path. The first five
stages step past in about half a second, because in reality they happened at
build time. Then `RELAYS` stays lit for as long as the coils are actually
moving. Under the stages sit the equivalence checks, each under the stage it
vouches for. The classification's MATCH line sits under OUTPUT, with the
summary on the right:

```
[DATA] → [PyTorch] → [QUANT] → [Verilog] → [FPGA] → [RELAYS] → [OUTPUT]    EQUIVALENCE
         PyTorch 512/512       Verilog 512/512      Relays 512/512  MATCH = 1   MATCH ✓
```

Every number on it is computed against the live neuron over all 512 inputs,
when the app starts and again after every retrain:

| Row | What is checked |
|---|---|
| PyTorch | the trained neuron against the labelling rule |
| Verilog | the constants in `fpga/src_main/relay_neuron.v`, evaluated as the integer pipeline that module implements. A retrain that was never re-exported shows up here |
| Relays | the relay build's component list (the netlist), evaluated contact by contact, plus its wiring checks |

For a digit program, the strip checks what can go wrong on the bench
instead. It shows the program's test score against the best any model of
those nine bits could reach, the pots against the neuron over all 512
inputs, and the comparator margin in steps.

Until the checks have run, a check reads "..." and the summary says
CHECKING, so the strip never claims a match that nobody checked. The last
two rows are *models* of the hardware. The hardware itself is checked by the
Icarus testbenches, the board sweep and LTspice (see
[Verification](#verification-top-to-bottom)).

### Neuron tab

This tab shows the arithmetic, stage by stage: the input vector, each
input's contribution, the running sum as each contact landed, bias,
threshold, score, sigmoid and verdict. Beside it is the evidence that the
nine weights were *learned*, not typed in. That matters, because the
solution the network finds looks exactly like a rule a person would write by
hand.

- **Training data**: all 72 labelled examples, browsable forwards and
  backwards and filterable to positives or negatives, each with the reason
  for its label.
- **Loss curve**: 1500 epochs drawn on a plain Tk canvas, from 1.23 down to
  0.2889.
- **Learned weights**: the nine weights as a 3x3 heatmap. Green excites, red
  inhibits, and intensity is magnitude. The centre cell is the only red one.
  No rule named the centre, but the data points straight at it: nine
  negatives are rings that differ from a positive only by a lit centre.
- **Learned vs hand-written**: the two side by side, normalised so they are
  comparable, with what they agree on and where they differ. The learned
  border weights are equal to within 0.76%, which is the symmetry of the
  problem showing up in the weights. They are not *exactly* equal, which is
  the fingerprint of the training order; a hand-written rule would never
  have it.

Press **Retrain**, and the curve, the heatmap, the comparison, the block
diagram and the generated Verilog are all regenerated together.

### Museum Mode

Museum Mode is a checkbox under the overview's graph. When it is ticked, the
app runs itself. It cycles six patterns: a clean "0", a filled blob, a
one-gap ring, a two-gap ring, a diagonal and a "C". For each pattern it:

* captions it with the point it makes;
* slows propagation to about two seconds, so the signal is visible in
  motion;
* walks the storyboard in step;
* traces the computation path through the graph once the verdict settles;
* holds for three seconds before moving on.

Untick it, and the speed setting you had before is restored.

### Verification tab

The storyboard carries the counts; this tab shows the 512 inputs they count.
It has a map with one cell per input, rows P0-P3 and columns P4-P8. A cell
is green where the neuron fires, dark where it holds, and red wherever any
implementation answers differently (none do). The input on screen is ringed
in cyan. Beside the map:

* each check, spelled out;
* a histogram of how far every input lands from the threshold, with the
  empty band the digit programs guarantee (8 pot steps);
* any cell you inspect: its bits and every implementation's answer, with the
  value behind it. That covers z, the RTL's accumulator, whether K10 pulls
  in, and the pots' node in steps and millivolts. One button runs that input
  on the overview;
* the full `python main.py --self-test`, run in the app.

---

## The relay hardware

Both builds use the same nineteen relays, all Omron **G6S-2 DC5**, in three
ranks:

* **Input rank, KI1-KI9**: one relay per input. The host energises these.
* **Weight rank, K1-K9**: their coils are switched by the input contacts.
* **Output relay, K10**: drives the lamp, and its spare pole returns MATCH
  to the host.

The two builds differ in what the weight contacts feed.

| | Ladder build | Reprogrammable build |
|---|---|---|
| Computes | the "0" detector, wired in | any program of twelve wiper codes |
| Weight contacts feed | a contact ladder | a passive summing node, through 1 MOhm resistors |
| Threshold | the ladder's wiring | an LT1716 comparator against 2.5 V |
| Host interface | 2x 74HCT595 shift registers (or 9 GPIO) | one MCP23017, on the pots' I2C bus |
| Generator | `circuit_export.py` | `digipot_export.py` |
| Output | `circuit/` | `circuit/digipot/` |

Each build is generated from **one component list**, so its BOM, netlist and
schematic cannot drift from each other. Before writing anything, each export
checks the list itself, with no simulator. No pin may sit on a net of its
own, every coil needs a flyback path, and, over all 512 inputs, the output
relay has to give the neuron's answer. If any check fails, the export
refuses to write files. `python main.py --self-test` runs the same checks.

### The ladder build

```bash
python src/circuit_export.py                  # netlist, schematic, Altium netlist, BOM
python src/circuit_export.py --simulate       # ...and check it against the model in LTspice
python src/circuit_export.py --drive direct   # nine GPIO instead of shift registers
python src/circuit_export.py --no-input-rank  # the minimal 10-relay ladder
python src/circuit_export.py --simulate --vcc 4.75 --coil-rise 30   # a corner
```

Writes into `circuit/`:

| File | For |
|---|---|
| `relay_ladder.cir` | SPICE netlist. LTspice or ngspice run it directly |
| `relay_ladder.asc` | LTspice schematic, openable and runnable |
| `relay_ladder_protel.net` | Protel-format netlist, which Altium imports. It is deliberately not called `relay_ladder.net`, because LTspice overwrites that name with its own netlist every time it simulates the schematic |
| `relay_bom.md` / `.txt` | itemised BOM with reference designators |

The SPICE netlist is generated from the component list part by part. Every
relay, clamp diode and sink-driver channel the BOM orders is in the
simulation, and nothing else is except the stimulus. The only parts left out
are the shift registers and connectors, whose outputs become ideal sources.

Each relay is modelled as a real coil: an `L`/`R` pair whose inductance is
solved from the datasheet's operate time, since datasheets never print it.

```
L = R * t_operate / ln(I_nominal / (I_nominal - I_operate))
```

So pull-in *emerges* from the current ramp rather than being asserted.
Contacts are voltage-controlled switches whose thresholds are the
must-operate and must-release currents, which gives real hysteresis.

`--simulate` runs eight patterns through LTspice and compares each verdict
against the rule:

```
pattern      bits       rail  out mA  lamp ms  weakest coil         spice   rule
ideal 0      111101111     A   27.98    12.11  KI1 27.6 mA +31%      True   True
one gap      111101110     B   27.98    12.11  KI1 27.6 mA +31%      True   True
two gaps     111101100     -    0.00        -  KI1 27.6 mA +31%     False  False
solid        111111111     -    0.00        -  KI1 27.6 mA +31%     False  False

  Input relays close       4.09 ms measured,   4.09 ms from the coil model
  Weight relays close      8.09 ms measured,   8.09 ms from the coil model
  Output relay pulls in   12.11 ms measured,  12.09 ms from the coil model

PASS - the SPICE circuit matches the rule on all 8 patterns
```

**rail** is which rail delivered the output current. On **one gap** it is
B: the miss spilled A across, as designed, and the output still fires. On
**solid**, neither rail carries anything although the border is complete,
because the centre relay's NC contact vetoed it. **weakest coil** is the
energised coil closest to not pulling in, and it is always an input relay
(see below).

#### The input rank

The input relays **compute nothing**. `--no-input-rank` generates a circuit
that gives exactly the same answer with ten relays instead of nineteen. What
they buy is that the input-latch stage becomes physical. The frame lands
with nine audible clacks *before* the weight rank moves, so a visitor
watches the first stage happen rather than reading it in a caption.

They cost relays, not host pins. The host drives nine coils either way: with
the rank, it drives the latches rather than the weights.

| Host | Drive | Parts |
|---|---|---|
| ESP32 CYD | `--drive serial` (default) | 2× 74HCT595 → 2× TBD62083APG. The CYD breaks out nowhere near nine free GPIO, so the shift registers are not optional. They are HCT rather than HC because a 5 V HC input wants 3.5 V for a guaranteed high, and the ESP32 only drives 3.3 V |
| ESP32-S3 | `--drive direct` | nine GPIO → 2× TBD62083APG, and the shift registers disappear. The driver switches on above 2.5 V, so 3.3 V GPIO is enough |

Worst-case coil current goes from 281 mA to 534 mA with all nineteen
energised, which a 5 V 2 A supply still covers alongside the display.

The G6S family is two-pole only, so a single-pole job just leaves pole 2
idle. The sink drivers take the low side of the coils they drive, and their
COMMON clamps catch those coils' flyback. A relay *contact* switches the
other ten coils (the weight rank and the output relay), and they get a
1N4148 each. Without one, every release arcs across the contact that
switched it, and on the ladder those contacts are the logic.

#### Timing, margin, and a trap

| Rank | Driven by | Coil sees | Margin | Closes at |
|---|---|---:|---:|---:|
| Input relays | sink driver | 4.91 V | +30.9 % | 4.09 ms |
| Weight relays | input contact | 5.00 V | +33.3 % | 8.09 ms |
| Output relay | the ladder | 5.00 V | +33.3 % | 12.09 ms |

The delays are **in series**: each rank has to close before the next sees
any current, so the total is one operate time per rank, not one overall.
Dropping the input rank takes it to 8.09 ms. These are the slow-corner
figures, because the coil model is solved from the datasheet's 4 ms
*maximum* operate time.

**The trap was the driver.** The first build sank the input coils through a
ULN2803A, whose Darlingtons saturate at 0.9 V. That left the coils 4.1 V,
against a 3.75 V must-operate: 9% of margin. A coil's resistance rises with
temperature while its pull-in current does not. At 4.75 V with the coils
30 °C warm, the margin was −8%. In LTspice the input relays settled at
19.3 mA and never pulled in, so every "0" read as not a "0".

The driver is now a Toshiba **TBD62083APG**. It has eight DMOS sinks with
the same clamp diodes, pin for pin with the ULN2803A in the same DIP-18. But
it is resistive: 3.25 Ω at most, under 0.1 V at this current. The corners
now hold:

| Supply, coil temperature | Input rank margin | Input to output |
|---|---:|---:|
| 5.00 V, 23 °C | +30.9 % | 12.09 ms |
| 4.75 V, 23 °C | +24.4 % | 13.61 ms |
| 5.00 V, 53 °C | +17.4 % | 14.26 ms |
| 4.75 V, 53 °C | +11.5 % | 16.83 ms |

`python src/circuit_export.py --simulate --vcc 4.75 --coil-rise 30` runs that
last row in LTspice: 8/8, with the weakest input coil at 23.5 mA.

The first build hid the problem twice over. Its SPICE drove the input coils
from ideal 5 V sources. And a pair of OR diodes on the ladder took 0.7 V off
the output coil. Those diodes are gone too. The B rail now starts open
rather than grounded, so the two rails can never both be driven and they
join directly.

Watch the integration method. LTspice defaults to trapezoidal, which rings
when an ideal switch slams a voltage across an inductor. Closing the ladder
produced a one-sample 29 mA spike on the output coil, enough to make
`.meas ... WHEN ... RISE=1` report pull-in 4.5 ms early. The generated
netlist sets `.options method=gear` and measures with `RISE=LAST`.

#### Why not resistors?

A more literal translation of the weights would use a precision resistor
per weight into a current summing node, and a comparator relay against a
bias current. It is costed in `python src/relay.py --bom` and deliberately not
built. The comparator would have to resolve a ~15% current difference. A
relay coil's pull-in varies more than that from unit to unit and with
temperature, and once pulled in, it holds until the current falls far below.
The ladder has none of that: no resistors, no calibration, nothing to drift.
The reprogrammable build solves the same problem with a voltage-mode summing
node and a real comparator, which is why it can carry any weights.

### The reprogrammable build

```bash
python src/digipot_export.py             # circuit/digipot/ and its BOM, programmed for "5"
python src/digipot_export.py --digit 3   # ...or any digit
python src/digipot_export.py --simulate  # all ten digits through LTspice (~20 min)
python src/digipot_export.py --simulate --inputs features --out circuit/digipot/_sim/features
                                      # ...the ten feature programs, same circuit
python src/digipot_export.py --flappy    # the three Flappy Bird programs, same circuit
```

The component list is 113 parts: 19 relays, 3x MCP4461-502, an LTC6078, an
LT1716, 2x TBD62083 and an MCP23017. From it come the netlist, the
LTspice schematic and the order list,
[circuit/digipot/digipot_bom.md](../circuit/digipot/digipot_bom.md). Relays use the same coil model as the ladder. The pots
are modelled as their two halves plus the 75 ohm wiper. The comparator and
op-amp use LTspice's own models. Open contacts are 1 GOhm, the G6S
insulation resistance. The ladder model's 100 MOhm would leak about 1% per
open channel into a node carrying microamps. Every export checks the
schematic `digipot.asc` against `digipot.cir`, element for element and net
for net, and refuses to write it unless they match. That check caught the
first drawing leaving every flyback clamp unconnected.

```bash
python src/digipot_schematic.py           # circuit/digipot/schematic/, seven sheets
```

The LTspice schematic is drawn for the simulator, with switches for the
drivers and resistor pairs for the pots. The build schematic,
[circuit/digipot/schematic/digipot_schematic.pdf](../circuit/digipot/schematic/digipot_schematic.pdf),
is drawn for redrawing the board in Altium. It has seven sheets: host and
level shifter, pixel drive, relays, weights, reference and output, power,
and the relay indicator LEDs. Every input and weight relay lights its own
LED through its spare pole 2 (yellow for KI, red for K), so the relays'
state is visible as well as audible. There is one symbol per BOM part, with real pin numbers from each
datasheet, and each relay is split into a coil and its contacts. Every pin
the drawing places is netted up from the drawing's own geometry and checked
against the component list, so the export refuses to write a sheet that
disagrees with the netlist.

Two part choices came out of the simulation, not the arithmetic:

* **1 MOhm summing resistors.** A divider-mode pot has up to R_AB/4 of
  output resistance, in series with the summing resistor and varying with
  the code. With 100k resistors that skews the weights enough to flip 32 of
  512 inputs. With 1M resistors and 5k pots, the skew is about 0.1%.
* **A buffer on the coarse bias wiper.** The x8 bias channel sits on R/8,
  where the same output resistance costs 1%, a few steps of the 8-step
  margin. One op-amp on that wiper recovers it. The worst margin is 5.2 mV
  unbuffered, 7.6 mV buffered and 7.8 mV ideal, in that study's plain 5 V rail.

**DC, analog core, all 512 inputs per digit.** The simulation uses the real
pots, resistors, buffer, reference and comparator, with one operating point
per pattern.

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

The margin is what the comparator's offset, its input bias current into the
node and the pots' nonlinearity must share: 7.45 mV at worst. The LT1716
model carries no offset, so budget the datasheet figure against it. These
are the pixel programs. The feature programs' worst margin is 7.89 mV, and
the Flappy programs' is 7.95 mV. All three run from the filtered analog
rail, which sits about 2.4% below 5 V and scales every millivolt with it.

**Transient, the whole board.** Each digit sees three real MNIST shapes in
turn: its own, its hardest rival and its easiest reject. The pixels are
blanked between frames. All 30 frames give the pot program's verdict with no
lamp glitch between them, and K10 pulls in 12.18 ms after a frame that
fires. Seven of the 30 pixel frames are false alarms. Those are the
resolution limit, not the circuit: the "3" detector fires on a 2 because the
commonest 2 and 3 are the same nine pixels. The feature programs, run
through the same circuit, have one false alarm (tables in
[feature_extraction.md](feature_extraction.md)). The Flappy programs flap
and wait correctly on three frames each from real play: the commonest flap,
the commonest wait and the frame nearest the threshold. The lamp lights
12.18 ms after the facts.

Screenshots of the LTspice schematic and of each digit's waveforms, taken
from LTspice itself, are in [circuit/digipot/screens/](../circuit/digipot/screens/).
`python src/ltspice_screens.py` regenerates them. The full write-up covers how
the circuit works, every result, and how to build and test it on
protoboard: [simulation_report.md](simulation_report.md).

### The reprogrammable build, as built

The digipot board is built and runs every CYD screen. Bringing it up found
three things the simulation could not:

* **Two pot channels the other way round.** On the MCP4461, channels 1 and 2
  run B, W, A where channels 0 and 3 run A, W, B. The board has AVCC on B
  for channels 1 and 2, so W2, W3, W6, W7, BC and BM fell as their codes
  rose, and the calibration could not balance. The firmware now mirrors
  those channels (`256 - c`), which loses no resolution.
* **The pots are close to ideal.** After that, the calibration finished in
  440 MATCH reads with every channel measured. Every weight spans about
  -112 to +112 steps between codes 16 and 240, as designed, with mid-scale
  errors of -8 to +3 steps. Against a multimeter the wipers sit +1.3 LSB high
  at zero scale and 1.1 LSB low at full scale, well inside the 5 kOhm
  part's ~6 LSB.
* **The threshold drifts with the inputs lit**: about 8.5 steps per input
  on 1 November, 1.5-2.6 on 3 November. With the 8-step margin every
  program keeps, 2-4% of answers come out differently from the model,
  mostly when many inputs are lit.
* **It needs time to settle.** With seven to nine inputs switching at
  once (up to 534 mA of coils), the board is still settling when the CYD
  reads MATCH 24 ms later, and answers no where it should say yes. At
  96 ms nearly all of that goes. From 4 November the CYD read such a no
  again once the inputs had had 96 ms; since 8 December it reads every
  question once at 48 ms, which never pauses (`answerMatch`; `?T ms slow`
  sets both). The
  coil current disturbing the analog rail and the comparator's reference
  is the first suspect; it has not been measured. See
  [repeatability_report.md](repeatability_report.md).

The comparator has no hysteresis, so a node left near the threshold makes
K10 chatter. That is why the firmware parks the board between runs (see
[The CYD and its screens](#the-cyd-and-its-screens)).

> **Power.** On the board as built, J1 pin 4 feeds the board's 5 V to the
> CYD's VIN. Never plug the CYD into USB while that wire is connected: the
> two 5 V supplies back-feed each other through the CYD, and that has burnt
> one. Unplug the J1 5 V wire before flashing or opening a serial monitor.

---

## The FPGA

The CMOD A7-35T has two jobs, with a separate design for each:

| | The neuron's RTL | The relay-board emulator |
|---|---|---|
| Directory | `fpga/` | `fpga_cyd/` |
| What it is | the ladder neuron as synthesisable Verilog, behind a UART | the whole reprogrammable relay board, behind the CYD's connector |
| Talks to | the PC (`fpga_link.py`, the app's FPGA tab) | the CYD, over I2C, and MATCH |
| Verified by | 512/512 states on the board, verdict and accumulator | 11,776/11,776 frames in Icarus; the bench runs above |

### The neuron's RTL

`fpga_export.py` writes a complete, drop-in
[VivadoForge](https://github.com/GavinnnTann/VivadoForge) project. It
includes the RTL, a CMOD A7 top level with a UART front end, pin
constraints, a ready `config.tcl`, and testbenches.

```bash
python src/fpga_export.py --out fpga
```

Copy `src_main/`, `constraints/`, `scripts/` and `testbench/` over a
VivadoForge clone and build with `.\scripts\build.ps1 -Action all`. See
[fpga/README.md](../fpga/README.md) for the details. `fpga/` is the live export
and the only copy of the RTL. Regenerate it after retraining. `--verilog`
writes a standalone bundle somewhere else, but don't leave a second copy
next to this one.

| Stage | PyTorch | FPGA (Verilog) | Electromechanical relay |
|---|---|---|---|
| input | `x : Tensor[9]` | `reg [8:0] pixel` | input rank KI1–KI9 |
| weight | `nn.Linear.weight` | signed Q4.12 `localparam` | a ladder contact: border +1, centre −2 |
| sum | `torch.matmul` | carry-save adder tree | rails A and B count border misses |
| bias | `nn.Linear.bias` | constant added into the tree | only two rails are wired: fire at 7 |
| activation | `torch.sigmoid` | `acc > 0` (sign bit) | current reaches K10, or it does not |
| output | `prob > 0.5` | `reg is_zero` | K10 and the indicator lamp |

The testbench drives **all 512 reachable input states**, the machine's
entire state space, and compares against the PyTorch model:

```bash
cd fpga/testbench
iverilog -g2005 -o tb.vvp tb_relay_neuron.v ../src_main/relay_neuron.v && vvp tb.vvp
# PASS - relay_neuron matches the PyTorch model on all 512 input states
```

A board-free check verifies the *protocol* by simulating the top level's
UART pins bit by bit, driven by the real host encoder:

```bash
python fpga/scripts/protocol_check.py
```

Connect the board on the app's **FPGA** tab, and every classification runs
on real silicon as well as in simulation. The two answers, verdict *and* raw
accumulator, are shown side by side in the classification panel:
`SIM "0"   =   HW "0"`.

**Verified on hardware**, built with Vivado 2023.1:

| | |
|---|---|
| Slice LUTs | 212 of 20800 (1.02%) |
| Slice registers | 195 of 41600 (0.47%) |
| Worst negative slack | +73.1 ns on an 83.33 ns period, 0 failing endpoints |
| Round trip | ~2 ms per classification |
| Agreement | **all 512 input states**, verdict and accumulator |

```bash
python src/fpga_link.py                          # list reachable devices
python src/fpga_link.py --port ftdi:<serial>B --sweep
# PASS - the board matches the PyTorch model on all 512 states,
#        verdict and accumulator, over the real UART.
```

The design is **combinational**, with a critical path of 10.2 ns. It
answers ten nanoseconds after the pixels latch, so there is nothing to
watch: no sequencer, no beat, no visible propagation. Making the board
itself demoable would need a clock divider and a beat sequencer (about 25
LUTs, 0.12% of the device). That is deliberately not done; the FPGA is the
oracle here, and the relays are the exhibit.

### The relay-board emulator

Before the relay board was built, a **CMOD A7 emulated the whole board**
behind the same connector, and it is still the reference board: it answers
exactly as the model does, so a difference on the relays points at the
relays. It contains:

* an I2C target that answers as the MCP23017 and the three MCP4461s,
  register for register;
* nineteen relays with the LTspice coil model's operate and release times;
* the summing node and the comparator;
* the MCP4461's end errors on every pot channel (`pot_errors.py`, through
  `pot_errors.vh`; `POT_ERRORS = 0` gives ideal pots), so the CYD's
  calibration has real errors to remove.

Its RGB LED is green for a match and red for no match. BTN1 runs a
standalone demo with no CYD attached. The emulator's pots are wired as
designed, not as the relay board was, so build the CYD firmware for it with
`-D POT_P1_P2_SWAPPED=0`.

```bash
python src/host_export.py                   # both modes' programs -> CYD header, FPGA demo ROM, test vectors
cd fpga_cyd/tb && iverilog -g2005 -I ../src -o tb.vvp tb_cyd_neuron.v ../src/*.v \
    ../../fpga/src_main/uart_tx.v && vvp tb.vvp   # (2 modes x 10 digits + 3 Flappy) x 512 frames
vivado -mode batch -source "<repo>/fpga_cyd/scripts/build.tcl"     # then program.tcl or flash.tcl
python fpga_cyd/scripts/monitor.py          # the FPGA's status lines over USB
```

The testbench drives the FPGA's pins the way the CYD does. It passes all
11,776 frames: ten digits in each input mode and the three Flappy Bird
programs, all 512 inputs each, with every wiper read back. It runs with
ideal pots by default. With `-P tb_cyd_neuron.POT_ERRORS=1` it runs with
the end errors, against `pot_errors.py`'s verdicts. MATCH arrives
12.18 ms after a frame, as in LTspice. Built with Vivado 2023.1 (with the
pots' end errors, as shipped), it meets timing with 48.6 ns of setup slack
on the 12 MHz clock and uses 10.6% of the LUTs (2,203) and 2.9% of the
registers. Building and loading it
are covered in [hardware_mapping.md](hardware_mapping.md).
[fpga_cyd/README.md](../fpga_cyd/README.md) has its block diagrams, schematics,
timing, power and layout.

### Making it survive a power cycle

Programming over JTAG is volatile: unplug the board and the design is gone.
To write the neuron's RTL to the onboard Quad-SPI flash instead:

```bash
mkdir C:\vflash && cd C:\vflash
vivado -mode batch -source "<repo>/fpga/scripts/flash_qspi.tcl"
```

The emulator has its own `fpga_cyd/scripts/flash.tcl`. Two things will waste
an afternoon if you skip them:

* **Run it from a short directory.** Vivado puts its `.Xil` scratch tree
  under the current directory. It aborts with *"Path length exceeds 248-Byte
  maximum"* if that path is already deep, and this repo's own path is long
  enough to trigger it.
* **The flash is a Macronix MX25L3273F**, not the Micron N25Q32 that the
  Digilent documentation lists. Vivado reads the JEDEC ID (`c2 20 16`)
  before erasing and refuses to continue with the wrong part:

  ```
  ERROR: [Labtools 27-3291] Flash Programming Unsuccessful.
         Part selected n25q32-3.3v, but part mx25l3273f detected.
  ```

The script regenerates the bitstream before writing it. A bitstream built
without `CONFIG_MODE SPIx4` writes to flash successfully and then never
loads, because the FPGA does not look at the flash unless it was told to
boot from it. Those properties now live in the generated XDC, so any fresh
export has them. After flashing, `boot_hw_device` brought DONE high, and the
sweep over all 512 states passed on the flash-booted image.

### Connecting to a Digilent board

Digilent program the FT2232H's EEPROM with their own descriptors and ship
the D2XX driver for JTAG. So Windows usually creates **no COM port** for the
UART channel. `fpga_link` speaks D2XX directly (`pip install ftd2xx`) and
addresses the board as `ftdi:<serial>B`. If you prefer a real COM port, tick
**Load VCP** under Device Manager → *USB Serial Converter B* → Advanced and
replug; both transports work.

---

## The ASIC

The same neuron as a CMOS chip, in the AMS C35B3 process (0.35 µm, 3
metals, 3.3 V), built with the Cadence tools on the school's server. The
whole flow, its scripts and its results are in [asic/README.md](../asic/README.md).
To run the same flow on another design, follow
[docs/asic_workflow.md](asic_workflow.md): server and SSH setup, every
stage's commands, and the traps.

![The chip in Virtuoso and its sign-off](../asic/chip/img/p5_chip.png)

**27 pads**: 23 signal pins (`clk`, `rstn`, `scl`, `sda`, `pixel[0]-[8]`,
`fire[0]-[9]`) and two VDD and two GND. The pin-out, to scale from the
layout, with what each pin is for:
[nz_chip_pinout.png](../Report/05_asic_cadence/chip/pinout/nz_chip_pinout.png)
(`Report/scripts/build_pinout.py`).

**One neuron, small enough to copy.** Every program the project ships is
already an integer neuron. `asic/weight_study.py` reduces each one to its
smallest exact form, `a . x + k >= 0`. All 69 programs fit **4-bit signed
weights** and an 8-bit bias, and agree with the originals on all 512
inputs. So the cell, `nz_neuron.v`, holds nine 4-bit weights and a bias in
six byte registers behind a write port. Its node is a 9-bit sum, whose sign
bit is the verdict, so no comparator is needed.

**The neuron as a hard macro.** Genus maps the neuron to 237 AMS cells.
Innovus places and routes them into a 266.0 × 262.6 µm block, with power
pins a chip can reach. The block is then verified in five ways:

* its 512-frame testbench passes 101 programs at RTL, on the gates and on
  the layout;
* at 50 MHz it has +6.19 ns of setup slack;
* in Virtuoso, its GDS is built from every standard cell's real
  transistors, and PVS LVS matches all 3,652 devices;
* Quantus extracts its wiring;
* Spectre runs the load and all 512 frames on the extracted netlist: 518
  checks, 0 errors, clk→q 0.65–0.83 ns, 1.30 mW. The schematic-level cell
  passes up to 200 MHz typical and 125 MHz worst-speed.

**Ten of them on a chip.** `nz_chip` puts ten copies of the macro on one 3x3
frame, so ten programs (one detector per digit) answer in the same clock.
It loads programs and reads verdicts over **I2C at 0x30**, through the same
`i2c_target.v` the FPGA emulator uses. 27 AMS IOLIB pads carry clock,
reset, I2C, nine pixels, ten fire outputs and the supplies. The chip is
2290.8 × 1580.8 µm, and has been checked as follows:

* a testbench plays the CYD over I2C, loading the twenty digit programs
  and running all 512 frames, with 1,622 checks. It passes at RTL, on the
  gates and on the routed netlist with SDF;
* setup +5.83 ns, hold +0.04 ns at 50 MHz;
* PVS LVS matches 24,955 devices;
* `asic/virtuoso/chip_fill.py` adds the dummy metal and poly fill the AMS
  rules ask for. After it, the DRC reports nothing from the design: only
  guidelines, notes, quirks of the AMS pad cells, and five sub-micron
  slivers where the pads meet the core.

| | Neuron macro | Chip |
|---|---|---|
| Size | 266.0 × 262.6 µm | 2290.8 × 1580.8 µm, 27 pads |
| Testbench | 101 programs × 512 frames, RTL / gates / layout | 1,622 I2C checks, RTL / gates / layout |
| Timing at 50 MHz | setup +6.19 ns, hold +0.60 ns | setup +5.83 ns, hold +0.04 ns |
| Power | 1.44 mW (Innovus), 1.30 mW (Spectre, post-layout) | 20.6 mW, half of it the pads |
| LVS (PVS) | MATCH, 3,652 devices | MATCH, 24,955 devices |
| Transistor-level simulation | Spectre, 518/518, post-layout | (the macro's) |

It has not been fabricated. Everything here is simulation and sign-off.

---

## One neuron on five substrates

The same decision, `w . x + b >= 0` on nine bits, runs on five substrates in
this repository, and each one gives the model's answer on all 512 inputs
(see [Verification](#verification-top-to-bottom)). The relay board is the
exception: 2-4% of its answers differ, because of its threshold drift.
The tables put the five side by side. The last column says where each
figure comes from: measured, reported by a tool, or worked out from those.

**One decision**, nine inputs and one program:

| Substrate | Time a decision | Power | Energy a decision | Size | Source |
|---|---|---|---:|---|---|
| Software: NumPy on an i7-14700HX | 12.4 ns in a batch of 512; 1.1 µs one at a time in Python | not measured | at most 0.7 µJ | - | timed on that PC; energy bounded by the CPU's 55 W base power |
| FPGA: CMOD A7, `fpga/` | 83.3 ns, one 12 MHz clock (the logic settles in 10.2 ns); 1.77 ms over the UART | about 73 mW, 72 mW of it static | 6.1 nJ | 212 LUTs, 195 registers | Vivado. The power is the `fpga_cyd` build's estimate; the device's static power is the same for any design on it |
| ASIC: the `nz_neuron` macro, AMS 0.35 µm | 20 ns, one 50 MHz clock (Spectre passes 200 MHz typical) | 1.30 mW | 26 pJ | 0.070 mm², 237 cells | Spectre on the extracted layout; Innovus |
| Relays: LTspice | 12.18 ms, input to output | - | - | 19 relays | LTspice |
| Relays: the built board | 35 ms a question, 38 ms with a new program | 0.3 W (one input lit) to 2.9 W (nine lit, K10 in); 1.2-1.4 W on average in the CNN | 43-49 mJ on average in the CNN | 19 relays, 3 pots, 113 parts | time measured; power from the coils' 28.1 mA and the LEDs' 3 mA, for the inputs each question lights |

**One CNN reading**, the 24 x 24 network: 226 programs and about 2,900
questions a digit. The 12 x 12 network's figures are in brackets.

| Substrate | Time a reading | Energy a reading | Source |
|---|---|---:|---|
| Software, question by question (`Net.run`) | 23.5 ms (7.0 ms) | - | timed over 200 MNIST test digits |
| Software, batched (`Net.predict`) | 0.23 ms (0.10 ms) | - | the same 200 digits as one batch |
| ASIC, if it ran the CNN | about 60 µs of neuron time. Loading the 226 programs over I2C at 100 kHz would add about 0.17 s | about 74 nJ in the neuron | worked out: 2,859 questions at 20 ns and 26 pJ |
| Relays | 94 s (39 s; 49-51 s measured over 200 readings driven from the PC) | about 141 J (46 J) | time from the measured 35 and 38 ms a question; energy from the inputs each question lights |

What the comparison shows:

* **Relays against silicon.** A relay decision takes about 1.8 million
  times as long as the ASIC's and about 2 billion times the energy: 49 mJ
  against 26 pJ. Almost none of the relays' energy computes anything. It
  holds coils in, about 0.31 W for each lit input whatever the weights are,
  so the cost follows the inputs, not the arithmetic.
* **An FPGA's energy is mostly static.** The neuron uses 1% of the device,
  and the device's 72 mW of static power is paid whatever it holds. An FPGA
  is efficient only when it is full.
* **The interface sets the pace.** The FPGA answers in 83 ns, but a
  classification takes 1.77 ms because of the UART. The ASIC would compute a
  CNN reading in 60 µs and wait about 3,000 times as long for its programs
  over I2C. The relays need 12.18 ms in LTspice, and the CYD waits 35 ms to
  be sure of them. Only the relays are slow enough that the computation
  itself is the bottleneck.
* **Slow on purpose.** The relays lose on every measure an accelerator is
  judged by, and that is the point: at 35 ms a decision, every weighted sum
  of a CNN can be seen and heard.

The software and ASIC energies are bounds or estimates, not measurements.
The relay board's power is worked out from the coil and LED currents, not
measured at its supply; measuring it is the next step.

---

## The Altium schematic

```bash
python src/altium_export.py        # writes altium/
python src/altium_export.py --run  # ...and runs Altium to build the SchDoc
```

`.SchDoc` is an OLE compound document whose record format Altium has never
published, so it is not a thing to generate from Python. Altium's scripting
engine is the supported route. `altium_export.py` emits a DelphiScript from
the ladder build's component list, and Altium turns it into the document.
Rebuilds are idempotent, because the script clears the sheet first.

The sheet holds 19 relays, 43 parts and 263 pins, in three columns on a
custom 22 × 16.5 inch sheet. Every part carries its designator, comment and
PCB footprint. Where the component list commits to a specific part, it also
carries `Manufacturer` and `Manufacturer Part Number`, which Altium's part
search and ActiveBOM key off. That is 19 Omron, 10 onsemi, 2 Toshiba and 2
Texas Instruments parts. Passives stay generic rather than get invented part
numbers.

**Connectivity is by net label rather than routed wire.** Altium builds its
netlist from net *names*, so a pin carrying a labelled stub is exactly as
connected as one with a wire drawn to it. Auto-routing 263 pins legibly is a
problem worth not having. `Design > Netlist` gives the same nets as
`circuit/relay_ladder_protel.net`.

Net labels have one trap of their own. A label that no other pin shares
connects to nothing, and on the sheet it looks exactly like one that does.
The first version of this schematic left 18 of its 19 relay coils like that,
with the coil drivers and shift registers carrying power pins only. The
Protel writer dropped every one-pin net without a word, so nothing noticed.
It now refuses to write one, and the export checks the list before either
file is generated.

`--run` reads the footprint strings back out of the finished document. A
build that placed the wrong number of relays fails loudly instead of
reporting success over an empty sheet. The committed `relay_ladder.SchDoc`
predates the rewired component list; rebuild it with
`python src/altium_export.py --run`.

### Four traps, all of which fail quietly

Each of these produced a plausible-looking result that was wrong, so they
are worth knowing before writing any Altium script:

| Trap | What it looks like |
|---|---|
| `eCreate_GlobalCopy` clones Altium's **global template**, which carries whatever library part was last placed | Every component owned by `SamacSys.SchLib`, with a JST PH connector's `DesignItemId`, pin count and datasheet, and a `PartCount` overriding the script's. Use `eCreate_Default` |
| Primitives carry an `OwnerPartId`; Altium draws only those matching `CurrentPartID` | Body, pins and designator silently not drawn: a sheet of bare net labels |
| `SheetSizeX/Y` are ignored unless `UseCustomSheet` is set | The sheet stays A4 while the layout spans an A2, so most parts sit off the page |
| A document from `OpenNewDocument` has no filename, so `DoFileSave` does nothing | The schematic is correct, but only in memory. `DoSafeChangeFileName` is not exposed, so the save goes via `WorkspaceManager:SaveObject`, which ignores its `FileName` and writes to `C:\Users\Public\Documents\Altium` |

If scripting is unavailable, `File > Import > Protel Netlist` on
`circuit/relay_ladder_protel.net` gets you components and connectivity
without placement.

`altium/NeuronZero/` is a separate, **hand-drawn** Altium project for the
reprogrammable build: its schematic (`NeuronZero_Schematic.SchDoc`), a PCB
layout (`NeuronZero.PcbDoc`), an ActiveBOM and its BOM exports (Rev A in
`Project Outputs for NeuronZero/`, Rev B as `NeuronZero_BOM_Rev_B.xlsx` at
the repository root). It is edited in Altium by hand; none of the scripts
generate it or write into it.

---

## Recording demos

```bash
python src/record_demo.py               # media/relay_demo.mp4: the ladder "0", free-running, ~14 s
python src/record_demo.py --clock 4 --out media/relay_demo_clocked.mp4   # off a 4 Hz master clock, ~19 s
python src/record_demo.py --scene ring  # just the positive case
python src/record_demo.py --digits --out media/relay_demo_digits.mp4     # 0-9 on MNIST handwriting
python src/record_demo.py --tour        # media/ui_tour.mp4: every tab, the neuron running on the way
python src/record_demo.py --snake       # media/snake_demo.mp4: the neuron deciding a dozen moves
python src/record_demo.py --flappy      # media/flappy_demo.mp4: slow motion, then a full-speed flight
python src/bench_demo.py                # media/relay_bench_demo.mp4: the relay board as the CYD drives it, 1x, ~116 s
```

Both need `ffmpeg` on PATH and Pillow.

The ladder video has three takes:

* a clean "0" that fires;
* a filled-in blob, where the centre relay K5 energises red and its NC
  contact breaks the ladder;
* a sloppy "0" that loses too many border blocks.

Listen for the difference. The weight rank's clatter lands in every take,
but the **final output click only happens on a detection**. Without
`--clock`, the relays free-run at 100x slow motion, each firing as soon as
the one before it settles. With `--clock HZ`, every rank waits for its beat.
The tick is audible on a fixed grid (0.250 s at 4 Hz, thirteen ticks per
classification), and the beat lamp blinks with it.

**No screen capture.** Screen capture fights DPI scaling, capture latency and
A/V drift all at once. A region grab also records whatever is on those
pixels, which on one take meant fourteen seconds of the Windows lock screen.
So the recorder drives the machine on a **virtual clock**. For each output
frame, it applies the events whose timestamps have passed, refreshes, and
asks the window to draw itself via `PrintWindow`. The animation is timed by
the frame counter rather than by how slow the grab was, and nothing sitting
on top of the window lands in the video. The audio track is mixed from the
*same* event timestamps, using the same synthesised WAV cues, so a relay's
click lands on the exact frame its armature closes. It is in sync by
construction. Because no Tk timers run on a virtual clock, the recorder
steps every transient the live app animates by frame instead.

**The relay board as the CYD drives it.** `bench_demo.py` films the
reprogrammable board in real time. It was made before the board was built,
so it is a simulation. It replays the CYD
firmware's own board traffic: every I2C transaction at 100 kHz, each input
relay's line and each wiper changing when its byte lands, and the firmware's
waits, read out of `cyd/src/main.cpp`. It plays this against the relay model
the CMOD A7 runs (`relay_board_model.v`, where a contact follows its coil
only after the LTspice operate or release time), with a ±15% unit-to-unit
spread. The pots carry the emulator's end errors (`pot_errors.py`), and the
replayed CYD calibrates them away at boot exactly as the firmware does: a
probe-for-probe port of `calib.h`, 455 MATCH probes in 6.3 s. After every
new set of wiper codes, it reads MATCH the firmware's way, once K10 has been
still for 3 ms and not before 10 ms. Each contact that moves is a click in
the audio at that sample. The film runs boot and calibration, SCAN on ten
bench drawings, 3x3, FEAT, Snake and Flappy. It
shows the CYD's screen, all nineteen relays, the pots, the node and the
lamp, and a 400 ms logic-analyser trace of the I2C bus, every coil and
contact, and each MATCH read. Every one of the 508 MATCH reads after
calibration gives the model's answer, through pots that would flip
thousands of decisions uncalibrated. So the firmware's waits cover the
relays even with the spread. K10 works hardest, with 165 operations in
116 s, 103 of them during calibration.

---

## Verification, top to bottom

Every level implements the same weights, and every level is checked against
the level above it. None of these numbers are estimates: each is the output
of a command in this repo.

**The ladder neuron:**

| # | Level | What runs it | Coverage | Result |
|---|---|---|---|---|
| 1 | PyTorch neuron | `python main.py --self-test` | all 512 states | 512/512 |
| 2 | Contact ladder (logic) | `python src/relay.py --verify-ladder` | all 512 states | 512/512 vs neuron **and** vs ground truth |
| 3 | Verilog RTL | `iverilog` + `vvp` on `tb_relay_neuron.v` | all 512 states | 512/512 |
| 4 | Wire protocol | `fpga/scripts/protocol_check.py` | 24 frames through simulated UART pins | 24/24 |
| 5 | Real CMOD A7 | `python src/fpga_link.py --sweep` | all 512 states, **booted from QSPI flash** | 512/512, verdict *and* accumulator |
| 6 | Relay netlist (component list) | `python main.py --self-test` | all 512 states, contact by contact, 4 build variants | 512/512 vs neuron; no floating pins; every coil clamped |
| 7 | SPICE relay circuit | `python src/circuit_export.py --simulate` | 8 patterns in LTspice, at 5 V and at 4.75 V with 53 °C coils | 8/8 at both |

**The ASIC** (see [asic/README.md](../asic/README.md)):

| Level | What runs it | Coverage | Result |
|---|---|---|---|
| Programs in the chip's form | `python main.py --self-test`, `python asic/weight_study.py` | 69 programs x 512 inputs | 69/69 exact with 4-bit weights; the testbench vectors current |
| Neuron RTL, gates, layout | Xcelium on `tb_nz_neuron.sv` (with SDF on gates and layout) | 101 programs x 512 frames | PASS, 52,319 checks per run |
| Neuron at transistor level | Spectre on the extracted macro | program load and readback, all 512 frames | 518/518 at 50 MHz |
| Neuron layout vs netlist | PVS LVS | every transistor | MATCH, 3,652 devices |
| Chip RTL, gates, layout | Xcelium on `tb_nz_chip.sv`, an I2C host | 20 programs over I2C, 512 frames on the pins, FRAME/FIRE/NODE over I2C | PASS, 1,622 checks per run |
| Chip layout vs netlist | PVS LVS | every transistor, pads included | MATCH, 24,955 devices |

Level 5 is the one that matters most, and the one easiest to fake. It
compares the board's internal 21-bit accumulator, not just its yes/no, so a
wrong constant baked into the fabric cannot pass it.

**The reprogrammable neuron:** all twenty digit programs (ten digits, each
in both input modes), the three Flappy Bird programs and SCAN's 45
head-to-heads.

| Level | What runs it | Coverage | Result |
|---|---|---|---|
| Pots vs neuron | `python main.py --self-test` | 20 digit programs x 512 inputs | 512/512 each, >= 8 steps from the threshold, dark on a blank frame |
| SCAN's head-to-heads: pots vs neuron | `python main.py --self-test` | 45 programs x 512 inputs | 512/512 each, >= 8 steps from the threshold |
| Feature sensor, Python vs the CYD's C++ | `python src/features.py --check-cpp` | 2,000 MNIST digits + edge cases, 209 stroke drawings | 2,214/2,214: bits, values and redrawn canvases |
| Snake programs and game | `python src/snake.py`, `--check-py` | 18 programs x 512 inputs; 120 seeded games | 8-step margin, wipers 32-224, best move 10,752/10,752; 120/120 games identical |
| Flappy programs: `neuron.h` vs Python vs pots | `python src/flappy.py` | 3 programs x 512 inputs | 512/512 each, >= 8 steps from the threshold, wipers 32-224, a blank frame waits |
| Flappy game: Python twin vs `flappy.h` | `python src/flappy.py --check-py` | 90 seeded games, 661,940 frames, every frame's inputs and height hashed | 90/90 identical |
| FPGA board emulator | Icarus on `fpga_cyd/tb/tb_cyd_neuron.v` | 23 programs x 512 frames over I2C | 11,776/11,776, every wiper read back |
| FPGA emulator with the pots' end errors | the same, `iverilog -P tb_cyd_neuron.POT_ERRORS=1` | 23 programs x 512 frames against `pot_errors.py` | 11,776/11,776: the RTL flips exactly the 772 verdicts the model does, uncalibrated |
| The CYD's calibration (`calib.h`) | `g++ ... cyd/test/calib_test.cpp` | 68 programs x 512 inputs on the emulator's pots, and on 2,000 random in-spec boards; again with +-1 LSB INL | 2,574 wrong uncalibrated -> 0; 0 on all 2,000 boards; with INL, 21 boards with any wrong (at most 9 of 34,816) |
| Analog core | `python src/digipot_export.py --simulate [--inputs features]` | 512 inputs per program in LTspice | 20/20 at 512/512; worst margin 7.45 mV (pixels), 7.89 mV (features) |
| Flappy programs in the analog core | `python src/digipot_export.py --flappy` | 512 inputs per program in LTspice, and 3 frames of play through the whole build | 3/3 at 512/512; worst margin 7.95 mV; 9/9 frames |
| Real CYD and CMOD A7, digit programs (ideal-pot bitstream; the calibration is not yet recorded on the bench) | the CYD's boot log; hold GO for its self-test | 12 wipers per program; 512 frames | 12/12 read back at boot. The digit programs' 512-frame self-test has not been recorded; the same present-and-read path passed on the Flappy programs |
| SCAN on the real CYD and CMOD A7 | drawn digits; hold GO on SCAN | 16 drawn scans, 171 questions (11 head-to-heads); the self-test's 5,363 | 171/171 board = model, 221-268 ms a scan. The self-test has not been recorded |
| Snake on the real CYD and CMOD A7 | a full game | 632 moves | 455/455 questions board = model |
| Flappy on the real CYD and CMOD A7 | hold START on FLAPPY; a full game | 512 frames per program; one game | 512/512 for all three; 7,529/7,529 frames, 250 pipes |
| The CYD firmware's timing and calibration against the relay model | `python src/bench_demo.py` | 455 calibration probes, then 508 MATCH reads, through the emulator's pot errors, ±15% relay spread | 508/508 |
| The demo screens' logic | `g++ ... cyd/test/demos_test.cpp` | LIFE, CONV, XOR, TTT, FOUR and MAZE on every input; LEARN on 50 seeds; FOUR on 400 games, MAZE on 200 mazes | Life is Conway's on all 512 inputs; XOR 4/4 with two layers, 3/4 with one; TTT takes every win, else every block, over 5,920 positions; FOUR the same over 2,297, and 400/400 games against random play; MAZE 200/200 solved on the shortest path; TOP, LEFT and MID learned 50/50, ODD never; every answer keeps its margin |

**On the relay board itself**, the digipot build, through the CYD:

| Level | What runs it | Coverage | Result |
|---|---|---|---|
| The board's devices | `pio run -e i2cscan`, `-e relaytest` | every I2C address; each input relay in turn | MCP23017 at 0x20, the three MCP4461s at 0x2C-0x2E |
| The pots, measured | `pio run -e pottest`, a multimeter | every channel swept | +1.3 LSB at zero scale, -1.1 LSB at full scale |
| Calibration through MATCH | the CYD at boot | all twelve channels | 440 MATCH reads, every channel measured; weights span -112 to +112 steps, as designed |
| Flappy SAFE, 512-frame self-test | hold START on FLAPPY | 512 frames | 472/512: all 40 misses a flap read as a wait, 8 or 24 steps over the threshold |
| The host link | `python cnn/board.py --check` | 60 random programs, known answers | 58/60 |
| The relay CNN, 12 x 12 | `python cnn/board.py` | ten MNIST test digits, 11,009 questions | 8 of 10 read right; 443 answers (4.0%) off the model |
| The relay CNN, a hundred digits (3 Nov) | `python cnn/board.py --digits 100`, then with `--drift` | the same 100 MNIST test digits, 107,020 and 106,251 questions | 93 of 100 both ways (86-97%, 95% interval); 2.7% of answers off the model, 1.8% with the drift corrected |
| The threshold drift | `cnn/sim.py fit`, and binary-searched flip points | all 11,009 answers (1 Nov); 300 random programs (3 Nov) | +8.5 steps per lit input, spread 11-14 steps, on 1 Nov; +2.6, spread 2-7, on 3 Nov; the simulated board gives 4.3% off the model against the board's 4.0% |
| The CYD's own CNNs, `cnn.h` = `net.py` | `python cnn/cyd_check.py` | 100 MNIST digits and 208 random drawings, for each of its five networks | the same digit and the same number of questions on every one; the same grid from every drawing |
| Every screen streamed to the page | the new firmware, walked through its screens by its serial keys | 104 s: 13 screen changes, 699 questions, 64 Snake moves, 193 Flappy frames, 8 Life generations | every screen reported; Snake 64/64 board = model, Life 228/228, XOR 4/4; FREEZE held Snake for 3 s with no move; the page replayed the session tab for tab |
| Repeatability, the same digits | `cnn/repeat.py digits`, `compare` | 20 digits x 5 readings; the same 100 digits in two sessions | every digit read the same all 5 times, 99.70% of 22,218 repeated answers the same; between sessions 93-96 of 100 digits and 99.21-99.32% of ~98,500 answers the same |
| Repeatability, one question | `cnn/repeat.py questions [--settle MS] [--slow MS]` | 300 questions x 10, at 24, 48 and 96 ms settling, and 24 ms with a no read again at 96 | answered the same all 10 times: 76.3%, 85.7%, 93.7%, 83.3%; clear-cut answers wrong: 7.7%, 3.3%, 1.3%, 0.4% (73 ms a question); 6 false yeses far below the threshold on 4 Nov, at most 1 on 3 Nov |
| The relay CNN with the second look (4 Nov) | `python cnn/board.py --digits 100`, stopped at 36, with `--drift` and without | the first 36 of the same 100 digits, about 38,000 questions each | 33 of 36 both ways, as the model; noes far above the threshold 0.02% and 0.00% of answers (0.1-0.7% on 3 Nov); 2.0% and 1.8% off the model, at the network's margin; about 70 s a digit |
| The drift, measured by the CYD (`drift.h`) | `cyd/test/drift_test.cpp`; the CYD at boot | model boards; the real board | within 2 steps on model boards, with 2% of answers shorted; on the board 410 questions in 6 s, 1.45 steps per lit input (4 Nov, with the second look: 408 in 7.6 s, 1.81) |
| The park and ALL STOP | the serial session above, ending in `s` | the board after Snake, Flappy, Life, LEARN, XOR and TTT, and ALL STOP | parked after each run and on ALL STOP ("ALL STOP: the board is parked") |

**The CNN and the web page:**

| Level | What runs it | Coverage | Result |
|---|---|---|---|
| Integer network = trained network | `python cnn/train.py` | all 10,000 MNIST test digits; every program against the pots, the calibration and the margin | the same digit on every one |
| TypeScript = Python | `npm run check` in `web/` | 1,500 MNIST readings (five networks); 69 test drawings at three grid sizes | identical: the same digit, the same questions, the same board time |
| The CYD's screens in TypeScript | `npm run check:modes` in `web/`; the feature sensor against `features.py` | each mode played by the model; 378 drawings | Flappy SAFE 199/200 games to 250 pipes, Snake 62 of 64 cells, Life = Conway on 512/512, XOR 4/4, TOP LEFT MID learned and ODD not; the sensor's bits and values on 378/378 |
| The page's serial link | a fake CYD in headless Chromium | connect, cancel, a busy port, no board, a silent CYD, one stuck until reset, unplug and reconnect, All stop | as expected in every case |

### Timing, input to output

| Level | Input → output | Notes |
|---|---|---|
| PyTorch neuron | — | no time; it is arithmetic |
| Verilog core | **83.33 ns** | one clock at 12 MHz. The combinational path settles in **10.19 ns** (73.144 ns slack against an 83.333 ns period), so the logic could run at ~98 MHz. The clock is the only thing slowing it down |
| Real board, end to end | **1.77 ms** | dominated entirely by the UART round trip; the classification itself is invisible inside it |
| SPICE relay circuit | **12.11 ms** | electrical settling of the real coils, at the datasheet's maximum operate time |
| SPICE reprogrammable board | **12.18 ms** | the same three relay ranks, deciding through the comparator instead of the ladder |
| Relay twin, G6S-2 | **15.90 ms** | adds contact bounce and unit spread (see below) |
| Relay board, through the CYD | **35 ms** | a question that changes only the inputs; 38 ms with a new program, 13 ms with only a new program. Measured over 213,271 questions of the hundred-digit runs |

The relay stack is three ranks in series, and each has to close before the
next sees any current:

```
host drives      0.00 ms
input relays     4.09 ms   nine coils reach must-operate
weight relays    8.09 ms   contacts pass 5 V to the ladder
output relay    12.11 ms   lamp lights
```

Swap the relay family and the whole machine rescales; the figures for each
family are in [the timing table](#the-animation-and-how-fast-this-really-is).

**The twin and SPICE measure different things.** Both run three ranks at the
datasheet's 4 ms maximum operate time. SPICE models each coil's electrical
ramp, including the sink driver's resistance, but its `SW` contacts never
bounce and every unit is identical. The twin adds 1 ms of bounce per rank and
±15% unit spread. That accounts for the 3.8 ms between 12.11 and 15.90.
Build to the twin's figure, and to the corners in
[Timing, margin, and a trap](#timing-margin-and-a-trap).

---

## Related work

NeuronZero sits where three old lines of work meet: the threshold neuron,
computing with relays, and hardware built for neural networks. What it
borrows from each, and where it differs:

**The threshold neuron and its limits.** The neuron here is McCulloch and
Pitts' threshold unit [1], trained as Rosenblatt's perceptron [2]. LEARN runs
the perceptron rule itself on the relays. Minsky and Papert showed that one
such unit cannot compute parity or XOR [3], and the board shows it twice:
LEARN never learns ODD, and XOR needs the neuron run three times as two
layers. Flappy's HIT TOP input, which ought to veto a flap but can only add,
is the same limit met in a control loop.

**Physical neurons with adjustable weights.** The digipot board's closest
ancestors are the first neural machines. The Mark I Perceptron held its
weights on potentiometers that motors turned during learning [2], and
Widrow and Hoff's ADALINE summed currents through adjustable resistances
against a threshold [4]. Analog in-memory computing does the same today,
with Kirchhoff's law summing currents through programmable conductances
[5, 6]. It also shares this board's main problem: a non-ideal circuit makes
the sum depend on more than the weights. Here that is the threshold drift
with the number of lit inputs. NeuronZero measures it, models it, and
corrects or trains around it, as in-memory work does for its own
non-idealities [5].

**Computing with relays.** Shannon showed that relay contact networks
compute Boolean functions [7], which is what the ladder build is: the "0"
detector as a contact network. The Zuse Z3 [8] and the Harvard Mark I [9]
were relay and electromechanical computers sequenced by a clock, the
arrangement of the app's clocked mode. Those machines computed with relays
because nothing faster existed. NeuronZero uses them because they are slow,
loud and visible.

**Neural networks with few bits.** The CNN's 0/1 activations and -7..+7
integer weights follow binarized and low-precision networks [10-12]. Its
batch norm [13] is folded into an integer bias, as integer-only inference
does [14]. Limiting every neuron to nine inputs, chosen by pruning the
smallest weights [15], echoes LogicNets [16], which limits each neuron's
fan-in so that it fits one FPGA lookup table. Here the limit is the nine
input relays. The data is MNIST, with LeNet as the reference CNN [17].

**Hardware for neural networks.** Accelerators are built around the cost of
moving data and the energy of each operation [18, 19]. They spread a network
across many processing elements to reuse each weight as often as possible,
as Eyeriss [20] and the TPU [21] do. NeuronZero goes the other way: one
processing element, reprogrammed for every pass, so the whole CNN is spread
over time instead of over hardware. Within a pass the weights stay on the
pots while the window moves, which is the same weight reuse in its simplest
form. The comparison in
[One neuron on five substrates](#one-neuron-on-five-substrates) measures the
cost of that choice on each substrate.

**Training the game programs.** Flappy's programs are trained with DAgger
[22]: the neuron flies, a teacher labels the states it actually reaches, and
it is retrained on everything so far. LIFE runs Conway's Game of Life [23].

### References

1. W. S. McCulloch and W. Pitts, "A logical calculus of the ideas immanent in nervous activity," *Bulletin of Mathematical Biophysics*, vol. 5, pp. 115-133, 1943.
2. F. Rosenblatt, "The perceptron: a probabilistic model for information storage and organization in the brain," *Psychological Review*, vol. 65, no. 6, pp. 386-408, 1958. The Mark I Perceptron is described in F. Rosenblatt, *Principles of Neurodynamics*, Spartan Books, 1962.
3. M. Minsky and S. Papert, *Perceptrons: An Introduction to Computational Geometry*, MIT Press, 1969.
4. B. Widrow and M. E. Hoff, "Adaptive switching circuits," *IRE WESCON Convention Record*, part 4, pp. 96-104, 1960.
5. A. Sebastian, M. Le Gallo, R. Khaddam-Aljameh and E. Eleftheriou, "Memory devices and applications for in-memory computing," *Nature Nanotechnology*, vol. 15, pp. 529-544, 2020.
6. C. Mead, "Neuromorphic electronic systems," *Proceedings of the IEEE*, vol. 78, no. 10, pp. 1629-1636, 1990.
7. C. E. Shannon, "A symbolic analysis of relay and switching circuits," *Transactions of the AIEE*, vol. 57, no. 12, pp. 713-723, 1938.
8. R. Rojas, "Konrad Zuse's legacy: the architecture of the Z1 and Z3," *IEEE Annals of the History of Computing*, vol. 19, no. 2, pp. 5-16, 1997.
9. H. H. Aiken and G. M. Hopper, "The Automatic Sequence Controlled Calculator," *Electrical Engineering*, vol. 65, 1946.
10. M. Courbariaux, Y. Bengio and J.-P. David, "BinaryConnect: training deep neural networks with binary weights during propagations," *NeurIPS*, 2015.
11. I. Hubara, M. Courbariaux, D. Soudry, R. El-Yaniv and Y. Bengio, "Binarized neural networks," *NeurIPS*, 2016.
12. M. Rastegari, V. Ordonez, J. Redmon and A. Farhadi, "XNOR-Net: ImageNet classification using binary convolutional neural networks," *ECCV*, 2016.
13. S. Ioffe and C. Szegedy, "Batch normalization: accelerating deep network training by reducing internal covariate shift," *ICML*, 2015.
14. B. Jacob et al., "Quantization and training of neural networks for efficient integer-arithmetic-only inference," *CVPR*, 2018.
15. S. Han, J. Pool, J. Tran and W. J. Dally, "Learning both weights and connections for efficient neural networks," *NeurIPS*, 2015.
16. Y. Umuroglu, Y. Akhauri, N. J. Fraser and M. Blott, "LogicNets: co-designed neural networks and circuits for extreme-throughput applications," *FPL*, 2020.
17. Y. LeCun, L. Bottou, Y. Bengio and P. Haffner, "Gradient-based learning applied to document recognition," *Proceedings of the IEEE*, vol. 86, no. 11, pp. 2278-2324, 1998.
18. M. Horowitz, "Computing's energy problem (and what we can do about it)," *ISSCC*, pp. 10-14, 2014.
19. V. Sze, Y.-H. Chen, T.-J. Yang and J. S. Emer, "Efficient processing of deep neural networks: a tutorial and survey," *Proceedings of the IEEE*, vol. 105, no. 12, pp. 2295-2329, 2017.
20. Y.-H. Chen, T. Krishna, J. S. Emer and V. Sze, "Eyeriss: an energy-efficient reconfigurable accelerator for deep convolutional neural networks," *IEEE Journal of Solid-State Circuits*, vol. 52, no. 1, pp. 127-138, 2017.
21. N. P. Jouppi et al., "In-datacenter performance analysis of a tensor processing unit," *ISCA*, 2017.
22. S. Ross, G. J. Gordon and J. A. Bagnell, "A reduction of imitation learning and structured prediction to no-regret online learning," *AISTATS*, 2011.
23. M. Gardner, "Mathematical games: the fantastic combinations of John Conway's new solitaire game 'life'," *Scientific American*, vol. 223, no. 4, pp. 120-123, 1970.

---

## Code structure

```
main.py        the app and the headless modes: python main.py, --demo, --self-test
src/           every other Python module; run them as python src/<module>.py
models/        the trained neuron and every shipped program (tracked)
docs/          the write-ups below, and the app's screenshots (docs/ui/)
media/         the demo videos
circuit/       the relay builds: netlists, LTspice, BOMs, the build schematic
cyd/           the CYD firmware (PlatformIO)
cnn/           the relay CNN: training, the board model, the link to the relays, a viewer, the CYD's networks
web/           every CYD screen in the browser (Next.js, Three.js), with Web Serial to the CYD
fpga/          the neuron's RTL for the CMOD A7 (generated)
fpga_cyd/      the CMOD A7 relay-board emulator
altium/        the Altium schematics, and the hand-drawn NeuronZero schematic and PCB
asic/          the CMOS chip
```

The modules in `src/` import one another by name, so run them from the
repository root as `python src/<module>.py`; `main.py` puts `src/` on the
path itself.

**The neuron and its programs** (in `src/`):

| File | Responsibility |
|---|---|
| `model.py` | Dataset, `RelayNeuron`, training, `ForwardTrace`, fixed-point quantisation, Verilog + testbench generation. No UI. |
| `digits.py` | The reprogrammable neuron: MNIST as 3x3 pixels or as the nine features, one detector per digit, digipot codes with a guaranteed margin, the resolution-vs-linearity report, SCAN's head-to-head programs and SCAN's accuracy. No UI. |
| `features.py` | The feature sensor: the strokes redrawn at MNIST's size, crop to the ink, a 16x16 grid, nine integer measurements. The twin of `cyd/include/features.h`, and the check that the two agree. |
| `feature_study.py` | Scores every candidate way of filling the nine inputs through the same training and quantisation, and picks the nine features. |
| `snake.py` | Compiles the CYD's `snake.h` on the PC: checks every move-comparison program's margin and choice, and plays seeded games per profile. Also `snake.h` in Python, move for move, for the app's Snake tab, and the check that the two agree. |
| `flappy.py` | Compiles the CYD's `flappy.h` on the PC and trains its programs: DAgger on a teacher, quantisation scored in closed-loop play, the checks on every program, the feature study. Also `flappy.h` in Python, frame for frame, for the app's Flappy tab, and the check that the two agree. |

**The app** (`main.py`, the rest in `src/`):

| File | Responsibility |
|---|---|
| `main.py` | CLI entry point and the headless modes. |
| `ui.py` | The window: the storyboard, seven tabs, Museum Mode, and the only place that owns the animation clock. |
| `relay.py` | Digital twin of the hardware: input rank, weight rank, the contact ladder's verdict and the output relay; the ladder's logic model and the neuron's integer form; compiles a trace into a timed `PropagationPlan`; synthesises the relay sounds. No Tkinter. |
| `visualizer.py` | Passive Tkinter render widgets: drawing canvas, 3x3 and feature readouts, relay board, stage-by-stage arithmetic, block diagram, weight heatmap, loss curve, dataset browser. Owns no timing, and draws with the Tk canvas only. |
| `dashboard.py` | The overview's widgets: the pipeline bar with its checks, the neuron graph and its signal particles, the parameter and classification panels, and the Verification tab's 512-input map, histogram and checks. Passive too: the particles move on whatever clock they are given. |
| `snake_view.py` | The Snake tab: the board, the move's facts and knockout, and the questions played through a relay network and the neuron graph. |
| `flappy_view.py` | The Flappy tab: the field, the frame's facts and answer, and every change of facts played through a relay network and the neuron graph. |
| `record_demo.py` | Records the app to MP4 on a virtual clock, with a rendered audio track: the ladder's takes, the digit programs, a tour of every tab, the snake, the bird. |
| `bench_demo.py` | Films the relay board in real time as the CYD firmware drives it: the firmware's I2C traffic and waits against the emulator's relay model, with every click. |

**Hardware generators and host side** (the `.py` files in `src/`):

| File | Responsibility |
|---|---|
| `circuit_export.py` | The ladder build's component list, the checks on it (wiring, flyback, 512-state logic), and the SPICE netlist, LTspice schematic, Protel netlist and BOM generated from it. |
| `digipot_export.py` | The reprogrammable build: component list, LTspice netlist and schematic generated from it (and checked against each other), and the per-digit DC and transient simulation, and the same for the Flappy Bird programs. |
| `digipot_schematic.py` | The reprogrammable build drawn for building: seven schematic sheets with datasheet pin numbers, netted from the drawing and checked pin for pin against the component list. |
| `ltspice_screens.py` | Regenerates the LTspice screenshots: opens its own LTspice processes, captures them, captions the waveforms from each run's log. Windows only. |
| `altium_export.py` | Altium schematic, as a DelphiScript Altium runs. `.SchDoc` is a closed binary, so scripting is the supported route. |
| `fpga_export.py` | Generates the neuron's VivadoForge project: top level, UART, XDC, `config.tcl`, testbenches. |
| `fpga_link.py` | The PC end of the FPGA's UART: protocol codec plus COM-port and D2XX transports. |
| `host_export.py` | Writes the programs where the host side needs them: the CYD's `programs.h` (with SCAN's head-to-heads) and `feature_table.h`, the FPGA demo ROM and the testbench's golden vectors, which carry the Flappy Bird programs too. |
| `fpga/` | The neuron's RTL, UART top level, constraints, scripts and testbenches (generated by `fpga_export.py`). |
| `fpga_cyd/` | The CMOD A7 relay-board emulator: I2C target, MCP23017 and MCP4461 models, relay timing, node and comparator, testbench, constraints and Vivado scripts. |
| `asic/` | The CMOS chip: the program sizing study, the neuron and chip RTL with their testbenches, the Genus/Innovus/Virtuoso/PVS/Quantus/Spectre scripts, their reports, the GDS, the dummy fill, and `sync.sh` to the Cadence server. |
| `cyd/` | The CYD firmware (PlatformIO): drawing, the relay CNN run by the CYD itself with its layer-by-layer viewer (`cnn.h`, `cnn_net.h`), SCAN (the ten digit programs in turn, then head-to-heads), digit selection, the 3x3/feature mode switch, Snake (`snake.h`), Flappy Bird (`flappy.h`, `flappy_programs.h`), LIFE, CONV, LEARN, XOR, TTT, FOUR and MAZE (`life.h`, `conv.h`, `learn.h`, `xornet.h`, `tictactoe.h`, `four.h`, `maze.h`), FREEZE, the park and ALL STOP, the host link to the PC and the lines the web page follows, I2C to the board, MATCH readback, the 512-frame self-tests, and the bench-test builds (`i2cscan`, `relaytest`, `pottest`). |
| `cnn/` | The relay CNN: MNIST as the CYD's ink grids (`data.py`), training and the export to integer programs (`train.py`), the network as the board runs it (`net.py`), the relays through the host link (`board.py`), the measured board (`sim.py`, `board_model.json`), a Tk viewer, the export for the web page (`web_export.py`), and the export to the CYD's firmware with its check (`cyd_export.py`, `cyd_check.py`). |
| `web/` | Every CYD screen in a Next.js page, a tab each, in Three.js: the relay CNN (checked question for question against `net.py`) and the CYD's headers in TypeScript; answered by the model or a simulated board, or following the CYD on the relays over Web Serial. |

**Write-ups:** [cnn/README.md](../cnn/README.md) (the relay CNN, and the
board's threshold drift), [web/README.md](../web/README.md) (the web viewer),
[simulation_report.md](simulation_report.md) (the
reprogrammable circuit, and building it on protoboard),
[feature_extraction.md](feature_extraction.md) (the feature study),
[hardware_mapping.md](hardware_mapping.md) (wiring the CYD, the FPGA and the
relay board), [pytorch_to_fpga.md](pytorch_to_fpga.md) (the neuron from
PyTorch to RTL), [fpga/README.md](../fpga/README.md),
[fpga_cyd/README.md](../fpga_cyd/README.md) (the relay-board emulator),
[altium/README.md](../altium/README.md),
[asic/README.md](../asic/README.md) (the CMOS chip), and
[docs/asic_workflow.md](asic_workflow.md) (the ASIC flow, to reuse on
another design).

The layering is deliberate. `relay.py` produces a plan that is just data, so
the same plan could drive an FPGA testbench stimulus file or a GPIO driver
clacking real relays. That is the point of building the twin first.

**Generated files.** Some are tracked, so a fresh clone runs without
training or a download:

* `models/relay_neuron.pt`: the trained weights;
* `models/digit_neurons.json` and `models/digit_neurons_features.json`: the
  ten detectors per input mode, and their MNIST pattern counts;
* `models/digit_pairs_features.json`: SCAN's head-to-heads, from
  `src/digits.py --train-pairs`;
* `models/flappy_programs.json` with `cyd/include/flappy_programs.h`: from
  `src/flappy.py --train`;
* `cnn/models/*.json`: the trained CNNs, from `cnn/train.py`, and
  `cnn/board_model.json`, the relay board's measured drift;
* `cyd/include/cnn_net.h`: the CYD's networks and drift table, from
  `cnn/cyd_export.py`;
* `web/public/`: the networks, MNIST samples and board model for the page,
  from `cnn/web_export.py`, and `board_model_2026-11-03.json`, the drift as
  measured on 3 November;
* `web/lib/cyd/tables.ts`: the CYD's programs and feature specs for the
  page, from `npm run cyd-tables`.

Others are generated at runtime and ignored by git: `sounds/*.wav`, and
`data/` (the MNIST download and the cached grids).

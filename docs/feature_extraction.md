# Better Inputs for the Same Nine Relays

The reprogrammable neuron misses about one digit in six. Its own report says
why: of the 17.3 points the ten detectors lose on average, 14.8 are lost
because nine 3x3 pixels cannot tell the digits apart, and only 2.5 because a
single neuron draws a straight line. More relays, pots or analog stages would
attack the smaller loss. This study attacks the larger one without touching
the hardware: it changes what the ESP32 hands the relays.

**Result.** Nine measured features in place of nine pixels raise the mean
balanced accuracy from **82.7% to 90.7%** and the worst digit from **69.5% to
86.2%**, on the same relays, pots, summing node, comparator and FPGA. Every
trained number is still a wiper code. The CYD and the Python app switch
between the two input modes, so the effect can be shown on the bench.

| | 3x3 pixels | nine features |
|---|---:|---:|
| Mean balanced accuracy, 10 detectors | 82.7% | **90.7%** |
| Worst detector | 69.5% ("5") | **86.2%** ("2") |
| Hit rate on the target digit, mean | 80.4% | **89.5%** |
| False alarms on the other nine, mean | 15.0% | **8.1%** |
| "5" vs "8": best any classifier can do on the nine bits | 65.4% | **96.2%** |
| "2" vs "3" | 75.7% | **87.1%** |
| "4" vs "9" | 77.9% | **91.2%** |
| Pot programs agreeing with the neuron over all 512 inputs | 10/10 | 10/10 |
| Worst comparator margin | 8 steps | 8 steps |

All figures are on the MNIST test split (10,000 digits). The test split was
used only to score; everything was chosen on the 60,000 training digits.

---

## 1. The constraint: nine bits

The input relays are contacts, so the board computes

```
z = w1 x1 + ... + w9 x9 + b,   x in {0, 1}^9,   lamp = (z > 0)
```

Whatever the ESP32 computes, it can only hand the board nine bits. Any
candidate is therefore a function *drawing -> {0,1}^9*, and a continuous
feature has to be cut at a threshold. More resolution cannot arrive as more
inputs; it has to arrive as better-chosen bits.

That constraint also makes the comparison fair and cheap. Nine bits have 512
possible values, so every candidate collapses MNIST into the same 512 x 10
table of counts that the pixel library was trained on. Every candidate then
goes through the repo's own pipeline unchanged: `train_digit` (balanced
cross-entropy, bias held negative so a blank canvas stays dark), then
`program` (4-bit weights on a 16-step grid, bias half a grid off, so no input
comes within 8 steps of the threshold). Each is scored as the pots realise it.
The **9-bit limit** column is the best *any* function of those nine bits
could score. The limit measures information, and the gap between the neuron
and its limit measures linearity.

`python src/feature_study.py --per-digit` reproduces every number below.

---

## 2. The candidates, measured

| | Nine inputs | Mean | Worst | 9-bit limit |
|---|---|---:|---:|---:|
| A0 | 3x3 pixels at 0.12, as shipped | 82.7% | 69.5% | 85.2% |
| A1 | the same nine cells, each with its own threshold | 84.3% | 70.0% | 87.5% |
| B | density features: top, bottom, left, right, centre, diagonal, anti-diagonal, upper half, lower half | 79.5% | 64.0% | 84.8% |
| C | region pooling: nine regions picked from 42 on a 16x16 grid | 87.1% | 81.7% | 90.3% |
| **D** | **structure and regions: loops, open sides, crossings, centroid, densities** | **90.7%** | **86.2%** | **92.6%** |
| E' | nine PCA hyperplanes, cut at the median (unsupervised) | 82.6% | 73.7% | 88.1% |
| E | nine hyperplanes trained with the ten detectors (a hidden layer) | 95.2% | 92.8% | 95.7% |
| F | a different nine features for each digit | 94.6% | 91.5% | 95.1% |
| ref | one neuron on all 256 grey cells, no 9-bit limit | 95.5% | 88.9% | - |

Per digit, 0 to 9:

| | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A0 | 92.9 | 93.9 | 79.4 | 80.4 | 86.0 | 69.5 | 87.6 | 86.1 | 69.6 | 81.7 |
| A1 | 93.1 | 91.2 | 78.1 | 79.8 | 88.3 | 70.0 | 90.4 | 87.7 | 78.0 | 86.1 |
| B | 84.3 | 64.0 | 77.2 | 73.0 | 89.2 | 67.7 | 89.6 | 86.3 | 78.2 | 85.3 |
| C | 91.3 | 83.3 | 85.8 | 86.0 | 89.9 | 81.7 | 92.9 | 89.5 | 83.5 | 87.0 |
| **D** | **94.8** | **94.4** | **86.2** | **87.8** | **86.8** | **89.6** | **95.8** | **88.4** | **92.4** | **90.9** |
| E' | 80.7 | 93.0 | 80.0 | 85.4 | 87.4 | 73.7 | 87.1 | 83.4 | 75.5 | 80.3 |
| E | 97.2 | 97.2 | 94.6 | 94.8 | 95.5 | 93.0 | 97.5 | 95.0 | 92.8 | 94.8 |
| F | 98.1 | 98.7 | 91.5 | 92.2 | 93.7 | 92.2 | 96.6 | 96.0 | 93.4 | 94.0 |
| ref | 98.0 | 98.3 | 94.9 | 95.8 | 97.3 | 92.9 | 97.8 | 97.1 | 88.9 | 94.1 |

C, D and F were chosen by forward selection. Each starts from nothing and nine
times adds whichever candidate most raises the mean training score of the ten
detectors (for F, one detector's). The search uses a fast stand-in score, a
weighted logistic fit on the count table, and every reported number is the
real pipeline.

### A. The pixels, and their thresholds

*Math.* Block mean of each third of the drawing area, cut at a coverage of
0.12: `x_i = [mean(ink in cell i) >= t_i]`. A1 lets each `t_i` differ, chosen
by coordinate ascent.

*ESP32.* 7,200 byte popcounts over the 240x240 canvas: well under a
millisecond (estimated, not measured). No extra memory; A1 adds nine
constants.

*Accuracy.* A1 gains 1.6 points for free. It is still a picture of the
drawing, so it keeps the 3x3 story, but it cannot fix the pairs that land on
the same nine pixels.

### B. The density features from the brief

*Math.* Nine overlapping 1-D projections of the ink, each cut at its median.

*Accuracy.* **Worse than the pixels** (79.5%). Top density and upper-half
density measure nearly the same thing: cut at their medians, the two bits
agree on 82% of test digits, and bottom and lower half on 87%. So several
bits are spent twice, while the corners and the middle row and column are
not measured at all. The worst detector is the "1" at 64%.

### C. Region pooling

*Math.* Crop to the ink, resample to a 16x16 grid, then choose nine
rectangles (from 42: halves, quarters, 2x2, 3x3 and 4x4 cells, the centre)
and a density threshold for each.

*ESP32.* The same grid stage as D (below), which is most of D's 2.8 ms,
then nine rectangle sums (estimated, not measured).

*Accuracy.* +4.4 points over the pixels. This is **resolution alone**:
cropping to the ink makes a digit drawn anywhere at any size land on the
same grid, and the regions are placed where digits differ rather than on
fixed thirds.

### D. Structure and regions (shipped)

*Math.* The same 16x16 grid, with measurements that pooling cannot make
because they are not sums of ink:

* **holes**: paper cut off from the grid's edge by the stroke, found by a
  flood fill (4-connected paper, so a loop closed only at a diagonal still
  counts), and which half of the grid the holes sit in;
* **open sides**: how far in from the left or right edge the ink starts,
  summed over a band of rows;
* **crossings**: how many strokes a line through the grid meets;
* **centroid**: where the ink's weight sits;
* the densities of C.

These are nonlinear in the pixels. A single neuron cannot compute "does
this stroke close a loop" from any number of pixels, but it can weigh a bit
that says so. That is why D beats C by 3.6 points, and why only 1.9 points
are lost to linearity (limit 92.6% vs neuron 90.7%).

*ESP32.* Measured: **2.83 ms** for a drawn ring on the CYD (ESP32 at 240
MHz), and 22.0 ms with the redraw step in front of it, against the 70 ms
the board takes per frame (30 ms blank, 40 ms to settle). See section 5.

*Memory.* 1.1 kB of RAM for the result the screen draws from, filled in
place, and under 1 kB of stack while it runs (the flood fill's two 256-cell
maps and 256-entry stack). The redraw step (section 5) adds a 7.2 kB sensor
canvas and a 12 kB stroke buffer, both static. The feature table is nine
12-byte entries.

### E' and E. Hyperplanes

*Math.* `x_k = [v_k . g + c_k >= 0]` for nine directions `v_k` on the 256
grey cells `g`. E' takes the `v_k` from PCA. E trains them jointly with the
ten detectors' weights through a straight-through step (hard threshold
forward, sigmoid gradient backward).

*ESP32.* The grid stage plus 2,304 multiply-adds, which is tens of
microseconds (estimated). The weights are 2.3 kB as int8.

*Accuracy.* E' is no better than the pixels (82.6%): directions of largest
variance are not directions that separate digits. E is the best nine-bit
input found (95.2%), level with a single neuron that reads all 256 grey
cells (95.5%).

### F. Nine features per digit

The same bank, but each detector picks its own nine. 94.6%, below E. Each
program would then carry its own sensor, so reprogramming the board would no
longer be only twelve registers.

---

## 3. Resolution, then feature extraction

The two modes on the CYD differ in two ways at once, and the study separates
them:

| Step | Mean | Gain | What changed |
|---|---:|---:|---|
| 3x3 pixels at 0.12 (A0) | 82.7% | | |
| tune the nine thresholds (A1) | 84.3% | +1.6 | where each pixel is cut |
| crop to the ink, 16x16, pick nine regions (C) | 87.1% | +2.8 | **resolution**: the grid follows the digit, the regions are placed where digits differ |
| add loops, open sides, crossings, centroid (D) | 90.7% | +3.6 | **feature extraction**: measurements that are not sums of ink |

The worst digit shows the same story more sharply: 69.5% -> 70.0% -> 81.7%
-> 86.2%.

---

## 4. Which one, and why

E scores 4.5 points higher than D. It is not the recommendation, because of
what it would do to the project's central claim: *a trained neuron compiled
into relay hardware, analog circuitry, FPGA logic and software, all remaining
functionally equivalent.*

E's nine hyperplanes are nine more trained neurons. They were trained on the
same labels as the detectors, and they live only on the ESP32. The relay
board would hold the output unit of a two-layer network, one trained neuron
of ten, and the hidden layer would have no relay, analog, FPGA or LTspice
counterpart. Its bits would also have no names: "hyperplane 4 fired" explains
nothing on an exhibit. F has the same problem per digit.

D keeps the claim intact. It passes four tests:

1. **No trained weights in the sensor.** Each bit is a fixed measurement and
   a threshold, as the 0.12 of the pixels was. The selection chose which
   measurements to make; every weight is still on the pots.
2. **One sensor for all ten programs.** Reprogramming the board is still
   twelve wiper registers.
3. **Every bit has a name.** A lit bit reads as "a closed loop in the top
   half", and the screens show it.
4. **Integer-exact.** The Python twin and the ESP32 compute the same
   integers, so the twin predicts the board bit for bit, and the board's
   512-input verification covers everything downstream of the sensor.

---

## 5. The shipped sensor

`features.py` (Python) and `cyd/include/features.h` (C++) implement the same
four steps in integers.

0. **Redraw.** A finger's drawing arrives as the touch points of its
   strokes. They are scaled so the longer side of their bounding box spans
   211 px, centred on a 240 x 240 canvas, and redrawn there with a round
   brush of radius 14: a stamp at each stroke's first point, then one every
   third pixel along each segment. 240 px is the size MNIST is drawn at for
   training, and a 29 px stroke is MNIST's median stroke width at that size
   (the ratio of ink area to outline, 30.3 px for MNIST against 31.1 px for
   this brush). So a digit drawn small, or large, or with the app's soft
   brush, reaches the grid with the stroke width the thresholds were chosen
   on. Without this step the CYD stamped a fixed 29 px brush at the size the
   digit was drawn: a "0" drawn at 40% size closed its loops up, and both
   loop bits went out.
1. **Crop.** Take the ink's bounding box and grow it to a centred square
   whose side is a multiple of 16, so every cell covers exactly `k x k`
   pixels (`k` is 15 for a digit that fills the CYD). When the slack is odd,
   the spare pixel goes below and to the right.
2. **Grid.** Count the ink pixels in each of 16 x 16 cells. A cell is
   *ink* when `10 x count >= 3 x k^2`, that is 30% covered.
3. **Measure** the nine features and compare each integer with its integer
   threshold. A blank canvas gives nine zeros, and every bias is negative, so
   the lamp stays dark.

| Input | Name | Measures | Lit when | Lit on most test images of | Rarely lit on |
|---|---|---|---|---|---|
| F0 / KI1 | `base` | ink density, bottom quarter | >= 22.0% | 0 2 3 5 6 8 | 1 4 7 9 |
| F1 / KI2 | `topO` | enclosed paper, top half | >= 1 cell | 0 8 9 | the rest |
| F2 / KI3 | `opR` | depth from the right, rows 4-7 | >= 5.75 cells | 1 5 6 | 0 4 7 9 |
| F3 / KI4 | `opL` | depth from the left, rows 4-7 | >= 6.5 cells | 1 2 3 7 | 0 4 5 6 8 9 |
| F4 / KI5 | `low` | centroid row of the ink | >= 6.90 | all but 7 and 9 | 7 9 |
| F5 / KI6 | `botO` | enclosed paper, bottom half | >= 1 cell | 0 6 8 | 1 3 4 5 7 9 |
| F6 / KI7 | `low+` | centroid row of the ink | >= 8.40 | 6 | all but 2 and 6 |
| F7 / KI8 | `3bar` | strokes crossing the centre column | >= 3 | 3 5 8 | 0 1 4 7 |
| F8 / KI9 | `midL` | ink density, rows 8-11, columns 4-7 | >= 15.0% | 1 2 4 5 6 8 9 | (least on 3 0 7) |

"Most" is at least half of that digit's test images and "rarely" at most
15% (`python src/features.py --rates` prints the rates, from the test split).
No single feature picks out one digit. Each detector's weights combine
them. The "9" detector's largest code is +112 steps on `topO`, against -80
on `low`, -64 on `botO` and -64 on `base`: a loop on top, the weight high,
nothing closed or heavy below (`python src/digits.py --inputs features --digit
9`).

F4 and F6 cut the same measurement twice, a thermometer code, which lets the
linear neuron treat "low" and "very low" differently. The selection found
that on its own.

**Why integers.** The twin and the ESP32 must agree on every bit, not just
on average. A float projection that lands within one rounding error of its
threshold can flip between numpy and the ESP32's libm. Integer counts,
floods and sums cannot, so equivalence can be proved rather than hoped for.

**Speed.** The first version read the canvas one pixel at a time and took
17.5 ms. The canvas is a packed bitmap and mostly paper, so the shipped
version reads it a byte at a time: it skips empty bytes, finds the ink's
edges with count-leading/trailing-zero instructions, and walks only the set
bits. That brought it to 2.83 ms. The redraw step came later: with it,
the boot ring takes 22.0 ms on the CYD, so most of the time is now the
redraw, which sets each stamp's 29 rows one bit at a time. That is still
well inside the 70 ms the board takes per frame.

**Memory, measured against the firmware from PR #5** (`pio run`):

| | PR #5 | Both modes | With the redraw |
|---|---:|---:|---:|
| RAM | 31,588 B | 32,684 B | 52,196 B |
| Flash | 381,032 B | 385,648 B | 387,312 B |

The flash figure includes the second program table, the feature table, the
extractor, the MODE button and the chip strip, and the board-retry change
that went in alongside them (about 0.8 kB of it). The first RAM step is the
one `Result` the screen draws from; the redraw adds the 7,200-byte sensor
canvas and the 12,288-byte stroke buffer (2,048 points, thinned to every
other point if a drawing ever fills it). That is 16% of the ESP32's RAM.
The Snake, Flappy Bird and SCAN screens and the pot calibration came later
and add little: the current build is 53,068 B of RAM (16.2%) and 411,888 B
of flash (31.4%).

---

## 6. Compatibility

| | Relay board | FPGA emulator | LTspice | Python twin | Every trained number on the pots | Reprogramming = 12 registers |
|---|---|---|---|---|---|---|
| A0, A1 pixels | unchanged | unchanged | unchanged | unchanged | yes | yes |
| B, C, **D** | unchanged | unchanged | circuit unchanged; re-sweep new codes | same extractor, integer-exact | yes | yes |
| E', E hyperplanes | unchanged | unchanged | as D | needs int8 weights to be exact | E: no, a hidden layer on the ESP32 | yes |
| F per-digit | unchanged | unchanged | as D | ten extractors | yes | no: the sensor changes too |

**Relay board.** Nothing changes: the MCP23017 presents nine bits to KI1-KI9
as before. The input lines keep their names P0-P8. In feature mode, P*i*
carries feature F*i* instead of a pixel.

**FPGA.** The feature mode changed neither the RTL nor the bitstream. The
board never knows which mode it is in, because a program is twelve wiper
codes either way. The testbench checks the twenty programs (ten per mode)
over all 512 inputs, and since Flappy Bird the three game programs too. The
standalone BTN1 demo stays on the pixel programs. (PR #14 later changed the
RTL for its own reasons: the pots' end errors and new demo codes. See
[hardware_mapping.md](hardware_mapping.md).)

**LTspice.** The circuit is unchanged. The new codes were run through the
same DC sweep and transient as the pixel programs (section 7). The 8-step
margin is guaranteed by `program()` whatever the inputs mean.

**Python twin.** The app records the pen's strokes and runs
`features.extract_strokes` on them, the same redraw and integer code as the
CYD, so the same strokes give the same nine bits whatever the app's brush
looks like.

---

## 7. Equivalence, top to bottom

| Check | What runs it | Coverage | Result |
|---|---|---|---|
| Python sensor = C++ sensor | `python src/features.py --check-cpp` (g++ on the PC) | 2,000 MNIST test digits on the 240 px canvas, plus blank, a single dot, a full canvas, a border frame and a 300-wide canvas; 209 drawings through the redraw step: 200 random scribbles at every size and place, the boot ring at three sizes, and six corner cases (nothing drawn, one touch, a finger that did not move, no height, no width, two dots in opposite corners) | 2,214/2,214: bits **and** all nine values, and every redrawn canvas pixel for pixel |
| The sensor at any size | `python main.py --self-test` | the boot ring drawn 60, 120 and 180 px across | the same bits `110011000` at every size, both loops lit |
| The ESP32 build itself | CYD boot log vs `python src/features.py --ring` | a ring 60 px across put into the stroke buffer at boot, redrawn, measured | identical bits `110011000` and values `372 48 2 2 746 48 746 2 0`, in 22.0 ms |
| Pots vs neuron, both modes | `python main.py --self-test` | 20 programs x 512 inputs | 512/512 each, margin >= 8 steps, dark on a blank frame |
| FPGA RTL, driven as the CYD drives it | `vvp tb.vvp` in `fpga_cyd/tb` | 23 programs (both modes' twenty, and the three Flappy Bird programs) x 512 frames, wiper read-back, node step count, MATCH, timing | PASS, 11,776 frames |
| Analog core, feature programs | `python src/digipot_export.py --simulate --inputs features --out circuit/digipot/_sim/features` | 10 programs x 512 inputs, DC; 30 frames, transient | PASS: 512/512 each, worst margin 7.89 mV; 30/30 verdicts, no glitch (tables below) |
| Real CYD and CMOD A7 over I2C | CYD boot; hold GO in either mode for the 512-frame self-test | 12 wipers read back; 512 frames per program | 12/12 at boot. Finger-drawn digits on the bench: "5" and "8" told apart better in FEAT than in 3x3 (a hands-on check, not a scored test). The 512-frame self-test (hold GO) has not been recorded on the digit programs; the same present-and-read path passed 512/512 on each of the three Flappy Bird programs |

**LTspice, DC: the analog core over all 512 inputs**, with the real pots,
1 MOhm summing resistors, buffered coarse bias, reference and LT1716. The
input bits are in relay order, KI1 first.

| Digit | Agree | Tightest input | Margin at the node | Worst loading skew |
|---|---:|---|---:|---:|
| 0 | 512/512 | 110111001 | 9.18 mV | 0.69 mV |
| 1 | 512/512 | 011111001 | 8.66 mV | 0.69 mV |
| 2 | 512/512 | 110111111 | 7.89 mV | 0.71 mV |
| 3 | 512/512 | 111110111 | 7.98 mV | 0.61 mV |
| 4 | 512/512 | 010011101 | 9.32 mV | 0.44 mV |
| 5 | 512/512 | 111011011 | 8.49 mV | 0.57 mV |
| 6 | 512/512 | 110111111 | 7.95 mV | 0.74 mV |
| 7 | 512/512 | 100101111 | 8.83 mV | 0.51 mV |
| 8 | 512/512 | 111011111 | 7.92 mV | 0.64 mV |
| 9 | 512/512 | 111001111 | 8.42 mV | 0.60 mV |

The worst margin is 7.89 mV, against 7.45 mV for the pixel programs
(`simulation_report.md` 6.1). Every program is still exactly 8 steps from
its threshold at worst; the millivolts differ because the node divides by
the lit channels plus 11, and the tightest feature inputs light at most
eight channels where the pixel "0" and "8" are tightest with all nine.

**LTspice, transient: the whole board**, relays included. Each digit sees
the commonest feature pattern of its own digit, of its hardest rival and of
its easiest reject:

| Digit | Frame | Bits | Node - VREF | Verdict |
|---|---|---|---:|---|
| 0 | its own "0" | 110011000 | +172.1 mV | FIRE |
| 0 | "8" (rival) | 110011011 | -45.0 mV | hold |
| 0 | "7" (easy) | 000100000 | -266.5 mV | hold |
| 1 | its own "1" | 001110001 | +192.4 mV | FIRE |
| 1 | "5" (rival) | 101010010 | -193.0 mV | hold |
| 1 | "0" (easy) | 110011000 | -335.1 mV | hold |
| 2 | its own "2" | 100110001 | +111.4 mV | FIRE |
| 2 | "3" (rival) | 100110010 | -10.2 mV | hold |
| 2 | "7" (easy) | 000100000 | -164.8 mV | hold |
| 3 | its own "3" | 100110010 | +212.9 mV | FIRE |
| 3 | "5" (rival) | 101010010 | +131.8 mV | FIRE (false alarm) |
| 3 | "6" (easy) | 101011111 | -93.0 mV | hold |
| 4 | its own "4" | 000010001 | +58.2 mV | FIRE |
| 4 | "7" (rival) | 000100000 | -139.5 mV | hold |
| 4 | "6" (easy) | 101011111 | -110.0 mV | hold |
| 5 | its own "5" | 101010010 | +172.3 mV | FIRE |
| 5 | "3" (rival) | 100110010 | -30.5 mV | hold |
| 5 | "7" (easy) | 000100000 | -139.5 mV | hold |
| 6 | its own "6" | 101011111 | +126.8 mV | FIRE |
| 6 | "2" (rival) | 100110001 | -152.1 mV | hold |
| 6 | "7" (easy) | 000100000 | -291.5 mV | hold |
| 7 | its own "7" | 000100000 | +88.5 mV | FIRE |
| 7 | "4" (rival) | 000010001 | -105.4 mV | hold |
| 7 | "6" (easy) | 101011111 | -194.6 mV | hold |
| 8 | its own "8" | 110011011 | +80.4 mV | FIRE |
| 8 | "0" (rival) | 110011000 | -10.2 mV | hold |
| 8 | "7" (easy) | 000100000 | -215.5 mV | hold |
| 9 | its own "9" | 010000001 | +175.4 mV | FIRE |
| 9 | "4" (rival) | 000010001 | -105.3 mV | hold |
| 9 | "6" (easy) | 101011111 | -211.5 mV | hold |

All 30 verdicts equal the pot programs', and K10 pulls in 12.18 ms after a
firing frame, the same as with the pixels. **One false alarm in 30, where the
pixel programs had seven.** The one that is left, the "3" detector firing on
the commonest "5", is the hardest pair on the nine features (86.8%): the
resolution limit has moved, not vanished. The "2" vs "3" and "5" vs "8"
alarms of the pixel run are gone, because those digits no longer share
their commonest pattern.

The commonest handwritten "0" lands on `110011000`: a heavy base, a loop in
each half, its weight low. The ring the CYD checks at boot gives the same
nine bits.

---

## 8. Using it

**On the CYD.** The CYD starts on the relay CNN; **MODE** once reaches **SCAN**, which reads the nine features
and asks all ten digit programs in turn (README, "SCAN: one neuron reads
any digit"). The **MODE** button across the top of the button column
cycles on to **3x3**, **FEAT** and then the two game screens, SNAKE and
FLAPPY. Between 3x3 and FEAT it reprograms the board with the same digit's
program for that mode. It is lit cyan in SCAN and FEAT. It clears the
drawing, so it sits at the far end of the column from GO; CLR and GO are
the tall pair at the bottom.

* In **3x3** everything is as before: the dashed thirds, the cells that lit,
  the verdict.
* In **FEAT** the canvas is free: draw anywhere, at any size - the sensor
  redraws the strokes to fill its own canvas. The bottom strip shows the
  nine inputs as chips named as in the table above. After GO, the chips
  light for the bits presented to the relays, a square drawn back over the
  strokes shows where the 16x16 grid was laid, and cyan dots mark the paper
  a loop closed off.
* The serial log prints each feature's value, the extraction time, the nine
  bits, `z`, the model's verdict and the board's.
* Holding GO for a second runs the 512-frame self-test on the current
  mode's program.

**In the app.** The input panel's title has the switch, *3x3 pixels* or
*9 features*. In feature mode the input vector panel shows the 16x16 grid
the sensor read (ink white, enclosed paper cyan) and the nine named
inputs, each with its value against its threshold; the drawing shows the
crop square and the loops; and the neuron graph names its inputs by
feature. The Neuron tab's report compares the same digit under both
modes. The ladder is wired for pixels, so choosing it switches back to
pixels.

```bash
python main.py --features --digit 5      # the app, reprogrammed for "5", on features
python src/digits.py                     # both libraries side by side
python src/digits.py --inputs features --digit 8   # one detector in detail
python src/features.py                   # the nine features
python src/features.py --check-cpp       # Python vs the CYD's C++, on MNIST
python src/feature_study.py --per-digit  # every number in section 2 (~20 min)
python src/host_export.py                # both modes -> CYD header, FPGA vectors
```

---

## 9. Limits

* **MNIST is not a fingertip.** Every threshold was chosen on MNIST digits
  drawn onto the 240 px canvas and cut to binary ink. The redraw step puts
  a finger's strokes on the same canvas at MNIST's median stroke width, but
  a pen's strokes vary in width and a redrawn stroke does not. On the bench,
  finger-drawn digits separate "5" from "8" better in FEAT than in 3x3, but
  drawings made on the CYD have not been scored as a test set. The loop
  features depend on the loop actually closing; a "6" drawn with a gap reads
  as open.
* **The app and the CYD sample the pen differently.** Both redraw the
  strokes with the same brush, so the brush on screen no longer matters,
  but a mouse and a resistive touch panel report different points along
  the same gesture. A preset or a loaded sample has no strokes, so the app
  measures its ink as it is.
* **One-vs-rest.** Each score is one detector's balanced accuracy, as in the
  pixel report, not a ten-way classifier.
* **The FPGA's BTN1 demo** shows pixel programs only.
* The `relay_demo` videos show the pixel mode; `ui_tour.mp4` includes one
  feature-mode classification.

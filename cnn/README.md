# The relay CNN

A convolutional network that runs on the one relay neuron. Every weighted
sum in it, every pixel of every feature map, every hidden neuron and every
step of the readout, is one question to the relay board: up to nine 0/1
inputs on the input relays, a program on the pots, MATCH the answer.
Between questions the host only moves bits from one layer's answers to the
next layer's inputs.

This folder has the network, its training, a model of how the board runs
it, a link that runs it on the real relays through the CYD, the export
that puts it in the CYD's firmware, and a viewer that shows every layer
lighting up as the board answers.

**Who computes what.** The CNN is split between software and the relays.
The software - the CYD's firmware (`cyd/include/cnn.h`), or the PC
(`board.py`, the web page) driving the relays through the CYD - is the
network's control flow: it picks each question's program and inputs,
pools, and carries the answers from one layer to the next. It does no
arithmetic on the weights. Every weighted sum and every threshold is
computed by the relay board: the nine input relays, the digital pots, the
summing node and the comparator, with MATCH the answer. The relay board
does not run the network by itself; it is one neuron, asked about a
thousand times a digit.

> Status: the 12 x 12 network has read the same 100 MNIST test digits on
> the relay board four times on 3 November 2026: 93, 93, 88 and 94 right,
> 368 of 400 in all (92.0%, 95% interval 88.9-94.3%), where the model alone
> reads 95%. Within a session the board is deterministic; between sessions
> 99.2-99.3% of its answers repeat; its errors were mostly a settling time,
> which the CYD now allows for by reading a no again after 96 ms. Run again
> on 36 of the digits on 4 November it read 33, as the model does, with the
> noes far above the threshold gone. All of it is in
> [../docs/repeatability_report.md](../docs/repeatability_report.md). The
> CYD drives any of the five networks itself, measuring the board's drift
> as it starts. Scoring at scale (1,000+ digits, the 24 x 24 on the relays)
> is left out of scope. See [Next steps](#next-steps).

---

## The idea

SCAN reads a digit with nine hand-made features and ten programs, and no
rule of those nine bits can beat 78.6% on MNIST. The features are the
limit, not the neuron. A CNN learns its own features, and its first layer
is the board's natural shape: a 3x3 window is nine inputs.

```
G x G ink grid             the drawing, cropped to its ink (data.py)
  | conv: K1 passes        a 3x3 window swept over the grid, once per kernel,
  | OR-pool 2x2            each pass its own nine weights: K1 maps
K1 maps, G/2 x G/2
  | conv: K2 passes        each kernel picks nine taps from K1 x 3 x 3
  | OR-pool 2x2
K2 maps, G/4 x G/4
  | dense, H1 neurons      each picks nine of the bits below it
  | dense, H2 neurons
  | readout, 10 neurons    each picks nine of the H2 bits
the digit                  the highest sum, found by raising the bar
```

**A pass** holds one kernel's program on the pots while the window sweeps
the map, so each question only moves the input relays. A window with
nothing lit under its weights is not asked: the bias alone answers.
Pooling is an OR, so in each 2x2 block the window stops at the first yes.

**Nine inputs a neuron.** A dense neuron cannot see all of the layer
below, so each one picks its nine. Training finds them: every neuron starts
seeing everything, and each epoch keeps fewer inputs, its largest weights,
until nine are left.

**The readout raises the bar.** Each digit's neuron sums nine hidden bits,
and the highest sum wins. MATCH only says whether a sum clears the bias,
so the bias becomes the bar. Every digit is first asked at its own bias:
which ones say yes? While more than one does, the bar is raised for those,
or lowered for all if none did, halving the range each time. That finds
the arg-max exactly, in about 11 questions.

**Every program the board holds** obeys the rules every program in the
project keeps:

| | |
|---|---|
| inputs | nine at most, 0/1 |
| weights | integers -7..+7, 16 wiper steps each: codes 16-240 |
| bias | integer -28..+7, at 16 b + 8 steps: inside the CYD's calibrated BC 84-132 |
| margin | every sum is a multiple of 16 plus 8, so no input lands within 8 steps of the threshold |
| the neuron | fires when `w . x + b >= 0` |

Batch norm followed by a step is a threshold, so training folds it into the
integer bias exactly. `train.py` checks that the integer network gives the
trained network's answer on all 10,000 test digits, and that every program
fits the pots, the calibration and the margin.

---

## Results

### The networks, on MNIST

All 10,000 test digits, read the way the board reads them: the bar, ties
to the lower digit. Board time is for the CYD running the passes itself, at
the speed measured on the relay board: 35 ms a question that only moves
the input relays, 38 ms when the program changes too. Driven from the PC
through the host link, each question also crosses the USB serial port,
which adds about a quarter.

| Grid | Passes | Dense | Programs | Accuracy | Questions | Board time |
|---|---|---|---:|---:|---:|---:|
| SCAN: nine features | - | - | 65 | 76.8% | 11 | 0.25 s |
| 12 x 12 | 8, 16 | 128, 64 | 226 | 92.2% | 1,097 | 39 s |
| 16 x 16 | 4, 8 | 64 | 86 | 91.8% | 814 | 27 s |
| 16 x 16 | CONV's 4 edges, 8 | 64 | 86 | 92.2% | 757 | 24 s |
| 16 x 16 | 8, 16 | 128, 64 | 226 | 92.9% | 1,636 | 56 s |
| 16 x 16 | 8, 16, 32 | 128, 64 | 258 | 91.1% | 1,949 | 67 s |
| **24 x 24** | **8, 16** | **128, 64** | **226** | **94.2%** | **2,986** | **94 s** |
| 24 x 24 | 8, 16, 32 | 128, 64 | 258 | 93.6% | 3,746 | 121 s |
| 32 x 32 | 4, 8, 16 | 128, 64 | 230 | 94.2% | 3,392 | 103 s |
| 32 x 32 | 8, 16, 32 | 128, 64 | 258 | 95.0% | 6,506 | 200 s |

* **A finer grid helps, up to a point.** 24 x 24 gains 1.3 points over
  16 x 16 for 1.8x the questions; 32 x 32 adds little more for up to twice
  as many again.
* **Two conv layers beat three** at every grid. With nine taps a kernel, a
  third layer's kernels see too little of the maps below them.
* **The CONV screen's own four edge kernels** make as good a first layer as
  four learned ones, and a sturdier one on the board (below).

### On the relay board

`board.py` ran the 12 x 12 network on the relay board through the CYD's
host link: the PC moved the bits, the relays answered every question, and
each layer was built from the board's own answers.

* **The link**: 58 of 60 random programs answered as the model.
* **Ten test digits**, one of each kind: **8 read right**. 443 of the
  11,009 answers (4.0%) differed from the model's. The 3 was lost to them;
  the 8 was read right only because of them (the model alone reads it as a
  0); the 9 the model gets wrong as well.

| Drawn | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|---|
| Board read | 0 | 1 | 2 | **4** | 4 | 5 | 6 | 7 | 8 | **4** |
| Questions | 1,243 | 878 | 1,066 | 1,186 | 1,073 | 1,109 | 1,232 | 1,016 | 1,181 | 1,025 |
| Answers off the model | 53 | 33 | 43 | 69 | 30 | 40 | 51 | 37 | 45 | 42 |
| Seconds, PC-driven | 56 | 41 | 47 | 54 | 49 | 50 | 56 | 45 | 53 | 47 |

**A hundred test digits, twice** (2026-11-03). The same 100 random MNIST
test digits, read on the relays by the 12 x 12 network trained for the
board as it is, then by the one trained for a corrected board with each
question's bias moved by the drift measured that day (`board.py --drift`):

| Run | Read right | The model alone | The board's digit = the model's | Answers off the model | Seconds a digit |
|---|---:|---:|---:|---:|---:|
| the board as it is, `_measured` | **93 / 100** | 95 | 93 | 2,934 of 107,020 (2.7%) | 49 |
| drift corrected, `_corrected` | **93 / 100** | 95 | 94 | 1,900 of 106,251 (1.8%) | 51 |

93 of 100 puts the board between 86% and 97% (95% interval), against 90.1%
and 91.2% the simulated board predicted for these two networks. Correcting
the drift took a third of the answers off the model back, but on these
digits it changed one reading, not the score: where the board and the model
read different digits, the model was right four times and the board twice,
both ways. Each digit took about 1,060 questions, 35 ms each when only the
inputs moved and 38 ms when the program did too; corrected, nearly every
question moves the program, since its bias depends on the inputs lit.

### The board's threshold drifts with the inputs lit

The answers off the model are not noise. Fitted over all 11,009 questions
(`sim.py fit`), and confirmed by binary-searching the flip point of random
programs, the node has to clear a threshold that rises about **8.5 steps
for every input lit**:

| Inputs lit | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Threshold, steps (the model's: +1) | -9.5 | -0.5 | +6.5 | +14.5 | +24 | +30.5 | +39 | +50.5 |
| Spread, steps | 8.5 | 11 | 13.5 | 14.5 | 13 | 14 | 10.5 | 14.5 |

On 2026-11-03 the same measurement (300 random programs, each flip point
found by binary search on the bias; 7 out of the pots' reach and 20 more
than 3 sigma off a linear fit dropped) found a third of that drift, and
tighter, in `web/public/board_model_2026-11-03.json`:

| Inputs lit | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Threshold, steps, 3 Nov | +1 | +4 | +8 | +10.5 | +12.5 | +14 | +16 | +19 | +21.5 |
| Spread, steps | 3.5 | 4 | 4.5 | 3 | 2 | 3 | 5 | 5.5 | 7 |

What changed between the two days is not yet known. The link check gave
59 of 60 that day, and the hundred-digit runs 2.7% of answers off the
model, against 4.0% on 1 November.

With the 8-step margin every program keeps, a question that lights five
inputs and should say yes by 8 or 24 steps is often read as no. The
calibration cannot see it: it measures each channel alone, one input lit.
It is also the high threshold FLAPPY's self-test found. Because the CYD
knows how many inputs each question lights, it can move the bias by the
mean drift for that count, `round(drift) - 1` steps: nine numbers, measured
once per board.

### On a simulated board

`sim.py` is the board as measured: for each count of lit inputs, a
threshold drawn from the fitted drift and spread, once for each program
and input pattern, so it is deterministic like the real one. Run on the
same ten digits it gives 4.3% of answers off the model (the board: 4.0%)
and reads 7.6 of them right (the board: 8). On all 10,000 test digits,
averaged over three simulated boards:

| Network | The model | Board as measured | Drift corrected |
|---|---:|---:|---:|
| 12 x 12, 8, 16 | 92.2% | 87.7% | 90.9% |
| 12 x 12, 8, 16, trained on the measured board | 90.5% | **90.1%** | 87.9% |
| 12 x 12, 8, 16, trained on the corrected board | 92.8% | 89.2% | 91.2% |
| 16 x 16, 4, 8 | 91.8% | 84.0% | 89.3% |
| 16 x 16, CONV's edges, 8 | 92.2% | 89.3% | 91.2% |
| 16 x 16, 8, 16 | 92.9% | 87.2% | 89.7% |
| 16 x 16, 8, 16, 32 | 91.1% | 83.3% | 89.6% |
| 24 x 24, 8, 16 | 94.2% | 88.6% | 92.6% |
| 24 x 24, 8, 16, trained on the measured board | 84.9% | **93.1%** | 83.1% |
| **24 x 24, 8, 16, trained on the corrected board** | **94.3%** | 91.1% | **93.6%** |
| 24 x 24, 8, 16, 32 | 93.6% | 82.0% | 90.9% |
| 32 x 32, 4, 8, 16 | 94.2% | 84.9% | 91.8% |
| 32 x 32, 8, 16, 32 | 95.0% | 87.2% | 88.8% |

* **Correcting the drift is worth up to 9 points**, and more the deeper
  the network: a third conv layer passes on its errors.
* **Training on the board** (`train.py --board measured|corrected`) draws
  each hidden answer in the last epochs the way the measured board would
  give it, so the layers after learn to live with its mistakes. On the
  board as it is, that is worth 2.4 points at 12 x 12 and 4.5 at 24 x 24;
  on a corrected board, up to one.
* **Margins matter.** CONV's edge kernels are whole +-7 weights, so their
  answers clear the threshold by 56 steps or more and the board rarely
  gets them wrong.

**The pick: 24 x 24, 8 then 16 passes, dense 128 then 64, in about a
minute and a half a digit.**

* **With the drift corrected in the firmware**, the one trained on the
  corrected board: 93.6% on a corrected board, and still 94.3% with the
  model answering, so it reads the same on the CMOD A7 emulator.
* **On the board as it is today**, the one trained on the measured board:
  93.1%. It leans on this board's drift to get there, so it reads 84.9%
  with the model answering and would lose ground if the drift changed.

---

## The viewer

![The 24 x 24 network part way through conv1: the window on the grid, pass 5 of 8](img/viewer_scan.png)

`viewer.py` shows a drawing being read the way the board reads it. Draw
with the mouse, or press MNIST for a test digit, and press SCAN. The 3x3
window sweeps the ink grid, one pass a kernel, and each map fills in as the
board answers. Then each dense neuron gets its question, its nine inputs
outlined. Last, the bar rises through the ten digits until one is left.
Colours run blue, green, yellow, from the input to the answer, and a new
yes flashes yellow.

![The same 5, read: every map, the dense layers and the ten sums](img/viewer_read.png)

It plays one of three sources:

* **the model** answering as the board should, paced at the board's
  measured speed, with a speed setting from 1x to instant;
* **the relay board** (`--port COM6`): every question goes through the
  CYD's host link and the picture follows the board's own answers as they
  come back, in real time. `--port sim` uses the simulated board instead;
* **a saved run** (`--replay`), a trace from `board.py --trace`.

---

## Running it

```bash
python cnn/data.py                               # MNIST as the CYD sees it, every grid size (once, ~7 min)
python cnn/train.py --grid 24 --convs 8 16 --dense 128 64    # train, check, save cnn/models/<name>.json
python cnn/train.py --grid 24 --convs 8 16 --dense 128 64 --board corrected   # ...on the simulated board
python cnn/train.py --sweep                      # the sizes above, tabulated
python cnn/train.py --report g24_c8-16_d128-64   # a saved network's report

python cnn/viewer.py g24_c8-16_d128-64_corrected               # draw, Enter: the model as the board
python cnn/viewer.py g24_c8-16_d128-64_corrected --port COM6   # the relay board, through the CYD
python cnn/viewer.py g24_c8-16_d128-64_corrected --port sim    # the simulated board, at its pace
python cnn/viewer.py g12_c8-16_d128-64 --replay run.trace      # a saved run

python cnn/board.py --port COM6 --check              # the link: 60 random programs, known answers
python cnn/board.py g12_c8-16_d128-64 --port COM6 --trace runs   # ten test digits on the relay board
python cnn/board.py g12_c8-16_d128-64 --port COM6 --drift drift.json   # ...with the drift corrected

python cnn/sim.py fit runs/*.trace --net g12_c8-16_d128-64   # the board model, from a board's traces
python cnn/sim.py g24_c8-16_d128-64_corrected                # a network on simulated boards
```

| File | What it is |
|---|---|
| `data.py` | MNIST drawn onto the CYD's 240 px sensor canvas, cropped to its ink, cut into a G x G grid. At 16 it is SCAN's own grid, identical on all 70,000 digits |
| `train.py` | the trainable network, the four phases, the export to integers, the report |
| `net.py` | the network as the board runs it: integer programs, the firmware's question order, the twelve wiper codes (`neuron::build`), board time, the serial trace |
| `board.py` | the relay board through the CYD's host link: questions, the link check, the threshold measurements, the drift correction |
| `sim.py` | the board as measured: the drift fitted from its traces, and simulated boards to run a network on |
| `viewer.py` | every layer lighting as the board answers, from the model, the board, the simulated board or a trace |
| `web_export.py` | the networks, MNIST samples and board model for the web page (`../web`), and the answers its check expects |
| `board_model.json` | the drift and spread fitted from the relay board's 11,009 answers on 2026-11-01 |
| `models/` | the trained networks: integer programs, configuration and test results |
| `img/` | the viewer, for this page |

### The host link

The CYD firmware takes questions from the PC over its USB serial port
(115200 baud), one line each after a `?`. The other serial keys work as
before.

| Line | Does | Answer |
|---|---|---|
| `?R` | starts a session: what the board holds is unknown | `=R 1` (1: a board answers) |
| `?Q c0 .. c11 bits` | twelve wiper codes and the nine inputs | `=Q match model z ms board again` (again: 0, or a no read again, 1 still no, 2 turned yes) |
| `?X` | ends it: the board parked, the screen's program checked | `=X 1` |
| `?A digit` | a reading is over: the board parks | none |
| `?S` | ALL STOP: what the CYD runs stops, and the board parks | `=S 1` |
| `?F 0` / `?F 1` | FREEZE off or on: what the CYD runs holds, the relays as they are | `=F 1` |
| `?T ms [slow]` | the inputs' settling time (10-500 ms), and when a no is read again (0, or 10-500 ms) | `=T 48 0` |
| `?D` | measure the threshold drift again | `=D 1` |
| `?N name` | the network the CYD's CNN screen runs | `=N index` |

The other way, the CYD tells the page what it is doing, in lines that
start with `!` (web/README.md, "What the CYD sends"): the screen MODE is on,
every question it asks the board, FREEZE, ALL STOP (`!S`, and the page
stops reading), each screen's state, and its own CNN readings.

### The CNN on the CYD itself

The CYD's CNN screen runs a network itself, with no PC:
`python cnn/cyd_export.py NAME [NAME ...] --board web/public/board_model_2026-11-03.json`
writes the networks into `cyd/include/cnn_net.h` with a drift table, each
count of lit inputs' `round(mu) - 1`, and `cyd/include/cnn.h` asks its
questions in `net.py`'s order, the bias of each moved by the drift for its
lit inputs. `python cnn/cyd_check.py` compiles `cnn.h` with g++ on the PC
and holds each to `net.py`: on 100 MNIST test digits a network, the same
digit and the same number of questions every time, and on 208 random
drawings the same grid from the same strokes. The firmware carries all five
of the web page's networks, from the 16 x 16 (about 750 questions, ~25 s on
the relays) to the 24 x 24 (about 3,100, ~2.5 min); the one trained on the
board as it is runs uncorrected. A tap on the CNN screen's info panel, `p`
on the serial line, or the web page (`?N name`) picks which one GO runs.

Parked is how the board rests between runs: every input released and all
twelve pots at code 0, so the summing node sits near 0 V, far under the
comparator's 2.5 V reference. Releasing the inputs alone would leave the
node at the last question's bias, and a bias within a few steps of the
threshold has the comparator, which has no hysteresis, chattering K10. If
the PC goes quiet for 2 s after a question, the CYD parks the board itself.

A question goes through the same path as the CYD's own screens: the codes
through the board's calibration, each written only if it changed, the
inputs given 48 ms to settle, then MATCH once K10 has been still for 3 ms.
With many inputs switched the board can still be settling at 24 ms, and
its wrong answers there were all noes (see Next steps, 0). From 4 November
to 8 December a no with five or more inputs lit was read again at 96 ms
instead; it was a little more accurate at about the same time a question,
but held the run dark on those noes, which showed in a demo. `?T 24 96`
brings it back.
So the PC can run any network on the relays while the CYD carries the
questions, and the viewer can show the board's own answers as they come.

---

## Next steps

The findings on repeatability are in
[../docs/repeatability_report.md](../docs/repeatability_report.md).

0. **Give the board time to settle**: done. Most of its errors were
   answers read before the node had settled after many relays switched:
   at the CYD's 24 ms 7.7% of clear-cut answers came out wrong, at 96 ms
   1.3%. The CYD now trusts a yes at once and reads a no again once the
   inputs have had 96 ms, when five or more are lit (`answerMatch` in
   `cyd/src/main.cpp`; `?T ms slow`; `repeat.py questions --settle --slow`):
   0.4% wrong, at 73 ms a question. In the CNN the noes far above the
   threshold went from 0.1-0.7% of answers to 0.00-0.02%, at about 70 s a
   digit instead of 50.
1. **The drift, measured as the board runs**: done for the CNN. The CYD
   measures it at boot, after the pot calibration (`cyd/include/drift.h`:
   five random programs a count of lit inputs, each flip point found by
   binary search, the median kept; about 315 questions, ~5 s), again
   before a CNN reading when the last is over 15 minutes old, and on `d`
   or `?D`. `cyd/test/drift_test.cpp` holds it to model boards with the
   drifts of 1 and 3 November, and with 2% of answers shorted to yes: it
   finds every count within 2 steps. The CNN uses the measured table, and
   so does the web page through the CYD; the CYD's other screens still
   keep the 8-step margin uncorrected. With the settling handled, the
   correction moved the CNN's biases a little too far on 4 November (2.0%
   of answers off the model corrected, 1.8% not): it wants refitting or
   dropping.
2. **Out of scope: scoring at scale.** A thousand digits or more, or the
   24 x 24 (94.3% of MNIST on the model, about 3,100 questions and 2.5
   minutes a digit on the relays), would tell the networks apart, but at
   many hours of relay time it would not change what the board's flaws
   show, which is the project's point. `board.py --csv` and `--report`
   are there if it is wanted: a run resumable over sittings, and the
   accuracy, its interval and the confusion matrix from every sitting.
3. **Measure what it costs.** `board.py` now reports each question's
   latency as a distribution (median, 90th, 99th percentile, worst), the
   relays' operations (input relays switched, K10, programs written) and
   an energy worked out from the inputs each question lights. The energy
   is an estimate: measuring the board's supply current through a run is
   the next step, and the operation counts set against the G6S-2's rated
   mechanical and electrical life, from its datasheet, give its wear.
4. **Done**: the CNN on the CYD (`cnn_net.h` by `cyd_export.py`, `cnn.h`
   question for question as `net.py`), and the web viewer with a tab for
   every CYD screen ([../web](../web)), driving the relays or following
   the CYD's own reading.

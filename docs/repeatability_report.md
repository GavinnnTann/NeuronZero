# Is the physical computation repeatable?

Findings from the relay board, 3 and 4 November 2026: four 100-digit runs
of the relay CNN, repeated readings of the same digits, repeated questions,
a sweep of the board's settling time, and, with the settling fixed in
firmware, the CNN again on 36 of the digits. Everything here was measured on
the built digipot board through the CYD's host link, except where a figure
is marked as worked out.

## Summary

* **Within a session the board is deterministic.** Twenty test digits, each
  read five times with the rounds shuffled, read the same digit every time,
  and 99.70% of the 22,218 questions that came up more than once got the
  same answer.
* **Between sessions it is close, but not the same.** The same 100 digits,
  read in the afternoon and again in the evening after the board had been
  moved and recalibrated: 99.2-99.3% of the questions asked in both got the
  same answer, and 93 to 96 of the 100 digits read the same. A few answers
  in a thousand change between sessions, and a reading is long enough for a
  few of them to change the digit.
* **Accuracy over the four runs: 368 of 400 (92.0%, 95% interval
  88.9-94.3%)**, where the model alone reads 380 of the same 400 (95.0%).
  The four runs read 93, 93, 88 and 94.
* **The board's errors are systematic, not random, and mostly a matter of
  time.** On 3 November it never said yes far below its threshold; it said
  no far above it, on the same questions again and again, when many inputs
  had just switched. Given longer to settle after the inputs change, those
  errors go: 7.7% of clear-cut answers wrong at the CYD's 24 ms, 3.3% at
  48 ms, 1.3% at 96 ms.
* **Fixed in firmware, cheaply.** A yes is now trusted at once, and a no
  with five or more inputs lit is read again once the inputs have had
  96 ms. Clear-cut answers wrong: 0.4%, at 73 ms a question, where 96 ms
  for every question gave 1.3% at 119 ms. In the CNN, the noes far above
  the threshold fell from 0.1-0.7% of answers to 0.00-0.02%; it read 33 of
  36 digits, as many as the model, at about 70 s a digit instead of 50.
  (On 8 December the firmware went to one read at 48 ms instead: about the
  same time a question, with no pause on those noes, at 3.3%. See [The
  fix](#the-fix-a-second-look-at-a-no).)
* **The threshold drift, measured with the inputs held, is small and it
  moves**: about 8.5 steps per lit input on 1 November, 2.6 on the
  afternoon of 3 November, 1.5-2.2 that evening. The CYD now measures it at
  boot and the CNN corrects by it.

So: the computation is repeatable in the short term and close to it across
sessions; what limited it was a settling time, not noise, and the firmware
now allows for it. The flaws found are the point of building the neuron
from relays: each has a counterpart in an IC (see [What it means for an
IC](#what-it-means-for-an-ic)).

## The setup

* **Who computes what.** The CNN's control flow - which program, which nine
  inputs, pooling, carrying answers between layers - runs in software, on
  the PC here (`cnn/board.py`, `cnn/repeat.py`) driving the board through
  the CYD's host link. Every weighted sum and every threshold is the relay
  board's: nine input relays, nine weight relays, the MCP4461 pots, the
  summing node, the LT1716 comparator, and K10 for MATCH.
* **A question**: twelve wiper codes and nine input bits, sent as `?Q`. The
  CYD writes the codes that changed, presents the inputs if they changed and
  waits the input settling time (24 ms), then reads MATCH once K10 has been
  still for 3 ms. It answers with MATCH, the model's answer and the time.
  (From 4 November, a no with five or more inputs lit is read again at
  96 ms; the runs of 3 November had no second look.)
* **The networks**: the 12 x 12 CNN trained for the board as it is
  (`g12_c8-16_d128-64_measured`, run uncorrected) and the one trained for a
  corrected board (`g12_c8-16_d128-64_corrected`, each question's bias moved
  by the drift fitted by `board.py --drift` that session). The model alone
  reads 95 of the 100 test digits with either.
* **The digits**: the same 100 random MNIST test digits in every run
  (`board.py --digits 100`, seed 1).
* **The board** was moved between the afternoon and evening sessions, and a
  joint was suspected of touching the summing node; the CYD was reset and
  recalibrated before the evening.

## Accuracy

| Run | Network | Read right | 95% interval | Board's digit = model's | Answers off the model |
|---|---|---:|---|---:|---:|
| 1, afternoon | uncorrected | 93 | 86.3-96.6% | 93 | 2.74% |
| 2, afternoon | drift corrected | 93 | 86.3-96.6% | 94 | 1.79% |
| 3, evening | uncorrected | 88 | 80.2-93.0% | 87 | 2.80% |
| 4, evening | drift corrected | 94 | 87.5-97.2% | 94 | 2.03% |
| **All four** | | **368 / 400** | **88.9-94.3%** | 368 | 2.34% |

Correcting the drift took a quarter to a third of the answers off the model
back in both sessions. In run 3 the uncorrected network lost five digits
it had read in run 1, from about the same share of answers off the model:
which answers go wrong matters more than how many.

Where the 32 misses went, all four runs together (drawn digits in rows,
read in columns):

```
          0    1    2    3    4    5    6    7    8    9   right
   0     36    0    0    0    0    0    0    0    0    0   36/36
   1      0   52    0    0    0    0    0    0    0    0   52/52
   2      1    0   44    0    0    0    0    0    3    0   44/48
   3      0    0    0   28    0    0    0    0    0    0   28/28
   4      0    1    0    0   54    0    0    0    0    1   54/56
   5      0    0    0    3    0   32    0    0    1    0   32/36
   6      0    0    0    0    0    3   45    0    0    0   45/48
   7      0    0    0    3    0    1    0   40    0    4   40/48
   8      0    0    0    1    0    0    0    1    9    1    9/12
   9      0    0    0    0    0    0    0    8    0   28   28/36
```

The 9 read as a 7 is the largest single confusion, eight times, and all
of it the board's (the model reads each of these 9s right): test #394 in
all four runs, #2548 in three, #7827 in one.

## Repeatability

### Within a session: the same digits, read five times

Twenty test digits, each read five times by the corrected network, the
order of each round shuffled so a digit's readings were spread over an
hour (`repeat.py digits`):

* **Every digit read the same all five times** (20 of 20).
* 22,218 questions came up in more than one reading of the same digit;
  **99.70%** got the same answer every time.
* 85 of the 100 readings were right: 17 of the 20 digits, as many as the
  model reads. Where the board and the model differ, the board was
  consistent: test #4679, a 9, read 7 all five times (the model reads 9),
  and test #4995, a 2, read 2 all five times (the model reads 8).

### Between sessions: the same 100 digits, hours apart

Every question of every run was traced, so the afternoon and evening
readings of the same digit can be compared question for question, wherever
both asked it (`repeat.py compare`):

| Network | Digits read the same both times | Questions in both | Answered the same |
|---|---:|---:|---:|
| uncorrected | 93 / 100 | 98,432 | 99.21% |
| corrected | 96 / 100 | 98,604 | 99.32% |

About 0.7% of the answers changed between sessions, against 0.3% within
one. A reading asks about 1,060 questions, so a handful of changed answers
in the wrong place - a conv1 window that feeds many later questions, or a
readout bar question - is enough to change the digit.

### One question at a time

300 random questions, the node z spread from -64 to +64 steps (the model
flips at +1), each asked ten times in a shuffled order (`repeat.py
questions`):

| z, steps | Questions | Answered the same all 10 times | Answers that went the other way |
|---|---:|---:|---:|
| -64 to -33 | 66 | 100% | 0 of 660 |
| -32 to -17 | 36 | 97% | 1 of 360 |
| -16 to -9 | 25 | 60% | 26 of 250 |
| -8 to -1 | 24 | 50% | 33 of 240 |
| 0 to +8 | 22 | 45% | 28 of 220 |
| +9 to +16 | 18 | 67% | 17 of 180 |
| +17 to +32 | 44 | 52% | 62 of 440 |
| +33 to +64 | 65 | 86% | 25 of 650 |

Near the threshold some disagreement is expected: the threshold sits a few
steps up with many inputs lit, and wanders a few steps. But far from it
the board was lopsided: **hardly ever a yes far below, often a no far above**,
and the noes came from the same questions again and again (one, at z =
+38 with nine inputs lit, said no nine times in ten), spread evenly over
the run rather than in bursts. That is a systematic error, not an
intermittent fault. A node shorted to VCC would show as false yeses far
below the threshold, and none were seen in these tests.

## What the board's error is: settling time

The noes far above the threshold came from questions with many inputs lit
and large positive weights. The same questions with weights of both signs
showed the error does not follow the signed weight sum (it is always a
no), and measuring flip points with the inputs held still showed no
dependence on the weights' size at all. What the failing questions share is
that they switch many relays at once.

**Asked again at once.** The 31 questions that had failed most often, each
asked straight after a different question (everything switching), then
again twice with nothing changing:

| | Said yes (all should) |
|---|---:|
| fresh, after a different question | 90 of 155 (58%) |
| again at once | 121 of 155 (78%) |
| a third time | 138 of 155 (89%) |

The answer creeps towards the right one as the board is given longer, and
the creep is worst with seven to nine inputs lit (up to 19 coils, 534 mA,
switching together). Five lit inputs answered right every time.

**A settling-time sweep.** The CYD's settling time after new inputs is now
settable from the host (`?T ms`). The same 300 questions x 10, at three
settings (`repeat.py questions --settle`):

| Input settling time | Answered the same all 10 times | Against the model, \|z\| >= 17 | z >= +33 failing | Time a question |
|---|---:|---:|---:|---:|
| 24 ms (the firmware's) | 76.3% | 162 of 2,110 (7.7%) | 25 of 650 | 49 ms |
| 48 ms | 85.7% | 69 of 2,110 (3.3%) | 2 of 650 | 72 ms |
| 96 ms | 93.7% | 27 of 2,110 (1.3%) | 0 of 650 | 119 ms |
| 24 ms, a no with 5+ lit read again at 96 ms (4 Nov) | 83.3% | 9 of 2,110 (0.4%) | 0 of 650 | 73 ms |

At 96 ms what remains is near the threshold, as expected of a threshold
with a spread, plus the questions with the largest weight sums (over 200
steps), which may need longer still. The relays themselves operate in about
12 ms (LTspice, and the twin with bounce 16 ms), so the slow part is
electrical, not mechanical: the 534 mA of coil current disturbing the
analog rail (filtered by 10 ohm and 100 uF) and the comparator's reference
(1 uF) is the first suspect. It has not been measured; a scope on AVCC, the
reference and the summing node across a nine-input switch would settle it.

### The fix: a second look at a no

Waiting 96 ms on every question would cost too much: a 12 x 12 reading
would take about two minutes instead of 50 s. But the error is one-sided,
and it follows the inputs lit. At 24 ms, clear-cut answers wrong
(\|z\| >= 17), with positive weights and with weights of both signs:

| Inputs lit | Wrong at 24 ms (positive / mixed) | Wrong at 96 ms (positive) |
|---|---:|---:|
| 1-4 | 3 of 1,030 / 1 of 1,040 | 0 of 1,030 |
| 5 | 4 of 250 / 12 of 250 | 0 of 250 |
| 6-9 | 155 of 830 / 180 of 840 | 27 of 830 |

So the CYD (`answerMatch` in `cyd/src/main.cpp`) still reads MATCH at
24 ms, trusts a yes at once, and reads a no again, once the inputs have had
96 ms, only when five or more inputs are lit and they switched less than
96 ms ago. What decides is the board's answer, the inputs and the time;
the model is never asked, so the second look cannot pull the board towards
the model's answer. Every path to the board uses it: the CYD's screens and
its own CNN, its drift measurement, and the PC's `?Q`, which now reports it
(`=Q ... again`). `?T ms slow` sets both times; `slow` 0 turns it off.

**8 December: one read at 48 ms instead.** The second look makes a run
uneven: a yes comes back at once, a no with many inputs lit sits dark for
another ~60 ms, and in a demo that pause showed. Reading every question
once at 48 ms costs about the same time a question (72 ms against 73) and
never pauses, for 3.3% of clear-cut answers wrong instead of 0.4%. The
firmware now starts at `?T 48 0`; `?T 24 96` brings the second look back.
The CNN at 48 ms has not been measured.

In the CNN's questions, 27% are such a no, so a reading costs about 20 s
more instead of a minute more.

The same 300 questions x 10, on 4 November with the second look: 1,014 noes
were read again and 165 of them turned yes; 0.4% of clear-cut answers were
wrong (the table above), better than 96 ms on every question, because the
second read comes after 96 ms and K10's own settling.

**Six false yeses.** Of the nine wrong answers, six were yeses 19 to 22
steps below the threshold, with one to four inputs lit, on the first read
(never a second look: a yes is not read again). On 3 November there had
been at most one in a run. A few in a thousand is what a joint touching
the summing node now and then would give; the fix neither causes nor
hides them.

### The CNN again, with the second look

On 4 November the 12 x 12 network trained for a corrected board read the
first 36 of the same 100 digits twice (cut from 100 to keep both runs
within an hour and a half): with each bias moved by a fresh `board.py
--drift` fit, and with no correction. The uncorrected runs of 3 November
used the network trained for the board as it is (`_measured`), so today's
uncorrected run is the same network as the corrected one, which isolates
the correction. On those 36 digits:

| Run | Read right | Board's digit = model's | Answers off the model | Noes, z > +8 | Noes, 5+ lit | A digit |
|---|---:|---:|---:|---:|---:|---:|
| 3 Nov, `_measured`, uncorrected (runs 1, 3) | 33, 32 | 34, 32 | 2.61%, 2.80% | 0.67%, 0.64% | 1.94%, 1.90% | 49 s |
| 3 Nov, corrected (runs 2, 4) | 32, 33 | 33, 34 | 1.87%, 2.10% | 0.11%, 0.09% | 0.76%, 0.76% | 51 s |
| 4 Nov, corrected, second look | 33 | 34 | 2.03% | 0.02% | 0.30% | 71 s |
| 4 Nov, uncorrected, second look | 33 | 34 | 1.82% | 0.00% | 0.57% | 70 s |

(The model alone reads 33 of these 36 with the corrected network's
program, 34 with `_measured`'s. "Noes, z > +8": answers the board gave as
no where the node was more than the network's 8-step margin above the
threshold; "Noes, 5+ lit": every false no with five or more inputs lit.)

* **The settling errors are gone from the CNN.** Noes far above the
  threshold fell from 0.6% of answers (uncorrected) and 0.1% (corrected)
  to 1 and 7 in about 38,000.
* **What remains sits at the network's own margin.** About 1.8-2.0% of
  answers still differ from the model, nearly all at z = +-8, the closest
  any program comes to the threshold: the threshold's few steps of spread
  and drift.
* **With the settling fixed, the drift correction no longer pays.** The
  corrected run had more answers off the model than the uncorrected one
  (2.03% against 1.82%), mostly yeses at z = -8 and 39 beyond it: the
  correction, fitted by binary search with the inputs held, moves the CNN's
  biases a little too far. On 3 November it paid because it also made up
  for part of the settling error, which is now handled where it arises.
* **The score is the model's.** Both runs read 33 of 36, as the model does;
  each missed #4540 (a 7, read 9) and #4196 (a 5, read 3) as the model
  does, and #3808 (a 7, read 5 and 3), which the model reads right. On 36
  digits the score cannot tell the runs apart (78-97%); the answers can.

The earlier readings of a threshold "drift" mix both effects. Fitted over
the CNN's own questions, which switch inputs nearly every time, the drift
came out at 8.5 steps per lit input on 1 November; binary-searched flip
points, which change only the pots once the inputs have settled, see less.

## The drift, with the inputs held

| Measured | Method | Per lit input | Spread |
|---|---|---:|---:|
| 1 Nov | CNN traces and flip points (`sim.py fit`) | 8.5 steps | 11-14 |
| 3 Nov, afternoon | 300 flip points, robust fit | 2.6 | 2-7 |
| 3 Nov, evening, after recalibration | 300 flip points, robust fit | 2.2 | 2-5 |
| 3 Nov, the CYD at boot | 54 flip points, weights +-112 | 1.45 | 3.3 rms |

**The CYD measures it now** (`cyd/include/drift.h`): at boot after the pot
calibration, about 410 questions in 6 s; again before a CNN reading when
the last is over 15 minutes old; on `d` or `?D`. It fits the flip point to
the lit weights' size and the inputs lit, keeps the fit's median-trimmed
points, and the CNN moves each question's bias by it. It is held to model
boards in `cyd/test/drift_test.cpp`: within 2 steps of the true flip point
on CNN-like questions, with 2% of answers shorted to yes.

**What a correction is worth**, the 300 questions of both signs at 24 ms:

| | Against the model, \|z\| >= 17 |
|---|---:|
| uncorrected | 193 of 2,130 (9.1%) |
| corrected by the CYD's fit by lit count (2.2 a lit input) | 69 (3.2%) |
| corrected by its fit by size and lit count | 95 (4.5%) |

A correction helps, but it cannot fix an answer read before the board has
settled: its effect depends on how long the inputs were given.

**The pots themselves did not move.** The CYD's calibration (`calib.h`) was
run four times over the evening: 451-453 MATCH reads each time, every
weight within a step of zero at mid-scale and at -111 to -112 and +114
steps at codes 16 and 240, as at the first bring-up.

## What it costs

From the evening's corrected run, measured question by question
(`board.py`):

* **Latency** is steady: a question that changes the program and the inputs
  took 38 ms at the median, the 90th and the 99th percentile, 41 ms at
  worst over 96,088; one that changes only the inputs took 35 ms. A digit
  took 51 s at the median, 40 to 60 s, about 1,060 questions.
* **Relay operations**, 100 digits: 355,447 input-relay operations (each
  bit that changed: about 3,550 a digit, 400 a relay), 28,406 of K10,
  96,158 programs written. Set against the G6S-2's rated life from its
  datasheet, these give the board's wear.
* **Energy, worked out, not measured**: each lit input closes two relays
  (input and weight), each a 28.1 mA coil and a 3 mA LED at 5 V, and MATCH
  lit holds K10: 48.4 mJ a question, about 51 J a digit, at 3.97 inputs lit
  on average. Measuring the board's supply current through a run would
  replace this.

Raising the settling time to 96 ms would make a question that changes its
inputs about 119 ms, and a 12 x 12 reading about two minutes instead of 50 s.
With the second look instead, a reading took about 70 s.

## What it means for an IC

The point of the relay neuron is a standard cell big and slow enough to
watch, and its flaws are part of that: each is a flaw an IC has too, at a
scale that is hard to see on a chip.

| On the relay board | On an IC |
|---|---|
| The answer settles late when many inputs switch at once: up to 534 mA of coil current moves the analog rail and the comparator's reference | Simultaneous switching noise and IR drop: a path that meets timing for most inputs fails for the patterns that switch the most at once. The clock period, or the sense time, has to cover the worst pattern, not the typical one |
| The error is one-sided: a slow node only ever reads as no | Unequal rise and fall delays; in precharged (domino) logic and sense amplifiers only one transition is slow, so only it needs the margin |
| The fix: trust a yes, read a no again later | Timing-error detection by sampling twice (as in Razor flip-flops): a late transition is caught by a second, later sample, and only the rare late case pays for the wait |
| The threshold drifts with the inputs lit, and moves between days | Offset that depends on the operating point and drifts with temperature and age: analog and in-memory compute need calibration at power-up and again as they run, as the CYD now does |
| A network trained for the board as it is | Hardware-aware training for analog accelerators: the model learns the circuit's real behaviour instead of the ideal |
| A joint that seems to touch the summing node now and then: a few false yeses a thousand | An intermittent bridging fault: it passes a one-off test and shows only statistically, which is why repeatability is measured, not assumed |
| 38-73 ms and about 50 mJ a question | What CMOS removes: the same weighted sum in nanoseconds and picojoules, which is why relays are impractical for the job and useful only to see it |

## What it means, and what next

The relay neuron's computation is repeatable: in a session the same
question gets the same answer 99.7% of the time and the same drawing reads
the same digit every time; across sessions, with the board moved, 99.2-99.3%
of answers and 93-96% of digits held. Its errors were systematic and mostly
came from reading MATCH before the board had settled; the firmware now
reads a no again after a longer wait, which removed them from the CNN at
about 20 s a reading. What remains is the threshold's few steps of spread
at the network's own margin, and now and then a false yes that looks like
a joint touching the summing node.

That answers the question this report set out to answer, and it is as far
as the testing goes. The project's aim is a neuron built as a relay
standard cell, and what its flaws show about circuits in general; scoring
it on a thousand digits, or the 24 x 24 network on the relays, would cost
many hours of relay time and would not change those findings. Left open,
and worth doing only if the board's flaws are studied further:

* **A scope on the settling**: AVCC, the reference and the summing node
  while nine inputs switch, for the time constant, and whether a larger
  reservoir or a separate coil supply removes it - the relay version of
  decoupling an IC's supply.
* **The drift correction**, refitted or dropped now that the settling is
  handled where it arises.
* **The energy**, measured at the supply instead of worked out.
* **The joint** suspected of touching the summing node.

## Reproducing

```bash
python cnn/board.py NAME --port COM6 --digits 100 --trace DIR [--drift JSON] [--csv run.csv]
python cnn/board.py --report run.csv [LOG ...]      # accuracy, interval, confusion
python cnn/repeat.py compare TRACES_A TRACES_B      # two sessions, question by question
python cnn/repeat.py digits NAME --port COM6 --digits 20 --repeats 5 [--drift JSON]
python cnn/repeat.py questions --port COM6 [--signs mixed] [--correct] [--settle MS] [--slow MS]
g++ -std=c++17 -O2 -I cyd/include cyd/test/drift_test.cpp -o drift_test && ./drift_test
```

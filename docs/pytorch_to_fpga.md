# From PyTorch to FPGA: How a Trained Neuron Becomes a Circuit

This project teaches a tiny piece of artificial intelligence to recognise a
hand-drawn "0". It then turns what the AI learned into a real electronic
circuit, running on a chip called an FPGA.

This document explains how that happens, step by step, in plain language.
You don't need to know programming or electronics to follow it. Technical
details are kept in the "For the curious" notes, which you can skip without
losing the story.

![The app: a "0" drawn on the left, the neuron's decision in the middle](ui/overview.png)

---

## Contents

1. [The whole journey in one picture](#1-the-whole-journey-in-one-picture)
2. [The problem: is this drawing a "0"?](#2-the-problem-is-this-drawing-a-0)
3. [The idea: one artificial neuron](#3-the-idea-one-artificial-neuron)
4. [Teaching the neuron with PyTorch](#4-teaching-the-neuron-with-pytorch)
5. [From decimals to whole numbers](#5-from-decimals-to-whole-numbers)
6. [Describing the circuit: Verilog, written automatically](#6-describing-the-circuit-verilog-written-automatically)
7. [Wrapping it for a real board](#7-wrapping-it-for-a-real-board)
8. [Building the chip and talking to it](#8-building-the-chip-and-talking-to-it)
9. [How we know every step is right](#9-how-we-know-every-step-is-right)
10. [The design choices, and why](#10-the-design-choices-and-why)
11. [Beyond the "0": the same neuron, reprogrammable](#11-beyond-the-0-the-same-neuron-reprogrammable)
12. [Glossary](#12-glossary)
13. [Where it lives in the code, and how to run it](#13-where-it-lives-in-the-code-and-how-to-run-it)

---

## 1. The whole journey in one picture

```mermaid
flowchart TD
    A["1. Examples<br/>72 small drawings,<br/>each labelled '0' or 'not 0'"] --> B["2. Training in PyTorch<br/>the neuron adjusts its 9 weights<br/>and 1 bias until it gets them right"]
    B --> C["3. Check<br/>try all 512 possible drawings:<br/>512/512 correct"]
    C --> D["4. Whole numbers<br/>every weight x 4,096, rounded;<br/>check all 512 again"]
    D --> E["5. Verilog<br/>Python writes the circuit<br/>description automatically"]
    E --> F["6. Vivado<br/>turns the description into<br/>a configuration for the chip"]
    F --> G["7. CMOD A7 FPGA board<br/>the neuron is now real logic"]
    G --> H["8. Laptop sends drawings over USB,<br/>the board answers;<br/>compared with PyTorch: 512/512"]
```

| Stage | What happens | Tool | How we know it worked |
|---|---|---|---|
| Examples | A small set of drawings, each labelled | Python | Every label comes from one written rule |
| Training | The neuron learns its settings from the examples | PyTorch | It scores 100% on all 512 possible drawings |
| Whole numbers | The learned decimals become integers | Python | Still 100% on all 512 |
| Circuit description | Python writes Verilog with the numbers built in | Python | A circuit simulator agrees on all 512 |
| Chip build | Vivado turns the Verilog into a chip configuration | Vivado | It fits easily and meets its timing |
| Real board | The laptop sends drawings, the board answers | USB serial | The board agrees on all 512, answer *and* score |

The key point is that **the same numbers travel all the way through**.
Nobody retypes them at any stage, so nothing can quietly change along the
way.

---

## 2. The problem: is this drawing a "0"?

A drawing is reduced to a **3x3 grid**: nine squares, each either filled
(1) or empty (0). The squares are numbered like this:

```
 P0 P1 P2
 P3 P4 P5        P4 is the centre
 P6 P7 P8
```

In a 3x3 grid, a "0" is a **ring**: the eight border squares filled and the
centre empty.

```
 # # #
 # . #      the perfect "0"
 # # #
```

People draw carelessly, so the rule allows one gap in the ring. The full
rule is:

> **It is a "0" if at least 7 of the 8 border squares are filled, and the
> centre is empty.**

With nine squares that can each be on or off, there are only
2 x 2 x ... x 2 = **512 possible drawings**. That small number shapes the
whole project: every single possible input can be tested, at every stage,
rather than a sample. Of the 512, exactly **9** count as a "0" (the perfect
ring, plus the eight rings with one gap).

---

## 3. The idea: one artificial neuron

An artificial neuron is the simplest building block of AI. Think of it as a
**panel of nine judges**, one watching each square:

- Each judge has a **weight**, a number saying how strongly they vote. A
  positive weight votes "yes, it's a 0"; a negative weight votes "no".
- A judge only votes if their square is filled.
- The votes are added up, together with a fixed starting handicap, the
  **bias**.
- If the total is above zero, the verdict is **"0"**; otherwise **"not 0"**.

In one line:

```
score = (weights of the filled squares, added up) + bias
verdict = "0" if score > 0
```

**Why one neuron is enough here.** The rule can be written as exactly this
kind of vote. Give each border square +1, give the centre a big negative
vote, and ask for a total of at least 7. A rule that can be written as one
weighted vote with a cut-off is called *linearly separable*, and a single
neuron can represent any such rule. That is also why the hardware can be so
small: one neuron means nine weights, one adder and one comparison.

**The sigmoid.** The app also shows a "confidence" between 0% and 100%. It
comes from a function called the **sigmoid**, which squashes any score into
that range: a score of 0 becomes 50%, big positive scores approach 100%, and
big negative scores approach 0%. It helps people read the result, but as
section 5 shows, the hardware doesn't need it.

---

## 4. Teaching the neuron with PyTorch

### 4.1 What PyTorch is

**PyTorch** is a free toolkit, originally from Meta, that the AI industry
uses to build and train neural networks. Its key trick: after it
calculates a result, it can work out automatically which way to nudge each
setting to make the result better. That nudging is what "training" means.

This project uses PyTorch for a network with just one neuron. The same
method trains the huge networks behind modern AI.

### 4.2 The examples (the training set)

A neuron learns from **labelled examples**: drawings together with the
correct answer. This project uses **72 hand-picked drawings**. The label on
each one is worked out from the rule in section 2, so no label is a matter
of opinion.

| Family | How many | Label | Why it's there |
|---|---:|---|---|
| The perfect ring, and each ring with one gap | 9 | "0" | Every "0" there is |
| Rings with **two** gaps | 28 | not "0" | Trick questions: *almost* a "0", one square short |
| Rings with the centre filled | 9 | not "0" | Trick questions: the ring is there, but so is the centre |
| Everyday shapes: blank, single squares, bars, diagonals, corners, letters | 26 | not "0" | What people actually draw |

The set is small on purpose, but it is **not random**. It contains every
drawing that sits right on the edge of the decision: rings that just pass,
and rings that just fail. These near-misses are called **hard negatives**.
They teach the neuron the two things that matter, "enough border" and
"empty centre". Once it gets those right, it gets everything right.

### 4.3 The neuron in code

In PyTorch the whole neuron is one line: a *linear layer* with nine inputs
and one output. It holds nine weights and one bias. At the start they are
small random numbers, so the neuron is just guessing.

> **For the curious.** `RelayNeuron` in [model.py](../src/model.py) wraps
> `torch.nn.Linear(9, 1)`. Its `forward` returns the raw score
> `w . x + b` (called the *logit*), and `probability` applies the sigmoid
> for display.

### 4.4 How the learning works

Training is a loop, repeated **1,500 times**:

1. **Guess.** The neuron scores all 72 examples with its current weights.
2. **Measure how wrong it is.** A single number, the **loss**, summarises
   the mistakes. Confident wrong answers cost a lot; confident right
   answers cost almost nothing.
3. **Nudge.** PyTorch works out, for each of the ten settings, which
   direction would lower the loss, and moves each one a little that way.
4. **Repeat.**

Picture adjusting ten knobs while watching a "wrongness meter". You turn
each knob slightly in whichever direction makes the needle drop, again and
again, until the needle barely moves.

Four details make it work well:

- **Balancing the classes.** Only 9 of the 72 examples are "0"s. Left
  alone, the neuron could score 87% by always saying "not 0". So each "0"
  counts **7 times** as much in the loss (63 not-0s ÷ 9 zeros = 7), and both
  kinds of mistake matter equally.
- **Keeping the numbers small** (*weight decay*). A gentle penalty on big
  weights keeps the learned numbers modest and readable. That matters
  because every weight later becomes a physical constant in hardware.
- **Step size** (*learning rate*, 0.08). How far each knob turns per step:
  too big and it overshoots, too small and it crawls.
- **Repeatability** (*fixed random seed*, 7). The random starting weights
  are the same every run, so retraining gives exactly the same neuron,
  down to the last digit.

> **For the curious.** `NeuronTrainer.train` in [model.py](../src/model.py) uses
> `BCEWithLogitsLoss` (binary cross-entropy, with the sigmoid folded in for
> numerical stability) with `pos_weight = 7`, and the **Adam** optimiser
> (`lr=0.08`, `weight_decay=1e-3`). It trains *full-batch*: all 72 examples
> in every step, 1,500 epochs, seeded with 7.

### 4.5 What it learned

The loss fell from **1.23 to 0.289** over the 1,500 steps. (The app's
Neuron tab draws this curve; it is the evidence that the weights were
learned, not typed in.) Here are the numbers the neuron ended up with:

| Square | Weight | | Square | Weight | | Square | Weight |
|---|---:|---|---|---:|---|---|---:|
| P0 | +2.462 | | P1 | +2.461 | | P2 | +2.462 |
| P3 | +2.444 | | **P4 (centre)** | **−5.494** | | P5 | +2.444 |
| P6 | +2.462 | | P7 | +2.461 | | P8 | +2.462 |

**Bias: −15.466**

Divide everything by the average border weight (about 2.46), and a familiar
rule appears:

- each border square is worth **+1**;
- the centre is worth **−2.24**;
- the drawing must reach **6.29** to count as a "0".

So: at least 7 border squares (7 is the first whole number above 6.29), and
a filled centre cancels more than two border squares. **The neuron has
rediscovered the rule by itself**, from examples alone. Nobody told it
which square was the centre. The data pointed straight at it: nine of the
trick questions differ from a "0" only by a filled centre.

It even found the symmetry of the problem: the eight border weights are
equal to within 0.76%. They are not *exactly* equal, which is the
fingerprint of learning rather than hand-writing.

### 4.6 Checking it: every possible drawing

The neuron is then tested on **all 512 possible drawings**, not just the
72 it learned from. It gets **512 out of 512** right.

Some worked examples (score = weights of the filled squares + bias):

| Drawing | Filled squares | Score | Confidence | Verdict |
|---|---|---:|---:|---|
| Perfect ring | 8 border, no centre | +4.19 | 98.5% | "0" |
| Ring with one gap | 7 border | +1.73 | 84.9% | "0" |
| Ring with two gaps | 6 border | −0.73 | 32.5% | not "0" |
| Solid block | 8 border + centre | −1.30 | 21.4% | not "0" |
| Diagonal | 2 corners + centre | −16.04 | ~0% | not "0" |
| Blank | nothing | −15.47 | ~0% | not "0" |

The closest call over all 512 drawings is 0.70 away from the threshold, a
comfortable margin, which matters in the next step.

### 4.7 Saving it

The trained weights, the loss curve and the accuracy are saved in
`models/relay_neuron.pt`, a PyTorch *checkpoint*. The app loads it at start-up
instead of retraining, and the file is kept in the repository so the FPGA
build and the app always use the same neuron.

---

## 5. From decimals to whole numbers

### 5.1 Why

Numbers like 2.4620 are convenient on a computer, but decimal arithmetic
is expensive in hardware. Whole-number (integer) arithmetic is cheap, fast
and exact. So before building the circuit, every number is converted to an
integer.

### 5.2 How

Multiply every weight and the bias by **4,096** (that is 2¹²), and round:

| | Decimal | x 4,096, rounded |
|---|---:|---:|
| Border weight (P0) | +2.4620 | **+10,084** |
| Centre weight (P4) | −5.4941 | **−22,504** |
| Bias | −15.4655 | **−63,347** |

It's like switching from metres to tenths of a millimetre, so every length
becomes a whole number. The largest rounding error on any weight is
**0.0001**, far smaller than the 0.70 closest call. As a check, the
whole-number version is run on all 512 drawings: **512/512**, the same
answers as PyTorch.

> **For the curious.** This format is called **Q4.12 fixed point**: 12 bits
> after the binary point, since 4,096 = 2¹². Each weight fits in a 17-bit
> signed number, and the running total (the *accumulator*) is given 21 bits,
> enough headroom that adding nine weights and the bias can never overflow.
> `quantise()` and `FixedPointModel` in [model.py](../src/model.py) do this and
> re-check all 512 inputs.

### 5.3 The sigmoid disappears

Remember the confidence: the sigmoid turns a score into a percentage, and
**a score above 0 always means a confidence above 50%**. So asking "is the
confidence over 50%?" is exactly the same question as "is the score above
zero?". The hardware only has to look at whether the total is positive or
negative, which in binary is a single bit (the *sign bit*). The sigmoid
isn't built at all. It's still shown in the app, because people like
percentages.

For example, the perfect ring's score is +4.19. On the chip, that same
score is the whole number **+17,165** (which is 4.19 x 4,096). It's
positive, so the answer is "0".

---

## 6. Describing the circuit: Verilog, written automatically

### 6.1 What Verilog is

An FPGA is configured from a description of a circuit, written in a
**hardware description language**. This project uses **Verilog**. Verilog
reads a bit like code, but it describes *wiring*, not a list of
instructions: which signals connect to what, and what gets stored when the
clock ticks.

### 6.2 Python writes it

Nobody types the Verilog for the neuron. **Python writes it from the
trained numbers**, in [model.py](../src/model.py). The result is
[fpga/src_main/relay_neuron.v](../fpga/src_main/relay_neuron.v). Here is the
heart of it, lightly trimmed:

```verilog
// learned constants (one per square), baked in by Python
localparam signed [16:0] W0 =  17'sd10084;   // P0  ~ +2.4619
localparam signed [16:0] W4 = -17'sd22504;   // P4  ~ -5.4941 (the centre)
...
localparam signed [20:0] BIAS = -21'sd63347;

// add up the weights of the filled squares, plus the bias
wire signed [20:0] sum_next = BIAS
                   + (pixel[0] ? W0 : 0)
                   + (pixel[1] ? W1 : 0)
                   ...
                   + (pixel[8] ? W8 : 0);

// on the clock tick: store the score and the verdict (score > 0)
is_zero <= (sum_next > 0);
```

Written out as a circuit:

```mermaid
flowchart LR
    P["9 input squares<br/>(0 or 1 each)"] --> S["9 switches:<br/>square filled?<br/>pass its weight,<br/>else pass 0"]
    S --> A["adder:<br/>weights + bias"]
    A --> C["sign check:<br/>score > 0 ?"]
    C --> R["result stored<br/>on the clock tick"]
    R --> O["is_zero<br/>(1 = it's a '0')"]
```

Three points about this design:

- **No multiplication is needed.** Each input is only 0 or 1, and
  "weight x 1" is the weight while "weight x 0" is nothing. So each weight
  just goes through a simple switch. Multipliers are among the most
  expensive things on a chip, and this design uses none.
- **It all happens at once.** The nine switches and the adder work in
  parallel, as wires and gates. There's no step-by-step program.
- **It can't drift from the model.** The Verilog is generated from the
  saved weights. Retrain the neuron, re-export, and the circuit follows.
  Section 9 describes a check that catches a forgotten re-export.

---

## 7. Wrapping it for a real board

The neuron by itself is just a calculator with no way to receive a drawing
or send back an answer. [fpga_export.py](../src/fpga_export.py) builds everything
around it and writes a complete project in one go:

```
python src/fpga_export.py --out fpga
```

| File | What it's for |
|---|---|
| `src_main/relay_neuron.v` | The neuron, with the learned numbers built in (section 6) |
| `src_main/relay_neuron_top.v` | The "top level": connects the neuron to the serial link, lights and buttons |
| `src_main/uart_rx.v`, `uart_tx.v` | Receive and send bytes over the USB serial link |
| `constraints/relay_neuron_top.xdc` | Which physical pin of the chip each signal uses |
| `scripts/config.tcl` | Project settings for the build (board, files, top module) |
| `testbench/...` | Simulations that check the design before it goes on a chip (section 9) |
| `README.md` | The board's own instructions, with the current weights |

The board is a **Digilent CMOD A7-35T**: a small board, about the size of a
stick of gum, carrying an AMD (Xilinx) Artix-7 FPGA, a 12 MHz clock and a
USB connection.

### 7.1 The conversation between laptop and board

The laptop and the board talk over USB using a deliberately tiny
**protocol**, a fixed pattern of bytes.

**Laptop → board, 3 bytes:**

| Byte | Meaning |
|---|---|
| `0xAA` | "Here comes a drawing" (a fixed start marker) |
| squares P0-P7 | one bit per square |
| square P8 | the ninth square |

**Board → laptop, 6 bytes:**

| Byte | Meaning |
|---|---|
| `0x55` | "Here comes an answer" |
| verdict | 1 = "0", 0 = not "0" |
| score (3 bytes) | the full whole-number score, e.g. +17,165 |
| checksum | a simple fingerprint of the reply, to catch garbled bytes |

The board sends back **the score, not just the verdict**. That lets the
laptop check the chip's *arithmetic* against the model, not merely its
yes/no. A wrong weight could still happen to give the right yes/no on a
given drawing, but it would give the wrong score.

### 7.2 The top level: a small state machine

The top level works like a receptionist following a script, one step at a
time:

```mermaid
stateDiagram-v2
    [*] --> Wait
    Wait --> ReadSquares0to7: received 0xAA
    ReadSquares0to7 --> ReadSquare8: next byte
    ReadSquare8 --> Compute: next byte
    Compute --> Reply: the neuron's result is ready
    Reply --> Wait: all 6 bytes sent
    Wait --> Compute: self-test button pressed
```

It also drives the lights. The RGB LED turns **green for a "0"** and **red
for anything else**. The self-test button classifies the perfect ring on its
own, so the board can be tested with no laptop attached (it should go
green). A power-on reset means the design starts cleanly without a button
press.

---

## 8. Building the chip and talking to it

### 8.1 Building

**Vivado**, AMD's chip design software, reads the Verilog and works out how
to arrange the FPGA's internal building blocks to become this circuit. It
then produces a **bitstream**, the file that configures the chip. The
project follows the layout of **VivadoForge**, a build template, so one
script builds it.

On the CMOD A7, the whole design is tiny:

| | Used | Available | |
|---|---:|---:|---:|
| Logic blocks (LUTs) | 212 | 20,800 | 1.0% |
| Storage cells (registers) | 195 | 41,600 | 0.5% |

**Timing.** The chip's clock ticks every 83.3 nanoseconds (12 MHz). The
neuron's logic settles in **10.2 ns**, leaving 73 ns spare. The same logic
could run about eight times faster; the board's clock is the only limit.

### 8.2 Loading it

The bitstream can be sent to the chip over USB, but then it's forgotten
when the board is unplugged. It can instead be written to the board's
**flash memory**, and the chip loads itself from there at power-on. Two
practical traps are documented in the [project details](details.md#making-it-survive-a-power-cycle).
Vivado fails if the project sits in a deep folder. And this board's flash
chip is a different make (Macronix) from the one Digilent documents.

### 8.3 Talking to it: `fpga_link.py`

[fpga_link.py](../src/fpga_link.py) is the laptop's side of the conversation. It
packs a drawing into the 3-byte request, sends it, and unpacks the 6-byte
reply. One classification takes about **2 ms** there and back. Almost all
of that is the USB serial link; the chip's own answer takes a fraction of a
microsecond.

> **For the curious.** The board's USB chip (an FTDI FT2232H) holds
> received bytes for up to 16 ms before passing them on. `fpga_link` lowers
> that *latency timer* to 1 ms, which is the difference between about 16 ms
> and about 2 ms per classification. Digilent's driver also creates no COM
> port for this link, so `fpga_link` talks to FTDI's D2XX driver directly.

**In the app**, the FPGA tab connects to the board. From then on, every
classification runs on the real chip as well as in the simulation, and the
two answers are shown side by side: `SIM "0" = HW "0"`.

---

## 9. How we know every step is right

Each stage is checked against the one before it, and because there are
only 512 possible drawings, "tested" means **tested on every one of them**.

| # | What is checked | Against | How | Result |
|---|---|---|---|---|
| 1 | The trained PyTorch neuron | The written rule | `python main.py --self-test` | 512/512 |
| 2 | The whole-number version | The PyTorch neuron | `python main.py --self-test` | 512/512 |
| 3 | The Verilog neuron, in a circuit simulator | Answers written by Python | Icarus Verilog on `tb_relay_neuron.v` | 512/512 |
| 4 | The whole board design, through its serial pins, in simulation | The same Python code that talks to the real board | `python fpga/scripts/protocol_check.py` | 24/24 frames |
| 5 | **The real chip**, loaded from flash | The whole-number model: verdict **and** score | `python src/fpga_link.py --sweep` | **512/512** |
| 6 | The Verilog numbers on disk | The live PyTorch neuron, every time the app starts | The app's storyboard ("Verilog 512/512") | catches a forgotten re-export |

Some notes on these checks:

- **Checks 1 to 3 need no hardware.** Check 3 uses a free circuit simulator
  (Icarus Verilog) that behaves like the real chip, clock tick by clock
  tick. It compares the circuit against a list of the 512 correct answers
  that Python wrote.
- **Check 4 tests the conversation, not just the maths.** It feeds the
  simulated board the exact bytes the real laptop software would send, bit
  by bit through its serial pins, and decodes the replies with the same
  software. So the laptop code and the chip design are checked against each
  other rather than against two separately written specifications.
- **Check 5 is the one that matters most**, because it's the real
  hardware. Comparing the full score, not just the yes/no, means a wrong
  number baked into the chip cannot hide.
- **Check 6** guards the workflow. If someone retrains the neuron but
  forgets to re-export the Verilog, the app spots the mismatch at start-up.

---

## 10. The design choices, and why

| Choice | Why |
|---|---|
| **A 3x3 grid and one neuron** | Small enough to test every possible input, and simple enough to build as a circuit, and even from relays elsewhere in this project |
| **A small, hand-picked training set** | It covers exactly the drawings on the edge of the decision, so the neuron learns the right boundary and gets all 512 right |
| **Extra weight on the rare "0"s** | Otherwise "always say no" scores 87% and the neuron learns nothing useful |
| **Weight decay** | Keeps the learned numbers small and readable, since each becomes a physical constant |
| **A fixed random seed and a saved checkpoint** | The same neuron every time, in the app, on the chip and in the documents |
| **Whole numbers (fixed point)** | Integer adders are cheap and exact; the rounding error is thousands of times smaller than the closest decision |
| **No sigmoid in hardware** | "Confidence over 50%" is the same question as "score above 0", a single bit |
| **No multipliers** | The inputs are 0 or 1, so a switch replaces each multiplication |
| **Verilog generated from the model** | The chip can't drift from what was trained |
| **The board returns its score** | Checks the arithmetic, not just the answer |
| **Every stage tested on all 512 inputs** | With so few possible inputs, there's no need to rely on samples |

---

## 11. Beyond the "0": the same neuron, reprogrammable

The same PyTorch neuron, `RelayNeuron`, is reused for the rest of the
project, with one difference: the weights end up as **adjustable settings**
instead of being built into the chip.

- **Any digit, from real handwriting.**
  [digits.py](../src/digits.py) trains one neuron per digit (0-9) on **MNIST**, a
  standard collection of 70,000 handwritten digits. Each image is shrunk to
  the same 3x3 grid, or to nine measured features. Because there are still
  only 512 possible inputs, the 70,000 images collapse into a table of how
  often each pattern was each digit, and training runs on that table. The
  training loop is the same as above, with two changes: the loss balances
  the digit against the other nine, and the bias is kept below zero so an
  empty canvas never counts as a digit.
- **Settings instead of built-in numbers.** The weights become twelve
  settings for three *digital potentiometers* (electronically adjustable
  resistors) on a relay board, rounded so no input can land too close to
  the threshold. Switching digits means writing twelve new settings, not
  rebuilding a chip. The same approach trains the Flappy Bird programs
  (see the [project details](details.md#flappy-the-neuron-deciding-every-frame)).
- **The FPGA's second job.** Before the relay board was built, the same
  CMOD A7 board ran a *different* design, [fpga_cyd/](../fpga_cyd), that
  pretends to be the whole relay board: the potentiometers, the relays with
  their real switching times, and the decision. The touchscreen controller
  (an ESP32 "CYD") can't tell it apart from the real thing. The relay board
  now exists and runs, and the FPGA version is kept as a reference that
  always answers exactly as the model does. See
  [hardware_mapping.md](hardware_mapping.md) and
  [simulation_report.md](simulation_report.md).
- **Many neurons from one.** The same reprogrammable neuron, asked one
  question at a time, runs a whole convolutional network: about 1,100 to
  3,000 questions to read one digit. See [cnn/README.md](../cnn/README.md).
- **A chip of its own.** The same neuron is also designed as a custom CMOS
  chip, not just configured into an FPGA. All 69 programs reduce exactly to
  4-bit weights. One reprogrammable neuron is laid out once, in a 0.35 µm
  process, and ten copies of it go on a chip that loads its programs over
  I2C. It is simulated and verified down to the transistors, but not
  fabricated. See [asic/README.md](../asic/README.md).

---

## 12. Glossary

| Term | Meaning |
|---|---|
| **Artificial neuron** | A tiny decision-maker: adds up weighted inputs and says yes if the total is above zero |
| **Weight** | How strongly one input pushes the decision; positive for yes, negative for no |
| **Bias** | A fixed starting handicap added to every total; sets how much evidence is needed |
| **Score** (logit) | Weights of the active inputs plus the bias, before any squashing |
| **Sigmoid** | Turns a score into a 0-100% confidence; above 0 always means above 50% |
| **PyTorch** | A software toolkit for building and training neural networks |
| **Training** | Repeatedly adjusting the weights so the answers on known examples improve |
| **Loss** | A single number measuring how wrong the current answers are; training pushes it down |
| **Gradient descent** | Nudging each weight in the direction that lowers the loss |
| **Adam** | A popular, reliable way of choosing the size of those nudges |
| **Epoch** | One pass over all the training examples |
| **Hard negative** | A "no" example that is very close to a "yes", used to teach the boundary |
| **Checkpoint** | A saved file of the trained weights (`relay_neuron.pt`) |
| **Fixed point** | Storing decimals as whole numbers by agreeing on a scale (here, x 4,096) |
| **Accumulator** | The running total inside the chip |
| **FPGA** | A chip whose internal wiring can be configured to become almost any digital circuit |
| **Verilog** | A language for describing digital circuits |
| **LUT** | Look-up table: the FPGA's basic building block of logic |
| **Register** | A one-bit memory cell that updates on each clock tick |
| **Clock** | The steady tick that paces a digital circuit (here 12 million ticks a second) |
| **Vivado** | AMD's software that turns Verilog into a chip configuration |
| **Bitstream** | The file that configures the FPGA |
| **UART / serial** | A simple way to send bytes one bit at a time, here over USB |
| **Protocol** | The agreed pattern of bytes the laptop and the board exchange |
| **Checksum** | A small number calculated from a message, to detect corruption |
| **Testbench** | A simulation that feeds a circuit inputs and checks its outputs |
| **Flash memory** | Storage that keeps its contents with the power off |

---

## 13. Where it lives in the code, and how to run it

| File | Role in this story |
|---|---|
| [model.py](../src/model.py) | The examples and the rule (`build_training_set`, `is_zero_pattern`), the neuron (`RelayNeuron`), training (`NeuronTrainer`), the step-by-step trace (`NeuronInference.trace`), whole numbers and Verilog generation (`quantise`, `FixedPointModel`) |
| `models/relay_neuron.pt` | The saved, trained neuron |
| [fpga_export.py](../src/fpga_export.py) | Writes the whole FPGA project around the generated neuron |
| [fpga/](../fpga) | The generated project: Verilog, pin map, build settings, testbenches ([fpga/README.md](../fpga/README.md)) |
| [fpga_link.py](../src/fpga_link.py) | The laptop's side of the conversation with the board, and the 512-drawing sweep |
| [fpga/scripts/protocol_check.py](../fpga/scripts/protocol_check.py) | Simulates the whole board design through its serial pins |
| [main.py](../main.py) | Starts the app; `--self-test` runs the software checks |

```bash
python src/model.py                   # train from scratch, print what was learned, save relay_neuron.pt
                                     # (the fixed seed makes it identical to the saved one)
python main.py --self-test            # checks 1 and 2 (and more), no hardware needed
python src/fpga_export.py --out fpga  # write the FPGA project from the trained neuron

cd fpga/testbench                     # check 3: the Verilog in a circuit simulator
iverilog -g2005 -o tb.vvp tb_relay_neuron.v ../src_main/relay_neuron.v && vvp tb.vvp

python fpga/scripts/protocol_check.py          # check 4: the whole design, through its pins
python src/fpga_link.py --port ftdi:<serial>B --sweep   # check 5: the real board, all 512
```

For the rest of the project, see the [README](../README.md).

# CYD Hardware Mapping: to the FPGA, or to the Relay Board

The CYD (ESP32-2432S028R, resistive touch) connects to **either** the CMOD A7
FPGA **or** the reprogrammable relay board, with the same five wires. The
FPGA is a stand-in for the relay board: it answers to the same I2C
addresses, holds the same registers, runs the same relay timing and drives
the same readback. So the pin map below is the relay board's connector, and
the FPGA column is where each of those signals lands on the CMOD A7.

The relay board is built, and one difference between the two needs a
different firmware build:

| Board | Build the CYD firmware with | Why |
|---|---|---|
| The relay board | `pio run -t upload` (the default, `POT_P1_P2_SWAPPED=1`) | on the board, channels 1 and 2 of each MCP4461 are wired with their ends the other way round, so the firmware mirrors their codes (`256 - c`) |
| The CMOD A7 | add `-D POT_P1_P2_SWAPPED=0` to `build_flags` | the emulator models the pots as designed |

> **Power, on the relay board as built.** J1 pin 4 carries the board's 5 V
> to the CYD's VIN, not the CYD's 3.3 V to the board as in the table below.
> Never plug the CYD into USB while that wire is connected: the two 5 V
> supplies back-feed each other through the CYD, and that burnt one. Unplug
> the J1 5 V wire before flashing or opening a serial monitor.

```mermaid
flowchart LR
    subgraph CYD["CYD (ESP32-2432S028R)"]
        CN1["CN1<br/>GND, IO22, IO27, 3.3V"]
        P3["P3<br/>GND, IO35, IO22, IO21"]
    end

    subgraph FPGA["CMOD A7-35T: relay board emulator"]
        JA["Pmod JA<br/>JA1 SDA, JA2 SCL, JA3 MATCH_N<br/>JA5 GND, JA6 3.3V"]
        LEDS["RGB LED: green = match, red = no match"]
    end

    subgraph RELAY["Relay board (digipot build)"]
        J1["J1<br/>1 GND, 2 SDA, 3 SCL, 4 3V3, 5 MATCH"]
    end

    CN1 -- "IO22 = SDA" --> JA
    CN1 -- "IO27 = SCL" --> JA
    JA -- "MATCH_N" --> P3
    CN1 -. "the same wires,<br/>relay board instead" .-> J1
    J1 -. "MATCH" .-> P3
    JA --> LEDS
```

---

## 1. The pin map

| Signal | CYD pin | CYD connector | FPGA: CMOD A7 | Relay board | Direction | Notes |
|---|---|---|---|---|---|---|
| **GND** | GND | CN1 (or P3) | Pmod **JA pin 5** (GND) | **J1 pin 1** | common | Always connect this first. The only power connection between the boards |
| **SDA** | **GPIO 22** | CN1 | Pmod **JA pin 1**, FPGA pin **G17** | **J1 pin 2** (SDA_3V3) | both ways | I2C data, open-drain, 3.3 V |
| **SCL** | **GPIO 27** | CN1 | Pmod **JA pin 2**, FPGA pin **G19** | **J1 pin 3** (SCL_3V3) | CYD to board | I2C clock, 3.3 V, 100 kHz |
| **3.3 V** | 3.3V | CN1 | **not connected** | **J1 pin 4** (3V3) | CYD to board | Relay board only: powers the level shifter's 3.3 V side and the MATCH pull-up. Never tie it to the CMOD's 3.3 V |
| **MATCH** | **GPIO 35** | P3 | Pmod **JA pin 3**, FPGA pin **N18** | **J1 pin 5** (MATCH) | board to CYD | **Low = match.** GPIO 35 is input-only with no internal pull-up: the board must drive it or pull it up |

**CYD connectors.** CN1 and P3 are the small 4-pin JST 1.25 mm sockets on the
CYD. They are usually silkscreened `GND IO22 IO27 3.3V` (CN1) and
`GND IO35 IO22 IO21` (P3). **Check the silkscreen on your board**, because the
order varies between CYD batches. Two warnings about P3:

* **Leave P3's IO21 unconnected.** GPIO 21 is the display backlight.
* **P3's IO22 is the same net as CN1's IO22 (SDA).** Use it for SDA or leave
  it; never connect anything else to it.

**Pmod JA on the CMOD A7** (the 2x6 header), top row facing up:

```
 pin:   1     2     3     4     5     6
       SDA   SCL  MATCH   -    GND  3.3V      (JA7-JA12 unused)
       G17   G19   N18   L18
```

### Pull-ups

| Line | To the FPGA | To the relay board |
|---|---|---|
| SDA, SCL | **Fit 4.7 kOhm from each to Pmod JA pin 6 (3.3 V).** The FPGA's internal pull-ups are enabled as a fallback, and the ESP32 adds its own weak ones, but together they are too weak for a clean bus over a cable | Nothing to add: the level shifter module (U10) has pull-ups on its 3.3 V side, and R18/R19 pull the 5 V side |
| MATCH | Nothing: the FPGA drives it high and low (push-pull) | Nothing: R20 (10 kOhm) pulls it to the CYD's 3.3 V, and K10's spare contact grounds it |

### Power

* **CYD:** from its own USB port.
* **CMOD A7:** from its own USB port.
* **Relay board:** a regulated 5 V adapter into J2, the barrel jack. It takes only 3.3 V from the CYD, for the
  logic side of the level shifter.

Connect **ground only** between the CYD and the CMOD. Two 3.3 V regulators
must never be tied together.

---

## 2. What travels on the wires

The protocol is the same whatever is on the far end. The CYD firmware
([cyd/include/board.h](../cyd/include/board.h)) and the FPGA
([fpga_cyd/src/](../fpga_cyd/src)) both implement it.

| Address | Device (relay board) | What the host writes |
|---|---|---|
| `0x20` | MCP23017 (U3) | `IODIRA = 0x00`, `IODIRB = 0xFE` once at start-up; then each frame as `GPIOA` (P0-P7) and `GPIOB` bit 0 (P8), in one transaction starting at register `0x12` |
| `0x2C` | MCP4461 (U5) | Wipers W1-W4: command `reg << 4 \| D8`, then D7..D0, for volatile wiper registers `00h 01h 06h 07h` |
| `0x2D` | MCP4461 (U6) | Wipers W5-W8 |
| `0x2E` | MCP4461 (U7) | Wiper W9 and the bias channels BC, BM, BF |

The CYD reads each wiper back after writing it: a read command
`reg << 4 | 0x0C`, a repeated START, then two bytes. A program is accepted only
when all twelve read back.

**Calibration.** Real MCP4461 pots are off at their ends by a few LSB, enough
to flip a few percent of decisions. So when the CYD finds the board, it first
measures every pot channel through MATCH (about 440-460 reads, ~7 s,
[cyd/include/calib.h](../cyd/include/calib.h)). From then on it corrects every
program on its way to the pots. The FPGA gives its emulated pots the same kind
of end errors (`pot_errors.vh`, from `pot_errors.py`), so the calibration has
something to remove.

**A classification**, as the CYD does it and as the LTspice run simulated it:

1. Present a blank frame (`GPIOA = GPIOB = 0`) and wait 30 ms, so every relay
   has released.
2. Present the nine bits: the pixels in 3x3 mode, the nine features in FEAT
   (P*i* carries feature F*i*; the board cannot tell the difference).
3. Wait 40 ms. The relay ranks need 12.18 ms: input relays 4.09 ms, weight
   relays 4.00 ms, output relay 4.09 ms. The FPGA models the same operate and
   release times.
4. Read MATCH: low means the output relay K10 pulled in.

Then the board is **parked**: every input released and every pot at code 0,
so the summing node sits near 0 V, far under the comparator's 2.5 V. The
answer stays on the screen. Releasing the inputs alone would leave the node
at the program's bias, and the comparator has no hysteresis, so a bias a
few steps from the threshold would leave K10 chattering. Every screen parks
the board when it finishes, and loads its own program when it starts.

**A scan** (SCAN) presents the nine features the same way, steps 1-3, and
then holds them: for each digit in turn it loads that digit's program into
the pots, reads all twelve wipers back, and reads MATCH once K10 has settled
(at least 10 ms, then 3 ms without a change). If
more than one digit matched, each head-to-head between them is loaded and
read the same way.

The games use the same writes without the blank frame. Snake presents a
move's nine facts once and waits 40 ms, then for each of its two questions
loads a program into the pots and reads MATCH once K10 has settled. Flappy Bird
presents the nine facts only when they change, waits 24 ms, and otherwise
reads MATCH as it stands.

---

## 3. The FPGA's controls and lights

| | Meaning |
|---|---|
| **RGB LED** | **Green: match. Red: no match.** This mirrors K10 and the relay board's lamp |
| LED0 (green) | I2C traffic: flashes on every transaction |
| LED1 (green) | On: the host has configured the pixel pins. Blinking: standalone demo |
| **BTN0** | Reset: every register back to power-up (pots at mid-scale, pixels off) |
| **BTN1** | **Standalone demo, no CYD needed.** Each press loads the next digit's program (the 3x3 pixel programs) with a shape that should match, then one that should not, so the RGB LED alternates green and red through all ten digits. Any I2C write from a host ends the demo |
| USB-UART | One line per settled frame and per program change, at 115200 baud. `python fpga_cyd/scripts/monitor.py` decodes them: it names each program's digit and mode, and shows a frame as a 3x3 picture or as the names of the lit features. A program it does not know - a Snake or Flappy Bird program - shows as a custom program, and its frames as a 3x3 picture |

---

## 4. Bring-up, step by step

1. **Build the FPGA** once per checkout, from a short directory with no
   spaces, for Vivado's sake. The outputs land in `fpga_cyd/build/`, which git
   ignores, so a fresh clone has no bitstream. The input modes and the games
   left the RTL alone, but PR #14 changed it: the pots gained the MCP4461's
   end errors (`POT_ERRORS = 1` in `cyd_neuron_top.v`; 0 gives ideal pots),
   and the BTN1 demo got new codes. A bitstream built before PR #14 has ideal
   pots, and the CYD's calibration then has nothing to correct.

   ```powershell
   mkdir C:\vcyd; cd C:\vcyd
   vivado -mode batch -source "<repo>\fpga_cyd\scripts\build.tcl"
   ```

2. **Load it** with the CMOD on USB: `scripts\program.tcl` (volatile, about
   10 s) or `scripts\flash.tcl` (survives power-off).
3. **Test it alone:** press BTN1 repeatedly. The RGB LED should alternate
   green and red, and `monitor.py` prints each program and frame.
4. **Wire the CYD** as in section 1. Connect GND first, and fit the two
   4.7 kOhm pull-ups to JA6.
5. **Flash the CYD:** `cd cyd; pio run -t upload`, with
   `-D POT_P1_P2_SWAPPED=0` added to `build_flags` in `platformio.ini` for
   the FPGA (see the top of this page). (On Windows, if the
   upload stops with a `UnicodeEncodeError`, set `PYTHONIOENCODING=utf-8`
   first; PlatformIO still prints SUCCESS when that happens, so check that
   each section says "Hash of data verified".) On boot its serial log
   (`pio device monitor`) should say
   `feature sensor: ... bits 110011000 ...` (the boot check of the feature
   code; `python src/features.py --ring` prints the same bits and values),
   `board: MCP23017 ok, pots ok ok ok`, then, after the screen has said
   "calibrating the pots through MATCH (~7 s)",
   `calibration: done, ... MATCH reads, ... ms, 0 part(s) not measured` with
   each channel's measured error, and
   `program "0" (FEAT): 12/12 wipers read back`.
6. **Use it.** The right-hand column is MODE across the top, the digits
   0-9 in two columns, then CLR and GO at the bottom.
   * The CYD starts on **CNN** (README, "CNN: the relay CNN, on the
     CYD"). Draw a digit and tap **GO**: the CYD reads it with the whole
     relay CNN, about 1,100 questions, drawing each layer as the board
     answers. **FREEZE** holds the run, the relays as they stand; **CLR**
     ends it.
   * **MODE** once reaches **SCAN** (README, "SCAN: one neuron reads any
     digit"). Draw any digit, anywhere, then tap **GO**: the ten digit
     programs take turns on the pots, 0 first, and each digit's button turns
     green for a match or red for no. If more than one matched, head-to-head
     programs settle it: both buttons amber, then the winner green. The
     FPGA's RGB LED follows each answer. Here the digits are the readout,
     not a selector.
   * On 3x3 and FEAT, tap a digit (0-9) to reprogram the board for that
     digit.
   * Draw in the square, then tap **GO**. The selected digit's button and the
     FPGA's RGB LED turn green for a match, red for no match.
   * **CLR** clears the drawing.
   * **MODE** cycles **SCAN** -> **CNN** -> **3x3** -> **FEAT** ->
     **SNAKE** -> **FLAPPY** -> **LIFE** -> **CONV** -> **LEARN** ->
     **XOR** -> **TTT** -> SCAN. Between 3x3
     pixels and FEAT, the nine features (see
     [feature_extraction.md](feature_extraction.md)), it reprograms the board
     with the same digit's program for that mode. In FEAT, draw anywhere, at
     any size; the strip under the canvas lights the nine inputs.
   * **SNAKE**: the board plays Snake (README, "SNAKE: the neuron in a
     control loop"). **START/STOP** runs or pauses it, **RESET** starts a new
     game (a game that loops ends itself after 384 moves without food),
     **AI/YOU** hands the steering to you - tap where the head should go -
     and the next button cycles the profile. Each move clicks the input
     relays once and K10 up to twice; the serial log prints the nine bits,
     each question, the board's answers and the move. When a game ends,
     stops or is left with MODE, the board is parked.
   * **FLAPPY**: the board plays Flappy Bird (README, "FLAPPY: the neuron
     deciding every frame"). Entering it writes the profile's
     trained program to the pots and reads it back (`12/12 pots` on the
     panel). **START/STOP** flies or pauses, **RESET** starts a new game,
     **AI/YOU** hands the flapping to you - tap the field to flap - and the
     next button cycles SAFE, CALM and EAGER. A frame runs every 50 ms; when
     the nine facts change, the CYD presents them and waits 24 ms for the
     relays before it reads MATCH, so the input relays click on about half
     the frames. The panel says whether the board has matched the model on
     every frame, and the serial log prints any frame where it did not and
     each game's score. The board flies only on a program that read back
     12/12; if the pots or the MCP23017 stop answering, the panel says
     `model only`, the model flies on, and the CYD looks for the board again.
   * **Hold GO for 1 s** to run a self-test: all 512 frames, board against
     model, for the current mode's program (on FLAPPY, hold START: the
     current profile's). It prints `512/512 agree` when the wiring and the
     board are right. On SCAN it holds each frame while every question a
     scan would ask of it goes to the board - the ten programs and any
     head-to-heads - and prints `5363/5363 agree` after about two minutes. On a Flappy program that read back short it runs
     anyway, with `only N/12 pots read back` over the bar, so the inputs
     that disagree point at the bad pot.
   * **LIFE**, **CONV**, **LEARN**, **XOR** and **TTT** each run one more
     demonstration on the same panel (README, "LIFE, CONV, LEARN, XOR and
     TTT"). **CNN** sends a drawing to the PC, which reads it on the relays
     through the CYD's host link ([cnn/README.md](../cnn/README.md#the-host-link)).
   * **Hold MODE for 1 s** on any screen for ALL STOP: whatever runs stops
     and the board parks. MODE turns red while it is held.
   * The serial monitor presses the same buttons: `m` MODE, `g` GO or
     START/STOP, `n` CLR or RESET, `a` AI/YOU, `p` profile, `0`-`9`; `t`
     runs the self-test (a held GO), `f` flaps when YOU fly, and `s` is ALL
     STOP. Lines starting with `?` are the PC's host link.

If touches land mirrored, change `SCREEN_ROTATION` and `TOUCH_ROTATION` to 3
at the top of `cyd/src/main.cpp`.

If the CYD finds no board, it still works as a model-only classifier and says
so on screen, and it keeps looking every 2 s, so the board can be wired up
after boot. When nothing answers it also repeats the probes with SDA and SCL
exchanged: if the board answers that way, the screen says to swap the GPIO22
and GPIO27 wires. The serial log reports what MATCH reads, which shows
whether ground and the readback wire are connected.

---

## 5. Swapping the FPGA for the relay board

Move the same wires from Pmod JA to J1, one for one:

| Wire | From Pmod JA | To J1 |
|---|---|---|
| GND | pin 5 | pin 1 |
| SDA (GPIO 22) | pin 1 | pin 2 |
| SCL (GPIO 27) | pin 2 | pin 3 |
| MATCH (GPIO 35) | pin 3 | pin 5 |
| 3.3 V (CN1 3.3V) | not used | pin 4 |

The only extra wire is 3.3 V, and the only extra supply is the board's own
5 V on J2. (On the board as built, J1 pin 4 is the board's 5 V to the CYD's
VIN instead: see the warning at the top.) Both input modes, the games and
the nine bits don't change, and neither does the verdict: the relay board
lights its lamp where the FPGA lit its RGB LED. The firmware is rebuilt
without `-D POT_P1_P2_SWAPPED=0`, since the board's pots are wired
differently from the emulator's.

The FPGA answers exactly as the model does. The relay board does not quite:
its threshold rises about 8.5 steps for every lit input (see
[cnn/README.md](../cnn/README.md#the-boards-threshold-drifts-with-the-inputs-lit)),
so about 4% of its answers differ from the model's, most when many inputs
are lit. The CYD's status line counts those differences.

---

## 6. Where everything is

| Path | What |
|---|---|
| [fpga_cyd/src/cyd_neuron_top.v](../fpga_cyd/src/cyd_neuron_top.v) | Top level: pins, the four I2C devices, demo, LEDs, UART |
| [fpga_cyd/src/i2c_target.v](../fpga_cyd/src/i2c_target.v) | I2C target answering at 0x20 and 0x2C-0x2E |
| [fpga_cyd/src/mcp23017_model.v](../fpga_cyd/src/mcp23017_model.v) | The pixel expander, register for register |
| [fpga_cyd/src/mcp4461_model.v](../fpga_cyd/src/mcp4461_model.v) | One quad digipot: write, increment, decrement, read |
| [fpga_cyd/src/relay_board_model.v](../fpga_cyd/src/relay_board_model.v) | 19 relays with the LTspice operate/release times, the summing node, the comparator, and the pots' end errors from [pot_errors.vh](../fpga_cyd/src/pot_errors.vh) |
| [fpga_cyd/constraints/cyd_neuron_top.xdc](../fpga_cyd/constraints/cyd_neuron_top.xdc) | Pin constraints |
| [fpga_cyd/tb/tb_cyd_neuron.v](../fpga_cyd/tb/tb_cyd_neuron.v) | Testbench: drives the pins as the CYD does, 23 programs (10 digits x 2 input modes, and the 3 Flappy Bird profiles) x 512 frames, with ideal pots or (`-P tb_cyd_neuron.POT_ERRORS=1`) with the end errors |
| [fpga_cyd/scripts/monitor.py](../fpga_cyd/scripts/monitor.py) | Decodes the FPGA's USB-UART status lines |
| [cyd/](../cyd) | The CYD firmware (PlatformIO) |
| [cyd/include/features.h](../cyd/include/features.h) | The feature sensor, the C++ twin of `features.py` |
| [cyd/include/calib.h](../cyd/include/calib.h) | Measures the pots through MATCH and corrects every program; `cyd/test/calib_test.cpp` checks it |
| [cyd/include/flappy.h](../cyd/include/flappy.h) | Flappy Bird and its nine facts; `flappy.py` is its Python twin and trains the programs in [cyd/include/flappy_programs.h](../cyd/include/flappy_programs.h) |
| [host_export.py](../src/host_export.py) | Regenerates `cyd/include/programs.h` (both modes), `cyd/include/feature_table.h`, the FPGA demo ROM and the test vectors from `digit_neurons.json` and `digit_neurons_features.json`; the test vectors also carry the Flappy Bird programs from `flappy_programs.json`. It also writes the pots' end errors from `pot_errors.py`: `fpga_cyd/src/pot_errors.vh` and `cyd/test/pot_errors.h` |

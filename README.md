# NeuronZero

**One artificial neuron, built five ways: from clicking relays to a CMOS chip.**

![The relay board reading a handwritten digit, driven by the touchscreen beside it](docs/photos/front.jpg)

## Abstract

Modern AI hardware is built to be fast and invisible. NeuronZero goes the
other way. It takes the smallest piece of a neural network, a single neuron
with nine binary inputs, nine weights, a bias and a threshold, and builds it
in every substrate along the way: a PyTorch model, an LTspice circuit, a
board of nineteen electromechanical relays, Verilog on an FPGA, and a
ten-neuron CMOS chip laid out in a 0.35 µm process. Each version is checked
against the same truth table, all 512 possible inputs.

The relay board is a deliberate *decelerator*. Its weights sit on digital
potentiometers, so a touchscreen host can reprogram it over I²C, and every
multiply-and-add can be seen in its lamps and heard in its clicks. Asked one
weighted sum at a time, the same neuron runs a whole convolutional network:
on the relays it read **93 of 100** handwritten MNIST digits. Doing the same
work this slowly shows what silicon hides. A relay decision takes about
1.8 million times as long as the chip's and about 2 billion times the
energy, and the relays' analog threshold drifts and needs time to settle.
The chip's threshold is a digital sign bit, so it does neither.

## The relay board

| | |
|---|---|
| ![The board from above: input relays on the left, weight relays in the middle, the three digital potentiometers along the top](docs/photos/top.jpg) | ![A close-up of the hand-wired protoboard](docs/photos/board.jpg) |
| From above: nine input relays (left), nine weight relays, and the digital potentiometers that hold the weights (top) | The hand-wired protoboard |
| ![The board mid-reading, lamps lit, the touchscreen counting questions](docs/photos/side.jpg) | ![The power switch, indicator and barrel jack](docs/photos/power.jpg) |
| Mid-reading: each lit lamp is a closed relay, and the touchscreen counts the questions asked | Power in: switch, indicator and 5 V barrel jack |

An ESP32 touchscreen (the "CYD") drives the board. You draw a digit, and it
walks a CNN through the relays layer by layer, drawing each layer as the
board answers. It also has screens for games and puzzles (Snake, Flappy Bird,
Game of Life, noughts and crosses, four in a row, a maze), each one decided
by the neuron.

## Results

| Substrate | What was built | Result |
|---|---|---|
| PyTorch | the neuron, trained as one detector per digit, game pilots, and a CNN | the reference every other version is checked against |
| LTspice | the relay circuit, simulated coil by coil | 20 programs correct on all 512 inputs |
| Relays | the reprogrammable board, built and running | 93 of 100 MNIST digits through a 12 × 12 CNN; 92% over four repeated runs |
| FPGA | the neuron in Verilog on a Digilent CMOD A7 | 512 / 512 on hardware |
| CMOS ASIC | ten neurons behind I²C in AMS 0.35 µm, 27 pads, 2.29 × 1.58 mm | timing met at 50 MHz, LVS clean; designed to GDS, not fabricated |

## Try it

- **In the browser:** [neuronzero.vercel.app](https://neuronzero.vercel.app)
  walks through all five builds, with the results as interactive charts.
  [The lab](https://neuronzero.vercel.app/lab) has every touchscreen screen,
  answered by the model or a simulated board. With a CYD plugged in, it
  follows the real relays.
- **On your computer:** `python main.py` opens a digital twin of the relay
  board (Python 3.11+, PyTorch, NumPy, Tkinter). `python main.py --self-test`
  checks everything that needs no hardware.
- **Videos:** the relay board, the app and the games in [media/](media/).

## What's in the repository

| Folder | What it holds |
|---|---|
| [`src/`](src/), [`main.py`](main.py) | the neuron, its training, and the desktop digital twin |
| [`circuit/`](circuit/) | the relay circuits: netlists, LTspice, bills of materials |
| [`altium/`](altium/) | the schematic and PCB in Altium |
| [`cyd/`](cyd/) | the touchscreen firmware that drives the board |
| [`cnn/`](cnn/) | the CNN that runs one weighted sum at a time on the relays |
| [`web/`](web/) | the website: the project's pages and the lab |
| [`fpga/`](fpga/), [`fpga_cyd/`](fpga_cyd/) | the neuron on an FPGA, and an FPGA stand-in for the relay board |
| [`asic/`](asic/) | the CMOS chip, from RTL to GDS |
| [`Report/`](Report/) | every figure, and the scripts that build the report |
| [`docs/`](docs/) | the write-ups |

## Read more

- [**The project in detail**](docs/details.md): every part, how it was
  checked, and how to run it
- [The relay CNN](cnn/README.md) · [The CMOS chip](asic/README.md) ·
  [The web viewer](web/README.md)
- [Is the relay computation repeatable?](docs/repeatability_report.md)

## License

[MIT](LICENSE). The MNIST digit samples in `web/public/mnist_*.json` come
from the [MNIST database](https://yann.lecun.com/exdb/mnist/) (LeCun, Cortes
and Burges) and keep its own terms, CC BY-SA 3.0.

---

Made by **Gavin Tan** ([@GavinnnTann](https://github.com/GavinnnTann)) for
*Design of Intelligent Digital Integrated Circuits and Systems* at SUTD.

<img src="docs/photos/nameplate.jpg" alt="The engraved nameplate on the relay board's case" width="360">

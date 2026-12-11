// The pictures on the project's pages: their files and sizes come from
// images.json (written by scripts/site-images.mjs), and their words from
// here - what each shows, for a screen reader, and the caption under it.
import sizes from "./images.json";

export type PicName = keyof typeof sizes;

export interface Pic {
  name: PicName;
  src: string;
  small: string;
  w: number;
  h: number;
  sw: number;
  sh: number;
  alt: string;
  caption: string;
}

const WORDS: Record<PicName, [alt: string, caption: string]> = {
  front: [
    "The relay board in its clear acrylic case, red lamps lit among cream relays, with the touchscreen beside it mid-way through reading a handwritten digit",
    "The relay board reading a handwritten digit, driven by the touchscreen beside it",
  ],
  top: [
    "The board from above: a column of input relays on the left, weight relays in the middle, and three small potentiometer boards along the top",
    "From above: nine input relays (left), nine weight relays, and the digital potentiometers that hold the weights (top)",
  ],
  side: [
    "The board from the side with several red lamps lit; the touchscreen shows a counter of questions asked",
    "Mid-reading: each lit lamp is a closed relay, and the touchscreen counts the questions asked",
  ],
  board: ["Close-up of the hand-wired protoboard: red wires between relays, resistors and chips", "The hand-wired protoboard"],
  power: ["The end of the case: a power switch, a green indicator and a barrel jack", "Power in: switch, indicator and 5 V barrel jack"],
  nameplate: ["The engraved acrylic nameplate: Gavin Tan, 1008091, GavinnnTann/NeuronZero", "The nameplate, engraved on the case"],
  "pcb-3d": ["A 3D render of the board in Altium: rows of white relays, the driver chips and the potentiometers on a green PCB", "The board in Altium, in 3D"],
  "altium-schematic": [
    "The Altium schematic sheet: the connector, power, the I/O expander, three potentiometer chips, the relay drivers, nineteen relays and the comparator",
    "The schematic, drawn by hand in Altium: connector, power, MCP23017, three MCP4461 pots, TBD62083 drivers, 19 relays, comparator",
  ],
  "altium-pcb": ["The PCB in Altium with every part placed and the ratsnest of unrouted connections", "The parts placed on the PCB in Altium, with the ratsnest"],
  "twin-zero": [
    "The desktop twin: a drawn 0 on the left, the nine inputs and their weights flowing into a sum node and a threshold, and MATCH lit",
    "The desktop twin reading a clean 0: eight positive weights clear the threshold, and MATCH lights",
  ],
  "twin-relays": [
    "The desktop twin's relay tab: the input rank, the weight relays and the contact ladder, with the output relay firing",
    "The same neuron as relays in the twin: input rank, weight relays, the contact ladder and K10",
  ],
  "twin-fpga": ["The desktop twin's FPGA tab: the datapath, the fixed-point weights, and the Verilog generated from them", "The twin's FPGA tab: the datapath and the Verilog it generates"],
  "twin-verify": ["The desktop twin's verification tab: all 512 inputs as a grid, and every implementation scoring 512 of 512", "Every implementation against the neuron on all 512 inputs: 512/512"],
  "twin-snake": ["The desktop twin playing Snake: the board, and the neuron's inputs for safe, gain and tidy", "The neuron in a control loop: Snake"],
  "twin-flappy": ["The desktop twin playing Flappy Bird: the bird between pipes, and the nine facts the neuron sees", "Flappy Bird: nine facts every frame, and MATCH is a flap"],
  "twin-features": ["The desktop twin in its nine-features mode: loops, openings and densities measured from a drawn digit", "The nine-feature mode: measurements instead of pixels, on the same nine relays"],
  "twin-bench": [
    "A simulated run of the relay board in real time: the touchscreen's screen, every relay's state, and the potentiometer codes",
    "The relay board simulated in real time as the touchscreen's firmware drives it",
  ],
  "lab-reading": [
    "The lab's CNN tab reading a drawn 5: a 3D stack of layers, the window on the first layer's maps, and the readout bars",
    "The lab reading a 5: every cell is one question to one relay neuron",
  ],
  "ltspice-schematic": ["LTspice with the whole relay neuron circuit open", "The whole simulated circuit in LTspice, generated from the parts list"],
  "ltspice-weights": ["LTspice zoomed on the nine weight channels: potentiometer halves, relay contacts and summing resistors", "The nine weight channels: each pot's wiper through a relay contact and 1 MΩ to the summing node"],
  "ltspice-wave-0": [
    "LTspice waveforms for the 0 program over three frames: the node's margin over the reference, the comparator, the K10 coil current and the lamp current",
    "The 0 program in LTspice over three frames: its own 0 fires, the rival 2 and an easy 1 hold",
  ],
  "ltspice-wave-7": ["LTspice waveforms for the 7 program over three frames", "The 7 program: its rival 9 fires too, by 8.4 mV, a false alarm of the 3x3 resolution"],
  "build-weights": ["The build schematic's weight sheet, drawn by Python: nine channels of potentiometers and relays", "The build schematic, drawn by Python for redrawing in Altium: the weight sheet"],
  "schematics-compared": [
    "The same neuron's schematics side by side: LTspice, Altium and Cadence Virtuoso",
    "One neuron, drawn three times: LTspice for the simulation, Altium for the board, Virtuoso for the chip",
  ],
  "fpga-neuron": ["Vivado's device view of the XC7A35T with the neuron's few placed cells coloured by module", "The neuron's RTL on the XC7A35T: 212 LUTs, about 1% of the device"],
  "fpga-emulator": ["Vivado's device view with the relay-board emulator's cells coloured by module", "The relay-board emulator on the same device: pots, I2C, GPIO and the board model"],
  "fpga-relay-timing": ["A timing simulation of the emulated relays: input, weight and output ranks switching in turn", "The emulator's relays switch with LTspice's coil timing"],
  "chip-3d": [
    "A 3D render of the chip: a copper ring of pads and routing around ten blue neuron blocks in two columns",
    "The chip in 3D: ten neuron macros (blue), the pad ring, I2C and glue, and the top-level MET3 routing (copper)",
  ],
  "neuron-3d": ["A 3D render of one neuron macro: dense copper and purple wiring over blue metal", "One neuron macro in 3D, 266 × 263 µm: diffusion, poly and three metals"],
  "neuron-3d-zoom": ["A close 3D render of a few cells: red polysilicon gates, green diffusion, black contacts and translucent blue metal", "A few cells up close: poly gates (red), diffusion (green), contacts and metal 1 (blue)"],
  "chip-virtuoso": ["The chip's layout in Cadence Virtuoso: the pad ring and ten macros in rich layer colours", "The chip in Virtuoso, 2290.8 × 1580.8 µm: 27 pads around ten macros"],
  "chip-virtuoso-zoom": ["A corner of the chip in Virtuoso: pad cells, the supply ring and the edge of the core", "A corner up close: the IOLIB pads and the supply ring"],
  "neuron-virtuoso": ["One neuron macro's layout in Virtuoso: rows of standard cells under a mesh of metal", "One macro in Virtuoso: 237 cells, matched transistor for transistor by LVS"],
  "neuron-blocks": ["The neuron's placed cells coloured by function: registers, bias, adder, gating, readback and decode", "The macro's cells coloured by the block they belong to"],
  "chip-pinout": ["The chip's pin-out to scale: 27 pads around the core, each labelled", "The pin-out, to scale: clock, reset, I2C, nine pixels, ten fire outputs and the supplies"],
  spectre: [
    "Spectre transient plots of the extracted neuron: a program written and read back, then frames and the fire output",
    "Spectre on the extracted layout: 518 checks, 0 errors at 50 MHz",
  ],
  "chip-wave": ["The chip's waveforms from its pins: I2C decoded byte by byte, pixel frames, and the fire pins", "The chip from its pins: an I2C read decoded, and frames on the pixel pins firing three clocks later"],
  "weight-study": ["A heat map of all 69 programs' weights, each reduced to small integers", "All 69 programs reduced to their smallest exact form: 4-bit weights are enough"],
  // The lab's screens, mid-run.
  "lab-cnn": ["The lab's CNN screen mid-reading: an MNIST digit passing through 3D layers, the window on the first layer's maps", "CNN: a reading in progress"],
  "lab-scan": ["SCAN: a drawn 0 on the 16 by 16 sensor, the ten digit programs, and the verdict: it's a 0", "SCAN: ten programs in turn"],
  "lab-pixels": ["The 3x3 screen: a drawn 0 in thirds, the 0 detector with MATCH lit, and the relay board", "3x3: one detector on nine pixels"],
  "lab-features": ["The FEAT screen: the 0 detector on nine measured features, MATCH lit", "FEAT: one detector on nine features"],
  "lab-snake": ["Snake played by the neuron, beside the relay board's inputs for safe, gain and tidy", "SNAKE: the neuron plays"],
  "lab-flappy": ["Flappy Bird between two pipes, with the relay board deciding the frame", "FLAPPY: a flap is MATCH"],
  "lab-life": ["Conway's Game of Life on a 10 by 10 torus, a few cells alive", "LIFE: every cell a question"],
  "lab-conv": ["A 3x3 edge kernel sliding over a drawn 0, four kernels' maps filling in", "CONV: four edge kernels"],
  "lab-learn": ["The perceptron rule on the board: the pattern, the weights learned so far, and the bias", "LEARN: the perceptron rule"],
  "lab-xor": ["XOR from one neuron run three times: OR and AND feeding the output, and their lines across the input square", "XOR: one neuron, three runs"],
  "lab-ttt": ["Noughts and crosses against the neuron, a game half played", "TTT: against the neuron"],
  "lab-four": ["Four in a row against the neuron, discs in the middle columns", "FOUR: against the neuron"],
  "lab-maze": ["A maze flooded cell by cell, each generation numbered, from start to goal", "MAZE: flooded, then walked back"],
};

export function pic(name: PicName): Pic {
  const [alt, caption] = WORDS[name];
  return { name, ...sizes[name], alt, caption };
}

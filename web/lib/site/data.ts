// The numbers behind the project's charts, each with where it comes from.
// They are copied from the write-ups - docs/details.md, docs/repeatability_
// report.md, docs/simulation_report.md, asic/README.md - or read from the
// files the lab already ships (public/*.json, lib/cyd/tables.ts).
import drift1 from "@/public/board_model.json";
import drift3 from "@/public/board_model_2026-11-03.json";
import networks from "@/public/models/index.json";
import { ACCURACY_PERMILLE } from "@/lib/cyd/tables";

// ---------------------------------------------------------------- results
// One decision, nine inputs and one program, on each substrate
// (docs/details.md, "One neuron on five substrates").
export interface Substrate {
  name: string;
  what: string;
  time: number | null; // seconds
  timeNote: string;
  energy: number | null; // joules
  energyLabel?: string; // when the number is a bound, say so
  energyNote: string;
  source: string;
}

export const SUBSTRATES: Substrate[] = [
  {
    name: "Software",
    what: "NumPy on an i7-14700HX",
    time: 12.4e-9,
    timeNote: "in a batch of 512; 1.1 µs one at a time in Python",
    energy: 0.7e-6,
    energyLabel: "≤ 0.7 µJ",
    energyNote: "at most: bounded by the CPU's 55 W base power",
    source: "timed on that PC",
  },
  {
    name: "FPGA",
    what: "the neuron's RTL on a CMOD A7",
    time: 83.3e-9,
    timeNote: "one 12 MHz clock (the logic settles in 10.2 ns); 1.77 ms over the UART",
    energy: 6.1e-9,
    energyNote: "about 73 mW, 72 mW of it the device's static power",
    source: "Vivado's report",
  },
  {
    name: "Chip",
    what: "the nz_neuron macro, AMS 0.35 µm",
    time: 20e-9,
    timeNote: "one 50 MHz clock; Spectre passes 200 MHz typical",
    energy: 26e-12,
    energyNote: "1.30 mW for one 20 ns clock",
    source: "Spectre on the extracted layout",
  },
  {
    name: "Relays, in LTspice",
    what: "the relay circuit, simulated",
    time: 12.18e-3,
    timeNote: "input to output: three relay ranks of about 4 ms each",
    energy: null,
    energyNote: "not simulated",
    source: "LTspice",
  },
  {
    name: "Relays, built",
    what: "the relay board, through the touchscreen",
    time: 35e-3,
    timeNote: "a question; 38 ms with a new program",
    energy: 49e-3,
    energyNote: "43-49 mJ on average in the CNN: 0.3 W with one input lit, 2.9 W with nine",
    source: "time measured; energy worked out from the coil and lamp currents",
  },
];

// One CNN reading, the 24 x 24 network (12 x 12 in brackets).
export const READING = [
  ["Software, question by question", "23.5 ms (7.0 ms)", "-", "timed over 200 MNIST test digits"],
  ["Software, batched", "0.23 ms (0.10 ms)", "-", "the same 200 digits as one batch"],
  ["Chip, if it ran the CNN", "about 60 µs, plus 0.17 s to load 226 programs over I2C", "about 74 nJ", "worked out: 2,859 questions at 20 ns and 26 pJ"],
  ["Relays", "94 s (39 s; 49-51 s measured over 200 readings)", "about 141 J (46 J)", "from the measured 35 and 38 ms a question"],
] as const;

// ---------------------------------------------------------------- software
// Each digit detector's balanced MNIST accuracy: on the 3x3 pixels, the
// best any rule of nine pixels can do (Bayes, read off the training counts),
// and on the nine features (lib/cyd/tables.ts; docs/details.md).
export const DETECTORS = Array.from({ length: 10 }, (_, d) => ({
  digit: d,
  pixels: ACCURACY_PERMILLE[0][d] / 10,
  features: ACCURACY_PERMILLE[1][d] / 10,
  best: [93.1, 94.8, 83.1, 82.9, 87.1, 76.3, 89.0, 87.3, 76.2, 82.6][d],
}));

// The lab's five CNNs (public/models/index.json): MNIST accuracy, and the
// board time a digit takes at the relay board's measured pace.
export const NETWORKS = networks.map((n) => ({
  name: n.name,
  title: n.title,
  note: n.note,
  grid: n.grid,
  accuracy: n.accuracy * 100,
  seconds: n.seconds,
  questions: n.questions,
  short: `${n.grid} × ${n.grid}${n.name.endsWith("_corrected") ? ", corrected" : n.name.endsWith("_measured") ? ", as measured" : n.name.endsWith("_edges") ? ", edges" : ", on the relays"}`,
  // Two of them ran on the real relay board.
  onRelays: ({
    "g12_c8-16_d128-64": "8 of 10 test digits right on the relays (1 Nov)",
    "g12_c8-16_d128-64_corrected": "93 and 94 of 100 on the relays, drift corrected (3 Nov)",
  } as Record<string, string>)[n.name],
}));

// ---------------------------------------------------------------- circuit
// LTspice, the whole board: each digit's program on three frames - its own
// digit, its hardest rival, an easy reject - as the node's margin over the
// comparator's reference (docs/simulation_report.md, 6.2).
export interface Frame {
  kind: "own" | "rival" | "easy";
  shows: number;
  pattern: string;
  mv: number;
}

const F = (kind: Frame["kind"], shows: number, pattern: string, mv: number): Frame => ({ kind, shows, pattern, mv });

export const TRANSIENT: Frame[][] = [
  [F("own", 0, "111101111", 104.0), F("rival", 2, "011011111", -76.2), F("easy", 1, "010010010", -446.0)],
  [F("own", 1, "010010010", 54.1), F("rival", 8, "111110110", -126.9), F("easy", 0, "111101111", -296.6)],
  [F("own", 2, "011011111", 76.1), F("rival", 3, "011011111", 76.1), F("easy", 1, "010010010", -141.3)],
  [F("own", 3, "011011111", 75.8), F("rival", 2, "011011111", 75.8), F("easy", 1, "010010010", -76.2)],
  [F("own", 4, "011111010", 98.5), F("rival", 9, "111111010", 76.1), F("easy", 1, "010010010", -75.9)],
  [F("own", 5, "011110110", 80.4), F("rival", 8, "111110110", 109.8), F("easy", 1, "010010010", -184.9)],
  [F("own", 6, "010111111", 126.7), F("rival", 2, "011011111", -42.3), F("easy", 7, "111011010", -277.6)],
  [F("own", 7, "111011010", 80.5), F("rival", 9, "111111010", 8.4), F("easy", 0, "111101111", -56.0)],
  [F("own", 8, "111110110", 59.0), F("rival", 5, "011110110", 26.6), F("easy", 0, "111101111", -104.3)],
  [F("own", 9, "111111010", 59.1), F("rival", 4, "011111010", 44.6), F("easy", 0, "111101111", -104.1)],
];

// LTspice DC, all 512 inputs: the smallest margin at the node (6.1).
export const DC_MARGIN_MV = [7.48, 9.32, 7.91, 8.23, 7.91, 7.85, 8.09, 8.4, 7.45, 7.93];

// ---------------------------------------------------------------- relays
// Four 100-digit runs of the 12 x 12 CNN on the relay board, 3 November
// (docs/repeatability_report.md).
export const RUNS = [
  { run: "1, afternoon", network: "uncorrected", right: 93, off: 2.74 },
  { run: "2, afternoon", network: "drift corrected", right: 93, off: 1.79 },
  { run: "3, evening", network: "uncorrected", right: 88, off: 2.8 },
  { run: "4, evening", network: "drift corrected", right: 94, off: 2.03 },
];

// Where the 32 misses went, all four runs: drawn digit in rows, read in columns.
export const CONFUSION = [
  [36, 0, 0, 0, 0, 0, 0, 0, 0, 0],
  [0, 52, 0, 0, 0, 0, 0, 0, 0, 0],
  [1, 0, 44, 0, 0, 0, 0, 0, 3, 0],
  [0, 0, 0, 28, 0, 0, 0, 0, 0, 0],
  [0, 1, 0, 0, 54, 0, 0, 0, 0, 1],
  [0, 0, 0, 3, 0, 32, 0, 0, 1, 0],
  [0, 0, 0, 0, 0, 3, 45, 0, 0, 0],
  [0, 0, 0, 3, 0, 1, 0, 40, 0, 4],
  [0, 0, 0, 1, 0, 0, 0, 1, 9, 1],
  [0, 0, 0, 0, 0, 0, 0, 8, 0, 28],
];

// The same 300 questions, ten times each, at each input settling time.
export const SETTLING = [
  { label: "24 ms", settle: 24, perQuestion: 49, wrong: 7.7, wrongOf: "162 of 2,110", same: 76.3, fix: false },
  { label: "48 ms", settle: 48, perQuestion: 72, wrong: 3.3, wrongOf: "69 of 2,110", same: 85.7, fix: false },
  { label: "96 ms", settle: 96, perQuestion: 119, wrong: 1.3, wrongOf: "27 of 2,110", same: 93.7, fix: false },
  { label: "24 ms, a no read again at 96 ms", settle: 24, perQuestion: 73, wrong: 0.4, wrongOf: "9 of 2,110", same: 83.3, fix: true },
];

// The threshold's drift with n inputs lit: its mean shift (mu) and spread
// (sigma), in wiper steps, as the lab's simulated board uses them.
export const DRIFT = [
  { label: "1 Nov", detail: "from 11,009 answers of the relay CNN, and flip points", mu: drift1.mu, sigma: drift1.sigma },
  { label: "3 Nov", detail: "300 flip points, each found by a binary search on the bias", mu: drift3.mu, sigma: drift3.sigma },
];

// ---------------------------------------------------------------- fpga
// Vivado 2023.1, the XC7A35T on the CMOD A7 (Report/04_fpga_vivado).
export const FPGA_USE = [
  { what: "Slice LUTs", of: 20800, neuron: 212, emulator: 2203 },
  { what: "Slice registers", of: 41600, neuron: 195, emulator: 1189 },
  { what: "Slices", of: 8150, neuron: 87, emulator: 858 },
  { what: "Bonded I/O", of: 106, neuron: 10, emulator: 12 },
];

// ---------------------------------------------------------------- chip
// The neuron macro and the chip at 50 MHz (asic/README.md).
export const SPECTRE = [
  { what: "clk to q, slowest", schematic: 0.62, layout: 0.83, unit: "ns" },
  { what: "average power", schematic: 0.83, layout: 1.3, unit: "mW" },
];

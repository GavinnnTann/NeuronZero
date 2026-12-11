// The CYD's screens, in its MODE order: the lab's tabs, and the list the
// project's pages link into (/lab?tab=snake).
export const TABS = [
  ["cnn", "CNN", "a relay CNN reads a digit"],
  ["scan", "SCAN", "ten digit programs in turn, then head-to-heads"],
  ["pixels", "3x3", "one digit's detector on the 3x3 pixels"],
  ["features", "FEAT", "one digit's detector on nine features"],
  ["snake", "SNAKE", "the neuron plays Snake"],
  ["flappy", "FLAPPY", "the neuron plays Flappy Bird"],
  ["life", "LIFE", "Conway's Game of Life, every cell a question"],
  ["conv", "CONV", "a convolution layer, patch by patch"],
  ["learn", "LEARN", "the perceptron rule, on the board"],
  ["xor", "XOR", "XOR from one neuron run three times"],
  ["ttt", "TTT", "noughts and crosses against the neuron"],
  ["four", "FOUR", "four in a row against the neuron"],
  ["maze", "MAZE", "a maze the neuron floods, cell by cell"],
] as const;
export type Tab = (typeof TABS)[number][0];

// Who answers the lab's questions.
export type Source = "model" | "sim" | "relay";

// A link into the lab, on a screen and answered a given way.
export const labHref = (tab?: Tab, source?: Source) => {
  const q = new URLSearchParams();
  if (tab) q.set("tab", tab);
  if (source) q.set("source", source);
  const s = q.toString();
  return s ? `/lab?${s}` : "/lab";
};

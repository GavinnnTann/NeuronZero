// The project's pages, in the order the neuron was built: the tabs along
// the header, and each chapter's "before" and "next".
export const CHAPTERS = [
  { href: "/", tab: "Overview", title: "One artificial neuron, built five ways" },
  { href: "/software", tab: "Software", title: "The model, in PyTorch" },
  { href: "/circuit", tab: "Circuit", title: "The circuit, in LTspice" },
  { href: "/relays", tab: "Relays", title: "The relay board" },
  { href: "/fpga", tab: "FPGA", title: "The neuron on an FPGA" },
  { href: "/chip", tab: "Chip", title: "Ten neurons on a CMOS chip" },
  { href: "/results", tab: "Results", title: "Five builds, compared" },
] as const;

export type Chapter = (typeof CHAPTERS)[number];

export const REPO = "https://github.com/GavinnnTann/NeuronZero";
export const repoFile = (path: string) => `${REPO}/blob/main/${path}`;

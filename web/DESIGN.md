# NeuronZero web design

The showcase (`/`, `/software` ... `/results`) and the lab (`/lab`) are one
site. The lab came first; the showcase takes its colours and its relay-board
vocabulary, so stepping from one to the other changes the layout, not the
look. Tokens live in `components/site/site.css` (the showcase) and
`app/globals.css` (the lab); pages use the names, never raw values.

The direction comes from the project and the lab, not from comparing
other sites.

## Principles

1. **The neuron is the through-line.** Every chapter shows `w . x + b > 0` in
   its own material: arithmetic, a circuit, relays, gates, transistors.
2. **Real artefacts, real numbers.** Every picture is a photo, a tool's own
   screenshot, a render or a measured plot, and every figure says where it
   comes from: measured, reported by a tool, or worked out.
3. **Lamps mean state.** The glow is kept for a lit input, MATCH, and the
   page you are on. Nothing glows for decoration.
4. **The lab is one step away.** Each chapter opens the lab on the screen
   that shows it.
5. **Quiet chrome, loud data.** Hairlines and surface steps, no shadows. The
   one bold moment is the neuron at the top of the overview.

## Colour

| Token | Value | Role |
|---|---|---|
| `--bg` | `#0b0f24` | the page (the lab's background) |
| `--panel` | `#121836` | panels, chart surfaces |
| `--panel-2` | `#172045` | a selected or hovered surface |
| `--edge` | `#2a3566` | hairlines, borders, axes |
| `--grid` | `#1f2850` | chart gridlines |
| `--text` | `#e6ecf5` | primary ink (14.6:1 on panel) |
| `--soft` | `#aab4d4` | body copy beside headings (8.4:1) |
| `--dim` | `#8a96b8` | captions, axis ticks, notes (5.9:1) |
| `--accent` | `#fde725` | the primary action, the page you are on, the emphasised series |
| `--lit` | `#38c6ff` | an input relay closed (the lab's input lamp) |
| `--match` | `#fde725` | K10 lit: the neuron fires |
| `--pos` / `--neg` | `#5ec962` / `#ff6e6e` | a positive / negative weight |

Charts: categorical slots `--s1 #338ced`, `--s2 #e76624`, `--s3 #00a888`,
validated as a set on both navy surfaces (all pairs, dark mode). Past three
series a chart labels points instead of adding hues. Sequential: the blue
ramp `#0f4a96 #1757ac #2370cd #338ced #6aabf1 #9dc8f7`, dark for little,
light for much. Emphasis: the accent, with the rest in `--mute #56638f`.

The site is dark only, like the lab.

## Type

Archivo (variable: width 62-125, weight 100-900), self-hosted by `next/font`.

| Role | Size / line | Width | Weight |
|---|---|---|---|
| Display (h1) | 64 / 0.98 (40 on phones) | 78 | 700 |
| Chapter title (h2) | 44 / 1.02 (32) | 82 | 680 |
| Section (h3) | 27 / 1.15 (23) | 88 | 640 |
| Lede | 21 / 1.5 (18) | 100 | 400 |
| Body | 17 / 1.6 | 100 | 400 |
| Small | 14 / 1.45 | 100 | 450 |
| Tick, tag | 13 / 1.3 | 92 | 500 |

Sentence case everywhere, no all-caps labels. Body lines stay under 68
characters. Big figures use proportional digits; tables and axes use
`tabular-nums`. The lab keeps its system font: its layout is fitted to it.

## Space and shape

A 4-px scale: 4 8 12 16 24 32 48 64 96. Content is 1200 px wide at most,
with 24 px gutters (16 on phones). Chapters open with 48-64 px above them,
and sections sit 64-96 px apart.

Radii: 4 (tags, small controls), 8 (buttons, panels), 12 (figures).
No shadows: depth is a surface step. The only glow is a lamp's.

## Components

- **Buttons.** Primary: accent fill, `--bg` text. Secondary: `--edge`
  outline, `--text`. Quiet: text only, underlined on hover. Every one has a
  2 px accent focus ring offset 2 px; disabled is 45% opacity.
- **Chapter tabs.** Links along the header with `aria-current="page"`; the
  current one has accent text and a 2 px accent rule under it. On narrow
  screens the row scrolls sideways.
- **Figure.** A picture with a hairline edge, opens full size in a
  lightbox; its caption names the tool that made it.
- **Stat.** A figure (proportional digits, width 82) over a sentence-case
  label, and where the number came from.
- **Chart frame.** Title, one line on how to read it, one row of controls,
  the plot, the source, and a "Show the numbers" switch to a table.
- **Lab link.** Names the screen and what it does there: "Run Snake in the
  lab".

## Imagery

Photos of the board stay as taken: wood, acrylic and red LEDs against the
navy. Screenshots keep their tool's chrome, so you can see what made them.
The chip renders have their white background taken out so they sit on the
page (`scripts/site-images.mjs`); white technical plates (schematics, the
pin-out) stay white, framed. No icons, no illustrations, no stock.

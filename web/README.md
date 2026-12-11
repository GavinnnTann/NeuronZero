# NeuronZero in the browser

The site has two parts:

- **The project's pages** (`/`, `/software`, `/circuit`, `/relays`, `/fpga`,
  `/chip`, `/results`): the neuron built five ways, a chapter per build, with
  photos, the tools' own pictures, interactive charts of the results, and a
  neuron to try at the top of the overview. See [The project's pages](#the-projects-pages).
- **The lab** (`/lab`): the screens below. This is the page to open for a
  demo on the relay board.

## The lab

Every screen the CYD has, as a tab, in its MODE order: the relay CNN, the
digit readers, Snake, Flappy Bird, Life, a conv layer, the perceptron
learning, XOR, noughts and crosses, four in a row and a maze. Each runs
here as the CYD runs it, question by question, and each question is
answered by the model, by a simulated relay board, or by the relay board
itself. On the relay board
the CYD runs its screens and the page follows it: the tab its MODE is on,
every question it asks, and what each screen is doing.

![Reading a 5: the window on conv1's maps, filling a conv2 card](img/reading.png)

| Tab | What the neuron is asked |
|---|---|
| CNN | every window, neuron and bar of a relay CNN reading a drawn digit: about 1,100 questions |
| SCAN | the drawing's nine features held on the relays while the ten digit programs take turns, then head-to-heads between those that matched |
| 3x3, FEAT | one digit's detector, on the drawing's 3x3 pixels or its nine features |
| SNAKE | for each move, "does this way beat that one?" on SAFE, GAIN and TIDY for left, straight and right: two questions a move |
| FLAPPY | each frame, nine facts about the bird and the pipe ahead: MATCH is a flap |
| LIFE | each cell of each generation on a 10 x 10 torus: ENOUGH, then CROWDED |
| CONV | four 3x3 edge kernels slid over the drawing, every output pixel one question |
| LEARN | the perceptron rule: every weight from 0, moved 16 steps when the board's own answer is wrong |
| XOR | the one neuron run three times as two layers, against one neuron, which cannot |
| TTT | "does square a beat square b?" on WIN, BLOCK, CENTRE and CORNER |
| FOUR | "does column a beat column b?" on WIN, BLOCK, SAFE and THREE, and which is nearer the middle; click a column to play |
| MAZE | each cell beside the newest wave: open, and a neighbour reached? Then the shortest path back down the generations; click cells to edit walls |

Every tab but CNN has the same sidebar: the screen's own controls, its
banner, and the relay neuron as it stands - the nine inputs lit as the
relays hold them, each with its weight, the bias, the node z and MATCH -
with how often the board has agreed with the model. Its scene is flat, in
2D, so the game and what the board is asked are easy to follow (only the
CNN's stack is 3D). A small relay board sits in every scene: the input
relays' lamps light and their armatures pull in, the weight bars stand up
or hang down, the node's marker moves past the threshold and K10 lights
for MATCH. LIFE's torus is drawn flat with a faint ring of the far edges'
cells around it, to show it wraps; LIFE, LEARN (YOU), TTT, FOUR and MAZE
take clicks on the scene, and XOR draws its two neurons' lines across the
input square.

## Running it

```bash
cd web
npm install
npm run dev          # http://localhost:3000; the lab is http://localhost:3000/lab
```

Use Chrome or Edge for the relay board. Any browser runs the model and the
simulated board, but a browser without Web Serial can't reach the CYD, and
the page says so. In testing, Firefox opened the CYD's port but heard
nothing from it. On Windows, `start msedge
http://localhost:3000/lab` opens the lab in Edge whatever the default
browser is.

The site is deployed on Vercel as **neuronzero**
(https://neuronzero.vercel.app; the lab is https://neuronzero.vercel.app/lab).
The project is linked to this
repository with `web` as its root directory, so every push to `main` redeploys
it and every pull request gets a preview.

`npm run build` writes a static site to `out/` that any web server can
host. Web Serial only works on a secure page: https, or localhost.

## Who answers, the pace, and FREEZE

The bar along the top is every tab's:

| Source | What answers each question | Pace |
|---|---|---|
| model | the neuron's arithmetic, as the board should answer | the board's measured speed and the CYD's own pauses, x1 to flat out |
| simulated board | the board as measured: its threshold drifts with the inputs lit (pick the 1 Nov or the 3 Nov measurement) | the same |
| relay board | the relays, through the CYD | the CYD's own |

**Freeze** holds whatever runs where it is, to look at a frame: the model
and the simulated board stop between two questions, and on the relay board
the CYD freezes, its relays holding what they were asked, until Freeze
again. The CYD's own FREEZE (its button on the CNN screen, or `z`) freezes
the page with it.

## On the relay board

1. Unplug the J1 5 V wire from the CYD first: USB and VIN together burnt
   a CYD.
2. Plug the CYD into USB, power the relay board, open the lab
   (`/lab`, or `/lab?source=relay` to start on the relay board) in Chrome or
   Edge.
3. Choose *relay board*, press *Connect the CYD* and pick USB-SERIAL CH340.
   The list shows only USB serial adaptors, not Windows' Bluetooth ports,
   so an empty list means the CYD isn't plugged in. Opening the port can
   reset the CYD, which then calibrates the board for a few seconds; the
   page waits for it.

From then on the page follows the CYD. MODE on the CYD changes the tab;
the screen it runs fills the tab's scene and its relay neuron; and the
tabs' buttons press the CYD's own (START, RESET, AI/YOU, the profile, the
digits, GO and CLR) through its serial keys. Drawing and taps on the
board stay the CYD's.

**The CNN.** The CYD runs the relay CNN itself now: draw on its CNN
screen and press GO, and it asks every question, drawing the layers as
they are answered. The page shows the same reading in the CNN tab, the
CYD's network loaded and its grid on the pad. The CYD carries all five of
the page's networks: picking one in the CNN tab picks it on the CYD too,
and the tab's *On the CYD: GO* runs it there. The CNN tab can still drive
the relays itself too: draw on the page and press Read, and the page runs
the network, sending each question through the CYD (`?Q`, twelve wiper
codes and nine bits).

**All stop** stops whatever the CYD runs, and a reading the page is
making, and parks the board: every relay released and every pot at 0, so
the output relay can't chatter on a bias near its threshold. Holding MODE
on the CYD for a second does the same.

*Correct the board's drift* (CNN tab) moves each question's bias by the
measured drift for its number of lit inputs, so the board flips where the
model does. Leave it on for the networks trained for a corrected board;
turn it off for the one trained on the board as it is. On the relay board
the correction uses the drift the CYD measured at boot (`!G drift`); the
CYD's own readings correct by the same table.

### What the CYD sends

Lines from the CYD that start with `!` are for the page
(`cyd/src/main.cpp`, "The page follows"); the rest are its log.

| Line | Says |
|---|---|
| `!M name` | the screen MODE is on: `cnn scan pixels features snake flappy life conv learn xor ttt` |
| `!Q c0 .. c11 bits match` | a question to the board, and MATCH |
| `!F 0` / `!F 1` | FREEZE |
| `!S` | ALL STOP |
| `!G ...` | a screen's state: the snake's body, the bird and pipes, Life's world, ... |
| `!N net g cells`, `!C ...`, `!E digit` | a CNN reading of the CYD's own: its start, each question, its digit |
| `!G cnnnets i name ...` | the networks the CYD carries, and the one it will run (`?N name` picks one) |
| `!G drift fitted a b c rms` | where the CYD measured the board's flip point: `a` x the lit weights' sizes, summed, + `b` x the inputs lit + `c` (`?D` measures it again) |

The page sends `?R` `?Q` `?X` `?A` `?S` as before, `?F 0|1` for Freeze,
and single keys for the buttons. In development, `window.__cyd()` puts a
link with no port in and returns a function that feeds it the CYD's lines,
so a recorded session can be replayed.

## The project's pages

The overview and one chapter per build, in the order the neuron was built:
software, circuit, relays, FPGA, chip, then the results side by side. The
look follows the lab's (navy, the relay board's lamp colours), set down in
[DESIGN.md](DESIGN.md).

- **Links into the lab.** `/lab?tab=snake&source=sim` opens a screen,
  answered a given way (`source` is `model`, `sim` or `relay`); the lab keeps
  the address in step as tabs are picked, so it can be shared. Each chapter
  links to the screens that show it.
- **The charts** are SVG drawn from the project's own numbers
  (`lib/site/data.ts`, each with its source): hover or focus a mark for its
  value, and "Show the numbers" swaps any chart for a table.
- **The pictures** are figures the repository already tracks, made into
  WebP by `node scripts/site-images.mjs` (into `public/site/`, with their
  sizes in `lib/site/images.json`). The lab's thumbnails come from
  `img/lab/`, captured from the lab at 1280 x 650.
- **Videos** go in `lib/site/videos.ts`: paste a YouTube video's ID into a
  slot and the page shows it, played from YouTube's no-cookie player once
  pressed. An empty slot shows nothing.

| File | What it is |
|---|---|
| `app/(site)/` | the project's pages, and their shared header and footer |
| `app/lab/page.tsx` | the lab |
| `components/site/` | the pages' pieces: the neuron to try (`Playground.tsx`), figures and the lightbox, chapter layout, the charts (`charts/`) |
| `lib/site/` | the chapters, the numbers behind the charts, the pictures' words, the video IDs |
| `lib/screens.ts` | the lab's screens and the links into them |

## The networks

`python cnn/web_export.py` copies them into `public/` with 300 MNIST test
digits for each grid size and the board model:

| Network | MNIST | Board time |
|---|---:|---:|
| 24 x 24, for a drift-corrected board | 94.3% | ~98 s |
| 24 x 24, for the board as it is | 84.9% (93.1% on the board) | ~94 s |
| 12 x 12, the CYD's own | 92.8% | ~38 s |
| 12 x 12, the one that ran on the relays | 92.2% | ~39 s |
| 16 x 16, CONV's edge kernels first | 92.2% | ~24 s |

## Checked against the firmware and the Python

`npm run check` runs the TypeScript network (`lib/net.ts`) and sensor
(`lib/sensor.ts`) on what `web_export.py` recorded from the Python. All
1,500 MNIST readings match, with the same digit, the same questions and
the same board time, and so do all 69 test drawings' grids at each size.

`npm run check:modes` plays the modes with the model and holds them to
what the firmware's own studies found: Flappy's SAFE program clears 250
pipes in 199 games of 200, the snake fills 62 of its 64 cells on average,
Life's two programs are Conway's rule on all 512 neighbourhoods, XOR's
three runs are XOR, and the perceptron learns TOP, LEFT and MID and never
ODD. The feature sensor (`lib/cyd/features.ts`) gives the Python's bits
and values on all 378 drawings it was tried on.

`npm run cyd-tables` copies the digit programs, the head-to-heads, the
Flappy programs and the feature specs from the CYD's headers into
`lib/cyd/tables.ts`, so the page asks exactly what the CYD asks.

| File | What it is |
|---|---|
| `components/Shell.tsx` | the page: the tabs, who answers, the pace, Freeze, the link, following the CYD |
| `components/CnnTab.tsx` | the CNN tab: the drawing pad, the 3D stack, the 2D maps |
| `components/tabs/` | the other tabs: their controls and their 2D scenes |
| `components/flat/` | the scenes' canvas stage (`View2D`), the small relay board, shared pieces |
| `components/NeuronPanel.tsx` | the relay neuron as it stands |
| `lib/cyd/` | the CYD's headers in TypeScript: the neuron, the sensor, Snake, Flappy, Life, conv, learn, XOR, TTT, four in a row, the maze |
| `lib/modes/` | each screen as the CYD runs it, a question a step, and following the CYD's `!G` lines |
| `lib/net.ts` | the network as the board runs it: `cnn/net.py`, question for question |
| `lib/sensor.ts` | strokes to the G x G ink grid, as the CYD and the Python make it |
| `lib/sources.ts` | the CNN's model and simulated board, paced at the board's speed |
| `lib/serial.ts` | the relay board over Web Serial, through the CYD's host link |
| `lib/scene.ts` | what the CNN's views show, updated by every answer |

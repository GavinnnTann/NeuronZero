# NeuronZero ASIC

The NeuronZero neuron as a CMOS chip in the AMS C35B3 process (0.35 µm, 3.3 V),
built with the Cadence tools on the SUTD server.

1. One reprogrammable neuron is laid out once, as a hard macro, and verified
   down to its extracted transistors.
2. Ten copies of that macro then go on a chip. The chip loads its programs
   over I2C and sits in an AMS IOLIB pad ring.

![The chip in Virtuoso and its sign-off](chip/img/p5_chip.png)

| | |
|---|---|
| Process | AMS C35B3C0 (AMS 4.10 PDK): 0.35 µm CMOS, 3 metals, 3.3 V |
| Tools | Genus 22.1, Innovus 22.3, Xcelium 23.03, Virtuoso IC6.1.8, PVS 22.2, Quantus 21.2, Spectre 23.1 |
| Neuron | nine 4-bit signed weights, an 8-bit bias; `node = a·x + k`, fires on `node >= 0` |
| Neuron macro | 237 cells, 266.0 × 262.6 µm, 50 MHz with +6.19 ns setup slack |
| Chip | 10 neurons, I2C target 0x30, 27 pads, 2290.8 × 1580.8 µm |

## Results

**The neuron macro** (`neuron/`, `virtuoso/`)

| Check | Result |
|---|---|
| 512-frame testbench, 101 programs | PASS at RTL, on Genus's gates and on Innovus's layout with SDF (52,319 checks per run) |
| Innovus at 50 MHz | setup +6.19 ns, hold +0.60 ns; 1.44 mW; DRC, connectivity, antenna clean |
| LVS (PVS) | MATCH: 3,652 devices, 1,085 nets, 43 pins |
| DRC (PVS) | no errors in the block |
| Extraction (Quantus) | 18,693 R, 124,888 C (6.55 pF) |
| Spectre, schematic, 50 MHz | 518 checks, 0 errors; clk→q 0.52–0.62 ns; 0.83 mW |
| Spectre, post-layout, 50 MHz | 518 checks, 0 errors; clk→q 0.65–0.83 ns; 1.30 mW |
| Spectre speed sweep (schematic) | passes 200 MHz typical, 125 MHz worst-speed |

**The chip** (`chip/`, `virtuoso/`)

| Check | Result |
|---|---|
| I2C chip testbench (an I2C host plays the CYD) | PASS at RTL, gates, and layout with SDF (the chip's, plus the neuron's on each of the ten macros): 1,622 checks |
| Innovus at 50 MHz | setup +5.83 ns, hold +0.04 ns; 20.6 mW, 10.6 mW of it in the pads; DRC, connectivity, antenna clean |
| LVS (PVS) | MATCH: 24,955 devices, 15,610 nets, 25 pins; ERC empty |
| DRC (PVS), with dummy fill | MET2 and POLY1 density met. The rest is listed in [What the DRC still reports](#what-the-drc-still-reports) |

## Phases and pictures

| Phase | What | Pictures |
|---|---|---|
| 1 | Sizing. `weight_study.py` reduces all 69 shipped programs to their smallest exact integer form: 4-bit weights are enough | [p1_programs.png](neuron/img/p1_programs.png) |
| 2 | `neuron/RTL/SRC/nz_neuron.v`, the reprogrammable cell, and its 512-frame testbench | [wave_rtl.png](neuron/img/wave_rtl.png) |
| 3 | The neuron as a hard macro: Genus, then Innovus. Outputs are LEF, timing models, DEF, netlists and SDF | [p3_neuron.png](neuron/img/p3_neuron.png), [layout](neuron/img/nz_neuron_layout.png), [wave_pnr.png](neuron/img/wave_pnr.png) |
| 4 | The macro at transistor level: Virtuoso GDS, PVS LVS and DRC, Quantus, Spectre | [p4_signoff.png](virtuoso/img/p4_signoff.png), [nz_neuron_virtuoso_zoom.png](virtuoso/img/nz_neuron_virtuoso_zoom.png), [spectre_transient_postlayout.png](virtuoso/img/spectre_transient_postlayout.png) |
| 5 | The chip: ten macros, I2C, the pad ring, then GDS, LVS, DRC and dummy fill | [p5_chip.png](chip/img/p5_chip.png), [nz_chip_layout.png](chip/img/nz_chip_layout.png), [nz_chip_virtuoso_zoom.png](virtuoso/img/nz_chip_virtuoso_zoom.png) |

## Pictures for the report

These make the pictures in [Report/05_asic_cadence](../Report/05_asic_cadence)
(collected by `Report/scripts/build_report.py`):

| Script | Makes |
|---|---|
| `virtuoso/doc_schematic.py` | a readable schematic of the neuron, `NZ_DOC/nz_neuron/schematic`. ihdl's schematic routes every net across one sheet. This one sorts Innovus's LVS netlist into its blocks (decode, registers, readback, gating, adder tree, output registers, fillers), joins nets by label, and exports the whole sheet and each block (`virtuoso/img/doc_*`). schCheck: 0 errors; `--check` confirms all 347 nets against the netlist; `virtuoso/lvs_doc/run_lvs.sh` runs PVS LVS of the layout against it: MATCH |
| `virtuoso/report_snap.il` | the transistor schematic and layout of each of the 23 CORELIB cells used (`virtuoso/img/cells/`), and close-ups of cells in the macro and the chip. The per-cell pictures are kept out of the repository: they show AMS's own kit cells |
| `{neuron,chip}/TCL/report_snap.tcl` | Innovus pictures in `LOG/report_img/`: each metal layer, the cells coloured by block or role (`neuron/TCL/groups.tcl` comes from `doc_schematic.py`), zooms, the clock, the worst path |
| `plot_chip_wave.py` | the chip's waveforms from its pins (`chip/img/chip_wave_*.png`), with the I2C decoded. `tb_nz_chip.sv` records them under `DUMP_VCD` |

SimVision does not start on the server (a missing X11 library), so all
waveforms are drawn from the testbenches' VCDs.

## The chip

```
                 +----------------------- nz_chip -----------------------+
  scl        ISP |  i2c_target (0x30) -> register file -> ten programs   |
  sda      BBC4P |                                     |                 |
  clk        ICP |                                     v                 | BU4P
  rstn      ICUP |  pixel pins -> 2-flop sync -> nz_neuron x 10 -> fire  |------ fire[9:0]
  pixel[8:0] ICDP|                                                       |
                 +-------------------------------------------------------+
```

The I2C target is `fpga_cyd/src/i2c_target.v`, copied unchanged from the
FPGA's relay-board emulator. The first byte of a write sets the register
pointer, and each further byte read or written moves it on.

| Address | Register |
|---|---|
| 0x00–0x4F | neuron `n = addr[6:3]`, program byte `addr[2:0]`: `{a1,a0} {a3,a2} {a5,a4} {a7,a6} {0,a8} k` |
| 0x50, 0x51 | FRAME: `pixel[7:0]`, `pixel[8]` |
| 0x52 | CTRL: bit 0 = 1 takes the frame from FRAME, 0 from the pixel pins |
| 0x58, 0x59 | FIRE: `fire[7:0]`, `fire[9:8]` |
| 0x60 + 2n, 0x61 + 2n | NODE of neuron n: 9 bits, sign-extended |
| 0x7F | ID, 0x4E ("N") |

A frame on the pixel pins reaches the fire pins three clock edges later.
Two edges synchronise the frame, and one more clocks it into the neurons.

## Running it

To set up the server and SSH from scratch, or to reuse this flow on another
design, see [docs/asic_workflow.md](../docs/asic_workflow.md).

The tools run on the school server (`ssh sutd`, on campus or over the
VPN), in `~/2D2_Group_5`. `sync.sh` moves files in both directions. The
login shell prints a banner, which breaks `scp`, so `sync.sh` sends files
as a base64 tar through `ssh` instead.

```bash
asic/sync.sh push neuron            # sources only (scripts, RTL, constraints)
asic/sync.sh run  neuron script.sh  # run a bash script on the server, in that folder
asic/sync.sh pull neuron LOG PNR    # bring outputs back into the repo
```

`push` never sends outputs. It refuses any file with CRLF line endings,
because their shebangs fail silently on Linux.

On the server, from each folder:

```bash
cd neuron    # or chip
make sim_rtl                 # the testbench on the RTL
make syn sim_syn             # Genus, then the testbench on its netlist
make pnr sim_pnr             # Innovus, then the testbench on the layout with SDF
make snap                    # pictures of the layout

cd ../virtuoso
bash setup.sh                # the neuron: OA layout, GDS, schematic
(cd lvs && bash run_lvs.sh)  # and drc/, pex/, spectre/
bash chip_setup.sh           # the chip: OA layout, GDS
(cd lvs_chip && bash run_lvs.sh)
(cd drc_chip && bash run_drc.sh [../GDS/nz_chip_filled.gds])
```

The dummy fill runs locally on the chip's GDS, with gdstk and NumPy:

```bash
python asic/virtuoso/chip_fill.py nz_chip.gds nz_chip_filled.gds          # pass 1
python asic/virtuoso/chip_fill.py nz_chip.gds nz_chip_filled.gds pass1.db # pass 2
```

These regenerate the figures from the pulled reports:

```bash
python asic/weight_study.py --json asic/programs_reduced.json
python asic/plot_reports.py      # p1, p3, p5
python asic/plot_spectre.py      # the Spectre transients, the sweep and p4
python asic/plot_wave.py         # the testbench waveforms
```

`python main.py --self-test` checks two things. Every shipped program must
still fit the cell's registers exactly. `programs_reduced.json`, which the
testbenches are built from, must still hold those programs, so a retrain
that leaves it stale fails the test.

## Layout of this folder

| Path | What |
|---|---|
| `weight_study.py`, `programs_reduced.json` | Phase 1: the programs in the chip's form |
| `neuron/` | the neuron: `RTL/` (source, testbench, constraints), `TCL/` (Genus, Innovus, Xcelium), `SYN/`, `PNR/`, `LOG/`, `img/` |
| `chip/` | the chip, laid out the same way. `TCL/gen_pads_io.py` writes the pad ring's `pads.io` |
| `virtuoso/` | transistor level for both: `setup.sh`, `chip_setup.sh`, `lvs/`, `drc/`, `pex/`, `spectre/`, `lvs_chip/`, `drc_chip/`, `chip_fill.py`, `GDS/`, `img/` |
| `sync.sh` | the bridge to the server |
| `plot_*.py` | the figures |

The GDS files are not in the repository. A GDS streamed out of Virtuoso
carries the layouts of the AMS CORELIB and IOLIB cells it uses, which belong
to AMS's design kit. `setup.sh` and `chip_setup.sh` write them on the server:
`GDS/nz_neuron.gds`, `GDS/nz_chip.gds` (the design LVS checks), and
`chip_fill.py` makes `GDS/nz_chip_filled.gds` (with the dummy fill).

## What the DRC still reports

The filled chip, `virtuoso/drc_chip/nz_chip_filled.drc.summary.txt`:

| Rule | Count | Source |
|---|---|---|
| `*_REC` (AMTS3, AMTS4) | 311 | guidelines for the spacing of the MET3 blocks, not rules |
| `INFO_*` | 55 | information only |
| `SPAC_SUBDEFAREA_CONN`, `ILL_FLOATING_NET_ERC` | 94, 11 | the IOLIB pad cells' edges at the die boundary |
| `LENGTH_M2SLOT_AML1` | 6 | 3 µm slots inside the VDD3ALLP/GND3ALLP cells' own MET2 |
| `SHORTED_PADS_EQ2_SERC` | 2 | the two VDD and the two GND pads, joined by design |
| `ILL_MISS_MET3BLOCK_AMTS1` | 5 | slivers up to 1 µm tall where the pad rows meet the core: no 2 × 5 µm block fits within reach of them |

## Traps on the way

- **The login shell is csh.** Bash scripts go through `ssh sutd 'bash -s'`.
- **def2oa needs `-refViews abstract`.** Otherwise flipped cells are placed
  by their layout's bounding box and land shifted. On the chip,
  `chip_place.py` sets every instance's transform from the DEF and LEF
  instead.
- **AMS FILL2–FILL25 cells hold dummy transistors.** The LVS netlist must
  include them. FILLANT leaves floating diodes, and FILLRT holds
  resistors, so neither is used. FILL1 has no well taps, so long runs of it
  fail the 50 µm tap rule.
- **Quantus 21.2 needs a patch.** It rejects the kit's QRC setup, which
  repeats an option, so `virtuoso/pex/` uses a patched copy.
- **The pad ring is spaced to its slots.** The pads' MET3 is slotted except
  near their edges, so the gaps between pads are multiples of 100 µm plus
  at most 4 µm.
- **The deck only recognises fill shaped exactly 2 × 5 µm.** Any other
  isolated shape is flagged as a floating net.

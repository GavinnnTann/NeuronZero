# ASIC workflow: RTL to a verified chip on the SUTD Cadence server

This guide takes a digital design (Verilog) through to an LVS-clean, filled
GDS in the AMS C35B3 process (0.35 µm, 3.3 V), using the Cadence tools on the
SUTD server. It was written from NeuronZero's ASIC, where one reprogrammable
neuron was laid out as a hard macro and ten copies went on a chip with an I2C
loader and a pad ring. That project is the working reference: every script
named here exists in this repository under `asic/`.

It is meant to be read by people **and** by Claude Code. An agent starting a
new project should read it top to bottom, follow section 1 once, and copy and
adapt the scripts as described in sections 5 and 6.

**Contents**

1. [One-time setup: network, SSH key, workspace](#1-one-time-setup-network-ssh-key-workspace)
2. [What the server is like](#2-what-the-server-is-like)
3. [Moving files and running jobs: sync.sh](#3-moving-files-and-running-jobs-syncsh)
4. [The flow at a glance](#4-the-flow-at-a-glance)
5. [The flow, stage by stage](#5-the-flow-stage-by-stage)
6. [Adapting it to a new design](#6-adapting-it-to-a-new-design)
7. [Traps that cost a debugging round each](#7-traps-that-cost-a-debugging-round-each)
8. [Rules for Claude Code](#8-rules-for-claude-code)
9. [Reference: where everything is](#9-reference-where-everything-is)

---

## 1. One-time setup: network, SSH key, workspace

### 1.1 Network and accounts

* The server is only reachable **on the campus network or over the SUTD
  VPN**.
* Each person logs in with **their own** SUTD Cadence account (student ID
  and password). Never share an account. Never write a password into a
  file, a script or a chat with an agent.

### 1.2 Local tools

* **Git**, with **Git Bash** on Windows. Every script here is bash.
* **Python 3.11+** with `numpy`, `matplotlib` and `gdstk`, for the fill
  script and the plots: `pip install numpy matplotlib gdstk`.
* Optional, to see Cadence's GUI live: an X server (VcXsrv or MobaXterm
  on Windows, XQuartz on macOS). The flow below never needs one. It draws
  its pictures headless.

### 1.3 SSH: a key, a host entry, and the password exactly once

The scripts use `ssh -o BatchMode=yes`, which never asks for a password. So
each person installs an SSH key on the server once. After that, `ssh sutd`
logs in without a password.

**Step 1: make a key** (skip if `~/.ssh/id_ed25519` exists):

```bash
ssh-keygen -t ed25519 -C "your-email@mymail.sutd.edu.sg"   # Enter for the default path; a passphrase is optional
```

**Step 2: add the host entry** to `~/.ssh/config`
(`C:\Users\<you>\.ssh\config` on Windows). Use your own student ID:

```
Host sutd
    HostName <server address>     # from your course instructions
    Port <port>
    User <your-student-id>
    ForwardX11 yes
    ForwardX11Trusted yes
    Compression yes
    KexAlgorithms +diffie-hellman-group14-sha1,diffie-hellman-group1-sha1
    HostKeyAlgorithms +ssh-rsa
    PubkeyAcceptedAlgorithms +ssh-rsa
```

The last three lines let a current client talk to the server's older
OpenSSH (7.4). The `ForwardX11` lines are only for the optional live GUI.

**Step 3: install the key.** This is the one command that asks for your
SUTD password:

```bash
# Git Bash, macOS, Linux:
cat ~/.ssh/id_ed25519.pub | ssh sutd "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

```powershell
# Windows PowerShell:
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | ssh sutd "mkdir -p ~/.ssh && chmod 700 ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys"
```

(`ssh-copy-id sutd` does the same on macOS and Linux.) You will see an "AMS
410 PDK INIT" banner. That is normal (section 2).

**Step 4: check.** This must print `ok` without asking for anything:

```bash
ssh -o BatchMode=yes sutd 'echo ok'
```

If it still asks for a password, run `ssh sutd "ls -la ~/.ssh"`. The folder
must be `drwx------` and `authorized_keys` must be `-rw-------`. If not,
redo the `chmod`s.

### 1.4 Your workspace on the server

Pick one folder under your home for the project, for example `~/MyChip`.
**No spaces in the name**: Genus and Innovus break on paths with spaces.
`sync.sh` creates it on the first push. Tell it the name once per shell:

```bash
export SUTD_REMOTE=MyChip      # default in the reference project: 2D2_Group_5
```

Keep everything the flow generates inside that folder. Never write into
another person's folder, or into your course or homework folders.

---

## 2. What the server is like

| | |
|---|---|
| Host | `dic2a`, CentOS 7, reached as `ssh sutd` |
| Login shell | **csh**. Run bash scripts by piping them: `ssh sutd 'bash -s' < script.sh` |
| Login banner | `.cshrc` sources `/home/usr/cad_tools/SCRIPT/SCRIPT_USR/cshrc_st`, which sets up every tool and prints the AMS PDK banner. **The banner breaks `scp` and `sftp`**, so files go through `sync.sh` (section 3) |
| Process kit | AMS 4.10, `$AMS_DIR=/home/usr/cad_tools/PDK/AMS410`. Process `c35b3` / option `C35B3C0`: 3 metals, 3.3 V. Cell libraries CORELIB (standard cells), IOLIB_3M (pads) |
| Genus 22.1, Innovus 22.3 | on PATH (`/home/usr/cad_tools/EDA/cdns/DDIEXPORT22.32.000/bin`) |
| Xcelium 23.03 | `xrun` on PATH |
| Virtuoso IC6.1.8 | `virtuoso`, `def2oa`, `strmout`, `ihdl`, `si` on PATH |
| Spectre 23.1 | `spectre` on PATH. Models in `$AMS_DIR/spectre/c35` |
| Quantus 21.2 | `quantus` on PATH |
| PVS 22.2 | **not the `pvs` on PATH** (that one is Pegasus). Use `/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin/pvs`; the scripts set PATH for it |
| Headless GUI | `xvfb-run` exists, so layouts can be drawn to PNG with no display |
| Python on the server | 3.6, standard library only. Server-side scripts must not need numpy |
| Licences | come from the site script; nothing to set |

---

## 3. Moving files and running jobs: sync.sh

Copy `asic/sync.sh` into your project's ASIC folder. It moves files as a
base64 tar stream through ssh, past the banner.

```bash
asic/sync.sh push <dir>               # sources in asic/<dir>  ->  ~/$SUTD_REMOTE/<dir>
asic/sync.sh run  <dir> <script.sh>   # run a local bash script on the server, in that folder
asic/sync.sh pull <dir> <paths...>    # ~/$SUTD_REMOTE/<dir>/<paths>  ->  asic/<dir>
```

* **`push` sends sources only.** That means Tcl, shell, Python, SKILL
  (`.il`), PVS rules, constraints, Makefiles and `RTL/`. It never sends
  outputs, because a stale pulled copy of a report or GDS once overwrote a
  fresh one on the server. Edit sources locally and push; let outputs flow
  back only through `pull`.
* **`push` refuses files with CRLF line endings.** On Linux, a CRLF
  shebang makes a script fail without a word. In Git, add
  `asic/** text=auto eol=lf` to `.gitattributes`.
* **Long jobs:** start them detached and poll for a marker file, so a
  dropped connection doesn't kill them:

  ```bash
  # job.sh, run with: asic/sync.sh run chip job.sh
  rm -f DONE
  nohup bash -c 'make pnr > LOG/make_pnr.out 2>&1; date > DONE' > /dev/null 2>&1 < /dev/null &
  ```

  Then check with a script containing `ls DONE; tail -3 LOG/make_pnr.out`.
* Make doesn't rerun a stage whose stamp file (`make/pnr`, `make/syn`)
  exists. Delete the stamp to force a rerun. A Tcl stage that fails prints
  `[ERROR]: design_<stage> failed` but may still leave the old outputs in
  place, so grep for it before trusting a result.

---

## 4. The flow at a glance

```
 local (Python)                server (Cadence)                              local again
 ──────────────                ────────────────                              ───────────
 P1 size the design  ─┐
 P2 golden vectors   ─┼─ push ─► Xcelium: RTL simulation
                      │          Genus: synthesis ─► Xcelium: gate simulation
 P3                   │          Innovus: place & route ─► Xcelium: layout simulation + SDF
                      │              outputs: LEF, DEF, netlists, SDF, timing models
 P4                   │          Virtuoso: real transistor layout (GDS) + schematic
                      │          PVS: LVS and DRC ─► Quantus: parasitics ─► Spectre: analog sim
 P5 pad ring, vectors ┘          Genus + Innovus: the chip (macros + pads)
                                 Virtuoso: chip GDS ─► PVS LVS
                      ◄─ pull ── GDS
 chip_fill.py: dummy fill ─ push ─► PVS DRC (twice: fill, check, fill the gaps, check)
 plot_*.py: figures   ◄─ pull ── reports
```

Python does three jobs:

* it **prepares inputs** the tools need (sizing, test vectors, pad positions);
* it **bridges gaps** between tools (exact placement in Virtuoso, dummy fill);
* it **turns reports into figures**.

Cadence does the design work, driven entirely by scripts (Tcl, SKILL, PVS
rule files, shell). Nothing is clicked by hand, so every result can be
reproduced with one command.

---

## 5. The flow, stage by stage

Paths are relative to `asic/` in the reference project. "Copy" means copy it
into your own project's `asic/` and edit it as section 6 says.

### P1: Size the design (local Python)

Work out the smallest datapath that still does the job exactly, before
writing RTL. In NeuronZero, `weight_study.py` reduced all 69 trained programs
to `a·x + k >= 0` and found that 4-bit weights and an 8-bit bias are exact on
all 512 inputs. It writes `asic/programs_reduced.json`, the single source
of truth that the testbenches are generated from; `sync.sh push` sends it
up with every push, so the server never runs on a stale copy.

*Reusable idea:* derive the hardware's word widths from your real workloads,
check them exhaustively, and keep the result as a file that the test vectors
are built from. *Specific:* the script itself.

### P2: RTL and a self-checking testbench (Xcelium)

* RTL goes in `<block>/RTL/SRC/`, the testbench in `<block>/RTL/TB/`, and
  the clock constraint in `<block>/RTL/SDC/constrain.sdc`.
* A vector generator (`neuron/RTL/TB/gen_vectors.py`, standard-library
  Python so it runs on the server) turns the golden model into `.mem` files.
  The testbench reads them and compares every output. It ends by printing
  `TB PASS` or `TB FAIL`. **Mutation-test it once:** corrupt one expected
  value and confirm it fails.
* Run: `python3 RTL/TB/gen_vectors.py`, then `make sim_rtl`. The log is
  `LOG/SIM_rtl.log`.

### P3: Synthesis and place & route of a block (Genus, Innovus)

The flow is the site's AMS410 template (Mayer, 2024), fixed and extended.
Copy the whole `neuron/` folder layout: `Makefile`, `TCL/`, `RTL/`, and
empty `LOG/ SYN/ PNR/ WORK_1SYN/ WORK_2PNR/ WORK_XSIM/`.

| Step | Command | Script | Main outputs |
|---|---|---|---|
| Synthesis | `make syn` | `TCL/rtl2syn.tcl` | `SYN/<design>_sync.v`, delays SDF, `LOG/SYN_*.rpt` |
| Gate simulation | `make sim_syn` | `TCL/xsim_run.tcl -syn` | `LOG/SIM_syn.log` |
| Place & route | `make pnr` | `TCL/syn2gds.tcl` → `syn2gds_proc.tcl` | `PNR/`: DEF, netlists, SDF, LEF, `.lib` timing models, `LOG/PNR_*.rpt` |
| Layout simulation | `make sim_pnr` | `TCL/xsim_run.tcl -pnr` | `LOG/SIM_pnr.log` |
| Pictures | `make snap` | `TCL/snap.tcl` under `xvfb-run` | `LOG/img/*.png` |

`TCL/config.tcl` holds the design name, file lists and library paths.
`TCL/mmmc_view.tcl` holds the timing corners. `syn2gds_proc.tcl` does:

* the floorplan and power ring;
* supply straps out to the block edge, made into pins so a chip can reach
  them;
* placement, clock tree, hold fixing, routing and plain fillers;
* the checks: DRC, connectivity and antenna;
* the exports.

**Pass criteria:** `TB PASS` at RTL, gates and layout; positive setup and
hold slack in `LOG/PNR_timing/`; "No DRC violations", "Found no problems"
and "No Violations Found" in the three check reports.

### P4: The block at transistor level (Virtuoso, PVS, Quantus, Spectre)

Innovus only knows cell outlines. This stage builds the real layout and
proves it matches.

| Step | Run (from `virtuoso/`) | What it does |
|---|---|---|
| Workspace + GDS + schematic | `bash setup.sh` | Writes `cds.lib`, makes the AMS start-up files with `ams_cds -tech c35b3 -nocds`, imports the DEF with `def2oa`, binds every cell to its transistor layout (`swap_layout.il`), labels pins (`label_pins.il`), streams out `GDS/<block>.gds`, and imports Innovus's LVS netlist as a schematic (`ihdl`) |
| LVS | `cd lvs && bash run_lvs.sh` | Netlists the schematic to CDL with `si`, then PVS layout-vs-schematic. Pass: `Run Result : MATCH` in `*.lvs.rep.cls` |
| DRC | `cd drc && bash run_drc.sh` | PVS DRC with the AMS rules, plus a per-rule summary. A block shows only chip-level fill and density results; those belong to the chip |
| Extraction | `cd pex && bash run_pex.sh` | Quantus, from a patched local copy of the kit's QRC setup (section 7). Writes a DSPF with every wire's R and C |
| Transistor simulation | `cd spectre && python3 make_tb.py [--dspf ../pex/<block>_rc.dspf] && spectre ... && python3 check.py` | `make_tb.py` writes a Spectre testbench that drives the block like the RTL testbench. `check.py` turns the waveforms back into digital answers and checks them. `sweep.sh` repeats it at faster clocks for the speed limit |
| Pictures | `xvfb-run -a virtuoso -replay snap_layout.il` | Layout PNGs |

### P5: The chip (macros + glue logic + pad ring)

1. **RTL:** a core (`chip/RTL/SRC/nz_core.v`: the macros plus the bus
   interface) and a top (`nz_chip.v`) that instantiates IOLIB_3M pads:
   ICP/ICUP/ISP/ICDP inputs, BU4P outputs, BBC4P bidirectional (wired
   open-drain for I2C), and VDD3ALLP/GND3ALLP supplies. Reusing existing RTL
   (here the FPGA's I2C target) saves a stage of verification.
2. **Test vectors:** `chip/RTL/TB/gen_chip_vectors.py`, with a testbench
   that acts as the real host (an I2C master).
3. **Pad positions:** `chip/TCL/gen_pads_io.py` writes `RTL/SDC/pads.io`.
   The die size and pad gaps follow the pad-slotting rule in section 7.
4. **Genus:** reads the macro's `.lib`, and keeps the pads and the macros
   as they are.
5. **Innovus** (`chip/TCL/syn2gds_proc.tcl`):
   * the pad ring with corners and spacers;
   * the macros at fixed places with halos;
   * a core ring, power stripes and straps from the supply pads;
   * the glue logic in the channel between the macros;
   * the same checks and exports as P3.
6. **Virtuoso assembly:** `virtuoso/chip_setup.sh` runs `def2oa`, then
   `chip_place.py` (Python) computes every instance's exact transform from
   the DEF and LEF, and `place_chip.il` applies it. Then `strmout` writes
   `GDS/<chip>.gds`.
7. **Chip LVS:** `virtuoso/lvs_chip/run_lvs.sh`, with the pad fixes in
   section 7.
8. **Dummy fill** (local Python, `virtuoso/chip_fill.py`, needs gdstk):
   pull the GDS, then:

   ```bash
   python virtuoso/chip_fill.py nz_chip.gds nz_chip_filled.gds          # pass 1
   # push nz_chip_filled.gds, run drc_chip/run_drc.sh on it, pull the .drc.db
   python virtuoso/chip_fill.py nz_chip.gds nz_chip_filled.gds pass1.db # pass 2: fills what pass 1 missed
   ```

   Then DRC once more. LVS always runs on the **unfilled** GDS.
9. **Chip DRC:** `virtuoso/drc_chip/run_drc.sh [../GDS/<chip>_filled.gds]`.

*Trap:* the chip's SDF treats each macro as a sealed cell, so its gate-level
simulations put no delays or timing checks inside the macros unless the
testbench also annotates the macro's own routed SDF onto every instance
(`tb_nz_chip.sv` does, ten `$sdf_annotate` calls). Check the "Tchecks
Annotated" line in `LOG/SIM_pnr.log`: it went from 2.6% to 25% here, which
is what the neuron alone reaches.

### P6: Bring results home

* `sync.sh pull` the reports, netlists, DEF/SDF and pictures. Gzip GDS
  files over a few MB before committing.
* `plot_reports.py`, `plot_spectre.py` and `plot_wave.py` turn reports into
  figures for the README.
* Add a check to the project's own test suite that the golden-model file
  the testbenches use is still current.

---

## 6. Adapting it to a new design

**Reusable as-is:**

* `sync.sh`, the Makefile, `xsim_run.tcl`, `snap.tcl`, `mmmc_view.tcl`
* `virtuoso/setup.sh` flow, `swap_layout.il`, `label_pins.il`, `snap_*.il`
* `lvs/`, `drc/`, `pex/` wrappers and their rule files
* `chip_place.py`, `place_chip.il`, `chip_fill.py`, `drc_chip/`, `lvs_chip/`
* the plot scripts (they parse standard Cadence reports)

**Edit for every design:**

| File | What to change |
|---|---|
| `TCL/config.tcl` | `DESIGN_NAME`, testbench name, RTL file list, library paths for any macros |
| `RTL/SDC/constrain.sdc` | clock period, I/O delays and false paths |
| `RTL/TB/*` and the vector generator | your testbench and golden model |
| `TCL/syn2gds_proc.tcl` | die/core size, pin placement (`pins.io`), macro placement, stripe and strap positions, hold margin |
| `chip/RTL/SRC/<top>.v`, `chip/TCL/gen_pads_io.py` | the pad list, pad types and die size |
| `virtuoso/*` | the block, cell and library names (`nz_neuron`, `NZ_NEURON`, `nz_chip`) appear in each script; search and replace them |
| `spectre/make_tb.py`, `check.py` | the stimulus and what to check |

**Process-specific (redo for another PDK):** layer numbers and rules in
`chip_fill.py`, the PVS rule includes and the LVS tweaks, the IOLIB pad
names and spacing rules, and the model include order for Spectre.

**Recipe for a new block:** copy `neuron/` → edit `config.tcl`, RTL, SDC
and testbench → `make sim_rtl syn sim_syn pnr sim_pnr` → copy `virtuoso/` →
rename → `setup.sh`, LVS, DRC, (PEX, Spectre). **For a chip:** add a
`chip/` like the reference one, then `chip_setup.sh`, chip LVS, fill ×2,
chip DRC.

---

## 7. Traps that cost a debugging round each

**Server and files**

* **csh login, and a banner on every login.** Pipe bash with `bash -s`;
  never use `scp` or `sftp`; use `sync.sh`.
* **Spaces in the folder path** break Genus and Innovus.
* **CRLF line endings** make Linux scripts fail silently.
* **Pushing outputs** overwrites fresh results. Push sources only.

**Innovus**

* Set a CTS route type that a 3-metal stack can satisfy:
  `create_route_type -top_preferred_layer MET3 -bottom_preferred_layer MET2`.
* SI analysis needs `timing_analysis_type ocv`.
* Timing-model export needs both views for setup and hold
  (`set_analysis_view -setup {wc bc} -hold {wc bc}`).
* `write_netlist -include_phys_cells` takes a list of cells. Include the
  FILL cells (they hold dummy transistors) and TIE cells, or LVS fails.
* Use plain `FILL*` fillers. `FILLANT*` leaves floating antenna diodes
  (an ERC error), and `FILLRT*` contains resistors.
* Let signals **prefer** MET2/MET3 (`set_db <nets> .bottom_preferred_layer
  [get_db layers MET2]`) in sparse areas. Long MET1 wires through empty
  rows leave room only for FILL1, which has no well taps, and the n-well
  tap rule (50 µm) fails. A **hard** MET2 floor causes shorts at macro
  pins instead.
* Pads' core pins are wide. Strap them to the ring with ≤ 20 µm MET2
  straps, kept ≥ 5 µm apart. A MET2 hole under 4.25 µm wide counts as a
  slot and must then be 30 µm long.
* Stylus gotchas:
  * attribute access is `get_db [get_db insts X] .bbox`;
  * `.core_bbox` is nested (take `lindex 0`);
  * use `route_eco -fix_drc` (not `route_design -fix_drc`);
  * `cut_rows` doesn't exist in stylus: use hard place blockages.

**Virtuoso and LVS**

* `def2oa` must use `-refViews abstract`. Otherwise flipped cells are
  placed by the layout's bounding box and land a row off, which shorts
  VDD to VSS.
* On a chip, `def2oa` still misplaces pads and macros. `chip_place.py`
  places from DEF and LEF. IOLIB pads have LEF `ORIGIN 0 5.4` and corners
  `5.4 5.4`. DEF→OA orientations: N→R0, S→R180, FN→MY, FS→MX, W→R90,
  E→R270. OpenAccess stores `/` in names as `#2f`; use `-noModHier` to
  keep names flat.
* PVS reads pin text on the PIN layers (GDS 61/2–4, pads 61/10). def2oa
  doesn't create it, so `label_pins.il` does. Run LVS flat.
* auCdl netlisting: `si -batch -command netlist` (not `nl`).
* `cds.lib` must define `ESDLIB` for the pad cells.
* Chip LVS with IOLIB pads:
  * Tie the supply pads' `A` pin to its rail in the CDL.
  * Define `short_via` as a filtered resistor in the CDL, and add
    `lvs_filter_device rx ( short_via ) -short;` to the rules.
  * The pads' junction diodes have area but no perimeter in their
    schematics. Compare them by area only, with an `lvs_check_property`
    procedure placed **before** the kit include.

**DRC, fill and density**

* The kit has no fill generator. The rules want MET2 ≥ 30 % and POLY1
  ≥ 14 % die density, plus 2 × 5 µm top-metal stress blocks wherever top
  metal is more than 10 µm away.
* **Every fill shape must be exactly 2 × 5 µm.** That is how the deck
  recognises fill. Any other isolated shape is flagged as a floating net
  (ERC).
* Pad spacing: pads' MET3 is slotted except about 15 µm at each edge, so
  gaps between pads must be multiples of 100 µm plus at most 4 µm. Don't
  place 0.1 µm spacers next to pads.
* Expected leftovers from IOLIB cells, not design errors:
  * `SPAC_SUBDEFAREA_CONN` and `ILL_FLOATING_NET_ERC` at pad edges;
  * `LENGTH_M2SLOT_AML1` (slots inside VDD3ALLP);
  * `SHORTED_PADS_EQ2_SERC` (twin supply pads);
  * `_REC` guideline results.

**Quantus and Spectre**

* Quantus 21.2 rejects the kit's `RCXspiceINIT` and `RCXdspfINIT`, which
  repeat `-extract_mos_diffusion_res_by_device`. `run_pex.sh` merges the
  option in a local copy. Extracted MOS models `nmos4`/`pmos4` map to
  `modn`/`modp`.
* Spectre include order: `process.scs`, then
  `processOption/C35B3C0.scs`, then `cmos53.scs section=cmostm` (or
  `cmosws`). An include without the `.scs` extension is read as SPICE.

---

## 8. Rules for Claude Code

* Check the connection first: `ssh -o BatchMode=yes sutd 'echo ok'`. If it
  fails, ask the user to do section 1.3. **Never ask for, store or type the
  user's password.**
* Work only inside `~/$SUTD_REMOTE`. Never modify other folders in the
  user's home.
* Edit sources locally, `sync.sh push`, run with `sync.sh run`, and bring
  results back with `sync.sh pull`. Never push outputs.
* Run jobs over a minute detached, with a `DONE` marker (section 3). Before
  trusting a rerun, check its log for `[ERROR]` and confirm the output's
  timestamp changed.
* Treat a result as passed only on the explicit markers: `TB PASS`, `Run
  Result : MATCH`, Innovus's "No DRC violations" / "Found no problems" /
  "No Violations Found", positive slack, and a DRC summary whose remaining
  rules are all in the expected-leftovers list.
* After a design change, rerun everything downstream of it, from the
  simulation to the DRC.
* Draw pictures headless (`make snap`, `xvfb-run -a virtuoso -replay
  snap_*.il`), save them under `asic/<block>/img/`, and pull them.
* Gzip large GDS before committing. Keep the ASIC folder LF-only.

---

## 9. Reference: where everything is

In this repository:

| Path | What |
|---|---|
| `asic/README.md` | NeuronZero's ASIC: results, register map, and what DRC leaves |
| `asic/sync.sh` | the bridge to the server |
| `asic/weight_study.py`, `asic/programs_reduced.json` | P1 sizing |
| `asic/neuron/` | the block flow: `Makefile`, `TCL/`, `RTL/{SRC,TB,SDC}`, outputs in `SYN/ PNR/ LOG/`, pictures in `img/` |
| `asic/chip/` | the chip flow, laid out the same way; `TCL/gen_pads_io.py` |
| `asic/virtuoso/setup.sh`, `*.il` | the block in Virtuoso |
| `asic/virtuoso/{lvs,drc,pex,spectre}/` | LVS, DRC, extraction, transistor simulation |
| `asic/virtuoso/chip_setup.sh`, `chip_place.py`, `place_chip.il` | the chip in Virtuoso |
| `asic/virtuoso/{lvs_chip,drc_chip}/`, `chip_fill.py` | chip LVS, DRC and fill |
| `asic/plot_reports.py`, `plot_spectre.py`, `plot_wave.py` | figures |

Reference results: the neuron macro is 266 × 263 µm, 237 cells, and matches
LVS with 3,652 devices. The ten-neuron chip is 2290.8 × 1580.8 µm, matches
LVS with 24,955 devices, and has +5.83 ns of setup slack at 50 MHz. Neither
has been fabricated. These are simulation and sign-off results only.

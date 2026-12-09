# Altium schematic

This folder holds two Altium projects:

* `relay_ladder.SchDoc` / `relay_ladder.PrjScr`: the fixed-function ladder
  build, **generated** by a script from the shared component list. The rest
  of this page is about it.
* `NeuronZero/`: a separate, **hand-drawn** project for the reprogrammable
  digipot build (`NeuronZero.PrjPcb`), edited in Altium by hand: its
  schematic (`NeuronZero_Schematic.SchDoc`), its PCB layout
  (`NeuronZero.PcbDoc`), its ActiveBOM (`NeuronZero_BOM.BomDoc`), and the
  outputs Altium generated from it in `Project Outputs for NeuronZero/`:
  the BOM spreadsheet (Rev A), the design-hierarchy report and the output
  status report. The Rev B BOM is `NeuronZero_BOM_Rev_B.xlsx`, at the
  repository root. No script generates it or writes into it.

`relay_ladder.SchDoc` is built by a script rather than hand-forged.

`.SchDoc` is an OLE compound document whose record format Altium has never
published, so it is not something to generate from Python directly. Altium's
scripting engine is the supported route, and `GenerateSchematic.pas` drives it
through the same API the editor uses - from the component list that also
produces the SPICE netlist, the LTspice schematic, the Protel netlist and the
BOM, so none of the five can drift apart.

## Build it

```
python src/altium_export.py --run
```

That resolves Altium from the registry, runs the script, collects the
document and checks it. To drive it by hand instead, open
`relay_ladder.PrjScr` in Altium and use **DXP > Run Script**, picking `Main`.

Rebuilds are idempotent: the script clears the sheet before placing, so
running it twice does not leave two copies of every part stacked on each
other.

## What it draws

19 relays (9 input + 8 border + 1 centre + 1 output, all G6S-2 DC5), 43 parts,
263 pins, 534 mA of coil, on a custom
22 x 16.5 inch sheet.

Every part carries its designator, comment, PCB footprint and - where the
component list commits to a specific part - `Manufacturer` and `Manufacturer
Part Number`, which is what Altium's part search and ActiveBOM key off:
19 Omron Electronics, 10 onsemi, 2 Toshiba, 2 Texas Instruments. Passives are left generic rather than given invented part numbers,
because a wrong MPN on a BOM is worse than an absent one.

**Connectivity is by net label.** Each pin carries a short stub with the net
name on it rather than a routed wire. Altium builds its netlist from net
*names*, so a labelled stub is exactly as connected as a drawn wire - and
auto-routing 263 pins legibly is a problem worth not having. Run
**Design > Netlist** and you will get the same nets as
`circuit/relay_ladder_protel.net`.

## Four traps, all of which fail quietly

* **`eCreate_GlobalCopy` clones Altium's global template**, and that template
  carries whatever library part was last placed. Every component came out
  owned by `SamacSys.SchLib` with the `DesignItemId` of a JST PH connector,
  its pin count, its datasheet link, and a `PartCount` that overrode the one
  the script set. Use `eCreate_Default` for a blank object.
* **Primitives carry an `OwnerPartId`** and Altium draws only those matching
  the component's `CurrentPartID`. Leave them unset and the body, the pins
  and the designator are all silently not drawn - a sheet of bare net labels.
  `OwnerPartId` belongs to `ISch_GraphicalObject`, so it is not a property of
  the implementation.
* **`SheetSizeX/Y` are ignored unless `UseCustomSheet` is set.** Without it
  the document stays A4 while the layout spans an A2, and most of the parts
  sit above the sheet edge looking simply absent.
* **A document from `OpenNewDocument` has no filename**, so `DoFileSave` has
  nowhere to write and does nothing. `DoSafeChangeFileName` is not exposed to
  DelphiScript, so the save goes through `WorkspaceManager:SaveObject` - which
  then ignores its own `FileName` parameter and writes to
  `C:\Users\Public\Documents\Altium`. The exporter collects it from there.

`--run` reads the footprint strings back out of the finished document, so a
build that placed the wrong number of relays fails loudly instead of
reporting success over an empty sheet.

The committed `relay_ladder.SchDoc` predates the rewired component list
(the wired coil drive and the TBD62083 drivers, in #3); rebuild it with
`python src/altium_export.py --run`.

## If scripting is unavailable

`circuit/relay_ladder_protel.net` imports directly: **File > Import > Protel
Netlist**. That gives you components and connectivity without placement, which
is enough to lay out a board.

"""
altium_export.py
================

Produce a real Altium schematic for the relay ladder.

``.SchDoc`` is a closed binary format - an OLE compound document whose record
streams Altium has never published - so it is not something to hand-forge from
Python.  What Altium *does* expose is a scripting engine, and a script can
build a schematic through the same API the editor uses.  So this module emits
a DelphiScript, and Altium turns it into the document:

    circuit_export.LadderCircuit   (the one component list)
        -> altium_export.script()  (DelphiScript)
        -> Altium runs it          (relay_ladder.SchDoc)

The same part list already drives the SPICE netlist, the LTspice schematic,
the Protel netlist and the BOM, so the schematic cannot drift from them
either.

**Connectivity is by net label, not by routed wire.**  Auto-routing a readable
schematic is a hard problem and a badly routed one is worse than none; Altium
builds its netlist from net *names*, so a pin carrying a labelled stub is
exactly as connected as a pin with a wire drawn to it.  Every pin therefore
gets a short stub and a label, which is how a generated sheet stays legible at
forty-odd parts and a couple of hundred pins.

Usage::

    python src/altium_export.py                  # writes altium/
    python src/altium_export.py --run            # ...and runs Altium to build it
    python src/altium_export.py --no-input-rank  # the 10-relay variant
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import time
from pathlib import Path

from circuit_export import LadderCircuit, Part, relay_breakdown

#: Where Altium Designer usually lands. The registry is checked first.
ALTIUM_HINTS = (
    r"C:\Program Files\Design Softwares\Altium\AD25\X2.EXE",
    r"C:\Program Files\Altium\AD25\X2.EXE",
    r"C:\Program Files\Altium\AD24\X2.EXE",
    r"C:\Program Files (x86)\Altium\AD19\X2.EXE",
)

#: Sheet geometry, in mils. Altium's internal unit is 1/10000 inch, and the
#: script converts with MilsToCoord, so everything here stays readable.
COL_WIDTH = 2100
BODY_WIDTH = 600
PIN_PITCH = 100
PIN_LENGTH = 200
STUB = 600
ROW_GAP = 150

#: An A2 sheet is 22.0 x 16.5 inches. Everything has to sit inside that, with
#: a margin for the title block - parts placed off-sheet are invisible until
#: somebody runs a "fit to sheet" and wonders where they went.
SHEET_W, SHEET_H = 22000, 16500
# Far enough in that the pin stubs and their net labels, which extend
# PIN_LENGTH + STUB to the left of each body, still land on the sheet.
LEFT = 1400
TOP = SHEET_H - 900
BOTTOM = 900


def find_altium() -> Path | None:
    """Locate X2.EXE, preferring whatever the registry says is installed."""
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Altium\Builds")
        for i in range(winreg.QueryInfoKey(key)[0]):
            sub = winreg.OpenKey(key, winreg.EnumKey(key, i))
            try:
                root = Path(winreg.QueryValueEx(sub, "ProgramsInstallPath")[0])
            except OSError:
                continue
            exe = root / "X2.EXE"
            if exe.exists():
                return exe
    except (ImportError, OSError):
        pass
    for hint in ALTIUM_HINTS:
        if Path(hint).exists():
            return Path(hint)
    return None


#: Where WorkspaceManager:SaveObject actually writes, whatever it is told.
ALTIUM_DOCS = Path(r"C:\Users\Public\Documents\Altium")


def count_relay_footprints(schdoc: Path) -> int:
    """Count relay footprints in a .SchDoc, as a sanity check on the build.

    ``.SchDoc`` is an OLE compound document, but the records inside it are
    pipe-delimited ASCII, so the footprint strings are findable without
    parsing the container. That is enough to confirm the script placed what
    it was asked to place, rather than trusting that it ran.
    """
    try:
        blob = schdoc.read_bytes().decode("latin-1")
    except OSError:
        return -1
    return blob.count("Relay_THT")


def schdoc_current(schdoc: Path, circuit: LadderCircuit) -> bool:
    """Whether a .SchDoc was built from this component list: every relay
    placed, and every part number the list commits to written into a part.

    The document is read, not assumed from how it was last made, so the
    README says the same thing however often the exporter runs.
    """
    try:
        blob = schdoc.read_bytes().decode("latin-1")
    except OSError:
        return False
    mpns = {manufacturer_of(part)[1] for part in circuit.parts} - {""}
    return (blob.count("Relay_THT") == circuit.relay_count()
            and all(mpn in blob for mpn in mpns))


#: Manufacturer for each part number the component list already names.
#: Only parts the BOM commits to a specific number appear here - passives are
#: left generic rather than given an invented MPN, because a wrong part number
#: on a BOM is worse than an absent one.
MANUFACTURERS = {
    "G6S-2 DC5": "Omron Electronics",
    "TBD62083APG": "Toshiba",
    "SN74HCT595N": "Texas Instruments",
    "1N4148": "onsemi",
}


def manufacturer_of(part: Part) -> tuple[str, str]:
    """(manufacturer, MPN) for a part, or empty strings if it is generic."""
    mpn = getattr(part, "manufacturer_part", "") or ""
    return MANUFACTURERS.get(mpn, ""), mpn


def _library_ref(part: Part) -> str:
    """The symbol name Altium shows in the component properties."""
    return {
        "relay": "RELAY",
        "resistor": "RES",
        "diode": "DIODE",
        "led": "LED",
        "ic": "IC",
        "capacitor": "CAP",
        "connector": "CONN",
    }.get(part.kind, "PART")


def _escape(text: str) -> str:
    """DelphiScript string literal: single quotes double up."""
    return text.replace("'", "''")


def layout(circuit: LadderCircuit) -> list[tuple[Part, int, int]]:
    """Place the parts in columns, tallest-first within their kind.

    Grouping by kind keeps the relay ranks together and reads like the BOM,
    which is what somebody cross-checking the two actually wants.
    """
    order = ("relay", "diode", "resistor", "led", "ic", "capacitor",
             "connector")
    ordered: list[Part] = []
    for kind in order:
        ordered += [p for p in circuit.parts if p.kind == kind]
    ordered += [p for p in circuit.parts if p.kind not in order]

    placed: list[tuple[Part, int, int]] = []
    x, y = LEFT, TOP
    for part in ordered:
        height = max(len(part.pins), 2) * PIN_PITCH + PIN_PITCH
        if y - height < BOTTOM:
            # Column full: step right and start again from the top.
            x += COL_WIDTH
            y = TOP
        placed.append((part, x, y))
        y -= height + ROW_GAP
    return placed


def script(circuit: LadderCircuit, doc_name: str = "relay_ladder",
           doc_path: str = "") -> str:
    """Emit the DelphiScript that builds the schematic inside Altium."""
    placed = layout(circuit)
    out: list[str] = []
    w = out.append

    w("{ ------------------------------------------------------------------")
    w("  relay_ladder - Altium schematic for the relay neural accelerator")
    w("")
    w("  GENERATED by altium_export.py from the same component list that")
    w("  produces the SPICE netlist, the LTspice schematic, the Protel")
    w("  netlist and the BOM. Do not edit this script - edit the generator.")
    w("")
    w(f"  {circuit.relay_count()} relays: {relay_breakdown(circuit)}")
    w(f"  {len(circuit.parts)} parts, "
      f"{circuit.coil_current_ma():.0f} mA of coil")
    w("")
    w("  Connectivity is by net label: every pin carries a short stub with")
    w("  the net name on it. Altium builds its netlist from net names, so a")
    w("  labelled stub is exactly as connected as a drawn wire, and the")
    w(f"  sheet stays readable at {sum(len(p.pins) for p in circuit.parts)} pins.")
    w("  ------------------------------------------------------------------ }")
    w("")
    w("Const")
    w("    { Every primitive belongs to this part, and the component is told")
    w("      to display it. Mismatch here is the difference between a full")
    w("      sheet and a sheet of bare net labels. }")
    w("    PART_ID = 1;")
    w("")
    w("Var")
    w("    SchDoc        : ISch_Document;")
    w("    LastComponent : ISch_Component;")
    w("")
    w("")
    w("Procedure PlaceLabelledPin(Comp : ISch_Component; BodyX, BodyY : Integer;")
    w("                           Row : Integer; PinName, NetName : TString);")
    w("Var")
    w("    Pin   : ISch_Pin;")
    w("    Wire  : ISch_Wire;")
    w("    Lbl   : ISch_Netlabel;")
    w("    PinY  : Integer;")
    w("    EndX  : Integer;")
    w("Begin")
    w(f"    PinY := BodyY - {PIN_PITCH} * Row - {PIN_PITCH};")
    w("")
    w("    Pin := SchServer.SchObjectFactory(ePin, eCreate_Default);")
    w("    If Pin = Nil Then Exit;")
    w("    Pin.Name        := PinName;")
    w("    Pin.Designator  := IntToStr(Row + 1);")
    w("    Pin.Orientation := eRotate0;")
    w(f"    Pin.PinLength   := MilsToCoord({PIN_LENGTH});")
    w("    Pin.Location    := Point(MilsToCoord(BodyX), MilsToCoord(PinY));")
    w("    { eElectricPassive, not ePassive - the TPinElectrical constants")
    w("      all carry the 'Electric' infix, and DelphiScript fails the whole")
    w("      script on the first undeclared identifier it meets. }")
    w("    Pin.Electrical  := eElectricPassive;")
    w("    Pin.OwnerPartId := PART_ID;")
    w("    Comp.AddSchObject(Pin);")
    w("")
    w("    { The pin's electrical end is PinLength to the LEFT of its")
    w("      location, because the pin is drawn pointing out of the body. }")
    w(f"    EndX := BodyX - {PIN_LENGTH};")
    w("")
    w("    Wire := SchServer.SchObjectFactory(eWire, eCreate_Default);")
    w("    If Wire = Nil Then Exit;")
    w("    Wire.Location := Point(MilsToCoord(EndX), MilsToCoord(PinY));")
    w("    Wire.VerticesCount := 2;")
    w("    Wire.Vertex[1] := Point(MilsToCoord(EndX), MilsToCoord(PinY));")
    w(f"    Wire.Vertex[2] := Point(MilsToCoord(EndX - {STUB}), "
      "MilsToCoord(PinY));")
    w("    SchDoc.RegisterSchObjectInContainer(Wire);")
    w("")
    w("    Lbl := SchServer.SchObjectFactory(eNetLabel, eCreate_Default);")
    w("    If Lbl = Nil Then Exit;")
    w("    Lbl.Text     := NetName;")
    w("    Lbl.Location := Point(MilsToCoord(EndX - " + str(STUB) + "),")
    w("                          MilsToCoord(PinY + 10));")
    w("    SchDoc.RegisterSchObjectInContainer(Lbl);")
    w("End;")
    w("")
    w("")
    w("Procedure AddParam(Comp : ISch_Component; AName, AValue : TString);")
    w("Var")
    w("    Param : ISch_Parameter;")
    w("Begin")
    w("    If AValue = '' Then Exit;")
    w("    Param := SchServer.SchObjectFactory(eParameter, eCreate_Default);")
    w("    If Param = Nil Then Exit;")
    w("    Param.Name        := AName;")
    w("    Param.Text        := AValue;")
    w("    Param.OwnerPartId := PART_ID;")
    w("    Param.IsHidden    := True;")
    w("    Comp.AddSchObject(Param);")
    w("End;")
    w("")
    w("")
    w("Procedure PlacePart(Ref, Comment, Footprint, LibRef, Descr : TString;")
    w("                    Manufacturer, MPN : TString;")
    w("                    BodyX, BodyY, PinCount : Integer);")
    w("Var")
    w("    Comp : ISch_Component;")
    w("    Rect : ISch_Rectangle;")
    w("    Impl : ISch_Implementation;")
    w("    H    : Integer;")
    w("Begin")
    w(f"    H := PinCount * {PIN_PITCH} + {PIN_PITCH};")
    w("")
    w("    { eCreate_Default, NOT eCreate_GlobalCopy. GlobalCopy clones")
    w("      Altium's global template, which carries whatever library")
    w("      part was last placed - every component came out owned by")
    w("      SamacSys.SchLib with the DesignItemId of a JST PH connector,")
    w("      an inherited pin count, and a PartCount that overrode the")
    w("      one set below. }")
    w("    Comp := SchServer.SchObjectFactory(eSchComponent, eCreate_Default);")
    w("    If Comp = Nil Then Exit;")
    w("")
    w("    { A component renders nothing unless it has a part to render.")
    w("      Primitives carry an OwnerPartId, and Altium draws only those")
    w("      matching the component's CurrentPartID - leave them unset and")
    w("      the body, the pins and the designator are all silently")
    w("      invisible, which is exactly what a blank-looking sheet means. }")
    w("    Comp.PartCount     := 1;")
    w("    Comp.CurrentPartID := PART_ID;")
    w("    Comp.DisplayMode   := 0;")
    w("")
    w("    Comp.Location          := Point(MilsToCoord(BodyX), MilsToCoord(BodyY));")
    w("    Comp.LibReference      := LibRef;")
    w("    Comp.ComponentDescription := Descr;")
    w("    Comp.Designator.Text   := Ref;")
    w("    Comp.Designator.IsHidden := False;")
    w("    Comp.Comment.Text      := Comment;")
    w("    Comp.Comment.IsHidden  := False;")
    w("")
    w("    Rect := SchServer.SchObjectFactory(eRectangle, eCreate_Default);")
    w("    If Rect <> Nil Then")
    w("    Begin")
    w("        Rect.Location  := Point(MilsToCoord(BodyX), MilsToCoord(BodyY - H));")
    w(f"        Rect.Corner    := Point(MilsToCoord(BodyX + {BODY_WIDTH}),")
    w("                                MilsToCoord(BodyY));")
    w("        Rect.IsSolid   := True;")
    w("        Rect.AreaColor := $00B0FFFF;")
    w("        Rect.Color     := $00000080;")
    w("        Rect.OwnerPartId := PART_ID;")
    w("        Comp.AddSchObject(Rect);")
    w("    End;")
    w("")
    w("    { Manufacturer and MPN are what Altium's part search, ActiveBOM")
    w("      and the supplier panels key off. Without them a component is")
    w("      unorderable however good the symbol looks. }")
    w("    AddParam(Comp, 'Manufacturer', Manufacturer);")
    w("    AddParam(Comp, 'Manufacturer Part Number', MPN);")
    w("    AddParam(Comp, 'Value', Comment);")
    w("")
    w("    { Footprint, so the schematic can push straight through to a PCB. }")
    w("    If Footprint <> '' Then")
    w("    Begin")
    w("        Impl := Comp.AddSchImplementation;")
    w("        If Impl <> Nil Then")
    w("        Begin")
    w("            Impl.ModelName    := Footprint;")
    w("            Impl.ModelType    := 'PCBLIB';")
    w("            Impl.IsCurrent    := True;")
    w("            Impl.Description  := Descr;")
    w("        End;")
    w("    End;")
    w("")
    w("    SchDoc.RegisterSchObjectInContainer(Comp);")
    w("    LastComponent := Comp;")
    w("End;")
    w("")
    w("")
    w("Procedure ClearSheet;")
    w("Var")
    w("    Iter : ISch_Iterator;")
    w("    Obj  : ISch_GraphicalObject;")
    w("    Doomed : TInterfaceList;")
    w("    I    : Integer;")
    w("Begin")
    w("    Doomed := TInterfaceList.Create;")
    w("    Iter := SchDoc.SchIterator_Create;")
    w("    If Iter = Nil Then Exit;")
    w("    Try")
    w("        Obj := Iter.FirstSchObject;")
    w("        While Obj <> Nil Do")
    w("        Begin")
    w("            Doomed.Add(Obj);")
    w("            Obj := Iter.NextSchObject;")
    w("        End;")
    w("    Finally")
    w("        SchDoc.SchIterator_Destroy(Iter);")
    w("    End;")
    w("    For I := 0 To Doomed.Count - 1 Do")
    w("        SchDoc.RemoveSchObject(Doomed.Items[I]);")
    w("    Doomed.Free;")
    w("End;")
    w("")
    w("")
    w("Procedure Main;")
    w("Var")
    w("    Doc : IServerDocument;")
    w("Begin")
    w(f"    Doc := Client.OpenNewDocument('SCH', '{doc_name}', "
      f"'{doc_name}', False);")
    w("    If Doc = Nil Then")
    w("    Begin")
    w("        ShowMessage('Could not create a schematic document.');")
    w("        Exit;")
    w("    End;")
    w("    Client.ShowDocument(Doc);")
    w("")
    w("    SchDoc := SchServer.GetCurrentSchDocument;")
    w("    If SchDoc = Nil Then")
    w("    Begin")
    w("        ShowMessage('No current schematic document.');")
    w("        Exit;")
    w("    End;")
    w("")
    w("    { Bracket the edits. Altium expects modifications to a document to")
    w("      sit inside a Pre/PostProcess pair - it is what gives the change")
    w("      an undo step and stops the editor repainting mid-build. }")
    w("    SchServer.ProcessControl.PreProcess(SchDoc, '');")
    w("")
    w("    { If this document already has content - a previous run, or the")
    w(f"      saved sheet reopened - placing another {len(circuit.parts)} parts on top of it is")
    w("      what produces components stacked on each other. Clear first. }")
    w("    ClearSheet;")
    w("")
    w("    { SheetSizeX/Y are ignored unless the sheet is marked custom -")
    w("      without this the document stays A4, the layout spans an A2's")
    w("      height, and three quarters of the parts sit above the sheet")
    w("      edge where they look simply missing. }")
    w("    SchDoc.UseCustomSheet := True;")
    w(f"    SchDoc.CustomX := MilsToCoord({SHEET_W});")
    w(f"    SchDoc.CustomY := MilsToCoord({SHEET_H});")
    w(f"    SchDoc.SheetSizeX := MilsToCoord({SHEET_W});")
    w(f"    SchDoc.SheetSizeY := MilsToCoord({SHEET_H});")
    w("")

    for part, x, y in placed:
        w(f"    {{ --- {part.ref}  {part.value} --- }}")
        maker, mpn = manufacturer_of(part)
        w(f"    PlacePart('{_escape(part.ref)}', '{_escape(part.value)}',")
        w(f"              '{_escape(part.footprint)}', "
          f"'{_library_ref(part)}',")
        w(f"              '{_escape(part.description)}',")
        w(f"              '{_escape(maker)}', '{_escape(mpn)}',")
        w(f"              {x}, {y}, {max(len(part.pins), 2)});")
        for row, (pin_name, net_name) in enumerate(part.pins):
            w(f"    PlaceLabelledPin(LastComponent, {x}, {y}, {row},")
            w(f"                     '{_escape(pin_name)}', "
              f"'{_escape(net_name)}');")
        w("")

    w("    SchServer.ProcessControl.PostProcess(SchDoc, '');")
    w("    SchDoc.GraphicallyInvalidate;")
    w("    Doc.Modified := True;")
    w("")
    w("    { A document made by OpenNewDocument has no filename, so")
    w("      DoFileSave has nowhere to write and silently does nothing -")
    w("      the schematic comes out correct but lives only in memory.")
    w("      IServerDocument.DoSafeChangeFileName is not exposed to")
    w("      DelphiScript, so the save goes through the workspace manager")
    w("      process instead, which takes the name as a parameter. }")
    if doc_path:
        w("    ResetParameters;")
        w("    AddStringParameter('ObjectKind', 'Document');")
        w(f"    AddStringParameter('FileName', '{_escape(doc_path)}');")
        w("    RunProcess('WorkspaceManager:SaveObject');")
    else:
        w("    Doc.DoFileSave('');")
    w("")
    w(f"    ShowMessage('relay_ladder: {len(circuit.parts)} parts, "
      f"{circuit.relay_count()} relays placed and saved.');")
    w("End;")
    w("")
    return "\n".join(out) + "\n"


def project(script_name: str = "GenerateSchematic.pas") -> str:
    """The .PrjScr wrapper Altium needs in order to run the script."""
    return "\n".join([
        "[Design]",
        "Version=1.0",
        "HierarchyMode=0",
        "",
        "[Document1]",
        f"DocumentPath={script_name}",
        "AnnotationEnabled=1",
        "AnnotateStartValue=1",
        "AnnotationIndexControlEnabled=0",
        "AnnotateSuffix=",
        "AnnotateScope=All",
        "AnnotateOrder=-1",
        "",
    ])


def readme(circuit: LadderCircuit, schdoc: Path) -> str:
    """How to build it, what it contains, and the traps along the way.

    Until *schdoc* is rebuilt from the current component list (see
    :func:`schdoc_current`) the committed document is the one from #2,
    drawn before #3 rewired the list, and the page says so - or, with no
    document there at all, says that instead.
    """
    maker_counts: dict[str, int] = {}
    for part in circuit.parts:
        maker, _mpn = manufacturer_of(part)
        if maker:
            maker_counts[maker] = maker_counts.get(maker, 0) + 1
    makers = ", ".join(f"{n} {name}" for name, n in
                       sorted(maker_counts.items(), key=lambda kv: -kv[1]))
    pins = sum(len(part.pins) for part in circuit.parts)
    if not schdoc.exists():
        stale = """

There is no `relay_ladder.SchDoc` here yet; build it with
`python src/altium_export.py --run`."""
    elif schdoc_current(schdoc, circuit):
        stale = ""
    else:
        stale = """

The committed `relay_ladder.SchDoc` predates the rewired component list
(the wired coil drive and the TBD62083 drivers, in #3); rebuild it with
`python src/altium_export.py --run`."""

    return f"""# Altium schematic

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

{circuit.relay_count()} relays ({relay_breakdown(circuit)}), {len(circuit.parts)} parts,
{pins} pins, {circuit.coil_current_ma():.0f} mA of coil, on a custom
{SHEET_W / 1000:g} x {SHEET_H / 1000:g} inch sheet.

Every part carries its designator, comment, PCB footprint and - where the
component list commits to a specific part - `Manufacturer` and `Manufacturer
Part Number`, which is what Altium's part search and ActiveBOM key off:
{makers}. Passives are left generic rather than given invented part numbers,
because a wrong MPN on a BOM is worse than an absent one.

**Connectivity is by net label.** Each pin carries a short stub with the net
name on it rather than a routed wire. Altium builds its netlist from net
*names*, so a labelled stub is exactly as connected as a drawn wire - and
auto-routing {pins} pins legibly is a problem worth not having. Run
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
  `C:\\Users\\Public\\Documents\\Altium`. The exporter collects it from there.

`--run` reads the footprint strings back out of the finished document, so a
build that placed the wrong number of relays fails loudly instead of
reporting success over an empty sheet.{stale}

## If scripting is unavailable

`circuit/relay_ladder_protel.net` imports directly: **File > Import > Protel
Netlist**. That gives you components and connectivity without placement, which
is enough to lay out a board.
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[3])
    parser.add_argument("--out", type=Path, default=Path("altium"),
                        help="destination directory (default: altium)")
    parser.add_argument("--no-input-rank", action="store_true",
                        help="omit the nine input-latch relays")
    parser.add_argument("--drive", choices=("serial", "direct"),
                        default="serial",
                        help="how the nine coil channels are reached")
    parser.add_argument("--run", action="store_true",
                        help="run Altium to build the SchDoc, and wait for it")
    parser.add_argument("--timeout", type=int, default=600,
                        help="seconds to wait for Altium (default: 600)")
    args = parser.parse_args(argv)

    circuit = LadderCircuit(input_rank=not args.no_input_rank,
                            drive=args.drive)
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    written = {
        "GenerateSchematic.pas": script(
            circuit, doc_path=str((out / "relay_ladder.SchDoc").resolve())),
        "relay_ladder.PrjScr": project(),
        "README.md": readme(circuit, out / "relay_ladder.SchDoc"),
    }
    for name, body in written.items():
        (out / name).write_text(body, encoding="utf-8")

    print(f"Wrote the Altium schematic generator to {out}/")
    print(f"  {circuit.relay_count()} relays ({relay_breakdown(circuit)})")
    print(f"  {len(circuit.parts)} parts, "
          f"{sum(len(p.pins) for p in circuit.parts)} pins")
    for name in written:
        print(f"  {name}")

    if not args.run:
        print("\nOpen relay_ladder.PrjScr in Altium and run Main,")
        print("or re-run with --run to have Altium build it now.")
        return 0

    exe = find_altium()
    if exe is None:
        print("\nAltium not found - install it, or open the .PrjScr by hand.",
              file=sys.stderr)
        return 1

    prj = (out / "relay_ladder.PrjScr").resolve()
    target = (out / "relay_ladder.SchDoc").resolve()
    try:
        if target.exists():
            target.unlink()

        # Passed as ONE string, not a list. Altium needs literal double
        # quotes around the paths, and the list form puts the argument
        # through Windows argument quoting, which escapes every " to \"
        # before Altium sees it. Altium then cannot parse the call, silently
        # ignores ProcName, and opens its "Select Item To Run" picker
        # instead - a modal dialog that never returns in a headless run.
        command = (f'"{exe}" -RScriptingSystem:RunScript('
                   f'ProjectName="{prj}"|'
                   f'ProcName="GenerateSchematic.pas>Main")')
        # WorkspaceManager:SaveObject ignores the FileName parameter and
        # writes into Altium's own documents folder, so the finished
        # document has to be collected from there rather than waited for in
        # place.
        landing = ALTIUM_DOCS / target.name
        if landing.exists():
            landing.unlink()

        print("\nRunning " + exe.name + " ...")
        print("  " + command)
        proc = subprocess.Popen(command)
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            produced = next((p for p in (target, landing)
                             if p.exists() and p.stat().st_size > 0), None)
            if produced is not None:
                time.sleep(3)          # let Altium finish flushing the stream
                if produced != target:
                    shutil.copy2(produced, target)
                    print(f"  collected from {produced.parent}")
                relays = count_relay_footprints(target)
                print(f"  {target.name}  {target.stat().st_size:,} bytes, "
                      f"{relays} relay footprints")
                if relays != circuit.relay_count():
                    print(f"\nExpected {circuit.relay_count()} relays, "
                          f"found {relays}.", file=sys.stderr)
                    return 1
                print("\nSchematic built.")
                return 0
            if (proc.poll() is not None
                    and time.time() > deadline - args.timeout + 30):
                break
            time.sleep(2)

        print(f"\nAltium did not produce {target.name} within "
              f"{args.timeout}s.", file=sys.stderr)
        print("It may be waiting on a licence prompt or a dialog - run the "
              "script from the Altium GUI to see.", file=sys.stderr)
        return 1
    finally:
        # The run deletes the old document before Altium starts, so the
        # page is decided again from whatever the run left: built, stale
        # or gone.
        (out / "README.md").write_text(readme(circuit, target),
                                       encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())

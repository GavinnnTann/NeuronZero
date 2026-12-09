#!/usr/bin/env bash
# LVS of the whole chip with PVS and the AMS C35B3C0 rules: chip_setup.sh's
# GDS (unfilled - the dummy fill is not design) against the transistor CDL
# netlisted from the chip's schematic. Run from asic/virtuoso/lvs_chip.
#
#   1. ihdl: Innovus's LVS netlist (logic, fillers, tie cells, pads, the ten
#      neuron macros) -> NZ_CHIP schematics for nz_chip and nz_core, over
#      CORELIB, IOLIB_3M and NZ_NEURON - each with cmos_sch beneath;
#   2. si (auCdl): that schematic -> cdl/nz_chip.cdl, then two edits:
#      the core's vdd!/gnd! become VDD/VSS, the names the layout's core
#      ring carries; and the supply pads' A pins - which the netlist leaves
#      open, and Innovus wires to the core ring - go on VDD and VSS;
#   3. PVS, flat, transistor against transistor.
set -u
export PATH=/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin:$PATH
cd ..
cp ../chip/PNR/nz_chip_pnr_lvs.v LOG/nz_chip_ihdl.v
ihdl -NOCOPYRIGHT -cdslib cds.lib -PARAM lvs_chip/ihdl.param LOG/nz_chip_ihdl.v \
     < /dev/null > LOG/ihdl_chip.out 2>&1
grep -E "Creating schematic|ERROR" LOG/ihdl_chip.out | head -4
cd lvs_chip
( cd cdl && rm -f nz_chip.cdl && si -batch -command netlist -cdslib ../../cds.lib < /dev/null > si.out 2>&1 )
ls cdl/nz_chip.cdl > /dev/null || { tail cdl/si.out; exit 1; }
python3 - <<'PY'
import re
s = open("cdl/nz_chip.cdl").read()
s = s.replace("vdd!", "VDD").replace("gnd!", "VSS")
# Supply pads: "Xu_pad_vdd0 <A> gnd3o! gnd3r! vdd3o! vdd3r! / VDD3ALLP" - A is
# the first node; put it on its supply.
s, n_vdd = re.subn(r"^(Xu_pad_vdd\d+)\s+\S+", r"\1 VDD", s, flags=re.M)
s, n_gnd = re.subn(r"^(Xu_pad_gnd\d+)\s+\S+", r"\1 VSS", s, flags=re.M)
# The supply pads' cmos_sch join pin A to the pad rails through short_via
# elements (milliohm "RSTAR" straps), which auCdl leaves undefined. In the
# layout those joins are plain metal: define short_via as a resistor of the
# model the deck filters as a short (lvs_filter_device R(RESISTOR) -short).
if "/ short_via" in s and ".SUBCKT short_via" not in s:
    s += "\n.SUBCKT short_via A B\nRS A B 0.001 $[RESISTOR]\n.ENDS\n"
open("cdl/nz_chip_lvs.cdl", "w").write(s)
print("supply pads tied: %d VDD3ALLP, %d GND3ALLP" % (n_vdd, n_gnd))
PY
pvs -lvs -rc_data -gds ../GDS/nz_chip.gds -top_cell nz_chip \
    -source_cdl cdl/nz_chip_lvs.cdl -source_top_cell nz_chip \
    -spice nz_chip.ext.spi lvs_run.pvl < /dev/null > pvs.out 2>&1
echo "pvs exit $?"

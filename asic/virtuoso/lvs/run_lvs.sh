#!/usr/bin/env bash
# LVS of the neuron macro with PVS and the AMS C35B3C0 rules: the GDS that
# strmout wrote against the CDL that si netlists from the schematic, down to
# every CORELIB cell's transistors. Run from asic/virtuoso/lvs on the server.
set -u
export PATH=/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin:$PATH
( cd cdl && si -batch -command netlist -cdslib ../../cds.lib < /dev/null > si.out 2>&1 )   # auCdl: "netlist", not "nl"
ls -la cdl/nz_neuron.cdl || { tail cdl/si.out; exit 1; }
# The schematic's supplies are the CORELIB globals vdd!/gnd!; the layout's
# are the ring pins VDD/VSS. Same nets - give them the same names.
sed 's/vdd!/VDD/g; s/gnd!/VSS/g' cdl/nz_neuron.cdl > cdl/nz_neuron_lvs.cdl
# -rc_data keeps what Quantus needs (pex/run_pex.sh).
# Flat: CORELIB layouts carry well and substrate ties their cmos_sch lacks,
# so cell-by-cell matching fails on pins; compare transistor for transistor.
pvs -lvs -rc_data -gds ../GDS/nz_neuron.gds -top_cell nz_neuron \
    -source_cdl cdl/nz_neuron_lvs.cdl -source_top_cell nz_neuron \
    -spice nz_neuron.ext.spi lvs_run.pvl < /dev/null > pvs.out 2>&1
echo "pvs exit $?"

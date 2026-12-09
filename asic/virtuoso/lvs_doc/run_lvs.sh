#!/usr/bin/env bash
# LVS of the neuron macro's GDS against the report schematic,
# NZ_DOC/nz_neuron/schematic (doc_schematic.py), the same way lvs/ checks
# it against ihdl's schematic: si netlists the schematic down to the
# CORELIB cells' transistors, PVS compares it flat with the layout. A MATCH
# proves the drawing in the report is the circuit that was laid out.
# Run from asic/virtuoso/lvs_doc on the server.
set -u
export PATH=/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin:$PATH
( cd cdl && si -batch -command netlist -cdslib ../../cds.lib < /dev/null > si.out 2>&1 )
ls -la cdl/nz_neuron.cdl || { tail cdl/si.out; exit 1; }
sed 's/vdd!/VDD/g; s/gnd!/VSS/g' cdl/nz_neuron.cdl > cdl/nz_neuron_lvs.cdl
pvs -lvs -gds ../GDS/nz_neuron.gds -top_cell nz_neuron \
    -source_cdl cdl/nz_neuron_lvs.cdl -source_top_cell nz_neuron \
    lvs_run.pvl < /dev/null > pvs.out 2>&1
echo "pvs exit $?"

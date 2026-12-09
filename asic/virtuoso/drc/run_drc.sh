#!/usr/bin/env bash
# DRC of the neuron macro's GDS with PVS and the AMS C35B3C0 rules - the real
# cell geometry, which Innovus only saw as abstracts. Run from asic/virtuoso/drc.
export PATH=/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin:$PATH
pvs -drc -gds ../GDS/nz_neuron.gds -top_cell nz_neuron drc_run.pvl < /dev/null > pvs.out 2>&1
echo "pvs exit $?"

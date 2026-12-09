#!/usr/bin/env bash
# The chip in Virtuoso, after setup.sh has built the neuron's library:
#
#   1. def2oa: Innovus's chip DEF -> NZ_CHIP/nz_chip/layout, over CORELIB,
#      the IOLIB_3M pads and the NZ_NEURON macro;
#   2. chip_place.py + place_chip.il: every instance placed from the DEF and
#      LEF outlines, every cell on its real layout, the ports labelled;
#   3. strmout: GDS/nz_chip.gds, the whole chip down to its transistors.
#
# Run on the server from asic/virtuoso.
set -euo pipefail
HK=/home/usr/cad_tools/PDK/AMS410/cds/HK_C35
mkdir -p LOG GDS
grep -q "^DEFINE NZ_CHIP" cds.lib || echo "DEFINE NZ_CHIP     ./NZ_CHIP" >> cds.lib

rm -rf NZ_CHIP
def2oa -lib NZ_CHIP -libPath ./NZ_CHIP -def ../chip/PNR/nz_chip.def \
       -refLibs "CORELIB IOLIB_3M NZ_NEURON" -refViews "abstract layout" \
       -techRefs TECH_C35B3 -view layout -noModHier -logFile LOG/def2oa_chip.log > /dev/null
grep -E "ERROR" LOG/def2oa_chip.log && exit 1 || true

python3 chip_place.py ../chip/PNR/nz_chip.def LOG/chip_place.txt LOG/chip_labels.txt
virtuoso -nograph -replay place_chip.il -log LOG/place_chip.log < /dev/null > /dev/null 2>&1
grep -E '^\\o \[(INFO|WARN)\]|\*Error\*' LOG/place_chip.log || true

strmout -library NZ_CHIP -topCell nz_chip -view layout \
        -strmFile GDS/nz_chip.gds -layerMap $HK/TECH_C35B3/TECH_C35B3.layermap \
        -convertPin geomAndText \
        -logFile LOG/strmout_chip.log -summaryFile LOG/strmout_chip.sum > /dev/null || true
grep -E "ERROR|Translation" LOG/strmout_chip.log | tail -2
ls -la GDS/nz_chip.gds

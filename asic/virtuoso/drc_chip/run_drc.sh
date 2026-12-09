#!/usr/bin/env bash
# DRC of a chip GDS with PVS and the AMS C35B3C0 rules, and a per-rule
# summary next to it. Run from asic/virtuoso/drc_chip:
#
#   bash run_drc.sh                         the design (chip_setup.sh's GDS)
#   bash run_drc.sh ../GDS/nz_chip_filled.gds   with chip_fill.py's dummy fill
export PATH=/home/usr/cad_tools/EDA/cdns/PVS22-22-005/bin:$PATH
gds=${1:-../GDS/nz_chip.gds}
name=$(basename "$gds" .gds)
rm -f "$name.drc.db"
sed "s/nz_chip.drc.db/$name.drc.db/" drc_run.pvl > "$name.pvl"
pvs -drc -gds "$gds" -top_cell nz_chip "$name.pvl" < /dev/null > "$name.pvs.out" 2>&1
echo "pvs exit $?"
{ echo "PVS DRC of $name.gds, AMS C35B3C0 deck"; grep "Total DRC Results" "$name.pvs.out"
  echo "results per rule (rules with 0 results omitted):"
  grep -E "Rule Check .* finished, [0-9]+ error" "$name.pvs.out" | grep -v ", 0 error" \
    | sed -E 's/ *Rule Check (.*) finished, ([0-9]+) error.*/  \2 \1/' | sort -rn
  for f in ratio_*_die.txt; do [ -s "$f" ] && echo "  density shortfall: $f $(cat "$f")"; done
} > "$name.drc.summary.txt"

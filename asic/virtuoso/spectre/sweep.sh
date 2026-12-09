#!/usr/bin/env bash
# The neuron's speed at transistor level: the full 512-frame Spectre test at
# shorter and shorter clock periods (inputs launched 1 ns after the rising
# edge, as from a register, so the adder gets a full cycle), on the typical (cmostm) and worst-speed
# (cmosws) corners, all in parallel. The fastest period that still passes
# every check is the cell's real fmax at that corner.
#
#   bash sweep.sh            -> sweep/<corner>_<period>/results.json, sweep/summary.txt
set -u
mkdir -p sweep
PERIODS_cmostm="20 10 5 4 3.5 3 2.5"
PERIODS_cmosws="20 10 8 6 5 4.5 4"
for corner in cmostm cmosws; do
  eval periods=\$PERIODS_$corner
  for period in $periods; do
    d=sweep/${corner}_${period}
    rm -rf "$d"; mkdir -p "$d"; cp make_tb.py check.py "$d"/
    (
      cd "$d"
      python3 make_tb.py --corner $corner --period $period \
              --netlist ../../../netlist/netlist > make_tb.out 2>&1
      spectre +aps +mt=4 -64 tb_nz_neuron.scs -raw tb_nz_neuron.raw +log spectre.log \
              < /dev/null > spectre.out 2>&1
      python3 check.py > check.out 2>&1
      rm -rf tb_nz_neuron.raw window_*.csv           # 100+ MB each; keep the verdict
    ) &
  done
done
wait
{
  printf "%-8s %-7s %-6s %-8s %-14s %s\n" corner period MHz result "clk->q (ns)" "power (mW)"
  for corner in cmostm cmosws; do
    eval periods=\$PERIODS_$corner
    for period in $periods; do
      d=sweep/${corner}_${period}
      python3 - "$d" "$corner" "$period" <<'EOF'
import json, sys
d, corner, period = sys.argv[1:]
try:
    r = json.load(open(d + "/results.json"))
    verdict = "PASS" if r["errors"] == 0 else "FAIL(%d)" % r["errors"]
    q = r["clk_to_q_ns"]
    print("%-8s %-7s %-6.0f %-8s %-14s %s" % (corner, period, 1000 / float(period), verdict,
          "%s-%s" % (q["min"], q["max"]), r["power_mw"]["average"]))
except Exception as e:
    print("%-8s %-7s %-6.0f %-8s %s" % (corner, period, 1000 / float(period), "NO RUN", e))
EOF
    done
  done
} | tee sweep/summary.txt

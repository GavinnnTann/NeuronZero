# The report's Vivado material for one routed design: every implementation
# report, and the post-route schematics as PDF - the top level, each module,
# and the whole design flattened to its LUTs, carry chains and flip-flops.
# write_schematic needs the GUI, so run it in GUI mode; it exits by itself.
#
#   cd C:\vrep
#   vivado -mode gui -source "<repo>/Report/scripts/vivado_report.tcl" \
#          -tclargs <design.dcp> <out dir> [flat]
#
# "flat" also draws the whole design on one schematic (sensible only for
# a small design such as relay_neuron_top).

lassign $argv dcp out flat
file mkdir $out
open_checkpoint $dcp
set top [get_property TOP [current_design]]

# --- the reports ----------------------------------------------------------
report_utilization                 -file $out/utilization.rpt
report_utilization -hierarchical   -file $out/utilization_hier.rpt
report_power                       -file $out/power.rpt
report_timing_summary -max_paths 10 -report_unconstrained -file $out/timing_summary.rpt
report_timing -max_paths 1 -nworst 1 -path_type full -input_pins -file $out/timing_worst_path.rpt
report_clock_utilization           -file $out/clock_utilization.rpt
report_drc                         -file $out/drc.rpt
report_methodology                 -file $out/methodology.rpt
report_route_status                -file $out/route_status.rpt
report_io                          -file $out/io.rpt
report_control_sets                -file $out/control_sets.rpt
puts "INFO: reports written to $out"

# --- the schematics ---------------------------------------------------------
proc sch {name cells file} {
    if {[llength $cells] == 0} { return }
    show_schematic -name $name $cells
    if {[catch {write_schematic -force -format pdf -orientation landscape -scope all \
                    -name $name $file} msg]} {
        puts "WARNING: $name: $msg"
    } else {
        puts "INFO: wrote $file ([llength $cells] cells)"
    }
}
# The top level: the module instances and the glue between them.
sch sch_top [get_cells] $out/sch_${top}.pdf
# Each module, its own cells.
foreach c [get_cells -filter {IS_PRIMITIVE == 0}] {
    set n [string map {/ _ [ _ ] _} $c]
    sch sch_$n [get_cells -hierarchical -filter "NAME =~ $c/* && IS_PRIMITIVE"] $out/sch_${n}.pdf
}
if {$flat eq "flat"} {
    sch sch_flat [get_cells -hierarchical -filter {IS_PRIMITIVE}] $out/sch_${top}_flat.pdf
}
# The worst setup path, on its own.
set p [get_timing_paths -max_paths 1 -nworst 1 -setup]
sch sch_worst_path [get_cells -of_objects $p] $out/sch_worst_path.pdf
exit

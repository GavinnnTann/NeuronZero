# Build the CYD relay-board emulator for the CMOD A7-35T, non-project mode:
# synthesis, place, route, reports, bitstream and a flash image.
#
#   cd C:/vcyd        (a SHORT directory with no spaces - see below)
#   vivado -mode batch -source "<repo>/fpga_cyd/scripts/build.tcl"
#
# Two path problems, both from this repository living under a long path
# with spaces in it:
#   * Vivado puts its .Xil scratch tree in the current directory and aborts
#     with "Path length exceeds 248-Byte maximum" if that path is long;
#   * several Vivado commands read a file argument as a list, so a path with
#     spaces becomes several files.
# So everything Vivado writes goes to ./out under the short working
# directory, and the results are copied into fpga_cyd/build/ at the end.

set here  [file dirname [file normalize [info script]]]
set root  [file dirname $here]
set repo  [file dirname $root]
set out   [file normalize ./out]
set dest  [file join $root build]
set part  xc7a35tcpg236-1
set top   cyd_neuron_top
file mkdir $out

set sources [concat [glob -directory [file join $root src] *.v] \
                    [list [file join $repo fpga src_main uart_tx.v]]]
read_verilog $sources
read_xdc [list [file join $root constraints $top.xdc]]

synth_design -top $top -part $part \
    -include_dirs [list [file join $root src]] -flatten_hierarchy rebuilt
report_utilization -file $out/synth_utilization.rpt

opt_design
place_design
phys_opt_design
route_design

report_utilization    -file $out/utilization.rpt
report_utilization    -file $out/utilization_hier.rpt -hierarchical
report_timing_summary -file $out/timing.rpt -max_paths 10
report_power          -file $out/power.rpt
report_drc            -file $out/drc.rpt
report_io             -file $out/io.rpt
# The routed design, for the Vivado GUI (File > Checkpoint > Open) and for
# scripts/readme_figures.tcl.
write_checkpoint -force $out/$top.dcp

set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
puts "WNS: $wns ns"
if {$wns < 0} { error "timing not met: WNS $wns ns" }

write_bitstream -force $out/$top.bit
write_cfgmem -force -format mcs -size 4 -interface SPIx4 \
    -loadbit [list up 0x0 $out/$top.bit] $out/$top.mcs

file mkdir $dest
foreach f [glob -directory $out *.bit *.mcs *.rpt *.dcp] {
    file copy -force $f [file join $dest [file tail $f]]
}
puts "BUILD OK: [file join $dest $top.bit]"

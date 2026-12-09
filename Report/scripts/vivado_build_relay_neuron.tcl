# Build fpga/ (relay_neuron_top: the trained "0" neuron behind a UART) for
# the CMOD A7-35T in non-project mode, so its implementation can be
# documented like fpga_cyd's. fpga/ itself is laid out for VivadoForge;
# this script reads the same sources and constraints without it.
#
#   mkdir C:\vrep\relay_neuron; cd C:\vrep\relay_neuron   (short path, no spaces)
#   vivado -mode batch -source "<repo>/Report/scripts/vivado_build_relay_neuron.tcl"
#
# Writes ./out/relay_neuron_top.dcp (the routed design) and the reports.

set here [file dirname [file normalize [info script]]]
set repo [file dirname [file dirname $here]]
set src  [file join $repo fpga src_main]
set out  [file normalize ./out]
set part xc7a35tcpg236-1
set top  relay_neuron_top
file mkdir $out

read_verilog [glob -directory $src *.v]
read_xdc [list [file join $repo fpga constraints $top.xdc]]   ;# a list: the path has spaces
synth_design -top $top -part $part -flatten_hierarchy rebuilt
report_utilization -file $out/synth_utilization.rpt
opt_design
place_design
phys_opt_design
route_design
write_checkpoint -force $out/$top.dcp
set wns [get_property SLACK [get_timing_paths -max_paths 1 -nworst 1 -setup]]
puts "WNS: $wns ns"
puts "BUILD OK: $out/$top.dcp"

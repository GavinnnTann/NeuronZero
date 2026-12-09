# Load the built bitstream into the CMOD A7 over JTAG. Volatile: it is gone
# at the next power cycle - use flash.tcl to keep it.
#
#   cd C:/vcyd
#   vivado -mode batch -source "<repo>/fpga_cyd/scripts/program.tcl"

set root [file dirname [file dirname [file normalize [info script]]]]
set bit  "$root/build/cyd_neuron_top.bit"
if {![file exists $bit]} { error "no bitstream - run build.tcl first" }

open_hw_manager
connect_hw_server
open_hw_target
set dev [lindex [get_hw_devices xc7a35t*] 0]
current_hw_device $dev
set_property PROGRAM.FILE $bit $dev
program_hw_devices $dev
puts "PROGRAMMED: $bit"
close_hw_manager

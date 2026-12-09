#!/usr/bin/env tclsh
## Xcelium simulation of the RTL, Genus's netlist or Innovus's netlist.
## (The chip's copy: its RTL needs the pad models, and the neuron macro's RTL.)
## Based on the AMS410 template's xsim_run.tcl, changed to run in batch (set
## XSIM_GUI=1 for SimVision), to pass xrun its options as separate words,
## and to log to ../LOG/SIM_<type>.log.
set script_path         [file normalize [file dirname [info script]]]
source $script_path/config.tcl

set xsim_common [list -64bit -timescale 1ns/1ps -access +rwc -top $DESIGN_TB_NAME \
                      {*}[glob ../RTL/TB/*.sv]]
if {[info exists ::env(XSIM_GUI)] && $::env(XSIM_GUI)} { lappend xsim_common -gui }
set std_lib [list]
foreach f $PDK_VERILOG_LIST { lappend std_lib -v $f }

if { [llength $argv] != 1 } {
    err_puts "Please specify the simulation type -rtl|-syn|-pnr"
}
switch -- [lindex $argv 0] {
    "-rtl"  { set kind rtl; set opts [concat $xsim_common $std_lib [glob ../RTL/SRC/*.v] $NEURON_RTL] }
    "-syn"  { set kind syn; set opts [concat $xsim_common $std_lib ../SYN/${DESIGN_NAME}_sync.v $NEURON_GATES -define SDF_SYN_USE] }
    "-pnr"  { set kind pnr; set opts [concat $xsim_common $std_lib ../PNR/${DESIGN_NAME}_pnr.v $NEURON_GATES -define SDF_PNR_USE] }
    default { err_puts "Please specify the simulation type -rtl|-syn|-pnr" }
}
set log ../LOG/SIM_${kind}.log
# Record the ladder's "0" for plot_wave.py (asic/neuron/TCL).
lappend opts -define "DUMP_VCD=\"../LOG/wave_${kind}.vcd\""
info_puts "Simulation Running with Xcelium - [string toupper $kind] -> $log"
info_puts "Args {$opts}"
catch { exec xrun {*}$opts -xmlibdirname xcelium_${kind}.d -l $log >@stdout 2>@stderr }

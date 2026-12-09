# Data for the figures in fpga_cyd/README.md, from the routed checkpoint
# that build.tcl writes. Run after build.tcl, from the same short directory:
#
#   cd C:/vcyd
#   vivado -mode batch -source "<repo>/fpga_cyd/scripts/readme_figures.tcl"
#
# writes, into fpga_cyd/build/:
#   placement.csv   every placed primitive: the top-level block it belongs
#                   to, its site, and the site's x/y on the die (RPM grid)
#   sites.csv       every slice and I/O site on the device, the same way,
#                   for the die outline
#   clock_regions.csv  each clock region's extent, on the same grid
#   pins.csv        each port, its package pin and site
#   utilization_modules.rpt  LUTs and flip-flops per RTL module, from a
#                   synthesis that keeps every module boundary
#
# Then readme_figures.py draws them.

set here [file dirname [file normalize [info script]]]
set root [file dirname $here]
set dest [file join $root build]
set top  cyd_neuron_top
set dcp  [file join $dest $top.dcp]
if {![file exists $dcp]} { error "no routed checkpoint - run build.tcl first" }
file mkdir ./out

# What each RTL module costs. The shipped build lets synthesis optimise
# across module boundaries (-flatten_hierarchy rebuilt), which moves logic
# between instances - pot[2] ends up holding relay-timer and status-reporter
# logic - so its per-instance counts say where cells landed, not what each
# module needs. A second synthesis that keeps every boundary answers that.
set src [concat [glob -directory [file join $root src] *.v] \
                [list [file join [file dirname $root] fpga src_main uart_tx.v]]]
read_verilog $src
read_xdc [list [file join $root constraints $top.xdc]]
synth_design -top $top -part xc7a35tcpg236-1 \
    -include_dirs [list [file join $root src]] -flatten_hierarchy none
report_utilization -hierarchical -file ./out/utilization_modules.rpt
file copy -force ./out/utilization_modules.rpt [file join $dest utilization_modules.rpt]
puts "MODULE UTILIZATION OK"
close_design

# Vivado reads some file arguments as lists, so open the checkpoint from a
# copy at a path with no spaces.
file copy -force $dcp ./out/fig.dcp
open_checkpoint ./out/fig.dcp

# The block a cell belongs to: its first hierarchy level (u_i2c, u_board,
# ...), or "top" for the glue logic in cyd_neuron_top itself.
proc block_of {name} {
    set i [string first / $name]
    if {$i < 0} { return top }
    return [string range $name 0 [expr {$i - 1}]]
}

set f [open [file join $dest placement.csv] w]
puts $f "block,cell,ref,site,x,y"
foreach c [get_cells -hier -filter {IS_PRIMITIVE}] {
    set site [get_sites -of_objects $c]
    if {$site eq ""} { continue }
    puts $f "[block_of $c],$c,[get_property REF_NAME $c],$site,[get_property RPM_X $site],[get_property RPM_Y $site]"
}
close $f

set f [open [file join $dest sites.csv] w]
puts $f "site,type,x,y,used"
foreach s [get_sites -filter {SITE_TYPE =~ SLICE* || SITE_TYPE =~ IOB* || SITE_TYPE =~ RAMB36* || SITE_TYPE =~ DSP48*}] {
    puts $f "$s,[get_property SITE_TYPE $s],[get_property RPM_X $s],[get_property RPM_Y $s],[get_property IS_USED $s]"
}
close $f

set f [open [file join $dest clock_regions.csv] w]
puts $f "region,x0,y0,x1,y1"
foreach r [get_clock_regions] {
    set ss [get_sites -of_objects $r -filter {SITE_TYPE =~ SLICE*}]
    if {[llength $ss] == 0} { continue }
    set xs [lsort -integer [get_property RPM_X $ss]]
    set ys [lsort -integer [get_property RPM_Y $ss]]
    puts $f "$r,[lindex $xs 0],[lindex $ys 0],[lindex $xs end],[lindex $ys end]"
}
close $f

# The pins, with the port each one carries.
set f [open [file join $dest pins.csv] w]
puts $f "port,pin,site,x,y"
foreach p [get_ports] {
    set pin [get_property PACKAGE_PIN $p]
    set s [get_sites -of_objects [get_package_pins $pin]]
    puts $f "$p,$pin,$s,[get_property RPM_X $s],[get_property RPM_Y $s]"
}
close $f
puts "FIGURE DATA OK: $dest"

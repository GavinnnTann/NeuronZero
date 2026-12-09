# Steps the Vivado GUI through the views the report shows, for
# vivado_gui_shots.py to photograph: the device (the routed design on the
# XC7A35T), the device with each module coloured, and the Power,
# Utilization and Timing report windows. Each step writes <flags>/<name>.ready
# and waits for the driver's <name>.done before the next one.
#
#   vivado -mode gui -source vivado_gui_shots.tcl -tclargs <design.dcp> <flags dir> device|reports

lassign $argv dcp flags mode
file mkdir $flags
open_checkpoint $dcp

proc ready {name next} {
    close [open [file join $::flags $name.ready] w]
    wait_done $name $next
}
proc wait_done {name next} {
    if {[file exists [file join $::flags $name.done]]} {
        after 300 $next
    } else {
        after 300 [list wait_done $name $next]
    }
}
set colours {red green blue yellow cyan magenta orange purple}
proc s_device {} { ready device s_modules }
proc s_modules {} {
    set k 0
    foreach c [get_cells -filter {IS_PRIMITIVE == 0}] {
        set cells [get_cells -hierarchical -filter "NAME =~ $c/* && IS_PRIMITIVE"]
        if {[llength $cells]} {
            highlight_objects -color [lindex $::colours [expr {$k % 8}]] $cells
            puts "SHOT: $c = [lindex $::colours [expr {$k % 8}]] ([llength $cells] cells)"
            incr k
        }
    }
    ready device_modules s_end
}
# Reports: open one report first, so the driver can maximise the report
# panel; each report after it opens as the panel's front tab.
proc s_prep {} {
    report_drc -name drc_1
    ready prep s_power
}
proc s_power {} {
    report_power -name power_1
    ready power s_util
}
proc s_util {} {
    report_utilization -name utilization_1
    ready utilization s_timing
}
proc s_timing {} {
    report_timing_summary -name timing_1 -max_paths 10
    ready timing s_end
}
proc s_end {} { close [open [file join $::flags all.done] w]; exit }
after 4000 [expr {$mode eq "reports" ? "s_prep" : "s_device"}]

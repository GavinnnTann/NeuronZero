## Cadence Genus: the NeuronZero chip -> gates, with the neuron as a macro.
## Based on asic/neuron/TCL/rtl2syn.tcl (itself from the AMS410 template).
## Changed for the chip:
##  - nz_neuron is not synthesised again: its timing model from the Phase 3
##    flow (nz_neuron_wc.lib) makes it a library cell, like the pads from
##    c35_IOLIB, so Genus instantiates ten of them as they are;
##  - the pad cells, the supply pads among them, are kept as written.
source ../TCL/config.tcl

set path_rtl ../RTL/SRC
set path_sdc ../RTL/SDC
set path_syn ../SYN
set path_log ../LOG
set neuron_lib ${NEURON_DIR}/PNR/nz_neuron_wc.lib
foreach p [list $PDK_SC_LIB $path_rtl $path_sdc $path_syn $path_log $neuron_lib] { file_check $p }

if {[catch {
    set_db hdl_track_filename_row_col true
    set_db lp_power_unit mW
    set_db init_lib_search_path [list $PDK_SC_LIB [file dirname $neuron_lib]]
    set_db init_hdl_search_path $path_rtl

    read_libs [list $DESIGN_DEFAULT_LIB c35_IOLIB_TYP.lib [file tail $neuron_lib]]
    read_hdl  [glob $path_rtl/*.v]
    elaborate $DESIGN_NAME
    # The pads - supplies included, which drive nothing Genus can see - stay.
    set_db [get_db insts -if {.base_cell.name == *P}] .preserve true
    set_db [get_db insts -if {.base_cell.name == nz_neuron}] .preserve true
    foreach f [glob $path_sdc/*.sdc] { read_sdc $f }

    set_db syn_generic_effort medium
    set_db syn_map_effort     medium
    set_db syn_opt_effort     medium
    syn_generic
    syn_map
    syn_opt

    report_power        > $path_log/SYN_report_power.rpt
    report_area         > $path_log/SYN_report_area.rpt
    report_gates        > $path_log/SYN_report_gates.rpt
    report_qor          > $path_log/SYN_report_qor.rpt
    report_timing       > $path_log/SYN_report_timing.rpt
    check_design -all   > $path_log/SYN_check_design.rpt

    write_hdl > $path_syn/${DESIGN_NAME}_sync.v
    write_sdc > $path_syn/${DESIGN_NAME}_sync.sdc
    write_sdf -timescale ns -nonegchecks -recrem split -edges check_edge \
              -setuphold split > $path_syn/${DESIGN_NAME}_delays.sdf
} msg]} {
    puts "\[ERROR\]: synthesis failed: $msg"
    exit 1
}
exit

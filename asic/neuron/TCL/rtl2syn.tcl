## Cadence Genus: RTL -> gate netlist on the AMS C35 CORELIB.
## Based on the AMS410 template's rtl2syn.tcl (Mayer, 2024). Changed to use
## paths relative to WORK_1SYN - the project sits under "~/2D2_Group 5",
## and Genus splits absolute paths at the space - to fail out instead of
## dropping to the prompt, and to report the gates by cell.
source ../TCL/config.tcl

set path_rtl ../RTL/SRC
set path_sdc ../RTL/SDC
set path_syn ../SYN
set path_log ../LOG
foreach p [list $PDK_SC_LIB $path_rtl $path_sdc $path_syn $path_log] { file_check $p }

if {[catch {
    set_db hdl_track_filename_row_col true
    set_db lp_power_unit mW
    set_db init_lib_search_path $PDK_SC_LIB
    set_db init_hdl_search_path $path_rtl

    read_libs $DESIGN_DEFAULT_LIB
    read_hdl  [glob $path_rtl/*.v]
    elaborate $DESIGN_NAME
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

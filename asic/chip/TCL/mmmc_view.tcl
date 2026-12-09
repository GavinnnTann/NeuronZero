## Innovus multi-mode multi-corner setup for the chip.
## From the AMS410 template's mmmc_view.tcl, with the pad library and the
## neuron macro's own timing models (from the Phase 3 flow) at each corner.
source ../TCL/config.tcl

create_library_set -name max_timing -timing [list \
    $DESING_MAXTIM_LIB \
    $PDK_SC_LIB/c35_IOLIB_WC.lib \
    ${NEURON_DIR}/PNR/nz_neuron_wc.lib]
create_library_set -name min_timing -timing [list \
    $DESIGN_MINTIM_LIB \
    $PDK_SC_LIB/c35_IOLIB_BC.lib \
    ${NEURON_DIR}/PNR/nz_neuron_bc.lib]

create_timing_condition -name tc_max -library_sets max_timing
create_timing_condition -name tc_min -library_sets min_timing

create_rc_corner -name rccorners -qrc_tech $QRC_FILE \
    -pre_route_res 1 -post_route_res 1 -pre_route_cap 1 -post_route_cap 1 \
    -post_route_cross_cap 1 -pre_route_clock_res 0 -pre_route_clock_cap 0

create_delay_corner -name max_delay -timing_condition tc_max -rc_corner rccorners
create_delay_corner -name min_delay -timing_condition tc_min -rc_corner rccorners

create_constraint_mode -name sdc_cons -sdc_files ../SYN/${DESIGN_NAME}_sync.sdc

create_analysis_view -name wc -constraint_mode sdc_cons -delay_corner max_delay
create_analysis_view -name bc -constraint_mode sdc_cons -delay_corner min_delay
set_analysis_view -setup wc -hold bc

## Cadence Innovus (stylus): the neuron's gates -> a placed, clocked, routed
## hard macro, with everything the chip needs to reuse it as a cell.
## Based on the AMS410 template's syn2gds_proc.tcl (Mayer, 2024). Changed:
##  - paths relative to WORK_2PNR ("~/2D2_Group 5" has a space in it);
##  - a square floorplan with the pins on three edges, for a block;
##  - a real clock tree on the C35 CLKBU/CLKIN cells (the template skipped
##    CTS, which Sky130 could not do);
##  - post-CTS and post-route optimisation, setup and hold;
##  - DRC, connectivity and antenna checks, and reports, in ../LOG;
##  - the macro's views in ../PNR: netlist, SDF, DEF, LEF abstract and a
##    timing model (.lib). Its GDS comes from Virtuoso, which holds the
##    CORELIB cell layouts (Phase 4).
## Each stage is its own proc, so the flow can also be stepped by hand.
source ../TCL/config.tcl

set PNR ../PNR
set LOG ../LOG

proc design_import {} {
    global DESIGN_NAME DESIGN_LEF_LIST
    set_db init_power_nets  VDD
    set_db init_ground_nets VSS
    read_mmmc     ../TCL/mmmc_view.tcl
    read_physical -lef $DESIGN_LEF_LIST
    read_netlist  ../SYN/${DESIGN_NAME}_sync.v -top $DESIGN_NAME
    init_design
    # AMS cells name their supply pins vdd! and gnd!.
    connect_global_net VDD -type pg_pin -pin_base_name vdd! -inst_base_name *
    connect_global_net VSS -type pg_pin -pin_base_name gnd! -inst_base_name *
    connect_global_net VDD -type tie_hi -inst_base_name *
    connect_global_net VSS -type tie_lo -inst_base_name *
}

proc design_floorplan {} {
    # Square core at 65% utilisation, 14 um of margin for the power ring.
    create_floorplan -core_margins_by die -site standard \
                     -core_density_size 1.0 0.65 14 14 14 14
    read_io_file ../RTL/SDC/pins.io
    set_db add_rings_skip_shared_inner_ring none
    set_db add_rings_avoid_short 1
    set_db add_rings_ignore_rows 0
    set_db add_rings_extend_over_row 0
    add_rings -nets {VSS VDD} -type core_rings -follow core \
              -layer   {top MET1 bottom MET1 left MET2 right MET2} \
              -width   {top 3 bottom 3 left 3 right 3} \
              -spacing {top 0.6 bottom 0.6 left 0.6 right 0.6} \
              -offset  {top 0.6 bottom 0.6 left 0.6 right 0.6}
    # Supply pins for the chip. The chip router treats this block as sealed
    # and only reaches pins at its edge - and VSS, the inner ring, is walled
    # in by VDD. So each ring gets a MET1 strap out to the block's edge on
    # both sides (across the other ring's MET2 sides, through the core
    # margin, which holds no cells), halfway up a row, where no rail runs;
    # add_stripes puts in the vias down onto the ring. The straps are the
    # pins: VSS straps two rows above the VDD ones.
    set die_w [lindex [get_db designs .bbox] 0 2]
    set row_y [lindex [lsort -real [get_db rows .rect.ll.y]] 0]
    foreach {net row} {VDD 7 VSS 9} {
        set y0 [expr {$row_y + 13.0 * $row + 5.0}]
        set y1 [expr {$y0 + 3.0}]
        foreach w [get_db [get_db nets $net] .special_wires -if {.shape == ring && .layer.name == MET2}] {
            lassign [lindex [get_db $w .rect] 0] x1 - x2 -
            if {$x1 < $die_w / 2} { set strap [list 0.0 $y0 $x2 $y1] } \
            else                  { set strap [list $x1 $y0 $die_w $y1] }
            add_stripes -nets $net -layer MET1 -direction horizontal -width 3 \
                        -number_of_sets 1 -area $strap -start_from bottom -start_offset 0
            create_pg_pin -name $net -net $net -geometry MET1 {*}$strap
        }
    }
    set_db add_endcaps_left_edge  ENDCAP
    set_db add_endcaps_right_edge ENDCAP
    add_endcaps -prefix ENDCAP
    route_special -connect {core_pin} \
                  -layer_change_range {MET1(1) MET2(2)} \
                  -block_pin_target {nearest_target} \
                  -core_pin_target {first_after_row_end} \
                  -allow_jogging 1 \
                  -crossover_via_layer_range {MET1(1) MET2(2)} \
                  -allow_layer_change 1 \
                  -target_via_layer_range {MET1(1) MET2(2)}
}

proc design_place {} {
    set_db design_top_routing_layer    MET3
    set_db design_bottom_routing_layer MET1
    place_opt_design
    write_db placeOpt
}

proc design_cts {} {
    # 54 flops need no big drivers, and nothing upstream can drive CLKIN15
    # within the transition target, so the tree stops at the 8s.
    set_db cts_buffer_cells   {CLKBU2 CLKBU4 CLKBU6 CLKBU8}
    set_db cts_inverter_cells {CLKIN1 CLKIN2 CLKIN3 CLKIN4 CLKIN6 CLKIN8}
    # CCOpt's default route types ask for a preferred layer that a 3-metal
    # stack does not have, and come out empty; name one it can use.
    create_route_type -name nz_clk -top_preferred_layer MET3 -bottom_preferred_layer MET2
    set_db cts_route_type_top   nz_clk
    set_db cts_route_type_trunk nz_clk
    set_db cts_route_type_leaf  nz_clk
    create_clock_tree_spec -out_file ../LOG/PNR_ccopt.spec
    source ../LOG/PNR_ccopt.spec
    ccopt_design
    opt_design -post_cts -hold
    write_db postCTS
}

proc design_route {} {
    # Post-route optimisation analyses crosstalk, which needs OCV timing.
    set_db timing_analysis_type ocv
    set_db route_design_with_timing_driven true
    # Crosstalk-driven routing needs OCV timing; at 0.35 um on three metals
    # coupling is small, and the post-route timing still accounts for it.
    set_db route_design_with_si_driven     false
    route_design -global_detail
    set_db extract_rc_engine post_route
    opt_design -post_route -setup -hold
    # Plain fillers: the template's FILLANT cells each carry an antenna diode,
    # and with no antenna violations to fix none gets connected - the AMS
    # DRC deck then flags every unused diode's metal as a floating net.
    add_fillers -base_cells {FILL25 FILL10 FILL5 FILL2 FILL1} -prefix FILLER
    route_eco
    write_db postRoute
}

proc design_report {} {
    global LOG DESIGN_NAME
    time_design -post_route        -report_dir $LOG/PNR_timing -report_prefix setup
    time_design -post_route -hold  -report_dir $LOG/PNR_timing -report_prefix hold
    report_timing -max_paths 5     > $LOG/PNR_report_timing.rpt
    report_area                    > $LOG/PNR_report_area.rpt
    report_power -out_file           $LOG/PNR_report_power.rpt
    report_gate_count -out_file      $LOG/PNR_report_gates.rpt
    check_drc          -out_file     $LOG/PNR_check_drc.rpt
    check_connectivity -type all -out_file $LOG/PNR_check_connectivity.rpt
    check_process_antenna -out_file  $LOG/PNR_check_antenna.rpt
    report_summary -out_dir          $LOG/PNR_summary
    puts "\[INFO\]: die [get_db designs .bbox]"
}

proc design_export {} {
    global PNR DESIGN_NAME
    # Simulation: no physical-only cells, delays from the worst corner.
    write_netlist $PNR/${DESIGN_NAME}_pnr.v
    write_sdf $PNR/${DESIGN_NAME}_pnr.sdf -recompute_delay_calc -view wc
    # LVS / Virtuoso: every cell, with supply ports.
    write_netlist $PNR/${DESIGN_NAME}_pnr_pg.v -include_pg_ports
    # Virtuoso's schematic, for LVS: the AMS fillers FILL2-FILL25 hold dummy
    # transistors (they have cmos_sch views), so they must be in it too.
    write_netlist $PNR/${DESIGN_NAME}_pnr_lvs.v -include_phys_cells {FILL25 FILL10 FILL5 FILL2}
    write_def -floorplan -netlist -routing $PNR/${DESIGN_NAME}.def
    # Reuse as a cell: its outline and pins, and its timing.
    write_lef_abstract -5.8 -stripe_pins $PNR/${DESIGN_NAME}.lef
    # A timing model needs its view active for both setup and hold.
    set_analysis_view -setup {wc bc} -hold {wc bc}
    write_timing_model -view wc $PNR/${DESIGN_NAME}_wc.lib
    write_timing_model -view bc $PNR/${DESIGN_NAME}_bc.lib
    write_db $PNR/${DESIGN_NAME}_final
}

proc syn2gds {} {
    foreach stage {design_import design_floorplan design_place design_cts
                   design_route design_report design_export} {
        puts "\[INFO\]: ===== $stage ====="
        if {[catch {$stage} msg]} {
            puts "\[ERROR\]: $stage failed: $msg"
            exit 1
        }
    }
    puts "\[INFO\]: ===== syn2gds done ====="
}

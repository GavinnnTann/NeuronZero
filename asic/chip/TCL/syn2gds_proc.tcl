## Cadence Innovus (stylus): the NeuronZero chip, gates -> placed, clocked,
## routed layout in its pad ring. Built on asic/neuron/TCL/syn2gds_proc.tcl,
## with what a chip adds:
##  - the IOLIB_3M pad ring: 27 pads (pads.io), CORNERP corners, and
##    PERI_SPACER fillers that carry the ring's supply rails round;
##  - ten nz_neuron macros, fixed in two rows of five; the top row mirrored
##    (MX) so that every macro's clock and write-port pins face the channel
##    between the rows, where the core logic is placed;
##  - a core ring, with every macro's VDD/VSS ring pins (Phase 3) and the
##    VDD3ALLP/GND3ALLP pads' core pins routed to it.
## Paths are relative to WORK_2PNR; each stage is a proc, as for the neuron.
source ../TCL/config.tcl

set PNR ../PNR
set LOG ../LOG
set LEF_DIR $PDK_SC_LEF
set CHIP_LEFS [list $LEF_DIR/c35b3.lef $LEF_DIR/CORELIB.lef $LEF_DIR/IOLIB_3M.lef \
                    ${NEURON_DIR}/PNR/nz_neuron.lef]

# Die and core (um): 380 um from each die edge to the core leaves the pads
# (340.4 um tall) and the core ring room between them. The height leaves
# the channel between the macro rows ~220 um for the core logic: at 1450 um
# it was too crowded for the hold fixer to place its buffers. The die is
# held at exactly 2290.8 x 1580.8 um (not snapped to the row grid), so each
# side is 1610 or 900 um between its corners, which the pads divide into
# gaps the AMS pad-ring rules accept - see gen_pads_io.py.
set DIE_W 2290.8
set DIE_H 1580.8
set CORE_MARGIN 380.0
set MACRO_W 266.0
set MACRO_H 262.6

proc design_import {} {
    global DESIGN_NAME CHIP_LEFS
    # The core supplies, and the pad ring's own rails (the IOLIB pins
    # vdd3o!/vdd3r1!/vdd3r2!/gnd3o!/gnd3r!), which must exist as nets first.
    set_db init_power_nets  {VDD vdd3o! vdd3r1! vdd3r2!}
    set_db init_ground_nets {VSS gnd3o! gnd3r!}
    read_mmmc     ../TCL/mmmc_view.tcl
    read_physical -lef $CHIP_LEFS
    read_netlist  ../SYN/${DESIGN_NAME}_sync.v -top $DESIGN_NAME
    init_design
    # Core supply: the standard cells' vdd!/gnd!, the macros' VDD/VSS ring
    # pins, and the supply pads' core-side pin A.
    connect_global_net VDD -type pg_pin -pin_base_name vdd! -inst_base_name *
    connect_global_net VSS -type pg_pin -pin_base_name gnd! -inst_base_name *
    connect_global_net VDD -type pg_pin -pin_base_name VDD  -inst_base_name *u_neuron*
    connect_global_net VSS -type pg_pin -pin_base_name VSS  -inst_base_name *u_neuron*
    # The netlist ties the supply pads' A pins to UNCONNECTED nets (the RTL
    # leaves them open), and a global-net rule never moves a connected pin:
    # take them off those nets first.
    foreach i {u_pad_vdd0 u_pad_vdd1 u_pad_gnd0 u_pad_gnd1} { disconnect_pin -inst $i -pin A }
    connect_global_net VDD -type pg_pin -pin_base_name A    -inst_base_name u_pad_vdd*
    connect_global_net VSS -type pg_pin -pin_base_name A    -inst_base_name u_pad_gnd*
    # Constants get TIE0/TIE1 cells after placement (design_place), not a
    # gate wired straight to a supply, which the AMS ERC flags.
    # The pad ring's own rails, joined by abutment pad to pad.
    foreach n {vdd3o! gnd3o! vdd3r1! vdd3r2! gnd3r!} {
        connect_global_net $n -type pg_pin -pin_base_name $n -inst_base_name *
    }
}

proc design_floorplan {} {
    global DIE_W DIE_H CORE_MARGIN MACRO_W MACRO_H
    set m $CORE_MARGIN
    create_floorplan -site standard -core_margins_by die -no_snap_to_grid \
                     -die_size [list $DIE_W $DIE_H $m $m $m $m]
    read_io_file ../RTL/SDC/pads.io
    # Every gap in pads.io is whole 100 um spacers (their supply rails are
    # slotted, as the AMS rules want MET3 over 35 um wide) plus at most 4 um
    # of 2 and 1 um ones; nothing else is needed, and the 0.1 um spacer in
    # particular breaks diffusion and MET3 spacing against a pad or corner.
    add_io_fillers -prefix IOFILL -cells {PERI_SPACER_100_P PERI_SPACER_2_P PERI_SPACER_1_P}

    # Ten macros: neurons 0-4 along the bottom of the core, 5-9 along the
    # top (mirrored), spaced evenly; a 10 um halo keeps cells off them.
    set core_w [expr {$DIE_W - 2 * $m}]
    set gap    [expr {($core_w - 5 * $MACRO_W) / 6.0}]
    for {set n 0} {$n < 10} {incr n} {
        set col  [expr {$n % 5}]
        set x    [expr {round(($m + $gap + $col * ($MACRO_W + $gap)) * 10) / 10.0}]
        if {$n < 5} {
            set y [expr {$m + 12.0}]
            set o r0
        } else {
            set y [expr {$DIE_H - $m - 12.0 - $MACRO_H}]
            set o mx
        }
        place_inst "u_core/g_neuron\[$n\].u_neuron" [list $x $y] $o -fixed
    }
    create_place_halo -all_blocks -halo_deltas {10 10 10 10}
    create_route_halo -all_blocks -bottom_layer MET1 -top_layer MET3 -space 2
    # No standard cells in the two macro bands: the slivers between the
    # macros are too narrow for logic, and the wires from each macro's
    # supply straps cross them on MET1. All core logic, fillers included,
    # sits in the channel between the bands - and only there get rails.
    global CHANNEL
    lassign [lindex [get_db designs .core_bbox] 0] cx1 cy1 cx2 cy2
    set band_lo [expr {$cy1 + 12.0 + $MACRO_H + 10.0}]
    set band_hi [expr {$DIE_H - $m - 12.0 - $MACRO_H - 10.0}]
    create_place_blockage -type hard -area [list $cx1 $cy1 $cx2 $band_lo]
    create_place_blockage -type hard -area [list $cx1 $band_hi $cx2 $cy2]
    set CHANNEL [list $cx1 $band_lo $cx2 $band_hi]

    # Core ring in the 40 um between the core and the pads.
    set_db add_rings_skip_shared_inner_ring none
    set_db add_rings_avoid_short 1
    add_rings -nets {VSS VDD} -type core_rings -follow core \
              -layer   {top MET1 bottom MET1 left MET2 right MET2} \
              -width   {top 8 bottom 8 left 8 right 8} \
              -spacing {top 2 bottom 2 left 2 right 2} \
              -offset  {top 2 bottom 2 left 2 right 2}
    # A VDD and a VSS stripe down each of the six gaps beside the macros,
    # ring to ring: the macros cut the standard-cell rows, and the rail
    # stubs left in the gaps reach no row end - they connect to these. Each
    # stripe runs from the middle of its own ring's bottom side to the middle
    # of its top side, as add_rings actually drew them (the core snaps to
    # whole rows, so the top ring is not where the die size alone puts it);
    # ending on a ring's edge leaves the tip counted as a dangling wire.
    foreach net {VDD VSS} {
        set ys {}
        foreach w [get_db [get_db nets $net] .special_wires -if {.shape == ring && .layer.name == MET1}] {
            lassign [lindex [get_db $w .rect] 0] - y1 - y2
            lappend ys [expr {($y1 + $y2) / 2.0}]
        }
        set span($net) [list [tcl::mathfunc::min {*}$ys] [tcl::mathfunc::max {*}$ys]]
    }
    for {set i 0} {$i <= 5} {incr i} {
        set gx1 [expr {$m + $i * ($MACRO_W + $gap)}]
        set gx2 [expr {$gx1 + $gap}]
        foreach {net offset} [list VDD [expr {($gap - 10) / 2.0}] VSS [expr {($gap - 10) / 2.0 + 6}]] {
            lassign $span($net) ylo yhi
            add_stripes -nets $net -layer MET2 -direction vertical \
                        -width 4 -number_of_sets 1 \
                        -area [list $gx1 $ylo $gx2 $yhi] \
                        -start_from left -start_offset $offset
        }
    }
    # Supply pads to the core ring. The router would join a pad's 77 um core
    # pin with a wire as wide - MET2 over 35 um, which the AMS rules want
    # slotted - and will not route it narrower. So each pad gets up to two
    # 20 um MET2 straps from its pin (overlapping it, on the pin's own layer)
    # to the middle of its own net's ring, add_stripes putting in the vias.
    # A gap stripe can run up right where a pad sits, so the straps go only
    # where they clear every MET2 wire already there - and each other - by
    # 5 um: a MET2 hole under 4.25 um wide is a slot to the AMS rules, which
    # must then be 30 um long (AML1), so no gap the straps leave is one.
    set sw 20.0
    set gap 5.0
    foreach {inst net} {u_pad_vdd0 VDD u_pad_vdd1 VDD u_pad_gnd0 VSS u_pad_gnd1 VSS} {
        lassign [lindex [get_db [get_db insts $inst] .bbox] 0] px1 py1 px2 py2
        lassign $span($net) ylo yhi
        if {$py1 < $DIE_H / 2} { set ya [expr {$py2 - 3.0}]; set yb $ylo } \
        else                   { set ya $yhi;                set yb [expr {$py1 + 3.0}] }
        set busy {}
        foreach w [get_db [get_db nets {VDD VSS}] .special_wires -if {.layer.name == MET2}] {
            lassign [lindex [get_db $w .rect] 0] a b c d
            if {$b < $yb && $d > $ya && $c > $px1 && $a < $px2} { lappend busy [list $a $c] }
        }
        set placed {}
        for {set x [expr {$px1 + 11.6}]} {$x + $sw <= $px1 + 88.5 && [llength $placed] < 2} {set x [expr {$x + 0.5}]} {
            set ok 1
            foreach r [concat $busy $placed] {
                lassign $r a c
                if {$x < $c + $gap && $x + $sw > $a - $gap} { set ok 0; break }
            }
            if {$ok} {
                add_stripes -nets $net -layer MET2 -direction vertical -width $sw \
                            -number_of_sets 1 -start_from left -start_offset 0 \
                            -area [list $x $ya [expr {$x + $sw}] $yb]
                lappend placed [list $x [expr {$x + $sw}]]
            }
        }
        puts "\[INFO\]: $inst: [llength $placed] straps to the $net ring"
    }
    # Macros' ring and strap pins, to the gap stripes and the core ring.
    route_special -connect {block_pin} -nets {VDD VSS} \
                  -block_pin_target {nearest_target} \
                  -layer_change_range {MET1(1) MET3(3)} \
                  -crossover_via_layer_range {MET1(1) MET3(3)} \
                  -allow_jogging 1 -allow_layer_change 1
    # No end caps here (unlike the neuron): the AMS library does not need
    # them, and beside the macros their pins sat too close to the VSS wires
    # that reach the macros' straps.
    # Standard-cell rows, in the channel only: rails to the ring at each
    # row's end.
    global CHANNEL
    route_special -connect {core_pin} -nets {VDD VSS} -area $CHANNEL \
                  -layer_change_range {MET1(1) MET2(2)} \
                  -core_pin_target {first_after_row_end} \
                  -allow_jogging 1 -allow_layer_change 1 \
                  -crossover_via_layer_range {MET1(1) MET2(2)} \
                  -target_via_layer_range {MET1(1) MET2(2)}
}

proc design_place {} {
    set_db design_top_routing_layer    MET3
    set_db design_bottom_routing_layer MET1
    place_opt_design
    set_db add_tieoffs_cells {TIE0 TIE1}
    add_tieoffs
    connect_global_net VDD -type pg_pin -pin_base_name vdd! -inst_base_name *
    connect_global_net VSS -type pg_pin -pin_base_name gnd! -inst_base_name *
    write_db placeOpt
}

proc design_cts {} {
    set_db cts_buffer_cells   {CLKBU2 CLKBU4 CLKBU6 CLKBU8 CLKBU12}
    set_db cts_inverter_cells {CLKIN1 CLKIN2 CLKIN3 CLKIN4 CLKIN6 CLKIN8 CLKIN10 CLKIN12}
    create_route_type -name nz_clk -top_preferred_layer MET3 -bottom_preferred_layer MET2
    set_db cts_route_type_top   nz_clk
    set_db cts_route_type_trunk nz_clk
    set_db cts_route_type_leaf  nz_clk
    create_clock_tree_spec -out_file ../LOG/PNR_ccopt.spec
    source ../LOG/PNR_ccopt.spec
    ccopt_design
    # Fix hold with margin while the channel still has room for buffers:
    # after routing, congestion left the fixer nowhere to put them.
    set_db opt_hold_target_slack 0.2
    opt_design -post_cts -hold
    set_db opt_hold_target_slack 0.0
    write_db postCTS
}

proc design_route {} {
    set_db timing_analysis_type ocv
    set_db route_design_with_timing_driven true
    set_db route_design_with_si_driven     false
    # Signals prefer MET2/MET3. The channel's rows are mostly empty, and a
    # MET1 wire laid along one leaves room under it for FILL1 alone - the one
    # filler without well and substrate contacts - so runs of it grew past
    # the 50 um the deck allows between n-well taps. A preference, not a
    # floor: beside the macros, where their pins crowd, MET2/MET3 alone
    # cannot route it all.
    set sig [get_db nets -if {.is_power == false && .is_ground == false}]
    set_db $sig .bottom_preferred_layer [get_db layers MET2]
    route_design -global_detail
    set_db extract_rc_engine post_route
    set_db opt_hold_target_slack 0.05
    opt_design -post_route -setup -hold
    # FILL, not FILLRT: FILLRT cells hold diffusion and poly resistors.
    add_fillers -base_cells {FILL25 FILL10 FILL5 FILL2 FILL1} -prefix FILLER
    route_eco
    # Whatever the detail router left behind (a short at a macro pin, a
    # spacing sliver), clear it now.
    route_eco -fix_drc
    write_db postRoute
}

proc design_report {} {
    global LOG
    time_design -post_route        -report_dir $LOG/PNR_timing -report_prefix setup
    time_design -post_route -hold  -report_dir $LOG/PNR_timing -report_prefix hold
    report_timing -max_paths 5     > $LOG/PNR_report_timing.rpt
    report_area                    > $LOG/PNR_report_area.rpt
    report_power -out_file           $LOG/PNR_report_power.rpt
    check_drc          -out_file     $LOG/PNR_check_drc.rpt
    check_connectivity -type all -out_file $LOG/PNR_check_connectivity.rpt
    check_process_antenna -out_file  $LOG/PNR_check_antenna.rpt
    puts "\[INFO\]: die [get_db designs .bbox]"
}

proc design_export {} {
    global PNR DESIGN_NAME
    write_netlist $PNR/${DESIGN_NAME}_pnr.v
    write_sdf $PNR/${DESIGN_NAME}_pnr.sdf -recompute_delay_calc -view wc
    write_netlist $PNR/${DESIGN_NAME}_pnr_pg.v -include_pg_ports
    write_netlist $PNR/${DESIGN_NAME}_pnr_lvs.v -include_phys_cells {FILL25 FILL10 FILL5 FILL2 TIE0 TIE1}
    write_def -floorplan -netlist -routing $PNR/${DESIGN_NAME}.def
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

##############################################################################################################
#####  
#####                                         PVS LVS COMPARISON
#####  
#####  Version                       :   22.20.005-s504
#####  NVN Run Start                 :   Tue Oct  6 01:41:24 2026
#####  ERC Summary File              :   result.sum
#####  Extraction Report File        :   nz_chip.lvs.rep
#####  Comparison Report File        :   nz_chip.lvs.rep.cls
#####  Top Cell                      :   nz_chip  <vs>  nz_chip
#####  
#####  Run Result                    :   MATCH
#####  
#####  Run Summary                   :   [WARN]  Extraction Warnings (refer to Extraction Report File)
#####                                :   [WARN]  Inconsistent models
#####                                :   [INFO]  ERC Results: Empty
#####  
#####  Layout Design                 :   ../GDS/nz_chip.gds (GDSII)
#####  Layout File                   :   svdb/nz_chip.net (cdl)
#####  Schematic File                :   cdl/nz_chip_lvs.cdl (cdl)
#####  Rules File                    :   ~/2D2_Group_5/virtuoso/lvs_chip/lvs_run.pvl
#####  Pin Swap File                 :   nz_chip.lvs.rep.cps
#####  
#####  Extraction CPU Time           :   0h 0m 4s - (4s)
#####  Extraction Exec Time          :   0h 0m 9s - (9s)
#####  Extraction Peak Memory Usage  :   117.00MB
#####  NVN CPU Time                  :   0h 0m 0s - (0s)                 
#####  NVN Exec Time                 :   0h 0m 1s - (1s)                 
#####  NVN Peak Memory Usage         :   353.25MB
#####  LVS Total CPU Time            :   0h 0m 4s - (4s)                 
#####  LVS Total Exec Time           :   0h 0m 10s - (10s)               
#####  LVS Total Peak Memory Usage   :   353.25MB
#####  
##############################################################################################################


##############################################################################################################
#
#                                             WARNINGS AND ERRORS                                             
#
##############################################################################################################

Number     | Type        | Message
-----------+-------------+-------------------------------------------------------------------------
1          | Warning     | lvs_check_property m(cvart) does not have corresponding device rule.
-----------+-------------+-------------------------------------------------------------------------
2          | Warning     | lvs_check_property m(cvarm) does not have corresponding device rule.
-----------+-------------+-------------------------------------------------------------------------
3          | Warning     | lvs_check_property m(cvar) does not have corresponding device rule.
-----------+-------------+-------------------------------------------------------------------------


##############################################################################################################
#
#                                            CELL MATCH STATISTICS                                            
#
##############################################################################################################

Cell Statistic Descriptions                  | Count
---------------------------------------------+----------
Cells matched                                |         1
Cells expanded                               |         0
Cells not run                                |         0
Cells which mismatch                         |         0
---------------------------------------------+----------
Total                                        |         1


Cell Statistic Detail                        | Count
---------------------------------------------+----------
Cells with parameter mismatches              |         0
Cells with mismatched instance subtypes      |         0
Cells that have been blackboxed              |         0


##############################################################################################################
#
#                                             CELL MATCH SUMMARY                                              
#
##############################################################################################################

            |     Initial Pins     |     Compare Pins     |            | 
Cell        |   lay    :    sch    |   lay    :    sch    | Status     | Detail
------------+----------+-----------+----------+-----------+------------+-----------
nz_chip     |      *25 :        23 |       25 :        25 | match      | 


##############################################################################################################
#
#                                                  LVS RULES                                                  
#
##############################################################################################################

Command Line LVS Rule Values
----------------------------

    layout_primary                          nz_chip {-top_cell nz_chip}
    layout_path                             ../GDS/nz_chip.gds {-gds ../GDS/nz_chip.gds}
    layout_format                           GDSII {-gds ../GDS/nz_chip.gds}
    schematic_primary                       nz_chip {-source_top_cell nz_chip}
    schematic_path                          cdl/nz_chip_lvs.cdl {-source_cdl cdl/nz_chip_lvs.cdl}
    schematic_format                        CDL {-source_cdl cdl/nz_chip_lvs.cdl}

LVS Rules Given in the Rules File
---------------------------------

    lvs_delete_cell_pin                     R ( rpoly1 ) SUB -layout
    lvs_delete_cell_pin                     R ( rpoly2 ) SUB -layout
    lvs_delete_cell_pin                     R ( rpoly2p ) SUB -layout
    lvs_delete_cell_pin                     R ( rpoly2ph ) SUB -layout
    lvs_delete_cell_pin                     R ( rpolyh ) SUB -layout
    lvs_delete_cell_pin                     R ( rpolyz ) SUB -layout
    lvs_delete_cell_pin                     pnpvdev ( pnpvert10 ) SUB -layout
                                             
    lvs_power_name                          ?VCC? ?VDD? 
    lvs_ground_name                         ?VSS? ?GND? 
    lvs_ignore_ports                        no  
    lvs_compare_port_names                  yes 
    lvs_find_shorts                         yes -by_layer 
    lvs_discard_pins                        yes 
    lvs_filter_device                       R ( RP ) -short
    lvs_filter_device                       R ( RESISTOR ) -short
    lvs_filter_device                       C ( CP ) -open
    lvs_filter_device                       C ( CAPACITOR ) -open
    lvs_filter_device                       D ( p_nd ) -open
    lvs_filter_device                       D ( p_pd ) -open
    lvs_filter_device                       D ( p_nwd ) -open
    lvs_filter_device                       rx ( short_via ) -short
    lvs_reduce                              no  -parallel_resistors
    lvs_reduce                              yes -parallel_mos ...
    lvs_reduce_device                       pnpvdev ( pnpvert10 ) -parallel yes ...
    lvs_reduce_device                       pnpldev ( pnplat ) -parallel yes ...
    lvs_reduce_device                       cvardev -parallel yes ...
    lvs_reduce_device                       mn ( nmosrf ) -parallel no 
    lvs_reduce_device                       mp ( pmosrf ) -parallel no 
    lvs_reduce_device                       C ( cpolyrf ) -parallel no 
    lvs_reduce_device                       rx -parallel yes 
    lvs_reduce_device                       esddlv2 -parallel yes ...
    lvs_reduce_device                       esddlv -parallel yes ...
    lvs_check_property                      D ( nd ) ...
    lvs_check_property                      D ( pd ) ...
    lvs_check_property                      mn ( nmosrf ) W W -tolerance 1
    lvs_check_property                      mn ( nmosrf ) L L -tolerance 1
    lvs_check_property                      mn ( nmosrf ) NG NG -tolerance 1
    lvs_check_property                      mp ( pmosrf ) W W -tolerance 1
    lvs_check_property                      mp ( pmosrf ) L L -tolerance 1
    lvs_check_property                      mp ( pmosrf ) NG NG -tolerance 1
    lvs_check_property                      mn W W -tolerance 1
    lvs_check_property                      mp W W -tolerance 1
    lvs_check_property                      mn L L -tolerance 1
    lvs_check_property                      mp L L -tolerance 1
    lvs_check_property                      m ( cvar ) W W -tolerance 1
    lvs_check_property                      m ( cvar ) L L -tolerance 1
    lvs_check_property                      m ( cvart ) W W -tolerance 1
    lvs_check_property                      m ( cvart ) L L -tolerance 1
    lvs_check_property                      m ( cvarm ) W W -tolerance 1
    lvs_check_property                      m ( cvarm ) L L -tolerance 1
    lvs_check_property                      lddn W W -tolerance 1
    lvs_check_property                      lddn L L -tolerance 1
    lvs_check_property                      lddp W W -tolerance 1
    lvs_check_property                      lddp L L -tolerance 1
    lvs_check_property                      r W W -tolerance 1
    lvs_check_property                      r L L -tolerance 1
    lvs_check_property                      Q ( pnplat ) A A -tolerance 1
    lvs_check_property                      Q ( pnpvert10 ) A A -tolerance 1
    lvs_check_property                      C ( cpolyrf ) w w -tolerance 1
    lvs_check_property                      C ( cpolyrf ) l l -tolerance 1
    lvs_check_property                      C ( cpolya ) a a -tolerance 1
    lvs_check_property                      C ( cpolya ) p p -tolerance 1
    lvs_check_property                      C ( cmim ) a a -tolerance 1
    lvs_check_property                      C ( cmim ) p p -tolerance 1
    lvs_check_property                      D ( nd ) a a -tolerance 1
    lvs_check_property                      D ( nd ) p p -tolerance 1
    lvs_check_property                      D ( pd ) a a -tolerance 1
    lvs_check_property                      D ( pd ) p p -tolerance 1
    lvs_check_property                      D ( nwd ) a a -tolerance 1
    lvs_check_property                      PHD ( phdnwa850 ) w w -tolerance 1
    lvs_check_property                      PHD ( phdnwa850 ) l l -tolerance 1
    lvs_check_property                      PHD ( phdnwb850 ) w w -tolerance 1
    lvs_check_property                      PHD ( phdnwb850 ) l l -tolerance 1
    lvs_check_property                      SBD ( sbd5 ) w w -tolerance 1
    lvs_check_property                      SBD ( sbd5 ) l l -tolerance 1
    lvs_check_property                      esddlv2 ( esdfdn5 ) w w -tolerance 1
    lvs_check_property                      esddlv2 ( esdfdn5 ) l l -tolerance 1
    lvs_check_property                      esddlv2 ( esdgcn5 ) w w -tolerance 1
    lvs_check_property                      esddlv2 ( esdgcn5 ) l l -tolerance 1
    lvs_check_property                      esddlv ( esdgcp5 ) w w -tolerance 1
    lvs_check_property                      esddlv ( esdgcp5 ) l l -tolerance 1
    lvs_check_property                      esddlv ( esdfdp5 ) w w -tolerance 1
    lvs_check_property                      esddlv ( esdfdp5 ) l l -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd18 ) w w -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd18 ) l l -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd26 ) w w -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd26 ) l l -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd30 ) w w -tolerance 1
    lvs_check_property                      esddlv2 ( esdpd30 ) l l -tolerance 1
    lvs_report_file                         nz_chip.lvs.rep
    lvs_report_file                         XXX_lvsreport
    lvs_report_max                          all -mismatched_net_limit 100 
    unit                                    -length u
    unit                                    -capacitance ff
    unit                                    -resistance ohm
    input_scale                             1000
    virtual_connect                         -name  ?
    virtual_connect                         yes -report

Default LVS Rule Values
-----------------------

    lvs_abort                               -softchk no
    lvs_abort                               -supply_error no
    lvs_abort                               -check_device_for_property_rule no
    lvs_abort                               -missing_hcell no
    lvs_abort                               -erc_error yes
    lvs_abort                               -inconsistent_reduction yes
    layout_case_sensitive                   no
    // layout_cpf_file                       
    // schematic_cpf_file                    
    schematic_case_sensitive                no
    // hcell_file                            
    // hcell                                 
    // lvs_exclude_hcell                     
    // lvs_delete_cell                       
    lvs_push_devices                        yes
    lvs_push_devices_properties             no
    lvs_netlist                             yes -substrate_comment
    lvs_netlist                             yes -box_contents
    lvs_netlist                             yes -unnamed_box_pins
    lvs_netlist                             no -allow_inconsistent_model
    lvs_netlist                             yes -properties_comment
    // lvs_write_netlist                     
    // lvs_write_netlist_reduced             
    // lvs_black_box                         
    // lvs_interposer                        
    lvs_spice                               yes -allow_floating_pins
    lvs_spice                               yes -allow_duplicate_subcircuit_names
    lvs_spice                               no  -conditional_ldd
    lvs_spice                               no  -prefer_pins
    lvs_spice                               no  -override_globals
    lvs_spice                               no  -redefine_param
    lvs_spice                               no  -replicate_devices
    lvs_spice                               no  -replicate_devices_enhanced
    lvs_spice                               yes -slash_is_space
    lvs_spice                               yes -keep_back_slash
    lvs_spice                               no  -allow_unquoted_strings
    lvs_spice                               no  -allow_inline_parameters
    lvs_spice                               no  -calculate_mos_area
    lvs_spice                               no  -strict_wl
    lvs_spice                               no  -cull_primitive_subcircuits
    lvs_spice                               no  -ignore_option_scale
    lvs_spice                               no  -show_neg_param_warning
    lvs_spice                               no  -scale_x_parameters
    lvs_spice                               yes -strict_subckts_order
    // lvs_spice_option                      
    lvs_reverse_wl                          no
    // lvs_spice_multiplier_name             
                                             
    lvs_compare_case                        no
    lvs_cname                               no  -cell
    lvs_cname                               yes -pin
    lvs_cname                               yes -net
    lvs_cname                               no  -instance
    lvs_non_user_name                       -port "^[0-9]+$"
    lvs_non_user_name                       -net  "^[0-9]+$"
    // lvs_non_user_name                    -instance 
    lvs_out_of_range_exclude_zero           no
    // lvs_group_models                      
    lvs_strict_subtypes                     no
    lvs_exact_subtypes                      no
    lvs_preserve_box_ports                  no
    // lvs_cpoint                            
    // lvs_cell_list                         
    // lvs_device_type                       
    lvs_auto_pin_swap                       yes -swap_threshold 4000000
    lvs_swap_non_cpoint_pins                yes
    // lvs_swap_pins                         
    lvs_all_cap_pins_swappable              no
    lvs_builtin_device_pin_swap             yes
    // lvs_join_nets                         
    lvs_global_sigs_are_ports               yes
    lvs_break_ambig_max                     32
    lvs_filter                              no  -bipolar
    lvs_filter                              no  -capacitors
    lvs_filter                              no  -diodes
    lvs_filter                              no  -mos
    lvs_filter                              no  -resistors
    // lvs_filter_option                     
    lvs_reduction_priority                  -parallel
    lvs_reduce_split_gates                  yes
    lvs_derive_logic                        yes -sram
    lvs_derive_logic                        no  -dram
    lvs_derive_logic                        no  -rom
    lvs_recognize_gates                     -all  
    // lvs_recognize_gates_tolerance         
    lvs_reduce                              yes -parallel_bipolar
    lvs_reduce                              yes -parallel_caps
    lvs_reduce                              yes -series_caps
    lvs_reduce                              yes -parallel_diodes
    lvs_reduce                              no  -series_diodes
    lvs_reduce                              no  -series_mos
    lvs_reduce                              yes -series_resistors
    // lvs_reduce_do_not_merge               
    lvs_expand_on_device_climbing           no
    lvs_expand_unbalanced_cells             yes
    lvs_expand_cell_on_error                no
    // lvs_check_all_properties_by_name      
    // lvs_property_map                      
    // lvs_transfer_property                 
    lvs_warn_max                            50
    lvs_inconsistent_reduction_threshold    1000000
    // lvs_report_opt                        
    lvs_report_units                        yes
    lvs_keep_data                           no
    lvs_keep_source_cells                   no
    lvs_create_match_db                     no
    // lvs_map_device                        
    lvs_verilog_bus_map_by_position         no
    lvs_verilog_keep_backslash              no
    lvs_verilog_detect_buses                no
    lvs_do_not_normalize                    no
    // lvs_generic_device                    
    virtual_connect                         no  -colon
    virtual_connect                         yes -semicolon_as_colon
    virtual_connect                         -depth primary
    virtual_connect                         no -report
    virtual_connect                         no -incremental
    lvs_preserve_parameterized_cells        no
    lvs_check_color                         no
    // lvs_schematic_color_path              
    // lvs_assign_conflict_layer             
    // lvs_conflict_layer_check             
    lvs_check_color_label                   no
    // lvs_preserve_cells                    
    text_depth                              -primary
    port                                    -depth -primary

Effective LVS Rule Values
-------------------------

    lvs_swap_non_cpoint_pins                yes -unbound_pin_threshold 10000
    lvs_report_file                         nz_chip.lvs.rep
    virtual_connect                         yes -report


##############################################################################################################
#
#                                               CELL COMPARISON                                               
#
##############################################################################################################

                              +------------------------------------------------+
                              |                                                |
                              |        ------->>>   MATCH   <<<-------         |
                              |                                                |
                              |             nz_chip  <vs>  nz_chip             |
                              |                                                |
                              |                                                |
                              +------------------------------------------------+

+===[nz_chip]=================================================================================================
|                                                 STATISTICS                                                  
+=============================================================================================================


                        |         Original         |         Filtered         |        Reduced         
Cell                    |     lay     :    sch     |     lay     :    sch     |    lay     :    sch
------------------------+-------------+------------+-------------+------------+------------+-----------
MP [4 pins]             |             :            |             :            |            :           
 MP(PMOS4)              |     *23,357 :     22,731 |     *23,357 :     22,731 |      4,863 :      4,863
 MP:ParMos2#1           |           - :          - |           - :          - |        350 :        350
 MP:ParMos3#1 .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  . 300 :.  .  . 300
 MP:SerMos2#1           |           - :          - |           - :          - |      1,065 :      1,065
 MP:SerMos3#1 .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  . 950 :.  .  . 950
MN [4 pins]             |             :            |             :            |            :           
 MN(NMOS4) .  .  .  .  .|.  . *23,191 :.  . 22,743 |.  . *23,191 :.  . 22,743 |.  .  4,875 :.  .  4,875
 MN:ParMos2#1           |           - :          - |           - :          - |        350 :        350
 MN:ParMos3#1 .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  . 300 :.  .  . 300
 MN:SerMos2#1           |           - :          - |           - :          - |      1,065 :      1,065
 MN:SerMos3#1 .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  . 950 :.  .  . 950
R [3 pins]              |             :            |             :            |            :           
 R(RDIFFP3)   .  .  .  .|.  .  .   56 :.  .  .  56 |.  .  .   56 :.  .  .  56 |.  .  .  56 :.  .  .  56
R [2 pins]              |             :            |             :            |            :           
 R(RESISTOR)  .  .  .  .|.  .  .   *0 :.  .  .   8 |.  .  .  . 0 :.  .  .   0 |.  .  .   0 :.  .  .   0
 R(RPOLY1)              |          27 :         27 |          27 :         27 |         27 :         27
D [2 pins] .  .  .  .  .|.  .  .  .   :.  .  .  .  |.  .  .  .   :.  .  .  .  |.  .  .  .  :.  .  .  . 
 D(PD)                  |          44 :         44 |          44 :         44 |         36 :         36
 D(NWD) .  .  .  .  .  .|.  .  . *209 :.  .  .  78 |.  .  . *209 :.  .  .  78 |.  .  .  24 :.  .  .  24
 D(ND)                  |          24 :         24 |          24 :         24 |         24 :         24
 D(P_NWD)  .  .  .  .  .|.  .  . *236 :.  .  .   0 |.  .  .  . 0 :.  .  .   0 |.  .  .   0 :.  .  .   0
 D(P_PD)                |         *92 :          0 |           0 :          0 |          0 :          0
(rx [2 pins], -) .  .  .|.  .  .  .   :.  .  .  .  |.  .  .  .   :.  .  .  .  |.  .  .  .  :.  .  .  . 
 (rx(SHORT_VIA), -)     |         *32 :          0 |           0 :          0 |          - :          -
INV##   .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  6,360 :.  .  6,360
NAND##2                 |           - :          - |           - :          - |      1,782 :      1,782
NAND##3 .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  .  14 :.  .  .  14
NAND##4                 |           - :          - |           - :          - |         63 :         63
NOR##2  .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  . 254 :.  .  . 254
NOR##3                  |           - :          - |           - :          - |         22 :         22
NOR##4  .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  .  10 :.  .  .  10
OR##2                   |           - :          - |           - :          - |        137 :        137
OR##3   .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  .   4 :.  .  .   4
AND##2                  |           - :          - |           - :          - |        591 :        591
AND##3  .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  .   4 :.  .  .   4
OAI##2                  |           - :          - |           - :          - |         85 :         85
OAI##3  .  .  .  .  .  .|.  .  .  . - :.  .  .   - |.  .  .  . - :.  .  .   - |.  .  .  47 :.  .  .  47
AOI##2                  |           - :          - |           - :          - |        340 :        340
AOI##3                  |           - :          - |           - :          - |          7 :          7
------------------------+-------------+------------+-------------+------------+------------+-----------
Total                   |      47,268 :     45,711 |      46,908 :     45,703 |     24,955 :     24,955
========================+=============+============+=============+============+============+===========
Pins                    |             :            |             :            |         25 :         25
Nets                    |             :            |             :            |     15,610 :     15,610
========================+=============+============+=============+============+============+===========

+===[nz_chip]=================================================================================================
|                                      DEVICES REMOVED DURING REDUCTION                                       
+=============================================================================================================


                |     Parallel      |      Series       |     Split Gate     |     Deleted Nets     
Cell            |   lay   :   sch   |   lay   :   sch   |   lay   :   sch    |    lay    :   sch
----------------+---------+---------+---------+---------+---------+----------+-----------+----------
MP [4 pins]     |         :         |         :         |         :          |           :          
 MP(PMOS4)      |     626 :       - |       - :       - |       - :        - |         0 :         0
MN [4 pins]     |         :         |         :         |         :          |           :          
 MN(NMOS4)      |     448 :       - |       - :       - |       - :        - |         0 :         0
D [2 pins]      |         :         |         :         |         :          |           :          
 D(PD)          |       8 :       8 |       - :       - |       - :        - |         0 :         0
 D(NWD)         |     185 :      54 |       - :       - |       - :        - |         0 :         0
----------------+---------+---------+---------+---------+---------+----------+-----------+----------

+===[nz_chip]=================================================================================================
|                                           INITIAL CORRESPONDENCES                                           
+=============================================================================================================

Type | Name
-----+--------------------------------------------------------------------------------------------------------
Pin  | clk fire<0> fire<1> fire<2> fire<3> fire<4> fire<5> fire<6> fire<7> fire<8> fire<9> pixel<0> pixel<1>
     | pixel<2> pixel<3> pixel<4> pixel<5> pixel<6> pixel<7> pixel<8> rstn scl sda vdd3r! gnd3o!


##############################################################################################################
#
#                                                END OF REPORT                                                
#
##############################################################################################################


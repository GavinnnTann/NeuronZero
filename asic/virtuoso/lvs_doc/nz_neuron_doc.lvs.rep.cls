##############################################################################################################
#####  
#####                                         PVS LVS COMPARISON
#####  
#####  Version                       :   22.20.005-s504
#####  NVN Run Start                 :   Mon Nov 30 14:23:09 2026
#####  ERC Summary File              :   result.sum
#####  Extraction Report File        :   nz_neuron_doc.lvs.rep
#####  Comparison Report File        :   nz_neuron_doc.lvs.rep.cls
#####  Top Cell                      :   nz_neuron  <vs>  nz_neuron
#####  
#####  Run Result                    :   MATCH
#####  
#####  Run Summary                   :   [WARN]  Inconsistent models
#####                                :   [INFO]  ERC Results: Empty
#####                                :   [INFO]  Extraction Clean
#####  
#####  Layout Design                 :   ../GDS/nz_neuron.gds (GDSII)
#####  Layout File                   :   svdb/nz_neuron.net (cdl)
#####  Schematic File                :   cdl/nz_neuron_lvs.cdl (cdl)
#####  Rules File                    :   ~/2D2_Group_5/virtuoso/lvs_doc/lvs_run.pvl
#####  Pin Swap File                 :   nz_neuron_doc.lvs.rep.cps
#####  
#####  Extraction CPU Time           :   0h 0m 1s - (1s)
#####  Extraction Exec Time          :   0h 0m 6s - (6s)
#####  Extraction Peak Memory Usage  :   28.00MB
#####  NVN CPU Time                  :   0h 0m 0s - (0s)                 
#####  NVN Exec Time                 :   0h 0m 1s - (1s)                 
#####  NVN Peak Memory Usage         :   280.07MB
#####  LVS Total CPU Time            :   0h 0m 1s - (1s)                 
#####  LVS Total Exec Time           :   0h 0m 7s - (7s)                 
#####  LVS Total Peak Memory Usage   :   280.07MB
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
Cell          |   lay    :    sch    |   lay    :    sch    | Status     | Detail
--------------+----------+-----------+----------+-----------+------------+-----------
nz_neuron     |      *43 :        41 |       43 :        43 | match      | 


##############################################################################################################
#
#                                                  LVS RULES                                                  
#
##############################################################################################################

Command Line LVS Rule Values
----------------------------

    layout_primary                          nz_neuron {-top_cell nz_neuron}
    layout_path                             ../GDS/nz_neuron.gds {-gds ../GDS/nz_neuron.gds}
    layout_format                           GDSII {-gds ../GDS/nz_neuron.gds}
    schematic_primary                       nz_neuron {-source_top_cell nz_neuron}
    schematic_path                          cdl/nz_neuron_lvs.cdl {-source_cdl cdl/nz_neuron_lvs.cdl}
    schematic_format                        CDL {-source_cdl cdl/nz_neuron_lvs.cdl}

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
    lvs_report_file                         nz_neuron_doc.lvs.rep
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
    lvs_report_file                         nz_neuron_doc.lvs.rep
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
                              |           nz_neuron  <vs>  nz_neuron           |
                              |                                                |
                              |                                                |
                              +------------------------------------------------+

+===[nz_neuron]===============================================================================================
|                                                 STATISTICS                                                  
+=============================================================================================================


                    |       Original        |       Filtered        |       Reduced        
Cell                |    lay    :    sch    |    lay    :    sch    |    lay    :   sch
--------------------+-----------+-----------+-----------+-----------+-----------+----------
MP [4 pins]         |           :           |           :           |           :          
 MP(PMOS4)          |     1,826 :     1,826 |     1,826 :     1,826 |       338 :       338
 MP:ParMos2#1       |         - :         - |         - :         - |        35 :        35
 MP:ParMos3#1   .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 30 :.  .  . 30
 MP:SerMos2#1       |         - :         - |         - :         - |        93 :        93
 MP:SerMos3#1   .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 95 :.  .  . 95
MN [4 pins]         |           :           |           :           |           :          
 MN(NMOS4)   .  .  .|.  . 1,826 :.  . 1,826 |.  . 1,826 :.  . 1,826 |.  .   338 :.  .   338
 MN:ParMos2#1       |         - :         - |         - :         - |        35 :        35
 MN:ParMos3#1   .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 30 :.  .  . 30
 MN:SerMos2#1       |         - :         - |         - :         - |        93 :        93
 MN:SerMos3#1   .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 95 :.  .  . 95
(D [2 pins], -)     |           :           |           :           |           :          
 (D(P_NWD), -)  .  .|.  .   *10 :.  .  .  0 |.  .  .  0 :.  .  .  0 |.  .  .  - :.  .  .  -
INV##               |         - :         - |         - :         - |       491 :       491
NAND##2   .  .  .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .   163 :.  .   163
NAND##4             |         - :         - |         - :         - |         4 :         4
NOR##2 .  .  .  .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 16 :.  .  . 16
NOR##3              |         - :         - |         - :         - |         1 :         1
OR##2  .  .  .  .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  . 10 :.  .  . 10
AND##2              |         - :         - |         - :         - |        39 :        39
OAI##2 .  .  .  .  .|.  .  .  - :.  .  .  - |.  .  .  - :.  .  .  - |.  .  .  6 :.  .  .  6
OAI##3              |         - :         - |         - :         - |         4 :         4
AOI##2              |         - :         - |         - :         - |        23 :        23
--------------------+-----------+-----------+-----------+-----------+-----------+----------
Total               |     3,662 :     3,652 |     3,652 :     3,652 |     1,939 :     1,939
====================+===========+===========+===========+===========+===========+==========
Pins                |           :           |           :           |        43 :        43
Nets                |           :           |           :           |     1,085 :     1,085
====================+===========+===========+===========+===========+===========+==========

+===[nz_neuron]===============================================================================================
|                                           INITIAL CORRESPONDENCES                                           
+=============================================================================================================

Type | Name
-----+--------------------------------------------------------------------------------------------------------
Pin  | addr_i<0> addr_i<1> addr_i<2> clk_i data_i<0> data_i<1> data_i<2> data_i<3> data_i<4> data_i<5>
     | data_i<6> data_i<7> fire_o node_o<0> node_o<1> node_o<2> node_o<3> node_o<4> node_o<5> node_o<6>
     | node_o<7> node_o<8> pixel_i<0> pixel_i<1> pixel_i<2> pixel_i<3> pixel_i<4> pixel_i<5> pixel_i<6>
     | pixel_i<7> pixel_i<8> rdata_o<0> rdata_o<1> rdata_o<2> rdata_o<3> rdata_o<4> rdata_o<5> rdata_o<6>
     | rdata_o<7> rstn_i VDD VSS we_i


##############################################################################################################
#
#                                                END OF REPORT                                                
#
##############################################################################################################


## Cadence INNOVOUS Multi-Model-Multi-Corner File;
## Author   : Mayer
## Data     : 2024-07-21
## Purpose  : The script is used to Generate MMMC config file;
##          : By default, the script is design for Skywater 130nm standard cell;

puts "==============================================="
puts "=========Multi Corner For AMS410 START=========="

source ../TCL/config.tcl
create_library_set -name max_timing\
   -timing $DESING_MAXTIM_LIB

create_library_set -name min_timing\
   -timing $DESIGN_MINTIM_LIB

create_timing_condition -name default_mapping_tc_2\
   -library_sets min_timing
create_timing_condition -name default_mapping_tc_1\
   -library_sets max_timing


create_rc_corner -name rccorners\
   -pre_route_res 1\
   -post_route_res 1\
   -pre_route_cap 1\
   -post_route_cap 1\
   -post_route_cross_cap 1\
   -pre_route_clock_res 0\
   -pre_route_clock_cap 0\
   -qrc_tech $QRC_FILE

create_delay_corner -name max_delay\
   -timing_condition {default_mapping_tc_1}\
   -rc_corner rccorners

create_delay_corner -name min_delay\
   -timing_condition {default_mapping_tc_2}\
   -rc_corner rccorners

create_constraint_mode -name sdc_cons\
   -sdc_files ../SYN/${DESIGN_NAME}_sync.sdc

create_analysis_view    -name wc\
                        -constraint_mode sdc_cons\
                        -delay_corner max_delay
            
create_analysis_view    -name bc\
                        -constraint_mode sdc_cons\
                        -delay_corner min_delay

set_analysis_view -setup wc -hold bc

puts "=========Multi Corner For AMS410 FINISH=========="
puts "==============================================="
puts ""
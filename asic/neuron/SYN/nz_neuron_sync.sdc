# ####################################################################

#  Created by Genus(TM) Synthesis Solution 22.12-s082_1 on Mon Oct 05 16:18:23 +08 2026

# ####################################################################

set sdc_version 2.0

set_units -capacitance 1000fF
set_units -time 1000ps

# Set the current design
current_design nz_neuron

create_clock -name "clk_i" -period 20.0 -waveform {0.0 10.0} [get_ports clk_i]
set_clock_transition -max 0.2 [get_clocks clk_i]
set_load -pin_load 0.05 [get_ports {rdata_o[7]}]
set_load -pin_load 0.05 [get_ports {rdata_o[6]}]
set_load -pin_load 0.05 [get_ports {rdata_o[5]}]
set_load -pin_load 0.05 [get_ports {rdata_o[4]}]
set_load -pin_load 0.05 [get_ports {rdata_o[3]}]
set_load -pin_load 0.05 [get_ports {rdata_o[2]}]
set_load -pin_load 0.05 [get_ports {rdata_o[1]}]
set_load -pin_load 0.05 [get_ports {rdata_o[0]}]
set_load -pin_load 0.05 [get_ports {node_o[8]}]
set_load -pin_load 0.05 [get_ports {node_o[7]}]
set_load -pin_load 0.05 [get_ports {node_o[6]}]
set_load -pin_load 0.05 [get_ports {node_o[5]}]
set_load -pin_load 0.05 [get_ports {node_o[4]}]
set_load -pin_load 0.05 [get_ports {node_o[3]}]
set_load -pin_load 0.05 [get_ports {node_o[2]}]
set_load -pin_load 0.05 [get_ports {node_o[1]}]
set_load -pin_load 0.05 [get_ports {node_o[0]}]
set_load -pin_load 0.05 [get_ports fire_o]
set_false_path -from [get_ports rstn_i]
set_clock_gating_check -setup 0.0 
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports we_i]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {addr_i[2]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {addr_i[1]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {addr_i[0]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[7]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[6]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[5]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[4]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[3]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[2]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[1]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {data_i[0]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[8]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[7]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[6]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[5]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[4]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[3]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[2]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[1]}]
set_input_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {pixel_i[0]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[7]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[6]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[5]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[4]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[3]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[2]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[1]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {rdata_o[0]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[8]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[7]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[6]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[5]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[4]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[3]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[2]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[1]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports {node_o[0]}]
set_output_delay -clock [get_clocks clk_i] -add_delay 4.0 [get_ports fire_o]
set_wire_load_mode "enclosed"

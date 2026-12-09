# ####################################################################

#  Created by Genus(TM) Synthesis Solution 22.12-s082_1 on Mon Oct 05 21:34:35 +08 2026

# ####################################################################

set sdc_version 2.0

set_units -capacitance 1000fF
set_units -time 1000ps

# Set the current design
current_design nz_chip

create_clock -name "clk" -period 20.0 -waveform {0.0 10.0} [get_ports clk]
set_clock_transition -max 0.3 [get_clocks clk]
set_load -pin_load 5.0 [get_ports {fire[9]}]
set_load -pin_load 5.0 [get_ports {fire[8]}]
set_load -pin_load 5.0 [get_ports {fire[7]}]
set_load -pin_load 5.0 [get_ports {fire[6]}]
set_load -pin_load 5.0 [get_ports {fire[5]}]
set_load -pin_load 5.0 [get_ports {fire[4]}]
set_load -pin_load 5.0 [get_ports {fire[3]}]
set_load -pin_load 5.0 [get_ports {fire[2]}]
set_load -pin_load 5.0 [get_ports {fire[1]}]
set_load -pin_load 5.0 [get_ports {fire[0]}]
set_load -pin_load 5.0 [get_ports sda]
set_false_path -from [list \
  [get_ports rstn]  \
  [get_ports scl]  \
  [get_ports sda]  \
  [get_ports {pixel[8]}]  \
  [get_ports {pixel[7]}]  \
  [get_ports {pixel[6]}]  \
  [get_ports {pixel[5]}]  \
  [get_ports {pixel[4]}]  \
  [get_ports {pixel[3]}]  \
  [get_ports {pixel[2]}]  \
  [get_ports {pixel[1]}]  \
  [get_ports {pixel[0]}] ]
set_false_path -to [list \
  [get_ports sda]  \
  [get_ports {fire[9]}]  \
  [get_ports {fire[8]}]  \
  [get_ports {fire[7]}]  \
  [get_ports {fire[6]}]  \
  [get_ports {fire[5]}]  \
  [get_ports {fire[4]}]  \
  [get_ports {fire[3]}]  \
  [get_ports {fire[2]}]  \
  [get_ports {fire[1]}]  \
  [get_ports {fire[0]}] ]
set_clock_gating_check -setup 0.0 
set_wire_load_mode "enclosed"
set_dont_touch [get_cells {g_fire[0].u_pad}]
set_dont_touch [get_cells {g_fire[1].u_pad}]
set_dont_touch [get_cells {g_fire[2].u_pad}]
set_dont_touch [get_cells {g_fire[3].u_pad}]
set_dont_touch [get_cells {g_fire[4].u_pad}]
set_dont_touch [get_cells {g_fire[5].u_pad}]
set_dont_touch [get_cells {g_fire[6].u_pad}]
set_dont_touch [get_cells {g_fire[7].u_pad}]
set_dont_touch [get_cells {g_fire[8].u_pad}]
set_dont_touch [get_cells {g_fire[9].u_pad}]
set_dont_touch [get_cells {g_pixel[0].u_pad}]
set_dont_touch [get_cells {g_pixel[1].u_pad}]
set_dont_touch [get_cells {g_pixel[2].u_pad}]
set_dont_touch [get_cells {g_pixel[3].u_pad}]
set_dont_touch [get_cells {g_pixel[4].u_pad}]
set_dont_touch [get_cells {g_pixel[5].u_pad}]
set_dont_touch [get_cells {g_pixel[6].u_pad}]
set_dont_touch [get_cells {g_pixel[7].u_pad}]
set_dont_touch [get_cells {g_pixel[8].u_pad}]
set_dont_touch [get_cells {u_core/g_neuron[0].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[1].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[2].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[3].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[4].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[5].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[6].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[7].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[8].u_neuron}]
set_dont_touch [get_cells {u_core/g_neuron[9].u_neuron}]
set_dont_touch [get_cells u_pad_clk]
set_dont_touch [get_cells u_pad_gnd0]
set_dont_touch [get_cells u_pad_gnd1]
set_dont_touch [get_cells u_pad_rstn]
set_dont_touch [get_cells u_pad_scl]
set_dont_touch [get_cells u_pad_sda]
set_dont_touch [get_cells u_pad_vdd0]
set_dont_touch [get_cells u_pad_vdd1]
set_clock_uncertainty -setup 0.3 [get_clocks clk]
set_clock_uncertainty -hold 0.3 [get_clocks clk]

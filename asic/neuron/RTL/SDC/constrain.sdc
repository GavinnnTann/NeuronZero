# nz_neuron constraints: the neuron cell on its own, as Genus and Innovus see it.
# 50 MHz is far above what the chip needs (it is loaded over I2C and asked
# one frame at a time); the slack in SYN_report_timing.rpt gives the real fmax.
set sdc_version 2.0
source ../TCL/config.tcl
current_design $DESIGN_NAME

set_units -time ns -capacitance pF

set  CLK_PERIOD         20
set  CLK_EDGE           {0 10}
set  CLK_TRAN           0.20
set  NEW_CLK            clk_i
create_clock            -name $NEW_CLK  -period $CLK_PERIOD -waveform $CLK_EDGE [get_ports clk_i]
set_clock_transition    -rise -max $CLK_TRAN [get_clocks $NEW_CLK]
set_clock_transition    -fall -max $CLK_TRAN [get_clocks $NEW_CLK]

# The cell's neighbours on the chip are registers too: give each side of a
# port a fifth of the period.
set IO_DELAY 4.0
set_input_delay         -clock $NEW_CLK $IO_DELAY [get_ports {we_i addr_i[*] data_i[*] pixel_i[*]}]
set_output_delay        -clock $NEW_CLK $IO_DELAY [get_ports {rdata_o[*] node_o[*] fire_o}]
set_false_path          -from [get_ports rstn_i]
set_load -pin_load 0.05 [get_ports {rdata_o[*] node_o[*] fire_o}]

# nz_chip constraints: one 50 MHz clock, through its input pad.
#
# Every other pin is asynchronous to it by design: the pixel pins and rstn
# pass two flip-flops in nz_core, SCL and SDA are oversampled and filtered
# by the I2C target (a 400 kHz bus at 50 MHz is 125 samples a bit), and the
# fire pins are read by a host far slower than the clock. So only the paths
# inside the chip are timed; the pad paths are false.
set sdc_version 2.0
source ../TCL/config.tcl
current_design $DESIGN_NAME

set_units -time ns -capacitance pF

set  CLK_PERIOD 20
create_clock -name clk -period $CLK_PERIOD -waveform {0 10} [get_ports clk]
set_clock_transition -max 0.30 [get_clocks clk]
set_clock_uncertainty 0.30 [get_clocks clk]

set_false_path -from [get_ports {rstn scl sda pixel[*]}]
set_false_path -to   [get_ports {sda fire[*]}]
set_load -pin_load 5.0 [get_ports {fire[*] sda}]

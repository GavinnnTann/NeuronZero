## cyd_neuron_top - CMOD A7-35T (xc7a35tcpg236-1) pin constraints
##
## The FPGA stands in for the reprogrammable relay board. The CYD connects
## to Pmod JA exactly as it would to the board's J1 - see
## hardware_mapping.md for the wiring.

## 12 MHz system clock
set_property -dict { PACKAGE_PIN L17   IOSTANDARD LVCMOS33 } [get_ports { clk }];
create_clock -add -name sys_clk_pin -period 83.33 -waveform {0 41.66} [get_ports {clk}];

## Host connector on Pmod JA (3.3 V). The internal pull-ups are a fallback
## only: fit 4.7k from SDA and SCL to JA6 (3.3 V) for a reliable bus.
set_property -dict { PACKAGE_PIN G17   IOSTANDARD LVCMOS33  PULLUP true } [get_ports { i2c_sda }];
set_property -dict { PACKAGE_PIN G19   IOSTANDARD LVCMOS33  PULLUP true } [get_ports { i2c_scl }];
set_property -dict { PACKAGE_PIN N18   IOSTANDARD LVCMOS33 } [get_ports { match_n }];

## Buttons (active-high): BTN0 reset, BTN1 standalone demo
set_property -dict { PACKAGE_PIN A18   IOSTANDARD LVCMOS33 } [get_ports { btn0 }];
set_property -dict { PACKAGE_PIN B18   IOSTANDARD LVCMOS33 } [get_ports { btn1 }];

## Green LEDs: LED0 I2C traffic, LED1 host configured / demo blink
set_property -dict { PACKAGE_PIN A17   IOSTANDARD LVCMOS33 } [get_ports { led0 }];
set_property -dict { PACKAGE_PIN C16   IOSTANDARD LVCMOS33 } [get_ports { led1 }];

## RGB LED (active-low): green = match, red = no match
set_property -dict { PACKAGE_PIN C17   IOSTANDARD LVCMOS33 } [get_ports { led0_r }];
set_property -dict { PACKAGE_PIN B16   IOSTANDARD LVCMOS33 } [get_ports { led0_g }];
set_property -dict { PACKAGE_PIN B17   IOSTANDARD LVCMOS33 } [get_ports { led0_b }];

## Status lines to the PC over the onboard FT2232 (channel B), 115200 8N1
set_property -dict { PACKAGE_PIN J18   IOSTANDARD LVCMOS33 } [get_ports { uart_rxd_out }];

## Everything from the outside world is asynchronous to the 12 MHz clock
## and passes through a synchroniser, so none of it is a timed path.
set_false_path -from [get_ports { i2c_sda i2c_scl btn0 btn1 }]
set_false_path -to   [get_ports { i2c_sda match_n led0 led1 led0_r led0_g led0_b uart_rxd_out }]

## Configuration
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

## Boot from the onboard Quad-SPI flash, so the design survives a power
## cycle (see scripts/flash.tcl). Without CONFIG_MODE the FPGA never looks
## at the flash, however well the write went.
set_property CONFIG_MODE SPIx4 [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 33 [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
set_property BITSTREAM.CONFIG.SPI_FALL_EDGE YES [current_design]
set_property BITSTREAM.CONFIG.UNUSEDPIN PULLNONE [current_design]

# Write the built design to the CMOD A7's Quad-SPI flash, so it loads at
# every power-on.
#
#   cd C:/vcyd
#   vivado -mode batch -source "<repo>/fpga_cyd/scripts/flash.tcl"
#
# The CMOD A7's flash is a Macronix MX25L3273F, whatever the Digilent
# documentation says: Vivado reads the JEDEC ID (c2 20 16) before erasing
# and refuses a mismatched part, so the Macronix part is tried first.

set root [file dirname [file dirname [file normalize [info script]]]]
set mcs  "$root/build/cyd_neuron_top.mcs"
if {![file exists $mcs]} { error "no flash image - run build.tcl first" }

open_hw_manager
connect_hw_server
open_hw_target
set dev [lindex [get_hw_devices xc7a35t*] 0]
current_hw_device $dev
refresh_hw_device -update_hw_probes false $dev

set part ""
foreach want {mx25l3273f-spi-x1_x2_x4 mx25l3233f-spi-x1_x2_x4} {
    if {[llength [get_cfgmem_parts $want -quiet]] > 0} { set part $want; break }
}
if {$part eq ""} {
    puts "Macronix 32 Mb parts Vivado knows:"
    foreach p [get_cfgmem_parts -quiet *mx25l32*] { puts "   $p" }
    error "no MX25L3273F cfgmem part found"
}
puts "flash part: $part"

create_hw_cfgmem -hw_device $dev [lindex [get_cfgmem_parts $part] 0]
set cfg [current_hw_cfgmem]
set_property PROGRAM.BLANK_CHECK  0 $cfg
set_property PROGRAM.ERASE        1 $cfg
set_property PROGRAM.CFG_PROGRAM  1 $cfg
set_property PROGRAM.VERIFY       1 $cfg
set_property PROGRAM.CHECKSUM     0 $cfg
set_property PROGRAM.ADDRESS_RANGE {use_file} $cfg
set_property PROGRAM.FILES [list $mcs] $cfg
set_property PROGRAM.UNUSED_PIN_TERMINATION {pull-none} $cfg

# The indirect flow loads a small helper design that drives the flash pins.
create_hw_bitstream -hw_device $dev [get_property PROGRAM.HW_CFGMEM_BITFILE $dev]
program_hw_devices $dev
refresh_hw_device $dev
program_hw_cfgmem -hw_cfgmem $cfg

boot_hw_device $dev
puts "FLASH OK"
close_hw_manager

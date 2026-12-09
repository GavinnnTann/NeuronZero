# Write the relay neuron to the Cmod A7's Quad-SPI flash so the design
# survives a power cycle.
#
#   vivado -mode batch -source flash_qspi.tcl
#
# Run it from a SHORT working directory - C:/vflash, not a deep path. Vivado
# puts its .Xil scratch tree under the current directory and dies with
# "Path length exceeds 248-Byte maximum" if that path is already long.
#
# The bitstream is regenerated first. A bitstream built without the SPI-boot
# properties writes to flash perfectly happily and then never loads: the FPGA
# only looks at the flash when CONFIG_MODE has put it in master-SPI x4 boot.

set xpr  "C:/fpga_build/relay_neuron_fpga.xpr"
set impl "C:/fpga_build/relay_neuron_fpga.runs/impl_1"
set bit  "$impl/relay_neuron_top.bit"
set mcs  "$impl/relay_neuron_top.mcs"

puts "=== opening project ==="
open_project $xpr
open_run impl_1

puts "=== applying SPI boot properties ==="
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]
set_property CONFIG_MODE SPIx4 [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 33 [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
set_property BITSTREAM.CONFIG.SPI_FALL_EDGE YES [current_design]
set_property BITSTREAM.CONFIG.UNUSEDPIN PULLNONE [current_design]

puts "=== write_bitstream ==="
write_bitstream -force $bit

puts "=== choosing a config memory part ==="
set part ""
foreach want {mt25ql32-spi-x1_x2_x4 n25q32-3.3v-spi-x1_x2_x4 \
              s25fl032p-spi-x1_x2_x4 n25q32-spi-x1_x2_x4} {
    set hit [get_cfgmem_parts $want -quiet]
    if {[llength $hit] > 0} { set part $want; break }
}
if {$part eq ""} {
    puts "AVAILABLE 32Mb SPI PARTS:"
    foreach p [get_cfgmem_parts] {
        if {[string match -nocase "*32*spi*" $p]} { puts "   $p" }
    }
    error "no known Cmod A7 flash part found"
}
puts "    using $part"

puts "=== write_cfgmem ==="
write_cfgmem -force -format mcs -size 4 -interface SPIx4 \
    -loadbit "up 0x0 $bit" $mcs

puts "=== connecting to hardware ==="
open_hw_manager
connect_hw_server
open_hw_target
set dev [lindex [get_hw_devices xc7a35t*] 0]
current_hw_device $dev
refresh_hw_device -update_hw_probes false $dev
puts "    device: $dev"

puts "=== programming the QSPI flash ==="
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

# The indirect flow needs a small helper design in the FPGA to drive the
# flash pins, which Vivado builds from the cfgmem part.
create_hw_bitstream -hw_device $dev [get_property PROGRAM.HW_CFGMEM_BITFILE $dev]
program_hw_devices $dev
refresh_hw_device $dev
program_hw_cfgmem -hw_cfgmem $cfg

puts "=== booting from flash ==="
boot_hw_device $dev
puts "FLASH OK"
close_hw_manager

#!/usr/bin/env tclsh
## Cadence DDIE Digital Design Working Flow Config File;
## Author   : Mayer
## Data     : 2024-10-01
## Purpose  : The script is to set public variable for Cadence DDIE22 Flow;
##          : Script within the workflow should "source ../TCL/config.tcl" to import public variables;
##          : By default, the script is design for AMS410 standard cell;
# This is config file for AMS410 Standard Cell
puts "================================================"
puts "======== AMS410 StandCell CONFIG START=========="

# Modify your design name, and make sure your top design and its file name are same with this name;
# e.g. The $DESIGN_NAME is drv_counter, your top module should be "drv_counter" which should be define in the drv_counter.v
set DESIGN_NAME             "nz_chip"
# Modify your testbench name with your testbench module name;
set DESIGN_TB_NAME          "tb_nz_chip"

# ========== PDK and Standard cell defination ==========
# It is not necessary to edit the following section if running environment did not change;
# Path use for sythn and layout
set PDK_ROOT_PATH           "/home/usr/cad_tools/PDK/AMS410"
set PDK_SC_PATH             "${PDK_ROOT_PATH}/liberty/c35_3.3V"
set PDK_SC_LEF              "${PDK_ROOT_PATH}/cds/HK_C35/LEF/c35b3"
set PDK_SC_LIB              "$PDK_SC_PATH"

### Place and Route USE
set DESIGN_LEF_LIST         "${PDK_SC_LEF}/c35b3.lef ${PDK_SC_LEF}/CORELIB.lef"
### MMMC USE
set QRC_FILE                "${PDK_ROOT_PATH}/pvs/c35b3/c35b3/QRC-typical/qrcTechFile"
set DESIGN_DEFAULT_LIB      "c35_CORELIB_TYP.lib"
set DESING_MAXTIM_LIB       "$PDK_SC_LIB/c35_CORELIB_WC.lib"
set DESIGN_MINTIM_LIB       "$PDK_SC_LIB/c35_CORELIB_BC.lib"
### XSIM USE
set PDK_VERILOG_PATH        "${PDK_ROOT_PATH}/verilog"
set PDK_VERILOG_LIST        "   ${PDK_VERILOG_PATH}/c35b3/c35_CORELIB.v \
                                ${PDK_VERILOG_PATH}/c35b3/c35_IOLIB.v \
                                ${PDK_VERILOG_PATH}/udp.v"

#=========Basic function for IO and path check=========
proc err_puts {src} {
    puts -nonewline {[ERROR]: }
    puts $src
    exit
}

proc info_puts {src} {
    puts -nonewline {[INFO]: }
    puts $src
}

proc file_check {src} {
    if {[file exists $src]}  {
        info_puts "$src found"
    } else {
        err_puts "$src not found"
    }
}

puts "======== AMS410 StandCell CONFIG FINISH=========="
puts "================================================"

### NeuronZero chip: the neuron macro, from the Phase 3 flow next door
set NEURON_DIR              "../../neuron"
set NEURON_RTL              "${NEURON_DIR}/RTL/SRC/nz_neuron.v"
# In the chip's netlists nz_neuron is a cell; simulate it as its routed gates.
set NEURON_GATES            "${NEURON_DIR}/PNR/nz_neuron_pnr.v"

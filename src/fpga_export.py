"""
fpga_export.py
==============

Emits a complete, drop-in **VivadoForge** project for the trained neuron.

:mod:`model` already knows how to turn the learned weights into a
synthesisable core (``FixedPointModel.verilog``).  This module wraps that core
in everything a real board needs - a UART front-end, a top level, pin
constraints, a ``config.tcl`` and testbenches - laid out exactly the way
VivadoForge expects::

    fpga/
      scripts/config.tcl          BOARD / TOP_MODULE / SOURCE_FILES
      src_main/relay_neuron.v     the generated core (weights baked in)
      src_main/relay_neuron_top.v CMOD A7 top level: UART <-> core <-> LEDs
      src_main/uart_rx.v          8N1 receiver
      src_main/uart_tx.v          8N1 transmitter
      constraints/relay_neuron.xdc
      testbench/...               exhaustive core + protocol benches

Copy the four directories over a VivadoForge clone (or point ``build.ps1`` at
them) and build with ``Ctrl+Shift+B``.

Wire protocol
-------------
Deliberately tiny, so it is easy to drive from a terminal as well as from
:mod:`fpga_link`.

Host -> FPGA, 3 bytes::

    0xAA            sync
    pixel[7:0]      P0..P7, LSB = top-left pixel
    {7'b0, pixel[8]} P8 = bottom-right pixel

FPGA -> host, 6 bytes::

    0x55            sync
    {7'b0, is_zero} 1 = the frame reads as the digit "0"
    acc[7:0]        the accumulator, sign-extended to 24 bits
    acc[15:8]
    acc[23:16]
    checksum        XOR of the four payload bytes

The accumulator is returned as well as the verdict so the host can check the
board's arithmetic against the model term by term, not just its yes/no answer.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from model import (
    N_INPUTS,
    NeuronInference,
    PIXEL_NAMES,
    RELAY_NAMES,
    quantise,
)

#: Board this export targets. Matches a directory under VivadoForge ``boards/``.
DEFAULT_BOARD = "cmod_a7"

#: CMOD A7-35T: 12 MHz oscillator on L17.
DEFAULT_CLK_HZ = 12_000_000

#: 115200 is universally supported by the onboard FT2232H bridge. At 12 MHz
#: the divisor is 104 (0.16% error), comfortably inside UART tolerance.
DEFAULT_BAUD = 115_200

#: Protocol constants, shared with :mod:`fpga_link`.
SYNC_HOST = 0xAA
SYNC_DEVICE = 0x55
REQUEST_LEN = 3
REPLY_LEN = 6


@dataclass(frozen=True)
class ExportSummary:
    """What :func:`export_project` wrote, for reporting back to the user."""

    root: Path
    files: tuple[Path, ...]
    top_module: str
    board: str
    clk_hz: int
    baud: int
    acc_bits: int

    def format_summary(self) -> str:
        lines = [f"Exported VivadoForge project to {self.root}",
                 f"  board      {self.board}",
                 f"  top module {self.top_module}",
                 f"  UART       {self.baud} baud from a {self.clk_hz / 1e6:g} MHz clock",
                 f"  datapath   {self.acc_bits}-bit signed accumulator",
                 ""]
        for path in self.files:
            lines.append(f"  {path.relative_to(self.root).as_posix()}")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# RTL templates
# --------------------------------------------------------------------------

UART_RX_V = """// -------------------------------------------------------------------
// uart_rx.v - 8N1 UART receiver
//
// Oversamples nothing clever: it finds the falling edge of the start bit,
// waits half a bit time to land in the middle of it, then samples every
// BAUD_DIV cycles. `valid` pulses for one cycle when a byte with a good
// stop bit has been assembled.
// -------------------------------------------------------------------
module uart_rx #(
    parameter integer CLK_FREQ_HZ = {clk_hz},
    parameter integer BAUD_RATE   = {baud}
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       rx,
    output reg  [7:0] data,
    output reg        valid
);

    localparam integer BAUD_DIV  = CLK_FREQ_HZ / BAUD_RATE;
    localparam integer HALF_BAUD = BAUD_DIV / 2;

    localparam [1:0] ST_IDLE  = 2'd0,
                     ST_START = 2'd1,
                     ST_DATA  = 2'd2,
                     ST_STOP  = 2'd3;

    reg [1:0]  state;
    reg [1:0]  sync;        // 2FF synchroniser: rx is asynchronous to clk
    reg [15:0] baud_cnt;
    reg [2:0]  bit_idx;
    reg [7:0]  shreg;

    wire rx_sync = sync[1];

    always @(posedge clk) begin
        if (!rst_n) begin
            state    <= ST_IDLE;
            sync     <= 2'b11;
            baud_cnt <= 16'd0;
            bit_idx  <= 3'd0;
            shreg    <= 8'd0;
            data     <= 8'd0;
            valid    <= 1'b0;
        end else begin
            sync  <= {{sync[0], rx}};
            valid <= 1'b0;

            case (state)
                ST_IDLE: begin
                    baud_cnt <= 16'd0;
                    if (!rx_sync) state <= ST_START;   // start bit edge
                end

                ST_START: begin
                    if (baud_cnt == HALF_BAUD - 1) begin
                        baud_cnt <= 16'd0;
                        // Mid start bit: still low means a real frame, not a glitch.
                        if (!rx_sync) begin
                            state   <= ST_DATA;
                            bit_idx <= 3'd0;
                        end else begin
                            state <= ST_IDLE;
                        end
                    end else begin
                        baud_cnt <= baud_cnt + 16'd1;
                    end
                end

                ST_DATA: begin
                    if (baud_cnt == BAUD_DIV - 1) begin
                        baud_cnt <= 16'd0;
                        shreg    <= {{rx_sync, shreg[7:1]}};   // LSB first
                        if (bit_idx == 3'd7) state   <= ST_STOP;
                        else                 bit_idx <= bit_idx + 3'd1;
                    end else begin
                        baud_cnt <= baud_cnt + 16'd1;
                    end
                end

                ST_STOP: begin
                    if (baud_cnt == BAUD_DIV - 1) begin
                        baud_cnt <= 16'd0;
                        state    <= ST_IDLE;
                        if (rx_sync) begin              // framing OK
                            data  <= shreg;
                            valid <= 1'b1;
                        end
                    end else begin
                        baud_cnt <= baud_cnt + 16'd1;
                    end
                end
            endcase
        end
    end

endmodule
"""

UART_TX_V = """// -------------------------------------------------------------------
// uart_tx.v - 8N1 UART transmitter
// -------------------------------------------------------------------
module uart_tx #(
    parameter integer CLK_FREQ_HZ = {clk_hz},
    parameter integer BAUD_RATE   = {baud}
) (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       start,
    input  wire [7:0] data,
    output reg        tx,
    output reg        busy,
    output reg        done
);

    localparam integer BAUD_DIV = CLK_FREQ_HZ / BAUD_RATE;

    reg [15:0] baud_cnt;
    reg [3:0]  bit_idx;
    reg [9:0]  shreg;

    always @(posedge clk) begin
        if (!rst_n) begin
            tx       <= 1'b1;
            busy     <= 1'b0;
            done     <= 1'b0;
            baud_cnt <= 16'd0;
            bit_idx  <= 4'd0;
            shreg    <= 10'h3FF;
        end else begin
            done <= 1'b0;

            if (!busy) begin
                tx <= 1'b1;
                if (start) begin
                    // Frame: start(0), data[7:0] LSB-first, stop(1)
                    shreg    <= {{1'b1, data, 1'b0}};
                    busy     <= 1'b1;
                    bit_idx  <= 4'd0;
                    baud_cnt <= 16'd0;
                    tx       <= 1'b0;
                end
            end else begin
                if (baud_cnt == BAUD_DIV - 1) begin
                    baud_cnt <= 16'd0;
                    bit_idx  <= bit_idx + 4'd1;
                    shreg    <= {{1'b1, shreg[9:1]}};
                    tx       <= shreg[1];

                    if (bit_idx == 4'd9) begin
                        busy <= 1'b0;
                        done <= 1'b1;
                        tx   <= 1'b1;
                    end
                end else begin
                    baud_cnt <= baud_cnt + 16'd1;
                end
            end
        end
    end

endmodule
"""

TOP_V = """// -------------------------------------------------------------------
// {top}.v - CMOD A7-35T top level for the relay neural accelerator
//
// The whole machine the GUI animates, in real logic:
//
//   uart_txd_in -> uart_rx -> frame FSM -> relay_neuron -> uart_tx -> uart_rxd_out
//                                              |
//                                              +-> LEDs / RGB verdict
//
// Host protocol (see fpga_link.py, which speaks the other end):
//   in  : 0x{sync_host:02X}, pixel[7:0], {{7'b0, pixel[8]}}
//   out : 0x{sync_device:02X}, {{7'b0, is_zero}}, acc[7:0], acc[15:8], acc[23:16], checksum
//
// Buttons (CMOD A7 buttons are active-high):
//   btn0 : reset
//   btn1 : local self-test - classify the ideal ring without a PC attached,
//          so the board can be brought up before any serial debugging.
// -------------------------------------------------------------------
module {top} #(
    parameter integer CLK_FREQ_HZ = {clk_hz},
    parameter integer BAUD_RATE   = {baud}
) (
    input  wire clk,            // 12 MHz oscillator, L17
    input  wire btn0,           // reset            (active high)
    input  wire btn1,           // local self-test  (active high)
    input  wire uart_txd_in,    // PC -> FPGA, J17
    output wire uart_rxd_out,   // FPGA -> PC, J18
    output wire led0,           // classification result
    output reg  led1,           // activity: pulses on every frame
    output wire led0_r,         // RGB LED, active-low
    output wire led0_g,
    output wire led0_b
);

    localparam integer ACC_W = {acc_bits};

    localparam [7:0] SYNC_HOST   = 8'h{sync_host:02X};
    localparam [7:0] SYNC_DEVICE = 8'h{sync_device:02X};

    // The ideal 3x3 "0": every border pixel lit, hollow centre.
    localparam [8:0] PRESET_RING = 9'b{preset_ring};

    // ---- power-on reset, so the design starts without a button press ----
    reg [7:0] por = 8'd0;
    always @(posedge clk) if (!por[7]) por <= por + 8'd1;
    wire rst_n = por[7] & ~btn0;

    // ---- UART ----------------------------------------------------------
    wire [7:0] rx_data;
    wire       rx_valid;

    reg        tx_start;
    reg  [7:0] tx_data;
    wire       tx_busy;
    wire       tx_done;

    uart_rx #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE)) rx_inst (
        .clk(clk), .rst_n(rst_n), .rx(uart_txd_in),
        .data(rx_data), .valid(rx_valid)
    );

    uart_tx #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE)) tx_inst (
        .clk(clk), .rst_n(rst_n), .start(tx_start), .data(tx_data),
        .tx(uart_rxd_out), .busy(tx_busy), .done(tx_done)
    );

    // ---- the neuron ------------------------------------------------------
    reg              core_start;
    reg  [8:0]       pixel;
    wire             is_zero;
    wire             core_done;
    wire signed [ACC_W-1:0] acc;

    {core} core_inst (
        .clk(clk), .rst_n(rst_n), .start(core_start), .pixel(pixel),
        .is_zero(is_zero), .acc(acc), .done(core_done)
    );

    // ---- self-test button, sampled slowly to debounce --------------------
    reg [15:0] slow_cnt;
    reg        btn1_slow;
    reg        btn1_prev;
    wire       btn1_rise = btn1_slow & ~btn1_prev;

    always @(posedge clk) begin
        if (!rst_n) begin
            slow_cnt  <= 16'd0;
            btn1_slow <= 1'b0;
            btn1_prev <= 1'b0;
        end else begin
            slow_cnt <= slow_cnt + 16'd1;
            if (slow_cnt == 16'hFFFF) begin     // ~5.5 ms at 12 MHz
                btn1_prev <= btn1_slow;
                btn1_slow <= btn1;
            end
        end
    end

    // ---- frame FSM -------------------------------------------------------
    localparam [2:0] S_SYNC    = 3'd0,
                     S_LOW     = 3'd1,
                     S_HIGH    = 3'd2,
                     S_CALC    = 3'd3,
                     S_LOAD    = 3'd4,
                     S_SEND    = 3'd5,
                     S_SENDING = 3'd6;

    reg [2:0]  state;
    reg [47:0] reply_sh;
    reg [2:0]  send_cnt;
    reg        result_valid;

    wire [23:0] acc_ext = {{{{(24 - ACC_W){{acc[ACC_W-1]}}}}, acc}};
    wire [7:0]  chk     = {{7'b0, is_zero}} ^ acc_ext[7:0]
                        ^ acc_ext[15:8] ^ acc_ext[23:16];

    always @(posedge clk) begin
        if (!rst_n) begin
            state        <= S_SYNC;
            pixel        <= 9'd0;
            core_start   <= 1'b0;
            tx_start     <= 1'b0;
            tx_data      <= 8'd0;
            reply_sh     <= 48'd0;
            send_cnt     <= 3'd0;
            result_valid <= 1'b0;
            led1         <= 1'b0;
        end else begin
            core_start <= 1'b0;

            case (state)
                S_SYNC: begin
                    led1 <= 1'b0;
                    if (rx_valid && rx_data == SYNC_HOST) begin
                        state <= S_LOW;
                        led1  <= 1'b1;
                    end else if (btn1_rise) begin
                        // Bring-up path: classify the ideal ring locally.
                        pixel      <= PRESET_RING;
                        core_start <= 1'b1;
                        led1       <= 1'b1;
                        state      <= S_CALC;
                    end
                end

                S_LOW: if (rx_valid) begin
                    pixel[7:0] <= rx_data;
                    state      <= S_HIGH;
                end

                S_HIGH: if (rx_valid) begin
                    pixel[8]   <= rx_data[0];
                    core_start <= 1'b1;
                    state      <= S_CALC;
                end

                // The core registers its result, so acc/is_zero are valid the
                // cycle after `start`; `done` marks exactly that cycle.
                S_CALC: if (core_done) begin
                    result_valid <= 1'b1;
                    state        <= S_LOAD;
                end

                S_LOAD: begin
                    reply_sh <= {{SYNC_DEVICE, {{7'b0, is_zero}},
                                 acc_ext[7:0], acc_ext[15:8], acc_ext[23:16],
                                 chk}};
                    send_cnt <= 3'd0;
                    state    <= S_SEND;
                end

                S_SEND: if (!tx_busy && !tx_start) begin
                    tx_data  <= reply_sh[47:40];
                    tx_start <= 1'b1;
                    state    <= S_SENDING;
                end

                S_SENDING: begin
                    tx_start <= 1'b0;
                    if (tx_done) begin
                        reply_sh <= {{reply_sh[39:0], 8'h00}};
                        if (send_cnt == 3'd5) begin
                            state <= S_SYNC;
                        end else begin
                            send_cnt <= send_cnt + 3'd1;
                            state    <= S_SEND;
                        end
                    end
                end

                default: state <= S_SYNC;
            endcase
        end
    end

    // ---- indicators ------------------------------------------------------
    assign led0 = result_valid & is_zero;

    // RGB LED is active-low: green for a "0", red for anything else, dark
    // until the first frame has been classified.
    assign led0_g = ~(result_valid &  is_zero);
    assign led0_r = ~(result_valid & ~is_zero);
    assign led0_b = 1'b1;

endmodule
"""

XDC = """## {top} - CMOD A7-35T pin constraints
## Target: Digilent CmodA7 rev. B (xc7a35tcpg236-1)
##
## Relay neural accelerator: 3x3 digit-"0" detector driven over the onboard
## USB-UART bridge. Generated by fpga_export.py - edit the generator, not this
## file, if you want the export to change.

## 12 MHz system clock
set_property -dict {{ PACKAGE_PIN L17   IOSTANDARD LVCMOS33 }} [get_ports {{ clk }}];
create_clock -add -name sys_clk_pin -period 83.33 -waveform {{0 41.66}} [get_ports {{clk}}];

## Buttons (active-high)
set_property -dict {{ PACKAGE_PIN A18   IOSTANDARD LVCMOS33 }} [get_ports {{ btn0 }}];
set_property -dict {{ PACKAGE_PIN B18   IOSTANDARD LVCMOS33 }} [get_ports {{ btn1 }}];

## Onboard UART via the FT2232HQ bridge (shows up as a COM port on the PC)
set_property -dict {{ PACKAGE_PIN J17   IOSTANDARD LVCMOS33 }} [get_ports {{ uart_txd_in  }}];
set_property -dict {{ PACKAGE_PIN J18   IOSTANDARD LVCMOS33 }} [get_ports {{ uart_rxd_out }}];

## Onboard bi-colour LEDs (active-high)
set_property -dict {{ PACKAGE_PIN A17   IOSTANDARD LVCMOS33 }} [get_ports {{ led0 }}];
set_property -dict {{ PACKAGE_PIN C16   IOSTANDARD LVCMOS33 }} [get_ports {{ led1 }}];

## Onboard RGB LED (active-low): green = digit "0", red = not a "0"
set_property -dict {{ PACKAGE_PIN C17   IOSTANDARD LVCMOS33 }} [get_ports {{ led0_r }}];
set_property -dict {{ PACKAGE_PIN B16   IOSTANDARD LVCMOS33 }} [get_ports {{ led0_g }}];
set_property -dict {{ PACKAGE_PIN B17   IOSTANDARD LVCMOS33 }} [get_ports {{ led0_b }}];

## The UART pins are asynchronous to the system clock; uart_rx synchronises
## them with a 2FF chain, so let the tool know not to time the input path.
set_false_path -from [get_ports uart_txd_in]
set_false_path -from [get_ports btn0]
set_false_path -from [get_ports btn1]

## Configuration
set_property CFGBVS VCCO [current_design]
set_property CONFIG_VOLTAGE 3.3 [current_design]

## Boot from the onboard Quad-SPI flash, so the design survives a power cycle.
## Without these the .mcs writes successfully and the FPGA still comes up blank
## on the next power-on, because it never looks at the flash: CONFIG_MODE is
## what puts the device in master-SPI x4 boot, and the buswidth and config rate
## have to match how the flash is wired on the Cmod A7.
set_property CONFIG_MODE SPIx4 [current_design]
set_property BITSTREAM.CONFIG.SPI_BUSWIDTH 4 [current_design]
set_property BITSTREAM.CONFIG.CONFIGRATE 33 [current_design]
set_property BITSTREAM.GENERAL.COMPRESS TRUE [current_design]
set_property BITSTREAM.CONFIG.SPI_FALL_EDGE YES [current_design]
set_property BITSTREAM.CONFIG.UNUSEDPIN PULLNONE [current_design]
"""

CONFIG_TCL = """# ===================================================================
# FPGA Project Configuration File
# ===================================================================
# Relay neural accelerator - generated by fpga_export.py
#
# Drop this over a VivadoForge clone's scripts/config.tcl (and copy
# src_main/, constraints/ and testbench/ alongside), then build with
# Ctrl+Shift+B or:  .\\scripts\\build.ps1 -Action all
# ===================================================================

# Project name (will be used for Vivado project directory name)
set PROJECT_NAME "{project}"

# Top module name (the main Verilog module to synthesize)
#   {top} -> 3-byte request / 6-byte reply over the onboard USB-UART
#   at {baud} baud. See fpga_link.py for the host side.
set TOP_MODULE "{top}"

# Target board
# Must match a directory name under boards/ (e.g. cmod_a7, basys3, arty_a7_35t, nexys_a7_100t)
# PART_NAME and flash parameters are loaded automatically from boards/<BOARD>/board.tcl
set BOARD "{board}"

# Source files configuration (loaded from src_main/)
set SOURCE_FILES [list "{top}.v" "{core}.v" "uart_rx.v" "uart_tx.v"]

# Constraint files configuration
set CONSTRAINT_FILES [list "{top}.xdc"]

# ===================================================================
# Advanced Settings (usually don't need to change)
# ===================================================================

# Build output directory name
# A local path outside OneDrive avoids file-locking issues during synthesis.
set BUILD_DIR "C:/fpga_build"

# Synthesis strategy (default: Vivado Synthesis Defaults)
set SYNTH_STRATEGY "Vivado Synthesis Defaults"

# Implementation strategy (default: Vivado Implementation Defaults)
set IMPL_STRATEGY "Vivado Implementation Defaults"

# ===================================================================
# DO NOT EDIT BELOW THIS LINE
# ===================================================================
# NOTE: this deliberately reports $BOARD rather than $PART_NAME.
# build.tcl sources config.tcl *before* boards/<BOARD>/board.tcl, so
# PART_NAME does not exist yet at this point -- referencing it here
# aborts the build with "can't read PART_NAME: no such variable".
puts "INFO: Loaded configuration for project: $PROJECT_NAME"
puts "INFO: Top module: $TOP_MODULE"
puts "INFO: Target board: $BOARD"
"""

TOP_TB = """`timescale 1ns/1ps
// -------------------------------------------------------------------
// tb_{top}.v - protocol-level testbench for the CMOD A7 top module.
//
// Drives the real UART receive pin with a byte stream produced by the
// Python host client, captures the replies bit by bit off the transmit
// pin, and writes them out for the host to decode. Nothing here knows
// the protocol's meaning - that keeps the check honest: Python encodes,
// the RTL answers, Python decodes and compares against the model.
//
//   iverilog -g2005 -o tb.vvp tb_{top}.v {top}.v {core}.v uart_rx.v uart_tx.v
//   vvp tb.vvp
//
// Reads  : tb_stimulus.txt  (one hex byte per line, host -> FPGA)
// Writes : tb_replies.txt   (one hex byte per line, FPGA -> host)
// -------------------------------------------------------------------
module tb_{top};

    // A fast baud keeps the simulation short; the divisor is the only thing
    // that changes on real hardware, and it is a parameter.
    localparam integer CLK_HZ   = {clk_hz};
    localparam integer BAUD     = {sim_baud};
    localparam integer BAUD_DIV = CLK_HZ / BAUD;
    localparam integer CLK_NS   = 1000000000 / CLK_HZ;

    localparam integer MAX_BYTES = {max_bytes};

    reg clk = 0;
    reg btn0 = 0;
    reg btn1 = 0;
    reg host_tx = 1'b1;       // idle high

    wire dut_tx;
    wire led0, led1, led0_r, led0_g, led0_b;

    {top} #(.CLK_FREQ_HZ(CLK_HZ), .BAUD_RATE(BAUD)) dut (
        .clk(clk), .btn0(btn0), .btn1(btn1),
        .uart_txd_in(host_tx), .uart_rxd_out(dut_tx),
        .led0(led0), .led1(led1),
        .led0_r(led0_r), .led0_g(led0_g), .led0_b(led0_b)
    );

    always #(CLK_NS / 2) clk = ~clk;

    reg [7:0] stimulus [0:MAX_BYTES-1];
    reg [7:0] replies  [0:MAX_BYTES-1];
    integer   n_stimulus;
    integer   n_replies;
    integer   i;
    integer   fd;

    // ---- host transmitter: shift a byte out on host_tx ----------------
    task send_byte(input [7:0] b);
        integer k;
        begin
            host_tx = 1'b0;                       // start
            #(BAUD_DIV * CLK_NS);
            for (k = 0; k < 8; k = k + 1) begin
                host_tx = b[k];                   // LSB first
                #(BAUD_DIV * CLK_NS);
            end
            host_tx = 1'b1;                       // stop
            #(BAUD_DIV * CLK_NS);
        end
    endtask

    // ---- host receiver: continuously capture bytes off dut_tx ---------
    reg [7:0] rx_shift;
    integer   j;
    integer   j2;
    initial begin
        n_replies = 0;
        forever begin
            @(negedge dut_tx);                    // start bit
            #(BAUD_DIV * CLK_NS * 3 / 2);         // into the middle of bit 0
            for (j = 0; j < 8; j = j + 1) begin
                rx_shift[j] = dut_tx;
                if (j < 7) #(BAUD_DIV * CLK_NS);
            end
            if (n_replies < MAX_BYTES) begin
                replies[n_replies] = rx_shift;
                n_replies = n_replies + 1;
            end
            #(BAUD_DIV * CLK_NS);                 // ride out the stop bit
        end
    end

    // ---- stimulus ------------------------------------------------------
    // The protocol is strictly request/response and the DUT has no input
    // buffering: while it is shifting a 6-byte reply out it is not listening.
    // The real host (RelayHardwareLink.classify) writes then blocks on the
    // read, so the bench must pace itself the same way - otherwise it drops
    // frames and blames the RTL.
    integer frames_sent;

    initial begin
        if (!$value$plusargs("nbytes=%d", n_stimulus))
            n_stimulus = MAX_BYTES;
        $readmemh("tb_stimulus.txt", stimulus, 0, n_stimulus - 1);

        // Hold reset briefly, then let the power-on reset counter expire.
        btn0 = 1'b1;
        #(CLK_NS * 4);
        btn0 = 1'b0;
        #(CLK_NS * 600);

        frames_sent = 0;
        for (i = 0; i + {request_len} - 1 < n_stimulus; i = i + {request_len}) begin
            for (j2 = 0; j2 < {request_len}; j2 = j2 + 1)
                send_byte(stimulus[i + j2]);
            frames_sent = frames_sent + 1;
            wait (n_replies >= frames_sent * {reply_len});
        end

        // Let the final stop bit settle.
        #(BAUD_DIV * CLK_NS * 4);

        fd = $fopen("tb_replies.txt", "w");
        for (i = 0; i < n_replies; i = i + 1) $fdisplay(fd, "%02X", replies[i]);
        $fclose(fd);

        $display("tb_{top}: sent %0d frames (%0d bytes), captured %0d bytes",
                 frames_sent, n_stimulus, n_replies);
        $finish;
    end

    // ---- watchdog: never hang the build on a broken handshake -----------
    initial begin
        #(BAUD_DIV * CLK_NS * 40 * (MAX_BYTES + 64));
        $display("tb_{top}: TIMEOUT after %0d reply bytes", n_replies);
        $fclose(fd);
        $finish;
    end

endmodule
"""


# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------

def export_project(inference: NeuronInference, root: Path | str, *,
                   project: str = "relay_neuron_fpga",
                   core: str = "relay_neuron",
                   board: str = DEFAULT_BOARD,
                   clk_hz: int = DEFAULT_CLK_HZ,
                   baud: int = DEFAULT_BAUD,
                   sim_baud: int = 1_000_000,
                   frac_bits: int = 12) -> ExportSummary:
    """Write the whole VivadoForge tree under *root*.

    The learned weights are baked into ``src_main/<core>.v``; everything else
    is boilerplate parameterised by the accumulator width, the clock and the
    baud rate.
    """
    root = Path(root)
    top = f"{core}_top"
    fixed = quantise(inference, frac_bits=frac_bits)

    preset_ring = "".join(
        "1" if i != 4 else "0" for i in reversed(range(N_INPUTS))
    )  # MSB is pixel[8]

    fields = dict(
        top=top, core=core, project=project, board=board,
        clk_hz=clk_hz, baud=baud, sim_baud=sim_baud,
        acc_bits=fixed.acc_bits,
        sync_host=SYNC_HOST, sync_device=SYNC_DEVICE,
        preset_ring=preset_ring,
        max_bytes=4096,
        request_len=REQUEST_LEN, reply_len=REPLY_LEN,
    )

    core_source = fixed.verilog(module_name=core)
    bench_source, golden = fixed.testbench(module_name=core)

    written: list[Path] = []

    def write(relative: str, content: str) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        written.append(path)

    write(f"src_main/{core}.v", core_source)
    write(f"src_main/{top}.v", TOP_V.format(**fields))
    write("src_main/uart_rx.v", UART_RX_V.format(**fields))
    write("src_main/uart_tx.v", UART_TX_V.format(**fields))
    write(f"constraints/{top}.xdc", XDC.format(**fields))
    write("scripts/config.tcl", CONFIG_TCL.format(**fields))
    write(f"testbench/tb_{core}.v", bench_source)
    write(f"testbench/{core}_expected.txt", golden)
    write(f"testbench/tb_{top}.v", TOP_TB.format(**fields))
    write("README.md", _readme(inference, fixed, fields))

    return ExportSummary(
        root=root, files=tuple(written), top_module=top, board=board,
        clk_hz=clk_hz, baud=baud, acc_bits=fixed.acc_bits,
    )


def _readme(inference: NeuronInference, fixed, fields: dict) -> str:
    """Build the export's own README, with the live constants in it."""
    top = fields["top"]
    core = fields["core"]
    weights = inference.weights

    weight_rows = "\n".join(
        f"| `{RELAY_NAMES[i]}` | `{PIXEL_NAMES[i]}` | `pixel[{i}]` | "
        f"{weights[i]:+.4f} | `{int(fixed.int_weights[i]):+d}` |"
        for i in range(N_INPUTS)
    )

    return f"""# Relay Neural Accelerator — FPGA build

Generated by `fpga_export.py` from the trained PyTorch neuron. Laid out for
[VivadoForge](https://github.com/GavinnnTann/VivadoForge).

The board does exactly what the desktop app animates: nine weighted inputs, a
summing tree, one comparator, one output bit.

This is the fixed "0" ladder neuron, driven over a UART. The reprogrammable
relay board the ESP32 CYD talks to over I2C is built; a separate design,
`fpga_cyd/` (see `docs/hardware_mapping.md`), emulates it on the same
CMOD A7.

## Installing into VivadoForge

```powershell
git clone https://github.com/GavinnnTann/VivadoForge.git
cd VivadoForge
Copy-Item -Recurse -Force <this folder>/src_main,<this folder>/constraints,`
                          <this folder>/scripts,<this folder>/testbench .
.\\scripts\\build.ps1 -Action all
```

`scripts/config.tcl` is already set up:

| setting | value |
|---|---|
| `PROJECT_NAME` | `{fields['project']}` |
| `TOP_MODULE` | `{top}` |
| `BOARD` | `{fields['board']}` |
| `SOURCE_FILES` | `{top}.v`, `{core}.v`, `uart_rx.v`, `uart_tx.v` |
| `CONSTRAINT_FILES` | `{top}.xdc` |

`-Action all` builds and programs over JTAG; `-Action allflash` writes the
configuration flash so the design survives a power cycle.

## The design

```
uart_txd_in ──> uart_rx ──> frame FSM ──> {core} ──> uart_tx ──> uart_rxd_out
                                              │
                                              └──> led0 / RGB verdict
```

`{core}.v` is the neuron with the learned weights baked in as Q{fixed.weight_bits - fixed.frac_bits - 1}.{fixed.frac_bits}
constants — no multipliers, because every input is one bit, so each product is
just a gated constant.

| relay | pixel | port bit | float weight | Q{fixed.weight_bits - fixed.frac_bits - 1}.{fixed.frac_bits} |
|---|---|---|---|---|
{weight_rows}

Bias `{inference.bias:+.4f}` → `{fixed.int_bias:+d}`. The comparator tests
`acc > 0`, which is the same decision as `sigmoid(acc) > 0.5` because sigmoid
is monotonic — so there is no activation function in the hardware at all.

## Wire protocol

Host → FPGA, 3 bytes:

| byte | value |
|---|---|
| 0 | `0x{fields['sync_host']:02X}` sync |
| 1 | `pixel[7:0]` — bit 0 is the top-left pixel |
| 2 | `pixel[8]` in bit 0 — the bottom-right pixel |

FPGA → host, 6 bytes:

| byte | value |
|---|---|
| 0 | `0x{fields['sync_device']:02X}` sync |
| 1 | `is_zero` (0 or 1) |
| 2–4 | `acc`, little-endian, sign-extended to 24 bits |
| 5 | checksum — XOR of bytes 1–4 |

{fields['baud']} baud, 8N1, on the onboard USB-UART bridge. The accumulator
comes back as well as the verdict so the host can check the board's
arithmetic, not just its yes/no answer.

## Board controls

| control | function |
|---|---|
| `btn0` | reset |
| `btn1` | self-test: classify the ideal ring locally, no PC needed |
| `led0` | the classification result |
| `led1` | activity — pulses on every frame |
| RGB LED | green = digit "0", red = not a "0", dark before the first frame |

`btn1` exists for bring-up: press it and the RGB LED should go green before
you start debugging serial cables.

## Talking to it from Python

```python
from fpga_link import RelayHardwareLink

# List what is reachable: python src/fpga_link.py
with RelayHardwareLink("ftdi:210328B99660B") as link:
    reply = link.classify([1, 1, 1, 1, 0, 1, 1, 1, 1])
    print(reply.is_zero, reply.accumulator)
```

**On Digilent boards there is usually no COM port.** Digilent program the
FT2232H's EEPROM with their own descriptors and ship the D2XX driver for
JTAG, so Windows never loads FTDI's virtual-COM-port driver for channel B --
`FTDIBUS` does not even enumerate. `fpga_link` therefore speaks D2XX directly
(`pip install ftd2xx`), addressing the board as `ftdi:<serial>B`. Channel A is
the JTAG engine Vivado uses and is deliberately skipped.

If you would rather have a real COM port: Device Manager -> Universal Serial
Bus controllers -> *USB Serial Converter B* -> Properties -> Advanced -> tick
**Load VCP**, then replug. Both transports work; the identifier is all that
changes.

The desktop app does this for you: connect on the **FPGA** tab and every
classification is run on the board as well as in simulation,
with the two answers shown side by side.

## Measured on hardware

Built with Vivado 2023.1 for the CMOD A7-35T and verified on the board:

| | |
|---|---|
| Slice LUTs | 212 of 20800 (1.02%) |
| Slice registers | 195 of 41600 (0.47%) |
| Bonded IOB | 10 of 106 |
| Worst negative slack | +73.144 ns on an 83.33 ns period |
| Failing endpoints | 0 setup, 0 hold |
| Round trip | ~2 ms per classification |
| Agreement | all 512 input states, verdict **and** accumulator |

```
python src/fpga_link.py --port ftdi:<serial>B --sweep
# PASS - the board matches the PyTorch model on all 512 states,
#        verdict and accumulator, over the real UART.
```

The FT2232H buffers reads until its latency timer expires -- 16 ms by
default, which dominates a 9-byte round trip. `fpga_link` drops it to 1 ms on
open, which is the difference between 16 ms and 2 ms per classification.

## Simulation

Exhaustive check of the core over all 512 input states:

```bash
cd testbench
iverilog -g2005 -o tb.vvp tb_{core}.v ../src_main/{core}.v && vvp tb.vvp
# PASS - {core} matches the PyTorch model on all 512 input states
```

Protocol-level check of the top module, driven by the real Python encoder:

```bash
python scripts/protocol_check.py
```

That one generates the stimulus with `fpga_link.RelayLinkProtocol.encode`,
simulates `{top}` bit by bit through its UART pins, then decodes the captured
replies with the same class and compares against the model. It verifies the
host code and the RTL against each other without a board attached.
"""


if __name__ == "__main__":
    import argparse
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    parser = argparse.ArgumentParser(
        description="Export a VivadoForge project for the trained neuron")
    parser.add_argument("--out", type=Path, default=Path("fpga"),
                        help="destination directory (default: fpga)")
    parser.add_argument("--board", default=DEFAULT_BOARD,
                        help=f"VivadoForge board name (default: {DEFAULT_BOARD})")
    parser.add_argument("--baud", type=int, default=DEFAULT_BAUD,
                        help=f"UART baud rate (default: {DEFAULT_BAUD})")
    parser.add_argument("--clk-hz", type=int, default=DEFAULT_CLK_HZ,
                        help=f"board clock in Hz (default: {DEFAULT_CLK_HZ})")
    args = parser.parse_args()

    engine, _ = NeuronInference.load_or_train(verbose=False)
    print(export_project(engine, args.out, board=args.board,
                         baud=args.baud, clk_hz=args.clk_hz).format_summary())

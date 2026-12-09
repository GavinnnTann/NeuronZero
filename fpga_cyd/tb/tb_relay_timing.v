// -------------------------------------------------------------------
// tb_relay_timing.v - one frame through the relay board, in real time
// -------------------------------------------------------------------
// relay_board_model alone, at 12 MHz with the shipped relay times (not the
// scaled ones tb_cyd_neuron uses) and the pots' end errors, loaded with
// digit 0's program from the demo ROM. It shows a "0", a blank and a "1",
// and prints a line at every change, which readme_figures.py draws as
// fpga_cyd/img/relay_timing.png:
//
//   t_us,pixels,ki_closed,k_closed,k10_closed,settled,z
//
//   iverilog -g2005 -I ../src -o timing.vvp tb_relay_timing.v \
//            ../src/relay_board_model.v && vvp timing.vvp
// -------------------------------------------------------------------
`timescale 1ns / 1ps

module tb_relay_timing;
    reg clk = 1'b0;
    always #41.667 clk = ~clk;                   // 12 MHz, as on the CMOD A7
    reg rst = 1'b1;
    reg [8:0] pixels = 9'd0;

    `include "demo_rom.vh"
    wire [107:0] codes = demo_codes(5'd0);       // digit 0's program

    wire [8:0] ki, k;
    wire k10, settled;
    wire signed [12:0] z;
    relay_board_model dut (
        .clk(clk), .rst(rst), .pixels(pixels), .codes(codes),
        .ki_closed(ki), .k_closed(k), .k10_closed(k10), .z(z),
        .settled(settled));

    always @(pixels or ki or k or k10 or settled)
        if (!rst) $display("%0d,%b,%b,%b,%b,%b,%0d",
                           $time / 1000, pixels, ki, k, k10, settled, z);

    initial begin
        repeat (20) @(posedge clk);
        rst = 1'b0;
        #1000000  pixels = 9'b111101111;         //  1 ms: a "0"
        #20000000 pixels = 9'b000000000;         // 21 ms: blank
        #15000000 pixels = 9'b010010010;         // 36 ms: a "1"
        #20000000 $finish;
    end
endmodule

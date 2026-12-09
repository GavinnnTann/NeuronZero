// -------------------------------------------------------------------
// relay_board_model.v - the reprogrammable relay board, in logic
// -------------------------------------------------------------------
// What the digipot board does between its host connector and its lamp:
//
//   pixel i --> KI(i) coil --> KI contact --> K(i) coil --> K contact
//                                                             |
//         pot wiper W(i+1) ---- K contact ---- 1 MOhm ---- summing node
//         bias pots BC x8, BM x2, BF x1 -------------------- summing node
//                                                             |
//                 comparator (node > VCC/2) --> K10 coil --> K10 contact
//
// Relays. Each is a timer: its contact follows the coil only after the
// coil has been driven for the operate time (or released for the release
// time), so a pulse shorter than that never closes it - as with a real
// coil. The times are the LTspice coil model's, at 5 V and 23 C:
//
//   input rank KI   operate 4.09 ms  release 4.53 ms  (sink-driver clamp)
//   weight rank K   operate 4.00 ms  release 4.57 ms  (1N4148 clamp)
//   output K10      operate 4.09 ms  release 4.53 ms  (sink-driver clamp)
//
// The node. With equal summing resistors the node minus VCC/2 has the sign
//   z = sum over closed K(i) of (W(i) - 128) + 8(BC - 128) + 2(BM - 128) + (BF - 128)
// which is the integer the pot program was quantised to - every input sits
// at least 8 steps from zero, and LTspice's node matches its sign on all
// 512 inputs for every digit. With POT_ERRORS = 0 the comparator is just
// z > 0: ideal pots.
//
// Real pots. With POT_ERRORS = 1 (the default) each channel is the
// MCP4461 it stands for: its wiper sits at an affine function of the code,
// Z/16 LSB high at code 0 and F/16 LSB low at code 256 (zero- and
// full-scale error), and the comparator has an input offset worth VOS16/16
// LSB per connected channel. The table is pot_errors.vh, generated from
// pot_errors.py, near the datasheet's limits: uncorrected it flips about 7%
// of decisions, which the CYD's calibration (calib.h) has to find through
// MATCH and correct. z, reported over the UART and checked by the
// testbench, stays the ideal integer.
// -------------------------------------------------------------------
module relay_board_model #(
    parameter integer CLK_PER_US = 12,
    parameter integer KI_ON_US   = 4090,
    parameter integer KI_OFF_US  = 4530,
    parameter integer K_ON_US    = 4000,
    parameter integer K_OFF_US   = 4570,
    parameter integer K10_ON_US  = 4090,
    parameter integer K10_OFF_US = 4530,
    parameter integer POT_ERRORS = 1
) (
    input  wire          clk,
    input  wire          rst,
    input  wire [8:0]    pixels,      // P8..P0
    input  wire [107:0]  codes,       // {BF, BM, BC, W9 .. W1}, 9 bits each
    output wire [8:0]    ki_closed,
    output wire [8:0]    k_closed,
    output wire          k10_closed,  // the verdict: lamp and MATCH
    output wire signed [12:0] z,
    output wire          settled      // every contact agrees with its coil
);
    // 1 us tick.
    reg [7:0] div;
    reg       us_tick;
    always @(posedge clk) begin
        if (rst) begin div <= 8'd0; us_tick <= 1'b0; end
        else begin
            us_tick <= (div == CLK_PER_US - 1);
            div     <= (div == CLK_PER_US - 1) ? 8'd0 : div + 8'd1;
        end
    end

    wire [18:0] busy;
    genvar i;
    generate
        for (i = 0; i < 9; i = i + 1) begin : channel
            relay_timer #(.ON_US(KI_ON_US), .OFF_US(KI_OFF_US)) ki (
                .clk(clk), .rst(rst), .tick(us_tick), .drive(pixels[i]),
                .closed(ki_closed[i]), .busy(busy[i]));
            relay_timer #(.ON_US(K_ON_US), .OFF_US(K_OFF_US)) k (
                .clk(clk), .rst(rst), .tick(us_tick), .drive(ki_closed[i]),
                .closed(k_closed[i]), .busy(busy[9 + i]));
        end
    endgenerate

    // The summing node, as the signed step count it carries.
    function signed [12:0] step(input [8:0] code);
        step = $signed({4'b0, code}) - 13'sd128;
    endfunction

    integer n;
    reg signed [12:0] sum;
    always @(*) begin
        sum = 8 * step(codes[9*9 +: 9]) + 2 * step(codes[10*9 +: 9])
              + step(codes[11*9 +: 9]);
        for (n = 0; n < 9; n = n + 1)
            if (k_closed[n]) sum = sum + step(codes[n*9 +: 9]);
    end
    // The node with real pots, in 1/16 LSB: each channel's effective code
    // is 16c + Z + floor((F - Z) * c / 256), as pot_errors.py computes it.
    `include "pot_errors.vh"
    function signed [15:0] eff16(input [3:0] ch, input [8:0] code);
        reg signed [21:0] p;
        begin
            p = (pot_f16(ch) - pot_z16(ch)) * $signed({1'b0, code});
            eff16 = $signed({3'b0, code, 4'b0}) + pot_z16(ch) + (p >>> 8);
        end
    endfunction

    integer e;
    reg signed [19:0] sum16;
    reg [3:0] lit;
    always @(*) begin
        sum16 = 8 * (eff16(4'd9, codes[9*9 +: 9]) - 20'sd2048)
              + 2 * (eff16(4'd10, codes[10*9 +: 9]) - 20'sd2048)
              + (eff16(4'd11, codes[11*9 +: 9]) - 20'sd2048);
        lit = 4'd0;
        for (e = 0; e < 9; e = e + 1)
            if (k_closed[e]) begin
                sum16 = sum16 + (eff16(e[3:0], codes[e*9 +: 9]) - 20'sd2048);
                lit = lit + 4'd1;
            end
    end
    wire signed [19:0] offset16 = VOS16 * ($signed({1'b0, lit}) + 20'sd11);

    // Combinational, like the node itself: the comparator must move in the
    // same clock as the contacts, or for one clock every relay would look
    // idle while the verdict was still the old one - and "settled" would
    // report a stale answer.
    assign z = sum;
    wire comparator = POT_ERRORS ? (sum16 > offset16) : (z > 13'sd0);

    relay_timer #(.ON_US(K10_ON_US), .OFF_US(K10_OFF_US)) k10 (
        .clk(clk), .rst(rst), .tick(us_tick), .drive(comparator),
        .closed(k10_closed), .busy(busy[18]));

    assign settled = ~|busy;
endmodule

// -------------------------------------------------------------------
// One relay: the contact follows the coil after the operate or release
// time; a change back before then restarts the wait.
// -------------------------------------------------------------------
module relay_timer #(
    parameter integer ON_US  = 4000,
    parameter integer OFF_US = 4500
) (
    input  wire clk,
    input  wire rst,
    input  wire tick,
    input  wire drive,
    output reg  closed,
    output wire busy
);
    reg [13:0] t;
    assign busy = (drive != closed);
    always @(posedge clk) begin
        if (rst) begin
            closed <= 1'b0; t <= 14'd0;
        end else if (!busy) begin
            t <= 14'd0;
        end else if (tick) begin
            if (t + 14'd1 >= (drive ? ON_US : OFF_US)) begin
                closed <= drive;
                t <= 14'd0;
            end else
                t <= t + 14'd1;
        end
    end
endmodule

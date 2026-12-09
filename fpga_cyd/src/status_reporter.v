// -------------------------------------------------------------------
// status_reporter.v - one text line per event, out of the USB-UART
// -------------------------------------------------------------------
// Two kinds of line, at 115200 8N1:
//
//   F=010010010 Z=+0055 M=1      a frame has settled: the nine pixels in
//                                reading order (P0 first), the summing
//                                node's step count and the verdict
//   W=040 070 060 ... 080        the twelve wiper codes, hex, in the order
//                                W1-W9, BC, BM, BF - sent after the host
//                                (or the demo) changes the program
//
// A trigger that arrives while a line is going out is held and sent next,
// so a burst of events cannot garble a line; only the latest values of
// each kind are kept.
// -------------------------------------------------------------------
module status_reporter #(
    parameter integer CLK_FREQ_HZ = 12000000,
    parameter integer BAUD_RATE   = 115200
) (
    input  wire               clk,
    input  wire               rst,
    input  wire               trig_frame,
    input  wire [8:0]         pixels,
    input  wire signed [12:0] z,
    input  wire               match,
    input  wire               trig_codes,
    input  wire [107:0]       codes,
    output wire               tx
);
    localparam LEN_F = 25, LEN_W = 52;

    reg        pend_f, pend_w;
    reg [8:0]  f_pix;   reg signed [12:0] f_z;  reg f_m;
    reg [107:0] w_codes;
    // The line being sent reads a snapshot, so a new event mid-line cannot
    // mix two lines' values.
    reg [8:0]  s_pix;   reg signed [12:0] s_z;  reg s_m;
    reg [107:0] s_codes;
    reg        sending, kind_w;
    reg [5:0]  idx;
    reg        start;
    wire       busy, done;

    // Latch the newest values of each kind as they arrive.
    always @(posedge clk) begin
        if (rst) begin
            pend_f <= 1'b0; pend_w <= 1'b0;
            f_pix <= 9'd0; f_z <= 13'sd0; f_m <= 1'b0; w_codes <= 108'd0;
        end else begin
            if (trig_frame) begin
                pend_f <= 1'b1; f_pix <= pixels; f_z <= z; f_m <= match;
            end
            if (trig_codes) begin
                pend_w <= 1'b1; w_codes <= codes;
            end
            if (!sending && !start && (pend_f || pend_w)) begin
                // Taking a line clears its pending flag (a new trigger in
                // the same cycle wins and stays pending).
                if (pend_w) begin if (!trig_codes) pend_w <= 1'b0; end
                else if (!trig_frame) pend_f <= 1'b0;
            end
        end
    end

    // Decimal digits of |z| (at most 2560).
    wire [11:0] mag = s_z[12] ? -s_z[11:0] : s_z[11:0];
    wire [3:0]  d3 = mag / 1000;
    wire [3:0]  d2 = (mag / 100) % 10;
    wire [3:0]  d1 = (mag / 10) % 10;
    wire [3:0]  d0 = mag % 10;

    function [7:0] hex(input [3:0] v);
        hex = (v < 4'd10) ? 8'h30 + v : 8'h37 + v;
    endfunction

    // The character at idx.
    reg [7:0] ch;
    integer c, off;
    always @(*) begin
        ch = 8'h20;
        if (!kind_w) begin
            case (idx)
                6'd0: ch = "F";  6'd1: ch = "=";
                6'd11: ch = " "; 6'd12: ch = "Z"; 6'd13: ch = "=";
                6'd14: ch = s_z[12] ? "-" : "+";
                6'd15: ch = 8'h30 + d3; 6'd16: ch = 8'h30 + d2;
                6'd17: ch = 8'h30 + d1; 6'd18: ch = 8'h30 + d0;
                6'd19: ch = " "; 6'd20: ch = "M"; 6'd21: ch = "=";
                6'd22: ch = s_m ? "1" : "0";
                6'd23: ch = 8'h0D; 6'd24: ch = 8'h0A;
                default: if (idx >= 6'd2 && idx <= 6'd10)
                             ch = s_pix[idx - 6'd2] ? "1" : "0";
            endcase
        end else begin
            if (idx == 6'd0) ch = "W";
            else if (idx == 6'd1) ch = "=";
            else if (idx == LEN_W - 2) ch = 8'h0D;
            else if (idx == LEN_W - 1) ch = 8'h0A;
            else begin
                c   = (idx - 2) / 4;
                off = (idx - 2) % 4;
                case (off)
                    0: ch = hex({3'b0, s_codes[c*9 + 8]});
                    1: ch = hex(s_codes[c*9 + 4 +: 4]);
                    2: ch = hex(s_codes[c*9 +: 4]);
                    default: ch = " ";
                endcase
            end
        end
    end

    always @(posedge clk) begin
        if (rst) begin
            sending <= 1'b0; kind_w <= 1'b0; idx <= 6'd0; start <= 1'b0;
            s_pix <= 9'd0; s_z <= 13'sd0; s_m <= 1'b0; s_codes <= 108'd0;
        end else begin
            start <= 1'b0;
            if (!sending) begin
                if (!start && (pend_f || pend_w)) begin
                    kind_w  <= pend_w;
                    idx     <= 6'd0;
                    s_pix <= f_pix; s_z <= f_z; s_m <= f_m; s_codes <= w_codes;
                    sending <= 1'b1;
                    start   <= 1'b1;
                end
            end else if (done) begin
                if (idx == (kind_w ? LEN_W - 1 : LEN_F - 1))
                    sending <= 1'b0;
                else begin
                    idx   <= idx + 6'd1;
                    start <= 1'b1;
                end
            end
        end
    end

    uart_tx #(.CLK_FREQ_HZ(CLK_FREQ_HZ), .BAUD_RATE(BAUD_RATE)) u_tx (
        .clk(clk), .rst_n(~rst), .start(start), .data(ch),
        .tx(tx), .busy(busy), .done(done));
endmodule

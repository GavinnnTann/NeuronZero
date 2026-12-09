// -------------------------------------------------------------------
// cyd_neuron_top.v - the reprogrammable relay board, on a CMOD A7
// -------------------------------------------------------------------
// Stands in for the whole digipot relay board, behind the same host
// connector. The CYD cannot tell the difference: it writes pixels to an
// MCP23017 at 0x20 and wiper codes to MCP4461s at 0x2C-0x2E over I2C, and
// reads the verdict back on MATCH. Here those are register models, the
// relays are timers with the LTspice coil model's operate and release
// times, and the summing node and comparator are the integer they compute
// - through pots with the MCP4461's end errors, unless POT_ERRORS = 0.
//
//   Pmod JA1  i2c_sda   bidirectional, open-drain
//   Pmod JA2  i2c_scl   input
//   Pmod JA3  match_n   output, low = match (K10 closed), as K10's contact
//                       pulls MATCH low on the board
//   Pmod JA5  GND       tie to the CYD's ground
//
//   RGB LED   green = match, red = no match
//   LED0      I2C traffic (stretched so a transaction is visible)
//   LED1      on: the host has set the pixel pins as outputs;
//             blinking: standalone demo
//   BTN0      reset
//   BTN1      standalone demo: each press steps through every digit's
//             program, with a shape that should match and one that should
//             not - the RGB LED should alternate green and red
//   UART      115200 8N1 status lines (see status_reporter.v)
// -------------------------------------------------------------------
module cyd_neuron_top #(
    parameter integer CLK_FREQ_HZ = 12000000,
    parameter integer CLK_PER_US  = 12,
    // Relay timing, scalable so a testbench need not wait milliseconds.
    parameter integer KI_ON_US    = 4090,
    parameter integer KI_OFF_US   = 4530,
    parameter integer K_ON_US     = 4000,
    parameter integer K_OFF_US    = 4570,
    parameter integer K10_ON_US   = 4090,
    parameter integer K10_OFF_US  = 4530,
    // 1: the pots carry the MCP4461's end errors (pot_errors.vh), as real
    // ones do, and the CYD must calibrate them away; 0: ideal pots.
    parameter integer POT_ERRORS  = 1,
    parameter integer DEBOUNCE    = 120000,   // 10 ms at 12 MHz
    parameter integer POR_CYCLES  = 12000     // 1 ms
) (
    input  wire clk,
    input  wire btn0,
    input  wire btn1,
    inout  wire i2c_sda,
    input  wire i2c_scl,
    output wire match_n,
    output wire led0,
    output wire led1,
    output wire led0_r,
    output wire led0_g,
    output wire led0_b,
    output wire uart_rxd_out
);
    `include "demo_rom.vh"

    // --- reset: power-on, and BTN0 -----------------------------------
    reg [15:0] por = 16'd0;
    reg [2:0]  btn0_sync = 3'b000;
    reg        rst = 1'b1;
    always @(posedge clk) begin
        btn0_sync <= {btn0_sync[1:0], btn0};
        if (por != POR_CYCLES) por <= por + 16'd1;
        rst <= (por != POR_CYCLES) | btn0_sync[2];
    end

    // --- the I2C bus: four devices on two pins -------------------------
    wire       sda_oe;
    assign i2c_sda = sda_oe ? 1'b0 : 1'bz;

    wire       start, stop, wr, first, rd;
    wire [1:0] dev;
    wire [7:0] wr_data;
    reg  [7:0] rd_data;

    i2c_target #(.ADDR0(7'h20), .ADDR1(7'h2C), .ADDR2(7'h2D), .ADDR3(7'h2E))
    u_i2c (
        .clk(clk), .rst(rst), .scl_i(i2c_scl), .sda_i(i2c_sda),
        .sda_oe_o(sda_oe), .start_o(start), .stop_o(stop), .dev_o(dev),
        .wr_o(wr), .first_o(first), .wr_data_o(wr_data),
        .rd_o(rd), .rd_data_i(rd_data));

    wire [8:0]  host_pixels;
    wire        configured;
    wire [7:0]  rd_gpio;
    mcp23017_model u_gpio (
        .clk(clk), .rst(rst), .sel(dev == 2'd0), .wr(wr), .first(first),
        .wr_data(wr_data), .rd(rd), .rd_data(rd_gpio),
        .pixels(host_pixels), .configured(configured));

    wire [35:0] wipers [0:2];
    wire [7:0]  rd_pot [0:2];
    wire [2:0]  pot_written;
    genvar p;
    generate
        for (p = 0; p < 3; p = p + 1) begin : pot
            mcp4461_model u_pot (
                .clk(clk), .rst(rst), .sel(dev == p + 1), .start(start),
                .wr(wr), .first(first), .wr_data(wr_data), .rd(rd),
                .rd_data(rd_pot[p]), .wipers(wipers[p]),
                .written(pot_written[p]));
        end
    endgenerate

    always @(*) begin
        case (dev)
            2'd0: rd_data = rd_gpio;
            2'd1: rd_data = rd_pot[0];
            2'd2: rd_data = rd_pot[1];
            default: rd_data = rd_pot[2];
        endcase
    end

    // 0x2C holds W1-W4, 0x2D W5-W8, 0x2E W9, BC, BM, BF - so the three
    // pots' wipers, stacked, are the twelve codes in channel order.
    wire [107:0] host_codes = {wipers[2], wipers[1], wipers[0]};

    // --- standalone demo on BTN1 --------------------------------------
    reg [2:0]  btn1_sync = 3'b000;
    reg [16:0] btn1_cnt;
    reg        btn1_level, btn1_prev;
    reg        demo;
    reg [4:0]  step;
    always @(posedge clk) begin
        btn1_sync <= {btn1_sync[1:0], btn1};
        if (rst) begin
            btn1_cnt <= 17'd0; btn1_level <= 1'b0; btn1_prev <= 1'b0;
            demo <= 1'b0; step <= 5'd0;
        end else begin
            // Debounce: the level changes only after it has held.
            if (btn1_sync[2] == btn1_level) btn1_cnt <= 17'd0;
            else if (btn1_cnt == DEBOUNCE) begin
                btn1_level <= btn1_sync[2]; btn1_cnt <= 17'd0;
            end else btn1_cnt <= btn1_cnt + 17'd1;
            btn1_prev <= btn1_level;

            if (btn1_level && !btn1_prev) begin
                step <= demo ? ((step == 5'd19) ? 5'd0 : step + 5'd1) : 5'd0;
                demo <= 1'b1;
            end else if (wr) begin
                demo <= 1'b0;                  // the host takes over
            end
        end
    end

    wire [8:0]   pixels = demo ? demo_pixels(step) : host_pixels;
    wire [107:0] codes  = demo ? demo_codes(step)  : host_codes;

    // --- the board ------------------------------------------------------
    wire [8:0] ki_closed, k_closed;
    wire       k10_closed, settled;
    wire signed [12:0] z;
    relay_board_model #(
        .CLK_PER_US(CLK_PER_US),
        .KI_ON_US(KI_ON_US), .KI_OFF_US(KI_OFF_US),
        .K_ON_US(K_ON_US), .K_OFF_US(K_OFF_US),
        .K10_ON_US(K10_ON_US), .K10_OFF_US(K10_OFF_US),
        .POT_ERRORS(POT_ERRORS))
    u_board (
        .clk(clk), .rst(rst), .pixels(pixels), .codes(codes),
        .ki_closed(ki_closed), .k_closed(k_closed), .k10_closed(k10_closed),
        .z(z), .settled(settled));

    assign match_n = ~k10_closed;

    // --- lamps ------------------------------------------------------------
    // The RGB LED is active-low and very bright; run it at 1/8 duty.
    reg [7:0] pwm;
    always @(posedge clk) pwm <= pwm + 8'd1;
    wire glow = (pwm[7:5] == 3'd0);
    assign led0_g = ~(glow & k10_closed);
    assign led0_r = ~(glow & ~k10_closed);
    assign led0_b = 1'b1;

    // LED0: stretch each START to 100 ms so traffic is visible.
    reg [21:0] act;
    always @(posedge clk)
        if (rst) act <= 22'd0;
        else if (start) act <= 22'd1_200_000;
        else if (act != 22'd0) act <= act - 22'd1;
    assign led0 = (act != 22'd0);

    reg [22:0] blink;
    always @(posedge clk) blink <= blink + 23'd1;
    assign led1 = demo ? blink[22] : configured;

    // --- status lines over the USB-UART ------------------------------------
    // A frame line whenever the board settles on a new frame or verdict,
    // a program line when the codes change.
    reg [8:0]   last_pix;
    reg         last_match, reported;
    reg [107:0] last_codes;
    wire trig_frame = settled && (!reported || pixels != last_pix
                                  || k10_closed != last_match);
    wire trig_codes = (codes != last_codes) && (stop || demo);
    always @(posedge clk) begin
        if (rst) begin
            last_pix <= 9'd0; last_match <= 1'b0; reported <= 1'b0;
            last_codes <= {12{9'd128}};
        end else begin
            if (trig_frame) begin
                last_pix <= pixels; last_match <= k10_closed; reported <= 1'b1;
            end
            if (trig_codes) last_codes <= codes;
        end
    end

    status_reporter #(.CLK_FREQ_HZ(CLK_FREQ_HZ)) u_report (
        .clk(clk), .rst(rst),
        .trig_frame(trig_frame), .pixels(pixels), .z(z), .match(k10_closed),
        .trig_codes(trig_codes), .codes(codes), .tx(uart_rxd_out));
endmodule

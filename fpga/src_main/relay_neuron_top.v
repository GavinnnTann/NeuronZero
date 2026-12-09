// -------------------------------------------------------------------
// relay_neuron_top.v - CMOD A7-35T top level for the relay neural accelerator
//
// The whole machine the GUI animates, in real logic:
//
//   uart_txd_in -> uart_rx -> frame FSM -> relay_neuron -> uart_tx -> uart_rxd_out
//                                              |
//                                              +-> LEDs / RGB verdict
//
// Host protocol (see fpga_link.py, which speaks the other end):
//   in  : 0xAA, pixel[7:0], {7'b0, pixel[8]}
//   out : 0x55, {7'b0, is_zero}, acc[7:0], acc[15:8], acc[23:16], checksum
//
// Buttons (CMOD A7 buttons are active-high):
//   btn0 : reset
//   btn1 : local self-test - classify the ideal ring without a PC attached,
//          so the board can be brought up before any serial debugging.
// -------------------------------------------------------------------
module relay_neuron_top #(
    parameter integer CLK_FREQ_HZ = 12000000,
    parameter integer BAUD_RATE   = 115200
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

    localparam integer ACC_W = 21;

    localparam [7:0] SYNC_HOST   = 8'hAA;
    localparam [7:0] SYNC_DEVICE = 8'h55;

    // The ideal 3x3 "0": every border pixel lit, hollow centre.
    localparam [8:0] PRESET_RING = 9'b111101111;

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

    relay_neuron core_inst (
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

    wire [23:0] acc_ext = {{(24 - ACC_W){acc[ACC_W-1]}}, acc};
    wire [7:0]  chk     = {7'b0, is_zero} ^ acc_ext[7:0]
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
                    reply_sh <= {SYNC_DEVICE, {7'b0, is_zero},
                                 acc_ext[7:0], acc_ext[15:8], acc_ext[23:16],
                                 chk};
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
                        reply_sh <= {reply_sh[39:0], 8'h00};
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

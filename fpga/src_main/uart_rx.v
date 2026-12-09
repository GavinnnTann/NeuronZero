// -------------------------------------------------------------------
// uart_rx.v - 8N1 UART receiver
//
// Oversamples nothing clever: it finds the falling edge of the start bit,
// waits half a bit time to land in the middle of it, then samples every
// BAUD_DIV cycles. `valid` pulses for one cycle when a byte with a good
// stop bit has been assembled.
// -------------------------------------------------------------------
module uart_rx #(
    parameter integer CLK_FREQ_HZ = 12000000,
    parameter integer BAUD_RATE   = 115200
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
            sync  <= {sync[0], rx};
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
                        shreg    <= {rx_sync, shreg[7:1]};   // LSB first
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

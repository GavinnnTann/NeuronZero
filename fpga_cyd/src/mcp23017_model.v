// -------------------------------------------------------------------
// mcp23017_model.v - the relay board's pixel expander, register for register
// -------------------------------------------------------------------
// Behaves as an MCP23017 in its power-on configuration (IOCON.BANK = 0):
//
//   * the first byte of a write sets the register pointer, and each data
//     byte after it writes that register and advances the pointer, wrapping
//     after 0x15 - unless IOCON.SEQOP is set, which freezes it;
//   * reads return the register at the pointer and advance the same way;
//   * GPIOA/GPIOB writes land in OLATA/OLATB, as on the chip;
//   * every pin powers up as an input (IODIR = 0xFF), so nothing reaches
//     the sink drivers until the host makes the pixel pins outputs.
//
// Pixels P0-P7 are GPA0-GPA7 and P8 is GPB0, as wired on the relay board.
// An input pin reads, and drives, 0: on the board the TBD62083 inputs hold
// an undriven pixel low.
// -------------------------------------------------------------------
module mcp23017_model (
    input  wire       clk,
    input  wire       rst,
    input  wire       sel,        // this device is addressed
    input  wire       wr,
    input  wire       first,
    input  wire [7:0] wr_data,
    input  wire       rd,
    output wire [7:0] rd_data,
    output wire [8:0] pixels,     // P8..P0, 1 = lit
    output wire       configured  // the pixel pins have been made outputs
);
    localparam IODIRA = 5'h00, IODIRB = 5'h01, IOCON = 5'h0A,
               IOCON2 = 5'h0B, GPIOA = 5'h12, GPIOB = 5'h13,
               OLATA = 5'h14, OLATB = 5'h15;

    reg [7:0] regs [0:21];
    reg [4:0] ptr;
    integer i;

    wire seqop = regs[IOCON][5];

    function [4:0] next(input [4:0] p);
        next = seqop ? p : (p == 5'h15 ? 5'h00 : p + 5'd1);
    endfunction

    // Reading GPIO returns the pin: the latch where the pin is an output,
    // 0 where it is an input.
    assign rd_data = (ptr == GPIOA) ? (regs[OLATA] & ~regs[IODIRA]) :
                     (ptr == GPIOB) ? (regs[OLATB] & ~regs[IODIRB]) :
                     (ptr > 5'h15)  ? 8'h00 : regs[ptr];

    assign pixels = {regs[OLATB][0] & ~regs[IODIRB][0],
                     regs[OLATA] & ~regs[IODIRA]};
    assign configured = (regs[IODIRA] == 8'h00) & ~regs[IODIRB][0];

    always @(posedge clk) begin
        if (rst) begin
            for (i = 0; i < 22; i = i + 1) regs[i] <= 8'h00;
            regs[IODIRA] <= 8'hFF;
            regs[IODIRB] <= 8'hFF;
            ptr <= 5'd0;
        end else if (sel && wr) begin
            if (first) begin
                ptr <= (wr_data[4:0] > 5'h15) ? 5'h00 : wr_data[4:0];
            end else begin
                case (ptr)
                    GPIOA:           regs[OLATA] <= wr_data;
                    GPIOB:           regs[OLATB] <= wr_data;
                    IOCON, IOCON2: begin          // one register, two addresses
                        regs[IOCON]  <= wr_data;
                        regs[IOCON2] <= wr_data;
                    end
                    5'h0E, 5'h0F, 5'h10, 5'h11: ; // INTF/INTCAP: read-only
                    default:         regs[ptr] <= wr_data;
                endcase
                ptr <= next(ptr);
            end
        end else if (sel && rd) begin
            ptr <= next(ptr);
        end
    end
endmodule

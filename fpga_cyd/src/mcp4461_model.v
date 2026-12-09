// -------------------------------------------------------------------
// mcp4461_model.v - one quad 8-bit digipot, as the host sees it over I2C
// -------------------------------------------------------------------
// Each command byte is  AD3 AD2 AD1 AD0 C1 C0 D9 D8 :
//
//   C = 00  write: the next byte is D7..D0, and {D8, D7..D0} goes to AD
//   C = 01  increment the volatile wiper at AD by one step (max 256)
//   C = 10  decrement it (min 0)
//   C = 11  read: AD becomes the read pointer; a read transaction then
//           returns two bytes, {7'b0, D8} and D7..D0
//
// Commands can follow one another in one write transaction. Registers
// modelled: volatile wipers 00h, 01h, 06h, 07h (channels 0-3), their
// non-volatile copies 02h, 03h, 08h, 09h, which load into the volatile
// wipers at power-up and default to mid-scale (128), and TCON0/TCON1
// (04h, 0Ah), which read back what was written and do nothing else.
// STATUS (05h) reads 0. The FPGA has no EEPROM, so "non-volatile" means
// until the FPGA is reset.
//
// The wiper codes out are what matter: the relay board's summing node sees
// the wiper at VCC * code / 256, so 128 is zero.
// -------------------------------------------------------------------
module mcp4461_model (
    input  wire       clk,
    input  wire       rst,
    input  wire       sel,
    input  wire       start,      // any START: a new command sequence
    input  wire       wr,
    input  wire       first,
    input  wire [7:0] wr_data,
    input  wire       rd,
    output wire [7:0] rd_data,
    output wire [35:0] wipers,    // {ch3, ch2, ch1, ch0}, 9 bits each
    output reg        written     // pulse: a wiper or copy changed
);
    reg [8:0] vol [0:3];
    reg [8:0] nv  [0:3];
    reg [8:0] tcon [0:1];
    reg [3:0] cmd_addr;           // register a pending write targets
    reg       cmd_d8;
    reg       expect_data;        // the last command was a write
    reg [3:0] rd_ptr;
    reg       rd_low;             // next read byte is the low one
    integer i;

    assign wipers = {vol[3], vol[2], vol[1], vol[0]};

    // Register address -> channel, for the four wiper pairs.
    function [2:0] vol_ch(input [3:0] a);   // {valid, ch}
        case (a)
            4'h0: vol_ch = 3'b100; 4'h1: vol_ch = 3'b101;
            4'h6: vol_ch = 3'b110; 4'h7: vol_ch = 3'b111;
            default: vol_ch = 3'b000;
        endcase
    endfunction
    function [2:0] nv_ch(input [3:0] a);
        case (a)
            4'h2: nv_ch = 3'b100; 4'h3: nv_ch = 3'b101;
            4'h8: nv_ch = 3'b110; 4'h9: nv_ch = 3'b111;
            default: nv_ch = 3'b000;
        endcase
    endfunction

    wire [3:0] addr = wr_data[7:4];
    wire [1:0] cmd  = wr_data[3:2];

    // Each address decoded once: {valid, channel}.
    wire [2:0] rd_v  = vol_ch(rd_ptr),   rd_n  = nv_ch(rd_ptr);
    wire [2:0] cmd_v = vol_ch(cmd_addr), cmd_n = nv_ch(cmd_addr);
    wire [2:0] new_v = vol_ch(addr);
    wire [8:0] data9 = ({cmd_d8, wr_data} > 9'd256) ? 9'd256 : {cmd_d8, wr_data};

    reg [8:0] rd_word;
    always @(*) begin
        if (rd_v[2])             rd_word = vol[rd_v[1:0]];
        else if (rd_n[2])        rd_word = nv[rd_n[1:0]];
        else if (rd_ptr == 4'h4) rd_word = tcon[0];
        else if (rd_ptr == 4'hA) rd_word = tcon[1];
        else                     rd_word = 9'd0;
    end
    assign rd_data = rd_low ? rd_word[7:0] : {7'd0, rd_word[8]};

    always @(posedge clk) begin
        written <= 1'b0;
        if (rst) begin
            for (i = 0; i < 4; i = i + 1) begin
                nv[i]  <= 9'd128;
                vol[i] <= 9'd128;
            end
            tcon[0] <= 9'h1FF; tcon[1] <= 9'h1FF;
            cmd_addr <= 4'd0; cmd_d8 <= 1'b0; expect_data <= 1'b0;
            rd_ptr <= 4'd0; rd_low <= 1'b0;
        end else begin
            if (start) begin
                expect_data <= 1'b0;
                rd_low <= 1'b0;
            end
            if (sel && wr) begin
                if (expect_data && !first) begin
                    // Data byte of a write command.
                    expect_data <= 1'b0;
                    written <= 1'b1;
                    if (cmd_v[2])      vol[cmd_v[1:0]] <= data9;
                    else if (cmd_n[2]) nv[cmd_n[1:0]]  <= data9;
                    else if (cmd_addr == 4'h4) tcon[0] <= {cmd_d8, wr_data};
                    else if (cmd_addr == 4'hA) tcon[1] <= {cmd_d8, wr_data};
                end else begin
                    // A command byte.
                    case (cmd)
                    2'b00: begin
                        cmd_addr <= addr; cmd_d8 <= wr_data[0];
                        expect_data <= 1'b1;
                    end
                    2'b01: if (new_v[2] && vol[new_v[1:0]] < 9'd256) begin
                        vol[new_v[1:0]] <= vol[new_v[1:0]] + 9'd1;
                        written <= 1'b1;
                    end
                    2'b10: if (new_v[2] && vol[new_v[1:0]] > 9'd0) begin
                        vol[new_v[1:0]] <= vol[new_v[1:0]] - 9'd1;
                        written <= 1'b1;
                    end
                    2'b11: begin
                        rd_ptr <= addr;
                        rd_low <= 1'b0;
                    end
                    endcase
                end
            end else if (sel && rd) begin
                rd_low <= ~rd_low;
            end
        end
    end
endmodule

// -------------------------------------------------------------------
// nz_core.v - the NeuronZero chip's core: ten neurons behind I2C
// -------------------------------------------------------------------
// Ten nz_neuron cells (the Phase 3/4 hard macro) share one 3x3 frame, so
// ten programs - one detector per digit, say - answer in the same clock.
// A host loads the programs and reads the answers over I2C, through the
// same byte-level target the FPGA's relay-board emulator uses
// (i2c_target.v, copied unchanged from fpga_cyd/src).
//
// I2C target 0x30. The first byte of a write sets the register pointer;
// each further byte is written there, and each byte read comes from there,
// and the pointer then advances.
//
//   0x00-0x4F  neuron n = ptr[6:3] (0-9), program byte ptr[2:0] (0-5):
//              {a1,a0} {a3,a2} {a5,a4} {a7,a6} {0,a8} k, read and write
//   0x50       FRAME_LO   pixel[7:0]               read/write
//   0x51       FRAME_HI   bit 0 = pixel[8]         read/write
//   0x52       CTRL       bit 0: 1 = the frame comes from FRAME_LO/HI,
//                         0 = from the pixel pins (reset)   read/write
//   0x58       FIRE_LO    fire[7:0]                read
//   0x59       FIRE_HI    fire[9:8]                read
//   0x60+2n    NODE_LO n  node[7:0] of neuron n    read
//   0x61+2n    NODE_HI n  node[8], sign-extended   read
//   0x7F       ID         0x4E ("N")               read
//
// The pixel pins and reset are asynchronous to clk, so each passes two
// flip-flops first. A frame on the pins reaches fire_o three clock edges
// later: two to synchronise, one into the neuron.
// -------------------------------------------------------------------
module nz_core #(
    parameter integer   N        = 10,
    parameter [6:0]     I2C_ADDR = 7'h30
) (
    input  wire         clk,
    input  wire         rstn_i,       // asynchronous, active low
    input  wire         scl_i,
    input  wire         sda_i,
    output wire         sda_oe_o,     // 1: pull SDA low
    input  wire [8:0]   pixel_i,      // frame from the pins
    output wire [N-1:0] fire_o
);
    localparam [6:0] FRAME_LO = 7'h50, FRAME_HI = 7'h51, CTRL = 7'h52,
                     FIRE_LO  = 7'h58, FIRE_HI  = 7'h59, NODE0 = 7'h60,
                     ID       = 7'h7F;
    localparam [7:0] ID_VALUE = 8'h4E;

    // --- reset: asserted at once, released on the clock --------------
    reg [1:0] rst_sync;
    always @(posedge clk or negedge rstn_i)
        if (!rstn_i) rst_sync <= 2'b00;
        else         rst_sync <= {rst_sync[0], 1'b1};
    wire rstn = rst_sync[1];

    // --- the pixel pins, synchronised --------------------------------
    reg [8:0] pix_s0, pix_s1;
    always @(posedge clk or negedge rstn) begin
        if (!rstn) begin pix_s0 <= 9'd0; pix_s1 <= 9'd0; end
        else       begin pix_s0 <= pixel_i; pix_s1 <= pix_s0; end
    end

    // --- I2C ---------------------------------------------------------
    wire       wr, first, rd;
    wire [7:0] wr_data;
    wire [7:0] rd_data;
    i2c_target #(.ADDR0(I2C_ADDR), .ADDR1(I2C_ADDR), .ADDR2(I2C_ADDR), .ADDR3(I2C_ADDR)) u_i2c (
        .clk(clk), .rst(~rstn), .scl_i(scl_i), .sda_i(sda_i), .sda_oe_o(sda_oe_o),
        .start_o(), .stop_o(), .dev_o(), .wr_o(wr), .first_o(first),
        .wr_data_o(wr_data), .rd_o(rd), .rd_data_i(rd_data)
    );

    reg [6:0] ptr;
    reg [8:0] frame_reg;
    reg       frame_src;                  // 1: frame_reg, 0: the pins
    wire      wr_data_byte = wr & ~first;
    always @(posedge clk or negedge rstn) begin
        if (!rstn) begin
            ptr <= 7'd0; frame_reg <= 9'd0; frame_src <= 1'b0;
        end else begin
            if (wr && first)
                ptr <= wr_data[6:0];
            else if (wr_data_byte || rd)
                ptr <= ptr + 7'd1;
            if (wr_data_byte) begin
                if (ptr == FRAME_LO) frame_reg[7:0] <= wr_data;
                if (ptr == FRAME_HI) frame_reg[8]   <= wr_data[0];
                if (ptr == CTRL)     frame_src      <= wr_data[0];
            end
        end
    end

    // --- the neurons ---------------------------------------------------
    wire [8:0]   frame = frame_src ? frame_reg : pix_s1;
    wire [7:0]   n_rdata [0:N-1];
    wire [8:0]   n_node  [0:N-1];
    genvar n;
    generate
        for (n = 0; n < N; n = n + 1) begin : g_neuron
            nz_neuron u_neuron (
                .clk_i  (clk),
                .rstn_i (rstn),
                .we_i   (wr_data_byte && ptr[6:3] == n && ptr[2:0] <= 3'd5),
                .addr_i (ptr[2:0]),
                .data_i (wr_data),
                .rdata_o(n_rdata[n]),
                .pixel_i(frame),
                .node_o (n_node[n]),
                .fire_o (fire_o[n])
            );
        end
    endgenerate

    // --- what a read returns at the pointer ----------------------------
    wire [3:0] sel   = ptr[6:3];
    wire [3:0] node_n = (ptr - NODE0) >> 1;
    reg  [7:0] rd_mux;
    always @(*) begin
        rd_mux = 8'h00;
        if (ptr < 7'h50) begin
            if (sel < N) rd_mux = n_rdata[sel];
        end else if (ptr == FRAME_LO) rd_mux = frame_reg[7:0];
        else if (ptr == FRAME_HI)     rd_mux = {7'd0, frame_reg[8]};
        else if (ptr == CTRL)         rd_mux = {7'd0, frame_src};
        else if (ptr == FIRE_LO)      rd_mux = fire_o[7:0];
        else if (ptr == FIRE_HI)      rd_mux = {{(16-N){1'b0}}, fire_o[N-1:8]};
        else if (ptr >= NODE0 && ptr < NODE0 + 2 * N)
            rd_mux = ptr[0] ? {8{n_node[node_n][8]}} : n_node[node_n][7:0];
        else if (ptr == ID)           rd_mux = ID_VALUE;
    end
    assign rd_data = rd_mux;
endmodule

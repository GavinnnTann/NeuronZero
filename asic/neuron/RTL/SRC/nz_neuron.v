// -------------------------------------------------------------------
// nz_neuron.v - one reprogrammable NeuronZero neuron, the ASIC's cell
// -------------------------------------------------------------------
// The neuron every substrate shares, w . x + b > 0, in the smallest form
// that still runs every shipped program exactly (asic/weight_study.py):
//
//   node = a . x + k          fires when node >= 0
//
// with nine 4-bit signed weights a (-8..+7) and an 8-bit signed bias k
// (-128..+127). Any node such a program can make, -200..+190, fits the
// 9-bit accumulator, so the sign bit is the verdict and no comparator is
// needed - just as the sigmoid is not needed on the FPGA.
//
// The program sits in six byte registers behind a small write port, so the
// chip top can address any neuron from I2C and the cell can be replicated
// without changing it:
//
//   addr 0  {a1, a0}     addr 3  {a7, a6}
//   addr 1  {a3, a2}     addr 4  {4'b0, a8}
//   addr 2  {a5, a4}     addr 5  k
//
// a_i weighs pixel_i[i]; pixel_i[0] is the top-left of the 3x3 frame.
// rdata_o reads back the byte at addr_i, combinationally.
//
// The node and the verdict are registered every clock: present a frame on
// pixel_i, and one clock edge later node_o and fire_o hold its answer.
// Reset clears the weights and sets k = -1, so a blank neuron never fires.
// -------------------------------------------------------------------
module nz_neuron (
    input  wire        clk_i,
    input  wire        rstn_i,     // asynchronous, active low
    // program write port
    input  wire        we_i,       // write data_i to addr_i on this edge
    input  wire [2:0]  addr_i,
    input  wire [7:0]  data_i,
    output reg  [7:0]  rdata_o,
    // inference
    input  wire [8:0]  pixel_i,
    output reg  [8:0]  node_o,     // a . x + k, two's complement
    output reg         fire_o      // node_o >= 0
);
    localparam integer N   = 9;
    localparam integer WB  = 4;
    localparam integer ACC = 9;

    reg  [WB-1:0] w [0:N-1];
    reg  [7:0]    bias;

    // ---- program registers ------------------------------------------
    integer i;
    always @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            for (i = 0; i < N; i = i + 1)
                w[i] <= {WB{1'b0}};
            bias <= 8'hFF;                       // k = -1
        end else if (we_i) begin
            case (addr_i)
                3'd0: begin w[0] <= data_i[3:0]; w[1] <= data_i[7:4]; end
                3'd1: begin w[2] <= data_i[3:0]; w[3] <= data_i[7:4]; end
                3'd2: begin w[4] <= data_i[3:0]; w[5] <= data_i[7:4]; end
                3'd3: begin w[6] <= data_i[3:0]; w[7] <= data_i[7:4]; end
                3'd4: begin w[8] <= data_i[3:0];                      end
                3'd5: bias <= data_i;
                default: ;
            endcase
        end
    end

    always @(*) begin
        case (addr_i)
            3'd0:    rdata_o = {w[1], w[0]};
            3'd1:    rdata_o = {w[3], w[2]};
            3'd2:    rdata_o = {w[5], w[4]};
            3'd3:    rdata_o = {w[7], w[6]};
            3'd4:    rdata_o = {4'b0, w[8]};
            3'd5:    rdata_o = bias;
            default: rdata_o = 8'h00;
        endcase
    end

    // ---- the neuron: gated weights into an adder tree ---------------
    // Each input relay of the board becomes an AND: a lit pixel passes
    // its weight, a dark one passes zero.
    reg signed [ACC-1:0] node_next;
    integer j;
    always @(*) begin
        node_next = {{(ACC-8){bias[7]}}, bias};
        for (j = 0; j < N; j = j + 1)
            if (pixel_i[j])
                node_next = node_next + {{(ACC-WB){w[j][WB-1]}}, w[j]};
    end

    always @(posedge clk_i or negedge rstn_i) begin
        if (!rstn_i) begin
            node_o <= {ACC{1'b1}};                // -1, matching k
            fire_o <= 1'b0;
        end else begin
            node_o <= node_next;
            fire_o <= ~node_next[ACC-1];
        end
    end
endmodule

// ---------------------------------------------------------------
// relay_neuron.v - auto-generated from the trained PyTorch neuron
// Q4.12 weights,
// 21-bit signed accumulator.
//
//   pixel[i] -> weight constant -> adder tree -> comparator -> is_zero
//
// The sigmoid is NOT implemented: it is monotonic, so
//     sigmoid(acc) > 0.5   <=>   acc > 0
// i.e. the activation is just the sign of the accumulator.
// ---------------------------------------------------------------
module relay_neuron (
    input  wire                    clk,
    input  wire                    rst_n,
    input  wire                    start,   // strobe: latch a new 3x3 frame
    input  wire [8:0]              pixel,   // pixel[0]=top-left .. [8]=bottom-right
    output reg                     is_zero, // 1 = classified as digit "0"
    output reg  signed [20:0] acc,     // weighted sum + bias
    output reg                     done     // 1-cycle pulse: acc/is_zero valid
);
    localparam integer W    = 17;
    localparam integer ACC  = 21;
    localparam integer FRAC = 12;

    // ---- learned constants (one per relay) ----------------------
    localparam signed [W-1:0] W0 = 17'sd10084;   // K1 / P0  ~ +2.4619
    localparam signed [W-1:0] W1 = 17'sd10079;   // K2 / P1  ~ +2.4607
    localparam signed [W-1:0] W2 = 17'sd10084;   // K3 / P2  ~ +2.4619
    localparam signed [W-1:0] W3 = 17'sd10009;   // K4 / P3  ~ +2.4436
    localparam signed [W-1:0] W4 = -17'sd22504;   // K5 / P4  ~ -5.4941
    localparam signed [W-1:0] W5 = 17'sd10009;   // K6 / P5  ~ +2.4436
    localparam signed [W-1:0] W6 = 17'sd10084;   // K7 / P6  ~ +2.4619
    localparam signed [W-1:0] W7 = 17'sd10079;   // K8 / P7  ~ +2.4607
    localparam signed [W-1:0] W8 = 17'sd10084;   // K9 / P8  ~ +2.4619
    localparam signed [ACC-1:0] BIAS = -21'sd63347;

    // ---- combinational adder tree -------------------------------
    wire signed [ACC-1:0] sum_next = BIAS
                       + (pixel[0] ? {{(ACC-W){W0[W-1]}}, W0} : {ACC{1'b0}})
                       + (pixel[1] ? {{(ACC-W){W1[W-1]}}, W1} : {ACC{1'b0}})
                       + (pixel[2] ? {{(ACC-W){W2[W-1]}}, W2} : {ACC{1'b0}})
                       + (pixel[3] ? {{(ACC-W){W3[W-1]}}, W3} : {ACC{1'b0}})
                       + (pixel[4] ? {{(ACC-W){W4[W-1]}}, W4} : {ACC{1'b0}})
                       + (pixel[5] ? {{(ACC-W){W5[W-1]}}, W5} : {ACC{1'b0}})
                       + (pixel[6] ? {{(ACC-W){W6[W-1]}}, W6} : {ACC{1'b0}})
                       + (pixel[7] ? {{(ACC-W){W7[W-1]}}, W7} : {ACC{1'b0}})
                       + (pixel[8] ? {{(ACC-W){W8[W-1]}}, W8} : {ACC{1'b0}});

    // ---- registered comparator (the "threshold relay") ----------
    // Synchronous reset, matching the house style of the surrounding
    // VivadoForge projects (see uart_tx.v / uart_rx.v).
    always @(posedge clk) begin
        if (!rst_n) begin
            acc     <= {ACC{1'b0}};
            is_zero <= 1'b0;
            done    <= 1'b0;
        end else begin
            done <= 1'b0;
            if (start) begin
                acc     <= sum_next;
                is_zero <= (sum_next > 0);
                done    <= 1'b1;
            end
        end
    end
endmodule

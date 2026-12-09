`timescale 1ns/1ps
// Exhaustive self-checking testbench for relay_neuron.
//   iverilog -g2005 -o tb.vvp tb_relay_neuron.v relay_neuron.v && vvp tb.vvp
// Expects relay_neuron_expected.txt (one golden bit per input code) alongside.
module tb_relay_neuron;
    reg                clk   = 0;
    reg                rst_n = 0;
    reg                start = 0;
    reg  [8:0]         pixel = 9'd0;
    wire               is_zero;
    wire               done;
    wire signed [20:0] acc;

    relay_neuron dut (.clk(clk), .rst_n(rst_n), .start(start),
                     .pixel(pixel), .is_zero(is_zero), .acc(acc), .done(done));

    always #5 clk = ~clk;

    // pixel[k] is driven by bit k of the loop counter, so code `i` enumerates
    // every one of the 512 possible 3x3 frames exactly once.
    reg expected [0:511];
    integer i;
    integer errors;

    initial begin
        $readmemb("relay_neuron_expected.txt", expected);
        errors = 0;
        @(posedge clk); @(posedge clk);
        rst_n = 1;
        for (i = 0; i < 512; i = i + 1) begin
            @(negedge clk);
            pixel = i[8:0];
            start = 1;
            @(posedge clk);
            @(negedge clk);
            start = 0;
            if (is_zero !== expected[i]) begin
                errors = errors + 1;
                if (errors <= 5)
                    $display("MISMATCH code=%0d pixel=%b got=%b want=%b acc=%0d",
                             i, pixel, is_zero, expected[i], acc);
            end
        end
        // Verilog has no adjacent-string-literal concatenation, so these
        // messages must each stay on a single line.
        if (errors == 0)
            $display("PASS - relay_neuron matches the PyTorch model on all 512 input states");
        else
            $display("FAIL - %0d errors over 512 patterns", errors);
        $finish;
    end
endmodule

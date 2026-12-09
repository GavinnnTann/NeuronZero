// -------------------------------------------------------------------
// tb_nz_neuron.sv - every program, every frame, at RTL, gates and layout
// -------------------------------------------------------------------
// For each program in programs.mem (gen_vectors.py): write its six bytes
// through the write port, read them all back, then present all 512 frames
// and check node_o and fire_o one edge later against expected.mem. The
// same bench runs the RTL, Genus's netlist and Innovus's netlist, the last
// two with their SDF delays (make sim_rtl / sim_syn / sim_pnr).
//
// Ends with "TB PASS" or "TB FAIL", which the flow scripts grep for.
// -------------------------------------------------------------------
`timescale 1ns/1ps
`include "../RTL/TB/vectors.svh"

module tb_nz_neuron();

`define CLK_T (20)   // 50 MHz, as constrain.sdc

    localparam int FRAMES = 512;

    bit        clk_i, rstn_i, we_i;
    bit  [2:0] addr_i;
    bit  [7:0] data_i;
    bit  [8:0] pixel_i;
    logic [7:0] rdata_o;
    logic [8:0] node_o;
    logic       fire_o;

    nz_neuron dut0_neuron (
        .clk_i  (clk_i  ), .rstn_i (rstn_i ),
        .we_i   (we_i   ), .addr_i (addr_i ), .data_i (data_i ),
        .rdata_o(rdata_o),
        .pixel_i(pixel_i), .node_o (node_o ), .fire_o (fire_o )
    );

    logic [7:0] prog_mem [0:`N_PROG*6-1];
    logic [8:0] exp_mem  [0:`N_PROG*FRAMES-1];
    string      names    [`N_PROG];

    int errors = 0, checks = 0, fires = 0;

    initial begin
        clk_i = 0;
        forever #(`CLK_T/2.0) clk_i = ~clk_i;
    end

    task automatic fail(string what);
        errors++;
        if (errors <= 20) $display("[ERROR] %0t: %s", $time, what);
    endtask

    task automatic write_byte(input [2:0] a, input [7:0] d);
        @(negedge clk_i) begin we_i = 1; addr_i = a; data_i = d; end
        @(negedge clk_i) we_i = 0;
    endtask

    initial begin
        int fd;
        string line;
        $readmemh("../RTL/TB/programs.mem", prog_mem);
        $readmemh("../RTL/TB/expected.mem", exp_mem);
        fd = $fopen("../RTL/TB/names.txt", "r");
        for (int p = 0; p < `N_PROG; p++) begin
            void'($fgets(line, fd));
            names[p] = line.substr(0, line.len() - 2);   // drop the newline
        end
        $fclose(fd);
`ifdef DUMP_VCD
        // A waveform of one program - the ladder's "0" - for the reports.
        $dumpfile(`DUMP_VCD);
        $dumpvars(0, tb_nz_neuron);
        $dumpoff;
`endif

        // ---- reset: a blank neuron, k = -1, must not fire -----------
        rstn_i = 0; we_i = 0; pixel_i = 9'h1FF;
        #(`CLK_T*2.3) rstn_i = 1;
        @(negedge clk_i); @(negedge clk_i);
        checks++;
        if (fire_o !== 1'b0 || node_o !== 9'h1FF)
            fail($sformatf("after reset: node %h fire %b, want 1ff / 0", node_o, fire_o));

        for (int p = 0; p < `N_PROG; p++) begin
            automatic int perr = errors;
`ifdef DUMP_VCD
            if (names[p] == "ladder-zero") $dumpon;
`endif
            // ---- load and read back ---------------------------------
            for (int b = 0; b < 6; b++) write_byte(b[2:0], prog_mem[p*6 + b]);
            for (int b = 0; b < 6; b++) begin
                @(negedge clk_i) addr_i = b[2:0];
                #(`CLK_T/4.0) checks++;   // rdata_o is combinational: let the gates settle
                if (rdata_o !== prog_mem[p*6 + b])
                    fail($sformatf("%s: byte %0d reads %h, wrote %h",
                                   names[p], b, rdata_o, prog_mem[p*6 + b]));
            end
            // ---- all 512 frames, one edge each ----------------------
            for (int f = 0; f < FRAMES; f++) begin
                @(negedge clk_i) pixel_i = f[8:0];
                @(negedge clk_i);
                checks++;
                if (node_o !== exp_mem[p*FRAMES + f] || fire_o !== ~exp_mem[p*FRAMES + f][8])
                    fail($sformatf("%s frame %h: node %h fire %b, want node %h",
                                   names[p], f[8:0], node_o, fire_o,
                                   exp_mem[p*FRAMES + f]));
                fires += (fire_o === 1'b1);
            end
`ifdef DUMP_VCD
            if (names[p] == "ladder-zero") $dumpoff;
`endif
            if (errors != perr) $display("[INFO] %s: %0d errors", names[p], errors - perr);
        end

        $display("[INFO] %0d programs, %0d checks, %0d fires", `N_PROG, checks, fires);
        if (errors == 0) $display("TB PASS");
        else             $display("TB FAIL: %0d errors", errors);
        $finish();
    end

`ifdef SDF_SYN_USE
    initial $sdf_annotate("../SYN/nz_neuron_delays.sdf", tb_nz_neuron.dut0_neuron,,,"MAXIMUM");
`endif

`ifdef SDF_PNR_USE
    initial $sdf_annotate("../PNR/nz_neuron_pnr.sdf", tb_nz_neuron.dut0_neuron,,,"MAXIMUM");
`endif

endmodule

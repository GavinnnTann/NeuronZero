// -------------------------------------------------------------------
// tb_nz_chip.sv - the chip from its pins: I2C host, pixel pins, fire pins
// -------------------------------------------------------------------
// Plays the CYD: an I2C host (400 kHz, open-drain with a pull-up) loads
// ten programs - one digit detector per neuron - and the bench then
//
//   * reads the ID register, and all 80 program bytes back;
//   * presents all 512 frames on the pixel pins and checks the ten fire
//     pins on each, against chip_expected.mem;
//   * switches the frame source to the FRAME register (CTRL = 1) and, for
//     a few frames, writes the frame and reads FIRE_LO/HI and all twenty
//     NODE bytes back over I2C;
//
// for each program set in chip_programs.mem (gen_chip_vectors.py). The
// same bench runs the RTL, Genus's netlist and Innovus's netlist.
// Ends with "TB PASS" or "TB FAIL".
// -------------------------------------------------------------------
`timescale 1ns/1ps
`include "../RTL/TB/chip_vectors.svh"

module tb_nz_chip();

`define CLK_T   (20)     // 50 MHz
`define I2C_Q   (625)    // a quarter of a 400 kHz bit, ns

    localparam int N = 10, FRAMES = 512;
    localparam bit [6:0] ADDR = 7'h30;
    // Frames sent over I2C: the ideal "0", the blob, blank, and stripes.
    localparam int I2C_FRAMES [6] = '{'h1EF, 'h1FF, 'h000, 'h0AA, 'h155, 'h16D};

    bit        clk, rstn;
    bit  [8:0] pixel;
    wire [9:0] fire;
    bit        scl_drv = 1;          // the host drives SCL push-pull
    bit        sda_low = 0;          // the host pulls SDA low, or lets go
    wire       scl = scl_drv;
    tri1       sda;                  // the bus pull-up
    assign sda = sda_low ? 1'b0 : 1'bz;

    nz_chip dut0_chip (.clk(clk), .rstn(rstn), .scl(scl), .sda(sda),
                       .pixel(pixel), .fire(fire));

    logic [7:0] prog_mem [0:`N_SETS*80-1];
    logic [8:0] exp_mem  [0:`N_SETS*FRAMES*N-1];
    int errors = 0, checks = 0;

    initial forever #(`CLK_T/2.0) clk = ~clk;

    task automatic fail(string what);
        errors++;
        if (errors <= 25) $display("[ERROR] %0t: %s", $time, what);
    endtask

    // --- the I2C host ------------------------------------------------
    task automatic i2c_start();
        sda_low = 0; scl_drv = 1; #(`I2C_Q);
        sda_low = 1; #(`I2C_Q);          // SDA falls while SCL is high
        scl_drv = 0; #(`I2C_Q);
    endtask
    task automatic i2c_stop();
        sda_low = 1; #(`I2C_Q);
        scl_drv = 1; #(`I2C_Q);
        sda_low = 0; #(2*`I2C_Q);        // SDA rises while SCL is high
    endtask
    task automatic i2c_bit_out(bit b);
        sda_low = ~b; #(`I2C_Q);
        scl_drv = 1;  #(2*`I2C_Q);
        scl_drv = 0;  #(`I2C_Q);
    endtask
    task automatic i2c_bit_in(output bit b);
        sda_low = 0;  #(`I2C_Q);
        scl_drv = 1;  #(`I2C_Q);
        b = sda;      #(`I2C_Q);
        scl_drv = 0;  #(`I2C_Q);
    endtask
    task automatic i2c_write_byte(input [7:0] v, input string what);
        bit ack;
        for (int i = 7; i >= 0; i--) i2c_bit_out(v[i]);
        i2c_bit_in(ack);
        checks++;
        if (ack !== 1'b0) fail($sformatf("no ACK for %s (%h)", what, v));
    endtask
    task automatic i2c_read_byte(input bit last, output [7:0] v);
        bit b;
        for (int i = 7; i >= 0; i--) begin i2c_bit_in(b); v[i] = b; end
        i2c_bit_out(last);               // NACK the last byte
    endtask
    // write bytes[] from register reg_addr on
    task automatic i2c_write(input [7:0] reg_addr, input logic [7:0] bytes[$]);
        i2c_start();
        i2c_write_byte({ADDR, 1'b0}, "address+W");
        i2c_write_byte(reg_addr, "register");
        foreach (bytes[i]) i2c_write_byte(bytes[i], $sformatf("data %0d", i));
        i2c_stop();
    endtask
    // read n bytes from register reg_addr on
    task automatic i2c_read(input [7:0] reg_addr, input int n, output logic [7:0] bytes[$]);
        logic [7:0] v;
        i2c_start();
        i2c_write_byte({ADDR, 1'b0}, "address+W");
        i2c_write_byte(reg_addr, "register");
        i2c_start();                     // repeated START
        i2c_write_byte({ADDR, 1'b1}, "address+R");
        bytes = {};
        for (int i = 0; i < n; i++) begin
            i2c_read_byte(i == n - 1, v);
            bytes.push_back(v);
        end
        i2c_stop();
    endtask

    function automatic logic [9:0] want_fire(int s, int f);
        for (int n = 0; n < N; n++) want_fire[n] = ~exp_mem[(s*FRAMES + f)*N + n][8];
    endfunction

    initial begin
        logic [7:0] got[$], prog[$];
        $readmemh("../RTL/TB/chip_programs.mem", prog_mem);
        $readmemh("../RTL/TB/chip_expected.mem", exp_mem);

`ifdef DUMP_VCD
        // The chip's pins, for asic/plot_chip_wave.py, in three windows of
        // the pixel-digit set: the ID read, the frames round the ideal "0" on the
        // pixel pins, and that frame through FRAME with FIRE read back.
        $dumpfile(`DUMP_VCD);
        $dumpvars(1, tb_nz_chip);
`endif
        rstn = 0; pixel = 0;
        #(`CLK_T*5.3) rstn = 1;
        #(`CLK_T*10);

        // ---- ID ---------------------------------------------------------
        i2c_read(8'h7F, 1, got);
        checks++;
        if (got[0] !== 8'h4E) fail($sformatf("ID reads %h, want 4e", got[0]));
`ifdef DUMP_VCD
        #(`CLK_T*10) $dumpoff;
`endif

        for (int s = 0; s < `N_SETS; s++) begin
            automatic int serr = errors;
            $display("[INFO] set %0d: %s", s, s == 0 ? `SET0_NAME : `SET1_NAME);
            // ---- load all ten programs in one write, and read them back
            prog = {};
            for (int b = 0; b < 80; b++) prog.push_back(prog_mem[s*80 + b]);
            i2c_write(8'h00, prog);
            i2c_read(8'h00, 80, got);
            for (int b = 0; b < 80; b++) begin
                checks++;
                if (got[b] !== prog[b])
                    fail($sformatf("program byte %02h reads %h, wrote %h", b, got[b], prog[b]));
            end

            // ---- all 512 frames on the pixel pins -------------------------
            for (int f = 0; f < FRAMES; f++) begin
`ifdef DUMP_VCD
                if (s == 1 && f == 'h1EB) $dumpon;
                if (s == 1 && f == 'h1F4) $dumpoff;
`endif
                @(negedge clk) pixel = f[8:0];
                repeat (4) @(negedge clk);   // 2 to synchronise, 1 into the neuron
                checks++;
                if (fire !== want_fire(s, f))
                    fail($sformatf("frame %03h on the pins: fire %b, want %b",
                                   f, fire, want_fire(s, f)));
            end

            // ---- a few frames through the FRAME register, read over I2C --
            i2c_write(8'h52, {8'h01});
            foreach (I2C_FRAMES[k]) begin
                int f;
                f = I2C_FRAMES[k];
                pixel = ~f[8:0];                 // the pins must not matter now
`ifdef DUMP_VCD
                if (s == 1 && k == 0) $dumpon;
`endif
                i2c_write(8'h50, {f[7:0], {7'd0, f[8]}});
                i2c_read(8'h58, 2, got);
`ifdef DUMP_VCD
                if (s == 1 && k == 0) $dumpoff;
`endif
                checks++;
                if ({got[1][1:0], got[0]} !== want_fire(s, f))
                    fail($sformatf("frame %03h over I2C: FIRE %b, want %b",
                                   f, {got[1][1:0], got[0]}, want_fire(s, f)));
                i2c_read(8'h60, 2 * N, got);
                for (int n = 0; n < N; n++) begin
                    logic [8:0] w;
                    w = exp_mem[(s*FRAMES + f)*N + n];
                    checks++;
                    if (got[2*n] !== w[7:0] || got[2*n+1] !== {8{w[8]}})
                        fail($sformatf("frame %03h neuron %0d: NODE %h %h, want %h",
                                       f, n, got[2*n+1], got[2*n], w));
                end
            end
            i2c_write(8'h52, {8'h00});
            $display("[INFO] set %0d: %0d errors", s, errors - serr);
        end

        $display("[INFO] %0d checks", checks);
        if (errors == 0) $display("TB PASS");
        else             $display("TB FAIL: %0d errors", errors);
        $finish();
    end

`ifdef SDF_SYN_USE
    initial $sdf_annotate("../SYN/nz_chip_delays.sdf", tb_nz_chip.dut0_chip,,,"MAXIMUM");
`endif
`ifdef SDF_PNR_USE
    initial $sdf_annotate("../PNR/nz_chip_pnr.sdf", tb_nz_chip.dut0_chip,,,"MAXIMUM");
`endif
// The chip's SDF treats each neuron as a sealed cell, and both gate-level
// runs simulate the neuron as its routed gates, so give those gates their
// own delays and timing checks from the neuron's routed SDF.
`ifdef SDF_SYN_USE
    `define SDF_NEURON_USE
`endif
`ifdef SDF_PNR_USE
    `define SDF_NEURON_USE
`endif
`define NEURON_SDF "../../neuron/PNR/nz_neuron_pnr.sdf"
`ifdef SDF_NEURON_USE
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[0].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[1].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[2].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[3].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[4].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[5].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[6].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[7].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[8].u_neuron ,,,"MAXIMUM");
    initial $sdf_annotate(`NEURON_SDF, tb_nz_chip.dut0_chip.u_core.\g_neuron[9].u_neuron ,,,"MAXIMUM");
`endif
endmodule

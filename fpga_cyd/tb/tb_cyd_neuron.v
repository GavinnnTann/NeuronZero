// -------------------------------------------------------------------
// tb_cyd_neuron.v - the FPGA relay board, driven the way the CYD drives it
// -------------------------------------------------------------------
// An I2C master on the real pins does what the CYD firmware does:
// configures the MCP23017, writes each program's twelve wiper codes to the
// three MCP4461s and reads them back, then presents all 512 input patterns
// and checks the summing node and MATCH against expected.hex - the node
// step counts digits.py's PotProgram gives, the same integer LTspice
// checked the analog board against. Twenty-three programs: ten digits on
// 3x3 pixels, the same ten on the nine features, then the three Flappy
// Bird profiles - to the board, all of them are just twelve codes and nine
// bits.
//
// Relay times are scaled down (1 clock per "us", times / 100) so 11776
// frames simulate in about ten minutes, not hours; the timing logic is
// the same.
//
//   iverilog -g2005 -I ../src -o tb.vvp tb_cyd_neuron.v ../src/*.v \
//            ../../fpga/src_main/uart_tx.v && vvp tb.vvp
// -------------------------------------------------------------------
`timescale 1ns / 1ps

module tb_cyd_neuron;
    // 0: ideal pots, verdicts from expected.hex. 1: the emulator's pot
    // errors, verdicts from expected_err.hex - what an uncalibrated host
    // would read (iverilog -P tb_cyd_neuron.POT_ERRORS=1).
    parameter integer POT_ERRORS = 0;
    localparam integer HALF = 16;          // clocks per SCL half-period:
                                           // 400 kHz at 12 MHz is ~15
    reg clk = 1'b0;
    always #5 clk = ~clk;

    reg  btn0 = 1'b0, btn1 = 1'b0;
    reg  scl_drv = 1'b1, sda_oe = 1'b0;
    wire sda, scl;
    pullup (sda);
    assign scl = scl_drv;
    assign sda = sda_oe ? 1'b0 : 1'bz;
    wire match_n, led0, led1, led_r, led_g, led_b, uart;

    cyd_neuron_top #(
        .CLK_FREQ_HZ(12000000), .CLK_PER_US(1),
        .KI_ON_US(41), .KI_OFF_US(45), .K_ON_US(40), .K_OFF_US(46),
        .K10_ON_US(41), .K10_OFF_US(45), .POT_ERRORS(POT_ERRORS),
        .DEBOUNCE(20), .POR_CYCLES(20))
    dut (
        .clk(clk), .btn0(btn0), .btn1(btn1), .i2c_sda(sda), .i2c_scl(scl),
        .match_n(match_n), .led0(led0), .led1(led1), .led0_r(led_r),
        .led0_g(led_g), .led0_b(led_b), .uart_rxd_out(uart));

    integer errors = 0;

    // --- I2C master ------------------------------------------------------
    task wait_clk(input integer n); repeat (n) @(posedge clk); endtask

    // Every phase lasts HALF clocks: a real master never lets SCL fall and
    // rise in the same instant, and a zero-width low is exactly the kind of
    // glitch the target's input filter is there to ignore.
    task i2c_start; begin
        sda_oe = 1'b0; wait_clk(HALF);           // release SDA, SCL low
        scl_drv = 1'b1; wait_clk(HALF);
        sda_oe = 1'b1; wait_clk(HALF);           // SDA falls, SCL high
        scl_drv = 1'b0; wait_clk(HALF);
    end endtask

    task i2c_stop; begin
        sda_oe = 1'b1; wait_clk(HALF);
        scl_drv = 1'b1; wait_clk(HALF);
        sda_oe = 1'b0; wait_clk(HALF);           // SDA rises, SCL high
    end endtask

    task i2c_write(input [7:0] b, output ack); integer k; begin
        for (k = 7; k >= 0; k = k - 1) begin
            sda_oe = ~b[k]; wait_clk(HALF);
            scl_drv = 1'b1; wait_clk(HALF);
            scl_drv = 1'b0;
        end
        sda_oe = 1'b0; wait_clk(HALF);           // release for ACK
        scl_drv = 1'b1; wait_clk(HALF / 2);
        ack = ~sda;
        wait_clk(HALF - HALF / 2);
        scl_drv = 1'b0; wait_clk(HALF);
    end endtask

    task i2c_read(input send_ack, output [7:0] b); integer k; begin
        sda_oe = 1'b0;
        for (k = 7; k >= 0; k = k - 1) begin
            wait_clk(HALF);
            scl_drv = 1'b1; wait_clk(HALF / 2);
            b[k] = sda;
            wait_clk(HALF - HALF / 2);
            scl_drv = 1'b0;
        end
        sda_oe = send_ack; wait_clk(HALF);
        scl_drv = 1'b1; wait_clk(HALF);
        scl_drv = 1'b0; wait_clk(HALF);
        sda_oe = 1'b0;
    end endtask

    // Write a byte and insist on an ACK.
    task put(input [7:0] b); reg ack; begin
        i2c_write(b, ack);
        if (!ack) begin
            errors = errors + 1;
            $display("  FAIL: no ACK for byte %02h", b);
        end
    end endtask

    // --- device helpers ------------------------------------------------------
    task gpio_write(input [7:0] reg_addr, input [7:0] a, input [7:0] b); begin
        i2c_start; put(8'h40); put(reg_addr); put(a); put(b); i2c_stop;
    end endtask

    task gpio_read2(input [7:0] reg_addr, output [7:0] a, output [7:0] b); begin
        i2c_start; put(8'h40); put(reg_addr);
        i2c_start; put(8'h41); i2c_read(1'b1, a); i2c_read(1'b0, b);
        i2c_stop;
    end endtask

    // Volatile wiper register for channel 0-3.
    function [3:0] wiper_reg(input [1:0] ch);
        wiper_reg = (ch == 0) ? 4'h0 : (ch == 1) ? 4'h1 : (ch == 2) ? 4'h6 : 4'h7;
    endfunction

    task pot_program(input [6:0] addr, input [35:0] codes); integer ch; begin
        i2c_start; put({addr, 1'b0});
        for (ch = 0; ch < 4; ch = ch + 1) begin
            put({wiper_reg(ch), 2'b00, 1'b0, codes[ch*9 + 8]});
            put(codes[ch*9 +: 8]);
        end
        i2c_stop;
    end endtask

    task pot_read(input [6:0] addr, input [1:0] ch, output [8:0] value);
        reg [7:0] hi, lo; begin
        i2c_start; put({addr, 1'b0}); put({wiper_reg(ch), 4'b1100});
        i2c_start; put({addr, 1'b1});
        i2c_read(1'b1, hi); i2c_read(1'b0, lo); i2c_stop;
        value = {hi[0], lo};
    end endtask

    // Wait for every relay to settle, and a little longer.
    task settle; begin
        wait_clk(4);
        while (!dut.u_board.settled) wait_clk(1);
        wait_clk(8);
    end endtask

    // --- UART monitor: print the first few status lines ----------------------
    localparam integer BIT = 12000000 / 115200;
    reg [7:0] line [0:63];
    integer   line_len = 0, lines = 0, j;
    reg [7:0] rx;
    always begin
        @(negedge uart);
        repeat (BIT + BIT / 2) @(posedge clk);
        for (j = 0; j < 8; j = j + 1) begin
            rx[j] = uart;
            repeat (BIT) @(posedge clk);
        end
        if (rx == 8'h0A) begin
            if (lines < 6) begin
                $write("  uart: ");
                for (j = 0; j < line_len - 1; j = j + 1) $write("%c", line[j]);
                $write("\n");
            end
            lines = lines + 1; line_len = 0;
        end else if (line_len < 64) begin
            line[line_len] = rx; line_len = line_len + 1;
        end
    end

    // --- the test ---------------------------------------------------------------
    reg [11:0] programs [0:275];            // 2 modes x 10 digits, 3 flappy
    reg [23:0] expected [0:11775];          // profiles; 12 codes, 512 frames
    integer d, n, ch, checked, digit_errors, pot, readback_errors, ndigits;
    reg     debug;
    integer latency;
    reg [7:0]  a, b;
    reg [8:0]  value, pix;
    reg [107:0] codes;
    reg signed [12:0] want_z;
    reg        want_match, ack;

    // Digit 0's pixel program on one shape: its verdict in the vectors.
    function demo_verdict(input [8:0] shape); integer k; begin
        demo_verdict = 1'bx;
        for (k = 0; k < 512; k = k + 1)
            if (expected[k][22:14] == shape) demo_verdict = expected[k][13];
    end endfunction

    initial begin
        $readmemh("programs.hex", programs);
        if (POT_ERRORS) $readmemh("expected_err.hex", expected);
        else            $readmemh("expected.hex", expected);
        $display("  pots: %s", POT_ERRORS ? "with the MCP4461 end errors"
                                          : "ideal");
        wait_clk(60);

        // An address that is not on the board must not be ACKed.
        i2c_start; i2c_write(8'h42, ack); i2c_stop;
        if (ack) begin errors = errors + 1; $display("  FAIL: 0x21 ACKed"); end
        else $display("  0x21 (not on the board) NACKed");

        // Pixels float until the host makes them outputs.
        if (dut.pixels !== 9'd0) begin
            errors = errors + 1; $display("  FAIL: pixels driven at power-up");
        end
        gpio_write(8'h00, 8'h00, 8'hFE);           // IODIRA, IODIRB
        if ($test$plusargs("traceread"))
            $monitor("%t st=%0d bit=%0d scl=%b sda=%b oe=%b rd=%b ptr=%h rdata=%h",
                     $time, dut.u_i2c.state, dut.u_i2c.bit_cnt, dut.u_i2c.scl,
                     dut.u_i2c.sda, dut.u_i2c.sda_oe_o, dut.u_i2c.rd_o,
                     dut.u_gpio.ptr, dut.rd_data);
        gpio_read2(8'h00, a, b);
        if ($test$plusargs("traceread")) begin
            $display("read back %h %h", a, b); $finish;
        end
        if (a !== 8'h00 || b !== 8'hFE) begin
            errors = errors + 1;
            $display("  FAIL: IODIR read back %02h %02h", a, b);
        end else $display("  MCP23017: IODIRA/B = 00 FE, read back");

        // Increment and decrement on a volatile wiper.
        i2c_start; put(8'h58); put(8'h04); put(8'h04); put(8'h08); i2c_stop;
        pot_read(7'h2C, 2'd0, value);                // 128 + 1 + 1 - 1
        if (value !== 9'd129) begin
            errors = errors + 1; $display("  FAIL: inc/dec gave %0d", value);
        end else $display("  MCP4461: increment x2, decrement x1 -> 129");

        checked = 0;
        if (!$value$plusargs("digits=%d", ndigits)) ndigits = 23;
        debug = $test$plusargs("debug");
        for (d = 0; d < ndigits; d = d + 1) begin
            for (n = 0; n < 12; n = n + 1)
                codes[n*9 +: 9] = programs[d*12 + n][8:0];
            pot_program(7'h2C, codes[35:0]);
            pot_program(7'h2D, codes[71:36]);
            pot_program(7'h2E, codes[107:72]);
            if (debug) begin
                $display("  debug \"%0d\": want %h", d, codes);
                $display("               got  %h",
                         {dut.wipers[2], dut.wipers[1], dut.wipers[0]});
            end

            readback_errors = 0;
            for (pot = 0; pot < 3; pot = pot + 1)
                for (ch = 0; ch < 4; ch = ch + 1) begin
                    pot_read(7'h2C + pot, ch, value);
                    if (value !== codes[(pot*4 + ch)*9 +: 9])
                        readback_errors = readback_errors + 1;
                end

            digit_errors = 0;
            for (n = 0; n < 512; n = n + 1) begin
                pix        = expected[d*512 + n][22:14];
                want_match = expected[d*512 + n][13];
                want_z     = expected[d*512 + n][12:0];
                gpio_write(8'h12, pix[7:0], {7'd0, pix[8]});   // GPIOA, GPIOB
                settle;
                if (dut.u_board.z !== want_z || match_n !== ~want_match) begin
                    digit_errors = digit_errors + 1;
                    if (digit_errors <= 3)
                        $display("  FAIL \"%0d\" %09b: z=%0d want %0d, match=%0d want %0d",
                                 d, pix, dut.u_board.z, want_z, ~match_n, want_match);
                end
                checked = checked + 1;
            end
            errors = errors + digit_errors + readback_errors;
            $display("  %s \"%0d\": %0d/12 wipers read back, %0d/512 inputs match",
                     d < 10 ? "3x3 " : d < 20 ? "FEAT" : "FLAP",
                     d < 20 ? d % 10 : d - 20, 12 - readback_errors,
                     512 - digit_errors);
        end

        // Timing: MATCH must follow a firing frame by the three ranks'
        // operate times in series - KI, then K, then K10 - not at once.
        // Timed from the moment the pixels change, with a pattern that
        // leaves P8 dark so the whole frame lands in the GPIOA byte.
        n = 0;
        while (!(expected[(ndigits - 1)*512 + n][13]
                 && !expected[(ndigits - 1)*512 + n][22])) n = n + 1;
        pix = expected[(ndigits - 1)*512 + n][22:14];
        gpio_write(8'h12, 8'h00, 8'h00); settle;
        latency = -1;
        fork
            gpio_write(8'h12, pix[7:0], 8'h00);
            begin
                wait (dut.pixels == pix);
                latency = 0;
                while (match_n) begin @(posedge clk); latency = latency + 1; end
            end
        join
        if (latency < 41 + 40 + 41 || latency > 41 + 40 + 41 + 4) begin
            errors = errors + 1;
            $display("  FAIL: MATCH %0d clocks after the pixels", latency);
        end else
            $display("  timing: MATCH %0d clocks after the pixels (relays 41+40+41)",
                     latency);
        settle;

        // The demo: BTN1 loads digit 0's program and its own shape, then the
        // shape it should reject. With pot errors the demo runs uncorrected,
        // so the expected verdict is looked up for the shape it shows.
        btn1 = 1'b1; wait_clk(80); btn1 = 1'b0; wait_clk(80);
        settle;
        want_match = demo_verdict(dut.pixels);
        if (!dut.demo || match_n !== ~want_match) begin
            errors = errors + 1; $display("  FAIL: demo step 0 MATCH");
        end
        btn1 = 1'b1; wait_clk(80); btn1 = 1'b0; wait_clk(80);
        settle;
        if (match_n !== ~demo_verdict(dut.pixels)) begin
            errors = errors + 1; $display("  FAIL: demo step 1 MATCH");
        end else $display("  demo: steps 0 and 1 give digit 0's verdicts");

        wait_clk(60000);                            // let the UART drain
        $display("  %0d status lines on the UART", lines);
        if (errors == 0)
            $display("PASS - %0d programs, %0d frames: every wiper, node and MATCH as expected",
                     ndigits, checked);
        else
            $display("FAIL - %0d errors", errors);
        $finish;
    end
endmodule

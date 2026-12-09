`timescale 1ns/1ps
// -------------------------------------------------------------------
// tb_relay_neuron_top.v - protocol-level testbench for the CMOD A7 top module.
//
// Drives the real UART receive pin with a byte stream produced by the
// Python host client, captures the replies bit by bit off the transmit
// pin, and writes them out for the host to decode. Nothing here knows
// the protocol's meaning - that keeps the check honest: Python encodes,
// the RTL answers, Python decodes and compares against the model.
//
//   iverilog -g2005 -o tb.vvp tb_relay_neuron_top.v relay_neuron_top.v relay_neuron.v uart_rx.v uart_tx.v
//   vvp tb.vvp
//
// Reads  : tb_stimulus.txt  (one hex byte per line, host -> FPGA)
// Writes : tb_replies.txt   (one hex byte per line, FPGA -> host)
// -------------------------------------------------------------------
module tb_relay_neuron_top;

    // A fast baud keeps the simulation short; the divisor is the only thing
    // that changes on real hardware, and it is a parameter.
    localparam integer CLK_HZ   = 12000000;
    localparam integer BAUD     = 1000000;
    localparam integer BAUD_DIV = CLK_HZ / BAUD;
    localparam integer CLK_NS   = 1000000000 / CLK_HZ;

    localparam integer MAX_BYTES = 4096;

    reg clk = 0;
    reg btn0 = 0;
    reg btn1 = 0;
    reg host_tx = 1'b1;       // idle high

    wire dut_tx;
    wire led0, led1, led0_r, led0_g, led0_b;

    relay_neuron_top #(.CLK_FREQ_HZ(CLK_HZ), .BAUD_RATE(BAUD)) dut (
        .clk(clk), .btn0(btn0), .btn1(btn1),
        .uart_txd_in(host_tx), .uart_rxd_out(dut_tx),
        .led0(led0), .led1(led1),
        .led0_r(led0_r), .led0_g(led0_g), .led0_b(led0_b)
    );

    always #(CLK_NS / 2) clk = ~clk;

    reg [7:0] stimulus [0:MAX_BYTES-1];
    reg [7:0] replies  [0:MAX_BYTES-1];
    integer   n_stimulus;
    integer   n_replies;
    integer   i;
    integer   fd;

    // ---- host transmitter: shift a byte out on host_tx ----------------
    task send_byte(input [7:0] b);
        integer k;
        begin
            host_tx = 1'b0;                       // start
            #(BAUD_DIV * CLK_NS);
            for (k = 0; k < 8; k = k + 1) begin
                host_tx = b[k];                   // LSB first
                #(BAUD_DIV * CLK_NS);
            end
            host_tx = 1'b1;                       // stop
            #(BAUD_DIV * CLK_NS);
        end
    endtask

    // ---- host receiver: continuously capture bytes off dut_tx ---------
    reg [7:0] rx_shift;
    integer   j;
    integer   j2;
    initial begin
        n_replies = 0;
        forever begin
            @(negedge dut_tx);                    // start bit
            #(BAUD_DIV * CLK_NS * 3 / 2);         // into the middle of bit 0
            for (j = 0; j < 8; j = j + 1) begin
                rx_shift[j] = dut_tx;
                if (j < 7) #(BAUD_DIV * CLK_NS);
            end
            if (n_replies < MAX_BYTES) begin
                replies[n_replies] = rx_shift;
                n_replies = n_replies + 1;
            end
            #(BAUD_DIV * CLK_NS);                 // ride out the stop bit
        end
    end

    // ---- stimulus ------------------------------------------------------
    // The protocol is strictly request/response and the DUT has no input
    // buffering: while it is shifting a 6-byte reply out it is not listening.
    // The real host (RelayHardwareLink.classify) writes then blocks on the
    // read, so the bench must pace itself the same way - otherwise it drops
    // frames and blames the RTL.
    integer frames_sent;

    initial begin
        if (!$value$plusargs("nbytes=%d", n_stimulus))
            n_stimulus = MAX_BYTES;
        $readmemh("tb_stimulus.txt", stimulus, 0, n_stimulus - 1);

        // Hold reset briefly, then let the power-on reset counter expire.
        btn0 = 1'b1;
        #(CLK_NS * 4);
        btn0 = 1'b0;
        #(CLK_NS * 600);

        frames_sent = 0;
        for (i = 0; i + 3 - 1 < n_stimulus; i = i + 3) begin
            for (j2 = 0; j2 < 3; j2 = j2 + 1)
                send_byte(stimulus[i + j2]);
            frames_sent = frames_sent + 1;
            wait (n_replies >= frames_sent * 6);
        end

        // Let the final stop bit settle.
        #(BAUD_DIV * CLK_NS * 4);

        fd = $fopen("tb_replies.txt", "w");
        for (i = 0; i < n_replies; i = i + 1) $fdisplay(fd, "%02X", replies[i]);
        $fclose(fd);

        $display("tb_relay_neuron_top: sent %0d frames (%0d bytes), captured %0d bytes",
                 frames_sent, n_stimulus, n_replies);
        $finish;
    end

    // ---- watchdog: never hang the build on a broken handshake -----------
    initial begin
        #(BAUD_DIV * CLK_NS * 40 * (MAX_BYTES + 64));
        $display("tb_relay_neuron_top: TIMEOUT after %0d reply bytes", n_replies);
        $fclose(fd);
        $finish;
    end

endmodule

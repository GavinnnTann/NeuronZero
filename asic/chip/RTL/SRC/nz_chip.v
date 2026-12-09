// -------------------------------------------------------------------
// nz_chip.v - the NeuronZero chip: nz_core inside an AMS IOLIB_3M pad ring
// -------------------------------------------------------------------
// 27 pads: 23 signals and two pairs of VDD3ALLP/GND3ALLP, which supply the
// core and the pad ring both. Pad choice, from the AMS C35 3.3 V library:
//
//   clk          ICP    CMOS input
//   rstn         ICUP   CMOS input, pull-up: left open, the chip runs
//   scl          ISP    Schmitt input, as I2C needs on a slow edge
//   sda          BBC4P  bidirectional, wired open-drain: it only ever
//                       drives 0 (A = 0), and only while EN = 0, i.e.
//                       while the core pulls SDA low (sda_oe = 1)
//   pixel[8:0]   ICDP   CMOS input, pull-down: an open pin is a dark pixel
//   fire[9:0]    BU4P   4 mA output
//
// The pad pins carry the pin names of the package; the core never sees a
// PAD net. Corner cells and spacers are added in Innovus (physical only).
// -------------------------------------------------------------------
module nz_chip (
    input  wire       clk,
    input  wire       rstn,
    input  wire       scl,
    inout  wire       sda,
    input  wire [8:0] pixel,
    output wire [9:0] fire
);
    wire       clk_c, rstn_c, scl_c, sda_in_c, sda_oe_c;
    wire [8:0] pixel_c;
    wire [9:0] fire_c;

    ICP   u_pad_clk  (.PAD(clk),  .Y(clk_c));
    ICUP  u_pad_rstn (.PAD(rstn), .Y(rstn_c));
    ISP   u_pad_scl  (.PAD(scl),  .Y(scl_c));
    BBC4P u_pad_sda  (.PAD(sda),  .A(1'b0), .EN(~sda_oe_c), .Y(sda_in_c));

    genvar i;
    generate
        for (i = 0; i < 9; i = i + 1) begin : g_pixel
            ICDP u_pad (.PAD(pixel[i]), .Y(pixel_c[i]));
        end
        for (i = 0; i < 10; i = i + 1) begin : g_fire
            BU4P u_pad (.A(fire_c[i]), .PAD(fire[i]));
        end
    endgenerate

    // Supply pads: their pins join the global supplies inside the cells.
    VDD3ALLP u_pad_vdd0 ();
    VDD3ALLP u_pad_vdd1 ();
    GND3ALLP u_pad_gnd0 ();
    GND3ALLP u_pad_gnd1 ();

    nz_core u_core (
        .clk(clk_c), .rstn_i(rstn_c),
        .scl_i(scl_c), .sda_i(sda_in_c), .sda_oe_o(sda_oe_c),
        .pixel_i(pixel_c), .fire_o(fire_c)
    );
endmodule

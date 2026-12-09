# nz_chip pad ring (Innovus read_io_file), written by TCL/gen_pads_io.py.
# Die 2290.8 x 1580.8 um; every pad at a whole-micron offset from the
# side's start, so the PERI_SPACER fillers between them are whole microns.
(globals
    version = 3
    io_order = default
)
(iopad
    (topleft (inst name="corner_tl" cell="CORNERP" ))
    (topright (inst name="corner_tr" cell="CORNERP" ))
    (bottomleft (inst name="corner_bl" cell="CORNERP" ))
    (bottomright (inst name="corner_br" cell="CORNERP" ))
    (top
        (inst name="g_pixel[0].u_pad" offset=340.4 )
        (inst name="g_pixel[1].u_pad" offset=440.4 )
        (inst name="g_pixel[2].u_pad" offset=644.4 )
        (inst name="g_pixel[3].u_pad" offset=744.4 )
        (inst name="u_pad_vdd0" offset=948.4 )
        (inst name="u_pad_gnd0" offset=1048.4 )
        (inst name="g_pixel[4].u_pad" offset=1148.4 )
        (inst name="g_pixel[5].u_pad" offset=1350.4 )
        (inst name="g_pixel[6].u_pad" offset=1450.4 )
        (inst name="g_pixel[7].u_pad" offset=1650.4 )
        (inst name="g_pixel[8].u_pad" offset=1750.4 )
    )
    (bottom
        (inst name="g_fire[0].u_pad" offset=340.4 )
        (inst name="g_fire[1].u_pad" offset=440.4 )
        (inst name="g_fire[2].u_pad" offset=540.4 )
        (inst name="g_fire[3].u_pad" offset=744.4 )
        (inst name="g_fire[4].u_pad" offset=844.4 )
        (inst name="u_pad_vdd1" offset=944.4 )
        (inst name="u_pad_gnd1" offset=1148.4 )
        (inst name="g_fire[5].u_pad" offset=1248.4 )
        (inst name="g_fire[6].u_pad" offset=1348.4 )
        (inst name="g_fire[7].u_pad" offset=1550.4 )
        (inst name="g_fire[8].u_pad" offset=1650.4 )
        (inst name="g_fire[9].u_pad" offset=1750.4 )
    )
    (left
        (inst name="u_pad_rstn" offset=540.4 )
        (inst name="u_pad_clk" offset=840.4 )
    )
    (right
        (inst name="u_pad_scl" offset=540.4 )
        (inst name="u_pad_sda" offset=840.4 )
    )
)

# nz_neuron pin placement (Innovus read_io_file).
# Inputs on the left, outputs on the right - so ten neurons can sit in a
# row with the shared pixel bus on one side and the verdicts on the other -
# clock, reset and the write port's control on top. MET3 on the sides, MET2
# on top: each crosses the power ring on the other metal.
(globals
    version = 3
    io_order = default
)
(iopin
    (left
        (pin name="pixel_i[0]" offset=20.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[1]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[2]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[3]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[4]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[5]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[6]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[7]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="pixel_i[8]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[0]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[1]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[2]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[3]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[4]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[5]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[6]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="data_i[7]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
    )
    (right
        (pin name="fire_o" offset=20.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[0]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[1]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[2]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[3]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[4]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[5]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[6]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[7]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="node_o[8]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[0]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[1]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[2]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[3]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[4]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[5]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[6]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
        (pin name="rdata_o[7]" space=9.0 layer=3 width=1.2 depth=1.2 place_status=placed )
    )
    (top
        (pin name="clk_i" offset=30.0 layer=2 width=1.2 depth=1.2 place_status=placed )
        (pin name="rstn_i" space=20.0 layer=2 width=1.2 depth=1.2 place_status=placed )
        (pin name="we_i" space=20.0 layer=2 width=1.2 depth=1.2 place_status=placed )
        (pin name="addr_i[0]" space=20.0 layer=2 width=1.2 depth=1.2 place_status=placed )
        (pin name="addr_i[1]" space=20.0 layer=2 width=1.2 depth=1.2 place_status=placed )
        (pin name="addr_i[2]" space=20.0 layer=2 width=1.2 depth=1.2 place_status=placed )
    )
    (bottom
    )
)

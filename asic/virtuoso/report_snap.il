; Virtuoso: the report's transistor-level pictures. Run from asic/virtuoso:
;   xvfb-run -a -s "-screen 0 2000x1600x24" virtuoso -replay report_snap.il
;
;  * every CORELIB cell the neuron uses: its cmos_sch (transistors) and its
;    layout - img/cells/<CELL>_sch.png, <CELL>_lay.png;
;  * the neuron macro's layout, zoomed on one cell of each block, down to
;    the transistors - img/nz_neuron_lay_<inst>.png;
;  * the chip's layout: a whole neuron macro in the core, the SDA pad and
;    a corner of the pad ring - img/nz_chip_lay_*.png.
; Schematics are exported black on white; layouts as Virtuoso draws them.

nzCells = '("ADD22" "ADD32" "AOI211" "AOI221" "CLKIN3" "DFC3" "DFEC1" "DFEP1" "DFP3"
            "IMAJ31" "IMUX21" "INV0" "INV2" "INV3" "MAJ31" "NAND22" "NAND41" "NOR21"
            "NOR22" "NOR31" "OAI2111" "XNR31" "XOR21")

procedure( nzSave(win file w h bw)
    let( (props)
        props = list(list("drawGridOn" nil) list("drawAxesOn" nil))
        hiRedraw(win)
        unless( errset(
            if( bw
                hiExportImage(?fileName file ?window win ?width w ?height h ?windowProps props
                              ?colorType 'biColor ?bgColor "white" ?fgColor "black")
                hiExportImage(?fileName file ?window win ?width w ?height h ?windowProps props)) t)
            printf("[ERROR]: export %s\n" file))
        printf("[INFO]: wrote %s\n" file)))

procedure( nzZoomTo(win box m)
    hiZoomIn(win list((xCoord(car(box)) - m):(yCoord(car(box)) - m)
                      (xCoord(cadr(box)) + m):(yCoord(cadr(box)) + m))))

; ---- the cells ----------------------------------------------------------
createDir("img/cells")
foreach( c nzCells
    let( (win)
        when( win = geOpen(?lib "CORELIB" ?cell c ?view "cmos_sch" ?mode "r")
            hiResizeWindow(win list(0:0 1600:1200))
            hiZoomAbsoluteScale(win 0.9)
            nzSave(win sprintf(nil "img/cells/%s_sch.png" c) 1600 1200 t)
            hiCloseWindow(win))
        when( win = geOpen(?lib "CORELIB" ?cell c ?view "layout" ?mode "r")
            hiResizeWindow(win list(0:0 1200:1200))
            win->stopLevel = 32
            hiZoomAbsoluteScale(win 0.9)
            nzSave(win sprintf(nil "img/cells/%s_lay.png" c) 1200 1200 nil)
            hiCloseWindow(win))))

; ---- the neuron macro, one cell of each block ------------------------------
let( (win cv inst)
    win = geOpen(?lib "NZ_NEURON" ?cell "nz_neuron" ?view "layout" ?mode "r")
    cv = geGetEditCellView(win)
    hiResizeWindow(win list(0:0 1600:1200))
    win->stopLevel = 32
    foreach( pair '(("w_reg[0][0]" "w_reg_0_0") ("bias_reg[7]" "bias_reg_7")
                    ("csa_tree_ADD_TC_OP_8_groupi_g1953__5477" "adder_add32")
                    ("g1014__2398" "gating_nand") ("node_o_reg[8]" "node_o_reg_8")
                    ("fire_o_reg" "fire_o_reg"))
        inst = dbFindAnyInstByName(cv car(pair))
        if( inst then
            nzZoomTo(win inst->bBox 8.0)
            nzSave(win sprintf(nil "img/nz_neuron_lay_%s.png" cadr(pair)) 1600 1200 nil)
        else printf("[ERROR]: no instance %s\n" car(pair)))))

; ---- the chip ---------------------------------------------------------------
when( ddGetObj("NZ_CHIP")
    let( (win cv inst bb)
        win = geOpen(?lib "NZ_CHIP" ?cell "nz_chip" ?view "layout" ?mode "r")
        cv = geGetEditCellView(win)
        hiResizeWindow(win list(0:0 1600:1200))
        win->stopLevel = 32
        foreach( inst cv->instances
            when( rexMatchp("g_neuron.0..u_neuron" inst->name)
                nzZoomTo(win inst->bBox 20.0)
                nzSave(win "img/nz_chip_lay_neuron0.png" 1600 1200 nil)))
        foreach( inst cv->instances
            when( rexMatchp("u_pad_sda$" inst->name)
                nzZoomTo(win inst->bBox 20.0)
                nzSave(win "img/nz_chip_lay_pad_sda.png" 1600 1200 nil)))
        bb = cv->bBox
        hiZoomIn(win list(car(bb) (xCoord(car(bb)) + 420):(yCoord(car(bb)) + 420)))
        nzSave(win "img/nz_chip_lay_corner.png" 1600 1600 nil)))
exit()

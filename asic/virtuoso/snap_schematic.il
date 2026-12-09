; Virtuoso: pictures of the neuron's schematic (ihdl, from Innovus's
; netlist) and of one of its cells at transistor level (the CORELIB ADD32
; full adder's cmos_sch, the view Spectre netlists the neuron down to).
;   xvfb-run -a virtuoso -replay snap_schematic.il

procedure( nzSnapView(lib cell view file)
    let( (win)
        win = geOpen(?lib lib ?cell cell ?view view ?mode "r")
        hiResizeWindow(win list(0:0 1600:1200))
        hiZoomAbsoluteScale(win 0.95)
        hiRedraw(win)
        unless( errset(hiExportImage(?fileName file ?window win ?width 1600 ?height 1200) t)
            printf("[ERROR]: hiExportImage failed for %s\n" file))
        printf("[INFO]: wrote %s\n" file)
        hiCloseWindow(win)
    )
)

nzSnapView("NZ_NEURON" "nz_neuron" "schematic" "img/nz_neuron_schematic.png")
nzSnapView("CORELIB" "ADD32" "cmos_sch" "img/corelib_add32_cmos_sch.png")
nzSnapView("CORELIB" "DFEC1" "cmos_sch" "img/corelib_dfec1_cmos_sch.png")
exit()

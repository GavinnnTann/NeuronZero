; Virtuoso: pictures of the chip's full layout - pads, neuron macros and
; core cells all down to their transistors - for the reports. Run under a
; virtual display, after chip_setup.sh:
;   xvfb-run -a virtuoso -replay snap_chip.il
; Writes img/nz_chip_virtuoso.png (the whole die) and
; img/nz_chip_virtuoso_zoom.png (the bottom-left corner: corner cell, pads,
; core ring and the first macro).

procedure( nzSnap(win file)
    hiRedraw(win)
    unless( errset(hiExportImage(?fileName file ?window win ?width 1600 ?height 1104) t)
        printf("[ERROR]: hiExportImage failed for %s\n" file))
    printf("[INFO]: wrote %s\n" file)
)

let( (win)
    win = geOpen(?lib "NZ_CHIP" ?cell "nz_chip" ?view "layout" ?mode "r")
    hiResizeWindow(win list(0:0 1600:1104))
    win->stopLevel = 32                         ; show inside every cell
    hiZoomAbsoluteScale(win 0.9)                ; "f": fit
    nzSnap(win "img/nz_chip_virtuoso.png")
    hiZoomIn(win list(0.0:0.0 620.0:428.0))     ; bottom-left corner
    nzSnap(win "img/nz_chip_virtuoso_zoom.png")
)
exit()

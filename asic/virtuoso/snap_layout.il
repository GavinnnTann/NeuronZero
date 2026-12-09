; Virtuoso: pictures of the neuron macro's full layout - every CORELIB cell
; down to its transistors - for the reports. Run under a virtual display:
;   xvfb-run -a virtuoso -replay snap_layout.il
; Writes img/nz_neuron_virtuoso.png (the whole block) and
; img/nz_neuron_virtuoso_zoom.png (a corner, where the devices show).

procedure( nzSnap(win file)
    hiRedraw(win)
    unless( errset(hiExportImage(?fileName file ?window win ?width 1600 ?height 1600) t)
        printf("[ERROR]: hiExportImage failed for %s\n" file))
    printf("[INFO]: wrote %s\n" file)
)

let( (win)
    win = geOpen(?lib "NZ_NEURON" ?cell "nz_neuron" ?view "layout" ?mode "r")
    hiResizeWindow(win list(0:0 1600:1600))
    win->stopLevel = 32                         ; show inside every cell
    hiZoomAbsoluteScale(win 0.9)                ; "f": fit
    nzSnap(win "img/nz_neuron_virtuoso.png")
    hiZoomIn(win list(14.0:14.0 64.0:64.0))     ; bottom-left corner, 50 um
    nzSnap(win "img/nz_neuron_virtuoso_zoom.png")
)
exit()

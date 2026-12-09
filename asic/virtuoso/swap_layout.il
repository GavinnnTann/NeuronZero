; Virtuoso: point every CORELIB instance of the neuron's layout at its
; transistor-level `layout` view.
;
; def2oa must place the cells against their `abstract` views (-refViews
; abstract): a flipped (FS) cell is placed by moving its origin up by the
; cell's height, and only the abstract's outline is exactly the 13 um row -
; the real layouts reach past it (DFP3: -0.3 to 13.9 um), so placing by them
; shifts every flipped cell into the next row (VDD-VSS shorts, malformed
; devices, as the first LVS run found). This def2oa then binds the layout
; views by itself; this script switches any instance still on an abstract,
; and reports how many it found. Abstract and layout share their origin
; (LEF ORIGIN/FOREIGN 0 0), so a switch keeps every cell where Innovus put it.
; Run in batch:  virtuoso -nograph -replay swap_layout.il
let( (cv n)
    cv = dbOpenCellViewByType("NZ_NEURON" "nz_neuron" "layout" "maskLayout" "a")
    n = 0
    foreach( ih cv~>instHeaders
        when( ih~>libName == "CORELIB" && ih~>viewName == "abstract"
            dbSetInstHeaderMasterName(ih "CORELIB" ih~>cellName "layout")
            n = n + length(ih~>instances)))
    dbSave(cv)
    dbClose(cv)
    printf("[INFO]: %d CORELIB instances now use their layout view\n" n)
)
exit()

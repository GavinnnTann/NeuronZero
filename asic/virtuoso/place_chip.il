; Virtuoso: finish the chip's layout after def2oa.
;
;   * every instance gets the origin and orientation chip_place.py worked
;     out from the DEF and the LEF (def2oa's own placement goes by bounding
;     boxes that differ from the LEF outlines);
;   * every CORELIB and IOLIB_3M instance is pointed at its `layout` view;
;   * each chip port's name goes on its pad's bond area as PADPIN text
;     (layer PIN/pad), and VDD/VSS go on the core ring (PIN/metal1), which
;     is how the AMS LVS deck finds the chip's ports.
; Run in batch:  virtuoso -nograph -replay place_chip.il
let( (cv port line f inst moved missing nSwap nLabel)
    cv = dbOpenCellViewByType("NZ_CHIP" "nz_chip" "layout" "maskLayout" "a")

    ; --- placement -------------------------------------------------
    moved = 0  missing = 0
    port = infile("LOG/chip_place.txt")
    while( gets(line port)
        f = parseString(line)
        inst = dbFindAnyInstByName(cv nth(0 f))
        if( inst then
            inst~>orient = nth(3 f)
            inst~>xy = list(evalstring(nth(4 f)) evalstring(nth(5 f)))
            moved = moved + 1
        else
            missing = missing + 1
            when( missing <= 5 printf("[WARN]: no instance %s\n" nth(0 f)))
        )
    )
    close(port)

    ; --- real layouts -------------------------------------------------
    nSwap = 0
    foreach( ih cv~>instHeaders
        when( member(ih~>libName list("CORELIB" "IOLIB_3M")) && ih~>viewName != "layout"
            nSwap = nSwap + length(ih~>instances)
            dbSetInstHeaderMasterName(ih ih~>libName ih~>cellName "layout")))

    ; --- port labels --------------------------------------------------
    nLabel = 0
    port = infile("LOG/chip_labels.txt")
    while( gets(line port)
        f = parseString(line)
        dbCreateLabel(cv list("PIN" "pad") list(evalstring(nth(1 f)) evalstring(nth(2 f)))
                      nth(0 f) "centerCenter" "R0" "stick" 5.0)
        nLabel = nLabel + 1
    )
    close(port)
    foreach( name list("VDD" "VSS")
        let( (net best area)
            net = dbFindNetByName(cv name)
            best = nil  area = 0
            foreach( fig net~>figs
                when( fig~>layerName == "MET1"
                    let( (b a) b = fig~>bBox
                        a = (caadr(b) - caar(b)) * (cadadr(b) - cadar(b))
                        when( a > area  best = fig  area = a))))
            when( best
                dbCreateLabel(cv list("PIN" "metal1") centerBox(best~>bBox) name
                              "centerCenter" "R0" "stick" 5.0)
                nLabel = nLabel + 1)
        )
    )
    dbSave(cv)
    dbClose(cv)
    printf("[INFO]: placed %d instances (%d not found), %d switched to layout views, %d labels\n"
           moved missing nSwap nLabel)
)
exit()

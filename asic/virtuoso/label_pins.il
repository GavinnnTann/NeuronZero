; Virtuoso: finish the neuron macro's layout as a reusable cell.
;
; def2oa brings Innovus's pins across as pin shapes without text, and the
; VDD/VSS ring as plain routing. LVS reads port names as text on layer
; PIN/metalN (GDS 61, texttype 2-4), and a cell placed on the chip needs
; supply pins, so:
;   * every signal pin gets a PIN-layer label with its name, on its metal;
;   * the VDD and VSS rings become pins (inputOutput) with labels on MET2.
; Run in batch:  virtuoso -nograph -replay label_pins.il
let( (cv purposeOf nLabels nSupply)
    purposeOf = list(list("MET1" "metal1") list("MET2" "metal2") list("MET3" "metal3"))
    cv = dbOpenCellViewByType("NZ_NEURON" "nz_neuron" "layout" "maskLayout" "a")
    nLabels = 0
    ; --- signal pins ------------------------------------------------
    foreach( term cv~>terminals
        foreach( pin term~>pins
            let( (fig purpose)
                fig = pin~>fig
                purpose = cadr(assoc(fig~>layerName purposeOf))
                when( purpose
                    dbCreateLabel(cv list("PIN" purpose) centerBox(fig~>bBox)
                                  term~>name "centerCenter" "R0" "stick" 0.6)
                    nLabels = nLabels + 1)
            )
        )
    )
    ; --- supply rings -> pins -------------------------------------
    nSupply = 0
    foreach( name list("VDD" "VSS")
        let( (net best area)
            net = dbFindNetByName(cv name)
            best = nil  area = 0
            ; the widest MET2 shape of the net is a vertical side of its ring
            foreach( fig net~>figs
                when( fig~>layerName == "MET2"
                    let( (b a)
                        b = fig~>bBox
                        a = (caadr(b) - caar(b)) * (cadadr(b) - cadar(b))
                        when( a > area  best = fig  area = a)
                    )
                )
            )
            when( best
                unless( net~>term  dbCreateTerm(net name "inputOutput"))
                dbCreatePin(net best)
                dbCreateLabel(cv list("PIN" "metal2") centerBox(best~>bBox)
                              name "centerCenter" "R90" "stick" 2.0)
                nSupply = nSupply + 1)
        )
    )
    dbSave(cv)
    dbClose(cv)
    printf("[INFO]: labelled %d signal pins and %d supply rings\n" nLabels nSupply)
)
exit()

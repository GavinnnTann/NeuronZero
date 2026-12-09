;; ---------------------------------------------------------------------
;; doc_schematic_body.il - appended to doc_schematic.il by doc_schematic.py.
;; Draws NZ_DOC/nz_neuron/schematic from nzPlace/nzFrames/nzPins/nzNotes:
;; every CORELIB instance where the layout put it, a short wire stub on
;; each connected pin carrying the net's name (connectivity by label), a
;; frame and title round each block. Then schCheck, a connectivity dump
;; for doc_schematic.py --check, and the pictures. Run from asic/virtuoso:
;;   xvfb-run -a -s "-screen 0 3200x2000x24" virtuoso -replay doc_schematic.il
;; ---------------------------------------------------------------------
nzFont  = 0.045      ; net label height
nzStub  = 0.125      ; stub length
nzLib   = "NZ_DOC"

unless( ddGetObj(nzLib)
    ddCreateLib(nzLib "./NZ_DOC"))
nzCv = dbOpenCellViewByType(nzLib "nz_neuron" "schematic" "schematic" "w")
unless( nzCv printf("[ERROR]: cannot open NZ_DOC/nz_neuron/schematic for writing\n") exit())

nzMasters = makeTable("masters" nil)
procedure( nzMaster(lib cell)
    let( (k)
        k = strcat(lib "/" cell)
        unless( nzMasters[k] nzMasters[k] = dbOpenCellViewByType(lib cell "symbol"))
        nzMasters[k]))

;; A stub from point p, out of side s ("L" "R" "B" "T"), labelled net.
procedure( nzStubLabel(p s net)
    let( (x y q w lp just orient)
        x = xCoord(p)  y = yCoord(p)
        case( s
            ("L" q = (x - nzStub):y  lp = (x - nzStub - 0.02):y  just = "centerRight" orient = "R0")
            ("R" q = (x + nzStub):y  lp = (x + nzStub + 0.02):y  just = "centerLeft"  orient = "R0")
            ; reset/set pins: a vertical stub, the name beside its end
            ("B" q = x:(y - nzStub)  lp = (x + 0.03):(y - nzStub)  just = "centerLeft" orient = "R0")
            ("T" q = x:(y + nzStub)  lp = (x + 0.03):(y + nzStub)  just = "centerLeft" orient = "R0"))
        w = schCreateWire(nzCv "draw" "full" list(p q) 0.0625 0.0625 0.0)
        when( w
            schCreateWireLabel(nzCv car(w) lp net just orient "stick" nzFont nil))))

;; ---- instances ------------------------------------------------------
;; An output the netlist leaves UNCONNECTED (an unused QN) gets a stub and
;; basic/noConn, so the check knows it is meant to float.
nzNoConn = dbOpenCellViewByType("basic" "noConn" "symbol")
nzCount = 0
nzNc = 0
foreach( e nzPlace
    let( (cell name org pins m inst b cx cy net side p q)
        cell = nth(0 e)  name = nth(1 e)  org = nth(2 e)  pins = nth(3 e)
        m = nzMaster("CORELIB" cell)
        inst = schCreateInst(nzCv m name org "R0")
        if( inst then nzCount = nzCount + 1
        else printf("[ERROR]: could not place %s (%s)\n" name cell))
        foreach( trm m->terminals
            net = cadr(assoc(trm->name pins))
            b = car(trm->pins)->fig->bBox
            cx = (xCoord(car(b)) + xCoord(cadr(b))) / 2.0
            cy = (yCoord(car(b)) + yCoord(cadr(b))) / 2.0
            p = (xCoord(org) + cx):(yCoord(org) + cy)
            side = cond(
                (trm->direction == "output" "R")
                (cx > 0.1 && cy < 0.0 "B")
                (cx > 0.1 "T")
                (t "L"))
            cond(
                (net && net != ""
                    nzStubLabel(p side net))
                (assoc(trm->name pins) && trm->direction == "output" && nzNoConn
                    q = (xCoord(p) + 0.0625):yCoord(p)
                    schCreateWire(nzCv "draw" "full" list(p q) 0.0625 0.0625 0.0)
                    schCreateInst(nzCv nzNoConn nil q "R0")
                    nzNc = nzNc + 1)))))
printf("[INFO]: placed %d instances, %d noConn\n" nzCount nzNc)

;; ---- the macro's pins -----------------------------------------------
nzIpin = dbOpenCellViewByType("basic" "ipin" "symbol")
nzOpin = dbOpenCellViewByType("basic" "opin" "symbol")
foreach( e nzPins
    let( (name dir org)
        name = nth(0 e)  dir = nth(1 e)  org = nth(2 e)
        if( dir == "input" then
            schCreatePin(nzCv nzIpin name "input" nil org "R0")
            nzStubLabel(org "R" name)
        else
            schCreatePin(nzCv nzOpin name "output" nil org "R0")
            nzStubLabel(org "L" name))))

;; ---- frames, titles, row names ---------------------------------------
foreach( f nzFrames
    let( (title sub box x0 y1)
        title = nth(0 f)  sub = nth(1 f)  box = nth(2 f)
        x0 = xCoord(car(box))  y1 = yCoord(cadr(box))
        schCreateNoteShape(nzCv "rectangle" "dashed" box)
        schCreateNoteLabel(nzCv x0:(y1 + 0.3) title "lowerLeft" "R0" "stick" 0.2 "normalLabel")
        schCreateNoteLabel(nzCv x0:(y1 + 0.07) sub "lowerLeft" "R0" "stick" 0.09 "normalLabel")))
foreach( n nzNotes
    schCreateNoteLabel(nzCv cadr(n) car(n) "centerLeft" "R0" "stick" 0.12 "normalLabel"))
let( (bb)
    bb = nzCv->bBox
    schCreateNoteLabel(nzCv xCoord(car(bb)):(yCoord(cadr(bb)) + 0.45)
        "nz_neuron: one reprogrammable NeuronZero neuron, AMS C35B3 CORELIB gates (237 logic cells, 88 fillers)"
        "lowerLeft" "R0" "stick" 0.32 "normalLabel")
    schCreateNoteLabel(nzCv xCoord(car(bb)):(yCoord(cadr(bb)) + 0.12)
        "drawn from Innovus's LVS netlist by asic/virtuoso/doc_schematic.py; nets join by name; LVS-matched against the layout"
        "lowerLeft" "R0" "stick" 0.14 "normalLabel"))

;; ---- check, save, dump connectivity ------------------------------------
nzErr = schCheck(nzCv)
printf("[INFO]: schCheck errors %L warnings %L\n" car(nzErr) cadr(nzErr))
let( (port)
    port = outfile("LOG/doc_check.txt")
    fprintf(port "schCheck NZ_DOC/nz_neuron/schematic: %L errors, %L warnings\n" car(nzErr) cadr(nzErr))
    foreach( mk nzCv->markers
        fprintf(port "%s: %s\n" mk->severity || "?" mk->msg || "?"))
    close(port))
dbSave(nzCv)
let( (port n)
    port = outfile("LOG/doc_conn.txt")
    n = 0
    foreach( net nzCv->nets
        fprintf(port "NET %s" net->name)
        foreach( it net->instTerms
            when( it->inst->master && it->inst->master->libName == "CORELIB"
                fprintf(port " %s.%s" it->inst->name it->name)))
        fprintf(port "\n")
        n = n + 1)
    close(port)
    printf("[INFO]: wrote LOG/doc_conn.txt, %d nets\n" n))
dbClose(nzCv)

;; ---- pictures ------------------------------------------------------------
;; Each picture twice: as Virtuoso shows it (dark), and black on white for
;; print. A block's picture is its frame, zoomed.
procedure( nzExport(win file w h)
    let( (ok props)
        props = list(list("drawGridOn" nil) list("drawAxesOn" nil))
        ok = errset(hiExportImage(?fileName strcat(file "_dark.png") ?window win
                ?width w ?height h ?windowProps props) t)
        unless( ok printf("[ERROR]: export %s_dark.png\n" file))
        ok = errset(hiExportImage(?fileName strcat(file ".png") ?window win
                ?width w ?height h ?windowProps props
                ?colorType 'biColor ?bgColor "white" ?fgColor "black") t)
        unless( ok printf("[ERROR]: export %s.png\n" file))
        printf("[INFO]: wrote %s.png\n" file)))

;; The window takes each view's aspect (within the 3200 x 2000 screen), so
;; the picture is the view and nothing else; it is exported at twice that.
procedure( nzShow(win box)
    let( (x0 y0 x1 y1 a ww wh)
        x0 = xCoord(car(box))  y0 = yCoord(car(box))
        x1 = xCoord(cadr(box))  y1 = yCoord(cadr(box))
        a = (x1 - x0) / (y1 - y0)
        if( a > 1.6 then ww = 3200  wh = round(3200 / a)
        else wh = 2000  ww = round(2000 * a))
        hiResizeWindow(win list(0:0 ww:wh))
        hiZoomIn(win list(x0:y0 x1:y1))
        list(2 * ww 2 * wh)))

let( (win sz bb)
    win = geOpen(?lib nzLib ?cell "nz_neuron" ?view "schematic" ?mode "r")
    bb = geGetEditCellView(win)->bBox
    sz = nzShow(win list((xCoord(car(bb)) - 0.4):(yCoord(car(bb)) - 0.4)
                         (xCoord(cadr(bb)) + 0.4):(yCoord(cadr(bb)) + 0.4)))
    nzExport(win "img/doc_nz_neuron_sch" car(sz) cadr(sz))
    foreach( v nzViews
        sz = nzShow(win cadr(v))
        nzExport(win strcat("img/doc_nz_neuron_sch_" car(v)) car(sz) cadr(sz))))
exit()

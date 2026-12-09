## Innovus: the report's pictures of the finished neuron macro - the whole
## block, each metal layer, the placement coloured by function (the same
## blocks as the report schematic, TCL/groups.tcl), each block zoomed, the
## clock net and the worst setup path. Run like `make snap`:
##   cd WORK_2PNR
##   xvfb-run -a -s "-screen 0 2200x2200x24" innovus -stylus -file ../TCL/report_snap.tcl
source ../TCL/config.tcl
source ../TCL/groups.tcl
set IMG ../LOG/report_img
file mkdir $IMG
read_db ../PNR/${DESIGN_NAME}_final
catch { set_layer_preference instanceName -is_visible 0 }

proc snap {name} {
    gui_redraw
    gui_write_picture $::IMG/${name}.png -format png -width 2000 -height 2000
    puts "\[INFO\]: wrote $::IMG/${name}.png"
}
proc metals {on} {
    foreach l {MET1 MET2 MET3 VIA1 VIA2} { catch { set_layer_preference $l -is_visible $on } }
}
proc only_layer {keep} {
    foreach l {MET1 MET2 MET3 VIA1 VIA2} {
        catch { set_layer_preference $l -is_visible [expr {$l eq $keep}] }
    }
}
# Union of the instances' boxes, grown by m um.
proc bbox_of {insts {m 4}} {
    set x0 1e9; set y0 1e9; set x1 -1e9; set y1 -1e9
    foreach b [get_db $insts .bbox] {
        lassign [string map {"{" "" "}" ""} $b] a b2 c d
        if {$a < $x0} {set x0 $a}; if {$b2 < $y0} {set y0 $b2}
        if {$c > $x1} {set x1 $c}; if {$d > $y1} {set y1 $d}
    }
    return [list [expr {$x0 - $m}] [expr {$y0 - $m}] [expr {$x1 + $m}] [expr {$y1 + $m}]]
}

# --- the blocks, coloured as the report schematic's frames ----------
array set colour {dec orange wreg royalblue breg cyan rd magenta gate green add red out yellow}
array set members {}
foreach i [get_db insts] {
    set n [get_db $i .name]
    if {[info exists nz_group($n)]} { lappend members($nz_group($n)) $i }
}
foreach g [array names members] { puts "\[INFO\]: block $g: [llength $members($g)] cells" }
proc colour_blocks {} {
    foreach g [array names ::members] {
        gui_highlight $::members($g) -color $::colour($g) -pattern solid
    }
}

# 1. Everything: cells, power ring and stripes, signal routing, pins.
gui_fit
snap ${DESIGN_NAME}_full
# 2. One layer at a time.
foreach l {MET1 MET2 MET3} {
    only_layer $l
    snap ${DESIGN_NAME}_[string tolower $l]
}
metals 1
# 3. The placement, by block (metal hidden).
metals 0
colour_blocks
snap ${DESIGN_NAME}_blocks
# 4. Each block, zoomed, with its routing.
metals 1
foreach {g name} {wreg registers breg bias add adder gate gating rd readback dec decode out outregs} {
    gui_zoom -rect [bbox_of $members($g)]
    snap ${DESIGN_NAME}_zoom_${name}
}
gui_clear_highlight -all
# 5. A corner at high magnification: rails, cells, vias.
gui_zoom -rect {0 0 45 45}
snap ${DESIGN_NAME}_zoom_corner
gui_fit
# 6. The clock net, from its pin to every flop.
catch { gui_highlight [get_db nets clk_i] -color yellow -pattern solid }
catch { gui_highlight [get_db insts -if {.base_cell.is_sequential}] -color royalblue -pattern solid }
snap ${DESIGN_NAME}_clock_net
gui_clear_highlight -all
# 7. The worst setup path: its cells and nets.
if {[catch {
    set p [report_timing -collection -max_paths 1]
    set pins [get_db $p .timing_points.pin]
    set insts [lsort -unique [get_db [get_db $pins -if {.obj_type == pin}] .inst]]
    set nets [lsort -unique [get_db $pins .net]]
    gui_highlight $nets -color red -pattern solid
    gui_highlight $insts -color orange -pattern solid
    puts "\[INFO\]: worst path: [llength $insts] cells, slack [get_db $p .slack]"
    report_timing -max_paths 1 > $IMG/${DESIGN_NAME}_worst_path.txt
} msg]} { puts "\[WARN\]: worst path: $msg" }
snap ${DESIGN_NAME}_worst_path
gui_clear_highlight -all
exit

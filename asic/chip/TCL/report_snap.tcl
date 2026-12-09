## Innovus: the report's pictures of the finished chip - the whole die,
## each metal layer, the placement coloured by role (the ten neuron macros,
## the pad ring, the I2C target, the synchronisers, the hold-fix buffers,
## the clock tree, the glue logic), zooms on a macro, the core logic, a
## pad corner and the SDA pad, the clock tree and the worst setup path.
##   cd WORK_2PNR
##   xvfb-run -a -s "-screen 0 2200x2200x24" innovus -stylus -file ../TCL/report_snap.tcl
source ../TCL/config.tcl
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
proc bbox_of {insts {m 10}} {
    set x0 1e9; set y0 1e9; set x1 -1e9; set y1 -1e9
    foreach b [get_db $insts .bbox] {
        lassign [string map {"{" "" "}" ""} $b] a b2 c d
        if {$a < $x0} {set x0 $a}; if {$b2 < $y0} {set y0 $b2}
        if {$c > $x1} {set x1 $c}; if {$d > $y1} {set y1 $d}
    }
    return [list [expr {$x0 - $m}] [expr {$y0 - $m}] [expr {$x1 + $m}] [expr {$y1 + $m}]]
}

# --- roles -----------------------------------------------------------
set macros [get_db insts -if {.base_cell.name == nz_neuron}]
set pads   [get_db insts -if {.base_cell.base_class == pad}]
set std    [get_db insts -if {.base_cell.base_class == core && !.is_physical}]
array set members {i2c {} sync {} hold {} cts {} regs {} glue {}}
foreach i $std {
    set n [lindex [split [get_db $i .name] /] end]   ;# u_core/... -> the cell's own name
    if {[string match CTS_* $n]}                               { lappend members(cts) $i
    } elseif {[string match FE_PH* $n]}                       { lappend members(hold) $i
    } elseif {[string match u_i2c_* $n]}                      { lappend members(i2c) $i
    } elseif {[regexp {^(pix_s|rst_sync)} $n]}                { lappend members(sync) $i
    } elseif {[get_db $i .base_cell.is_sequential]}           { lappend members(regs) $i
    } else                                                    { lappend members(glue) $i }
}
puts "\[INFO\]: [llength $macros] macros, [llength $pads] pad cells"
foreach g [array names members] { puts "\[INFO\]: $g: [llength $members($g)] cells" }
set palette {purple purple purple purple purple purple purple purple purple purple}   ;# one colour: the report labels them
proc colour_roles {} {
    set k 0
    foreach m [lsort -command {apply {{a b} {string compare [get_db $a .name] [get_db $b .name]}}} $::macros] {
        gui_highlight $m -color [lindex $::palette $k] -pattern solid
        incr k
    }
    gui_highlight $::pads -color gray -pattern solid
    array set c {i2c orange sync yellow hold white cts cyan regs royalblue glue green}
    foreach g [array names ::members] {
        if {[llength $::members($g)]} { gui_highlight $::members($g) -color $c($g) -pattern solid }
    }
}

# 1. The whole die.
gui_fit
snap ${DESIGN_NAME}_full
foreach l {MET1 MET2 MET3} {
    only_layer $l
    snap ${DESIGN_NAME}_[string tolower $l]
}
metals 0
colour_roles
snap ${DESIGN_NAME}_roles
metals 1
gui_clear_highlight -all
# 2. Zooms: one neuron macro, the core logic, a pad corner, the SDA pad.
set m0 [lindex $macros 0]
foreach m $macros { if {[string match {*g_neuron?0?.u_neuron} [get_db $m .name]]} { set m0 $m } }
gui_zoom -rect [bbox_of $m0 30]
snap ${DESIGN_NAME}_zoom_macro
set core_std [concat $members(i2c) $members(regs) $members(glue) $members(sync)]
gui_zoom -rect [bbox_of $core_std 10]
metals 0
colour_roles
snap ${DESIGN_NAME}_zoom_core_roles
metals 1
gui_clear_highlight -all
snap ${DESIGN_NAME}_zoom_core
lassign [string map {"{" "" "}" ""} [get_db designs .bbox]] dx0 dy0 dx1 dy1
gui_zoom -rect [list $dx0 $dy0 [expr {$dx0 + 450}] [expr {$dy0 + 450}]]
snap ${DESIGN_NAME}_zoom_corner
set sda ""
foreach p $pads { if {[string match *u_pad_sda [get_db $p .name]]} { set sda $p } }
if {$sda ne ""} {
    gui_zoom -rect [bbox_of $sda 20]
    snap ${DESIGN_NAME}_zoom_pad_sda
}
# 3. The clock tree: the clock net and its buffers.
gui_fit
catch { gui_highlight [get_db nets -if {.is_clock}] -color yellow -pattern solid }
catch { gui_highlight $members(cts) -color cyan -pattern solid }
snap ${DESIGN_NAME}_clock_tree
gui_clear_highlight -all
# 4. The worst setup path.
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

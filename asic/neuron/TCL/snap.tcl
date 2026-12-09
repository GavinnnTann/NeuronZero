## Innovus: pictures of the finished neuron layout, for the README and reports.
## Runs with the GUI on a virtual display (make snap, under xvfb-run).
source ../TCL/config.tcl
file mkdir ../LOG/img
read_db ../PNR/${DESIGN_NAME}_final
catch { set_layer_preference instanceName -is_visible 0 }

proc snap {name} {
    gui_fit
    gui_redraw
    gui_write_picture ../LOG/img/${name}.png -format png -width 1400 -height 1400
    puts "\[INFO\]: wrote ../LOG/img/${name}.png"
}

# Everything: cells, power ring, signal and clock routing, pins.
snap ${DESIGN_NAME}_layout
# Cells only: hide the metal so the placement shows.
foreach l {MET1 MET2 MET3 VIA1 VIA2} { catch { set_layer_preference $l -is_visible 0 } }
snap ${DESIGN_NAME}_placement
foreach l {MET1 MET2 MET3 VIA1 VIA2} { catch { set_layer_preference $l -is_visible 1 } }
# The clock tree on its own.
catch { gui_highlight [get_db nets clk_i*] -color yellow }
catch { gui_show_clock_tree }
snap ${DESIGN_NAME}_clock
exit

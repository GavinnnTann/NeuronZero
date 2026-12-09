# Quantus: parasitics of the neuron macro, from the PVS LVS run (svdb), with
# the AMS C35B3 typical QRC technology (qrc_tech: see run_pex.sh) - every wire's resistance, and its
# capacitance to ground and to its neighbours - as a DSPF netlist for Spectre.
# Laid out after Quantus's own transistor-level example
# (share/extraction/examples/Quantus_transistor_nonFINFET.ccl).
capacitance -decoupling_factor 1.0 -ground_net "VSS"
extract -selection "all" -type "rc_coupled"
extraction_setup -net_name_space "SCHEMATIC"
filter_cap -exclude_self_cap "true" -exclude_floating_nets "true"
input_db -type pvs -directory_name "../lvs/svdb" -hierarchy_delimiter "/" -run_name "nz_neuron"
output_db -type dspf -device_finger_delimiter "@" -busbit_delimiter "<>" \
    -disable_instances false -hierarchy_delimiter "/" \
    -include_cap_model "false" -include_parasitic_cap_model "comment" \
    -include_parasitic_res_model "comment" -include_res_model "false" -sub_node_char "#"
output_setup -directory_name "." -file_name "nz_neuron_rc.dspf" \
    -net_name_space "SCHEMATIC" -temporary_directory_name "qrc_tmp"
process_technology -technology_directory "qrc_tech"
distributed_processing -multi_cpu 8
log_file -file_name "quantus.log"

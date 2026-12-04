# Run from the directory containing pins.lef and input.def.
set pdk [file join $::env(PDK_ROOT) gf180mcuD]
read_lef [file join $pdk libs.ref gf180mcu_fd_sc_mcu7t5v0 techlef gf180mcu_fd_sc_mcu7t5v0__nom.tlef]
read_lef pins.lef
read_def input.def
set_thread_count 8
set_routing_layers -signal Metal1-Metal3 -clock Metal1-Metal3
global_route -guide_file global.guide -allow_congestion -congestion_iterations 30
detailed_route -output_drc markers.rpt -droute_end_iter 20 -verbose 1
write_def routed.def

# OpenROAD emits trailing spaces on RECT extensions. Store a canonical text DEF.
set input [open routed.def r]
set content [read $input]
close $input
set output [open routed.def w]
puts -nonewline $output [regsub -all -line {[ \t]+$} $content {}]
close $output

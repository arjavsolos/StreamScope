# vivado -mode batch -source fpga/project.tcl -tclargs ?part?
set root [file dirname [file dirname [file normalize [info script]]]]
set part [lindex $argv 0]
if {$part eq ""} {set part xc7z010clg400-1}
if {![regexp {^[a-zA-Z0-9_-]+$} $part]} {error "Invalid FPGA part"}
set top stream_selftest
set sources [list rtl/axis_monitor.sv examples/stream_selftest.sv]
source [file join $root fpga manifest.tcl]
switch -- [lindex $argv 1] {
    trace - trace-dry {set top streamscope_trace; set sources $trace_files}
    "" - dry - selftest {}
    default {error "Expected trace or selftest"}
}
set out [file join $root build vivado $part $top]
set paths {}
foreach src $sources {
    set path [file join $root $src]
    if {![file isfile $path]} {error "Missing $src"}
    lappend paths $path
}
if {[string match *dry [lindex $argv 1]]} {
    puts [list $top $part $paths]
    return
}
create_project -force streamscope $out -part $part
add_files -norecurse $paths
set_property top $top [current_fileset]
update_compile_order -fileset sources_1
set xdc [file join $root fpga core.xdc]
add_files -fileset constrs_1 -norecurse $xdc
# Run explicitly in memory so no I/O buffers or board pinout are assumed.
synth_design -mode out_of_context -top $top -part $part
if {[llength [get_clocks stream_clk]] != 1} {error "Missing clock"}
opt_design
place_design
route_design
report_route_status -file [file join $out routing.rpt]
report_utilization -hierarchical -file [file join $out utilization.rpt]
report_timing_summary -delay_type min_max -report_unconstrained -file [file join $out timing.rpt]
write_checkpoint -force [file join $out routed.dcp]
foreach delay {max min} {
    set p [get_timing_paths -delay_type $delay -max_paths 1]
    if {![llength $p] || [get_property SLACK $p] < 0} {error "$delay timing check failed"}
}

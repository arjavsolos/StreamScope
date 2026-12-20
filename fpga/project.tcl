# vivado -mode batch -source fpga/project.tcl -tclargs ?part?
set root [file dirname [file dirname [file normalize [info script]]]]
set part [lindex $argv 0]
if {$part eq ""} {set part xc7z010clg400-1}
if {![regexp {^[a-zA-Z0-9_-]+$} $part]} {error "Invalid FPGA part"}
set out [file join $root build vivado $part]
set top stream_selftest
set sources [list rtl/axis_monitor.sv examples/stream_selftest.sv]
set paths {}
foreach src $sources {
    set path [file join $root $src]
    if {![file isfile $path]} {error "Missing $src"}
    lappend paths $path
}
if {[lindex $argv 1] eq "dry"} {
    puts [list $top $part $paths]
    return
}
create_project -force streamscope $out -part $part
add_files -norecurse $paths
set_property top $top [current_fileset]
update_compile_order -fileset sources_1

set here [file dirname [file normalize [info script]]]
set argv [list "" dry]
source [file join $here project.tcl]
if {$top ne "stream_selftest" || [llength $paths]!=2 || $part ne "xc7z010clg400-1"} {error "Wrong default project"}
set argv [list "../bad" dry]
if {![catch {source [file join $here project.tcl]} err] || $err ne "Invalid FPGA part"} {error "Unsafe part"}
puts "PASS project manifest"
proc get_ports {port} {return $port}
proc create_clock {args} {
    if {$args ne "-name stream_clk -period 8.000 clk"} {error "Wrong timing constraint"}
    set ::clock_ok 1
}
source [file join $here core.xdc]
if {![info exists clock_ok]} {error "Missing clock"}
puts "PASS clock constraint"
set argv [list xc7z010clg400-1 trace-dry]
source [file join $here project.tcl]
if {$top ne "streamscope_trace" || [llength $paths]!=6} {error "Wrong IP manifest"}
puts "PASS trace manifest"
set argv [list "" dry]
source [file join $here package.tcl]
if {$sources ne $paths} {error "Package mismatch"}
puts "PASS package manifest"
set argv {}
if {![catch {source [file join $here zynq.tcl]} err] || ![string match "Supply*" $err]} {error "Must require a board"}
set argv {test:board:part:1.0 dry}
source [file join $here zynq.tcl]
if {[file tail $out] ne "test_board_part_1.0"} {error "Board output directory"}
puts "PASS board selection"

set here [file dirname [file normalize [info script]]]
set argv [list "" dry]
source [file join $here project.tcl]
if {$top ne "stream_selftest" || [llength $paths]!=2 || $part ne "xc7z010clg400-1"} {error "Wrong default project"}
set argv [list "../bad" dry]
if {![catch {source [file join $here project.tcl]} err] || $err ne "Invalid FPGA part"} {error "Unsafe part"}
puts "PASS project manifest"

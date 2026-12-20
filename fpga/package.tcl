# Run in a fresh Vivado batch process. Package a reusable, passive default.
set root [file dirname [file dirname [file normalize [info script]]]]
source [file join $root fpga manifest.tcl]
set part [lindex $argv 0]
if {$part eq ""} {set part xc7z010clg400-1}
set folder [file join $root build ip_repo streamscope_trace]
set sources {}
foreach src $trace_files {
    set path [file join $root $src]
    if {![file isfile $path]} {error "Missing $src"}
    lappend sources $path
}
if {[lindex $argv 1] eq "dry"} {return}
create_project -force pack_trace [file join $root build package] -part $part
add_files -norecurse $sources
set_property top streamscope_trace [current_fileset]
update_compile_order -fileset sources_1
ipx::package_project -root_dir $folder -vendor streamscope.local -library user -taxonomy /Debug_And_Verification -import_files -set_current true
set core [ipx::current_core]
set_property name streamscope_trace $core
set_property version 1.0 $core
set_property display_name {StreamScope AXI Stream Trace} $core
set_property supported_families {zynq Production} $core
set bus [ipx::get_bus_interfaces -of_objects $core -filter {BUS_TYPE_VLNV == xilinx.com:interface:aximm:1.0}]
if {[llength $bus]!=1 || [llength [ipx::get_port_maps -of_objects $bus]]!=19} {
    error "Expected one AXI4-Lite interface with all 19 signals"
}
set name [get_property NAME $bus]
ipx::associate_bus_interfaces -busif $name -clock clk $core
set map [ipx::get_memory_maps -of_objects $core]
if {![llength $map]} {set map [ipx::add_memory_map $name $core]}
set_property slave_memory_map_ref [get_property NAME $map] $bus
set block [ipx::get_address_blocks -of_objects $map]
if {![llength $block]} {set block [ipx::add_address_block regs $map]}
set_property range 4096 $block
set_property width 32 $block
set_property usage register $block
ipx::create_xgui_files $core
ipx::update_checksums $core
ipx::check_integrity $core
ipx::save_core $core
puts "Packaged $folder/component.xml"

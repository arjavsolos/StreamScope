# An isolated Zynq-7000 demo. Requires an installed, exact board preset.
set root [file dirname [file dirname [file normalize [info script]]]]
set board [lindex $argv 0]
if {![regexp {^[a-zA-Z0-9_.-]+:[a-zA-Z0-9_.-]+:[a-zA-Z0-9_.-]+:[a-zA-Z0-9_.-]+$} $board]} {
    error "Supply the exact board VLNV from get_board_parts"
}
set action [lindex $argv 1]
if {$action ni {dry design bitstream}} {error "Choose design or bitstream"}
set repo [file join $root build ip_repo]
set out [file join $root build zynq [string map {: _} $board]]
if {$action eq "dry"} {return}
if {![file isfile [file join $repo streamscope_trace component.xml]]} {error "Run package.tcl first"}
set preset [get_board_parts -quiet $board]
if {[llength $preset]!=1} {error "Install the exact board preset first"}
set part [get_property PART_NAME $preset]
if {![string match xc7z* $part]} {error "Requires a Zynq-7000 board"}
create_project -force demo $out -part $part
set_property board_part $board [current_project]
set_property ip_repo_paths [list $repo] [current_project]
update_ip_catalog
create_bd_design system
proc block {name ip} {
    return [create_bd_cell -type ip -vlnv [lindex [get_ipdefs xilinx.com:ip:$ip:*] end] $name]
}
proc wire_pins {from args} {
    foreach dest $args {connect_bd_net [get_bd_pins $from] [get_bd_pins $dest]}
}
set ps [block ps processing_system7]
apply_bd_automation -rule xilinx.com:bd_rule:processing_system7 -config {make_external "FIXED_IO, DDR" apply_board_preset "1" Master "Disable" Slave "Disable"} $ps
set_property -dict [list CONFIG.PCW_USE_M_AXI_GP0 1 CONFIG.PCW_EN_CLK0_PORT 1 CONFIG.PCW_EN_RST0_PORT 1 CONFIG.PCW_FPGA0_PERIPHERAL_FREQMHZ 125] $ps
set sc [block fabric smartconnect]
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1] $sc
set rst [block rst proc_sys_reset]
set_property CONFIG.C_EXT_RESET_HIGH 0 $rst
set tap [create_bd_cell -type ip -vlnv streamscope.local:user:streamscope_trace:1.0 trace]
set_property CONFIG.DEMO 1 $tap
foreach width {1 4 32} {
    set zero [block zero$width xlconstant]
    set_property -dict [list CONFIG.CONST_WIDTH $width CONFIG.CONST_VAL 0] $zero
}
set one [block locked xlconstant]
set_property CONFIG.CONST_VAL 1 $one
wire_pins locked/dout rst/dcm_locked
wire_pins zero1/dout trace/probe_valid trace/probe_ready trace/probe_last rst/mb_debug_sys_rst
wire_pins zero4/dout trace/probe_keep
wire_pins zero32/dout trace/probe_data
wire_pins ps/FCLK_CLK0 ps/M_AXI_GP0_ACLK fabric/aclk rst/slowest_sync_clk trace/clk
wire_pins ps/FCLK_RESET0_N rst/ext_reset_in
wire_pins rst/peripheral_aresetn fabric/aresetn trace/reset_n
connect_bd_intf_net [get_bd_intf_pins ps/M_AXI_GP0] [get_bd_intf_pins fabric/S00_AXI]
set axi [get_bd_intf_pins -of_objects $tap -filter {MODE == Slave}]
if {[llength $axi]!=1} {error "Missing trace bus"}
connect_bd_intf_net [get_bd_intf_pins fabric/M00_AXI] $axi
assign_bd_address -offset 0x43C00000 -range 4K -target_address_space [get_bd_addr_spaces ps/Data] [get_bd_addr_segs -of_objects $axi]
validate_bd_design
save_bd_design
set bd [get_files system.bd]
generate_target all $bd
add_files -norecurse [make_wrapper -files $bd -top]
set_property top system_wrapper [current_fileset]
update_compile_order -fileset sources_1
if {$action eq "bitstream"} {
    launch_runs impl_1 -to_step write_bitstream -jobs 2
    wait_on_run impl_1
    if {[get_property PROGRESS [get_runs impl_1]] ne "100%"} {error "Implementation failed"}
    open_run impl_1
    report_utilization -hierarchical -file [file join $out utilization.rpt]
    report_timing_summary -report_unconstrained -file [file join $out timing.rpt]
    foreach kind {max min} {
        set p [get_timing_paths -delay_type $kind -max_paths 1]
        if {![llength $p] || [get_property SLACK $p]<0} {error "Review $kind timing before use"}
    }
    write_hw_platform -fixed -include_bit -force -file [file join $out demo.xsa]
}

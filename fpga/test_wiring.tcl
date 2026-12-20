# Exercise the design path with a recording Tcl stub, without vendor tools.
set script [file join [file dirname [file normalize [info script]]] zynq.tcl]
set file_handle [open $script]
set code [read $file_handle]
close $file_handle
if {![info complete $code]} {error "Incomplete Tcl script"}
set tmp [file normalize [file join build stub-[pid]]]
if {[file exists $tmp]} {error "Stub directory in use"}
file mkdir [file join $tmp build ip_repo streamscope_trace]
close [open [file join $tmp build ip_repo streamscope_trace component.xml] w]
set argv {test:board:part:1.0 bitstream}
proc record {op args} {
    lappend ::calls [linsert $args 0 $op]
    if {$op eq "get_bd_intf_pins" && [lindex $args 0] eq "-of_objects"} {return trace/S_AXI}
    return [lindex $args end]
}
foreach op {
    get_board_parts create_project set_property current_project current_fileset
    update_ip_catalog create_bd_design create_bd_cell get_ipdefs apply_bd_automation
    connect_bd_net get_bd_pins connect_bd_intf_net get_bd_intf_pins
    assign_bd_address get_bd_addr_spaces get_bd_addr_segs validate_bd_design
    save_bd_design get_files generate_target add_files make_wrapper update_compile_order
    launch_runs wait_on_run get_runs open_run report_utilization report_timing_summary
    get_timing_paths write_hw_platform
} {interp alias {} $op {} record $op}
proc get_property {prop obj} {
    return [dict get {PART_NAME xc7z010clg400-1 PROGRESS 100% SLACK 0.1} $prop]
}
# Substitute only the source directory for this dry run.
set code [string map [list {[file dirname [file dirname [file normalize [info script]]]]} [list $tmp]] $code]
try {
    eval $code
    foreach dest {trace/clk fabric/aclk ps/M_AXI_GP0_ACLK rst/slowest_sync_clk} {
        if {[list connect_bd_net ps/FCLK_CLK0 $dest] ni $calls} {error "Missing clock for $dest"}
    }
    if {{connect_bd_net rst/peripheral_aresetn trace/reset_n} ni $calls} {error "Missing reset"}
    if {[lsearch -glob $calls {assign_bd_address -offset 0x43C00000 -range 4K *}]<0} {error "Address mismatch"}
    if {[lindex $calls end 0] ne "write_hw_platform"} {error "No export requested"}
    puts "PASS Tcl stub for Zynq wiring and export sequence"
} finally {
    file delete -force $tmp
}

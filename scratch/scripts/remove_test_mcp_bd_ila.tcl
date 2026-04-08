if {$argc < 1} {
    puts "Usage: remove_test_mcp_bd_ila.tcl <project.xpr>"
    exit 2
}

set project_path [file normalize [lindex $argv 0]]
open_project $project_path

if {![catch {set active_bd [current_bd_design]}] && $active_bd ne ""} {
    catch {close_bd_design $active_bd}
}

set sources_fs [get_filesets sources_1]
set wrapper_files [get_files -quiet */breathing_led_bd_wrapper.v]
if {[llength $wrapper_files] > 0} {
    catch {remove_files -fileset $sources_fs $wrapper_files}
}

set bd_files [get_files -quiet */breathing_led_bd.bd]
if {[llength $bd_files] > 0} {
    catch {remove_files -fileset $sources_fs $bd_files}
}

set_property top breathing_led_top $sources_fs
update_compile_order -fileset sources_1
close_project

puts "FPGA_MCP_REMOVE_TEST_MCP_BD_ILA_DONE"

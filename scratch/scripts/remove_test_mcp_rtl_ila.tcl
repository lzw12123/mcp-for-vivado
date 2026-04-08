if {$argc < 1} {
    puts "Usage: remove_test_mcp_rtl_ila.tcl <project.xpr>"
    exit 2
}

set project_path [file normalize [lindex $argv 0]]
set managed_wrapper_name "breathing_led_top_ila_wrapper"
set managed_wrapper_glob "*${managed_wrapper_name}.v"
set managed_ip_glob "*u_ila_leds*.xci"
set managed_dir [file normalize [file join [file dirname $project_path] "fpga_mcp_ila"]]

proc fpga_mcp_remove_from_fileset {fileset_name pattern} {
    set files [get_files -quiet $pattern]
    if {[llength $files] > 0} {
        catch {remove_files -fileset [get_filesets $fileset_name] $files}
    }
}

open_project $project_path

fpga_mcp_remove_from_fileset sources_1 $managed_wrapper_glob
fpga_mcp_remove_from_fileset sources_1 $managed_ip_glob

set sources_fs [get_filesets sources_1]
set_property top breathing_led_top $sources_fs
update_compile_order -fileset sources_1
close_project

if {[file exists $managed_dir]} {
    catch {file delete -force $managed_dir}
}

puts "FPGA_MCP_REMOVE_TEST_MCP_RTL_ILA_DONE"

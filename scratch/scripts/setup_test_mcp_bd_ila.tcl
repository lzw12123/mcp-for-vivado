if {[llength $argv] < 1} {
    error "Usage: setup_test_mcp_bd_ila.tcl <project_path>"
}

set project_path [file normalize [lindex $argv 0]]
set bd_name "breathing_led_bd"
set wrapper_name "${bd_name}_wrapper"
set ila_core_name "u_ila_leds"
set managed_wrapper_name "breathing_led_top_ila_wrapper"

proc fpga_mcp_remove_file_if_present {pattern} {
    set files [get_files -quiet $pattern]
    if {[llength $files] > 0} {
        catch {remove_files $files}
    }
}

open_project $project_path
update_compile_order -fileset sources_1

catch {close_bd_design [get_bd_designs $bd_name]}
fpga_mcp_remove_file_if_present "*${bd_name}.bd"
fpga_mcp_remove_file_if_present "*${wrapper_name}.v"
fpga_mcp_remove_file_if_present "*${wrapper_name}.sv"
fpga_mcp_remove_file_if_present "*${managed_wrapper_name}.v"
fpga_mcp_remove_file_if_present "*u_ila_leds*.xci"

create_bd_design $bd_name

set clk_port [create_bd_port -dir I -type clk -freq_hz 50000000 clk]
set rst_port [create_bd_port -dir I rst_n]
set led0_port [create_bd_port -dir O led0]
set led1_port [create_bd_port -dir O led1]
set led2_port [create_bd_port -dir O led2]

set module_cell [create_bd_cell -type module -reference breathing_led_top breathing_led_inst]

connect_bd_net $clk_port [get_bd_pins breathing_led_inst/clk]
connect_bd_net $rst_port [get_bd_pins breathing_led_inst/rst_n]
connect_bd_net $led0_port [get_bd_pins breathing_led_inst/led0]
connect_bd_net $led1_port [get_bd_pins breathing_led_inst/led1]
connect_bd_net $led2_port [get_bd_pins breathing_led_inst/led2]

set ila_vlnv [lindex [lsort [get_ipdefs -all xilinx.com:ip:ila:*]] end]
if {$ila_vlnv eq ""} {
    error "ILA IP definition not found."
}

create_bd_cell -type ip -vlnv $ila_vlnv $ila_core_name
set ila_cell [get_bd_cells $ila_core_name]
set_property -dict [list \
    CONFIG.C_MONITOR_TYPE {Native} \
    CONFIG.C_DATA_DEPTH {1024} \
    CONFIG.C_NUM_OF_PROBES {3} \
    CONFIG.C_PROBE0_WIDTH {1} \
    CONFIG.C_PROBE1_WIDTH {1} \
    CONFIG.C_PROBE2_WIDTH {1}] $ila_cell

connect_bd_net $clk_port [get_bd_pins ${ila_core_name}/clk]
connect_bd_net [get_bd_pins breathing_led_inst/led0] [get_bd_pins ${ila_core_name}/probe0]
connect_bd_net [get_bd_pins breathing_led_inst/led1] [get_bd_pins ${ila_core_name}/probe1]
connect_bd_net [get_bd_pins breathing_led_inst/led2] [get_bd_pins ${ila_core_name}/probe2]

save_bd_design
validate_bd_design
generate_target all [get_files ${bd_name}.bd]
make_wrapper -files [get_files ${bd_name}.bd] -top -import
set_property top $wrapper_name [current_fileset]
update_compile_order -fileset sources_1

set bd_file [get_files ${bd_name}.bd]
set wrapper_file [get_files -quiet *${wrapper_name}.v]

puts "FPGA_MCP_BD_FILE:$bd_file"
puts "FPGA_MCP_WRAPPER_FILE:$wrapper_file"
puts "FPGA_MCP_ILA_CORE:$ila_core_name"
puts {FPGA_MCP_SETUP_TEST_MCP_BD_ILA_DONE}
close_project

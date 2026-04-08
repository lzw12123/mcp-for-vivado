set fpga_mcp_project_path [lindex $argv 0]
set fpga_mcp_reports_dir [lindex $argv 1]

if {$fpga_mcp_project_path eq ""} {
    error "Missing project path argument."
}
if {$fpga_mcp_reports_dir eq ""} {
    error "Missing reports directory argument."
}

set fpga_mcp_project_path [file normalize $fpga_mcp_project_path]
set fpga_mcp_reports_dir [file normalize $fpga_mcp_reports_dir]

file mkdir $fpga_mcp_reports_dir

open_project $fpga_mcp_project_path

catch {reset_run synth_1}
catch {reset_run impl_1}

launch_runs synth_1 -jobs 8
wait_on_run synth_1
open_run synth_1
report_timing_summary -file [file join $fpga_mcp_reports_dir synth_timing_summary.rpt]
report_utilization -file [file join $fpga_mcp_reports_dir synth_utilization_summary.rpt]

launch_runs impl_1 -to_step route_design -jobs 8
wait_on_run impl_1
open_run impl_1
report_timing_summary -file [file join $fpga_mcp_reports_dir impl_timing_summary.rpt]
report_utilization -file [file join $fpga_mcp_reports_dir impl_utilization_summary.rpt]

puts {FPGA_MCP_TEST_MCP_IMPL_REPORTS_DONE}

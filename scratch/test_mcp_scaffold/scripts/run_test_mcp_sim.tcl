set project_path [file normalize [lindex $argv 0]]
set sim_log [file normalize [lindex $argv 1]]

open_project $project_path
set_property top tb_breathing_led_top [get_filesets sim_1]
update_compile_order -fileset sim_1
launch_simulation -simset sim_1
run all

set fp [open $sim_log w]
puts $fp "SIM_DONE"
close $fp

close_sim
close_project
exit

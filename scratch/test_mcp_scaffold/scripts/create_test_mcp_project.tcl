set project_dir [file normalize [lindex $argv 0]]
file mkdir $project_dir
file mkdir [file join $project_dir rtl]
file mkdir [file join $project_dir tb]
file mkdir [file join $project_dir constraints]

create_project test_mcp $project_dir -force -part xc7z020clg400-2

add_files -norecurse [file join $project_dir rtl breathing_led_top.v]
add_files -fileset sim_1 -norecurse [file join $project_dir tb tb_breathing_led_top.v]
add_files -fileset constrs_1 -norecurse [file join $project_dir constraints breathing_led_top.xdc]

set_property top breathing_led_top [current_fileset]
set_property top tb_breathing_led_top [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
save_project_as test_mcp $project_dir
close_project
exit

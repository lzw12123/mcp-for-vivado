proc fpga_mcp_find_hw_target {selector} {
    set fpga_mcp_selector [string trim $selector]
    set fpga_mcp_targets [get_hw_targets]
    if {$fpga_mcp_selector eq ""} {
        if {[llength $fpga_mcp_targets] == 0} {
            return ""
        }
        return [lindex $fpga_mcp_targets 0]
    }
    foreach fpga_mcp_target $fpga_mcp_targets {
        set fpga_mcp_target_name ""
        catch {set fpga_mcp_target_name [get_property NAME $fpga_mcp_target]}
        if {[string first [string tolower $fpga_mcp_selector] [string tolower $fpga_mcp_target_name]] >= 0} {
            return $fpga_mcp_target
        }
    }
    return ""
}

proc fpga_mcp_find_hw_device {part_hint} {
    set fpga_mcp_part_hint [string tolower [string trim $part_hint]]
    foreach fpga_mcp_device [get_hw_devices] {
        set fpga_mcp_part ""
        catch {set fpga_mcp_part [string tolower [get_property PART $fpga_mcp_device]]}
        if {$fpga_mcp_part_hint eq "" || [string first $fpga_mcp_part_hint $fpga_mcp_part] >= 0} {
            return $fpga_mcp_device
        }
    }
    return ""
}

set fpga_mcp_hw_server_url [lindex $argv 0]
set fpga_mcp_device_part [lindex $argv 1]
set fpga_mcp_bit_path [file normalize [lindex $argv 2]]
set fpga_mcp_ltx_path [file normalize [lindex $argv 3]]

open_hw_manager
catch {close_hw_target}
catch {disconnect_hw_server [current_hw_server]}
catch {disconnect_hw_server}
connect_hw_server -url $fpga_mcp_hw_server_url
set fpga_mcp_hw_target [fpga_mcp_find_hw_target ""]
current_hw_target $fpga_mcp_hw_target
open_hw_target
set fpga_mcp_device [fpga_mcp_find_hw_device $fpga_mcp_device_part]
current_hw_device $fpga_mcp_device

puts "STEP:before_props"
puts "PROP_PROGRAM_BEFORE:[get_property PROGRAM.FILE $fpga_mcp_device]"
catch {puts "PROP_PROBES_BEFORE:[get_property PROBES.FILE $fpga_mcp_device]"}
catch {puts "PROP_FULL_PROBES_BEFORE:[get_property FULL_PROBES.FILE $fpga_mcp_device]"}
catch {refresh_hw_device $fpga_mcp_device}
puts "ILAS_BEFORE_REFRESH:[llength [get_hw_ilas]]"

set_property PROGRAM.FILE $fpga_mcp_bit_path $fpga_mcp_device
set_property PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device
catch {set_property FULL_PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device}
puts "STEP:after_set"
puts "PROP_PROGRAM_AFTER_SET:[get_property PROGRAM.FILE $fpga_mcp_device]"
catch {puts "PROP_PROBES_AFTER_SET:[get_property PROBES.FILE $fpga_mcp_device]"}
catch {puts "PROP_FULL_PROBES_AFTER_SET:[get_property FULL_PROBES.FILE $fpga_mcp_device]"}

program_hw_devices $fpga_mcp_device

puts "STEP:after_program_before_refresh"
catch {puts "PROP_PROBES_AFTER_PROGRAM:[get_property PROBES.FILE $fpga_mcp_device]"}
catch {puts "PROP_FULL_PROBES_AFTER_PROGRAM:[get_property FULL_PROBES.FILE $fpga_mcp_device]"}
puts "ILAS_AFTER_PROGRAM_BEFORE_REFRESH:[llength [get_hw_ilas]]"

refresh_hw_device $fpga_mcp_device
puts "STEP:after_refresh"
catch {puts "PROP_PROBES_AFTER_REFRESH:[get_property PROBES.FILE $fpga_mcp_device]"}
catch {puts "PROP_FULL_PROBES_AFTER_REFRESH:[get_property FULL_PROBES.FILE $fpga_mcp_device]"}
puts "ILAS_AFTER_REFRESH:[llength [get_hw_ilas]]"
foreach fpga_mcp_ila [get_hw_ilas] {
    catch {puts "ILA_NAME:[get_property CELL_NAME $fpga_mcp_ila]"}
}

close_hw_target
disconnect_hw_server
close_hw_manager
exit

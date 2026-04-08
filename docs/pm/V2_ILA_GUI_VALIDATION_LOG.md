# V2 ILA GUI Validation Log

## Scope
- Board: 正点原子领航者 Zynq7020
- JTAG target: `210512180081`
- FPGA device: `xc7z020`
- Vivado: `2025.2`

## Upstream Hardware Status
- Toolchain-side ILA bitstream closure is complete.
- Reference result:
  - [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)
- Confirmed hardware facts before this round:
  - `hw_server` healthy
  - `hw_target` healthy
  - FPGA device healthy
  - programmed image contains `hw_ila_count = 1`
  - ILA name detected by toolchain: `u_ila_0`

## Root Cause Recheck
- Previous GUI/session false negative came from refreshing the first `get_hw_devices` entry.
- On this board, `lindex [get_hw_devices] 0` is `arm_dap`, not `xc7z020`.
- That caused GUI/session validation to query `get_hw_ilas` in the wrong device context.

## Fix Applied In This Round
- Session-side navigation Tcl now:
  - explicitly resolves the FPGA device by `PART=xc7z020`
  - falls back only to the first non-`arm_dap` programmable device
  - calls `current_hw_device` on the resolved FPGA device
  - calls `refresh_hw_device` on the resolved FPGA device before `get_hw_ilas`
- `ila_capture_opened` navigation now additionally refreshes:
  - the active FPGA device
  - the resolved `hw_ila`
  - then runs `upload_hw_ila_data`
- Real-hardware validation script was aligned to the same device-selection logic.

## Real Hardware Validation On 2026-03-20
- Validation script:
  - [v2_ila_gui_hardware_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_gui_hardware_validation.py)
- Final result bundle:
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/688a6f07/v2_ila_gui_hardware_results.json)

## Final Discovery Result
- `hw_server` connected successfully.
- `hw_target` opened successfully.
- `get_hw_devices` returned:
  - `arm_dap`
  - `xc7z020`
- Active device selected by validation flow:
  - `active_device_part = xc7z020`
  - `active_device_name = xc7z020_1`
- `get_hw_ilas` result:
  - `ila_count = 1`
- Discovery-side warning:
  - the current device session does not have a probes file associated
  - Vivado reports:
    - `Unable to find Debug Probes file []`
    - `Mismatch between the design programmed into the device ... and the probes file(s)`
- Discovery-side capture probe attempt:
  - still reports a probes-file-related error in batch Hardware Manager
  - this is no longer an ILA-discovery failure

## GUI Session Result
- `ila_config_opened`
  - real GUI passed
  - status: `succeeded`
  - degraded: `false`
- `ila_capture_opened`
  - real GUI passed
  - status: `succeeded`
  - degraded: `false`
- Interpretation:
  - the session-side false negative has been fixed
  - `ila_capture_opened` is no longer blocked on “ILA not found”
  - current remaining warning is about probes-file association in the batch discovery path, not about GUI visible-step routing

## Semantics Check
- `visibility_error`
  - preserved
  - still produced on lost-session sync after process kill
- `degraded`
  - preserved
  - still paired with failed visibility sync when session is lost
- `partial_success`
  - preserved at orchestration layer
  - no semantic contract changed in this round
- `lost`
  - preserved
  - confirmed by killing the GUI process and re-probing the session

## Current Conclusion
- `V2-ILA-DEFECT-002` is fixed at GUI/session layer.
- `ila_config_opened` is now real-GUI verified.
- `ila_capture_opened` is now real-GUI verified.
- Remaining observation:
  - batch hardware discovery still warns about missing probes-file association
  - that warning should be tracked as a non-blocking risk unless later evidence shows it breaks GUI capture workflows

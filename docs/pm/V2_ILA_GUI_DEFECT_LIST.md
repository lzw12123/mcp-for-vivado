# V2 ILA GUI Defect List

## Current Status
- No open blocking GUI/session defect remains for ILA visible-step routing.
- `V2-ILA-DEFECT-002` is closed in this round.
- One non-blocking hardware/debug-file risk remains observed in batch discovery.

## Closed Items

### V2-ILA-BLOCKER-001
- Type: historical validation blocker
- Title: board image exposed no `hw_ila`, so real GUI ILA validation could not proceed
- Status: closed
- Reason:
  - toolchain-side closure now programs an image with `hw_ila_count = 1`
  - detected ILA instance: `u_ila_0`
- Evidence:
  - [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)

### V2-ILA-DEFECT-002
- Type: GUI/session-side validation defect
- Severity: P1
- Title: GUI hardware-validation flow refreshed the wrong hardware device and could report `get_hw_ilas = 0` after successful ILA download
- Status: closed
- Date closed: 2026-03-20
- Root cause:
  - GUI/session flow refreshed the first `get_hw_devices` entry
  - on this board that entry is `arm_dap`
  - the FPGA device `xc7z020` was not explicitly selected before `get_hw_ilas`
- Fix:
  - explicitly resolve the FPGA device by `PART=xc7z020`
  - select it with `current_hw_device`
  - refresh that FPGA device before `get_hw_ilas`
  - refresh the active FPGA device and the resolved `hw_ila` before `upload_hw_ila_data`
- Validation result after fix:
  - `ila_config_opened`: real GUI passed
  - `ila_capture_opened`: real GUI passed
- Evidence:
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/688a6f07/v2_ila_gui_hardware_results.json)

## Open Risks That Are Not Defects

### V2-ILA-RISK-001
- Type: non-blocking hardware/debug-file risk
- Title: batch Hardware Manager discovery warns that the programmed device has no associated probes file
- Status: open risk
- Observed behavior:
  - `get_hw_ilas` succeeds and returns `1`
  - batch-side `upload_hw_ila_data` warns that no probes file is associated with the programmed device
  - Vivado reports `Unable to find Debug Probes file []`
- Current impact:
  - does not block `ila_config_opened`
  - does not block `ila_capture_opened` in the GUI/session validation path
  - does not re-open `V2-ILA-DEFECT-002`
- Evidence:
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/688a6f07/v2_ila_gui_hardware_results.json)
- Suggested owner:
  - toolchain adapter engineer thread
- Suggested next step:
  - verify whether Vivado programming flow should explicitly associate the generated `.ltx` / probes file with the programmed device in Hardware Manager

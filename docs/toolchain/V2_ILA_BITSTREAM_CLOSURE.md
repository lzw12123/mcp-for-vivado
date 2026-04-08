# V2 Native ILA Bitstream Closure

## 1. Scope
- This document records the minimal v2 toolchain-side closure for getting a real `hw_ila` onto hardware.
- It does not change v1 MCP methods, orchestration confirmation semantics, or GUI visible-step routing.
- It focuses on one deterministic path:
  - generate minimal RTL
  - create Native ILA IP
  - implement
  - generate `.bit` and `.ltx`
  - program hardware

## 2. Chosen Strategy
- ILA insertion method:
  - Native RTL instantiation of a generated `ila` IP core
- Demo clock source:
  - `STARTUPE2.CFGMCLK`
- Minimal probed logic:
  - a free-running counter
- Why this path:
  - no PS software dependency
  - no board-specific I/O pin constraint dependency
  - deterministic first closure for a Zynq-7020 PL debug build

## 3. Adapter Entries
- `VivadoV2Adapter.generate_native_ila_demo_rtl(...)`
- `VivadoV2Adapter.create_native_ila_core(...)`
- `VivadoV2Adapter.generate_native_ila_bitstream(...)`
- `VivadoV2Adapter.program_hardware_device(...)`
- `VivadoV2Adapter.build_native_ila_minimal(...)`

## 4. Generated Artifacts
- RTL:
  - generated top module with `STARTUPE2` and counter probe
- Manifest:
  - `fpga_mcp_ila_manifest.json`
- IP metadata:
  - `ila_0.xci`
- Implementation outputs:
  - `.bit`
  - `.ltx`
- Reports:
  - `timing_summary.rpt`
  - `utilization_summary.rpt`
  - implementation `runme.log`

## 5. Real Validation Result
- Validation script:
  - [v2_ila_bitstream_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_bitstream_validation.py)
- Real result bundle:
  - [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)
- Key outcome:
  - bitstream generation succeeded
  - `.ltx` generation succeeded
  - programming `xc7z020` succeeded
  - post-program hardware discovery reported `hw_ila_count=1`
  - discovered ILA cell name: `u_ila_0`

## 6. Residual Risk
- `write_debug_probes` emitted a warning that the debug hub clock source could not be resolved to a valid source for `dbg_hub/clk`.
- Current observed impact:
  - does not block `.ltx` generation
  - does not block hardware discovery of `hw_ila`
- Possible downstream impact:
  - GUI capture review may still need confirmation with the session thread
- Likely next improvement if capture review is unstable:
  - switch from `STARTUPE2.CFGMCLK` to a board-known PL clock source with explicit timing metadata

## 7. Important Cross-Thread Finding
- After programming, the toolchain-side programming flow reports `hw_ila_count=1`.
- The existing GUI hardware validation script still reports `0`.
- Root cause identified during this round:
  - current GUI-side discovery flow refreshes the first hardware device returned by `get_hw_devices`
  - on this board the first device is `arm_dap`, not `xc7z020`
- This is recorded as a GUI/session-side follow-up defect, not a toolchain adapter defect.

## 8. Required Inputs For GUI Session Thread
- Bitstream:
  - [ila_demo_top.bit](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/ila_demo_project/v2_ila_demo.runs/impl_1/ila_demo_top.bit)
- Debug probes:
  - [ila_demo_top.ltx](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/ila_demo_project/v2_ila_demo.runs/impl_1/ila_demo_top.ltx)
- Toolchain evidence bundle:
  - [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)

## 9. Expected Next Step
- GUI session thread should re-run hardware ILA validation, but it must select and refresh the FPGA device `xc7z020`, not `arm_dap`, before calling `get_hw_ilas`.

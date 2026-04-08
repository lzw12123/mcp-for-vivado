# v2 Simulation-To-ILA Candidate Generation

## 1. Purpose
- This document freezes the minimal adapter-side rules for generating a replayable
  `simulation -> ila` candidate.
- The adapter still returns `AdapterOperationResult`.
- The adapter does not generate `ActionProposal`.
- The adapter only emits better evidence and a workflow-consumable candidate payload.

## 2. Stable Output Shape
`VivadoV2Adapter.run_simulation_minimal(...)` now embeds:

- `data.simulation_to_ila_debug.enabled`
- `data.simulation_to_ila_debug.ila_debug_candidates`
- `data.simulation_to_ila_debug.candidate_generation`

Each generated candidate currently carries:

- `candidate_id`
- `simulation_top`
- `testbench_path_or_name`
- `runtime_symptom_summary`
- `probe_mapping`
- `supported_trigger_kinds`
- `translation_mode`
- `summary`
- `hw_target_substring`
- `device_part`
- `reuse_existing_capture_config`
- `reuse_existing_ila_setup`
- `writes_debug_assets`
- `reconfigures_existing_capture`
- `risk_level`
- `symptom_signals`
- `generation_notes`

This shape is intentionally aligned with the current workflow-side
`request_data.cross_domain.simulation_to_ila_debug.ila_debug_candidates[*]`
expectation.

## 3. When The Adapter Generates A Candidate
The adapter only auto-generates a minimal ILA replay candidate when both conditions hold:

1. simulation evidence emits at least one trigger kind:
   - `simulation.functional_fail_reproducible`
   - `simulation.timing_suspect`
2. simulation findings also include at least one hardware-corroboration hint:
   - `hardware_corroboration_needed`
   - `runtime_only_symptom`

If either side is missing, the adapter returns:

- `enabled = false`
- `ila_debug_candidates = []`

## 4. Probe Mapping Auto-Generation Rules
The current minimal `probe_mapping` format remains a string list such as:

- `axi_awvalid->u_ila_0/probe0`

Generation order:

1. Prefer `SimulationMinimalSpec.signals`
   - normalize each signal name
   - drop obvious infrastructure-only names such as `clk`, `rst`, `rst_n`, `aclk`
   - prioritize suspicious symptom names containing tokens such as:
     - `stall`
     - `timeout`
     - `valid`
     - `ready`
     - `error`
     - `fail`
     - `state`
     - `latency`
     - `delay`
     - `cdc`
     - `handshake`
2. If no usable signals exist, fall back to `assertion_focus`
   - examples:
     - `timing_suspect -> timing_suspect_window`
     - `handshake_stall -> handshake_stall_window`
     - `functional_fail_reproducible -> reproducible_failure_window`
3. Map the first up to 4 inferred symptom labels onto:
   - `u_ila_0/probe0`
   - `u_ila_0/probe1`
   - ...

This is intentionally minimal. It does not claim the adapter has already solved
netlist-level probe binding into a user-owned ILA asset.

## 5. Runtime Symptom Summary Extraction
`runtime_symptom_summary` is synthesized from:

- trigger kind
- inferred symptom labels
- `simulation_top`
- `testbench_path_or_name`
- whether the symptom came from explicit signals or assertion-focus fallback

Examples:

- timing-like path:
  - "Corroborate the timing-like runtime symptom from tb_counter on hardware..."
- reproducible-failure path:
  - "Corroborate the reproducible failing behavior from tb_counter on hardware..."

The summary is kept short and directly reusable by workflow-generated
hardware-debug proposals.

## 6. Hardware Target And Device Hints
The adapter currently infers:

- `device_part`
- `hw_target_substring`

from `ProjectSummary.part` when possible.

Current rule:

- normalize the project part and collapse package/speed suffixes
- example:
  - `xc7z020clg400-1 -> xc7z020`

If this normalization fails, the adapter still emits evidence but marks the
candidate generation payload with manual-input gaps for hardware target context.

## 7. What Still Requires Manual Input
The adapter still does not solve:

- exact board-specific cable selection
- shared-hardware locking policy
- user-owned ILA asset rewrite permission
- netlist-accurate probe binding when simulation does not expose enough signal names
- target disambiguation when multiple hardware devices all satisfy the same substring

In these cases, the workflow may still enter:

- `requires_user_input`
- `requires_confirmation`

The adapter does not override that workflow decision.

## 8. Boundary With Workflow
- Adapter responsibility:
  - emit evidence
  - emit candidate payload
  - keep the shape stable
- Workflow responsibility:
  - select a single candidate
  - decide `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - generate `ActionProposal`

This preserves the frozen v2 cross-domain boundary.

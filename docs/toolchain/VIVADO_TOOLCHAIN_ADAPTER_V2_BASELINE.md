# Vivado Toolchain Adapter v2 Baseline

## 1. Scope
- This document records the first-round v2 bottom-layer adapter baseline.
- It extends the toolchain layer only.
- It does not modify v1 MCP methods, orchestration protocol, or GUI visible-step semantics.

## 2. Implemented This Round
### 2.1 Custom IP Minimal Closure
- Adapter entry: `VivadoV2Adapter.design_custom_ip_minimal(...)`
- Covered steps:
  - Generate parameterized RTL from structured spec
  - Auto-add basic clock/reset ports when absent
  - Write local manifest for auditability
  - Add generated RTL into Vivado project
  - Run minimal `ipx::package_project` packaging
  - Optional synthesis validation by reusing v1 `run_synthesis`
- Primary outputs:
  - `rtl_path`
  - `component_xml`
  - updated `project_summary`
  - optional synthesis metrics

### 2.2 Block Design Minimal Closure
- Adapter entries:
  - `create_block_design(...)`
  - `open_block_design(...)`
  - `save_block_design(...)`
  - `validate_block_design(...)`
  - `search_ip_catalog(...)`
  - `add_block_design_ip(...)`
  - `connect_block_design_interface(...)`
  - `connect_block_design_net(...)`
  - `assign_block_design_addresses(...)`
  - `generate_block_design_wrapper(...)`
  - `build_block_design_minimal(...)`
- Covered steps:
  - Create empty BD
  - Re-open existing BD
  - Add common IP by VLNV
  - Apply basic `CONFIG.*` properties
  - Connect interface nets and scalar nets
  - Assign addresses
  - Validate BD
  - Generate wrapper and add wrapper file back to project

### 2.3 Native ILA Bitstream Closure
- Adapter entries:
  - `generate_native_ila_demo_rtl(...)`
  - `create_native_ila_core(...)`
  - `generate_native_ila_bitstream(...)`
  - `program_hardware_device(...)`
  - `build_native_ila_minimal(...)`
- Covered steps:
  - Generate a minimal Native ILA demo top that uses `STARTUPE2.CFGMCLK`
  - Create a parameterized `ila` IP core and add it into the project
  - Run synthesis / implementation
  - Generate `.bit` and explicit `.ltx`
  - Program the target FPGA and report detected `hw_ila` count
- Primary outputs:
  - `rtl_path`
  - `xci_path`
  - `bitstream_path`
  - `ltx_path`
  - optional hardware-programming metadata

### 2.4 Simulation Minimal Closure And ILA Candidate Generation
- Adapter entry:
  - `run_simulation_minimal(...)`
- Covered steps:
  - validate simulation top and testbench reference
  - prepare simulation summary/log/waveform artifacts
  - generate formal post-design simulation coverage objects and ref-index payloads:
    - `simulation_context_inventory`
    - `coverage_inventory`
    - `coverage_proof`
    - companion refs / `*_by_ref` containers
  - formalize topology-aware coverage alignment fields inside the formal coverage objects:
    - `block_design_refs`
    - `functional_surface_refs`
    - `interface_surface_refs`
    - `interface_path_refs`
    - `bd_topology_refs`
    - `gap_codes`
    - `gap_families`
    - `alignment_strategy`
    - `alignment_confidence`
    - `oracle_contract_validation_ref`
    - `stimulus_contract_validation_ref`
  - generate minimal user-authored oracle / stimulus contract validation results:
    - `contract_validation_refs`
    - `contract_validations[*]`
    - `contract_validations_by_ref`
  - generate minimal user-authored oracle / stimulus content-level semantic validation atoms inside the same result objects:
    - `oracle_semantic_class`
    - `oracle_observation_scope`
    - `oracle_strictness`
    - `stimulus_semantic_class`
    - `stimulus_drive_scope`
    - `stimulus_determinism`
    - `semantic_validation_status`
    - `semantic_basis_ref`
    - `semantic_gap_codes`
  - generate minimal authored-content referent companion objects:
    - `referent_refs`
    - `authored_content_referents[*]`
    - `authored_content_referents_by_ref`
    - `oracle_referent_ref`
    - `stimulus_referent_ref`
  - classify simulation evidence into:
    - `functional_pass`
    - `functional_fail_reproducible`
    - `timing_suspect`
    - `hardware_corroboration_needed`
    - `runtime_only_symptom`
  - auto-generate a minimal `simulation_to_ila_debug` payload when simulation evidence indicates a hardware corroboration path
  - auto-generate a minimal `design_block_design_to_run_simulation` companion payload when coverage scope reaches integration/system level
  - emit machine-readable:
    - `oracle_hints`
    - `stimulus_hints`
    - `coverage_gap_analysis`
    - `target_alignment_hints`
- Primary outputs:
  - `summary_json`
  - `waveform_path`
  - `simulation_context_inventory_ref`
  - `coverage_inventory_ref`
  - `coverage_proof_refs`
  - `last_post_design_simulation_ref`
  - `post_design_functional_policy_ref`
  - `contract_validation_refs`
  - `simulation_to_ila_debug.enabled`
  - `simulation_to_ila_debug.ila_debug_candidates[*]`
  - `simulation_to_ila_debug.candidate_generation`
  - `design_block_design_to_run_simulation.enabled`
  - `design_block_design_to_run_simulation.simulation_candidates[*]`
  - `design_block_design_to_run_simulation.gap_analysis`
  - `design_block_design_to_run_simulation.target_alignment_hints`
  - topology-aware formal coverage inventory/proof fields for workflow/policy-side consumption without changing public API
  - minimal contract-validation results for workflow/policy-side consumption without freezing oracle/stimulus refs as public schema

### 2.5 Timing Minimal Closure And Design Candidate Generation
- Adapter entry:
  - `execute_timing_closure_minimal(...)`
- Covered steps:
  - execute minimal before/after implementation comparison
  - classify timing evidence into localized hotspot / constraint gap hints
  - auto-generate:
    - `timing_to_design_ip.design_ip_candidates[*]`
    - `timing_to_design_block_design.design_block_design_candidates[*]`
  - emit candidate-generation metadata for workflow-side confirmation/input decisions
- Primary outputs:
  - `comparison_json`
  - `timing_to_design_ip.enabled`
  - `timing_to_design_ip.design_ip_candidates[*]`
  - `timing_to_design_ip.candidate_generation`
  - `timing_to_design_block_design.enabled`
  - `timing_to_design_block_design.design_block_design_candidates[*]`
  - `timing_to_design_block_design.candidate_generation`

### 2.6 Reserved Stable Draft Interfaces
- Adapter entries:
  - `prepare_simulation_interface_draft(...)`
  - `prepare_ila_interface_draft(...)`
  - `prepare_timing_closure_interface_draft(...)`
  - `describe_reserved_v2_interfaces(...)`
- Purpose:
  - Freeze adapter-side input/output draft shape for later orchestration and MCP work
  - Keep room for architecture-thread decisions on risk boundary and AI parameter inference

## 3. Not Implemented This Round
- No automatic AXI4-Lite / AXI-Stream wrapper generation
- No automatic IP register map generation
- No automatic BD parameter inference beyond explicit `CONFIG.*` inputs
- No automatic simulation stimulus/assertion file synthesis
- No topology-aware ILA net binding into existing user debug assets
- No automatic capture-result-to-probe remapping feedback loop
- No topology-aware timing-to-design optimization synthesis beyond scaffold candidate generation
- No exact modified block-design region proof derived from design deltas or routed topology

## 4. Architectural Dependencies
- The following still depend on architecture-thread protocol finalization:
  - AI parameter inference request/response schema
  - richer simulation strategy inputs and summary schema beyond the current minimal closure
  - deeper ILA probe/trigger inference schema beyond the current replay candidate payload
  - stronger timing-to-design managed-scope proof semantics beyond the current adapter hints
  - timing-closure high-risk constraint confirmation semantics

## 5. Standard Object Alignment
- v2 minimal closure methods now embed frozen architecture objects into `AdapterOperationResult.data`:
  - `design_deltas`
  - `evidence_bundles`
- Formal mapping is documented in:
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- Simulation-to-ILA replay candidate generation rules are documented in:
  - [V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md)
- Simulation coverage object generation rules are documented in:
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
- Oracle / stimulus contract validation rules are documented in:
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
- Oracle / stimulus semantic validation rules are documented in:
  - [V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md)
- Authored-content referent freeze rules are documented in:
  - [V2_AUTHORED_CONTENT_REFERENT_FREEZE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md)
- Timing-to-design candidate generation rules are documented in:
  - [V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md)

## 6. Validation Strategy
- Unit tests use a fake Vivado runner to assert:
  - custom IP RTL generation and packaging artifacts
  - project source update after custom IP generation
  - BD create/open/save/validate lifecycle
  - BD wrapper generation
  - Native ILA RTL/IP/bitstream/download artifact generation
  - IP catalog search parsing
  - reserved v2 interface draft shape
  - `design_deltas` / `evidence_bundles` structural presence

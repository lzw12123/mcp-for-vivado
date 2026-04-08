# v2 Adapter Protocol Alignment

## 1. Purpose
- This document aligns the current v2 toolchain adapter baseline with the frozen architecture objects:
  - `DesignDelta`
  - `EvidenceBundle`
- The adapter outer shell remains `AdapterOperationResult`.
- The alignment is done by standardizing `AdapterOperationResult.data.design_deltas` and `AdapterOperationResult.data.evidence_bundles`.

## 2. Current Adapter-Side Contract
### 2.1 Outer Shell
- Adapter methods still return `AdapterOperationResult`.
- This is intentionally preserved to avoid breaking the current minimal closures and the v1-compatible runner stack.

### 2.2 New Embedded Standard Objects
- For v2 minimal closure methods, `data` now contains:
  - `design_deltas`: array of objects conforming to `design-delta.schema.json`
  - `evidence_bundles`: array of objects conforming to `evidence-bundle.schema.json`

### 2.3 Why This Shape
- The orchestration layer can begin consuming standard objects immediately.
- The adapter does not need to wait for MCP or workflow shell changes to start emitting auditable data.
- The migration path is incremental:
  - phase 1: `AdapterOperationResult + embedded standard objects`
  - phase 2: orchestration promotes them to workflow-level first-class refs

## 3. Custom IP Minimal Closure Mapping
Adapter method:
- `VivadoV2Adapter.design_custom_ip_minimal(...)`

### 3.1 DesignDelta Emission
- Delta 1: `target_domain=ip`, `change_type=generate`
  - Meaning:
    - generated RTL
    - generated manifest
- Delta 2: `target_domain=project`, `change_type=update`
  - Meaning:
    - generated RTL was added into the Vivado project sourceset
- Delta 3: `target_domain=ip`, `change_type=package`
  - Meaning:
    - `ipx::package_project` produced reusable IP metadata and repository entry

### 3.2 EvidenceBundle Emission
- Evidence 1: `domain=validation`
  - Summary:
    - custom IP generation and packaging completed
  - Artifacts:
    - RTL path
    - manifest path
    - `component.xml`
- Evidence 2: `domain=synthesis` when `validate_with_synthesis=True`
  - Summary:
    - optional synthesis check result for generated IP closure
  - Metrics:
    - `wns`
    - `tns`
    - `setup_violations`
  - Artifacts:
    - synthesis log
    - timing summary
    - utilization summary

## 4. Block Design Minimal Closure Mapping
Adapter method:
- `VivadoV2Adapter.build_block_design_minimal(...)`

### 4.1 DesignDelta Emission
- Delta 1: `target_domain=block_design`, `change_type=create`
  - Meaning:
    - base `.bd` container created
- Delta 2: `target_domain=block_design`, `change_type=insert`
  - Meaning:
    - IP instances inserted and optionally configured
- Delta 3: `target_domain=block_design`, `change_type=connect`
  - Meaning:
    - interface connections
    - net connections
    - address assignment
- Delta 4: `target_domain=project`, `change_type=generate`
  - Meaning:
    - wrapper generated and added back into project
  - Present only when wrapper generation is enabled

### 4.2 EvidenceBundle Emission
- Evidence 1: `domain=validation`
  - Summary:
    - BD minimal closure completed and `validate_bd_design` passed
  - Metrics:
    - IP count
    - interface connection count
    - net connection count
    - whether addresses were assigned
    - whether wrapper was generated
  - Artifacts:
    - `.bd` path
    - wrapper path if generated

## 5. Native ILA Bitstream Closure Mapping
Adapter method:
- `VivadoV2Adapter.build_native_ila_minimal(...)`

### 5.1 DesignDelta Emission
- Delta 1: `target_domain=ila_debug`, `change_type=generate`
  - Meaning:
    - generated minimal RTL top
    - generated ILA manifest
- Delta 2: `target_domain=project`, `change_type=update`
  - Meaning:
    - generated RTL was added into the project
    - generated ILA IP core metadata was added into the project
- Delta 3: `target_domain=ila_debug`, `change_type=insert`
  - Meaning:
    - built a bitstream that contains the Native ILA core
    - emitted explicit `.ltx` debug probes metadata

### 5.2 EvidenceBundle Emission
- Evidence 1: `domain=validation`
  - Summary:
    - Native ILA RTL and IP metadata generation completed
  - Artifacts:
    - RTL path
    - manifest path
    - `.xci`
- Evidence 2: `domain=synthesis`
  - Summary:
    - synthesis completed for the Native ILA closure
  - Metrics:
    - `wns`
    - `tns`
    - `setup_violations`
- Evidence 3: `domain=implementation`
  - Summary:
    - implementation and bitstream generation completed
  - Artifacts:
    - implementation log
    - timing summary
    - utilization summary
    - `.bit`
    - `.ltx`
- Evidence 4: `domain=ila` when hardware programming is requested
  - Summary:
    - target FPGA was programmed and `hw_ila` discovery was checked immediately afterward
  - Metrics:
    - `hw_ila_count`
  - Artifacts:
    - `.bit`
    - `.ltx`

## 6. What Should Become EvidenceBundle
### 6.1 Must Become EvidenceBundle
- Validation pass/fail outcomes
- Synthesis / implementation metrics used for later workflow decisions
- Generated artifact references that the next domain may consume
- Structured findings that may influence later confirmation or inference

### 6.2 Must Not Stay as Adapter-Private Output Only
- bare report paths
- bare log paths
- free-form summary strings without metrics/findings

## 7. Simulation Minimal Closure Mapping
Adapter method:
- `VivadoV2Adapter.run_simulation_minimal(...)`

### 7.1 DesignDelta Emission
- No `DesignDelta` is emitted in the current minimal simulation closure.
- Reason:
  - the adapter executes simulation and produces evidence/candidate data
  - it does not mutate design intent, project topology, IP packaging, or timing constraints in this step

### 7.2 EvidenceBundle Emission
- Evidence 1: `domain=simulation`
  - Summary:
    - simulation minimal closure completed and emitted structured runtime classification
  - Metrics:
    - `simulation_top`
    - `runtime`
    - `waveform_generated`
    - `signal_probe_count`
    - `assertion_focus_count`
    - `classification`
    - `simulation_to_ila_candidate_count`
    - `simulation_to_ila_auto_ready`
  - Findings:
    - `functional_bug`
    - `functional_fail_reproducible`
    - `timing_suspect`
    - `hardware_corroboration_needed`
    - `runtime_only_symptom`
  - Artifacts:
    - simulation log
    - simulation summary JSON
    - waveform when enabled

### 7.3 Embedded Candidate Payload
- `AdapterOperationResult.data.simulation_to_ila_debug` now carries:
  - `enabled`
  - `ila_debug_candidates`
  - `candidate_generation`
- This payload is intentionally shaped so orchestration can reuse it under:
  - `request_data.cross_domain.simulation_to_ila_debug`
- The adapter still does not emit `ActionProposal`.
- The adapter only emits replay-candidate data and supporting evidence.

### 7.4 Formal Coverage Object Emission
- `AdapterOperationResult.data` now also carries formal post-design simulation coverage context:
  - `simulation_context_inventory_ref`
  - `coverage_inventory_ref`
  - `coverage_proof_refs`
  - `last_post_design_simulation_ref`
  - `post_design_functional_policy_ref`
  - `simulation_context_inventories_by_ref`
  - `coverage_inventories_by_ref`
  - `coverage_proofs_by_ref`
  - `post_design_simulations_by_ref`
  - `post_design_functional_policies_by_ref`
- Companion compatibility fields are still projected:
  - `sim_top_ref`
  - `testbench_ref`
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - `coverage_scope`
  - `coverage_assessment_ref`
  - `used_testbench_ref`
- Conservative system-level companion hints are also projected:
  - `block_design_refs`
  - `interface_surface_refs`
  - `functional_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
  - `system_scope_notes`
- Machine-readable reentry companion payloads are also projected:
  - `design_block_design_to_run_simulation`
  - `oracle_hints`
  - `stimulus_hints`
  - `coverage_gap_analysis`
  - `target_alignment_hints`
- Phase-3 topology-aware formal fields are now embedded directly into the formal coverage objects, not only in companion payloads:
  - `CoverageInventory.block_design_refs`
  - `CoverageInventory.functional_surface_refs`
  - `CoverageInventory.interface_surface_refs`
  - `CoverageInventory.interface_path_refs`
  - `CoverageInventory.bd_topology_refs`
  - `CoverageProof.gap_codes`
  - `CoverageProof.gap_families`
  - `CoverageProof.block_design_refs`
  - `CoverageProof.functional_surface_refs`
  - `CoverageProof.interface_surface_refs`
  - `CoverageProof.interface_path_refs`
  - `CoverageProof.bd_topology_refs`
  - `CoverageProof.alignment_strategy`
  - `CoverageProof.alignment_confidence`
  - `CoverageProof.oracle_contract_validation_ref`
  - `CoverageProof.stimulus_contract_validation_ref`
- Contract-validation result objects are emitted alongside formal coverage refs:
  - `contract_validation_refs`
  - `contract_validations`
  - `contract_validations_by_ref`
- These contract-validation objects now also carry minimal semantic-validation atoms:
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_status`
  - `semantic_basis_ref`
  - `semantic_gap_codes`
- Authored-content referent companion objects are also emitted:
  - `referent_refs`
  - `authored_content_referents`
  - `authored_content_referents_by_ref`
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
- JSON artifacts are emitted for:
  - `simulation_context_inventory`
  - `coverage_inventory`
  - `coverage_proof`
  - `contract_validations`
  - `authored_content_referents`
  - `post_design_functional_policy`
  - `last_post_design_simulation`
  - `post_design_simulation_follow_up`
  - `coverage_gap_analysis`
- Detailed generation rules are documented in:
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md)
  - [V2_AUTHORED_CONTENT_REFERENT_FREEZE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md)

## 8. Timing Closure Minimal Closure Mapping
Adapter method:
- `VivadoV2Adapter.execute_timing_closure_minimal(...)`

### 8.1 DesignDelta Emission
- Delta 1: `target_domain=timing_closure`, `change_type=update`
  - Meaning:
    - generated timing patch
    - added patch into project constraints
    - reran implementation and captured comparison artifacts

### 8.2 EvidenceBundle Emission
- Evidence 1: `domain=timing`
  - Summary:
    - timing closure minimal closure completed with before/after comparison and localized-hotspot classification
  - Metrics:
    - before/after timing metrics
    - `improved`
    - `constraint_count`
    - `hotspot_scope`
    - `localized_target_count`
    - `ai_managed_target`
    - `user_owned_target`
    - `affects_external_interface`
    - `adds_external_ports`
    - `modifies_address_map`
    - `touches_clock_tree`
    - `touches_system_topology`
    - `requires_tradeoff_input`
    - `design_ip_candidate_count`
    - `design_block_design_candidate_count`
  - Findings:
    - `localized_hotspot`
    - `constraint_gap`
    - comparison warning when no timing improvement was observed
  - Artifacts:
    - timing patch
    - comparison JSON
    - before/after timing and utilization reports

### 8.3 Embedded Candidate Payloads
- `AdapterOperationResult.data.timing_to_design_ip` now carries:
  - `enabled`
  - `design_ip_candidates`
  - `candidate_generation`
- `AdapterOperationResult.data.timing_to_design_block_design` now carries:
  - `enabled`
  - `design_block_design_candidates`
  - `candidate_generation`
- These payloads are intentionally shaped so orchestration can reuse them under:
  - `request_data.cross_domain.timing_to_design_ip`
  - `request_data.cross_domain.timing_to_design_block_design`
- The adapter still does not emit `ActionProposal`.
- The adapter only emits timing evidence, scaffold candidates, and risk/scope hints.

## 9. Remaining Gap
- `ActionProposal` is not emitted by adapter in this round.
- Reason:
  - `ActionProposal` belongs to workflow planning and risk arbitration, which are orchestration responsibilities.
- Adapter only emits the executed change record and evidence record.

## 10. Downstream Expectation
- orchestration should consume:
  - `data.design_deltas`
  - `data.evidence_bundles`
- for the simulation-to-ILA path, orchestration can also directly consume:
  - `data.simulation_to_ila_debug.enabled`
  - `data.simulation_to_ila_debug.ila_debug_candidates`
  - `data.simulation_to_ila_debug.candidate_generation`
- for the timing-to-design path, orchestration can also directly consume:
  - `data.timing_to_design_ip.enabled`
  - `data.timing_to_design_ip.design_ip_candidates`
  - `data.timing_to_design_ip.candidate_generation`
  - `data.timing_to_design_block_design.enabled`
  - `data.timing_to_design_block_design.design_block_design_candidates`
  - `data.timing_to_design_block_design.candidate_generation`
- orchestration should not continue parsing v2 adapter free-form summaries to reconstruct audit trails.

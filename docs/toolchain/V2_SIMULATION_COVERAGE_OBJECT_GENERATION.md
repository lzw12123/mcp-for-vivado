# v2 Simulation Coverage Object Generation

## 1. Purpose
- This document freezes the toolchain-side minimal generation rules for:
  - `simulation_context_inventory`
  - `CoverageInventory`
  - `CoverageProof`
- The goal is to let workflow consume formal coverage refs first, instead of relying on manually prefilled semantic fields.
- The adapter still does not decide the next workflow action.
- The adapter only emits formal coverage objects, companion refs, and conservative hints.
- For system/block-design reentry, the adapter now also emits a machine-readable follow-up candidate payload.

## 2. Entry Point
- Adapter entry:
  - `VivadoV2Adapter.run_simulation_minimal(...)`

## 3. Generated Objects

### 3.1 `simulation_context_inventory`
- Generated from:
  - `SimulationMinimalSpec.simulation_top`
  - `SimulationMinimalSpec.testbench_path_or_name`
  - `SimulationMinimalSpec.runtime`
  - `SimulationMinimalSpec.mode`
  - `SimulationMinimalSpec.waveform`
  - `SimulationMinimalSpec.signals`
  - `SimulationMinimalSpec.assertion_focus`
- Stable fields now emitted:
  - `inventory_id`
  - `workflow_id`
  - `sim_top_ref`
  - `simulation_top`
  - `testbench_refs`
  - `default_testbench_ref`
  - `expected_behavior_refs`
  - `stimulus_mapping_refs`
  - `runtime`
  - `mode`
  - `waveform`
  - `signals`
  - `assertion_focus`
  - `updated_at`
- This object is the primary source for:
  - simulation entry
  - reusable testbench selection
  - default runtime / mode / assertion-focus inventory
  - downstream oracle/stimulus contract validation context

### 3.2 `CoverageInventory`
- Generated from:
  - inferred `sim_top_ref`
  - testbench inventory from the simulation spec
  - derived expected-behavior refs
  - derived stimulus-mapping refs
  - inferred supported coverage scopes
  - inferred block-design / integration surface hints
- Stable fields now emitted:
  - `inventory_id`
  - `workflow_id`
  - `sim_top_ref`
  - `testbench_refs`
  - `default_testbench_ref`
  - `expected_behavior_refs`
  - `stimulus_mapping_refs`
  - `supported_scopes`
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
  - `updated_at`

### 3.3 `CoverageProof`
- Generated from:
  - inferred target object refs
  - inferred primary coverage scope
  - selected testbench ref
  - derived expected-behavior ref
  - derived stimulus-mapping ref
  - conservative proof-strength heuristics
  - inferred block-design / functional-surface / interface-surface context
- Stable fields now emitted:
  - `coverage_proof_id`
  - `workflow_id`
  - `target_domain=simulation`
  - `target_object_refs`
  - `coverage_scope`
  - `testbench_ref`
  - `sim_top_ref`
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - `proof_source=adapter_reported`
  - `proof_strength`
  - `gaps`
  - `gap_codes`
  - `gap_families`
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
  - `alignment_strategy`
  - `alignment_confidence`
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
  - `validated_at`

## 4. Minimal Derivation Rules

### 4.1 `probe_mapping` Is Not Part Of Coverage Objects
- This round does not mix simulation-to-ILA probe inference into coverage-proof objects.
- `probe_mapping` still belongs to `simulation_to_ila_debug`.
- Coverage objects only provide the formal reentry context needed by post-design simulation follow-up.

### 4.2 `expected_behavior_ref`
- Derived as a stable family of refs, not only a single token:
  - unit/interface scoped:
    - `oracle:{simulation_top_token}:{behavior_or_surface_token}`
  - integration scoped:
    - `oracle:integration:{project_token}:{functional_surface_token}`
  - system scoped:
    - `oracle:system:{project_token}:{functional_surface_token}`
- `functional_surface_token` priority:
  1. inferred functional surfaces
  2. otherwise inferred interface surfaces
  3. otherwise fallback behavior token
- The first ref becomes the `CoverageProof.expected_behavior_ref`.

### 4.3 `stimulus_mapping_ref`
- Derived with the same family logic as `expected_behavior_ref`:
  - `stimulus:{simulation_top_token}:{behavior_or_surface_token}`
  - `stimulus:integration:{project_token}:{functional_surface_token}`
  - `stimulus:system:{project_token}:{functional_surface_token}`
- The first ref becomes the `CoverageProof.stimulus_mapping_ref`.

### 4.4 `coverage_scope`
- Inferred conservatively:
  - `system_testbench` when simulation/testbench names imply system-level context
  - `integration_testbench` when names imply subsystem/integration context or block-design sources are present
  - `interface_surface` when explicit interface-like simulation signals are supplied and no broader system/integration signal is present
  - otherwise `unit_testbench`

### 4.5 `supported_scopes`
- Derived from the primary scope:
  - `interface_surface` also advertises `target_object` and `unit_testbench`
  - `integration_testbench` also advertises `interface_surface` and `target_object`
  - `system_testbench` also advertises `integration_testbench`, `interface_surface`, and `target_object`
  - `unit_testbench` also advertises `target_object`
  - if no interface surface can be inferred, `interface_surface` is removed from the advertised set for non-interface primary scopes

### 4.6 `target_object_refs`
- Emitted conservatively as:
  - `system:{project_token}` for integration/system scopes
  - `block_design:{bd_name}` for `.bd` sources declared in the Vivado project
  - `functional_surface:{surface_name}` when a minimal functional surface can be inferred
  - `interface_surface:{surface_name}` when interface-like signals can be inferred
  - `ip:{project.top}` when Vivado project top is known
  - `sim_top:{simulation_top}`
- This is stronger than the previous minimal proof because it adds coarse system / BD / surface targeting.
- Phase-3 extends this by adding channel-level interface-path refs and synthesized BD-topology refs.
- It is still not a full modified-object proof.

### 4.7 `block_design` / `functional_surface` / `interface_surface` / topology inference
- `block_design` refs:
  - parsed directly from `.xpr` source-file entries ending in `.bd`
- `interface_surface` refs currently supported:
  - `axi_mm`
  - `axi_stream`
  - `generic_handshake`
  - `interrupt`
  - `gpio`
  - `reset`
- `functional_surface` refs currently supported:
  - `control_plane`
  - `data_plane`
  - `event_plane`
  - `reset_sequence`
  - `observable_interface_behavior`
  - `block_design_integration`
  - `integration_stitching`
  - `system_orchestration`
- These are emitted as conservative companion fields in adapter payload:
  - `block_design_refs`
  - `interface_surface_refs`
  - `functional_surface_refs`
- `interface_path_refs` currently supported from simulation signal naming:
  - `interface_path:axi_mm.write_address`
  - `interface_path:axi_mm.write_data`
  - `interface_path:axi_mm.write_response`
  - `interface_path:axi_mm.read_address`
  - `interface_path:axi_mm.read_data`
  - `interface_path:axi_stream.master`
  - `interface_path:axi_stream.slave`
  - `interface_path:generic_handshake.transaction`
  - `interface_path:interrupt.delivery`
  - `interface_path:reset.distribution`
  - `interface_path:gpio.observation`
- `bd_topology_refs` are synthesized conservatively from:
  - `block_design_refs`
  - inferred `functional_surface_refs`
  - inferred `interface_path_refs`
- Example emitted refs:
  - `bd_topology:system:root`
  - `bd_topology:system:block_design_integration`
  - `bd_topology:system:axi_mm.write_address`

### 4.8 `proof_strength`
- `strong`
  - explicit simulation signals were supplied
- `moderate`
  - no explicit interface signals, but block-design context or assertion-focus labels still provide a scoped interpretation
- `weak`
  - neither signals nor assertion-focus labels are available, so the adapter falls back to `smoke_baseline`

### 4.9 `gaps`
- Conservatively populated when formal proof is incomplete, for example:
  - no signal inventory was supplied
  - expected behavior / stimulus mapping came from smoke fallback
  - no block-design source was found for a claimed integration/system scenario
  - integration/system scope fell back to naming heuristics instead of explicit interface surfaces
  - multiple block-design sources exist and ownership is still ambiguous
  - expected behavior / stimulus refs are adapter-derived placeholders, not validated user-authored system assets
  - scope is system-level and still lacks stronger downstream contract scoping
  - interface-path inventory is missing, so topology alignment falls back to surface-level inference
  - BD-topology refs could not be synthesized, so alignment remains coarse
  - surface-to-topology mapping is inferred rather than explicitly path-anchored

### 4.10 Phase-3 Topology-Aware Formalization
- `CoverageInventory` now carries topology-aware inventory fields directly:
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
- `CoverageProof` now carries machine-readable topology alignment fields directly:
  - `gap_codes`
  - `gap_families`
  - `alignment_strategy`
  - `alignment_confidence`
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
- Current stable `alignment_strategy` values:
  - `match_bd_topology_and_interface_paths`
  - `match_block_design_and_surface_refs`
- Current stable `alignment_confidence` values:
  - `strong`
  - `moderate`
  - `conservative`
- Current topology-aware `gap_codes` include:
  - `interface_path_inventory_missing`
  - `topology_alignment_coarse`
  - `surface_to_topology_inferred`

### 4.11 Oracle / Stimulus Contract Validation
- `run_simulation_minimal(...)` now also emits contract-validation results for:
  - `contract_kind=oracle`
  - `contract_kind=stimulus`
- These results remain internal/result-first and are not promoted to public MCP schema.
- `CoverageProof` references them through:
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
- Stable validation fields are documented in:
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
- Stable semantic-validation companion fields are documented in:
  - [V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md)
- Stable referent-normalization companion fields are documented in:
  - [V2_AUTHORED_CONTENT_REFERENT_FREEZE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md)
- Proof/workflow consumption remains indirect:
  - semantic atoms stay inside `contract_validations[*]`
  - proof only carries validation refs plus merged gap semantics
  - referent objects stay in companion payloads plus merged gap semantics

## 5. Companion Refs Also Emitted
- To support the existing ref-first workflow path, the adapter also emits:
  - `simulation_context_inventory_ref`
  - `coverage_inventory_ref`
  - `coverage_proof_refs`
  - `last_post_design_simulation_ref`
  - `post_design_functional_policy_ref`
- Companion payload containers also emitted:
  - `simulation_context_inventories_by_ref`
  - `coverage_inventories_by_ref`
  - `coverage_proofs_by_ref`
  - `contract_validations_by_ref`
  - `post_design_simulations_by_ref`
  - `post_design_functional_policies_by_ref`

## 6. System-Level Follow-Up Candidate
- `run_simulation_minimal(...)` now also emits:
  - `design_block_design_to_run_simulation`
- This is a companion payload, not a new public MCP method.
- It is intended to lower manual input for:
  - `design_block_design -> run_simulation`
- The adapter still does not decide whether workflow should auto-execute, confirm, ask for input, or block.

### 6.1 When Candidate Generation Is Enabled
- Enabled only when:
  - `coverage_scope` is `integration_testbench` or `system_testbench`
  - and at least one of the following exists:
    - `block_design_refs`
    - `functional_surface_refs`
    - `interface_surface_refs`
- Otherwise:
  - `enabled=false`
  - `candidate_generation.status=not_applicable`

### 6.2 Candidate Fields
- The generated candidate carries:
  - `simulation_top`
  - `testbench_path_or_name`
  - `coverage_scope`
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - `simulation_context_inventory_ref`
  - `coverage_inventory_ref`
  - `coverage_proof_refs`
  - `last_post_design_simulation_ref`
  - `post_design_functional_policy_ref`
  - `target_object_refs`
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `oracle_refs`
  - `stimulus_refs`
  - `gap_codes`
  - `gap_families`
  - `recommended_confirmation_gap_codes`
  - `recommended_blocked_gap_codes`
  - `target_alignment_mode`
  - `target_alignment_confidence`
  - `proof_strength`
  - `proof_source`
  - `risk_level`
- The candidate is reuse-only by design:
  - `translation_mode=rerun_existing_test`
  - `writes_user_assets=false`
  - `overrides_existing_test_assets=false`
  - `follow_up_class=post_design_functional_revalidation`

### 6.3 Oracle / Stimulus Hints
- Companion machine-readable hints are emitted under:
  - `oracle_hints`
  - `stimulus_hints`
- Each hint includes:
  - `ref`
  - `scope`
  - `source`
  - `confidence`
  - `surface_refs`
  - `summary`
- These hints are derived conservatively from:
  - inferred coverage scope
  - inferred functional/interface surfaces
  - presence or absence of explicit simulation signals
  - assertion-focus fallback state

### 6.4 Gap Analysis
- Companion machine-readable gap output is emitted under:
  - `coverage_gap_analysis`
- Stable fields:
  - `coverage_scope`
  - `proof_strength`
  - `gap_codes`
  - `gap_families`
  - `recommended_confirmation_gap_codes`
  - `recommended_blocked_gap_codes`
  - `notes`
- Current normalized gap families:
  - `scope_mapping`
  - `surface_mapping`
  - `system_contract`
  - `oracle_stimulus_derivation`
  - `other`
- This payload is meant for workflow/policy consumption later, but current workflow can already keep using formal `CoverageProof.gaps`.

### 6.5 Target Alignment Hints
- Companion machine-readable target-alignment output is emitted under:
  - `target_alignment_hints`
- Stable fields:
  - `alignment_strategy`
  - `mapping_quality`
  - `block_design_refs`
  - `functional_surface_refs`
  - `interface_surface_refs`
  - `interface_path_refs`
  - `bd_topology_refs`
  - `candidate_target_refs`
  - `notes`
- `mapping_quality` is conservative:
  - `strong` when BD-topology refs + interface-path refs + functional surfaces all exist
  - `moderate` when only part of the mapping is available
  - `conservative` when the adapter only has coarse scope evidence
## 7. JSON Artifact Emission
- `run_simulation_minimal(...)` now writes:
  - `simulation_context_inventory.json`
  - `coverage_inventory.json`
  - `coverage_proof.json`
  - `post_design_functional_policy.json`
  - `last_post_design_simulation.json`
  - `post_design_simulation_follow_up.json`
  - `coverage_gap_analysis.json`
  - `contract_validations.json`
- These files are returned as artifacts and can be used as audit evidence or future persistence inputs.

## 8. What Is Stable Now
- Stable:
  - ref ids
  - object shape for `CoverageInventory`
  - object shape for `CoverageProof`
  - simulation context inventory minimum fields
  - coarse block-design ref discovery from `.xpr`
  - coarse system/integration functional-surface inference
  - conservative proof strength and gap semantics
  - ref-index containers needed by workflow
  - machine-readable oracle/stimulus hints for system/integration reuse
  - machine-readable gap codes / families
  - machine-readable target-alignment hints
  - reuse-only system-level simulation follow-up candidate generation
  - minimal oracle/stimulus semantic atoms and semantic-validation status/gap outputs
  - minimal authored-content referent identity / scope / reuse / stability outputs

## 9. What Is Still Conservative
- Not yet stable enough for strong automation:
  - exact modified-IP targeting for coverage proof
  - exact modified block-design region targeting for coverage proof
  - multiple testbench prioritization beyond default single-entry selection
  - true coverage percentages / tool-specific score semantics
  - topology-aware expected-behavior extraction
  - deep user-authored oracle/stimulus content equivalence checking beyond minimal semantic atoms
  - public freeze of authored-content referent provenance
  - strong system-contract validation across multiple subsystems
  - exact block-design delta to functional-surface match without downstream workflow delta context

## 10. Workflow Consumption Contract
- The adapter does not mutate `WorkflowContext`.
- The adapter returns result data that can be promoted directly into workflow context or design intent:
  - root-level ref fields
  - root-level `*_by_ref` containers
  - compatibility semantic fields:
    - `sim_top_ref`
    - `testbench_ref`
    - `expected_behavior_ref`
    - `stimulus_mapping_ref`
    - `coverage_scope`
    - `coverage_assessment_ref`
    - `used_testbench_ref`
  - conservative system-level companion fields:
    - `block_design_refs`
    - `interface_surface_refs`
    - `functional_surface_refs`
    - `interface_path_refs`
    - `bd_topology_refs`
    - `system_scope_notes`
- This keeps the workflow side ref-first without requiring a new public MCP surface.
- Existing workflow can continue consuming:
  - the formal refs
  - the formal `CoverageProof.gaps`
- Future or internal workflow logic can additionally consume:
  - `design_block_design_to_run_simulation`
  - `oracle_hints`
  - `stimulus_hints`
  - `coverage_gap_analysis`
  - `target_alignment_hints`

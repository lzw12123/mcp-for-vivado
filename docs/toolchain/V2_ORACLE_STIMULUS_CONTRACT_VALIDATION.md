# v2 Oracle / Stimulus Contract Validation

## 1. Purpose
- This document freezes the toolchain-side minimal generation rules for user-authored oracle / stimulus contract validation.
- The goal is to let adapter output stable machine-readable validation results without:
  - changing v1 frozen interfaces
  - adding public MCP methods
  - promoting `expected_behavior_ref` / `stimulus_mapping_ref` out of semantic-freeze
- Content-level semantic parsing is now layered on top of the contract-validation object shape, but parser internals remain adapter-private.

## 2. Entry Point
- Adapter entry:
  - `VivadoV2Adapter.run_simulation_minimal(...)`

## 3. Frozen Minimal Result Model
- The adapter now emits two contract-validation results per simulation closure:
  - one for `contract_kind=oracle`
  - one for `contract_kind=stimulus`
- Stable fields:
  - `validation_ref`
  - `contract_ref`
  - `contract_kind`
  - `contract_source`
  - `contract_scope`
  - `binding_mode`
  - `validation_status`
  - `validation_basis_ref`
  - `validation_gap_codes`
- The same result objects now also carry semantic-validation companion fields:
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_status`
  - `semantic_basis_ref`
  - `semantic_gap_codes`

## 4. Stable Field Semantics

### 4.1 `contract_kind`
- Stable values emitted now:
  - `oracle`
  - `stimulus`

### 4.2 `contract_source`
- Stable values emitted now:
  - `user_authored`
  - `adapter_reported`
- `workflow_derived` remains reserved for later phases and is not emitted by the current adapter path.

### 4.3 `contract_scope`
- Derived conservatively from the active coverage scope:
  - `unit_testbench` / `interface_surface` -> `unit`
  - `integration_testbench` -> `integration`
  - `system_testbench` -> `system`

### 4.4 `binding_mode`
- Stable values emitted now:
  - `explicit_user_binding`
  - `inventory_singleton`
  - `candidate_selected`
  - `compatibility_fallback`
- Current interpretation:
  - `explicit_user_binding`
    - one user-authored contract file matches simulation/testbench/contract token strongly
  - `inventory_singleton`
    - one plausible user-authored contract exists, but binding still depends on filename/scope inference
  - `candidate_selected`
    - multiple user-authored candidates exist, or binding is not unique enough for explicit validation
  - `compatibility_fallback`
    - no user-authored contract was found; semantic-freeze ref remains compatibility-only

### 4.5 `validation_status`
- Stable values emitted now:
  - `validated`
  - `conservative`
  - `ambiguous`
  - `invalid`
- Current interpretation:
  - `validated`
    - unique strong user-authored contract candidate with aligned scope and explicit binding
  - `conservative`
    - user-authored contract exists but binding is inferred, or no user-authored contract exists and fallback is used
  - `ambiguous`
    - more than one plausible user-authored candidate exists and the adapter cannot freeze a unique winner
  - `invalid`
    - discovered user-authored contract scope conflicts with active revalidation scope

### 4.6 `validation_basis_ref`
- Stable basis refs emitted now:
  - `contract_file:{absolute-path}` when a user-authored file is used as the validation basis
  - `contract_ref:{semantic-freeze-ref}` when no user-authored file exists and the adapter falls back to compatibility mode
  - `contract_search:{kind}:{simulation_top}` when multiple user-authored candidates remain ambiguous

### 4.7 `validation_gap_codes`
- Stable codes emitted now:
  - `no_user_authored_contract_found`
  - `contract_ref_semantic_freeze`
  - `multiple_contract_candidates`
  - `binding_not_unique`
  - `contract_scope_mismatch`
  - `contract_binding_inferred`
  - `contract_content_unvalidated`

## 5. Discovery Boundary
- This round does not semantically parse oracle/stimulus file contents.
- The adapter only performs conservative discovery from:
  - project root
  - testbench directory
  - common verification folders:
    - `sim`
    - `simulation`
    - `tb`
    - `verification`
    - `contracts`
    - `oracle`
    - `stimulus`
- Current filename tokens:
  - oracle:
    - `oracle`
    - `expected`
    - `golden`
    - `reference`
    - `scoreboard`
  - stimulus:
    - `stimulus`
    - `vector`
    - `vectors`
    - `traffic`
    - `sequence`
    - `scenario`
    - `pattern`

## 5.1 Semantic Validation Boundary
- Content-level semantic validation is now available, but it remains layered after discovery/binding.
- Discovery/binding answers:
  - which user-authored file is the current best contract basis
  - whether that basis is explicit, inferred, ambiguous, or invalid
- Semantic validation answers:
  - what minimal semantic class / scope / strictness / determinism can be normalized from that content
  - whether semantic interpretation is `validated`, `conservative`, `ambiguous`, or `invalid`
- Detailed semantic rules are documented in:
  - [V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md)

## 6. How Results Flow Into Coverage Proof
- `CoverageProof` now carries:
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
- The adapter also emits:
  - `contract_validation_refs`
  - `contract_validations`
  - `contract_validations_by_ref`
- `validation_gap_codes` are merged into:
  - `CoverageProof.gaps`
  - `CoverageProof.gap_codes`
  - `CoverageProof.gap_families`
  - companion `coverage_gap_analysis`
- Referent-freeze companion outputs are documented in:
  - [V2_AUTHORED_CONTENT_REFERENT_FREEZE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md)

## 7. What Is Stable Now
- Stable:
  - contract validation object shape
  - conservative discovery of user-authored contract files by filename and scope hints
  - stable validation status classification
  - proof-visible validation refs
  - machine-readable contract gap codes

## 8. What Is Still Conservative
- Not stable enough for stronger automation:
  - exact equivalence between user-authored contract semantics and selected `expected_behavior_ref` / `stimulus_mapping_ref`
  - multi-contract ranking beyond minimal ambiguity handling
  - content-aware proof-strength boosting
  - exact content-level equivalence checking beyond the minimal semantic atoms frozen in phase-3

## 9. Workflow Consumption Boundary
- The adapter still does not decide workflow disposition.
- The adapter only emits auditable contract-validation results and proof-visible refs.
- Workflow / policy may consume:
  - `validation_status`
  - `validation_gap_codes`
  - `validation_basis_ref`
  - proof-attached validation refs
- This is intended to improve:
  - `design_ip -> run_simulation`
  - `design_block_design -> run_simulation`
- It does not by itself unfreeze public `expected_behavior_ref` / `stimulus_mapping_ref`.

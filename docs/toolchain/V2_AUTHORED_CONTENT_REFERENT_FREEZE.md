# v2 Authored-Content Referent Freeze

## 1. Purpose
- This document freezes the toolchain-side minimal referent normalization rules for user-authored oracle / stimulus assets.
- The goal is to let adapter emit stable authored-content referents without:
  - adding public MCP methods
  - promoting `expected_behavior_ref` / `stimulus_mapping_ref` out of semantic-freeze
  - freezing parser / normalization / merge / ranking implementation details

## 2. Entry Point
- Adapter entry:
  - `VivadoV2Adapter.run_simulation_minimal(...)`

## 3. Frozen Minimal Referent Result Model
- Referent results are emitted as companion objects alongside contract validation:
  - `authored_content_referents[*]`
  - `authored_content_referents_by_ref`
  - `referent_refs`
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
- Stable fields emitted now:
  - `referent_kind`
  - `referent_origin`
  - `referent_scope`
  - `referent_surface_refs`
  - `referent_reuse_mode`
  - `referent_stability`
  - `referent_basis_ref`
  - `referent_gap_codes`

## 4. Stable Referent Field Semantics

### 4.1 `referent_kind`
- Stable values emitted now:
  - `oracle_asset`
  - `stimulus_asset`

### 4.2 `referent_origin`
- Stable values emitted now:
  - `user_authored`
  - `inventory_registered`
  - `proof_selected`
  - `candidate_selected`
- Current interpretation:
  - `user_authored`
    - explicitly bound user-authored file is the current referent basis
  - `inventory_registered`
    - one user-authored file exists, but reuse still depends on inventory/proof context
  - `proof_selected`
    - no user-authored basis was found; the referent remains pinned by the current proof/semantic-freeze path
  - `candidate_selected`
    - more than one plausible authored-content candidate exists

### 4.3 `referent_scope`
- Derived conservatively from the active coverage / contract scope:
  - `unit`
  - `integration`
  - `system`

### 4.4 `referent_surface_refs`
- Emitted as conservative normalized surface refs.
- Priority:
  1. explicit semantic scope inferred from the authored content
  2. coverage-context interface surfaces
  3. coverage-context functional surfaces
- Current stable families:
  - `interface_surface:*`
  - `functional_surface:*`

### 4.5 `referent_reuse_mode`
- Stable values emitted now:
  - `direct_reuse`
  - `proof_pinned_reuse`
  - `candidate_reuse`
  - `compatibility_reuse`
- Current interpretation:
  - `direct_reuse`
    - explicit user-authored binding + validated semantic alignment
  - `proof_pinned_reuse`
    - singleton authored asset exists, but reuse still depends on proof-side inference
  - `candidate_reuse`
    - multiple authored candidates exist and reuse is not yet uniquely pinned
  - `compatibility_reuse`
    - fallback path still depends on semantic-freeze ref rather than authored content

### 4.6 `referent_stability`
- Stable values emitted now:
  - `stable`
  - `conservative`
  - `ambiguous`
  - `invalid`
- Current derivation:
  - `stable`
    - both contract validation and semantic validation are `validated`
  - `conservative`
    - referent remains usable, but reuse or surface alignment still depends on inference
  - `ambiguous`
    - referent identity or semantic interpretation is not unique enough
  - `invalid`
    - referent scope or semantic alignment conflicts with the active revalidation scope

### 4.7 `referent_basis_ref`
- Stable basis refs emitted now:
  - `contract_file:{absolute-path}`
  - `contract_ref:{semantic-freeze-ref}`
  - `contract_search:{kind}:{simulation_top}`
- The adapter prefers a semantic basis when content parsing exists; otherwise it falls back to the contract-validation basis.

### 4.8 `referent_gap_codes`
- Stable codes emitted now:
  - `referent_missing_user_authored_basis`
  - `referent_compatibility_only`
  - `referent_binding_inferred`
  - `referent_candidate_not_unique`
  - `referent_scope_mismatch`
  - `referent_surface_inferred`
  - `referent_surface_missing`
  - `referent_semantic_shallow`
  - `referent_semantic_ambiguous`
  - `referent_semantic_invalid`

## 5. How Referents Are Generated
- Referents are derived from already-frozen internal inputs:
  - contract-validation result
  - semantic-validation result
  - coverage scope context
- The adapter does not freeze the normalization trace itself.
- The adapter only freezes the normalized referent outcome.

## 6. How Outputs Flow Into Proof And Workflow
- Referent results are emitted as companion/internal data:
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
  - `referent_refs`
  - `authored_content_referents`
  - `authored_content_referents_by_ref`
- They are also merged into:
  - `CoverageProof.gaps`
  - `CoverageProof.gap_codes`
  - `CoverageProof.gap_families`
  - `coverage_gap_analysis`
- Workflow / policy can consume:
  - `referent_stability`
  - `referent_gap_codes`
  - `referent_basis_ref`
  - `referent_reuse_mode`
- The adapter still does not decide disposition.

## 7. What Is Stable Now
- Stable:
  - minimal referent object shape
  - conservative origin / scope / reuse-mode classification
  - surface normalization priority
  - stable / conservative / ambiguous / invalid referent stability mapping
  - machine-readable referent gap codes

## 8. What Is Still Conservative
- Not stable enough for stronger automation:
  - deep referent equivalence across multiple user-authored files
  - merge / ranking provenance freeze
  - public freeze of `expected_behavior_ref` / `stimulus_mapping_ref`
  - parser-private normalization trace or raw diagnostics exposure

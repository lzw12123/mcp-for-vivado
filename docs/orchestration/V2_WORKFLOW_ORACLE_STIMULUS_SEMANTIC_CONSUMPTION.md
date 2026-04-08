# FPGA MCP v2 Workflow Oracle / Stimulus Semantic Consumption

## 1. Scope

This note freezes the phase-3 orchestration-side consumption boundary for content-level semantic validation of user-authored oracle / stimulus assets.

This round does not:

- add public MCP methods
- modify frozen v1 interfaces
- promote `expected_behavior_ref` or `stimulus_mapping_ref` into public schema
- expose parser AST / IR / raw diagnostics / normalization trace as public contract

The goal is narrower:

- consume adapter-emitted semantic validation inside existing contract-validation payloads
- improve disposition stability on existing `design_ip -> run_simulation` and `design_block_design -> run_simulation` edges
- keep the new semantics internal to workflow result / provenance / event payloads

## 2. Consumed Inputs

Workflow now consumes the semantic fields below when available through the selected contract-validation objects:

- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`

The selected validation objects are still resolved through:

- `CoverageProof.oracle_contract_validation_ref`
- `CoverageProof.stimulus_contract_validation_ref`
- `design_intent.contract_validations`
- `design_intent.contract_validations_by_ref`

## 3. Runtime Consumption Model

Workflow extends the existing internal contract metadata with semantic summary and semantic gap buckets.

The semantic data is carried consistently through:

- `result_data.domain_transition.*`
- `action_proposal.payload.cross_domain_provenance.*`
- transition events that already emit `domain_transition`

The internal metadata now includes:

- per-kind semantic status
- per-kind semantic class / scope / strictness / determinism
- semantic basis refs
- aggregated semantic gap codes / families
- per-disposition semantic gap buckets

## 4. Disposition Rules

### 4.1 `blocked`

Workflow blocks simulation revalidation when semantic validation shows an explicit target conflict.

Current blocked triggers:

- `semantic_validation_status=invalid`
- `semantic_gap_codes` contains `semantic_scope_mismatch`
- semantic observation/drive scope conflicts with already selected target surface refs

### 4.2 `requires_user_input`

Workflow requires input when semantic interpretation is still not uniquely stable.

Current input triggers:

- `semantic_validation_status=ambiguous`
- `semantic_gap_codes` contains `semantic_multiple_class_candidates`
- `semantic_gap_codes` contains `semantic_binding_not_unique`

### 4.3 `requires_confirmation`

Workflow keeps or downgrades to confirmation when semantic reuse is plausible but still conservative.

Current confirmation triggers:

- `semantic_validation_status=conservative`
- `semantic_gap_codes` contains:
  - `semantic_content_unavailable`
  - `semantic_ref_semantic_freeze`
  - `semantic_scope_inferred_from_context`
  - `semantic_observation_scope_inferred_from_context`
  - `semantic_drive_scope_inferred_from_context`
  - `semantic_observation_scope_missing`
  - `semantic_drive_scope_missing`
  - `semantic_content_parse_shallow`
  - `semantic_strictness_unknown`
  - `semantic_determinism_unknown`
- `oracle_strictness` is `tolerant` or `advisory`
- `stimulus_determinism` is `bounded_nondeterministic` or `environment_dependent`

### 4.4 `auto_execute`

Workflow preserves the narrow auto-execute boundary only when semantic validation stays clean after the existing topology / contract / risk boundary is already satisfied.

That means:

- semantic validation is effectively `validated`
- semantic scope aligns with the selected target surfaces when those surfaces are known
- oracle strictness is not downgraded
- stimulus determinism is not downgraded
- existing topology-aware and contract-validation rules are still satisfied

## 5. Improved Paths

This round directly improves:

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

The main stability gains are:

- validated contract reuse no longer auto-passes when semantic meaning is still conservative
- semantic ambiguity now lands in `requires_user_input` instead of silently reusing an authored asset
- semantic scope conflicts now block revalidation instead of drifting between confirm and auto

## 6. What Still Does Not Safely Auto-Narrow

The following remain outside the safe auto boundary:

- `tolerant` oracle reuse
- `advisory` oracle reuse
- `bounded_nondeterministic` stimulus reuse
- `environment_dependent` stimulus reuse
- ambiguous multi-interpretation semantic parsing
- any path that is already confirmation-first because of topology-aware, asset-mutation, system-level, or contract-level policy factors

## 7. Internal Consistency

Content-level semantic validation stays internal and consistent across:

- selected workflow result
- generated next-action provenance
- transition events

This round intentionally does not expose:

- parser-specific semantic traces
- AST / IR
- raw diagnostics
- new public event types
- new public MCP methods

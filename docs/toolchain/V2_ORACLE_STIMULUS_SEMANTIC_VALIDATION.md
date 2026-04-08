# v2 Oracle / Stimulus Semantic Validation

## 1. Purpose
- This document freezes the toolchain-side minimal content-level semantic validation rules for user-authored oracle / stimulus assets.
- The goal is to let adapter emit stable semantic atoms and semantic-validation outcomes without:
  - adding public MCP methods
  - promoting parser AST / IR / normalization traces into public contract
  - breaking the existing semantic-freeze boundary of `expected_behavior_ref` / `stimulus_mapping_ref`

## 2. Entry Point
- Adapter entry:
  - `VivadoV2Adapter.run_simulation_minimal(...)`

## 3. Frozen Minimal Semantic Result Model
- Semantic validation is emitted inside the existing contract-validation objects.
- Stable semantic fields emitted now:
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_status`
  - `semantic_basis_ref`
  - `semantic_gap_codes`

## 4. Stable Semantic Atom Semantics

### 4.1 `oracle_semantic_class`
- Stable values emitted now:
  - `exact_match`
  - `predicate_check`
  - `scoreboard_compare`
  - `protocol_rule_check`
- Current derivation is conservative and token-driven across supported text-like formats:
  - `.json`
  - `.yaml` / `.yml`
  - `.txt`
  - `.csv`
  - `.sv` / `.svh` / `.v`
  - `.py`

### 4.2 `oracle_observation_scope`
- Stable values emitted now:
  - `interface_surface:axi_mm`
  - `interface_surface:axi_stream`
  - `interface_surface:interrupt`
  - `interface_surface:reset`
  - `functional_surface:control_plane`
  - `functional_surface:data_plane`
  - `functional_surface:event_plane`
- When content does not name a scope explicitly, the adapter may conservatively fall back to topology/surface context already derived for coverage proof.

### 4.3 `oracle_strictness`
- Stable values emitted now:
  - `strict`
  - `tolerant`
  - `advisory`

### 4.4 `stimulus_semantic_class`
- Stable values emitted now:
  - `vector_replay`
  - `transaction_sequence`
  - `scenario_trigger`
  - `traffic_profile`

### 4.5 `stimulus_drive_scope`
- Stable values emitted now:
  - `interface_surface:axi_mm`
  - `interface_surface:axi_stream`
  - `interface_surface:interrupt`
  - `interface_surface:reset`
  - `functional_surface:control_plane`
  - `functional_surface:data_plane`
  - `functional_surface:event_plane`

### 4.6 `stimulus_determinism`
- Stable values emitted now:
  - `deterministic`
  - `bounded_nondeterministic`
  - `environment_dependent`

## 5. Semantic Validation Status
- Stable values emitted now:
  - `validated`
  - `conservative`
  - `ambiguous`
  - `invalid`

### 5.1 `validated`
- Emitted when:
  - the user-authored contract binding is already strong enough
  - and semantic parsing finds a single stable class/scope interpretation
  - and no semantic gap remains

### 5.2 `conservative`
- Emitted when:
  - semantic content exists but parsing remains shallow
  - or semantic scope is inferred from coverage/surface context
  - or strictness / determinism cannot be frozen confidently

### 5.3 `ambiguous`
- Emitted when:
  - multiple semantic classes are simultaneously plausible
  - or multiple semantic scopes are simultaneously plausible
  - or contract binding itself is not unique enough to freeze semantic interpretation

### 5.4 `invalid`
- Emitted when:
  - semantic or contract scope conflicts with the active revalidation scope
  - the adapter treats this as a strong warning, not as workflow disposition by itself

## 6. Stable Semantic Gap Codes
- Stable codes emitted now:
  - `semantic_content_unavailable`
  - `semantic_ref_semantic_freeze`
  - `semantic_multiple_class_candidates`
  - `semantic_binding_not_unique`
  - `semantic_scope_mismatch`
  - `semantic_scope_inferred_from_context`
  - `semantic_observation_scope_inferred_from_context`
  - `semantic_drive_scope_inferred_from_context`
  - `semantic_observation_scope_missing`
  - `semantic_drive_scope_missing`
  - `semantic_content_parse_shallow`
  - `semantic_strictness_unknown`
  - `semantic_determinism_unknown`

## 7. Cross-Format Conservative Normalization
- The adapter intentionally does not freeze parser format internals.
- Current normalization boundary is:
  - load content as UTF-8 text with permissive fallback
  - lowercase and tokenize conservatively
  - classify by stable token families
  - emit only frozen semantic atoms and gap codes
- This means:
  - JSON, YAML, SV comments, TXT, CSV, and Python helper files can all contribute semantic hints
  - parser-specific AST/IR remains adapter-private

## 8. How Outputs Flow Into Proof And Workflow
- Semantic validation results are emitted through:
  - `contract_validations`
  - `contract_validations_by_ref`
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
- Referent-normalization companion results now also exist:
  - `authored_content_referents`
  - `authored_content_referents_by_ref`
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
- They are consumed indirectly by:
  - `CoverageProof.gaps`
  - `CoverageProof.gap_codes`
  - `CoverageProof.gap_families`
  - `coverage_gap_analysis`
- Workflow / policy can consume:
  - `semantic_validation_status`
  - `semantic_gap_codes`
  - `semantic_basis_ref`
- The adapter still does not decide disposition or confirmation policy.

## 9. What Is Stable Now
- Stable:
  - minimal semantic atom shape
  - conservative cross-format token normalization
  - validated / conservative / ambiguous / invalid status mapping
  - semantic gap code families that can be audited by policy later

## 10. What Is Still Conservative
- Not stable enough for stronger automation:
  - full oracle/stimulus content equivalence checking
  - parser AST / IR freeze
  - multi-file semantic merge or ranking beyond minimal ambiguity detection
  - content-aware promotion of proof strength
  - semantic alignment to exact modified design regions without downstream delta context
  - public freeze of authored-content referent identity / reuse provenance

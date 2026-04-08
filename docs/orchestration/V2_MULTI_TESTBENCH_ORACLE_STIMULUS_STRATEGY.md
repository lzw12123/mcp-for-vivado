# FPGA MCP v2 Referent-Aware Multi-Testbench / Oracle / Stimulus Strategy

## 1. Scope

This note freezes the phase-3 minimal internal strategy for choosing one reusable simulation context when more than one testbench / oracle / stimulus option exists and adapter-side contract validation, content-level semantic validation, and authored-content referent freeze are available.

This round still does not:

- add public MCP methods
- modify any frozen v1 interface
- freeze companion payload as public schema
- expand `WorkflowContext` top-level public fields
- lift `expected_behavior_ref` or `stimulus_mapping_ref` into new public schema
- freeze parser AST / IR / raw diagnostics / normalization trace as public contract

The goal is narrower:

- keep proof-first reusable simulation selection
- make proof / candidate arbitration proof-aware, contract-aware, semantic-aware, and referent-aware
- reduce conservative fallback and ambiguous semantic drift
- reduce referent-side conservative fallback and ambiguous authored-content drift
- make the chosen context auditable in workflow provenance

## 2. Strategy Boundary

The strategy is internal and reuse-only.

Workflow may select one reusable simulation context only from already-known refs or already-generated internal candidates:

- `CoverageProof`
- `simulation_context_inventory`
- `CoverageInventory`
- adapter-generated `design_block_design_to_run_simulation.simulation_candidates`
- existing `last_post_design_simulation` provenance
- legacy semantic fields only as compatibility fallback

Workflow still must not:

- generate new persistent testbench files
- generate new persistent oracle files
- generate new persistent stimulus files
- overwrite user-owned simulation assets

## 3. Fields That Now Participate

The following contract-validation fields formally participate in arbitration, not only downstream disposition:

- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`

Workflow consumes them through `contract_validations_by_ref`, proof-carried validation refs, and candidate-carried validation refs.

The following semantic-validation fields now also formally participate in arbitration:

- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`

Workflow consumes them through the same selected validation objects. They do not become public schema in this round.

The following authored-content referent fields now also formally participate in arbitration:

- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`

Workflow consumes them through `authored_content_referents`, `authored_content_referents_by_ref`, proof-carried referent refs, and candidate-carried referent refs. They also stay internal in this round.

## 4. Referent-Aware Proof Arbitration

### 4.1 Coverage proof ranking

When multiple `CoverageProof` refs are present, workflow ranks them using this stable order:

1. target alignment with the current design delta target
2. match to preferred reusable testbench refs
3. contract + semantic validation quality for the proof-backed oracle/stimulus pair
4. authored-content referent quality for the proof-backed oracle/stimulus pair
5. stronger `proof_strength`
6. scope rank appropriate for the edge
7. accepted scope membership for the current policy edge
8. more trustworthy `proof_source`
9. completeness of `testbench_ref` / `expected_behavior_ref` / `stimulus_mapping_ref`

Contract + semantic quality is derived from:

- how many of oracle / stimulus have validation records
- per-kind `validation_status`
- per-kind `semantic_validation_status`
- per-kind `binding_mode`
- per-kind `contract_source`
- per-kind `contract_scope`
- per-kind `oracle_semantic_class`
- per-kind `oracle_observation_scope`
- per-kind `oracle_strictness`
- per-kind `stimulus_semantic_class`
- per-kind `stimulus_drive_scope`
- per-kind `stimulus_determinism`
- presence of `validation_basis_ref`
- presence of `semantic_basis_ref`
- count and severity of `validation_gap_codes`
- count and severity of `semantic_gap_codes`
- per-kind `referent_kind`
- per-kind `referent_origin`
- per-kind `referent_scope`
- per-kind `referent_surface_refs`
- per-kind `referent_reuse_mode`
- per-kind `referent_stability`
- presence of `referent_basis_ref`
- count and severity of `referent_gap_codes`
- aggregate contract disposition for the proof-backed context
- aggregate semantic disposition for the proof-backed context
- aggregate referent disposition for the proof-backed context

### 4.2 Stable winner rule

If two proofs were previously tied except for contract, semantic, or referent quality, workflow may now stably choose the proof whose oracle/stimulus bindings are more validated, more semantically precise, and more stably frozen to authored content.

If top-ranked proofs still imply different reusable contexts after contract-aware ranking, workflow must return `requires_user_input`.

If one proof wins after ranking among multiple proof candidates, workflow still keeps the path confirmation-first through internal `selection_requires_confirmation`.

## 5. Referent-Aware Testbench / Candidate Arbitration

### 5.1 IP revalidation

For `design_ip -> run_simulation`, reusable testbench selection order remains:

1. explicit configured candidate or transition override
2. selected `CoverageProof.testbench_ref`
3. `simulation_context_inventory.default_testbench_ref`
4. `simulation_context_inventory.testbench_refs` only when singleton
5. `CoverageInventory.default_testbench_ref`
6. `CoverageInventory.testbench_refs` only when singleton
7. existing `last_post_design_simulation`
8. legacy semantic fallback when no ref-first context exists

The new proof-aware / contract-aware / semantic-aware effect on the IP path is:

- multi-proof arbitration now prefers the proof whose oracle/stimulus contracts are better validated, semantically stronger, and referent-stable
- the chosen proof then pins the testbench / oracle / stimulus reuse context more stably
- contract + semantic + referent validation then decide whether the selected proof-backed context is auto-safe, confirmation-first, input-gated, or blocked

### 5.2 Block-design revalidation

For `design_block_design -> run_simulation`, adapter-generated or request-provided simulation candidates are ranked using:

1. target alignment against block-design / functional-surface refs
2. match to `CoverageProof.testbench_ref`
3. match to `CoverageInventory.default_testbench_ref`
4. contract + semantic validation quality for the candidate-selected oracle/stimulus pair
5. authored-content referent quality for the candidate-selected oracle/stimulus pair
6. match to `CoverageProof.coverage_scope`
7. scope rank for the reusable candidate
8. stronger `proof_strength`
9. lower risk

This allows workflow to choose one block-design simulation candidate when candidates were previously tied except for contract, semantic, or referent quality.

If multiple candidates remain tied and still imply different reusable contexts, workflow returns `requires_user_input`.

If one candidate wins after arbitration, workflow selects it, but the path remains confirmation-first through `selection_requires_confirmation`.

## 6. Oracle / Stimulus Reuse Selection

Oracle and stimulus still use proof-first reuse semantics.

### 6.1 IP revalidation

Selection order for both `expected_behavior_ref` and `stimulus_mapping_ref` remains:

1. explicit transition override
2. selected `CoverageProof`
3. `last_post_design_simulation`
4. singleton inventory ref
5. legacy semantic fallback only when ref-first context is absent

Contract + semantic + referent validation now affect this path by determining whether the selected proof-backed oracle/stimulus pair is:

- stable enough to keep the proof winner
- confirmation-first because binding is conservative or inferred
- confirmation-first because semantic strictness or determinism is downgraded
- confirmation-first because referent reuse is compatibility-only or candidate-bound
- `requires_user_input` because binding or semantic interpretation is ambiguous
- `requires_user_input` because authored-content referent binding is not unique
- `blocked` because scope, semantic target alignment, or referent surface binding is invalid

Workflow does not silently skip a proof-backed oracle/stimulus pair in favor of legacy fallback merely because contract quality is weaker. The proof-first boundary stays intact.

### 6.2 Block-design revalidation

Selection order inside a reusable candidate remains:

1. candidate-explicit oracle / stimulus
2. selected `CoverageProof`
3. unique adapter hint, preferably one that matches the proof

Contract-aware + semantic-aware + referent-aware candidate arbitration now prefers the candidate whose oracle/stimulus bindings are more validated, more semantically precise, more directly reusable, and less ambiguous.

Hint-only selection remains allowed for internal reuse, but it forces confirmation-first.

## 7. Semantic + Referent States and Disposition

### 7.1 States that can support a stable winner

These semantic states can support stable winner selection:

- `semantic_validation_status=validated`
- oracle semantic class is explicit rather than missing
- oracle observation scope aligns with the selected target surface when known
- oracle strictness remains `strict`
- stimulus semantic class is explicit rather than missing
- stimulus drive scope aligns with the selected target surface when known
- stimulus determinism remains `deterministic`

These referent states can support stable winner selection:

- `referent_stability=stable`
- `referent_reuse_mode=direct_reuse`
- `referent_reuse_mode=proof_pinned_reuse`
- `referent_origin=user_authored`
- `referent_origin=proof_selected`
- referent scope aligns with the selected target domain
- referent surface refs align with the selected target surface when known
- `referent_basis_ref` is present
- `referent_kind` matches the expected contract kind

### 7.2 States that remain `requires_confirmation`

Workflow must keep or downgrade to `requires_confirmation` when:

- `semantic_validation_status=conservative`
- `oracle_strictness=tolerant`
- `oracle_strictness=advisory`
- `stimulus_determinism=bounded_nondeterministic`
- `stimulus_determinism=environment_dependent`
- `referent_stability=conservative`
- `referent_reuse_mode=compatibility_reuse`
- `referent_reuse_mode=candidate_reuse`
- `semantic_gap_codes` contain:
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
- `referent_gap_codes` contain:
  - `referent_missing_user_authored_basis`
  - `referent_compatibility_only`
  - `referent_binding_inferred`
- the winner came from multi-proof or multi-candidate arbitration

### 7.3 States that remain `requires_user_input`

Workflow must return `requires_user_input` when:

- `semantic_validation_status=ambiguous`
- `semantic_gap_codes` contain:
  - `semantic_multiple_class_candidates`
  - `semantic_binding_not_unique`
- `referent_stability=ambiguous`
- `referent_gap_codes` contain:
  - `referent_candidate_not_unique`
- multiple top-ranked proofs still imply different reusable contexts
- multiple top-ranked simulation candidates still imply different reusable contexts

### 7.4 States and gaps that block

Workflow must block when:

- `semantic_validation_status=invalid`
- `semantic_gap_codes` contain `semantic_scope_mismatch`
- `referent_stability=invalid`
- `referent_gap_codes` contain `referent_scope_mismatch`
- oracle observation scope or stimulus drive scope conflicts with the selected target surface
- referent surface refs conflict with the selected target surface

## 8. Paths That Benefit First

This round most directly improves:

- `design_ip -> run_simulation`
  - multi-proof arbitration now prefers the proof whose oracle/stimulus pair is referent-stable when contract and semantic quality are otherwise equivalent
  - divergent proof-backed contexts no longer drift on input order when one proof has materially stronger authored-content grounding
- `design_block_design -> run_simulation`
  - multi-candidate arbitration now prefers the candidate whose oracle/stimulus pair is referent-stable when contract and semantic quality are otherwise equivalent
  - explicit referent grounding beats weaker reuse/stability completeness when all other ranking factors are equal

## 9. What Is Safer Now

The following are now safer and more auditable:

- proof-backed testbench reuse is explicit and semantic-aware
- multi-proof drift is reduced when one proof has materially stronger contract and semantic validation
- adapter-generated multi-candidate block-design follow-ups can now choose a unique winner on contract + semantic quality
- adapter-generated multi-candidate block-design follow-ups can now choose a unique winner on contract + semantic + referent quality
- selection reason is preserved in provenance through:
  - `selected_coverage_proof_ref`
  - `proof_candidate_count`
  - `selection_requires_confirmation`
  - `selection_trace`
  - `selected_testbench_source`
  - `selected_expected_behavior_source`
  - `selected_stimulus_mapping_source`
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
  - `contract_validation_statuses`
  - `contract_binding_modes`
  - `contract_selection_trace`
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_statuses`
  - `semantic_gap_codes`
  - `semantic_selection_trace`
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
  - `referent_refs`
  - `referent_origins`
  - `referent_scopes`
  - `referent_surface_refs`
  - `referent_reuse_modes`
  - `referent_stabilities`
  - `referent_gap_codes`
  - `referent_selection_trace`

## 10. What Is Still Not Safe To Automate

This round still does not safely automate:

- generation of new persistent simulation assets
- broad auto-execute for block-design revalidation
- aggressive fallback from proof-backed context to weaker legacy context merely to avoid contract gating
- parser-level or AST-level semantic equivalence checking
- content-aware promotion of `expected_behavior_ref` / `stimulus_mapping_ref` into public schema

## 11. Frozen Decision For This Round

The minimal stable boundary is:

- keep proof-first reusable context selection
- make proof and candidate arbitration contract-aware, semantic-aware, and referent-aware
- allow stable single-context selection when the winner is unique
- force `requires_confirmation` when selection depended on multi-candidate arbitration, conservative semantic reuse, or conservative referent reuse
- force `requires_user_input` when no unique stable semantic or referent interpretation exists
- block invalid or target-surface-mismatched semantic/referent bindings
- keep all of this internal and provenance-level only

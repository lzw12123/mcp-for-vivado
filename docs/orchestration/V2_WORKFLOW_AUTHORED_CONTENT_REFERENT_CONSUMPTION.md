# FPGA MCP v2 Workflow Authored-Content Referent Consumption

## 1. Scope

This note freezes the orchestration-side consumption boundary for phase-3 authored-content referent freeze.

This round does not:

- add public MCP methods
- modify frozen v1 interfaces
- expose `expected_behavior_ref` or `stimulus_mapping_ref` as new public schema
- promote normalization, merge, ranking, or parser details into public contract

The goal is narrower:

- consume adapter-emitted authored-content referent payloads inside existing workflow proof consumption
- improve disposition stability on `design_ip -> run_simulation` and `design_block_design -> run_simulation`
- keep referent semantics internal to workflow result / provenance / event payloads

## 2. Consumed Inputs

Workflow now consumes the following authored-content referent fields when available:

- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`

The selected referents are resolved through:

- `CoverageProof.oracle_referent_ref`
- `CoverageProof.stimulus_referent_ref`
- `candidate.oracle_referent_ref`
- `candidate.stimulus_referent_ref`
- `design_intent.authored_content_referents`
- `design_intent.authored_content_referents_by_ref`

Workflow may also fall back to `contract_validation_ref` and `contract_ref` when explicit referent refs are not present.

## 3. Runtime Consumption Model

Workflow extends the existing contract/semantic metadata bundle with an authored-content referent summary per kind.

The internal referent data is carried consistently through:

- `result_data.domain_transition.*`
- `action_proposal.payload.cross_domain_provenance.*`
- transition events that already emit `domain_transition`

The internal metadata now includes:

- `oracle_referent_ref`
- `stimulus_referent_ref`
- `authored_content_referent_summary`
- `referent_origins`
- `referent_scopes`
- `referent_surface_refs`
- `referent_reuse_modes`
- `referent_stabilities`
- `referent_basis_refs`
- `referent_gap_codes`
- `referent_gap_families`
- per-disposition referent gap buckets
- `referent_requires_confirmation`
- `referent_requires_user_input`

## 4. Disposition Rules

### 4.1 `blocked`

Workflow blocks simulation revalidation when authored-content referent freeze proves the chosen reusable asset is unsuitable for the active target.

Current blocked triggers:

- `referent_stability=invalid`
- `referent_gap_codes` contains:
  - `referent_scope_mismatch`
  - `referent_semantic_invalid`
- referent surfaces do not intersect the selected reusable target surfaces
- `design_block_design -> run_simulation` receives a referent whose scope is below `integration/system`

### 4.2 `requires_user_input`

Workflow requires input when authored-content referent freeze is still not unique enough to trust.

Current input triggers:

- `referent_stability=ambiguous`
- `referent_gap_codes` contains:
  - `referent_candidate_not_unique`
  - `referent_semantic_ambiguous`

### 4.3 `requires_confirmation`

Workflow keeps or downgrades to confirmation when authored-content reuse is plausible but still conservative.

Current confirmation triggers:

- `referent_stability=conservative`
- `referent_reuse_mode` is:
  - `proof_pinned_reuse`
  - `compatibility_reuse`
  - `candidate_reuse`
- `referent_gap_codes` contains:
  - `referent_missing_user_authored_basis`
  - `referent_compatibility_only`
  - `referent_binding_inferred`
  - `referent_surface_inferred`
  - `referent_surface_missing`
  - `referent_semantic_shallow`
- `design_ip -> run_simulation` receives a broader-than-unit referent scope

### 4.4 `auto_execute`

Workflow preserves the narrow auto-execute boundary only when authored-content reuse stays clean after topology-aware, contract, semantic, and risk boundaries are already satisfied.

That means:

- referent stability is effectively `stable`
- referent reuse mode is `direct_reuse`
- referent scope is suitable for the target domain
- referent surfaces align with the selected reusable target surfaces when those surfaces are known
- no referent gap bucket escalates the path

## 5. Improved Paths

This round directly improves:

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

The main stability gains are:

- conservative compatibility reuse no longer leaks into narrow auto-execute
- ambiguous authored-content reuse now lands in `requires_user_input`
- surface or scope mismatches now block reuse instead of drifting between confirm and auto

## 6. What Still Does Not Safely Auto-Narrow

The following remain outside the safe auto boundary:

- `proof_pinned_reuse`
- `compatibility_reuse`
- `candidate_reuse`
- any referent with inferred or missing surfaces
- any referent with ambiguous or invalid semantic grounding
- any path already held in confirmation-first by topology-aware, contract, semantic, asset-mutation, or system-level policy factors

## 7. Internal Consistency

Authored-content referent freeze stays internal and consistent across:

- selected workflow result
- generated next-action provenance
- transition events

This round intentionally does not expose:

- normalization internals
- merge or ranking traces beyond the existing internal selection trace
- parser details
- new public event types
- new public MCP methods

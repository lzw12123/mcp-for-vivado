# FPGA MCP v2 Workflow Oracle / Stimulus Contract Consumption

## 1. Scope

This note freezes the phase-3 orchestration-side consumption boundary for user-authored oracle / stimulus contract validation.

This round does not:

- add public MCP methods
- modify frozen v1 interfaces
- promote `expected_behavior_ref` or `stimulus_mapping_ref` into public schema
- expand the public event freeze-now subset

The goal is narrower:

- consume adapter-emitted contract validation in workflow proof adjudication
- improve disposition stability on existing simulation revalidation edges
- keep the new semantics internal to workflow result / provenance / event payloads

## 2. Consumed Inputs

Workflow now consumes the contract validation fields below when available through:

- `CoverageProof.oracle_contract_validation_ref`
- `CoverageProof.stimulus_contract_validation_ref`
- `design_intent.contract_validations`
- `design_intent.contract_validations_by_ref`

Consumed fields:

- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`

## 3. Runtime Consumption Model

Workflow resolves one oracle validation and one stimulus validation for the selected reusable simulation context.

Resolution order is:

1. explicit validation ref attached to the selected coverage proof or simulation candidate
2. matching validation object by `contract_kind + contract_ref`

Workflow then normalizes the selected pair into internal contract metadata carried through:

- `result_data.domain_transition.*`
- `action_proposal.payload.cross_domain_provenance.*`
- transition events that already emit `domain_transition`

The internal metadata includes:

- resolved validation refs
- per-kind validation summary
- per-kind status / source / scope / binding mode
- validation basis refs
- aggregated contract gap codes / families
- per-disposition contract gap buckets

## 4. Disposition Rules

### 4.1 `blocked`

Workflow blocks simulation revalidation when either oracle or stimulus validation is outside the policy boundary.

Current blocked triggers:

- `validation_status=invalid`
- `validation_gap_codes` contains `contract_scope_mismatch`
- block-design revalidation receives only `unit` scope contracts

### 4.2 `requires_user_input`

Workflow requires input when contract binding is still not uniquely stable.

Current input triggers:

- `validation_status=ambiguous`
- `validation_gap_codes` contains `multiple_contract_candidates`
- `validation_gap_codes` contains `binding_not_unique`
- `binding_mode=candidate_selected` without a stable validated winner

### 4.3 `requires_confirmation`

Workflow keeps or downgrades to confirmation when contract reuse is plausible but still conservative.

Current confirmation triggers:

- `validation_status=conservative`
- `binding_mode=inventory_singleton`
- `binding_mode=compatibility_fallback`
- `binding_mode=candidate_selected` even after a validated winner is chosen
- `validation_gap_codes` contains:
  - `no_user_authored_contract_found`
  - `contract_ref_semantic_freeze`
  - `contract_binding_inferred`
  - `contract_content_unvalidated`
- design-IP revalidation uses `integration` or `system` scope contracts instead of a clean `unit` contract

### 4.4 `auto_execute`

Workflow preserves narrow auto-execute only when contract validation stays fully clean after the existing topology / coverage boundary is already satisfied.

That means:

- both contract validations are effectively `validated`
- binding is explicit enough for reuse
- no blocked / input / confirmation contract gaps remain
- existing topology-aware and low-risk asset rules are still satisfied

## 5. Improved Paths

This round directly improves:

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

The main stability gains are:

- proof-backed but conservative fallback contracts now land in `requires_confirmation` instead of drifting between auto and confirm
- ambiguous oracle / stimulus binding now lands in `requires_user_input` instead of silently selecting one candidate
- block-design simulation revalidation now rejects unit-only contract scope for integration/system follow-up

## 6. What Still Does Not Safely Auto-Narrow

The following remain outside the safe auto boundary:

- compatibility-fallback contract reuse
- inferred binding without explicit user-authored validation basis
- ambiguous multi-contract selection
- unit-scoped contract evidence reused for block-design integration/system revalidation
- any path that is already confirmation-first because of topology-aware, asset-mutation, or system-level policy factors

## 7. Internal Consistency

Contract validation semantics stay internal and consistent across:

- selected workflow result
- generated next-action provenance
- transition events

This round intentionally does not expose:

- full contract validation objects as public schema
- new public MCP methods
- new public event types

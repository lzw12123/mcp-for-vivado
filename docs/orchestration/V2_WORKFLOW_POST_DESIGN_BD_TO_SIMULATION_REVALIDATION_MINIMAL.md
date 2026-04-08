# v2 Workflow `design_block_design -> run_simulation` Minimal Reentry

## Scope

This document freezes the minimal workflow-manager implementation for the post-design simulation reentry edge:

- `design_block_design -> run_simulation`

The edge is now part of the default `DomainTransitionPolicyGraph`, but its default disposition is confirmation-first. Workflow/orchestration remains the only layer allowed to choose the cross-domain follow-up. The adapter still executes a single simulation round only.

## Trigger Boundary

The workflow only evaluates this edge when the completed action is a `design_block_design` proposal and the resulting `DesignDelta` satisfies all of:

- `target_domain = block_design`
- `change_type in {create, insert, connect, configure, update}`
- `affected_objects` intersects `{block_design, bd_cell}`
- the delta exposes at least one functional-relevance signal

Accepted functional-relevance signals in the minimal implementation:

- `payload.spec.interface_connections`
- `payload.spec.net_connections`
- `payload.spec.ip_instances`
- `payload.cross_domain_provenance.functional_impact`
- `payload.cross_domain_provenance.interface_visible`
- `design_delta.audit.functional_impact`
- `design_delta.audit.interface_visible`

If no qualifying delta exists, or no functional-relevance signal exists, the edge is `blocked`.

## Coverage Inputs

The workflow consumes these context refs as the formal coverage/runtime boundary:

- `simulation_context_inventory_ref`
- `coverage_inventory_ref`
- `coverage_proof_refs`
- `last_post_design_simulation_ref`
- `post_design_functional_policy_ref`

For this edge:

- missing `coverage_inventory_ref` or unresolved inventory is `blocked`
- missing `coverage_proof_refs` or unresolved proof is `blocked`
- missing reusable simulation entry, expected behavior, or stimulus mapping is `requires_user_input`

## Adapter-Generated Follow-Up Consumption

When the completed `design_block_design` task result already carries toolchain-generated follow-up objects, workflow now consumes them before any legacy/manual fallback:

- `data.design_block_design_to_run_simulation`
- `data.oracle_hints`
- `data.stimulus_hints`
- `data.coverage_gap_analysis`
- `data.target_alignment_hints`

Priority is now:

1. adapter-generated follow-up payload and companion hints
2. request-supplied manual candidate/config
3. ref-backed inventory/proof fallback

If adapter follow-up is present but still cannot produce a stable candidate or stable target mapping, workflow no longer silently falls back to legacy inference for this edge. It stays on the adapter-first boundary and routes into `requires_user_input` or `blocked` using the machine-readable gap/alignment signals.

## Coverage Proof Consumption

The workflow selects a coverage proof by:

1. building target refs from `target_bd_name` and `target_bd_region`
2. preferring proofs whose `target_object_refs` align with those refs
3. preferring stronger proofs (`strong` -> `moderate` -> `weak`)

The selected proof contributes:

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `proof_strength`
- `proof_source`
- `gap_codes`
- `target_alignment`
- `matched_target_refs`

If adapter-generated coverage/gap/alignment objects are present, they become the first source for:

- `gap_codes`
- `blocked_gap_codes`
- `confirmation_gap_codes`
- `target_alignment`
- `matched_target_refs`
- `candidate_generation`
- `oracle_hints`
- `stimulus_hints`
- `coverage_gap_analysis`
- `target_alignment_hints`

Formal ref-backed `CoverageProof` remains the first source for edge admission:

- proof existence
- proof-strength floor
- accepted scope
- policy-level blocked conditions

Gap strings are normalized into workflow-level gap codes. Current mappings include:

- `missing_block_design_source`
- `multiple_block_design_candidates`
- `functional_surface_mapping_unstable`
- `system_contract_conservative`
- `adapter_derived_expectation_assets`

The adapter-generated `coverage_gap_analysis` object is preferred when present. Ref-backed normalized gaps are retained as a compatibility fallback only.

## Disposition Rules

### `blocked`

The workflow blocks when any of the following hold:

- no policy edge exists
- no qualifying block-design delta exists
- functional relevance is absent
- coverage inventory is unresolved
- coverage proof is unresolved
- `proof_strength = weak`
- `coverage_scope` is outside `{integration_testbench, system_testbench}`
- blocked gap codes are present
- post-design functional policy explicitly forbids system-level revalidation

### `requires_user_input`

The workflow asks for input when:

- reusable simulation entry is missing
- expected behavior ref is missing
- stimulus mapping ref is missing
- stable block-design target alignment cannot be proven from `CoverageProof.target_object_refs`

The minimal input key for alignment failure is:

- `functional_surface_mapping`

### `requires_confirmation`

This is the default path for valid system/integration revalidation candidates. The workflow requires confirmation when:

- the narrow auto-execute boundary is not fully satisfied
- `proof_strength = moderate`
- confirmation gap codes are present
- proof source remains adapter/system-derived
- multiple testbench candidates remain in the inventory
- the BD provenance touches confirmation-sensitive side effects such as:
  - `touches_interconnect_fabric`
  - `touches_reset_routing`
  - `touches_reset_sequencing`
  - `touches_clock_tree`
  - `touches_exported_clock_reset`
  - `touches_integration_stitching`
  - `touches_system_orchestration_glue`
  - `touches_system_topology`
  - `adds_external_ports`
  - `modifies_address_map`
  - `affects_external_interface`

### `auto_execute`

The workflow only auto-executes in a narrow low-risk case:

- managed BD scope proof exists
- `proof_strength = strong`
- `coverage_scope in {integration_testbench, system_testbench}`
- target alignment is true
- no blocked or confirmation gap codes are present
- proof source is not adapter/system-derived
- the candidate reuses existing testbench/oracle/stimulus only
- no user-owned simulation assets are written or overridden
- translation mode is low-risk reuse-only
- no confirmation-sensitive BD side-effect flags are present
- proposal risk is `L1`

## Proposal Shape

The generated follow-up proposal remains:

- `action_type = draft_intent_run_simulation`
- `target_domain = simulation`
- `follow_up_class = post_design_functional_revalidation`

`design_delta_preview` is operational, not a design mutation. It explicitly says the workflow is re-running existing integration/system validation after the completed BD change without mutating user-owned simulation assets.

The proposal provenance now carries:

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `simulation_context_inventory_ref`
- `coverage_inventory_ref`
- `coverage_proof_refs`
- `last_post_design_simulation_ref`
- `post_design_functional_policy_ref`
- `proof_strength`
- `proof_source`
- `gap_codes`
- `blocked_gap_codes`
- `confirmation_gap_codes`
- `target_alignment`
- `matched_target_refs`
- `candidate_testbench_count`
- `candidate_source`
- `candidate_generation`
- `oracle_hints`
- `stimulus_hints`
- `coverage_gap_analysis`
- `target_alignment_hints`

## Event and Result Projection

The workflow reuses existing internal transition events:

- `transition_evaluated`
- `transition_selected`
- `transition_rejected`

The latest workflow result keeps the transition snapshot under:

- `workflow.data.domain_transition`

The transition snapshot now records:

- disposition
- coverage proof strength/source
- gap codes
- target alignment
- matched target refs
- coverage refs and selected simulation refs
- managed scope proof
- side-effect flags
- candidate source (`adapter_generated`, `request_config`, `ref_inventory_fallback`)
- adapter candidate-generation metadata
- machine-readable oracle/stimulus/gap/alignment hints when available

## Execution Boundary

No execution-bridge or adapter control flow changed in this round. After confirmation or auto-execute, the workflow still dispatches into the existing simulation execution bridge and ingests the single-round simulation result through the normal path.

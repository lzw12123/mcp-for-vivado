# V2 Workflow Post-Design IP-to-Simulation Coverage Ref Migration

## Scope

This round does not add a new workflow edge. It migrates the existing
`design_ip -> run_simulation` post-design reentry path from legacy
`design_intent` semantic fields to the formal coverage ref boundary frozen in:

- `workflow-context.schema.json`
- `coverage-inventory.schema.json`
- `coverage-proof.schema.json`

The execution boundary remains unchanged:

- the adapter still executes a single simulation round
- the adapter still does not decide whether post-design functional revalidation should happen
- `WorkflowManager` still generates the follow-up `ActionProposal`
- no new public MCP method names are introduced

## Formal Source Priority

The workflow now resolves post-design simulation revalidation context in this
priority order:

1. explicit transition overrides in the current cross-domain config
2. formal workflow context refs
3. legacy `design_intent` semantic fields as compatibility fallback only

The formal workflow context refs are:

- `simulation_context_inventory_ref`
- `coverage_inventory_ref`
- `coverage_proof_refs`
- `last_post_design_simulation_ref`
- `post_design_functional_policy_ref`

Legacy compatibility fields remain readable only when the corresponding formal
ref family is absent:

- `design_intent.sim_top_ref`
- `design_intent.testbench_ref`
- `design_intent.expected_behavior_ref`
- `design_intent.stimulus_mapping_ref`
- `design_intent.coverage_scope`
- `design_intent.coverage_assessment_ref`
- `design_intent.simulation_context_inventory`
- `design_intent.post_design_functional_policy`

## Ref Resolution Boundary

This round intentionally keeps ref resolution local to `WorkflowContext`.

Because there is not yet a dedicated orchestration object store for coverage
artifacts, the workflow resolves ref payloads from ref-index containers embedded
under `WorkflowContext.design_intent`, for example:

- `simulation_context_inventories_by_ref`
- `coverage_inventories_by_ref`
- `coverage_proofs_by_ref`
- `post_design_functional_policies_by_ref`
- `post_design_simulations_by_ref`

If a formal ref is declared but cannot be resolved from these containers, the
workflow does not silently fall back to the old legacy semantic fields for that
same source family.

## What Each Ref Supplies

### `simulation_context_inventory_ref`

Primary source for:

- `simulation_top`
- reusable testbench selection
- default runtime / mode / assertion-focus inventory

### `coverage_inventory_ref`

Primary source for:

- reusable testbench inventory
- expected-behavior inventory
- stimulus-mapping inventory

### `coverage_proof_refs`

Primary source for:

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`

The selected proof is chosen from the declared proof refs, preferring:

1. a proof that targets the modified IP
2. otherwise the strongest available proof (`strong` > `moderate` > `weak`)

### `post_design_functional_policy_ref`

Primary source for policy overrides such as:

- `translation_mode`
- `writes_user_assets`
- `overrides_existing_test_assets`
- follow-up `risk_level`
- summary text

### `last_post_design_simulation_ref`

Optional provenance source used to carry prior post-design revalidation context
forward when available. It does not replace the formal coverage proof.

## Decision Behavior

The disposition set is unchanged:

- `auto_execute`
- `requires_confirmation`
- `requires_user_input`
- `blocked`

This round only changes where the decision inputs come from.

### `auto_execute`

Still requires:

- an eligible `design_ip` delta
- AI-managed scope proof
- low-risk reuse-only simulation follow-up
- accepted coverage scope
- complete simulation entry / oracle / stimulus mapping

The difference is that these inputs are now expected to come from the formal
coverage refs first.

### `requires_confirmation`

Still triggers when:

- managed-scope proof is insufficient
- the follow-up writes or overrides user-owned simulation assets
- translation mode is outside the low-risk reuse-only boundary
- coverage scope exceeds the accepted low-risk scope set

### `requires_user_input`

Still triggers when the workflow cannot resolve a complete functional
revalidation context. The missing fields are now reported against the formal ref
boundary:

- `context.simulation_context_inventory_ref`
- `context.coverage_inventory_ref`
- `context.coverage_proof_refs`

### `blocked`

Still triggers when:

- there is no eligible design delta
- the design delta lacks functional relevance
- the follow-up remains outside the policy boundary

## Proposal / Result / Provenance Projection

The generated follow-up proposal and the workflow result snapshot still project:

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`

This round additionally projects the formal ref sources used to obtain them:

- `simulation_context_inventory_ref`
- `coverage_inventory_ref`
- `coverage_proof_refs`
- `last_post_design_simulation_ref`
- `post_design_functional_policy_ref`
- `coverage_source_priority`

These fields are copied into:

- `payload.cross_domain_provenance`
- `design_delta_preview`
- `data.domain_transition`
- `input_refs`

## Backward Compatibility

Compatibility remains intentionally narrow:

- if no formal coverage refs are declared, the workflow still supports the old
  semantic-field path
- once a formal ref family is declared, that family becomes authoritative for
  the reentry decision

This avoids keeping the workflow on the older implicit field contract while
still allowing existing callers to migrate incrementally.

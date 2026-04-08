# V2 Workflow Post-Design Reentry Minimal: Design IP to Simulation

## Scope

This round adds the first post-design simulation reentry edge:

- `design_ip -> run_simulation`

The orchestration boundary remains unchanged:

- the adapter still executes one domain action per round
- the adapter does not decide whether a post-design simulation reentry should happen
- `WorkflowManager` evaluates the reentry edge from design deltas, context, coverage requirements, and policy
- no new public MCP method names are introduced
- v1 task state/stage semantics remain untouched

## Trigger Source

This edge is driven by the completed design delta bundle emitted by a successful
`design_ip` execution round.

The workflow evaluates this edge only when:

- the completed action proposal targeted `ip`
- `payload.cross_domain.design_ip_to_run_simulation.enabled=true`
- the emitted task result contains at least one suitable IP-scoped `design_delta`

## Design Delta Eligibility

The current minimal policy accepts design-IP deltas for functional revalidation
only when they remain inside the design-IP boundary and still expose a
functional-relevance signal.

Accepted conditions:

- `delta.target_domain == "ip"`
- `delta.change_type` is one of:
  - `generate`
  - `update`
  - `configure`
  - `package`
- at least one affected object type is one of:
  - `rtl_module`
  - `sv_module`
  - `ip_manifest`
  - `component_xml`
- at least one functional-relevance signal is present:
  - payload ports/body lines exist
  - provenance marks `functional_impact=true`
  - provenance marks `interface_visible=true`
  - delta audit marks functional or interface-visible impact

If no such delta exists, the edge is blocked.

## Follow-Up Class

The first hop is always:

- `follow_up_class = post_design_functional_revalidation`

The generated simulation action proposal always carries:

- `target_domain = simulation`
- `payload.cross_domain_provenance.follow_up_class = post_design_functional_revalidation`

This round does not allow the workflow to jump from a completed design-IP change
into asset-generating simulation flows by default.

## Generated Simulation Proposal

`WorkflowManager` generates a fresh simulation proposal with:

- existing `simulation_top`
- existing `testbench_path_or_name`
- existing expected behavior reference
- existing stimulus/oracle mapping reference
- `assertion_focus = post_design_functional_revalidation`

The proposal is intentionally reuse-only:

- it reuses an existing testbench
- it reuses an existing oracle / expected behavior reference
- it reuses an existing stimulus mapping
- it does not create or overwrite user-owned test assets

## Coverage Requirements

This round consumes policy-level `coverage_requirements` and keeps them aligned
across context, proposal, and result snapshots.

Current minimal requirements:

- coverage is required
- accepted scopes are:
  - `target_object`
  - `interface_surface`
  - `unit_testbench`
- expected behavior reference is required
- stimulus mapping reference is required
- generated stimulus is not allowed for auto-execute

Source of truth remains `WorkflowContext.design_intent` (or a nested
`simulation_context_inventory` override), and the selected values are copied
into:

- `payload.cross_domain_provenance.coverage_scope`
- `payload.cross_domain_provenance.coverage_assessment_ref`
- `payload.cross_domain_provenance.used_testbench_ref`
- `payload.cross_domain_provenance.expected_behavior_ref`
- `payload.cross_domain_provenance.stimulus_mapping_ref`
- `data.domain_transition.*`

## Workflow Decision Rules

### `auto_execute`

The workflow automatically continues into simulation revalidation when:

- a suitable IP design delta exists
- AI-managed scope can be proven for the modified IP
- timing reentry is not already selected earlier in the same post-execution pass
- simulation context is complete:
  - `design_intent.sim_top_ref`
  - `design_intent.testbench_ref`
  - `design_intent.expected_behavior_ref`
  - `design_intent.stimulus_mapping_ref`
  - `design_intent.coverage_scope`
  - `design_intent.coverage_assessment_ref`
- coverage scope is inside the accepted low-risk set
- translation mode stays reuse-only:
  - `rerun_existing_test`
  - `replay_existing_test`
  - `replay_existing_harness`
- the proposal does not write new user assets
- the proposal does not overwrite existing user assets
- generated follow-up risk remains at or below `L1`

### `requires_confirmation`

The workflow pauses for confirmation when:

- post-design functional revalidation is possible, but AI-managed scope proof is insufficient
- coverage proof exists but is outside the accepted low-risk scope
- the proposal would generate new user-managed simulation assets
- the proposal would overwrite existing test assets
- translation mode exceeds the low-risk reuse-only boundary

### `requires_user_input`

The workflow waits for input when:

- simulation top is missing
- testbench reference is missing
- expected behavior / oracle reference is missing
- stimulus/oracle mapping reference is missing
- coverage scope is missing
- coverage assessment reference is missing

### `blocked`

The workflow blocks the edge when:

- no suitable IP-scoped design delta is present
- the completed design output is outside the policy's allowed delta boundary
- the action result does not expose any functional-relevance signal
- the follow-up remains outside the allowed policy boundary

## Managed Scope Proof

The current proof sources are intentionally narrow.

The workflow accepts:

- prior cross-domain provenance `managed_scope_proof`
- `WorkflowContext.design_intent.ai_managed_ips`
- `WorkflowContext.design_intent.managed_ip_objects`
- `WorkflowContext.design_intent.ai_managed_objects`

This round does not treat "the adapter just generated the IP" as sufficient
proof by itself.

## Proposal / Result Projection

The generated proposal records:

- `trigger_kind = design_delta`
- `follow_up_class = post_design_functional_revalidation`
- `trigger_delta_id`
- `trigger_delta_ids`
- `target_ip`
- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`

The transition snapshot recorded into workflow result data now carries:

- `source_domain = design_ip`
- `target_domain = simulation`
- `action_target_domain = simulation`
- `trigger_kind = design_delta`
- `follow_up_class = post_design_functional_revalidation`
- `trigger_delta_id`
- `trigger_delta_ids`
- `delta_change_types`
- `functional_relevance_signals`
- `managed_scope_proof`
- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `coverage_requirements`

The `design_delta_preview` for this edge is operational rather than structural:

- it states that functional validation is being rerun after a completed design-IP change
- it explicitly states that no new user-owned simulation assets are generated or overwritten

## Event Flow

No new public event type is introduced.

This round reuses existing internal workflow events:

- `transition_evaluated`
- `transition_selected`
- `transition_rejected`

The chosen reentry decision is projected into workflow result data under:

- `data.domain_transition`

## Persistence Behavior

Because workflow persistence is already file-backed, the following survive restart:

- generated post-design functional revalidation proposal
- `pending_confirmation`
- `pending_user_input`
- `blocked_reason`
- `data.domain_transition`
- coverage requirement metadata in provenance

This round still does not add restart-time automatic re-dispatch.

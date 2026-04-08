# V2 Workflow Post-Design Reentry Minimal: Design Block Design to Timing Closure

## Scope

This round adds the second post-design reentry edge:

- `design_block_design -> execute_timing_closure`

The orchestration boundary remains unchanged:

- the adapter still executes one domain action per round
- the adapter does not decide whether a post-design timing reentry should happen
- `WorkflowManager` evaluates the reentry edge from design deltas, context, and policy
- no new public MCP method names are introduced
- v1 task state/stage semantics remain untouched

## Trigger Source

This edge is driven by the completed design delta bundle emitted by a successful
`design_block_design` execution round.

The workflow evaluates this edge only when:

- the completed action proposal targeted `block_design`
- `payload.cross_domain.design_block_design_to_timing_closure.enabled=true`
- the emitted task result contains at least one suitable block-design-scoped `design_delta`

## Design Delta Eligibility

The current minimal policy accepts block-design deltas only when they remain
inside the revalidation boundary.

Accepted conditions:

- `delta.target_domain == "block_design"`
- `delta.change_type` is one of:
  - `create`
  - `insert`
  - `connect`
  - `configure`
  - `update`
- at least one affected object type is one of:
  - `block_design`
  - `bd_cell`

If no such delta exists, the edge is blocked.

## Follow-Up Class

The first hop is always:

- `follow_up_class = post_design_timing_revalidation`

And the generated timing action proposal always carries:

- `target_domain = timing_closure`
- `payload.spec.revalidate_only = true`
- `payload.cross_domain_provenance.revalidate_only = true`

This round does not allow the workflow to jump directly into a new open-ended
timing repair loop from a completed BD design change.

## Generated Timing Proposal

`WorkflowManager` generates a fresh timing-closure proposal with:

- `constraint_strategy = post_design_timing_revalidation`
- comment-only `candidate_constraints`
- the existing timing goal, primary clock, and constraint baseline from `WorkflowContext`

The comment-only constraint list is an intentional minimal bridge:

- it satisfies the current minimal timing-closure adapter contract
- it does not introduce a new high-risk timing patch
- it clearly marks the run as a revalidation-only follow-up

## Workflow Decision Rules

### `auto_execute`

The workflow automatically continues into timing revalidation when:

- a suitable block-design delta exists
- timing context is complete:
  - `design_intent.timing_goal`
  - `design_intent.primary_clock`
  - `design_intent.constraint_baseline`
- AI-managed scope can be proven for the modified BD target
- the generated follow-up remains `revalidate_only`
- the originating BD change does not:
  - add external ports
  - modify address map
  - affect external interface contract
  - touch clock tree
  - touch broader system topology
- the generated follow-up risk remains at or below `L2`

### `requires_confirmation`

The workflow pauses for confirmation when:

- post-design timing revalidation is possible, but AI-managed scope proof is insufficient
- the originating BD change touches clock tree
- the originating BD change affects address map
- the originating BD change affects external interface contract
- the originating BD change adds external ports
- the originating BD change touches broader system topology
- the originating BD change is marked as user-owned or broader than low-risk local BD cleanup

The follow-up proposal still remains a `revalidate_only` timing proposal.

### `requires_user_input`

The workflow waits for input when:

- timing goal is missing
- primary clock is missing
- constraint baseline is missing

These are the minimum required inputs for post-design timing revalidation.

### `blocked`

The workflow blocks the edge when:

- no suitable block-design delta is present
- the completed design output is outside the policy's allowed delta boundary
- the action result does not expose any usable block-design delta payload

## Managed Scope Proof

The current proof sources are intentionally narrow.

The workflow accepts:

- prior cross-domain provenance `managed_scope_proof`
- `WorkflowContext.design_intent.ai_managed_block_design_regions`
- `WorkflowContext.design_intent.managed_block_design_regions`
- `WorkflowContext.design_intent.ai_managed_bd_regions`
- `WorkflowContext.design_intent.ai_managed_block_designs`
- `WorkflowContext.design_intent.managed_block_designs`
- `WorkflowContext.design_intent.managed_bd_objects`
- `WorkflowContext.design_intent.ai_managed_objects`

This round does not treat "the adapter just generated the block design" as
sufficient proof by itself.

## Proposal / Result Projection

The generated proposal records:

- `trigger_kind = design_delta`
- `follow_up_class = post_design_timing_revalidation`
- `revalidate_only = true`
- `trigger_delta_id`
- `trigger_delta_ids`
- `target_bd_name`
- `target_bd_region`
- `primary_clock`
- `constraint_baseline`

The transition snapshot recorded into workflow result data now carries:

- `source_domain = design_block_design`
- `target_domain = timing`
- `action_target_domain = timing_closure`
- `trigger_kind = design_delta`
- `follow_up_class = post_design_timing_revalidation`
- `revalidate_only = true`
- `trigger_delta_id`
- `trigger_delta_ids`
- `delta_change_types`
- `managed_scope_proof`
- `target_bd_name`
- `target_bd_region`

The `design_delta_preview` for this edge is operational rather than structural:

- it states that timing is being revalidated after a completed block-design change
- it explicitly states that no new high-risk timing patch is introduced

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

- generated post-design revalidation proposal
- `pending_confirmation`
- `pending_user_input`
- `blocked_reason`
- `data.domain_transition`
- `revalidate_only` provenance metadata

This round still does not add restart-time automatic re-dispatch.

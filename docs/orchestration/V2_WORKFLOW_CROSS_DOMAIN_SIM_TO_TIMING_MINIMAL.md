# V2 Workflow Cross-Domain Minimal: `run_simulation -> execute_timing_closure`

## Scope

This round adds the first workflow-level cross-domain auto loop:

- source intent: `draft_intent_run_simulation`
- target intent: `draft_intent_execute_timing_closure`

The implementation stays inside orchestration:

- the adapter still executes a single domain round only
- the workflow manager evaluates transition policy and evidence
- the workflow manager generates the next `ActionProposal`

No public method names were added or changed.

## Policy Entry

`WorkflowManager` now carries an internal minimal
`DomainTransitionPolicyGraph` with one whitelisted edge:

- `simulation -> timing`
- `transition_id = simulation_to_timing_closure`
- `action_type = draft_intent_execute_timing_closure`

If the policy edge is missing, the workflow blocks instead of guessing a
cross-domain next step.

## Trigger Evidence

The workflow only considers structured `EvidenceBundle` entries from the
simulation round.

Supported trigger classes in this round:

- `simulation.functional_pass`
- `simulation.timing_suspect`
- `simulation.functional_fail_reproducible`

Additional blocked class:

- pure functional bug evidence

The simulation adapter now emits minimal classification signals through
simulation evidence findings:

- `timing_suspect`
- `functional_bug`

This classification is still internal draft behavior; no stable adapter field
name changed.

## Decision Rules

After a successful simulation round, the workflow applies the following split.

### `auto_execute`

The workflow auto-generates and dispatches a timing-closure proposal when:

- the policy edge exists
- simulation evidence is a valid trigger
- `WorkflowContext` has runnable project/toolchain context
- timing goal is available
- primary clock is available
- constraint baseline is available
- at least one candidate timing constraint is available
- generated risk does not exceed `risk_policy.auto_execute_max_level`

### `requires_confirmation`

The workflow generates the next timing proposal but waits for confirmation when:

- the next candidate constraints contain high-risk patterns such as
  `set_false_path`, `set_clock_groups`, `set_max_delay`, or `set_min_delay`
- or generated proposal risk is above the workflow auto-execute threshold

### `requires_user_input`

The workflow waits for input when:

- simulation evidence is not classified clearly enough
- timing goal is missing
- primary clock is missing
- constraint baseline is missing
- candidate timing constraints are missing

### `blocked`

The workflow blocks when:

- the policy edge is missing
- project/toolchain execution context is unavailable
- simulation evidence clearly indicates a pure functional bug rather than a
  timing-like issue

## Proposal Generation

The cross-domain proposal is generated entirely inside `WorkflowManager`.

Generated proposal properties:

- `action_type = draft_intent_execute_timing_closure`
- `target_domain = timing_closure`
- `input_refs` include:
  - triggering simulation evidence ref
  - transition policy ref
  - accumulated workflow evidence refs
  - accumulated workflow delta refs
- `design_delta_preview` carries an operational delta preview that explains the
  simulation-derived timing analysis / patch step
- `payload.cross_domain_provenance` records:
  - transition id
  - policy ref
  - source iteration id
  - trigger kind
  - trigger evidence id
  - primary clock
  - constraint baseline
  - selected disposition

## Event Flow

Internal workflow events now include:

- `transition_evaluated`
- `transition_selected`
- `transition_rejected`

These events record:

- the policy edge that was evaluated
- the evidence id and trigger kind
- the selected disposition
- the generated follow-up proposal when applicable

The existing public-facing event methods remain unchanged.

## Result And Persistence

Workflow result payloads now surface cross-domain provenance through:

- `data.domain_transition`

This survives later iterations because the generated target-domain proposal
carries `payload.cross_domain_provenance`, and `_build_result()` projects it
back into workflow result data.

The internal workflow-event schema was expanded to include the new internal
transition event types.

## Current Limits

This round does not yet add:

- automatic `simulation -> ila_debug`
- automatic `ila_debug -> timing_closure`
- AI-generated timing candidates from simulation logs
- restart-time auto-resume of in-flight execution

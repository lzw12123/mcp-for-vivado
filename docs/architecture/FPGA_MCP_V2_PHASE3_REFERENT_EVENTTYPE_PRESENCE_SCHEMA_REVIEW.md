# FPGA MCP v2 Phase-3 Referent Event-Type Presence Schema Review

## Purpose

This review answers one narrow phase-3 question:

- which event types are ready for stronger presence contracts on:
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- which event types must remain optional
- whether this round should directly execute schema-level required constraints

This round does not:

- modify frozen v1 interfaces
- add new public MCP methods
- add a new public event type
- move `expected_behavior_ref` or `stimulus_mapping_ref` out of semantic-freeze
- promote `referent_origin`, `referent_basis_ref`, or `referent_gap_codes` into public contract

## Inputs Considered

This review is based on:

- the phase-3 seventh-line checkpoint memo
- the event-type-specific presence review
- the existing value-set / presence review
- the current public event schema shape

## Review Conclusion

### Overall decision

The freeze-now candidate event types for stronger presence contracts are:

- `action_proposed`
- `requires_confirmation`
- `requires_user_input`

All other event types should remain optional for:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

This round should **not** yet execute schema-level required constraints.

## Event-Type Review

### `action_proposed`

`action_proposed` is ready for presence-freeze candidacy when:

- `details.target_domain = "simulation"`
- the proposal is a simulation follow-up
- the proposal explicitly depends on referent-aware reuse adjudication

Under those conditions, all three fields are suitable presence-freeze candidates:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

Reason:

- this event is the main public explanation point for why a follow-up simulation action is considered valid, conservative, or input-gated

### `requires_confirmation`

`requires_confirmation` is ready for presence-freeze candidacy when:

- the confirmation is for a simulation-domain follow-up
- the confirmation reason is directly caused by referent reuse risk or referent stability limits

Under those conditions, all three fields are suitable presence-freeze candidates:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

Reason:

- confirmation-first paths need to explain why automatic execution did not happen

### `requires_user_input`

`requires_user_input` is also ready for presence-freeze candidacy, but with the narrowest boundary:

- the missing input is directly tied to referent-aware simulation reuse
- the user input is needed because referent selection, binding, or stability is not unique enough

Under those conditions, all three fields are suitable presence-freeze candidates:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

Reason:

- once the event is already referent-aware, the client needs the minimal referent summary to understand what is unresolved

## Keep-Optional Event Types

The following event types should remain optional in this round:

- `workflow_started`
- `iteration_started`
- `parameter_inference_completed`
- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_blocked`
- `workflow_completed`
- `workflow_failed`
- `workflow_canceled`

Reason:

- these events do not consistently carry a referent-aware transition summary
- forcing required presence now would make “not applicable” look like a schema error

## Public Event Type Decision

No new public event type is required.

Continue using the existing event types and keep referent data on:

- `extensions.transition.*`

## Compatibility Plan

### Current round

Keep schema behavior unchanged in this round:

- no global required tightening
- no event-type conditional required constraints yet
- current fields stay optional

The output of this review is:

- the freeze-now event-type subset
- the freeze-now field subset
- the boundary for a later schema execution thread

### Future execution path

If PM later authorizes actual presence-rule execution, the compatible path should be:

- keep the fields on `extensions.transition.*`
- add event-type-specific conditional required rules only for:
  - `action_proposed`
  - `requires_confirmation`
  - `requires_user_input`
- keep all other event types optional

## PM Decision Points

PM still needs to confirm:

- whether the three candidate event types should move from review status into actual schema execution
- whether `requires_user_input` should keep the narrowest applicability boundary rather than a broader unconditional required rule
- whether event-type-specific required constraints should be introduced in one step or phased by event type

# FPGA MCP v2 Phase-3 Public Event Transition / Coverage Schema Review

## Purpose

This review answers one narrower phase-3 question:

- which transition / coverage provenance fields are now stable enough to enter explicit public event schema
- which fields should keep semantic-freeze status
- whether any new public event type is required

This round does not:

- modify frozen v1 interfaces
- add new public MCP method names
- bypass the current v2 public event compatibility boundary
- automatically promote every internal companion / provenance field into public schema

## Inputs Considered

This review is based on:

- phase-2 checkpoint conclusions that kept transition / coverage event payload in semantic-freeze only
- topology-aware coverage proof consumption now being frozen and consumed by orchestration
- multi-testbench / oracle / stimulus minimal strategy now being frozen for stable single-context selection
- the current public event schema shape:
  - top-level public event fields
  - `extensions` as the additive compatibility area

## Review Conclusion

### Overall decision

The boundary is now stable enough to freeze a small, explicit subset of transition / coverage fields inside:

- `extensions.transition.*`

This round does not justify a brand-new public event type.

The existing public event types are still sufficient because transition / coverage information explains:

- why an existing workflow event happened
- what reusable verification context was selected

It does not represent a new standalone event lifecycle that clients need to branch on.

## Freeze-Now Fields

These fields are now stable enough to be explicit optional public schema under `extensions.transition`:

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `trigger_kind`
- `follow_up_class`
- `trigger_ref`

### Why these are stable enough now

#### `coverage_scope`

Stable enough because:

- topology-aware proof consumption now uses it as a real disposition input
- multi-testbench arbitration already uses scope ranking consistently
- public meaning is narrow and readable: what coverage surface justified the transition

#### `coverage_assessment_ref`

Stable enough because:

- it is ref-first, not object-inline
- it points to the coverage proof / assessment basis without freezing the proof object itself
- clients can treat it as provenance, not policy logic

#### `used_testbench_ref`

Stable enough because:

- the minimal strategy now freezes single-context selection rules
- it expresses which reusable simulation entrypoint was actually selected
- public value is provenance and auditability, not internal ranking detail

#### `trigger_kind`

Stable enough because:

- transition origin is now consistently used across design-delta, simulation, timing, and ILA follow-up flows
- public meaning is clear: what kind of trigger caused this follow-up

Value expansion is still expected, so the field itself is frozen, but the value set should not yet be enum-locked in public schema.

#### `follow_up_class`

Stable enough because:

- orchestration now distinguishes recurring follow-up families with stable labels
- public value is descriptive and durable enough for timeline interpretation

#### `trigger_ref`

Stable enough because:

- it points to the concrete provenance anchor that caused the transition
- it stays ref-first and does not leak internal payload bodies

## Keep-Semantic-Freeze Fields

These fields should continue to stay semantic-freeze only and should not enter explicit public schema in this round:

- `expected_behavior_ref`
- `stimulus_mapping_ref`

### Why they should stay semantic-freeze

#### `expected_behavior_ref`

Not ready for explicit public schema because:

- user-authored oracle / expected-behavior semantics are still intentionally not frozen
- the ref can come from proof, explicit override, singleton inventory, or legacy fallback
- exposing it as explicit public schema now would overstate stability of the underlying oracle contract model

#### `stimulus_mapping_ref`

Not ready for explicit public schema because:

- the same instability still exists for user-authored stimulus contracts
- selection can still depend on hint-only reuse and compatibility fallback paths
- public clients do not yet have a frozen interpretation model for the referenced stimulus asset

## Public Event Type Decision

### Do we need a new public event type?

No.

Recommendation:

- keep reusing the existing public event types
- carry transition / coverage explanation through `extensions.transition`

Reason:

- the current change is a provenance / explanation freeze
- it is not a lifecycle expansion
- adding a new public event type here would create a larger client branching surface than the current need justifies

Per the existing compatibility rule:

- any future new public `event_type` still requires a dedicated freeze review

## Compatibility Plan

### Schema shape

The explicit frozen subset should live at:

- `extensions.transition.coverage_scope`
- `extensions.transition.coverage_assessment_ref`
- `extensions.transition.used_testbench_ref`
- `extensions.transition.trigger_kind`
- `extensions.transition.follow_up_class`
- `extensions.transition.trigger_ref`

### Why this path

This keeps the current public event boundary intact:

- no new top-level event fields
- no new public event types
- no change to `refs` / `details` ownership

### How old `extensions.transition.*` evolves

No field is renamed or moved.

Transition plan:

1. Keep the same path: `extensions.transition.*`
2. Make the freeze-now subset explicit in schema
3. Keep `extensions.transition` itself additive so non-frozen companion fields can still exist without becoming public contract

That means:

- frozen-now keys become explicit optional schema
- non-frozen keys remain allowed as companion data
- clients may rely only on the explicitly frozen subset

### Compatibility posture

- additive only
- no breaking move
- no requirement for existing clients to change read paths

## Why Not Freeze More Now

The remaining blocker is not basic data availability. It is public meaning stability.

Fields that still depend on unsettled interpretation layers should stay semantic-freeze when:

- their source may still come from fallback or hint-only selection
- user-authored asset semantics are not yet frozen
- public clients would need to understand more than simple provenance

This is exactly why `expected_behavior_ref` and `stimulus_mapping_ref` should wait.

## Schema Recommendation

Recommendation for this round:

- update [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - add optional `extensions.transition`
  - freeze only the six fields listed above
- no change required in [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

## PM Decision Points

PM still needs to explicitly confirm:

- whether the freeze-now subset should be accepted exactly as the six-field set above
- whether `expected_behavior_ref` and `stimulus_mapping_ref` should remain semantic-freeze until oracle / stimulus contracts are frozen
- whether public documentation should expose example values for `trigger_kind` / `follow_up_class` now or continue to freeze only the field names

## Final Recommendation

- Freeze now:
  - `coverage_scope`
  - `coverage_assessment_ref`
  - `used_testbench_ref`
  - `trigger_kind`
  - `follow_up_class`
  - `trigger_ref`
- Keep semantic-freeze:
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- Add no new public event type
- Keep compatibility at `extensions.transition.*`
- Treat this as a small, additive schema-tightening step, not a broader public provenance expansion

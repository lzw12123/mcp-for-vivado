# FPGA MCP v2 Phase-3 Semantic Validation Public Schema Review

## Purpose

This review answers one narrow phase-3 question:

- whether content-level semantic validation for user-authored oracle / stimulus assets is now stable enough to expand explicit public workflow event schema
- which fields should remain semantic-freeze / companion only
- whether a new public event type is required

This round does not:

- modify frozen v1 interfaces
- add new public MCP method names
- change the existing `extensions.transition.*` compatibility boundary
- automatically promote internal semantic provenance into public contract

## Inputs Considered

This review is based on:

- the phase-3 second-line checkpoint memo
- the architecture review for oracle / stimulus semantic validation
- orchestration-side semantic consumption now frozen
- semantic-aware multi-testbench / oracle / stimulus strategy now frozen
- the current public event schema shape, where transition provenance remains additive under `extensions.transition`

## Review Conclusion

### Overall decision

This round does **not** justify additional explicit public schema fields for content-level semantic validation.

The public boundary should remain:

- explicit schema only for the already frozen transition / coverage subset
- semantic-validation provenance kept in semantic-freeze / companion status under the existing additive boundary

This round also does **not** justify a new public event type.

Existing public event types are still sufficient because semantic validation explains:

- why an existing workflow transition is stable, conservative, ambiguous, or blocked
- how an existing reusable simulation context was judged internally

It does not create a separate client-visible lifecycle that requires a new public event kind.

## Field Review

### Keep Semantic-Freeze

The following fields should remain semantic-freeze / companion only:

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`

### Why `expected_behavior_ref` should stay semantic-freeze

`expected_behavior_ref` still points to a user-authored oracle contract whose public meaning is not yet frozen across:

- inventory vs selected reusable context
- proof consumption vs candidate arbitration
- contract validation vs content-level semantic validation
- IP revalidation vs block-design revalidation

The ref path is operationally stable for internal reuse, but the public referent semantics are still not frozen enough to become explicit public schema.

### Why `stimulus_mapping_ref` should stay semantic-freeze

`stimulus_mapping_ref` still depends on authored-stimulus interpretation that varies across:

- direct authored stimulus vs inferred stimulus
- reusable candidate selection vs proof-backed reuse
- replay / scenario / traffic-style semantic classes
- deterministic vs bounded nondeterministic vs environment-dependent execution meaning

That makes it suitable for semantic-freeze / provenance, but still too early for explicit public schema.

### Why semantic validation atoms should not yet enter explicit public schema

The following semantics are now stable enough for internal proof / workflow / arbitration consumption:

- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`

However, they should not yet become explicit public event schema fields because the instability is now in public interpretation, not internal naming:

- the presence rules per event type are not frozen
- the public value commitments are still too coupled to parser-derived normalization policy
- these fields still describe internal semantic adjudication more than long-lived client contract
- clients would be encouraged to branch on internal semantic policy instead of stable workflow behavior

These fields are therefore ready for continued semantic-freeze, but not yet for explicit public schema freeze.

## Public Event Type Decision

No new public event type is required.

Continue reusing existing public event types and carry any semantic-validation provenance through:

- `extensions.transition.*`

This preserves the current public compatibility model and avoids over-freezing authored-content interpretation too early.

## Compatibility Plan

### Current compatibility boundary

Keep the current boundary unchanged:

- no field renames
- no path moves
- no top-level event object expansion
- no new public event type

### Future freeze path

If a later review freezes semantic-validation provenance for public consumption, the compatible path should be:

- keep using `extensions.transition.*`
- add explicit optional schema only for the newly frozen subset
- keep the section additive
- keep older companion keys valid, but only the explicitly frozen subset becomes public contract

## Freeze-Now vs Later

### Freeze now

No additional semantic-validation fields are recommended for explicit public schema in this round.

### Keep semantic-freeze for now

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`

## PM Decision Points

PM still needs to confirm:

- whether public schema should remain limited to the existing transition / coverage subset until authored-content semantic meaning itself is frozen as public contract
- whether semantic atom value commitments need a separate freeze review before any public schema promotion
- whether future public freezing should separate authored-content refs from semantic-validation result provenance, or keep them under one additive `extensions.transition` surface

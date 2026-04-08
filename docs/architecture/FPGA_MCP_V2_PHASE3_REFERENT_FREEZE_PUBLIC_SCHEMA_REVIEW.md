# FPGA MCP v2 Phase-3 Referent Freeze Public Schema Review

## Purpose

This review answers one narrow phase-3 question:

- whether authored-content referent freeze for user-authored oracle / stimulus assets is now stable enough to expand explicit public workflow event schema
- which fields should remain semantic-freeze / companion only
- whether a new public event type is required

This round does not:

- modify frozen v1 interfaces
- add new public MCP method names
- change the existing `extensions.transition.*` compatibility boundary
- automatically promote internal referent provenance into public contract

## Inputs Considered

This review is based on:

- the phase-3 third-line checkpoint memo
- the architecture review for authored-content referent freeze
- orchestration-side referent consumption now frozen
- referent-aware multi-testbench / oracle / stimulus strategy now frozen
- the current public event schema shape, where transition provenance remains additive under `extensions.transition`

## Review Conclusion

### Overall decision

This round does **not** justify additional explicit public schema fields for authored-content referent freeze.

The public boundary should remain:

- explicit schema only for the already frozen transition / coverage subset
- referent-freeze provenance kept in semantic-freeze / companion status under the existing additive boundary

This round also does **not** justify a new public event type.

Existing public event types are still sufficient because referent freeze explains:

- why an existing workflow transition can safely reuse or cannot safely reuse authored content
- how an existing reusable simulation context was stabilized internally

It does not create a separate client-visible lifecycle that requires a new public event kind.

## Field Review

### Keep Semantic-Freeze

The following fields should remain semantic-freeze / companion only:

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`

### Why `expected_behavior_ref` should stay semantic-freeze

`expected_behavior_ref` still points to an authored oracle asset whose public referent meaning is not yet frozen across:

- inventory vs proof-selected reuse
- candidate-selected reuse vs direct authored reuse
- IP revalidation vs block-design revalidation
- referent identity vs referent scope vs referent reuse semantics

The ref path is operationally stable for internal reuse, but the public referent semantics are still not frozen enough to become explicit public schema.

### Why `stimulus_mapping_ref` should stay semantic-freeze

`stimulus_mapping_ref` still depends on authored stimulus referent interpretation that varies across:

- direct authored reuse vs proof-pinned reuse
- candidate reuse vs compatibility reuse
- surface alignment inferred from semantic or coverage context
- stable vs conservative vs ambiguous referent grounding

That makes it suitable for semantic-freeze / provenance, but still too early for explicit public schema.

### Why referent freeze fields should not yet enter explicit public schema

The following semantics are now stable enough for internal proof / workflow / arbitration consumption:

- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`

However, they should not yet become explicit public event schema fields because the remaining instability is still in public interpretation:

- event-type-specific presence rules are not frozen
- the meaning of the same ref across inventory / proof / candidate / re-entry is not yet a public promise
- these fields still describe internal referent adjudication more than long-lived client contract
- clients would be encouraged to branch on internal reuse-policy details instead of stable workflow behavior

These fields are therefore ready for continued semantic-freeze, but not yet for explicit public schema freeze.

## Public Event Type Decision

No new public event type is required.

Continue reusing existing public event types and carry any referent-freeze provenance through:

- `extensions.transition.*`

This preserves the current public compatibility model and avoids freezing authored-content identity semantics too early.

## Compatibility Plan

### Current compatibility boundary

Keep the current boundary unchanged:

- no field renames
- no path moves
- no top-level event object expansion
- no new public event type

### Future freeze path

If a later review freezes referent provenance for public consumption, the compatible path should be:

- keep using `extensions.transition.*`
- add explicit optional schema only for the newly frozen subset
- keep the section additive
- keep older companion keys valid, but only the explicitly frozen subset becomes public contract

## Freeze-Now vs Later

### Freeze now

No additional referent-freeze fields are recommended for explicit public schema in this round.

### Keep semantic-freeze for now

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`

## PM Decision Points

PM still needs to confirm:

- whether public schema should remain limited to the existing transition / coverage subset until authored-content referent meaning itself is frozen as public contract
- whether referent value commitments and presence rules need a separate freeze review before any public schema promotion
- whether future public freezing should separate authored-content refs from referent-freeze result provenance, or keep them under one additive `extensions.transition` surface

# FPGA MCP v2 Phase-3 Oracle / Stimulus Contract Public Schema Review

## Purpose

This review answers one narrow phase-3 question:

- whether oracle / stimulus contract-related event semantics are now stable enough to enter explicit public workflow event schema
- which fields should remain semantic-freeze / companion only
- whether a new public event type is required

This round does not:

- modify frozen v1 interfaces
- add new public MCP method names
- change the existing `extensions.transition.*` compatibility boundary
- automatically promote internal provenance fields into public contract fields

## Inputs Considered

This review is based on:

- phase-3 checkpoint confirmation that `user-authored oracle / stimulus contract validation` is the next primary line
- toolchain-side contract validation now producing stable minimal semantics
- orchestration-side formal consumption of contract validation results
- contract-aware multi-testbench / oracle / stimulus minimal strategy now being consumed consistently
- the current public event schema shape, where transition provenance remains additive under `extensions.transition`

## Review Conclusion

### Overall decision

This round does **not** justify additional explicit public schema fields for oracle / stimulus contract semantics.

The public boundary should remain:

- explicit schema only for the already frozen transition / coverage subset
- oracle / stimulus contract provenance kept in semantic-freeze / companion status under the existing additive boundary

This round also does **not** justify a new public event type.

Existing public event types remain sufficient because contract validation explains:

- why an existing workflow transition happened
- which contract basis was consumed
- whether the workflow stayed executable, degraded, or blocked

It does not create a separate event lifecycle that public clients need to branch on independently.

## Field Review

### Keep Semantic-Freeze

The following fields should remain semantic-freeze / companion only:

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`

### Why `expected_behavior_ref` should stay semantic-freeze

`expected_behavior_ref` is closer to a user-authored verification contract companion than to a stable public event primitive.

It still depends on semantics that are not yet frozen across:

- oracle inventory vs selected oracle
- contract validation vs execution-time reuse
- proof consumption vs transition provenance
- IP design vs block-design design vs simulation re-entry

The path shape is stable enough for internal use, but the public meaning is still too dependent on surrounding companion interpretation.

### Why `stimulus_mapping_ref` should stay semantic-freeze

`stimulus_mapping_ref` still carries mapping semantics that vary with:

- authored stimulus vs inferred stimulus
- reusable testbench binding vs follow-up generated stimulus
- replay / mutation / candidate selection context

The internal meaning is stable enough for orchestration and validation, but the public contract would still be underspecified without freezing a larger authored-stimulus model first.

### Why contract validation fields should not yet enter explicit public schema

The following semantics are now stable internally:

- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`

However, they should not yet become explicit public event schema fields because the remaining instability is not in field names, but in public contract interpretation:

- value-set freeze is not yet complete
- event-to-event presence rules are not yet frozen
- some fields are closer to validation provenance than durable client-facing event shape
- clients would likely overfit to internal contract-validation policy rather than public workflow behavior

These semantics are therefore ready for continued semantic-freeze, but not yet for explicit public schema freeze.

## Public Event Type Decision

No new public event type is required.

Continue reusing the existing public event types and carry any oracle / stimulus contract provenance through:

- `extensions.transition.*`

This preserves the existing public compatibility model and avoids freezing a dedicated event lifecycle too early.

## Compatibility Plan

### Current compatibility boundary

Keep the current boundary unchanged:

- no field renames
- no path moves
- no top-level event object expansion
- no new public event type

### Future freeze path

If a later review freezes authored oracle / stimulus contract as public-facing provenance, the compatible expansion path should be:

- continue using `extensions.transition.*`
- add explicit optional schema only for the newly frozen subset
- keep the section additive
- keep older companion keys valid, but only the explicitly frozen subset becomes public contract

## Freeze-Now vs Later

### Freeze now

No additional oracle / stimulus contract fields are recommended for explicit public schema in this round.

### Keep semantic-freeze for now

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`

## PM Decision Points

PM still needs to confirm:

- whether public schema should stay limited to the existing transition / coverage subset until authored oracle / stimulus contract itself is frozen
- whether contract validation value sets need a separate freeze review before any explicit public schema promotion
- whether future public freezing should separate authored-contract provenance from validation-result provenance, or keep them under one additive `extensions.transition` surface

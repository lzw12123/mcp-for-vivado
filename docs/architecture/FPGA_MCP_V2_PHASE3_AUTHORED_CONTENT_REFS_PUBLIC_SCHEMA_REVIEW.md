# FPGA MCP v2 Phase-3 Authored-Content Refs Public Schema Review

## Purpose

This review answers one narrow phase-3 question:

- whether `expected_behavior_ref` and `stimulus_mapping_ref` are now ready to leave semantic-freeze
- which authored-content referent fields are now stable enough to become the next explicit public schema candidates
- which fields must remain companion / semantic-freeze

This round does not:

- modify frozen v1 interfaces
- add new public MCP methods
- add a new public event type
- skip the existing `extensions.transition.*` compatibility boundary
- directly execute public schema freeze for authored-content refs

## Inputs Considered

This review is based on:

- the phase-3 fourth-line checkpoint memo
- the authored-content refs public referent review boundary
- the authored-content referent review boundary
- the existing referent public schema review
- toolchain-side referent freeze output
- orchestration-side referent consumption
- the current public event schema shape, where transition provenance remains additive under `extensions.transition`

## Review Conclusion

### Overall decision

This round should freeze:

- the admission criteria for leaving semantic-freeze
- the minimal candidate referent semantics for future explicit public schema

This round should **not** yet:

- move `expected_behavior_ref` into explicit public schema
- move `stimulus_mapping_ref` into explicit public schema
- directly add authored-content referent fields into the current public schema

## Ready-To-Review Candidate Set

The first explicit public schema candidate subset should be:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

### Why these three are the right first candidates

These three fields are the closest to stable client-facing interpretation:

- `referent_scope`
  - tells clients the reusable authored-content object is scoped at `unit`, `integration`, or `system`
- `referent_reuse_mode`
  - tells clients whether reuse is direct, proof-pinned, candidate-based, or only compatibility-based
- `referent_stability`
  - tells clients whether the chosen referent is `stable`, `conservative`, `ambiguous`, or `invalid`

Compared with other referent fields, this subset is:

- less tied to parser / normalization internals
- less tied to provenance trace details
- closer to workflow interpretation than implementation trace
- small enough to be reasoned about consistently across proof / candidate / re-entry paths

## Fields That Must Stay Semantic-Freeze

The following should remain semantic-freeze / companion only in this round:

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- `referent_kind`
- `referent_surface_refs`
- normalization trace
- merge trace
- ranking provenance
- parser / adapter diagnostics
- file-format-specific referent metadata

## Review Answers

### Can `expected_behavior_ref` leave semantic-freeze now?

No.

The current review only establishes the public-freeze admission boundary. It does not yet prove that the ref itself can be promoted into explicit public schema.

`expected_behavior_ref` still depends on unresolved public questions:

- whether the same ref carries one stable referent identity across inventory / proof / candidate / re-entry paths
- whether the same ref can be interpreted consistently without relying on internal normalization rules
- whether public clients can consume the ref without also depending on internal referent provenance

### Can `stimulus_mapping_ref` leave semantic-freeze now?

No.

For the same reason, `stimulus_mapping_ref` is still not ready to become explicit public schema. The referent review is only narrowing the candidate interpretation layer first.

### Which fields are stable enough to become explicit public schema candidates?

The stable candidate subset is:

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

These are recommended as the next explicit schema candidates once PM decides to move from review into actual public freeze execution.

### Which fields must remain companion / semantic-freeze?

Remain semantic-freeze / companion:

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- `referent_kind`
- `referent_surface_refs`

These fields still encode provenance, adjudication detail, or implementation-specific interpretation that is too fine-grained for immediate public contract freeze.

## Public Event Type Decision

No new public event type is required.

Continue reusing existing public event types and continue carrying future authored-content referent data through:

- `extensions.transition.*`

## Compatibility Plan

### Current round

Keep the public schema unchanged in this round.

The output of this review is:

- stable admission criteria
- stable next-candidate subset

It is not:

- immediate schema execution

### Future explicit-freeze path

If PM later authorizes explicit schema execution for the candidate subset, the compatible path should be:

- keep using `extensions.transition.*`
- add `referent_scope`, `referent_reuse_mode`, and `referent_stability` as explicit optional keys
- keep the section additive
- keep non-frozen companion keys valid but non-contractual

## PM Decision Points

PM still needs to confirm:

- whether `referent_scope`, `referent_reuse_mode`, and `referent_stability` should move from candidate status into actual explicit public schema execution
- whether `expected_behavior_ref` and `stimulus_mapping_ref` should remain semantic-freeze until that candidate subset proves stable in production use
- whether `referent_kind` and `referent_surface_refs` should stay outside the first explicit public subset

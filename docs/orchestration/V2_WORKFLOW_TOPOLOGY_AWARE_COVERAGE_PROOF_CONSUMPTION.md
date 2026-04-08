# FPGA MCP v2 Topology-Aware Coverage Proof Consumption

## Scope

This note records the phase-3 orchestration-side consumption rules for topology-aware coverage proof.

This round does not:

- add new `DomainTransitionPolicyGraph` edges
- add public MCP methods
- promote companion payload into public schema
- change any frozen v1 interface or visible-step semantics

## Consumed Fields

`WorkflowManager` now consumes these topology-aware proof fields during disposition evaluation:

- `interface_path_refs`
- `bd_topology_refs`
- `gap_codes`
- `gap_families`
- `alignment_strategy`
- `alignment_confidence`

The manager keeps consuming existing proof signals as well:

- `proof_strength`
- `proof_source`
- `target_object_refs`
- `block_design_refs`
- `functional_surface_refs`
- `interface_surface_refs`

## Consumption Model

Topology-aware proof is normalized into one internal metadata view before disposition is chosen.

The normalized view carries:

- `gap_codes`
- `gap_families`
- `blocked_gap_codes`
- `confirmation_gap_codes`
- `blocked_gap_families`
- `confirmation_gap_families`
- `requires_input_gap_families`
- `interface_path_refs`
- `bd_topology_refs`
- `alignment_strategy`
- `alignment_confidence`
- `target_alignment`
- `matched_target_refs`

This normalized view is used in three places:

1. `design_ip -> run_simulation`
2. `design_block_design -> run_simulation`
3. `run_simulation -> execute_ila_debug`

## Disposition Rules

### `auto_execute`

`auto_execute` is still narrow.

For post-design revalidation, topology-aware proof can keep a path inside the narrow auto boundary only when:

- proof strength is already strong enough for the edge
- target alignment still holds
- there are no blocked gap codes or blocked gap families
- there are no confirmation gap codes or confirmation gap families
- there are no input-gap families
- if topology-aware alignment is present, `alignment_confidence` must be `strong`

This most directly improves the existing narrow-auto path:

- `design_block_design -> run_simulation`

### `requires_confirmation`

Topology-aware proof now pushes a path into `requires_confirmation` when the proof remains conservative but still usable.

Typical confirmation signals are:

- `gap_codes` matching policy confirmation codes
- `gap_families` such as `system_contract`, `oracle_stimulus_derivation`, `candidate_selection`
- `alignment_confidence = moderate`

This improves confirmation stability for:

- `design_block_design -> run_simulation`
- `design_ip -> run_simulation`
- `run_simulation -> execute_ila_debug`

### `requires_user_input`

Topology-aware proof now pushes a path into `requires_user_input` when workflow still lacks a stable mapping from the change or symptom to the covered surface.

Typical input-required signals are:

- `gap_families` such as `surface_mapping`, `interface_mapping`, `topology_mapping`
- target alignment is still missing
- topology-aware alignment is present but `alignment_confidence = conservative`

This improves:

- `design_block_design -> run_simulation`
- `run_simulation -> execute_ila_debug` when source simulation provenance is still topology-conservative

### `blocked`

Topology-aware proof now blocks a path when the proof is explicitly outside the allowed boundary, not just when the proof is absent.

Typical blocked signals are:

- `gap_codes` matching policy blocked codes
- `gap_families` such as `policy_boundary`, `external_contract`, `topology_forbidden`

This improves:

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`
- `run_simulation -> execute_ila_debug` when source simulation provenance already carries blocked proof disposition

## Path-by-Path Effect

### `design_block_design -> run_simulation`

This path remains confirmation-first by default.

What improved in this round:

- topology-aware refs now participate in target-alignment evaluation
- conservative mapping quality can now trigger `requires_user_input` instead of unstable auto/confirmation drift
- strong topology-aware alignment can preserve the narrow `auto_execute` path

What still does not become broadly automatic:

- system-level proof with conservative contract gaps
- proof with unresolved surface mapping
- proof that still implies system-boundary ambiguity

### `design_ip -> run_simulation`

What improved in this round:

- topology-aware proof now enters the revalidation candidate payload
- `gap_families` and `alignment_confidence` now affect confirmation and blocked outcomes
- proof provenance now remains visible in follow-up transition data and cross-domain provenance

What still does not become broadly automatic:

- proof with policy-boundary gaps
- proof with only conservative topology-aware mapping

### `run_simulation -> execute_ila_debug`

This edge still starts from simulation evidence classification first.

What improved in this round:

- if the source simulation action already carries topology-aware proof provenance, orchestration now uses it as an escalation guard
- conservative source-proof alignment can force confirmation or extra input before hardware escalation
- blocked source-proof gaps can stop hardware escalation early

What still does not become broadly automatic:

- simulation results without stable runtime-to-probe mapping
- source proof that still lacks stable topology-aware target mapping

## Provenance Consistency

The new proof semantics stay internal but consistent across:

- `result_data["domain_transition"]`
- `payload.cross_domain_provenance`
- transition events emitted by the workflow manager

The manager does not expose these fields as new public schema in this round.

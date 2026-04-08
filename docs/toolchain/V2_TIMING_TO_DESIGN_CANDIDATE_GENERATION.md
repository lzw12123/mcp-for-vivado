# v2 Timing-To-Design Candidate Generation

## 1. Purpose
- This document freezes the minimal adapter-side rules for generating a
  `timing -> design` follow-up candidate.
- The adapter still returns `AdapterOperationResult`.
- The adapter does not generate `ActionProposal`.
- The adapter only emits better timing evidence plus workflow-consumable
  candidate payloads.

## 2. Stable Output Shape
`VivadoV2Adapter.execute_timing_closure_minimal(...)` now embeds:

- `data.timing_to_design_ip.enabled`
- `data.timing_to_design_ip.design_ip_candidates`
- `data.timing_to_design_ip.candidate_generation`
- `data.timing_to_design_block_design.enabled`
- `data.timing_to_design_block_design.design_block_design_candidates`
- `data.timing_to_design_block_design.candidate_generation`

This shape is intentionally aligned with the current workflow-side transition
config keys:

- `request_data.cross_domain.timing_to_design_ip.design_ip_candidates[*]`
- `request_data.cross_domain.timing_to_design_block_design.design_block_design_candidates[*]`

## 3. When The Adapter Generates A Design-IP Candidate
The adapter only auto-generates `design_ip_candidates[*]` when all of the
following hold:

1. timing findings include `localized_hotspot`
2. `hotspot_scope` is one of:
   - `ip`
   - `managed_wrapper`
   - `wrapper`
3. at least one IP hotspot target can be inferred from:
   - `TimingClosureMinimalSpec.hotspot_ip_candidates`
   - or timing `subject_refs` such as `ip:<target>`

For each inferred hotspot IP, the adapter generates one scaffold candidate.

## 4. When The Adapter Generates A Design-Block-Design Candidate
The adapter only auto-generates `design_block_design_candidates[*]` when all of
the following hold:

1. timing findings include `localized_hotspot`
2. `hotspot_scope` is one of:
   - `bd`
   - `block_design`
   - `interconnect`
   - `clocking`
   - `reset`
   - `axi_fabric`
   - `fabric`
3. at least one BD hotspot target can be inferred from:
   - `TimingClosureMinimalSpec.hotspot_bd_candidates`
   - or timing `subject_refs` such as `bd_region:<target>`

For each inferred hotspot BD region, the adapter generates one scaffold
candidate.

## 5. Candidate Differentiation Rules
### 5.1 `design_ip`
- target key:
  - `target_ip`
- minimal executable spec:
  - `ip_name`
  - `module_name`
  - `description`
  - scaffold `parameters`
  - scaffold `body_lines`
- change-scope heuristic:
  - `managed_wrapper -> wrapper_only`
  - `wrapper -> local_wrapper`
  - otherwise `parameter_or_wrapper_only`

### 5.2 `design_block_design`
- target key:
  - `target_bd_region`
- minimal executable spec:
  - `bd_name`
  - seeded `ip_instances`
  - empty `interface_connections`
  - empty `net_connections`
- scope-to-seed heuristic:
  - `interconnect` / `axi_fabric` / `fabric`:
    - seed `smartconnect`
  - `clocking`:
    - seed `clk_wiz`
  - `reset`:
    - seed `proc_sys_reset`
  - fallback:
    - seed `util_vector_logic`
- change-scope heuristic:
  - `interconnect` / `axi_fabric` / `fabric` -> `internal_connection_or_param_only`
  - `reset` -> `internal_connection_only`
  - `clocking` -> `parameter_only`
  - otherwise `local_structure_only`

## 6. Managed-Scope Proof Generation
The adapter emits local proof hints in `managed_scope_proof`.

Current proof sources:

- `timing_spec.ai_managed_target=true`
- `timing.hotspot_scope=<scope>`
- explicit hotspot candidate lists:
  - `timing_spec.hotspot_ip_candidates includes <target>`
  - `timing_spec.hotspot_bd_candidates includes <target>`
- project structure hints:
  - `project.sources include <ip_name>` for RTL-like source stems
  - `project.sources include block_design` when `.bd` exists

These are hints only. Workflow still owns the final managed-scope decision.

## 7. Risk Hint Rules
The adapter currently emits conservative scaffold-risk hints.

### 7.1 `design_ip`
- default:
  - `L3`
- escalate to `L4` when any of the following are true:
  - `user_owned_target`
  - `affects_external_interface`
  - `requires_tradeoff_input`

### 7.2 `design_block_design`
- default:
  - `L3`
- escalate to `L4` when any of the following are true:
  - `user_owned_target`
  - `affects_external_interface`
  - `adds_external_ports`
  - `modifies_address_map`
  - `touches_clock_tree`
  - `touches_system_topology`
  - `requires_tradeoff_input`
  - `hotspot_scope == clocking`

The intent is to lower input burden without letting the adapter claim that a
generated scaffold is already safe for autonomous execution.

## 8. What Still Requires Manual Input
The adapter still does not solve:

- topology-aware block-design refinement plans
- netlist-aware IP-local edit strategy generation
- external interface contract reasoning
- latency/resource/performance tradeoff arbitration
- multi-candidate conflict resolution
- exact managed-scope proof against workflow design intent

These remain workflow or later AI-inference responsibilities.

## 9. Boundary With Workflow
- Adapter responsibility:
  - classify timing evidence
  - emit scaffold candidates
  - emit managed-scope hints and risk hints
- Workflow responsibility:
  - decide whether the candidate is unique enough
  - decide whether proof is strong enough
  - decide `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - generate the actual `ActionProposal`

This preserves the frozen v2 cross-domain boundary.

# FPGA MCP v2 Draft Internal API

## Purpose
- This document records the current v2 MCP interface-layer draft.
- The goal is to let the v2 workflow shell be accepted by the interface layer now, without freezing public MCP names.
- All names in this document are internal drafts only.
- v2 phase-1 public names are now frozen separately in:
  - [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)

## Placement
- v1 server remains unchanged:
  - [server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/server.py)
- v2 uses a separate internal draft server:
  - [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
- v2 public phase-1 uses a separate frozen public server:
  - [v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
- v2 workflow state is now managed by the minimal workflow manager:
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)

## Draft-only rules
- All v2 interface names are prefixed with `draft_`.
- `FpgaMcpV2DraftServer.list_methods()` exposes `stability=draft_internal`.
- These names are intentionally not registered on the v1 server.
- This document does not add new public names beyond the frozen phase-1 public layer.

## Current draft methods

### Intent draft methods
- `draft_intent_design_ip`
- `draft_intent_design_block_design`
- `draft_intent_run_simulation`
- `draft_intent_execute_ila_debug`
- `draft_intent_execute_timing_closure`

### Workflow query draft methods
- `draft_get_workflow`
- `draft_list_workflows`
- `draft_get_workflow_events`

### Workflow control draft methods
- `draft_confirm_workflow`
- `draft_reject_workflow`
- `draft_cancel_workflow`

## Current envelope draft

### Async draft intent methods
- Outer shell:
  - `status=accepted`
  - `stability=draft_internal`
  - `workflow_id`
  - `workflow`
- `workflow` is serialized from `WorkflowResult`.

### Sync draft query methods
- Outer shell:
  - `status=ok`
  - `stability=draft_internal`
  - `result`

### Error shell
- Reuses the current structured `ErrorEnvelope`.
- This round does not introduce a new error protocol.

## pending_confirmation carriage
- `pending_confirmation` is currently carried inside `workflow.pending_confirmation`.
- This reuses the existing [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/v2_models.py) `WorkflowResult` field.
- This round does not duplicate `pending_confirmation` into a new top-level MCP envelope field.
- Reason:
  - avoids introducing a new unapproved outer protocol object
  - keeps confirmation semantics in workflow scope, not v1 task scope

## Workflow events
- v2 draft keeps workflow events as a separate query path.
- Public query method:
  - `get_workflow_events`
- Current internal query method:
  - `draft_get_workflow_events`
- Reason:
  - workflow events are not the same thing as v1 task progress / visible-step events
  - `get_workflow_events` now owns the frozen public timeline projection
  - `draft_get_workflow_events` remains available for richer internal event inspection without leaking that shape into the public contract

## Workflow manager integration
- The draft server is connected to [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py).
- The manager owns:
  - `WorkflowContext`
  - `WorkflowIterationRecord`
  - `WorkflowEvent`
  - `WorkflowResult`
- When the execution bridge is configured, the draft server can dispatch real v2 adapter execution through the workflow layer.
- The draft server accepts intent, creates workflow records, produces action proposals, records pending confirmation when the workflow risk policy requires it, and exposes workflow control and input-recovery methods.

## Current confirmation behavior
- The draft manager evaluates a draft risk level per target domain.
- Default internal draft risk levels:
  - `ip -> L2`
  - `block_design -> L2`
  - `simulation -> L1`
  - `ila_debug -> L2`
  - `timing_closure -> L3`
- If `requested_risk_level` is above `risk_policy.auto_execute_max_level`, the workflow moves to:
  - `WorkflowState.WAITING_FOR_CONFIRMATION`
  - `WorkflowDecisionMode.REQUIRES_CONFIRMATION`

## Minimal workflow control behavior

### `draft_confirm_workflow`
- Valid only when workflow state is `waiting_for_confirmation`.
- Effect:
  - clears `context.pending_confirmation_id`
  - `workflow.pending_confirmation` becomes `null`
  - workflow either resumes execution or returns to `running`, depending on whether a real execution bridge is configured
  - workflow event stream appends a `context_updated` event with `control_action=confirmed`

### `draft_reject_workflow`
- Valid only when workflow state is `waiting_for_confirmation`.
- Effect:
  - clears `context.pending_confirmation_id`
  - `workflow.pending_confirmation` becomes `null`
  - workflow state becomes `canceled`
  - workflow event stream appends a `workflow_canceled` event with `control_action=rejected`
- This round explicitly treats reject as `canceled`, not `blocked`.

### `draft_cancel_workflow`
- Valid for non-terminal workflows:
  - `draft`
  - `running`
  - `waiting_for_input`
  - `waiting_for_confirmation`
  - `blocked`
- Effect:
  - clears `pending_confirmation`
  - clears `pending_user_input`
  - clears `blocked_reason`
  - workflow state becomes `canceled`
  - workflow event stream appends `workflow_canceled`
- If workflow is already `canceled`, cancel is treated as idempotent.
- If workflow is already `succeeded` or `failed`, cancel is rejected as invalid.

## Resume decision
- `draft_resume_workflow` is intentionally not added in this round.
- Reason:
  - the current minimal manager already allows the next iteration to resume from waiting states
  - real execution resume semantics are not frozen yet
  - adding a public-looking draft resume API now would overstate the current capability

## Open items still waiting for later freeze
- Whether multiple active workflows per workspace will be public-facing beyond phase 1
- When `timing_closure` and `ila_debug` should graduate from draft/internal to a future public phase

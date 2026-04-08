# FPGA MCP v2 Public Candidate API

## Status
- This document is preserved as freeze-review history.
- The frozen phase-1 public surface now lives in:
  - [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
- The candidate layer itself is no longer the long-term public layer.

## Purpose
- This document proposes the first batch of v2 public MCP method candidates.
- These names and envelopes are still proposals for PM freeze review.
- They do not replace the current draft/internal server.

## Coexistence
- v1 frozen server stays unchanged:
  - [server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/server.py)
- v2 draft/internal server stays unchanged:
  - [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
- v2 public candidate surface is isolated in a separate server:
  - [v2_public_candidate_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_candidate_server.py)

## Candidate server status
- `FpgaMcpV2PublicCandidateServer` exposes `stability=public_candidate`.
- This means:
  - intended for PM freeze discussion
  - suitable for envelope and naming review
  - not yet a frozen public API contract

## First-batch candidate methods

### Workflow creation and query
- `create_workflow`
- `get_workflow`
- `list_workflows`
- `get_workflow_events`

### Intent candidates
- `design_block_design`
- `design_ip`
- `run_simulation`

### Workflow control candidates
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

## Draft to candidate mapping

| Candidate method | Current internal source |
| --- | --- |
| `create_workflow` | direct `WorkflowManager.create_workflow(...)` |
| `get_workflow` | `draft_get_workflow` |
| `list_workflows` | `draft_list_workflows` |
| `get_workflow_events` | `draft_get_workflow_events` |
| `design_block_design` | `draft_intent_design_block_design` |
| `design_ip` | `draft_intent_design_ip` |
| `run_simulation` | `draft_intent_run_simulation` |
| `confirm_workflow` | `draft_confirm_workflow` |
| `reject_workflow` | `draft_reject_workflow` |
| `cancel_workflow` | `draft_cancel_workflow` |
| `submit_workflow_input` | `draft_submit_workflow_input` |

## Methods that should remain draft/internal
- `draft_intent_execute_timing_closure`
- `draft_intent_execute_ila_debug`

Reason:
- both are already real internal workflows
- both still carry more volatile resume / risk / hardware-side semantics
- exposing them in the first public batch would over-expand the surface before envelope review is complete

## Candidate envelope proposal

### Async intent candidate envelope

```json
{
  "status": "accepted",
  "stability": "public_candidate",
  "workflow_id": "wf_xxx",
  "workflow": { "...": "WorkflowResult" },
  "pending_confirmation": null,
  "pending_user_input": null
}
```

Notes:
- `workflow` remains the canonical workflow snapshot payload.
- top-level `pending_confirmation` and `pending_user_input` are candidate public convenience fields.
- they mirror workflow-scoped state and do not replace workflow state.

### Sync workflow snapshot envelope

```json
{
  "status": "ok",
  "stability": "public_candidate",
  "workflow_id": "wf_xxx",
  "workflow": { "...": "WorkflowResult" },
  "context": { "...": "WorkflowContext" },
  "pending_confirmation": null,
  "pending_user_input": null
}
```

Used by:
- `create_workflow`
- `get_workflow`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

### Sync collection envelope

```json
{
  "status": "ok",
  "stability": "public_candidate",
  "result": { "...": "query result" }
}
```

Used by:
- `list_workflows`
- `get_workflow_events`

## pending field proposal

### `pending_confirmation`
- Candidate recommendation:
  - keep canonical workflow copy in `workflow.pending_confirmation`
  - add top-level mirror `pending_confirmation`
- Reason:
  - existing workflow model already has a dedicated field
  - top-level mirror makes client routing easier
  - does not move confirmation semantics into v1 task state

### `pending_user_input`
- Candidate recommendation:
  - keep current workflow copy in `workflow.data.pending_user_input`
  - add top-level mirror `pending_user_input`
- Reason:
  - current nested location is too internal for a stable public surface
  - top-level mirror lets clients detect recovery prompts without understanding internal `data`

## Workflow events exposure
- Candidate recommendation:
  - expose workflow events publicly as a separate query method
  - current candidate method: `get_workflow_events`
- Reason:
  - workflow events are not v1 task progress or visible-step events
  - keeping them separate avoids overloading `get_workflow`
  - this keeps pagination / cursor strategy open for a later freeze round

## Current implementation shape
- The public candidate server does not replace the draft server.
- It proxies stable-enough internal draft methods and normalizes their names and envelopes.
- It still uses the same `WorkflowManager`:
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)

## PM decisions still needed
- Whether the first public batch should include `create_workflow` as a standalone method.
- Whether `pending_confirmation` and `pending_user_input` should remain mirrored top-level in the frozen API.
- Whether `get_workflow_events` stays public in phase 1 or moves behind later pagination work.
- When `timing_closure` and `ila_debug` are mature enough to move from draft/internal to public candidate.

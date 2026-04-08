# FPGA MCP v2 Public API

## Purpose
- This document records the current frozen v2 public MCP surface.
- It replaces the earlier public-candidate proposal layer for external-facing use.
- The v2 draft/internal surface remains separate and unchanged.

## Layering
- v1 frozen public:
  - [server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/server.py)
- v2 public:
  - [v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
- v2 draft/internal:
  - [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)

## Frozen v2 public methods

### Workflow creation and query
- `create_workflow`
- `get_workflow`
- `list_workflows`
- `get_workflow_events`

### Intent methods
- `design_block_design`
- `design_ip`
- `run_simulation`

### Workflow control methods
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

## Still not public
- `draft_intent_execute_timing_closure`
- `draft_intent_execute_ila_debug`

## Public to draft/internal mapping

| Public method | Internal source |
| --- | --- |
| `create_workflow` | direct `WorkflowManager.create_workflow(...)` |
| `get_workflow` | `draft_get_workflow` |
| `list_workflows` | `draft_list_workflows` |
| `get_workflow_events` | public projection over `WorkflowManager.list_workflow_events(...)` |
| `design_block_design` | `draft_intent_design_block_design` |
| `design_ip` | `draft_intent_design_ip` |
| `run_simulation` | `draft_intent_run_simulation` |
| `confirm_workflow` | `draft_confirm_workflow` |
| `reject_workflow` | `draft_reject_workflow` |
| `cancel_workflow` | `draft_cancel_workflow` |
| `submit_workflow_input` | `draft_submit_workflow_input` |

## Public envelope

### Workflow envelope

```json
{
  "status": "ok or accepted",
  "stability": "public",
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
- `design_block_design`
- `design_ip`
- `run_simulation`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

Rules:
- `workflow` remains the canonical workflow snapshot.
- `pending_confirmation` is mirrored from `workflow.pending_confirmation`.
- `pending_user_input` is mirrored from the current workflow pending-input carrier.

### Collection envelope

```json
{
  "status": "ok",
  "stability": "public",
  "result": { "...": "query result" }
}
```

Used by:
- `list_workflows`

### Workflow events envelope

```json
{
  "status": "ok",
  "stability": "public",
  "result": {
    "workflow_id": "wf_xxx",
    "events": [
      {
        "event_id": "wf_xxx:evt:1",
        "workflow_id": "wf_xxx",
        "sequence": 1,
        "timestamp": "2026-03-23T10:00:00Z",
        "event_type": "workflow_started",
        "workflow_state": "running",
        "iteration_id": "iter_xxx",
        "task_id": null,
        "summary": "Workflow moved from draft to running.",
        "refs": {
          "parameter_inference_ref": null,
          "action_proposal_ref": null,
          "confirmation_id": null,
          "delta_refs": [],
          "evidence_refs": []
        },
        "details": {
          "target_domain": null,
          "control_action": null,
          "visible_steps": [],
          "missing_inputs": [],
          "blocked_reason_code": null
        },
        "extensions": {}
      }
    ],
    "page_info": {
      "limit": 100,
      "returned": 1,
      "next_cursor": null,
      "has_more": false
    }
  }
}
```

Used by:
- `get_workflow_events`

Rules:
- `get_workflow` = current snapshot.
- `get_workflow_events` = ordered public timeline.
- Events are returned through a public projection only; draft/internal raw event objects are not exposed.
- The public event projection keeps only:
  - `event_id`
  - `workflow_id`
  - `sequence`
  - `timestamp`
  - `event_type`
  - `workflow_state`
  - `iteration_id`
  - `task_id`
  - `summary`
  - `refs`
  - `details`
  - `extensions`
- Internal payloads such as raw `parameter_inference_result`, raw `action_proposal`, raw `confirmation_request`, and free-form internal `data` do not appear in the public response.
- Pagination is cursor-only.
- Requests use `workflow_id`, optional `cursor`, and optional `limit`.
- Default `limit=100`.
- Max `limit=200`.
- `next_cursor` is an opaque token that resumes after the last returned `sequence`.
- `has_more` is `true` only when another page is available.
- While the workflow exists, the public event timeline is not silently retention-trimmed.

Current public event types:
- `workflow_started`
- `iteration_started`
- `parameter_inference_completed`
- `action_proposed`
- `requires_confirmation`
- `requires_user_input`
- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_blocked`
- `workflow_completed`
- `workflow_failed`
- `workflow_canceled`

Compatibility rule:
- Adding a new public `event_type` requires a separate freeze review.

## Pending fields

### `pending_confirmation`
- Stays available as:
  - `workflow.pending_confirmation`
  - top-level `pending_confirmation`
- The top-level field is part of the frozen public contract.

### `pending_user_input`
- Stays available as:
  - top-level `pending_user_input`
  - internal workflow-carried copy
- Clients should treat the top-level field as the stable public read path.

## Isolation rules
- v1 public remains unchanged.
- v2 public does not expose draft/internal method names.
- v2 public does not expose timing-closure or ILA-debug intent methods in the current frozen surface.
- v2 public does not expose `draft_get_workflow_events`; it exposes only the public `get_workflow_events` projection.
- v2 public still routes through the same `WorkflowManager`; it does not bypass orchestration.

## Historical note
- The earlier proposal document remains for freeze history:
  - [V2_PUBLIC_CANDIDATE_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_CANDIDATE_API.md)
- The earlier candidate module name remains only as a compatibility shim:
  - [v2_public_candidate_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_candidate_server.py)

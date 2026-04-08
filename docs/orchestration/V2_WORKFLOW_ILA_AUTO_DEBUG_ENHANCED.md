# V2 Workflow ILA Auto-Debug Enhanced

## Scope

This round extends `draft_intent_execute_ila_debug` from a single executable
closure to a minimal workflow-controlled automation loop.

The scope remains intentionally narrow:

- the adapter still executes one ILA round at a time
- the workflow layer decides whether to continue, confirm, ask for input, block, or succeed
- no new public MCP method is introduced
- no v1 task/stage semantics are changed

## Placement

The ILA automation decision point lives in `WorkflowManager`.

Execution order:

1. dispatch current `ila_debug` action proposal through `WorkflowExecutionBridge`
2. ingest the adapter result into workflow context, refs, events, and latest result
3. inspect `outputs.data.ila_debug`
4. decide the next workflow state in orchestration

This keeps the adapter as a single-round executor and prevents it from
generating the next `ActionProposal`.

## Inputs Used For Workflow Decisions

The workflow currently reads these adapter-returned fields:

- `outputs.data.ila_debug.selected_hw_ila`
- `outputs.data.ila_debug.hw_programming.hw_ila_count`
- `outputs.data.ila_debug.capture_summary.status`
- `outputs.data.ila_debug.capture_summary.capture_triggered`
- `outputs.data.ila_debug.capture_summary.capture_uploaded`

In this round, the minimal automation goal is:

- `capture_ready`

That means the workflow only decides whether the ILA closure has reached a
state where a hardware ILA is visible and GUI capture context is ready.

## Internal Auto-Debug Payload

ILA automation uses a workflow-only internal payload block:

```json
{
  "auto_debug": {
    "enabled": true,
    "goal": "capture_ready",
    "max_iterations": 2,
    "request_retry_input_on_missing_ila": true,
    "retry_spec_library": [
      "210512180081",
      {
        "candidate_id": "fallback_target",
        "spec": {
          "hw_target_substring": "210512180081"
        },
        "risk_level": "L3",
        "summary": "Retry with the fallback board target."
      }
    ],
    "used_retry_candidate_ids": []
  }
}
```

Notes:

- this is not a frozen public API
- string retry candidates are treated as `hw_target_substring` overrides
- object retry candidates may carry:
  - `candidate_id`
  - `spec`
  - `risk_level`
  - `summary`

## Decision Rules

### `succeeded`

The workflow succeeds when:

- `selected_hw_ila` is present, or
- `capture_summary.status == "ready_for_capture_upload"`

This means the current round has already reached the minimal accepted ILA goal.

### `continue`

The workflow automatically starts another iteration when:

- no visible hardware ILA was found
- iteration budget remains
- a retry candidate exists in `retry_spec_library`
- the generated next-round proposal does not exceed
  `risk_policy.auto_execute_max_level`

### `waiting_for_confirmation`

The workflow pauses for confirmation when:

- a retry candidate exists
- a next-round ILA proposal is generated
- the generated proposal risk exceeds
  `risk_policy.auto_execute_max_level`

Risk resolution order is:

1. retry-candidate `risk_level`
2. `auto_debug.generated_risk_level`
3. current proposal `risk_level`
4. fallback `L3`

### `waiting_for_input`

The workflow requests more user input when:

- no visible hardware ILA was found
- no retry candidate remains
- `request_retry_input_on_missing_ila` is enabled

The workflow uses the existing recoverable input path:

- `input_type = "workflow_execution_context"`
- `missing_fields = ["spec"]`

The expected user input is an updated ILA spec, for example:

- `hw_target_substring`
- `device_part`
- other retry-relevant ILA spec overrides

### `blocked`

The workflow blocks when:

- `outputs.data.ila_debug` is missing
- `capture_summary` is missing
- `goal` is unsupported in this round
- iteration budget is exhausted before any hardware ILA becomes visible
- no retry candidate exists and input-based retry is disabled

## Next-Round Proposal Generation

The generated next ILA proposal is still built in `WorkflowManager`.

Rules:

1. clone the current `ila_debug` payload
2. merge the selected retry candidate into `payload.spec`
3. append the retry `candidate_id` into `auto_debug.used_retry_candidate_ids`
4. preserve workflow `delta_refs` and `evidence_refs` as `input_refs`
5. compute `requires_confirmation` using workflow risk policy

The adapter receives only that new single-round proposal.

## Result And Persistence

No persistence schema change was needed.

The already-persisted `WorkflowRecord` state keeps these ILA automation
snapshots consistent across restart-readable states:

- generated ILA retry proposals
- pending confirmation
- pending user input
- latest result data
- event stream

Additional result payload fields now commonly include:

- `auto_debug.status`
- `auto_debug.goal`
- `auto_debug.hw_ila_count`
- `auto_debug.capture_status`
- `auto_debug.selected_hw_ila`
- `auto_debug.next_retry_candidate_id`
- `auto_debug.next_retry_risk_level`

## GUI Impact

This round keeps GUI ownership unchanged.

`WorkflowExecutionBridge` still performs best-effort GUI sync for:

- `ila_config_opened`
- `ila_capture_opened`

The workflow only stores the resulting visible-step snapshots per iteration.

## Current Limits

This round does not yet implement:

- adapter-managed capture trigger planning
- real capture upload parsing
- waveform/content-based hardware diagnosis
- cross-domain chaining from ILA results into simulation or timing closure
- multi-goal ILA automation beyond `capture_ready`

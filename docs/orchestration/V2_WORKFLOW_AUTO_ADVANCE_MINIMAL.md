# V2 Workflow Auto-Advance Minimal

## Scope

This round moves v2 workflow orchestration from a single-round execution shell
to a minimal multi-round auto-advance loop.

The current auto-advance implementation is intentionally narrow:

- only `timing_closure` is auto-advanced
- next-round generation stays in `WorkflowManager`
- the adapter still executes a single round and never decides iteration 2+

Public MCP names are still not frozen.
The draft/internal boundary is unchanged.

## Placement

The auto-advance decision point lives in:

- `WorkflowManager.dispatch_action_proposal(...)`

Sequence:

1. dispatch current action proposal through `WorkflowExecutionBridge`
2. ingest the returned task result into workflow state/context
3. inspect the ingested execution result in the workflow layer
4. decide whether to:
   - continue to a new iteration
   - wait for confirmation
   - wait for user input
   - succeed
   - block
   - fail

This keeps multi-round control in orchestration rather than tool execution.

## Supported Domain

Current auto-advance support:

- `draft_intent_execute_timing_closure`

Current non-goals:

- automatic multi-round `simulation`
- automatic multi-round `ila_debug`
- cross-domain chained workflows
- LLM-driven strategy generation

## Minimal Input Contract

The first timing-closure round still uses the existing executable payload:

- `project_path`
- executable `toolchain`
- `payload.spec.goal`
- `payload.spec.constraint_strategy`
- `payload.spec.candidate_constraints`

Auto-advance adds an internal workflow-only payload block:

```json
{
  "auto_advance": {
    "enabled": true,
    "max_iterations": 2,
    "target_wns": 0.5,
    "max_setup_violations": 0,
    "candidate_constraints_library": [
      "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
    ],
    "generated_risk_level": "L3"
  }
}
```

Notes:

- this is workflow-layer internal payload, not a frozen public API
- the adapter ignores `auto_advance`
- `candidate_constraints_library` is only used to synthesize the next action proposal

## Decision Rules

After a timing-closure round succeeds technically, `WorkflowManager` reads:

- `outputs.data.timing_closure.after_timing`
- `outputs.data.timing_closure.comparison`

Then it applies the minimal rules below.

### 1. `failed`

The workflow goes to `failed` when the adapter task result itself is failed.

### 2. `succeeded`

The workflow goes to `succeeded` when both are true:

- `after_timing.wns >= target_wns`
- `after_timing.setup_violations <= max_setup_violations`

### 3. `blocked`

The workflow goes to `blocked` when:

- timing comparison data is missing or malformed, or
- `max_iterations` is exhausted before the target is met

### 4. `waiting_for_input`

The workflow goes to `waiting_for_input` when:

- the target is not met, and
- `candidate_constraints_library` has no unused next constraint

### 5. `waiting_for_confirmation`

The workflow goes to `waiting_for_confirmation` when:

- the target is not met
- a next candidate exists
- a next-round action proposal is generated
- that generated proposal has risk above `risk_policy.auto_execute_max_level`

### 6. continue to next iteration

The workflow auto-continues when:

- the target is not met
- a next candidate exists
- iteration budget remains
- the generated proposal does not require confirmation

## Next-Round Action Generation

The next-round `ActionProposal` is generated inside `WorkflowManager`.

Generation rules:

1. clone the current timing-closure proposal payload
2. append one unused candidate from `auto_advance.candidate_constraints_library`
3. preserve the original draft/internal payload shape
4. carry forward current workflow `delta_refs` and `evidence_refs` as `input_refs`
5. compute `requires_confirmation` from:
   - generated risk level
   - workflow `risk_policy.auto_execute_max_level`

The adapter only receives the resulting next-round proposal for execution.

## Iteration Lifecycle

When auto-advance continues:

1. current iteration is finalized with workflow state `running`
2. a new iteration is created with:
   - `trigger="auto_advance"`
   - `phase="action_planning"`
3. the generated next action proposal is recorded on that new iteration
4. workflow either:
   - dispatches immediately, or
   - waits for confirmation

This preserves the single-workflow / multi-iteration model already accepted in v2.

## Event Strategy

No new workflow event type is introduced in this round.

The existing event types are reused:

- `iteration_started`
- `action_proposed`
- `requires_confirmation`
- `requires_user_input`
- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_completed`
- `workflow_blocked`
- `workflow_failed`

The key effect is that multi-round workflows now emit repeated:

- `iteration_started`
- `action_proposed`
- `execution_dispatched`
- `evidence_ingested`

## Result And Context Updates

This round keeps the existing context model.

Workflow result/context updates still flow through normal ingestion:

- `delta_refs`
- `evidence_refs`
- `artifact_refs`
- `project_path`
- `task_ids`

Additional workflow-result data now carries:

- `task_result`
- `dispatch_task_id`
- `auto_advance.status`
- `auto_advance.target_wns`
- `auto_advance.max_setup_violations`
- optional `auto_advance.next_candidate_constraint`

No new top-level timing-specific fields were added to `WorkflowContext`.

## Confirmation Resume

Minimal confirmation resume still works.

If auto-advance generates a high-risk timing-closure proposal:

1. workflow enters `waiting_for_confirmation`
2. `draft_confirm_workflow` resumes the generated next iteration
3. execution then continues through the existing dispatch path

## Persistence Impact

This round remains memory-backed.

The persistence extension point is unchanged:

- `WorkflowStore`

To persist auto-advance behavior later, storage only needs to preserve:

- `WorkflowRecord`
- all `WorkflowIterationRecord` entries
- generated action proposals
- pending confirmation/user-input state

No adapter-side persistence changes are required for this round.

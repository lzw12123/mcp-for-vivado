# V2 Workflow Input Recovery Minimal

## Scope

This round adds the minimal workflow-side recovery loop for:

- `waiting_for_input -> user input -> automatic resume`

The implementation stays inside the workflow layer.
The adapter still does not decide how recovery should proceed.

Public MCP names are still not frozen.

## Minimal Entry

The draft/internal recovery entry is:

- `draft_submit_workflow_input`

This is intentionally still draft-only and internal.

The workflow manager entry is:

- `WorkflowManager.submit_user_input(...)`

## Supported Recovery Paths

Current supported recovery paths are:

1. `workflow_execution_context`
2. `timing_closure_candidate_constraints`

These cover the two highest-value minimal cases in the current v2 draft:

- a workflow cannot dispatch because execution context is incomplete
- timing-closure auto-advance cannot continue because no more candidate constraints exist

## Recovery Model

### 1. Execution-context recovery

This path is used when preflight reports:

- missing `project_path`
- missing `toolchain`
- missing `spec`

Current behavior:

1. user submits `provided_input`
2. workflow manager merges the new data into:
   - `WorkflowContext`
   - the waiting iteration's `action_proposal.payload`
3. workflow leaves `waiting_for_input`
4. workflow re-dispatches the same iteration automatically

This is the minimal recovery path used for workflows such as:

- `draft_intent_run_simulation`
- `draft_intent_design_ip`
- `draft_intent_design_block_design`
- `draft_intent_execute_ila_debug`
- `draft_intent_execute_timing_closure`

as long as they were blocked only by missing execution context.

### 2. Timing candidate recovery

This path is used when timing-closure auto-advance reports:

- `input_type = timing_closure_candidate_constraints`

Current behavior:

1. user submits one or more new constraint candidates
2. workflow manager appends them into `payload.auto_advance.candidate_constraints_library`
3. workflow manager generates the next timing-closure `ActionProposal`
4. workflow leaves `waiting_for_input`
5. workflow either:
   - dispatches the next iteration automatically, or
   - enters `waiting_for_confirmation` if the generated proposal exceeds risk policy

This keeps next-round generation in orchestration rather than the adapter.

## Input Write-Back Rules

### WorkflowContext updates

When applicable, recovery writes into `WorkflowContext`:

- `project_path`
- `toolchain_id`
- `session_id`
- `active_bd_path`
- `hardware_context`
- `design_intent`

### Action proposal payload updates

Recovery can also write into the waiting iteration's payload:

- `payload.project_path`
- `payload.toolchain_id`
- `payload.spec`
- `payload.auto_advance.candidate_constraints_library`

No v1 task model is modified.

## Resume Rules

### Resume same iteration

The workflow resumes the same iteration when:

- the pending input type is `workflow_execution_context`
- the patched payload is now sufficient for dispatch

### Resume next iteration

The workflow resumes with a new iteration when:

- the pending input type is `timing_closure_candidate_constraints`
- at least one new unused candidate now exists

The new iteration is created with:

- `trigger = "user_input_resume"`
- `phase = "action_planning"`

## State Transitions

### Recoverable states

Current recoverable workflow state:

- `waiting_for_input`

### After input submission

The workflow may transition to:

- `running`
- `waiting_for_confirmation`
- `waiting_for_input`
- `blocked`
- `succeeded`

depending on the resumed path and resumed execution result.

### Still incomplete input

If the newly submitted input is still insufficient:

- the workflow stays in `waiting_for_input`
- `pending_user_input` is refreshed

This is the current minimal fallback instead of introducing a complex form system.

## Event Strategy

No new workflow event type is added in this round.

Recovery reuses existing event types:

- `context_updated`
- `iteration_started`
- `action_proposed`
- `requires_user_input`
- `requires_confirmation`
- `execution_dispatched`

The workflow result also reflects:

- `pending_user_input` cleared when recovery succeeds
- `control_action = "input_submitted"` in the interim finalize data

## Current Limitations

This round does not yet support:

- arbitrary per-domain form schemas
- model-generated repair prompts
- user-input recovery for unsupported `input_type` values
- automatic replay of partially executed adapter steps
- persistence-backed recovery after process restart

## Persistence Impact

The persistence extension remains unchanged:

- `WorkflowStore`

To persist this recovery path later, storage only needs to preserve:

- waiting input payload
- waiting iteration action proposal
- generated next proposals
- current workflow state/context

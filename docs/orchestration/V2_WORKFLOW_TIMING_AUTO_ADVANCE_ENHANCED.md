# V2 Workflow Timing Auto-Advance Enhanced

## Scope

This round strengthens the existing `timing_closure` auto-advance loop in
`WorkflowManager`.

The enhancement stays inside the workflow layer:

- the adapter still executes only one timing-closure round
- `ActionProposal` generation still happens in orchestration
- no v1 task/state interface changes are introduced

## What Changed

Compared with the earlier minimal loop, the timing-closure workflow now adds:

- candidate metadata support in `auto_advance.candidate_constraints_library`
- candidate-specific risk handling for generated next-round proposals
- a stable stop rule for "no further improvement"
- richer auto-advance status data in workflow result payloads

## Candidate Library Format

The workflow-only `candidate_constraints_library` now accepts either:

```json
[
  "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
]
```

or:

```json
[
  {
    "candidate_id": "cand_uncertainty_1",
    "constraint": "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
    "risk_level": "L3",
    "summary": "Try a higher-risk follow-up constraint adjustment."
  }
]
```

Supported metadata:

- `candidate_id`
- `constraint`
- `risk_level`
- `summary`

This remains an internal workflow payload, not a frozen public API surface.

## Enhanced Decision Rules

After each successful single-round timing-closure execution,
`WorkflowManager` reads:

- `outputs.data.timing_closure.after_timing`
- `outputs.data.timing_closure.comparison`
- current `payload.auto_advance`
- current `payload.spec.candidate_constraints`

Then it applies the following branches.

### `succeeded`

The workflow succeeds when both are true:

- `after_timing.wns >= target_wns`
- `after_timing.setup_violations <= max_setup_violations`

### `blocked`

The workflow blocks when any of the following is true:

- timing data is missing or malformed
- `max_iterations` is exhausted
- `comparison.improved == false` and `stop_on_no_improvement == true`

`stop_on_no_improvement` defaults to `true` for stability in this round.

### `waiting_for_input`

The workflow waits for input when:

- the target is still not met
- the round is still eligible to continue
- but there is no unused candidate left in `candidate_constraints_library`

### `waiting_for_confirmation`

The workflow waits for confirmation when:

- a new follow-up candidate is available
- a next-round proposal is generated
- the generated proposal risk is above
  `risk_policy.auto_execute_max_level`

Risk resolution order is:

1. candidate-level `risk_level`
2. `auto_advance.generated_risk_level`
3. current proposal `risk_level`
4. fallback `L3`

### continue to next iteration

The workflow continues automatically when:

- the target is not yet met
- comparison data is valid
- the iteration budget is still available
- no-improvement stop rule is not triggered
- another unused candidate exists
- generated risk does not require confirmation

## Joint Decision Inputs

The next-step decision now depends on all three sources together:

1. `comparison`
   - especially `comparison.improved`
2. `after_timing`
   - especially `wns` and `setup_violations`
3. `candidate_constraints_library`
   - unused candidates determine whether another round is possible
   - candidate metadata can raise risk or customize the next-round summary

This gives a more stable split between:

- "keep trying"
- "stop because the loop is no longer improving"
- "ask the user for another candidate"
- "ask the user to confirm a riskier next round"

## Next-Round Proposal Generation

Generated follow-up timing proposals now:

- append exactly one unused candidate constraint
- preserve the existing payload shape
- inherit workflow refs as `input_refs`
- optionally inherit candidate-specific `risk_level`
- optionally inherit candidate-specific `summary`

The adapter still receives only the single generated round to execute.

## Result And Persistence Impact

No persistence schema change was required.

Because `WorkflowRecord` persistence already stores:

- iterations
- latest action proposals
- pending confirmation
- pending user input
- latest result payload

the enhanced auto-advance branches remain restart-readable after persistence.

Additional result payload fields now commonly include:

- `auto_advance.status`
- `auto_advance.stop_on_no_improvement`
- `auto_advance.comparison_improved`
- `auto_advance.next_candidate_constraint`
- `auto_advance.next_candidate_risk_level`

## Current Limits

This round still does not do:

- AI-generated new timing candidates
- structural RTL edits as part of timing closure
- cross-domain chained auto-advance
- automatic resume of in-flight tool execution after process restart

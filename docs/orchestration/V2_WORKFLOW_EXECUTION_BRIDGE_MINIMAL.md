# V2 Workflow Execution Bridge Minimal

## Scope

This round wires one real executable v2 closure without freezing any public MCP method names.

The chosen closures are:

- `draft_intent_design_block_design`
- `draft_intent_design_ip`
- `draft_intent_run_simulation`
- `draft_intent_execute_timing_closure`
- `draft_intent_execute_ila_debug`

The bridge keeps the draft/internal boundary intact:

- the draft server still exposes only `draft_*` methods
- `WorkflowManager` owns workflow lifecycle and ingestion
- the adapter still owns tool execution and stable `data.design_deltas` / `data.evidence_bundles`
- GUI visible-step handling stays in the session layer

## Dispatch Hook Placement

The dispatch hook now lives in `WorkflowManager.dispatch_action_proposal(...)`.

Why this layer:

- workflow state changes belong to the workflow layer
- dispatch success/failure must be reflected as workflow events and workflow results
- v1 `TaskState` / `TaskStage` remain untouched
- workflow phase is still modeled with v2 iteration phases, not v1 stages

`WorkflowManager` does not call the adapter directly.
It delegates execution to `WorkflowExecutionBridge`.

## Execution Bridge Responsibility

`WorkflowExecutionBridge` is an internal bridge that:

1. preflights an action proposal
2. resolves required execution context
3. dispatches the supported intent to the v2 adapter
4. performs best-effort GUI visible-step sync
5. returns a task-result-shaped payload for workflow ingestion

Current supported paths:

- `target_domain=block_design`
- `target_domain=ip`
- `target_domain=simulation`
- `target_domain=timing_closure`
- `target_domain=ila_debug`

Current unsupported paths:

- none in the current v2 draft workflow manager round-one closure set

Unsupported paths remain blocked or stay on the existing draft shell path.

## Preflight Rules

Before dispatch, the bridge validates:

- `project_path`
- executable `toolchain`
- workflow-specific `spec`

If any of these are missing, the bridge does not dispatch.
Instead it returns `requires_user_input` data and `WorkflowManager` transitions the workflow to `waiting_for_input`.

This keeps `requires_user_input` as a workflow-layer semantic.

## Real Block Design Closure

For `draft_intent_design_block_design`, the bridge currently:

1. reads the action proposal payload
2. parses `request_data.spec` into `BlockDesignMinimalSpec`
3. resolves the toolchain from:
   - embedded `request_data.toolchain`, or
   - `toolchain_id` via the internal registry
4. calls `VivadoV2Adapter.build_block_design_minimal(...)`
5. syncs GUI to `VisibleStep.BLOCK_DESIGN_OPENED` if `session_id` and a session manager are available
6. returns a task-result-shaped payload to `WorkflowManager`

## Real Custom IP Closure

For `draft_intent_design_ip`, the bridge currently:

1. reads the action proposal payload
2. parses `request_data.spec` into `CustomIpDesignSpec`
3. resolves the toolchain from:
   - embedded `request_data.toolchain`, or
   - `toolchain_id` via the internal registry
4. calls `VivadoV2Adapter.design_custom_ip_minimal(...)`
5. optionally enables synthesis validation via `request_data.validate_with_synthesis`
6. returns a task-result-shaped payload to `WorkflowManager`

The minimal execution input is:

- `project_path`
- executable `toolchain`
- `request_data.spec.ip_name`
- `request_data.spec.module_name`
- `request_data.spec.description`

Optional spec expansion includes:

- `parameters`
- `ports`
- `body_lines`
- `language`
- `vendor`
- `library`
- `version`
- `display_name`
- clock/reset toggles and names

## Real Simulation Closure

For `draft_intent_run_simulation`, the bridge currently:

1. reads the action proposal payload
2. parses `request_data.spec` into `SimulationMinimalSpec`
3. resolves the toolchain from:
   - embedded `request_data.toolchain`, or
   - `toolchain_id` via the internal registry
4. calls `VivadoV2Adapter.run_simulation_minimal(...)`
5. syncs GUI to `VisibleStep.SIMULATION_RESULT_OPENED` if `session_id` and a session manager are available
6. returns a task-result-shaped payload to `WorkflowManager`

The minimal execution input is:

- `project_path`
- executable `toolchain`
- `request_data.spec.simulation_top`
- `request_data.spec.testbench_path_or_name`

Optional spec expansion includes:

- `runtime`
- `mode`
- `signals`
- `waveform`
- `assertion_focus`

## Real Timing-Closure Closure

For `draft_intent_execute_timing_closure`, the bridge currently:

1. reads the action proposal payload
2. parses `request_data.spec` into `TimingClosureMinimalSpec`
3. resolves the toolchain from:
   - embedded `request_data.toolchain`, or
   - `toolchain_id` via the internal registry
4. calls `VivadoV2Adapter.execute_timing_closure_minimal(...)`
5. returns a task-result-shaped payload to `WorkflowManager`

The minimal execution input is:

- `project_path`
- executable `toolchain`
- `request_data.spec.goal`
- `request_data.spec.constraint_strategy`
- `request_data.spec.candidate_constraints` with at least one candidate constraint line

Optional spec expansion includes:

- `report_scope`
- `rerun_implementation`
- `jobs`

The current minimal closure reaches:

1. baseline timing analysis via implementation reports
2. generation of a minimal timing constraint patch file
3. patch application into the project constraints set
4. implementation rerun
5. before/after timing comparison JSON generation

## Real ILA-Debug Closure

For `draft_intent_execute_ila_debug`, the bridge currently:

1. reads the action proposal payload
2. parses `request_data.spec` into `IlaDebugMinimalSpec`
3. resolves the toolchain from:
   - embedded `request_data.toolchain`, or
   - `toolchain_id` via the internal registry
4. calls `VivadoV2Adapter.execute_ila_debug_minimal(...)`
5. performs best-effort GUI sync for:
   - `VisibleStep.ILA_CONFIG_OPENED`
   - `VisibleStep.ILA_CAPTURE_OPENED`
6. returns a task-result-shaped payload to `WorkflowManager`

The minimal execution input is:

- `project_path`
- executable `toolchain`
- `request_data.spec.hw_server_url`

Optional spec expansion includes:

- `hw_target_substring`
- `device_part`
- `jobs`
- Native ILA demo spec overrides such as `top_name`, `ila_core_name`, `sample_depth`, and `counter_width`

The current minimal closure reaches:

1. Native ILA demo design generation and build
2. hardware target selection and programming
3. immediate `hw_ila` visibility probe
4. metadata JSON generation
5. capture-readiness summary JSON generation
6. best-effort GUI open of ILA config and capture contexts

Current non-goal inside this closure:

- adapter-managed trigger planning
- adapter-managed real sample upload parsing
- deeper automatic hardware diagnosis decisions

## Ingestion Back Into Workflow

After adapter execution, `WorkflowManager` performs:

1. `dispatch_leaf_task(...)`
2. `ingest_leaf_task_result(...)`
3. `finalize_iteration(...)`

The ingestion path updates:

- iteration `design_deltas`
- iteration `evidence_bundles`
- iteration `visible_steps`
- workflow context `delta_refs`
- workflow context `evidence_refs`
- workflow context `task_ids`
- workflow context `project_path`
- workflow context `active_bd_path`
- workflow context `artifact_refs`

For custom IP execution, `artifact_refs` now carries the produced IP-related paths, including:

- RTL path
- IP root path
- packaged `component.xml`

For simulation execution, `artifact_refs` now also carries simulation result paths, including:

- simulation summary JSON
- simulation log/report path
- waveform path when enabled

For timing-closure execution, `artifact_refs` now also carries:

- generated timing constraint patch path
- before/after timing and utilization report snapshots
- before/after run logs
- timing comparison JSON

For ILA-debug execution, `artifact_refs` now also carries:

- generated ILA metadata JSON
- ILA capture-readiness summary JSON
- bitstream and `.ltx` outputs
- Native ILA source, manifest, and XCI artifacts

It also emits workflow events:

- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_completed` or `workflow_failed`

## Success / Failure Detection

Dispatch success/failure is determined by the adapter result:

- adapter `success=True` -> workflow finalizes to `succeeded`
- adapter `success=False` -> workflow finalizes to `failed`

The task-result-shaped payload carries:

- `summary`
- `outputs`
- `metrics`
- `warnings`
- `error`
- `visible_step_status`

`WorkflowManager` ingests that payload without changing adapter field names.

## Confirmation Resume

This round also wires minimal confirmation resume for the supported executable paths.

Behavior:

- `draft_confirm_workflow` clears `pending_confirmation`
- if the latest action proposal targets `block_design`, `ip`, `simulation`, `timing_closure`, or `ila_debug`, `WorkflowManager` immediately resumes dispatch on the same iteration
- unsupported domains still fall back to the old control-only behavior

## GUI Visible Step

GUI visible-step support is preserved, not moved into the workflow model.

The bridge only performs:

- best-effort `session_manager.sync_visible_step(...)`

The visible-step result is attached to the task-result-shaped payload and then recorded by workflow ingestion.

This means:

- v2 GUI route ownership stays in the session layer
- workflow only stores the resulting visible-step snapshot

Timing-closure does not add a new GUI visible-step route in this round.
The closure stays report/artifact driven.

ILA-debug reuses the existing GUI visible-step routes:

- `ila_config_opened`
- `ila_capture_opened`

## Persistence Extension

This round is still memory-backed by default.

The persistence boundary remains:

- `WorkflowStore`

Moving to persistence later only requires storing/loading `WorkflowRecord`.
The dispatch bridge does not depend on in-memory storage semantics.

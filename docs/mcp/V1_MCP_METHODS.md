# FPGA MCP v1 MCP Method List

## Exposure policy

- Product entrypoint remains MCP.
- v1 only exposes the currently frozen method surface.
- `open_block_design` and `run_simulation` remain outside the v1 registry.
- If a workspace has no bound toolchain, Vivado-related async methods return `requires_user_input`.
- v1 does not support `resume_with_selection`.

## Response shells

### Sync methods

- Success: `{"status": "ok", "result": ...}`
- Failure: `{"status": "error", "error": ErrorEnvelope}`

### Async methods

- Accepted: `{"status": "accepted", "task_id": "...", "task": Task}`
- Missing toolchain binding: `RequiresUserInput`
- Invalid params: `{"status": "error", "error": ErrorEnvelope}`

Relevant schemas:

- [sync-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/sync-response.schema.json)
- [async-accepted-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/async-accepted-response.schema.json)
- [error-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/error-response.schema.json)
- [requires-user-input.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/requires-user-input.schema.json)

## Registered methods

| Exposed name | Type | Internal target | Notes |
|---|---|---|---|
| `discover_toolchains` | sync | `Orchestrator.discover_toolchains` | Discover supported Vivado toolchains |
| `set_toolchain_binding` | sync | `Orchestrator.set_toolchain_binding` | Bind toolchain at workspace/global scope |
| `open_project` | async | `Orchestrator.open_project` | Open `.xpr` and sync `project_opened` |
| `close_project` | sync | `Orchestrator.close_project` | Close the current active project |
| `add_sources` | async | `Orchestrator.add_sources` | Update `sources_1` and sync `sources_updated` |
| `add_constraints` | async | `Orchestrator.add_constraints` | Update `constrs_1` and sync `constraints_updated` |
| `remove_project_reference` | async | `Orchestrator.remove_project_reference` | Remove a project file reference |
| `run_synthesis` | async | `Orchestrator.run_synthesis` | Run synthesis and sync `synthesis_completed` |
| `run_implementation` | async | `Orchestrator.run_implementation` | Run implementation and sync `implementation_completed` |
| `generate_bitstream` | async | `Orchestrator.generate_bitstream` | Generate bitstream and sync `bitstream_completed` |
| `configure_debug_ila` | async | `Orchestrator.configure_debug_ila` | Configure a project ILA core for a clock port and one or more probe ports |
| `download_bitstream` | async | `Orchestrator.download_bitstream` | Program the connected hardware device with a `.bit` file |
| `probe_hardware` | async | `Orchestrator.probe_hardware` | Probe the connected hardware target/device and report current programming visibility |
| `capture_ila` | async | `Orchestrator.capture_ila` | Refresh the visible hardware ILA, upload capture data, and sync `ila_capture_opened` |
| `read_timing_summary` | async | `Orchestrator.read_timing_summary` | Read timing summary and sync `timing_report_opened` |
| `read_utilization_summary` | async | `Orchestrator.read_utilization_summary` | Read utilization summary as structured data |
| `get_task` | sync | `Orchestrator.get_task` + `task_manager.get_result` | Return task snapshot plus final result |
| `list_tasks` | sync | `Orchestrator.list_tasks` | List tasks with optional workspace filter |
| `cancel_task` | sync | `Orchestrator.cancel_task` | Request cancellation for an existing task |
| `get_session_snapshot` | sync | `Orchestrator.get_session_snapshot` | Return current workspace Vivado session snapshot |

## Sync / async boundary

### Sync

- `discover_toolchains`
- `set_toolchain_binding`
- `close_project`
- `get_task`
- `list_tasks`
- `cancel_task`
- `get_session_snapshot`

### Async

- `open_project`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `run_synthesis`
- `run_implementation`
- `generate_bitstream`
- `configure_debug_ila`
- `download_bitstream`
- `probe_hardware`
- `capture_ila`
- `read_timing_summary`
- `read_utilization_summary`

## Error and degradation mapping

- MCP parameter validation errors map to `validation_error`
- Adapter `ErrorEnvelope` values are written into the task result with `task_id` and `raw_log_ref`
- Session-layer `visibility_error` only degrades the final state to `partial_success`
- `VisibleStep` and `TaskStage` stay separated

## Methods intentionally not exposed in v1

- `open_block_design`
- `run_simulation`

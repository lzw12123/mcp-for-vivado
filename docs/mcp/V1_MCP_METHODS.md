# FPGA MCP v1 MCP 方法清单

## 1. 暴露原则

- 产品唯一入口是 MCP。
- v1 只注册当前冻结范围内的方法。
- `open_block_design`、`run_simulation` 保留为 P1 命名空间，不在 v1 注册表中暴露。
- 缺少 binding 时，Vivado 相关异步方法返回 `requires_user_input`，调用方必须先调用 `set_toolchain_binding`，再重放原请求。
- v1 不支持 `resume_with_selection`。

## 2. 返回外壳

### 2.1 Sync 方法

- 成功：`{"status": "ok", "result": ...}`
- 失败：`{"status": "error", "error": ErrorEnvelope}`

### 2.2 Async 方法

- 接受执行：`{"status": "accepted", "task_id": "...", "task": Task}`
- 缺少 binding：直接返回 `RequiresUserInput`
- 请求参数校验失败：`{"status": "error", "error": ErrorEnvelope}`

相关 schema：

- [sync-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/sync-response.schema.json)
- [async-accepted-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/async-accepted-response.schema.json)
- [error-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/error-response.schema.json)
- [requires-user-input.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/requires-user-input.schema.json)

## 3. 方法注册表

| 暴露名 | 类型 | 内部调用 | 说明 |
|---|---|---|---|
| `discover_toolchains` | sync | `Orchestrator.discover_toolchains` | 扫描受支持 Vivado 版本 |
| `set_toolchain_binding` | sync | `Orchestrator.set_toolchain_binding` | 设置 workspace/global binding |
| `open_project` | async | `Orchestrator.open_project` | 打开 `.xpr`，并在 GUI 中同步 `project_opened` |
| `close_project` | sync | `Orchestrator.close_project` | 同步关闭当前工程上下文 |
| `add_sources` | async | `Orchestrator.add_sources` | 更新 `sources_1` 并同步 `sources_updated` |
| `add_constraints` | async | `Orchestrator.add_constraints` | 更新 `constrs_1` 并同步 `constraints_updated` |
| `remove_project_reference` | async | `Orchestrator.remove_project_reference` | 明确移除工程引用 |
| `run_synthesis` | async | `Orchestrator.run_synthesis` | 在 GUI 会话内执行综合并同步 `synthesis_completed` |
| `run_implementation` | async | `Orchestrator.run_implementation` | 在 GUI 会话内执行实现并同步 `implementation_completed` |
| `read_timing_summary` | async | `Orchestrator.read_timing_summary` | 读取时序摘要并同步 `timing_report_opened` |
| `read_utilization_summary` | async | `Orchestrator.read_utilization_summary` | 读取资源摘要并返回结构化 `utilization_summary` |
| `get_task` | sync | `Orchestrator.get_task` + `task_manager.get_result` | 返回 task 快照及最终结果 |
| `list_tasks` | sync | `Orchestrator.list_tasks` | 按 workspace 可选过滤任务列表 |
| `cancel_task` | sync | `Orchestrator.cancel_task` | 同步请求取消现有任务 |
| `get_session_snapshot` | sync | `Orchestrator.get_session_snapshot` | 返回当前 workspace 的 Vivado 会话快照 |

## 4. Sync / Async 边界

### 4.1 Sync

- `discover_toolchains`
- `set_toolchain_binding`
- `close_project`
- `get_task`
- `list_tasks`
- `cancel_task`
- `get_session_snapshot`

### 4.2 Async

- `open_project`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `run_synthesis`
- `run_implementation`
- `read_timing_summary`
- `read_utilization_summary`

冻结要求已满足：

- `close_project` 是 sync
- `cancel_task` 是 sync
- `remove_project_reference` 是 async

## 5. 错误与降级映射

- MCP 参数校验错误统一映射为 `validation_error`
- toolchain adapter 返回的 `ErrorEnvelope` 会被直接写入 task result，并补齐 `task_id` / `raw_log_ref`
- session 层 `visibility_error` 不覆盖主任务成功结论，只会把最终状态降级为 `partial_success`
- `VisibleStep` 与 `TaskStage` 保持分离，MCP 层只消费，不重定义

## 6. v1 未暴露方法

- `open_block_design`
- `run_simulation`

这两个方法保留给 P1，当前不注册、不出现在 `FpgaMcpServer.list_methods()` 中。

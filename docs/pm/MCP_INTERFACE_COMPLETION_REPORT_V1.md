### 角色
MCP 接口实现角色

### 本次任务
把当前已经通过验收的架构、编排、工具链适配、Vivado GUI 会话能力，正式接到 MCP 接口层，形成可调用的 v1 MCP 服务入口。

### 完成情况
- 已完成：
  - 新增 `fpga_mcp.mcp` 包，落地 v1 MCP 方法注册、参数校验和统一返回外壳。
  - 改造 `Orchestrator`，让 `open_project`、`add_sources`、`add_constraints`、`remove_project_reference`、`run_synthesis`、`run_implementation` 在 GUI 会话内通过 toolchain adapter 的 `SESSION_SCRIPT` 路径执行。
  - 打通 adapter 结构化结果到 task result 的映射，并在 MCP 层保留 `requires_user_input`、`partial_success`、`visibility_error`、结构化 `ErrorEnvelope`。
  - 补充 `close_project`、`cancel_task` 的 sync 处理和 `remove_project_reference` 的 async 处理。
  - 新增 MCP 返回壳 schema 和方法清单文档。
  - 新增 MCP 层单元测试，并确保全量测试通过。
- 未完成：
  - 无

### 交付物
- 文档：
  - [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md)
  - [MCP_INTERFACE_COMPLETION_REPORT_V1.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_INTERFACE_COMPLETION_REPORT_V1.md)
- 文件：
  - [server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/server.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/__init__.py)
  - [orchestrator.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/orchestrator.py)
  - [manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/manager.py)
  - [runner.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/runner.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/__init__.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/__init__.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/__init__.py)
  - [test_orchestration.py](/D:/ai_playgraund/vivado_mcp/tests/test_orchestration.py)
  - [test_mcp_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_mcp_server.py)
- Schema / 接口 / 图：
  - [requires-user-input.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/requires-user-input.schema.json)
  - [sync-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/sync-response.schema.json)
  - [async-accepted-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/async-accepted-response.schema.json)
  - [error-response.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/error-response.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V1_SCOPE_AND_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_SCOPE_AND_HANDOFF.md)
- 对应的交接文档：
  - [FPGA_MCP_V1_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V1_ARCHITECTURE.md)
  - [V1_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V1_ORCHESTRATION_SPEC.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V1.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md)
  - [VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
- 已覆盖的要求：
  - v1 MCP 入口与方法注册已实现。
  - MCP 方法已接入 orchestration 层。
  - 输入参数校验、sync/async 返回壳、错误包络已统一。
  - 缺少 binding 时返回 `requires_user_input`，恢复路径为 `set_toolchain_binding` 后由调用方重放原请求。
  - `close_project` / `cancel_task` 为 sync，`remove_project_reference` 为 async。
  - `open_block_design` / `run_simulation` 未纳入 v1 注册表。
  - MCP 层已消费 toolchain adapter 结构化结果，以及 session 层的 `visible_step` / `visibility_error` / `partial_success` 语义。
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - MCP 层不直接操作 Vivado；所有 Vivado 工作流继续经 `Orchestrator` 调度，再由 toolchain adapter + session runner 执行。
- 决策 2：
  - GUI 会话内命令执行采用新加的 `SessionScriptVivadoRunner`，以 adapter 的 `SESSION_SCRIPT` 统一承载 GUI 内 Tcl 执行，而不是在 MCP 层分叉出第二套执行逻辑。

### 风险与遗留问题
- 风险：
  - 当前 async 方法仍是“立即执行并返回 task_id”的单进程模型，不是后台 worker/队列模型；这满足 v1 接口契约，但不等同于真正的并发任务执行器。
- 遗留问题：
  - 无阻塞性遗留问题。
- 需要 PM 或其他角色确认的事项：
  - 若下一阶段要求真正的后台异步执行，需要在当前 task/orchestrator 之上再加调度器与持久化队列，但这不属于本轮 v1 冻结范围。

### 对下游的直接输入
- 可直接启动的角色：
  - 产品经理验收线程
  - 后续 QA / 集成验证角色
- 建议下游先读取的文件：
  - [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md)
  - [server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/server.py)
  - [orchestrator.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/orchestrator.py)
- 下游实现时必须遵守的约束：
  - 产品入口只有 MCP。
  - 不做自研桌面 GUI。
  - Vivado 相关流程必须依赖 Vivado GUI 会话。
  - v1 不支持 `resume_with_selection`。
  - 不得破坏 `VisibleStep` 与 `TaskStage` 分离。
  - 不得把 GUI 切换失败直接升级成主任务失败。
  - 不得把 `block_design_opened`、`simulation_result_opened` 当成 v1 必交付能力。

### 自评结论
可直接进入下一角色

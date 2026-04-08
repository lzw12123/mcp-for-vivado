### 角色
Workflow Manager 实现角色

### 本次任务
v2 phase-2 第一轮任务：打通最小 workflow 持久化闭环。

### 完成情况
- 已完成：
  - 在 [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py) 新增 `FileWorkflowStore`。
  - 持久化方案采用文件存储：一个 workflow 一个 JSON 文件，使用临时文件替换的最小原子写入方式。
  - 为以下核心对象补齐 `from_dict(...)` 恢复链：
    - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/v2_models.py) 中的 `WorkflowContext`
    - `WorkflowIterationRecord`
    - `WorkflowEvent`
    - `WorkflowResult`
    - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py) 中的 `WorkflowRecord`
  - 已持久化并可恢复：
    - workflow context
    - iterations
    - events
    - latest_result
    - `pending_confirmation`
    - `pending_user_input`
    - `blocked_reason`
    - refs 聚合结果
  - [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py) 和 [v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py) 在未显式注入 manager 时，默认改为使用文件持久化 store。
  - 增加 manager/store 级恢复测试与 public server 级重启读取测试。
- 未完成：
  - 还没有实现“重启后自动继续执行”。
  - 还没有做多进程并发写入保护。
  - 还没有做 store 版本迁移、清理和压缩策略。
  - 还没有把文件存储升级为 SQLite。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_PERSISTENCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_PERSISTENCE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_PERSISTENCE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_PERSISTENCE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/orchestration/v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/v2_models.py)
  - [src/fpga_mcp/orchestration/__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/__init__.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [src/fpga_mcp/mcp/v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
  - [tests/test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
  - [tests/test_v2_public_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_server.py)
- Schema / 接口 / 协议：
  - 未修改 v1 已冻结接口。
  - 未修改 v2 phase-1 已冻结 public 方法名。
  - 未修改 adapter 已稳定输出字段名。
  - 新增的是内部持久化实现与对象反序列化能力。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_KICKOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_KICKOFF.md)
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md)
  - [docs/mcp/V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - workflow 不再只存在于内存中。
  - 已支持 workflow 持久化存储与恢复读取。
  - iteration / context / `pending_confirmation` / `pending_user_input` 已持久化。
  - draft/public server 可通过 manager 读取持久化结果。
  - 重启后至少可重新读取 workflow。
  - confirm/reject/cancel 后的状态可持久化保留。
- 尚未覆盖的要求：
  - 重启后自动继续执行尚未实现。
  - 未做 SQLite。
  - 未做执行中 leaf task 的跨进程恢复。

### 关键决策
- 决策 1：
  - 持久化方案选择文件存储，而不是 SQLite。
  - 原因：当前模型天然适合 JSON 序列化；phase-2 第一轮更需要最小稳定恢复，不需要先引入 schema/migration 成本。
- 决策 2：
  - 以 `WorkflowRecord` 为持久化主快照单位。
  - 原因：它已经聚合了 context、iterations、events、latest_result 和等待态，最适合作为恢复边界。
- 决策 3：
  - 默认持久化只挂到 v2 draft/public server 的默认 manager 构造，不改 `WorkflowManager()` 的测试友好默认行为。
  - 原因：这样既能让实际 phase-2 server 默认落盘，又不打破已有内存态测试语义。
- 决策 4：
  - 本轮只保证“恢复读取”和“控制状态保留”，不保证“恢复后自动继续执行”。
  - 原因：PM 已明确这轮不要求把重启后自动继续执行一起做完。

### 风险与遗留问题
- 风险：
  - 当前 `FileWorkflowStore` 主要适合单进程或低并发写入场景，多进程并发写同一 workflow 仍存在竞争风险。
  - 当前 `list(...)` 对损坏 JSON 采用跳过策略，偏向可用性而不是严格失败。
  - 文件数量增多后，目录扫描性能不如 SQLite。
- 遗留问题：
  - 未实现自动恢复执行。
  - 未实现 store 版本号和迁移机制。
  - 未实现清理/归档策略。
  - 未实现事件压缩或增量存储。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先做“重启后恢复控制执行”，还是先把文件存储升级到 SQLite。
  - 是否需要为持久化 store 引入显式版本字段与迁移策略。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 复核角色
  - MCP 接口实现角色
  - Workflow manager 后续增强角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/orchestration/v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/v2_models.py)
  - [src/fpga_mcp/mcp/v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [docs/orchestration/V2_WORKFLOW_PERSISTENCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_PERSISTENCE_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口。
  - 不改 v2 phase-1 已冻结 public 方法名。
  - 不把 workflow state 混进 v1 task state。
  - 不改 adapter 已稳定输出字段名。
  - 后续若扩持久化能力，应优先保持 `WorkflowStore` 抽象稳定。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_workflow_manager tests.test_v2_public_server`
  - `python -m unittest tests.test_v2_draft_server tests.test_v2_public_server tests.test_workflow_manager`
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_v2_public_server tests.test_workflow_manager`
- 结果：
  - 三条命令均通过。
  - 已验证：
    - manager 重启后可恢复 `waiting_for_confirmation`
    - manager 重启后可恢复 `waiting_for_input`
    - confirm/cancel 后状态可持久化保留
    - public server 新实例可读取已持久化 workflow
    - 既有 draft/public/adapter/workflow 回归未损坏

### 自评结论
可直接进入下一角色

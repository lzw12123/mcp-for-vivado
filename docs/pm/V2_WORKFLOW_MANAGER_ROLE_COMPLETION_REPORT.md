### 角色
流程与编排工程师 / Workflow Manager 实现角色

### 本次任务
实现 v2 第一轮最小 `WorkflowManager`，让 workflow 能真实持有、推进和汇总一条 v2 闭环。

### 完成情况
- 已完成：
  - 新增内存态 `WorkflowManager`
  - 支持 workflow 创建 / 获取 / 列举
  - 支持 `WorkflowContext` 持有与更新
  - 支持 iteration 创建
  - 支持 ingestion v2 adapter 稳定输出的 `data.design_deltas` / `data.evidence_bundles`
  - 支持 workflow 级 event / result 生成
  - 支持最小 workflow 状态推进：
    - `draft`
    - `running`
    - `waiting_for_input`
    - `waiting_for_confirmation`
    - `blocked`
    - `succeeded`
    - `failed`
    - `canceled`
  - 明确持久化扩展点，当前默认 `InMemoryWorkflowStore`
- 未完成：
  - 未冻结正式对外 MCP 方法名
  - 未接入正式 MCP server envelope
  - 未实现持久化落盘 / SQLite
  - 未实现自动确认后的下一轮 resume API
  - 未实现 orchestration 对 v1 task manager 的自动派发编排

### WorkflowManager 现在能做什么
- 创建 / 获取 / 列举 workflow
- 为 workflow 创建 iteration，并在 `draft -> running`、`waiting_* -> running` 路径上推进状态
- 记录 parameter inference 和 action proposal
- 记录 leaf task dispatch
- ingestion leaf task 结果中的：
  - `outputs.data.design_deltas`
  - `outputs.data.evidence_bundles`
  - `outputs.data.parameter_inference_result`
- 生成 workflow 级 event
- 生成 workflow 级 result
- 把 `pending_confirmation` 挂回 workflow result
- 支持 `waiting_for_input` / `waiting_for_confirmation` / `blocked` / terminal states

### WorkflowManager 还不能做什么
- 不能直接代替正式 MCP v2 外部接口
- 不能持久化 workflow 到文件或数据库
- 不能自动确认 approval/reject 并继续下一轮
- 不能自动派发真实 v1 leaf task，只能接收 leaf task 结果后做 ingestion
- 不能替代 `v2_manager.py` 里现有 draft MCP 壳专用 manager；两者当前并存

### Adapter 结果 ingestion 状态
- 已经支持把 adapter 稳定输出 ingestion 进 workflow
- ingestion 入口读取的稳定字段为：
  - `outputs.data.design_deltas`
  - `outputs.data.evidence_bundles`
  - `outputs.data.parameter_inference_result`
- workflow context 会同步更新：
  - `delta_refs`
  - `evidence_refs`
  - `last_parameter_inference_ref`
  - `task_ids`

### `requires_confirmation` / `requires_user_input` 支持情况
- `requires_confirmation`
  - 已支持
  - workflow state 进入 `waiting_for_confirmation`
  - `pending_confirmation` 会出现在 `WorkflowResult`
- `requires_user_input`
  - 已支持
  - workflow state 进入 `waiting_for_input`
  - 当前先通过 `WorkflowResult.data.pending_user_input` 返回，尚未冻结独立 schema

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\__init__.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\v2_models.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
- Schema / 接口 / 图：
  - 无 schema 变更
  - 新增内部 manager / store 接口：
    - `WorkflowManager`
    - `WorkflowStore`
    - `InMemoryWorkflowStore`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PLANNING_OUTLINE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_THREAD_LAUNCH_PLAN.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\ROLE_COMPLETION_REPORT_TEMPLATE.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ORCHESTRATION_SPEC.md`
- 已覆盖的要求：
  - workflow manager 持有实体清晰
  - iteration 创建与结束路径清晰
  - leaf task 结果 ingestion 已落地
  - `pending_confirmation` 可挂回 workflow result
  - `delta_refs` / `evidence_refs` 聚合规则已落地
  - 内存态实现与后续持久化扩展点已明确
- 尚未覆盖的要求：
  - 还未把 manager 接到正式 MCP 方法层
  - 还未形成完整自动 resume / confirm / cancel 公开接口

### 关键决策
- 决策 1：
  - 新增独立 `workflow_manager.py`，不污染现有 v1 `manager.py`
- 决策 2：
  - 维持 leaf task 原始结果在 `outputs.data.*`，workflow 层只做 ingestion 和 refs 提升
- 决策 3：
  - `pending_confirmation` 仍然是 workflow 层语义，通过 `WorkflowResult` 暴露，不进入 v1 `TaskState`
- 决策 4：
  - `requires_user_input` 暂挂在 `WorkflowResult.data.pending_user_input`，避免本轮引入新的冻结协议对象
- 决策 5：
  - 持久化不在本轮实现，但先抽象 `WorkflowStore` 作为后续文件态 / SQLite 演进点

### 风险与遗留问题
- 风险：
  - 当前仅内存态，进程重启后 workflow 上下文和事件会丢失
  - `pending_user_input` 仍是临时内部结构，尚无独立冻结 schema
  - 还未与真实 v1 task dispatch 闭环整合，当前 ingestion 主要靠外部调用 manager 方法
- 遗留问题：
  - confirmation approval/reject 的标准入口还未实现
  - workspace 内多 active workflow 并发策略尚未冻结
  - event 是否原样上抛给 MCP client 仍待下一角色/PM 确认
- 需要 PM 或其他角色确认的事项：
  - `pending_user_input` 是否要在下一轮冻结为独立对象
  - 多 workflow 并发是否允许共享同一 workspace/session
  - workflow event 对外 envelope 是否直接复用当前内部结构

### 对下游的直接输入
- 可直接启动的角色：
  - MCP 接口实现角色
  - 下一轮更完整的 orchestration / risk evaluator / loop controller 角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\v2_models.py`
- 下游实现时必须遵守的约束：
  - 不冻结正式对外 MCP 方法名
  - 不修改 v1 `TaskState` / `TaskStage` / `VisibleStep`
  - 不改 adapter 已稳定输出的 `data.design_deltas` / `data.evidence_bundles`
  - 不让 adapter 直接生成 `ActionProposal`
  - 不把 workflow phase 伪装成 v1 task stage

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_workflow_manager tests.test_v2_workflow_models`
  - `python -m unittest tests.test_orchestration`
  - `python -m unittest tests.test_v2_draft_server`
- 结果：
  - `tests.test_workflow_manager` 与 `tests.test_v2_workflow_models` 共 11 个用例，全部通过
  - `tests.test_orchestration` 15 个用例，全部通过
  - `tests.test_v2_draft_server` 5 个用例，全部通过

### 自评结论
可直接进入下一角色

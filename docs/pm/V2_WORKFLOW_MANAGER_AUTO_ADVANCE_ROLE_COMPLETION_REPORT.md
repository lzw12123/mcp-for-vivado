### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：把 workflow 从“单轮真实执行闭环”推进到“最小多轮自动推进闭环”，优先打通 `draft_intent_execute_timing_closure`。

### 完成情况
- 已完成：
  - 在 `WorkflowManager.dispatch_action_proposal(...)` 之后新增 workflow 层自动分流逻辑，不再把所有成功执行都直接 finalize 为 `succeeded`。
  - 当前自动推进仅支持 `timing_closure`，保持 scope 收敛。
  - 新增最小下一轮动作生成规则：当 timing rerun 未达目标且仍有迭代预算、且存在未使用候选约束时，由 workflow 层生成下一轮 `ActionProposal`。
  - 支持五种分流结果：
    - 继续下一轮
    - `waiting_for_confirmation`
    - `waiting_for_input`
    - `blocked`
    - `succeeded`
  - 保持 adapter 不生成 `ActionProposal`，所有多轮控制仍留在 workflow 层。
  - 补充端到端测试：
    - 自动继续到第二轮并成功
    - 自动生成第二轮但转确认
    - 无新增候选时转补输入
  - 补充 manager 级测试：
    - `max_iterations` 耗尽时直接 `blocked`
- 未完成：
  - `simulation` 和 `ila_debug` 仍未接入自动推进。
  - 还没有复杂 AI 策略、自动约束推理或多候选排序能力。
  - 用户补充输入后的“自动重新生成 proposal”仍未接，本轮只把 workflow 正确挂到 `waiting_for_input`。
  - persistence 仍未实现。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_AUTO_ADVANCE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_AUTO_ADVANCE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [tests/test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- Schema / 接口 / 协议：
  - 未新增对外 schema。
  - 未冻结正式公开 MCP 方法名，仍保持 `draft_*` / `stability=draft_internal`。
  - 未修改 v1 已冻结接口，也未修改 adapter 已稳定输出字段名。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/V2_PUBLIC_API_FREEZE_GATES.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PUBLIC_API_FREEZE_GATES.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - workflow 在单轮完成后，已经可以在 workflow 层决定继续 / 确认 / 输入 / 阻断 / 成功。
  - 下一轮动作由 `WorkflowManager` 生成，不由 adapter 生成。
  - 当前自动推进只支持 `timing_closure`。
  - event / result / context 在自动推进路径中保持正常更新。
  - confirm 后支持最小 resume，且可继续执行自动生成的下一轮 timing proposal。
- 尚未覆盖的要求：
  - `simulation` / `ila_debug` 尚未自动化。
  - 用户补充输入后的自动恢复流程还未接。
  - 自动推进策略仍是规则驱动，不包含模型推理或更深决策。

### 关键决策
- 决策 1：
  - 自动推进挂在 `WorkflowManager.dispatch_action_proposal(...)` 的 ingestion 之后。
  - 原因：这里已经拥有最新 task result、最新 context、delta/evidence 聚合结果，最适合做 workflow 层分流。
- 决策 2：
  - 当前只对 `timing_closure` 启用自动推进。
  - 原因：它已经具备 baseline timing -> patch -> rerun -> comparison 的单轮闭环，最容易演进成最小多轮。
- 决策 3：
  - 不新增 event type，复用现有 `iteration_started`、`action_proposed`、`requires_confirmation`、`requires_user_input`、`workflow_completed`、`workflow_blocked` 等事件。
  - 原因：当前事件集已足够描述多轮推进，不需要扩协议面。
- 决策 4：
  - 下一轮 proposal 通过复制当前 payload 并追加一个新的 candidate constraint 生成。
  - 原因：保证自动推进仍沿用当前稳定的 adapter 输入结构，不引入新的 adapter 契约。

### 风险与遗留问题
- 风险：
  - 当前 auto-advance 依赖调用方在 `payload.auto_advance.candidate_constraints_library` 中提供额外候选约束；如果没有候选，workflow 只能转 `waiting_for_input`。
  - 目前的成功规则仅基于 `after_timing.wns` 与 `after_timing.setup_violations`，还没有更复杂的 timing QoR 判定。
  - 自动生成下一轮时默认只是“追加一个候选约束”，没有做约束冲突检测或策略排序。
- 遗留问题：
  - 用户补充新的候选约束后，workflow 还不能自动把这些输入编织回 proposal 并继续执行。
  - 还没有跨 domain 的多轮自动链路。
  - 还没有持久化和重启恢复。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先做“用户补充输入后的 resume 自动化”，还是把 auto-advance 扩到 `simulation`。
  - 是否需要把 auto-advance 内部 payload 形状进一步文档化为更正式的 draft contract。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 复核角色
  - MCP 接口实现角色
  - Toolchain/Adapter 实现角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [tests/test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
  - [docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不冻结正式公开 MCP 方法名。
  - 不修改 v1 已冻结接口。
  - 不让 adapter 直接生成 `ActionProposal`。
  - 不把 workflow phase 混进 v1 task stage。
  - 若继续扩自动推进，优先保持 domain-by-domain 收敛，不要一次扩到所有链路。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_v2_draft_server tests.test_workflow_manager`
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 两条命令均通过。
  - 回归结果覆盖：
    - timing_closure 自动继续到第二轮并成功
    - 自动生成下一轮但进入 `waiting_for_confirmation`
    - 无新增候选时进入 `waiting_for_input`
    - 迭代预算耗尽时进入 `blocked`
    - 既有五条真实执行闭环未回归损坏

### 自评结论
可直接进入下一角色

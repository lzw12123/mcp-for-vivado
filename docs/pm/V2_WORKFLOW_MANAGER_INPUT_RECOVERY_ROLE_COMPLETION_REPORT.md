### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：打通最小 `waiting_for_input -> 用户补输入 -> 自动恢复 -> 继续执行` 闭环。

### 完成情况
- 已完成：
  - 在 [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py) 新增 `WorkflowManager.submit_user_input(...)`。
  - 定义了 workflow 层最小恢复入口，并保持恢复决策在 orchestration 层，不下沉到 adapter。
  - 支持两类最小恢复场景：
    - `workflow_execution_context`
    - `timing_closure_candidate_constraints`
  - 对 `workflow_execution_context`：
    - 可把用户补充的 `project_path`、`toolchain_id`、`session_id`、`spec` 等写回 `WorkflowContext` 和当前 iteration 的 `action_proposal.payload`
    - 清理 `pending_user_input`
    - 自动对同一 iteration 重新 dispatch
  - 对 `timing_closure_candidate_constraints`：
    - 可把用户补充的候选约束写回 `payload.auto_advance.candidate_constraints_library`
    - 由 workflow 生成下一轮 timing `ActionProposal`
    - 自动创建下一轮 iteration 并继续 dispatch
    - 如风险超过阈值则自动转入 `waiting_for_confirmation`
  - 在 [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py) 新增 draft/internal 入口 `draft_submit_workflow_input`
  - 补充端到端回归：
    - simulation 缺执行上下文后补输入恢复
    - timing_closure 缺候选约束后补输入恢复并继续执行
  - 补充 manager 级回归：
    - 输入写回当前 iteration payload
    - 输入仍不完整时保持 `waiting_for_input`
- 未完成：
  - 尚未实现复杂多表单输入系统。
  - 尚未支持所有 `input_type` 的恢复，只支持当前两类。
  - 用户补输入后的持久化恢复仍未接入。
  - `simulation` / `ila_debug` 的多轮自动推进本身仍未扩展，本轮只覆盖最小恢复闭环。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_INPUT_RECOVERY_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_INPUT_RECOVERY_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_INPUT_RECOVERY_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_INPUT_RECOVERY_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [tests/test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- Schema / 接口 / 协议：
  - 未新增对外 schema。
  - 未冻结正式公开 MCP 方法名。
  - 新增的 `draft_submit_workflow_input` 仍为 `draft_*` / `stability=draft_internal`。
  - 未修改 v1 已冻结接口。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/V2_PUBLIC_API_FREEZE_GATES.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PUBLIC_API_FREEZE_GATES.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - 用户补充输入的最小入口已经定义并接入 workflow manager。
  - 输入可写回 `WorkflowContext` 或当前 iteration payload。
  - 补输入成功后会清理 `pending_user_input`、离开 `waiting_for_input` 并自动 resume。
  - event / result / context 在恢复路径上保持正常更新。
  - 若输入仍不完整，会重新回到 `waiting_for_input`。
- 尚未覆盖的要求：
  - 更复杂的 domain-specific input schema 仍未定义。
  - 不支持所有未知 `input_type` 的恢复。
  - 尚未做跨进程 persistence。

### 关键决策
- 决策 1：
  - 恢复入口定义为 workflow 层 `submit_user_input(...)`，并通过 draft/internal `draft_submit_workflow_input` 暴露。
  - 原因：本轮目标是 workflow 自身恢复控制，不是公开接口冻结。
- 决策 2：
  - `workflow_execution_context` 走“同 iteration 恢复”。
  - 原因：这类等待发生在 preflight 阶段，还没有真正执行 leaf task，直接补全后重 dispatch 最简单。
- 决策 3：
  - `timing_closure_candidate_constraints` 走“下一 iteration 恢复”。
  - 原因：该等待发生在一轮 timing 已跑完之后，语义上应生成新的 follow-up action，而不是篡改已完成轮次。
- 决策 4：
  - 不新增 event type，继续复用 `context_updated`、`requires_user_input`、`iteration_started`、`action_proposed`、`execution_dispatched`、`requires_confirmation`。
  - 原因：当前事件集已足够描述恢复闭环。

### 风险与遗留问题
- 风险：
  - 当前 `workflow_execution_context` 的缺失判断仍以最小字段为主，尚未覆盖更细粒度 spec 校验。
  - `timing_closure_candidate_constraints` 的恢复依赖用户提供新的候选约束，不包含自动约束生成。
  - 对未知 `input_type` 当前会直接 `blocked`，而不是智能降级。
- 遗留问题：
  - 尚未支持更丰富的 simulation 运行参数修补。
  - 尚未支持 `ila_debug` 或其他 domain 的专门恢复逻辑。
  - 尚未支持恢复后的持久化 replay。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先扩展 `simulation` 的更细粒度输入恢复，还是先把 `timing_closure` 的用户补输入恢复做成更正式 draft contract。
  - 是否需要为 `draft_submit_workflow_input` 增加更稳定的参数结构约束。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 复核角色
  - MCP 接口实现角色
  - Toolchain/Adapter 配合角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [tests/test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
  - [docs/orchestration/V2_WORKFLOW_INPUT_RECOVERY_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_INPUT_RECOVERY_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不冻结正式公开 MCP 方法名。
  - 不修改 v1 已冻结接口。
  - 不让 adapter 自己处理补输入后的恢复决策。
  - 不把 workflow phase 混进 v1 task stage。
  - 继续保持“最小恢复闭环”范围，不一次扩成复杂表单系统。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_v2_draft_server tests.test_workflow_manager`
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 两条命令均通过。
  - 已验证：
    - simulation 缺执行上下文后补输入可自动恢复并继续执行
    - timing_closure 缺 candidate constraints 后补输入可生成下一轮并继续执行
    - 输入仍不完整时会继续停在 `waiting_for_input`
    - 既有五条真实执行闭环与 timing auto-advance 未被回归破坏

### 自评结论
可直接进入下一角色

### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：`WorkflowManager` 真实 dispatch / ingestion 接线，先打通一条真实可执行闭环。

### 完成情况
- 已完成：
  - 新增内部 `WorkflowExecutionBridge`，为 `WorkflowManager` 提供最小真实 dispatch 能力。
  - 在 `WorkflowManager` 中新增 `dispatch_action_proposal(...)`，实现 preflight、dispatch、adapter 执行、ingestion、iteration finalize。
  - 打通真实闭环：`draft_intent_design_block_design`。
  - adapter 执行结果已真实回灌到 workflow 的 `design_deltas`、`evidence_bundles`、workflow event、workflow result。
  - 保持 GUI visible step 语义不变，通过 session manager 做 best-effort `block_design_opened` 同步。
  - 接上最小 confirmation resume：`draft_confirm_workflow` 对 block design workflow 可继续真实执行。
  - 补充最小测试与回归验证。
- 未完成：
  - `draft_intent_design_ip`、`draft_intent_run_simulation`、`ila_debug`、`timing_closure` 真实 dispatch 仍未接。
  - session acquire / 自动创建 GUI session 未纳入本轮范围，本轮只在已有 `session_id` 时做 visible-step sync。
  - workflow 持久化仍未实现。
  - 正式公开 MCP 方法名仍未冻结。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/orchestration/__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/__init__.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
- Schema / 接口 / 协议：
  - 无新增对外 schema。
  - 保持 draft/internal 边界，未冻结正式公开 MCP 方法名。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/V2_PUBLIC_API_FREEZE_GATES.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PUBLIC_API_FREEZE_GATES.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - dispatch hook 已放到 workflow layer，由 `WorkflowManager.dispatch_action_proposal(...)` 持有。
  - 已选择并打通真实闭环：`draft_intent_design_block_design`。
  - dispatch 后 workflow 可通过 adapter `success` / `failure` 决定 `succeeded` / `failed`。
  - ingestion 后会更新 `design_deltas`、`evidence_bundles`、`delta_refs`、`evidence_refs`、workflow event、workflow result。
  - `requires_user_input` 已接到真实 preflight 缺参分支。
  - `requires_confirmation` 已保留 workflow 语义，并支持 block design 的最小 confirm-resume。
  - GUI visible step 未伪装进 v1 stage，仍由 session manager 承载。
- 尚未覆盖的要求：
  - 其它 v2 能力的真实 dispatch 尚未接。
  - 持久化尚未接。

### 关键决策
- 决策 1：
  - dispatch hook 不放入 v1 `Orchestrator`，而是放在 `WorkflowManager` + `WorkflowExecutionBridge`。
  - 原因：避免修改 v1 已冻结接口，也避免把 workflow phase 伪装成 v1 task stage。
- 决策 2：
  - 本轮优先打通 `draft_intent_design_block_design`。
  - 原因：v2 adapter 已具备 `build_block_design_minimal(...)`，且 GUI session 已支持 `block_design_opened` visible step，风险最低。
- 决策 3：
  - confirmation resume 只对本轮已支持的 block design 路径自动继续执行。
  - 原因：保证最小真实闭环闭合，同时不扩 scope 到全部 v2 能力。

### 风险与遗留问题
- 风险：
  - 当前 toolchain 解析依赖 `request_data.toolchain` 或内部 registry；正式环境仍需统一 toolchain binding 来源。
  - 当前 GUI visible-step sync 依赖已有 `session_id`；若没有 session，本轮不会自动拉起 GUI session。
  - `draft_confirm_workflow` 对未接入 bridge 的 domain 仍是 control-only 行为，语义上存在路径差异。
- 遗留问题：
  - 真实 IP 设计闭环未接。
  - 真实仿真闭环未接。
  - workflow persistence backend 未接。
  - `requires_user_input` 的正式外部 envelope 仍未冻结。
- 需要 PM 或其他角色确认的事项：
  - 下一条优先接入的真实闭环是 `design_ip` 还是 `run_simulation`。
  - toolchain/source-of-truth 是继续允许 request payload 注入，还是统一切到 workspace/session binding。
  - session acquire 是否进入下一轮范围。

### 对下游的直接输入
- 可直接启动的角色：
  - Toolchain/Adapter 角色
  - GUI Session 角色
  - MCP 接口实现角色
  - PM 复核角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [src/fpga_mcp/mcp/v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不冻结正式公开 MCP 方法名。
  - 不修改 v1 已冻结接口。
  - 不修改 adapter 已稳定输出字段名。
  - 不让 adapter 直接生成 `ActionProposal`。
  - 不把 workflow phase 伪装成 v1 task stage。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_v2_draft_server tests.test_workflow_manager`
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 两组测试均通过。
  - block design 自动执行闭环、confirmation resume、waiting_for_input preflight 分支均已覆盖。

### 自评结论
可直接进入下一角色

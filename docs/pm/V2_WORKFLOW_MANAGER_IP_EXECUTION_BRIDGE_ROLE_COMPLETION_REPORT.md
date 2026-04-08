### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：打通 `draft_intent_design_ip` 真实执行闭环。

### 完成情况
- 已完成：
  - 在现有 execution bridge 上最小扩展 `target_domain=ip` 分支，没有新开第二套 dispatch 结构。
  - `draft_intent_design_ip` 已真实打通：draft intent -> `ActionProposal` -> `WorkflowManager.dispatch_action_proposal(...)` -> v2 adapter -> ingestion -> workflow event / result。
  - `WorkflowManager.confirm_workflow(...)` 已支持对 `ip` workflow 的最小 confirm-resume。
  - adapter 结果已回灌 workflow 的 `design_deltas`、`evidence_bundles`、`project_path`、`artifact_refs`。
  - 补充了 draft server 级真实闭环测试与 confirm-resume 测试。
- 未完成：
  - simulation / ila / timing_closure 不在本轮范围内，未接真实执行。
  - IP 闭环没有新增 GUI visible step，本轮不涉及新的 GUI session 路由。
  - workflow persistence 仍未接。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_IP_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_IP_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
- Schema / 接口 / 协议：
  - 无新增对外 schema。
  - 仍保持 `draft_*` / `stability=draft_internal`。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/V2_PUBLIC_API_FREEZE_GATES.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PUBLIC_API_FREEZE_GATES.md)
  - [docs/pm/V2_IP_DESIGN_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_IP_DESIGN_HANDOFF.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - `draft_intent_design_ip` 已真实打通。
  - dispatch hook 复用现有 `WorkflowExecutionBridge`，只做最小扩展。
  - adapter 返回后会更新 workflow context 的 `project_path`、`artifact_refs`，并通过 ingestion 聚合 `delta_refs` / `evidence_refs`。
  - workflow event / result 已更新。
  - confirm 后支持最小 resume。
  - 当前 IP 闭环已真实接入：
    - RTL 生成
    - 加入工程
    - IP packaging
    - 可选综合检查
- 尚未覆盖的要求：
  - IP 专属 GUI visible step 未定义，也未新增。
  - persistence 仍未实现。

### 关键决策
- 决策 1：
  - 继续复用 `WorkflowExecutionBridge`，在同一 dispatch 入口中扩 `ip` 分支。
  - 原因：保持 dispatch / ingestion 结构统一，避免产生第二套 workflow execution 路由。
- 决策 2：
  - `draft_intent_design_ip` 的最小执行输入定为：
    - `project_path`
    - executable `toolchain`
    - `request_data.spec.ip_name`
    - `request_data.spec.module_name`
    - `request_data.spec.description`
  - 原因：这组输入足以构造 `CustomIpDesignSpec` 并完成真实最小闭环，其余字段留作可选增强。
- 决策 3：
  - IP 路径本轮不引入新的 GUI visible step。
  - 原因：当前 GUI session V2 已明确承载 Block Design / Simulation / ILA，可先不扩 GUI scope。

### 风险与遗留问题
- 风险：
  - `CustomIpDesignSpec` 的自由度较高，若输入 body/ports 不一致，真实执行结果取决于 adapter 的当前容错能力。
  - 当 `validate_with_synthesis=True` 时，workflow 成功/失败会直接受综合检查影响。
  - 当前 IP 结果中的 IP 标识主要通过 `artifact_refs` 和 `outputs.data.custom_ip` 暴露，还没有单独的 workflow context 顶层字段。
- 遗留问题：
  - simulation / ila / timing_closure 仍未接入真实 dispatch。
  - `requires_user_input` 的正式外部 envelope 仍未冻结。
  - workflow persistence 仍未接。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否继续优先接 `draft_intent_run_simulation`。
  - 是否需要为 IP 路径定义新的 GUI visible step。
  - 是否要把 `custom_ip` 标识提升为 workflow context 顶层字段。

### 对下游的直接输入
- 可直接启动的角色：
  - Toolchain/Adapter 角色
  - MCP 接口实现角色
  - PM 复核角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不冻结正式公开 MCP 方法名。
  - 不修改 v1 已冻结接口。
  - 不修改 adapter 已稳定输出字段名。
  - 不让 adapter 直接生成 `ActionProposal`。
  - 不扩 scope 到 simulation / ila / timing_closure。
  - 不把 workflow phase 混进 v1 task stage。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_v2_draft_server`
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 两组测试均通过。
  - `draft_intent_design_ip` 自动执行闭环、confirm-resume、workflow 回灌均已覆盖。

### 自评结论
可直接进入下一角色

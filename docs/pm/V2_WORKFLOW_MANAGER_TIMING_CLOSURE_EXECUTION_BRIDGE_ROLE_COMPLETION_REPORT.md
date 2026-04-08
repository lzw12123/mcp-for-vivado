### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：打通 `draft_intent_execute_timing_closure` 真实执行闭环。

### 完成情况
- 已完成：
  - 在现有 execution bridge 上最小扩展 `target_domain=timing_closure` 分支，没有引入第二套 dispatch 结构。
  - `draft_intent_execute_timing_closure` 已真实打通：draft intent -> `ActionProposal` -> `WorkflowManager.dispatch_action_proposal(...)` -> v2 adapter -> ingestion -> workflow event / result。
  - 新增 adapter 侧 `execute_timing_closure_minimal(...)`，完成最小 timing closure 真闭环。
  - `WorkflowManager.confirm_workflow(...)` 已支持对 `timing_closure` workflow 的最小 confirm-resume。
  - adapter 结果已回灌 workflow 的 `design_deltas`、`evidence_bundles`、`artifact_refs`、`project_path`，并保留 timing 结构化结果摘要。
  - 补充 adapter 层测试、draft server 端到端测试、confirm-resume 测试。
- 未完成：
  - `ila_debug` 不在本轮范围内，未接真实 dispatch。
  - 本轮没有冻结正式公开 MCP 方法名，仍保持 `draft_*` / `stability=draft_internal`。
  - workflow persistence 仍未实现。
  - timing closure 更深层能力如自动约束推理、多轮策略优化、结构性 pipeline 修改均未纳入本轮。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_TIMING_CLOSURE_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_TIMING_CLOSURE_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/toolchain/v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [src/fpga_mcp/toolchain/v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [src/fpga_mcp/toolchain/__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
- Schema / 接口 / 协议：
  - 未新增对外 schema。
  - 保持 draft/internal 边界，未冻结正式公开 MCP 方法名。
  - 未修改 v1 已冻结接口，也未修改 adapter 已稳定输出字段名。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PHASE2_EXECUTION_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_EXECUTION_PLAN.md)
  - [docs/pm/V2_PUBLIC_API_FREEZE_GATES.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PUBLIC_API_FREEZE_GATES.md)
  - [docs/pm/V2_TIMING_CLOSURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_TIMING_CLOSURE_HANDOFF.md)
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
  - `draft_intent_execute_timing_closure` 已真实打通。
  - dispatch hook 继续复用现有 `WorkflowExecutionBridge`，只做最小扩展。
  - adapter 返回后已回灌 workflow 的 `design_deltas`、`evidence_bundles`、`artifact_refs`、`project_path`。
  - `design_deltas` 会在生成并应用约束 patch 时进入 delta refs。
  - workflow event / result 已更新。
  - confirm 后支持最小 resume。
  - 当前 timing closure 闭环已真实接入：
    - baseline timing 分析
    - 最小约束 patch 生成
    - patch 加入工程
    - implementation 重跑
    - before/after 指标比较 JSON
- 尚未覆盖的要求：
  - 自动约束建议推理还未由 adapter 内生完成，本轮需要调用方提供 `candidate_constraints`。
  - 高风险约束类型的细粒度分类确认策略尚未独立展开。
  - 结构性设计调整建议和多轮自动收敛不在本轮。

### 关键决策
- 决策 1：
  - timing dispatch 继续复用现有 `WorkflowExecutionBridge`。
  - 原因：保持 block design / IP / simulation / timing 四条闭环共享同一套 preflight、dispatch、ingestion 骨架。
- 决策 2：
  - `draft_intent_execute_timing_closure` 的最小可执行输入定义为：
    - `project_path`
    - executable `toolchain`
    - `request_data.spec.goal`
    - `request_data.spec.constraint_strategy`
    - `request_data.spec.candidate_constraints`
  - 原因：当前最小真闭环必须包含至少一条候选约束，才能落到“生成 patch -> 应用 -> 重跑 -> 比较”的可执行路径。
- 决策 3：
  - timing 结果优先回灌到 `outputs.reports`、`outputs.artifacts` 和 `outputs.data.timing_closure`，不新增 workflow context 顶层专用 timing 字段。
  - 原因：最大化复用现有 ingestion 路径，避免本轮扩展持久协议面。
- 决策 4：
  - workflow event 类型继续复用现有事件，不新增 timing 专属事件。
  - 原因：`execution_dispatched`、`evidence_ingested`、`context_updated`、`workflow_completed` / `workflow_failed` 已足够表达本轮闭环。

### 风险与遗留问题
- 风险：
  - 当前 `execute_timing_closure_minimal(...)` 依赖调用方提供 `candidate_constraints`，还不是完全自动约束生成。
  - 若 patch 方向错误，rerun 后可能无改善；当前会在 evidence bundle 中标记 `inconclusive` 并保留 before/after 比较，而不会自动进入第二轮收敛。
  - 当前 timing closure 主要针对约束层最小调整，不覆盖结构性 timing 瓶颈。
- 遗留问题：
  - `ila_debug` 真实闭环尚未接入。
  - timing 结果结构还没有独立冻结外部 schema。
  - workflow persistence 尚未接入。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先做“自动约束建议生成”，还是直接推进 `ila_debug`。
  - 是否需要把 timing 关键指标提升为 workflow context 顶层字段。
  - 是否需要对 `set_false_path` / `set_multicycle_path` / `set_clock_groups` 做更细粒度确认门槛。

### 对下游的直接输入
- 可直接启动的角色：
  - Toolchain/Adapter 实现角色
  - MCP 接口实现角色
  - PM 复核角色
- 建议下游先读取的文件：
  - [src/fpga_mcp/toolchain/v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [src/fpga_mcp/orchestration/workflow_execution_bridge.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_execution_bridge.py)
  - [src/fpga_mcp/orchestration/workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [tests/test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
  - [tests/test_v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - 不冻结正式公开 MCP 方法名。
  - 不修改 v1 已冻结接口。
  - 不修改 adapter 已稳定输出字段名。
  - 不让 adapter 直接生成 `ActionProposal`。
  - 不把 workflow phase 混进 v1 task stage。
  - 不扩 scope 到 `ila_debug`，除非 PM 重新授权。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 通过后可验证：
    - `draft_intent_execute_timing_closure` 自动执行闭环已接通。
    - adapter timing 最小闭环会输出 before/after reports、constraint patch、comparison JSON 与 `evidence_bundles`。
    - workflow ingestion 会回灌 delta refs、evidence refs、artifact refs 和 task result。
    - `draft_confirm_workflow` 对 timing closure 路径支持最小 resume。

### 自评结论
可直接进入下一角色

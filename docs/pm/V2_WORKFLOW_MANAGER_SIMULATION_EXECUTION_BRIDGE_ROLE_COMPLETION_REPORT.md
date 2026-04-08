### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：打通 `draft_intent_run_simulation` 真实执行闭环。

### 完成情况
- 已完成：
  - 在现有 execution bridge 上最小扩展 `target_domain=simulation` 分支，没有新开第二套 dispatch 结构。
  - `draft_intent_run_simulation` 已真实打通：draft intent -> `ActionProposal` -> `WorkflowManager.dispatch_action_proposal(...)` -> v2 adapter -> ingestion -> workflow event / result。
  - 新增 adapter 侧 `run_simulation_minimal(...)`，完成最小仿真执行闭环。
  - `WorkflowManager.confirm_workflow(...)` 已支持对 `simulation` workflow 的最小 confirm-resume。
  - adapter 结果已回灌 workflow 的 `evidence_bundles`、`artifact_refs`、`project_path`，并保留仿真结构化结果摘要。
  - GUI 侧继续沿用 `simulation_result_opened`，由 execution bridge 做 best-effort session 同步。
  - 补充 adapter 层测试、draft server 端到端测试、confirm-resume 测试。
- 未完成：
  - `timing_closure` / `ila_debug` 不在本轮范围内，未接真实 dispatch。
  - 本轮没有冻结正式公开 MCP 方法名，仍保持 `draft_*` / `stability=draft_internal`。
  - workflow persistence 仍未实现。
  - 仿真更深层能力如结果解析增强、波形内容分析、自动 testbench 生成、GUI 自动 acquire session 均未纳入本轮。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_SIMULATION_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_SIMULATION_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md)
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
  - [docs/pm/V2_SIMULATION_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_SIMULATION_HANDOFF.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - `draft_intent_run_simulation` 已真实打通。
  - dispatch hook 继续复用现有 `WorkflowExecutionBridge`，只做最小扩展。
  - adapter 返回后已回灌 workflow 的 `evidence_bundles`、`artifact_refs`、`project_path`，并在 task result 中保留仿真结构化摘要。
  - `design_deltas` 在仿真无设计修改时保持空列表，不伪造 design delta。
  - workflow event / result 已更新。
  - GUI 侧继续沿用 `simulation_result_opened`。
  - confirm 后支持最小 resume。
- 尚未覆盖的要求：
  - 更细粒度的波形解析、assert 失败定位、coverage/scoreboard 结果不在本轮。
  - 自动 testbench 生成不在本轮。
  - GUI session 自动获取/创建不在本轮。

### 关键决策
- 决策 1：
  - simulation dispatch 继续复用现有 `WorkflowExecutionBridge`。
  - 原因：保持 block design / IP / simulation 三条闭环共享同一套 preflight、dispatch、visible-step sync、ingestion 结构，避免拆出第二套 workflow 执行入口。
- 决策 2：
  - `draft_intent_run_simulation` 的最小输入定义为：
    - `project_path`
    - executable `toolchain`
    - `request_data.spec.simulation_top`
    - `request_data.spec.testbench_path_or_name`
  - 原因：这组输入足以形成 `SimulationMinimalSpec` 并完成最小真实仿真闭环。
- 决策 3：
  - 仿真结果优先回灌到 `artifact_refs` 和 `outputs.data.simulation`，不新增 workflow context 顶层专用 simulation 字段。
  - 原因：保持当前 workflow context 最小化，避免在本轮引入新的持久协议面。
- 决策 4：
  - workflow event 类型继续复用现有事件，不新增 simulation 专属事件。
  - 原因：当前 `execution_dispatched`、`evidence_ingested`、`context_updated`、`workflow_completed` / `workflow_failed` 已足以表达这条闭环。

### 风险与遗留问题
- 风险：
  - 当前 `run_simulation_minimal(...)` 走的是最小闭环，结果摘要主要来自结构化产物路径和执行状态，尚未做深入语义解析。
  - 当 `testbench_path_or_name` 只给模块名而非文件路径时，依赖工程中已有仿真文件集配置；若工程缺失对应 testbench，执行会失败。
  - GUI 可视同步仍是 best-effort；缺失 `session_id` 时不会自动拉起 GUI session。
- 遗留问题：
  - `ila_debug` / `timing_closure` 的真实闭环尚未接入。
  - 仿真结果结构还没有独立冻结外部 schema。
  - workflow persistence 尚未接入。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先做仿真结果深解析，还是先推进 `timing_closure`。
  - 是否需要把 simulation 结构化摘要提升为 workflow context 顶层字段。
  - 是否需要把 GUI session 自动 acquire 纳入下一轮。

### 对下游的直接输入
- 可直接启动的角色：
  - Toolchain/Adapter 实现角色
  - GUI Session 实现角色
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
  - 不扩 scope 到 `timing_closure` / `ila_debug`，除非 PM 重新授权。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 通过后可验证：
    - `draft_intent_run_simulation` 自动执行闭环已接通。
    - adapter 仿真最小闭环会输出 summary/log/waveform 路径与 `evidence_bundles`。
    - workflow ingestion 会回灌 artifact refs、evidence refs 和 task result。
    - `draft_confirm_workflow` 对 simulation 路径支持最小 resume。

### 自评结论
可直接进入下一角色

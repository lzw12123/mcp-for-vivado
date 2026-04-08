### 角色
Workflow Manager 实现角色

### 本次任务
v2 下一轮任务：打通 `draft_intent_execute_ila_debug` 真实执行闭环。

### 完成情况
- 已完成：
  - 在现有 execution bridge 上最小扩展 `target_domain=ila_debug` 分支，没有引入第二套 dispatch 结构。
  - `draft_intent_execute_ila_debug` 已真实打通：draft intent -> `ActionProposal` -> `WorkflowManager.dispatch_action_proposal(...)` -> v2 adapter -> ingestion -> workflow event / result。
  - 新增 adapter 侧 `execute_ila_debug_minimal(...)`，复用已有 Native ILA build/program 闭环并补充 ILA metadata 与 capture-readiness 摘要产物。
  - `WorkflowManager.confirm_workflow(...)` 已支持对 `ila_debug` workflow 的最小 confirm-resume。
  - adapter 结果已回灌 workflow 的 `design_deltas`、`evidence_bundles`、`artifact_refs`、`project_path`，并保留 ILA 结构化结果摘要。
  - GUI 侧 best-effort 同步已覆盖：
    - `ila_config_opened`
    - `ila_capture_opened`
  - 补充 adapter 层测试、draft server 端到端测试、confirm-resume 测试。
- 未完成：
  - 更深的 adapter 级 trigger 规划、真实采样上传解析、自动诊断决策不在本轮范围内。
  - 本轮没有冻结正式公开 MCP 方法名，仍保持 `draft_*` / `stability=draft_internal`。
  - workflow persistence 仍未实现。

### 交付物
- 文档：
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/pm/V2_WORKFLOW_MANAGER_ILA_DEBUG_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_ILA_DEBUG_EXECUTION_BRIDGE_ROLE_COMPLETION_REPORT.md)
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
  - [docs/pm/V2_ILA_DEBUG_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_DEBUG_HANDOFF.md)
  - [docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
  - [docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORCHESTRATION_SPEC.md)
  - [docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md)
  - [docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md)
  - [docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [docs/toolchain/V2_ILA_BITSTREAM_CLOSURE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ILA_BITSTREAM_CLOSURE.md)
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/mcp/V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - `draft_intent_execute_ila_debug` 已真实打通。
  - dispatch hook 继续复用现有 `WorkflowExecutionBridge`，只做最小扩展。
  - adapter 返回后已回灌 workflow 的 `design_deltas`、`evidence_bundles`、`artifact_refs`、`project_path`。
  - workflow event / result 已更新。
  - confirm 后支持最小 resume。
  - GUI 侧 best-effort 同步 `ila_config_opened` / `ila_capture_opened` 已接入 workflow。
  - 当前 ILA 闭环已真实接入：
    - hardware target 选择
    - bitstream download 后 `hw_ila` 可见性探测
    - ILA config GUI 上下文
    - ILA capture GUI 上下文
    - metadata / capture-readiness 摘要产物
- 尚未覆盖的要求：
  - adapter 尚未直接管理真实 trigger/capture/upload 生命周期。
  - capture 数据内容解析和自动诊断建议不在本轮。
  - 若要走纯硬件调试而不改设计，本轮最小闭环还未单独拆出该分支；当前复用的是 Native ILA build/program closure，因此 `design_deltas` 非空。

### 关键决策
- 决策 1：
  - ILA dispatch 继续复用现有 `WorkflowExecutionBridge`。
  - 原因：保持五条闭环共享同一套 preflight、dispatch、GUI sync、ingestion 结构。
- 决策 2：
  - `draft_intent_execute_ila_debug` 的最小可执行输入定义为：
    - `project_path`
    - executable `toolchain`
    - `request_data.spec.hw_server_url`
  - 原因：当前最小真闭环依赖已有 Native ILA demo/default spec，可把其余 ILA spec 字段留作可选覆盖。
- 决策 3：
  - 当前 ILA 真闭环停在“program + discover hw_ila + capture-ready summary + GUI context open”，不扩展到 adapter 级真实采样解析。
  - 原因：符合本轮“不扩 scope 到更深自动硬件诊断决策”的边界。
- 决策 4：
  - workflow 继续复用现有事件类型，不新增 ILA 专属 event。
  - 原因：`execution_dispatched`、`evidence_ingested`、`context_updated`、`workflow_completed` / `workflow_failed` 足以表达这轮闭环。

### 风险与遗留问题
- 风险：
  - 当前 adapter 产出的 capture 摘要是“capture-ready”状态，而不是真实 sample 数据解析。
  - 当前最小闭环复用的是 Native ILA demo build/program 路径，因此对已有用户设计的无侵入硬件调试还未单独建模。
  - GUI visible-step 仍是 best-effort；无 session 或硬件上下文异常时可能退化。
- 遗留问题：
  - 真实 trigger 配置、capture 上传结果结构化解析未接入。
  - 更深的自动硬件诊断决策未接入。
  - workflow persistence 尚未接入。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先做真实 capture/upload 解析，还是先转入 API 冻结评估。
  - 是否需要拆出“纯硬件调试，不改设计”的第二条 ILA 子路径。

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
  - 不扩 scope 到更深自动硬件诊断决策，除非 PM 重新授权。
  - 不把 workflow phase 混进 v1 task stage。

### 验证命令和结果
- 命令：
  - `python -m unittest tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
- 结果：
  - 通过后可验证：
    - `draft_intent_execute_ila_debug` 自动执行闭环已接通。
    - adapter ILA 最小闭环会输出 metadata / capture-summary 产物，并保留硬件可见性结果。
    - workflow ingestion 会回灌 delta refs、evidence refs、artifact refs 和 task result。
    - `draft_confirm_workflow` 对 ILA 路径支持最小 resume。
    - GUI 侧 best-effort 同步 `ila_config_opened` / `ila_capture_opened`。

### 自评结论
可直接进入下一角色

### 角色
workflow manager 实现角色

### 本次任务
实现 `run_simulation -> execute_ila_debug` 跨 domain 自动闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增第六条白名单边 `simulation -> ila`
  - 基于 simulation evidence + WorkflowContext + DomainTransitionPolicy 生成跨 domain `ActionProposal`
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - 让 `simulation -> timing` 在命中“需要硬件佐证”证据时让位给 `simulation -> ila`
  - 补 simulation evidence 的最小硬件佐证分类
  - 补 manager / draft server / adapter 回归测试
- 未完成：
  - 从真实 simulation trace 自动生成 probe list / ILA spec
  - 自动生成或改写更复杂的 debug 资产
  - `simulation -> ila` 后继续串联更多 cross-domain 链

### 交付物
- 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_SIM_TO_ILA_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py`
- Schema / 接口 / 图：
  - 复用既有 `DomainTransitionPolicyGraph` 结构，没有新增 public 方法

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_KICKOFF.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md`
- 对应的交接文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_SIMULATION_MINIMAL.md`
- 已覆盖的要求：
  - `run_simulation -> execute_ila_debug` 已真实接入 workflow
  - adapter 不决定下一跳，下一轮 proposal 由 workflow 生成
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - 事件流复用 `transition_evaluated` / `transition_selected` / `transition_rejected`
  - 不新增 public 方法，不修改 v1 已冻结接口
- 尚未覆盖的要求：
  - 更深层的 simulation trace 到 probe 自动推理
  - 自动生成新的 debug asset 或复杂 ILA capture 策略

### 关键决策
- 决策 1：
  - 继续复用统一 `DomainTransitionPolicyGraph`，新增 `simulation_to_ila_debug` 边，不在 adapter 或 execution bridge 里私下决定跨 domain。
- 决策 2：
  - 将该边实现为默认高副作用路径：只有在“硬件可自治 + target 已锁定 + 复用现有 ILA setup/capture + 低风险 translation mode”全部满足时才 `auto_execute`，否则优先转确认或补输入。

### 风险与遗留问题
- 风险：
  - 当前 `simulation -> ila` 的自动执行仍依赖 workflow 配置提供明确 candidate；如果 candidate 质量差，workflow 只能停在确认或补输入，不能自行构造更强 spec。
- 遗留问题：
  - 还没有从真实 simulation 输出自动生成 probe mapping。
  - 还没有把更复杂的硬件副作用治理纳入共享设备协调模型。
- 需要 PM 或其他角色确认的事项：
  - 后续是否允许 workflow 生成新的 debug 资产模板；如果允许，需要单独冻结写入边界和用户资产保护策略。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 复核角色
  - orchestration / workflow integration 验证角色
- 建议下游先读取的文件：
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - 不能让 adapter 直接生成跨 domain proposal
  - 不能新增 public 方法名
  - 不能把 workflow phase 混进 v1 task stage
  - 不能把“写新 debug 资产”默认为 auto path

### 自评结论
可直接进入下一角色

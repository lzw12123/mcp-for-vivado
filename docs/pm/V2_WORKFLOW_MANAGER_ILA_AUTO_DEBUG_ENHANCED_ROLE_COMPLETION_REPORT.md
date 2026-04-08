### 角色
workflow manager 实现角色

### 本次任务
增强 `draft_intent_execute_ila_debug` 的自动化闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 ILA 自动化决策逻辑
  - 支持 ILA 结果驱动的继续 / 确认 / 输入 / 阻断 / 成功分流
  - 支持 ILA 重试候选 `retry_spec_library`
  - 支持候选级风险元数据驱动的确认分流
  - 支持无可见 `hw_ila` 时请求用户补充 ILA spec
  - 补充 manager 单测和 draft server 端到端回归
  - 补充设计说明文档和本轮统一汇报
- 未完成：
  - 未实现真实 trigger/capture/upload 数据解析
  - 未实现基于采样内容的自动硬件诊断
  - 未扩展到多目标 ILA 自动化策略

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ILA_AUTO_DEBUG_ENHANCED.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_ILA_AUTO_DEBUG_ENHANCED_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_toolchain_v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
- Schema / 接口 / 协议：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_EXECUTION_PLAN.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_ILA_DEBUG_HANDOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\session\VIVADO_GUI_SESSION_V2.md`
- 已覆盖的要求：
  - 明确 ILA workflow 的最小自动化决策规则
  - 实现继续 / 确认 / 输入 / 阻断 / 成功分流
  - 新增低风险硬件重试自动继续场景
  - 保持 adapter 只做单轮执行，下一轮 proposal 继续由 workflow 层生成
  - 保持 event / result / context 正常更新
  - 补充测试和文档
- 尚未覆盖的要求：
  - 未实现复杂硬件诊断 AI
  - 未实现真实 capture upload 内容分析

### 关键决策
- 决策 1：
  - ILA 自动化继续放在 `WorkflowManager` 的 post-execution decision 口，不扩 `WorkflowExecutionBridge` 的控制职责。
- 决策 2：
  - 本轮只支持 `capture_ready` 目标，避免在 adapter 尚未支持真实 capture upload 解析时伪造更深闭环。
- 决策 3：
  - 通过 `retry_spec_library` 让 workflow 生成下一轮 ILA proposal，允许按 `hw_target_substring` 或其他 spec 覆盖项逐轮重试。

### 风险与遗留问题
- 风险：
  - 当前自动化判断高度依赖 `selected_hw_ila`、`hw_ila_count` 和 `capture_summary.status`，如果硬件探测输出不稳定，会直接影响 workflow 分流。
  - 候选风险仍是静态元数据，不是根据真实硬件状态动态推理。
- 遗留问题：
  - 还不支持真正的 trigger 配置、capture 触发和 upload 内容分析。
  - 还不支持从 ILA 结果自动转到 timing/simulation 的跨 domain 闭环。
- 需要 PM 或其他角色确认的事项：
  - phase-2 下一轮是否继续扩展 ILA capture/upload 深度，还是优先推进跨进程恢复执行。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - workflow manager 后续增强角色
  - 测试 / 验证角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ILA_AUTO_DEBUG_ENHANCED.md`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - 不让 adapter 生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不把 workflow phase 混进 v1 task stage
  - 不借本轮增强去扩 public 方法面

### 自评结论
可直接进入下一角色

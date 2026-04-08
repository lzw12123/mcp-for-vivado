### 角色
workflow manager 实现角色

### 本次任务
增强 `draft_intent_execute_timing_closure` 的自动推进闭环。

### 完成情况
- 已完成：
  - 增强 `WorkflowManager` 的 timing_closure 自动推进分流规则
  - 支持 `candidate_constraints_library` 使用字符串或带元数据的对象
  - 支持候选约束逐轮尝试时的候选级风险决策
  - 支持“无改善自动停止”规则
  - 补充 manager 单测和 draft server 端到端回归
  - 补充设计说明文档和本轮统一汇报
- 未完成：
  - 未实现 AI 自动生成新的 timing candidate
  - 未实现结构性 RTL 修改型 timing closure
  - 未扩展到 simulation / ila_debug 的同等级自动推进增强

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_TIMING_AUTO_ADVANCE_ENHANCED_ROLE_COMPLETION_REPORT.md`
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
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md`
- 已覆盖的要求：
  - 增强 timing_closure 的下一轮 proposal 生成规则
  - 明确并实现继续 / 确认 / 输入 / 阻断 / 成功分流
  - 增加“无改善时自动停止”场景
  - 保持 adapter 单轮执行，`ActionProposal` 继续由 workflow 层生成
  - 补充测试和文档
- 尚未覆盖的要求：
  - 无新的 public 方法冻结
  - 未实现更复杂的 AI 策略生成

### 关键决策
- 决策 1：
  - 不扩 execution bridge 的控制职责，所有自动推进分流仍放在 `WorkflowManager`。
- 决策 2：
  - `candidate_constraints_library` 扩成“字符串或对象”两种格式，对象可携带 `risk_level` 和 `summary`，用来稳定控制下一轮 proposal。
- 决策 3：
  - 默认启用 `stop_on_no_improvement`，当 `comparison.improved == false` 时直接阻断，避免无意义地继续自动尝试。

### 风险与遗留问题
- 风险：
  - 当前“无改善”仍依赖 adapter 输出的 `comparison.improved`，如果上游比较逻辑过粗，会影响自动停止的准确性。
  - 候选风险等级仍是静态元数据，不是基于真实时序结构做动态评估。
- 遗留问题：
  - 还不支持自动合成新的候选约束。
  - 还不支持把“改善不足但仍可继续”细化成更复杂的阈值策略，例如最小 WNS 增益阈值。
- 需要 PM 或其他角色确认的事项：
  - phase-2 下一轮是否继续增强 timing candidate 生成策略，还是转向持久化后的自动恢复执行。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - workflow manager 后续增强角色
  - 测试 / 验证角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - 不让 adapter 生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不把 workflow phase 混进 v1 task stage
  - 不借本轮增强去扩 public 方法面

### 自评结论
可直接进入下一角色

### 角色
workflow manager 实现角色

### 本次任务
实现 v2 phase-2 第一条跨 domain 自动闭环：`run_simulation -> execute_timing_closure`

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中引入最小 `DomainTransitionPolicyGraph`
  - 打通 `run_simulation -> execute_timing_closure` 的真实跨 domain proposal 生成
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked` 四类分流
  - simulation evidence 已可通过最小分类触发 timing_closure
  - workflow event / result 已记录跨 domain 选择
  - 补充端到端与单元测试并完成回归验证
- 未完成：
  - 其他跨 domain 路径
  - 更复杂的 AI 级证据推理与约束候选生成
  - `requires_user_input` 后针对本跨 domain 场景的专门恢复逻辑

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_SIM_TO_TIMING_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\v2_models.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_toolchain_v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\schemas\orchestration\workflow-event.schema.json`
- Schema / 接口 / 图：
  - 扩展 internal workflow event schema，新增 `transition_evaluated` / `transition_selected` / `transition_rejected`
  - 引入 internal `DomainTransitionPolicyGraph` 最小实现，仅开放 `simulation -> timing`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ORCHESTRATION_SPEC.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_AUTO_ADVANCE_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_MANAGER_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_EXECUTION_BRIDGE_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\schemas\orchestration\domain-transition-policy.schema.json`
- 已覆盖的要求：
  - 所有跨 domain 下一跳先命中统一 policy graph
  - adapter 不决定跨 domain 下一步
  - `run_simulation -> execute_timing_closure` 已真实进入现有 dispatch / execution bridge / ingestion 主路径
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - workflow 基于 `EvidenceBundle`、`WorkflowContext`、`DomainTransitionPolicy` 生成下一轮 proposal
  - 事件流和 workflow result 已记录跨 domain 选择
- 尚未覆盖的要求：
  - 其他跨 domain 路径
  - 更复杂的 risk adjudication 与多跳链式闭环

### 关键决策
- 决策 1：
  - policy graph 先内嵌在 `WorkflowManager`，只落一条白名单边 `simulation -> timing`
- 决策 2：
  - simulation evidence 分类先通过 adapter 的 `EvidenceBundle.findings` 最小补齐，不新增稳定字段名

### 风险与遗留问题
- 风险：
  - 当前 simulation 证据分类仍是规则驱动，依赖 `assertion_focus` 等最小输入提示，不是更深层的日志/波形推理
- 遗留问题：
  - `requires_user_input` 后，本跨 domain 场景尚未补专门的恢复路径
  - `simulation -> timing` 仍要求显式提供 candidate constraints，因为当前 timing adapter 最小闭环必须有候选约束
- 需要 PM 或其他角色确认的事项：
  - 后续是否允许 workflow 基于 simulation 证据自动生成低风险 timing candidate，而不再强制用户提供

### 对下游的直接输入
- 可直接启动的角色：
  - workflow manager 后续增强角色
  - orchestration / PM review 角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_adapter.py`
- 下游实现时必须遵守的约束：
  - 不让 adapter 直接生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 新跨 domain 路径必须继续先经过统一 policy graph

### 验证命令和结果
- `python -m unittest tests.test_workflow_manager tests.test_v2_draft_server tests.test_toolchain_v2_adapter`
  - 结果：`Ran 61 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 72 tests ... OK`
- `python -m py_compile src/fpga_mcp/orchestration/workflow_manager.py src/fpga_mcp/orchestration/v2_models.py src/fpga_mcp/toolchain/v2_adapter.py tests/test_v2_draft_server.py tests/test_workflow_manager.py tests/test_toolchain_v2_adapter.py`
  - 结果：通过

### 自评结论
可直接进入下一角色

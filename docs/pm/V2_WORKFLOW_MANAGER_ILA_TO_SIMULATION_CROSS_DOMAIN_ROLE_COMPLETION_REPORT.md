### 角色
workflow manager 实现角色

### 本次任务
实现 `execute_ila_debug -> run_simulation` 跨 domain 自动闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `ila -> simulation` cross-domain transition 评估与分流。
  - 复用现有 dispatch / execution bridge / ingestion 主路径，真实打通 `execute_ila_debug -> run_simulation`。
  - 为 ILA adapter 增加最小 replayable/hardware-only evidence 分类，支撑 workflow 基于 ILA finding 做 policy 判断。
  - 增加 simulation replay candidate 选择、capture-to-simulation 映射检查和 proposal 生成逻辑。
  - 补充 adapter / manager / draft-server 回归测试。
  - 补充本轮设计说明文档。
- 未完成：
  - 未实现从真实 capture 内容自动生成 stimulus/assertion 文件。
  - 未实现 `execute_ila_debug -> run_simulation` 之后继续自动跳转到其他 domain。
  - 未新增任何 public MCP 方法或 public schema。

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_SIMULATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_ILA_TO_SIMULATION_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_toolchain_v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 协议：
  - 无新增 public schema / public 方法。
  - 复用既有 `DomainTransitionPolicyGraph`、`transition_*` internal events，以及现有 `draft_intent_run_simulation` 执行链。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ILA_AUTO_DEBUG_ENHANCED.md`
- 已覆盖的要求：
  - 只打通一条新路径：`execute_ila_debug -> run_simulation`
  - 下一跳由 workflow/orchestration 基于 evidence + policy 决定
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - proposal 继续走现有 dispatch / execution bridge / ingestion 主路径
  - 事件流记录 `transition_evaluated` / `transition_selected` / `transition_rejected`
  - 明确了 capture 到 simulation 的最小映射要求
- 尚未覆盖的要求：
  - 未接入自动生成新的 testbench / stimulus / assertion 文件
  - 未接入更深层的 capture 内容语义解析

### 关键决策
- 决策 1：
  - 复用现有 cross-domain skeleton，把 `ila -> simulation` 建模为 simulation replay candidate 选择问题，而不是新增第二套执行 bridge。
- 决策 2：
  - 只在 adapter 内新增最小 ILA evidence finding 分类：`reproducible_behavior_trace` 和 `hardware_only_symptom`，不扩 public 方法面。

### 风险与遗留问题
- 风险：
  - 当前 replayability 仍依赖最小 internal hint 和 workflow 提供的 simulation candidate，尚未从真实 capture 自动抽取。
  - `capture_signal_map` 目前只是轻量字符串约定，还不是正式 internal schema。
- 遗留问题：
  - 还没有把 replay candidate 和 expected behavior 收敛为更强类型的内部模型。
  - 还没有实现写新 stimulus/testbench 文件后的更深确认/恢复链路。
- 需要 PM 或其他角色确认的事项：
  - 后续是否要把 `capture_signal_map` / `expected_behavior_summary` 升格为更正式的 workflow context/internal schema 字段。

### 对下游的直接输入
- 可直接启动的角色：
  - QA / 联调角色
  - 系统架构串联角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_SIMULATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍只执行单轮，不得自己生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不新增 public 方法名
  - workflow phase 不得混入 v1 task stage

### 验证命令和结果
- `python -m py_compile src/fpga_mcp/orchestration/workflow_manager.py src/fpga_mcp/toolchain/v2_adapter.py tests/test_toolchain_v2_adapter.py tests/test_workflow_manager.py tests/test_v2_draft_server.py`
  - 结果：通过
- `python -m unittest tests.test_toolchain_v2_adapter tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 92 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 103 tests ... OK`

### 自评结论
可直接进入下一角色

### 角色
workflow manager 实现角色

### 本次任务
实现 `design_ip -> run_simulation` 的 post-design reentry 主路径，并把 follow-up 固定为 `post_design_functional_revalidation`。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `design_ip -> simulation` 的 post-design reentry 评估
  - 通过 `DesignDelta + WorkflowContext + DomainTransitionPolicy + coverage_requirements` 生成下一轮 simulation proposal
  - 打通 `design_ip -> run_simulation` 的真实 dispatch / execution / ingestion 主路径
  - follow-up proposal 固定为 `post_design_functional_revalidation`
  - 复用现有 simulation dispatch，不改 adapter 单轮职责
  - 补充 manager 级四类分流测试：`auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - 补充 draft server 端到端回归测试
- 未完成：
  - `design_block_design -> run_simulation` 尚未进入默认 graph
  - post-design simulation reentry 的 restart-time 自动重派发尚未实现
  - 还没有把 coverage inventory 提升为独立 schema 字段

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_DESIGN_IP_TO_SIMULATION_REVALIDATION_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 协议：
  - 无新增 public 方法
  - 无 v1 接口改动
  - 复用既有 `DomainTransitionPolicyGraph`，并新增内部 policy edge：`design_ip_to_simulation`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
- 已覆盖的要求：
  - 只打通一条新路径：`design_ip -> run_simulation`
  - 下一跳完全由 workflow/orchestration 基于 design delta + context + coverage + policy 决定
  - follow-up proposal 明确为 `post_design_functional_revalidation`
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - coverage requirement 已落到 proposal / result / context-derived resolution
- 尚未覆盖的要求：
  - `design_block_design -> run_simulation` 仍未纳入默认 graph
  - 还未把 coverage requirement 持久化为独立 schema 字段

### 关键决策
- 决策 1：
  - post-design simulation reentry 只允许 reuse-only functional revalidation，默认只复用现有 testbench / oracle / stimulus mapping，不允许自动生成或覆盖用户测试资产。
- 决策 2：
  - workflow 继续保持 `design_ip -> timing` 优先级高于 `design_ip -> simulation`；如果两个 edge 同时启用，先评估 timing revalidation，再评估 simulation revalidation。

### 风险与遗留问题
- 风险：
  - 当前 coverage proof 仍主要来自 `design_intent` / transition config，而不是独立审计对象；如果上游没有稳定维护这些 ref，会更频繁落到 `requires_user_input`。
  - functional relevance 目前采用最小信号集合判断，仍不等于更强的 adapter-native semantic diff。
- 遗留问题：
  - 还没有把 `coverage_assessment_ref` / `simulation_context_inventory` 提升为正式 schema 字段。
  - 还没有实现 post-design simulation reentry 之后继续串 timing / ila 的优先级编排。
- 需要 PM 或其他角色确认的事项：
  - 后续是否要把 coverage requirement 升级为正式持久化 schema，而不是继续从 `design_intent` 派生。

### 对下游的直接输入
- 可直接启动的角色：
  - `workflow manager` 后续实现角色
  - QA / 联调角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍然只执行单轮，不得自行决定 post-design 下一跳
  - follow-up proposal 必须保持 reuse-only functional revalidation 边界
  - 不新增 public 方法
  - 不修改 v1 已冻结接口

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py tests\test_v2_draft_server.py`
  - 结果：通过
- `python -m unittest tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 102 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 134 tests ... OK`

### 自评结论
可直接进入下一角色

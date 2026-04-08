### 角色
workflow manager 实现角色

### 本次任务
实现 `design_block_design -> execute_timing_closure` 的 post-design reentry 主路径，并把第一跳固定为 `post_design_timing_revalidation` / `revalidate_only=true`。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `design_block_design -> timing` 的 post-design reentry 评估
  - 通过 `DesignDelta + WorkflowContext + DomainTransitionPolicy` 生成下一轮 `timing_closure` proposal
  - 打通 `design_block_design -> execute_timing_closure` 的真实 dispatch / execution / ingestion 主路径
  - follow-up proposal 固定为 `post_design_timing_revalidation`
  - `revalidate_only=true` 已落到 proposal、result 和 provenance
  - 补充 manager 级四类分流测试：`auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - 补充 draft server 端到端回归测试
- 未完成：
  - `design_block_design -> run_simulation` 尚未实现
  - post-design reentry 的 restart-time 自动重派发尚未实现
  - 还没有把更细粒度的 BD impact taxonomy 写入独立持久化 schema 字段

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_BD_TO_TIMING_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_DESIGN_BD_TO_TIMING_REVALIDATION_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 协议：
  - 无新增 public 方法
  - 无 v1 接口改动
  - 复用既有 `DomainTransitionPolicyGraph`，并新增内部 policy edge：`design_block_design_to_timing_closure`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_IP_TO_TIMING_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md`
- 已覆盖的要求：
  - 只打通一条新路径：`design_block_design -> execute_timing_closure`
  - 下一跳完全由 workflow/orchestration 基于 design delta + context + policy 决定
  - follow-up proposal 明确为 `post_design_timing_revalidation`
  - `revalidate_only=true` 已落到 proposal / result / provenance
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
- 尚未覆盖的要求：
  - `design_block_design -> execute_timing_closure` 之后继续串联其他 domain 尚未实现
  - 还未把 BD impact 的 system-level tradeoff 细化成更强的自动判断

### 关键决策
- 决策 1：
  - post-design reentry 仍统一落到 comment-only constraint 的 `revalidate_only` timing proposal，不直接放大为开放式 timing 修复。
- 决策 2：
  - BD 侧确认门槛比 IP 更严格；一旦 provenance 标记触碰 `clock_tree` / `address_map` / `external_interface` / `system_topology` / `adds_external_ports`，即使能回流 timing 也先进入 `requires_confirmation`。

### 风险与遗留问题
- 风险：
  - 当前 `revalidate_only` 仍依赖 comment-only `candidate_constraints` 适配现有 minimal timing closure；语义正确，但还不是 adapter-native 的 revalidation mode。
  - managed-scope proof 仍依赖 `design_intent`/provenance；如果 managed inventory 维护不完整，会更频繁落到确认分支。
- 遗留问题：
  - 还没有把 `design_block_design` 改动的影响范围细分成持久化后的独立结构化字段。
  - 还没有把 `system_tradeoff_preference` 真的接成用户输入恢复路径，只保留了 policy 位置。
- 需要 PM 或其他角色确认的事项：
  - 后续是否要把 `revalidate_only` 升级为 adapter 原生执行模式，而不是 comment-only bridge。

### 对下游的直接输入
- 可直接启动的角色：
  - `workflow manager` 后续实现角色
  - QA / 联调角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_BD_TO_TIMING_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍然只执行单轮，不得自行决定 post-design 下一跳
  - follow-up proposal 第一跳必须保持 `revalidate_only`
  - 不新增 public 方法
  - 不修改 v1 已冻结接口

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py tests\test_v2_draft_server.py`
  - 结果：通过
- `python -m unittest tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 97 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 129 tests ... OK`

### 自评结论
可直接进入下一角色

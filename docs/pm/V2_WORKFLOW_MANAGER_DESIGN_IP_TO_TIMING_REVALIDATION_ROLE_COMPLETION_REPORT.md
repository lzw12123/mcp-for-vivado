### 角色
workflow manager 实现角色

### 本次任务
实现 `design_ip -> execute_timing_closure` 跨 domain 自动闭环，并把第一跳固定为 `post_design_timing_revalidation` / `revalidate_only=true`。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `design_ip -> timing` 的 post-design reentry 评估
  - 通过 `DesignDelta + WorkflowContext + DomainTransitionPolicy` 生成下一轮 timing proposal
  - 打通 `design_ip -> execute_timing_closure` 的真实 dispatch / execution / ingestion 主路径
  - 将 follow-up proposal 固定为 `post_design_timing_revalidation`
  - 将 `revalidate_only=true` 同时写入 proposal、transition result 和 provenance
  - 补充 manager 级四类分流测试：`auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - 补充 draft server 端到端回归测试
- 未完成：
  - 还没有实现 `design_block_design -> execute_timing_closure`
  - 还没有实现 `design_ip -> run_simulation`
  - 还没有把 post-design reentry 的状态专门写回新的 `WorkflowContext` schema 字段

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_IP_TO_TIMING_REVALIDATION_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_DESIGN_IP_TO_TIMING_REVALIDATION_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 图：
  - 无新的 public 方法
  - 无 v1 接口改动
  - 复用既有 `DomainTransitionPolicyGraph`，并新增内部 policy edge：`design_ip_to_timing_closure`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_TO_DESIGN_CANDIDATE_CONSUMPTION.md`
- 已覆盖的要求：
  - 只打通一条新路径：`design_ip -> execute_timing_closure`
  - 下一跳完全由 workflow/orchestration 基于 design delta + context + policy 决定
  - follow-up proposal 明确为 `post_design_timing_revalidation`
  - `revalidate_only=true` 已落到 proposal / result / provenance
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
- 尚未覆盖的要求：
  - `design_block_design -> execute_timing_closure` 尚未实现
  - post-design reentry 之后继续串联其他 domain 尚未实现

### 关键决策
- 决策 1：
  - post-design reentry 不直接进入新的开放式 timing 修复，而是统一落到 comment-only constraint 的 `revalidate_only` timing proposal，既满足当前 minimal adapter 合约，又不引入新高风险约束 patch
- 决策 2：
  - managed-scope proof 只接受 prior provenance 和 `design_intent` 里的 AI-managed inventory，不把“adapter 刚刚生成了这个 IP”本身当作充分 proof；proof 不足时转 `requires_confirmation`

### 风险与遗留问题
- 风险：
  - 当前 `revalidate_only` 通过 comment-only `candidate_constraints` 适配现有 minimal timing closure，语义正确，但还不是更正式的 adapter-native revalidation mode
  - post-design managed-scope proof 仍依赖 `design_intent`/provenance，用户如果不维护 managed inventory，会更频繁落到 confirmation
- 遗留问题：
  - 还没有把 `last_design_delta_ref` / `pending_post_design_follow_up` 等建议字段正式写回 `WorkflowContext`
  - 还没有对 design delta 的影响范围做更细粒度语义分类
- 需要 PM 或其他角色确认的事项：
  - 后续是否要把 `revalidate_only` 升级为 adapter 原生执行模式，而不是 comment-only bridge 语义

### 对下游的直接输入
- 可直接启动的角色：
  - `workflow manager` 后续实现角色（继续 `design_block_design -> execute_timing_closure`）
  - QA / 联调角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_POST_DESIGN_IP_TO_TIMING_REVALIDATION_MINIMAL.md`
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
  - 结果：`Ran 92 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 124 tests ... OK`

### 自评结论
可直接进入下一角色

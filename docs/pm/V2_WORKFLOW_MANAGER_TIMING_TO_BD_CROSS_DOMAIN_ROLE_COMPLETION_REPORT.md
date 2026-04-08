### 角色
workflow manager 实现角色

### 本次任务
实现 `execute_timing_closure -> design_block_design` 跨 domain 自动闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `timing -> design_block_design` cross-domain transition 评估与分流。
  - 复用现有 dispatch / execution bridge / ingestion 主路径，真实打通 `execute_timing_closure -> design_block_design`。
  - 为 timing adapter 增加最小 block-design-scoped evidence 分类，支撑 workflow 基于 timing finding 做 policy 判断。
  - 增加 AI-managed BD scope proof 聚合逻辑。
  - 补充 adapter / manager / draft-server 回归测试。
  - 补充本轮设计说明文档。
- 未完成：
  - 未实现 `execute_timing_closure -> design_block_design` 之后继续自动转到其他 domain。
  - 未实现从真实 timing report 自动抽取 BD candidate。
  - 未新增任何 public MCP 方法或 public schema。

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_TIMING_TO_BD_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_execution_bridge.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_models.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_toolchain_v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 协议：
  - 无新增 public schema / public 方法。
  - 复用既有 `DomainTransitionPolicyGraph`、`transition_*` internal events，以及现有 `draft_intent_design_block_design` 执行链。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md`
- 已覆盖的要求：
  - 只打通一条新路径：`execute_timing_closure -> design_block_design`
  - 下一跳由 workflow/orchestration 基于 evidence + policy 决定
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - proposal 继续走现有 dispatch / execution bridge / ingestion 主路径
  - 事件流记录 `transition_evaluated` / `transition_selected` / `transition_rejected`
  - workflow 能给出 AI-managed BD scope proof
- 尚未覆盖的要求：
  - 未接入更深层的真实 timing report 到 BD subgraph 自动映射
  - 未实现其他 `timing -> *` cross-domain 边

### 关键决策
- 决策 1：
  - 继续复用 `timing -> design_ip` 的 cross-domain skeleton，只把 candidate 选择、风险边界和 scope proof 换成 BD 语义。
- 决策 2：
  - 扩展 `TimingClosureMinimalSpec` 的 internal-only evidence hint，让 adapter 能输出 `bd_region:*` 和系统结构风险指标，但不改变 public 方法面。

### 风险与遗留问题
- 风险：
  - 当前 `localized_hotspot` 仍依赖最小 internal hint；真实 timing report 到 BD subgraph 的自动推断能力还不够强。
  - design-block-design candidate 仍由 workflow payload 提供，尚未自动生成。
- 遗留问题：
  - 还没有把 system-level tradeoff 细化为正式 internal schema。
  - 还没有在 cross-domain 后继续追加下一轮 BD 自动化策略。
- 需要 PM 或其他角色确认的事项：
  - 后续是否要把 AI-managed BD scope proof 升格为更正式的 workflow context/internal schema 字段。

### 对下游的直接输入
- 可直接启动的角色：
  - QA / 联调角色
  - 系统架构串联角色
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍只执行单轮，不得自己生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不新增 public 方法名
  - workflow phase 不得混入 v1 task stage

### 验证命令和结果
- `python -m py_compile src/fpga_mcp/orchestration/workflow_manager.py src/fpga_mcp/orchestration/workflow_execution_bridge.py src/fpga_mcp/toolchain/v2_adapter.py src/fpga_mcp/toolchain/v2_models.py tests/test_workflow_manager.py tests/test_v2_draft_server.py tests/test_toolchain_v2_adapter.py`
  - 结果：通过
- `python -m unittest tests.test_toolchain_v2_adapter tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 83 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 94 tests ... OK`

### 自评结论
可直接进入下一角色

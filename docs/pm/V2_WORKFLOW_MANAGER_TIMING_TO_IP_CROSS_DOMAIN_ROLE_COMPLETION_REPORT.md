### 角色
workflow manager 实现角色

### 本次任务
实现 `execute_timing_closure -> design_ip` 跨 domain 自动闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `timing -> design_ip` cross-domain transition 评估与分流。
  - 复用现有 dispatch / execution bridge / ingestion 主路径，真实打通 `execute_timing_closure -> design_ip`。
  - 为 timing adapter 增加最小结构化 hotspot/internal-scope evidence 分类，支持 workflow 基于 timing finding 做 policy 判断。
  - 增加 AI-managed scope proof 汇聚逻辑。
  - 补充 adapter / manager / draft-server 回归测试。
  - 补充本轮设计说明文档。
- 未完成：
  - 未实现 `execute_timing_closure -> design_block_design`。
  - 未实现基于真实 timing path 解析自动生成 IP patch 候选。
  - 未新增任何 public MCP 方法或 public 化 `design_ip` 以外的 draft/internal 能力。

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_TIMING_TO_IP_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_execution_bridge.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\toolchain\v2_models.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_toolchain_v2_adapter.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- Schema / 接口 / 图：
  - 无新增 public schema / public 方法。
  - 复用既有 `DomainTransitionPolicyGraph`、`transition_*` internal events、以及现有 `draft_intent_design_ip` 执行链。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md`
- 已覆盖的要求：
  - 只打通一条新路径：`execute_timing_closure -> design_ip`
  - 下一跳由 workflow/orchestration 基于 evidence + policy 决定
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - proposal 继续走现有 dispatch / execution bridge / ingestion 主路径
  - 事件流记录 transition evaluated / selected / rejected
  - workflow 能给出 AI-managed scope proof
- 尚未覆盖的要求：
  - 未接入更深层 timing path 自动解析与 candidate 自动生成
  - 未实现其他 timing 发起的跨 domain 边

### 关键决策
- 决策 1：
  - 复用前两条 cross-domain path 的 policy/provenance/event 结构，不引入新的 orchestration 面。
- 决策 2：
  - 给 `TimingClosureMinimalSpec` 增加 draft/internal 级 hotspot 证据 hint 字段，只用于 adapter 产出结构化 timing evidence，不改变 public 方法名。

### 风险与遗留问题
- 风险：
  - 当前 `localized_hotspot` 仍依赖最小 internal hint；真实 timing report 到 IP hotspot 的自动推断能力还不够强。
  - design_ip candidate 仍由 workflow payload 提供，尚未自动从 timing evidence 生成。
- 遗留问题：
  - 还没有把 timing evidence 直接映射到 BD 级修改候选。
  - 还没有把 latency/resource tradeoff 细化为正式 internal schema。
- 需要 PM 或其他角色确认的事项：
  - 后续是否将 AI-managed scope proof 升格为更正式的 workflow context/internal schema 字段。

### 对下游的直接输入
- 可直接启动的角色：
  - QA / 联调角色
  - 系统架构师线程
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍只执行单轮，不得自己生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不新增 public 方法名
  - workflow phase 不得混入 v1 task stage

### 自评结论
可直接进入下一角色

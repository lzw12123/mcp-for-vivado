### 角色
workflow manager 实现角色

### 本次任务
实现 `execute_ila_debug -> execute_timing_closure` 跨 domain 自动闭环。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 `ila -> timing_closure` cross-domain transition 评估与分流。
  - 复用现有 dispatch / execution bridge / ingestion 主路径，真实打通 `execute_ila_debug -> execute_timing_closure`。
  - 为 ILA adapter 增加最小结构化 evidence 分类，支持 workflow 基于 ILA finding 做 policy 判断。
  - 补充 unit / draft-server / adapter 回归测试。
  - 补充本轮设计说明文档。
- 未完成：
  - 未实现 ILA capture/upload 内容的深层语义分析。
  - 未实现 `execute_ila_debug -> run_simulation` 等其他 cross-domain 边。
  - 未新增任何 public MCP 方法或 public 化 `ila_debug` / `timing_closure`。

### 交付物
- 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_ILA_TO_TIMING_CROSS_DOMAIN_ROLE_COMPLETION_REPORT.md`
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
  - 复用既有 `DomainTransitionPolicyGraph` 内部结构与 `transition_*` internal events。

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `D:\ai_playgraund\vivado_mcp\docs\pm\V2_PHASE2_KICKOFF.md`
- 对应的交接文档：
  - `D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_ILA_AUTO_DEBUG_ENHANCED.md`
- 已覆盖的要求：
  - 只打通一条新路径：`execute_ila_debug -> execute_timing_closure`
  - 下一跳由 workflow/orchestration 基于 evidence + policy 决定
  - 支持 `auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - proposal 继续走现有 dispatch / execution bridge / ingestion 主路径
  - 事件流记录 transition evaluated / selected / rejected
- 尚未覆盖的要求：
  - 未实现更深层 ILA 硬件诊断 AI
  - 未实现其他 cross-domain 自动链路

### 关键决策
- 决策 1：
  - 复用上一轮 `simulation -> timing_closure` 的 cross-domain 结构，不引入新的 orchestration 面。
- 决策 2：
  - 给 `IlaDebugMinimalSpec` 增加 draft/internal 级 evidence hint 字段 `analysis_focus` / `clock_domain` / `path_group`，只用于 adapter 生成结构化 ILA evidence，不改变 public 方法名。

### 风险与遗留问题
- 风险：
  - 当前 ILA 到 timing 的自动跳转依赖最小 evidence hint；真实 capture 内容的自动推断还不够强。
  - `functional_bug` 与 `timing_like_runtime_issue` 混合时，目前走 `requires_user_input`，后续可能需要更细粒度策略。
- 遗留问题：
  - 还没有把真实上传的 capture 数据解析成更丰富的 path/clock 诊断。
  - 还没有把 `execute_ila_debug -> run_simulation` 等其他边纳入同一轮实现。
- 需要 PM 或其他角色确认的事项：
  - 后续是否将 ILA runtime symptom 的字段命名固定为更正式的 internal schema。

### 对下游的直接输入
- 可直接启动的角色：
  - QA / 联调角色
  - 系统架构师线程
- 建议下游先读取的文件：
  - `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_CROSS_DOMAIN_ILA_TO_TIMING_MINIMAL.md`
  - `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
  - `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍只执行单轮，不得自己生成下一轮 `ActionProposal`
  - 不修改 v1 已冻结接口
  - 不新增 public 方法名
  - workflow phase 不得混入 v1 task stage

### 自评结论
可直接进入下一角色

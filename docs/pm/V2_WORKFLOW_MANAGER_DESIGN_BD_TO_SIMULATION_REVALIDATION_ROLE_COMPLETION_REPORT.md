# 角色完成汇报

### 角色
workflow manager 实现角色

### 本次任务
实现 `design_block_design -> run_simulation` 的 post-design simulation reentry 主路径。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中引入 `design_block_design -> run_simulation` 默认 graph 边
  - 打通 `design_block_design -> run_simulation` 的 workflow 主路径
  - 让 follow-up proposal 固定为 `post_design_functional_revalidation`
  - 实现 `requires_confirmation / auto_execute / requires_user_input / blocked` 四类分流
  - 把 `CoverageProof`、target alignment、gap code、managed-scope proof、side-effect flags 投影进 provenance 与 result
  - 补充 manager 单测与 draft server 端到端 confirm/resume 回归
- 未完成：
  - `design_block_design -> run_simulation` 的自动候选生成仍未进入 toolchain 默认产物
  - 尚未把 `block_design_refs / functional_surface_refs / system_scope_notes` 正式提升为 `WorkflowContext` 顶层字段
  - 尚未实现这条边之后继续串联更多 post-design 或 cross-domain follow-up

### 交付物
- 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_BD_TO_SIMULATION_REVALIDATION_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_DESIGN_BD_TO_SIMULATION_REVALIDATION_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py`
- Schema / 接口 / 图：
  - 复用现有 `DomainTransitionPolicyGraph` 结构，在 manager 默认 graph 中新增 `design_block_design_to_simulation`
  - 未新增 public MCP 方法
  - 未修改 v1 已冻结接口

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md`
- 对应的交接文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md`
  - `/D:/ai_playgraund/vivado_mcp/schemas/orchestration/domain-transition-policy.schema.json`
- 已覆盖的要求：
  - `design_block_design -> run_simulation` 已真实进入 workflow 默认 graph
  - follow-up proposal 明确为 `post_design_functional_revalidation`
  - workflow 基于 `DesignDelta + WorkflowContext + CoverageProof + DomainTransitionPolicy` 做分流
  - 默认 disposition 为 `requires_confirmation`
  - 极窄 `auto_execute` 条件已落地
  - 缺 simulation entry / expected behavior / stimulus mapping / stable target mapping 时进入 `requires_user_input`
  - 无合格 delta、weak proof、scope 不足、blocked gap、policy 禁止时进入 `blocked`
  - coverage proof / target alignment / gap code 已进入 provenance 与 result
- 尚未覆盖的要求：
  - 还没有 toolchain 默认产出这条边的自动 simulation candidate
  - 还没有更细粒度的 system-level oracle 可信度模型

### 关键决策
- 决策 1：
  - 复用现有 simulation dispatch / execution / ingestion 主路径，只在 `WorkflowManager` 中新增 post-design transition 评估与 proposal 生成。
- 决策 2：
  - 默认确认优先，不做“条件不足也继续自动跑”的宽松策略；只有 strong proof + integration/system scope + target alignment + 无 gap/副作用 + 纯复用测试资产时才允许 `auto_execute`。

### 风险与遗留问题
- 风险：
  - 当前 gap code 仍来自 workflow 层的字符串归一化，尚未在 toolchain 侧冻结成统一 machine enum。
  - target alignment 目前主要依赖 `CoverageProof.target_object_refs` 与 BD 名称/region 的匹配，复杂多层系统可能仍需人工补充 mapping。
- 遗留问题：
  - 尚未支持 `design_block_design -> run_simulation` 的自动 candidate 生成消费。
  - 尚未为多 testbench 竞争场景引入更细的优先级策略，只能 confirmation-first。
- 需要 PM 或其他角色确认的事项：
  - 是否要在后续阶段把 gap code 从 workflow 归一化上移到 toolchain 正式输出。

### 对下游的直接输入
- 可直接启动的角色：
  - PM / orchestration reviewer
  - draft/internal workflow control 相关实现角色
- 建议下游先读取的文件：
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_BD_TO_SIMULATION_REVALIDATION_MINIMAL.md`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py`
- 下游实现时必须遵守的约束：
  - adapter 仍只能执行单轮 simulation，不得自己决定 post-design 下一跳
  - 不新增 public MCP 方法
  - 不修改 v1 已冻结接口
  - `design_block_design -> run_simulation` 仍应保持 confirmation-first

### 自评结论
可直接进入下一角色

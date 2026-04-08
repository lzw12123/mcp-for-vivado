# FPGA MCP v2 Post-Design Simulation 边界评审

## 1. 文档目标

本文档评审并冻结 post-design simulation reentry 的下一步边界，重点回答：

- `design_block_design -> run_simulation` 是否进入默认 graph
- coverage inventory / coverage proof 是否需要正式 schema 化
- `WorkflowContext` 是否需要新增正式字段承载 coverage 证明
- public event 中 `extensions.transition.coverage_scope` 等字段是否继续保持语义冻结

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不改变 `run_simulation` 的 public surface。

## 2. 本轮架构结论

## 2.1 `design_block_design -> run_simulation`

本轮结论：

- 不进入默认 cross-domain graph

默认处置：

- `blocked`

## 2.2 coverage inventory / proof

本轮结论：

- 需要进入更正式的 orchestration schema / policy 边界

但采用“对象 schema 化 + `WorkflowContext` 只挂 ref”的方式，而不是把完整 coverage 对象直接内嵌进 `WorkflowContext`。

## 2.3 public event transition projection

本轮结论：

- 继续保持语义冻结
- 不进入下一轮 public event schema 收敛

原因：

- 目前 `coverage_scope`、`coverage_assessment_ref`、`used_testbench_ref` 已足够支持 public 可解释性
- 但仍不足以冻结为长期显式 public schema 字段

## 3. `design_block_design -> run_simulation` 评审结论

## 3.1 为什么本轮不冻结进入默认 graph

到当前阶段，它仍缺少进入默认 graph 所必需的稳定条件：

- integration/system-level coverage 证明还没有统一格式
- BD 变化影响哪些 functional surface 的映射规则还不稳定
- expected behavior 在 system-level 仍然缺少统一约束结构
- 很多 BD 改动仍然更应该优先回流 timing，而不是直接回流 simulation

因此：

- 不允许在本轮以“已有 simulation 能力”为理由自动放宽 system-level functional revalidation

## 3.2 默认 disposition

本轮正式 recommendation：

- `blocked`

说明：

- 这是对默认 graph 的结论
- 不排除后续在 draft/internal 中做受控试验
- 但在正式 graph 中，本轮不引入该边

## 3.3 未来若要解冻，必须满足的准入条件

后续若要再次评审这条边，至少要满足：

- 存在 integration/system-level coverage proof schema
- 能把 BD delta 稳定映射到受影响的 functional surface
- 能把 functional surface 稳定映射到具体 testbench / harness / oracle
- 能区分“只需 timing revalidation”的 BD delta 与“必须 functional revalidation”的 BD delta

## 3.4 若未来允许，这条边的风险边界

即使未来允许，也只能在以下条件下 `auto_execute`：

- delta 仍属于 AI 管理范围
- delta 不修改 address map / external interface / broader topology
- integration 或 system-level coverage proof 为 `strong`
- 使用现有 testbench / oracle / stimulus 映射
- 不生成、不覆盖用户测试资产
- 风险级别不高于 `L1`

以下情况仍应 `requires_confirmation`：

- coverage proof 只有 `moderate`
- 涉及系统级 testbench 入口选择
- 需要生成新的 stimulus / testbench 资产
- 涉及外部接口、address map、topology 变化

以下情况仍应 `requires_user_input`：

- 缺少 integration/system testbench
- 缺少 system-level expected behavior
- 缺少 BD change 到 functional surface 的映射

以下情况仍应 `blocked`：

- 没有 coverage proof
- delta 不具备 functional relevance
- workflow policy 禁止 system-level functional revalidation

## 4. coverage inventory / proof 的 schema 化结论

## 4.1 哪些字段已足够稳定

本轮判断以下 coverage 相关字段已经足够稳定，应进入正式 schema：

### coverage inventory

- `inventory_id`
- `workflow_id`
- `sim_top_ref`
- `testbench_refs`
- `default_testbench_ref`
- `expected_behavior_refs`
- `stimulus_mapping_refs`
- `supported_scopes`
- `updated_at`

### coverage proof

- `coverage_proof_id`
- `workflow_id`
- `target_domain`
- `target_object_refs`
- `coverage_scope`
- `testbench_ref`
- `sim_top_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `proof_source`
- `proof_strength`
- `gaps`
- `validated_at`

## 4.2 哪些字段仍不急于 schema 化

以下字段本轮建议继续保留为语义约定或 `additionalProperties` 承载，不急于强 schema：

- 具体 coverage 计算方法
- score / percent / line coverage 之类工具依赖指标
- 各 adapter 私有的 proof derivation trace
- system-level 行为模型的内部解释链

原因：

- 这些字段跨工具链波动大
- 现在强行冻结会过早绑定实现细节

## 5. `WorkflowContext` 是否需要新增正式字段

需要。

但本轮建议新增“ref 级正式字段”，而不是内嵌大对象。

建议正式补入：

- `simulation_context_inventory_ref`
- `coverage_inventory_ref`
- `coverage_proof_refs`
- `last_post_design_simulation_ref`
- `post_design_functional_policy_ref`
- `simulation_reentry_priority`

这样可以确保：

- orchestration 有稳定上下文字段
- coverage inventory / proof 可以独立演进
- `WorkflowContext` schema 不会因 coverage 对象过大而失控

## 6. `ActionProposal` 如何表达更系统级的 functional revalidation

本轮不新增 `ActionProposal` schema 字段。

但对于更系统级的 post-design functional revalidation，建议固定以下 provenance 语义：

- `follow_up_class = post_design_functional_revalidation`
- `trigger_kind = design_delta`
- `trigger_delta_ref`
- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `functional_surface_refs`

对于系统级 follow-up，`design_delta_preview` 仍然必须表达为操作性验证预览，而不是新的结构改动。

## 7. public event 的结论

本轮不建议把以下字段升级为显式 public schema：

- `extensions.transition.coverage_scope`
- `extensions.transition.coverage_assessment_ref`
- `extensions.transition.used_testbench_ref`

本轮建议：

- 继续按语义冻结保留

原因：

- public 端只需要知道“为什么自动回流了”
- 不需要在这一轮就把 coverage 证明细节固化成长期 API

## 8. 需要新增的 schema

本轮建议新增：

- [coverage-inventory.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-inventory.schema.json)
- [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)

本轮建议更新：

- [workflow-context.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/workflow-context.schema.json)
- [domain-transition-policy.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/domain-transition-policy.schema.json)

## 9. 本轮架构结论

- `design_block_design -> run_simulation` 本轮不进入默认 graph
- coverage inventory / coverage proof 本轮应正式 schema 化
- `WorkflowContext` 应正式补入 coverage 相关 ref 字段
- public event 的 coverage transition 语义继续保持语义冻结，不急于 schema 化

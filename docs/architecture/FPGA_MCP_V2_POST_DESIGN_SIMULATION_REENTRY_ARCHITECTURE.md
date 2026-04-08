# FPGA MCP v2 设计修改后回流仿真架构评审

## 1. 文档目标

本文档评审并冻结 v2 phase-2 中 `design -> run_simulation` 的正式边界，重点回答：

- 是否允许 `design_ip -> run_simulation`
- 是否允许 `design_block_design -> run_simulation`
- 哪些条件下允许自动执行
- 哪些条件下必须确认、补输入或阻断

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不改变 `run_simulation` 的 public surface。

## 2. 本轮冻结结论

## 2.1 建议正式冻结进入默认 graph 的边

本轮建议正式冻结：

- `design_ip -> run_simulation`

## 2.2 本轮不建议进入默认 graph 的边

本轮不建议正式冻结：

- `design_block_design -> run_simulation`

它继续保留为 draft/internal 评估边，不进入默认 cross-domain graph。

## 2.3 结论理由

### `design_ip -> run_simulation`

可以进入默认 graph，因为它更容易满足下列条件：

- 修改目标可局部化到 IP 或局部模块
- 可建立较稳定的 testbench 覆盖判断
- functional contract 通常比 BD 级系统改动更容易界定
- post-design simulation revalidation 可以先限定为“复用现有 testbench / 现有 oracle / 现有 stimulus 映射”

### `design_block_design -> run_simulation`

本轮不进入默认 graph，因为它仍存在更高不确定性：

- BD 改动往往横跨系统级连接与集成语义
- integration/system-level testbench 覆盖证明更弱
- expected behavior 更容易依赖系统级上下文
- 如果缺少强约束，自动 simulation 回流会有较高误触发风险

## 3. 触发模型

## 3.1 主触发源

`design -> run_simulation` 不是 evidence-first，而是以下三类输入联合裁决：

- `DesignDelta`
- `functional context`
- `testbench coverage context`

其中：

- `DesignDelta` 决定“是否值得做 post-design functional revalidation”
- functional context 决定“仿真成功标准是否已知”
- coverage context 决定“是否存在可复用、可信的仿真入口”

## 3.2 可触发 `design_ip -> run_simulation` 的 design delta

本轮建议只允许以下 delta 触发自动评估：

- `target_domain = ip`
- delta 成功落地
- 改动属于下列之一：
  - `update`
  - `configure`
  - `generate`
  - `package`
- 改动对象至少包含：
  - `rtl_module`
  - `sv_module`
  - `ip_manifest`
  - `component_xml`

并且至少满足一条 functional relevance 信号：

- delta provenance 标记 `functional_impact=true`
- delta provenance 标记 `interface_visible=true`
- 上游 workflow goal 仍包含 functional validation
- 上游 timing/design 链路显式要求做 functional revalidation

## 3.3 不触发自动 simulation 回流的 design delta

以下 delta 不建议自动触发：

- 纯 timing-only 改动且没有 functional relevance 信号
- 纯文档、注释、包装产物更新
- 没有形成可审计 `DesignDelta` 的修改
- 无法定位到可覆盖 testbench 目标的广义系统级变更

## 4. `design_ip -> run_simulation` 正式规则

## 4.1 `auto_execute`

允许自动执行，前提同时满足：

- 存在满足触发条件的 IP design delta
- `WorkflowContext` 中存在稳定 simulation context：
  - `sim_top_ref`
  - `testbench_ref`
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- coverage assessment 满足最小门槛：
  - coverage 已存在
  - coverage scope 至少覆盖 modified IP 的 interface surface
  - 可复用现有 testbench，不需要生成新的持久化测试资产
- follow-up proposal 的 `follow_up_class = post_design_functional_revalidation`
- follow-up proposal 只触发已有 testbench 的仿真重跑或已有 stimulus 的重放
- 风险级别不高于 `L1`

## 4.2 `requires_confirmation`

以下情况必须确认：

- coverage 存在，但 AI-managed proof 或 target-to-testbench 映射证明不足
- 需要生成新的持久化 stimulus / assertion / testbench 文件
- 需要修改用户自写 testbench 或覆盖现有测试入口
- functional contract 已知，但当前改动会影响外部协议、时延语义或可观察行为，需要人工确认选用哪个仿真入口
- 风险级别达到 `L2` 或以上

## 4.3 `requires_user_input`

以下情况必须补输入：

- 缺少 `sim_top`
- 缺少 testbench
- 缺少 expected behavior / oracle
- 缺少 stimulus 映射
- 存在多个可用 testbench，但没有优先级规则
- coverage scope 不足以判断当前仿真是否有意义

## 4.4 `blocked`

以下情况必须阻断：

- policy graph 中没有该边
- 没有合格的 IP design delta
- delta 不具备 functional relevance
- 没有任何可运行 simulation 的工程上下文
- 当前 workflow policy 显式禁止 post-design functional revalidation

## 5. `design_block_design -> run_simulation` 评审结论

## 5.1 本轮不进入默认 graph

本轮建议不冻结进入默认 graph。

默认处置：

- `blocked`

## 5.2 长期保留在 draft/internal 的原因

- 该边需要更强的 integration/system-level coverage 证明
- BD 改动对功能的影响范围往往大于单一 testbench 可稳定覆盖的范围
- 当前 expected behavior / system contract 约束还不足够统一

## 5.3 未来再评审前应满足的前置条件

- 能稳定证明 integration-level testbench coverage
- 能稳定定位 BD 变化影响到哪些 functional surface
- 有统一的 system-level expected behavior 约束结构

## 6. `ActionProposal` 如何表达 post-design simulation revalidation

本轮不新增 `ActionProposal` schema 字段，但冻结以下表达规则：

- `action_type = run_simulation`
- `target_domain = simulation`
- `input_refs` 至少包含：
  - 触发 design delta ref
  - testbench ref
  - expected behavior ref
  - stimulus mapping ref
  - policy ref
- `design_delta_preview` 是“操作性验证 delta”，明确表示：
  - re-run existing simulation entrypoint
  - do not mutate user-owned test assets unless separately confirmed
- `expected_outputs` 必须优先声明：
  - new simulation evidence
  - optional replay classification

建议在 internal provenance 中稳定加入：

- `follow_up_class = post_design_functional_revalidation`
- `trigger_kind = design_delta`
- `trigger_delta_ref`
- `coverage_scope`
- `used_testbench_ref`

## 7. `WorkflowContext` 需要补的 post-design simulation 字段

本轮建议补充以下字段，但不要求本轮立即修改现有 schema：

- `simulation_context_inventory`
说明：聚合 `sim_top_ref`、`testbench_ref`、`expected_behavior_ref`、`stimulus_mapping_ref`。

- `coverage_assessment_refs`
说明：记录 coverage 判定来源，避免每次回流重新猜测。

- `last_post_design_simulation_ref`
说明：记录最近一次 post-design functional revalidation。

- `post_design_functional_policy`
说明：记录当前 workflow 是否允许自动 functional revalidation。

- `simulation_reentry_priority`
说明：当 future 同时存在 timing/simulation reentry 候选时，记录优先级。

## 8. `get_workflow_events` public 后的投影语义

本轮仍不新增 public event type。

建议补充冻结以下 `extensions.transition` 语义：

- `trigger_kind`
新增稳定取值：
  - `design_delta`

- `follow_up_class`
新增稳定取值：
  - `post_design_functional_revalidation`

- `trigger_ref`
指向触发的 design delta ref

- `coverage_scope`
记录本次自动回流依赖的 coverage 级别

说明：

- 本轮先冻结语义，不直接修改 public event schema
- 若后续要升格为显式 schema 字段，仍需单独 freeze review

## 9. 是否需要更新 `DomainTransitionPolicyGraph`

需要。

本轮建议：

- 新增一条正式边：
  - `design_ip -> run_simulation`
- 不新增默认正式边：
  - `design_block_design -> run_simulation`

## 10. 本轮对下游实施的直接约束

- 不能因为已经有 `run_simulation` 能力，就默认放宽 post-design functional revalidation
- adapter 不能自行决定 design 完成后是否回流 simulation
- orchestration 必须先检查 design delta、functional context、coverage context
- 本轮自动 simulation 回流只允许复用既有 testbench / 既有 oracle / 既有 stimulus 映射
- 涉及新测试资产生成或用户测试资产修改，必须进入 `requires_confirmation`

## 11. 仍需 PM 或下游确认的事项

- 是否接受 `design_ip -> run_simulation` 进入默认 graph，但仅限低风险、复用既有 testbench 的 functional revalidation
- 是否接受 `design_block_design -> run_simulation` 继续留在 draft/internal，而不进入默认 graph
- 是否接受 `extensions.transition.coverage_scope` 先按语义冻结

## 12. 本轮架构结论

- 本轮建议冻结 `design_ip -> run_simulation`
- 本轮不建议冻结 `design_block_design -> run_simulation`
- `design_ip -> run_simulation` 可自动执行，但必须满足 functional context 完整、coverage 足够、且不生成新测试资产
- `design_block_design -> run_simulation` 当前仍应默认阻断，等待 integration/system-level coverage 契约稳定后再评审

## 13. Coverage Boundary Follow-Up

当 `design_ip -> run_simulation` 已真实打通后，下一轮正式边界不再只是“哪条边可走”，而是：

- `design_block_design -> run_simulation` 是否可进入默认 graph
- coverage inventory / coverage proof 是否需要正式 schema 化
- `WorkflowContext` 是否需要正式补入 coverage proof 承载字段

该部分统一以下列文档为准：

- [FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md)

## 14. Block-Design Simulation Reentry Re-Review

在 system-level coverage / proof 的 toolchain 增强通过后，`design_block_design -> run_simulation` 的正式边界已由下列文档重新冻结：

- [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)

本轮补充结论：

- `design_block_design -> run_simulation` 建议进入默认 `DomainTransitionPolicyGraph`
- 默认 disposition 为 `requires_confirmation`
- 仅在 strong system/integration proof、复用既有 testbench/oracle/stimulus、且无系统级外部副作用的极窄场景下允许 `auto_execute`
- `WorkflowContext` 本轮不新增新的必填 coverage 顶层字段
- `DomainTransitionPolicy` 需要补入 target alignment 与 gap 裁决字段

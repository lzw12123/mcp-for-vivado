# FPGA MCP v2 设计修改后回流验证/收敛架构

## 1. 文档目标

本文档定义 v2 phase-2 第二批跨 domain 自动闭环架构，重点冻结“design domain 执行完成后，如何自动回到验证/收敛域”的正式边界。

本轮重点回答：

- 是否允许 `design_ip -> execute_timing_closure`
- 是否允许 `design_block_design -> execute_timing_closure`
- 是否需要把 `design_ip -> run_simulation`
- 是否需要把 `design_block_design -> run_simulation`
一起纳入第二批正式冻结

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不把 draft/internal 能力直接宣布为 public。

## 2. 本轮冻结结论

## 2.1 本轮正式冻结的边

本轮建议正式冻结以下第二批跨 domain 边：

- `design_ip -> execute_timing_closure`
- `design_block_design -> execute_timing_closure`

## 2.2 本轮不正式冻结的边

本轮不建议把以下边纳入默认冻结 graph：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

它们在本轮保持 draft/internal 评估状态，不作为默认自动 follow-up。

原因：

- simulation 回流依赖 testbench、expected behavior、stimulus 映射和 functional intent
- design 改动不一定需要立即跑 simulation，特别是纯 timing/结构性低风险修复
- 一旦把它们纳入默认边，会显著扩大 workflow 对测试资产完整性的依赖

## 2.3 核心架构决策

design -> timing 的 follow-up 不是“重新开启一个开放式 timing 修复流程”，而是：

- 先进入 `post_design_timing_revalidation`

即：

- 先对刚刚落地的 design delta 做一次验证型 timing re-entry
- 用新的 timing evidence 判断是否继续收敛、确认、补输入或阻断
- 不允许 design 改完后立刻无条件进入新一轮开放式高风险 timing 改写

## 3. 设计修改后的触发模型

## 3.1 触发源

第二批回流边的主触发源不再只是 `EvidenceBundle`，而是：

- `DesignDelta`
- 可选的上游 `EvidenceBundle`
- 上游 cross-domain provenance

也就是说，回流边必须以“刚刚完成的设计改动”作为第一触发源。

## 3.2 可触发回流的 design delta 类型

本轮建议以下 design delta 进入 post-design follow-up 评估：

- `design_ip`
  - parameter/config/local wrapper 调整
  - AI 管理范围内的局部 IP 修复

- `design_block_design`
  - internal connection 调整
  - local structure tidy-up
  - interconnect/reset/clocking/fabric 局部结构调整

## 3.3 不触发自动回流的 design delta

以下 design delta 不建议默认触发自动回流：

- 纯文档/标注类改动
- 仅 packaging / generate 且不改变设计行为的产物更新
- 无法判断是否真正落到工程对象的空预览
- 用户手工插入但未形成可审计 `DesignDelta` 的修改

## 4. 高优先级边冻结规则

## 4.1 `design_ip -> execute_timing_closure`

### 允许触发的条件

- `DesignDelta.target_domain = ip`
- 设计改动已成功落地
- delta 属于 timing-sensitive 或来源链路明确来自 timing 修复

可接受的 provenance 例子：

- 上一跳是 `execute_timing_closure -> design_ip`
- delta metadata 标记 `timing_sensitive=true`
- workflow goal 仍包含 timing/performance closure

### `auto_execute`

允许自动执行，前提同时满足：

- 目标 workflow 仍以 timing closure 为活跃目标
- project/run/constraints 上下文完整
- follow-up proposal 是 `revalidate_only`
- 不直接应用新的高风险 timing 例外
- 风险级别不高于 `L2`

### `requires_confirmation`

- 当前实现无法提供 `revalidate_only`，必须直接进入带修改性的 timing 自动推进
- 设计改动已经触碰外部接口或用户自写对象，PM/用户要求先人工确认回流
- 下一步 timing follow-up 预计会触发高风险约束或策略升级

### `requires_user_input`

- 缺少约束基线或目标时钟
- 无法判断该 IP 改动是否仍需 timing closure
- 缺少 revalidation 成功标准，例如目标频率/slack

### `blocked`

- design delta 未成功落地
- 没有可运行 timing 的工程上下文
- policy graph 未显式允许该边
- 该 delta 明确属于纯功能/测试类修改，不应回流 timing

## 4.2 `design_block_design -> execute_timing_closure`

### 允许触发的条件

- `DesignDelta.target_domain = block_design`
- 改动已成功落地
- 改动范围属于 clocking/reset/interconnect/fabric/local topology 等 timing-sensitive 区域

### `auto_execute`

允许自动执行，前提同时满足：

- follow-up proposal 是 `revalidate_only`
- project/run/constraints 上下文完整
- 改动仍在 AI 管理范围内
- 风险级别不高于 `L2`

### `requires_confirmation`

- 改动涉及 address map、external interface、clock tree 全局策略或系统拓扑
- 下一步 timing follow-up 预计会直接进入高风险 timing 修复模式
- 用户 risk policy 对系统级回流要求先确认

### `requires_user_input`

- 缺少 timing 成功标准
- 无法判断该 BD 改动是否应该优先回到 timing 还是功能验证
- 缺少系统级 tradeoff 信息

### `blocked`

- design delta 未成功落地
- 没有可运行 timing 的工程上下文
- 当前改动不属于 timing-sensitive BD 区域
- policy graph 未显式允许该边

## 5. 本轮对 `design -> run_simulation` 的建议

## 5.1 架构结论

本轮不把以下边纳入默认冻结 graph：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

## 5.2 不纳入默认冻结的长期理由

- 这两条边不是“所有 design delta 都天然需要”的 follow-up
- 是否需要 simulation 回流，取决于：
  - testbench 是否存在
  - functional contract 是否完整
  - 改动是否影响功能可观察面
  - capture / intent / expected behavior 是否足够
- 如果现在把它们冻结成默认自动边，误触发概率高于 design -> timing

## 5.3 当前替代策略

本轮替代策略是：

- 先冻结 design -> timing revalidation
- simulation 回流保持 draft/internal 候选评估
- 如果下游已经具备稳定 testcase coverage 判断，可在下一轮单独发起 freeze review

## 6. `ActionProposal` 如何表达验证回流型 follow-up

## 6.1 proposal 生成入口

回流型 follow-up proposal 仍由 orchestration 统一生成，输入至少包括：

- 触发 `DesignDelta` ref
- 上游 evidence ref
- 命中的 transition policy ref
- 当前 workflow context

## 6.2 proposal 表达方式

本轮不新增 `ActionProposal` schema 字段，但冻结以下表达规则：

- `action_type`
对于本轮正式冻结边，必须是 `execute_timing_closure`

- `target_domain`
必须是 `timing`

- `input_refs`
必须至少包含：
  - 触发 design delta ref
  - 最近一次相关 timing evidence ref
  - policy ref

- `design_delta_preview`
对回流验证 proposal，它表示“操作性验证 delta”，而不是新的设计改动

- `expected_outputs`
必须优先声明：
  - 新 timing evidence
  - 可选的新 timing follow-up candidate

## 6.3 必须新增的 provenance 语义

虽然本轮不扩 schema，但建议在 internal payload 中稳定加入：

- `follow_up_class = post_design_timing_revalidation`
- `trigger_kind = design_delta`
- `trigger_delta_ref`
- `revalidation_mode = revalidate_only`

## 7. `WorkflowContext` 需要补的 post-design 字段

本轮建议补充以下字段，但不要求本轮立即修改现有 schema：

- `last_design_delta_ref`
说明：记录最近一次成功落地的设计改动。

- `pending_post_design_follow_up`
说明：记录设计改动后的待回流验证目标。

- `post_design_verification_state`
说明：记录是否已完成 revalidation、是否仍待 timing evidence 回来。

- `verification_baseline_refs`
说明：记录触发该次 design follow-up 的基线 timing evidence。

- `follow_up_priority`
说明：当 future 同时存在 timing 与 simulation 候选时，记录当前优先级策略。

## 8. `get_workflow_events` public 后的投影语义

## 8.1 本轮不新增 public event type

本轮仍不新增 public `event_type`。

## 8.2 需要补充冻结的投影语义

建议在现有 public 事件投影上，稳定新增以下 `extensions.transition` 语义：

- `trigger_kind`
取值至少支持：
  - `evidence`
  - `design_delta`

- `follow_up_class`
取值至少支持：
  - `post_design_timing_revalidation`

- `trigger_ref`
指向设计回流的 delta ref 或 evidence ref

说明：

- 本轮先冻结语义，不直接扩 public event schema
- 如果后续要把这些子字段升级为显式 schema，仍需单独走 public freeze review

## 9. 是否需要更新 `DomainTransitionPolicyGraph`

需要。本轮建议扩图，但只新增两条正式边：

- `design_ip -> execute_timing_closure`
- `design_block_design -> execute_timing_closure`

并且为这两条边新增：

- `trigger_kind = design_delta`
- `follow_up_class = post_design_timing_revalidation`
- `trigger_design_delta`

## 10. 本轮对下游实施的直接约束

- design 执行完成后，不能直接由 adapter 决定是否回流 timing
- orchestration 必须先基于 `DesignDelta` 触发 transition evaluation
- 本轮 design -> timing proposal 必须优先生成 `revalidate_only` 模式
- `design -> run_simulation` 本轮不作为默认自动边实施
- public event 不新增新类型，只补充 transition 投影语义

## 11. 仍需 PM 或下游确认的事项

- 是否接受 `design -> timing` 的第一跳必须是 `revalidate_only`
- 是否接受 `design -> run_simulation` 继续留在下一轮评审，而不纳入本轮冻结
- 是否接受 `extensions.transition.trigger_kind / follow_up_class / trigger_ref` 先按语义冻结

## 12. 本轮架构结论

- 第二批跨 domain 应先冻结 `design_ip -> execute_timing_closure` 与 `design_block_design -> execute_timing_closure`
- 这两条边允许自动执行，但只限于 post-design `revalidate_only` timing 回流
- `design_ip -> run_simulation` 与 `design_block_design -> run_simulation` 本轮不纳入默认冻结 graph
- 触发源从“evidence 主导”扩展为“design delta 主导”
- 该文档可直接作为 workflow / orchestration / toolchain 后续实现的架构输入

## 13. Post-Design Simulation Reentry Boundary

当两条 `design -> timing_closure` 主路径已经通过验收后，下一轮需要单独评审 `design -> run_simulation` 是否进入默认 cross-domain graph。
该部分统一以下列文档为准：

- [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)

补充边界如下：

- 可优先评审 `design_ip -> run_simulation`
- `design_block_design -> run_simulation` 在 integration/system-level coverage 稳定前不进入默认 graph

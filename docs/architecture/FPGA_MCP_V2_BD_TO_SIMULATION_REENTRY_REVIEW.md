# FPGA MCP v2 `design_block_design -> run_simulation` Reentry Review

## 1. 文档目标

本文档基于最新的 system-level coverage / proof 能力，重新评审 `design_block_design -> run_simulation` 是否应进入默认 `DomainTransitionPolicyGraph`，并冻结这条边的正式风险边界。

本轮重点回答：

- 这条边是否现在可以进入默认 graph
- 如果进入，哪些条件下可 `auto_execute`
- 哪些条件下必须 `requires_confirmation`
- 哪些条件下必须 `requires_user_input`
- 哪些条件下仍必须 `blocked`
- 当前 system/integration coverage / proof 是否已经足以支撑解冻
- `WorkflowContext` 与 `DomainTransitionPolicy` 是否还需要补字段
- public event 的 coverage transition 语义是否需要进一步 schema 化

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，也不把 adapter 提升为跨 domain 下一跳裁决者。

## 2. 本轮正式结论

### 2.1 Freeze Decision

本轮建议：

- `design_block_design -> run_simulation` 进入默认 graph

但进入 graph 的含义仅为：

- orchestration 允许正式评估这条边
- workflow 可以基于正式 policy 生成 `ActionProposal`
- 该边不再被默认视为“架构上禁止”

它不等于：

- 默认 `auto_execute`
- 任何 block design 变更都应自动回流 simulation

### 2.2 Default Disposition

本轮建议的默认 disposition：

- `requires_confirmation`

原因：

- 当前 system/integration coverage proof 已经从“弱语义约定”提升为“正式对象 + 可审计 gaps + workflow 可消费 ref”
- 这已经足以支撑“是否值得回流 simulation”的正式裁决
- 但还不足以把 system-level functional revalidation 普遍下放为默认自动执行

### 2.3 当前 system-level coverage / proof 是否足以支撑解冻

本轮判断：

- 足以支撑“解冻进入默认 graph”
- 足以支撑“confirmation-first 的正式裁决”
- 仍不足以支撑“大范围默认 auto_execute”

换句话说，当前能力已经足够让这条边从 `blocked` 升级为“正式可评估、默认需确认”的边，但还不能把 system-level simulation revalidation 视为常规低风险动作。

## 3. 解冻判断依据

## 3.1 相比上一轮的实质变化

上一轮未解冻的核心原因之一，是 system/integration 级 coverage 证明不足。当前这个前提已经实质改变：

- toolchain 已能正式产出 `simulation_context_inventory`
- 已能正式产出 `coverage_inventory`
- 已能正式产出 `coverage_proof`
- 已能产出 `block_design_refs`
- 已能产出 `interface_surface_refs`
- 已能产出 `functional_surface_refs`
- 已能产出 `system_scope_notes`

同时，这些对象已经具备以下价值：

- 有正式对象形状
- 有 conservative `proof_strength`
- 有可审计 `gaps`
- 有 workflow 可直接消费的 refs
- 能表达 integration/system scope，而不是只停留在 unit-level simulation

## 3.2 当前仍然存在的边界

即使已经解冻进入默认 graph，仍然必须保留以下保守判断：

- `CoverageProof` 仍不是 topology-aware 的精确修改证明
- 多 testbench 选择仍未完全统一
- user-authored oracle / stimulus 的语义仍无法完全自动验证
- system contract 仍然可能只达到“最低可信边界”，而不是“完全可替代人工判断”

因此本轮结论不是“system-level proof 已经足够强，可以默认自动跑”，而是“system-level proof 已经足够强，可以正式纳入 graph 并由 policy 做 confirmation-first 裁决”。

## 4. 正式风险边界

## 4.1 `auto_execute`

仅在以下条件同时满足时，允许 `auto_execute`：

- 命中正式 policy 边 `design_block_design -> run_simulation`
- `DesignDelta.target_domain = design_block_design`
- `DesignDelta` 已成功落地，且 provenance 明确 `functional_impact=true`
- 变更类型属于低风险内部改动，例如：
  - `connect`
  - `configure`
  - `update`
  - `insert`
- 变更仍处于 AI-managed block design 范围内
- 不涉及以下高风险系统级变更：
  - external interface export / removal
  - address map change
  - exported clock / reset contract change
  - major topology rewrite
- 存在 `CoverageInventory`
- 存在至少一份 `CoverageProof`
- `CoverageProof.coverage_scope` 为：
  - `integration_testbench`
  - 或 `system_testbench`
- `CoverageProof.proof_strength = strong`
- `CoverageProof.target_object_refs` 能与当前 block design 或其 functional/interface surface 稳定对齐
- `CoverageProof.gaps` 不包含 policy 定义的 blocked gap
- 可复用现有 testbench / oracle / stimulus 映射
- 不需要生成新的持久化测试资产
- 不需要修改用户已有测试资产
- `WorkflowContext.post_design_functional_policy_ref` 未禁止自动 functional revalidation
- 风险级别不高于 `L1`

本轮解释：

- 允许 `auto_execute`，但条件极窄
- 这是一条“可自动但默认不自动”的 graph 边

## 4.2 `requires_confirmation`

以下情况必须 `requires_confirmation`：

- 当前命中该 graph 边，但未达到 `auto_execute` 全部条件
- `CoverageProof.proof_strength = moderate`
- `coverage_scope = integration_testbench` 或 `system_testbench`，但 gaps 仍存在可解释的不确定性
- 存在多个可复用 testbench，且需要在 integration/system 入口之间做选择
- oracle / expected behavior / stimulus 存在，但仍主要是 adapter 推导而不是已验证用户资产
- block design 改动触及以下对象之一，但 proof 尚未失效：
  - interconnect fabric
  - reset sequencing
  - internal clock routing
  - integration stitching
  - system orchestration glue
- 需要人工确认本次回流 simulation 的目标是：
  - integration revalidation
  - 或 system-level revalidation
- 风险级别达到 `L2` 或 `L3`

本轮的默认路径就是这里。

## 4.3 `requires_user_input`

以下情况必须 `requires_user_input`：

- 缺少可复用 testbench
- 缺少 `expected_behavior_ref`
- 缺少 `stimulus_mapping_ref`
- 缺少从 block design delta 到 `functional_surface_refs` 的稳定映射
- 可用 testbench 不止一个，但 workflow / policy 中没有默认优先级
- 用户没有给出 system-level expected behavior 的最低成功标准
- `CoverageProof` 存在，但 `gaps` 指向缺少关键输入而不是高风险确认

## 4.4 `blocked`

以下情况仍必须 `blocked`：

- policy graph 中没有这条边
- 没有合格的 `DesignDelta`
- `functional_impact=false` 且无任何 functional revalidation 信号
- 没有 `CoverageInventory`
- 没有 `CoverageProof`
- `CoverageProof.proof_strength = weak`
- `CoverageProof.coverage_scope` 仅为：
  - `target_object`
  - `interface_surface`
  - `unit_testbench`
- `CoverageProof.gaps` 命中 blocked gap
- 变更超出当前 proof 能覆盖的系统边界，例如：
  - address map 重构
  - external interface contract 重定义
  - multi-BD ownership 无法判定
  - system contract 明显失效
- 当前 workflow policy 明确禁止 system-level functional revalidation

## 5. Coverage Sufficiency Rule

## 5.1 已足够稳定、可直接用于风险裁决的部分

当前以下信息已经足够稳定，可直接进入正式裁决：

- `CoverageInventory.supported_scopes`
- `CoverageInventory.default_testbench_ref`
- `CoverageProof.coverage_scope`
- `CoverageProof.proof_strength`
- `CoverageProof.testbench_ref`
- `CoverageProof.expected_behavior_ref`
- `CoverageProof.stimulus_mapping_ref`
- `CoverageProof.target_object_refs`
- `CoverageProof.gaps`
- toolchain companion fields：
  - `block_design_refs`
  - `interface_surface_refs`
  - `functional_surface_refs`
  - `system_scope_notes`

## 5.2 已足够支撑的最低可信边界

当前这套对象已经足以支撑以下“最低可信边界”：

- integration/system-level functional revalidation 是否有意义
- 当前 revalidation 是否存在可复用入口
- expected behavior / oracle / stimulus 是否至少达到了可审计引用级别
- workflow 是否应进入 confirmation、补输入或阻断

## 5.3 仍不足以直接替代人工判断的部分

当前仍不足以直接放开默认自动执行的部分：

- 复杂 system contract 的完整正确性证明
- 多子系统协同语义的完备覆盖
- 多 testbench 竞争情况下的最优入口选择
- user-authored oracle / stimulus 的深语义正确性

## 6. `ActionProposal` 表达规则

本轮不新增 `ActionProposal` 正式 schema 字段，但冻结以下 follow-up 语义：

- `action_type = run_simulation`
- `target_domain = simulation`
- `follow_up_class = post_design_functional_revalidation`
- `trigger_kind = design_delta`

`input_refs` 至少应包含：

- trigger `DesignDelta` ref
- `CoverageInventory` ref
- `CoverageProof` ref
- selected `testbench_ref`
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `policy_ref`

`design_delta_preview` 对这类 follow-up 的表达应是：

- re-run existing integration/system simulation entrypoint
- reuse existing oracle / stimulus mapping
- do not mutate user-owned test assets unless separately confirmed

`expected_outputs` 至少应声明：

- 新的 simulation evidence
- 可选的 replay classification
- 新的 coverage consumption audit

## 7. `WorkflowContext` 与 `DomainTransitionPolicy` 的新增边界

## 7.1 `WorkflowContext`

本轮结论：

- 不需要再新增新的必填顶层字段

原因：

- 现有 ref 级字段已经足够承载 post-design simulation reentry 的正式裁决：
  - `simulation_context_inventory_ref`
  - `coverage_inventory_ref`
  - `coverage_proof_refs`
  - `last_post_design_simulation_ref`
  - `post_design_functional_policy_ref`
  - `simulation_reentry_priority`

本轮不建议把以下 toolchain companion 字段直接提升为 `WorkflowContext` 正式字段：

- `block_design_refs`
- `interface_surface_refs`
- `functional_surface_refs`
- `system_scope_notes`

原因：

- 它们当前更适合作为 coverage object 或 adapter companion payload 的派生信息
- 现在直接固化到 `WorkflowContext`，会过早绑定实现细节

## 7.2 `DomainTransitionPolicy`

本轮结论：

- 需要补强 `DomainTransitionPolicy.coverage_requirements`

新增建议字段：

- `require_target_object_alignment`
- `allowed_gap_codes`
- `confirmation_gap_codes`
- `blocked_gap_codes`

作用：

- 把“哪些 gaps 仍允许进入 confirmation”
- “哪些 gaps 必须直接 blocked”
- “是否要求 proof 与 block design / functional surface 精确对齐”

从语义约定提升到正式 policy 边界。

## 8. Public Event Projection

本轮结论：

- public event 的 coverage transition 语义继续保持语义冻结即可

仍建议稳定使用：

- `extensions.transition.coverage_scope`
- `extensions.transition.coverage_assessment_ref`
- `extensions.transition.used_testbench_ref`

但本轮不建议把这些字段升级为显式 public schema。

原因：

- 当前 public 需要的是“解释为什么发生这次回流”
- 不是把 system-level coverage 裁决细节直接固化进 public surface

## 9. 对默认 graph 的更新建议

本轮建议将以下边纳入默认 `DomainTransitionPolicyGraph`：

- `design_block_design -> run_simulation`

但冻结为：

- graph-enabled
- confirmation-first
- narrow auto-execute

这与 `design_ip -> run_simulation` 的边界不同：

- `design_ip -> run_simulation` 是默认 graph 中的低风险 revalidation 边
- `design_block_design -> run_simulation` 是默认 graph 中的 system/integration confirmation-first 边

## 10. 本轮架构结论

- `design_block_design -> run_simulation` 本轮建议解冻并进入默认 graph
- 当前 system-level coverage / proof 已足以支撑解冻，但不足以支撑广泛默认自动执行
- 该边默认 disposition 应为 `requires_confirmation`
- 只有极窄、strong proof、复用既有 testbench/oracle/stimulus、且无系统外部副作用的场景才允许 `auto_execute`
- `WorkflowContext` 本轮不再新增字段
- `DomainTransitionPolicy` 应新增 gap 裁决与 target alignment 字段
- public event coverage transition 语义继续保持语义冻结即可


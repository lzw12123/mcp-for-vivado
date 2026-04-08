# FPGA MCP v2 Phase-3 Authored-Content Referent Freeze Boundary Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 第四主线 `user-authored oracle / stimulus authored-content referent freeze` 的边界、冻结面和推荐启动顺序。

本文档回答以下问题：

- 什么叫 `expected_behavior_ref` / `stimulus_mapping_ref` 的 referent freeze 完成
- 哪些 referent 语义可以先冻结
- 哪些内容仍不应过早 public/schema 化
- 这条主线会先改善哪些 confirmation-first 路径
- phase-3 第四主线建议先启动哪些角色

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为当前已有 semantic / contract / ref 字段就直接把 referent 语义上提为 public schema，也不把 parser / adapter / normalization 实现细节先行冻结成 public contract。

## 2. 本轮正式结论

### 2.1 Fourth-Line Decision

phase-3 第四主线正式建议为：

- `user-authored oracle / stimulus authored-content referent freeze`

这条主线的第一轮目标，是冻结 `expected_behavior_ref` / `stimulus_mapping_ref` 背后“它究竟指向什么”的最小 referent 语义，而不是立刻把这两个 ref 自身升级为 public schema。

### 2.2 What Counts As Referent Freeze Completed

只有当以下条件同时成立时，才算 referent freeze 完成到可冻结边界：

1. `expected_behavior_ref` / `stimulus_mapping_ref` 背后的目标对象可以被稳定归一化为有限 referent 类型
2. 同一个 ref 在 inventory、proof、candidate、re-entry provenance 中的 referent 解释保持一致
3. referent 语义能够稳定影响 proof / workflow disposition，而不只是充当附属 provenance

换句话说，referent freeze 完成的标志不是“有 ref 字段”，而是“ref 指向对象的身份、作用域和复用边界已经稳定”。

## 3. Freeze-Now Candidate Set

本轮建议先冻结以下 referent 语义，但它们优先属于 internal/orchestration upstream model，而不是 public schema。

### 3.1 Referent Identity

- `referent_kind`
  - `oracle_asset`
  - `stimulus_asset`
- `referent_origin`
  - `user_authored`
  - `inventory_registered`
  - `proof_selected`
  - `candidate_selected`

### 3.2 Referent Scope

- `referent_scope`
  - `unit`
  - `integration`
  - `system`
- `referent_surface_refs`
  - 指向该 referent 实际作用的 functional / interface surface

### 3.3 Referent Reuse Semantics

- `referent_reuse_mode`
  - `direct_reuse`
  - `proof_pinned_reuse`
  - `candidate_reuse`
  - `compatibility_reuse`
- `referent_stability`
  - `stable`
  - `conservative`
  - `ambiguous`
  - `invalid`

### 3.4 Referent Validation Basis

- `referent_basis_ref`
  - 指向本次 referent freeze 的可审计依据
- `referent_gap_codes`
  - 稳定表达为什么当前仍是 `conservative`、`ambiguous` 或 `invalid`

这些语义一旦冻结，workflow 才能稳定判断：

- `expected_behavior_ref` / `stimulus_mapping_ref` 是否真的指向同一类可复用 authored-content 资产
- proof / candidate 复用的是同一个 referent，还是只是同名但不同语义的对象
- 后续是否具备把这两个 ref 从 semantic-freeze 推向 public freeze 的上游条件

## 4. Keep-Semantic-Freeze Set

本轮以下内容继续保持 semantic-freeze，不进入显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- referent 级 provenance 的公开路径
- referent 与 semantic atom 的细粒度映射结果

### 4.1 When `expected_behavior_ref` / `stimulus_mapping_ref` Can Leave Semantic-Freeze

只有在以下条件同时满足后，这两个 ref 才适合脱离 semantic-freeze：

1. referent identity / scope / reuse 语义已经稳定，不再依赖路径命名或私有 normalization
2. referent 语义已被 proof、workflow、candidate arbitration 一致消费
3. referent 与 contract validation、semantic validation 之间的层次关系已经固定，不再存在冲突解释
4. `design_ip -> run_simulation` 与 `design_block_design -> run_simulation` 两类路径都已经验证过相同 referent 边界

在这些条件满足前，把两个 ref 提升为显式 public schema 仍会过早锁死 authored-content 的解释模型。

## 5. Keep-Companion / Keep-Internal Set

以下内容继续保持 companion 或 internal，不进入本轮冻结面：

- authored-content 原始路径发现规则
- parser / adapter 的 normalization trace
- file-format-specific metadata
- AST / IR / raw diagnostics
- referent merge trace
- referent ranking provenance
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`

原因是这些内容仍强依赖实现细节，不具备跨工具链、跨格式、跨阶段的长期稳定意义。

## 6. 对 Coverage Proof 的影响边界

这条主线首先改善 `CoverageProof` 对 authored-content 资产身份的可信度。

冻结后的 referent 语义应至少稳定支撑：

- `CoverageProof` 中 proof-selected 的 oracle/stimulus 不再只是“某个 ref”，而是可被判定为同一 referent family
- proof strength 可受 referent stability 影响，而不只受 contract/semantic validation 影响
- `referent_gap_codes` 可补充进入 proof sufficiency 裁决，尤其是在 referent scope 不匹配、reuse mode 不稳定、referent 身份冲突时

本轮仍不建议把完整 referent 对象直接内嵌进 `CoverageProof` 显式 schema。

## 7. 对 Simulation Revalidation 的影响边界

这条主线优先改善以下 confirmation-first 路径：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

改善方式是：

- 当前只是“语义大致成立”的 ref 复用，可以进一步区分为：
  - 指向稳定 referent 的复用
  - 指向 conservative referent 的复用
  - referent 身份仍不稳定或冲突的复用
- 这会进一步稳定：
  - `requires_confirmation`
  - `requires_user_input`
  - `blocked`

本轮不建议因此自动放宽所有 design->simulation 边界，只建议把“ref 背后的 referent 是否稳定”纳入正式裁决面。

## 8. 对 Public Event / Public Schema 的影响边界

本轮建议仍不扩大 public schema。

正式结论：

- 不新增新的 public event type
- 不新增新的 public MCP 方法
- 不把 referent 语义上提为显式 public schema
- 继续沿用 `extensions.transition.*` 作为兼容边界

原因是当前 public client 仍不需要理解 referent 模型本身；它只需要稳定的 workflow 行为和未来可扩展的 provenance 路径。

## 9. 对 Workflow Disposition 的影响边界

冻结后的 referent 语义应至少稳定影响以下 disposition：

- `auto_execute`
  - 仅当 referent 被判定为 `stable`，且 reuse mode 与当前 proof / candidate 复用边界一致时，才可能支持更稳的窄范围自动执行
- `requires_confirmation`
  - referent 已可用，但 reuse mode 为 `proof_pinned_reuse`、`candidate_reuse` 或 `compatibility_reuse`
- `requires_user_input`
  - 同一 ref 在多个 authored-content 对象间存在 referent 冲突，无法选出稳定 referent
- `blocked`
  - referent scope 与当前 revalidation 目标明确冲突，或 referent 身份本身被判为 `invalid`

## 10. 推荐启动顺序

phase-3 第四主线建议按以下顺序启动角色：

1. 工具链 / referent normalization 线程
   - 先收敛 authored-content referent 的最小 identity / scope / reuse 语义。
2. 流程与编排线程
   - 再把 `referent_stability` / `referent_gap_codes` 纳入 proof consumption 和 disposition 裁决。
3. 仿真 / testbench 策略线程
   - 在 referent 语义稳定后，再评审它如何影响 oracle/stimulus winner 选择与复用策略。
4. MCP / public schema 线程
   - 最后再单独评审 `expected_behavior_ref` / `stimulus_mapping_ref` 是否适合脱离 semantic-freeze。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- referent 语义的 public 暴露
- referent provenance 的细粒度 public 暴露
- normalization / merge / ranking 的实现细节冻结
- 更复杂的 referent equivalence 模型

## 12. PM 仍需最终拍板的事项

- 是否接受本轮只冻结 referent identity / scope / reuse 语义，而不冻结 normalization 细节
- 是否接受 freeze-now candidate set 以：
  - `referent_kind`
  - `referent_origin`
  - `referent_scope`
  - `referent_surface_refs`
  - `referent_reuse_mode`
  - `referent_stability`
  - `referent_basis_ref`
  - `referent_gap_codes`
  为核心
- 是否接受 phase-3 第四主线的推荐启动顺序为：
  - 工具链 / referent normalization
  - 流程与编排
  - 仿真 / testbench 策略
  - MCP / public schema

## 13. 本轮架构结论

- phase-3 第四主线正式建议是 `user-authored oracle / stimulus authored-content referent freeze`
- 本轮先冻结可消费的 referent 语义，不直接扩大 public schema
- `expected_behavior_ref`、`stimulus_mapping_ref` 以及 referent 级 provenance 仍保持 semantic-freeze
- 这条主线优先改善 `design_ip -> run_simulation` 和 `design_block_design -> run_simulation` 的 confirmation-first 稳定性

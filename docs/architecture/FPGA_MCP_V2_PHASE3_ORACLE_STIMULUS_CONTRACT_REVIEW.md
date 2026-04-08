# FPGA MCP v2 Phase-3 Oracle / Stimulus Contract Validation Boundary Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 下一条主线 `user-authored oracle / stimulus contract validation` 的边界、冻结面和推荐启动顺序。

本文档回答以下问题：

- `expected_behavior_ref` 和 `stimulus_mapping_ref` 何时可以脱离 semantic-freeze
- user-authored oracle / stimulus contract 至少要先冻结哪些语义
- 哪些内容仍不应过早上提为 public/schema
- 这条主线会先改善哪些 confirmation-first 路径
- phase-3 第二主线建议先启动哪些角色

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为已有 ref 字段就直接把 oracle/stimulus 全量上提到 public schema，也不跳过当前 `extensions.transition.*` 的兼容边界。

## 2. 本轮正式结论

### 2.1 Next-Line Decision

phase-3 下一条主线正式建议为：

- `user-authored oracle / stimulus contract validation`

这条主线的第一轮目标不是直接做 public schema 扩张，而是先冻结“用户自定义 oracle / stimulus contract 何时算稳定可消费”的内部和 orchestration 侧边界。

### 2.2 Freeze Boundary Decision

本轮建议冻结的不是 oracle/stimulus 内容本身，而是：

- contract ref 的解析与绑定语义
- contract validation 的结果分类
- validation 结果对 `CoverageProof`、simulation revalidation 和 workflow disposition 的影响边界

本轮不建议直接冻结：

- oracle 内容级语义
- stimulus 内容级语义
- public event 下的 `expected_behavior_ref`
- public event 下的 `stimulus_mapping_ref`

## 3. Freeze-Now Candidate Set

本轮建议先冻结以下 contract validation 语义，但它们优先属于 orchestration/internal contract，而不是 public surface。

### 3.1 Contract Identity Semantics

- `contract_kind`
  - `oracle`
  - `stimulus`
- `contract_source`
  - `user_authored`
  - `workflow_derived`
  - `adapter_reported`
- `contract_scope`
  - `unit`
  - `integration`
  - `system`

### 3.2 Contract Binding Semantics

- `binding_mode`
  - `explicit_user_binding`
  - `proof_pinned`
  - `inventory_singleton`
  - `candidate_selected`
  - `compatibility_fallback`

### 3.3 Validation Result Semantics

- `validation_status`
  - `validated`
  - `conservative`
  - `ambiguous`
  - `invalid`
- `validation_basis_ref`
  - 指向本次 validation 使用的可审计依据
- `validation_gap_codes`
  - 稳定表达为什么仍是 conservative / ambiguous / invalid

这些语义一旦冻结，workflow 才能稳定判断：

- contract 是否足以支持 `CoverageProof`
- contract 是否足以支持 post-design functional revalidation
- disposition 应停在 `auto_execute`、`requires_confirmation`、`requires_user_input` 还是 `blocked`

## 4. Keep-Semantic-Freeze Set

本轮以下字段继续保持 semantic-freeze，不进入显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因不是这两个 ref 不重要，而是它们背后的 contract 含义还没有完成本轮主线冻结。

### 4.1 When They Can Leave Semantic-Freeze

只有在以下条件同时满足后，这两个 ref 才适合脱离 semantic-freeze：

1. `contract_kind / contract_source / contract_scope / binding_mode` 已形成稳定解释模型
2. `validation_status / validation_basis_ref / validation_gap_codes` 已被 workflow 和 proof 稳定消费
3. 同一个 ref 在 proof、simulation candidate、inventory、transition provenance 中不再存在多种相互冲突的解释
4. user-authored oracle / stimulus 对 IP 和 block-design revalidation 都已经形成稳定边界，而不是只在单一路径可用

在这些条件满足前，把这两个 ref 上提到显式 public schema 会过早锁死仍在演进中的 contract 语义。

## 5. Keep-Companion / Keep-Internal Set

以下内容继续保持 companion 或 internal，不进入本轮冻结面：

- oracle 文件内容解析结果
- stimulus 文件内容解析结果
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`
- 解析器特定 trace / AST / format adapter details
- candidate ranking provenance
- contract derivation trace
- file-format-specific metadata

这些内容虽然会参与实现，但目前稳定性和跨格式一致性都不足，不能先行冻结成长期契约。

## 6. 对 Coverage Proof 的影响边界

这条主线首先影响 `CoverageProof` 的可信度，而不是先影响 public schema。

冻结后的 contract validation 应至少能稳定支撑：

- `proof_source` 中 user-authored contract 的可信来源识别
- `proof_strength` 不再只依赖 inventory / topology / reuse，还能显式受 contract validation 结果影响
- `validation_gap_codes` 可以补充进入 proof sufficiency 裁决，而不是只停留在 hint 级 companion

但本轮不建议把 contract validation 的全部细节内嵌进 `CoverageProof` 显式 schema；优先保持 ref-first 和 result-first 的消费方式。

## 7. 对 Simulation Revalidation 的影响边界

这条主线优先改善以下 confirmation-first 路径：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

改善方式是：

- 当 testbench 已稳定，但 oracle/stimulus 仍来自弱 fallback 时，workflow 可以更稳定地区分：
  - `requires_confirmation`
  - `requires_user_input`
  - `blocked`
- 当 user-authored contract 已被验证为 `validated` 且绑定明确时，窄范围 `auto_execute` 的裁决基础会更稳

本轮不建议据此自动放宽所有 design->simulation 边界，只建议先把“contract 是否足够可信”纳入正式裁决面。

## 8. 对 Public Event / Public Schema 的影响边界

本轮建议：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

继续保留在 `extensions.transition.*` 的 semantic-freeze 语义层，不进入显式 public schema。

原因：

- public client 现在还不需要理解 user-authored contract 的全部稳定语义
- 一旦显式 schema 化，后续 contract model 调整会直接变成 public compatibility 负担

因此，本轮对 public side 的正式结论是：

- 不新增新的 public event type
- 不新增新的 public MCP 方法
- 不扩大 `extensions.transition.*` 的显式 freeze-now 子集

## 9. 对 Workflow Disposition 的影响边界

冻结后的 contract validation 应至少稳定影响以下四类 disposition：

- `auto_execute`
  - 仅当 contract validation 为 `validated`，且 binding 明确、scope 对齐、无阻断 gap 时才可能缩窄放行
- `requires_confirmation`
  - contract 已可用，但仍存在 conservative gap、binding 依赖 proof/candidate arbitration、或 user-authored contract 的作用域仍偏宽
- `requires_user_input`
  - 多个 user-authored contract 可选但无稳定 winner，或用户 contract 虽存在但缺少足够 binding 信息
- `blocked`
  - contract validation 为 `invalid`，或 contract scope 与当前 revalidation 目标明确不匹配

## 10. 推荐启动顺序

phase-3 第二主线建议按以下顺序启动角色：

1. 工具链 / contract validation 线程
   - 先收敛 user-authored oracle / stimulus 的最小稳定验证结果模型。
2. 流程与编排线程
   - 再把 `validation_status` / `validation_gap_codes` 纳入 proof consumption 和 disposition 裁决。
3. 仿真 / testbench 策略线程
   - 在 contract validation 稳定后，再收敛 proof、testbench、oracle、stimulus 的联动选取边界。
4. MCP / public schema 线程
   - 最后再单独评审 `expected_behavior_ref` / `stimulus_mapping_ref` 是否适合脱离 semantic-freeze。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- user-authored oracle 内容级语义验证
- user-authored stimulus 内容级语义验证
- 跨格式 parser 行为统一
- contract provenance 的细粒度 public 暴露

## 12. PM 仍需最终拍板的事项

- 是否接受本轮只冻结 contract validation 边界，而不冻结 ref 本身的 public schema
- 是否接受 freeze-now candidate set 以：
  - `contract_kind`
  - `contract_source`
  - `contract_scope`
  - `binding_mode`
  - `validation_status`
  - `validation_basis_ref`
  - `validation_gap_codes`
  为核心
- 是否接受 phase-3 第二主线的推荐启动顺序为：
  - 工具链 / contract validation
  - 流程与编排
  - 仿真 / testbench 策略
  - MCP / public schema

## 13. 本轮架构结论

- phase-3 下一条主线正式建议是 `user-authored oracle / stimulus contract validation`
- 本轮先冻结 contract validation 的内部与 orchestration 消费语义，不直接扩大 public schema
- `expected_behavior_ref` 和 `stimulus_mapping_ref` 仍保持 semantic-freeze
- 这条主线优先改善 `design_ip -> run_simulation` 与 `design_block_design -> run_simulation` 的 confirmation-first 稳定性

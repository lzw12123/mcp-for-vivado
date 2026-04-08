# FPGA MCP v2 Phase-3 Oracle / Stimulus Semantic Validation Boundary Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 第三主线 `user-authored oracle / stimulus 内容级 semantic validation` 的边界、冻结面和推荐启动顺序。

本文档回答以下问题：

- 什么叫“oracle / stimulus 内容级 semantic validation”完成
- 哪些内容级语义可以先冻结
- 哪些内容仍不应过早 public/schema 化
- 这条主线会先改善哪些 confirmation-first 路径
- phase-3 第三主线建议先启动哪些角色

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为已有 contract ref/validation 就直接把内容级语义上提为 public schema，也不把 parser/adapter 实现细节先行冻结成 public contract。

## 2. 本轮正式结论

### 2.1 Third-Line Decision

phase-3 第三主线正式建议为：

- `user-authored oracle / stimulus 内容级 semantic validation`

这条主线的第一轮目标不是冻结文件格式或 parser 细节，而是冻结“哪些内容级语义原子已经足够稳定，可被 proof、workflow 和 simulation revalidation 正式消费”。

### 2.2 What Counts As “Semantic Validation Completed”

只有当以下三类条件同时成立时，才算“内容级 semantic validation”完成到可冻结边界：

1. user-authored oracle / stimulus 可被稳定归一化为一组有限的语义原子
2. 这些语义原子可以跨 proof、workflow、simulation candidate 一致消费，不再依赖某个 parser 的私有解释
3. validation 结果能够稳定改变 disposition，而不只是补充 trace 或 hint

换句话说，这条主线完成的标志不是“能解析文件”，而是“能产出稳定、可裁决、可复用的内容语义”。

## 3. Freeze-Now Candidate Set

本轮建议先冻结以下内容级语义，但它们优先属于 internal/orchestration contract，不进入 public schema。

### 3.1 Oracle Semantic Atoms

- `oracle_semantic_class`
  - `exact_match`
  - `predicate_check`
  - `scoreboard_compare`
  - `protocol_rule_check`
- `oracle_observation_scope`
  - 指向 oracle 实际观测的功能面或接口面
- `oracle_strictness`
  - `strict`
  - `tolerant`
  - `advisory`

### 3.2 Stimulus Semantic Atoms

- `stimulus_semantic_class`
  - `vector_replay`
  - `transaction_sequence`
  - `scenario_trigger`
  - `traffic_profile`
- `stimulus_drive_scope`
  - 指向 stimulus 实际驱动的功能面或接口面
- `stimulus_determinism`
  - `deterministic`
  - `bounded_nondeterministic`
  - `environment_dependent`

### 3.3 Shared Semantic Validation Result

- `semantic_validation_status`
  - `validated`
  - `conservative`
  - `ambiguous`
  - `invalid`
- `semantic_basis_ref`
  - 指向本次语义归一化所依赖的可审计依据
- `semantic_gap_codes`
  - 稳定表达为什么当前仍是 `conservative`、`ambiguous` 或 `invalid`

这些语义原子一旦冻结，workflow 才能稳定判断：

- user-authored oracle/stimulus 是否真的与当前 testbench / target / follow-up 语义对齐
- 当前 contract 是否足以支撑更强的 proof
- 当前 revalidation 是否仍应停留在 `requires_confirmation`

## 4. Keep-Semantic-Freeze Set

本轮以下内容继续保持 semantic-freeze，不进入显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- oracle / stimulus 的内容级 provenance ref
- 内容级 semantic validation 的细粒度结果对象路径

### 4.1 When `expected_behavior_ref` / `stimulus_mapping_ref` Can Move Forward

只有在以下条件同时满足后，这两个 ref 才适合脱离 semantic-freeze：

1. 内容级 semantic atom 已稳定，不再依赖格式特定解释
2. `semantic_validation_status / semantic_basis_ref / semantic_gap_codes` 已被 workflow 和 proof 一致消费
3. 同一个 ref 在 contract validation、content validation、proof consumption、transition provenance 中不再有冲突解释
4. IP 与 block-design 两类 revalidation 都已经验证过相同的语义消费边界

在这些条件满足前，上提这两个 ref 仍会过早锁死仍在演进中的 authored-content 语义。

## 5. Keep-Companion / Keep-Internal Set

以下内容继续保持 companion 或 internal，不进入本轮冻结面：

- parser AST / IR
- file-format-specific grammar 节点
- raw parser diagnostics
- parser confidence trace
- normalization trace
- user-authored file excerpt payload
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`
- candidate ranking provenance
- adapter 私有解析策略

原因是这些内容仍强依赖 parser/format 实现细节，还不具备跨工具链、跨格式的稳定意义。

## 6. 对 Coverage Proof 的影响边界

这条主线首先改善 `CoverageProof` 的内容可信度，而不是先扩大 public schema。

冻结后的 semantic validation 应至少稳定支撑：

- `proof_strength` 可受内容级 semantic validation 结果影响，而不只看 contract 存在与否
- `proof_source` 中 user-authored contract 的强弱不再只依赖 binding，也能受内容级语义对齐影响
- `semantic_gap_codes` 可进入 proof sufficiency 裁决，尤其是观测面不匹配、驱动面不匹配、strictness/determinism 不足等场景

本轮仍不建议把完整 semantic object 内嵌进 `CoverageProof` 显式 schema；优先保持 result-first、ref-first 的消费边界。

## 7. 对 Simulation Revalidation 的影响边界

这条主线优先改善以下 confirmation-first 路径：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

改善方式是：

- 当前只是“contract 存在且绑定明确”的路径，可以进一步区分为：
  - 内容级语义真正对齐
  - 内容级语义只部分对齐
  - 内容级语义虽然存在但不足以裁决
- 这会使 `requires_confirmation`、`requires_user_input`、`blocked` 的边界更稳定
- 只有在内容级语义被验证为 `validated` 且与 target/testbench/surface 对齐时，窄范围 `auto_execute` 才有更稳的依据

本轮不建议因此自动放宽所有 design->simulation 边界，只建议把“内容语义是否真的成立”纳入正式裁决面。

## 8. 对 Public Event / Public Schema 的影响边界

本轮建议仍不扩大 public schema。

正式结论：

- 不新增新的 public event type
- 不新增新的 public MCP 方法
- 不把内容级 semantic atom 上提为显式 public schema
- 不扩大 `extensions.transition.*` 的显式 freeze-now 子集

原因是 public client 当前并不需要理解 parser 级或内容级语义结构；它需要的是稳定的 workflow 行为，而不是过早暴露 authored-content 的内部模型。

## 9. 对 Workflow Disposition 的影响边界

冻结后的内容级 semantic validation 应至少稳定影响以下 disposition：

- `auto_execute`
  - 仅当 content semantic validation 为 `validated`，且观测面/驱动面与当前 target 对齐，strictness/determinism 满足当前边界时，才可能缩窄放行
- `requires_confirmation`
  - 内容级语义可用，但 strictness 为 `tolerant` 或 stimulus 仍是 `bounded_nondeterministic`
- `requires_user_input`
  - authored 内容存在，但同一 testbench 或目标面上存在多个等价语义解释，无法选出稳定 winner
- `blocked`
  - oracle 观测面与 target 明确不匹配，或 stimulus 驱动面与当前 revalidation 目标明确冲突

## 10. 推荐启动顺序

phase-3 第三主线建议按以下顺序启动角色：

1. 工具链 / semantic parser 线程
   - 先收敛可跨格式复用的最小 semantic atom 和 validation result。
2. 流程与编排线程
   - 再把 `semantic_validation_status` / `semantic_gap_codes` 纳入 proof consumption 和 disposition 裁决。
3. 仿真 / testbench 策略线程
   - 在内容级语义稳定后，再评审它如何影响 multi-testbench / oracle / stimulus winner 选择。
4. MCP / public schema 线程
   - 最后再单独评审 `expected_behavior_ref` / `stimulus_mapping_ref` 是否适合脱离 semantic-freeze。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- 内容级 semantic atom 的 public 暴露
- parser/adapter 细粒度行为统一
- authored-content provenance 的 public 细粒度暴露
- 更复杂的跨格式 normalization 完整模型

## 12. PM 仍需最终拍板的事项

- 是否接受本轮只冻结“内容级语义原子 + semantic validation 结果边界”，而不冻结 parser/format 细节
- 是否接受 freeze-now candidate set 以：
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_status`
  - `semantic_basis_ref`
  - `semantic_gap_codes`
  为核心
- 是否接受 phase-3 第三主线的推荐启动顺序为：
  - 工具链 / semantic parser
  - 流程与编排
  - 仿真 / testbench 策略
  - MCP / public schema

## 13. 本轮架构结论

- phase-3 第三主线正式建议是 `user-authored oracle / stimulus 内容级 semantic validation`
- 本轮先冻结可消费的内容级语义原子和 validation 结果边界，不直接扩大 public schema
- `expected_behavior_ref`、`stimulus_mapping_ref` 以及更细粒度 semantic provenance 仍保持 semantic-freeze
- 这条主线优先改善 `design_ip -> run_simulation` 和 `design_block_design -> run_simulation` 的 confirmation-first 稳定性

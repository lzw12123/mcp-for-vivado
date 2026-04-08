# FPGA MCP v2 Phase-3 Authored-Content Refs Public Referent Freeze Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 第五主线 `authored-content refs public referent freeze review` 的边界、冻结面和推荐启动顺序。

本文档回答以下问题：

- 什么叫 `expected_behavior_ref` / `stimulus_mapping_ref` 脱离 semantic-freeze 的条件满足
- 哪些 authored-content referent 语义可以进入 public freeze 候选
- 哪些内容仍不应过早 public/schema 化
- 这条主线会先改善哪些 confirmation-first 路径
- phase-3 第五主线建议先启动哪些角色

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为当前已有 referent / semantic / contract 字段就直接把它们上提为 public schema，也不把 normalization / merge / ranking 实现细节先行冻结成 public contract。

## 2. 本轮正式结论

### 2.1 Fifth-Line Decision

phase-3 第五主线正式建议为：

- `authored-content refs public referent freeze review`

这条主线的目标不是直接宣布 `expected_behavior_ref` / `stimulus_mapping_ref` 已 public freeze，而是先冻结它们进入 public freeze review 的准入边界和 freeze-now 候选集。

### 2.2 What Counts As “Ready To Leave Semantic-Freeze”

只有当以下条件同时满足时，`expected_behavior_ref` / `stimulus_mapping_ref` 才算具备脱离 semantic-freeze 的前提：

1. ref 背后的 referent identity / scope / reuse 语义已经稳定
2. ref 在 inventory、proof、candidate、re-entry provenance 中的 referent 解释保持一致
3. ref 的 referent 语义已被 proof、workflow、candidate arbitration 正式消费
4. 相同准入条件已同时在 `design_ip -> run_simulation` 与 `design_block_design -> run_simulation` 两类路径得到验证
5. 当前 public client 读取这两个 ref 时，不再需要依赖 parser / normalization 私有解释才能理解含义

满足这些条件，才叫“进入 public freeze review 的条件满足”；不等于本轮直接完成 public schema freeze。

## 3. Freeze-Now Candidate Set

本轮建议进入 public freeze 候选的，不是完整 referent 模型，而是能稳定解释两个 ref 背后指向对象的最小 referent 语义。

### 3.1 Candidate Referent Semantics

- `referent_scope`
  - `unit`
  - `integration`
  - `system`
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

### 3.2 Why These Are First Candidates

这三类语义最接近 public client 真正关心的问题：

- 当前 ref 指向的 authored-content 是什么级别的可复用对象
- 这个对象是直接复用还是仍依赖 proof/candidate/fallback
- 这个对象当前是否足够稳定

相比之下，`referent_origin`、`referent_basis_ref`、`referent_gap_codes` 更像 provenance / adjudication 细节，还不适合先进入 public freeze 候选。

## 4. Keep-Semantic-Freeze Set

本轮以下字段继续保持 semantic-freeze，不进入显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_kind`
- `referent_origin`
- `referent_surface_refs`
- `referent_basis_ref`
- `referent_gap_codes`

### 4.1 Why The Two Refs Still Stay Semantic-Freeze In This Round

本轮是 public referent freeze review，不是 public freeze 执行。

也就是说，本轮要先回答：

- 哪些 referent 语义已经足够稳定，能作为 public freeze 的候选基础

而不是直接回答：

- 这两个 ref 现在就要进入显式 public schema

因此，`expected_behavior_ref` / `stimulus_mapping_ref` 本轮仍保持 semantic-freeze。

## 5. Keep-Companion / Keep-Internal Set

以下内容继续保持 companion 或 internal，不进入本轮 public freeze 候选：

- normalization trace
- referent merge trace
- referent ranking provenance
- parser / adapter diagnostics
- file-format-specific referent metadata
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`

这些内容仍主要服务于实现、解释和排障，不适合成为 public client 的长期兼容承诺。

## 6. 对 Coverage Proof 的影响边界

这条主线首先影响的是：proof 如何为两个 ref 的 future public freeze 提供稳定上游依据。

冻结后的 public-review 边界应至少保证：

- proof 可以稳定表明某个 ref 当前对应的是 `stable`、`conservative`、`ambiguous` 还是 `invalid` referent
- proof 可以稳定区分 direct reuse 与 proof/candidate/fallback reuse
- proof 不需要暴露 referent 细节对象，也能为未来 public freeze 提供可信上游条件

本轮不建议因此扩大 `CoverageProof` 的显式 schema。

## 7. 对 Simulation Revalidation 的影响边界

这条主线优先改善以下 confirmation-first 路径：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

改善方式是：

- 现在不只是内部知道 ref 背后 referent 是否稳定，而是已经能回答“哪些稳定性信息未来可以安全公开”
- 这有助于后续把 confirmation-first 的原因表达得更稳定，而不是让 public side 只能看到 opaque ref

本轮不因此自动放宽任何 design->simulation 边界。

## 8. 对 Public Event / Public Schema 的影响边界

本轮正式结论：

- 不新增新的 public event type
- 不新增新的 public MCP 方法
- 不直接把 `expected_behavior_ref` / `stimulus_mapping_ref` 升级为显式 public schema
- 不直接把 referent 候选字段加入显式 public schema
- 继续沿用 `extensions.transition.*` 作为兼容边界

本轮的产出是：

- 收敛 future public freeze 的准入条件
- 收敛 freeze-now 候选集

不是：

- 立即修改 public schema

## 9. 对 Workflow Disposition 的影响边界

这条主线主要改善 disposition 的解释稳定性，而不是直接改变 disposition 规则。

它会让以下结论更稳定：

- 为什么某个 ref 对应的路径仍停在 `requires_confirmation`
- 为什么某个 ref 仍需要 `requires_user_input`
- 为什么某个 ref 对应的复用被 `blocked`

但本轮不建议因为 public review 边界更清晰，就自动放宽 `auto_execute`。

## 10. 推荐启动顺序

phase-3 第五主线建议按以下顺序启动角色：

1. MCP / public schema 评审线程
   - 先收敛“哪些 referent 语义值得进入 public freeze 候选”。
2. 流程与编排线程
   - 再把 public-review-ready 的 referent 语义和现有 disposition/provenance 解释边界对齐。
3. 工具链 / referent normalization 线程
   - 最后只针对候选集补齐必要的稳定性证明，不扩大实现面。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- `referent_origin` 的 public freeze
- `referent_basis_ref` 的 public freeze
- `referent_gap_codes` 的 public freeze
- normalization / merge / ranking 的 public 细节暴露
- referent provenance 的细粒度 public 暴露

## 12. PM 仍需最终拍板的事项

- 是否接受本轮只冻结 public freeze review 边界，而不直接执行 public schema freeze
- 是否接受 freeze-now candidate set 以：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
  为核心
- 是否接受 phase-3 第五主线的推荐启动顺序为：
  - MCP / public schema 评审
  - 流程与编排
  - 工具链 / referent normalization

## 13. 本轮架构结论

- phase-3 第五主线正式建议是 `authored-content refs public referent freeze review`
- 本轮先冻结“进入 public freeze review 的准入条件”和最小候选 referent 语义
- `expected_behavior_ref`、`stimulus_mapping_ref` 以及更细 referent provenance 仍保持 semantic-freeze
- 这条主线优先改善 `design_ip -> run_simulation` 和 `design_block_design -> run_simulation` 的 confirmation-first 解释稳定性

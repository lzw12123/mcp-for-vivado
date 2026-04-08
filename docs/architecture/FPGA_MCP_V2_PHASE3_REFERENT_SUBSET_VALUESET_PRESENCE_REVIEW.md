# FPGA MCP v2 Phase-3 Referent Candidate Subset Value-Set / Presence-Rule Freeze Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 第七主线 `authored-content referent candidate subset value-set / presence-rule freeze` 的边界、冻结面和推荐启动顺序。

本文档回答以下问题：

- `referent_scope` 是否可以做显式 value-set freeze
- `referent_reuse_mode` 是否可以做显式 value-set freeze
- `referent_stability` 是否可以做显式 value-set freeze
- 这三个字段的 presence rules 是否可以从“可选”收紧
- 哪些内容仍不应过早 public/schema 化
- 它会先改善哪些 public/client 解释稳定性

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为当前已有字段进 schema 就自动把它们强枚举或强 presence，也不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 过早冻结成 public contract。

## 2. 本轮正式结论

### 2.1 Seventh-Line Decision

phase-3 第七主线正式建议为：

- `authored-content referent candidate subset value-set / presence-rule freeze`

本轮目标是冻结已进入 public schema 的三个字段的 value-set 和 presence-rule 边界，而不是继续扩大字段范围。

### 2.2 Overall Freeze Decision

本轮建议：

- `referent_scope` 可以进入显式 value-set freeze
- `referent_reuse_mode` 可以进入显式 value-set freeze
- `referent_stability` 可以进入显式 value-set freeze
- 这三个字段本轮不建议从“可选”统一收紧为强 required

也就是说：

- 先冻结值域
- 暂不冻结更强 presence rules

## 3. Value-Set Freeze Boundary

### 3.1 `referent_scope`

建议正式 value-set freeze 为：

- `unit`
- `integration`
- `system`

原因：

- 这三个值已经在 proof、workflow、candidate arbitration、public review 中反复稳定出现
- 它们的 public 含义直接、可解释，且不依赖 parser 细节
- 当前没有必要为 public client 暴露更细的 scope 切片

### 3.2 `referent_reuse_mode`

建议正式 value-set freeze 为：

- `direct_reuse`
- `proof_pinned_reuse`
- `candidate_reuse`
- `compatibility_reuse`

原因：

- 这四类 reuse 方式已经是当前 workflow 对 confirmation-first / blocked / narrow-auto 边界的稳定解释层
- 再往下细分会重新暴露内部 adjudication 细节

### 3.3 `referent_stability`

建议正式 value-set freeze 为：

- `stable`
- `conservative`
- `ambiguous`
- `invalid`

原因：

- 这四个状态已经是当前 referent adjudication 的稳定公共概括
- public client 需要的是高层状态，不是内部 gap/provenance 明细

## 4. Presence-Rule Freeze Boundary

### 4.1 Current Decision

这三个字段本轮不建议收紧为统一 required。

保持边界为：

- 字段仍为 optional
- 仅在 workflow event 存在稳定 referent transition 摘要时出现

### 4.2 Why Presence Should Stay Loose For Now

当前不适合收紧 presence rules 的原因是：

1. 并非所有 public workflow event 都携带 authored-content referent transition 语义。
2. 即使在同一 event type 下，也不一定每次都有足够稳定的 referent 结果可投影。
3. 如果现在强制 presence，客户端会被迫把“字段缺失”误解为错误，而不是“本事件不适用”。
4. 当前 tests 和 schema 结构都仍按 additive/optional 兼容边界设计。

### 4.3 Future Presence Freeze Condition

只有在以下条件同时满足后，presence rules 才适合继续收紧：

1. event-type-specific presence 规则已经稳定
2. 相关 transition 几乎总能产出 referent summary
3. “字段缺失”的业务含义已经被严格限定，不再与“事件不适用”混淆

## 5. Freeze-Now Candidate Set

本轮 freeze-now 候选集就是：

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

冻结内容包括：

- 字段路径继续为 `extensions.transition.*`
- 字段类型继续保持 `string | null`
- 字段 value-set 进入 freeze 候选边界
- presence 继续保持 optional

## 6. Keep-Semantic-Freeze Set

本轮以下内容继续保持 semantic-freeze，不进入更强 public contract：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因：

- 这两个 ref 的 public 含义仍依赖更上游 authored-content identity 与 referent 解释模型
- 当前先冻结 referent subset 的值域，比先冻结 ref 本身更稳妥

## 7. Keep-Companion / Keep-Internal Set

以下内容继续保持 companion / internal：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 细粒度解释
- normalization / merge / ranking trace
- parser / adapter diagnostics
- file-format-specific referent metadata

这些内容仍更像 provenance / adjudication 细节，不适合在本轮升级为 public contract。

## 8. 对 Public / Client 解释稳定性的改善

这条主线优先改善的是 public/client 对现有字段的解释稳定性。

改善点包括：

- client 可以把 `referent_scope` 当成稳定枚举，而不再当成自由字符串
- client 可以把 `referent_reuse_mode` 当成稳定枚举，而不再担心内部命名漂移
- client 可以把 `referent_stability` 当成稳定状态集，而不再依赖内部 gap 细节

这会优先改善：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

相关事件在 public timeline 中的解释一致性。

## 9. 对 Coverage Proof / Workflow Disposition 的影响边界

这条主线主要影响 public解释边界，而不是重新定义 proof/disposition。

正式结论：

- 不改变现有 proof consumption 逻辑
- 不放宽现有 confirmation-first / blocked 边界
- 只把已经稳定存在的内部状态集收敛为更稳定的 public value-set

## 10. 推荐启动顺序

phase-3 第七主线建议按以下顺序启动角色：

1. MCP / public schema 线程
   - 先评审这三个字段的 value-set 和 presence-rule 是否满足冻结条件。
2. 测试 / schema 验证线程
   - 再对 public schema tests 和兼容边界做校验，确保不会把 optional 字段误收紧。
3. 流程与编排线程
   - 最后只补充 event emission 的 presence 说明，不扩大 payload。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- `expected_behavior_ref` 的 explicit public freeze
- `stimulus_mapping_ref` 的 explicit public freeze
- `referent_origin` 的 value-set freeze
- `referent_basis_ref` 的 explicit public freeze
- `referent_gap_codes` 的 explicit public freeze
- 更强的 event-type-specific required presence rules
- referent provenance 的细粒度 public 暴露

## 12. PM 仍需最终拍板的事项

- 是否接受本轮先冻结 `referent_scope` / `referent_reuse_mode` / `referent_stability` 的 value-set
- 是否接受这三个字段本轮继续保持 optional，而不收紧为 required
- 是否接受 phase-3 第七主线的推荐启动顺序为：
  - MCP / public schema
  - 测试 / schema 验证
  - 流程与编排

## 13. 本轮架构结论

- phase-3 第七主线正式建议是 `authored-content referent candidate subset value-set / presence-rule freeze`
- 本轮建议冻结：
  - `referent_scope` 的 value-set
  - `referent_reuse_mode` 的 value-set
  - `referent_stability` 的 value-set
- 本轮不建议把这三个字段收紧为统一 required
- `expected_behavior_ref`、`stimulus_mapping_ref` 以及 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 仍保持 semantic-freeze 或 companion/internal

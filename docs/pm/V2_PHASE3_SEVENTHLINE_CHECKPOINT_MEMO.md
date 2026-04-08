# FPGA MCP v2 Phase-3 Seventh-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第七主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第七主线已通过就自动把更多 authored-content ref / referent provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第七主线已达到 seventh-line checkpoint
- 当前应阶段性冻结 phase-3 第七主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第七主线正式成果

phase-3 第七主线冻结为：

- `authored-content referent candidate subset value-set / presence-rule freeze`

当前正式接受的能力集合包括三部分：

1. `referent_scope` / `referent_reuse_mode` / `referent_stability` 的 value-set freeze 落地
2. 这三个字段继续保持 optional 的 presence-rule 边界确认
3. `expected_behavior_ref` / `stimulus_mapping_ref` 继续保持 semantic-freeze，以及 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续保持 companion / internal 的边界确认

## 4. 当前已正式进入 public schema 且完成 value-set freeze 的字段

本轮正式接受并完成 value-set freeze 的字段是：

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

这些字段继续承载在：

- `extensions.transition.*`

本轮不新增 public event type，也不移动字段路径。

## 5. 当前已冻结的 value-set

### 5.1 `referent_scope`

正式冻结为：

- `unit`
- `integration`
- `system`

### 5.2 `referent_reuse_mode`

正式冻结为：

- `direct_reuse`
- `proof_pinned_reuse`
- `candidate_reuse`
- `compatibility_reuse`

### 5.3 `referent_stability`

正式冻结为：

- `stable`
- `conservative`
- `ambiguous`
- `invalid`

## 6. 当前继续保持 optional 的 presence-rule 边界

本轮正式确认：

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

继续保持 optional，不收紧为统一 required。

当前边界保持为：

- 字段仅在 workflow event 具有稳定 referent transition 摘要时出现
- 并非所有 public workflow event 都必须携带这三个字段
- 字段缺失不应被客户端解释为协议错误，而应首先理解为事件不适用或摘要不可稳定投影

## 7. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是这两个 ref 的 public referent 含义仍未跨 inventory、proof、candidate、re-entry 路径完成最终 freeze。

## 8. 当前继续保持 companion / internal 的 referent 语义

以下 referent 相关语义继续保持 companion / internal，不上提为显式 public schema：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 的细粒度公开路径
- normalization / merge / ranking trace
- parser / adapter diagnostics
- file-format-specific referent metadata

这些语义仍更偏内部 adjudication 与 provenance，不适合先成为长期稳定的 public contract。

## 9. 当前第七主线已经正式改善的能力

phase-3 第七主线当前已经稳定改善：

- public client 已可把以下三个字段视为稳定状态集，而不再按自由字符串处理：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- public schema 对 authored-content referent 候选子集的约束，已经从“字段存在”推进到“字段值域稳定”
- 后续对 presence rules 和更细 referent public contract 的讨论，已经不再需要重新打开“这三个字段的值域是否稳定”这个问题

## 10. 当前继续保持兼容和保守的边界

phase-3 第七主线通过，不意味着 authored-content refs 已整体完成 public freeze。

以下边界继续保持不变：

- `expected_behavior_ref` / `stimulus_mapping_ref` 当前不脱离 semantic-freeze
- `referent_scope` / `referent_reuse_mode` / `referent_stability` 当前虽然 value-set 已冻结，但 presence rules 仍保持 optional
- 不新增 public event type
- 不扩大 `extensions.transition.*` 之外的新 public 路径
- 不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 提前升级为 public contract

## 11. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- authored-content referent candidate subset event-type-specific presence-rule freeze

原因：

1. 这三个字段的值域已经稳定。
2. 当前最合理的下一步不是扩大字段范围，而是收敛更强的 event-type-specific presence rules。
3. 这一步完成后，public event / public schema 的 authored-content referent 侧会更接近终态，同时又不会过早公开内部 provenance 细节。

## 12. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 seventh-line freeze：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- `referent_origin` 的显式 public schema freeze
- `referent_basis_ref` 的显式 public schema freeze
- `referent_gap_codes` 的显式 public schema freeze
- 更强的 event-type-specific presence rules 的实际落地
- referent provenance 的更细粒度 public 暴露
- normalization / merge / ranking 的 public 细节暴露
- authored-content ref 字段范围的进一步扩张
- 新的 public MCP 方法扩张

## 13. 对内发布建议

建议单独保留本 memo 作为 phase-3 第七主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 event-type-specific presence-rule freeze 启动的边界输入
- 作为 public schema / compatibility 讨论时的上游判定依据

## 14. 本轮 PM 结论

- phase-3 第七主线已完成阶段性收口
- 当前已冻结：
  - authored-content referent candidate subset value-set / presence-rule freeze 第七主线能力集合
  - `referent_scope` / `referent_reuse_mode` / `referent_stability` 已完成显式 value-set freeze
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 referent / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - authored-content referent candidate subset event-type-specific presence-rule freeze

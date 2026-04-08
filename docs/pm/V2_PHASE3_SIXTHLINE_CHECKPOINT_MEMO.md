# FPGA MCP v2 Phase-3 Sixth-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第六主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第六主线已通过就自动把更多 authored-content ref / referent provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第六主线已达到 sixth-line checkpoint
- 当前应阶段性冻结 phase-3 第六主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第六主线正式成果

phase-3 第六主线冻结为：

- `authored-content refs candidate subset explicit public schema execution`

当前正式接受的能力集合包括三部分：

1. authored-content refs 候选子集的最小 explicit public schema 落地
2. `expected_behavior_ref` / `stimulus_mapping_ref` 继续保持 semantic-freeze 的边界确认
3. `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续保持 companion / internal 的边界确认

## 4. 当前已正式进入 public schema 的 authored-content referent 候选字段

本轮正式接受进入显式 public schema 的字段是：

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

这些字段继续承载在：

- `extensions.transition.*`

本轮不新增 public event type，也不移动字段路径。

## 5. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是这两个 ref 的 public referent 含义仍未跨 inventory、proof、candidate、re-entry 路径完成最终 freeze。

## 6. 当前继续保持 companion / internal 的 referent 语义

以下 referent 相关语义继续保持 companion / internal，不上提为显式 public schema：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 的细粒度公开路径
- normalization / merge / ranking trace
- parser / adapter diagnostics
- file-format-specific referent metadata

这些语义仍更偏内部 adjudication 与 provenance，不适合先成为长期稳定的 public contract。

## 7. 当前第六主线已经正式改善的能力

phase-3 第六主线当前已经稳定改善：

- public client 已可直接观察：
  - authored-content 对应的是 unit / integration / system 哪一级
  - 当前 reuse 是 direct / proof-pinned / candidate / compatibility 哪一类
  - 当前 referent 稳定性是 stable / conservative / ambiguous / invalid 哪一类
- public event transition / coverage 的显式字段集合进一步靠近内部实际裁决模型
- 后续对 `expected_behavior_ref` / `stimulus_mapping_ref` 的 public freeze 讨论，已经不再需要重新打开“最小 referent 候选字段是否值得公开”这个问题

## 8. 当前继续保持兼容和保守的边界

phase-3 第六主线通过，不意味着 authored-content refs 已整体完成 public freeze。

以下边界继续保持不变：

- `expected_behavior_ref` / `stimulus_mapping_ref` 当前不脱离 semantic-freeze
- `referent_scope` / `referent_reuse_mode` / `referent_stability` 当前仅冻结字段名、位置和基本类型，不冻结 value-set enum
- 当前 presence rules 继续保持最小兼容策略：字段可选，仅在 workflow event 具有稳定 referent transition 摘要时出现
- 不新增 public event type
- 不扩大 `extensions.transition.*` 之外的新 public 路径

## 9. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- authored-content referent candidate subset value-set / presence-rule freeze

原因：

1. 当前最小显式字段已经落地。
2. 下一步最合理的不是立即扩大字段范围，而是把这三个字段的：
   - value-set freeze
   - presence-rule freeze
   收敛成更稳定的 public contract。
3. 这一步完成后，public event / public schema 的 authored-content referent 侧才更接近终态。

## 10. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 sixth-line freeze：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- `referent_origin` 的显式 public schema freeze
- `referent_basis_ref` 的显式 public schema freeze
- `referent_gap_codes` 的显式 public schema freeze
- referent provenance 的更细粒度 public 暴露
- normalization / merge / ranking 的 public 细节暴露
- authored-content ref value-set freeze 的进一步扩张
- 新的 public MCP 方法扩张

## 11. 对内发布建议

建议单独保留本 memo 作为 phase-3 第六主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 value-set / presence-rule freeze 启动的边界输入
- 作为 public schema / compatibility 讨论时的上游判定依据

## 12. 本轮 PM 结论

- phase-3 第六主线已完成阶段性收口
- 当前已冻结：
  - authored-content refs candidate subset explicit public schema execution 第六主线能力集合
  - `referent_scope` / `referent_reuse_mode` / `referent_stability` 已正式进入显式 public schema
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 referent / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - authored-content referent candidate subset value-set / presence-rule freeze

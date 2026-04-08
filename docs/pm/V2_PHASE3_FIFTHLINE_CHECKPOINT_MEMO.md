# FPGA MCP v2 Phase-3 Fifth-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第五主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第五主线已通过就自动把更多 authored-content ref / referent provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第五主线已达到 fifth-line checkpoint
- 当前应阶段性冻结 phase-3 第五主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第五主线正式成果

phase-3 第五主线冻结为：

- `authored-content refs public referent freeze review`

当前正式接受的能力集合包括三部分：

1. public referent freeze review 架构边界冻结
2. `expected_behavior_ref` / `stimulus_mapping_ref` 脱离 semantic-freeze 的准入条件冻结
3. future explicit public schema execution 的最小候选子集冻结

## 4. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是它们的 public referent 含义，仍未跨 inventory、proof、candidate、re-entry 路径完成最终 public freeze。

## 5. 当前继续保持 companion / internal 的 referent 语义

以下 referent 相关语义继续保持 companion / internal，不进入本轮显式 public schema：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 的细粒度公开路径
- normalization / merge / ranking trace
- parser / adapter diagnostics
- file-format-specific referent metadata

这些语义仍更偏内部 adjudication 与 provenance，不适合先成为长期稳定的 public contract。

## 6. 当前已冻结的 future public schema 候选子集

本轮正式接受为“下一步 explicit public schema execution 唯一候选子集”的字段是：

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

接受理由：

1. 这三个字段最接近 public client 真正关心的 authored-content 解释问题。
2. 它们已经能够跨 inventory、proof、candidate、re-entry 场景稳定表达：
   - 这个 ref 当前是 unit / integration / system 哪一级
   - 当前是 direct reuse 还是 proof/candidate/fallback reuse
   - 当前稳定性是 stable / conservative / ambiguous / invalid
3. 相比之下，`referent_origin`、`referent_basis_ref`、`referent_gap_codes` 仍然过于贴近内部 provenance / adjudication。

## 7. 当前第五主线已经正式改善的能力

phase-3 第五主线当前已经稳定改善：

- 对 `expected_behavior_ref` / `stimulus_mapping_ref` 的 public freeze 讨论，不再是全量 referent 模型一起推进，而是先收敛到最小候选子集
- future public schema execution 已有明确的最小候选集合，不再需要重新打开整套 referent 语义范围
- public review 可以更稳定地区分：
  - 哪些字段适合成为长期兼容承诺
  - 哪些字段仍应保留在 internal/provenance 层

## 8. 当前继续保持 confirmation-first 与 review-first 的边界

phase-3 第五主线通过，不意味着自动执行 public schema freeze。

以下边界继续保持不变：

- `expected_behavior_ref` / `stimulus_mapping_ref` 当前不脱离 semantic-freeze
- `referent_scope` / `referent_reuse_mode` / `referent_stability` 当前只是 freeze-now 候选，不是已执行的 public schema
- 不新增 public event type
- 不扩大 `extensions.transition.*` 之外的新 public 路径

## 9. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- authored-content refs candidate subset explicit public schema execution

原因：

1. 当前 review 边界已经收敛完成。
2. 下一步最合适的不是重新做架构 review，而是围绕已冻结候选子集：
   - `referent_scope`
   - `referent_reuse_mode`
   - `referent_stability`
   评审并执行最小 public schema 落地。
3. 这一步完成后，v2 在 public event / public schema 侧的高价值收口会更接近终态。

## 10. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 fifth-line freeze：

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

建议单独保留本 memo 作为 phase-3 第五主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 explicit public schema execution 启动的边界输入
- 作为 public schema / compatibility 讨论时的上游判定依据

## 12. 本轮 PM 结论

- phase-3 第五主线已完成阶段性收口
- 当前已冻结：
  - authored-content refs public referent freeze review 第五主线能力集合
  - `referent_scope` / `referent_reuse_mode` / `referent_stability` 作为下一步 explicit public schema execution 的唯一候选子集
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 referent / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - authored-content refs candidate subset explicit public schema execution

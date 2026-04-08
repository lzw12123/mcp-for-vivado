# FPGA MCP v2 Phase-3 Third-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第三主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第三主线已通过就自动把更多 semantic / provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第三主线已达到 third-line checkpoint
- 当前应阶段性冻结 phase-3 第三主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第三主线正式成果

phase-3 第三主线冻结为：

- `user-authored oracle / stimulus 内容级 semantic validation`

当前正式接受的能力集合包括五部分：

1. semantic validation 架构边界冻结
2. adapter 侧最小 semantic validation 结果模型
3. orchestration 对 semantic validation 的正式消费
4. semantic-aware 的多 testbench / oracle / stimulus 最小稳定策略
5. public schema review，并确认本轮不扩大 public schema

## 4. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是这两个 ref 背后的 authored-content referent 语义，仍未跨 inventory / proof / candidate / re-entry 路径完成稳定 public freeze。

## 5. 当前继续保持 companion / internal 的 semantic 语义

以下 semantic validation 相关语义继续保持 companion / internal，不上提为显式 public schema：

- `oracle_semantic_class`
- `oracle_observation_scope`
- `oracle_strictness`
- `stimulus_semantic_class`
- `stimulus_drive_scope`
- `stimulus_determinism`
- `semantic_validation_status`
- `semantic_basis_ref`
- `semantic_gap_codes`
- parser AST / IR
- raw diagnostics
- normalization trace
- file-format-specific parser metadata
- semantic derivation / normalization provenance
- semantic-aware multi candidate arbitration trace / ranking provenance

这些语义已经足够支撑内部 proof / workflow / arbitration 消费，但还不足以直接成为长期稳定的 public contract。

## 6. 当前第三主线已经正式改善的能力

phase-3 第三主线当前已经稳定改善：

- `design_ip -> run_simulation`
  - 当语义状态 clean、scope 合适且 strictness / determinism 足够稳定时，proof / candidate 的 winner 选择更稳
  - `conservative`、`tolerant`、`advisory`、`bounded_nondeterministic`、`environment_dependent` 会稳定压回 `requires_confirmation`
  - `ambiguous`、`semantic_multiple_class_candidates`、`semantic_binding_not_unique` 会稳定压回 `requires_user_input`
- `design_block_design -> run_simulation`
  - semantic-aware arbitration 现在不仅 contract-aware，也已经内容语义感知
  - `semantic_scope_mismatch`、`invalid` 等会稳定阻断不合格 follow-up
- 多 proof / 多 candidate arbitration
  - 现在已经 proof-aware、contract-aware、semantic-aware

## 7. 当前继续保持 confirmation-first 的边界

phase-3 第三主线通过，不意味着自动放宽 simulation revalidation 的风险边界。

以下类型路径继续按当前风险边界保留：

- `design_block_design -> run_simulation`
- 任何仍带 `conservative` semantic validation 的路径
- 任何仍依赖 `tolerant` / `advisory` oracle 语义的路径
- 任何仍依赖 `bounded_nondeterministic` / `environment_dependent` stimulus 语义的路径
- 任何需要多 semantic candidate arbitration 才能选出 winner 的路径

## 8. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- user-authored oracle / stimulus authored-content referent freeze

原因：

1. 当前第三主线已经把“内容语义是否大致成立”稳定下来了。
2. 仍未冻结的核心阻塞点已经从“内容语义能否识别”转移到“`expected_behavior_ref` / `stimulus_mapping_ref` 的 referent 语义能否成为稳定 public contract”。
3. 如果不先做 authored-content referent freeze，以下事项很难进一步推进：
   - `expected_behavior_ref` 的显式 public freeze
   - `stimulus_mapping_ref` 的显式 public freeze
   - semantic-validation provenance 的更细粒度 public freeze
4. 这条线比继续扩大 parser / semantic atom public schema 更符合当前 phase-3 的收敛顺序。

## 9. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 third-line freeze：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- semantic validation 字段的显式 public schema freeze
- semantic provenance 与 arbitration provenance 的更细粒度 public freeze
- parser AST / IR / raw diagnostics / normalization trace 的公开化
- 更复杂的跨格式 normalization 完整模型
- 内容级强等价验证
- 多 oracle / 多 stimulus 的深度 ranking / merge
- 新的 public MCP 方法扩张

## 10. 对内发布建议

建议单独保留本 memo 作为 phase-3 第三主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 phase-3 下一主线启动的边界输入
- 作为 public schema / semantic compatibility 讨论时的上游判定依据

## 11. 本轮 PM 结论

- phase-3 第三主线已完成阶段性收口
- 当前已冻结：
  - user-authored oracle / stimulus 内容级 semantic validation 第三主线能力集合
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 semantic / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - user-authored oracle / stimulus authored-content referent freeze

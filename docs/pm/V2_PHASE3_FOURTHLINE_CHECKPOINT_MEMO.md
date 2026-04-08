# FPGA MCP v2 Phase-3 Fourth-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第四主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第四主线已通过就自动把更多 referent / provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第四主线已达到 fourth-line checkpoint
- 当前应阶段性冻结 phase-3 第四主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第四主线正式成果

phase-3 第四主线冻结为：

- `user-authored oracle / stimulus authored-content referent freeze`

当前正式接受的能力集合包括五部分：

1. authored-content referent freeze 架构边界冻结
2. adapter 侧最小 referent normalization 结果模型
3. orchestration 对 referent freeze 的正式消费
4. referent-aware 的多 testbench / oracle / stimulus 最小稳定策略
5. public schema review，并确认本轮不扩大 public schema

## 4. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是这两个 ref 背后的 authored-content referent 语义，仍未跨 inventory、proof、candidate、re-entry 路径完成稳定 public freeze。

## 5. 当前继续保持 companion / internal 的 referent 语义

以下 referent freeze 相关语义继续保持 companion / internal，不上提为显式 public schema：

- `referent_kind`
- `referent_origin`
- `referent_scope`
- `referent_surface_refs`
- `referent_reuse_mode`
- `referent_stability`
- `referent_basis_ref`
- `referent_gap_codes`
- `referent_refs`
- `authored_content_referents`
- `authored_content_referents_by_ref`
- `oracle_referent_ref`
- `stimulus_referent_ref`
- referent derivation / normalization trace
- referent merge / ranking provenance
- file-format-specific referent metadata

这些语义已经足够支撑内部 proof / workflow / arbitration 消费，但还不足以直接成为长期稳定的 public contract。

## 6. 当前第四主线已经正式改善的能力

phase-3 第四主线当前已经稳定改善：

- `design_ip -> run_simulation`
  - 当 contract / semantic 接近时，winner 选择已能进一步按 referent 稳定性、scope、surface 和 reuse mode 收敛
  - `conservative` referent、`compatibility_reuse`、`candidate_reuse` 会稳定压回 `requires_confirmation`
  - referent 歧义会稳定压回 `requires_user_input`
- `design_block_design -> run_simulation`
  - stable + direct-reuse + matching scope/surface 的 referent 能更稳定支撑 narrow path
  - referent scope / surface mismatch 会稳定 `blocked`
- 多 proof / 多 candidate arbitration
  - 现在已经 proof-aware、contract-aware、semantic-aware、referent-aware

## 7. 当前继续保持 confirmation-first 的边界

phase-3 第四主线通过，不意味着自动放宽 simulation revalidation 的风险边界。

以下类型路径继续按当前风险边界保留：

- `design_block_design -> run_simulation`
- 任何仍带 `conservative` referent 的路径
- 任何仍依赖 `compatibility_reuse` 或 `candidate_reuse` 的路径
- 任何 referent surface 仍依赖 inferred / missing 的路径
- 任何需要多 referent candidate arbitration 才能选出 winner 的路径

## 8. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- authored-content refs public referent freeze review

原因：

1. 当前第四主线已经把“ref 背后的 referent 是否稳定”收敛到内部可消费边界。
2. 仍未冻结的核心阻塞点已经转移到：
   - `expected_behavior_ref`
   - `stimulus_mapping_ref`
   何时可以脱离 semantic-freeze，成为稳定 public contract。
3. 如果不先做 authored-content refs 的 public referent freeze review，以下事项很难进一步推进：
   - `expected_behavior_ref` 的显式 public freeze
   - `stimulus_mapping_ref` 的显式 public freeze
   - referent provenance 的更细粒度 public freeze
4. 这条线比继续扩大内部 normalization / ranking 细节更符合当前 phase-3 的收敛顺序。

## 9. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 fourth-line freeze：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- referent freeze 字段的显式 public schema freeze
- referent provenance 与 arbitration provenance 的更细粒度 public freeze
- normalization / merge / ranking 的实现细节公开化
- 更复杂的 referent equivalence 模型
- authored-content refs 的 value-set freeze
- 新的 public MCP 方法扩张

## 10. 对内发布建议

建议单独保留本 memo 作为 phase-3 第四主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 phase-3 下一主线启动的边界输入
- 作为 public schema / referent compatibility 讨论时的上游判定依据

## 11. 本轮 PM 结论

- phase-3 第四主线已完成阶段性收口
- 当前已冻结：
  - user-authored oracle / stimulus authored-content referent freeze 第四主线能力集合
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 referent / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - authored-content refs public referent freeze review

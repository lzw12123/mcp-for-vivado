# FPGA MCP v2 Phase-3 Second-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第二主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第二主线已通过就自动把更多 contract / provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第二主线已达到 second-line checkpoint
- 当前应阶段性冻结 phase-3 第二主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第二主线正式成果

phase-3 第二主线冻结为：

- `user-authored oracle / stimulus contract validation`

当前正式接受的能力集合包括五部分：

1. contract validation 架构边界冻结
2. adapter 侧最小 contract validation 结果模型
3. orchestration 对 contract validation 的正式消费
4. contract-aware 的多 testbench / oracle / stimulus 最小稳定策略
5. public schema review，并确认本轮不扩大 public schema

## 4. 当前继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是这两个 ref 背后的 authored oracle / stimulus contract 解释仍未完成 public freeze，当前只适合作为 provenance / compatibility 层字段存在。

## 5. 当前继续保持 companion / internal 的 contract 语义

以下 contract validation 相关语义继续保持 companion / internal，不上提为显式 public schema：

- `contract_kind`
- `contract_source`
- `contract_scope`
- `binding_mode`
- `validation_status`
- `validation_basis_ref`
- `validation_gap_codes`
- `oracle_contract_validation_ref`
- `stimulus_contract_validation_ref`
- `contract_validation_refs`
- `contract_validations`
- `contract_validations_by_ref`
- contract derivation / parser trace
- file-format-specific contract metadata
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`

这些语义已经足够支撑内部 proof / workflow / arbitration 消费，但还不足以直接成为长期稳定的 public contract。

## 6. 当前第二主线已经正式改善的能力

phase-3 第二主线当前已经稳定改善：

- `design_ip -> run_simulation`
  - 当 contract 为 `validated` 且 binding 明确时，narrow path 的裁决基础更稳
  - conservative / fallback contract 会稳定落到 `requires_confirmation`
  - ambiguous binding 会稳定落到 `requires_user_input`
- `design_block_design -> run_simulation`
  - validated 且 scope 合适的 contract 能更稳定支撑候选排序与 narrow path
  - unit-scoped 或 mismatch contract 会稳定 `blocked`
- 多 proof / 多 candidate arbitration
  - 现在不仅 proof-aware，也已经 contract-aware

## 7. 当前继续保持 confirmation-first 的边界

phase-3 第二主线通过，不意味着自动放宽 design-to-simulation 或 contract-driven follow-up 的风险边界。

以下类型路径继续按当前风险边界保留：

- `design_block_design -> run_simulation`
- 任何仍依赖 fallback binding 或 inferred binding 的 contract-driven follow-up
- 任何仍带 `conservative` contract validation 的路径
- 任何需要多 contract / 多 candidate arbitration 才能选出 winner 的路径

## 8. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- user-authored oracle / stimulus 内容级 semantic validation

原因：

1. 当前第二主线已经把“contract 是否存在、是否绑定、是否可信”稳定下来了。
2. 仍未冻结的核心阻塞点已经从“有没有 contract validation”转移到“contract 内容语义是否真的成立”。
3. 如果不先做内容级 semantic validation，以下事项很难进一步推进：
   - `expected_behavior_ref` 的 public freeze
   - `stimulus_mapping_ref` 的 public freeze
   - 更强的 contract-driven auto_execute 缩窄
4. 这条线比先继续扩大 public schema 更符合当前 phase-3 的收敛顺序。

## 9. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 second-line freeze：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- contract validation 字段的显式 public schema freeze
- authored-contract provenance 与 validation-result provenance 的更细粒度 public freeze
- user-authored oracle 内容级深语义解析
- user-authored stimulus 内容级深语义解析
- 跨格式 parser 行为统一
- 更宽的 contract provenance public 暴露
- 新的 public MCP 方法扩张

## 10. 对内发布建议

建议单独保留本 memo 作为 phase-3 第二主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 phase-3 第三主线启动的边界输入
- 作为 public schema / contract compatibility 讨论时的上游判定依据

## 11. 本轮 PM 结论

- phase-3 第二主线已完成阶段性收口
- 当前已冻结：
  - user-authored oracle / stimulus contract validation 第二主线能力集合
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 contract / provenance companion 扩展
- 下一条 phase-3 主线建议为：
  - user-authored oracle / stimulus 内容级 semantic validation

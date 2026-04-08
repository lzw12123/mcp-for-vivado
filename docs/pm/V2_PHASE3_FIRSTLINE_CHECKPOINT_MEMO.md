# FPGA MCP v2 Phase-3 First-Line Checkpoint Memo

## 1. 目的

本文档用于将 v2 phase-3 第一主线从“技术上通过”正式收口为 PM 口径的阶段性结论，并明确后续分流。

本轮不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-3 第一主线已通过就自动把更多 companion / provenance 上提为 public schema，也不跳过现有 `extensions.transition.*` 兼容边界。

## 2. 本轮正式结论

PM 正式确认：

- v2 phase-3 第一主线已达到 first-line checkpoint
- 当前应阶段性冻结 phase-3 第一主线能力集合
- 后续不再继续向本轮追加新的 public surface 或更宽的 schema freeze

## 3. Phase-3 第一主线正式成果

phase-3 第一主线冻结为：

- `topology-aware coverage proof`

当前正式接受的能力集合包括四部分：

1. toolchain 侧 topology-aware coverage proof 增强
2. orchestration 对 topology-aware proof 的正式消费
3. 多 testbench / oracle / stimulus 的最小稳定内部策略
4. public event transition / coverage 的小范围显式 schema freeze

## 4. 当前已正式冻结的 public event 字段

本轮 freeze-now 子集正式接受为：

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `trigger_kind`
- `follow_up_class`
- `trigger_ref`

这些字段继续承载在：

- `extensions.transition.*`

本轮不新增 public event type，也不移动字段路径。

## 5. 继续保持 semantic-freeze 的字段

以下字段继续保持 semantic-freeze，不进入本轮显式 public schema：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因是它们仍依赖未冻结的 user-authored oracle / stimulus contract 语义，当前只适合作为 provenance / compatibility 层字段存在。

## 6. 继续保持 companion 的内容

以下内容继续保持 companion / internal，不上提为正式 public schema 或 `WorkflowContext` 顶层：

- `block_design_refs`
- `interface_surface_refs`
- `functional_surface_refs`
- `system_scope_notes`
- machine-readable `oracle_hints`
- machine-readable `stimulus_hints`
- machine-readable `coverage_gap_analysis`
- machine-readable `target_alignment_hints`
- 多 candidate arbitration 的内部 trace / ranking provenance
- 其他未在本 memo 中显式列入 freeze-now 子集的 transition / coverage provenance 扩展

## 7. 继续保持 confirmation-first 的边界

phase-3 第一主线通过，不意味着自动放宽 confirmation-first 风险边界。

以下类型路径继续按当前风险边界保留：

- `design_block_design -> run_simulation`
- `run_simulation -> execute_ila_debug`
- 任何依赖多 proof / 多 candidate arbitration 才能选出 winner 的 follow-up
- 任何仍带 topology / surface / oracle-stimulus conservative gap 的 proof-driven follow-up

## 8. 下一条 phase-3 主线建议

下一条 phase-3 优先主线建议为：

- user-authored oracle / stimulus contract validation

原因：

1. 当前最主要的 semantic-freeze 阻塞点就是：
   - `expected_behavior_ref`
   - `stimulus_mapping_ref`
2. 这两类字段能否进一步冻结，直接取决于 oracle / stimulus contract 是否足够稳定。
3. 如果不先做这一条，public event transition / coverage 相关字段很难继续扩大 freeze 面。
4. 它也比继续扩 companion schema 更符合当前 phase-3 的收敛顺序。

## 9. Backlog / 后续保留项

以下内容继续保留在 phase-3 后续轮次或 backlog，不进入当前 first-line freeze：

- 更宽的 public event transition / coverage 字段 schema freeze
- `expected_behavior_ref` / `stimulus_mapping_ref` 的显式 public schema freeze
- topology-aware proof 的更强 contract-level 自动化证明
- user-authored oracle / stimulus 内容级深语义解析
- 更细粒度多 testbench ranking / arbitration public 化
- companion payload 向 `WorkflowContext` 顶层或 public surface 的上提
- 新的 public MCP 方法扩张

## 10. 对内发布建议

建议单独保留本 memo 作为 phase-3 第一主线 checkpoint 的对内说明。

用途：

- 作为 PM 视角的阶段性冻结依据
- 作为后续 phase-3 第二主线启动的边界输入
- 作为 public schema / compatibility 讨论时的上游判定依据

## 11. 本轮 PM 结论

- phase-3 第一主线已完成阶段性收口
- 当前已冻结：
  - topology-aware coverage proof 第一主线能力集合
  - 6 个 public event transition / coverage freeze-now 字段
- 当前继续保持：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
  - 以及其他 companion / provenance 扩展
- 下一条 phase-3 主线建议为：
  - user-authored oracle / stimulus contract validation

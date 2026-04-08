# FPGA MCP v2 Final Completion Memo

## 1. 目的

本文档用于将 FPGA MCP `v2` 从“阶段性推进完成”正式收口为 PM 口径的版本完成结论，并明确：

- 当前 v2 已正式完成的能力集合
- 当前继续保持 semantic-freeze / companion / internal 的边界
- 哪些内容被明确转入 post-v2 backlog，而不阻塞 v2 整体完成

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，也不因为 v2 已整体完成就自动扩大 public schema 或 public event type。

## 2. 最终 PM 结论

PM 正式确认：

- `v2` 已整体完成
- `v2` 当前已达到可收口、可冻结、可进入发布准备与后续维护阶段的状态
- 当前未纳入显式 public freeze 的 semantic-freeze / companion / internal 内容，正式转入 post-v2 backlog，不阻塞 v2 完成判定

## 3. v2 正式完成范围

### 3.1 v2 phase-1

已完成并冻结：

- v2 public workflow 基础方法面
- v2 public result envelope / error envelope
- `pending_confirmation` / `pending_user_input` top-level mirrors

### 3.2 v2 phase-2

已完成并冻结：

- 统一 `DomainTransitionPolicyGraph`
- 统一风险裁决
- 统一：
  - `WorkflowContext`
  - `EvidenceBundle`
  - `DesignDelta`
  - `ActionProposal`
  - `CoverageInventory`
  - `CoverageProof`
- 已冻结的 10 条 cross-domain / post-design reentry 主路径

### 3.3 v2 phase-3

已完成并冻结：

#### 第一主线

- `topology-aware coverage proof`

#### 第二主线

- `user-authored oracle / stimulus contract validation`

#### 第三主线

- `user-authored oracle / stimulus 内容级 semantic validation`

#### 第四主线

- `user-authored oracle / stimulus authored-content referent freeze`

#### 第五主线

- `authored-content refs public referent freeze review`

#### 第六主线

- `authored-content refs candidate subset explicit public schema execution`

#### 第七主线

- `authored-content referent candidate subset value-set / presence-rule freeze`

#### 第八主线

- `authored-content referent candidate subset event-type-specific presence-rule freeze`

## 4. v2 当前正式 public 能力结论

### 4.1 已冻结 public workflow 方法

当前 v2 正式 public 方法面包括：

- `create_workflow`
- `get_workflow`
- `list_workflows`
- `design_block_design`
- `design_ip`
- `run_simulation`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`
- `get_workflow_events`

### 4.2 已冻结 public transition / coverage / referent 字段

当前已正式进入 public schema 的显式字段包括：

#### transition / coverage

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `trigger_kind`
- `follow_up_class`
- `trigger_ref`

#### authored-content referent candidate subset

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

这三个 referent 字段当前已完成：

- 字段路径冻结：`extensions.transition.*`
- value-set freeze
- event-type-specific presence freeze

其 presence freeze 当前正式适用于：

- `action_proposed`
- `requires_confirmation`
- `requires_user_input`

其余 event type 继续保持 optional。

## 5. 当前继续保持 semantic-freeze 的边界

以下字段继续保持 semantic-freeze，不阻塞 v2 完成：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

原因：

- 这两个字段的 public referent 含义仍依赖更细的 authored-content identity / semantic / referent 模型
- 当前已经有足够稳定的公开替代解释层，不必要求在 v2 内把它们完全显式 freeze

## 6. 当前继续保持 companion / internal 的边界

以下内容继续保持 companion / internal，不阻塞 v2 完成：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- contract / semantic / referent provenance 的细粒度暴露
- normalization / merge / ranking trace
- parser / adapter diagnostics
- file-format-specific metadata

原因：

- 这些内容更偏内部 adjudication 与 provenance
- 当前将其保持为 internal，更有利于维持 public 兼容稳定性

## 7. 为什么现在可以判定 v2 已整体完成

当前满足以下收口条件：

1. v2 public 方法面已冻结，并有对应回归测试与 public smoke 支撑。
2. v2 phase-2 的 cross-domain / post-design reentry 核心闭环已冻结。
3. v2 phase-3 从 topology-aware proof 到 contract / semantic / referent，再到 public schema 最小显式化，已经形成完整收敛链条。
4. 剩余未公开部分已被明确界定为：
   - semantic-freeze
   - companion / internal
   - post-v2 backlog
   而不是仍卡住 v2 主干完成判定的阻塞项。

因此，当前 `v2` 可以正式从“继续建设中”转为“已整体完成”。

## 8. post-v2 backlog

以下内容正式转入 post-v2 backlog，不阻塞 v2 完成：

- `expected_behavior_ref` 的显式 public schema freeze
- `stimulus_mapping_ref` 的显式 public schema freeze
- `referent_origin` 的显式 public schema freeze
- `referent_basis_ref` 的显式 public schema freeze
- `referent_gap_codes` 的显式 public schema freeze
- 更细粒度 referent / semantic / contract provenance 的 public 暴露
- normalization / merge / ranking 的公开细节化
- 更复杂的 authored-content equivalence / merge / ranking 模型公开化

## 9. 对内发布建议

建议将本 memo 作为 v2 版本收口的 PM 权威结论。

用途：

- 作为 v2 完成判定的正式依据
- 作为后续发布说明、版本公告与维护边界的上游依据
- 作为 post-v2 backlog 切分的边界输入

## 10. PM 最终结论

- `PM 结论：v2 已整体完成`


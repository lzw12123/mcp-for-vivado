# V2 Phase-2 Checkpoint Memo

## 1. 结论

PM 正式确认：

- v2 phase-2 已达到 capability checkpoint
- phase-2 当前可以阶段性冻结
- 下一步不再继续向 phase-2 追加新的 public surface 或强 schema
- 后续工作应分流为：
  - phase-2 发布准备 / 内部收口
  - phase-3 候选能力评审与 backlog 排序

本 memo 的用途是把“架构上通过”的 phase-2 checkpoint，收口成“项目层面正式结论”。

## 2. Accepted Phase-2 Set

phase-2 正式冻结的能力集合如下。

### 2.1 统一控制边界

- 统一 `DomainTransitionPolicyGraph`
- 统一风险裁决：
  - `auto_execute`
  - `requires_confirmation`
  - `requires_user_input`
  - `blocked`
- 统一上下文 / 证据 / 变更 / 提案对象：
  - `WorkflowContext`
  - `EvidenceBundle`
  - `DesignDelta`
  - `ActionProposal`
  - `CoverageInventory`
  - `CoverageProof`

### 2.2 已打通的 10 条主路径

#### 第一批 cross-domain

- `run_simulation -> execute_timing_closure`
- `run_simulation -> execute_ila_debug`
- `execute_ila_debug -> execute_timing_closure`
- `execute_ila_debug -> run_simulation`
- `execute_timing_closure -> design_ip`
- `execute_timing_closure -> design_block_design`

#### 第二批 post-design reentry

- `design_ip -> execute_timing_closure`
- `design_block_design -> execute_timing_closure`
- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

### 2.3 配套 workflow / public 能力

- workflow persistence
- iteration-based orchestration
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `waiting_for_input -> submit_workflow_input -> auto resume`
- `get_workflow_events` public
- public 顶层 `pending_confirmation`
- public 顶层 `pending_user_input`

## 3. Keep Decisions

### 3.1 Keep-Companion

以下内容继续保持 companion 语义，不进入 phase-2 强 schema / public freeze：

- toolchain companion payload
- `extensions.transition.*` 下的 coverage / trigger / follow-up 投影
- adapter 派生 surface refs / notes
- machine-readable oracle / stimulus / gap / target-alignment hints

原因：

- 这些输出已足够支撑 workflow 风险裁决和 follow-up 生成
- 但仍处于高波动实现阶段
- 现在上提会过早锁死内部演进空间

### 3.2 Keep-Draft / Keep-Internal

以下能力继续保持 draft/internal：

- `timing_closure` 独立 public 方法面
- `ila_debug` 独立 public 方法面
- internal transition events：
  - `transition_evaluated`
  - `transition_selected`
  - `transition_rejected`
- adapter 内部 derivation trace
- user-authored oracle / stimulus 深语义解析

### 3.3 Keep-Confirmation-First

以下路径即使已进入 graph，也继续按 confirmation-first 保留当前边界：

- `run_simulation -> execute_ila_debug`
- `design_block_design -> run_simulation`

说明：

- 它们属于 phase-2 正式成果
- 但不等价于默认低风险自动边
- 不能因为已经打通就默认放宽为 auto-execute

## 4. Not In Phase-2 Freeze

以下内容明确不进入 phase-2 正式冻结面：

- 新 public MCP 方法名
- public event transition / coverage 显式 schema freeze
- companion payload 全量上提到 `WorkflowContext`
- topology-aware coverage proof
- 多 testbench 选择策略
- user-authored oracle / stimulus 深语义验证
- 把所有 confirmation-first 边统一降为 auto-execute

## 5. Phase-3 Candidate Set

建议转入 phase-3 评审或下一阶段实现的内容：

- public event transition / coverage 的显式 schema freeze
- topology-aware coverage proof
- 多 testbench / 多 oracle / 多 stimulus 选择策略
- user-authored oracle / stimulus contract validation
- 更细粒度 autonomy profile
- confirmation-first 路径的进一步降窄自动化
- `WorkflowContext` 是否需要第二层 cross-domain state object

## 6. Backlog Set

建议作为 backlog 保留，而不继续塞进 phase-2 的事项：

- companion payload 上提为正式 schema
- phase-2 内继续扩 public event type
- phase-2 内新增更多 public MCP 方法
- 在 proof / contract 尚未稳定前提前扩 system-level 默认自动执行范围

## 7. 后续执行分流

### 7.1 若走发布准备

推荐顺序：

1. 产出 phase-2 对内发布说明
2. 明确 phase-2 正式能力清单
3. 明确 companion / draft / internal 保持边界
4. 明确 phase-3 候选和 backlog 切分

### 7.2 若走 phase-3

推荐优先线：

1. public event transition / coverage schema freeze 评审
2. topology-aware coverage proof
3. 多 testbench 策略与 stronger targeting proof

## 8. PM 最终说明

- phase-2 当前最重要的结论是“统一闭环已成形”
- phase-2 的冻结对象是“能力集合与风险边界”
- 不是“所有内部 companion 输出都要进入正式 schema / public”
- 后续阶段必须在不放宽当前风险边界的前提下推进 phase-3

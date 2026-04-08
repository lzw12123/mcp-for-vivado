# FPGA MCP v2 Phase-2 Capability Freeze / Boundary Checkpoint Review

## 1. 文档目标

本文档用于对 v2 phase-2 当前已落地能力做一次阶段性收口评审，回答以下问题：

- 当前 phase-2 是否已经达到一个可冻结的 capability checkpoint
- 哪些 cross-domain 边可视为 phase-2 正式成果
- 哪些能力虽然已实现，但仍不应继续上提到 public/schema 强冻结
- public event 的 transition / coverage 相关语义是否继续保持语义冻结
- 哪些 companion 输出仍不应进入正式 schema 或 public surface
- 哪些 confirmation-first 路径未来有潜力降为更窄的 `auto_execute`
- 哪些点应作为 phase-3 或后续 backlog，而不再继续塞进 phase-2

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，也不把 companion payload 直接宣布为 public schema。

## 2. 本轮正式结论

### 2.1 Capability Checkpoint Decision

本轮结论：

- v2 phase-2 已达到一个可冻结的 capability checkpoint

原因：

- 核心 cross-domain 主路径已全部贯通
- post-design reentry 主路径已全部贯通
- workflow 已具备持久化、事件公开、confirm/reject/cancel、补输入恢复和迭代推进
- timing / design / simulation / ILA 的 candidate / proof / context 主对象已落地
- 风险裁决已经收敛到统一 `DomainTransitionPolicyGraph`

这意味着 phase-2 可以作为“统一 cross-domain 自动闭环最小可用阶段”冻结，而不再继续把更多 companion 或高波动内部语义塞进本阶段。

### 2.2 Accepted Phase-2 Capability Set

本轮建议冻结为 phase-2 正式成果的能力集合如下。

#### Cross-domain 主路径

- `run_simulation -> execute_timing_closure`
- `run_simulation -> execute_ila_debug`
- `execute_ila_debug -> execute_timing_closure`
- `execute_ila_debug -> run_simulation`
- `execute_timing_closure -> design_ip`
- `execute_timing_closure -> design_block_design`

#### Post-design reentry

- `design_ip -> execute_timing_closure`
- `design_block_design -> execute_timing_closure`
- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

但需注意：

- 这四条 post-design reentry 边并不等价于统一低风险自动边
- 其中 `design_block_design -> run_simulation` 的 phase-2 冻结方式是：
  - graph-enabled
  - confirmation-first
  - narrow auto-execute

#### Workflow / public 配套能力

- workflow persistence
- iteration-based orchestration
- `waiting_for_input -> submit_workflow_input -> auto resume`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `get_workflow_events` public
- public 顶层 `pending_confirmation`
- public 顶层 `pending_user_input`

#### 已冻结的 orchestration/schema 边界

- `DomainTransitionPolicyGraph`
- `WorkflowContext` 的 ref-first 主体结构
- `CoverageInventory`
- `CoverageProof`
- `ActionProposal` 作为统一下一跳对象
- `DesignDelta` 作为统一变更对象
- `EvidenceBundle` 作为统一证据对象

## 3. Keep-Companion Decision

以下能力或字段虽然已经存在并可被 workflow 消费，但本轮建议继续保持 companion 语义，不进入更强的正式 schema 或 public surface。

### 3.1 Toolchain companion payload

继续保持 companion，不升级为 `WorkflowContext` 正式字段：

- `block_design_refs`
- `interface_surface_refs`
- `functional_surface_refs`
- `system_scope_notes`

原因：

- 这些字段已足以辅助风险裁决
- 但仍然更像 adapter / toolchain 派生信息，而不是 workflow 的长期稳定顶层上下文
- 现在把它们硬塞进 `WorkflowContext`，会过早绑定实现细节

### 3.2 Public event transition / coverage projection

继续保持语义冻结，不升级为显式 public schema：

- `extensions.transition.coverage_scope`
- `extensions.transition.coverage_assessment_ref`
- `extensions.transition.used_testbench_ref`
- `extensions.transition.trigger_kind`
- `extensions.transition.follow_up_class`
- `extensions.transition.trigger_ref`

原因：

- public 侧当前需要的是“解释为什么发生了这次跳转”
- 不是把内部裁决细节变成长期 public 契约

### 3.3 Internal transition event

继续保持 draft/internal，不纳入 public event type：

- `transition_evaluated`
- `transition_selected`
- `transition_rejected`

## 4. Keep-Draft / Keep-Internal Decision

以下能力虽然在 phase-2 已具备实现或已具备部分内部语义，但本轮不建议继续上提。

### 4.1 Draft/internal 能力定位不变

以下能力仍保持 draft/internal 定位：

- `execute_timing_closure` 的独立 public method 曝露
- `execute_ila_debug` 的独立 public method 曝露
- internal high-fidelity workflow events
- adapter 内部 coverage derivation trace
- tool-specific coverage percentage / score semantics
- user-authored oracle / stimulus 深语义解析结果

### 4.2 不继续在 phase-2 推进的强冻结方向

以下内容不建议继续塞进 phase-2：

- 把 companion payload 直接升为 `WorkflowContext` 顶层 schema
- 把 transition / coverage 投影直接升为 public event 显式字段
- 新增 public MCP 方法名来承接更多 cross-domain 变体
- 把所有 confirmation-first 边统一降成 auto-execute

## 5. Confirmation-First Paths With Future Freeze Potential

以下路径已经具备 phase-2 正式成果地位，但其默认处置仍是 confirmation-first；后续有潜力在更窄条件下进一步降为 `auto_execute`。

### 5.1 `run_simulation -> execute_ila_debug`

未来可能降窄为更自动的条件：

- hardware target 独占且已锁定
- capture/probe baseline 稳定
- 不涉及 bitstream 更换或 ILA 重新实现
- workflow autonomy profile 显式允许 autonomous hardware debug

### 5.2 `design_block_design -> run_simulation`

未来可能降窄为更自动的条件：

- `CoverageProof.proof_strength = strong`
- `coverage_scope` 为 `integration_testbench` 或 `system_testbench`
- target object alignment 稳定
- 无 blocked gap
- 完全复用既有 testbench / oracle / stimulus
- 无 external interface / address map / exported clock-reset / major topology 副作用

### 5.3 `execute_timing_closure -> design_block_design`

未来可能进一步放宽的条件：

- timing hotspot 局部化更强
- AI-managed block design 范围界定更稳定
- address / external interface / topology 风险能被更细粒度隔离

## 6. Public / Schema Boundary Decision

### 6.1 Public 侧本轮继续冻结的内容

phase-2 checkpoint 建议认为以下内容已足够冻结：

- v2 public server
- `get_workflow`
- `get_workflow_events`
- 顶层 `pending_confirmation`
- 顶层 `pending_user_input`

### 6.2 本轮不继续上提到 public/schema 的内容

以下内容不建议继续上提：

- companion payload objects 直接 public 化
- transition / coverage 投影显式 schema 化
- draft/internal event types public 化
- draft/internal domain action method public 化

## 7. Phase-3 / Backlog 建议

以下内容建议明确转入 phase-3 或后续 backlog，而不是继续塞进 phase-2。

### 7.1 Candidate phase-3 items

- public event transition / coverage projection 的显式 schema freeze
- `WorkflowContext` 是否需要第二层 cross-domain state object
- 多 testbench 选择策略的正式 schema / policy 化
- topology-aware coverage proof
- user-authored oracle / stimulus contract validation
- 更细粒度的 autonomy profile
- confirmation-first 边的进一步降窄自动化

### 7.2 明确不属于 phase-2 的追加项

- 新 public MCP 方法面
- companion 全量上提
- phase-2 内继续扩大量 public event type
- 在 phase-2 内把所有高波动 risk heuristics 改成强 schema

## 8. 本轮架构结论

- v2 phase-2 已达到可冻结的 capability checkpoint
- 上述 10 条 cross-domain / post-design reentry 边可视为 phase-2 正式成果
- 但 phase-2 的正式成果是“统一 graph + 统一风险裁决 + 统一上下文/证据/变更对象”，不是“所有边都默认自动执行”
- companion payload 与 public transition/coverage 投影应继续保持 companion / semantic-freeze 状态
- `timing_closure` / `ila_debug` 仍保持 draft/internal 能力定位，不继续上提为新的 public 方法
- phase-3 应聚焦更细粒度 contract / proof / public schema freeze，而不是继续扩 phase-2 范围


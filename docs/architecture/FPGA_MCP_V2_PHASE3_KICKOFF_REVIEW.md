# FPGA MCP v2 Phase-3 Kickoff / Boundary Review

## 1. 文档目标

本文档用于在 v2 phase-2 checkpoint 已正式收口后，冻结 phase-3 第一优先级主线、首轮边界和推荐启动顺序，避免 phase-3 早期同时推进多条高耦合候选线而再次发散。

本文档不修改 v1 已冻结接口，不新增 public MCP 方法名，不因为 phase-2 已完成而自动上提 companion payload，也不跳过既有 `DomainTransitionPolicyGraph`。

## 2. 本轮正式结论

### 2.1 Phase-3 First-Line Decision

phase-3 第一优先级主线建议冻结为：

- `topology-aware coverage proof`

更具体地说，phase-3 第一轮应优先建设和冻结的是：

- coverage / proof 对 block design topology、interface path、functional surface 的结构化对齐能力
- proof 到 `DomainTransitionPolicyGraph` 的消费规则强化
- proof sufficiency 与 gap classification 的统一裁决口径

这条线应作为 phase-3 的主干，不建议在第一轮并行拉起“public event transition/coverage 显式 schema freeze”和“多 testbench / oracle / stimulus 全面策略冻结”。

### 2.2 Why This Line First

先做 `topology-aware coverage proof` 的原因是：

1. 它是后续两条候选线的前置基础。
   - public event transition / coverage 如果先做显式 schema freeze，会把当前仍偏 companion 的 proof 语义过早固化到 public surface。
   - 多 testbench / oracle / stimulus 策略如果先做，会缺少稳定的 topology-aware proof 作为选择和裁决基线。
2. 它直接决定 phase-2 已打通的 confirmation-first 路径未来能否安全地下探到更窄的 `auto_execute`。
3. 它优先强化 orchestration 与 policy 的“内部可信度”，而不是优先扩大对外公开面，符合当前 v2 的风险控制方向。

## 3. Phase-3 候选排序

### 3.1 Recommended Start Order

phase-3 建议启动顺序如下：

1. `topology-aware coverage proof`
2. 多 testbench / oracle / stimulus 策略
3. public event transition / coverage 显式 schema freeze

### 3.2 Deferred From First Round

以下内容不建议进入 phase-3 第一轮：

- public event `transition / coverage` 字段的显式 public schema 冻结
- user-authored oracle / stimulus 的深语义验证
- 其他 companion payload 上提到 `WorkflowContext` 顶层或 public surface
- 任何新的 public MCP 方法面扩张

## 4. Phase-3 第一轮冻结边界

phase-3 第一轮建议冻结的边界如下。

### 4.1 Accepted Boundary

- 冻结 topology-aware coverage proof 的内部对象语义和消费边界
- 冻结 proof 与 `DomainTransitionPolicyGraph` 的对齐关系
- 冻结 proof sufficiency / gap classification 对 `auto_execute`、`requires_confirmation`、`requires_user_input`、`blocked` 的影响规则
- 冻结 proof 对多 domain follow-up proposal 的最小输入要求

### 4.2 Not In First-Round Freeze

- 不冻结 public event transition / coverage 的显式 schema
- 不冻结多 testbench 全量选择策略
- 不冻结 user-authored oracle / stimulus 的深语义 contract
- 不把 companion refs 扩成新的 `WorkflowContext` 顶层正式字段

## 5. Keep-Companion Decision

phase-3 第一轮中，以下内容继续保持 companion，不上提为正式 public/schema：

- `block_design_refs`
- `interface_surface_refs`
- `functional_surface_refs`
- `system_scope_notes`
- public event `extensions.transition.*` 中的 coverage / proof 派生字段
- adapter 侧 proof derivation trace 的实现细节

原因是这些内容虽然已经可被 workflow 消费，但稳定性仍不足以直接成为长期公开契约。

## 6. Keep-Draft / Internal Decision

以下内容继续保持 draft/internal 或 backlog，不进入 phase-3 第一轮冻结：

- 多 testbench 候选的完整 ranking / arbitration 规则
- user-authored oracle / stimulus 的深语义验证
- 更细粒度 internal transition event 扩张
- `timing_closure` / `ila_debug` 作为单独 public 方法面的进一步公开化

## 7. 对现有 cross-domain 图的影响

phase-3 第一轮不新增新的默认 cross-domain 边，重点是提升已存在边的 proof 可信度和风险裁决质量。

受益最大的现有路径包括：

- `design_block_design -> run_simulation`
- `run_simulation -> execute_ila_debug`
- `design_ip -> run_simulation`

这些路径当前已经 graph-enabled，但仍有 confirmation-first 或 narrow auto-execute 边界。phase-3 第一轮的目标，是让这些边的 proof-based disposition 更稳定，而不是先扩更多路径。

## 8. 推荐线程启动顺序

phase-3 第一轮建议按以下顺序启动角色：

1. 工具链/coverage proof 线程
   - 先把 topology-aware proof 的对象边界、gap 分类、target alignment 做稳定。
2. 流程与编排线程
   - 在 proof 稳定后，把 proof sufficiency 消费规则统一收进 `DomainTransitionPolicyGraph`。
3. 仿真/testbench 策略线程
   - 以 topology-aware proof 为基础再收敛多 testbench / oracle / stimulus 的选择策略。
4. MCP / public schema 线程
   - 最后再评审 public event transition / coverage 是否适合显式 schema freeze。

## 9. 建议转入 Phase-3 后续轮次 / Backlog 的内容

以下内容建议保留到 phase-3 后续轮次，而不是塞进第一轮：

- public event transition / coverage 显式 schema freeze
- topology-aware proof 之上的多 testbench ranking 细节
- user-authored oracle / stimulus 的深语义校验
- companion payload 向 `WorkflowContext` / public surface 的上提

## 10. PM 仍需最终拍板的事项

- 是否接受 phase-3 第一优先级主线为 `topology-aware coverage proof`
- 是否接受 phase-3 第一轮不并行启动 public event 显式 schema freeze
- 是否接受 phase-3 第一轮不扩大 public MCP surface
- 是否接受角色启动顺序为：
  - 工具链/coverage proof
  - 流程与编排
  - 仿真/testbench 策略
  - MCP/public schema

## 11. 本轮架构结论

- phase-3 第一优先级主线应是 `topology-aware coverage proof`
- 它优先于 public event transition / coverage 显式 schema freeze
- 它也优先于多 testbench / oracle / stimulus 全面策略冻结
- phase-3 第一轮仍应坚持“先增强内部可信 proof，再评估外部冻结面”的顺序
- companion payload、draft/internal 能力和 confirmation-first 边界本轮不应因为 phase-2 完成而自动上提或放宽

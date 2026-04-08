# FPGA MCP v2 跨 Domain 自动闭环架构

## 1. 文档目标

本文档冻结 v2 phase-2 的跨 domain 自动闭环架构边界。目标不是新增 public MCP 方法，而是统一回答以下问题：

- 哪些 evidence 可以触发跨 domain 下一步
- 哪些跨 domain 跳转允许自动执行
- 哪些跨 domain 跳转必须 `requires_confirmation`
- 哪些跨 domain 跳转必须 `requires_user_input`
- 哪些跳转必须直接 `blocked`
- `ActionProposal` 在跨 domain 情况下如何生成
- `WorkflowContext` 需要补哪些跨 domain 字段
- `get_workflow_events` public 后，哪些跨 domain 事件需要新增或冻结
- 是否需要定义统一的 domain transition policy / graph

本文档只冻结 orchestration 层的正式边界，不修改 v1 已冻结接口，不新增 public MCP 方法名，不把 draft/internal 能力直接宣布为 public。

## 2. 架构结论

### 2.1 总体结论

v2 后续不再按单 domain 各自闭环扩展，而是进入统一的跨 domain 自动闭环模型：

`EvidenceBundle -> Transition Evaluation -> ActionProposal -> Risk Adjudication -> Execute / Confirm / Ask Input / Block -> EvidenceBundle`

该闭环必须由 orchestration 层统一裁决。adapter 只能输出结构化 evidence 和 domain 内执行结果，不能自行决定下一跳。

### 2.2 新增统一对象

本轮新增一个 orchestration 草案对象：

- `DomainTransitionPolicy`

它是跨 domain 自动链路的唯一规则入口。任何 `simulation -> timing`、`timing -> design_ip`、`ila -> simulation` 这类跳转，都必须先命中 policy，再生成 `ActionProposal`。

## 3. 跨 Domain 统一模型

## 3.1 参与 domain

本轮冻结的 domain 集如下：

- `simulation`
- `timing`
- `ila`
- `design_ip`
- `design_block_design`

说明：

- `design_ip` 和 `design_block_design` 是设计修改域
- `simulation`、`timing`、`ila` 是证据和验证域
- 不引入新的 public method 名称，domain 只是 orchestration 内部决策语义

## 3.2 跨 domain 闭环阶段

每次跨 domain 只允许通过以下固定阶段推进：

1. `Evidence Classification`
2. `Transition Candidate Generation`
3. `Transition Policy Evaluation`
4. `ActionProposal Generation`
5. `Risk Adjudication`
6. `Dispatch / Confirmation / User Input / Block`
7. `Evidence Ingestion`

禁止：

- adapter 看到失败结果后直接私自调用下一个 domain
- 某个 domain 实现线程把下一跳规则硬编码在本地逻辑中
- 绕过 `ActionProposal` 直接执行跨 domain 修复

## 4. Evidence 触发规则

## 4.1 可触发跨 domain 的 evidence 类别

只有进入统一 `EvidenceBundle` 的证据，才能触发跨 domain 下一步。原始日志、脚本输出、GUI 观察文本不能直接触发。

本轮冻结以下 evidence 触发类别：

- `simulation.functional_pass`
说明：仿真通过，但 workflow 目标仍包含时序/硬件验证，允许进入后续验证域。

- `simulation.functional_fail_reproducible`
说明：仿真存在可复现功能失败，可触发进一步定位或硬件对照。

- `simulation.timing_suspect`
说明：仿真侧已出现吞吐、延迟、握手卡死、边界周期异常等“疑似时序/CDC”信号。

- `timing.localized_hotspot`
说明：时序分析已把失败局部化到特定 IP、BD 子图或约束域。

- `timing.constraint_gap`
说明：时序推进缺少时钟、例外、I/O 约束等关键输入。

- `ila.hardware_only_symptom`
说明：ILA 观察到仿真未覆盖的硬件侧异常。

- `ila.timing_like_runtime_issue`
说明：ILA 侧观察到亚稳、时钟异常、吞吐停顿、CDC 疑点等可导向 timing 的证据。

- `ila.reproducible_behavior_trace`
说明：ILA 捕获结果足够转译为仿真输入或断言期望。

## 4.2 触发原则

- 触发必须依赖结构化 `findings`、`metrics` 和 `subject_refs`
- 同一轮只选择一个主跳转，不允许一次 evidence 直接派生多个并发主链路
- fresher evidence 优先，陈旧 evidence 只能作为辅助输入
- 缺少 domain 前置上下文时，不自动猜测补齐，必须进入 `requires_user_input` 或 `blocked`

## 5. Domain Transition Policy

## 5.1 是否需要 transition graph

需要。v2 必须定义统一的 `DomainTransitionPolicyGraph`，否则跨 domain 规则会分散到：

- workflow manager
- timing auto advance
- ILA auto debug
- simulation orchestration
- adapter 私有 helper

这会直接破坏：

- 可审计性
- 风险一致性
- public workflow 事件可解释性
- 后续 PM 对正式自动闭环的冻结能力

## 5.2 graph 的正式语义

graph 不是“所有 domain 任意跳转”的自由图，而是“白名单边”：

- 只有 policy 中显式存在的 source -> target 才允许评估
- 不在 policy 中的边默认 `blocked`
- 每条边都必须定义：
  - 触发 evidence 条件
  - 上下文前置条件
  - 默认处置结果
  - 自动执行上限
  - 需要确认的条件
  - 需要补输入的条件
  - 明确阻断条件

## 6. 重点候选路径冻结规则

## 6.1 `run_simulation -> execute_timing_closure`

### 允许触发的 evidence

- `simulation.functional_pass`
- `simulation.timing_suspect`
- `simulation.functional_fail_reproducible`
前提：失败特征已被分类为 timing/CDC/吞吐疑点，而不是纯算法错误。

### 自动执行

允许自动执行，前提同时满足：

- `WorkflowContext.design_intent` 包含 timing/performance/closure 目标
- 已有可用 project / run 上下文
- 已知主时钟或约束基线
- proposal 的首动作属于“分析/验证型 timing step”，而不是直接高风险约束改写
- 风险级别不高于 `L2`

### 必须 `requires_confirmation`

- 下一步包含新增 `false_path`、`clock_groups`、大范围 `max_delay/min_delay` 等高风险约束建议
- 下一步包含激进实现策略切换，可能显著改变 QoR 或 runtime
- 用户 risk policy 明确要求 timing 变更先确认

### 必须 `requires_user_input`

- 缺少有效主时钟或约束文件
- 缺少目标频率 / slack 目标
- simulation 结果无法区分“功能失败”还是“时序疑点”

### 必须 `blocked`

- 没有可运行 synthesis/implementation 的工程上下文
- timing domain 当前不可用
- 现有 evidence 明确表明问题是功能语义错误而不是 timing 类问题

## 6.2 `run_simulation -> execute_ila_debug`

### 允许触发的 evidence

- `simulation.functional_fail_reproducible`
- `simulation.timing_suspect`
前提：仿真证据已表明存在“仅硬件可观察”或“需要板级确认”的疑点。

### 自动执行

默认不自动执行。

只在以下严格条件下允许自动执行：

- `WorkflowContext.hardware_context` 已声明允许 autonomous hardware debug
- 硬件目标已锁定且非共享
- bitstream / target / probe 基线已准备完毕
- proposal 仅包含 capture / observe 动作，不包含未经批准的重配置
- 风险级别不高于 `L2`

### 必须 `requires_confirmation`

- 默认路径
- 任何需要下载 bitstream、占用共享硬件、切换硬件 target、重新配置 ILA 触发条件的动作
- 任何会对外部实验环境产生副作用的动作

### 必须 `requires_user_input`

- 未知板卡 / cable / target_id
- 缺少 probe 目标或触发目标
- 无法判断“为什么需要从 simulation 跳到硬件”

### 必须 `blocked`

- 没有可用硬件上下文
- 仿真已足以继续纯软件/时序定位，不需要进入硬件域
- 当前 workflow 明确禁止硬件动作

## 6.3 `execute_timing_closure -> design_ip`

### 允许触发的 evidence

- `timing.localized_hotspot`
前提：热点已稳定定位到某个 IP、IP 参数组或 AI 管理的 IP 包装层。

### 自动执行

允许自动执行，前提同时满足：

- 目标对象唯一且属于 AI 管理范围
- 变更属于参数/配置/局部包装层调整
- 不改变外部协议、总线宽度、寄存器语义或接口契约
- 风险级别不高于 `L2`

### 必须 `requires_confirmation`

- 变更会影响接口宽度、时延语义、协议行为
- 变更涉及用户自写 RTL/IP，而不是 AI 管理对象
- 变更风险达到 `L3` 或以上

### 必须 `requires_user_input`

- 存在多个候选 IP，无法唯一定位
- 缺少性能与功能权衡信息
- 不清楚是否允许牺牲 latency / resource / throughput

### 必须 `blocked`

- 时序问题未被局部化到 IP 范围
- 问题明显属于 BD 结构或约束域，不应落到 IP 修复

## 6.4 `execute_timing_closure -> design_block_design`

### 允许触发的 evidence

- `timing.localized_hotspot`
前提：热点已定位到 interconnect、clocking、reset、AXI fabric、BD 连接拓扑等系统级结构。

### 自动执行

允许自动执行，前提同时满足：

- 目标 BD 区域唯一且属于 AI 管理范围
- 变更只涉及内部连接、参数或局部结构整理
- 不新增外部端口
- 不修改地址映射
- 不改变对外暴露接口契约
- 风险级别不高于 `L2`

### 必须 `requires_confirmation`

- 涉及 clock tree、address map、external interface、系统拓扑变化
- 需要引入新的核心基础设施 IP 且影响系统外部行为
- 风险级别达到 `L3` 或以上

### 必须 `requires_user_input`

- 多个 BD 子图都可能是目标
- 缺少系统级取舍信息，例如 bandwidth / latency / area 优先级

### 必须 `blocked`

- timing evidence 没有指向 BD 范围
- 问题应先回到约束或 IP 级修复

## 6.5 `execute_ila_debug -> execute_timing_closure`

### 允许触发的 evidence

- `ila.timing_like_runtime_issue`

### 自动执行

允许自动执行，前提同时满足：

- ILA 证据已把异常与具体时钟域、吞吐停顿或 CDC 疑点关联
- timing domain 可用
- 已有有效约束 / build 上下文
- proposal 首动作仍是分析/验证型 timing step
- 风险级别不高于 `L2`

### 必须 `requires_confirmation`

- 需要新增高风险时钟例外或大范围约束修改
- 需要切换到激进 timing 策略

### 必须 `requires_user_input`

- 抓到的 probe 无法映射到已知时钟或路径组
- 用户没有给出 timing 成功标准

### 必须 `blocked`

- capture 证据不足，不能支持 timing 推断
- ILA 结果更接近纯功能问题而非 timing 问题

## 6.6 `execute_ila_debug -> run_simulation`

### 允许触发的 evidence

- `ila.reproducible_behavior_trace`
- `ila.hardware_only_symptom`
前提：硬件行为可以转译成仿真刺激、断言或期望。

### 自动执行

允许自动执行，前提同时满足：

- 已有可用 testbench / sim top / harness
- capture 可映射为已有仿真输入模型
- proposal 只触发仿真重放或已有测试重跑
- 风险级别不高于 `L1`

### 必须 `requires_confirmation`

- 为了重放硬件行为，需要持久化生成新的 testbench / assertion / stimulus 文件到用户管理区域
- 需要覆盖现有测试资源而不是新增 AI 管理产物

### 必须 `requires_user_input`

- 缺少仿真入口
- 缺少 capture 到仿真信号的映射
- 缺少期望行为说明

### 必须 `blocked`

- 硬件 capture 无法转译为仿真语义
- 当前工程没有仿真环境

## 7. 统一处置结果

每次跨 domain 评估只能产出以下四类结果之一：

- `auto_execute`
- `requires_confirmation`
- `requires_user_input`
- `blocked`

禁止：

- 同时返回“可自动执行但也建议确认”
- 把“缺输入”和“高风险确认”混成一个状态
- 直接把“暂不处理”当作成功

## 8. `ActionProposal` 生成规则

## 8.1 生成入口

跨 domain `ActionProposal` 必须由 orchestration 根据以下输入统一生成：

- 触发用的 `EvidenceBundle`
- 当前 `WorkflowContext`
- 命中的 `DomainTransitionPolicy`
- 最近一次相关 `DesignDelta`
- 当前 risk policy 和 autonomy policy

adapter 不能自行生成跨 domain 下一跳 proposal。

## 8.2 生成内容

跨 domain proposal 继续沿用现有 `ActionProposal` schema，不在本轮新增公开字段。

但必须满足以下约束：

- `action_type`
必须是目标 domain 的正式动作名，例如 `execute_timing_closure`、`design_ip`

- `target_domain`
必须反映目标 domain，而不是 source domain

- `input_refs`
必须至少包含：
  - 触发 evidence ref
  - 命中的 policy ref
  - 必要的上下文 ref，例如测试入口、约束文件、硬件 target

- `design_delta_preview`
必须始终存在
说明：
  - 对分析型跳转，它表示“操作性 delta 预览”，例如将运行 timing / simulation / ILA capture 的对象和预期副作用
  - 对设计修改型跳转，它表示真实设计改动预览

- `expected_outputs`
必须体现下一跳期望产出的 evidence 或 delta，例如：
  - 新 `EvidenceBundle`
  - 新 `DesignDelta`
  - 新 `ConfirmationRequest`

- `risk_level`
必须由跨 domain 风险评估得出，不能沿用 source domain 的旧风险值

## 9. `WorkflowContext` 需要补充的跨 domain 字段

本轮建议补充以下跨 domain 字段，但不要求本轮立即改现有 schema：

- `domain_state`
说明：按 domain 记录最近状态、最近 evidence、最近任务和 readiness。

- `transition_policy_ref`
说明：记录本 workflow 使用的 policy 版本。

- `last_transition`
说明：记录最近一次 source -> target 跳转及其 disposition。

- `transition_history_refs`
说明：用于审计每次跨 domain 裁决。

- `autonomy_profile`
说明：记录该 workflow 允许自动推进到什么级别，特别是 hardware 相关动作。

- `domain_input_inventory`
说明：聚合 simulation/timing/ILA 各域所需的可恢复输入，例如 testbench、clock target、hardware target、probe goal。

- `evidence_index_by_domain`
说明：维护各 domain 最新且有效的 evidence ref，避免跨 domain 时反复扫描全量 evidence。

- `cross_domain_goal_state`
说明：记录当前 workflow 是在追求功能一致性、时序收敛、硬件对齐还是综合目标。

## 10. `get_workflow_events` public 后的跨 domain 事件策略

## 10.1 是否新增 public event type

本轮不建议新增新的 public `event_type`。

原因：

- `get_workflow_events` 刚进入 public，事件类型不宜立即扩张
- 跨 domain 语义可以投影到现有 public event type
- 新增 public event type 会立即引入新的兼容冻结成本

## 10.2 public 事件如何表达跨 domain

跨 domain 事件继续复用以下已冻结 public event type：

- `action_proposed`
- `requires_confirmation`
- `requires_user_input`
- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_blocked`

本轮建议冻结以下 public 投影语义：

- `details.target_domain`
继续表达 proposal 或执行的目标 domain

- `details.control_action`
继续表达当前控制动作，例如 dispatch / wait_input / wait_confirmation / block

- `extensions.transition`
建议作为稳定子对象承载跨 domain 元数据：
  - `source_domain`
  - `target_domain`
  - `transition_id`
  - `disposition`
  - `policy_ref`

说明：

- 本轮先冻结语义，不直接扩 public 方法名
- 如果后续要把 `extensions.transition` 升格为显式 schema 字段，需要单独走 public freeze review

## 10.3 internal workflow event

internal orchestration event 建议新增以下 draft/internal 事件类型：

- `transition_evaluated`
- `transition_selected`
- `transition_rejected`

这些事件只用于内部调试和审计，不直接承诺为 public event type。

## 11. 风险分层与确认边界

## 11.1 自动执行上限

跨 domain 自动执行只允许覆盖：

- 分析型跳转
- 低风险验证跳转
- AI 管理范围内、可逆且局部化的低风险设计改动

## 11.2 必须确认的通用条件

以下情况不论具体 path，统一进入 `requires_confirmation`：

- 涉及硬件副作用
- 涉及用户自写 RTL / IP / testbench 的持久修改
- 涉及对外接口、地址映射、协议语义或系统拓扑变化
- 涉及高风险 timing 例外或大范围约束改写
- 风险级别达到 `L3` 或以上

## 11.3 必须补输入的通用条件

以下情况统一进入 `requires_user_input`：

- 缺少 domain 入口信息
- 缺少成功标准或 tradeoff 偏好
- 缺少 source evidence 到 target domain 的映射
- 存在多个候选目标对象，无法唯一定位

## 11.4 必须阻断的通用条件

以下情况统一进入 `blocked`：

- source -> target 边不在 policy graph 中
- evidence 不足以支持该跳转
- target domain 当前不可用
- 当前 workflow policy 显式禁止该类跳转

## 12. 对下游实施的直接约束

- orchestration 必须把跨 domain 规则集中到统一 transition policy registry
- adapter 不得自行决定跨 domain 下一步
- workflow manager 必须把跨 domain 决策写入可审计事件
- public `get_workflow_events` 不新增方法，只扩充投影语义
- `timing_closure` / `ila_debug` 仍然保持 draft/internal 能力定位，不因为被其他 domain 触发就自动成为 public

## 13. 本轮建议新增的 schema

本轮新增：

- [domain-transition-policy.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/domain-transition-policy.schema.json)

本轮不直接修改：

- public MCP 方法名
- v1 冻结接口
- public workflow event type 列表

## 14. 仍需 PM 或下游确认的事项

- 是否接受 `run_simulation -> execute_ila_debug` 默认以 `requires_confirmation` 为主路径
- 是否接受 `timing -> design_block_design` 只对 AI 管理范围内的低风险内部结构修改开放自动执行
- 是否接受 `extensions.transition` 先按稳定语义冻结、后续再决定是否升级为显式 public schema 字段
- 是否接受 internal event 新增 `transition_evaluated` / `transition_selected` / `transition_rejected`

## 15. 本轮架构结论

- v2 必须引入统一 `DomainTransitionPolicyGraph`
- 跨 domain 下一步只能由 orchestration 基于 evidence 和 policy 生成
- `ActionProposal` 仍是唯一合法的下一步执行对象
- 自动执行、确认、补输入、阻断四类结果必须统一裁决
- public event 在本轮不新增新类型，而是冻结跨 domain 投影语义
- 本文档可作为后续跨 domain 自动闭环实现的正式架构输入

## 16. Post-Design Reentry Boundary

当 `timing -> design_ip` 与 `timing -> design_block_design` 已真正进入 workflow 主路径后，v2 还需要冻结“设计修改后如何自动回到验证/收敛域”的第二批边界。
该部分统一以下列文档为准：

- [FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md)

补充边界如下：

- 第二批优先冻结 `design_ip -> execute_timing_closure` 与 `design_block_design -> execute_timing_closure`
- 这两条边的第一跳必须优先是 `post_design_timing_revalidation`
- `design -> run_simulation` 本轮不纳入默认冻结 graph

## 17. Block-Design To Simulation Reentry

当 system-level coverage / proof 已进入可审计、可被 workflow 消费的正式对象后，`design_block_design -> run_simulation` 不再保持架构级默认阻断。

该部分统一以下列文档为准：

- [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)

补充边界如下：

- 该边建议进入默认 `DomainTransitionPolicyGraph`
- 该边属于 `post_design_functional_revalidation`
- 默认 disposition 为 `requires_confirmation`
- 该边不是低风险普适自动边
- 只有 strong proof、target 对齐、无 blocked gap、且复用既有 testbench/oracle/stimulus 的极窄场景才允许 `auto_execute`

# FPGA MCP v2 架构交接文档

## 1. 文档目的

本文档定义 v2 第一轮的系统架构边界，目标不是扩展一批零散能力，而是冻结一套可实施的“AI 自动设计、验证、调试、收敛”统一闭环架构。

本文档直接面向以下下游角色：

- 流程与编排工程师
- 工具链适配工程师
- Vivado GUI 会话工程师
- MCP 接口实现角色

本文档覆盖：

- 统一上下文模型
- 自动执行与用户确认边界
- 高风险动作分级
- 跨能力域共享协议
- v2 MCP / orchestration / adapter / session 分层边界

本文档不展开：

- 具体 Tcl 命令
- 具体 GUI 自动切换脚本
- 具体 IP 参数库和启发式规则实现

## 2. v2 架构目标

v2 的系统目标不是“多做几个工具操作”，而是让 AI 在已有工程上下文内，围绕同一条闭环工作流完成：

1. 设计：IP / Block Design / 参数推导
2. 验证：仿真 / 检查点 / 结果摘要
3. 调试：ILA 插入 / 采样 / 分析
4. 收敛：时序分析 / 约束生成 / 重跑 / 对比

因此 v2 的架构必须满足三件事：

- 所有能力域共享同一套上下文对象，而不是各自维护私有输入输出。
- 所有自动化动作都经过同一套风险判定和确认机制。
- 仿真、ILA、时序结果必须进入同一条证据链，供后续动作复用。

## 3. 核心结论

### 3.1 统一闭环对象

v2 新增六个架构级对象：

- `WorkflowContext`
- `ParameterInferenceResult`
- `DesignDelta`
- `EvidenceBundle`
- `ActionProposal`
- `ConfirmationRequest`

### 3.2 自动执行边界

AI 可以自动执行的前提必须同时满足：

- 上下文完整到足以支持可靠推导。
- 动作风险等级不高于当前策略允许的级别。
- 变更范围受控，且可审计、可回滚或可局部重建。
- 不涉及 PM 已明确要求高风险确认的动作。

### 3.3 用户确认边界

以下情况必须返回用户确认，不允许静默自动执行：

- 关键输入不足，且缺失会影响设计语义正确性。
- 将要修改用户已有 RTL / XDC / BD 主文件，而不是 AI 生成区域。
- 将要应用高风险约束：
  - `set_false_path`
  - `set_multicycle_path`
  - `set_clock_groups`
- 将要执行高风险硬件动作：
  - 重编程设备
  - 修改调试插桩并重建 bitstream
  - 影响共享硬件目标的动作
- 多轮自动收敛继续推进到第二轮及以后，且收益/风险比不再明确。

### 3.4 统一协议

v2 所有能力域都必须共享这三类标准化产物：

- 参数推导结果：`ParameterInferenceResult`
- 证据包：`EvidenceBundle`
- 变更包：`DesignDelta`

### 3.5 分层新增边界

v2 在 v1 基础上新增但不打破 v1 分层：

- MCP 层新增“意图级”和“确认级”接口，不直接编排底层细节。
- orchestration 层新增“闭环控制器”和“风险仲裁器”。
- adapter 层新增 IP / BD / simulation / ILA / timing closure 结果标准化。
- session 层新增 BD / simulation / hardware manager / timing review 的可视上下文路由。

## 4. 系统上下文图

```mermaid
flowchart LR
    A["MCP Client / AI Agent"] --> B["MCP v2 Intent API"]
    B --> C["Workflow Orchestrator"]
    C --> D["Context Registry"]
    C --> E["Risk Evaluator"]
    C --> F["Confirmation Gate"]
    C --> G["Loop Controller"]
    C --> H["Capability Adapters"]
    H --> I["IP Adapter"]
    H --> J["BD Adapter"]
    H --> K["Simulation Adapter"]
    H --> L["ILA Adapter"]
    H --> M["Timing Closure Adapter"]
    C --> N["Vivado Session Router"]
    N --> O["Vivado GUI / Hardware Manager"]
    C --> P["Evidence Store"]
    C --> Q["Artifact Store"]
```

## 5. 统一上下文模型

## 5.1 WorkflowContext

`WorkflowContext` 是 v2 的一级闭环上下文对象，挂载在 `workspace` 之上。

建议字段：

```json
{
  "workflow_id": "wf_xxx",
  "workspace_id": "ws_xxx",
  "project_path": "D:/repo/demo/top.xpr",
  "active_bd_path": "design_1.bd",
  "toolchain_id": "vivado_2025_2",
  "session_id": "vs_xxx",
  "design_intent": {
    "goal": "Build a GPIO-based PS/PL control path",
    "constraints": ["Use AXI GPIO", "Expose one interrupt"],
    "verification_goal": "Verify PS can read/write GPIO"
  },
  "hardware_context": {
    "device": "xc7z020clg400-1",
    "board": null,
    "clocks": ["pl_clk0@100MHz"],
    "resets": ["peripheral_aresetn"]
  },
  "risk_policy": {
    "auto_execute_max_level": "L2",
    "allow_generated_area_mutation": true,
    "allow_shared_hardware_actions": false
  },
  "evidence_refs": ["ev_sim_001", "ev_timing_003"],
  "artifact_refs": ["art_bd_wrapper_1", "art_tb_1"],
  "loop_state": "designing"
}
```

### 5.1.1 设计要求

- `WorkflowContext` 必须可被 IP / BD / simulation / ILA / timing closure 共享。
- `WorkflowContext` 不能只是项目路径集合，还必须包含设计意图、风险策略、已有证据和执行阶段。
- v2 的所有高层 MCP 请求都必须能够映射到一个 `WorkflowContext`。

## 5.2 DesignIntent

`DesignIntent` 是 AI 自动化的语义输入，不等于底层参数。

建议字段：

- `goal`
- `functional_requirements`
- `interface_requirements`
- `verification_goal`
- `debug_goal`
- `closure_goal`
- `user_constraints`

说明：

- Block Design、IP、simulation、ILA、timing closure 都必须消费 `DesignIntent`。
- 参数推导层不能绕过 `DesignIntent` 只看静态工程结构。

## 5.3 DesignSubject

`DesignSubject` 用来统一标识当前 AI 正在处理的对象。

标准类型：

- `project`
- `ip`
- `block_design`
- `simulation`
- `ila_debug`
- `timing_closure`

建议字段：

```json
{
  "subject_type": "block_design",
  "subject_ref": "design_1.bd",
  "upstream_refs": ["ps7_0", "axi_gpio_0"],
  "downstream_refs": ["wrapper:design_1_wrapper.v"]
}
```

## 5.4 EvidenceBundle

`EvidenceBundle` 是 v2 的统一证据协议，仿真、ILA、时序结果都必须落到同一结构。

证据来源类型：

- `simulation`
- `ila`
- `timing`
- `synthesis`
- `implementation`
- `validation`

证据统一作用：

- 为后续参数推导提供输入。
- 为后续闭环动作提供判断依据。
- 为用户提供可审计总结。

## 5.5 DesignDelta

`DesignDelta` 表示 AI 建议或已应用的设计变更，不区分能力域。

可能内容：

- 新增/修改 RTL
- 新增/修改 XDC
- 新增/修改 BD
- 新增 testbench / 仿真配置
- 插入 ILA / probe / trigger
- 修改工程引用或 wrapper

要求：

- 所有自动执行都必须生成 `DesignDelta` 预览或结果。
- `DesignDelta` 必须可定位、可审计、可由确认机制消费。
- 本轮冻结对应 schema 草案：
  - `schemas/orchestration/design-delta.schema.json`

## 6. 统一共享协议

## 6.1 ParameterInferenceResult

所有参数推导输出都必须采用统一结构，不允许 Block Design、仿真、ILA、timing closure 各自返回私有格式。

最小字段：

- `request_id`
- `domain`
- `subject_ref`
- `status`
- `inferred_parameters`
- `assumptions`
- `uncertainties`
- `missing_inputs`
- `evidence_refs`
- `confidence`
- `execution_recommendation`

状态：

- `resolved`
- `needs_user_input`
- `needs_confirmation`
- `insufficient_context`

## 6.2 EvidenceBundle

统一字段：

- `evidence_id`
- `domain`
- `producer_task_id`
- `subject_refs`
- `summary`
- `status`
- `metrics`
- `findings`
- `artifacts`
- `captured_at`

说明：

- 仿真结果必须进入 `EvidenceBundle(domain=simulation)`。
- ILA 采样结果必须进入 `EvidenceBundle(domain=ila)`。
- 时序结果必须进入 `EvidenceBundle(domain=timing)`。
- 后续自动收敛逻辑只能消费 `EvidenceBundle`，不能直接耦合底层工具私有输出。

## 6.3 ActionProposal

`ActionProposal` 用于表达下一步动作计划，供自动执行或确认机制消费。

建议字段：

- `proposal_id`
- `workflow_id`
- `action_type`
- `target_domain`
- `input_refs`
- `design_delta_preview`
- `expected_outputs`
- `risk_level`
- `requires_confirmation`

本轮冻结对应 schema 草案：

- `schemas/orchestration/action-proposal.schema.json`

## 6.4 ConfirmationRequest

`ConfirmationRequest` 是 v2 新增协议，用于承接高风险动作确认。

触发条件：

- 风险等级超过 `risk_policy.auto_execute_max_level`
- 变更目标是用户主文件
- 动作不可逆或副作用超出当前 workflow
- 约束属于高风险时序约束

## 7. 自动执行与用户确认边界

## 7.1 AI 可自动执行的情况

AI 可以自动执行的典型动作：

- 读取工程、BD、report、仿真结果、ILA 结果
- 生成参数推导结果
- 在 AI 生成区域创建 RTL / testbench / wrapper 草稿
- 在新建或 AI 托管的 BD 中补齐低风险连接与参数
- 运行仿真并生成结构化结果
- 读取 timing summary / worst paths 并提出基础约束建议
- 应用低风险基础约束：
  - `create_clock`
  - `create_generated_clock`
  - `set_input_delay`
  - `set_output_delay`
- 执行单轮、低风险、可审计的“约束调整 -> 重跑 -> 对比”

自动执行的必要条件：

- 推导置信度达到策略阈值
- 没有关键缺失输入
- 不涉及高风险动作
- 变更可审计

## 7.2 必须返回用户确认的情况

以下情况必须返回 `ConfirmationRequest`：

- 将修改用户已有 RTL / XDC / BD 主文件
- 将删除、替换或大规模重写已有工程对象
- 将应用高风险约束：
  - `set_false_path`
  - `set_multicycle_path`
  - `set_clock_groups`
- 将把 ILA 从“建议/草稿”推进到“修改主设计并重建 bitstream”
- 将对硬件目标执行潜在影响较大的动作：
  - 下载 bitstream
  - 重新配置 ILA 所需的实现/上板闭环
  - 影响共享板卡状态
- 参数推导存在多个等价候选，且无法依据上下文可靠裁决

## 7.3 必须返回最小补充输入的情况

以下情况不是“确认风险”，而是“缺少必要输入”：

- 无法确定主时钟频率
- 无法确定地址空间分配策略
- 无法确定仿真目标 top / testbench
- 无法确定 ILA 采样对象
- 无法判断时序问题是约束缺失还是结构瓶颈

此时必须返回：

- 缺失字段
- 缺失原因
- 建议提问文本
- 若继续自动执行会产生的风险

不能把这类场景伪装成默认猜测。

## 8. 高风险动作分级

## 8.1 风险等级

### `L0` 观察型

只读、无副作用：

- 查询
- 报告读取
- 参数推导
- 证据分析

默认自动执行。

### `L1` 草稿型

局部、可丢弃、默认不触碰用户主文件：

- 生成 RTL 草稿
- 生成 testbench 草稿
- 生成仿真方案草稿
- 生成约束建议草稿

默认自动执行。

### `L2` 受控变更型

对工程有真实影响，但范围受控、可审计：

- 将 AI 生成 IP 加入工程
- 在 AI 托管 BD 中新增/连接常用 IP
- 应用基础时钟 / I/O 约束
- 执行一轮低风险自动收敛
- 运行仿真、生成 wrapper、validate BD

默认可自动执行，但必须记录 `DesignDelta` 和 `EvidenceBundle`。

### `L3` 高风险变更型

可能掩盖真实问题、破坏用户主设计语义或影响共享目标：

- `set_false_path`
- `set_multicycle_path`
- `set_clock_groups`
- 修改用户已有 XDC 主文件
- 修改已有主 RTL / 主 BD
- 插入 ILA 并推动重新实现/上板
- 自动进入第二轮及以上时序收敛

默认必须确认。

### `L4` 破坏性/外部副作用型

不可逆、影响范围超出当前 workflow：

- flash 编程
- 删除工程/BD/IP
- 批量替换用户主设计
- 在共享设备上执行破坏性调试动作

默认禁止自动执行，必须显式确认，必要时要求额外保护策略。

## 8.2 风险裁决器

orchestration 层必须实现统一 `RiskEvaluator`，输入：

- `WorkflowContext`
- `ActionProposal`
- `ParameterInferenceResult`
- `DesignDelta`

输出：

- `risk_level`
- `decision`
  - `auto_execute`
  - `requires_confirmation`
  - `requires_user_input`
  - `blocked`
- `decision_reason`

## 9. 跨能力域数据流

```mermaid
flowchart TD
    A["DesignIntent"] --> B["Parameter Inference"]
    B --> C["ActionProposal"]
    C --> D["Risk Evaluator"]
    D -->|auto| E["Capability Adapter Execute"]
    D -->|confirm| F["ConfirmationRequest"]
    D -->|need input| G["Minimal Input Request"]
    E --> H["DesignDelta"]
    E --> I["EvidenceBundle"]
    H --> J["WorkflowContext Update"]
    I --> J
    J --> K["Loop Controller"]
    K --> B
```

### 9.1 统一闭环规则

- 参数推导不是终点，必须生成 `ActionProposal`。
- 执行不是终点，必须沉淀 `DesignDelta` 和 `EvidenceBundle`。
- 仿真、ILA、时序都不是孤立功能，必须更新 `WorkflowContext`。
- 下一轮动作只能基于更新后的 `WorkflowContext` 继续，而不能直接串底层工具返回。

### 9.2 三类证据进入闭环的方式

`simulation`
- 提供行为正确性、断言、状态机、ready/valid、reset 后行为证据。

`ila`
- 提供上板真实行为、触发点、时序边界下的运行证据。

`timing`
- 提供物理实现、约束覆盖、热点路径、收敛趋势证据。

闭环控制要求：

- timing closure 可以消费 simulation / ila 的证据，但不能反向假设它们总是可靠替代 timing 报告。
- simulation 和 ILA 的结论可以影响是否继续做结构调整，而不只是约束调整。

## 10. v2 分层边界

## 10.1 MCP 层

v2 MCP 层新增职责：

- 暴露意图级接口，而不是仅暴露原子工具命令。
- 暴露确认级接口。
- 暴露统一上下文查询接口。

MCP 层不负责：

- 参数推导具体实现
- 风险裁决
- 多轮闭环状态推进

建议 v2 MCP 接口族示例草案名如下：

- `v2_start_design_workflow`
- `v2_infer_parameters`
- `v2_apply_design_proposal`
- `v2_run_verification`
- `v2_run_debug_capture`
- `v2_run_timing_closure`
- `v2_confirm_action`
- `v2_get_workflow_context`

说明：

- 以上名称在本轮架构文档中属于“示例草案名”，用于表达接口分层和职责边界。
- 它们不是本轮已冻结的正式外露 MCP 方法名。
- 正式方法名需由 MCP 接口实现角色与 PM 在下一轮联合冻结后才能对外承诺。

## 10.2 orchestration 层

v2 orchestration 层新增四个子模块：

- `InferenceCoordinator`
- `RiskEvaluator`
- `LoopController`
- `ConfirmationGate`

职责：

- 统一组织参数推导
- 统一裁决自动执行与确认边界
- 管理多轮闭环
- 汇总 `DesignDelta` 和 `EvidenceBundle`

orchestration 层不负责：

- 具体工具命令
- 具体 GUI 打开动作

## 10.3 adapter 层

adapter 层必须按能力域拆分，但输出必须统一：

- `IPDesignAdapter`
- `BlockDesignAdapter`
- `SimulationAdapter`
- `ILADebugAdapter`
- `TimingClosureAdapter`

统一要求：

- 输入接收 `WorkflowContext`、域内请求和必要参数
- 输出统一为 `AdapterOperationResult + DesignDelta + EvidenceBundle`
- 不得自行决定是否需要用户确认

## 10.4 session 层

v2 session 层新增的是“逻辑可视上下文路由”，不一定意味着多个新进程。

必须支持的逻辑可视上下文：

- `ip_design_review`
- `block_design_editor`
- `simulation_waveform`
- `hardware_manager`
- `ila_capture_review`
- `timing_closure_review`

session 层职责：

- 将 `VisibleStep` 映射到 GUI 上下文
- 管理硬件管理器和设计视图切换
- 维护 v2 新上下文的探活和降级语义

## 11. 建议的 v2 可视步骤标准名

新增建议标准名：

- `ip_design_review_opened`
- `block_design_editor_opened`
- `simulation_waveform_opened`
- `hardware_manager_opened`
- `ila_capture_opened`
- `timing_closure_review_opened`
- `confirmation_review_opened`

规则：

- `VisibleStep` 仍然与后端阶段分离。
- 确认请求本身也应有 GUI 可视上下文，便于用户理解风险动作。

## 12. 下游可直接实施的协议约束

## 12.1 参数推导协议

下游必须使用统一 `ParameterInferenceResult`。

禁止：

- Block Design 自己定义一套“参数建议对象”
- 仿真自己定义一套“运行计划对象”且不带推导依据
- ILA 自己定义一套“probe 推荐对象”且不带不确定项

## 12.2 证据协议

下游必须把仿真、ILA、时序结果统一写成 `EvidenceBundle`。

禁止：

- 仅返回原始报告路径
- 仅返回日志字符串
- 仅返回自由文本总结

## 12.3 变更协议

下游对工程做出的任何真实修改都必须落入 `DesignDelta`。

禁止：

- 直接执行修改但不产出变更说明
- 自动收敛后只给“成功/失败”而没有前后对比

## 13. 需要下游协作确认的事项

### 13.1 流程与编排工程师

需要确认：

- 多轮闭环状态机是否采用“单 workflow 多 iteration”还是“主任务 + 子任务”模型
- `requires_confirmation` 是否作为任务中间态还是独立响应对象

### 13.2 工具链适配工程师

需要确认：

- 各 adapter 能否稳定输出结构化 `DesignDelta`
- ILA 采样结果最小结构化粒度
- timing closure 在 P0 是否只做约束层自动化，还是允许少量结构修改建议

### 13.3 Vivado GUI 会话工程师

需要确认：

- `hardware_manager` 与普通设计会话的共存策略
- 仿真波形、ILA 采样、timing review 三类上下文的稳定切换策略

### 13.4 MCP 接口实现角色

需要确认：

- `requires_confirmation` 的最终外壳挂在哪一层 schema
- 意图级 MCP 接口是直接暴露还是分阶段暴露

## 14. 本轮架构结论

- v2 必须围绕统一闭环建模，而不是一组分散工具能力。
- `WorkflowContext`、`ParameterInferenceResult`、`DesignDelta`、`EvidenceBundle`、`ActionProposal`、`ConfirmationRequest` 是 v2 第一轮必须冻结的统一对象。
- 自动执行边界与确认边界必须由 orchestration 统一裁决，adapter 不得各自为政。
- 仿真、ILA、时序结果必须进入同一证据链，才能支撑真正的自动闭环。
- 高风险动作必须有统一风险分级和确认机制，尤其是高风险约束和硬件副作用动作。
- 本文档可以直接作为 v2 第一批下游线程的实施输入。

## 15. v2 Public API Stability Boundary

本文件冻结的是 v2 的统一闭环对象、分层职责和自动执行边界，不直接等同于“正式公开 MCP 方法已经全部冻结”。

v2 正式公开 MCP surface 的方法冻结、envelope 冻结和长期共存策略，统一以下列评审文档为准：

- [FPGA_MCP_V2_PUBLIC_API_FREEZE_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PUBLIC_API_FREEZE_REVIEW.md)
- [FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md)
- [FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md)
- [FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_REENTRY_ARCHITECTURE.md)
- [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
- [FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md)
- [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)
- [FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md)

补充边界如下：

- 本文件中出现的 `v2_*` MCP 方法名仍然只是分层示例草案名，不是正式外露 API 名。
- `public_candidate` 只应用于冻结评审阶段，不应作为长期公开层继续存在。
- PM 批准后，长期目标层次应收敛为：
  - v1 frozen public
  - v2 public
  - v2 draft/internal

## 16. Cross-Domain Auto Loop Boundary

v2 phase-2 后续不再只关注单 domain 自闭环，而是需要统一冻结跨 domain 自动链路。
该部分的正式架构边界、transition policy、evidence trigger、风险处置和 public event 投影策略，统一以下列文档为准：

- [FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md)

补充边界如下：

- orchestration 必须统一拥有跨 domain 下一跳裁决权
- adapter 只能输出 domain 内 evidence 和执行结果，不能私自跳转
- 跨 domain 自动闭环不等于新增 public MCP 方法
- `timing_closure` 与 `ila_debug` 即使被其他 domain 触发，也仍保持 draft/internal 能力定位，直到单独冻结

## 17. Block-Design Simulation Reentry Boundary

当 toolchain 已能稳定产出可审计的 system/integration coverage 对象后，`design_block_design -> run_simulation` 的正式边界不再延续“默认阻断”结论。该部分统一以下列文档为准：

- [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)

补充边界如下：

- 该边建议进入默认 `DomainTransitionPolicyGraph`
- 默认 disposition 为 `requires_confirmation`
- 仅在 strong proof、target 对齐、无 blocked gap、且完全复用既有 simulation 入口时允许 `auto_execute`
- `WorkflowContext` 本轮不新增新的必填 coverage 顶层字段
- public event 的 coverage transition 语义继续保持语义冻结，不在本轮升级为显式 schema

## 18. Phase-2 Capability Checkpoint

当 phase-2 的核心 cross-domain 主路径和 post-design reentry 主路径均已打通后，v2 需要有一个明确的阶段性冻结点，防止继续把 companion payload、高波动 risk 语义和新的 public surface 混入本阶段。

该部分统一以下列文档为准：

- [FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md)

补充边界如下：

- phase-2 应冻结为“统一 cross-domain graph + 统一风险裁决 + 统一 context/evidence/delta/proposal 对象”的 checkpoint
- 已实现的 companion payload 不应因为存在而自动上提为正式 schema 或 public surface
- public event 的 transition / coverage 相关字段继续保持语义冻结
- `timing_closure` 与 `ila_debug` 仍保持 draft/internal 能力定位

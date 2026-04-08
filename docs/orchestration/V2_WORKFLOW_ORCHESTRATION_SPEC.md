# FPGA MCP v2 Workflow Orchestration Spec

## 1. Scope

本文定义 v2 第一轮的闭环编排模型，用于把 AI 自动设计、验证、调试、时序收敛组织成可持续迭代的 workflow。

本轮目标：

- 为 v2 建立 workflow 级主模型，而不是继续堆积孤立 task。
- 承接已冻结统一对象：
  - `WorkflowContext`
  - `ParameterInferenceResult`
  - `DesignDelta`
  - `EvidenceBundle`
  - `ActionProposal`
  - `ConfirmationRequest`
- 保持 v1 已冻结语义不变：
  - 不修改 v1 `TaskState`
  - 不修改 v1 `TaskStage`
  - 不修改 v1 `VisibleStep`
- 本轮不冻结正式对外 MCP 方法名。

非目标：

- 不在本轮定义最终公开 MCP method names。
- 不在本轮把 `ActionProposal` 下沉给 adapter。
- 不在本轮改变 adapter 已经稳定输出的 `data.design_deltas` / `data.evidence_bundles` 结构。

## 2. Core Decision

### 2.1 v2 主结构

v2 采用：

- `WorkflowContext` 作为一级闭环实体
- `WorkflowIteration` 作为 workflow 内的多轮推进单元
- v1 leaf execution task 作为具体执行壳

本轮明确不采用“对外暴露主任务 + 子任务”的主结构。

原因：

- v1 已有 task / stage / visible-step 语义，直接复用 leaf task 成本最低。
- workflow 是闭环规划与证据沉淀实体，task 是一次具体执行实体，两者职责不同。
- 如果把 workflow 强行压成父任务，会把“确认 / 补充输入 / 阻断”这些非执行状态混入 v1 task state，破坏 v1 冻结语义。

### 2.2 结论

- v2 的主状态机在 workflow 层。
- v1 task 继续只表示一次具体执行。
- 一个 workflow 可以包含多个 iteration。
- 一个 iteration 可以派发零个或多个 leaf task。

## 3. Entity Model

### 3.1 WorkflowContext 落点

`WorkflowContext` 是独立实体，挂在 `workspace` 之上，由 `WorkflowManager` 持有，而不是简单附着在单个 task 上。

关系如下：

- `workspace` -> 0..n `WorkflowContext`
- `WorkflowContext` -> 1..n `WorkflowIteration`
- `WorkflowIteration` -> 0..n leaf `TaskRecord`

本轮要求：

- 所有 v2 高层意图请求都必须映射到一个 `WorkflowContext`
- `WorkflowContext` 必须能跨 IP / BD / simulation / ILA / timing 共用
- `WorkflowContext` 必须沉淀：
  - 设计意图
  - 风险策略
  - 当前执行阶段
  - 已有证据 refs
  - 已有变更 refs
  - 待确认动作

### 3.2 WorkflowIteration

`WorkflowIteration` 是 workflow 的单轮闭环推进记录，最少包含：

- `iteration_id`
- `workflow_id`
- `index`
- `phase`
- `decision_mode`
- `child_task_ids`
- `parameter_inference_result`
- `action_proposal`
- `confirmation_request`
- `design_deltas`
- `evidence_bundles`

语义：

- iteration 是 workflow 内部推进单元，不是新的公开任务类型。
- 每一轮都必须能回答：
  - 本轮根据什么上下文做判断
  - 生成了什么计划
  - 是否执行了 task
  - 产生了什么变更和证据
  - 为什么进入下一轮或暂停

### 3.3 Leaf Task

leaf task 继续复用 v1 task 模型：

- `TaskState`
- `TaskStage`
- `VisibleStep`
- `TaskResult`

v2 不增加新的 v1 task state。

## 4. WorkflowContext 生命周期

### 4.1 创建

当上层发起任一 v2 高层意图时，编排层必须：

1. 解析输入意图与 workspace
2. 查找可复用的 `WorkflowContext`
3. 若无可复用上下文，则创建新的 `WorkflowContext`

创建时至少初始化：

- `workflow_id`
- `workspace_id`
- `project_path`
- `toolchain_id`
- `session_id`
- `design_intent`
- `hardware_context`
- `risk_policy`
- `loop_state=draft`

### 4.2 运行中更新

每轮 iteration 完成后，`WorkflowContext` 必须更新：

- `current_iteration_index`
- `last_parameter_inference_ref`
- `last_action_proposal_ref`
- `delta_refs`
- `evidence_refs`
- `artifact_refs`
- `pending_confirmation_id`
- `loop_state`

其中：

- `delta_refs` / `evidence_refs` 是 workflow 级一等索引
- iteration 内保留本轮完整对象快照，便于下一轮直接规划

### 4.3 暂停

workflow 可以在以下情况下暂停：

- `waiting_for_input`
- `waiting_for_confirmation`
- `blocked`

暂停时不要求 leaf task 处于等待态；leaf task 可以已经结束，而 workflow 继续保持待决状态。

### 4.4 结束

workflow 结束条件：

- `succeeded`
- `failed`
- `canceled`

结束后保留：

- 全部 iteration 记录
- 聚合后的 delta / evidence refs
- 最后一次 action / inference 摘要

## 5. State Machine

### 5.1 Workflow State

v2 workflow 使用独立状态，不复用 v1 task state：

- `draft`
- `running`
- `waiting_for_input`
- `waiting_for_confirmation`
- `blocked`
- `succeeded`
- `failed`
- `canceled`

### 5.2 Iteration Phase

本轮定义的 iteration phase：

- `intent_sync`
- `parameter_inference`
- `action_planning`
- `risk_evaluation`
- `execution_dispatch`
- `evidence_ingest`
- `context_update`
- `iteration_finalize`

### 5.3 四种分支

在 `risk_evaluation` 之后，workflow 必须进入四种分支之一：

1. `auto_execute`
   - orchestration 生成 `ActionProposal`
   - 风险评估允许自动执行
   - 派发 leaf task
   - 回收 `DesignDelta` / `EvidenceBundle`
   - 更新 `WorkflowContext`
2. `requires_confirmation`
   - orchestration 生成 `ActionProposal`
   - orchestration 生成 `ConfirmationRequest`
   - workflow 进入 `waiting_for_confirmation`
   - 不继续下发高风险执行动作
3. `requires_user_input`
   - 参数推导无法闭合
   - workflow 进入 `waiting_for_input`
   - 记录最小补充输入需求
4. `blocked`
   - 缺少前置条件或存在无法自动解决的硬阻断
   - workflow 进入 `blocked`
   - 不派发执行 task

### 5.4 状态机草案

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> running: workflow_start
    running --> running: iteration_auto_execute
    running --> waiting_for_input: requires_user_input
    running --> waiting_for_confirmation: requires_confirmation
    running --> blocked: blocked
    running --> succeeded: loop_exit_success
    running --> failed: unrecoverable_failure
    running --> canceled: cancel_workflow
    waiting_for_input --> running: input_supplied
    waiting_for_confirmation --> running: confirmation_approved
    waiting_for_confirmation --> canceled: confirmation_rejected_or_cancel
    blocked --> running: manual_unblock
```

## 6. Object Carriage

### 6.1 ParameterInferenceResult

`ParameterInferenceResult` 进入编排层的方式：

- iteration 内：
  - 作为 `parameter_inference_result` 完整快照保存
- workflow 上下文：
  - 记录 `last_parameter_inference_ref`
- 若推导由 leaf task 产出：
  - 原样保留在 `TaskResult.outputs.data.parameter_inference_result`

本轮结论：

- `ParameterInferenceResult` 是 iteration 级核心对象
- 也是 workflow 决策依据
- 不是 adapter 私有返回

### 6.2 DesignDelta / EvidenceBundle

本轮采用“两层承载”。

#### leaf task 层

adapter 输出保持不变，继续放在：

- `TaskResult.outputs.data.design_deltas`
- `TaskResult.outputs.data.evidence_bundles`

这层是 phase 1 的原始来源，不做结构改写。

#### workflow 层

orchestration 在 ingestion 时做提升：

- iteration 内保存本轮完整对象快照：
  - `design_deltas`
  - `evidence_bundles`
- workflow 上下文保存聚合 refs：
  - `delta_refs`
  - `evidence_refs`
- workflow result 保存聚合 refs，并允许附带最新 iteration 摘要

本轮不把 `DesignDelta` / `EvidenceBundle` 直接提升为 v1 `TaskResult` 一级字段。

结论：

- leaf task 继续保留在 `outputs.data.*`
- workflow 层新增一等 refs 聚合

### 6.3 ActionProposal

`ActionProposal` 由 orchestration 生成，不由 adapter 生成。

生成时机：

- 基于 `WorkflowContext`
- 基于本轮 `ParameterInferenceResult`
- 基于已有 `EvidenceBundle`
- 基于风险策略

进入位置：

- iteration 内保存完整对象
- workflow 上下文保存 `last_action_proposal_ref`
- workflow event 流可以发出 `action_proposed`

### 6.4 ConfirmationRequest

`ConfirmationRequest` 由 orchestration 生成，不由 adapter 生成。

进入位置：

- iteration 内保存完整对象
- workflow 上下文保存 `pending_confirmation_id`
- workflow event 流发出 `requires_confirmation`
- workflow result 在挂起时可携带 `pending_confirmation`

## 7. requires_confirmation 语义

本轮结论：

- `requires_confirmation` 不是 v1 `TaskState`
- `requires_confirmation` 不是 leaf task 的特殊终态
- `requires_confirmation` 是 workflow 层的决策结果和事件节点

具体表现：

- workflow 决策模式：
  - `WorkflowDecisionMode.REQUIRES_CONFIRMATION`
- workflow 状态：
  - `WorkflowState.WAITING_FOR_CONFIRMATION`
- workflow 事件：
  - `event_type=requires_confirmation`
- workflow 结果：
  - 可返回 `pending_confirmation`

这样可以保证：

- v1 task state 不被污染
- 高风险确认留在闭环主状态机
- 后续正式 MCP 外壳仍可在接口层决定，不在本轮冻结

## 8. 下一轮动作的生成责任

当 simulation / ILA / timing / synthesis / implementation 结果返回后：

- adapter 负责输出结构化 `DesignDelta` / `EvidenceBundle`
- orchestration 负责：
  - 更新 `WorkflowContext`
  - 基于更新后的上下文生成下一轮 `ActionProposal`
  - 运行风险裁决

本轮明确不允许：

- 由 adapter 直接生成 `ActionProposal`
- 由 orchestration 跳过 `WorkflowContext` 直接串联底层工具结果

## 9. Relationship With v1

v1 冻结语义保持不变：

- v1 `TaskState` 不新增 `requires_confirmation`
- v1 `TaskStage` 不引入 workflow phase
- v1 `VisibleStep` 继续只描述 GUI 可视承载动作
- v2 workflow state 与 v1 task state 分层存在

映射规则：

- workflow 派发 leaf task 时，leaf task 仍照常产生 v1 progress / visible-step 事件
- workflow 自身产生独立 workflow event
- 不把 workflow phase 伪装成 v1 stage

## 10. Draft Internal Contracts

本轮新增内部协议草案：

- `schemas/orchestration/workflow-context.schema.json`
- `schemas/orchestration/workflow-event.schema.json`
- `schemas/orchestration/workflow-result.schema.json`
- `src/fpga_mcp/orchestration/v2_models.py`

这些协议用于固定编排层内部闭环模型，不代表正式对外 MCP 方法已经冻结。

## 11. This Round Freeze vs Open Items

### 本轮已经形成正式协议的部分

- v2 采用“单 workflow 多 iteration + leaf task”结构
- `WorkflowContext` 是独立实体，由 workflow manager 持有
- `requires_confirmation` 是 workflow 决策结果和事件节点，不是 v1 task state
- `DesignDelta` / `EvidenceBundle` 保持 leaf task `outputs.data.*` 来源不变，同时被提升为 workflow refs
- 下一轮 `ActionProposal` 由 orchestration 生成，不由 adapter 生成

### 仍需下游协作确认的部分

- workflow manager 的持久化策略：
  - 内存
  - 文件
  - SQLite
- workflow event 最终是否直接暴露给 MCP client，还是经接口层再包一层
- `pending_confirmation` 的最终对外 envelope 挂在哪个 MCP response schema
- 一个 workspace 是否允许多个并发 active workflow
- workflow cancel / confirm / resume 的最终正式 MCP 方法名

## 12. Implementation Guidance

v2 第一轮建议实现顺序：

1. 先实现 workflow 内部模型与 schema
2. 再让现有 v2 adapter 结果被 workflow ingestion
3. 再补 workflow manager
4. 最后再冻结对外 MCP 方法名

这样可以避免接口名冻结早于闭环模型稳定。

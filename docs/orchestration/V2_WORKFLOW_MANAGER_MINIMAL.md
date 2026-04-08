# V2 Minimal WorkflowManager

## Scope

本文件说明 v2 第一轮落地的最小 `WorkflowManager` 实现边界。它只负责 workflow 层闭环管理，不冻结正式对外 MCP 方法名，也不改写 v1 task 语义。

## Manager 持有的实体

- `WorkflowContext`
  - workflow 级主状态、refs 聚合、风险策略、设计意图。
- `WorkflowIterationRecord`
  - 单 workflow 内的多轮推进单元。
- `WorkflowEvent`
  - workflow 级事件流，不伪装成 v1 progress/stage。
- `WorkflowResult`
  - 当前 workflow 快照结果。
- `pending_user_input`
  - 当前轮缺失输入说明，暂挂在 manager 内存态并通过 `WorkflowResult.data` 暴露。
- `blocked_reason`
  - 阻塞原因，暂挂在 manager 内存态并通过 `WorkflowResult.data` 暴露。

## Iteration 生命周期

### 创建

- `create_iteration(...)`
  - 若 workflow 当前仍为 `draft`，先切到 `running`
  - 生成新的 `iteration_id`
  - 分配递增 `index`
  - 记录 `phase`、`trigger`、`summary`
  - 发出 `workflow_started` / `iteration_started` event

### 结束

- `finalize_iteration(...)`
  - 把当前 iteration phase 置为 `iteration_finalize`
  - 推进 workflow state
  - 根据目标状态发出：
    - `context_updated`
    - `workflow_completed`
    - `workflow_failed`
    - `workflow_canceled`
    - `workflow_blocked`
    - `requires_user_input`
    - `requires_confirmation`

## Leaf Task 结果 ingestion

- 入口：`ingest_leaf_task_result(workflow_id, iteration_id, task_result)`
- 输入允许：
  - v1 `TaskResult`
  - task result 等价 dict
- ingestion 只读取既有稳定字段：
  - `outputs.data.design_deltas`
  - `outputs.data.evidence_bundles`
  - `outputs.data.parameter_inference_result`
- 不改写 adapter 输出结构
- 不要求 adapter 直接产出 `ActionProposal`

### ingestion 过程

1. 从 leaf task 结果中提取 `task_id`、`visible_step`、`outputs.data`
2. 调用 `WorkflowIterationRecord.ingest_task_payload(...)`
3. 将 iteration phase 置为 `evidence_ingest`
4. 调用 `WorkflowContext.apply_iteration(...)`
5. 发出 `evidence_ingested`
6. 再切到 `context_update`
7. 发出 `context_updated`

## `pending_confirmation` 如何挂回 workflow result

- `requires_confirmation` 由 workflow 层生成，不进入 v1 `TaskState`
- `wait_for_confirmation(...)` 会：
  - 设置 iteration `decision_mode=requires_confirmation`
  - 写入 `confirmation_request`
  - 把 workflow state 置为 `waiting_for_confirmation`
  - 将 `context.pending_confirmation_id` 指向当前 request
- `WorkflowResult.from_context(...)` 只在 `context.pending_confirmation_id` 与当前 iteration 对齐时返回 `pending_confirmation`

## `delta_refs` / `evidence_refs` 维护规则

- leaf task 原始对象继续保留在 iteration：
  - `design_deltas`
  - `evidence_bundles`
- iteration 通过对象上的 `delta_id` / `evidence_id` 动态导出 refs
- workflow context 通过 `apply_iteration(...)` 去重聚合：
  - `delta_refs`
  - `evidence_refs`
- 因此：
  - iteration 保留完整快照
  - workflow 只聚合 refs，用于后续闭环规划与结果汇总

## 当前内存态与后续持久化演进

当前实现：

- `WorkflowManager` 默认使用 `InMemoryWorkflowStore`
- manager 负责并发锁
- store 只负责 `save/get/list`

后续持久化扩展点：

- `WorkflowStore` 已抽象为协议接口
- 可以新增：
  - `FileWorkflowStore`
  - `SQLiteWorkflowStore`
  - 其他远端存储实现
- 替换 store 时无需改 workflow 状态机和 ingestion 逻辑，只需保证：
  - 能保存 `WorkflowRecord`
  - 能按 `workflow_id` 读取
  - 能按 `workspace_id` 列举

# FPGA MCP v1 编排规范

## 1. 目标

本文档是流程与编排工程师线程的 v1 交付物，直接面向以下下游实现：

- MCP 接口层
- 工具链适配层
- Vivado GUI 会话层

目标是把 PM 和架构文档中的编排要求收敛成一套可直接实现的契约，而不是停留在描述层。

## 2. 交付范围

本规范定义：

- 任务状态机
- 任务阶段模型
- 可视步骤协同模型
- 统一结果/错误包络
- 日志与进度事件
- 取消与重试规则
- v1 接口覆盖边界
- 关键场景流程

本规范不定义：

- 具体 Tcl 命令
- Vivado GUI 页面切换脚本
- 工具链探测算法

## 3. 三层概念

### 3.1 任务状态

任务状态只表达生命周期，不表达当前执行到哪一步。

- `queued`
- `running`
- `waiting_for_input`
- `cancel_requested`
- `succeeded`
- `partial_success`
- `failed`
- `canceled`

### 3.2 任务阶段

任务阶段表达后端执行推进位置。

- `validation`
- `binding_resolution`
- `session_prepare`
- `project_prepare`
- `tool_execution`
- `report_collect`
- `visibility_sync`
- `result_finalize`

### 3.3 可视步骤

可视步骤表达 Vivado GUI 应显示的上下文，不等同于任务阶段。

- `project_opened`
- `sources_updated`
- `constraints_updated`
- `synthesis_completed`
- `implementation_completed`
- `timing_report_opened`
- `block_design_opened`
- `simulation_result_opened`

结论：

- `state`、`stage`、`visible_step` 必须分层建模。
- 同一阶段可无可视步骤，也可触发一个可视步骤。
- 可视步骤失败不自动等于主任务失败。

## 4. 状态机

```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running
    queued --> canceled
    running --> waiting_for_input
    waiting_for_input --> queued
    waiting_for_input --> canceled
    running --> cancel_requested
    cancel_requested --> canceled
    running --> succeeded
    running --> partial_success
    running --> failed
```

### 4.1 状态迁移规则

| From | To | 条件 |
|---|---|---|
| `queued` | `running` | 调度器开始执行 |
| `queued` | `canceled` | 启动前收到取消 |
| `running` | `waiting_for_input` | 缺少显式用户输入，例如 toolchain 绑定 |
| `waiting_for_input` | `queued` | 输入到达，等待重新调度 |
| `waiting_for_input` | `canceled` | 等待输入期间取消 |
| `running` | `cancel_requested` | 执行中收到取消 |
| `cancel_requested` | `canceled` | 在安全边界停止后续步骤 |
| `running` | `succeeded` | 主任务和附属动作均成功 |
| `running` | `partial_success` | 主任务成功，但 GUI 可视步骤等非关键附属动作降级 |
| `running` | `failed` | 主任务失败 |

### 4.2 约束

- 任一时刻只能有一个主状态。
- 状态迁移必须被事件流记录。
- 禁止出现回退到更早生命周期状态的隐式迁移。

## 5. 任务对象模型

任务对象最小必备字段：

| 字段 | 说明 |
|---|---|
| `task_id` | 稳定唯一标识 |
| `workspace_id` | 一级上下文锚点 |
| `task_type` | 任务类型 |
| `state` | 生命周期状态 |
| `stage` | 当前主阶段 |
| `visible_step` | 当前目标可视步骤，可为空 |
| `session_id` | 已绑定 Vivado 会话，可为空 |
| `created_at` | 创建时间 |
| `started_at` | 开始执行时间，可为空 |
| `ended_at` | 结束时间，可为空 |
| `cancel_requested` | 是否收到取消请求 |
| `log_ref` | 日志引用 |

v1 编排必备 `task_type`：

- `discover_toolchains`
- `select_toolchain`
- `open_project`
- `create_project`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `run_synthesis`
- `run_implementation`
- `generate_bitstream`
- `read_timing_summary`
- `read_utilization_summary`

以下接口在架构层已定义，但不进入 v1 编排必备 `task_type`：

- `close_project`
  v1 必须支持，但它是同步控制接口，不创建新的长任务。
- `cancel_task`
  v1 必须支持，但它作用于既有任务，不创建新的长任务。
- `open_block_design`
  架构保留接口，属于 P1，v1 编排不要求实现。
- `run_simulation`
  架构保留接口，属于 P1，v1 编排不要求实现。

## 6. 统一包络

机器可读 schema 位于：

- [task.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/task.schema.json)
- [task-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/task-result.schema.json)
- [error-envelope.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/error-envelope.schema.json)
- [log-entry.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/log-entry.schema.json)
- [progress-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/progress-event.schema.json)
- [visible-step-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/visible-step-event.schema.json)
- [requires-user-input.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/requires-user-input.schema.json)

### 6.1 成功结果

- `state = succeeded`
- `error = null`
- 可带 `outputs`、`metrics`、`warnings`

### 6.2 部分成功结果

- `state = partial_success`
- 主任务成功
- `warnings` 中必须体现 `visibility_error` 或其他降级原因
- `error = null`

### 6.3 失败结果

- `state = failed | canceled`
- `error` 必填
- `failed_stage` 必须指向明确主阶段

## 7. 事件模型

### 7.1 日志事件

最小字段：

- `timestamp`
- `task_id`
- `stage`
- `level`
- `source`
- `message`

要求：

- 任务执行中持续追加
- 能区分 `stdout`、`stderr`、`system`、`vivado`、`orchestrator`

### 7.2 进度事件

最小字段：

- `timestamp`
- `task_id`
- `state`
- `stage`
- `progress_hint`
- `visible_step`

要求：

- 不要求伪精确百分比
- 推荐用“步骤数/总步骤数”或文本摘要

### 7.3 可视步骤事件

最小字段：

- `timestamp`
- `task_id`
- `visible_step`
- `status`
- `degraded`
- `target_context`

## 8. 取消策略

### 8.1 原则

- 取消采用“尽力取消 + 安全边界停机”。
- 编排层负责停止后续阶段推进。
- 适配层负责在可中断时中断外部执行。

### 8.2 粒度

| 场景 | 行为 |
|---|---|
| 未开始执行 | 直接 `queued -> canceled` |
| 等待输入 | `waiting_for_input -> canceled` |
| 阶段切换边界 | 立即停止进入下一阶段 |
| 外部命令执行中 | 先转 `cancel_requested`，再尽力中断 |
| 外部命令不可中断 | 允许当前子步骤收尾后转 `canceled` |

### 8.3 会话保留策略

- 默认保留 Vivado session，不在取消时自动销毁。
- 若取消导致会话健康状态未知，由会话层标记 `degraded` 或 `lost`。

## 9. 重试策略

### 9.1 v1 边界

- v1 只支持人工触发重试。
- 默认采用“新任务重放原请求”的方式，不在原任务对象内原地重跑。

### 9.2 retryable 判定

默认不可重试：

- `validation_error`
- 明确的参数缺失
- 路径非法
- 不支持版本

可标记为可重试：

- 瞬时环境异常
- 会话探活失败但允许重建
- GUI 可视步骤超时
- 报告收集超时但主产物已存在

### 9.3 会话复用

- 若失败类别不是 `session_error` 且现有 session 仍健康，可复用会话。
- 若失败类别是 `session_error` 或会话 `lost`，必须重建会话。

## 10. 请求处理原则

### 10.0 接口覆盖矩阵

为避免编排层与架构层脱节，接口覆盖结论如下：

| 接口 | 架构层位置 | v1 编排结论 | 处理原则 |
|---|---|---|---|
| `discover_toolchains` | Toolchain API | 纳入 v1 | 同步返回 |
| `get_toolchain_binding` | Toolchain API | 纳入 v1 | 同步返回 |
| `set_toolchain_binding` | Toolchain API | 纳入 v1 | 同步返回 |
| `get_workspace_context` | Workspace Context | 纳入 v1 | 同步返回 |
| `open_project` | Project API | 纳入 v1 | 异步任务 |
| `create_project` | Project API | 纳入 v1 | 异步任务 |
| `get_project_summary` | Project API | 纳入 v1 | 同步返回 |
| `close_project` | Project API | 纳入 v1 | 同步控制接口，不创建长任务 |
| `add_sources` | Source API | 纳入 v1 | 异步任务 |
| `add_constraints` | Source API | 纳入 v1 | 异步任务 |
| `remove_project_reference` | 架构异步接口 | 纳入 v1 | 异步任务，仅在显式请求时执行 |
| `list_sources` | Source API | 纳入 v1 | 同步返回 |
| `list_constraints` | Source API | 纳入 v1 | 同步返回 |
| `run_synthesis` | Build API | 纳入 v1 | 异步任务 |
| `run_implementation` | Build API | 纳入 v1 | 异步任务 |
| `generate_bitstream` | Build API | 纳入 v1 | 异步任务 |
| `read_timing_summary` | Build API | 纳入 v1 | 异步任务 |
| `read_utilization_summary` | Build API | 纳入 v1 | 异步任务 |
| `cancel_task` | Task API / 架构异步列表 | 纳入 v1 | 同步控制接口，改变既有任务状态 |
| `get_task_status` | Task API | 纳入 v1 | 同步返回 |
| `get_task_logs` | Task API | 纳入 v1 | 同步返回 |
| `get_task_result` | Task API | 纳入 v1 | 同步返回 |
| `open_block_design` | 架构异步接口 | 预留接口 | P1，沿用统一状态机与结果包络，v1 不要求实现 |
| `run_simulation` | 架构异步接口 | 预留接口 | P1，沿用统一状态机与结果包络，v1 不要求实现 |

### 10.1 同步请求

默认同步返回：

- `discover_toolchains`
- `get_toolchain_binding`
- `set_toolchain_binding`
- `get_workspace_context`
- `get_project_summary`
- `close_project`
- `list_sources`
- `list_constraints`
- `get_task_status`
- `get_task_logs`
- `get_task_result`
- `cancel_task`

补充原则：

- `close_project(workspace_id)` 属于 v1，同步完成。其职责是关闭当前 workspace 的活动工程、解绑工程级上下文，并允许保留 Vivado session 供后续复用。
- `cancel_task(task_id)` 属于 v1，同步接收取消请求。它本身不创建新任务，而是驱动目标任务进入 `cancel_requested` 或直接进入 `canceled`。

### 10.2 异步请求

默认异步返回 `task_id`：

- `open_project`
- `create_project`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `run_synthesis`
- `run_implementation`
- `generate_bitstream`
- `read_timing_summary`
- `read_utilization_summary`

预留但不纳入 v1 必交付的异步接口：

- `open_block_design`
- `run_simulation`

补充原则：

- `remove_project_reference(workspace_id, path)` 属于 v1，异步执行。编排层必须执行参数校验、确认工程已打开、下发适配层移除动作、刷新工程元数据，并在成功后通过同步或降级方式刷新相关可视上下文。
- `open_block_design(workspace_id)` 与 `run_simulation(workspace_id, ...)` 在 v1 只保留接口位置和包络约束，不进入 v1 必测和必交付范围。后续纳入时必须复用本规范中的状态机、日志模型、结果外壳和可视降级语义。

### 10.3 首次版本选择

当无有效 binding 时，不返回失败，而返回 `requires_user_input` 协议对象：

- `status = requires_user_input`
- `input_type = toolchain_selection`
- `candidate_toolchains`
规则：

- 这不是错误，也不是成功，而是显式协议状态。
- v1 的唯一恢复路径是：调用方先执行 `set_toolchain_binding`，再重放原请求。
- v1 不支持 `resume_with_selection`，也不支持服务端恢复冻结执行栈。

## 11. 关键场景流程

### 11.1 首次打开工程

```mermaid
flowchart TD
    A["校验参数"] --> B["解析 workspace"]
    B --> C{"有有效 binding?"}
    C -- "否" --> D["返回 requires_user_input"]
    C -- "是" --> E["准备或复用 session"]
    E --> F["打开工程"]
    F --> G["触发 project_opened"]
    G --> H["整理结果并完成"]
```

### 11.2 添加源文件

```mermaid
flowchart TD
    A["校验路径"] --> B["确认工程已打开"]
    B --> C["执行 add_sources"]
    C --> D["刷新工程元数据"]
    D --> E["触发 sources_updated"]
    E --> F["整理结果并完成"]
```

### 11.3 移除工程引用

```mermaid
flowchart TD
    A["校验路径和移除意图"] --> B["确认工程已打开"]
    B --> C["执行 remove_project_reference"]
    C --> D["刷新工程元数据"]
    D --> E["尝试刷新相关可视上下文"]
    E --> F["整理结果并完成"]
```

### 11.4 运行综合

```mermaid
flowchart TD
    A["校验工程状态"] --> B["解析 binding"]
    B --> C["准备或复用 session"]
    C --> D["启动综合"]
    D --> E["流式日志"]
    E --> F["等待完成"]
    F --> G["收集报告"]
    G --> H["触发 synthesis_completed"]
    H --> I["整理结果并完成"]
```

### 11.5 运行实现

```mermaid
flowchart TD
    A["校验工程状态"] --> B["准备会话"]
    B --> C["启动实现"]
    C --> D["流式日志"]
    D --> E["等待完成"]
    E --> F["收集实现结果和报告"]
    F --> G["触发 implementation_completed"]
    G --> H["整理结果并完成"]
```

### 11.6 生成 bitstream

```mermaid
flowchart TD
    A["校验实现产物前置"] --> B["准备会话"]
    B --> C["启动 bitstream 生成"]
    C --> D["流式日志"]
    D --> E["等待完成"]
    E --> F["收集 bit 文件路径"]
    F --> G["整理结果并完成"]
```

### 11.7 关闭工程

`close_project` 属于 v1 同步接口，处理原则如下：

1. 校验 workspace 是否存在活动工程。
2. 若无活动工程，返回幂等成功，不报错。
3. 若存在活动工程，请求会话层关闭或卸载当前工程上下文。
4. 清理 `active_project_path`。
5. 不强制关闭 Vivado session，除非调用方显式要求。
6. 如 GUI 工程视图刷新失败，记录 `visibility_error` 警告，但不把关闭工程动作判为失败。

### 11.8 取消任务

`cancel_task` 属于 v1 同步控制接口，处理原则如下：

1. 校验 `task_id` 是否存在。
2. 若目标任务为 `queued`，直接转 `canceled`。
3. 若目标任务为 `waiting_for_input`，直接转 `canceled`。
4. 若目标任务为 `running`，先转 `cancel_requested`，并在安全边界停止。
5. 若目标任务已处于终态，则返回幂等结果，不重复报错。
6. `cancel_task` 本身不产出新的 `task_id`，只改变既有任务生命周期。

### 11.9 P1 预留接口

以下接口在架构层保留，但不纳入 v1 编排必交付：

- `open_block_design`
- `run_simulation`

约束：

- 不允许在编排文档中留空白地带。
- 两者后续纳入时，必须复用本规范中的 `TaskState`、`TaskStage`、`TaskResult`、`ErrorEnvelope` 和 `visibility_error` 降级语义。
- v1 发布和签收不依赖这两个接口。

## 12. 与 workspace / binding / session 的关系

- `workspace` 是任务队列、binding、生效工程、会话归属的主上下文。
- 同一 workspace 内的 Vivado 改写类任务必须串行。
- 查询类任务可并发，但若依赖 GUI 会话上下文，应经只读锁协调。
- 任务进入 `tool_execution` 前必须先完成 `binding_resolution`。

## 13. 实施要求

下游实现至少必须满足：

1. 严格区分 `state`、`stage`、`visible_step`。
2. 所有异步任务都生成稳定 `task_id`。
3. 所有终态任务都产出统一 `TaskResult`。
4. 所有失败都映射到统一 `ErrorEnvelope`。
5. 所有长任务都可查询日志与进度。
6. `visibility_error` 不得直接覆盖主任务成功结论。
7. 不得实现 `resume_with_selection` 形式的服务端冻结栈恢复，除非 PM 和架构文档后续明确变更。

## 14. Schema 影响说明

本轮修订对 schema 的影响如下：

- 需要修改 [task.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/task.schema.json)
  原因：`remove_project_reference` 已明确纳入 v1 异步任务类型，必须进入 `task_type` 枚举。
- 不需要修改其他 schema
  原因：`close_project` 和 `cancel_task` 被定义为同步控制接口，不创建新的任务对象；`open_block_design` 与 `run_simulation` 明确标记为 P1 预留接口，不进入 v1 schema。

## 15. 签收映射

本交付物对应 PM 要求如下：

- 输出物 1：任务状态机说明
- 输出物 2：任务结果 schema
- 输出物 3：事件模型说明
- 输出物 4：关键编排流程图
- 输出物 5：取消与重试策略说明

因此这套规范可以直接作为 MCP 接口实现和工具适配实现的输入。

# FPGA MCP v1 架构说明

## 1. 文档目标

本文档是 `FPGA MCP` 的 v1 架构定稿，面向后续三个工程线程直接实施：

- 流程与编排工程师
- 工具链适配工程师
- Vivado GUI 会话工程师

本文档只定义 v1 的系统边界、核心模型和接口契约，不展开 Tcl 细节和 GUI 具体操作脚本。

## 2. 架构结论

### 2.1 核心原则

- 产品唯一入口是 MCP。
- 不提供自研桌面 GUI。
- 所有 Vivado 相关工作流必须在 Vivado GUI 存在的前提下执行。
- 后端任务阶段与 GUI 可视步骤必须分层建模。
- 工具链版本不能被系统静默猜测或切换。
- 结构化结果和结构化错误必须统一外壳。

### 2.2 三层架构

1. MCP 接口层
2. 编排与任务层
3. 工具执行与会话层

### 2.3 同步/异步结论

- 查询类操作默认同步返回。
- 会触发 Vivado 启动、工程变更、综合、实现、bitstream、报告生成的操作默认异步返回 `task_id`。
- 如果请求在执行前被判定缺少工具链绑定，则返回显式的 `requires_user_input` 响应，而不是返回失败或私自选择版本。

## 3. 系统上下文

```mermaid
flowchart LR
    A["MCP Client / AI Agent"] --> B["MCP Server"]
    B --> C["Orchestrator"]
    C --> D["Workspace Registry"]
    C --> E["Task Manager"]
    C --> F["Binding Resolver"]
    C --> G["Vivado Session Manager"]
    C --> H["Tool Adapters"]
    D --> I["Config Store"]
    E --> J["Task Store"]
    E --> K["Log Store"]
    H --> L["Vivado Process"]
    G --> L
    H --> M["Reports / Artifacts"]
```

### 3.1 组件职责

`MCP Server`
- 暴露 MCP tools。
- 负责参数校验、协议映射、同步响应封装。
- 不直接执行 Vivado 命令。

`Orchestrator`
- 统一调度请求。
- 解析 workspace、binding、session。
- 决定同步返回、异步任务、暂停等待用户输入。

`Task Manager`
- 生成 `task_id`。
- 维护任务状态、阶段、日志、结果、取消信号。

`Binding Resolver`
- 发现工具链。
- 解析配置优先级。
- 在无绑定时返回显式选择协议。

`Vivado Session Manager`
- 创建、检测、绑定、复用和回收 Vivado GUI 会话。
- 接收可视步骤请求并执行 GUI 上下文切换。

`Tool Adapters`
- 封装 Vivado 相关命令与报告解析。
- 负责把原生工具结果映射成标准化产物和错误。

`Config / Task / Log Store`
- 可以是本地文件或轻量数据库。
- v1 优先本地单机场景，不做分布式。

## 4. 模块边界

```mermaid
flowchart TB
    subgraph L1["MCP 接口层"]
        API1["Toolchain API"]
        API2["Project API"]
        API3["Build API"]
        API4["Task API"]
        API5["Report API"]
    end

    subgraph L2["编排与任务层"]
        ORCH["Request Orchestrator"]
        TASK["Task Manager"]
        WKS["Workspace Context Service"]
        BIND["Binding Resolver"]
        VIS["Visible Step Coordinator"]
    end

    subgraph L3["工具执行与会话层"]
        SESS["Vivado Session Manager"]
        ADP["Vivado Adapter"]
        RPT["Report Extractor"]
        PROC["Process Launcher"]
    end

    API1 --> ORCH
    API2 --> ORCH
    API3 --> ORCH
    API4 --> TASK
    API5 --> ORCH
    ORCH --> TASK
    ORCH --> WKS
    ORCH --> BIND
    ORCH --> VIS
    VIS --> SESS
    ORCH --> ADP
    ADP --> PROC
    ADP --> RPT
    ORCH --> SESS
```

### 4.1 边界约束

- `MCP 接口层` 不维护长期执行状态。
- `编排与任务层` 不包含 Vivado 具体命令知识。
- `工具执行与会话层` 不决定业务流程顺序，只执行标准能力。

## 5. 核心实体模型

## 5.1 Workspace

```json
{
  "workspace_id": "ws_xxx",
  "root_path": "D:/repo/project_a",
  "display_name": "project_a",
  "bound_toolchain_id": "vivado_2025_2",
  "active_project_path": "D:/repo/project_a/fpga/proj.xpr",
  "active_session_id": "vs_xxx",
  "capability_profile": ["L1", "L2"],
  "created_at": "2026-03-17T10:00:00Z",
  "updated_at": "2026-03-17T10:10:00Z"
}
```

规则：

- `workspace_id` 是一级上下文标识，建议由 `root_path` 规范化后生成稳定 ID。
- 同一 workspace 同一时刻只允许一个激活的 Vivado GUI 主会话。
- 同一 workspace 的任务默认串行进入同一任务队列，避免会话污染。

## 5.2 ToolchainBinding

```json
{
  "toolchain_id": "vivado_2025_2",
  "tool_name": "Vivado",
  "version": "2025.2",
  "install_path": "C:/Xilinx/Vivado/2025.2",
  "scope": "workspace",
  "workspace_id": "ws_xxx",
  "selected_by": "user",
  "selected_at": "2026-03-17T10:01:00Z",
  "capabilities": ["L1", "L2", "L3"],
  "status": "available"
}
```

规则：

- `scope` 仅允许 `workspace` 或 `global`。
- v1 不允许默认自动替换为“最接近版本”。
- 若绑定版本消失，返回 `binding_error`，并给出重新选择提示。

## 5.3 VivadoSession

```json
{
  "session_id": "vs_xxx",
  "workspace_id": "ws_xxx",
  "toolchain_id": "vivado_2025_2",
  "project_path": "D:/repo/project_a/fpga/proj.xpr",
  "process_id": 12345,
  "state": "ready",
  "gui_mode": "interactive",
  "started_at": "2026-03-17T10:02:00Z",
  "last_active_at": "2026-03-17T10:09:00Z",
  "lease_owner_task_id": null,
  "health": "healthy"
}
```

会话复用条件：

- `workspace_id` 相同。
- `toolchain_id` 相同。
- 会话进程仍存活且健康。
- 当前未被互斥任务占用，或同一任务链请求复用。

会话失效条件：

- 进程不存在。
- 会话探活失败。
- 绑定工具链与当前请求不一致。
- 项目路径已变更且调用要求强一致。

## 5.4 Task

```json
{
  "task_id": "task_xxx",
  "workspace_id": "ws_xxx",
  "session_id": "vs_xxx",
  "task_type": "run_synthesis",
  "state": "running",
  "stage": "tool_execution",
  "visible_step": null,
  "created_at": "2026-03-17T10:03:00Z",
  "started_at": "2026-03-17T10:03:02Z",
  "ended_at": null,
  "cancel_requested": false
}
```

## 5.5 TaskStage

标准主阶段：

- `validation`
- `binding_resolution`
- `session_prepare`
- `project_prepare`
- `tool_execution`
- `report_collect`
- `visibility_sync`
- `result_finalize`

说明：

- `TaskStage` 表示后端执行推进。
- 一个 `Task` 在任一时刻只能处于一个主阶段。
- 各 `task_type` 可以定义自己的子阶段，但必须落在主阶段集合下。

## 5.6 VisibleStep

标准名：

- `project_opened`
- `sources_updated`
- `constraints_updated`
- `synthesis_completed`
- `implementation_completed`
- `timing_report_opened`
- `block_design_opened`
- `simulation_result_opened`

标准结构：

```json
{
  "step": "synthesis_completed",
  "requested_at": "2026-03-17T10:06:00Z",
  "status": "succeeded",
  "degraded": false,
  "target_context": "synth_design_or_report",
  "error": null
}
```

规则：

- `VisibleStep` 与 `TaskStage` 分离。
- `VisibleStep` 失败不直接等于主任务失败。
- 如果后端成功但 GUI 上下文切换失败，则任务最终状态为 `partial_success` 或 `succeeded` 且带 `visibility_error` 警告。v1 推荐使用 `partial_success`。

## 5.7 TaskResult

```json
{
  "task_id": "task_xxx",
  "task_type": "run_synthesis",
  "state": "succeeded",
  "stage": "result_finalize",
  "summary": "Synthesis finished successfully.",
  "visible_step_status": {
    "step": "synthesis_completed",
    "status": "succeeded",
    "degraded": false
  },
  "outputs": {
    "project_path": "D:/repo/project_a/fpga/proj.xpr",
    "report_paths": ["D:/repo/project_a/fpga/proj.runs/synth_1/runme.log"],
    "artifact_paths": []
  },
  "metrics": {
    "elapsed_sec": 124.4
  },
  "warnings": [],
  "error": null,
  "log_ref": "log://task_xxx"
}
```

## 5.8 ErrorEnvelope

```json
{
  "code": "BINDING_NOT_SELECTED",
  "category": "binding_error",
  "message": "No toolchain binding is configured for this workspace.",
  "detail": "User must choose one detected Vivado version before running Vivado workflows.",
  "retryable": true,
  "failed_stage": "binding_resolution",
  "task_id": "task_xxx",
  "raw_log_ref": null
}
```

标准分类：

- `validation_error`
- `binding_error`
- `environment_error`
- `session_error`
- `execution_error`
- `report_error`
- `visibility_error`

## 6. Workspace、会话、任务关系

### 6.1 关系结论

- 一个 `Workspace` 可以绑定一个生效中的工具链版本。
- 一个 `Workspace` 在同一时刻最多维护一个主 `VivadoSession`。
- 一个 `Workspace` 可以存在多个 `Task` 历史记录。
- 涉及 Vivado GUI 的任务默认要么复用该 session，要么触发创建。

### 6.2 并发策略

v1 采用保守策略：

- 同一 workspace 内的 Vivado 改写类任务串行。
- 查询类任务可并发，但如果依赖会话上下文，仍需通过会话读锁协调。
- 不同 workspace 之间允许并发。

原因：

- 避免 Vivado 工程状态污染。
- 避免 GUI 焦点和视图切换互相覆盖。

## 7. MCP 接口契约

## 7.1 同步接口

适合同步返回的接口：

- `discover_toolchains`
- `get_toolchain_binding`
- `set_toolchain_binding`
- `get_workspace_context`
- `get_project_summary`
- `close_project`
- `list_sources`
- `list_constraints`
- `cancel_task`
- `get_task_status`
- `get_task_logs`
- `get_task_result`

## 7.2 异步接口

必须返回 `task_id` 的接口：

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

说明：

- `read_timing_summary` 和 `read_utilization_summary` 如果仅查询已存在缓存报告，可实现同步快速路径；但 v1 统一按异步设计更稳妥，因为它们通常伴随 GUI 可视步骤切换。

## 7.3 接口清单

### 7.3.1 v1 必做接口

以下接口属于 v1 已冻结接口，后续工程线程应直接实施。

### Toolchain API

- `discover_toolchains()`
- `get_toolchain_binding(workspace_id)`
- `set_toolchain_binding(workspace_id, toolchain_id, scope)`

### Project API

- `open_project(workspace_id, project_path)` `async`
- `create_project(workspace_id, project_dir, project_name, part_or_board, top?)` `async`
- `get_project_summary(workspace_id)` `sync`
- `close_project(workspace_id)` `sync`

### Source API

- `add_sources(workspace_id, paths[])` `async`
- `add_constraints(workspace_id, paths[])` `async`
- `remove_project_reference(workspace_id, paths[])` `async`
- `list_sources(workspace_id)` `sync`
- `list_constraints(workspace_id)` `sync`

### Build API

- `run_synthesis(workspace_id)`
- `run_implementation(workspace_id)`
- `generate_bitstream(workspace_id)`
- `read_timing_summary(workspace_id)`
- `read_utilization_summary(workspace_id)`

### Task API

- `get_task_status(task_id)` `sync`
- `get_task_logs(task_id, cursor?)` `sync`
- `cancel_task(task_id)` `sync`
- `get_task_result(task_id)` `sync`

说明：

- `close_project` 属于 v1 必做接口，因为 PM 已在“Vivado 工程生命周期”范围中明确纳入。
- `remove_project_reference` 属于 v1 必做接口，因为 PM 已在“RTL 与约束管理”范围中以“明确要求时移除工程引用”纳入。
- `cancel_task` 属于 v1 必做接口，因为 PM 已在“任务模型与生命周期”范围中明确纳入。
- 三者的最终调用形态为：`close_project` `sync`，`cancel_task` `sync`，`remove_project_reference` `async`。

### 7.3.2 v1 预留接口

以下接口在本架构中保留命名，但不属于 v1 冻结实施范围：

- `open_block_design(workspace_id, bd_name?)`
- `run_simulation(workspace_id, run_mode?)`

说明：

- 这两个接口对应 P1 能力。
- v1 阶段不应把它们作为发布阻塞项。
- 对应的 `VisibleStep` 标准名仍然保留，用于稳定架构命名空间和后续扩展，但不表示 v1 必须交付这些 MCP 工具。

## 7.4 首次版本选择协议

当 workspace 没有有效 binding，所有 Vivado 相关接口返回：

```json
{
  "status": "requires_user_input",
  "input_type": "toolchain_selection",
  "workspace_id": "ws_xxx",
  "candidate_toolchains": [
    {
      "toolchain_id": "vivado_2025_2",
      "tool_name": "Vivado",
      "version": "2025.2",
      "install_path": "C:/Xilinx/Vivado/2025.2",
      "capabilities": ["L1", "L2", "L3"]
    }
  ],
  "message": "Select a Vivado version for this workspace before continuing."
}
```

规则：

- 这不是错误，也不是成功，而是显式协议状态。
- v1 只保留单一路径：调用方先执行 `set_toolchain_binding`，然后重放原始请求。
- v1 不定义 `resume_with_selection` 接口，避免服务端恢复冻结执行栈带来的额外复杂度和歧义。
- 因此 `requires_user_input` 仅表达“当前请求不能继续执行，必须先完成 binding 设置”，不承担恢复动作本身。

## 8. 配置模型

## 8.1 配置层级

优先级从高到低：

1. 运行时参数
2. workspace 配置
3. 全局配置
4. 系统默认值

## 8.2 配置项划分

### 全局配置

- 默认工具链绑定
- 工具链扫描路径
- 会话空闲回收时间
- 日志保留策略
- GUI 切换超时

### workspace 配置

- workspace 绑定的工具链版本
- 默认项目路径
- 最近活动 session 引用
- 可用能力缓存

### 运行时参数

- 当前请求是否允许复用 session
- 当前请求是否允许只读查询
- 当前请求的超时、日志级别、可视步骤严格度

## 8.3 存储建议

- 全局配置：用户级配置文件，如 `~/.fpga-mcp/config.json`
- workspace 配置：`<workspace>/.fpga-mcp/workspace.json`
- 任务和日志：服务数据目录下的本地数据库或 JSONL

## 8.4 动态覆盖规则

允许动态覆盖：

- 超时
- 日志级别
- 是否复用会话
- 可视步骤严格度

不允许动态覆盖：

- 已绑定工具链版本，除非显式调用绑定接口
- 最低支持版本规则

## 9. 任务状态机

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

### 9.1 状态说明

- `queued`: 已创建，等待调度。
- `running`: 正在执行。
- `waiting_for_input`: 需要外部显式输入，典型场景是首次版本选择。
- `cancel_requested`: 已请求取消，等待安全边界生效。
- `succeeded`: 全量成功。
- `partial_success`: 主任务成功，但可视化或非关键附属动作降级。
- `failed`: 主任务失败。
- `canceled`: 已取消。

### 9.2 取消语义

- 取消是“尽力且有边界”的，不承诺立刻杀死外部工具。
- 编排层只在安全边界停止进入后续阶段。
- 如果外部命令不可中断，任务可在当前子步骤完成后转 `canceled`。

## 10. Vivado 会话状态机

状态：

- `starting`
- `ready`
- `busy`
- `degraded`
- `lost`
- `closing`
- `closed`

转移规则：

- 启动成功：`starting -> ready`
- 被任务占用：`ready -> busy`
- 任务释放：`busy -> ready`
- 探活失败：`ready|busy -> lost`
- GUI 控制异常但进程仍在：`ready|busy -> degraded`
- 主动回收：`ready|degraded|lost -> closing -> closed`

说明：

- `degraded` 允许后端命令继续工作，但 GUI 映射可靠性下降。
- `lost` 禁止复用，后续请求必须重建会话。

## 11. 可视步骤契约

## 11.1 触发规则

| VisibleStep | 触发时机 | 目标 GUI 上下文 | 失败影响 |
|---|---|---|---|
| `project_opened` | 工程打开或创建成功后 | Project/Sources 主视图 | 降级，不影响主任务 |
| `sources_updated` | RTL 增删改操作完成后 | Sources 视图或目标源文件 | 降级，不影响主任务 |
| `constraints_updated` | XDC 变更完成后 | Constraints/XDC 视图 | 降级，不影响主任务 |
| `synthesis_completed` | 综合成功后 | Synthesized Design 或综合报告 | 降级，不影响主任务 |
| `implementation_completed` | 实现成功后 | Implemented Design、Device 或 Timing | 降级，不影响主任务 |
| `timing_report_opened` | 请求查看时序后 | Timing Summary/Timing Report | 降级，若报告确实不存在则主任务失败 |
| `block_design_opened` | 打开 BD 成功后 | Block Design Editor | 降级，不影响主任务 |
| `simulation_result_opened` | 仿真结果准备完成后 | Waveform / Simulation Result | 降级，不影响主任务 |

## 11.2 可视化降级

定义：

- 后端阶段成功。
- GUI 目标上下文切换失败、超时或不可用。
- 系统记录 `visibility_error`，并将任务状态标为 `partial_success`。

这样可以满足两个目标：

- 不把 GUI 不稳定误报为构建失败。
- 调用方仍能感知“用户可见过程感”未完全达标。

## 12. 结果与错误外壳

## 12.1 成功结果外壳

```json
{
  "task_id": "task_xxx",
  "task_type": "generate_bitstream",
  "state": "succeeded",
  "stage": "result_finalize",
  "summary": "Bitstream generated successfully.",
  "outputs": {
    "project_path": "D:/repo/project_a/fpga/proj.xpr",
    "artifact_paths": ["D:/repo/project_a/fpga/proj.runs/impl_1/top.bit"],
    "report_paths": ["D:/repo/project_a/fpga/proj.runs/impl_1/runme.log"],
    "session_id": "vs_xxx"
  },
  "metrics": {
    "elapsed_sec": 942.3,
    "wns": 0.217,
    "tns": 0.0
  },
  "warnings": [],
  "error": null,
  "log_ref": "log://task_xxx"
}
```

## 12.2 失败结果外壳

```json
{
  "task_id": "task_xxx",
  "task_type": "run_implementation",
  "state": "failed",
  "stage": "tool_execution",
  "summary": "Implementation failed during route stage.",
  "outputs": {
    "project_path": "D:/repo/project_a/fpga/proj.xpr",
    "artifact_paths": [],
    "report_paths": ["D:/repo/project_a/fpga/proj.runs/impl_1/runme.log"]
  },
  "metrics": {
    "elapsed_sec": 431.8
  },
  "warnings": [],
  "error": {
    "code": "VIVADO_IMPL_FAILED",
    "category": "execution_error",
    "message": "Vivado implementation failed.",
    "detail": "Route design exited with non-zero status.",
    "retryable": false,
    "failed_stage": "tool_execution",
    "task_id": "task_xxx",
    "raw_log_ref": "log://task_xxx#stderr"
  },
  "log_ref": "log://task_xxx"
}
```

## 12.3 部分成功外壳

```json
{
  "task_id": "task_xxx",
  "task_type": "read_timing_summary",
  "state": "partial_success",
  "stage": "result_finalize",
  "summary": "Timing summary collected, but GUI failed to open the timing report view.",
  "outputs": {
    "report_paths": ["D:/repo/project_a/fpga/reports/timing_summary.rpt"]
  },
  "metrics": {
    "wns": -0.103,
    "tns": -1.245
  },
  "warnings": [
    {
      "category": "visibility_error",
      "message": "Failed to switch Vivado GUI to timing report view."
    }
  ],
  "error": null,
  "log_ref": "log://task_xxx"
}
```

## 13. 日志与事件模型

## 13.1 日志条目

```json
{
  "timestamp": "2026-03-17T10:05:00Z",
  "task_id": "task_xxx",
  "stage": "tool_execution",
  "level": "info",
  "source": "vivado",
  "message": "Launching synthesis run synth_1."
}
```

## 13.2 进度事件

```json
{
  "timestamp": "2026-03-17T10:05:05Z",
  "task_id": "task_xxx",
  "state": "running",
  "stage": "tool_execution",
  "progress_hint": "Waiting for synthesis to finish",
  "visible_step": null
}
```

## 13.3 可视步骤事件

```json
{
  "timestamp": "2026-03-17T10:06:40Z",
  "task_id": "task_xxx",
  "visible_step": "synthesis_completed",
  "status": "succeeded",
  "degraded": false,
  "target_context": "synth_design_or_report"
}
```

## 14. 关键场景编排

## 14.1 首次打开工程

1. 解析 `workspace_id`
2. 校验请求参数
3. 解析工具链 binding
4. 无 binding 则返回 `requires_user_input`
5. 获取或创建 Vivado session
6. 打开工程
7. 记录 `project_opened`
8. 生成标准结果

## 14.2 添加源文件

1. 校验路径
2. 确保工程已打开
3. 执行 `add_sources`
4. 刷新工程元数据
5. 触发 `sources_updated`
6. 返回结果

## 14.3 运行综合

1. 校验工程状态
2. 解析 binding
3. 解析或复用会话
4. 执行综合
5. 采集日志
6. 收集综合结果和报告
7. 触发 `synthesis_completed`
8. 返回结果

## 14.4 查看时序

1. 校验报告前置是否满足
2. 提取 timing summary
3. 请求 GUI 打开 timing 上下文
4. GUI 成功则 `succeeded`
5. GUI 失败但报告已获取则 `partial_success`

## 15. 风险与架构控制

## 15.1 会话污染

风险：

- 同一 GUI 会话残留上次工程状态。

控制：

- 一个 workspace 一个主会话。
- 改写类任务串行。
- 会话复用前执行健康检查与项目一致性校验。

## 15.2 GUI 成功率低于后端成功率

风险：

- GUI 页面切换失败导致任务误判。

控制：

- `VisibleStep` 与 `TaskStage` 分离。
- 引入 `partial_success` 和 `visibility_error`。

## 15.3 多版本 GUI 差异

风险：

- 2018.3 和 2020.2+ 的 GUI 结构不同。

控制：

- `VisibleStep` 只定义目标上下文，不定义具体 GUI 操作序列。
- 具体映射表下沉到 GUI 会话层按版本适配。

## 15.4 Windows / Ubuntu 进程行为差异

控制：

- 启动和探活逻辑由适配层按 OS 分流。
- 架构层只要求统一的会话状态契约。

## 16. 对下游工程线程的直接输入

### 16.1 流程与编排工程师

直接使用：

- 任务状态机
- 主阶段模型
- 结果/错误外壳
- 首次版本选择协议
- 取消与部分成功语义

### 16.2 工具链适配工程师

直接使用：

- binding 模型
- session 复用条件
- 结果字段规范
- 错误分类映射目标

### 16.3 Vivado GUI 会话工程师

直接使用：

- session 状态机
- visible step 标准名
- GUI 降级语义
- 目标 GUI 上下文映射要求

## 17. v1 架构决策摘要

- v1 采用三层架构：MCP 接口层、编排与任务层、工具执行与会话层。
- Vivado 相关变更与构建操作统一异步化，以 `task_id` 追踪。
- `Workspace` 是一级上下文对象，也是 binding、session、task queue 的锚点。
- `VisibleStep` 与 `TaskStage` 分离，并允许 `partial_success`。
- 首次版本选择是显式协议状态，不是错误，不允许静默猜测。
- 统一结果外壳和错误外壳，供 AI 稳定消费。

以上架构满足 PM 文档中的 v1 P0 约束，并可直接作为后续工程线程的实施输入。

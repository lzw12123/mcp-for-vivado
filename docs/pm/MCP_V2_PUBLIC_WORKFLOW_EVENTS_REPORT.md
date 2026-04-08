# 角色
MCP 接口实现角色

### 本次任务
把 `get_workflow_events` 正式纳入 v2 public，并保持 public projection、cursor 分页和 public / draft 边界符合冻结结论。

### 完成情况
- 已完成：
  - 在 v2 public server 中新增正式 `get_workflow_events`
  - 基于 `WorkflowManager.list_workflow_events(...)` 增加 public projection
  - 实现 cursor 分页，默认 `limit=100`，最大 `limit=200`
  - 保持 draft/internal 原始事件对象不外泄
  - 更新 v2 public / v2 draft 文档
  - 更新 public smoke 和定向测试
- 未完成：
  - 无

### 交付物
- 文档：
  - [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
  - [V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
  - [MCP_V2_PUBLIC_WORKFLOW_EVENTS_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PUBLIC_WORKFLOW_EVENTS_REPORT.md)
- 文件：
  - [v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
  - [test_v2_public_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_server.py)
- Schema / 接口 / 产物：
  - 代码已按以下冻结 schema 接线实现：
    - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
    - [v2-public-get-workflow-events-params.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-get-workflow-events-params.schema.json)
    - [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md)
  - [FPGA_MCP_V2_PUBLIC_API_FREEZE_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PUBLIC_API_FREEZE_REVIEW.md)
  - [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
  - [V2_DRAFT_INTERNAL_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_DRAFT_INTERNAL_API.md)
- 已覆盖的要求：
  - `get_workflow_events` 已正式进入 v2 public
  - public projection 只保留冻结字段：
    - `event_id`
    - `workflow_id`
    - `sequence`
    - `timestamp`
    - `event_type`
    - `workflow_state`
    - `iteration_id`
    - `task_id`
    - `summary`
    - `refs`
    - `details`
    - `extensions`
  - cursor 分页已实现：
    - 默认 `limit=100`
    - 最大 `limit=200`
    - `next_cursor` 为 opaque token
    - `has_more` 由当前页末尾 sequence 与总事件数比较得到
  - `get_workflow` 与 `get_workflow_events` 的职责边界已在代码和文档中明确：
    - `get_workflow` = 当前态
    - `get_workflow_events` = 时间线
  - draft/internal 原始事件对象未直接对外暴露
  - 当前 public event type 集合与冻结结论一致：
    - `workflow_started`
    - `iteration_started`
    - `parameter_inference_completed`
    - `action_proposed`
    - `requires_confirmation`
    - `requires_user_input`
    - `execution_dispatched`
    - `evidence_ingested`
    - `context_updated`
    - `workflow_blocked`
    - `workflow_completed`
    - `workflow_failed`
    - `workflow_canceled`
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - public server 不复用 draft `draft_get_workflow_events` 返回体，而是直接从 `WorkflowManager` 拉取事件后做 public projection，避免 draft/internal 原始字段泄漏。
- 决策 2：
  - cursor 使用 base64url 编码的 JSON token，当前载荷为 `{"v":1,"workflow_id":"...","after_sequence":N}`，以保证分页是 opaque 的，同时可以校验 workflow 绑定关系。

### 风险与遗留问题
- 风险：
  - 当前 cursor 采用 sequence-based append-only 语义，依赖单 workflow 事件顺序稳定；如果未来引入跨存储重排策略，需要继续保持 sequence 语义不变。
- 遗留问题：
  - `timing_closure` / `ila_debug` 仍未进入 v2 public。
  - 新增 public event type 仍需单独 freeze review。
- 需要 PM 或其他角色确认的事项：
  - 无，本轮冻结范围内无新增阻塞项。

### 对下游的直接输入
- 可直接启动的角色：
  - PM / 发布准备角色 / 客户端接入角色
- 建议下游先读取的文件：
  - [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
  - [v2_public_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_server.py)
  - [test_v2_public_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_server.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不让 draft/internal 原始事件对象直接冒充 public event
  - 不把 `timing_closure` / `ila_debug` 提前纳入 public
  - 不做 offset/page 分页或无界全量返回

### 自评结论
可直接进入下一角色

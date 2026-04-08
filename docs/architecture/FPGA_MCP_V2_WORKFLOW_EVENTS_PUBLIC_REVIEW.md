# FPGA MCP v2 `get_workflow_events` Public 评审

## 1. 文档目的

本文档给出 `get_workflow_events` 是否进入下一批 v2 public 的正式架构建议，并冻结其公开边界。

本轮要回答的是：

- `get_workflow_events` 是否建议进入下一批正式 public
- 如果进入 public，公开 schema 是否直接复用 draft/internal 事件对象
- 是否需要 cursor 分页
- 是否允许未来扩字段，如何保证兼容
- `get_workflow` 与 `get_workflow_events` 的职责边界是什么
- 公开 events 是否会泄露过多内部实现细节

本文档是系统架构师线程的冻结建议，在 PM 最终批准前，不代表已经自动进入对外承诺。

## 2. 当前事实基础

当前项目状态已经与 phase-1 冻结时不同：

- v2 phase-1 public 已经正式冻结并可发布
- v2 workflow 已具备五条真实执行闭环
- workflow 已支持：
  - `confirm`
  - `reject`
  - `cancel`
  - `waiting_for_input -> submit input -> 自动恢复`
  - `timing_closure` 最小多轮自动推进
  - `ila_debug` 最小自动化闭环
- workflow 已具备持久化
- draft/internal 事件流已经足够丰富，且客户端已经存在真实的时间线查询需求

同时，当前 draft/internal event 暴露方式仍有两个明显问题：

- draft 事件对象直接带完整 `parameter_inference_result`、`action_proposal`、`confirmation_request`
- draft 事件对象还带自由形态 `data`

这意味着：

- “不公开 events”已经不再是最佳答案
- 但“把 draft 事件原样晋升为 public”也不是可接受答案

## 3. 冻结结论

### 3.1 总体建议

建议 `get_workflow_events` 进入下一批正式 public。

但前提是：

- 不能直接公开 draft/internal 原始事件对象
- 必须新增一层 public projection
- 必须引入 cursor 分页
- 必须明确 `get_workflow` 和 `get_workflow_events` 的职责边界

### 3.2 本轮建议的公开方式

建议冻结为：

- 新增 phase-2 public 方法：
  - `get_workflow_events`
- 方法类型：
  - `sync`
- 公开语义：
  - 面向客户端的 append-only workflow timeline query
  - 用于审计、观察和时间线追踪
  - 不用于承载当前可执行控制状态

## 4. `get_workflow` 与 `get_workflow_events` 的职责边界

### 4.1 `get_workflow`

`get_workflow` 是 workflow 的 canonical current snapshot 查询接口。

它负责返回：

- 当前 workflow 状态
- 当前 `WorkflowContext`
- 当前 `pending_confirmation`
- 当前 `pending_user_input`
- 当前 iteration / summary / refs 聚合结果

它不负责：

- 返回完整历史时间线
- 返回每次迭代的增量观察记录

### 4.2 `get_workflow_events`

`get_workflow_events` 是 workflow 的 historical timeline query。

它负责返回：

- 有序事件流
- workflow 演进轨迹
- 审计和观察所需的最小公开事件信息
- 与 delta / evidence 的引用关系

它不负责：

- 替代 `get_workflow`
- 提供当前控制入口
- 承载完整内部对象快照
- 暴露 orchestration 内部全部实现细节

结论：

- `get_workflow` 管“当前态”
- `get_workflow_events` 管“时间线”

二者必须并存，但职责严格分离。

## 5. 公开事件 schema 决策

## 5.1 不采用 draft/internal 原始事件 schema

不建议直接把当前 draft/internal 的 [workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/workflow-event.schema.json) 原样公开。

原因：

- 它带完整 `parameter_inference_result`
- 它带完整 `action_proposal`
- 它带完整 `confirmation_request`
- 它带自由形态 `data`

这些字段对于内部闭环是合理的，但对 public 来说存在两个风险：

- 锁死内部实现对象，后续难以演进
- 暴露超出客户端真实需求的内部细节

### 5.2 采用新的 public projection schema

建议新增 public 事件对象 `WorkflowPublicEvent`，只保留对客户端真正稳定且必要的信息：

- 事件标识
- 顺序号
- 时间戳
- workflow / iteration / task 关联
- 事件类型
- 当前 workflow 状态
- 人类可读摘要
- 与 `parameter_inference` / `action_proposal` / `confirmation` / `delta` / `evidence` 的引用
- 少量白名单公开细节

不公开：

- 完整 `parameter_inference_result`
- 完整 `action_proposal`
- 完整 `confirmation_request`
- 任意自由形态 `data`

### 5.3 公共事件字段

本轮建议冻结以下 public 事件字段：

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

其中：

- `refs` 只提供稳定引用，不复制内部对象
- `details` 只允许白名单字段
- `extensions` 作为未来 additive 扩展槽

### 5.4 事件类型冻结策略

本轮建议把下一批 public 的事件类型集合冻结为当前已有稳定集合：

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

兼容策略：

- 新增字段可通过 `extensions` 做 additive 扩展
- 新增 `event_type` 不应被视为自动兼容的普通小改动
- 如果未来要新增新的 public 事件类型，建议走单独 freeze review

## 6. 分页 / cursor 决策

### 6.1 必须引入 cursor 分页

建议 `get_workflow_events` 在进入 public 时必须带 cursor 分页，不建议提供“无界全量返回”。

原因：

- workflow 持久化之后，事件流会长期增长
- `timing_closure` 多轮自动推进和 `ila_debug` 自动化深度增强都可能显著放大事件数量
- 如果不加分页，接口返回体会越来越不稳定

### 6.2 建议的请求参数

建议冻结请求参数为：

- `workflow_id`
- `cursor`
- `limit`

语义：

- `workflow_id`
  - 必填
- `cursor`
  - 可选
  - opaque string
  - 表示“从上一页最后一个事件之后继续取”
- `limit`
  - 可选
  - 默认 `100`
  - 最大 `200`

不建议 phase-2 引入：

- 页码式分页
- offset 分页
- 复杂过滤表达式

### 6.3 建议的响应分页结构

建议冻结响应内的 `page_info`：

- `limit`
- `returned`
- `next_cursor`
- `has_more`

规则：

- 事件按 `sequence` 升序返回
- `next_cursor=null` 表示已经到末尾
- 不允许返回乱序事件

## 7. 裁剪 / 截断规则

### 7.1 查询层裁剪

phase-2 public 只允许两种裁剪：

- 基于 `limit` 的分页切片
- 基于 public projection 的字段裁剪

### 7.2 不允许的裁剪

不建议在 public phase-2 引入以下行为：

- 同一 workflow 中间事件被静默丢弃
- 单条事件字段根据实现环境随机缺失
- 返回结果中混入未文档化的内部 payload

### 7.3 保留策略

本轮建议的 public 语义是：

- 只要 workflow 记录仍存在，对应 public 事件时间线就应保持可查询

如果未来要引入事件保留期 / 淘汰策略，应单独经过下一轮 public review，而不是默默改变现有 public 语义。

## 8. 兼容性策略

## 8.1 字段兼容

建议冻结兼容策略为：

- 根对象 `additionalProperties=false`
- `refs` 和 `details` 也使用固定白名单
- 未来若要做 additive 扩展，只能进入 `extensions`

这样可以同时满足：

- 不把内部实现自由暴露成 public 契约
- 仍为未来留出兼容扩展槽

### 8.2 客户端兼容要求

public 客户端必须遵守：

- 依赖固定字段和 `page_info`
- 忽略 `extensions` 内自己不认识的键
- 不把事件时间线当成控制接口
- 不假设内部 draft 事件字段会同步出现在 public 事件对象中

## 9. 是否会泄露过多内部实现细节

如果直接公开 draft/internal 事件对象，会泄露过多内部实现细节。

如果按本轮建议采用 public projection，则泄露风险可接受。

原因：

- public 事件只暴露引用，不暴露完整内部对象
- public 事件不再暴露自由形态 `data`
- public 事件只保留审计和观察真正需要的信息

结论：

- 风险存在，但可通过“projection + refs + white-list details + extensions”控制住

## 10. v1 / v2 public / v2 draft 三层关系

本轮不需要重构三层关系，只需要在 v2 public 增加一个新的 sync query 方法。

冻结后建议层次为：

### v1 frozen public

- 保持不变

### v2 public

- 在现有 phase-1 public 基础上新增：
  - `get_workflow_events`

### v2 draft/internal

- 继续保留：
  - `draft_get_workflow_events`
  - 更完整、更高保真的内部事件对象
  - `timing_closure`
  - `ila_debug`

职责区分：

- v2 public 给客户端稳定时间线
- v2 draft/internal 保留内部调试级全量事件

## 11. 本轮 schema 草案

本轮建议新增以下 public schema 草案：

- [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
- [v2-public-get-workflow-events-params.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-get-workflow-events-params.schema.json)
- [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

这三份 schema 的定位是：

- 表达下一批 public 的推荐冻结形态
- 不直接等于 draft/internal 当前实现

## 12. 需要 PM 最终拍板的点

- 是否接受 `get_workflow_events` 进入下一批正式 public
- 是否接受“公开 projection，而不是直接公开 draft 事件对象”
- 是否接受 cursor 分页默认值 `100`、最大值 `200`
- 是否接受“workflow 存在期间，不对 public 事件时间线做静默保留裁剪”的语义
- 是否接受“新增 public event type 需要单独 freeze review”的兼容策略

## 13. 本轮架构结论

- 建议 `get_workflow_events` 进入下一批正式 public
- 但必须以新的 public projection schema 公开，不能直接公开 draft/internal 原始事件对象
- 建议必须引入 cursor 分页
- 建议暂不引入复杂过滤和 offset/page 分页
- `get_workflow` 与 `get_workflow_events` 的边界应冻结为：
  - `get_workflow` = 当前态
  - `get_workflow_events` = 时间线
- v1 / v2 public / v2 draft 三层关系无需重构，只是在 v2 public 新增一个稳定 query 方法

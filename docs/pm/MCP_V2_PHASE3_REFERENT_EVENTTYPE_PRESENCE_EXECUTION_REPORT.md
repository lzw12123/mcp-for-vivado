### 角色
MCP / public schema implementation 线程

### 本次任务
执行 v2 phase-3 `authored-content referent candidate subset event-type-specific presence-rule freeze`，对 `action_proposed`、`requires_confirmation`、`requires_user_input` 三个 event type 落地 `referent_scope`、`referent_reuse_mode`、`referent_stability` 的最小 presence freeze。

### 完成情况
- 已完成：
  - 更新 public workflow event schema，为 `action_proposed`、`requires_confirmation`、`requires_user_input` 三个 event type 增加条件 required
  - 保持非候选 event type 继续 optional
  - 更新 schema 回归测试
  - 保持 `expected_behavior_ref` / `stimulus_mapping_ref` 继续 semantic-freeze
  - 保持 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续不进入 public schema
- 未完成：
  - 未新增 public MCP 方法名
  - 未新增 public event type
  - 未把 `expected_behavior_ref` / `stimulus_mapping_ref` 提升为显式 public schema
  - 未把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 提升为显式 public schema

### 交付物
- 文档：
  - [MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_EXECUTION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_EXECUTION_REPORT.md)
- 文件：
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- Schema / 接口 / 产物：
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md)
  - [FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW.md)
- 已覆盖的要求：
  - `action_proposed` 已进入正式 presence freeze
  - `requires_confirmation` 已进入正式 presence freeze
  - `requires_user_input` 已进入正式 presence freeze
  - 三个 event type 上 `referent_scope` / `referent_reuse_mode` / `referent_stability` 进入条件 required
  - 不做全局 required 收紧
  - 其余 event type 继续 optional
  - `expected_behavior_ref` / `stimulus_mapping_ref` 继续 semantic-freeze
  - `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续不进入 public schema
  - 不新增 public event type
- 尚未覆盖的要求：
  - `expected_behavior_ref` / `stimulus_mapping_ref` 的显式 public schema freeze 仍待后续单独评审

### 关键决策
- 决策 1：
  - 正式进入 presence freeze 的 event type 为：
    - `action_proposed`
    - `requires_confirmation`
    - `requires_user_input`
- 决策 2：
  - 这三个 event type 上，以下字段现在为条件 required：
    - `referent_scope`
    - `referent_reuse_mode`
    - `referent_stability`
- 决策 3：
  - 其余 event type 继续保持 optional，因为它们不稳定承载 referent-aware transition 摘要。
- 决策 4：
  - 继续沿用 `extensions.transition.*`，不新增 public event type。

### 风险与遗留问题
- 风险：
  - 如果上游事件发射实现未按候选边界稳定产出三字段，新的条件 required 会把该偏差暴露为协议不兼容。
- 遗留问题：
  - `expected_behavior_ref` / `stimulus_mapping_ref` 仍未脱离 semantic-freeze。
  - `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 仍未进入显式 public schema。
  - 更细的 event-type applicability 条件仍可继续收紧，但本轮未表达为更复杂的 schema 条件。
- 需要 PM 或其他角色确认的事项：
  - 是否下一轮继续把适用边界从“按 event_type”收紧到“按 event_type + target_domain / follow_up_class”。
  - 是否要对三类候选 event type 补充更明确的发射约束文档。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - v2 public event / documentation 线程
- 建议下游先读取的文件：
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不新增 public MCP 方法名
  - 不新增新的 public event type
  - 不把 `expected_behavior_ref` / `stimulus_mapping_ref` 直接拉出 semantic-freeze
  - 不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 过早冻结成 public contract
  - 不把三字段直接做成所有 event type 的全局 required

### 自评结论
需要 PM 复核后再进入下一角色

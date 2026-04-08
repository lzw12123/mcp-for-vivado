### 角色
MCP / public schema 评审线程

### 本次任务
收敛 v2 phase-3 中 `referent_scope` / `referent_reuse_mode` / `referent_stability` 在特定 event type 上的显式 presence freeze 评审边界。

### 完成情况
- 已完成：
  - 新增 referent candidate subset event-type presence schema review 文档
  - 补充 public schema 回归测试，明确这轮只冻结 review 边界，不直接执行 schema required 收紧
  - 收敛 freeze-now event-type subset / keep-optional set / compatibility plan
- 未完成：
  - 未新增 public MCP 方法名
  - 未新增 public event type
  - 未把 event-type-specific presence freeze 直接写入 schema

### 交付物
- 文档：
  - [FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md)
  - [MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW_REPORT.md)
- 文件：
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- Schema / 接口 / 产物：
  - 无新增 schema 约束
  - 复核对象：
    - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_REVIEW.md)
  - [FPGA_MCP_V2_PHASE3_REFERENT_SUBSET_VALUESET_PRESENCE_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_SUBSET_VALUESET_PRESENCE_REVIEW.md)
- 已覆盖的要求：
  - 评审 `action_proposed` 是否具备 presence freeze 条件
  - 评审 `requires_confirmation` 是否具备 presence freeze 条件
  - 评审 `requires_user_input` 是否具备 presence freeze 条件
  - 明确其余 event type 继续保持 optional
  - 明确不新增 public event type
  - 明确兼容策略
- 尚未覆盖的要求：
  - PM 尚未最终拍板是否把三类候选 event type 从 review 状态推进到实际 schema execution

### 关键决策
- 决策 1：
  - 进入 presence freeze 候选的 event type 为：
    - `action_proposed`
    - `requires_confirmation`
    - `requires_user_input`
- 决策 2：
  - 进入候选的字段为：
    - `referent_scope`
    - `referent_reuse_mode`
    - `referent_stability`
- 决策 3：
  - 其余 event type 继续保持 optional，不做全局 required 收紧。
- 决策 4：
  - 本轮先冻结 review 边界，不直接把 conditional required 写进 schema。

### 风险与遗留问题
- 风险：
  - 如果过早把条件 required 直接写进 schema，可能把“事件不适用”误收紧为“协议错误”。
- 遗留问题：
  - `expected_behavior_ref` / `stimulus_mapping_ref` 仍未脱离 semantic-freeze。
  - `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 仍未进入显式 public contract。
  - event-type-specific applicability boundary 仍需后续实现线程与 PM 最终拍板。
- 需要 PM 或其他角色确认的事项：
  - 是否接受三类候选 event type 作为唯一 presence freeze execution 集合。
  - 是否接受 `requires_user_input` 继续保持最窄适用边界。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - MCP / public schema implementation 线程
- 建议下游先读取的文件：
  - [FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_EVENTTYPE_PRESENCE_SCHEMA_REVIEW.md)
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不新增 public MCP 方法名
  - 不新增新的 public event type
  - 不把 `expected_behavior_ref` / `stimulus_mapping_ref` 直接拉出 semantic-freeze
  - 不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 过早冻结成 public contract
  - 不把三字段直接做成全局 required

### 自评结论
需要 PM 复核后再进入下一角色

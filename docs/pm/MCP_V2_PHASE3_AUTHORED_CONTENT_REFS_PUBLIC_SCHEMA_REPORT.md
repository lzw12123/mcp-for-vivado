### 角色
MCP / public schema 评审线程

### 本次任务
收敛 v2 phase-3 中 authored-content refs public referent freeze review 的显式 schema 评审边界，判断 `expected_behavior_ref` / `stimulus_mapping_ref` 是否具备脱离 semantic-freeze 的条件，并确定最小 referent 候选字段集合。

### 完成情况
- 已完成：
  - 新增 authored-content refs public schema review 文档
  - 补充 public schema 回归测试，明确本轮只是冻结 review 边界和 candidate subset，并未执行 schema freeze
  - 收敛 freeze-now candidate subset / keep-semantic-freeze / compatibility plan
- 未完成：
  - 未新增 public MCP 方法名
  - 未新增 public event type
  - 未把 `expected_behavior_ref` / `stimulus_mapping_ref` 上提为显式 public schema
  - 未把 referent candidate subset 实际写入 public schema

### 交付物
- 文档：
  - [FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REVIEW.md)
  - [MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REPORT.md)
- 文件：
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- Schema / 接口 / 产物：
  - 无新增 public schema 字段
  - 复核对象：
    - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
    - [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_FOURTHLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_FOURTHLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_REVIEW.md)
  - [FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFERENT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFERENT_REVIEW.md)
  - [FPGA_MCP_V2_PHASE3_REFERENT_FREEZE_PUBLIC_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_REFERENT_FREEZE_PUBLIC_SCHEMA_REVIEW.md)
  - [V2_AUTHORED_CONTENT_REFERENT_FREEZE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md)
  - [V2_WORKFLOW_AUTHORED_CONTENT_REFERENT_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_AUTHORED_CONTENT_REFERENT_CONSUMPTION.md)
- 已覆盖的要求：
  - 评审 `expected_behavior_ref` 是否具备脱离 semantic-freeze 条件
  - 评审 `stimulus_mapping_ref` 是否具备脱离 semantic-freeze 条件
  - 评审 `referent_scope` / `referent_reuse_mode` / `referent_stability` 是否可以进入显式 public schema 候选
  - 明确不新增新的 public event type
  - 明确兼容策略
- 尚未覆盖的要求：
  - PM 尚未最终拍板是否把候选子集从 review 状态推进到实际 explicit public schema execution

### 关键决策
- 决策 1：
  - `expected_behavior_ref` 本轮不能脱离 semantic-freeze。
- 决策 2：
  - `stimulus_mapping_ref` 本轮不能脱离 semantic-freeze。
- 决策 3：
  - `referent_scope`、`referent_reuse_mode`、`referent_stability` 已足够稳定，可进入“显式 public schema 候选子集”，但本轮不直接执行 schema freeze。
- 决策 4：
  - `referent_origin`、`referent_basis_ref`、`referent_gap_codes` 继续保持 companion / semantic-freeze，不进入第一批显式 public schema 候选。
- 决策 5：
  - 不新增 public event type，继续复用现有 public event type，并沿用 `extensions.transition.*`。

### 风险与遗留问题
- 风险：
  - 如果在本轮 review 阶段就直接执行 schema freeze，客户端会把仍处于 review 的 referent 解释层误读为已完全冻结的长期 public contract。
- 遗留问题：
  - `expected_behavior_ref` 的 public referent 语义仍未跨 inventory / proof / candidate / re-entry 路径完成 freeze。
  - `stimulus_mapping_ref` 的 public referent 语义仍未跨 direct reuse / proof-pinned reuse / candidate reuse / compatibility reuse 路径完成 freeze。
  - `referent_scope` / `referent_reuse_mode` / `referent_stability` 的 event-type presence rules 仍未单独冻结。
- 需要 PM 或其他角色确认的事项：
  - 是否接受把 `referent_scope` / `referent_reuse_mode` / `referent_stability` 作为下一步 explicit public schema execution 的唯一候选子集。
  - 是否继续要求 `expected_behavior_ref` / `stimulus_mapping_ref` 在候选子集执行稳定后再单独评审。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - v2 public schema implementation 线程
- 建议下游先读取的文件：
  - [FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFS_PUBLIC_SCHEMA_REVIEW.md)
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不新增 public MCP 方法名
  - 不新增新的 public event type，除非再走单独 freeze review
  - 不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 过早冻结成 public contract

### 自评结论
需要 PM 复核后再进入下一角色

### 角色
MCP / public schema 线程

### 本次任务
评审并收敛 v2 phase-3 中 oracle / stimulus contract 相关 public event / public schema 的 freeze 边界，判断哪些字段已足够稳定可进入显式 public schema，哪些仍应继续保持 semantic-freeze / companion。

### 完成情况
- 已完成：
  - 新增 oracle / stimulus contract public schema review 文档
  - 补充 public schema 回归测试，明确 oracle / stimulus contract 相关字段仍未进入显式 schema
  - 收敛 freeze-now / keep-semantic-freeze / compatibility plan
- 未完成：
  - 未新增 public MCP 方法名
  - 未新增 public event type
  - 未把 oracle / stimulus contract 字段上提为显式 public schema

### 交付物
- 文档：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REVIEW.md)
  - [MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REPORT.md)
- 文件：
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- Schema / 接口 / 产物：
  - 无新增 public schema 字段
  - 复核对象：
    - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
    - [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md)
  - [V2_WORKFLOW_ORACLE_STIMULUS_CONTRACT_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORACLE_STIMULUS_CONTRACT_CONSUMPTION.md)
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
- 已覆盖的要求：
  - 评审 `expected_behavior_ref` / `stimulus_mapping_ref` 是否具备脱离 semantic-freeze 条件
  - 评审 contract validation 字段是否适合进入显式 public schema
  - 明确不新增新的 public event type
  - 明确兼容策略
- 尚未覆盖的要求：
  - PM 尚未最终拍板是否继续把 contract validation 字段全部保留在 semantic-freeze，还是后续单独冻结一部分

### 关键决策
- 决策 1：
  - `expected_behavior_ref` 与 `stimulus_mapping_ref` 本轮继续保持 semantic-freeze，不进入显式 public schema。
- 决策 2：
  - `contract_kind`、`contract_source`、`contract_scope`、`binding_mode`、`validation_status`、`validation_basis_ref`、`validation_gap_codes` 本轮不进入显式 public schema，继续保留在现有 `extensions.transition.*` 兼容边界内作为 semantic-freeze / companion 语义。

### 风险与遗留问题
- 风险：
  - 如果过早把 contract validation provenance 上提为 explicit public schema，客户端会对尚未冻结的 authored oracle / stimulus 解释层产生过拟合。
- 遗留问题：
  - `expected_behavior_ref` 的 referent 语义仍未跨 inventory / selection / proof-consumption / re-entry 场景完成 public freeze。
  - `stimulus_mapping_ref` 仍未跨 authored stimulus / inferred stimulus / replay mutation 路径完成 public freeze。
  - contract validation 字段的 public presence rules 与 value-set freeze 仍未单独评审完成。
- 需要 PM 或其他角色确认的事项：
  - 是否接受“本轮不新增显式 public schema 字段”的收敛结论。
  - 后续是否要把 authored-contract provenance 与 validation-result provenance 分开做 freeze review。

### 对下游的直接输入
- 可直接启动的角色：
  - PM
  - v2 public event 实现线程
- 建议下游先读取的文件：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_PUBLIC_SCHEMA_REVIEW.md)
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不新增 public MCP 方法名
  - 不新增新的 public event type，除非再走单独 freeze review
  - 不因为内部 contract 语义已存在就自动把全部 companion / provenance 上提为 public schema

### 自评结论
需要 PM 复核后再进入下一角色

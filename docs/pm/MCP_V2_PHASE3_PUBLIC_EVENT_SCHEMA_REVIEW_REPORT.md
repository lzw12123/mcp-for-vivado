# 角色
MCP/public schema 线程

### 本次任务
评审并收敛 v2 phase-3 中 public event transition / coverage 的显式 schema freeze 边界，判断哪些字段可以进入显式 public schema，哪些仍应保持 semantic-freeze。

### 完成情况
- 已完成：
  - 新增 transition / coverage public schema review 文档
  - 更新 [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)，为 `extensions.transition` 冻结一小组显式可选字段
  - 新增 schema 回归测试
  - 收敛 freeze-now / keep-semantic-freeze / compatibility plan
- 未完成：
  - 未修改 v1 接口
  - 未新增 public MCP 方法名
  - 未新增 public event type

### 交付物
- 文档：
  - [FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md)
  - [MCP_V2_PHASE3_PUBLIC_EVENT_SCHEMA_REVIEW_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_V2_PHASE3_PUBLIC_EVENT_SCHEMA_REVIEW_REPORT.md)
- 文件：
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- Schema / 接口 / 产物：
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [v2-public-workflow-events-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-events-result.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md)
  - [FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md)
  - [FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md)
  - [V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md)
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
- 已覆盖的要求：
  - 明确了建议正式 schema 化的字段：
    - `coverage_scope`
    - `coverage_assessment_ref`
    - `used_testbench_ref`
    - `trigger_kind`
    - `follow_up_class`
    - `trigger_ref`
  - 明确了继续保持 semantic-freeze 的字段：
    - `expected_behavior_ref`
    - `stimulus_mapping_ref`
  - 明确了不需要新增 public event type
  - 明确了兼容策略：
    - 保持在 `extensions.transition.*` 路径
    - freeze-now 子集进入显式可选 schema
    - 非冻结 companion 字段继续允许存在，但不视为 public contract
  - 明确了旧 `extensions.transition.*` 的过渡方式：
    - 不重命名
    - 不迁移路径
    - 只把已稳定子集从“纯语义冻结”提升为“显式可选 schema”
- 尚未覆盖的要求：
  - `expected_behavior_ref` / `stimulus_mapping_ref` 的 public freeze 仍待后续轮次

### 关键决策
- 决策 1：
  - 不新增 public event type，继续复用现有 event type，把 transition / coverage 解释信息放在 `extensions.transition`。
- 决策 2：
  - 只冻结 ref-first 和 provenance-first 的六个字段，不把仍依赖 oracle / stimulus 解释层的字段一起上提。

### 风险与遗留问题
- 风险：
  - `trigger_kind` 和 `follow_up_class` 的字段本身已足够稳定，但其取值集合仍可能继续扩展，因此本轮没有把它们的值枚举锁死到 schema。
- 遗留问题：
  - `expected_behavior_ref` 和 `stimulus_mapping_ref` 仍然依赖未冻结的 user-authored oracle / stimulus contract。
  - 当前 public schema 已允许显式字段，但 public server 侧是否立即开始稳定产出这些字段，仍可按后续实施节奏推进。
- 需要 PM 或其他角色确认的事项：
  - 是否接受这六个字段作为本轮 freeze-now 子集
  - 是否继续把 `expected_behavior_ref` / `stimulus_mapping_ref` 保持 semantic-freeze，直到 oracle / stimulus contract 单独冻结

### 对下游的直接输入
- 可直接启动的角色：
  - PM / public API 文档线程 / v2 public event 实施线程
- 建议下游先读取的文件：
  - [FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md)
  - [v2-public-workflow-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/mcp/v2-public-workflow-event.schema.json)
  - [test_v2_public_event_schema.py](/D:/ai_playgraund/vivado_mcp/tests/test_v2_public_event_schema.py)
- 下游实现时必须遵守的约束：
  - 不修改 v1 已冻结接口
  - 不新增 public MCP 方法名
  - 不新增 public event type，除非再走单独 freeze review
  - 不把非冻结 companion 字段自动视为正式 public contract

### 自评结论
需要 PM 复核后再进入下一角色

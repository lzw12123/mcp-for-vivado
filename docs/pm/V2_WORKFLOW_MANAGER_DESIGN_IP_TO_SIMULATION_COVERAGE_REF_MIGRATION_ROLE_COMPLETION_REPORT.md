### 角色
workflow manager 实现角色

### 本次任务
把 `design_ip -> run_simulation` 的 post-design simulation reentry 接口，从旧的语义字段消费，迁移到新的 coverage schema / ref 边界。

### 完成情况
- 已完成：
  - `WorkflowManager` 已优先消费 `simulation_context_inventory_ref`、`coverage_inventory_ref`、`coverage_proof_refs`、`last_post_design_simulation_ref`、`post_design_functional_policy_ref`
  - `design_ip -> run_simulation` 的 post-design functional revalidation 已迁移到 ref-first 判定
  - 新 ref 与旧语义字段的优先级已固定为“新 ref 优先，旧字段仅兼容兜底”
  - proposal / result / provenance 已补入新的 coverage ref 来源字段
  - 最小测试与 draft server 端到端回归已补齐
- 未完成：
  - 还没有引入独立的 orchestration coverage object store
  - `last_post_design_simulation_ref` 这轮只作为消费/provenance 来源，未新增自动生成策略

### 交付物
- 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_COVERAGE_REF_MIGRATION.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_WORKFLOW_MANAGER_DESIGN_IP_TO_SIMULATION_COVERAGE_REF_MIGRATION_ROLE_COMPLETION_REPORT.md`
- 文件：
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_v2_draft_server.py`
- Schema / 接口 / 协议：
  - 无新增 schema
  - 无新增 public MCP 方法
  - 继续沿用既有 `design_ip -> run_simulation` graph edge

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_KICKOFF.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md`
- 对应的交接文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_REVALIDATION_MINIMAL.md`
- 已覆盖的要求：
  - 新 coverage ref 已进入 workflow 判定
  - 新 ref 与旧语义字段优先级已明确
  - 保持原有四类分流：`auto_execute` / `requires_confirmation` / `requires_user_input` / `blocked`
  - proposal / result / provenance 继续保留 `coverage_scope`、`coverage_assessment_ref`、`used_testbench_ref`、`expected_behavior_ref`、`stimulus_mapping_ref`
  - 不改 v1 接口，不新增 public 方法
- 尚未覆盖的要求：
  - 还没有把 coverage inventory / proof 从 `design_intent` 的 ref-index 容器迁到独立持久化对象仓库

### 关键决策
- 决策 1：
  - 采用 ref-first 消费顺序：显式 transition override > `WorkflowContext` ref > 旧 `design_intent` 语义字段 fallback
- 决策 2：
  - 一旦某个 formal ref family 已声明但不可解析，不再对同一家族 silently fallback 到旧字段，直接进入 `requires_user_input`

### 风险与遗留问题
- 风险：
  - 当前 ref 解析仍依赖 `design_intent` 内的 ref-index 容器命名约定，后续如果 object store 落地，需要再收敛成统一 resolver
- 遗留问题：
  - `last_post_design_simulation_ref` 还没有统一的生产来源
  - `post_design_functional_policy_ref` 当前只消费最小 override 字段，尚未 schema 化 policy 对象本体
- 需要 PM 或其他角色确认的事项：
  - 后续若引入独立 coverage object store，是否保持当前这些 ref-index 容器名作为兼容读取路径

### 对下游的直接输入
- 可直接启动的角色：
  - workflow manager 后续 reentry / cross-domain 增强角色
  - coverage object-store / context resolver 设计角色
- 建议下游先读取的文件：
  - `/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_COVERAGE_REF_MIGRATION.md`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py`
- 下游实现时必须遵守的约束：
  - 不回退为旧语义字段优先
  - 不让 adapter 决定 post-design simulation reentry
  - 不新增 public MCP 方法名来承载这轮迁移

### 自评结论
可直接进入下一角色

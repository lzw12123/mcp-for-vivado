# 角色完成汇报

### 角色
仿真 / testbench 策略线程

### 本次任务
把 `user-authored oracle / stimulus contract validation` 正式接入多 testbench / oracle / stimulus 的内部选择策略，使 reusable simulation context 的仲裁从 proof-first 扩展为 proof-first + contract-aware。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中新增 contract-aware arbitration helper，并让 `contract_kind`、`contract_source`、`contract_scope`、`binding_mode`、`validation_status`、`validation_basis_ref`、`validation_gap_codes` 正式参与内部排序
  - 将 contract-aware ranking 接入多 `CoverageProof` 仲裁
  - 将 contract-aware ranking 接入 `design_block_design -> run_simulation` 的多 simulation candidate 仲裁
  - 保持 `design_ip -> run_simulation` 的 proof-first reuse 边界不变，但让 proof winner 的选中过程正式受 contract validation 影响
  - 更新 multi-testbench / oracle / stimulus 策略文档为 contract-aware 版本
  - 补两条最小回归测试，覆盖多 proof 和多 candidate 的 contract-aware winner 选择
- 未完成：
  - 未对 user-authored oracle / stimulus 内容本身做语义解析
  - 未新增 public MCP 方法
  - 未修改 v1 已冻结接口
  - 未把 `expected_behavior_ref` / `stimulus_mapping_ref` 升格为 public schema

### 交付物
- 文档：
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [V2_PHASE3_CONTRACT_AWARE_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_CONTRACT_AWARE_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md)
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [V2_WORKFLOW_ORACLE_STIMULUS_CONTRACT_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORACLE_STIMULUS_CONTRACT_CONSUMPTION.md)
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)
- 已覆盖的要求：
  - contract validation 已正式进入多 proof / 多 candidate arbitration
  - `contract_kind`、`contract_source`、`contract_scope`、`binding_mode`、`validation_status`、`validation_basis_ref`、`validation_gap_codes` 已正式参与排序
  - 已明确 contract-aware 选择如何影响 proof arbitration、testbench arbitration、oracle / stimulus reuse selection
  - 已优先改善 `design_ip -> run_simulation` 与 `design_block_design -> run_simulation`
  - 保持不新增 public MCP 方法
  - 保持不修改 v1 已冻结接口
  - 保持不把 `expected_behavior_ref` / `stimulus_mapping_ref` 上提为 public schema
- 尚未覆盖的要求：
  - 不做 public event freeze-now 子集扩大
  - 不做 user-authored contract 内容语义 freeze
  - 不做新的 public companion/schema freeze

### 关键决策
- 决策 1：
  - 多 `CoverageProof` 的排序从“target/testbench/proof-only”扩展为“target/testbench/contract/proof”，其中 contract ranking 会优先比较：
    - 验证记录覆盖数
    - `validation_status`
    - `binding_mode`
    - `contract_source`
    - `contract_scope`
    - `validation_basis_ref`
    - `validation_gap_codes`
- 决策 2：
  - `design_block_design -> run_simulation` 的多 simulation candidate 排序引入同样的 contract-aware 子分数；当 target alignment、scope、risk 等相同而 contract 质量不同，validated explicit binding 的 candidate 可以稳定胜出。
- 决策 3：
  - proof-first reuse 边界不放宽：
    - IP 路径仍先选 proof，再决定 testbench / oracle / stimulus reuse
    - 不因为 proof-backed contract 较弱就静默回退到 legacy context
    - contract 质量决定的是 winner 稳定性和 disposition，不是绕过 proof-first 的新 fallback

### 风险与遗留问题
- 风险：
  - 当前 contract-aware arbitration 是结构化字段排序，不是 contract 内容语义正确性的证明
  - 多 proof / 多 candidate 即使已选出唯一 winner，仍维持 confirmation-first，auto-execute 扩张有限
- 遗留问题：
  - 未解析 user-authored oracle / stimulus 文件内容
  - 未把 contract ranking 原因提升为 public schema
  - block-design 路径仍保留较强的 confirmation-first 总边界
- 需要 PM 或其他角色确认的事项：
  - 下一轮若继续压缩 confirmation-first 比例，需要先决定是：
    - 放宽“多 winner arbitration 必然 confirmation-first”的边界
    - 还是继续增强 contract proof / target alignment 可信度后再放宽

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排线程
  - PM / 架构复核线程
- 建议下游先读取的文件：
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- 下游实现时必须遵守的约束：
  - 不新增 public MCP 方法
  - 不修改 v1 已冻结接口
  - 不把 `expected_behavior_ref` / `stimulus_mapping_ref` 做 public schema freeze
  - 不把 contract-aware ranking 误解为 contract semantic validation 的替代品

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager`
  - 结果：`Ran 68 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 122 tests ... OK`

### 自评结论
可直接进入下一角色

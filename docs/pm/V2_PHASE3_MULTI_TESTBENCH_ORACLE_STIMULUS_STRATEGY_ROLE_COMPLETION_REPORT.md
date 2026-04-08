# 角色完成汇报

### 角色
仿真/testbench 策略线程

### 本次任务
定义并实现 v2 phase-3 多 testbench / oracle / stimulus 的最小稳定内部策略边界，使 proof/candidate 在多个 simulation 入口之间的选择更一致、更可审计。

### 完成情况
- 已完成：
  - 定义多 `CoverageProof` 的最小排序/仲裁规则，并落地到 `WorkflowManager`
  - 定义多 testbench / oracle / stimulus 的最小选择与复用规则
  - 为 `design_ip -> run_simulation` 接入 proof arbitration 与 reusable context arbitration
  - 为 `design_block_design -> run_simulation` 接入多 candidate 排序与 confirmation-first 降级
  - 把内部选择结果写入 provenance / transition data，增加审计可见性
  - 补最小文档和最小测试
- 未完成：
  - 未解析用户自定义 oracle/stimulus 内容语义
  - 未新增 public schema / public MCP surface
  - 未放宽 block-design revalidation 的 confirmation-first 总边界

### 交付物
- 文档：
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [V2_PHASE3_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md)
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
  - [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)
  - [V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md)
  - [coverage-inventory.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-inventory.schema.json)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)
- 已覆盖的要求：
  - 明确多 testbench 候选的最小排序/仲裁规则
  - 明确 oracle / stimulus 的最小选择与复用规则
  - 明确哪些场景可以稳定选中单一 simulation context
  - 明确哪些场景必须继续 `requires_confirmation`
  - 明确哪些场景必须继续 `requires_user_input`
  - 保持不新增 public MCP 方法
  - 保持不修改 v1 已冻结接口
  - 保持 companion payload 不上提到 public / `WorkflowContext` 顶层
- 尚未覆盖的要求：
  - 不做 public event transition / coverage 显式 schema freeze
  - 不做 user-authored oracle/stimulus 深语义 contract
  - 不做新的 public MCP 能力扩展

### 关键决策
- 决策 1：
  - 多 `CoverageProof` 的选择先按 target alignment、preferred testbench、proof strength、scope、proof source、完整度排序；若 top proof 仍对应不同 simulation context，则直接 `requires_user_input`。
- 决策 2：
  - 当多 simulation candidates 或多 proofs 经 arbitration 后仍能唯一选中 winner 时，允许内部稳定选中单一 context，但把路径压回 `selection_requires_confirmation`，而不是把多候选场景直接放进 auto-execute。
- 决策 3：
  - oracle / stimulus 采用 proof-first reuse：
    - IP 路径优先 `CoverageProof`
    - BD 路径优先 candidate-explicit，其次 proof，再其次唯一 hint
  - 只要选择依赖 hint-only 或多候选 arbitration，就进入 confirmation-first。

### 风险与遗留问题
- 风险：
  - 当前 arbitration 仍是 conservative ranking，不是 user-authored test asset 的语义正确性证明。
  - 多 proof 只要参与 arbitration，就会把路径压回 confirmation-first；这提高了稳定性，但不会显著扩大 auto-execute。
- 遗留问题：
  - 未对用户自己的 oracle/stimulus 文件做内容级解析
  - 未对 block-design system contract 做更强语义证明
  - 未把多个 simulation candidate 的排序原因提炼成 public schema
- 需要 PM 或其他角色确认的事项：
  - 下一轮若继续压缩 confirmation-first 比例，应优先决定是：
    - 放宽多 proof arbitration 的 confirmation 边界
    - 还是继续增强 design-delta-aware target alignment / contract proof

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排线程
  - PM / 架构复核线程
- 建议下游先读取的文件：
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_TOPOLOGY_AWARE_COVERAGE_PROOF_CONSUMPTION.md)
- 下游实现时必须遵守的约束：
  - 不新增 public MCP 方法
  - 不修改 v1 已冻结接口
  - 不把本轮新增 selection provenance 升格为 public schema
  - 不把 hint-only / inventory-singleton 的选择误视为强 proof auto boundary

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager`
  - 结果：`Ran 62 tests ... OK`

### 自评结论
可直接进入下一角色

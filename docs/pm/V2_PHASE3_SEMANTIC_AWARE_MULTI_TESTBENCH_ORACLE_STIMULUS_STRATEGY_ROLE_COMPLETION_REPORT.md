# 角色完成汇报

### 角色
仿真 / testbench 策略线程

### 本次任务
把 `user-authored oracle / stimulus 内容级 semantic validation` 正式接入多 testbench / oracle / stimulus 的内部选择策略，使 reusable simulation context 的仲裁从 proof-aware、contract-aware 进一步扩展为 semantic-aware。

### 完成情况
- 已完成：
  - 将 `oracle_semantic_class`、`oracle_observation_scope`、`oracle_strictness`、`stimulus_semantic_class`、`stimulus_drive_scope`、`stimulus_determinism`、`semantic_validation_status`、`semantic_basis_ref`、`semantic_gap_codes` 正式接入内部 arbitration
  - 扩展 `WorkflowManager` 的 arbitration 分数，使多 `CoverageProof` 和多 block-design simulation candidate 在 contract 相近时还能按 semantic 质量稳定选 winner
  - 更新 multi-testbench / oracle / stimulus 策略文档为 semantic-aware 版本
  - 补两条最小回归测试，分别覆盖多 proof 和多 candidate 的 semantic-aware winner 选择
- 未完成：
  - 未冻结 parser AST / IR / raw diagnostics / normalization trace 为 public contract
  - 未新增 public MCP 方法
  - 未修改 v1 已冻结接口
  - 未把 `expected_behavior_ref` / `stimulus_mapping_ref` 上提为 public schema

### 交付物
- 文档：
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [V2_PHASE3_SEMANTIC_AWARE_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_SEMANTIC_AWARE_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [workflow_manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/workflow_manager.py)
  - [test_workflow_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_workflow_manager.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_SECONDLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_SECONDLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_SEMANTIC_VALIDATION_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_SEMANTIC_VALIDATION_REVIEW.md)
  - [V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md)
  - [V2_WORKFLOW_ORACLE_STIMULUS_SEMANTIC_CONSUMPTION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_ORACLE_STIMULUS_SEMANTIC_CONSUMPTION.md)
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)
- 已覆盖的要求：
  - 内容级 semantic validation 已正式进入多 proof / 多 candidate arbitration
  - 指定的 semantic 字段已正式参与排序
  - 已明确 semantic-aware 选择如何影响 proof arbitration、testbench arbitration、oracle / stimulus reuse selection
  - 已优先改善 `design_ip -> run_simulation` 与 `design_block_design -> run_simulation`
  - 保持不新增 public MCP 方法
  - 保持不修改 v1 已冻结接口
  - 保持不把 `expected_behavior_ref` / `stimulus_mapping_ref` 上提为 public schema
- 尚未覆盖的要求：
  - 不扩大 public event 的 freeze-now 子集
  - 不冻结 parser AST / IR / raw diagnostics / normalization trace 为 public contract
  - 不做新的 public schema freeze

### 关键决策
- 决策 1：
  - 多 `CoverageProof` 的排序从“target/testbench/contract/proof”扩展为“target/testbench/contract+semantic/proof”，其中 semantic-aware 子分数正式比较：
    - `semantic_validation_status`
    - `oracle_semantic_class`
    - `stimulus_semantic_class`
    - `oracle_observation_scope`
    - `stimulus_drive_scope`
    - `oracle_strictness`
    - `stimulus_determinism`
    - `semantic_basis_ref`
    - `semantic_gap_codes`
- 决策 2：
  - `design_block_design -> run_simulation` 的多 candidate 排序采用同样的 semantic-aware 子分数；当 target alignment、risk、contract 质量相同时，语义更明确、更完整的 candidate 可稳定胜出。
- 决策 3：
  - proof-first reuse 边界继续保留：
    - IP 路径仍先选 proof，再决定 testbench / oracle / stimulus reuse
    - 不因为 semantic 较弱就静默回退到 legacy context
    - semantic 质量决定的是 winner 稳定性和 disposition，不是绕过 proof-first 的新 fallback

### 风险与遗留问题
- 风险：
  - 当前 semantic-aware arbitration 仍是最小稳定排序，不是 parser-level 语义等价证明
  - 多 proof / 多 candidate 即使已选出唯一 winner，仍保留 confirmation-first，总体 auto-execute 扩张有限
- 遗留问题：
  - 未冻结 parser AST / IR / raw diagnostics / normalization trace
  - 未把 semantic-aware ranking 原因提升为 public schema
  - 未对跨文件、多 authored 资产的深层语义合并做更强保证
- 需要 PM 或其他角色确认的事项：
  - 下一轮若要继续压缩 confirmation-first，比起继续加大排序复杂度，更需要先决定是否放宽“多候选 arbitration 必然 confirmation-first”的风险边界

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
  - 不把 semantic-aware ranking 误解为 parser/AST 级 public contract

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager`
  - 结果：`Ran 74 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 128 tests ... OK`

### 自评结论
可直接进入下一角色

### 角色
工具链 / contract validation 线程

### 本次任务
落地 v2 phase-3 `user-authored oracle / stimulus contract validation` 的最小可执行闭环，在不新增 public MCP 方法、不修改 v1 冻结接口的前提下，让 adapter 稳定生成可被 coverage proof / simulation revalidation / workflow disposition 消费的 contract validation 结果模型。

### 完成情况
- 已完成：
  - 在 toolchain / adapter 层打通最小 contract validation 结果模型
  - 稳定生成并输出：
    - `contract_kind`
    - `contract_source`
    - `contract_scope`
    - `binding_mode`
    - `validation_status`
    - `validation_basis_ref`
    - `validation_gap_codes`
  - `CoverageProof` 正式对象已挂接：
    - `oracle_contract_validation_ref`
    - `stimulus_contract_validation_ref`
  - `run_simulation_minimal(...)` 已输出：
    - `contract_validation_refs`
    - `contract_validations`
    - `contract_validations_by_ref`
    - `contract_validations.json`
  - contract validation gap 已并入：
    - `CoverageProof.gaps`
    - `CoverageProof.gap_codes`
    - `CoverageProof.gap_families`
    - companion `coverage_gap_analysis`
- 未完成：
  - 未做 user-authored oracle 内容级语义验证
  - 未做 user-authored stimulus 内容级语义验证
  - 未做多 contract 深度 ranking / arbitration
  - 未把 `expected_behavior_ref` / `stimulus_mapping_ref` 脱离 semantic-freeze

### 交付物
- 文档：
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_PHASE3_CONTRACT_VALIDATION_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_CONTRACT_VALIDATION_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 契约：
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md)
  - [FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_PUBLIC_EVENT_TRANSITION_COVERAGE_SCHEMA_REVIEW.md)
  - [V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_MULTI_TESTBENCH_ORACLE_STIMULUS_STRATEGY.md)
- 已覆盖的要求：
  - 定义最小 contract validation 输出模型
  - 稳定输出 frozen-now 字段集合
  - 输出可供 coverage proof / simulation revalidation / workflow disposition 消费
  - 不新增 public MCP 方法
  - 不修改 v1 冻结接口
- 尚未覆盖的要求：
  - public `expected_behavior_ref` / `stimulus_mapping_ref` freeze
  - parser / format adapter 细节 public freeze
  - user-authored contract 内容级验证

### 关键决策
- 决策 1：
  - `CoverageProof` 只正式挂接 contract validation refs，不把 user-authored contract 解析细节直接冻结进 public 语义。
- 决策 2：
  - 当未发现 user-authored contract 时，不伪造 validated 结果，而是输出：
    - `contract_source=adapter_reported`
    - `binding_mode=compatibility_fallback`
    - `validation_status=conservative`
- 决策 3：
  - 当发现多个同分候选或 scope 明显不匹配时，优先输出 `ambiguous` / `invalid`，并把 gap codes 合并回 formal proof。

### 风险与遗留问题
- 风险：
  - 当前 user-authored contract 发现仍基于文件名、目录和 scope 启发式，不是内容级语义验证。
  - 在多 oracle / 多 stimulus 并存的工程里，当前规则更倾向于保守落到 `ambiguous`。
- 遗留问题：
  - 未验证 oracle/stimulus 文件内容是否真的与当前 `expected_behavior_ref` / `stimulus_mapping_ref` 语义一致。
  - 未做跨格式统一 parser 行为冻结。
  - 未做 multi-contract ranking 的更细粒度策略。
- 需要 PM 或其他角色确认的事项：
  - 下一轮若要继续降低 `design_* -> run_simulation` 的 confirmation 比例，应优先评审“内容级 contract validation”还是“multi-contract arbitration”。

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排线程
  - 仿真 / testbench 策略线程
- 建议下游先读取的文件：
  - [V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
- 下游实现时必须遵守的约束：
  - 不把 `expected_behavior_ref` / `stimulus_mapping_ref` 直接当成 public-frozen contract
  - 对 `validation_status=conservative|ambiguous|invalid` 的 case 保留 confirmation / input / blocked 通道
  - 不把 filename-based discovery 误当成内容级 contract verification

### 验证命令和结果
- `python -m py_compile src\\fpga_mcp\\toolchain\\v2_models.py src\\fpga_mcp\\toolchain\\v2_adapter.py src\\fpga_mcp\\toolchain\\__init__.py tests\\test_toolchain_v2_adapter.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - 结果：`Ran 25 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server -v`
  - 结果：`Ran 116 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 152 tests ... OK`

### 自评结论
需要 PM 复核后再进入下一角色

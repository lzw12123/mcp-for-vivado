### 角色
工具链 / semantic parser 线程

### 本次任务
落地 v2 phase-3 的 user-authored oracle / stimulus 内容级 semantic validation 最小可执行闭环，在不新增 public MCP 方法、不修改 v1 冻结接口的前提下，让 adapter 稳定生成 semantic atom 与 semantic validation 结果，并继续服务于 coverage proof / simulation revalidation / workflow disposition。

### 完成情况
- 已完成：
  - 在 toolchain / adapter 层补齐最小 semantic validation 输出模型。
  - 在现有 `contract_validations[*]` 中稳定生成：
    - `oracle_semantic_class`
    - `oracle_observation_scope`
    - `oracle_strictness`
    - `stimulus_semantic_class`
    - `stimulus_drive_scope`
    - `stimulus_determinism`
    - `semantic_validation_status`
    - `semantic_basis_ref`
    - `semantic_gap_codes`
  - 将 semantic validation 结果继续通过既有 proof/ref 路径输出：
    - `oracle_contract_validation_ref`
    - `stimulus_contract_validation_ref`
    - `contract_validation_refs`
    - `contract_validations`
    - `contract_validations_by_ref`
  - 将 semantic gap 稳定并入：
    - `CoverageProof.gaps`
    - `CoverageProof.gap_codes`
    - `CoverageProof.gap_families`
    - `coverage_gap_analysis`
  - 补充了 `validated / conservative / ambiguous / invalid` 的最小回归测试。
  - 补充设计说明文档与 baseline/alignment 文档更新。
- 未完成：
  - 未冻结 parser AST / IR / normalization trace。
  - 未做多 oracle / 多 stimulus 的深度 ranking / merge。
  - 未做 user-authored 语义与 `expected_behavior_ref` / `stimulus_mapping_ref` 的强等价验证。
  - 未做内容级 strong proof 提升。

### 交付物
- 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_CONTRACT_VALIDATION.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md`
- 文件：
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py`
  - `/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py`
- Schema / 接口 / 协议：
  - 无新的 public MCP 方法
  - 无 v1 冻结接口变更
  - 无 public coverage schema freeze 扩展
  - semantic atom 继续作为 internal/result-first 字段存在于 `contract_validations[*]`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_SECONDLINE_CHECKPOINT_MEMO.md`
- 对应的交接文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_SEMANTIC_VALIDATION_REVIEW.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_CONTRACT_REVIEW.md`
- 已覆盖的要求：
  - 补齐最小 semantic validation 输出模型
  - 稳定输出冻结字段
  - 输出继续服务于 coverage proof / simulation revalidation / workflow disposition
  - 不让 adapter 直接决定 disposition
  - 不新增 public MCP 方法
  - 补最小测试和说明文档
- 尚未覆盖的要求：
  - 无。剩余未完成项属于本轮明确允许保守留空的高级自动化范围

### 关键决策
- 决策 1：
  - semantic validation 不新开 public object，而是挂在现有 `contract_validations[*]` 上，避免把 parser 细节过早冻结成 public contract。
- 决策 2：
  - `expected_behavior_ref` / `stimulus_mapping_ref` 继续保持 semantic-freeze；semantic validation 仅通过 ref 关联和 gap 合并影响 proof/workflow。
- 决策 3：
  - semantic atom 采用跨格式 token-level conservative normalization，只冻结结果字段和 gap code，不冻结 AST / IR。
- 决策 4：
  - 当 semantic 生成不够可信时，优先落入 `conservative / ambiguous / invalid` 与 `semantic_gap_codes`，不伪造强语义对齐结论。

### 风险与遗留问题
- 风险：
  - 当前语义识别仍以保守 token/class 规则为主，复杂 user-authored 资产可能只能得到 `conservative`。
  - 多文件、多 contract 并存时，当前只做最小 ambiguity 检测，不做深度排序和合并。
- 遗留问题：
  - 未做内容级等价验证，无法证明 user-authored oracle/stimulus 与 semantic-freeze refs 的强一致性。
  - 未提升 proof_strength；semantic validation 目前主要提供 gap reduction 和 disposition input。
- 需要 PM 或其他角色确认的事项：
  - 下一轮如果要继续降低 confirmation 比例，建议先由 orchestration / policy 线程评估哪些 `semantic_validation_status` 与 `semantic_gap_codes` 可直接进入更强分流规则。

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排 / policy 线程
  - 仿真 / testbench 策略线程
- 建议下游先读取的文件：
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ORACLE_STIMULUS_SEMANTIC_VALIDATION.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py`
- 下游实现时必须遵守的约束：
  - 不能把 semantic atom 直接当成 public schema freeze。
  - 不能跳过 `oracle_contract_validation_ref` / `stimulus_contract_validation_ref` 直接依赖 adapter-private parser trace。
  - 对 `validated / conservative / ambiguous / invalid` 的消费必须仍由 workflow / policy 决策，不由 adapter 决定 disposition。

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\toolchain\v2_models.py src\fpga_mcp\toolchain\v2_adapter.py src\fpga_mcp\toolchain\__init__.py tests\test_toolchain_v2_adapter.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - 结果：`Ran 27 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server -v`
  - 结果：`Ran 122 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 160 tests ... OK`

### 自评结论
需要 PM 复核后再进入下一角色

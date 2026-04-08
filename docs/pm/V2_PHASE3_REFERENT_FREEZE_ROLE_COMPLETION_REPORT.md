### 角色
工具链 / referent normalization 线程

### 本次任务
落地 v2 phase-3 的 user-authored oracle / stimulus authored-content referent freeze 最小可执行闭环，在不新增 public MCP 方法、不修改 v1 冻结接口、不上提 `expected_behavior_ref` / `stimulus_mapping_ref` 为 public schema 的前提下，让 adapter 稳定生成 authored-content referent 结果模型，并继续服务于 coverage proof / simulation revalidation / workflow disposition。

### 完成情况
- 已完成：
  - 在 toolchain / adapter 层定义并生成最小 referent 输出模型。
  - 稳定输出：
    - `referent_kind`
    - `referent_origin`
    - `referent_scope`
    - `referent_surface_refs`
    - `referent_reuse_mode`
    - `referent_stability`
    - `referent_basis_ref`
    - `referent_gap_codes`
  - 补齐 companion refs / objects：
    - `referent_refs`
    - `authored_content_referents`
    - `authored_content_referents_by_ref`
    - `oracle_referent_ref`
    - `stimulus_referent_ref`
  - 通过 gap 合并继续把 referent 结果送入：
    - `CoverageProof.gaps`
    - `CoverageProof.gap_codes`
    - `CoverageProof.gap_families`
    - `coverage_gap_analysis`
  - 输出 `authored_content_referents.json` artifact。
  - 增加 `stable / conservative / ambiguous / invalid` 四类 referent 稳定性回归测试。
  - 补齐说明文档与 baseline/alignment 文档更新。
- 未完成：
  - 未冻结 referent normalization / merge / ranking 细节。
  - 未将 `expected_behavior_ref` / `stimulus_mapping_ref` 脱离 semantic-freeze。
  - 未做跨多个 user-authored 资产的强 referent equivalence。
  - 未把 referent 对象上提为 public schema。

### 交付物
- 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md`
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
  - referent 继续作为 companion/internal 结果对象输出

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_THIRDLINE_CHECKPOINT_MEMO.md`
- 对应的交接文档：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_AUTHORED_CONTENT_REFERENT_REVIEW.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_ORACLE_STIMULUS_SEMANTIC_VALIDATION_REVIEW.md`
- 已覆盖的要求：
  - 定义最小 referent 输出模型
  - 稳定生成 freeze-now referent 字段
  - 输出继续服务于 proof / workflow / simulation revalidation
  - 不让 adapter 直接决定 disposition
  - 不新增 public MCP 方法
  - 补最小测试和说明文档
- 尚未覆盖的要求：
  - 无。剩余缺口属于本轮明确允许继续保守留空的 referent provenance / equivalence / public freeze 范围

### 关键决策
- 决策 1：
  - referent 作为独立 companion 对象输出，而不是继续把全部 referent 语义塞进 `CoverageProof` public schema。
- 决策 2：
  - referent 仍通过既有 ref-first 路径被 proof/workflow 消费，不新增 public event 或 public MCP surface。
- 决策 3：
  - `referent_surface_refs` 优先使用语义验证直接给出的 surface；缺失时保守回退到 coverage-context surfaces，并显式打 `referent_surface_inferred`。
- 决策 4：
  - `referent_stability` 直接从 contract validation + semantic validation 的组合结果收敛，不单独发明新的 workflow disposition 语义。

### 风险与遗留问题
- 风险：
  - 当前 referent 仍然依赖已有 contract/semantic 结果，深度 equivalence 与 provenance 排序尚未冻结。
  - 多 authored-content 候选并存时，当前只给出 `candidate_selected` / `ambiguous`，不做更强 ranking。
- 遗留问题：
  - 未实现 referent 的 public freeze。
  - 未实现 referent merge trace / normalization trace 的可稳定消费版本。
  - 未实现跨多个 simulation candidate 的 referent family 等价证明。
- 需要 PM 或其他角色确认的事项：
  - 下一轮如果要降低 `design_ip -> run_simulation` 或 `design_block_design -> run_simulation` 的 confirmation 比例，建议由 workflow/policy 线程先评审哪些 `referent_stability` / `referent_gap_codes` 可以进入正式裁决面。

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排 / policy 线程
  - 仿真 / testbench 策略线程
  - MCP / public schema 评审线程
- 建议下游先读取的文件：
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_AUTHORED_CONTENT_REFERENT_FREEZE.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md`
  - `/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py`
- 下游实现时必须遵守的约束：
  - 不要把 referent companion 对象直接等同为 public schema freeze。
  - 不要跳过 `oracle_referent_ref` / `stimulus_referent_ref` 与 `contract_validation_ref` 的关联直接消费 adapter-private 归一化细节。
  - referent 仍然只提供 evidence / candidate / disposition input，不由 adapter 直接决定 workflow 去向。

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\toolchain\v2_models.py src\fpga_mcp\toolchain\v2_adapter.py src\fpga_mcp\toolchain\__init__.py tests\test_toolchain_v2_adapter.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - 结果：`Ran 27 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server -v`
  - 结果：`Ran 128 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 166 tests ... OK`

### 自评结论
需要 PM 复核后再进入下一角色

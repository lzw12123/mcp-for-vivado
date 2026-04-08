### 角色
工具链适配工程师

### 本次任务
增强 v2 phase-2 的 system-level coverage inventory / coverage proof 生成能力，为后续重新评审 `design_block_design -> run_simulation` 是否解冻提供更完整的前置对象，但不直接解冻该路径，也不修改 workflow/public API。

### 完成情况
- 已完成：
  - 在 `run_simulation_minimal(...)` 中增强 system/integration scope 推断
  - 增强 `CoverageInventory.supported_scopes`
  - 增强 `CoverageProof.target_object_refs`
  - 增强 system/block-design 相关 companion hints：
    - `block_design_refs`
    - `interface_surface_refs`
    - `functional_surface_refs`
    - `system_scope_notes`
  - 增强 system/integration 场景的 `expected_behavior_refs`
  - 增强 system/integration 场景的 `stimulus_mapping_refs`
  - 增强 system-level proof gaps，明确哪些证据仍然只是保守推断
  - 新增 block-design/integration 场景回归测试
  - 更新 toolchain 设计说明文档
- 未完成：
  - 未实现精确到“修改过的 block-design region”级 proof targeting
  - 未实现 multi-testbench / multi-oracle / multi-stimulus 自动消歧
  - 未实现 system contract 的真实资产级解析与验证
  - 未把 `design_block_design -> run_simulation` 直接推进到默认 graph

### 交付物
- 文档：
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [V2_SYSTEM_LEVEL_COVERAGE_PROOF_ENHANCEMENT_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_SYSTEM_LEVEL_COVERAGE_PROOF_ENHANCEMENT_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 契约：
  - 未新增 public MCP 方法
  - 未修改 v1 已冻结接口
  - 未修改 workflow public event 类型

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md)
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- 已覆盖的要求：
  - system/block-design scope 的 coverage inventory 增强
  - system/block-design scope 的 `target_object_refs` 增强
  - 更保守但更明确的 coverage gaps
  - functional surface / interface scope 的最小映射
  - 输出继续以 refs 和 `*_by_ref` 容器提供给 workflow 消费
- 尚未覆盖的要求：
  - 精确 modified BD region proof
  - 强 system-level oracle/stimulus 资产验证
  - 多候选自动消歧

### 关键决策
- 决策 1：
  - 不修改 `ProjectSummary` 契约，block-design ref 发现直接从 `.xpr` 的 `sources_*` 文件集中补做只读解析。
- 决策 2：
  - system-level 增强优先体现在 formal object 可容纳的字段上：
    - `supported_scopes`
    - `target_object_refs`
    - `expected_behavior_ref(s)`
    - `stimulus_mapping_ref(s)`
    - `gaps`
- 决策 3：
  - block-design / interface / functional surface 的细粒度映射先作为 companion hints 输出，而不是强塞进 schema 之外的 formal object。
- 决策 4：
  - 对无法可靠推断的 system-level 语义继续留 gap，不伪造 coverage completeness。

### 风险与遗留问题
- 风险：
  - 当前 `block_design_refs` 只能证明“工程里存在哪些 `.bd`”，不能证明某次行为变化必然由哪个 BD region 引起
  - `functional_surface_refs` 仍是命名/信号启发式，不是 netlist-aware / topology-aware 推理
  - system/integration 的 `expected_behavior_ref` 与 `stimulus_mapping_ref` 仍然是 adapter-derived placeholders
- 遗留问题：
  - 如果后续要解冻 `design_block_design -> run_simulation`，仍需补更强的 system contract / integration coverage proof
  - 多个 `.bd` 并存时，目前只会显式报 gap，不做所有权判定
  - 没有对现有用户 oracle/stimulus 文件做内容级消费
- 需要 PM 或其他角色确认的事项：
  - 是否接受当前 “coarse BD + functional/interface surface + conservative gaps” 作为下一轮 architecture review 的输入
  - 是否要把下一轮重点放在 modified-BD ownership proof，而不是继续扩展 workflow

### 对下游的直接输入
- 可直接启动的角色：
  - 架构评审线程
  - workflow / orchestration 线程
- 建议下游先读取的文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- 下游实现时必须遵守的约束：
  - 不能把本轮增强误判为 `design_block_design -> run_simulation` 已解冻
  - 继续优先消费 formal refs 和 `*_by_ref` 容器
  - 对 system-level proof 仍需尊重 `gaps`
  - 不能把 adapter-derived placeholders 当成用户确认过的 system contract

### 验证命令和结果
- 命令：
  - `python -m py_compile src\fpga_mcp\toolchain\v2_adapter.py tests\test_toolchain_v2_adapter.py`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
- 结果：
  - `py_compile` 通过
  - `tests.test_toolchain_v2_adapter`：24 项通过
  - 全量测试：195 项通过

### 自评结论
需要 PM 复核后再进入下一角色

### 角色
工具链适配工程师

### 本次任务
补齐 v2 phase-2 中 `design_ip -> run_simulation` coverage ref-first 边界所需的 toolchain 正式生成能力，使 adapter 能稳定产出：
- `simulation_context_inventory`
- `coverage_inventory`
- `coverage_proof`
- 以及 workflow 可直接消费的相关 refs / `*_by_ref` 容器

### 完成情况
- 已完成：
  - 在 `run_simulation_minimal(...)` 中正式生成 `simulation_context_inventory`
  - 在 `run_simulation_minimal(...)` 中正式生成 `CoverageInventory`
  - 在 `run_simulation_minimal(...)` 中正式生成 `CoverageProof`
  - 输出 companion refs：
    - `simulation_context_inventory_ref`
    - `coverage_inventory_ref`
    - `coverage_proof_refs`
    - `last_post_design_simulation_ref`
    - `post_design_functional_policy_ref`
  - 输出 companion containers：
    - `simulation_context_inventories_by_ref`
    - `coverage_inventories_by_ref`
    - `coverage_proofs_by_ref`
    - `post_design_simulations_by_ref`
    - `post_design_functional_policies_by_ref`
  - 落盘 JSON artifacts：
    - `simulation_context_inventory.json`
    - `coverage_inventory.json`
    - `coverage_proof.json`
    - `post_design_functional_policy.json`
    - `last_post_design_simulation.json`
  - 新增回归测试，覆盖强证明和保守证明两类场景
  - 更新 toolchain 设计说明文档
- 未完成：
  - 未实现多 testbench 的优先级推断与自动消歧
  - 未实现基于真实 oracle/stimulus 文件内容的语义级解析
  - 未实现精确“修改过的 IP/BD 对象”级 coverage proof targeting
  - 未引入 coverage 百分比、line/toggle/fsm 等工具相关统计口径

### 交付物
- 文档：
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_SIMULATION_COVERAGE_OBJECT_GENERATION_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 契约：
  - 本轮未新增 public MCP 方法
  - 本轮未修改 v1 已冻结接口
  - adapter 结果新增 formal coverage object payload 与 refs，但仍保留 `AdapterOperationResult` 外壳

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_BOUNDARY_REVIEW.md)
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
  - [V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_COVERAGE_REF_MIGRATION.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_POST_DESIGN_IP_TO_SIMULATION_COVERAGE_REF_MIGRATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- 已覆盖的要求：
  - `CoverageInventory` 从 simulation 输入稳定生成
  - `CoverageProof` 从 simulation 输入稳定生成
  - `simulation_context_inventory` 最小字段稳定生成
  - formal refs 与 `*_by_ref` 容器稳定输出
  - 输出可直接支撑现有 workflow ref-first 消费
  - 不新增 public MCP 方法
  - adapter 不决定 workflow 下一跳
- 尚未覆盖的要求：
  - 多 testbench 自动优选
  - 精确 modified target 到 coverage proof 的强绑定
  - 复杂 oracle/stimulus 资产自动理解

### 关键决策
- 决策 1：
  - 把 formal coverage object 生成放进 `run_simulation_minimal(...)`，因为这里已经稳定持有 `simulation_top`、testbench、signals/assertion-focus、simulation findings 和 artifact 根目录，最容易形成正式主来源。
- 决策 2：
  - 维持 `AdapterOperationResult` 外壳不变，只在 `data` 中补 formal refs、formal objects、`*_by_ref` 容器和 JSON artifacts，避免触碰 workflow/public API。
- 决策 3：
  - companion refs `last_post_design_simulation_ref` 和 `post_design_functional_policy_ref` 也由 adapter 一并生成，减少 workflow 在 ref-first 路径上继续依赖人工预填。
- 决策 4：
  - `CoverageProof.proof_strength` 与 `gaps` 采用保守启发式：
    - 有显式 signals -> `strong`
    - 无 signals 但有 assertion-focus -> `moderate`
    - 只剩 smoke fallback -> `weak`

### 风险与遗留问题
- 风险：
  - 当前 `target_object_refs` 仍以 `project.top` / `sim_top` 为主，不一定精确映射到“这次实际被修改的 design object”
  - `expected_behavior_ref` / `stimulus_mapping_ref` 目前是稳定 ref id，不是对用户现有 oracle/stimulus 文件的深语义解析
  - `coverage_scope` 依赖 simulation top / testbench 命名和 signals 是否存在，仍是保守推断
- 遗留问题：
  - 多 testbench 场景仍需要上层提供优先级或人工确认
  - system-level / integration-level coverage proof 仍然偏保守，适合用作 workflow 风险输入，不适合当成强 coverage 统计结论
  - 若后续需要把 coverage objects 直接持久化进 workflow store，还需要编排层确定落库/索引策略
- 需要 PM 或其他角色确认的事项：
  - 是否接受当前 `project.top` / `sim_top` 级别的 `target_object_refs` 作为 phase-2 最小可执行 proof targeting
  - 是否需要下一轮把 `expected_behavior_ref` / `stimulus_mapping_ref` 向真实资产文件解析推进

### 对下游的直接输入
- 可直接启动的角色：
  - workflow / orchestration 线程
  - post-design simulation reentry 相关线程
- 建议下游先读取的文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- 下游实现时必须遵守的约束：
  - 不要让 adapter 决定下一跳
  - 优先消费 formal refs 和 `*_by_ref` 容器
  - 只有 formal ref family 缺失时，才允许兼容旧 semantic 字段
  - 不要把本轮保守 heuristics 误当成精确覆盖率统计

### 验证命令和结果
- 命令：
  - `python -m py_compile src\fpga_mcp\toolchain\v2_models.py src\fpga_mcp\toolchain\v2_adapter.py src\fpga_mcp\toolchain\__init__.py tests\test_toolchain_v2_adapter.py`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
- 结果：
  - `py_compile` 通过
  - `tests.test_toolchain_v2_adapter`：23 项通过
  - 全量测试：194 项通过

### 自评结论
需要 PM 复核后再进入下一角色

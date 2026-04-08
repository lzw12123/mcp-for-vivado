### 角色
工具链/coverage proof 线程

### 本次任务
落地 v2 phase-3 第一轮 `topology-aware coverage proof` 的最小可执行闭环，增强 toolchain / adapter 对 block design topology、interface path、functional surface 的结构化 proof 输出，不修改 v1 冻结接口，不新增 public MCP 方法，不提前冻结 public schema。

### 完成情况
- 已完成：
  - 在 `CoverageInventory` 正式对象中补齐 topology-aware inventory 字段：
    - `block_design_refs`
    - `functional_surface_refs`
    - `interface_surface_refs`
    - `interface_path_refs`
    - `bd_topology_refs`
  - 在 `CoverageProof` 正式对象中补齐 topology-aware proof 字段：
    - `gap_codes`
    - `gap_families`
    - `block_design_refs`
    - `functional_surface_refs`
    - `interface_surface_refs`
    - `interface_path_refs`
    - `bd_topology_refs`
    - `alignment_strategy`
    - `alignment_confidence`
  - 把 `design_block_design_to_run_simulation` candidate 与 topology-aware target alignment 正式对齐：
    - `target_alignment_mode`
    - `target_alignment_confidence`
    - `interface_path_refs`
    - `bd_topology_refs`
  - 细化 topology-aware gap classification，并保持 formal `gaps` 与 machine-readable `gap_codes` 对齐
  - 更新 coverage schema、测试和说明文档
- 未完成：
  - 未实现基于 design delta / netlist / routed topology 的精确 modified-region proof
  - 未实现多 testbench / 多 oracle / 多 stimulus 的自动消歧
  - 未实现 user-authored oracle / stimulus 内容级解析
  - 未把 companion payload 上提到 public schema 或 WorkflowContext 顶层

### 交付物
- 文档：
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_PHASE3_TOPOLOGY_AWARE_COVERAGE_PROOF_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE3_TOPOLOGY_AWARE_COVERAGE_PROOF_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 契约：
  - [coverage-inventory.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-inventory.schema.json)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE3_KICKOFF_REVIEW.md)
  - [FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md)
  - [FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md)
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
- 已覆盖的要求：
  - 增强 topology-aware coverage proof 生成能力
  - 对 block design topology、interface path、functional surface 输出更结构化 proof
  - 输出继续服务于现有 workflow / policy 消费
  - 不新增 public MCP 方法
  - 不修改 v1 已冻结接口
  - 不提前做 public schema freeze
- 尚未覆盖的要求：
  - 更强的 design-delta-aware / modified-region-aware topology proof
  - 多 testbench / oracle / stimulus 策略冻结
  - public coverage / event schema 显式冻结

### 关键决策
- 决策 1：
  - phase-3 第一轮优先增强 formal `CoverageInventory` / `CoverageProof` 本体，而不是只继续扩 companion payload。
- 决策 2：
  - `interface_path_refs` 和 `bd_topology_refs` 采用保守推断，只在信号命名和 BD source 可支持时生成；生成不出时落入 topology-aware gaps，不伪造强 proof。
- 决策 3：
  - `alignment_strategy` 先冻结为：
    - `match_bd_topology_and_interface_paths`
    - `match_block_design_and_surface_refs`
  - `alignment_confidence` 先冻结为：
    - `strong`
    - `moderate`
    - `conservative`

### 风险与遗留问题
- 风险：
  - 当前 topology-aware proof 仍然主要基于 project source、simulation signals 和命名启发式，不是 netlist-aware 或 routed-topology-aware。
  - 在多 `.bd`、多系统 testbench、复杂 oracle/stimulus 资产下，proof 仍可能停留在 conservative / moderate。
- 遗留问题：
  - 仍不能稳定产出“这次 modified BD region 就是被 revalidated target”的强证明。
  - 仍不能自动解析用户自己的 oracle/stimulus 内容并建立强绑定。
  - 仍不能自动完成多 testbench / oracle / stimulus ranking。
- 需要 PM 或其他角色确认的事项：
  - 下一轮如果要降低 confirmation-first 比例，应优先决定是继续做 design-delta-aware topology proof，还是先做 multi-testbench / oracle ranking。

### 对下游的直接输入
- 可直接启动的角色：
  - 流程与编排线程
  - 仿真/testbench 策略线程
- 建议下游先读取的文件：
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [coverage-proof.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/coverage-proof.schema.json)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
- 下游实现时必须遵守的约束：
  - 不把 current companion payload 自动上提为 public schema
  - 不把 adapter 生成的 topology-aware proof 误当成 exact modified-object proof
  - 对 `alignment_confidence=conservative|moderate` 的 case 仍要保留 confirmation / input 通道

### 验证命令和结果
- `python -m py_compile src\\fpga_mcp\\toolchain\\v2_models.py src\\fpga_mcp\\toolchain\\v2_adapter.py src\\fpga_mcp\\toolchain\\__init__.py tests\\test_toolchain_v2_adapter.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - 结果：`Ran 25 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server -v`
  - 结果：`Ran 109 tests ... OK`
- `$env:PYTHONPATH='src'; python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 145 tests ... OK`

### 自评结论
需要 PM 复核后再进入下一角色

### 角色
工具链适配工程师

### 本次任务
补齐 `design_block_design -> run_simulation` 所需的 system-level simulation follow-up candidate 与 oracle/gap/target-alignment machine-readable 输出能力。

### 完成情况
- 已完成：
  - 在 adapter 层为 `run_simulation_minimal(...)` 增强 system-level follow-up candidate 生成
  - 生成 machine-readable `oracle_hints`
  - 生成 machine-readable `stimulus_hints`
  - 生成 machine-readable `coverage_gap_analysis`
  - 生成 machine-readable `target_alignment_hints`
  - 在 integration/system scope 下输出 `design_block_design_to_run_simulation` companion payload
  - 为 follow-up candidate 增加独立 JSON artifact
  - 补齐 toolchain 定向测试和 workflow/public 回归验证
- 未完成：
  - 未做 user-authored oracle/stimulus 文件内容级解析
  - 未做多 testbench / 多 oracle / 多 stimulus 的自动消歧
  - 未把 companion payload 下沉成新的 workflow/public 正式 schema

### 交付物
- 文档：
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_BD_SIMULATION_FOLLOW_UP_CANDIDATE_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_BD_SIMULATION_FOLLOW_UP_CANDIDATE_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 协议：
  - 未新增 public MCP 方法
  - 未修改 v1 冻结接口
  - 未修改 workflow public event 类型
  - 新增 adapter companion payload：
    - `design_block_design_to_run_simulation`
    - `oracle_hints`
    - `stimulus_hints`
    - `coverage_gap_analysis`
    - `target_alignment_hints`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_BD_TO_SIMULATION_REENTRY_REVIEW.md)
  - [FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_POST_DESIGN_SIMULATION_REENTRY_ARCHITECTURE.md)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- 已覆盖的要求：
  - 定义最小 system-level simulation follow-up candidate 生成逻辑
  - 输出 machine-readable oracle/stimulus hints
  - 输出 machine-readable gap codes / gap families
  - 输出 finer target-alignment hints
  - 保持 adapter 不决定 workflow 下一跳
  - 保持不新增 public MCP 方法
  - 保持不修改 v1 冻结接口
- 尚未覆盖的要求：
  - 仍未提供完整 system oracle 内容级解析
  - 仍未提供多候选自动消歧和强 target-alignment 证明

### 关键决策
- 决策 1：
  - 保持 `CoverageInventory` / `CoverageProof` 正式对象 schema 不变，不直接往 formal object 里塞新字段。
  - machine-readable oracle/gap/target-alignment 能力通过 companion payload 输出，避免破坏当前 ref-first 边界。
- 决策 2：
  - `design_block_design_to_run_simulation` 只在 `integration_testbench` / `system_testbench` 且存在 BD 或 surface 映射时生成。
  - unit/interface scope 不误生成 system-level follow-up candidate。

### 风险与遗留问题
- 风险：
  - 当前 `oracle_hints` / `stimulus_hints` 仍是 adapter 推导，不等价于已验证的用户资产。
  - `target_alignment_hints` 仍是 coverage/surface 侧的候选映射，不是对具体 design delta 的 topology-aware 精确对齐。
- 遗留问题：
  - 多 `.bd` / 多 testbench / 多 oracle / 多 stimulus 的自动优先级仍缺失。
  - `coverage_gap_analysis` 当前是 toolchain companion 语义，workflow 还未直接消费这些 machine-readable 字段。
- 需要 PM 或其他角色确认的事项：
  - 是否在下一轮把 `design_block_design_to_run_simulation` companion payload 进一步接入 workflow 的自动 candidate 选择。
  - 是否需要为 companion payload 单独冻结 schema。

### 对下游的直接输入
- 可直接启动的角色：
  - workflow / orchestration 线程
  - system architecture 复核线程
- 建议下游先读取的文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
  - [V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_COVERAGE_OBJECT_GENERATION.md)
- 下游实现时必须遵守的约束：
  - 不把 adapter companion payload 误当成 workflow 已冻结 public schema
  - 继续以 ref-first 形式消费正式 coverage object
  - 若消费 `coverage_gap_analysis` / `target_alignment_hints`，必须保持 confirmation-first 保守边界

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\toolchain\v2_models.py src\fpga_mcp\toolchain\v2_adapter.py src\fpga_mcp\toolchain\__init__.py tests\test_toolchain_v2_adapter.py`
  - 结果：通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - 结果：`25` 项通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_workflow_manager tests.test_v2_draft_server -v`
  - 结果：`109` 项通过
- `$env:PYTHONPATH='src'; python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`145` 项通过

### 自评结论
需要 PM 复核后再进入下一角色

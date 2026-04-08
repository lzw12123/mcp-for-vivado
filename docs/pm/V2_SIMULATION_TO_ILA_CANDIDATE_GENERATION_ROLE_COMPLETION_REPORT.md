### 角色
工具链适配工程师

### 本次任务
v2 phase-2 下一轮任务：补齐 `run_simulation -> execute_ila_debug` 自动链路所需的 simulation-to-ILA 最小 replay candidate 自动生成能力，在不修改 v1 冻结接口、不新增 public MCP 方法、不下沉 workflow 决策逻辑的前提下，增强 toolchain / adapter 输出。

### 完成情况
- 已完成：
  - 在 [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py) 新增最小结构 `SimulationToIlaReplayCandidateSpec`
  - 在 [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py) 为 `run_simulation_minimal(...)` 增加 `simulation_to_ila_debug` 输出
  - 自动生成最小 `ila_debug_candidates[*]`，包含：
    - `probe_mapping`
    - `runtime_symptom_summary`
    - `simulation_top`
    - `testbench_path_or_name`
    - `hw_target_substring`
    - `device_part`
    - `supported_trigger_kinds`
  - 补充 candidate 生成元数据：
    - `candidate_generation.status`
    - `candidate_generation.symptom_source`
    - `candidate_generation.generated_candidate_count`
    - `candidate_generation.manual_input_gaps`
    - `candidate_generation.notes`
  - 把 candidate payload 同步写入 simulation summary JSON 和 adapter result data
  - 补充单元测试，覆盖：
    - 由 simulation signals 直接生成 candidate
    - 无 signals 时由 `assertion_focus` 回退生成 candidate
    - 缺少 hardware corroboration 时不生成 candidate
  - 更新 toolchain 设计文档和对齐文档
- 未完成：
  - 未实现 netlist 级真实 probe 绑定推导
  - 未实现从真实 simulation trace 自动生成复杂 ILA trigger spec
  - 未把 adapter 生成的 candidate 自动注入 workflow request payload；本轮只保证输出形态已可被现有 workflow 直接消费

### 交付物
- 文档：
  - [V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 图：
  - 本轮未新增 public schema
  - 内部稳定输出键为：
    - `AdapterOperationResult.data.simulation_to_ila_debug.enabled`
    - `AdapterOperationResult.data.simulation_to_ila_debug.ila_debug_candidates`
    - `AdapterOperationResult.data.simulation_to_ila_debug.candidate_generation`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE2_KICKOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_KICKOFF.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- 已覆盖的要求：
  - toolchain / adapter 层定义了最小 simulation-to-ILA candidate 生成逻辑
  - 明确了哪些 simulation 结果可自动生成 candidate
  - 明确了 `probe_mapping` / `runtime_symptom_summary` 的最小生成规则
  - 输出形态可直接贴合现有 workflow `simulation_to_ila_debug.ila_debug_candidates[*]` 消费
  - 未让 adapter 生成 `ActionProposal`
  - 未修改 v1 冻结接口和 public MCP 方法
- 尚未覆盖的要求：
  - 真实仿真波形到精确硬件 probe/net 的自动映射
  - 板卡/JTAG/共享硬件上下文的自动补齐
  - 多 candidate 冲突消解

### 关键决策
- 决策 1：
  - 不新增 adapter public 方法，继续复用 `run_simulation_minimal(...)`，只增强其 `data` 和 summary artifact。
  - 原因：当前 workflow 已冻结消费形态，最小风险是直接输出 `simulation_to_ila_debug` 结构，而不是新增另一层翻译入口。
- 决策 2：
  - `probe_mapping` 采用最小字符串映射，优先从 `SimulationMinimalSpec.signals` 生成，缺失时再从 `assertion_focus` 回退生成症状标签。
  - 原因：当前 workflow 只要求最小可执行 candidate，不要求本轮就完成 netlist 级精准 probe 绑定。

### 风险与遗留问题
- 风险：
  - 当前 `probe_mapping` 还是“症状标签 -> 逻辑 probe 编号”的最小映射，不等价于真实硬件网表绑定。
  - `hw_target_substring` 目前只从 project part 归一化推断，例如 `xc7z020clg400-1 -> xc7z020`，多设备场景仍可能不够唯一。
  - `assertion_focus` 回退生成的 candidate 适合降低人工门槛，但可执行性弱于显式 signal 驱动的 candidate。
- 遗留问题：
  - 还需要后续线程继续做 simulation trace -> richer probe mapping / ILA spec 的自动生成。
  - 如果 orchestration 后续希望“零额外搬运”直接复用 adapter 输出，仍需确认哪一层把 `result.data.simulation_to_ila_debug` 放入 workflow request payload。
- 需要 PM 或其他角色确认的事项：
  - workflow / execution bridge 是否要在下一轮直接消费 adapter 新增的 `simulation_to_ila_debug` 顶层块，而不是继续要求外部预填。
  - 后续是否要冻结更强类型的 candidate schema，而不是继续使用当前最小 dict 形态。

### 对下游的直接输入
- 可直接启动的角色：
  - workflow / orchestration 线程
  - simulation / ILA 参数推导线程
- 建议下游先读取的文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_SIMULATION_TO_ILA_CANDIDATE_GENERATION.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_SIM_TO_ILA_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - adapter 只产出 candidate / evidence，不产出 `ActionProposal`
  - workflow 仍负责 single-candidate selection 和风险裁决
  - 不修改 v1 public 接口
  - 不把 `simulation_to_ila_debug` 当成已冻结 public MCP schema

### 验证命令和结果
- 命令：
  - `$env:PYTHONPATH='src'; python -m py_compile src/fpga_mcp/toolchain/v2_models.py src/fpga_mcp/toolchain/v2_adapter.py src/fpga_mcp/toolchain/__init__.py tests/test_toolchain_v2_adapter.py`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
  - `$env:PYTHONPATH='src'; python -c "from fpga_mcp.toolchain import SimulationToIlaReplayCandidateSpec, VivadoV2Adapter; print('import_ok')"`
- 结果：
  - `py_compile` 通过
  - `tests.test_toolchain_v2_adapter`：18 项通过
  - `unittest discover`：169 项通过
  - toolchain import sanity check：`import_ok`

### 自评结论
需要 PM 复核后再进入下一角色

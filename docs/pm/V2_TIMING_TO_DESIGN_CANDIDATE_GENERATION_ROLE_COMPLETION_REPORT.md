### 角色
工具链适配工程师

### 本次任务
v2 phase-2 下一轮任务：补齐 `execute_timing_closure -> design_ip` 和 `execute_timing_closure -> design_block_design` 的 timing-to-design 自动候选生成能力，在不修改 v1 冻结接口、不新增 public MCP 方法、不下沉 workflow 决策逻辑的前提下，增强 toolchain / adapter 输出。

### 完成情况
- 已完成：
  - 在 [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py) 新增：
    - `TimingToDesignIpCandidateSpec`
    - `TimingToDesignBlockDesignCandidateSpec`
  - 在 [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py) 为 `execute_timing_closure_minimal(...)` 增加：
    - `data.timing_to_design_ip`
    - `data.timing_to_design_block_design`
  - adapter 现在能基于 timing localized-hotspot 证据自动生成：
    - `design_ip_candidates[*]`
    - `design_block_design_candidates[*]`
  - 每个 payload 都带回：
    - `enabled`
    - `candidate_generation.status`
    - `candidate_generation.notes`
    - `candidate_generation.manual_input_gaps`
    - `candidate_generation.localized_target_count`
  - `design_ip` candidate 现在会自动产出最小可消费字段：
    - `target_ip`
    - `spec`
    - `change_scope`
    - `ai_managed`
    - `risk_level`
    - `summary`
    - `managed_scope_proof`
    - `recommended_follow_up_domain`
  - `design_block_design` candidate 现在会自动产出最小可消费字段：
    - `target_bd_region`
    - `spec`
    - `change_scope`
    - `ai_managed`
    - `risk_level`
    - `summary`
    - `managed_scope_proof`
    - `recommended_follow_up_domain`
  - 补充了 timing 候选生成回归测试和设计文档
- 未完成：
  - 未实现 topology-aware 的 block design 修改计划生成
  - 未实现 netlist-aware 的 IP 本地化优化策略生成
  - 未让 adapter 自动生成真正面向性能优化的复杂 RTL/BD 修改方案；当前仍是 scaffold candidate

### 交付物
- 文档：
  - [V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION_ROLE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION_ROLE_COMPLETION_REPORT.md)
- 文件：
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
- Schema / 接口 / 图：
  - 本轮未新增 public schema
  - 内部稳定输出键为：
    - `AdapterOperationResult.data.timing_to_design_ip.enabled`
    - `AdapterOperationResult.data.timing_to_design_ip.design_ip_candidates`
    - `AdapterOperationResult.data.timing_to_design_ip.candidate_generation`
    - `AdapterOperationResult.data.timing_to_design_block_design.enabled`
    - `AdapterOperationResult.data.timing_to_design_block_design.design_block_design_candidates`
    - `AdapterOperationResult.data.timing_to_design_block_design.candidate_generation`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_PHASE2_KICKOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_KICKOFF.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_CROSS_DOMAIN_AUTO_LOOP_ARCHITECTURE.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md)
  - [V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_TIMING_AUTO_ADVANCE_ENHANCED.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
- 已覆盖的要求：
  - adapter / toolchain 层定义了最小 timing-to-design candidate 生成逻辑
  - 明确了哪些 timing 结果可以自动生成 `design_ip` candidate
  - 明确了哪些 timing 结果可以自动生成 `design_block_design` candidate
  - 明确了 managed-scope proof 和 risk hint 的最小生成规则
  - 输出形态可直接贴合现有 workflow `timing_to_design_ip` / `timing_to_design_block_design` 消费
  - adapter 仍未生成 `ActionProposal`
  - 未修改 v1 接口、public MCP 方法、workflow public event 类型
- 尚未覆盖的要求：
  - 未自动生成真正优化导向的 design spec，而是生成保守 scaffold candidate
  - 未做多 candidate 自动消歧
  - 未把 adapter 生成的 candidate 自动注入 workflow request payload；本轮只保证输出形态可被现有 workflow 直接消费

### 关键决策
- 决策 1：
  - 不新增 adapter public 方法，继续复用 `execute_timing_closure_minimal(...)`，只增强其 `data`。
  - 原因：workflow 现有 cross-domain 键名已经稳定，最小风险是直接输出 `timing_to_design_ip` / `timing_to_design_block_design`。
- 决策 2：
  - 自动生成的是“可执行但保守”的 scaffold candidate，风险 hint 默认收敛到 `L3`，高副作用场景提升到 `L4`。
  - 原因：本轮目标是降低人工输入门槛，不是让 adapter 越层承诺已经生成了安全的真实优化方案。

### 风险与遗留问题
- 风险：
  - `design_ip` candidate 当前是 scaffold spec，能被 workflow/bridge 消费，但不代表已经生成了高质量 timing 修复方案。
  - `design_block_design` candidate 的 `ip_instances` 目前按 hotspot scope 做基础 seed，仍不是 topology-aware 计划。
  - managed-scope proof 目前只是 adapter hint，workflow 仍需结合 `WorkflowContext.design_intent` 最终裁决。
- 遗留问题：
  - 还需要后续线程继续做更强的 timing hotspot -> design mutation inference。
  - 如果后续要提高自动执行比例，需要更强的 risk 判定和 design candidate 真实性证明。
- 需要 PM 或其他角色确认的事项：
  - workflow 下一轮是否直接消费 adapter 输出的 timing candidate payload，而不是继续要求外部预填。
  - architecture 线程是否要冻结更强类型的 timing-to-design candidate schema，而不是继续使用最小 dict 形态。

### 对下游的直接输入
- 可直接启动的角色：
  - workflow / orchestration 线程
  - timing closure / AI parameter inference 线程
- 建议下游先读取的文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_TIMING_TO_DESIGN_CANDIDATE_GENERATION.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_IP_MINIMAL.md)
  - [V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md](/D:/ai_playgraund/vivado_mcp/docs/orchestration/V2_WORKFLOW_CROSS_DOMAIN_TIMING_TO_BD_MINIMAL.md)
- 下游实现时必须遵守的约束：
  - adapter 只产出 candidate / evidence / hints，不产出 `ActionProposal`
  - workflow 仍负责 candidate selection、managed-scope 最终裁决、风险裁决和下一跳决定
  - 不修改 v1 public 接口
  - 不把当前 timing candidate payload 当成已冻结 public MCP schema

### 验证命令和结果
- 命令：
  - `$env:PYTHONPATH='src'; python -m py_compile src/fpga_mcp/toolchain/v2_models.py src/fpga_mcp/toolchain/v2_adapter.py src/fpga_mcp/toolchain/__init__.py tests/test_toolchain_v2_adapter.py`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
  - `$env:PYTHONPATH='src'; python -c "..."` 对 `execute_timing_closure_minimal(...)` 做定向样例打印，确认 `timing_to_design_ip` 输出结构
- 结果：
  - `py_compile` 通过
  - `tests.test_toolchain_v2_adapter`：21 项通过
  - `unittest discover`：172 项通过
  - timing candidate sanity print 成功，确认返回：
    - `design_ip_candidates[*]`
    - `candidate_generation`
    - `managed_scope_proof`
    - `risk_level`

### 自评结论
需要 PM 复核后再进入下一角色

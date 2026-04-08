### 角色
工具链适配工程师线程

### 本次任务
处理 v2 下一轮任务：补齐 ILA bitstream 生成与下载闭环，在不修改 v1 冻结协议、v2 `DesignDelta` / `EvidenceBundle` 边界和 GUI 会话职责的前提下，交付一条最小硬件闭环，让板上最终存在可被 Vivado Hardware Manager 识别的 `hw_ila`。

### 完成情况
- 已完成：
  - 在 v2 toolchain adapter 中新增 Native ILA 最小闭环能力：
    - 生成最小 RTL
    - 生成基础 manifest
    - 创建 `ila` IP
    - 加入工程
    - 生成 `.bit`
    - 生成 `.ltx`
    - 下载到板卡
  - 为 ILA 最小闭环补齐 `DesignDelta` / `EvidenceBundle` 输出
  - 增加单元测试覆盖 Native ILA RTL / XCI / bitstream / ltx / 下载结果解析
  - 增加独立 batch 实机验证脚本，并完成真实 Vivado 2025.2 + 实板执行
  - 回填 GUI 验证记录和缺陷单
  - 识别并登记新的 GUI/session 假阴性缺陷
- 未完成：
  - 未在本线程内修复 GUI/session 侧的 `get_hw_ilas` 假阴性
  - 未展开 ILA trigger 推导、capture 分析和自动化 probe 推断
  - 未把当前最小 demo 时钟源从 `STARTUPE2.CFGMCLK` 升级到板级显式时钟方案

### 交付物
- 文档：
  - [V2_ILA_BITSTREAM_CLOSURE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ILA_BITSTREAM_CLOSURE.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [V2_ILA_BITSTREAM_CLOSURE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_BITSTREAM_CLOSURE_COMPLETION_REPORT.md)
- 文件：
  - [v2_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_adapter.py)
  - [v2_models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/v2_models.py)
  - [__init__.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/__init__.py)
  - [test_toolchain_v2_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_v2_adapter.py)
  - [v2_ila_bitstream_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_bitstream_validation.py)
- Schema / 接口 / 结果：
  - 没有新增 MCP 方法
  - 没有修改 `requires_user_input`
  - 没有修改 `VisibleStep` / `TaskStage`
  - v2 adapter 新增 ILA 最小闭环入口，并继续通过 `AdapterOperationResult + data.design_deltas + data.evidence_bundles` 输出

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_ILA_DEBUG_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_DEBUG_HANDOFF.md)
  - [V2_ILA_GUI_HARDWARE_VALIDATION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_HARDWARE_VALIDATION_REPORT.md)
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
- 对应的交接文档：
  - [VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V2_BASELINE.md)
  - [V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ADAPTER_DESIGN_DELTA_EVIDENCE_ALIGNMENT.md)
  - [FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
- 已覆盖的要求：
  - 直接产出 adapter 代码、测试和说明文档
  - 明确了采用的 ILA 插入方案
  - 成功生成带 ILA 的 `.bit`
  - 成功生成 `.ltx`
  - 成功完成下载闭环
  - 给出了 GUI 会话线程后续所需产物和下一步动作
  - 如发现新问题，已登记缺陷
- 尚未覆盖的要求：
  - GUI 会话线程的真实 `ila_config_opened` / `ila_capture_opened` 通过还未在本线程内闭环
  - ILA capture 成功性尚未在本线程内完成最终 GUI 视角验收

### 关键决策
- 决策 1：
  - 采用“Native RTL 实例化 + 生成 `ila` IP”的最小方案，而不是 debug-flow 自动插桩。
  - 原因是这条路径更确定、更适合第一条可执行硬件闭环。
- 决策 2：
  - 采用 `STARTUPE2.CFGMCLK` 作为最小 demo 的时钟源。
  - 原因是不依赖 PS 软件链路，也不依赖板级外部时钟约束文件。
- 决策 3：
  - 实机验证脚本复用 adapter 生成逻辑，但使用 batch 命令执行，不修改 v1 `VivadoExecutionMode` 冻结枚举。
  - 原因是需要真实跑通工程和下载，又不能在这轮改动现有协议壳。
- 决策 4：
  - 发现 GUI/session 侧假阴性后，不在本线程顺手修改 session 代码，而是登记缺陷并把真实证据交给 GUI 会话线程。
  - 原因是不能吞掉 GUI 线程职责边界。

### 风险与遗留问题
- 风险：
  - `write_debug_probes` 对 `dbg_hub/clk` 给出“无有效时钟源元数据”警告。
  - 当前已观察到它不阻塞 `.ltx`、下载和 `hw_ila` 发现，但可能仍影响后续 capture 稳定性。
- 遗留问题：
  - 现有 GUI/hardware 验证流对 `get_hw_devices` 的第一个对象做 refresh，板上该对象是 `arm_dap`，不是 `xc7z020`。
  - 因此 GUI 线程当前仍可能错误地得到 `get_hw_ilas = 0`。
  - 该问题已登记为新缺陷 `V2-ILA-DEFECT-002`。
- 需要 PM 或其他角色确认的事项：
  - GUI 会话线程下一轮是否直接修复硬件设备选择逻辑，再重跑 `ila_config_opened` / `ila_capture_opened`
  - 是否接受当前最小 demo 继续使用 `STARTUPE2.CFGMCLK`，还是要切换到板级显式时钟源后再做最终客户演示

### 对下游的直接输入
- 可直接启动的角色：
  - Vivado GUI 会话工程师线程
  - QA / 联调线程
  - PM 验收线程
- 建议下游先读取的文件：
  - [V2_ILA_BITSTREAM_CLOSURE.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/V2_ILA_BITSTREAM_CLOSURE.md)
  - [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)
  - [V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
- 下游实现时必须遵守的约束：
  - 不要把 GUI/session 侧 `get_hw_ilas = 0` 假阴性重新归咎为 toolchain 没生成 ILA
  - 先显式选择并 refresh `xc7z020`，再做 `get_hw_ilas`
  - 不要在 GUI 线程中改动 v1 MCP / orchestration 冻结协议
  - 若要继续验证 capture，再决定是否需要替换当前最小 demo 的时钟源

### 验证命令和结果
- 单元测试：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_v2_adapter tests.test_toolchain_adapter -v`
  - 结果：20 项通过
- 全量回归：
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
  - 结果：57 项通过
- 语法检查：
  - `$env:PYTHONPATH='src'; python -m py_compile scripts\\v2_ila_bitstream_validation.py src\\fpga_mcp\\toolchain\\v2_models.py src\\fpga_mcp\\toolchain\\v2_adapter.py`
  - 结果：通过
- 真实 Vivado ILA 闭环：
  - `$env:PYTHONPATH='src'; python scripts\\v2_ila_bitstream_validation.py`
  - 结果：成功，产出 [v2_ila_bitstream_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_bitstream_validation/875253b2/v2_ila_bitstream_results.json)
  - 关键结果：
    - `wns = 26.496`
    - `setup_violations = 0`
    - `hw_ila_count = 1`
    - `hw_ila_names = ["u_ila_0"]`
- GUI 侧复查：
  - `$env:PYTHONPATH='src'; python scripts\\v2_ila_gui_hardware_validation.py`
  - 结果：脚本仍报 `ila_count = 0`
  - 解释：已定位为 GUI/session 设备选择缺陷，而不是 toolchain 产物缺失

### 自评结论
需要 PM 复核后再进入下一角色

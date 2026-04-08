### 角色
Vivado GUI 会话工程师线程

### 本次任务
处理 `V2-ILA-DEFECT-002`，修复 GUI/session 侧 ILA 硬件验证的假阴性问题，并重新验证 `ila_config_opened` 与 `ila_capture_opened`。

### 完成情况
- 已完成：
  - 修复 session 导航脚本中的硬件设备选择逻辑，不再对 `lindex [get_hw_devices] 0` 直接 refresh。
  - 改为显式解析并选择 FPGA 器件 `xc7z020`，再执行 `current_hw_device` 和 `refresh_hw_device`。
  - 为 `ila_capture_opened` 增加 capture 前的 device / `hw_ila` refresh。
  - 对齐实机验证脚本的设备选择逻辑，并重新完成真实 Vivado GUI + Hardware Manager 验证。
  - 回填验证记录与缺陷单。
- 未完成：
  - 未在本轮扩展 `.ltx` / probes file 自动关联策略；该项仅记录为非阻塞风险。

### 交付物
- 文档：
  - [V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [V2_ILA_DEFECT_002_FIX_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_DEFECT_002_FIX_REPORT.md)
  - [VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
- 文件：
  - [manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/manager.py)
  - [v2_ila_gui_hardware_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_gui_hardware_validation.py)
  - [test_vivado_session_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_vivado_session_manager.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [V2_ILA_BITSTREAM_CLOSURE_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_BITSTREAM_CLOSURE_COMPLETION_REPORT.md)
- 对应的交接文档：
  - [VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
- 已覆盖的要求：
  - 不再对 `lindex [get_hw_devices] 0` 直接 refresh
  - 显式解析并选择 `xc7z020`
  - 先 refresh `xc7z020` 再 `get_hw_ilas`
  - 重新跑真实 GUI 硬件验证
  - 给出 `ila_config_opened` / `ila_capture_opened` 的真实结论
  - 保持 `visibility_error` / `degraded` / `partial_success` / `lost` 语义不变
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - 把修复收敛在 session 导航脚本与硬件验证脚本内部，不改协议、不改 `VisibleStep`、不改 orchestration 语义。
- 决策 2：
  - 将 `.ltx` / probes file 关联告警记录为非阻塞风险，而不是重新定义为 GUI/session 可视失败。

### 风险与遗留问题
- 风险：
  - batch Hardware Manager 发现链路仍提示当前设备缺少 probes file 关联。
  - 该问题当前不阻塞两个 ILA visible step 的 GUI 验证，但后续若要稳定读取 batch capture 数据，仍建议工具链侧处理。
- 遗留问题：
  - 无新的阻塞性 GUI/session 缺陷。
- 需要 PM 或其他角色确认的事项：
  - 是否将 `V2-ILA-RISK-001` 交给工具链适配线程继续处理 `.ltx` 关联策略。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 验收线程
  - 工具链适配工程师线程
- 建议下游先读取的文件：
  - [V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/688a6f07/v2_ila_gui_hardware_results.json)
- 下游实现时必须遵守的约束：
  - 不得回退到“默认 refresh 第一个 `hw_device`”的旧逻辑。
  - 不得因体验或验证补丁修改 `visibility_error` / `partial_success` / `degraded` / `lost` 语义。
  - 不得把 `.ltx` 风险误判为 `V2-ILA-DEFECT-002` 回归。

### 自评结论
需要 PM 复核后再进入下一角色

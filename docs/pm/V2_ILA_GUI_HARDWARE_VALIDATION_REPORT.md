### 角色
Vivado GUI 会话工程师线程

### 本次任务
执行 v2 ILA 真实硬件 GUI 验证，确认 `ila_config_opened` 与 `ila_capture_opened` 在真实板卡、JTAG、Vivado Hardware Manager 环境下的实际状态，并验证 `visibility_error` / `partial_success` / `degraded` / `lost` 语义未被破坏。

### 完成情况
- 已完成：
  - 通过真实 Vivado 2025.2 Hardware Manager 发现当前 JTAG target 和器件。
  - 确认当前板卡链路状态：
    - `hw_server` 可连接
    - `hw_target` 可打开
    - 器件 `xc7z020` 可识别
  - 在真实 GUI session 中执行 `ila_config_opened`、`ila_capture_opened`，得到真实结果。
  - 验证 `visibility_error` / `degraded` / `partial_success` / `lost` 语义仍然成立。
  - 产出 v2 专用实机验证记录和阻塞/缺陷记录。
- 未完成：
  - `ila_config_opened` 未达到“真实 GUI 通过”
  - `ila_capture_opened` 未达到“真实 GUI 通过”
  - 原因不是 GUI/session 基础链路失效，而是当前板上没有 `hw_ila`

### 交付物
- 文档：
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/pm/V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [docs/pm/V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [docs/pm/V2_ILA_GUI_HARDWARE_VALIDATION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_HARDWARE_VALIDATION_REPORT.md)
- 文件：
  - [scripts/v2_ila_gui_hardware_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_gui_hardware_validation.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_GUI_SESSION_ROUND1_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_GUI_SESSION_ROUND1_COMPLETION_REPORT.md)
- 对应的交接文档：
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/pm/V2_ILA_DEBUG_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_DEBUG_HANDOFF.md)
  - [docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_ARCHITECTURE_HANDOFF.md)
- 已覆盖的要求：
  - 检查本机 Vivado 是否能通过 Hardware Manager 发现当前 JTAG 目标。
  - 检查 `hw_target` 和器件识别状态。
  - 检查当前板上是否存在可用于验证的 `hw_ila`。
  - 在真实 GUI session 中执行 `ila_config_opened` 与 `ila_capture_opened`。
  - 验证 `visibility_error` / `partial_success` / `degraded` / `lost` 语义未被破坏。
  - 回填 v2 专用验证记录和阻塞/缺陷记录。
- 尚未覆盖的要求：
  - 无法把两个 ILA visible step 标记为“真实 GUI 通过”，因为当前板上没有 `hw_ila`。

### 关键决策
- 决策 1：
  - 本轮不扩展到 PS 软件调试链路，也不临时重定义协议；只验证 Hardware Manager / ILA GUI 可视闭环的真实状态。
- 决策 2：
  - 当 `hw_server` / `hw_target` / 器件发现成功但 `hw_ila=0` 时，将其归类为“硬件/bitstream 前提缺失的验证阻塞”，而不是伪装成 GUI 已验证通过或误报为新的软件缺陷。

### 风险与遗留问题
- 风险：
  - 当前板上运行的设计不含 ILA，因此即使 GUI/session 路径正确，也无法落到真实 ILA 配置或 capture 上下文。
  - 当前仓库没有可直接下载的 `*.ltx`，也没有现成“插入 ILA -> 实现 -> 下载”的已落地工具链闭环，因此短期内仍依赖额外工程前提。
- 遗留问题：
  - 需要一个真实包含 ILA 的 bitstream 才能继续把 `ila_config_opened` / `ila_capture_opened` 提升到“真实 GUI 通过”。
- 需要 PM 或其他角色确认的事项：
  - 下一步是由工具链适配工程师补 ILA bitstream 生成/下载闭环，还是由 QA/联调提供一个已知带 ILA 的验证工程。

### 对下游的直接输入
- 可直接启动的角色：
  - 工具链适配工程师线程
  - QA / 联调线程
  - PM 验收线程
- 建议下游先读取的文件：
  - [docs/pm/V2_ILA_GUI_VALIDATION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_VALIDATION_LOG.md)
  - [docs/pm/V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md)
  - [scripts/v2_ila_gui_hardware_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_ila_gui_hardware_validation.py)
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/0e5445a3/v2_ila_gui_hardware_results.json)
- 下游实现时必须遵守的约束：
  - 不得把当前“`hw_ila` 缺失”误报为 session 层软件缺陷。
  - 不得因为验证阻塞而修改 v1/v2 已冻结的 `visibility_error` / `partial_success` / `degraded` / `lost` 语义。
  - 若后续补 ILA bitstream 生成链路，不得把 scope 扩展到 PS 软件调试闭环。

### 自评结论
需要 PM 复核后再进入下一角色

### 当前板卡 / JTAG / Hardware Manager 发现状态
- 开发板：正点原子领航者 Zynq7020
- JTAG：已发现 Digilent target `210512180081`
- `hw_server`：通过私有端口 `34121` 成功连接
- `hw_target`：已打开
- 器件：识别到 `arm_dap` 与 `xc7z020`
- `hw_ila`：未发现，数量为 `0`

### ILA visible step 当前结论
- `ila_config_opened`
  - 未真实 GUI 通过
  - 卡在：`hw_ila`
  - 真实结果：`visibility_error -> degraded`
- `ila_capture_opened`
  - 未真实 GUI 通过
  - 卡在：`hw_ila` 与 capture 数据
  - 真实结果：`visibility_error -> degraded`

### 是否新增缺陷
- 未新增软件缺陷。
- 新增 1 条验证阻塞项：
  - [V2_ILA_GUI_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_GUI_DEFECT_LIST.md) 中的 `V2-ILA-BLOCKER-001`

### 验证命令和结果
- `python -m py_compile scripts\\v2_ila_gui_hardware_validation.py`
  - 通过
- `python scripts\\v2_ila_gui_hardware_validation.py`
  - 实机验证完成，结果文件：[v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/0e5445a3/v2_ila_gui_hardware_results.json)

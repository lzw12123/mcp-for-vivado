# Vivado GUI Session v2

## 目标
本文件定义 v2 第一轮在 Vivado GUI 会话层新增的可视承载能力，重点覆盖：

- Block Design GUI 可视步骤
- 仿真 GUI 可视步骤
- ILA GUI 可视步骤

本轮仍遵守 v1 冻结边界：

- 不修改 `VisibleStep` 与 `TaskStage` 分离原则
- 不修改 `visibility_error` / `partial_success` / `degraded` / `lost` 语义
- 不把 GUI 可视增强扩成协议重定义
- 不吞掉工具链适配层的工程、仿真、硬件调试职责

## 代码入口

- [src/fpga_mcp/orchestration/models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/models.py)
- [src/fpga_mcp/session/visible_steps.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/visible_steps.py)
- [src/fpga_mcp/session/manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/manager.py)
- [scripts/v2_gui_visibility_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_gui_visibility_validation.py)

## v2 新增或调整的 Visible Step

| VisibleStep | 状态 | target_context | 说明 |
|---|---|---|---|
| `block_design_opened` | 本轮落地 | `block_design_editor` | 在同一工程内把 GUI 聚焦到 Block Design 编辑器 |
| `simulation_result_opened` | 本轮落地 | `simulation_waveform_view` | 在同一工程内把 GUI 聚焦到 Simulation / Waveform 上下文 |
| `ila_config_opened` | 本轮新增 | `hardware_ila_config_view` | 预期聚焦到 Hardware Manager 内的 ILA 配置上下文 |
| `ila_capture_opened` | 本轮新增 | `hardware_ila_capture_view` | 预期聚焦到 Hardware Manager 内的 ILA 采样结果上下文 |

## GUI 上下文映射

### `block_design_opened`

- 同工程复用策略：
  - 先确认当前 project 是否就是目标工程
  - 工程一致时不 reopen
  - 直接 `open_bd_design`
- modern 视图优先级：
  - `IP Integrator`
  - `Block Design`
  - fallback: `Sources`
- legacy 视图优先级：
  - `IP Integrator`
  - fallback: `Sources`

### `simulation_result_opened`

- 同工程复用策略：
  - 先确认当前 project 是否就是目标工程
  - 工程一致时不 reopen
  - 优先尝试 `open_wave_config` / `open_wave_database`
  - 若没有波形文件，则回退 `launch_simulation`
- modern / legacy 视图优先级：
  - `Simulation`
  - `Waveform`
  - fallback: `Log`

### `ila_config_opened`

- 会话层前提：
  - 已能连接 `Hardware Manager`
  - 至少存在一个 `HW ILA`
- 本轮脚本路径：
  - `open_hw_manager`
  - `connect_hw_server`
  - `open_hw_target`
  - `refresh_hw_device`
  - `refresh_hw_ila` 或解析 `get_hw_ilas`
- 目标上下文：
  - `Hardware Manager`
  - `ILA`
  - `Debug Probes`
- 说明：
  - 本轮先补齐 session 层可执行承载和降级路径；是否能稳定落到某个具体配置页，仍依赖后续硬件调试链路补全。

### `ila_capture_opened`

- 会话层前提：
  - 已能连接 `Hardware Manager`
  - 至少存在一个 `HW ILA`
  - 目标 ILA 上存在可上传数据或可触发的采样结果
- 本轮脚本路径：
  - `open_hw_manager`
  - `open_hw_target`
  - `upload_hw_ila_data`
  - `display_hw_ila_data`
- 目标上下文：
  - `Hardware Manager`
  - `ILA Data`
  - `Waveform`
- 说明：
  - 本轮先补齐会话层承载；实际 capture 生命周期仍由工具链 / 实机联调链路决定。

## 同一 Session / 同一 Project 的跳转收口

v2 第一轮沿用 OPT-001 的平滑切换原则：

- session 健康
- `workspace_id` 不变
- `project_path` 不变
- 工具链绑定不变

在这条路径下：

- `block_design_opened` 不再因为可视同步额外回到 welcome / project-selection
- `simulation_result_opened` 不再为了打开仿真上下文重复 reopen 工程
- ILA 两个 step 不依赖 project reopen，而是直接进入 Hardware Manager 路径

仍然允许必要 reopen / 降级的场景：

- 当前 project 缺失
- 当前 project 与目标 project 不一致
- session `lost`
- GUI 状态不可恢复
- 硬件目标或 ILA 核不存在

## 已验证情况

### 真实 GUI 已验证

- `block_design_opened`
- `simulation_result_opened`

真实验证脚本：

- [scripts/v2_gui_visibility_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_gui_visibility_validation.py)

结果文件由脚本运行后生成在：

- `.tmp_v2_gui_validation/<run_id>/v2_gui_visibility_results.json`

### 脚本级 / 单测级已验证

- `ila_config_opened`
- `ila_capture_opened`

验证方式：

- 路由映射断言
- Tcl 导航脚本生成断言
- 不修改 `visibility_error` / `partial_success` / `degraded` / `lost` 语义

### 2026-03-20 实机 ILA 验证状态

验证环境：

- 开发板：正点原子领航者 Zynq7020
- JTAG：Digilent `210512180081`
- Vivado：2025.2

实机探测结果：

- `hw_server` 可连接
- `hw_target` 可打开
- 器件可识别：
  - `arm_dap`
  - `xc7z020`
- 当前已编程器件未暴露任何 `hw_ila`，`get_hw_ilas` 返回 0

因此当前真实状态是：

- `ila_config_opened`
  - session 脚本已在真实 GUI 中执行
  - 由于 `hw_ila=0`，返回 `visibility_error -> degraded`
  - 尚不能标记为“真实 GUI 通过”
- `ila_capture_opened`
  - session 脚本已在真实 GUI 中执行
  - 由于 `hw_ila=0`，不存在 capture 数据可上传
  - 尚不能标记为“真实 GUI 通过”

附加验证：

- `partial_success`
  - 通过 orchestration 的通用 `_finalize_with_visibility()` 路径验证保持不变
- `lost`
  - 通过杀掉 Vivado GUI session 进程验证保持不变

证据文件：

- [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/0e5445a3/v2_ila_gui_hardware_results.json)

## 2026-03-20 ILA 实机修复更新

- 对应结果：
  - [v2_ila_gui_hardware_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_ila_gui_validation/688a6f07/v2_ila_gui_hardware_results.json)
- 修复内容：
  - GUI/session 导航不再默认 refresh `lindex [get_hw_devices] 0`
  - 改为优先按 `PART=xc7z020` 显式选择 FPGA 器件
  - 在 `ila_capture_opened` 前额外 refresh 当前 FPGA device 与目标 `hw_ila`
- 最新实机状态：
  - `ila_config_opened`：真实 GUI 通过
  - `ila_capture_opened`：真实 GUI 通过
  - `lost` 语义：真实进程杀死后仍保持 `visibility_error -> degraded`
  - `partial_success` / `visibility_error` / `degraded`：语义未改
- 当前残余风险：
  - batch Hardware Manager 发现链路仍提示当前设备未关联 probes file
  - 这已不再构成 ILA visible-step 的阻塞问题，但仍建议后续由 toolchain 侧核查 `.ltx` 关联策略

## 本轮边界

- 本轮没有新增 v2 orchestration task，也没有扩展 MCP 方法。
- `block_design_opened` 与 `simulation_result_opened` 只是补齐 GUI 可视承载，不负责创建 BD 或设计仿真策略。
- `ila_config_opened` 与 `ila_capture_opened` 只是补齐 session 层导航与降级承载，不负责插入 ILA、配置 trigger 或管理 capture 生命周期。
- 实际 ILA GUI 稳定性仍依赖后续工具链适配线程补齐最小硬件闭环样例。

## 风险

- Vivado 不同版本对 Block Design / Simulation 视图名称可能略有差异，但 target context 不变。
- `simulation_result_opened` 若没有可用 testbench，可能回落到 `visibility_error -> partial_success`，这保持 v1 冻结语义。
- ILA 两个 step 在没有硬件目标或没有 ILA 核时会进入降级路径，这是本轮接受的行为。

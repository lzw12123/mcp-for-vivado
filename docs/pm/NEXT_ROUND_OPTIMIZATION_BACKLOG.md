# 下一轮优化项 Backlog

## 说明
- 本文件用于记录不阻塞当前版本验收、但会明显影响用户体验或后续可维护性的优化项。
- 这些项目默认不回写为当前版本阻塞缺陷，除非产品经理后续重新提升优先级。

## OPT-001：Vivado GUI 工程页切换抖动优化
- 类型：体验优化
- 优先级：高
- 来源：
  - 阶段 E / 阶段 G 真实 Vivado GUI 联调观察
  - 用户主观反馈
- 现象：
  - 在 GUI smoke 与主流程联调过程中，Vivado 会在“选择工程/欢迎页”和“Project Summary / Sources / 目标视图”之间频繁切换。
  - 体感上表现为：
    - `open_project` 后出现一次正常进入工程
    - 随后的 `add_sources`、`add_constraints`、`run_synthesis`、`run_implementation`、`read_timing_summary` 等步骤中，又反复回到选择工程界面，再重新进入工程页面
  - 从客户视角，这会显著影响使用感受，容易让人误以为系统不稳定或在重复开关工程。
- 当前确认原因：
  - `SESSION_SCRIPT` 模式下，多个 adapter 操作在进入目标工程前，复用了同一套保守 Tcl 前置逻辑：
    - `catch {close_project}`
    - `open_project {project_path}`
  - 这导致同一会话、同一工程、会话健康的情况下，仍然会先关闭当前工程，再重新打开工程。
  - 当前关键位置：
    - `src/fpga_mcp/toolchain/vivado_adapter.py`
    - `_safe_open_project_clause()`
- 影响范围：
  - `open_project`
  - `add_sources`
  - `add_constraints`
  - `run_synthesis`
  - `run_implementation`
  - 以及所有依赖同一 GUI 会话重复注入 Tcl 的工程内操作
- 下一轮目标：
  - 在“同一 session + 同一 project + session 健康”条件下，不再执行无条件 `close_project -> open_project`
  - 仅在以下场景才允许强制重开工程：
    - session 丢失
    - 当前 project 与目标 project 不一致
    - GUI 状态不可恢复
    - 工具链上下文变化
- 建议实施方向：
  - 将 `_safe_open_project_clause()` 从“无条件关再开”改为“仅在工程不匹配时重开”
  - `close_project` 走独立关闭路径，不通过“先打开再关闭”的方式实现
  - `add_sources` / `add_constraints` / `run_synthesis` / `run_implementation` 在复用 session 时，优先只执行工程内命令与目标视图切换
- 验收标准：
  - 在真实 Vivado GUI 中，执行以下链路时，不应再出现明显的多次回到选择工程/欢迎页：
    - `open_project -> add_sources -> add_constraints -> run_synthesis -> run_implementation -> read_timing_summary`
  - 同一 workspace 的同一主会话中，工程页切换次数显著下降
  - 不得破坏现有冻结协议：
    - 不新增恢复语义
    - 不破坏 `VisibleStep` / `TaskStage` 分离
    - 不破坏 `visibility_error` / `partial_success` / `degraded` / `lost`
- 建议责任角色：
  - 工具链适配工程师
  - Vivado GUI 会话工程师


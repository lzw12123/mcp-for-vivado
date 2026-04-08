# Vivado Toolchain Adapter v1

## 目标
本文件描述 `fpga_mcp.toolchain` 包提供的 v1 Vivado 工具链适配能力，包括：

- 工具链发现
- GUI 启动命令构造
- 工程生命周期适配
- 源文件与约束管理适配
- 综合 / 实现 / bitstream 适配
- 时序与资源报告提取
- 原生错误到标准错误分类映射

实现位置：

- [models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/models.py)
- [discovery.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/discovery.py)
- [project_parser.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/project_parser.py)
- [report_parser.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/report_parser.py)
- [error_mapping.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/error_mapping.py)
- [vivado_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/vivado_adapter.py)

## 工具链发现

默认扫描目录：

- Windows
  - `C:/Xilinx/Vivado`
  - `C:/Program Files/Xilinx/Vivado`
  - `D:/Xilinx/Vivado`
- Ubuntu
  - `/tools/Xilinx/Vivado`
  - `/opt/Xilinx/Vivado`
  - `~/Xilinx/Vivado`

环境变量辅助发现：

- `XILINX_VIVADO`
- `VIVADO_HOME`
- `PATH` 中的 `vivado.bat` 或 `vivado`

版本规则：

- 仅接受形如 `YYYY.N` 的目录版本号
- 过滤 `< 2018.3`
- 输出按版本降序，再按安装路径降序排序
- 结果字段至少包含 `toolchain_id`、`tool_name`、`version`、`install_path`、`capabilities`

机器可读 schema：

- [toolchain-candidate.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/toolchain/toolchain-candidate.schema.json)

## 命令构造

Windows 启动入口：

- `<install_path>/bin/vivado.bat`

Ubuntu 启动入口：

- `<install_path>/bin/vivado`

GUI 模式约束：

- 始终构造 `-mode gui`
- 不使用 `-mode batch` 代替 GUI 流程
- Tcl 脚本通过 `-source <script.tcl>` 注入

日志与 journal：

- 每次动作会生成同目录 `*.log` 和 `*.jou`
- 返回结构里保留 `prepared_action.command.log_path` 和 `journal_path`

避免多余控制台窗口：

- Windows 命令规格上标记 `suppress_console_window = true`
- `SubprocessVivadoRunner` 在可用时使用 `subprocess.CREATE_NO_WINDOW`

## 工程生命周期与文件管理

已实现高层 API：

- `create_project`
- `open_project`
- `close_project`
- `get_project_summary`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `list_sources`
- `list_constraints`

工程摘要来源：

- v1 直接解析 `.xpr`
- 支持提取 `part`、`board`、`top`
- 支持解析 `sources_1` 和 `constrs_1`
- 对 `$PPRDIR` 做绝对路径标准化

机器可读 schema：

- [project-summary.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/toolchain/project-summary.schema.json)
- [adapter-operation-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/toolchain/adapter-operation-result.schema.json)

## 构建与报告

已实现高层 API：

- `run_synthesis`
- `run_implementation`
- `generate_bitstream`
- `read_timing_summary`
- `read_utilization_summary`

默认输出位置约定：

- 运行日志
  - `<project>.runs/synth_1/runme.log`
  - `<project>.runs/impl_1/runme.log`
- 报告
  - `<project_dir>/reports/timing_summary.rpt`
  - `<project_dir>/reports/utilization_summary.rpt`
- bitstream
  - `<project>.runs/impl_1/<top_or_project_name>.bit`

时序摘要字段：

- `wns`
- `tns`
- `setup_violations`

资源摘要字段：

- `lut`
- `ff`
- `dsp`
- `bram_36`
- `bram_18`

`utilization_summary` parser 兼容范围：

- 旧版四列格式：`| Name | Used | Available | Util% |`
- Vivado 2025.2 真实六列表格：`| Name | Used | Fixed | Prohibited | Available | Util% |`
- `Util%` 支持解析真实报表中的 `<0.01`

机器可读 schema：

- [timing-summary.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/toolchain/timing-summary.schema.json)
- [utilization-summary.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/toolchain/utilization-summary.schema.json)

## 错误映射

标准分类对齐架构约束：

- `validation_error`
- `binding_error`
- `environment_error`
- `session_error`
- `execution_error`
- `report_error`
- `visibility_error`

当前工具链层已落地的核心映射：

- 可执行缺失 -> `environment_error` / `VIVADO_EXECUTABLE_NOT_FOUND`
- license checkout 失败 -> `environment_error` / `VIVADO_LICENSE_UNAVAILABLE`
- 版本低于基线 -> `validation_error` / `UNSUPPORTED_TOOLCHAIN_VERSION`
- 会话不可用 -> `session_error` / `VIVADO_SESSION_UNAVAILABLE`
- 报告缺失 -> `report_error` / `VIVADO_REPORT_MISSING`
- 打开工程失败 -> `execution_error` / `VIVADO_PROJECT_OPEN_FAILED`
- 其他原生失败 -> `execution_error` / `VIVADO_COMMAND_FAILED`

## 与 GUI 会话层的边界

已落地：

- `VivadoExecutionMode.LAUNCH_GUI`
- `VivadoExecutionMode.SESSION_SCRIPT`
- `PreparedVivadoAction` 统一承载 Tcl、命令规格和上下文

当前明确未在本线程内闭环的部分：

- “已有 Vivado GUI 会话内的实际 Tcl 注入执行” 依赖后续 GUI 会话层实现 `VivadoRunner`
- 本线程已把该能力收敛为稳定接口：`PreparedVivadoAction` + `VivadoRunner`
- 因此 v1 里不会静默猜测或绕过 GUI，会话内执行的唯一接入点就是后续 session runner

## 验证

测试文件：

- [test_toolchain_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_adapter.py)
- [test_orchestration.py](/D:/ai_playgraund/vivado_mcp/tests/test_orchestration.py)

当前覆盖：

- 发现与版本过滤
- GUI 命令构造
- 创建 / 打开工程
- 添加 / 移除源文件与约束
- 综合 / 实现 / bitstream
- 时序 / 资源报告解析
- 会话脚本模式契约
- 标准错误映射

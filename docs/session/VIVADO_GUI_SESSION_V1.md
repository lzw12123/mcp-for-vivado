# Vivado GUI Session v1

## 目标
本文件对应 v1 的 Vivado GUI 会话层实现，覆盖以下能力：

- Vivado GUI 会话启动
- 单 workspace 主会话绑定与复用
- 会话探活与状态管理
- `VisibleStep` 到 GUI 上下文的版本化映射
- GUI 切换失败时的 `degraded` / `lost` / `partial_success` 处理

## 代码入口

- `src/fpga_mcp/session/bootstrap.py`
- `src/fpga_mcp/session/models.py`
- `src/fpga_mcp/session/visible_steps.py`
- `src/fpga_mcp/session/manager.py`
- `src/fpga_mcp/orchestration/orchestrator.py`

## 状态机

### 会话状态

- `starting`: 刚创建，等待首轮探活确认。
- `ready`: GUI 进程与控制通道都健康，当前没有任务租约。
- `busy`: GUI 进程与控制通道都健康，当前被某个任务持有。
- `degraded`: GUI 进程仍存活，但控制通道或 GUI 上下文切换失败。
- `lost`: GUI 进程不可达或 PID 已失活，禁止继续复用。
- `closing`: 正在回收。
- `closed`: 已回收完成。

### 状态迁移规则

- `starting -> ready|busy`: 首轮探活确认 PID 存活且控制通道可 `PING`。
- `ready -> busy`: 任务获取会话租约。
- `busy -> ready`: 任务释放租约且会话健康。
- `ready|busy -> degraded`: GUI 上下文切换失败，或控制通道 `PING` 失败但 PID 仍存活。
- `ready|busy|degraded -> lost`: 探活发现进程失活。
- `ready|degraded|lost -> closing -> closed`: 关闭或替换会话。

## 启动与控制通道

### 默认启动路径

默认实现已经不是 mapping-only。当前默认路径为：

1. `SubprocessVivadoGuiLauncher` 创建 session 目录。
2. 生成 `bootstrap_session.tcl`。
3. Vivado 以 `-mode gui -source bootstrap_session.tcl -tclargs <session_dir> <project_path>` 启动。
4. bootstrap Tcl 在 Vivado GUI 进程内建立本地 `127.0.0.1` socket server。
5. `TclSocketVivadoGuiDriver` 通过 `PING` / `EVAL <base64 Tcl>` 与该 GUI 会话通信。
6. mandatory visible step 通过真实 Tcl 命令切换 GUI 上下文。

### OS 差异

Windows：

- 启动时使用 `CREATE_NO_WINDOW`，避免额外控制台窗口。

Ubuntu：

- 直接 `subprocess.Popen` 拉起 GUI，不依赖用户手动保活终端。

## 复用规则

同一 workspace 在任意时刻最多有一个主 `VivadoSession`。会话复用要求：

- `workspace_id` 一致
- `toolchain_id` 一致
- PID 探活通过
- 控制通道未丢失
- 当前租约为空，或租约属于同一任务
- 若调用方要求 `require_project_match=True`，则 `project_path` 也必须一致

不满足复用条件时，旧会话会被关闭并重建。

### 同工程平滑切换

当以下条件同时满足时，session / toolchain 会优先复用当前工程上下文，不再做额外 welcome / project-selection 往返：

- session 健康
- `workspace_id` 不变
- `project_path` 不变
- 工具链绑定不变

在这条路径下：

- `open_project` 会先检查当前 GUI 已打开的工程，只有工程不一致时才重开。
- `sources_updated` / `constraints_updated` 优先直接导航到文件或 Sources / Constraints 上下文。
- `synthesis_completed` / `implementation_completed` / `timing_report_opened` 优先在当前工程内切视图，不制造额外 reopen。
- 显式 `close_project` 仍会关闭工程，并清理 session 中缓存的工程可视上下文。

## 探活

### 探活策略

- 若 launcher 保留了进程句柄，优先用 `poll()` 判断。
- 然后对默认 GUI 控制 socket 做 `PING`。
- 若没有句柄，则回退到 PID 探活：
  - Windows: `OpenProcess + GetExitCodeProcess`
  - Ubuntu: `os.kill(pid, 0)`

### 探活结果语义

- PID 和控制通道都健康：`ready` 或 `busy`
- PID 存活但控制通道不健康：`degraded`
- PID 不存在：`lost`

## Visible Step 映射

映射实现位于 `src/fpga_mcp/session/visible_steps.py`，按版本分为两套 profile：

- `legacy_2018_3`
- `modern_2020_2_plus`

### v1 已完成 step

| VisibleStep | 目标 context | 2018.3 首选视图 | 2020.2+ 首选视图 |
|---|---|---|---|
| `project_opened` | `project_sources_view` | `Project Summary`, `Sources` | `Project Manager`, `Sources` |
| `sources_updated` | `sources_view` | `Sources` | `Sources`, `Text Editor` |
| `constraints_updated` | `constraints_view` | `Sources`, `Constraints` | `Sources`, `Constraints` |
| `synthesis_completed` | `synth_design_or_report` | `Schematic`, `Utilization`, `Timing Summary` | `Synthesized Design`, `Timing Summary`, `Utilization` |
| `implementation_completed` | `impl_design_device_or_timing` | `Device`, `Timing`, `Implemented Design` | `Implemented Design`, `Device`, `Timing` |
| `timing_report_opened` | `timing_summary_view` | `Timing Summary`, `Report Timing` | `Timing Summary`, `Report Timing Summary` |

### 真实 GUI 导航实现

- `project_opened`
  通过 `open_project` 打开目标工程；若当前 session 已经停留在同一工程，则只刷新 Sources 相关上下文。
- `sources_updated`
  在同一工程内优先复用当前 GUI 上下文，通过 `open_files` / `open_file` 尝试在 Vivado 编辑器中打开目标 RTL 文件。
- `constraints_updated`
  在同一工程内优先复用当前 GUI 上下文，通过 `open_files` / `open_file` 尝试打开目标 XDC 文件。
- `synthesis_completed`
  在同一工程内通过 `open_run synth_1` 和 `open_synth_design` 切到综合后设计。
- `implementation_completed`
  在同一工程内通过 `open_run impl_1` 和 `open_impl_design` 切到实现后设计。
- `timing_report_opened`
  在同一工程内先尝试 `open_impl_design`，再执行 `report_timing_summary -name FPGA_MCP_TIMING_SUMMARY` 打开时序报告上下文。

### v1 预留 step

| VisibleStep | target_context | 状态 |
|---|---|---|
| `block_design_opened` | `block_design_editor` | 已有命名与映射，`implemented=False` |
| `simulation_result_opened` | `simulation_waveform_view` | 已有命名与映射，`implemented=False` |

## 降级处理

### GUI 切换失败但主任务成功

处理方式：

- 会话层返回 `visibility_error`
- `TaskResult.state = partial_success`
- `VisibleStepStatus.degraded = true`
- 主任务成功结论不被 GUI 失败覆盖

### `degraded` 与 `lost`

- `degraded`
  GUI 切换失败，但 PID 仍活着。允许后端任务继续跑，后续复用会附带风险。
- `lost`
  PID 已失活。禁止继续复用，必须重建。

## 当前边界

以下项在 v1 中仍然保留为已知边界：

- `project_opened` 在不同 Vivado 版本下可能停留在 Project Summary、Project Manager 或来源文件页签，但都属于“工程已打开 + Sources 上下文已可见”的允许范围。
- `sources_updated` / `constraints_updated` 依赖 `open_files` / `open_file` 候选命令，不同版本走到的具体编辑器落点可能不同。
- 若当前 session 已丢失、当前工程与目标工程不一致，或 GUI 内部状态不可恢复，toolchain / session 仍会执行必要 reopen；OPT-001 只优化“同 session + 同 project + session 健康”路径。
- 当前 transport 只管理“由 MCP 启动并持有”的 Vivado GUI 会话，不附着用户手工打开的任意外部 Vivado 进程。

这不影响 v1 当前已实现的契约：

- 主会话绑定/复用
- 探活和状态机
- mandatory visible step 的真实 GUI 导航
- `visibility_error` / `partial_success` / `degraded` / `lost` 语义

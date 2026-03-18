### 角色
Vivado GUI 会话工程师线程

### 本次任务
补齐 v1 mandatory visible step 的真实 GUI 导航能力，保持现有 `visibility_error` / `partial_success` / `degraded` / `lost` 语义不变，并重新提交完成汇报。

### 完成情况
- 已完成：
  - 默认路径改为 `SubprocessVivadoGuiLauncher + TclSocketVivadoGuiDriver`，不再停留在 mapping-only。
  - 新增 `src/fpga_mcp/session/bootstrap.py`，通过 bootstrap Tcl 在 Vivado GUI 进程内建立本地 socket 控制通道。
  - 会话探活增加控制通道 `PING`，不仅看 PID，也看 GUI 控制通道是否健康。
  - mandatory visible step 真实 GUI 导航已覆盖：
    - `project_opened`
    - `sources_updated`
    - `constraints_updated`
    - `synthesis_completed`
    - `implementation_completed`
    - `timing_report_opened`
  - `orchestrator` 已把源文件/约束文件路径传入 session 层，供真实导航打开对应文件。
  - 保持 `visibility_error` / `partial_success` / `degraded` / `lost` 语义不变。
  - 补充了 transport 相关测试，当前单元测试共 18 项，全部通过。
- 未完成：
  - `block_design_opened`、`simulation_result_opened` 仍为预留映射，未做完整 GUI 交互。
  - 当前 transport 只管理“由 MCP 启动并持有”的 Vivado GUI 会话，不附着外部手工打开的 Vivado 进程。

### 交付物
- 文档：
  - `docs/session/VIVADO_GUI_SESSION_V1.md`
  - `docs/pm/VIVADO_GUI_SESSION_COMPLETION_REPORT_V1.md`
- 文件：
  - `src/fpga_mcp/session/bootstrap.py`
  - `src/fpga_mcp/session/models.py`
  - `src/fpga_mcp/session/manager.py`
  - `src/fpga_mcp/session/visible_steps.py`
  - `src/fpga_mcp/session/__init__.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `tests/test_orchestration.py`
  - `tests/test_vivado_session_manager.py`
- Schema / 接口 / 图：
  - `schemas/session/vivado-session.schema.json`
  - `schemas/session/visible-step-route.schema.json`

### 与上游要求的对应关系
- 对应的 PM 文档：
  - `docs/pm/README.md`
- 对应的交接文档：
  - `docs/pm/VIVADO_GUI_SESSION_HANDOFF_V1.md`
  - `docs/architecture/FPGA_MCP_V1_ARCHITECTURE.md`
  - `docs/orchestration/V1_ORCHESTRATION_SPEC.md`
- 已覆盖的要求：
  - Vivado GUI 会话启动
  - 会话绑定与复用
  - 会话探活与状态管理
  - mandatory visible step 的真实 GUI 导航
  - GUI 失败时产生 `visibility_error`
  - GUI 失败不覆盖主任务成功结论
  - 单 workspace 单主会话
  - `VisibleStep` 与 `TaskStage` 分离
- 尚未覆盖的要求：
  - `open_block_design`、`run_simulation` 完整交互
  - 外部已存在 Vivado GUI 进程的附着复用

### 关键决策
- 决策 1：
  - 不再把默认 driver 维持为 mapping-only，而是在 Vivado GUI 启动时直接注入 bootstrap Tcl，建立 MCP 可控的 GUI 内部命令通道。
- 决策 2：
  - mandatory visible step 的真实导航尽量压在 Vivado 原生命令上实现：
    - `open_project`
    - `open_files` / `open_file`
    - `open_run`
    - `open_synth_design`
    - `open_impl_design`
    - `report_timing_summary -name ...`

### 风险与遗留问题
- 风险：
  - `project_opened` 在不同 Vivado 版本下的最终停留位置可能是 Project Summary、Project Manager 或来源文件页签，但都属于“工程已打开 + Sources 上下文已可见”的允许范围。
  - `sources_updated` / `constraints_updated` 依赖 `open_files` / `open_file` 候选命令，不同版本可能走不同 fallback。
  - `degraded` 会话仍允许继续复用，这符合产品冻结语义，但后续任务会继续带着可视化风险。
- 遗留问题：
  - `close_project` 尚未接入 session 层的项目级上下文清理。
  - `block_design_opened`、`simulation_result_opened` 仍未进入完整实现。
- 需要 PM 或其他角色确认的事项：
  - 下一阶段是否要求继续扩展到“附着外部已存在 Vivado GUI 进程”，还是维持当前“只管理由 MCP 启动的 GUI 会话”边界。

### 对下游的直接输入
- 可直接启动的角色：
  - 工具链适配工程师线程
  - 流程与编排工程师线程
- 建议下游先读取的文件：
  - `docs/session/VIVADO_GUI_SESSION_V1.md`
  - `src/fpga_mcp/session/bootstrap.py`
  - `src/fpga_mcp/session/manager.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
- 下游实现时必须遵守的约束：
  - 不得破坏单 workspace 单主会话约束。
  - 不得把 GUI 切换失败直接上升为主任务失败。
  - 必须保持 `VisibleStep` 与 `TaskStage` 分离。
  - `block_design_opened`、`simulation_result_opened` 在 v1 仍只能按预留能力处理。

### 自评结论
可直接进入下一角色

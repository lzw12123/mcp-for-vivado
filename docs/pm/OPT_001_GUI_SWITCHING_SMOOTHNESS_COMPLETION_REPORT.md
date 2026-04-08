### 角色
Vivado GUI 会话工程师线程

### 本次任务
处理优化项 `OPT-001`，在不修改冻结协议语义的前提下，减少同一 session / 同一 project 下 Vivado GUI 在工程选择页与 Project Summary 之间的不必要来回切换，优化 mandatory visible step 的可视体验。

### 完成情况
- 已完成：
  - 联动 toolchain / session 两侧收口同工程复用逻辑，消除 `SESSION_SCRIPT` 路径下对 `add_sources`、`add_constraints`、`run_synthesis`、`run_implementation` 等操作的无条件 `close_project -> open_project`。
  - 在 GUI visible-step 导航层引入“先确认当前 project，再决定是否 reopen”的轻量 helper，优先复用当前 GUI 上下文并只做页面导航。
  - 对 `project_opened`、`sources_updated`、`constraints_updated`、`synthesis_completed`、`implementation_completed`、`timing_report_opened` 六个 visible step 完成真实 GUI 验证。
  - `close_project` 成功后补充清理 session 快照中的 `project_path`、`last_visible_step`、`last_target_context`，避免后续误用旧上下文。
  - 补充定向单测、全量回归和真实 GUI 优化验证脚本。
- 未完成：
  - 无新增功能范围外事项。

### 交付物
- 文档：
  - [docs/session/VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
  - [docs/pm/V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [docs/pm/V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [docs/pm/OPT_001_GUI_SWITCHING_SMOOTHNESS_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/OPT_001_GUI_SWITCHING_SMOOTHNESS_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/toolchain/vivado_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/vivado_adapter.py)
  - [src/fpga_mcp/session/manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/manager.py)
  - [src/fpga_mcp/orchestration/orchestrator.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/orchestrator.py)
  - [scripts/opt_001_gui_switching_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/opt_001_gui_switching_validation.py)
  - [tests/test_toolchain_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_adapter.py)
  - [tests/test_vivado_session_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_vivado_session_manager.py)
  - [tests/test_mcp_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_mcp_server.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/NEXT_ROUND_OPTIMIZATION_BACKLOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/NEXT_ROUND_OPTIMIZATION_BACKLOG.md)
  - [docs/pm/README.md](/D:/ai_playgraund/vivado_mcp/docs/pm/README.md)
- 对应的交接文档：
  - [docs/pm/OPT_001_GUI_SWITCHING_SMOOTHNESS_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/OPT_001_GUI_SWITCHING_SMOOTHNESS_HANDOFF.md)
  - [docs/session/VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
- 已覆盖的要求：
  - 同一 session / 同一 project / session 健康时，优先复用当前 GUI 上下文，优先做页面导航。
  - `project_opened`、`sources_updated`、`constraints_updated`、`synthesis_completed`、`implementation_completed`、`timing_report_opened` 的 GUI 体验优化与真实 GUI 验证。
  - `close_project` 后 session 快照清理。
  - 保持 `VisibleStep`、`visibility_error`、`partial_success`、`degraded`、`lost` 语义不变。
- 尚未覆盖的要求：
  - 无。

### 关键决策
- 决策 1：
  - 优化仅落在现有 toolchain / session 内部实现，不改 MCP 协议、不改 visible-step 枚举、不扩展会话状态机。
- 决策 2：
  - 对同工程链路使用“检查当前 project 是否已匹配，再决定是否 reopen”的策略；只有 project 缺失、project 不匹配、session 已丢失或 GUI 状态不可恢复时才保留 reopen。

### 风险与遗留问题
- 风险：
  - 当前已消除主流程中的无条件 reopen，但切换到具体设计视图时仍存在必要 GUI 导航动作，因此不保证完全零切换动画，只保证不再人为制造 welcome / project-selection 抖动。
  - `project_opened` 在不同 Vivado 版本下最终停留页可能仍是 Project Summary 或工程主视图附近，这是既有版本差异，不属于本轮回归。
- 遗留问题：
  - 重跑 `python scripts/stage_g_gui_smoke.py` 时首轮出现过一次未复现的 `run_implementation` 瞬时失败；立即原命令重跑通过，当前仅记为观察项。
- 需要 PM 或其他角色确认的事项：
  - 是否将上述瞬时失败继续作为后续稳定性观察项保留，还是交由工具链线程专项跟踪。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 验收线程
  - 工具链适配工程师线程
- 建议下游先读取的文件：
  - [docs/pm/V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [docs/session/VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
  - [scripts/opt_001_gui_switching_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/opt_001_gui_switching_validation.py)
- 下游实现时必须遵守的约束：
  - 不得恢复同工程链路上的无条件 `close_project -> open_project`。
  - 不得修改 `VisibleStep`、`visibility_error`、`partial_success`、`degraded`、`lost` 冻结语义。
  - 不得把本轮体验优化扩成新的协议或跨角色 scope。

### 自评结论
需要 PM 复核后再进入下一角色

### 验证命令与结果
- `python -m unittest tests.test_toolchain_adapter tests.test_vivado_session_manager tests.test_mcp_server -v`
  - 31 项通过
- `python -m unittest discover -s tests -v`
  - 47 项通过
- `python -m py_compile scripts/opt_001_gui_switching_validation.py`
  - 通过
- `python scripts/opt_001_gui_switching_validation.py`
  - 真实 GUI 通过，结果文件：[opt_001_gui_switching_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/85690bb7/opt_001_gui_switching_results.json)
- `python scripts/stage_g_gui_smoke.py`
  - 首轮出现一次未复现的 `run_implementation` 瞬时失败；原命令立即重跑通过，最终结果文件：[stage_g_gui_smoke_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3b8ac048/stage_g_gui_smoke_results.json)

### 本轮结论
- 已改善的 visible step：
  - `project_opened`
  - `sources_updated`
  - `constraints_updated`
  - `synthesis_completed`
  - `implementation_completed`
  - `timing_report_opened`
- 当前是否仍会出现工程选择页与 Project Summary 之间的重复切换：
  - 同一 session / 同一 project / session 健康时，原先由无条件 reopen 造成的重复切换已明显减少。
  - 仍可能在 project 缺失、project 不匹配、session 丢失、GUI 状态不可恢复、显式 `close_project` 后出现必要 reopen。

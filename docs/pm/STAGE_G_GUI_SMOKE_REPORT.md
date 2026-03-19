### 角色
Vivado GUI 会话工程师线程

### 本次任务
执行 FPGA MCP v1 联调阶段 G：发布前 smoke 中的 GUI 可视与会话部分。

### 完成情况
- 已完成：
  - 真实 GUI smoke 抽查 `project_opened`、`implementation_completed`、`timing_report_opened`
  - 验证 GUI 启动、单 workspace 主会话复用、一次 `visibility_error -> partial_success`、一次 `lost`
  - 验证 `close_project` 后 session 快照清理
  - 回填 [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md) 与 [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - 新增轻量 smoke 脚本 [stage_g_gui_smoke.py](/D:/ai_playgraund/vivado_mcp/scripts/stage_g_gui_smoke.py)
- 未完成：
  - 无

### 交付物
- 文档：
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [STAGE_G_GUI_SMOKE_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/STAGE_G_GUI_SMOKE_REPORT.md)
- 文件：
  - [stage_g_gui_smoke.py](/D:/ai_playgraund/vivado_mcp/scripts/stage_g_gui_smoke.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
- 对应的交接文档：
  - [VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
- 已覆盖的要求：
  - smoke 抽查 `project_opened`
  - smoke 抽查 `implementation_completed`
  - smoke 抽查 `timing_report_opened`
  - 抽查 GUI 启动
  - 抽查会话复用
  - 抽查一次 `visibility_error -> partial_success`
  - 抽查一次 `lost`
  - 抽查 `close_project` 后 session 快照清理
  - 回填联调记录
  - 如实登记缺陷状态
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - 阶段 G 不重跑阶段 E 全量用例，改为基于真实 GUI harness 的轻量 smoke 脚本做发布前抽查，缩短执行时间并保留真实 GUI 证据。
- 决策 2：
  - 对 `visibility_error -> partial_success` 和 `lost` 使用受控故障注入，确保继续沿用 v1 冻结的 `degraded` / `lost` 语义，不把 GUI 可视失败扩大为主任务失败。

### 风险与遗留问题
- 风险：
  - 本轮 smoke 依赖本机 Vivado 2025.2 安装与可启动 GUI 环境；换机或换版本后仍需至少复跑一次真实 smoke。
  - `lost` 用例通过终止 GUI 进程触发，若运行环境有额外守护进程或权限差异，可能影响复现方式但不影响语义。
- 遗留问题：
  - 当前仍有非阻塞缺陷 [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md) 中的 `V1-DEFECT-006` 未关闭，问题属于真实 utilization 报表解析，与本轮 GUI smoke 无直接耦合。
- 需要 PM 或其他角色确认的事项：
  - 是否接受将 `V1-DEFECT-006` 作为发布前非阻塞遗留项继续流转给工具链适配工程师处理。

### 对下游的直接输入
- 可直接启动的角色：
  - PM 验收线程
  - 工具链适配工程师线程
- 建议下游先读取的文件：
  - [stage_g_gui_smoke_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/40bc65fe/stage_g_gui_smoke_results.json)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
- 下游实现时必须遵守的约束：
  - 不得破坏 `visibility_error` / `partial_success` / `degraded` / `lost` 语义
  - 不得把 GUI 可视失败直接覆盖主任务成功结论
  - 不得破坏单 workspace 单主会话约束

### 自评结论
需要 PM 复核后再进入下一角色

### 角色
Vivado GUI 会话工程师线程

### 本次任务
执行 v2 第一轮 GUI 会话工作，为 Block Design、仿真、ILA 三类新能力补齐 GUI 可视承载，定义新增 visible step 与 GUI 上下文映射，并在不修改 v1 冻结语义的前提下完成最小验证。

### 完成情况
- 已完成：
  - 在 session / orchestration 可视层新增 `ila_config_opened`、`ila_capture_opened` 两个 visible step。
  - 将 `block_design_opened`、`simulation_result_opened` 从 v1 预留态升级为 v2 可执行 GUI 导航路径。
  - 为 `block_design_opened`、`simulation_result_opened`、`ila_config_opened`、`ila_capture_opened` 增加 GUI target context、视图优先级、Tcl hints 和导航脚本。
  - 保持同一 session / 同一 project 下的平滑切换策略，避免为 BD / Simulation 可视同步额外 reopen 工程。
  - 补充 schema、单测和 v2 最小真实 GUI 验证脚本。
  - 产出 v2 GUI session 设计文档。
- 未完成：
  - `ila_config_opened`、`ila_capture_opened` 还没有真实硬件目标上的 GUI 实机验证，当前停留在脚本级 / 单测级承载。

### 交付物
- 文档：
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [docs/pm/V2_GUI_SESSION_ROUND1_COMPLETION_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_GUI_SESSION_ROUND1_COMPLETION_REPORT.md)
- 文件：
  - [src/fpga_mcp/orchestration/models.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/models.py)
  - [src/fpga_mcp/session/visible_steps.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/visible_steps.py)
  - [src/fpga_mcp/session/manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/manager.py)
  - [scripts/v2_gui_visibility_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_gui_visibility_validation.py)
  - [tests/test_vivado_session_manager.py](/D:/ai_playgraund/vivado_mcp/tests/test_vivado_session_manager.py)
- Schema / 接口 / 图：
  - [schemas/session/visible-step-route.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/session/visible-step-route.schema.json)
  - [schemas/session/vivado-session.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/session/vivado-session.schema.json)
  - [schemas/orchestration/task-result.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/task-result.schema.json)
  - [schemas/orchestration/visible-step-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/visible-step-event.schema.json)
  - [schemas/orchestration/progress-event.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/progress-event.schema.json)
  - [schemas/orchestration/task.schema.json](/D:/ai_playgraund/vivado_mcp/schemas/orchestration/task.schema.json)

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [docs/pm/V2_PLANNING_OUTLINE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PLANNING_OUTLINE.md)
  - [docs/pm/V2_THREAD_LAUNCH_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_THREAD_LAUNCH_PLAN.md)
- 对应的交接文档：
  - [docs/pm/V2_BLOCK_DESIGN_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_BLOCK_DESIGN_HANDOFF.md)
  - [docs/pm/V2_SIMULATION_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_SIMULATION_HANDOFF.md)
  - [docs/pm/V2_ILA_DEBUG_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_ILA_DEBUG_HANDOFF.md)
  - [docs/session/VIVADO_GUI_SESSION_V1.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V1.md)
- 已覆盖的要求：
  - 明确 v2 新增 visible step 与 GUI 上下文映射。
  - 明确同一 session / 同一 project 下 BD / Simulation 场景不应额外 reopen。
  - 保持 `VisibleStep` 与 `TaskStage` 分离。
  - 保持 `visibility_error` / `partial_success` / `degraded` / `lost` 语义不变。
  - 给出真实 GUI 证据：`block_design_opened`、`simulation_result_opened`。
- 尚未覆盖的要求：
  - ILA 两个 visible step 的真实硬件 GUI 验证仍未完成。

### 关键决策
- 决策 1：
  - v2 第一轮只扩 visible-step 承载与导航脚本，不新增 v2 task，不扩 MCP 方法，不重定义协议。
- 决策 2：
  - `block_design_opened` / `simulation_result_opened` 直接落到可执行导航；`ila_config_opened` / `ila_capture_opened` 也进入可执行脚本路径，但把“需要真实硬件 target”和“尚未实机验证”明确写入文档与风险项。

### 风险与遗留问题
- 风险：
  - `simulation_result_opened` 依赖工程内已有可运行 testbench；若工程缺少仿真入口，会回落到既有 `visibility_error -> partial_success` 语义。
  - ILA 两个 visible step 依赖 Hardware Manager、hw_server、hw_target 和至少一个 ILA 核；当前只验证了脚本承载，没有实机证明 GUI 落点稳定。
  - 不同 Vivado 版本下 Block Design / Simulation 视图名称可能略有差异，但 target context 保持不变。
- 遗留问题：
  - 缺少“带真实 ILA 核与 capture 数据”的最小验证工程或板卡样例，导致 `ila_config_opened` / `ila_capture_opened` 无法在本轮完成真实 GUI 验证。
- 需要 PM 或其他角色确认的事项：
  - 下一轮是否优先拉起工具链 / QA / 实机样例线程，补 ILA 两个 step 的真实硬件 GUI 验证。

### 对下游的直接输入
- 可直接启动的角色：
  - 工具链适配工程师线程
  - QA / 联调线程
  - PM 验收线程
- 建议下游先读取的文件：
  - [docs/session/VIVADO_GUI_SESSION_V2.md](/D:/ai_playgraund/vivado_mcp/docs/session/VIVADO_GUI_SESSION_V2.md)
  - [scripts/v2_gui_visibility_validation.py](/D:/ai_playgraund/vivado_mcp/scripts/v2_gui_visibility_validation.py)
  - [src/fpga_mcp/session/manager.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/manager.py)
  - [src/fpga_mcp/session/visible_steps.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/visible_steps.py)
- 下游实现时必须遵守的约束：
  - 不得修改 v1 已冻结的 `visibility_error` / `partial_success` / `degraded` / `lost` 语义。
  - 不得把 GUI 可视增强扩展成新的协议层定义。
  - 不得为了新 step 引入同工程下的无条件 reopen。
  - ILA 实机链路补齐时，不得把硬件前提缺失误报为主任务失败。

### 自评结论
需要 PM 复核后再进入下一角色

### 本轮新增或调整的 visible step
- 新增：
  - `ila_config_opened`
  - `ila_capture_opened`
- 调整：
  - `block_design_opened`：从 v1 预留映射升级为 v2 可执行导航
  - `simulation_result_opened`：从 v1 预留映射升级为 v2 可执行导航

### 已验证的 GUI 场景
- 真实 GUI 已验证：
  - `project_opened`
  - `block_design_opened`
  - `simulation_result_opened`
  - `open_project -> block_design_opened -> simulation_result_opened` 全程复用同一 session：`vs_3ddb1819`
  - 证据文件：[v2_gui_visibility_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_gui_validation/6552a8a8/v2_gui_visibility_results.json)
- 单测 / 脚本级已验证：
  - `ila_config_opened`
  - `ila_capture_opened`

### 仍是草案或预留的部分
- `ila_config_opened`：
  - 路由、target context、导航脚本已落地
  - 真实硬件 GUI 验证仍预留
- `ila_capture_opened`：
  - 路由、target context、导航脚本已落地
  - 真实硬件 GUI 验证仍预留
- 本轮没有新增其他 extra visible step 草案。

### 验证命令和结果
- `python -m unittest tests.test_vivado_session_manager -v`
  - 12 项通过
- `python -m unittest discover -s tests -v`
  - 50 项通过
- `python -m py_compile scripts\\v2_gui_visibility_validation.py`
  - 通过
- `python scripts\\v2_gui_visibility_validation.py`
  - 真实 GUI 通过，结果文件：[v2_gui_visibility_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_v2_gui_validation/6552a8a8/v2_gui_visibility_results.json)

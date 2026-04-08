# FPGA MCP v1 缺陷清单

## 使用说明
- 每个缺陷单独登记一条。
- 修复后不删除，改为 `closed` 并补充修复说明与验证记录。
- 严重级别统一使用 `P0` / `P1` / `P2`。

## 字段定义
| 字段 | 说明 |
|---|---|
| 缺陷编号 | 建议格式：`V1-DEFECT-001` |
| 标题 | 简短描述 |
| 严重级别 | `P0` / `P1` / `P2` |
| 阶段 | 发现于哪个联调阶段 |
| 发现人 | 哪个角色或线程发现 |
| 环境 | OS / Vivado 版本 / 其他上下文 |
| 复现步骤 | 最小复现路径 |
| 实际结果 | 当前表现 |
| 预期结果 | 正确行为 |
| 影响范围 | 阻塞哪些联调项或验收项 |
| 当前状态 | `open` / `in_progress` / `resolved` / `closed` |
| 责任角色 | 谁来修复 |
| 修复说明 | 修了什么 |
| 验证记录 | 谁验证、何时验证、是否通过 |

## 2026-03-19 阶段 C 结果
- 本轮未发现新增缺陷。

## 2026-03-19 阶段 F 结果
- 本轮未发现新增缺陷。
- 当前缺陷清单中未发现编排层未关闭项。

## 2026-03-19 阶段 G 结果
- MCP 接口与返回壳 smoke 抽查已通过。
- 工具执行、报告解析与错误映射 smoke 新发现 `V1-DEFECT-006`（`P2`，非阻塞）。
- `V1-DEFECT-006` 已在后续 parser 回修中关闭。
- GUI 可视与会话 smoke 抽查已通过。
- 本轮未发现 GUI/session 新增缺陷。

## 缺陷列表

### V1-DEFECT-001
- 缺陷编号：`V1-DEFECT-001`
- 标题：`read_utilization_summary` 未暴露到 orchestration / MCP 主流程
- 严重级别：`P1`
- 阶段：阶段 D 主流程联调
- 发现人：工具链适配工程师线程
- 环境：Windows / Python 3 / `FpgaMcpServer` + `Orchestrator` + `InMemoryVivadoSessionManager`
- 复现步骤：
  - 调用 `FpgaMcpServer.list_methods()`
  - 尝试执行 `invoke("read_utilization_summary", {"workspace_id": "..."})`
  - 或按阶段 D 主流程执行到 `read_timing_summary` 后继续读取 `utilization_summary`
- 实际结果：
  - 修复前 adapter 已支持 `read_utilization_summary`，但 orchestration / MCP 未注册该方法，导致主流程无法通过 MCP 验证 `utilization_summary`
- 预期结果：
  - `read_utilization_summary` 应作为 v1 async MCP 方法暴露，并返回结构化 `utilization_summary`
- 影响范围：
  - 阻塞阶段 D 对 `utilization_summary`、`report_paths`、错误映射链路的完整验收
- 当前状态：`closed`
- 责任角色：工具链适配工程师
- 修复说明：
  - 新增 `Orchestrator.read_utilization_summary()` 与 `_run_read_utilization_summary()`
  - 在 `FpgaMcpServer` 注册并暴露 `read_utilization_summary`
  - 更新 [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md)
  - 增加 orchestration / MCP 单测覆盖
- 验证记录：
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest tests.test_orchestration tests.test_mcp_server -v` 通过
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v` 通过
  - 2026-03-19：阶段 D MCP 主流程脚本通过，`read_utilization_summary` 返回结构化报告，负向用例仍正确映射 `VIVADO_LICENSE_UNAVAILABLE`

### V1-DEFECT-002
- 缺陷编号：`V1-DEFECT-002`
- 标题：真实 GUI `project_opened` 路径被 bootstrap 与 visible-step Tcl 重复 `open_project` 破坏
- 严重级别：`P1`
- 阶段：阶段 E GUI 可视联调
- 发现人：Vivado GUI 会话工程师线程
- 环境：Windows / Vivado 2025.2 / `SubprocessVivadoGuiLauncher` + `TclSocketVivadoGuiDriver`
- 复现步骤：
  - 通过 `FpgaMcpServer.invoke("open_project", ...)` 启动真实 Vivado GUI 会话
  - 等待 `project_opened` visible step 同步
- 实际结果：
  - bootstrap 先隐式打开工程
  - `project_opened` 导航脚本再次执行 `open_project`
  - 顶层 Tcl 还使用 `return "project_opened"`，被真实 Vivado 视为异常返回
  - 最终 `open_project` 任务降级为 `partial_success`
- 预期结果：
  - `open_project` 任务成功，`project_opened` 正确切换到项目上下文，`visible_step_status.status=succeeded`
- 影响范围：
  - 阻塞阶段 E 对 `project_opened` 与 GUI 启动后首个 visible step 的验收
- 当前状态：`closed`
- 责任角色：Vivado GUI 会话工程师
- 修复说明：
  - 去掉 bootstrap 中的隐式 `open_project`
  - 去掉 `project_opened` 导航中的重复 `open_project`
  - 所有导航脚本改为普通结果输出，不再在顶层使用 Tcl `return`
  - 新增回归测试：`tests/test_vivado_bootstrap.py`、`tests/test_vivado_session_manager.py`
- 验证记录：
  - 2026-03-19：`python -m unittest tests.test_vivado_bootstrap tests.test_vivado_session_manager -v` 通过
  - 2026-03-19：`python scripts/phase_e_gui_validation.py` 最终实跑中 `project_opened` 成功

### V1-DEFECT-003
- 缺陷编号：`V1-DEFECT-003`
- 标题：`SESSION_SCRIPT` 模式下的 project/update/build Tcl 与真实 Vivado 2025.2 不兼容
- 严重级别：`P1`
- 阶段：阶段 E GUI 可视联调
- 发现人：Vivado GUI 会话工程师线程
- 环境：Windows / Vivado 2025.2 / 可复用 GUI session
- 复现步骤：
  - 执行 `open_project`
  - 再执行 `add_sources` / `add_constraints` / `run_synthesis` / `run_implementation`
- 实际结果：
  - 可复用 session 下无条件 `open_project` 会报 “project is already open”
  - `save_project` / `save_project_as same-name` 在真实会话里不适配
  - build 后直接 `report_timing_summary` 时设计未打开
  - 报告目录未创建
  - `run_implementation` 默认跑到 bitstream 相关阶段，不符合 v1 的 implemented design 范围
  - implemented design 导航默认 10 秒超时过短
- 预期结果：
  - 真实 GUI 可复用 session 下，`sources_updated` / `constraints_updated` / `synthesis_completed` / `implementation_completed` / `timing_report_opened` 全部成功
- 影响范围：
  - 阻塞阶段 E 对 5 个 mandatory visible step 的真实 GUI 验收
- 当前状态：`closed`
- 责任角色：Vivado GUI 会话工程师 / 工具链适配工程师
- 修复说明：
  - adapter 会话脚本统一改成 `catch {close_project}` + `open_project`
  - 更新类脚本用 `close_project` 触发持久化，不再依赖 `save_project`
  - build 后显式 `open_synth_design` / `open_impl_design`
  - build 脚本显式创建 reports 目录
  - `run_implementation` 收敛到 `route_design`
  - 默认 GUI driver timeout 从 10 秒提升到 60 秒
  - 补充 adapter/session 回归测试
- 验证记录：
  - 2026-03-19：`python -m unittest tests.test_toolchain_adapter tests.test_vivado_session_manager -v` 通过
  - 2026-03-19：`python scripts/phase_e_gui_validation.py` 最终实跑中 `sources_updated`、`constraints_updated`、`synthesis_completed`、`implementation_completed`、`timing_report_opened` 全部成功

### V1-DEFECT-004
- 缺陷编号：`V1-DEFECT-004`
- 标题：`release_session()` 会把刚产生的 `degraded` 状态覆盖回 `ready`
- 严重级别：`P1`
- 阶段：阶段 E GUI 可视联调
- 发现人：Vivado GUI 会话工程师线程
- 环境：Windows / Python 3 / `InMemoryVivadoSessionManager`
- 复现步骤：
  - 构造一次 `visibility_error`
  - 让任务结束并触发 `release_session()`
  - 读取 session 快照
- 实际结果：
  - 任务结果为 `partial_success`
  - 但 `release_session()` 会重新 probe，随后把 session 状态覆盖回 `ready`
- 预期结果：
  - 失败后的 session 应保持 `degraded`，直到后续显式恢复或被重新接管
- 影响范围：
  - 破坏 v1 冻结的 `degraded` / `partial_success` 语义
- 当前状态：`closed`
- 责任角色：Vivado GUI 会话工程师
- 修复说明：
  - `release_session()` 在 `health=degraded` 时不再立刻自愈，直接保持 `state=degraded`
  - 增加 `test_release_preserves_degraded_state_after_visibility_failure`
- 验证记录：
  - 2026-03-19：`python -m unittest tests.test_vivado_session_manager -v` 通过
  - 2026-03-19：`python scripts/phase_e_gui_validation.py` 中 `degraded_partial_success.snapshot.state == "degraded"`

### V1-DEFECT-005
- 缺陷编号：`V1-DEFECT-005`
- 标题：Vivado 2025.2 真实 `timing_summary.rpt` 已含数值，但 parser 返回 `null`
- 严重级别：`P2`
- 阶段：阶段 E GUI 可视联调
- 发现人：Vivado GUI 会话工程师线程
- 环境：Windows / Vivado 2025.2 / 真实 `report_timing_summary`
- 复现步骤：
  - 执行 `run_synthesis` 或 `run_implementation`
  - 打开生成的 `reports/timing_summary.rpt`
  - 再执行 `read_timing_summary`
- 实际结果：
  - 实际报表中可见 `WNS/TNS` 数值
  - 修复前 `read_timing_summary` 返回的 `wns` / `tns` / `setup_violations` 为 `null`
- 预期结果：
  - parser 应正确提取 Vivado 2025.2 报表中的 `WNS/TNS` 和 failing endpoints
- 影响范围：
  - 不阻塞阶段 E 的 GUI 可视验收
  - 影响后续对真实 timing metrics 的自动化消费
- 当前状态：`closed`
- 责任角色：工具链适配工程师
- 修复说明：
  - `VivadoReportParser.parse_timing_summary()` 新增对 `Design Timing Summary` 表格格式的优先解析
  - 新增 `Setup : ... Failing Endpoints, Worst Slack, Total Violation` 明细行回退解析
  - 保留原有 `WNS(ns): ...` / `TNS(ns): ...` 简单键值格式兼容
  - 新增回归测试覆盖 Vivado 2025.2 表格格式
- 验证记录：
  - 2026-03-19：阶段 E 结果文件 [phase_e_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/phase_e_results.json)
  - 2026-03-19：对应真实报表 [timing_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/timing_summary.rpt) 中可见 `WNS(ns)=8.171`
  - 2026-03-19：`VivadoReportParser().parse_timing_summary(real_report)` 已返回 `wns=8.171`、`tns=0.0`、`setup_violations=0`
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter -v` 通过
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v` 通过

### V1-DEFECT-006
- 缺陷编号：`V1-DEFECT-006`
- 标题：Vivado 2025.2 真实 `utilization_summary.rpt` 解析成功但数值错误
- 严重级别：`P2`
- 阶段：阶段 G 发布前 smoke
- 发现人：工具链适配工程师
- 环境：Windows / Vivado 2025.2 / 真实 `report_utilization`
- 复现步骤：
  - 读取 [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt)
  - 执行 `VivadoAdapter().read_utilization_summary(project_path)`
  - 或直接执行 `VivadoReportParser().parse_utilization_summary(report_path)`
- 实际结果：
  - `read_utilization_summary` 返回 `success=true`
  - 但解析值异常，例如真实报表中 `Slice LUTs Available = 53200`，当前结果却为 `lut.available = 0`
  - `ff`、`bram_36`、`bram_18` 也存在同类偏差
- 预期结果：
  - parser 应正确提取真实 Vivado 2025.2 utilization 表格中的 `Used`、`Available`、`Util%`
- 影响范围：
  - 不阻塞阶段 G smoke 通过
  - 阻碍真实 utilization metrics 的自动化消费
- 当前状态：`closed`
- 责任角色：工具链适配工程师
- 修复说明：
  - 重写 `parse_utilization_summary()` 的行解析逻辑，不再假定 utilization 报表只有旧版 `| Name | Used | Available | Util% |` 四列格式
  - 新增对 Vivado 2025.2 真实六列表格 `| Name | Used | Fixed | Prohibited | Available | Util% |` 的兼容解析
  - 新增 `Util%` 解析规则，支持 `<0.01` 这类真实报表值并归一为数值 `0.01`
  - 补充 `DSPs` 到标准资源 `dsp` 的别名映射
  - 保留旧四列格式兼容，不修改 MCP / orchestration / session 冻结协议
- 验证记录：
  - 2026-03-19：阶段 G smoke 读取真实报表时复现
  - 2026-03-19：真实报表 [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt) 中可见 `Slice LUTs = 1 / 53200 / <0.01`
  - 2026-03-19：修复前 parser 返回 `lut={'used': 1, 'available': 0, 'utilization_pct': 0.0}`、`ff={'used': 1, 'available': 0, 'utilization_pct': 0.0}`
  - 2026-03-19：修复后 `VivadoReportParser().parse_utilization_summary(real_report)` 返回 `lut={'used': 1, 'available': 53200, 'utilization_pct': 0.01}`、`ff={'used': 1, 'available': 106400, 'utilization_pct': 0.01}`、`bram_36={'used': 0, 'available': 140, 'utilization_pct': 0.0}`、`bram_18={'used': 0, 'available': 280, 'utilization_pct': 0.0}`、`dsp={'used': 0, 'available': 220, 'utilization_pct': 0.0}`
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter -v` 通过
  - 2026-03-19：`$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v` 通过

## 2026-03-19 OPT-001 结果
- 本轮未发现新增缺陷。
- 同一 session / 同一 project 下的 GUI 工程页抖动问题已通过代码优化与真实 GUI 验证确认明显收敛，不新增协议层缺陷单。
- 重跑 `python scripts/stage_g_gui_smoke.py` 时首轮出现一次未复现的 `run_implementation` 瞬时失败；保持原命令立即重跑后通过，当前不足以登记为新缺陷，已在执行日志中记录为观察项。

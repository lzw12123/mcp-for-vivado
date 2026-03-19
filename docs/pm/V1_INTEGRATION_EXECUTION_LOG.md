# FPGA MCP v1 联调执行日志

## 使用说明
- 本文档用于记录联调全过程的实际执行情况。
- 每完成一个阶段或一个关键用例，就追加一条记录。
- 不覆盖旧记录，只追加更新。
- 发现缺陷时，同时在 [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md) 中登记。

## 当前状态
- 状态：进行中
- 当前阶段：阶段 G 进行中，GUI 可视与会话 smoke 已完成，`V1-DEFECT-006` 待处理
- PM 负责人：产品经理线程

---

## 2026-03-19

### 阶段 A：静态验收
- 执行项：
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- 结果：
  - 单元测试通过
  - `compileall` 通过
- 结论：
  - 阶段 A 通过

### 阶段 B：方法级联调
- 执行项：
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- 验证范围：
  - `list_methods()` 与 [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md) 一致
  - sync 方法返回壳为 `status=ok` 或 `status=error`
  - async 方法返回壳为 `status=accepted` 或 `status=requires_user_input`
  - 未注册方法返回 `METHOD_NOT_FOUND`
  - 参数校验失败返回结构化 `validation_error`
- 结果：
  - 联调通过
  - 未发现新增缺陷
- 结论：
  - 阶段 B 通过

### 阶段 C：绑定与恢复联调
- 执行项：
  - `python -m unittest tests.test_orchestration -v`
  - `rg -n "resume_with_selection" src`
- 验证范围：
  - 未绑定时 Vivado 相关 async 方法返回 `requires_user_input`
  - `set_toolchain_binding` 后重放原请求成功
  - v1 运行时代码中不存在 `resume_with_selection`
  - `close_project` / `cancel_task` / `remove_project_reference` 的冻结边界
  - `state` / `stage` / `visible_step` 分离
- 结果：
  - 10 项阶段 C 定向测试全部通过
  - 当前恢复路径保持为：`set_toolchain_binding` + 重放原请求
- 结论：
  - 阶段 C 通过

### 阶段 D：主流程联调
- 执行项：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_orchestration tests.test_mcp_server -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
  - `$env:PYTHONPATH='src'; python -`（通过 `FpgaMcpServer` -> `Orchestrator` -> `InMemoryVivadoSessionManager` -> `FakeSessionRunner` 串起主流程）
- 验证链路：
  - `discover_toolchains`
  - `set_toolchain_binding`
  - `open_project`
  - `add_sources`
  - `add_constraints`
  - `run_synthesis`
  - `run_implementation`
  - `read_timing_summary`
  - `read_utilization_summary`
  - `close_project`
- 验证点：
  - `project_summary` 在 open / add_sources / add_constraints 后统计正确
  - `timing_summary` 返回 `wns=0.217`、`tns=0.0`、`setup_violations=0`
  - `utilization_summary` 返回结构化 `resources`
  - `run_synthesis` / `run_implementation` 返回 `report_paths`
  - `artifact_paths` 在当前链路为空数组，本轮未包含 `generate_bitstream`
  - `close_project` 为 sync，`get_session_snapshot(...).session.project_path == null`
  - `license checkout failed` 正确映射为 `VIVADO_LICENSE_UNAVAILABLE` / `environment_error`
- 结果：
  - 主流程链路全部贯通
  - `read_utilization_summary` 已通过 MCP 暴露并参与主流程联调
  - 定向回归 19 项通过，全量回归 31 项通过
- 结论：
  - 阶段 D 通过
- 备注：
  - 本轮发现并关闭缺陷 `V1-DEFECT-001`
  - 为保持冻结协议稳定，本轮未新增 `VisibleStep` 枚举；`read_utilization_summary` 返回结构化结果，但 `visible_step_status=null`

### 阶段 E：GUI 可视联调
- 执行项：
  - `python scripts/phase_e_gui_validation.py`
  - `python -m unittest discover -s tests -v`
- 联调环境：
  - Windows
  - Vivado `2025.2`
  - MCP 入口：`FpgaMcpServer.invoke(...)`
  - 真实 GUI driver：`SubprocessVivadoGuiLauncher` + `TclSocketVivadoGuiDriver`
- 验证范围：
  - 6 个 mandatory visible step
  - GUI 启动
  - 会话复用
  - 探活
  - `visibility_error`
  - `partial_success`
  - `degraded`
  - `lost`
  - `close_project` 后 session 快照清理
- 结果：
  - 真实 GUI 联调结果文件已生成：[phase_e_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/phase_e_results.json)
  - 6 个 mandatory visible step 在最终实跑中全部成功
  - 单 workspace 主会话 `vs_c7e7f6f8` 贯穿主流程
  - GUI 启动成功，session 快照包含真实 `process_id=52020`、`control_port=6547`
  - `probe_session` 在 `open_project` 后返回 `state=ready`、`health=healthy`
  - `degraded` / `partial_success` / `lost` 语义均已验证
  - `close_project` 验证通过
- 结论：
  - 阶段 E 通过
- 备注：
  - 本轮在真实 Vivado 2025.2 联调中发现并修复多项 GUI/session 兼容问题，详见 `V1-DEFECT-002`、`V1-DEFECT-003`、`V1-DEFECT-004`
  - 同时发现非阻塞缺陷 `V1-DEFECT-005`：真实 `timing_summary.rpt` 已含 `WNS/TNS` 数值，但 parser 在 2025.2 实报表下返回 `null`

### 阶段 E 缺陷回修：`V1-DEFECT-005`
- 执行项：
  - 读取 [phase_e_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/phase_e_results.json)
  - 读取真实报表 [timing_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/timing_summary.rpt)
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
- 复现结果：
  - 修复前，真实 Vivado 2025.2 报表已经包含 `WNS/TNS` 和 `TNS Failing Endpoints`
  - 但 `VivadoReportParser().parse_timing_summary(...)` 返回 `wns=null`、`tns=null`、`setup_violations=null`
  - 根因是 parser 只兼容简单键值行，不兼容 `Design Timing Summary` 表格格式
- 修复内容：
  - timing parser 优先解析 `Design Timing Summary` 表格中的数值行
  - 若表格不可用，则回退解析 `Setup : ...` 明细行
  - 保留旧格式回退，未修改任何 MCP / orchestration / session 冻结协议
- 验证结果：
  - 真实阶段 E 报表现可正确提取：`wns=8.171`、`tns=0.0`、`setup_violations=0`
  - 新增回归测试覆盖 Vivado 2025.2 表格格式
  - 全量回归 38 项通过
- 结论：
  - `V1-DEFECT-005` 已关闭

### 阶段 F：异常路径与缺陷收口联调
- 执行项：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_orchestration -v`
  - `Get-Content docs/pm/V1_DEFECT_LIST.md | Select-String -Pattern '当前状态：\`open\`|当前状态：\`in_progress\`|当前状态：\`resolved\`'`
  - `Get-Content docs/pm/V1_DEFECT_LIST.md | Select-String -Pattern '责任角色：流程与编排工程师|责任角色：.*编排'`
- 验证范围：
  - 无 binding 时返回 `requires_user_input`
  - 参数错误时返回 `validation_error`
  - binding 失效时返回 `binding_error`
  - `cancel_task` 对既有任务的影响
  - `close_project` 在无 active project 时的行为
  - 状态样例覆盖：`succeeded`、`failed`、`partial_success`、`canceled`、`requires_user_input`
  - 编排层缺陷单是否还有未关闭项
- 结果：
  - 阶段 F 定向测试 15 项全部通过
  - 已验证 `requires_user_input`、`validation_error`、`binding_error`、`canceled`、`partial_success`、`succeeded`、`failed`
  - `cancel_task` 仅作用于既有任务，不创建新任务
  - `close_project` 在无 active project 时返回幂等成功
  - 当前缺陷清单中未发现编排层未关闭项
  - 本轮未发现新增缺陷
- 结论：
  - 阶段 F 通过
- 备注：
  - 本轮补充了异常路径回归用例，后续可直接作为 smoke 的错误路径样例

### 下一步
- 等待 PM 安排阶段 G：发布前 smoke

### 阶段 G：发布前 smoke（MCP 接口与返回壳）
- 执行项：
  - `python -m unittest tests.test_mcp_server.McpServerTests.test_stage_g_smoke_mcp_shells_and_errors -v`
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- smoke 抽查范围：
  - `list_methods()` 与 [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md) 一致
  - 一个 sync 成功返回壳
  - 一个 async accepted 返回壳
  - 一个 `requires_user_input` 场景
  - 一个 `METHOD_NOT_FOUND` 场景
  - 一个参数错误返回 `validation_error` 场景
- 结果：
  - 定向 smoke 用例通过
  - 全量回归 43 项通过
  - `compileall` 通过
  - 未发现新增缺陷
- 结论：
  - 阶段 G 中 MCP 接口与返回壳部分通过发布前 smoke
- 备注：
  - smoke 中 `set_toolchain_binding` 按 `requires_user_input.candidate_toolchains[0].toolchain_id` 重放，符合 v1 冻结恢复路径

### 阶段 G：发布前 smoke（工具执行、报告解析与错误映射）
- 执行项：
  - 读取真实阶段 E 产物：
    - [phase_e_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/phase_e_results.json)
    - [timing_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/timing_summary.rpt)
    - [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt)
  - `$env:PYTHONPATH='src'; python -`（adapter smoke 脚本：抽查 `read_timing_summary`、`read_utilization_summary`、`run_synthesis` / `run_implementation` 的 `report_paths`、`generate_bitstream` 的 `artifact_paths`、以及一次失败映射）
- smoke 抽查范围：
  - `read_timing_summary`
  - `read_utilization_summary`
  - 一个工具执行失败到标准错误映射
  - `report_paths`
  - `artifact_paths`
  - 真实 timing parser 修复后是否回退
- 结果：
  - `read_timing_summary` 对真实 Vivado 2025.2 报表仍正确返回：`wns=8.171`、`tns=0.0`、`setup_violations=0`
  - 工具执行失败映射抽查通过：`license checkout failed` 仍映射为 `VIVADO_LICENSE_UNAVAILABLE` / `environment_error`
  - `report_paths` 抽查通过：
    - `run_synthesis` 返回 `runme.log`、`timing_summary.rpt`、`utilization_summary.rpt`
    - `run_implementation` 返回 `runme.log`、`timing_summary.rpt`、`utilization_summary.rpt`
  - `artifact_paths` 抽查通过：
    - `run_synthesis` / `run_implementation` 为空数组
    - `generate_bitstream` 返回 `.bit` 路径
  - 发现新问题：真实 `read_utilization_summary` 虽然成功返回，但数值解析异常，已登记为 `V1-DEFECT-006`
- 结论：
  - 阶段 G 中“工具执行、报告解析与错误映射”部分 smoke 完成
  - timing parser 修复无回退
  - 当前新增缺陷为 `P2`，不阻塞 smoke 通过，但需要后续修复真实 utilization metrics 解析

### 阶段 G：发布前 smoke（GUI 可视与会话）
- 执行项：
  - `python scripts/stage_g_gui_smoke.py`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_vivado_session_manager tests.test_toolchain_adapter tests.test_mcp_server -v`
- smoke 抽查范围：
  - visible step：`project_opened`
  - visible step：`implementation_completed`
  - visible step：`timing_report_opened`
  - GUI 启动
  - 会话复用
  - 一次 `visibility_error -> partial_success`
  - 一次 `lost`
  - `close_project` 后 session 快照清理
- 结果：
  - 真实 GUI smoke 结果文件已生成：[stage_g_gui_smoke_results.json](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/40bc65fe/stage_g_gui_smoke_results.json)
  - GUI 启动成功，主 smoke 会话 `vs_b608ba6d` 的真实快照包含 `process_id=72432`、`control_port=9388`
  - 3 个抽查 visible step 在真实 Vivado 2025.2 GUI 中全部成功，且 `degraded=false`
  - 会话复用验证通过，`open_project`、`run_implementation`、`read_timing_summary` 全程复用同一主会话
  - `visibility_error -> partial_success` 验证通过：故障注入后 `read_timing_summary` 返回 `partial_success`，告警类别为 `visibility_error`，session 保持 `state=degraded`
  - `lost` 验证通过：杀掉 GUI 进程后 `probe_session` 返回 `state=lost`、`health=lost`，后续 visible step 同步返回 `visibility_error`
  - `close_project` 验证通过，session 快照中的 `project_path`、`project_name`、`last_known_opened_at` 已清理
  - 定向回归 27 项通过
- 结论：
  - 阶段 G 中“GUI 可视与会话”部分通过发布前 smoke
  - 本轮未发现新增缺陷
- 备注：
  - 本轮 smoke 继续沿用阶段 E 的真实 GUI harness，并新增 [stage_g_gui_smoke.py](/D:/ai_playgraund/vivado_mcp/scripts/stage_g_gui_smoke.py) 作为轻量抽查入口

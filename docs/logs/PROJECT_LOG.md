# FPGA MCP 项目日志

## 说明
本文件用于记录项目推进过程中的关键决策、阶段性产出、角色验收结果和当前执行状态。

维护规则：
- 按日期追加
- 优先记录重要决策、交付物、验收结论和当前阻塞
- 避免记录纯过程噪音

---

## 2026-03-16

### 需求与产品方向确认
- 确认本线程作为产品经理线程使用。
- 初始产品文档建立在 `docs/pm` 下。
- 初始范围曾包含“桌面 GUI + MCP + 核心执行服务”的组合形态。

### 产品方向变更
- 用户明确要求：产品不需要自研 GUI，入口只需要 AI 调用 MCP。
- 用户进一步明确：Vivado 相关工作必须打开 Vivado GUI 执行。
- 最终产品方向收敛为：
  - MCP-first
  - 不做自研桌面 GUI
  - Vivado 相关流程必须拉起 Vivado GUI
  - AI 通过 MCP 驱动流程
  - 在关键步骤必须让 Vivado GUI 切换到对应页面，形成可视过程感

### 关键决策
- 采用方案 A：
  - 通过 Tcl / 脚本驱动 Vivado
  - 不做广义 GUI 自动点击回放
  - 但在关键步骤上必须显示对应 GUI 上下文

### 当日产出
- 建立并更新以下 PM 文档：
  - `docs/pm/README.md`
  - `docs/pm/AI_ROLE_SPLIT.md`

---

## 2026-03-17

### PM 范围冻结
- 完成 v1 范围拆解，明确 P0 / P1 / P2 分层。
- 收敛 v1 核心目标为：
  - 工具链发现与版本绑定
  - MCP 任务与执行模型
  - Vivado GUI 会话启动与绑定
  - Vivado 基线工程流程
  - 关键步骤 GUI 可视切换
  - 结构化结果与错误输出

### PM 正式交接文档产出
- 已创建：
  - `docs/pm/V1_SCOPE_AND_HANDOFF.md`
  - `docs/pm/SYSTEM_ARCHITECT_HANDOFF_V1.md`
  - `docs/pm/WORKFLOW_ORCHESTRATION_HANDOFF_V1.md`
  - `docs/pm/TOOLCHAIN_ADAPTER_HANDOFF_V1.md`
  - `docs/pm/VIVADO_GUI_SESSION_HANDOFF_V1.md`
  - `docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md`

### 协作规则建立
- 明确所有角色在声称任务完成时，必须按统一模板提交完成汇报。
- 用户需要将各角色汇报复制回产品经理线程，由 PM 线程执行验收。

### 架构与编排线程验收过程
- 已收到系统架构师线程与流程与编排工程师线程的交付与回报。
- 已对两者进行了至少一轮 PM 审阅。
- 审阅重点包括：
  - 接口同步 / 异步边界
  - `requires_user_input` 契约一致性
  - `resume_with_selection` 是否保留
  - `remove_project_reference` 是否纳入正式 v1 接口
  - `cancel_task` 的最终分类

### 已确认收敛的关键契约
- `requires_user_input`：
  - 保留 `tool_name`
  - 不再保留 `resume_token`
  - v1 不支持 `resume_with_selection`
- 首次版本选择的唯一恢复路径：
  - 先 `set_toolchain_binding`
  - 再由调用方重放原请求
- v1 接口边界：
  - `close_project`：`sync`
  - `cancel_task`：`sync`
  - `remove_project_reference`：`async`
  - `open_block_design`：P1 预留
  - `run_simulation`：P1 预留

### 验收结果
- 系统架构师线程：已通过
- 流程与编排工程师线程：已通过

### 当前可启动角色
- 工具链适配工程师
- Vivado GUI 会话工程师
- MCP 接口实现角色

### 当前建议启动顺序
1. 工具链适配工程师
2. Vivado GUI 会话工程师
3. MCP 接口实现角色

### 当前权威输入文档
- 产品与 PM：
  - `docs/pm/README.md`
  - `docs/pm/V1_SCOPE_AND_HANDOFF.md`
- 架构：
  - `docs/architecture/FPGA_MCP_V1_ARCHITECTURE.md`
- 编排：
  - `docs/orchestration/V1_ORCHESTRATION_SPEC.md`
- 角色交接：
  - `docs/pm/TOOLCHAIN_ADAPTER_HANDOFF_V1.md`
  - `docs/pm/VIVADO_GUI_SESSION_HANDOFF_V1.md`

### 当前状态总结
- 产品方向已冻结。
- v1 范围已冻结。
- 架构与编排契约已通过 PM 验收。
- 已具备继续推进实现线程的条件。

---

## 2026-03-18

### 工具链适配工程师线程验收
- 已收到工具链适配工程师完成汇报。
- 已核对以下交付：
  - `src/fpga_mcp/toolchain/*`
  - `schemas/toolchain/*`
  - `docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md`
  - `docs/pm/TOOLCHAIN_ADAPTER_COMPLETION_REPORT_V1.md`

### 实测结果
- 已实际执行测试：
  - `python -m unittest discover -s tests -v`
- 结果：
  - 11 个测试全部通过

### PM 验收结论
- 工具链适配工程师：已通过

### 本轮确认的实现范围
- 已完成：
  - 工具链发现
  - GUI 模式启动命令构造
  - 工程生命周期适配
  - 源文件与约束管理适配
  - 综合 / 实现 / bitstream 适配
  - timing / utilization 报告提取
  - 原生错误到标准错误分类映射
  - toolchain 层 schema 与测试

- 尚未闭环但属于合理下游依赖：
  - 已存在 GUI 会话内的真实脚本注入执行，仍依赖 GUI 会话线程提供运行时承接
  - orchestrator 尚未全量接入新的 toolchain adapter
  - `visibility_error` 仍由 GUI 会话层负责

### 当前角色通过状态
- 系统架构师：已通过
- 流程与编排工程师：已通过
- 工具链适配工程师：已通过

### 当前待验收角色
- Vivado GUI 会话工程师

### 当前建议
1. 等待 Vivado GUI 会话工程师交付并提交统一汇报
2. GUI 会话线程通过后，再决定是否开启 MCP 接口实现角色的正式落地

### Vivado GUI 会话工程师线程验收
- 已收到 Vivado GUI 会话工程师完成汇报。
- 已核对以下交付：
  - `src/fpga_mcp/session/manager.py`
  - `src/fpga_mcp/session/models.py`
  - `src/fpga_mcp/session/visible_steps.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `schemas/session/*`
  - `docs/session/VIVADO_GUI_SESSION_V1.md`
  - `docs/pm/VIVADO_GUI_SESSION_COMPLETION_REPORT_V1.md`

### 实测结果
- 已实际执行测试：
  - `python -m unittest discover -s tests -v`
- 结果：
  - 17 个测试全部通过

### 首轮 PM 验收结论
- Vivado GUI 会话工程师：未通过，需要补齐真实 GUI 导航链路

### 首轮未通过原因
- 已完成会话模型、状态机、复用、降级语义和 mandatory visible step 映射。
- 但当时默认 driver 仍为 `MappingOnlyVivadoGuiDriver`，只返回映射成功，不直接驱动真实 Vivado GUI 导航。

### 补正后复核
- 已收到补充交付：
  - `src/fpga_mcp/session/bootstrap.py`
  - `src/fpga_mcp/session/manager.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `docs/session/VIVADO_GUI_SESSION_V1.md`
  - `docs/pm/VIVADO_GUI_SESSION_COMPLETION_REPORT_V1.md`
- 已再次实际执行测试：
  - `python -m unittest discover -s tests -v`
- 结果：
  - 18 个测试全部通过

### 最终 PM 验收结论
- Vivado GUI 会话工程师：已通过

### 本轮确认的实现范围
- 已完成：
  - 默认真实 GUI 导航链路：`SubprocessVivadoGuiLauncher + TclSocketVivadoGuiDriver`
  - GUI 启动时注入 bootstrap Tcl
  - GUI 进程内本地 socket 控制通道
  - `PING` / `EVAL <base64 Tcl>` 控制协议
  - v1 mandatory visible step 的真实 GUI 导航
  - `visibility_error` / `partial_success` / `degraded` / `lost` 语义保持不变

- 仍属后续范围：
  - `block_design_opened`
  - `simulation_result_opened`
  - 外部手工启动 Vivado 进程的附着复用

### 当前角色通过状态
- 系统架构师：已通过
- 流程与编排工程师：已通过
- 工具链适配工程师：已通过
- Vivado GUI 会话工程师：已通过

### 当前建议
1. 现在可以正式开启 MCP 接口实现角色
2. MCP 接口层启动前，应先读取：
   - `docs/architecture/FPGA_MCP_V1_ARCHITECTURE.md`
   - `docs/orchestration/V1_ORCHESTRATION_SPEC.md`
   - `docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md`
   - `docs/session/VIVADO_GUI_SESSION_V1.md`

### MCP 接口实现角色线程验收
- 已收到 MCP 接口实现角色完成汇报。
- 已核对以下交付：
  - `src/fpga_mcp/mcp/server.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `src/fpga_mcp/session/runner.py`
  - `schemas/mcp/*`
  - `schemas/orchestration/requires-user-input.schema.json`
  - `docs/mcp/V1_MCP_METHODS.md`
  - `docs/pm/MCP_INTERFACE_COMPLETION_REPORT_V1.md`

### 实测结果
- 已实际执行验证：
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- 结果：
  - 23 个测试全部通过
  - `compileall` 通过

### 首轮 PM 验收结论
- MCP 接口实现角色：未通过，需要补一次

### 首轮未通过原因
- `close_project` 后，`workspace.active_project_path` 已清空，但会话快照中的 `session.project_path` 仍保留旧工程路径。

### 补正后复核
- 已收到补充交付：
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `tests/test_mcp_server.py`
  - `docs/pm/MCP_INTERFACE_SUPPLEMENT_REPORT_V1.md`
- 已再次实际执行验证：
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- 结果：
  - 24 个测试全部通过
  - `compileall` 通过

### 最终 PM 验收结论
- MCP 接口实现角色：已通过

### 本轮确认的实现范围
- 已完成：
  - MCP v1 方法注册
  - sync / async 返回壳
  - orchestration 与 toolchain / session 接线
  - `requires_user_input` 恢复路径落地
  - `close_project` 后 session 项目上下文清理
  - MCP 层测试与编译验证

### 当前角色通过状态
- 系统架构师：已通过
- 流程与编排工程师：已通过
- 工具链适配工程师：已通过
- Vivado GUI 会话工程师：已通过
- MCP 接口实现角色：已通过

### 当前建议
1. v1 关键角色交付已全部通过 PM 验收
2. 下一步可转入：
   - 集成联调
   - 发布前 smoke 测试
   - v1 使用文档 / 快速上手整理

### PM 产出补充
- 已新增联调与验收计划文档：
  - `docs/pm/V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md`
- 已更新 PM 文档索引：
  - `docs/pm/README.md`

## 2026-03-19

### 联调启动
- PM 已新增联调用模板：
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/V1_ACCEPTANCE_SUMMARY.md`
  - `docs/pm/V1_INTEGRATION_TASK_ASSIGNMENTS.md`

### 阶段 A：静态验收
- 已实际执行：
  - `python -m unittest discover -s tests -p "test_*.py"`
  - `python -m compileall src`
- 结果：
  - 24 个测试全部通过
  - `compileall` 通过
- 结论：
  - 阶段 A 通过

### 当前状态
- 联调已正式启动
- 当前待推进阶段：
  - 阶段 B：方法级联调
  - 阶段 C：绑定与恢复联调
  - 阶段 D：主流程联调
  - 阶段 E：GUI 可视联调

### 阶段 B：方法级联调验收
- 已收到 MCP 接口实现角色的阶段 B 汇报。
- 已核对以下内容：
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/MCP_STAGE_B_INTEGRATION_REPORT.md`
  - `tests/test_mcp_server.py`
- 已实际执行：
  - `python -m unittest discover -s tests -p "test_*.py"`
- 结果：
  - 25 个测试全部通过
  - 阶段 B 文档与测试证据一致
- PM 结论：
  - 阶段 B 通过

### 当前建议
1. 进入阶段 C：绑定与恢复联调
2. 同时准备阶段 D：主流程联调

### 阶段 C：绑定与恢复联调复核
- 已收到流程与编排工程师的阶段 C 汇报。
- 已实际执行：
  - `python -m unittest tests.test_orchestration -v`
  - `rg -n "resume_token|resume_with_selection|requires_user_input|RequiresUserInput" src tests schemas docs/orchestration docs/pm`
- 结果：
  - 阶段 C 定向测试通过
  - 但发现运行时代码引入了 `RequiresUserInput.resume_token`
- PM 结论：
  - 阶段 C 暂未通过，需要回修

### 未通过原因
- v1 已冻结协议明确规定：
  - 唯一恢复路径是 `set_toolchain_binding` 后由调用方重放原请求
  - 不支持 `resume_with_selection`
  - 不支持服务端冻结执行栈恢复
- 当前却在运行时代码中新增了 `resume_token`：
  - `src/fpga_mcp/orchestration/models.py`
  - `tests/test_orchestration.py`
- 该字段未同步进入当前 schema，也未经过 PM/架构变更审批，造成代码与已冻结协议漂移。

### 当前待修正事项
1. 回退 `RequiresUserInput.resume_token`
2. 回退对应测试与阶段 C 联调记录中的 `resume_token` 预期
3. 保持当前唯一恢复路径不变：
   - `set_toolchain_binding`
   - 重放原请求

### 阶段 C：回修后复核
- 已再次实际执行：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_orchestration -v`
  - `rg -n "resume_token|resume_with_selection" src\fpga_mcp tests\test_orchestration.py docs\pm\V1_INTEGRATION_EXECUTION_LOG.md`
- 结果：
  - 10 项阶段 C 定向测试全部通过
  - 运行时代码、测试和阶段 C 联调记录中已不存在 `resume_token`
  - 运行时代码仍不存在 `resume_with_selection`
- PM 结论：
  - 阶段 C 通过

### 当前建议
1. 进入阶段 D：主流程联调
2. 同步准备阶段 E：GUI 可视联调

### 阶段 D：主流程联调验收
- 已收到工具链适配侧阶段 D 汇报。
- 已实际执行：
  - `python -m unittest tests.test_orchestration tests.test_mcp_server -v`
  - `python -m unittest discover -s tests -p "test_*.py" -v`
- 结果：
  - 子集验证 19 项通过
  - 全量回归 31 项通过
- 已核对以下内容：
  - `src/fpga_mcp/mcp/server.py`
  - `src/fpga_mcp/orchestration/orchestrator.py`
  - `tests/test_orchestration.py`
  - `tests/test_mcp_server.py`
  - `docs/mcp/V1_MCP_METHODS.md`
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/STAGE_D_MAIN_FLOW_INTEGRATION_COMPLETION_REPORT.md`

### PM 结论
- 阶段 D 通过

### 本轮确认
- 主流程链路已验证通过：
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
- `V1-DEFECT-001` 已关闭：
  - `read_utilization_summary` 已贯通到 orchestration / MCP
- `artifact_paths=[]` 已在联调记录中明确登记，不构成当前阶段阻塞

### 当前建议
1. 进入阶段 E：GUI 可视联调
2. 阶段 E 完成后，再汇总阶段 F 与阶段 G

### 阶段 E：GUI 可视联调验收
- 已收到 Vivado GUI 会话工程师的阶段 E 汇报。
- 已实际执行：
  - `python -m unittest discover -s tests -v`
- 已核对以下内容：
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/STAGE_E_GUI_VISIBILITY_INTEGRATION_REPORT.md`
  - `.tmp_phase_e_gui_validation/3f2408d2/phase_e_results.json`
- 结果：
  - 全量回归 37 项通过
  - 6 个 mandatory visible step 在真实 Vivado 2025.2 GUI 中全部成功
  - `visibility_error` / `partial_success` / `degraded` / `lost` / `close_project` 快照清理均已验证

### PM 结论
- 阶段 E 通过

### 缺陷结论
- 已关闭：
  - `V1-DEFECT-002`
  - `V1-DEFECT-003`
  - `V1-DEFECT-004`
- 非阻塞遗留：
  - `V1-DEFECT-005` 保持 open
  - 严重级别：`P2`
  - 当前不阻塞阶段 E 通过，但应在后续由工具链适配工程师修复真实 timing parser

### 当前建议
1. 启动阶段 F：异常路径与缺陷收口
2. 启动阶段 G：发布前 smoke
3. 将 `V1-DEFECT-005` 分派给工具链适配工程师

### `V1-DEFECT-005` 回修验收
- 已收到工具链适配工程师的缺陷修复汇报。
- 已实际执行：
  - `python -m unittest tests.test_toolchain_adapter -v`
  - `python -m unittest discover -s tests -p "test_*.py" -v`
- 已核对以下内容：
  - `src/fpga_mcp/toolchain/report_parser.py`
  - `tests/test_toolchain_adapter.py`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/timing_summary.rpt`
- 结果：
  - toolchain 相关测试 10 项通过
  - 全量回归 38 项通过
  - 真实 Vivado 2025.2 报表已可正确提取：
    - `wns=8.171`
    - `tns=0.0`
    - `setup_violations=0`

### PM 结论
- `V1-DEFECT-005` 已关闭
- 当前已知缺陷清单中无 open 的 P0 / P1 / P2 阻塞项

### 当前建议
1. 可以正式进入阶段 G：发布前 smoke
2. smoke 完成后即可整理 `V1_ACCEPTANCE_SUMMARY.md`

### 阶段 F：异常路径与缺陷收口联调验收
- 已收到流程与编排工程师的阶段 F 汇报。
- 已实际执行：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_orchestration -v`
- 结果：
  - 阶段 F 定向测试 15 项全部通过
  - 已覆盖：
    - `requires_user_input`
    - `validation_error`
    - `binding_error`
    - `succeeded`
    - `failed`
    - `partial_success`
    - `canceled`
  - `close_project` 无 active project 时幂等成功
  - `cancel_task` 仅作用于既有任务，不创建新任务
- 缺陷复核：
  - 当前缺陷清单中未发现编排层未关闭项
  - 本轮无新增缺陷

### PM 结论
- 阶段 F 通过

### 当前建议
1. 进入阶段 G：发布前 smoke
2. smoke 完成后开始整理 `V1_ACCEPTANCE_SUMMARY.md`
### 2026-03-19 阶段 G：发布前 smoke（MCP 接口与返回壳）
- 已收到 MCP 接口实现角色的阶段 G 汇报。
- 已实际执行：
  - `python -m unittest tests.test_mcp_server -k smoke -v`
  - `python -m unittest discover -s tests -v`
  - `python -m compileall src`
- 已核对：
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/MCP_STAGE_G_SMOKE_REPORT.md`
  - `tests/test_mcp_server.py`
- 结果：
  - MCP smoke 定向用例 1 项通过
  - 全量回归 43 项通过
  - `compileall` 通过
  - `list_methods()` 与 `docs/mcp/V1_MCP_METHODS.md` 一致
  - sync / async 返回壳、`requires_user_input`、`METHOD_NOT_FOUND`、`validation_error` 抽查通过
  - 未发现新增缺陷

### PM 结论
- 阶段 G 中的 MCP 接口与返回壳部分通过

### 当前状态
- 阶段 A：已通过
- 阶段 B：已通过
- 阶段 C：已通过
- 阶段 D：已通过
- 阶段 E：已通过
- 阶段 F：已通过
- 阶段 G（MCP 部分）：已通过

### 下一步
1. 等待工具链适配工程师提交阶段 G smoke 汇报
2. 等待 Vivado GUI 会话工程师提交阶段 G smoke 汇报
3. 三份阶段 G 汇报收齐后，整理 `docs/pm/V1_ACCEPTANCE_SUMMARY.md`

### 2026-03-19 阶段 G：发布前 smoke（工具执行、报告解析与错误映射）
- 已收到工具链适配工程师的阶段 G 汇报。
- 已实际执行：
  - `python -m unittest tests.test_toolchain_adapter -v`
- 已核对：
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
  - `docs/pm/V1_STAGE_G_TOOLCHAIN_SMOKE_REPORT.md`
  - `src/fpga_mcp/toolchain/report_parser.py`
  - `.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/timing_summary.rpt`
  - `.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt`
- 结果：
  - `read_timing_summary` 对真实阶段 E 报表无回退，仍可正确返回 `wns=8.171`、`tns=0.0`、`setup_violations=0`
  - 工具失败映射抽查通过：`license checkout failed` 仍映射为 `VIVADO_LICENSE_UNAVAILABLE / environment_error`
  - `report_paths` / `artifact_paths` 约定保持稳定
  - 新发现非阻塞 `P2` 缺陷：`V1-DEFECT-006`
    - 真实 `utilization_summary.rpt` 下 `read_utilization_summary` 返回成功，但部分数值解析错误

### PM 结论
- 阶段 G 中的工具执行、报告解析与错误映射部分通过
- `V1-DEFECT-006` 作为非阻塞 `P2` 遗留项保留在缺陷清单中

### 当前状态
- 阶段 A：已通过
- 阶段 B：已通过
- 阶段 C：已通过
- 阶段 D：已通过
- 阶段 E：已通过
- 阶段 F：已通过
- 阶段 G（MCP 部分）：已通过
- 阶段 G（工具链部分）：已通过，带 1 个非阻塞 `P2` 遗留项

### 下一步
1. 等待 Vivado GUI 会话工程师提交阶段 G smoke 汇报
2. 阶段 G 三份汇报收齐后，整理 `docs/pm/V1_ACCEPTANCE_SUMMARY.md`
3. 将 `V1-DEFECT-006` 记录为发布后优先修复项

### 2026-03-19 阶段 G：发布前 smoke（GUI 可视与会话）
- 已收到 Vivado GUI 会话工程师的阶段 G 汇报。
- 已实际执行：
  - `python -m unittest tests.test_vivado_bootstrap tests.test_vivado_session_manager -v`
- 已核对：
  - `docs/pm/STAGE_G_GUI_SMOKE_REPORT.md`
  - `.tmp_phase_e_gui_validation/40bc65fe/stage_g_gui_smoke_results.json`
  - `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
  - `docs/pm/V1_DEFECT_LIST.md`
- 结果：
  - 定向 GUI / session 回归 9 项通过
  - 3 个 smoke visible step 通过：
    - `project_opened`
    - `implementation_completed`
    - `timing_report_opened`
  - GUI 启动、会话复用、`visibility_error -> partial_success`、`lost`、`close_project` 后 session 快照清理均已验证
  - 本轮未新增 GUI / session 缺陷

### PM 结论
- 阶段 G 中的 GUI 可视与会话部分通过

### 最终验收结论
- 阶段 A：已通过
- 阶段 B：已通过
- 阶段 C：已通过
- 阶段 D：已通过
- 阶段 E：已通过
- 阶段 F：已通过
- 阶段 G：已通过
- FPGA MCP v1 最终结论：有条件通过，可发布
- 非阻塞遗留项：
  - `V1-DEFECT-006`
  - `OPT-001`

### 2026-03-19 下一轮优化项登记
- 已根据真实 GUI smoke 过程中的用户观察，登记下一轮体验优化项：
  - `OPT-001`：Vivado GUI 工程页切换抖动优化
- 记录文件：
  - `docs/pm/NEXT_ROUND_OPTIMIZATION_BACKLOG.md`
- 核心问题：
  - 同一 session、同一工程、会话健康时，多个操作仍采用“`close_project -> open_project`”保守路径，导致 GUI 在选择工程界面和工程页面之间频繁切换。
- 处理策略：
  - 作为下一轮高优先级体验优化，不阻塞当前版本 smoke 收口与最终验收。

### 2026-03-19 下一轮交接文档已创建
- 已创建：
  - `docs/pm/OPT_001_GUI_SWITCHING_SMOOTHNESS_HANDOFF.md`
  - `docs/pm/V1_DEFECT_006_UTILIZATION_PARSER_HANDOFF.md`
- 用途：
  - 前者用于下一轮 GUI 工程页切换抖动优化
  - 后者用于修复真实 Vivado 2025.2 utilization 报表解析问题

### 2026-03-19 OPT-001 优化验收
- 已收到工具链适配工程师关于 `OPT-001` 的完成汇报
- PM 实际复核并执行：
  - `python -m py_compile src/fpga_mcp/session/manager.py`
  - `$env:PYTHONPATH='src'; python -c "from fpga_mcp.session.manager import InMemoryVivadoSessionManager; from fpga_mcp.mcp.server import FpgaMcpServer; print('import_ok')"`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter -v`
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_vivado_session_manager tests.test_mcp_server -v`
- 结果：
  - `session/manager.py` 的阻断性 `SyntaxError` 已修复，导入恢复正常
  - adapter 层已取消同一 session / 同一 project / session 健康情况下的无条件 `close_project -> open_project`
  - `close_project` 不再为关闭动作先 reopen 工程
  - toolchain 定向回归 13 项通过
  - session / mcp 相关回归 18 项通过
  - 真实 GUI smoke 结果文件已更新为 `.tmp_phase_e_gui_validation/84738aab/stage_g_gui_smoke_results.json`
- PM 结论：
  - `OPT-001` 已通过验收并关闭
  - 当前下一轮 backlog 中已无 open 的阻塞缺陷或已分派优化项

### 2026-03-19 OPT-001 最终收口
- 已收到包含 GUI/session 联调结果的最终汇报
- PM 实际复核并执行：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter tests.test_vivado_session_manager tests.test_mcp_server -v`
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -v`
- 结果：
  - 定向回归 31 项通过
  - 全量回归 47 项通过
  - `opt_001_gui_switching_validation.py` 真实 GUI 验证通过
  - `stage_g_gui_smoke.py` 复验通过
  - 6 个 mandatory visible step 的 GUI 体验均确认改善
  - 同一 session / 同一 project / session 健康时，工程选择页与 Project Summary 之间的重复切换已明显减少
  - `close_project` 后 session 快照清理已补齐，`project_path`、`last_visible_step`、`last_target_context` 会一起清空
  - 未登记新缺陷；`run_implementation` 的一次瞬时失败已记录为观察项，当前不构成稳定缺陷
- PM 结论：
  - `OPT-001` 已最终收口并关闭

### 2026-03-19 当前项目最终状态总览已整理
- 已新增 PM 总览文档：
  - `docs/pm/CURRENT_PROJECT_STATUS_OVERVIEW.md`
- 用途：
  - 用于快速查看当前发布结论、已交付能力、验收状态、缺陷收口状态、环境结论和下一步建议

### 2026-03-19 v2 规划提纲已建立
- 已新增：
  - `docs/pm/V2_PLANNING_OUTLINE.md`
- v2 核心方向已明确纳入：
  - AI 设计 IP 核
  - AI 设计 Block Design
  - AI 基于工程上下文自动设置 IP 参数
  - AI 自动设计仿真参数并执行仿真
  - ILA 调试闭环
- 当前建议：
  - 后续按能力域拆分为独立 v2 交接文档，再启动下一轮实现线程

### 2026-03-19 v2 总目标进一步收敛
- 用户明确希望的目标是：
  - 用户说明项目功能
  - AI 全自动完成设计、调用 IP、编写代码、仿真分析、ILA 调试和自动调整
- 已据此补充：
  - `docs/pm/V2_TIMING_CLOSURE_HANDOFF.md`
- v2 规划已进一步升级为：
  - AI 设计 IP 核
  - AI 设计 Block Design
  - AI 自动设计仿真参数并执行仿真
  - AI 基于仿真和 ILA 结果持续分析与调整
  - AI 自动时序分析、约束生成与收敛

### 2026-03-19 v2 第一批正式交接文档已补齐
- 已新增：
  - `docs/pm/V2_IP_DESIGN_HANDOFF.md`
  - `docs/pm/V2_BLOCK_DESIGN_HANDOFF.md`
  - `docs/pm/V2_SIMULATION_HANDOFF.md`
  - `docs/pm/V2_ILA_DEBUG_HANDOFF.md`
  - `docs/pm/V2_AI_PARAMETER_INFERENCE_HANDOFF.md`
- 当前 v2 交接文档集合已形成：
  - AI 设计 IP 核
  - AI 设计 Block Design
  - AI 驱动仿真
  - AI 驱动 ILA 调试
  - AI 参数推导
  - AI 自动时序分析与约束收敛

### 2026-03-19 v2 第一批线程启动方案已整理
- 已新增：
  - `docs/pm/V2_THREAD_LAUNCH_PLAN.md`
- 当前建议启动顺序：
  1. 系统架构师线程
  2. 工具链适配工程师线程
  3. Vivado GUI 会话工程师线程
  4. 流程与编排工程师线程
  5. MCP 接口实现角色

### 2026-03-19 v2 启动前日志收口
- v1 当前状态：
  - 已完成验收
  - 可发布
  - 原 v1 遗留项 `V1-DEFECT-006` 与 `OPT-001` 均已关闭
- 当前主参考文档：
  - `docs/pm/CURRENT_PROJECT_STATUS_OVERVIEW.md`
  - `docs/pm/V2_PLANNING_OUTLINE.md`
  - `docs/pm/V2_THREAD_LAUNCH_PLAN.md`
- 当前已准备好的 v2 交接文档：
  - `docs/pm/V2_IP_DESIGN_HANDOFF.md`
  - `docs/pm/V2_BLOCK_DESIGN_HANDOFF.md`
  - `docs/pm/V2_SIMULATION_HANDOFF.md`
  - `docs/pm/V2_ILA_DEBUG_HANDOFF.md`
  - `docs/pm/V2_AI_PARAMETER_INFERENCE_HANDOFF.md`
  - `docs/pm/V2_TIMING_CLOSURE_HANDOFF.md`
- v2 已冻结的核心目标：
  - AI 设计 IP 核
  - AI 设计 Block Design
  - AI 按工程上下文自动设置 IP 参数
  - AI 自动设计仿真参数并执行仿真
  - AI 插入并使用 ILA
  - AI 自动时序分析、约束生成与收敛
  - 最终朝“用户说明项目功能，AI 自动完成设计、验证、调试与收敛”推进
- 明日建议启动顺序：
  1. 系统架构师线程
  2. 工具链适配工程师线程
  3. Vivado GUI 会话工程师线程
- 明日不建议立即启动的线程：
  - 流程与编排工程师线程
  - MCP 接口实现角色
  - 原因：应等待架构边界、底层适配能力和 GUI 可视策略先收敛
- 明日执行约束：
  - 各线程完成后仍必须按 `docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md` 回报
  - 用户将汇报原文贴回 PM 线程，由 PM 继续验收

### 2026-03-23 v2 phase-2 启动收口
- v1 当前结论：
  - 已完成并可发布
- v2 phase-1 public 当前结论：
  - 已完成并可发布
- 当前正式公开的 v2 phase-1 方法冻结为 10 个：
  - `create_workflow`
  - `get_workflow`
  - `list_workflows`
  - `design_block_design`
  - `design_ip`
  - `run_simulation`
  - `confirm_workflow`
  - `reject_workflow`
  - `cancel_workflow`
  - `submit_workflow_input`
- 当前仍保留在 draft/internal 的高波动能力：
  - `get_workflow_events`
  - `timing_closure`
  - `ila_debug`
- PM 已新增：
  - `docs/pm/V2_PHASE2_KICKOFF.md`
- phase-2 当前优先级：
  1. workflow 持久化
  2. `timing_closure` 自动推进增强
  3. `ila_debug` 自动化深度增强
  4. `get_workflow_events` public 评审
- PM 当前决策：
  - 不再优先扩张 phase-1 public 方法面
  - 先增强内部闭环稳定性，再决定下一批公开能力

### 2026-04-02 v2 phase-2 checkpoint 正式收口
- 已收到系统架构师关于 phase-2 capability checkpoint 的正式评审结果。
- PM 已正式确认：
  - v2 phase-2 已达到 capability checkpoint
  - 当前应阶段性冻结 phase-2 能力集合
  - 后续不再继续向 phase-2 追加新的 public surface 或强 schema
- phase-2 当前正式成果冻结为：
  - 统一 `DomainTransitionPolicyGraph`
  - 统一风险裁决
  - 统一 `WorkflowContext / EvidenceBundle / DesignDelta / ActionProposal / CoverageInventory / CoverageProof`
  - 已打通的 10 条 cross-domain / post-design reentry 主路径
- 当前已冻结的 10 条主路径：
  - `run_simulation -> execute_timing_closure`
  - `run_simulation -> execute_ila_debug`
  - `execute_ila_debug -> execute_timing_closure`
  - `execute_ila_debug -> run_simulation`
  - `execute_timing_closure -> design_ip`
  - `execute_timing_closure -> design_block_design`
  - `design_ip -> execute_timing_closure`
  - `design_block_design -> execute_timing_closure`
  - `design_ip -> run_simulation`
  - `design_block_design -> run_simulation`
- PM 已确认以下边界继续保持不变：
  - companion payload 不上提为正式 public/schema
  - public event 的 transition / coverage 字段继续保持语义冻结
  - `timing_closure` / `ila_debug` 继续保持 draft/internal 方法定位
  - confirmation-first 路径不因实现已存在而默认放宽为 auto-execute
- phase-2 后续执行分流：
  - 一条线进入阶段性收口 / 发布准备
  - 一条线将 phase-3 候选与 backlog 从 phase-2 切出
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE2_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`
  - `docs/pm/V2_PHASE2_KICKOFF.md`

### 2026-04-07 v2 phase-3 第一主线 checkpoint 正式收口
- 已收到并完成 phase-3 第一主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第一主线已完成阶段性收口
  - 当前正式冻结的是 `topology-aware coverage proof` 第一主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 companion / provenance 的 public/schema freeze 面
- phase-3 第一主线当前正式完成的能力集合包括：
  - toolchain 侧 topology-aware coverage proof 增强
  - orchestration 对 topology-aware proof 的正式消费
  - 多 testbench / oracle / stimulus 的最小稳定内部策略
  - public event transition / coverage 的小范围显式 schema freeze
- 当前 freeze-now 子集正式接受为：
  - `coverage_scope`
  - `coverage_assessment_ref`
  - `used_testbench_ref`
  - `trigger_kind`
  - `follow_up_class`
  - `trigger_ref`
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `block_design_refs`
  - `interface_surface_refs`
  - `functional_surface_refs`
  - `system_scope_notes`
  - `oracle_hints`
  - `stimulus_hints`
  - `coverage_gap_analysis`
  - `target_alignment_hints`
  - 多 candidate arbitration trace / ranking provenance
- PM 当前建议的下一条 phase-3 主线：
  - user-authored oracle / stimulus contract validation
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第二主线 checkpoint 正式收口
- 已收到并完成 phase-3 第二主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第二主线已完成阶段性收口
  - 当前正式冻结的是 `user-authored oracle / stimulus contract validation` 第二主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 contract / provenance 的 public/schema freeze 面
- phase-3 第二主线当前正式完成的能力集合包括：
  - contract validation 架构边界冻结
  - adapter 侧最小 contract validation 结果模型
  - orchestration 对 contract validation 的正式消费
  - contract-aware 的多 testbench / oracle / stimulus 最小稳定策略
  - public schema review，并确认本轮不扩大 public schema
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `contract_kind`
  - `contract_source`
  - `contract_scope`
  - `binding_mode`
  - `validation_status`
  - `validation_basis_ref`
  - `validation_gap_codes`
  - `oracle_contract_validation_ref`
  - `stimulus_contract_validation_ref`
  - `contract_validation_refs`
  - `contract_validations`
  - `contract_validations_by_ref`
  - contract derivation / parser trace
  - file-format-specific contract metadata
  - `oracle_hints`
  - `stimulus_hints`
- PM 当前建议的下一条 phase-3 主线：
  - user-authored oracle / stimulus 内容级 semantic validation
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_SECONDLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第三主线 checkpoint 正式收口
- 已收到并完成 phase-3 第三主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第三主线已完成阶段性收口
  - 当前正式冻结的是 `user-authored oracle / stimulus 内容级 semantic validation` 第三主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 semantic / provenance 的 public/schema freeze 面
- phase-3 第三主线当前正式完成的能力集合包括：
  - semantic validation 架构边界冻结
  - adapter 侧最小 semantic validation 结果模型
  - orchestration 对 semantic validation 的正式消费
  - semantic-aware 的多 testbench / oracle / stimulus 最小稳定策略
  - public schema review，并确认本轮不扩大 public schema
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `oracle_semantic_class`
  - `oracle_observation_scope`
  - `oracle_strictness`
  - `stimulus_semantic_class`
  - `stimulus_drive_scope`
  - `stimulus_determinism`
  - `semantic_validation_status`
  - `semantic_basis_ref`
  - `semantic_gap_codes`
  - parser AST / IR
  - raw diagnostics
  - normalization trace
  - file-format-specific parser metadata
  - semantic derivation / normalization provenance
  - semantic-aware multi candidate arbitration trace / ranking provenance
- PM 当前建议的下一条 phase-3 主线：
  - user-authored oracle / stimulus authored-content referent freeze
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_THIRDLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第四主线 checkpoint 正式收口
- 已收到并完成 phase-3 第四主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第四主线已完成阶段性收口
  - 当前正式冻结的是 `user-authored oracle / stimulus authored-content referent freeze` 第四主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 referent / provenance 的 public/schema freeze 面
- phase-3 第四主线当前正式完成的能力集合包括：
  - authored-content referent freeze 架构边界冻结
  - adapter 侧最小 referent normalization 结果模型
  - orchestration 对 referent freeze 的正式消费
  - referent-aware 的多 testbench / oracle / stimulus 最小稳定策略
  - public schema review，并确认本轮不扩大 public schema
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `referent_kind`
  - `referent_origin`
  - `referent_scope`
  - `referent_surface_refs`
  - `referent_reuse_mode`
  - `referent_stability`
  - `referent_basis_ref`
  - `referent_gap_codes`
  - `referent_refs`
  - `authored_content_referents`
  - `authored_content_referents_by_ref`
  - `oracle_referent_ref`
  - `stimulus_referent_ref`
  - referent derivation / normalization trace
  - referent merge / ranking provenance
  - file-format-specific referent metadata
- PM 当前建议的下一条 phase-3 主线：
  - authored-content refs public referent freeze review
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_FOURTHLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第五主线 checkpoint 正式收口
- 已收到并完成 phase-3 第五主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第五主线已完成阶段性收口
  - 当前正式冻结的是 `authored-content refs public referent freeze review` 第五主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 authored-content ref / referent provenance 的 public/schema freeze 面
- phase-3 第五主线当前正式完成的能力集合包括：
  - public referent freeze review 架构边界冻结
  - `expected_behavior_ref` / `stimulus_mapping_ref` 脱离 semantic-freeze 的准入条件冻结
  - future explicit public schema execution 的最小候选子集冻结
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `referent_origin`
  - `referent_basis_ref`
  - `referent_gap_codes`
  - referent provenance 的细粒度公开路径
  - normalization / merge / ranking trace
  - parser / adapter diagnostics
  - file-format-specific referent metadata
- 当前已冻结为下一步 explicit public schema execution 唯一候选子集：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- PM 当前建议的下一条 phase-3 主线：
  - authored-content refs candidate subset explicit public schema execution
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_FIFTHLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第六主线 checkpoint 正式收口
- 已收到并完成 phase-3 第六主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第六主线已完成阶段性收口
  - 当前正式冻结的是 `authored-content refs candidate subset explicit public schema execution` 第六主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 authored-content ref / referent provenance 的 public/schema freeze 面
- phase-3 第六主线当前正式完成的能力集合包括：
  - authored-content refs 候选子集的最小 explicit public schema 落地
  - `expected_behavior_ref` / `stimulus_mapping_ref` 继续保持 semantic-freeze 的边界确认
  - `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续保持 companion / internal 的边界确认
- 当前已正式进入 public schema：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `referent_origin`
  - `referent_basis_ref`
  - `referent_gap_codes`
  - referent provenance 的细粒度公开路径
  - normalization / merge / ranking trace
  - parser / adapter diagnostics
  - file-format-specific referent metadata
- PM 当前建议的下一条 phase-3 主线：
  - authored-content referent candidate subset value-set / presence-rule freeze
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_SIXTHLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 phase-3 第七主线 checkpoint 正式收口
- 已收到并完成 phase-3 第七主线的 PM 收口。
- PM 已正式确认：
  - phase-3 第七主线已完成阶段性收口
  - 当前正式冻结的是 `authored-content referent candidate subset value-set / presence-rule freeze` 第七主线能力集合
  - 当前不继续扩大 public MCP surface
  - 当前不继续扩大 authored-content ref / referent provenance 的 public/schema freeze 面
- phase-3 第七主线当前正式完成的能力集合包括：
  - `referent_scope` / `referent_reuse_mode` / `referent_stability` 的 value-set freeze 落地
  - 这三个字段继续保持 optional 的 presence-rule 边界确认
  - `expected_behavior_ref` / `stimulus_mapping_ref` 继续保持 semantic-freeze 的边界确认
  - `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续保持 companion / internal 的边界确认
- 当前已正式进入 public schema 且完成 value-set freeze：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `referent_origin`
  - `referent_basis_ref`
  - `referent_gap_codes`
  - referent provenance 的细粒度公开路径
  - normalization / merge / ranking trace
  - parser / adapter diagnostics
  - file-format-specific referent metadata
- PM 当前建议的下一条 phase-3 主线：
  - authored-content referent candidate subset event-type-specific presence-rule freeze
- 已新增 PM 收口文档：
  - `docs/pm/V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

### 2026-04-07 v2 整体正式收口
- 已收到并完成 v2 phase-3 第八主线的实现结果复核。
- PM 已正式确认：
  - `v2` 已整体完成
  - 当前已达到可收口、可冻结、可进入发布准备与后续维护阶段的状态
- v2 当前正式完成范围包括：
  - v2 phase-1 public workflow 方法面冻结
  - v2 phase-2 capability checkpoint 冻结
  - v2 phase-3 从 topology-aware proof 到 contract / semantic / referent，再到 public schema 值域与 event-type-specific presence freeze 的完整收敛链条
- 当前已正式进入 public schema 的关键字段包括：
  - `coverage_scope`
  - `coverage_assessment_ref`
  - `used_testbench_ref`
  - `trigger_kind`
  - `follow_up_class`
  - `trigger_ref`
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- 当前继续保持 semantic-freeze：
  - `expected_behavior_ref`
  - `stimulus_mapping_ref`
- 当前继续保持 companion / internal：
  - `referent_origin`
  - `referent_basis_ref`
  - `referent_gap_codes`
  - 以及更细粒度 contract / semantic / referent provenance
- 上述未公开部分正式转入 post-v2 backlog，不阻塞 v2 完成判定。
- 已新增 PM 收口文档：
  - `docs/pm/V2_FINAL_COMPLETION_MEMO.md`
- 已更新：
  - `docs/pm/README.md`

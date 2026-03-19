# 阶段 G 工具链 smoke 完成汇报

### 角色
工具链适配工程师

### 本次任务
执行 FPGA MCP v1 联调阶段 G 中“工具执行、报告解析和错误映射”部分的发布前 smoke：抽查 `read_timing_summary`、`read_utilization_summary`、一次工具执行失败到标准错误映射、`report_paths`、`artifact_paths`，确认真实 timing parser 修复后无回退，并回填联调记录与缺陷单。

### 完成情况
- 已完成：
  - 抽查真实 `read_timing_summary`
  - 抽查真实 `read_utilization_summary`
  - 抽查一次工具执行失败到标准错误映射
  - 抽查 `report_paths`
  - 抽查 `artifact_paths`
  - 确认真实 timing parser 修复后无回退
  - 回填 [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - 回填 [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
- 未完成：
  - 未修复新发现的 `V1-DEFECT-006`，本轮仅完成 smoke 与登记

### 交付物
- 文档：
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [V1_STAGE_G_TOOLCHAIN_SMOKE_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_STAGE_G_TOOLCHAIN_SMOKE_REPORT.md)
- 文件：
  - 无代码改动
- Schema / 接口 / 协议：
  - 未新增 schema
  - 未修改 MCP / orchestration / session 冻结协议

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
- 对应的交接文档：
  - [VIVADO_TOOLCHAIN_ADAPTER_V1.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md)
- 已覆盖的要求：
  - `read_timing_summary`
  - `read_utilization_summary`
  - 一个工具执行失败到标准错误映射
  - `report_paths`
  - `artifact_paths`
  - 真实 timing parser 修复无回退
- 尚未覆盖的要求：
  - `V1-DEFECT-006` 的修复尚未执行

### 关键决策
- 决策 1：
  - smoke 同时使用真实阶段 E 报表和受控 fake runner。真实报表用于验证 parser 与真实产物，fake runner 用于稳定抽查 `report_paths`、`artifact_paths` 和错误映射。
- 决策 2：
  - 对新发现的 utilization 解析问题先登记缺陷，不在本轮直接修复，避免把 smoke 轮次扩展成新的 parser 改造轮次。

### 风险与遗留问题
- 风险：
  - `V1-DEFECT-006` 说明真实 utilization metrics 当前不可可靠消费
- 遗留问题：
  - 需要后续修复真实 `utilization_summary.rpt` 的 2025.2 表格解析
- 需要 PM 或其他角色确认的事项：
  - 是否接受“阶段 G 本轮通过，但带一个新的非阻塞 P2 utilization 解析缺陷”这一发布前记录结论

### 对下游的直接输入
- 可直接启动的角色：
  - PM 验收线程
  - 后续工具链适配修复线程
- 建议下游先读取的文件：
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt)
- 下游实现时必须遵守的约束：
  - 不得破坏现有 MCP / orchestration / session 冻结协议
  - 若修复 `V1-DEFECT-006`，应优先收敛在 utilization parser 层

### 自评结论
需要 PM 复核后再进入下一角色

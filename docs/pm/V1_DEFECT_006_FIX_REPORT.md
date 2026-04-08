# V1-DEFECT-006 修复完成汇报

### 角色
工具链适配工程师

### 本次任务
优先处理 `V1-DEFECT-006`：复现真实 Vivado 2025.2 `utilization_summary.rpt` 数值解析错误，修正 `utilization_summary` parser，补齐回归测试，并回填缺陷单与联调执行记录。

### 完成情况
- 已完成：
  - 复现 `V1-DEFECT-006`
  - 修正 `utilization_summary` parser，使其兼容 Vivado 2025.2 真实六列表格格式
  - 保留旧四列 utilization 报表格式兼容
  - 新增 Vivado 2025.2 utilization parser 回归测试
  - 用真实报表回放和全量回归双重验证
  - 回填 [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - 回填 [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - 补充 [VIVADO_TOOLCHAIN_ADAPTER_V1.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md) 中的 parser 兼容范围说明
- 未完成：
  - `OPT-001` 未展开实施，仅保留 backlog 评估结论，不影响本轮主任务交付

### 交付物
- 文档：
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [VIVADO_TOOLCHAIN_ADAPTER_V1.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md)
  - [V1_DEFECT_006_FIX_REPORT.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_006_FIX_REPORT.md)
- 文件：
  - [report_parser.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/report_parser.py)
  - [test_toolchain_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_adapter.py)
- Schema / 接口 / 协议：
  - 未新增 schema
  - 未修改 MCP / orchestration / session 冻结协议

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [V1_DEFECT_006_UTILIZATION_PARSER_HANDOFF.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_006_UTILIZATION_PARSER_HANDOFF.md)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [VIVADO_TOOLCHAIN_ADAPTER_V1.md](/D:/ai_playgraund/vivado_mcp/docs/toolchain/VIVADO_TOOLCHAIN_ADAPTER_V1.md)
- 已覆盖的要求：
  - 真实报表复现
  - parser 修复
  - 回归测试补齐
  - 真实报表与自动化测试双重验证
  - 缺陷单与联调记录回填
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - utilization parser 不再依赖单一正则假定旧四列格式，改为按表格列数解析，兼容旧四列和 Vivado 2025.2 六列表格
- 决策 2：
  - 对真实报表中的 `Util%` 值 `<0.01` 做数值归一化，落成 `0.01`，保证结构化输出可直接用于自动化消费

### 如何复现 `V1-DEFECT-006`
- 读取真实报表 [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt)
- 执行：
  - `VivadoReportParser().parse_utilization_summary(report_path)`
- 修复前现象：
  - 真实报表可见 `Slice LUTs = 1 / 53200 / <0.01`
  - parser 返回 `lut={'used': 1, 'available': 0, 'utilization_pct': 0.0}`
  - `ff`、`bram_36`、`bram_18` 也有同类偏差

### 如何修正 parser
- 将 utilization 解析从“固定旧格式正则”改为“按表格列数分支解析”
- 支持：
  - 旧四列格式：`| Name | Used | Available | Util% |`
  - Vivado 2025.2 六列表格：`| Name | Used | Fixed | Prohibited | Available | Util% |`
- 新增 `Util%` token 归一化：
  - `<0.01` 解析为 `0.01`
- 补充 `DSPs -> dsp` 的别名映射
- 保持旧格式 fake report 与既有适配测试兼容

### 新增了哪些测试
- 在 [test_toolchain_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_adapter.py) 新增：
  - `test_utilization_summary_parser_supports_vivado_2025_2_table_format`
- 断言覆盖：
  - `lut.used == 1`
  - `lut.available == 53200`
  - `lut.utilization_pct == 0.01`
  - `ff.available == 106400`
  - `bram_36.available == 140`
  - `bram_18.available == 280`
  - `dsp.available == 220`

### 验证命令和结果
- 真实报表回放：
  - `$env:PYTHONPATH='src'; @' ... VivadoReportParser().parse_utilization_summary(real_report) ... '@ | python -`
  - 结果：
    - `lut={'used': 1, 'available': 53200, 'utilization_pct': 0.01}`
    - `ff={'used': 1, 'available': 106400, 'utilization_pct': 0.01}`
    - `bram_36={'used': 0, 'available': 140, 'utilization_pct': 0.0}`
    - `bram_18={'used': 0, 'available': 280, 'utilization_pct': 0.0}`
    - `dsp={'used': 0, 'available': 220, 'utilization_pct': 0.0}`
- 定向测试：
  - `$env:PYTHONPATH='src'; python -m unittest tests.test_toolchain_adapter -v`
  - 结果：11 项全部通过
- 全量回归：
  - `$env:PYTHONPATH='src'; python -m unittest discover -s tests -p "test_*.py" -v`
  - 结果：44 项全部通过

### 风险与遗留问题
- 风险：
  - 如果后续 Vivado 再次调整 `utilization_summary.rpt` 的表头列数或命名，parser 仍可能需要追加兼容分支
- 遗留问题：
  - `OPT-001` 仍在 backlog，未在本轮展开
- 需要 PM 或其他角色确认的事项：
  - 无

### 对下游的直接输入
- 可直接启动的角色：
  - PM 验收线程
- 建议下游先读取的文件：
  - [report_parser.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/report_parser.py)
  - [test_toolchain_adapter.py](/D:/ai_playgraund/vivado_mcp/tests/test_toolchain_adapter.py)
  - [V1_DEFECT_LIST.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_DEFECT_LIST.md)
  - [V1_INTEGRATION_EXECUTION_LOG.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V1_INTEGRATION_EXECUTION_LOG.md)
- 下游实现时必须遵守的约束：
  - 不得把本次 parser 修复扩展为新的 MCP 方法或协议字段
  - 不得改动 `requires_user_input`、`VisibleStep`、`TaskStage` 的冻结语义

### 自评结论
需要 PM 复核后再进入下一角色

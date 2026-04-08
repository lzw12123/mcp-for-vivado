# V1-DEFECT-006 交接文档

## 标题
Vivado 2025.2 真实 `utilization_summary.rpt` 解析成功但数值错误

## 缺陷编号
- `V1-DEFECT-006`

## 严重级别
- `P2`

## 当前状态
- `open`

## 背景
阶段 G 的工具链 smoke 中，`read_utilization_summary` 在真实 Vivado 2025.2 报表下虽然返回 `success=true`，但部分数值解析错误。

## 已确认现象
真实报表：
- [utilization_summary.rpt](/D:/ai_playgraund/vivado_mcp/.tmp_phase_e_gui_validation/3f2408d2/demo_project/reports/utilization_summary.rpt)

当前 parser 返回示例：
- `lut.used = 1`
- `lut.available = 0`
- `lut.utilization_pct = 0.0`

但真实报表中可见：
- `Slice LUTs = 1 / 53200 / <0.01`

也就是说，`available` 和部分 `utilization_pct` 解析错误。

## 已确认定位
- [report_parser.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/report_parser.py)
  - `parse_utilization_summary()`

## 影响
- 不阻塞当前版本发布
- 但会影响真实 utilization metrics 的自动化消费精度
- 会影响后续用户对资源摘要的信任度

## 目标
- 修正 `parse_utilization_summary()`，使其兼容 Vivado 2025.2 真实 utilization 报表格式
- 保持旧格式兼容

## 不允许破坏的范围
- 不修改 MCP 方法注册
- 不修改 orchestration 冻结协议
- 不修改 session / visible step 语义
- 仅在 parser 与相关测试层面收敛

## 建议实施方向
1. 先针对真实报表建立回归样例
2. 让 parser 优先按 2025.2 的真实 utilization 表格结构提取：
   - `used`
   - `available`
   - `utilization_pct`
3. 继续兼容旧版简单文本格式
4. 为：
   - `lut`
   - `ff`
   - `bram_36`
   - `bram_18`
   - `dsp`
   提供明确断言

## 验收标准
1. 真实 `utilization_summary.rpt` 下，关键资源项提取正确
2. `read_utilization_summary` 仍返回结构化结果，且不改接口外壳
3. `tests/test_toolchain_adapter.py` 增加真实格式回归测试
4. 全量回归继续通过

## 建议责任角色
- 工具链适配工程师

## 完成后必须提交
- parser 改动
- 新增或更新的回归测试
- 修复前后结果对比
- 缺陷单状态更新
- 按 [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md) 输出统一汇报


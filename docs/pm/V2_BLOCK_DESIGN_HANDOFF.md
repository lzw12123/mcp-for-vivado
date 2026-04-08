# FPGA MCP v2 交接文档：AI 设计 Block Design

## 1. 目标
- 为 v2 增加“AI 自动创建、编辑、验证和维护 Block Design”的能力。
- 目标是让 AI 能基于工程目标和上下文完成系统级连接，而不是只暴露零散 BD 命令。

## 2. 目标能力
- 创建 / 打开 / 保存 / 验证 Block Design。
- 搜索、添加和删除 IP。
- 连接接口、引脚、时钟、复位。
- 自动分配地址。
- 导出 wrapper。
- 根据工程上下文自动设置常用 IP 参数。

## 3. P0 范围
- 创建空 BD。
- 加入常用 IP：
  - Zynq PS / MPSoC
  - AXI GPIO
  - AXI UART
  - BRAM Controller
  - Clocking Wizard
  - Processor System Reset
  - AXI Interconnect / SmartConnect
- 自动完成基础连线和地址分配。
- validate 并生成 wrapper。

## 4. P1 范围
- 基于项目上下文自动设置 IP 参数。
- 识别时钟/复位/地址冲突并自动修正候选。
- 支持更复杂的 AXI / DMA / CDC / Stream 场景。

## 5. 非目标
- 不在首轮覆盖全部板卡模板。
- 不在首轮支持极复杂视频/DDR/PCIe 系统的完全自动搭建。

## 6. 验收标准
- AI 能在空工程中创建一个基础 BD 并通过 validate。
- AI 能根据用户目标加入指定 IP 并自动连线。
- AI 能输出参数设置理由和关键假设。

## 7. 建议责任角色
- 工具链适配工程师
- Vivado GUI 会话工程师
- 流程与编排工程师
- MCP 接口实现角色

## 8. 交付要求
- BD MCP 能力清单
- AI 参数推导策略
- GUI 可视步骤定义
- 最小 E2E 样例工程

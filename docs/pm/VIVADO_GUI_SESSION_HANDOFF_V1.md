# Vivado GUI 会话工程师交接文档 v1

## 交接目的
本文档用于向 Vivado GUI 会话工程师线程正式交接 v1 阶段的会话启动、会话探活、会话绑定和可视步骤切换工作。

本次交接聚焦：
- Vivado GUI 会话启动
- 会话绑定与复用
- 会话探活与回收
- 可视步骤到 GUI 上下文的映射
- GUI 可视降级语义

## 背景
产品约束已经冻结：
- 产品入口只有 MCP
- 不做自研桌面 GUI
- Vivado 相关流程必须拉起 Vivado GUI
- 关键步骤必须让 Vivado GUI 显示对应上下文
- v1 的“可视过程感”是产品要求，不是可选增强项

你负责的是“让用户看到 AI 正在做到哪一步”，但不负责整体任务状态机和具体工具命令解析。

## 上游输入
开始实施前，必须先阅读：
- [FPGA_MCP_V1_ARCHITECTURE.md](D:\ai_playgraund\vivado_mcp\docs\architecture\FPGA_MCP_V1_ARCHITECTURE.md)
- [V1_ORCHESTRATION_SPEC.md](D:\ai_playgraund\vivado_mcp\docs\orchestration\V1_ORCHESTRATION_SPEC.md)
- [README.md](D:\ai_playgraund\vivado_mcp\docs\pm\README.md)

## 角色边界
Vivado GUI 会话工程师负责：
- 拉起 Vivado GUI
- 识别和绑定已有会话
- 判断会话是否可复用
- 执行会话探活
- 将可视步骤映射到具体 GUI 上下文
- 在 GUI 操作失败时返回降级结果

Vivado GUI 会话工程师不负责：
- 工具链发现逻辑
- MCP 接口层
- 任务状态机定义
- PM 范围决策

## v1 必做范围
### 1. 会话启动
必须支持：
- 基于指定工具链版本拉起 Vivado GUI
- 支持 Windows 与 Ubuntu
- 在正常情况下不弹多余控制台窗口

### 2. 会话绑定与复用
必须支持：
- 将 workspace 绑定到一个主 Vivado 会话
- 在满足条件时复用会话
- 在不满足条件时拒绝复用并要求重建

复用条件至少包括：
- workspace 一致
- toolchain 一致
- 进程存活
- 会话健康

### 3. 会话探活与状态
必须支持以下状态：
- `starting`
- `ready`
- `busy`
- `degraded`
- `lost`
- `closing`
- `closed`

### 4. 可视步骤切换
v1 必须支持以下标准步骤：
- `project_opened`
- `sources_updated`
- `constraints_updated`
- `synthesis_completed`
- `implementation_completed`
- `timing_report_opened`

保留但不要求 v1 完整实现：
- `block_design_opened`
- `simulation_result_opened`

### 5. 可视降级
必须支持：
- 后端主任务成功，但 GUI 上下文切换失败时，返回可视降级
- 不得把 GUI 切换失败直接误判为主任务失败

## 可视步骤映射要求
### `project_opened`
目标：
- 显示工程已打开的主界面
- 优先显示 Project / Sources 主视图

### `sources_updated`
目标：
- 显示 Sources 视图或目标源文件上下文

### `constraints_updated`
目标：
- 显示约束视图或目标 XDC 上下文

### `synthesis_completed`
目标：
- 显示 Synthesized Design 或综合报告相关上下文

### `implementation_completed`
目标：
- 显示 Implemented Design、Device 或 Timing 上下文

### `timing_report_opened`
目标：
- 显示 Timing Summary 或 Timing Report

## v1 不要求范围
- 仿真波形完整流程
- Block Design 的全操作覆盖
- 像素级 / 点击级 GUI 自动回放
- 所有中间步骤的可视化同步

## 实现要求
### 会话管理
请明确：
- 如何识别一个 Vivado GUI 会话
- 如何判断它归属于哪个 workspace / 工程
- 如何判断会话是否健康
- 如何判断会话是否 lost

### 上下文切换
请明确：
- 每个 visible step 的目标 GUI 上下文
- 切换失败的判定条件
- 超时规则
- 如何将失败映射为 `visibility_error`

### 版本差异
请明确：
- 2018.3 与 2020.2+ 的 GUI 差异如何处理
- 是否采用按版本映射表
- 不同版本无法精确对齐时如何降级

### OS 差异
请明确：
- Windows 下如何保证无多余控制台窗口
- Ubuntu 下如何保证 GUI 正常启动
- 两边的会话探活机制是否不同

## 输出物要求
本角色至少应交付：
- 会话管理说明文档
- 会话状态机实现
- visible step 到 GUI 上下文的映射表或实现
- GUI 降级处理说明
- 必要的验证结果

## 验收标准
PM 将按以下标准验收：
1. 是否能可靠拉起和识别 Vivado GUI 会话。
2. 是否能支撑 workspace 级会话绑定与复用。
3. 是否为 v1 必做 visible step 提供清晰映射。
4. 是否正确实现 `degraded` / `lost` 语义。
5. 是否不会把 GUI 失败误判成主任务失败。

## 风险提醒
- 不同版本 GUI 结构可能不同
- GUI 可操作性可能低于后端执行稳定性
- 会话复用不当会造成上下文污染
- Windows 和 Ubuntu 的窗口行为差异会影响探活与切换

## 完成汇报要求
当你认为本角色任务完成时，必须同时提交一份完成汇报。

要求：
- 使用模板 [ROLE_COMPLETION_REPORT_TEMPLATE.md](D:\ai_playgraund\vivado_mcp\docs\pm\ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 汇报中必须列出改动的文件与文档
- 汇报中必须说明哪些 visible step 已完成，哪些仍是预留
- 汇报中必须说明是否存在 GUI 降级风险
- 汇报中必须明确是否可进入下一角色

## 交接结论
请 Vivado GUI 会话工程师线程基于本文档，完成 v1 范围内的会话启动、会话绑定、探活和关键步骤可视上下文切换能力，并在完成后提交统一汇报供 PM 线程验收。

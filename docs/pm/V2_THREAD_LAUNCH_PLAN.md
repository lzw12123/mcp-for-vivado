# FPGA MCP v2 第一批线程启动方案

## 1. 启动原则
- v2 不适合一开始全角色同时开工。
- 应先启动“定义能力边界和底层适配能力”的线程，再启动上层编排与 MCP 暴露。
- 第一批线程应优先覆盖：
  - AI 设计 IP 核
  - AI 设计 Block Design
  - AI 参数推导

## 2. 第一批建议启动线程
### 2.1 系统架构师线程
- 目标：
  - 定义 v2 统一上下文模型
  - 定义 AI 自动设计闭环的输入输出契约
  - 定义“自动执行”和“需要用户确认”的边界
- 必读文档：
  - `docs/pm/V2_PLANNING_OUTLINE.md`
  - `docs/pm/V2_AI_PARAMETER_INFERENCE_HANDOFF.md`
  - `docs/pm/V2_TIMING_CLOSURE_HANDOFF.md`

### 2.2 工具链适配工程师线程
- 目标：
  - 实现 IP / BD / 仿真 / ILA / timing closure 的底层适配能力
  - 优先从 IP 设计和 Block Design 基础闭环开始
- 必读文档：
  - `docs/pm/V2_IP_DESIGN_HANDOFF.md`
  - `docs/pm/V2_BLOCK_DESIGN_HANDOFF.md`
  - `docs/pm/V2_SIMULATION_HANDOFF.md`
  - `docs/pm/V2_ILA_DEBUG_HANDOFF.md`
  - `docs/pm/V2_TIMING_CLOSURE_HANDOFF.md`

### 2.3 Vivado GUI 会话工程师线程
- 目标：
  - 定义并实现 v2 新增能力的 GUI 可视步骤
  - 重点覆盖 BD、仿真、ILA 的 GUI 上下文切换
- 必读文档：
  - `docs/pm/V2_BLOCK_DESIGN_HANDOFF.md`
  - `docs/pm/V2_SIMULATION_HANDOFF.md`
  - `docs/pm/V2_ILA_DEBUG_HANDOFF.md`

## 3. 第二批建议启动线程
### 3.1 流程与编排工程师线程
- 前提：
  - 第一批线程至少完成架构边界和底层能力草案
- 目标：
  - 把自动设计、自动仿真、自动时序收敛扩展成任务状态机
  - 定义多轮自动闭环任务模型

### 3.2 MCP 接口实现角色
- 前提：
  - orchestration 与 adapter 接口已稳定
- 目标：
  - 暴露 v2 MCP 方法
  - 处理 requires_user_input / 自动执行 / 高风险确认边界

## 4. 当前最合理的启动顺序
1. 系统架构师线程
2. 工具链适配工程师线程
3. Vivado GUI 会话工程师线程
4. 流程与编排工程师线程
5. MCP 接口实现角色

## 5. 各线程本轮优先级
### 系统架构师
- P0：统一自动闭环边界
- P1：高风险动作确认机制

### 工具链适配工程师
- P0：AI 设计 IP 核最小闭环
- P0：Block Design 最小闭环
- P1：仿真与 ILA 基础适配

### Vivado GUI 会话工程师
- P0：BD GUI 可视步骤
- P0：仿真 GUI 可视步骤
- P1：ILA GUI 可视步骤

## 6. 完成后统一要求
- 各角色完成后，仍必须使用：
  - `docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md`
- 用户把汇报原文贴回 PM 线程，由 PM 做统一验收。

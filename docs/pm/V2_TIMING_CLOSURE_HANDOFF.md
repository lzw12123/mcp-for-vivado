# FPGA MCP v2 交接文档：AI 自动时序分析与约束收敛

## 1. 目标
- 为 v2 增加“AI 自动时序分析、约束生成、自动调整与收敛”的能力。
- 目标不是只读取 timing report，而是形成最小自动闭环：
  - 读取时序结果
  - 识别关键路径与约束问题
  - 生成或修改约束
  - 必要时建议或修改设计结构
  - 重跑综合 / 实现
  - 对比前后结果

## 2. 背景
- v1 已支持：
  - `add_constraints`
  - `run_synthesis`
  - `run_implementation`
  - `read_timing_summary`
  - timing GUI 上下文展示
- v1 不支持：
  - AI 自动决定该添加什么时序约束
  - AI 自动修改 XDC 并回写工程
  - AI 自动执行“分析 -> 调整 -> 重跑 -> 对比”的闭环

## 3. v2 目标能力
### 3.1 时序分析
- AI 能读取并理解：
  - timing summary
  - worst paths
  - clock interaction
  - 关键时钟与约束覆盖情况
- AI 至少应识别：
  - 未约束时钟
  - I/O delay 缺失
  - false path / max delay / multicycle 的候选场景
  - setup / hold 风险
  - 关键路径热点

### 3.2 约束生成
- AI 能根据工程目标生成或修改以下约束：
  - `create_clock`
  - `create_generated_clock`
  - `set_input_delay`
  - `set_output_delay`
  - `set_false_path`
  - `set_max_delay`
  - `set_min_delay`
  - `set_multicycle_path`
  - `set_clock_groups`
  - `set_clock_uncertainty`
- AI 必须输出：
  - 约束内容
  - 生成原因
  - 风险说明
  - 应用前后预期变化

### 3.3 自动调整
- AI 可以在约束层先做收敛尝试。
- 当判断问题不只是约束缺失，而是结构性瓶颈时，AI 可提出或执行以下调整：
  - 寄存器打拍
  - pipeline 建议
  - 时钟域分组建议
  - 接口握手路径优化建议
  - 资源与时序折中建议

### 3.4 自动闭环
- AI 应支持一轮或多轮自动闭环：
  1. 分析当前时序
  2. 生成约束或调整方案
  3. 应用变更
  4. 重跑综合 / 实现
  5. 对比 WNS / TNS / violation 数量
  6. 输出是否改进、是否继续

## 4. 产品要求
- AI 不能盲目乱改约束，必须给出理由。
- AI 改约束时必须保留可审计性：
  - 改了什么
  - 为什么改
  - 改后结果怎样
- 对高风险约束类型应有更严格策略：
  - `set_false_path`
  - `set_multicycle_path`
  - `set_clock_groups`
- 这类约束默认应输出更明确的解释，必要时要求用户确认。

## 5. 范围建议
### P0
- 读取 timing summary / worst paths
- AI 识别未约束时钟与基础约束缺失
- AI 生成基础时钟与 I/O 约束
- AI 自动执行一轮“加约束 -> 重跑 -> 对比”

### P1
- AI 识别 clock interaction / CDC 风险
- AI 生成 false path / max delay / multicycle 候选建议
- AI 输出结构调整建议并支持部分自动化修改

### P2
- 多轮自动收敛策略
- 基于仿真和 ILA 结果反向驱动时序/结构调整
- 收敛策略模板库与项目类型特化

## 6. 验收标准
- AI 能识别一个最小未约束时钟场景，并自动补齐 `create_clock`。
- AI 能识别一个 I/O 时序约束缺失场景，并自动补齐 input/output delay。
- AI 能对一次时序失败做自动分析、应用修正、重跑，并输出前后对比。
- AI 生成的约束具备可解释性，不是只写结果。

## 7. 依赖角色
- 系统架构师
  - 定义自动闭环控制边界、风险约束和确认策略
- 工具链适配工程师
  - 提供 timing / clock / report / constraint 的底层适配能力
- 流程与编排工程师
  - 扩展闭环任务模型与多轮执行状态机
- MCP 接口实现角色
  - 暴露 timing closure 相关方法
- QA / 联调角色
  - 提供时序失败工程样本与回归矩阵

## 8. 注意事项
- 这条能力应被视为 v2 的核心高级能力之一。
- 它不应只作为“报告阅读增强”，而应作为“自动收敛工作流”设计。
- 与 Block Design、仿真、ILA 的联动必须保留接口空间。

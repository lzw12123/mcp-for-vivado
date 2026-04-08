# FPGA MCP 产品经理说明

## 线程范围
本线程仅负责产品经理工作。

职责：
- 维护产品范围和优先级
- 将需求细化为 epic、feature 和验收标准
- 管理版本策略和平台支持策略
- 定义多 AI 线程之间的任务边界和交接规则

本线程不负责：
- 直接编码实现
- 底层适配器编码
- GUI 组件编码
- 详细测试脚本编写

## 产品定位
该产品不只是一个 MCP Server 包装层。

目标形态：
- 本地 MCP Server
- 核心执行服务
- Vivado GUI 作为 Vivado 相关任务的可视工作界面

价值主张：
- 提供一个以 MCP 为唯一入口、面向 AI 驱动开发的 FPGA 工作平台
- 在 Vivado 相关流程中，以 Vivado GUI 作为用户可见的执行承载界面
- 将 Vivado、Vitis、Vitis HLS 和 Ubuntu PetaLinux 流程统一到同一个产品中

## 核心能力域
1. Vivado 工程域
2. Vivado 设计域
3. Vitis 嵌入式域
4. Vitis HLS 域
5. Ubuntu PetaLinux 域
6. MCP 编排与任务执行域
7. 工具链发现与版本治理域

## 已确认关键需求
- 支持 Windows 和 Ubuntu
- 支持 Vivado 2018.3 及以上版本
- 自动发现已安装的 Vivado 版本
- 首次使用时询问开发者要使用哪个版本
- 仅提供 MCP-first 使用方式
- 不需要自研桌面 GUI
- 正常使用过程中不显示 cmd/terminal 窗口
- 当 AI 调用 Vivado 相关 MCP 能力时，必须启动并使用 Vivado GUI
- 当 AI 执行到具有可视意义的流程步骤时，Vivado GUI 必须切换到对应页面、报告或编辑器，让用户看到当前步骤
- 支持 Vivado RTL、约束、综合、实现、时序、bitstream
- 支持仿真
- 支持 Block Design
- 支持 ARM 方向的 Vitis 嵌入式软件开发
- 支持 Vitis HLS 的代码编写、分析和产物生成
- 支持 Ubuntu PetaLinux 工程和镜像构建

## 版本策略
### 支持策略
- 最低支持的硬件流程版本：Vivado 2018.3
- 完整现代流程基线：2020.2 及以上
- 当前主要目标：由用户选择的、已安装且受支持的最新版本

### 为什么要分层支持
Vivado 2018.3 属于较老一代流程。
2020.2 及以上才是 Vivado + Vitis + HLS 能较稳定统一协作的现实基线。

### 兼容层级
- L1：工程、RTL、约束、综合、实现、时序、bitstream
- L2：仿真、BD、IP 集成
- L3：Vitis 嵌入式与 HLS
- L4：Ubuntu PetaLinux

### 预期映射
- Vivado 2018.3：L1-L2
- Vivado/Vitis 2020.2+：L1-L3
- Ubuntu + 受支持工具链：L1-L4

## 首次运行的工具链选择
这是强制性的产品行为。

流程：
1. 扫描已安装工具链
2. 规范化版本号和安装路径
3. 如果尚未固定工具链，则通过 MCP 客户端交互请求用户选择
4. 允许按 workspace 或全局维度设置默认版本
5. 持久化保存选择结果

配置优先级：
- workspace 配置
- 全局配置
- 首次交互选择结果

非功能规则：
- 不自动升级 Vivado 工程
- 不静默切换工具链版本
- 通过 MCP 可读取的配置和设置暴露版本绑定关系

## Vivado GUI 交互规则
### 基本原则
由 MCP 负责编排，由 Vivado 作为 Vivado 相关工作的可视执行界面。

### 必需行为
- MCP 可以通过 Tcl、可脚本化命令和会话控制驱动 Vivado
- Vivado 相关流程必须打开 Vivado GUI，而不能只在隐藏的 batch 模式下执行
- 当流程推进到对用户有意义的阶段时，Vivado GUI 应直接显示该阶段对应的界面
- 用户无需手动导航，也能看到流程正在进行的 GUI 上下文

### 步骤可视化示例
- 创建或打开工程：显示已打开的 Vivado 工程
- RTL / 源文件管理：按需显示 Sources 视图或打开的源文件
- 约束处理：显示约束文件或时序约束相关界面
- 综合完成：打开综合后设计或相关报告视图
- 实现完成：打开实现后设计、器件或时序相关界面
- 时序分析：显示 timing report、timing summary 或路径相关上下文
- Block Design 操作：打开当前设计对应的 Block Design 编辑器
- 仿真操作：按需打开波形或仿真结果相关界面

### 无控制台要求
Windows：
- 由 MCP 拉起的流程不得弹出无关控制台窗口
- Vivado GUI 可以按预期显示
- 后台辅助进程应保持隐藏

Ubuntu：
- 由 MCP 拉起的流程不应依赖用户手工管理终端窗口
- 需要时应正常拉起 Vivado GUI
- 长时间任务的日志应通过 MCP 响应或状态事件流式返回

## HLS 产品定义
Vitis HLS 必须被视为独立产品域。

所需流程：
1. 创建 HLS 工程或组件
2. 添加 C/C++ 源文件和 testbench
3. 配置 top function 和时钟
4. 运行 C 仿真
5. 运行 C 综合
6. 分析延迟、II、接口和资源
7. 在需要时运行协同仿真
8. 导出 RTL 或打包 IP
9. 将输出集成到 Vivado 流程中

## Ubuntu PetaLinux 产品定义
在本地执行模型中，PetaLinux 仅支持 Ubuntu。

所需流程：
1. 创建工程
2. 从 XSA 导入硬件
3. 配置 kernel、rootfs 和 device tree
4. 构建镜像产物
5. 暴露生成结果和失败摘要

Windows 后续可考虑仅通过远程 Linux 执行支持。

## MVP 建议
1. MCP 会话与任务执行器
2. 工具链发现与版本选择
3. Vivado 启动与会话绑定
4. Vivado 工程生命周期
5. RTL 与约束管理
6. 综合、实现、bitstream、时序报告
7. Vivado GUI 内的可视步骤切换
8. 仿真
9. Vitis 嵌入式应用流程
10. Vitis HLS 基础流程
11. Ubuntu PetaLinux 构建流程

## 产品 Epic
1. 平台与环境层
2. 工具链发现与版本治理
3. MCP 会话与后台任务系统
4. Vivado GUI 会话控制与步骤可视化
5. Vivado 工程与构建流程
6. RTL、仿真和时序分析
7. Block Design 与 IP 集成
8. Vitis 嵌入式开发
9. Vitis HLS 设计与分析
10. Ubuntu PetaLinux 构建流程
11. 硬件下载与调试
12. 错误诊断与报告标准化

## 交接说明
当本线程后续收到请求时：
- 聚焦产品范围、优先级、UX 规则、发布规划和验收标准
- 除非被明确要求产出产品脚手架，否则避免漂移到直接实现
- 在分派工作前先参考 AI 角色分工文档

## 文档索引
- `README.md`：产品定位、约束、版本策略和 PM 工作边界
- `AI_ROLE_SPLIT.md`：多 AI 线程职责分工和交接模板
- `V1_SCOPE_AND_HANDOFF.md`：v1 范围、优先级、功能拆解、验收标准
- `SYSTEM_ARCHITECT_HANDOFF_V1.md`：面向系统架构师线程的正式交接文档
- `WORKFLOW_ORCHESTRATION_HANDOFF_V1.md`：面向流程与编排工程师线程的正式交接文档
- `TOOLCHAIN_ADAPTER_HANDOFF_V1.md`：面向工具链适配工程师线程的正式交接文档
- `VIVADO_GUI_SESSION_HANDOFF_V1.md`：面向 Vivado GUI 会话工程师线程的正式交接文档
- `V1_INTEGRATION_AND_ACCEPTANCE_PLAN.md`：v1 联调、smoke 和最终验收计划
- `V1_INTEGRATION_EXECUTION_LOG.md`：v1 联调执行日志
- `V1_DEFECT_LIST.md`：v1 联调缺陷清单
- `V1_ACCEPTANCE_SUMMARY.md`：v1 最终验收总结
- `CURRENT_PROJECT_STATUS_OVERVIEW.md`：当前项目最终状态总览
- `V2_PLANNING_OUTLINE.md`：v2 版本规划提纲
- `V2_IP_DESIGN_HANDOFF.md`：v2 AI 设计 IP 核交接文档
- `V2_BLOCK_DESIGN_HANDOFF.md`：v2 AI 设计 Block Design 交接文档
- `V2_SIMULATION_HANDOFF.md`：v2 AI 驱动仿真交接文档
- `V2_ILA_DEBUG_HANDOFF.md`：v2 AI 驱动 ILA 调试交接文档
- `V2_AI_PARAMETER_INFERENCE_HANDOFF.md`：v2 AI 参数推导交接文档
- `V2_TIMING_CLOSURE_HANDOFF.md`：v2 自动时序分析与约束收敛交接文档
- `V2_THREAD_LAUNCH_PLAN.md`：v2 第一批线程启动方案
- `V2_PHASE2_KICKOFF.md`：v2 phase-2 启动说明与当前 PM 决策
- `V2_PHASE2_CHECKPOINT_MEMO.md`：v2 phase-2 capability checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_FIRSTLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第一主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_SECONDLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第二主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_THIRDLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第三主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_FOURTHLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第四主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_FIFTHLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第五主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_SIXTHLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第六主线 checkpoint 的 PM 正式收口 memo
- `V2_PHASE3_SEVENTHLINE_CHECKPOINT_MEMO.md`：v2 phase-3 第七主线 checkpoint 的 PM 正式收口 memo
- `V2_FINAL_COMPLETION_MEMO.md`：v2 整体完成的 PM 正式收口 memo
- `V1_INTEGRATION_TASK_ASSIGNMENTS.md`：v1 联调阶段的角色任务分配
- `NEXT_ROUND_OPTIMIZATION_BACKLOG.md`：下一轮体验和工程优化 backlog
- `OPT_001_GUI_SWITCHING_SMOOTHNESS_HANDOFF.md`：下一轮 GUI 切换抖动优化交接文档
- `V1_DEFECT_006_UTILIZATION_PARSER_HANDOFF.md`：`V1-DEFECT-006` 修复交接文档
- `ROLE_COMPLETION_REPORT_TEMPLATE.md`：所有角色完成任务后必须提交的统一汇报模板

## 审阅协作规则
- 任何角色在声称“已完成”时，必须同时提交一份完成汇报
- 用户应将该汇报原文复制回本产品经理线程
- 本线程基于交付文档和完成汇报进行验收，不以口头“做完了”作为通过依据

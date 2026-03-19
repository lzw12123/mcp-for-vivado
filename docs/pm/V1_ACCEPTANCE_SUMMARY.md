# FPGA MCP v1 验收总结

## 1. 基本信息
- 版本：FPGA MCP v1
- 日期：2026-03-19
- 结论：有条件通过
- 负责人：产品经理线程

## 2. 验收范围
- 已纳入验收的能力：
  - MCP v1 方法注册、sync/async 返回壳、错误包络
  - 工具链发现与版本绑定
  - Vivado GUI 会话启动、复用、探活、可视步骤同步
  - Vivado 工程主流程：
    - `open_project`
    - `add_sources`
    - `add_constraints`
    - `run_synthesis`
    - `run_implementation`
    - `read_timing_summary`
    - `read_utilization_summary`
    - `close_project`
  - 异常路径与冻结协议：
    - `requires_user_input`
    - `validation_error`
    - `binding_error`
    - `partial_success`
    - `lost`
    - `degraded`
- 未纳入本次验收的能力：
  - `open_block_design`
  - `run_simulation`
  - 外部已存在 Vivado GUI 进程附着复用

## 3. 环境矩阵
- Windows：已验证
- Ubuntu：未完成本轮实机联调
- Vivado 版本：
  - 真实 GUI / 主流程实机验证：`2025.2`
  - 最低产品支持基线：`2018.3`

## 4. 联调结果摘要
- 阶段 A：通过
  - 单元测试与 `compileall` 基线通过
- 阶段 B：通过
  - MCP 方法清单、返回壳、`METHOD_NOT_FOUND`、参数校验通过
- 阶段 C：通过
  - 绑定与恢复路径符合冻结协议，仅支持 `set_toolchain_binding` + 重放原请求
- 阶段 D：通过
  - 主流程联调通过，`read_utilization_summary` 已贯通到 orchestration / MCP
- 阶段 E：通过
  - 6 个 mandatory visible step 在真实 Vivado GUI 中验证通过
- 阶段 F：通过
  - 异常路径与状态语义收口完成
- 阶段 G：通过
  - MCP smoke 通过
  - 工具链 smoke 通过
  - GUI smoke 通过

## 5. mandatory visible step 验收
- `project_opened`：通过，真实 GUI 可见工程上下文
- `sources_updated`：通过
- `constraints_updated`：通过
- `synthesis_completed`：通过
- `implementation_completed`：通过
- `timing_report_opened`：通过

## 6. 缺陷结论
- P0：0
- P1：0
- P2：1
- 已知未关闭问题：
  - `V1-DEFECT-006`
    - 真实 `utilization_summary.rpt` 在 Vivado 2025.2 下可读，但 parser 对部分 Available / Utilization 数值解析错误
    - 当前不阻塞发布，但会影响真实 utilization metrics 的自动化消费精度

## 7. 风险与限制
- 风险：
  - Ubuntu 尚未完成本轮实机联调，因此当前发布判断主要基于 Windows + Vivado 2025.2
  - `V1-DEFECT-006` 会影响真实 utilization metrics 的可信度
- 限制：
  - v1 不包含 Block Design 打开联动与仿真联动
  - 目前只保证“由 MCP 启动并管理”的 Vivado GUI 会话
  - 同一工程会话内仍存在 GUI 页面切换抖动体验问题，已记录为下一轮优化项 `OPT-001`

## 8. 最终判定
- 是否可发布：可发布
- 是否需要回炉：不需要
- 发布条件：
  - 以“Windows + Vivado 2025.2 已通过实机联调”作为当前发布基线
  - 在发布说明中标注：
    - `V1-DEFECT-006` 为非阻塞已知问题
    - Ubuntu 实机联调待下一轮补齐
- 下一阶段建议：
  1. 优先修复 `V1-DEFECT-006`
  2. 执行下一轮体验优化 `OPT-001`，减少 GUI 在选择工程页和工程页之间的抖动切换
  3. 补齐 Ubuntu 实机联调

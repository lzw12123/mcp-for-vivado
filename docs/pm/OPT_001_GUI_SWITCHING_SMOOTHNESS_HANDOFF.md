# OPT-001 交接文档

## 标题
Vivado GUI 工程页切换抖动优化

## 背景
在阶段 E 与阶段 G 的真实 Vivado GUI 联调中，用户观察到界面会频繁在“选择工程/欢迎页”和“Project Summary / Sources / 目标视图”之间切换。

这不是功能错误，但会明显影响用户体验，容易让客户误判为系统不稳定或在重复开关工程。

## 问题定义
当前 `SESSION_SCRIPT` 模式下，多个操作在进入目标工程前使用了统一的保守前置逻辑：

```tcl
catch {close_project}
open_project {project_path}
```

这导致在“同一 session + 同一 project + session 健康”的前提下，仍会先关闭工程，再重新打开工程。

## 已确认定位
- [vivado_adapter.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/toolchain/vivado_adapter.py)
  - `_safe_open_project_clause()`
  - `add_sources`
  - `add_constraints`
  - `run_synthesis`
  - `run_implementation`
  - `close_project`
- [runner.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/session/runner.py)
  - 当前会把 adapter 生成的 Tcl 直接注入已存在 GUI session

## 现象与影响
- `open_project` 正常打开工程后
- `add_sources`
- `add_constraints`
- `run_synthesis`
- `run_implementation`
- `read_timing_summary` 前后

用户可能看到 GUI 多次回到选择工程页，再重新进入工程页。

影响：
- 降低用户信任感
- 拉低“AI 在 GUI 中替用户操作”的自然感
- 增加联调与演示时的噪音

## 优化目标
- 在“同一 session + 同一 project + session 健康”的条件下，不再执行无条件 `close_project -> open_project`
- 仅在必要时重开工程

## 允许重开工程的场景
- session 丢失
- 当前 project 与目标 project 不一致
- GUI 状态不可恢复
- 工具链上下文变化

## 不允许破坏的冻结语义
- 不新增恢复协议字段
- 不引入 `resume_with_selection`
- 不破坏 `VisibleStep` 与 `TaskStage` 分离
- 不破坏：
  - `visibility_error`
  - `partial_success`
  - `degraded`
  - `lost`

## 建议实施方向
1. 将 `_safe_open_project_clause()` 从“无条件关再开”改成“仅在工程不匹配时重开”
2. `close_project` 走独立关闭路径，不通过“先开再关”的方式实现
3. `add_sources` / `add_constraints` / `run_synthesis` / `run_implementation` 在复用 session 时，优先只执行工程内命令与目标视图切换
4. 保持现有 smoke / phase E / phase G 脚本不变，用现有脚本验证优化效果

## 验收标准
1. 在真实 Vivado GUI 中执行以下链路时，不应再出现明显的多次回到选择工程/欢迎页：
   - `open_project -> add_sources -> add_constraints -> run_synthesis -> run_implementation -> read_timing_summary`
2. 同一 workspace 的同一主会话中，GUI 工程页切换次数显著下降
3. 阶段 E / 阶段 G 相关回归测试继续通过
4. 不新增 P0 / P1 回归缺陷

## 建议责任角色
- 工具链适配工程师
- Vivado GUI 会话工程师

## 完成后必须提交
- 代码改动
- 回归测试结果
- 真实 GUI 复验结果
- 对比优化前后的行为说明
- 按 [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md) 输出统一汇报


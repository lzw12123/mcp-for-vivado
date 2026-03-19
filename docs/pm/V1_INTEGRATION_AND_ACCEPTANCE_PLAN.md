# FPGA MCP v1 联调与验收计划

## 1. 文档目的
本文档用于定义 FPGA MCP v1 在“关键角色已全部通过 PM 验收”之后的联调、回归、smoke 测试和版本验收流程。

本文档回答四个问题：
- 联调按什么顺序推进
- 每一轮联调要验证什么
- 什么情况下可以判定 v1 可交付
- 发现问题后如何回流和重新验收

## 2. 当前前提
当前已通过 PM 验收的角色：
- 系统架构师
- 流程与编排工程师
- 工具链适配工程师
- Vivado GUI 会话工程师
- MCP 接口实现角色

当前已冻结的关键约束：
- 产品唯一入口是 MCP
- 不做自研桌面 GUI
- Vivado 相关流程必须依赖 Vivado GUI
- v1 不支持 `resume_with_selection`
- 首次工具链恢复路径固定为：
  1. `set_toolchain_binding`
  2. 调用方重放原请求
- `close_project` 是 sync
- `cancel_task` 是 sync
- `remove_project_reference` 是 async
- `open_block_design`、`run_simulation` 不属于 v1 必交付
- GUI 切换失败不得直接覆盖主任务成功结论，只能体现为 `visibility_error` / `partial_success`

## 3. 联调目标
v1 联调目标不是“继续加功能”，而是验证已经冻结的能力可以作为一个整体稳定工作。

联调阶段必须确认：
- MCP 方法入口与方法注册正确
- orchestration 能正确消费 toolchain adapter 和 session 层能力
- Vivado GUI 会被真实拉起并在 mandatory visible step 切换到对应上下文
- 同步 / 异步接口边界一致
- 结构化结果、错误包络和任务状态能稳定返回
- 首次版本选择、绑定丢失、GUI 降级、任务失败等异常路径符合约定

## 4. 联调范围
### 4.1 纳入 v1 联调的能力
- `discover_toolchains`
- `set_toolchain_binding`
- `open_project`
- `close_project`
- `add_sources`
- `add_constraints`
- `remove_project_reference`
- `run_synthesis`
- `run_implementation`
- `read_timing_summary`
- `get_task`
- `list_tasks`
- `cancel_task`
- `get_session_snapshot`

### 4.2 mandatory visible step
- `project_opened`
- `sources_updated`
- `constraints_updated`
- `synthesis_completed`
- `implementation_completed`
- `timing_report_opened`

### 4.3 不纳入 v1 发布阻塞的能力
- `open_block_design`
- `run_simulation`
- 外部手工启动 Vivado GUI 进程的附着复用
- Vitis / HLS / PetaLinux 完整工作流

## 5. 环境矩阵
### 5.1 最低联调矩阵
必须至少完成以下组合：

| OS | Vivado 版本 | 目标 |
|---|---|---|
| Windows | 2025.2 或当前本机主开发版本 | 主联调基线 |
| Windows | 2018.3 或可用的最低支持版本 | 兼容性抽样 |

### 5.2 加分矩阵
如环境允许，建议补充：

| OS | Vivado 版本 | 目标 |
|---|---|---|
| Ubuntu | 2020.2+ | 跨平台验证 |

如果没有 Ubuntu 环境，v1 仍可先按 Windows 主链路验收，但必须在验收记录里注明“Ubuntu 未实测”。

## 6. 联调阶段
### 阶段 A：静态验收
目标：确保仓库处于可测状态。

检查项：
- 单元测试通过
- `compileall` 通过
- 关键文档存在且索引可追踪
- `.gitignore` 正常
- 本地仓库状态可追踪

通过条件：
- 当前测试全绿
- 无明显缺失文件

### 阶段 B：方法级联调
目标：逐个验证 MCP 方法对 orchestration 的接线是否正确。

检查项：
- `list_methods()` 暴露集合与 v1 文档一致
- sync 方法返回 `status=ok` 或 `status=error`
- async 方法返回 `status=accepted` 或 `requires_user_input`
- `METHOD_NOT_FOUND`、参数校验错误等返回结构正确

通过条件：
- 所有 v1 方法返回壳与文档一致
- 不存在未登记的 v1 方法

### 阶段 C：绑定与恢复联调
目标：验证首次工具链选择协议。

检查项：
- 未绑定时调用 Vivado 相关 async 方法，返回 `requires_user_input`
- `candidate_toolchains` 结构符合 schema
- 调用 `set_toolchain_binding` 后，重放原请求成功
- 不出现 `resume_with_selection`

通过条件：
- 恢复路径唯一且稳定

### 阶段 D：主流程联调
目标：验证 v1 主用户路径。

主流程：
1. `discover_toolchains`
2. `set_toolchain_binding`
3. `open_project`
4. `add_sources`
5. `add_constraints`
6. `run_synthesis`
7. `run_implementation`
8. `read_timing_summary`
9. `close_project`

每一步必须确认：
- 返回壳正确
- task 记录可查询
- 结果结构完整
- GUI 会话状态合理
- mandatory visible step 已触发

通过条件：
- 主链路可完整走通
- 不出现阻塞性错误

### 阶段 E：GUI 可视联调
目标：验证“用户看得见”的产品要求。

必须验证：
- 打开工程后 Vivado GUI 可见
- `project_opened` 时 GUI 已显示工程上下文
- `sources_updated` / `constraints_updated` 时 GUI 能切到对应文件或视图
- 综合完成后 GUI 能显示综合后上下文
- 实现完成后 GUI 能显示实现后上下文
- 时序读取后 GUI 能显示 timing report 或 timing summary 相关上下文

允许范围：
- 不同 Vivado 版本下的具体停留页签可以不同
- 但必须属于该 visible step 的目标上下文范围

通过条件：
- 6 个 mandatory visible step 全部通过人工观察或日志佐证确认

### 阶段 F：异常路径联调
目标：验证失败和降级语义。

必须验证：
- 无 binding 时的 `requires_user_input`
- 无效参数时的 `validation_error`
- 工具链缺失 / binding 失效时的 `binding_error`
- GUI 切换失败时：
  - 返回 `visibility_error`
  - 主任务保持成功或降级为 `partial_success`
- 会话失活时进入 `lost`
- `close_project` 后 session 快照不再保留旧工程路径

通过条件：
- 异常路径返回结果符合文档，不出现未定义状态

### 阶段 G：发布前 smoke
目标：做一次精简但可重复的最终确认。

smoke 用例建议固定为：
1. 方法注册检查
2. 首次 binding 恢复
3. 主流程完整走通
4. GUI mandatory visible step 抽查
5. 一个错误路径抽查
6. `close_project` 后 session 快照校验

通过条件：
- smoke 全绿
- 无 P0 / P1 阻塞缺陷

## 7. 验收清单
### 7.1 功能验收
- MCP v1 方法清单与文档一致
- 主流程全部可用
- visible step 全部可见
- sync / async 边界正确
- `requires_user_input` 协议正确

### 7.2 质量验收
- 单元测试通过
- 编译检查通过
- 无已知阻塞性 crash
- 无结构化返回缺失

### 7.3 状态与错误验收
- `succeeded`
- `failed`
- `partial_success`
- `canceled`
- `requires_user_input`
- `degraded`
- `lost`

这些状态必须至少各有一条可验证样例，或在验收报告中说明未覆盖原因。

## 8. 缺陷分级
### P0
- 主流程无法走通
- MCP 方法注册错误导致关键入口不可用
- Vivado GUI 无法启动
- mandatory visible step 大面积失效
- 结构化结果缺失，调用方无法继续

处理规则：
- 直接阻塞 v1 验收

### P1
- 单个关键方法行为与文档不一致
- `close_project`、`cancel_task`、`remove_project_reference` 等冻结接口边界错误
- GUI 上下文与 visible step 不一致
- 错误分类错误，影响调用方恢复逻辑

处理规则：
- 原则上阻塞 v1 验收

### P2
- 文案错误
- 非关键日志缺失
- 某些非阻塞辅助输出不完整

处理规则：
- 可记录后进入发布后修复

## 9. 验收通过门槛
必须同时满足：
- 主联调基线环境通过
- 主流程通过
- mandatory visible step 通过
- smoke 通过
- 无 P0
- 无未豁免 P1
- 已知限制已写入验收记录

## 10. 验收输出物
联调与验收完成后，必须产出：
- 一份联调记录
- 一份缺陷清单
- 一份最终验收结论

建议文件：
- `docs/pm/V1_INTEGRATION_EXECUTION_LOG.md`
- `docs/pm/V1_DEFECT_LIST.md`
- `docs/pm/V1_ACCEPTANCE_SUMMARY.md`

## 11. 角色协作规则
- 工程角色负责修复问题
- PM 线程负责判断是否通过
- 每次修复后，必须继续使用统一汇报模板提交结果
- 未经 PM 复核，不视为“重新通过”

## 12. 下一步建议
推荐执行顺序：
1. 先完成阶段 A 到阶段 D
2. 再完成阶段 E 的人工可视验收
3. 最后执行阶段 F 和阶段 G
4. 汇总缺陷，形成最终验收结论

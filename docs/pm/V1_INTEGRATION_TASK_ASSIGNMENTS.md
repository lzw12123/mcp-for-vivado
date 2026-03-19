# FPGA MCP v1 联调任务分配

## 1. 分配原则
- 每个角色只对自己最擅长的联调域负责
- 所有角色都必须把执行结果回填到统一文档
- 发现缺陷必须同步登记到 `V1_DEFECT_LIST.md`
- 完成后必须提交统一汇报给 PM 线程复核

## 2. 当前联调阶段
- 当前阶段：阶段 B 准备启动
- PM 已完成：阶段 A 静态验收

## 3. 角色任务

### 3.1 工具链适配工程师
负责阶段 D 和阶段 F 中与 Vivado 执行结果、报告解析、错误映射相关的联调。

必须完成：
- 用真实 MCP 主流程验证：
  - `open_project`
  - `add_sources`
  - `add_constraints`
  - `run_synthesis`
  - `run_implementation`
  - `read_timing_summary`
- 验证 adapter 输出：
  - `project_summary`
  - `timing_summary`
  - `utilization_summary`
  - artifact / report 路径
- 验证错误映射：
  - license 错误
  - 工具执行失败
  - 报告缺失或解析失败

输出要求：
- 回填 `V1_INTEGRATION_EXECUTION_LOG.md`
- 如发现问题，登记 `V1_DEFECT_LIST.md`
- 提交一份统一汇报给 PM 线程

### 3.2 Vivado GUI 会话工程师
负责阶段 E 和阶段 F 中与 GUI 可视上下文、会话状态、降级语义相关的联调。

必须完成：
- 验证 6 个 mandatory visible step 的真实 GUI 表现
- 确认 GUI 启动、会话复用、会话探活行为
- 验证 `visibility_error` / `partial_success` / `degraded` / `lost`
- 验证 `close_project` 后 session 快照清理是否稳定

输出要求：
- 回填 `V1_INTEGRATION_EXECUTION_LOG.md`
- 如发现问题，登记 `V1_DEFECT_LIST.md`
- 提交一份统一汇报给 PM 线程

### 3.3 流程与编排工程师
负责阶段 B、阶段 C、阶段 F 中与任务状态、sync/async 边界、恢复协议相关的联调。

必须完成：
- 验证 sync / async 方法边界
- 验证 task state / stage / visible step 分离
- 验证 `requires_user_input` 恢复路径
- 验证 `cancel_task`、`close_project`、`remove_project_reference` 契约

输出要求：
- 回填 `V1_INTEGRATION_EXECUTION_LOG.md`
- 如发现问题，登记 `V1_DEFECT_LIST.md`
- 提交一份统一汇报给 PM 线程

### 3.4 MCP 接口实现角色
负责阶段 B、阶段 G 中与接口暴露、参数校验、返回壳、方法清单一致性相关的联调。

必须完成：
- 验证 `list_methods()` 与 `V1_MCP_METHODS.md` 一致
- 验证 sync / async 返回壳
- 验证 `METHOD_NOT_FOUND`
- 验证参数校验错误返回
- 参与发布前 smoke

输出要求：
- 回填 `V1_INTEGRATION_EXECUTION_LOG.md`
- 如发现问题，登记 `V1_DEFECT_LIST.md`
- 提交一份统一汇报给 PM 线程

## 4. PM 当前分派顺序
1. 先发给 MCP 接口实现角色：完成阶段 B 的方法级联调
2. 再发给流程与编排工程师：完成阶段 C 的恢复协议和状态联调
3. 再发给工具链适配工程师：完成阶段 D 的主流程联调
4. 再发给 Vivado GUI 会话工程师：完成阶段 E 的可视联调
5. 最后由 PM 汇总后，安排阶段 F 和阶段 G

## 5. 完成后必须提交的内容
- 填写后的联调记录
- 缺陷条目
- 统一汇报

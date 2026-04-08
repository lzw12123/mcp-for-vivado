# FPGA MCP v2 第二阶段执行计划

## 1. PM 决策

v2 当前不进入“正式公开接口冻结”阶段，先进入“真实执行闭环阶段”。

本阶段的目标不是再增加更多 draft 方法，而是让现有 v2 结构真正跑通以下链路：

1. 用户意图进入 `WorkflowManager`
2. `WorkflowManager` 生成 iteration / `ActionProposal`
3. 风险裁决决定：
   - 自动执行
   - 要求确认
   - 要求补充输入
   - 阻断
4. 自动执行路径可真实下发到：
   - toolchain adapter
   - session / GUI visible step
5. adapter 返回：
   - `design_deltas`
   - `evidence_bundles`
6. workflow ingestion 更新：
   - `WorkflowContext`
   - workflow events
   - workflow result
7. 如有需要，进入下一轮 iteration

## 2. 当前阶段定位

当前已经完成：

- v2 架构统一对象冻结
- v2 adapter 最小闭环
- v2 GUI session 新 step 承载
- v2 ILA 实机 GUI 验证
- v2 编排协议骨架
- 最小 `WorkflowManager`
- v2 draft MCP server 与最小 workflow control 面

当前尚未完成：

- v2 workflow 到真实 adapter dispatch
- confirmation 之后的真实 resume
- `requires_user_input` 的正式外壳冻结
- workflow 持久化
- 正式公开 v2 MCP 方法名

所以 v2 现在处于：

- 协议与最小骨架已具备
- 真实自动闭环仍未打通

## 3. 第二阶段主目标

### P0

1. 打通真实 workflow dispatch
2. 打通 adapter 结果 ingestion
3. 打通 confirmation 后 resume
4. 打通至少一条端到端最小闭环：
   - AI 设计 IP
   - 或 AI 设计 Block Design
   - 或 AI 运行仿真

### P1

1. workflow 持久化方案定稿
2. 多 workflow 并发策略定稿
3. `requires_user_input` / `pending_confirmation` 的对外 envelope 定稿

### P2

1. 第一批正式公开 v2 MCP 方法名冻结
2. 对外 API 文档冻结

## 4. 本阶段不做的事

1. 不先冻结正式公开 v2 MCP 方法名
2. 不把所有 v2 能力一次性做成完整端到端
3. 不引入第二套与 `WorkflowManager` 平行的调度模型
4. 不修改 v1 已冻结接口和语义

## 5. 角色分工建议

### 流程与编排 / WorkflowManager 角色

负责：

- workflow dispatch
- workflow ingestion
- iteration 推进
- confirmation / input / blocked 分支推进
- workflow 持久化策略

### 工具链适配工程师

负责：

- 将真实 adapter 执行接入 workflow dispatch
- 保持 `design_deltas` / `evidence_bundles` 稳定输出
- 为最小闭环提供真实执行产物

### Vivado GUI 会话工程师

负责：

- 保证 v2 新能力的 visible step 可视承载
- 保证 dispatch 后 GUI 上下文可见
- 保持 `visibility_error / partial_success / degraded / lost` 语义不变

### MCP 接口实现角色

负责：

- 继续维持 draft/internal server 形态
- 在 workflow real dispatch 稳定后，再决定是否进入公开 API 冻结准备

## 6. 推荐实现顺序

1. 先让 `WorkflowManager` 支持真实 dispatch hook
2. 再让 adapter 接上 workflow dispatch
3. 再让 confirmation / reject / cancel 与 dispatch 联动
4. 再选一条最小闭环做端到端验证
5. 最后再进入公开 MCP 方法名冻结讨论

## 7. 第二阶段验收门槛

要进入“公开 API 冻结准备”，至少满足：

1. `WorkflowManager` 已能真实 dispatch
2. 至少一条 v2 能力完成端到端闭环
3. `DesignDelta` / `EvidenceBundle` 真正进入 workflow 闭环
4. confirmation 后 resume 已能真实推进
5. v2 GUI visible step 在该闭环上可见
6. draft/internal server 与 workflow manager 不再只是壳

## 8. 当前 PM 结论

v2 下一步应优先做：

- 真实执行闭环

而不是优先做：

- 正式对外 API 冻结

这是当前项目最重要的产品决策。

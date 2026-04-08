# FPGA MCP v2 正式公开 API 冻结门槛

## 1. 目的

本文定义 v2 在什么条件下才能把当前 `draft_*` 方法族收敛为正式公开 MCP 方法。

当前结论：

- 还不能冻结

## 2. 为什么现在不能冻结

当前虽然已经有：

- v2 draft server
- `WorkflowManager`
- draft workflow control

但仍缺少：

- 真实 workflow dispatch
- confirmation 后真实 resume
- 稳定的公开 response envelope
- 至少一条端到端闭环能力

如果现在冻结方法名，后面极大概率会出现：

- 方法语义漂移
- response envelope 变更
- workflow 控制面回滚
- 用户侧接口不兼容

## 3. 冻结前必须满足的条件

### Gate 1：真实执行闭环

至少一条 v2 能力必须真实跑通：

- 设计 IP
- 设计 Block Design
- 仿真
- ILA 调试
- 时序收敛

满足标准：

- 从 draft intent 进入 workflow
- workflow 真正 dispatch 到 adapter
- adapter 返回真实 `design_deltas` / `evidence_bundles`
- workflow 完成 ingestion
- GUI step 可视

### Gate 2：confirmation 语义稳定

必须明确并验证：

- `pending_confirmation` 的最终外壳位置
- approve 后的真实行为
- reject 后的真实行为
- cancel 的幂等与边界

### Gate 3：requires_user_input 语义稳定

必须明确并验证：

- `requires_user_input` 在 workflow 路径中的正式外壳
- 与 v1 `requires_user_input` 的关系
- 需要补充输入后的恢复路径

### Gate 4：workflow event 暴露策略稳定

必须明确并验证：

- workflow event 是否公开给 client
- 如果公开，是独立查询还是嵌入查询结果
- 事件是否分页 / 裁剪

### Gate 5：并发策略稳定

必须明确：

- 一个 workspace 是否允许多个 active workflow
- 如果允许，冲突如何处理
- 与 session / toolchain 资源绑定的关系

### Gate 6：最小 smoke 稳定

冻结前必须有一套 v2 smoke，至少覆盖：

1. 创建 workflow
2. draft intent -> workflow
3. confirmation 分支
4. cancel 分支
5. 至少一条真实闭环
6. GUI visible step 抽查

## 4. 当前允许做什么

当前允许：

- 继续扩展 `draft_*` 方法
- 继续完善 workflow manager
- 继续完善 adapter / session 接线
- 继续做内部文档和测试

当前不允许：

- 把 `draft_*` 方法当成正式公开 API 承诺
- 在 GitHub README 或用户文档里写成已冻结的 v2 公共接口
- 在没有通过以上 gate 前对外承诺最终方法名

## 5. PM 当前决策

当前阶段的 PM 决策是：

1. 保持 `draft_*`
2. 先打通真实执行闭环
3. 再冻结正式公开 API

这是 v2 当前的接口策略基线。

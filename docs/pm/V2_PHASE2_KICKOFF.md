# V2 Phase-2 启动说明

## 当前状态更新
- 本文档保留 phase-2 启动时的 PM 决策背景。
- phase-2 当前已到达 capability checkpoint。
- 当前阶段性冻结结论与后续分流，统一以下列文档为准：
  - `/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_PHASE2_CHECKPOINT_REVIEW.md`
  - `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_CHECKPOINT_MEMO.md`

## 当前结论
- v1：已完成并可发布
- v2 phase-1 public：已完成并可发布
- v2 draft/internal：继续承载高波动能力演进

## 当前正式公开范围
- `create_workflow`
- `get_workflow`
- `list_workflows`
- `design_block_design`
- `design_ip`
- `run_simulation`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

## 当前仍保留在 draft/internal 的能力
- `timing_closure`
- `ila_debug`

## 当前已打通的真实执行闭环
- `draft_intent_design_block_design`
- `draft_intent_design_ip`
- `draft_intent_run_simulation`
- `draft_intent_execute_timing_closure`
- `draft_intent_execute_ila_debug`

## 当前 workflow 能力状态
- 已支持最小 `WorkflowManager`
- 已支持最小 workflow control：
  - `confirm`
  - `reject`
  - `cancel`
- 已支持 `timing_closure` 最小多轮自动推进
- 已支持 `waiting_for_input -> 用户补输入 -> 自动恢复 -> 继续执行`
- 已支持 workflow persistence
- 已支持 cross-domain / post-design reentry 的主路径闭环

## Phase-2 目标
v2 phase-2 不再优先扩张 phase-1 public 方法面，而是优先增强闭环能力深度与稳定性。

本阶段已完成的优先项：
1. workflow 持久化
2. timing_closure 自动推进增强
3. ila_debug 自动化深度增强
4. `get_workflow_events` public 评审与落地
5. 第一批 cross-domain 主路径贯通
6. 第二批 post-design reentry 主路径贯通

## PM 决策
- 当前不再新增 phase-1 public 方法
- 当前不把 `timing_closure` / `ila_debug` 提前纳入 public
- phase-2 已完成“内部闭环增强”主目标
- 下一步不再继续扩大 phase-2 范围，而是进入 checkpoint 收口与 phase-3 候选分流

## 当前阶段结论
phase-2 checkpoint 建议冻结为：

- 统一 `DomainTransitionPolicyGraph`
- 统一风险裁决
- 统一 context / evidence / delta / proposal 对象
- 已打通的 10 条 cross-domain / post-design reentry 主路径

当前正式收口与后续分流，以 `/D:/ai_playgraund/vivado_mcp/docs/pm/V2_PHASE2_CHECKPOINT_MEMO.md` 为准。

## 当前不优先推进的事项
- phase-1 public 方法面扩张
- `timing_closure` / `ila_debug` 提前 public 化
- companion payload 直接上提为正式 public/schema
- 重新设计 v1 / v2 public / v2 draft 三层结构

## 进入 Phase-2 的判断
当前项目满足进入 phase-2 的条件：
- v1 稳定
- v2 phase-1 public 已冻结并通过 smoke / acceptance
- v2 draft/internal 已具备多条真实执行闭环
- workflow 已具备最小自动推进与输入恢复能力

## 后续执行要求
- 所有 phase-2 角色仍需按 `docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md` 回报
- phase-2 后续仅做 checkpoint 收口、发布准备和 phase-3 候选切分
- 新增 public 能力必须重新走冻结评审

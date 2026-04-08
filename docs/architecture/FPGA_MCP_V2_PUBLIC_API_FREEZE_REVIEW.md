# FPGA MCP v2 第一批正式公开 API 冻结评审

## 1. 文档目的

本文档给出 v2 第一批正式公开 MCP API 的架构冻结建议。
本轮要解决的不是实现细节，而是以下边界是否正式收敛：

- 第一批正式公开方法名
- 继续保留 draft/internal 的能力域
- 公开 envelope 的稳定边界
- `pending_confirmation` / `pending_user_input` 的公开承载方式
- `get_workflow_events` 是否进入 phase 1 正式公开
- v1 / v2 public / v2 draft 的长期共存策略
- 正式冻结后的命名规则和稳定性标识

本文档在 PM 批准前表达的是“系统架构师冻结建议”，不是自动生效的产品承诺。

## 2. 当前事实约束

本轮评审必须接受以下现状，而不能假设一个全新的 v2 接口层：

- 已存在独立的 v2 public candidate server：
  - [v2_public_candidate_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_public_candidate_server.py)
- 已存在独立的 v2 draft/internal server：
  - [v2_draft_server.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/mcp/v2_draft_server.py)
- candidate 层当前已经形成一组真实候选名：
  - `create_workflow`
  - `get_workflow`
  - `list_workflows`
  - `design_block_design`
  - `design_ip`
  - `run_simulation`
  - `get_workflow_events`
  - `confirm_workflow`
  - `reject_workflow`
  - `cancel_workflow`
  - `submit_workflow_input`
- `pending_confirmation` 和 `pending_user_input` 当前已经在 candidate 层作为顶层字段 mirror 暴露。
- `timing_closure` / `ila_debug` 仍停留在 draft/internal，且本轮不应被强行纳入 phase 1。

因此，本轮最合理的冻结策略不是推翻 candidate 设计，而是在已有事实约束上收敛成“正式公开子集 + 继续保留 draft/internal 的剩余项”。

## 3. 冻结结论总览

### 3.1 总体结论

第一批正式公开方法不建议按当前候选清单原样全部冻结。

建议冻结的 phase 1 正式公开方法为：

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

建议暂不纳入 phase 1 正式公开、继续保留在 candidate / draft 评审轨道的方法为：

- `get_workflow_events`

原因：

- 当前 workflow event 的公开语义仍缺少最终冻结：
  - 事件分页 / 裁剪策略
  - 事件保留期
  - 事件分类是否允许后续扩张
- 一旦在 phase 1 正式公开 `get_workflow_events`，后续很容易因为事件 schema 和分页策略变化产生兼容性负担。
- phase 1 的最小正式公开面并不依赖 event query 才能成立，因为 `get_workflow` 已能提供主状态、上下文和两类 pending 顶层字段。

### 3.2 方法冻结矩阵

| 方法名 | 建议 | 公开级别 | 说明 |
| --- | --- | --- | --- |
| `create_workflow` | 冻结 | phase 1 public | workflow 型接口必须有稳定入口 |
| `get_workflow` | 冻结 | phase 1 public | 主查询接口，承担状态与上下文快照 |
| `list_workflows` | 冻结 | phase 1 public | workspace 级 workflow 查询是基础能力 |
| `design_block_design` | 冻结 | phase 1 public | 第一批设计意图入口之一 |
| `design_ip` | 冻结 | phase 1 public | 第一批设计意图入口之一 |
| `run_simulation` | 冻结 | phase 1 public | 第一批验证意图入口之一 |
| `confirm_workflow` | 冻结 | phase 1 public | 公开确认闭环必须有正式控制动作 |
| `reject_workflow` | 冻结 | phase 1 public | 公开确认闭环必须有正式控制动作 |
| `cancel_workflow` | 冻结 | phase 1 public | workflow 控制面必须有稳定取消语义 |
| `submit_workflow_input` | 冻结 | phase 1 public | `requires_user_input` 闭环需要正式补参入口 |
| `get_workflow_events` | 不冻结 | public candidate only | 事件公开策略尚未收敛，不建议在本轮变成正式公开 |

## 4. 保持 draft/internal 的能力域

本轮建议继续保留为 draft/internal 的能力域：

- `draft_intent_execute_timing_closure`
- `draft_intent_execute_ila_debug`

原因：

- 二者仍处于高波动语义区：
  - timing closure 涉及多轮收敛、高风险约束和结构性修复
  - ILA debug 涉及硬件会话、板卡状态、bitstream / probe 变更
- 二者当前更依赖内部闭环能力，而不是稳定的 phase 1 对外方法边界。
- 把它们纳入 phase 1 会明显扩大公开面，违反本轮 PM 边界。

补充结论：

- `get_workflow_events` 虽然不是能力域动作，但本轮也建议继续保留在非正式公开轨道。
- 因此，phase 1 正式公开面应小于当前 public candidate 面，而不是等于它。

## 5. Envelope 冻结建议

## 5.1 phase 1 正式公开稳定性标识

本轮建议将稳定性标识收敛为三档：

- `draft_internal`
  - 仅用于 v2 draft/internal server
  - 不对外承诺兼容性
- `public_candidate`
  - 仅用于冻结评审期的候选层
  - 允许在 PM 拍板前继续调整
- `public`
  - 仅用于 PM 批准后的 v2 phase 1 正式公开方法
  - 代表正式对外承诺的公开协议

不建议把 `public_candidate` 作为长期层次继续存在。
冻结完成后，对外应只保留：

- v1 frozen public
- v2 public
- v2 draft/internal

## 5.2 workflow 承载类 envelope

对以下 phase 1 正式公开方法，建议冻结为统一 workflow envelope：

- `create_workflow`
- `get_workflow`
- `design_block_design`
- `design_ip`
- `run_simulation`
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

建议固定外壳：

```json
{
  "status": "ok or accepted",
  "stability": "public",
  "workflow_id": "wf_xxx",
  "workflow": { "...": "WorkflowResult" },
  "context": { "...": "WorkflowContext" },
  "pending_confirmation": null,
  "pending_user_input": null
}
```

说明：

- `workflow` 是 workflow 级 canonical snapshot。
- `context` 在 workflow snapshot / control 返回中建议保留。
- `pending_confirmation` 和 `pending_user_input` 都保留顶层字段，作为 phase 1 正式公开协议的一部分。

## 5.3 collection 类 envelope

对 `list_workflows`，建议冻结为：

```json
{
  "status": "ok",
  "stability": "public",
  "result": { "...": "query result" }
}
```

`get_workflow_events` 因本轮建议不进入正式公开，因此不纳入 phase 1 frozen envelope 集。

## 6. pending 字段最终公开策略

## 6.1 `pending_confirmation`

建议：

- 保留顶层 mirror
- 保留 workflow 内字段
- 对外明确：
  - `workflow.pending_confirmation` 是 workflow 对象内的 canonical confirmation 状态
  - 顶层 `pending_confirmation` 是稳定公开 mirror，必须与 `workflow.pending_confirmation` 等值

原因：

- 当前 candidate 实现已经采用该模式，迁移成本最低。
- 顶层字段可显著降低客户端路由成本。
- 该字段语义已经足够明确，不需要再继续藏在 workflow 深层对象中。

## 6.2 `pending_user_input`

建议：

- 保留顶层 mirror
- 保留当前内部嵌套承载
- 对外明确：
  - phase 1 正式公开客户端必须以顶层 `pending_user_input` 为稳定读取入口
  - 当前 workflow 内部嵌套位置属于实现承载，不作为 phase 1 必须依赖的公开读取路径

原因：

- 当前 candidate server 的顶层字段已经从 workflow 内部状态镜像而来，事实约束已经形成。
- `workflow.data.pending_user_input` 的内部承载位置过于实现细节化，不适合作为正式公共客户端必须理解的路径。
- 保留顶层字段，可以在不破坏 phase 1 公共兼容性的前提下，允许后续内部 workflow schema 继续演进。

结论：

- `pending_confirmation`：保留顶层 mirror，且 mirror 与 workflow 字段等值
- `pending_user_input`：保留顶层 mirror，并把顶层字段定义为 phase 1 的稳定公开读取入口

## 7. `get_workflow_events` 暴露决策

本轮建议：

- `get_workflow_events` 不作为 phase 1 正式公开方法
- 继续停留在 public candidate / draft review 轨道

架构理由：

- workflow event 是“增量观察面”，不是 phase 1 必须的“主控制面”
- 事件公共暴露一旦冻结，后续对分页、过滤、事件裁剪、事件保留策略的调整空间会被显著压缩
- 当前项目更应该先冻结 workflow 主 envelope 和确认/补参闭环，而不是先冻结事件订阅语义

如果 PM 坚持纳入 phase 1，则必须先补齐以下前置冻结项：

- 明确 `get_workflow_events` 是否分页
- 明确游标/偏移协议
- 明确事件 schema 允许扩张的规则
- 明确事件查询与 `get_workflow` 的边界

在这些前置项完成前，不建议进入正式公开面。

## 8. v1 / v2 public / v2 draft 的长期共存策略

## 8.1 长期层次

冻结后建议形成三层长期结构：

### v1 frozen public

- 继续保留现有 v1 server
- 不修改已冻结方法名和语义
- 面向已有 v1 用户和任务模型

### v2 public

- 承载 phase 1 已冻结公开方法
- 只暴露通过 PM freeze review 的正式方法
- 对外文档、README 和示例只应引用这一层

### v2 draft/internal

- 继续承载未冻结或高波动能力
- 用于：
  - timing closure
  - ila debug
  - workflow events 的继续演化
  - 未来新能力的 incubate

## 8.2 candidate 层的处置

`v2_public_candidate_server` 不建议作为长期并存层继续存在。

冻结后有两个可接受路径：

1. 就地提升
   - 继续使用 candidate server 的实现骨架
   - 仅保留已冻结方法
   - `stability` 从 `public_candidate` 切换为 `public`
2. 平滑替换
   - 以同样 envelope 和方法集建立正式 `v2_public_server`
   - candidate server 退役

架构偏好：

- 倾向“就地提升”，因为它最能利用当前 public candidate 已形成的事实约束，减少 envelope 漂移

但无论选哪条路径，结论都一样：

- `public_candidate` 不是长期文档化层次

## 9. 正式冻结后的命名规则

phase 1 正式公开方法建议遵守以下命名规则：

- 不使用 `draft_` 前缀
- 不使用 `candidate_` 前缀
- 不在方法名中再嵌入 `v2_` 前缀
  - 版本由 server surface 和文档命名空间表达
- 使用 `snake_case`
- 使用“动词 + 对象”模式
  - `create_workflow`
  - `get_workflow`
  - `list_workflows`
  - `design_ip`
  - `design_block_design`
  - `run_simulation`
- workflow 控制动词统一落在 `*_workflow`
  - `confirm_workflow`
  - `reject_workflow`
  - `cancel_workflow`
  - `submit_workflow_input`

冻结规则：

- 只有本轮明确进入 phase 1 public 的方法，才能进入正式外露文档
- 新公开方法必须单独经过下一轮 freeze review
- draft/internal 方法不得直接绕过评审进入 public surface

## 10. 需要 PM 最终拍板的点

本轮架构建议已经收敛出明确倾向，但以下事项仍需 PM 最终确认：

- 是否接受“phase 1 正式公开集 = 当前 candidate 集减去 `get_workflow_events`”
- 是否接受 `pending_user_input` 顶层字段作为 phase 1 稳定公开入口
- 冻结后采用“就地提升 candidate server”还是“新建正式 v2 public server”

## 11. 本轮冻结建议结论

- 第一批正式公开方法建议冻结为 10 个，而不是当前候选 11 个全量冻结
- `get_workflow_events` 本轮建议不进入 phase 1 正式公开
- `timing_closure` / `ila_debug` 继续保持 draft/internal
- `pending_confirmation` 保留顶层 mirror
- `pending_user_input` 保留顶层 mirror，且顶层字段成为 phase 1 稳定公开读取入口
- 冻结后的稳定性标识建议使用：
  - `public`
  - `public_candidate`
  - `draft_internal`
- 长期只保留 v1 frozen、v2 public、v2 draft/internal 三层；candidate 层应当是过渡态，而不是长期公开层

## 12. Historical Boundary

本文件记录的是 phase-1 冻结评审结论。

其中关于 `get_workflow_events` 的“暂不公开”结论，只适用于 phase-1 冻结时点。

如果 phase-2 要重新评审 workflow events 的 public 公开策略，应以专门的事件评审文档为准：

- [FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md](/D:/ai_playgraund/vivado_mcp/docs/architecture/FPGA_MCP_V2_WORKFLOW_EVENTS_PUBLIC_REVIEW.md)

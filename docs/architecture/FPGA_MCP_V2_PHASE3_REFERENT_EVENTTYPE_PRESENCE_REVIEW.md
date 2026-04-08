# FPGA MCP v2 Phase-3 Referent Candidate Subset Event-Type-Specific Presence-Rule Freeze Review

## 1. 文档目标

本文档用于冻结 v2 phase-3 第八主线 `authored-content referent candidate subset event-type-specific presence-rule freeze` 的边界、冻结面和推荐启动顺序。
本轮只回答一个更窄的问题：

- 已经进入 public schema 的 `referent_scope`
- 已经进入 public schema 的 `referent_reuse_mode`
- 已经进入 public schema 的 `referent_stability`

这三个字段，是否可以在特定 `event_type` 上建立更强的 presence 合同。

本文档不修改 v1 已冻结接口，不新增 public MCP 方法，不新增 public event type，也不把 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 提前冻结成 public contract。

## 2. 本轮正式结论

### 2.1 Eighth-Line Decision

phase-3 第八主线正式建议为：

- `authored-content referent candidate subset event-type-specific presence-rule freeze`

### 2.2 Overall Freeze Decision

本轮建议：

- 可以进入 event-type-specific presence freeze 的字段：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- 可以进入 freeze-now 候选的 event type：
  - `action_proposed`
  - `requires_confirmation`
  - `requires_user_input`
- 本轮不建议对全部 event type 建立强 presence。
- 本轮也不建议把上述三个字段直接改成 schema 级全局 `required`。

也就是说，本轮冻结的是：

- 哪些 event type 可以对这三个字段建立更强 presence 合同
- 哪些 event type 继续保持 optional

而不是：

- 把整个 `extensions.transition` 统一收紧成强 presence

## 3. 什么叫 Event-Type-Specific Presence Freeze 完成

只有当以下条件同时成立时，某个 event type 才算满足 presence freeze 条件：

1. 该 event type 已稳定承载 referent-aware transition 摘要，而不是偶发携带。
2. 缺失字段的业务语义已经稳定收敛为“实现遗漏/合同缺口”，而不是“该事件本身不适用”。
3. public client 已能把该字段存在性视作解释合同的一部分，而不是 best-effort 扩展信息。
4. 当前 workflow/orchestration 在该 event type 上已经有稳定的 referent candidate consumption 路径。

## 4. Freeze-Now Candidate Set

### 4.1 `action_proposed`

本轮建议：可进入 presence freeze 候选。

适用边界：

- `details.target_domain = "simulation"`
- `extensions.transition.follow_up_class = "post_design_functional_revalidation"` 或其他已冻结的 simulation follow-up 类
- 该 proposal 明确依赖 authored-content referent adjudication

在上述条件满足时，建议 presence 合同为：

- `referent_scope` 应出现
- `referent_reuse_mode` 应出现
- `referent_stability` 应出现

原因：

- `action_proposed` 是客户端理解下一步自动验证为什么成立的主要入口。
- 这三个字段共同构成“这次 simulation follow-up 复用了什么级别的 referent、以何种复用方式成立、稳定性如何”的最小解释集合。

### 4.2 `requires_confirmation`

本轮建议：可进入 presence freeze 候选。

适用边界：

- 事件对应的 confirmation 是 simulation-domain follow-up
- 该 follow-up 的确认理由直接来自 referent reuse 风险或稳定性不足

在上述条件满足时，建议 presence 合同为：

- `referent_scope` 应出现
- `referent_reuse_mode` 应出现
- `referent_stability` 应出现

原因：

- confirmation-first 路径最需要向 client 说明“为什么没有自动执行”。
- 若该确认本身就是因 referent reuse / referent stability 引发，缺失这三个字段会让 public timeline 的解释不完整。

### 4.3 `requires_user_input`

本轮建议：可进入 presence freeze 候选，但边界更窄。

适用边界：

- 事件缺口明确落在 authored-content referent 选择、绑定或稳定性补足
- `missing_inputs` 与 referent-aware simulation revalidation 直接相关

在上述条件满足时，建议 presence 合同为：

- `referent_scope` 应出现
- `referent_reuse_mode` 应出现
- `referent_stability` 应出现

原因：

- 用户输入型事件如果已经进入 referent-aware 语境，client 需要知道当前缺的是哪一类 referent reuse 稳定性，而不是只看到抽象的 missing inputs。

## 5. Keep-Optional Event Type Set

以下 event type 本轮不建议进入强 presence 合同，继续保持 optional：

- `workflow_started`
- `iteration_started`
- `parameter_inference_completed`
- `execution_dispatched`
- `evidence_ingested`
- `context_updated`
- `workflow_blocked`
- `workflow_completed`
- `workflow_failed`
- `workflow_canceled`

原因：

1. 这些事件并不总是稳定承载 referent-aware transition 摘要。
2. 它们更常承担状态推进、执行痕迹或收口结果，而不是“对 referent reuse 进行对外解释”的主语义。
3. 如果现在就对这些事件收紧 presence，客户端很容易把“不适用”误解成“不兼容”。

## 6. 哪些内容仍不应过早 Public/Schema 化

以下内容本轮继续不进入显式 public freeze：

- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 的细粒度暴露
- normalization / merge / ranking 的实现细节
- parser / adapter diagnostics

这些内容仍属于 semantic-freeze、companion 或 internal 范畴，不适合在本轮 presence-rule 收紧中一并公开。

## 7. 对 Public / Client 解释稳定性的改善

本轮优先改善的是 client 对以下路径的解释稳定性：

- `design_ip -> run_simulation`
- `design_block_design -> run_simulation`

改善点包括：

- 当 public event 进入 `action_proposed`、`requires_confirmation`、`requires_user_input` 时，client 可以更稳定地区分：
  - 这是 unit / integration / system 哪一级 referent
  - 这是 direct / proof-pinned / candidate / compatibility 哪一种 reuse
  - 当前 referent 是 stable / conservative / ambiguous / invalid 哪一种稳定性
- client 不再需要把这三个字段完全当成 best-effort 扩展信息。

## 8. 对 Coverage Proof / Workflow Disposition 的影响边界

本轮主要影响 public/client 解释合同，不重定义 proof/disposition。

正式结论：

- 不改变现有 coverage proof consumption 逻辑
- 不放宽现有 confirmation-first / requires-user-input / blocked 边界
- 只在特定 event type 上收紧 referent candidate subset 的 presence 解释合同

## 9. Freeze-Now / Keep Sets

### 9.1 Freeze-Now Candidate Set

本轮 freeze-now 候选为：

- 字段：
  - `referent_scope`
  - `referent_reuse_mode`
  - `referent_stability`
- event type：
  - `action_proposed`
  - `requires_confirmation`
  - `requires_user_input`

### 9.2 Keep-Semantic-Freeze Set

继续保持 semantic-freeze：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

### 9.3 Keep-Companion / Keep-Internal Set

继续保持 companion / internal：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- referent provenance 细节
- normalization / merge / ranking trace
- parser / adapter diagnostics

## 10. 推荐启动顺序

phase-3 第八主线建议按以下顺序启动：

1. MCP / public schema 评审线程
   - 先冻结哪些 event type 允许收紧 presence 合同，避免直接误改为全局 required。
2. 流程与编排线程
   - 再校正这些 event type 的 emission 规则，确保该出现时稳定出现。
3. 测试 / schema 验证线程
   - 最后补 event-type-specific presence 测试，验证不会破坏仍应保持 optional 的 event type。

## 11. 建议留在 Backlog 的内容

以下内容建议继续留在 backlog，不进入本轮冻结：

- 针对全部 event type 的统一 required 收紧
- `expected_behavior_ref` 的 explicit public freeze
- `stimulus_mapping_ref` 的 explicit public freeze
- `referent_origin` 的 explicit public freeze
- `referent_basis_ref` 的 explicit public freeze
- `referent_gap_codes` 的 explicit public freeze
- event-type-specific presence 的更细粒度条件表达式 schema 化

## 12. PM 仍需最终拍板的事项

- 是否接受本轮只对 `action_proposed`、`requires_confirmation`、`requires_user_input` 进入 presence freeze 候选。
- 是否接受其余 event type 继续保持 optional。
- 是否接受本轮先冻结“event-type-specific presence 合同边界”，而不立即执行全局 schema required 收紧。
- 是否接受 phase-3 第八主线的推荐启动顺序为：
  - MCP / public schema
  - 流程与编排
  - 测试 / schema 验证

## 13. 本轮架构结论

- phase-3 第八主线正式建议是 `authored-content referent candidate subset event-type-specific presence-rule freeze`
- 本轮建议优先冻结的 event-type-specific presence rules 为：
  - `action_proposed`
  - `requires_confirmation`
  - `requires_user_input`
- 本轮不建议把 `referent_scope` / `referent_reuse_mode` / `referent_stability` 在所有 event type 上统一收紧为 required
- 其余 event type 继续保持 optional
- `expected_behavior_ref`、`stimulus_mapping_ref` 以及 `referent_origin` / `referent_basis_ref` / `referent_gap_codes` 继续保持 semantic-freeze 或 companion/internal

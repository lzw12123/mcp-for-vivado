### 角色
workflow manager 实现角色

### 本次任务
接入 timing -> design 自动候选消费闭环，把 toolchain 侧新输出的自动候选真正接进 workflow 跨 domain 主路径。

### 完成情况
- 已完成：
  - 在 `WorkflowManager` 中接入 `outputs.data.timing_to_design_ip`
  - 在 `WorkflowManager` 中接入 `outputs.data.timing_to_design_block_design`
  - 打通 `execute_timing_closure -> design_ip` 的默认自动候选消费
  - 打通 `execute_timing_closure -> design_block_design` 的默认自动候选消费
  - 建立“自动 candidate 优先、人工 candidate 兜底”的消费规则
  - 把 `managed_scope_proof` / `risk_level` / `summary` / `candidate_generation` 回灌到 workflow transition snapshot 与生成 proposal
  - 补充 workflow manager 与 draft server 回归测试
- 未完成：
  - 还没有把自动候选扩展到其他 cross-domain 边
  - 还没有做基于多候选质量评分的更复杂冲突仲裁
  - 还没有新增“自动候选显式覆盖人工候选”的用户控制开关

### 改动文件
- `D:\ai_playgraund\vivado_mcp\src\fpga_mcp\orchestration\workflow_manager.py`
- `D:\ai_playgraund\vivado_mcp\tests\test_workflow_manager.py`
- `D:\ai_playgraund\vivado_mcp\tests\test_v2_draft_server.py`
- `D:\ai_playgraund\vivado_mcp\docs\orchestration\V2_WORKFLOW_TIMING_TO_DESIGN_CANDIDATE_CONSUMPTION.md`
- `D:\ai_playgraund\vivado_mcp\docs\pm\V2_WORKFLOW_MANAGER_TIMING_TO_DESIGN_CANDIDATE_CONSUMPTION_ROLE_COMPLETION_REPORT.md`

### 核心实现说明
- `timing -> design` 自动候选已真正接入 workflow 主路径：
  - `execute_timing_closure -> design_ip`
  - `execute_timing_closure -> design_block_design`
- workflow 现在会先读 task result 里的自动候选：
  - `outputs.data.timing_to_design_ip.design_ip_candidates`
  - `outputs.data.timing_to_design_block_design.design_block_design_candidates`
- 如果自动候选不存在、不可用、trigger kind 不匹配、或不能唯一匹配热点目标，才回退到人工预填 candidate：
  - `request_data.cross_domain.timing_to_design_ip.design_ip_candidates`
  - `request_data.cross_domain.timing_to_design_block_design.design_block_design_candidates`

### 自动 candidate 与人工 candidate 的优先级规则
- 默认优先级：
  1. adapter 自动生成 candidate
  2. workflow request 中的人工 candidate
  3. 若两者都无法唯一解析，则进入 `requires_user_input`
- 冲突处理：
  - 若自动 candidate 能唯一命中热点且 trigger kind 兼容，则优先使用自动 candidate
  - 若自动 candidate 不命中热点、trigger kind 不兼容、或解析结果不唯一，则回退到人工 candidate
  - adapter 只提供 candidate/hint，不负责决定下一跳

### workflow 分流规则
- `auto_execute`
  - 选中唯一 candidate
  - managed scope proof 足够
  - 变更 scope 落在低风险边界内
  - `risk_level` 不超过当前 policy/risk policy 的自动执行阈值
- `requires_confirmation`
  - 选中的自动 candidate 或人工 candidate 风险超过自动执行阈值
  - 当前 toolchain 生成的 timing -> design 自动候选通常是 `L3`，因此默认多落到这一分支
- `requires_user_input`
  - 自动 candidate 和人工 candidate 都无法唯一解析目标
  - hotspot / tradeoff / target 信息不足
- `blocked`
  - timing evidence 本身不支持这条 cross-domain 边
  - 或执行上下文不完整

### proposal / result / context 更新
- `managed_scope_proof`
  - 候选自带 proof 会和 workflow 现有 proof 源合并
- `risk_level`
  - 继续驱动 proposal 的 `requires_confirmation` 判定
- `summary`
  - 进入生成 proposal 的 `summary`
  - 进入 `workflow.data.domain_transition.candidate_summary`
- 新增/增强的 transition/result 字段：
  - `workflow.data.domain_transition.candidate_source`
  - `workflow.data.domain_transition.candidate_generation`
  - `workflow.data.domain_transition.candidate_summary`
  - `latest_action_proposal.payload.cross_domain_provenance.candidate_source`
  - `latest_action_proposal.design_delta_preview[*].candidate_source`

### 验证命令和结果
- `python -m py_compile src\fpga_mcp\orchestration\workflow_manager.py tests\test_workflow_manager.py tests\test_v2_draft_server.py`
  - 结果：通过
- `python -m unittest tests.test_workflow_manager tests.test_v2_draft_server`
  - 结果：`Ran 87 tests ... OK`
- `python -m unittest tests.test_v2_public_server tests.test_toolchain_v2_adapter tests.test_v2_draft_server tests.test_workflow_manager`
  - 结果：`Ran 119 tests ... OK`

### 下游影响与限制
- 当前 `design_ip` / `design_block_design` 都已经能默认消费自动 candidate
- manager 级 fallback 仍保留，自动 candidate 不可用时不会把主路径卡死
- 这轮没有修改 public 方法，也没有修改 v1 已冻结接口

### 自评结论
可进入下一角色

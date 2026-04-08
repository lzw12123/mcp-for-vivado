# FPGA MCP v2 Release Package

## 1. 发布结论

- 版本：`2.0.0`
- PM 结论：`v2 已整体完成`
- 当前发布范围：Windows 主线范围

## 2. 发布产物

建议发布以下产物：

- Python wheel
- Python source distribution
- 根目录 [README.md](/D:/ai_playgraund/vivado_mcp/README.md)
- [docs/USER_INSTALL_AND_USAGE.md](/D:/ai_playgraund/vivado_mcp/docs/USER_INSTALL_AND_USAGE.md)
- [docs/AI_INSTALL_AND_USAGE.md](/D:/ai_playgraund/vivado_mcp/docs/AI_INSTALL_AND_USAGE.md)
- [docs/mcp/V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
- [docs/pm/V2_FINAL_COMPLETION_MEMO.md](/D:/ai_playgraund/vivado_mcp/docs/pm/V2_FINAL_COMPLETION_MEMO.md)

## 3. 当前发行包定位

当前发行包是 Python 包，不是独立 stdio / HTTP 服务。

主要入口：

- `fpga_mcp.FpgaMcpServer`
- `fpga_mcp.FpgaMcpV2PublicServer`
- `fpga_mcp.FpgaMcpV2DraftServer`

面向外部稳定接入，推荐使用：

- `fpga_mcp.FpgaMcpV2PublicServer`

## 4. v2 Public 方法面

当前正式 public 方法：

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
- `get_workflow_events`

## 5. 当前已冻结 public 字段

### transition / coverage

- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `trigger_kind`
- `follow_up_class`
- `trigger_ref`

### referent candidate subset

- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

当前这三个 referent 字段：

- 已进入 public schema
- 已完成 value-set freeze
- 已在以下 event type 上完成 event-type-specific presence freeze：
  - `action_proposed`
  - `requires_confirmation`
  - `requires_user_input`

## 6. 当前仍不属于显式 public contract 的内容

继续保持 semantic-freeze：

- `expected_behavior_ref`
- `stimulus_mapping_ref`

继续保持 companion / internal：

- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`
- 更细粒度 contract / semantic / referent provenance
- normalization / merge / ranking 细节

## 7. 建议发布前检查

- `python -m unittest tests.test_v2_public_event_schema -v`
- `python -m unittest tests.test_v2_public_event_schema tests.test_v2_public_server -v`
- `python -m compileall src`
- 构建 wheel / sdist

## 8. 版本说明建议

建议对外说明：

- v2 已整体完成
- Windows 主线场景已收口
- v2 public workflow 方法面已冻结
- public event / schema 的最小稳定公开面已冻结
- 更细粒度 semantic/provenance 语义进入 post-v2 backlog，不影响当前版本发布

### 角色
MCP 接口实现角色

### 本次任务
修正 `close_project` 成功后 session 快照仍保留旧 `project_path` 的过期上下文问题，并补充回归测试。

### 完成情况
- 已完成：
  - 修正 `close_project` 成功路径，在清空 `workspace.active_project_path` 前同步将当前 session 的 `project_path` 置为 `None`。
  - 新增覆盖 `open_project -> close_project -> get_session_snapshot` 的 MCP 入口测试，并断言 `session.project_path is None`。
  - 回归执行全部单测与编译检查，未影响现有 MCP 方法注册、返回壳、`requires_user_input` 路径和错误包络契约。
- 未完成：
  - 无

### 交付物
- 文档：
  - [MCP_INTERFACE_SUPPLEMENT_REPORT_V1.md](/D:/ai_playgraund/vivado_mcp/docs/pm/MCP_INTERFACE_SUPPLEMENT_REPORT_V1.md)
- 文件：
  - [orchestrator.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/orchestrator.py)
  - [test_mcp_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_mcp_server.py)
- Schema / 接口 / 图：
  - 无

### 与上游要求的对应关系
- 对应的 PM 文档：
  - [ROLE_COMPLETION_REPORT_TEMPLATE.md](/D:/ai_playgraund/vivado_mcp/docs/pm/ROLE_COMPLETION_REPORT_TEMPLATE.md)
- 对应的交接文档：
  - [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md)
- 已覆盖的要求：
  - `close_project` 成功后，session 快照中的 `project_path` 已同步清理。
  - 已新增测试覆盖 `open_project`、`close_project`、`get_session_snapshot`，并断言 `session.project_path is None`。
  - 未改动 MCP 方法注册、返回壳、`requires_user_input` 恢复路径和错误包络契约。
- 尚未覆盖的要求：
  - 无

### 关键决策
- 决策 1：
  - 不在 session manager 新增独立 API，本次直接在 `close_project` 成功路径对当前 session 对象执行最小化上下文清理，只修正过期 `project_path`。
- 决策 2：
  - 回归测试放在 MCP 入口层，确保外部调用方实际看到的 `get_session_snapshot` 语义已修正。

### 风险与遗留问题
- 风险：
  - 无新增风险。
- 遗留问题：
  - 无。
- 需要 PM 或其他角色确认的事项：
  - 无。

### 对下游的直接输入
- 可直接启动的角色：
  - 产品经理复核线程
- 建议下游先读取的文件：
  - [orchestrator.py](/D:/ai_playgraund/vivado_mcp/src/fpga_mcp/orchestration/orchestrator.py)
  - [test_mcp_server.py](/D:/ai_playgraund/vivado_mcp/tests/test_mcp_server.py)
- 下游实现时必须遵守的约束：
  - 不变，继续沿用上一版 MCP 接口冻结约束。

### 自评结论
可直接进入下一角色

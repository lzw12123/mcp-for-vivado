# AI / Agent 安装与接入说明

## 1. 当前版本
- 当前发布版本：`v2.0.0`
- PM 结论：`v2 已整体完成`

## 2. 这是什么
当前 `MCP for Vivado` 提供的是一个 Python 进程内的 MCP 风格入口，而不是独立的 stdio / HTTP 服务。

你要接入的核心对象是：

```python
from fpga_mcp import FpgaMcpV2PublicServer
```

你将通过：
- `server.list_methods()`
- `server.invoke(method_name, params)`

来驱动 Vivado 工作流。

## 3. 安装方式

### 2.1 推荐方式
在项目根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_mcp_for_ai.ps1
```

### 2.2 手动方式
```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e .
```

## 4. 接入前提
- Python `3.11+`
- 本机已安装 Vivado
- 你的宿主 AI 允许导入本地 Python 包并执行 Python 调用

## 5. 最小接入示例
```python
from fpga_mcp import FpgaMcpV2PublicServer

server = FpgaMcpV2PublicServer()

methods = server.list_methods()
print(methods)
created = server.invoke("create_workflow", {
    "workspace_id": "ws_demo",
    "project_path": r"D:\fpga_projects\demo\demo.xpr"
})
print(created)

workflow = server.invoke("design_ip", {
    "workspace_id": "ws_demo",
    "intent_summary": "Design an AXI-stream packet counter IP."
})
print(workflow)
```

## 6. 调用规则

### 5.1 sync 方法
- 直接返回 `ok` / `error`

### 6.2 async 方法
- 返回 `accepted`
- 后续使用：
  - `get_workflow`
  - `get_workflow_events`

### 6.3 继续执行与补输入
如果 workflow 需要用户确认或补输入，公共包络会暴露：
- `pending_confirmation`
- `pending_user_input`

常用控制方法：
- `confirm_workflow`
- `reject_workflow`
- `cancel_workflow`
- `submit_workflow_input`

## 7. 推荐集成顺序
1. `create_workflow`
2. `design_ip` / `design_block_design` / `run_simulation`
3. `get_workflow`
4. `get_workflow_events`
5. `confirm_workflow` / `submit_workflow_input`（如果需要）

## 8. 关于 Vivado GUI
你必须知道：
- 本项目要求 Vivado 相关操作在真实 Vivado GUI 中工作
- GUI 切换失败不会直接把主任务改成失败，而是可能降级为：
  - `partial_success`
  - `visibility_error`
  - `degraded`

因此你的宿主 AI 在读取任务结果时，不能只看 `error`，还要看：
- `state`
- `visible_step_status`
- `warnings`

## 9. 当前限制
- 不是独立进程型 MCP 传输服务
- 需要在宿主里直接导入 Python 包
- 当前发布结论主要基于 Windows 范围
- `expected_behavior_ref`、`stimulus_mapping_ref` 仍属于 semantic-freeze

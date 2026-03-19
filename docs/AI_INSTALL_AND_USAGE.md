# AI / Agent 安装与接入说明

## 1. 这是什么
当前 `MCP for Vivado` v1 提供的是一个 Python 进程内的 MCP 风格入口，而不是独立的 stdio / HTTP 服务。

你要接入的核心对象是：

```python
from fpga_mcp import FpgaMcpServer
```

你将通过：
- `server.list_methods()`
- `server.invoke(method_name, params)`

来驱动 Vivado 工作流。

## 2. 安装方式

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

## 3. 接入前提
- Python `3.11+`
- 本机已安装 Vivado
- 你的宿主 AI 允许导入本地 Python 包并执行 Python 调用

## 4. 最小接入示例
```python
from fpga_mcp import FpgaMcpServer

server = FpgaMcpServer()

methods = server.list_methods()
print(methods)

toolchains = server.invoke("discover_toolchains", {
    "search_paths": [r"C:\Xilinx\2025.2"]
})
print(toolchains)

binding = server.invoke("set_toolchain_binding", {
    "workspace_id": "ws_demo",
    "toolchain_id": "vivado_2025_2"
})
print(binding)

accepted = server.invoke("open_project", {
    "workspace_id": "ws_demo",
    "project_path": r"D:\fpga_projects\demo\demo.xpr"
})
print(accepted)

task_id = accepted["task_id"]
task = server.invoke("get_task", {"task_id": task_id})
print(task)
```

## 5. 调用规则

### 5.1 sync 方法
- 直接返回 `ok` / `error`

### 5.2 async 方法
- 返回 `accepted`
- 后续再用 `get_task`

### 5.3 未绑定时的行为
如果调用 Vivado 相关 async 方法时尚未绑定工具链，会返回：
- `status = requires_user_input`

此时你必须：
1. 从 `candidate_toolchains` 中选择目标工具链
2. 调用 `set_toolchain_binding`
3. 重放原请求

v1 不支持：
- `resume_with_selection`

## 6. 推荐集成顺序
1. `discover_toolchains`
2. `set_toolchain_binding`
3. `open_project`
4. `add_sources`
5. `add_constraints`
6. `run_synthesis`
7. `run_implementation`
8. `read_timing_summary`
9. `read_utilization_summary`
10. `close_project`

## 7. 关于 Vivado GUI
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

## 8. 当前限制
- 不是独立进程型 MCP 传输服务
- 需要在宿主里直接导入 Python 包
- `open_block_design`、`run_simulation` 不属于 v1
- 当前有 1 个非阻塞遗留缺陷：
  - `V1-DEFECT-006`


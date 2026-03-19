# 用户安装与使用说明

## 1. 适用对象
本文档面向希望在本机使用 `MCP for Vivado` 的用户，覆盖从安装到基本使用的最短路径。

## 2. 环境要求
- 操作系统：
  - Windows：已完成实机联调
  - Ubuntu：代码支持，但本轮未完成实机联调
- Python：`3.11+`
- Vivado：
  - 最低支持：`2018.3`
  - 当前实机验证版本：`2025.2`

## 3. 安装步骤

### 3.1 获取代码
```powershell
cd D:\
git clone <你的仓库地址> vivado_mcp
cd D:\vivado_mcp
```

如果代码已经在本机，直接进入项目目录即可。

### 3.2 执行安装脚本
```powershell
cd D:\ai_playgraund\vivado_mcp
powershell -ExecutionPolicy Bypass -File .\scripts\install_mcp_for_ai.ps1
```

该脚本会自动：
- 创建 `.venv`
- 升级 `pip`
- 以可编辑模式安装当前项目
- 做一次基础导入校验

### 3.3 手动安装方式
如果你不想用脚本，可以手动执行：

```powershell
cd D:\ai_playgraund\vivado_mcp
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e .
```

## 4. 基本使用

### 4.1 进入 Python 环境
```powershell
cd D:\ai_playgraund\vivado_mcp
.\.venv\Scripts\python
```

### 4.2 创建 MCP 入口
```python
from fpga_mcp import FpgaMcpServer

server = FpgaMcpServer()
```

### 4.3 查看可用方法
```python
server.list_methods()
```

### 4.4 发现本机 Vivado
```python
server.invoke("discover_toolchains", {
    "search_paths": [r"C:\Xilinx\2025.2"]
})
```

### 4.5 设置 workspace 绑定
```python
server.invoke("set_toolchain_binding", {
    "workspace_id": "ws_demo",
    "toolchain_id": "vivado_2025_2"
})
```

### 4.6 打开工程
```python
server.invoke("open_project", {
    "workspace_id": "ws_demo",
    "project_path": r"D:\fpga_projects\demo\demo.xpr"
})
```

### 4.7 轮询任务结果
异步方法会返回：
- `status = accepted`
- `task_id`

然后通过：

```python
server.invoke("get_task", {"task_id": "<task_id>"})
```

### 4.8 主流程示例
```python
server.invoke("add_sources", {
    "workspace_id": "ws_demo",
    "paths": [r"D:\fpga_projects\demo\rtl\top.v"]
})

server.invoke("add_constraints", {
    "workspace_id": "ws_demo",
    "paths": [r"D:\fpga_projects\demo\constraints\base.xdc"]
})

server.invoke("run_synthesis", {"workspace_id": "ws_demo"})
server.invoke("run_implementation", {"workspace_id": "ws_demo"})
server.invoke("read_timing_summary", {"workspace_id": "ws_demo"})
server.invoke("read_utilization_summary", {"workspace_id": "ws_demo"})
server.invoke("close_project", {"workspace_id": "ws_demo"})
```

## 5. 返回结果说明

### 5.1 sync 方法
成功：
```json
{"status": "ok", "result": {...}}
```

失败：
```json
{"status": "error", "error": {...}}
```

### 5.2 async 方法
接受执行：
```json
{"status": "accepted", "task_id": "...", "task": {...}}
```

### 5.3 未绑定时
Vivado 相关 async 方法会返回：
```json
{"status": "requires_user_input", ...}
```

恢复路径固定为：
1. `set_toolchain_binding`
2. 重放原请求

## 6. 当前已知限制
- `open_block_design`、`run_simulation` 不在 v1 范围内
- 当前只保证“由 MCP 启动并管理”的 Vivado GUI 会话
- Ubuntu 尚未完成本轮实机联调
- 当前仍有 1 个非阻塞遗留问题：
  - `V1-DEFECT-006`

## 7. 参考文档
- [README.md](/D:/ai_playgraund/vivado_mcp/README.md)
- [V1_MCP_METHODS.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V1_MCP_METHODS.md)
- [AI_INSTALL_AND_USAGE.md](/D:/ai_playgraund/vivado_mcp/docs/AI_INSTALL_AND_USAGE.md)


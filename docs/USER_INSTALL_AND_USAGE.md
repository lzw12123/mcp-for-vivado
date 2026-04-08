# 用户安装与使用说明

## 1. 适用对象
本文档面向希望在本机使用 `MCP for Vivado` 的用户，覆盖从安装到基本使用的最短路径。

## 2. 当前版本
- 当前发布版本：`v2.0.0`
- PM 结论：`v2 已整体完成`

## 3. 环境要求
- 操作系统：
  - Windows：当前发布主线，已完成收口
  - Ubuntu：代码支持，但当前发布结论主要基于 Windows 范围
- Python：`3.11+`
- Vivado：
  - 最低支持：`2018.3`
  - 当前实机验证版本：`2025.2`

## 4. 安装步骤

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

## 5. 基本使用

### 4.1 进入 Python 环境
```powershell
cd D:\ai_playgraund\vivado_mcp
.\.venv\Scripts\python
```

### 5.2 创建 MCP 入口
```python
from fpga_mcp import FpgaMcpV2PublicServer

server = FpgaMcpV2PublicServer()
```

### 4.3 查看可用方法
```python
server.list_methods()
```

### 5.4 创建 workflow
```python
server.invoke("create_workflow", {
    "workspace_id": "ws_demo",
    "project_path": r"D:\fpga_projects\demo\demo.xpr"
})
```

### 5.5 设计 / 仿真主流程示例
```python
server.invoke("design_ip", {
    "workspace_id": "ws_demo",
    "intent_summary": "Design an AXI-lite controlled PWM IP."
})

server.invoke("design_block_design", {
    "workspace_id": "ws_demo",
    "intent_summary": "Compose a Zynq block design with GPIO and UART."
})

server.invoke("run_simulation", {
    "workspace_id": "ws_demo",
    "intent_summary": "Run functional revalidation for the current design."
})
```

### 5.6 查看 workflow
```python
server.invoke("list_workflows", {"workspace_id": "ws_demo"})
server.invoke("get_workflow", {"workflow_id": "<workflow_id>"})
server.invoke("get_workflow_events", {"workflow_id": "<workflow_id>"})
```

### 5.7 继续执行 / 补输入
```python
server.invoke("confirm_workflow", {"workflow_id": "<workflow_id>"})
server.invoke("reject_workflow", {"workflow_id": "<workflow_id>"})
server.invoke("submit_workflow_input", {
    "workflow_id": "<workflow_id>",
    "provided_input": {"toolchain_id": "vivado_2025_2"}
})
```

## 6. 返回结果说明

### 5.1 sync 方法
成功：
```json
{"status": "ok", "result": {...}}
```

失败：
```json
{"status": "error", "error": {...}}
```

### 6.2 async 方法
接受执行：
```json
{"status": "accepted", "workflow_id": "...", "workflow": {...}}
```

### 6.3 需要确认或补输入时
workflow 相关返回会通过公共包络暴露：
```json
{
  "pending_confirmation": {...},
  "pending_user_input": {...}
}
```

## 7. 当前已知边界
- 当前发布结论主要基于 Windows 范围
- 当前只保证“由 MCP 启动并管理”的 Vivado GUI 会话
- `expected_behavior_ref`、`stimulus_mapping_ref` 仍处于 semantic-freeze
- 更细粒度 provenance 仍属于 internal / companion，不应作为长期 public contract 强依赖

## 8. 参考文档
- [README.md](/D:/ai_playgraund/vivado_mcp/README.md)
- [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)
- [AI_INSTALL_AND_USAGE.md](/D:/ai_playgraund/vivado_mcp/docs/AI_INSTALL_AND_USAGE.md)

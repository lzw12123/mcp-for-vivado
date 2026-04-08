# AI / MCP Client Release Install Guide

## Scope

This guide is for AI hosts or MCP-style client runtimes that need to embed the
released `fpga-mcp` Python package and call the v2 public workflow API.

Current release:
- Version: `2.0.0`
- Windows scope: accepted and release-ready
- Recommended stdio entry: `fpga-mcp-stdio`
- Recommended in-process entry: `fpga_mcp.FpgaMcpV2PublicServer`

Release artifact:
- Source bundle: [fpga-mcp-v2.0.0-source.zip](/D:/ai_playgraund/vivado_mcp/release/fpga-mcp-v2.0.0-source.zip)
- SHA256: `34C9497E15D549E5833CD072DDBF510601DA825A7F869E56465BF00A33615738`

## What This Package Is

This release is a Python package that now ships a runnable stdio MCP server.
You can either:
- launch the packaged stdio server through `fpga-mcp-stdio`
- or import the package in-process and call the public workflow methods through
  `FpgaMcpV2PublicServer`

## Prerequisites

- Windows host
- Python `3.11+`
- Installed Vivado on the same machine
- Ability for the AI host to import local Python packages

## Install From Release Zip

1. Extract [fpga-mcp-v2.0.0-source.zip](/D:/ai_playgraund/vivado_mcp/release/fpga-mcp-v2.0.0-source.zip) to a local folder.
2. Open PowerShell in the extracted root.
3. Run:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_mcp_for_ai.ps1
```

This will:
- create `.venv`
- upgrade `pip`
- install the package in editable mode
- validate import of `FpgaMcpV2PublicServer`
- create a local stdio launch command in `.venv\Scripts`

## Manual Install

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e .
.\.venv\Scripts\python -c "from fpga_mcp import FpgaMcpV2PublicServer; s = FpgaMcpV2PublicServer(); print(s.list_methods())"
```

## Install From Wheel

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install .\dist\fpga_mcp-2.0.0-py3-none-any.whl
.\.venv\Scripts\fpga-mcp-stdio --help
```

After wheel install on Windows, `fpga-mcp-stdio.exe` is created under the
environment's `Scripts` directory.

## Recommended Codex Config

Use single-quoted TOML strings for Windows paths.

Recommended:

```toml
[mcp_servers.fpga_mcp_v2]
command = 'D:\ai_playgraund\vivado_mcp\.venv\Scripts\python.exe'
args = ['-u', '-m', 'fpga_mcp.mcp.stdio_server']
```

Also valid if you want to call the generated console script directly:

```toml
[mcp_servers.fpga_mcp_v2]
command = 'D:\ai_playgraund\vivado_mcp\.venv\Scripts\fpga-mcp-stdio.exe'
```

Do not write Windows paths like this in TOML:

```toml
command = "D:\ai_playgraund\vivado_mcp\.venv\Scripts\fpga-mcp-stdio.exe"
```

In a double-quoted TOML string, `\` starts an escape sequence. If you insist on
double quotes, every backslash must be doubled.

## Minimal Client Example

```python
from fpga_mcp import FpgaMcpV2PublicServer

server = FpgaMcpV2PublicServer()

print(server.list_methods())

created = server.invoke("create_workflow", {
    "workspace_id": "ws_demo",
    "project_path": r"D:\fpga_projects\demo\demo.xpr",
})

print(created)
```

## Public Methods

Released v2 public workflow methods:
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

Detailed API notes:
- [V2_PUBLIC_API.md](/D:/ai_playgraund/vivado_mcp/docs/mcp/V2_PUBLIC_API.md)

## Public Contract Boundary

Already frozen in public schema:
- `coverage_scope`
- `coverage_assessment_ref`
- `used_testbench_ref`
- `trigger_kind`
- `follow_up_class`
- `trigger_ref`
- `referent_scope`
- `referent_reuse_mode`
- `referent_stability`

Still not stable public contract:
- `expected_behavior_ref`
- `stimulus_mapping_ref`
- `referent_origin`
- `referent_basis_ref`
- `referent_gap_codes`

## Release Validation Used For This Package

Validated in this round:
- `python -m unittest tests.test_v2_public_event_schema -v`
- `python -m unittest tests.test_v2_public_event_schema tests.test_v2_public_server -v`
- `python -m compileall src`

## Current Limitation

- This package is validated for the Windows release scope.
- Ubuntu remains post-v2 validation work and does not block this Windows release.
- The package now ships a stdio transport layer, but not an HTTP daemon.

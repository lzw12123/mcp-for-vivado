from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Any

from fpga_mcp.orchestration import FileWorkflowStore, WorkflowExecutionBridge, WorkflowManager, default_workflow_store_dir
from fpga_mcp.session import InMemoryVivadoSessionManager
from fpga_mcp.toolchain import DetectedToolchain, SupportedPlatform, VivadoExecutionMode, VivadoV2Adapter

from .v2_public_server import FpgaMcpV2PublicServer


def _custom_toolchain_store_path() -> Path:
    return Path.cwd() / ".fpga_mcp" / "toolchains" / "custom_windows_toolchains.json"


def _configured_search_paths() -> list[str]:
    raw = os.environ.get("FPGA_MCP_VIVADO_SEARCH_PATHS", "")
    if not raw.strip():
        return []
    return [item.strip() for item in raw.split(";") if item.strip()]


def _load_custom_toolchains() -> list[DetectedToolchain]:
    target = _custom_toolchain_store_path()
    if not target.exists():
        return []
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    toolchains: list[DetectedToolchain] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        try:
            platform = SupportedPlatform(str(item["platform"]))
            toolchains.append(
                DetectedToolchain(
                    toolchain_id=str(item["toolchain_id"]),
                    tool_name=str(item["tool_name"]),
                    version=str(item["version"]),
                    install_path=str(item["install_path"]),
                    executable_path=str(item["executable_path"]),
                    platform=platform,
                    capabilities=[str(cap) for cap in item.get("capabilities", []) if isinstance(cap, str)],
                )
            )
        except (KeyError, ValueError, TypeError):
            continue
    return toolchains


def _save_custom_toolchains(toolchains: list[DetectedToolchain]) -> None:
    target = _custom_toolchain_store_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps([toolchain.to_dict() for toolchain in toolchains], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _persist_custom_toolchain(toolchain: DetectedToolchain) -> None:
    existing = {item.toolchain_id: item for item in _load_custom_toolchains()}
    existing[toolchain.toolchain_id] = toolchain
    _save_custom_toolchains(list(existing.values()))


def _remove_custom_toolchain(toolchain_id: str) -> None:
    existing = {item.toolchain_id: item for item in _load_custom_toolchains()}
    existing.pop(toolchain_id, None)
    _save_custom_toolchains(list(existing.values()))


def _build_execution_bridge() -> WorkflowExecutionBridge:
    adapter = VivadoV2Adapter()
    session_manager = InMemoryVivadoSessionManager()
    bridge = WorkflowExecutionBridge(
        adapter=adapter,
        session_manager=session_manager,
        execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        persist_toolchain_callback=_persist_custom_toolchain,
        remove_persisted_toolchain_callback=_remove_custom_toolchain,
    )
    for toolchain in adapter.discover_toolchains(
        search_paths=_configured_search_paths(),
        platform_name="windows",
    ):
        bridge.register_toolchain(toolchain)
    for toolchain in _load_custom_toolchains():
        bridge.register_toolchain(toolchain)
    return bridge


@lru_cache(maxsize=1)
def create_public_server() -> FpgaMcpV2PublicServer:
    bridge = _build_execution_bridge()
    manager = WorkflowManager(
        store=FileWorkflowStore(default_workflow_store_dir()),
        execution_bridge=bridge,
    )
    return FpgaMcpV2PublicServer(workflow_manager=manager)


def _invoke(method_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return create_public_server().invoke(method_name, params or {})


def create_stdio_server():
    from mcp.server.fastmcp import FastMCP

    public_server = create_public_server()
    bridge = public_server.workflow_manager._execution_bridge
    mcp = FastMCP(
        name="fpga-mcp-v2",
        instructions=(
            "Public FPGA MCP v2 workflow server for Windows Vivado orchestration. "
            "Use the released v2 public workflow methods only."
        ),
    )

    @mcp.tool(name="list_public_methods", description="List released v2 public FPGA MCP methods.")
    def list_public_methods() -> list[dict[str, str]]:
        return public_server.list_methods()

    @mcp.tool(description="List registered Vivado toolchains available to stdio workflows.")
    def list_registered_toolchains() -> list[dict[str, Any]]:
        if bridge is None:
            return []
        return [toolchain.to_dict() for toolchain in bridge.list_registered_toolchains()]

    @mcp.tool(description="Register another Vivado install path or vivado.bat path and persist it for future sessions.")
    def register_toolchain_path(params: dict[str, Any] | None = None) -> dict[str, Any]:
        if bridge is None:
            return {"status": "error", "message": "Workflow execution bridge is not configured."}
        payload = params or {}
        install_path = payload.get("install_path")
        executable_path = payload.get("executable_path")
        selected_path = None
        if isinstance(install_path, str) and install_path.strip():
            selected_path = install_path.strip()
        elif isinstance(executable_path, str) and executable_path.strip():
            selected_path = executable_path.strip()
        else:
            return {
                "status": "error",
                "message": "Provide either install_path or executable_path.",
            }
        toolchain = bridge.register_toolchain_from_path(selected_path, platform_name="windows", persist=True)
        if toolchain is None:
            return {
                "status": "error",
                "message": "No supported Vivado toolchain was discovered at the provided path.",
                "path": selected_path,
            }
        return {"status": "ok", "toolchain": toolchain.to_dict()}

    @mcp.tool(description="Remove a previously registered Vivado toolchain option from stdio workflows.")
    def remove_registered_toolchain(params: dict[str, Any] | None = None) -> dict[str, Any]:
        if bridge is None:
            return {"status": "error", "message": "Workflow execution bridge is not configured."}
        payload = params or {}
        toolchain_id = payload.get("toolchain_id")
        if not isinstance(toolchain_id, str) or not toolchain_id.strip():
            return {"status": "error", "message": "Provide toolchain_id."}
        removed = bridge.remove_registered_toolchain(toolchain_id.strip(), remove_persisted=True)
        return {"status": "ok", "removed": removed, "toolchain_id": toolchain_id.strip()}

    @mcp.tool(description="Create a workflow record.")
    def create_workflow(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("create_workflow", params)

    @mcp.tool(description="Get a workflow snapshot.")
    def get_workflow(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("get_workflow", params)

    @mcp.tool(description="List workflows.")
    def list_workflows(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("list_workflows", params)

    @mcp.tool(description="Get public workflow events.")
    def get_workflow_events(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("get_workflow_events", params)

    @mcp.tool(description="Design a block design workflow intent.")
    def design_block_design(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("design_block_design", params)

    @mcp.tool(description="Design an IP workflow intent.")
    def design_ip(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("design_ip", params)

    @mcp.tool(description="Run a simulation workflow intent.")
    def run_simulation(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("run_simulation", params)

    @mcp.tool(description="Confirm a workflow.")
    def confirm_workflow(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("confirm_workflow", params)

    @mcp.tool(description="Reject a workflow.")
    def reject_workflow(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("reject_workflow", params)

    @mcp.tool(description="Cancel a workflow.")
    def cancel_workflow(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("cancel_workflow", params)

    @mcp.tool(description="Submit workflow user input.")
    def submit_workflow_input(params: dict[str, Any] | None = None) -> dict[str, Any]:
        return _invoke("submit_workflow_input", params)

    return mcp


def main() -> None:
    create_stdio_server().run("stdio")


if __name__ == "__main__":
    main()

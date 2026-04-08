from __future__ import annotations

import json
from pathlib import Path

from fpga_mcp.mcp.server import FpgaMcpServer


PROJECT_PATH = r"C:\UCAS\program\vivado_prj\test_mcp\test_mcp.xpr"
WORKSPACE_ID = "ws_test_mcp_v1_bd_ila"
TOOLCHAIN_ID = "vivado_2025_2"
TOOLCHAIN_SEARCH_PATHS = [r"C:\Xilinx\2025.2\Vivado"]
HW_SERVER_URL = "127.0.0.1:3121"
DEVICE_PART = "xc7z020"
OUTPUT_PATH = Path(r"D:\ai_playgraund\vivado_mcp\scratch\reports\v1_mcp_bd_ila_validation_report.json")


def _maybe_task_id(response: object) -> str | None:
    if isinstance(response, dict):
        task_id = response.get("task_id")
        if isinstance(task_id, str) and task_id:
            return task_id
    return None


def main() -> None:
    server = FpgaMcpServer()
    result: dict[str, object] = {}

    result["discover_toolchains"] = server.invoke(
        "discover_toolchains",
        {"search_paths": TOOLCHAIN_SEARCH_PATHS, "platform_name": "windows"},
    )
    result["set_toolchain_binding"] = server.invoke(
        "set_toolchain_binding",
        {"workspace_id": WORKSPACE_ID, "toolchain_id": TOOLCHAIN_ID, "scope": "workspace"},
    )
    result["open_project"] = server.invoke(
        "open_project",
        {"workspace_id": WORKSPACE_ID, "project_path": PROJECT_PATH},
    )

    for method_name, params in [
        ("run_synthesis", {"workspace_id": WORKSPACE_ID}),
        ("run_implementation", {"workspace_id": WORKSPACE_ID}),
        ("read_timing_summary", {"workspace_id": WORKSPACE_ID}),
        ("read_utilization_summary", {"workspace_id": WORKSPACE_ID}),
        ("generate_bitstream", {"workspace_id": WORKSPACE_ID}),
        (
            "download_bitstream",
            {"workspace_id": WORKSPACE_ID, "hw_server_url": HW_SERVER_URL, "device_part": DEVICE_PART},
        ),
        (
            "probe_hardware",
            {"workspace_id": WORKSPACE_ID, "hw_server_url": HW_SERVER_URL, "device_part": DEVICE_PART},
        ),
    ]:
        response = server.invoke(method_name, params)
        result[method_name] = response
        task_id = _maybe_task_id(response)
        if task_id:
            result[f"{method_name}_task"] = server.invoke("get_task", {"task_id": task_id})

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()

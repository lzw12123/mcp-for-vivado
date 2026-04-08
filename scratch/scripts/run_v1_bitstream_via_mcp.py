from __future__ import annotations

import json
from pathlib import Path

from fpga_mcp.mcp.server import FpgaMcpServer


PROJECT_PATH = r"C:\UCAS\program\vivado_prj\test_mcp\test_mcp.xpr"
WORKSPACE_ID = "ws_test_mcp_v1_bitstream"
TOOLCHAIN_ID = "vivado_2025_2"
TOOLCHAIN_SEARCH_PATHS = [r"C:\Xilinx\2025.2\Vivado"]
OUTPUT_PATH = Path(r"D:\ai_playgraund\vivado_mcp\scratch\reports\v1_mcp_bitstream_report.json")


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
    result["run_implementation"] = server.invoke("run_implementation", {"workspace_id": WORKSPACE_ID})

    bitstream_response = server.invoke("generate_bitstream", {"workspace_id": WORKSPACE_ID})
    result["generate_bitstream"] = bitstream_response
    bitstream_task_id = None
    if isinstance(bitstream_response, dict):
        bitstream_task_id = bitstream_response.get("task_id")
    if bitstream_task_id:
        result["generate_bitstream_task"] = server.invoke("get_task", {"task_id": bitstream_task_id})

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
from pathlib import Path

from fpga_mcp.mcp.server import FpgaMcpServer


PROJECT_PATH = r"C:\UCAS\program\vivado_prj\test_mcp\test_mcp.xpr"
WORKSPACE_ID = "ws_test_mcp_v1_impl"
TOOLCHAIN_ID = "vivado_2025_2"
TOOLCHAIN_SEARCH_PATHS = [r"C:\Xilinx\2025.2\Vivado"]
OUTPUT_PATH = Path(r"D:\ai_playgraund\vivado_mcp\scratch\reports\v1_mcp_implementation_report.json")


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

    impl_response = server.invoke("run_implementation", {"workspace_id": WORKSPACE_ID})
    result["run_implementation"] = impl_response

    impl_task_id = None
    if isinstance(impl_response, dict):
        impl_task_id = impl_response.get("task_id")
    if impl_task_id:
        result["run_implementation_task"] = server.invoke("get_task", {"task_id": impl_task_id})

    timing_response = server.invoke("read_timing_summary", {"workspace_id": WORKSPACE_ID})
    result["read_timing_summary"] = timing_response
    timing_task_id = None
    if isinstance(timing_response, dict):
        timing_task_id = timing_response.get("task_id")
    if timing_task_id:
        result["read_timing_summary_task"] = server.invoke("get_task", {"task_id": timing_task_id})

    util_response = server.invoke("read_utilization_summary", {"workspace_id": WORKSPACE_ID})
    result["read_utilization_summary"] = util_response
    util_task_id = None
    if isinstance(util_response, dict):
        util_task_id = util_response.get("task_id")
    if util_task_id:
        result["read_utilization_summary_task"] = server.invoke("get_task", {"task_id": util_task_id})

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(OUTPUT_PATH)


if __name__ == "__main__":
    main()

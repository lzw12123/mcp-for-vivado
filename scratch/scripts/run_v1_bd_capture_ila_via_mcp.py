from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from fpga_mcp.mcp import FpgaMcpServer


PROJECT_PATH = Path(r"C:\UCAS\program\vivado_prj\test_mcp\test_mcp.xpr")
REPORT_PATH = Path(r"D:\ai_playgraund\vivado_mcp\scratch\reports\v1_mcp_bd_capture_ila_report.json")
WORKSPACE_ID = "ws_test_mcp_v1_bd_capture_ila"
TOOLCHAIN_ID = "vivado_2025_2"
TOOLCHAIN_SEARCH_PATHS = [r"C:\Xilinx\2025.2\Vivado", r"C:\Xilinx\Vivado\2020.2", r"C:\Xilinx\Vivado\2018.3"]
HW_SERVER_URL = "127.0.0.1:3121"
DEVICE_PART = "xc7z020"


def main() -> None:
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    server = FpgaMcpServer()

    output: dict[str, object] = {}
    output["discover_toolchains"] = server.invoke(
        "discover_toolchains",
        {"search_paths": TOOLCHAIN_SEARCH_PATHS, "platform_name": "windows"},
    )
    output["set_toolchain_binding"] = server.invoke(
        "set_toolchain_binding",
        {"workspace_id": WORKSPACE_ID, "toolchain_id": TOOLCHAIN_ID, "scope": "workspace"},
    )
    output["open_project"] = server.invoke(
        "open_project",
        {"workspace_id": WORKSPACE_ID, "project_path": str(PROJECT_PATH)},
    )
    output["capture_ila"] = server.invoke(
        "capture_ila",
        {
            "workspace_id": WORKSPACE_ID,
            "hw_server_url": HW_SERVER_URL,
            "device_part": DEVICE_PART,
        },
    )

    for key in ("open_project", "capture_ila"):
        response = output.get(key)
        if isinstance(response, dict) and response.get("status") == "accepted":
            output[f"{key}_task"] = server.invoke("get_task", {"task_id": response["task_id"]})

    output["session_snapshot"] = server.invoke("get_session_snapshot", {"workspace_id": WORKSPACE_ID})

    REPORT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False), encoding="utf-8")
    print(REPORT_PATH)


if __name__ == "__main__":
    main()

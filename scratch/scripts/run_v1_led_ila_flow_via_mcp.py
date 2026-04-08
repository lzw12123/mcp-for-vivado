from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from fpga_mcp.mcp import FpgaMcpServer


def main() -> None:
    project_path = Path(r"C:\UCAS\program\vivado_prj\test_mcp\test_mcp.xpr")
    report_path = Path(r"D:\ai_playgraund\vivado_mcp\scratch\reports\v1_mcp_led_ila_flow_report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)

    server = FpgaMcpServer()
    workspace_id = "ws_test_mcp_v1_led_ila"

    output: dict[str, object] = {}
    output["discover_toolchains"] = server.invoke(
        "discover_toolchains",
        {"search_paths": [r"C:\Xilinx\2025.2\Vivado", r"C:\Xilinx\Vivado\2020.2", r"C:\Xilinx\Vivado\2018.3"]},
    )
    output["set_toolchain_binding"] = server.invoke(
        "set_toolchain_binding",
        {"workspace_id": workspace_id, "toolchain_id": "vivado_2025_2"},
    )
    output["open_project"] = server.invoke(
        "open_project",
        {"workspace_id": workspace_id, "project_path": str(project_path)},
    )
    output["configure_debug_ila"] = server.invoke(
        "configure_debug_ila",
        {
            "workspace_id": workspace_id,
            "clock_port": "clk",
            "probe_ports": ["led0", "led1", "led2"],
            "ila_core_name": "u_ila_leds",
            "sample_depth": 1024,
        },
    )
    output["run_synthesis"] = server.invoke("run_synthesis", {"workspace_id": workspace_id})
    output["run_implementation"] = server.invoke("run_implementation", {"workspace_id": workspace_id})
    output["generate_bitstream"] = server.invoke("generate_bitstream", {"workspace_id": workspace_id})
    output["download_bitstream"] = server.invoke(
        "download_bitstream",
        {"workspace_id": workspace_id, "hw_server_url": "127.0.0.1:3121", "device_part": "xc7z020"},
    )
    output["probe_hardware"] = server.invoke(
        "probe_hardware",
        {"workspace_id": workspace_id, "hw_server_url": "127.0.0.1:3121", "device_part": "xc7z020"},
    )

    for key in (
        "configure_debug_ila",
        "run_synthesis",
        "run_implementation",
        "generate_bitstream",
        "download_bitstream",
        "probe_hardware",
    ):
        response = output.get(key)
        if isinstance(response, dict) and response.get("status") == "accepted":
            output[f"{key}_task"] = server.invoke("get_task", {"task_id": response["task_id"]})

    report_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(report_path)


if __name__ == "__main__":
    main()

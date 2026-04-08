from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fpga_mcp.mcp.server import FpgaMcpServer
from fpga_mcp.orchestration import VisibleStep
from fpga_mcp.session import resolve_visible_step_route
from fpga_mcp.session.manager import _build_navigation_script


TOOLCHAIN_SEARCH_ROOT = Path(r"C:\Xilinx\2025.2")
VIVADO_BAT = TOOLCHAIN_SEARCH_ROOT / "Vivado" / "bin" / "vivado.bat"
RUN_ID = uuid4().hex[:8]
WORK_ROOT = ROOT / ".tmp_v2_gui_validation" / RUN_ID
PROJECT_DIR = WORK_ROOT / "v2_demo_project"
PROJECT_NAME = "v2_gui_demo"
PROJECT_PATH = PROJECT_DIR / f"{PROJECT_NAME}.xpr"
TOP_FILE = PROJECT_DIR / "rtl" / "top.v"
TB_FILE = PROJECT_DIR / "sim" / "tb_top.v"
BASE_XDC = PROJECT_DIR / "constraints" / "base.xdc"
CREATE_TCL = WORK_ROOT / "create_v2_project.tcl"
CREATE_LOG = WORK_ROOT / "create_v2_project.log"
CREATE_JOU = WORK_ROOT / "create_v2_project.jou"
RESULT_JSON = WORK_ROOT / "v2_gui_visibility_results.json"


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _run_command(argv: list[str], *, cwd: str | None = None, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "XILINX_VIVADO": str(TOOLCHAIN_SEARCH_ROOT / "Vivado")}
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def prepare_fixture() -> dict[str, str]:
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _write_text(
        TOP_FILE,
        "module top(\n"
        "  input  wire clk,\n"
        "  output wire led\n"
        ");\n"
        "  reg led_r = 1'b0;\n"
        "  always @(posedge clk) begin\n"
        "    led_r <= ~led_r;\n"
        "  end\n"
        "  assign led = led_r;\n"
        "endmodule\n",
    )
    _write_text(
        TB_FILE,
        "`timescale 1ns/1ps\n"
        "module tb_top;\n"
        "  reg clk = 1'b0;\n"
        "  wire led;\n"
        "  top dut(.clk(clk), .led(led));\n"
        "  always #5 clk = ~clk;\n"
        "  initial begin\n"
        "    #100;\n"
        "    $finish;\n"
        "  end\n"
        "endmodule\n",
    )
    _write_text(BASE_XDC, "create_clock -period 10.000 [get_ports clk]\n")

    create_script = f"""
create_project {{{PROJECT_NAME}}} {{{PROJECT_DIR}}} -part {{xc7z020clg400-1}} -force
add_files [list {{{TOP_FILE}}}]
add_files -fileset constrs_1 [list {{{BASE_XDC}}}]
add_files -fileset sim_1 [list {{{TB_FILE}}}]
set_property top top [current_fileset]
set_property top tb_top [get_filesets sim_1]
update_compile_order -fileset sources_1
update_compile_order -fileset sim_1
create_bd_design {{design_1}}
validate_bd_design
save_bd_design
catch {{close_bd_design [get_bd_designs design_1]}}
close_project
puts {{FPGA_MCP_V2_GUI_PROJECT_DONE}}
"""
    _write_text(CREATE_TCL, create_script.strip() + "\n")

    completed = _run_command(
        [
            str(VIVADO_BAT),
            "-mode",
            "batch",
            "-source",
            str(CREATE_TCL),
            "-log",
            str(CREATE_LOG),
            "-journal",
            str(CREATE_JOU),
        ],
        cwd=str(WORK_ROOT),
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "Failed to create the v2 GUI visibility fixture project.\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    _assert(PROJECT_PATH.exists(), f"Expected project to exist: {PROJECT_PATH}")
    bd_files = sorted(PROJECT_DIR.glob("**/*.bd"))
    _assert(bd_files, "Expected at least one Block Design file in the fixture project.")
    return {
        "project_path": str(PROJECT_PATH),
        "block_design_path": str(bd_files[0]),
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def _unwrap_ok(response: dict[str, Any]) -> dict[str, Any]:
    _assert(response["status"] == "ok", f"Expected ok response, got: {response}")
    return response["result"]


def _get_task_result(server: FpgaMcpServer, accepted: dict[str, Any]) -> dict[str, Any]:
    _assert(accepted["status"] == "accepted", f"Expected accepted response, got: {accepted}")
    task_id = accepted["task_id"]
    result = server.invoke("get_task", {"task_id": task_id})
    payload = _unwrap_ok(result)
    return {"task": payload["task"], "result": payload["result"]}


def _session_snapshot(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    response = server.invoke("get_session_snapshot", {"workspace_id": workspace_id})
    payload = _unwrap_ok(response)
    _assert(payload["session"] is not None, "Expected a live session snapshot.")
    return payload["session"]


def _sync_visible_step(
    server: FpgaMcpServer,
    session_id: str,
    step: VisibleStep,
    *,
    project_path: str | None,
    file_paths: list[str] | None = None,
    report_paths: list[str] | None = None,
) -> dict[str, Any]:
    result = server.orchestrator.session_manager.sync_visible_step(
        session_id,
        step,
        project_path=project_path,
        file_paths=file_paths or [],
        report_paths=report_paths or [],
    )
    payload = result.to_dict()
    _assert(payload["success"] is True, f"Expected visible step {step.value} to succeed, got: {payload}")
    return payload


def main() -> int:
    _assert(VIVADO_BAT.exists(), f"Vivado executable not found: {VIVADO_BAT}")
    fixture = prepare_fixture()
    server = FpgaMcpServer()
    try:
        toolchains = _unwrap_ok(
            server.invoke("discover_toolchains", {"search_paths": [str(TOOLCHAIN_SEARCH_ROOT)]})
        )["toolchains"]
        _assert(toolchains, "No Vivado toolchains were discovered for v2 GUI validation.")
        toolchain_id = toolchains[0]["toolchain_id"]
        _unwrap_ok(server.invoke("set_toolchain_binding", {"workspace_id": "ws_v2_gui", "toolchain_id": toolchain_id}))

        open_task = _get_task_result(
            server,
            server.invoke("open_project", {"workspace_id": "ws_v2_gui", "project_path": fixture["project_path"]}),
        )
        snapshot = _session_snapshot(server, "ws_v2_gui")
        session_id = snapshot["session_id"]

        block_design = _sync_visible_step(
            server,
            session_id,
            VisibleStep.BLOCK_DESIGN_OPENED,
            project_path=fixture["project_path"],
            file_paths=[fixture["block_design_path"]],
        )
        simulation = _sync_visible_step(
            server,
            session_id,
            VisibleStep.SIMULATION_RESULT_OPENED,
            project_path=fixture["project_path"],
        )
        final_snapshot = _session_snapshot(server, "ws_v2_gui")

        results = {
            "run_id": RUN_ID,
            "fixture": fixture,
            "open_project": open_task,
            "block_design_opened": block_design,
            "simulation_result_opened": simulation,
            "final_session_snapshot": final_snapshot,
            "routes": {
                "block_design_opened": resolve_visible_step_route(VisibleStep.BLOCK_DESIGN_OPENED, "2025.2").to_dict(),
                "simulation_result_opened": resolve_visible_step_route(
                    VisibleStep.SIMULATION_RESULT_OPENED, "2025.2"
                ).to_dict(),
                "ila_config_opened": resolve_visible_step_route(VisibleStep.ILA_CONFIG_OPENED, "2025.2").to_dict(),
                "ila_capture_opened": resolve_visible_step_route(VisibleStep.ILA_CAPTURE_OPENED, "2025.2").to_dict(),
            },
            "script_samples": {
                "ila_config_opened": _build_navigation_script(
                    VisibleStep.ILA_CONFIG_OPENED,
                    project_path=None,
                    report_paths=[],
                    file_paths=["hw_ila_1"],
                ),
                "ila_capture_opened": _build_navigation_script(
                    VisibleStep.ILA_CAPTURE_OPENED,
                    project_path=None,
                    report_paths=[],
                    file_paths=["hw_ila_1"],
                ),
            },
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        snapshot_response = server.invoke("get_session_snapshot", {"workspace_id": "ws_v2_gui"})
        if snapshot_response.get("status") == "ok":
            session = snapshot_response.get("result", {}).get("session")
            if session and session.get("session_id"):
                server.orchestrator.session_manager.close_session(session["session_id"])


if __name__ == "__main__":
    raise SystemExit(main())

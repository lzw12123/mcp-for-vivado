from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fpga_mcp.mcp.server import FpgaMcpServer
from fpga_mcp.orchestration import VisibleStep
from fpga_mcp.session import CallableVivadoGuiDriver


TOOLCHAIN_SEARCH_ROOT = Path(r"C:\Xilinx\2025.2")
VIVADO_BAT = TOOLCHAIN_SEARCH_ROOT / "Vivado" / "bin" / "vivado.bat"
RUN_ID = uuid4().hex[:8]
WORK_ROOT = ROOT / ".tmp_phase_e_gui_validation" / RUN_ID
PROJECT_DIR = WORK_ROOT / "demo_project"
PROJECT_NAME = "phase_e_demo"
PROJECT_PATH = PROJECT_DIR / f"{PROJECT_NAME}.xpr"
TOP_FILE = PROJECT_DIR / "rtl" / "top.v"
BASE_XDC = PROJECT_DIR / "constraints" / "base.xdc"
EXTRA_SOURCE = PROJECT_DIR / "rtl" / "helper.v"
EXTRA_XDC = PROJECT_DIR / "constraints" / "extra.xdc"
CREATE_TCL = WORK_ROOT / "create_project.tcl"
CREATE_LOG = WORK_ROOT / "create_project.log"
CREATE_JOU = WORK_ROOT / "create_project.jou"
RESULT_JSON = WORK_ROOT / "phase_e_results.json"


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
    _write_text(BASE_XDC, "create_clock -period 10.000 [get_ports clk]\n")
    _write_text(
        EXTRA_SOURCE,
        "module helper;\n"
        "endmodule\n",
    )
    _write_text(EXTRA_XDC, "# extra constraints opened during phase E GUI validation\n")

    create_script = f"""
create_project {{{PROJECT_NAME}}} {{{PROJECT_DIR}}} -part {{xc7z020clg400-1}} -force
add_files [list {{{TOP_FILE}}}]
add_files -fileset constrs_1 [list {{{BASE_XDC}}}]
set_property top top [current_fileset]
update_compile_order -fileset sources_1
close_project
puts {{FPGA_MCP_PHASE_E_CREATE_PROJECT_DONE}}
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
            "Failed to create the phase E Vivado fixture project.\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    _assert(PROJECT_PATH.exists(), f"Expected project to exist: {PROJECT_PATH}")
    return {
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "project_path": str(PROJECT_PATH),
    }


def _unwrap_ok(response: dict[str, Any]) -> dict[str, Any]:
    _assert(response["status"] == "ok", f"Expected ok response, got: {response}")
    return response["result"]


def _get_task_result(server: FpgaMcpServer, accepted: dict[str, Any]) -> dict[str, Any]:
    _assert(accepted["status"] == "accepted", f"Expected accepted response, got: {accepted}")
    task_id = accepted["task_id"]
    result = server.invoke("get_task", {"task_id": task_id})
    payload = _unwrap_ok(result)
    return {
        "task": payload["task"],
        "result": payload["result"],
    }


def _session_snapshot(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    response = server.invoke("get_session_snapshot", {"workspace_id": workspace_id})
    payload = _unwrap_ok(response)
    _assert(payload["session"] is not None, "Expected a live session snapshot.")
    return payload["session"]


def _validate_positive_flow(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    evidence: dict[str, Any] = {}

    toolchains = _unwrap_ok(
        server.invoke(
            "discover_toolchains",
            {"search_paths": [str(TOOLCHAIN_SEARCH_ROOT)]},
        )
    )["toolchains"]
    _assert(toolchains, "No Vivado toolchains were discovered for phase E validation.")
    toolchain_id = toolchains[0]["toolchain_id"]
    evidence["toolchains"] = toolchains
    evidence["binding"] = _unwrap_ok(
        server.invoke(
            "set_toolchain_binding",
            {"workspace_id": workspace_id, "toolchain_id": toolchain_id},
        )
    )

    open_task = _get_task_result(
        server,
        server.invoke(
            "open_project",
            {"workspace_id": workspace_id, "project_path": str(PROJECT_PATH)},
        ),
    )
    open_snapshot = _session_snapshot(server, workspace_id)
    session_id = open_snapshot["session_id"]
    evidence["project_opened"] = {"task": open_task, "snapshot": open_snapshot}
    _assert(open_task["result"]["state"] == "succeeded", "open_project did not succeed.")
    _assert(open_task["result"]["visible_step_status"]["step"] == "project_opened", "Wrong visible step for open_project.")
    _assert(open_snapshot["process_id"], "GUI session process_id missing after open_project.")
    _assert(open_snapshot["control_port"], "GUI session control_port missing after open_project.")

    probe = server.orchestrator.session_manager.probe_session(session_id).to_dict()
    evidence["probe_after_open"] = probe
    _assert(probe["state"] == "ready", f"Unexpected probe state after open_project: {probe}")

    source_task = _get_task_result(
        server,
        server.invoke(
            "add_sources",
            {"workspace_id": workspace_id, "paths": [str(EXTRA_SOURCE)]},
        ),
    )
    source_snapshot = _session_snapshot(server, workspace_id)
    evidence["sources_updated"] = {"task": source_task, "snapshot": source_snapshot}
    _assert(source_task["result"]["state"] == "succeeded", "add_sources did not succeed.")
    _assert(source_task["result"]["visible_step_status"]["step"] == "sources_updated", "Wrong visible step for add_sources.")
    _assert(source_snapshot["session_id"] == session_id, "Session was not reused for add_sources.")

    constraint_task = _get_task_result(
        server,
        server.invoke(
            "add_constraints",
            {"workspace_id": workspace_id, "paths": [str(EXTRA_XDC)]},
        ),
    )
    constraint_snapshot = _session_snapshot(server, workspace_id)
    evidence["constraints_updated"] = {"task": constraint_task, "snapshot": constraint_snapshot}
    _assert(constraint_task["result"]["state"] == "succeeded", "add_constraints did not succeed.")
    _assert(
        constraint_task["result"]["visible_step_status"]["step"] == "constraints_updated",
        "Wrong visible step for add_constraints.",
    )
    _assert(constraint_snapshot["session_id"] == session_id, "Session was not reused for add_constraints.")

    synth_task = _get_task_result(server, server.invoke("run_synthesis", {"workspace_id": workspace_id}))
    synth_snapshot = _session_snapshot(server, workspace_id)
    evidence["synthesis_completed"] = {"task": synth_task, "snapshot": synth_snapshot}
    _assert(synth_task["result"]["state"] == "succeeded", "run_synthesis did not succeed.")
    _assert(synth_task["result"]["visible_step_status"]["step"] == "synthesis_completed", "Wrong visible step for run_synthesis.")
    _assert(synth_snapshot["session_id"] == session_id, "Session was not reused for run_synthesis.")

    impl_task = _get_task_result(server, server.invoke("run_implementation", {"workspace_id": workspace_id}))
    impl_snapshot = _session_snapshot(server, workspace_id)
    evidence["implementation_completed"] = {"task": impl_task, "snapshot": impl_snapshot}
    _assert(impl_task["result"]["state"] == "succeeded", "run_implementation did not succeed.")
    _assert(
        impl_task["result"]["visible_step_status"]["step"] == "implementation_completed",
        "Wrong visible step for run_implementation.",
    )
    _assert(impl_snapshot["session_id"] == session_id, "Session was not reused for run_implementation.")

    timing_task = _get_task_result(server, server.invoke("read_timing_summary", {"workspace_id": workspace_id}))
    timing_snapshot = _session_snapshot(server, workspace_id)
    evidence["timing_report_opened"] = {"task": timing_task, "snapshot": timing_snapshot}
    _assert(timing_task["result"]["state"] == "succeeded", "read_timing_summary did not succeed.")
    _assert(
        timing_task["result"]["visible_step_status"]["step"] == "timing_report_opened",
        "Wrong visible step for read_timing_summary.",
    )
    _assert(timing_snapshot["session_id"] == session_id, "Session was not reused for read_timing_summary.")

    return evidence


def _validate_degraded_partial_success(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    manager = server.orchestrator.session_manager
    original_driver = manager._driver
    manager._driver = CallableVivadoGuiDriver(lambda *_args, **_kwargs: False)
    try:
        degraded_task = _get_task_result(server, server.invoke("read_timing_summary", {"workspace_id": workspace_id}))
    finally:
        manager._driver = original_driver

    snapshot = _session_snapshot(server, workspace_id)
    _assert(degraded_task["result"]["state"] == "partial_success", "Expected partial_success when visibility sync fails.")
    _assert(degraded_task["result"]["visible_step_status"]["degraded"] is True, "Expected degraded visible_step_status.")
    _assert(
        any(item.get("category") == "visibility_error" for item in degraded_task["result"]["warnings"]),
        "Expected visibility_error warning on degraded partial_success task.",
    )
    _assert(snapshot["state"] == "degraded", f"Expected session to be degraded, got: {snapshot['state']}")
    return {"task": degraded_task, "snapshot": snapshot}


def _validate_close_project(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    response = _unwrap_ok(server.invoke("close_project", {"workspace_id": workspace_id}))
    snapshot = _session_snapshot(server, workspace_id)
    _assert(response["closed_project_path"] == str(PROJECT_PATH), "close_project returned the wrong project path.")
    _assert(snapshot["project_path"] is None, "close_project did not clear session project_path.")
    return {"response": response, "snapshot": snapshot}


def _validate_lost_session(server: FpgaMcpServer, workspace_id: str) -> dict[str, Any]:
    reopen_task = _get_task_result(
        server,
        server.invoke(
            "open_project",
            {"workspace_id": workspace_id, "project_path": str(PROJECT_PATH)},
        ),
    )
    snapshot = _session_snapshot(server, workspace_id)
    session_id = snapshot["session_id"]
    process_id = snapshot["process_id"]
    _assert(process_id, "Expected process_id before lost-session validation.")

    kill = subprocess.run(
        ["taskkill", "/PID", str(process_id), "/T", "/F"],
        capture_output=True,
        text=True,
        check=False,
    )
    probe = server.orchestrator.session_manager.probe_session(session_id).to_dict()
    _assert(probe["state"] == "lost", f"Expected lost session probe state, got: {probe}")

    action = server.orchestrator.session_manager.sync_visible_step(
        session_id,
        VisibleStep.PROJECT_OPENED,
        project_path=str(PROJECT_PATH),
    ).to_dict()
    _assert(action["success"] is False, "Expected lost session visible-step sync to fail.")
    _assert(action["session_state"] == "lost", f"Expected lost session_state, got: {action}")
    _assert(action["error"]["category"] == "visibility_error", "Expected visibility_error on lost session sync.")

    return {
        "reopen_task": reopen_task,
        "snapshot_before_kill": snapshot,
        "kill": {
            "return_code": kill.returncode,
            "stdout": kill.stdout,
            "stderr": kill.stderr,
        },
        "probe_after_kill": probe,
        "sync_visible_step_after_kill": action,
    }


def main() -> int:
    _assert(VIVADO_BAT.exists(), f"Vivado executable not found: {VIVADO_BAT}")
    fixture = prepare_fixture()
    server = FpgaMcpServer()
    try:
        results = {
            "run_id": RUN_ID,
            "fixture": fixture,
            "positive_flow": _validate_positive_flow(server, "ws_phase_e"),
            "degraded_partial_success": _validate_degraded_partial_success(server, "ws_phase_e"),
            "close_project": _validate_close_project(server, "ws_phase_e"),
            "lost_session": _validate_lost_session(server, "ws_phase_e"),
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        for workspace_id in ("ws_phase_e",):
            snapshot_response = server.invoke("get_session_snapshot", {"workspace_id": workspace_id})
            if snapshot_response.get("status") != "ok":
                continue
            session = snapshot_response.get("result", {}).get("session")
            if not session:
                continue
            session_id = session.get("session_id")
            if session_id:
                server.orchestrator.session_manager.close_session(session_id)


if __name__ == "__main__":
    raise SystemExit(main())

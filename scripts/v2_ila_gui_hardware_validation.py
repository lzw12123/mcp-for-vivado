from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fpga_mcp.orchestration.manager import InMemoryTaskManager
from fpga_mcp.orchestration.models import TaskType, VisibleStep, WorkspaceContext
from fpga_mcp.orchestration.orchestrator import Orchestrator
from fpga_mcp.session import InMemoryVivadoSessionManager


TOOLCHAIN_ROOT = Path(r"C:\Xilinx\2025.2\Vivado")
VIVADO_BAT = TOOLCHAIN_ROOT / "bin" / "vivado.bat"
HW_SERVER_BAT = TOOLCHAIN_ROOT / "bin" / "hw_server.bat"
HW_SERVER_HOST = "127.0.0.1"
DEFAULT_HW_SERVER_PORT = 3121
RUN_ID = uuid4().hex[:8]
WORK_ROOT = ROOT / ".tmp_v2_ila_gui_validation" / RUN_ID
DISCOVERY_TCL = WORK_ROOT / "hw_discovery.tcl"
DISCOVERY_LOG = WORK_ROOT / "hw_discovery.log"
DISCOVERY_JOU = WORK_ROOT / "hw_discovery.jou"
RESULT_JSON = WORK_ROOT / "v2_ila_gui_hardware_results.json"


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _port_is_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def _wait_for_port(host: str, port: int, timeout_sec: float) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if _port_is_open(host, port):
            return True
        time.sleep(0.5)
    return False


def _run_command(argv: list[str], *, cwd: str | None = None, timeout: int = 1800) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "XILINX_VIVADO": str(TOOLCHAIN_ROOT)}
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _pick_hw_server_port() -> int:
    if _port_is_open(HW_SERVER_HOST, DEFAULT_HW_SERVER_PORT):
        return DEFAULT_HW_SERVER_PORT
    for candidate in (33121, 34121, 35121, 36121):
        if not _port_is_open(HW_SERVER_HOST, candidate):
            return candidate
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HW_SERVER_HOST, 0))
        return int(sock.getsockname()[1])


def _start_hw_server_if_needed(port: int) -> tuple[bool, subprocess.Popen[str] | None]:
    if _port_is_open(HW_SERVER_HOST, port):
        return False, None
    process = subprocess.Popen(
        [str(HW_SERVER_BAT), f"-sTCP::{port}"],
        cwd=str(HW_SERVER_BAT.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if not _wait_for_port(HW_SERVER_HOST, port, timeout_sec=15.0):
        process.terminate()
        raise RuntimeError(f"Failed to start local hw_server on {HW_SERVER_HOST}:{port}")
    return True, process


def _stop_process(process: subprocess.Popen[str] | None) -> None:
    if process is None:
        return
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def _build_discovery_script(hw_server_port: int) -> str:
    return f"""
proc fpga_mcp_safe_prop {{prop obj}} {{
    set value ""
    catch {{set value [get_property $prop $obj]}}
    return $value
}}

proc fpga_mcp_select_hw_device {{part_hint}} {{
    set hw_devices [get_hw_devices]
    if {{[llength $hw_devices] == 0}} {{
        error "No hardware devices are available in Hardware Manager."
    }}

    set part_match ""
    set fpga_fallback ""
    foreach device $hw_devices {{
        set part [string tolower [fpga_mcp_safe_prop PART $device]]
        set name [string tolower [fpga_mcp_safe_prop NAME $device]]
        if {{$part_hint ne "" && $part eq [string tolower $part_hint]}} {{
            set part_match $device
            break
        }}
        if {{$fpga_fallback eq "" && $part ne "" && ![string match "*arm_dap*" $name]}} {{
            set fpga_fallback $device
        }}
    }}
    if {{$part_match ne ""}} {{
        return $part_match
    }}
    if {{$fpga_fallback ne ""}} {{
        return $fpga_fallback
    }}
    error "Unable to resolve an FPGA hardware device from the current target."
}}

open_hw_manager
if {{[catch {{connect_hw_server -url {HW_SERVER_HOST}:{hw_server_port}}} connect_err]}} {{
    puts "FPGA_MCP:connect_error=$connect_err"
    exit 0
}}
puts "FPGA_MCP:connect_ok=1"

set hw_targets [get_hw_targets]
puts "FPGA_MCP:target_count=[llength $hw_targets]"
set idx 0
foreach target $hw_targets {{
    puts "FPGA_MCP:target=$idx|[fpga_mcp_safe_prop NAME $target]|[fpga_mcp_safe_prop IS_OPENED $target]"
    incr idx
}}

if {{[llength $hw_targets] == 0}} {{
    exit 0
}}

current_hw_target [lindex $hw_targets 0]
if {{[catch {{open_hw_target}} open_target_err]}} {{
    puts "FPGA_MCP:open_target_error=$open_target_err"
    exit 0
}}
puts "FPGA_MCP:open_target_ok=1"

set hw_devices [get_hw_devices]
puts "FPGA_MCP:device_count=[llength $hw_devices]"
set didx 0
foreach device $hw_devices {{
    puts "FPGA_MCP:device=$didx|[fpga_mcp_safe_prop PART $device]|[fpga_mcp_safe_prop PROGRAM.FILE $device]|"
    incr didx
}}

if {{[llength $hw_devices] == 0}} {{
    exit 0
}}

set active_device [fpga_mcp_select_hw_device xc7z020]
puts "FPGA_MCP:active_device_part=[fpga_mcp_safe_prop PART $active_device]"
puts "FPGA_MCP:active_device_name=[fpga_mcp_safe_prop NAME $active_device]"
catch {{current_hw_device $active_device}}
catch {{refresh_hw_device $active_device}}

set hw_ilas [get_hw_ilas]
puts "FPGA_MCP:ila_count=[llength $hw_ilas]"
set iidx 0
foreach ila $hw_ilas {{
    puts "FPGA_MCP:ila=$iidx|[fpga_mcp_safe_prop CELL_NAME $ila]|[fpga_mcp_safe_prop STATUS $ila]"
    if {{$iidx == 0}} {{
        if {{[catch {{set capture_data [upload_hw_ila_data $ila]}} upload_err]}} {{
            puts "FPGA_MCP:capture_probe=initial_error|$upload_err"
            if {{[catch {{run_hw_ila -trigger_now $ila}} trigger_err]}} {{
                puts "FPGA_MCP:capture_probe=trigger_error|$trigger_err"
            }} else {{
                puts "FPGA_MCP:capture_probe=trigger_started"
                catch {{wait_on_hw_ila $ila}}
                if {{[catch {{set capture_data [upload_hw_ila_data $ila]}} upload_err_after]}} {{
                    puts "FPGA_MCP:capture_probe=final_error|$upload_err_after"
                }} else {{
                    puts "FPGA_MCP:capture_probe=ok|$capture_data"
                }}
            }}
        }} else {{
            puts "FPGA_MCP:capture_probe=ok|$capture_data"
        }}
    }}
    incr iidx
}}
"""


def _parse_discovery_output(stdout: str, stderr: str) -> dict[str, Any]:
    result: dict[str, Any] = {
        "stdout": stdout,
        "stderr": stderr,
        "targets": [],
        "devices": [],
        "ilas": [],
        "target_count": 0,
        "device_count": 0,
        "ila_count": 0,
        "connect_ok": False,
        "connect_error": None,
        "open_target_ok": False,
        "open_target_error": None,
        "active_device_part": None,
        "active_device_name": None,
        "capture_probe": None,
    }
    for raw_line in stdout.splitlines():
        line = raw_line.strip()
        if not line.startswith("FPGA_MCP:"):
            continue
        payload = line[len("FPGA_MCP:") :]
        key, _, value = payload.partition("=")
        if key == "connect_ok":
            result["connect_ok"] = value == "1"
        elif key == "connect_error":
            result["connect_error"] = value
        elif key == "target_count":
            result["target_count"] = int(value or "0")
        elif key == "open_target_ok":
            result["open_target_ok"] = value == "1"
        elif key == "open_target_error":
            result["open_target_error"] = value
        elif key == "active_device_part":
            result["active_device_part"] = value
        elif key == "active_device_name":
            result["active_device_name"] = value
        elif key == "device_count":
            result["device_count"] = int(value or "0")
        elif key == "ila_count":
            result["ila_count"] = int(value or "0")
        elif key == "target":
            idx, name, is_opened = (value.split("|", 2) + ["", ""])[:3]
            result["targets"].append({"index": int(idx), "name": name, "is_opened": is_opened})
        elif key == "device":
            idx, part, program_file, is_programmed = (value.split("|", 3) + ["", "", ""])[:4]
            result["devices"].append(
                {
                    "index": int(idx),
                    "part": part,
                    "program_file": program_file,
                    "is_programmed": is_programmed,
                }
            )
        elif key == "ila":
            idx, cell_name, status = (value.split("|", 2) + ["", ""])[:3]
            result["ilas"].append({"index": int(idx), "cell_name": cell_name, "status": status})
        elif key == "capture_probe":
            result["capture_probe"] = value
    return result


def _run_discovery(hw_server_port: int) -> dict[str, Any]:
    discovery_script = _build_discovery_script(hw_server_port).strip() + "\n"
    _write_text(DISCOVERY_TCL, discovery_script)
    completed = _run_command(
        [
            str(VIVADO_BAT),
            "-mode",
            "batch",
            "-source",
            str(DISCOVERY_TCL),
            "-log",
            str(DISCOVERY_LOG),
            "-journal",
            str(DISCOVERY_JOU),
        ],
        cwd=str(WORK_ROOT),
    )
    parsed = _parse_discovery_output(completed.stdout, completed.stderr)
    parsed["return_code"] = completed.returncode
    return parsed


def _ensure_gui_session() -> tuple[InMemoryVivadoSessionManager, Any]:
    manager = InMemoryVivadoSessionManager()
    acquire = manager.ensure_session(
        workspace_id="ws_v2_ila_hw",
        toolchain_id="vivado_2025_2",
        tool_name="Vivado",
        version="2025.2",
        install_path=str(TOOLCHAIN_ROOT),
        executable_path=str(VIVADO_BAT),
        platform="windows",
        project_path=None,
        lease_owner_task_id="task_ila_hw_validation",
        allow_reuse=False,
        require_project_match=False,
    )
    if acquire.error or acquire.session is None:
        raise RuntimeError(f"Failed to launch GUI session: {acquire.reason}")
    return manager, acquire.session


def _serialize_action_result(result: Any) -> dict[str, Any]:
    if hasattr(result, "to_dict"):
        return result.to_dict()
    return result


def _validate_partial_success(manager: InMemoryVivadoSessionManager, session_id: str, ila_name: str | None) -> dict[str, Any]:
    orchestrator = Orchestrator()
    orchestrator.session_manager = manager
    orchestrator.task_manager = InMemoryTaskManager()
    task = orchestrator.task_manager.create_task("ws_v2_ila_hw", TaskType.OPEN_PROJECT, session_id=session_id)
    orchestrator.task_manager.start_task(task)
    workspace = WorkspaceContext(workspace_id="ws_v2_ila_hw", active_project_path=None, active_session_id=session_id)
    visible_status, warnings, summary, state = orchestrator._finalize_with_visibility(
        task,
        workspace,
        step=VisibleStep.ILA_CONFIG_OPENED,
        success_summary="ILA config visible step succeeded.",
        degraded_summary="ILA config visible step degraded.",
        degraded_message="ILA config visible step degraded in real hardware validation.",
        file_paths=[ila_name] if ila_name else [],
    )
    return {
        "visible_step_status": visible_status.to_dict(),
        "warnings": warnings,
        "summary": summary,
        "state": state.value,
    }


def main() -> int:
    _assert(VIVADO_BAT.exists(), f"Vivado executable not found: {VIVADO_BAT}")
    _assert(HW_SERVER_BAT.exists(), f"hw_server executable not found: {HW_SERVER_BAT}")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)

    hw_server_port = _pick_hw_server_port()
    started_hw_server, hw_server_process = _start_hw_server_if_needed(hw_server_port)
    manager: InMemoryVivadoSessionManager | None = None
    session = None
    try:
        discovery = _run_discovery(hw_server_port)
        first_ila = discovery["ilas"][0]["cell_name"] if discovery["ilas"] else None

        manager, session = _ensure_gui_session()
        config_result = None
        capture_result = None
        degraded_result = None
        partial_success_result = None
        lost_result = None

        config_result = _serialize_action_result(
            manager.sync_visible_step(
                session.session_id,
                VisibleStep.ILA_CONFIG_OPENED,
                project_path=None,
                file_paths=[first_ila] if first_ila else [],
            )
        )

        capture_ready = discovery["capture_probe"] is not None and discovery["capture_probe"].startswith("ok|")
        if capture_ready:
            capture_result = _serialize_action_result(
                manager.sync_visible_step(
                    session.session_id,
                    VisibleStep.ILA_CAPTURE_OPENED,
                    project_path=None,
                    file_paths=[first_ila] if first_ila else [],
                )
            )
        else:
            capture_result = _serialize_action_result(
                manager.sync_visible_step(
                    session.session_id,
                    VisibleStep.ILA_CAPTURE_OPENED,
                    project_path=None,
                    file_paths=[first_ila] if first_ila else [],
                )
            )

        if started_hw_server:
            _stop_process(hw_server_process)
            hw_server_process = None
            degraded_result = _serialize_action_result(
                manager.sync_visible_step(
                    session.session_id,
                    VisibleStep.ILA_CONFIG_OPENED,
                    project_path=None,
                    file_paths=[first_ila] if first_ila else [],
                )
            )
            partial_success_result = _validate_partial_success(manager, session.session_id, first_ila)

        kill = subprocess.run(
            ["taskkill", "/PID", str(session.process_id), "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        time.sleep(2.0)
        probe_after_kill = manager.probe_session(session.session_id).to_dict()
        lost_result = _serialize_action_result(
            manager.sync_visible_step(
                session.session_id,
                VisibleStep.ILA_CONFIG_OPENED,
                project_path=None,
                file_paths=[first_ila] if first_ila else [],
            )
        )

        results = {
            "run_id": RUN_ID,
            "environment": {
                "vivado_bat": str(VIVADO_BAT),
                "hw_server_bat": str(HW_SERVER_BAT),
                "hw_server_port": hw_server_port,
                "started_hw_server": started_hw_server,
            },
            "hardware_discovery": discovery,
            "gui_session": session.to_dict(),
            "ila_config_opened": config_result,
            "ila_capture_opened": capture_result,
            "degraded_visibility_error": degraded_result,
            "partial_success_check": partial_success_result,
            "lost_session_check": {
                "kill": {
                    "return_code": kill.returncode,
                    "stdout": kill.stdout,
                    "stderr": kill.stderr,
                },
                "probe_after_kill": probe_after_kill,
                "sync_result": lost_result,
            },
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        if manager is not None and session is not None:
            try:
                manager.close_session(session.session_id)
            except Exception:
                pass
        _stop_process(hw_server_process)


if __name__ == "__main__":
    raise SystemExit(main())

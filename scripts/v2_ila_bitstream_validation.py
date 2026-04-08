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

from fpga_mcp.toolchain import (  # noqa: E402
    DetectedToolchain,
    NativeIlaMinimalSpec,
    SubprocessVivadoRunner,
    SupportedPlatform,
    VivadoCommandBuilder,
    VivadoCommandSpec,
    VivadoExecutionMode,
    VivadoV2Adapter,
)


TOOLCHAIN_ROOT = Path(r"C:\Xilinx\2025.2\Vivado")
VIVADO_BAT = TOOLCHAIN_ROOT / "bin" / "vivado.bat"
HW_SERVER_BAT = TOOLCHAIN_ROOT / "bin" / "hw_server.bat"
HW_SERVER_HOST = "127.0.0.1"
DEFAULT_HW_SERVER_PORT = 3121
TARGET_HINT = "210512180081"
DEVICE_PART = "xc7z020"
RUN_ID = uuid4().hex[:8]
WORK_ROOT = ROOT / ".tmp_v2_ila_bitstream_validation" / RUN_ID
PROJECT_DIR = WORK_ROOT / "ila_demo_project"
PROJECT_NAME = "v2_ila_demo"
PROJECT_PATH = PROJECT_DIR / f"{PROJECT_NAME}.xpr"
RESULT_JSON = WORK_ROOT / "v2_ila_bitstream_results.json"


class BatchVivadoCommandBuilder(VivadoCommandBuilder):
    def build(
        self,
        toolchain: DetectedToolchain,
        *,
        execution_mode: VivadoExecutionMode,
        script_path: str,
        cwd: str | None = None,
        log_path: str | None = None,
        journal_path: str | None = None,
    ) -> VivadoCommandSpec | None:
        argv = [
            toolchain.executable_path,
            "-mode",
            "batch",
            "-source",
            script_path,
        ]
        if log_path:
            argv.extend(["-log", log_path])
        if journal_path:
            argv.extend(["-journal", journal_path])
        return VivadoCommandSpec(
            argv=argv,
            cwd=cwd,
            env={"XILINX_VIVADO": toolchain.install_path},
            execution_mode=execution_mode,
            suppress_console_window=toolchain.platform.value == "windows",
            script_path=script_path,
            log_path=log_path,
            journal_path=journal_path,
        )


def _assert(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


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


def _pick_hw_server_port() -> int:
    if _port_is_open(HW_SERVER_HOST, DEFAULT_HW_SERVER_PORT):
        return DEFAULT_HW_SERVER_PORT
    for candidate in (33121, 34121, 35121, 36121):
        if not _port_is_open(HW_SERVER_HOST, candidate):
            return candidate
    raise RuntimeError("No free local port was available for a private hw_server instance.")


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
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=10)


def _unwrap_success(result: Any, *, label: str) -> dict[str, Any]:
    payload = result.to_dict() if hasattr(result, "to_dict") else result
    if not payload["success"]:
        raise RuntimeError(f"{label} failed:\n{json.dumps(payload, indent=2, ensure_ascii=False)}")
    return payload


def main() -> int:
    _assert(VIVADO_BAT.exists(), f"Vivado executable not found: {VIVADO_BAT}")
    _assert(HW_SERVER_BAT.exists(), f"hw_server executable not found: {HW_SERVER_BAT}")
    WORK_ROOT.mkdir(parents=True, exist_ok=True)

    toolchain = DetectedToolchain(
        toolchain_id="vivado_2025_2",
        tool_name="Vivado",
        version="2025.2",
        install_path=str(TOOLCHAIN_ROOT),
        executable_path=str(VIVADO_BAT),
        platform=SupportedPlatform.WINDOWS,
        capabilities=["project", "sources", "build", "reports", "ila", "hardware_manager"],
    )
    adapter = VivadoV2Adapter(
        runner=SubprocessVivadoRunner(),
        command_builder=BatchVivadoCommandBuilder(),
    )
    hw_server_port = _pick_hw_server_port()
    started_hw_server, hw_server_process = _start_hw_server_if_needed(hw_server_port)
    hw_server_url = f"{HW_SERVER_HOST}:{hw_server_port}"
    spec = NativeIlaMinimalSpec()

    try:
        create_result = adapter.create_project(
            toolchain,
            project_dir=str(PROJECT_DIR),
            project_name=PROJECT_NAME,
            part_or_board="xc7z020clg400-1",
            top=spec.top_name,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )
        create_payload = _unwrap_success(create_result, label="create_project")

        build_result = adapter.build_native_ila_minimal(
            toolchain,
            project_path=str(PROJECT_PATH),
            spec=spec,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            jobs=4,
        )
        build_payload = _unwrap_success(build_result, label="build_native_ila_minimal")

        program_result = adapter.program_hardware_device(
            toolchain,
            bitstream_path=build_payload["data"]["ila_debug"]["bitstream_path"],
            ltx_path=build_payload["data"]["ila_debug"]["ltx_path"],
            hw_server_url=hw_server_url,
            hw_target_substring=TARGET_HINT,
            device_part=DEVICE_PART,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )
        program_payload = _unwrap_success(program_result, label="program_hardware_device")

        results = {
            "run_id": RUN_ID,
            "environment": {
                "vivado_bat": str(VIVADO_BAT),
                "hw_server_bat": str(HW_SERVER_BAT),
                "hw_server_url": hw_server_url,
                "started_hw_server": started_hw_server,
            },
            "project_path": str(PROJECT_PATH),
            "create_project": create_payload,
            "build_native_ila_minimal": build_payload,
            "program_hardware_device": program_payload,
            "artifacts": {
                "bitstream_path": build_payload["data"]["ila_debug"]["bitstream_path"],
                "ltx_path": build_payload["data"]["ila_debug"]["ltx_path"],
                "rtl_path": build_payload["data"]["ila_debug"]["rtl_path"],
                "xci_path": build_payload["data"]["ila_debug"]["xci_path"],
            },
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        _stop_process(hw_server_process)


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import base64
import socket
import tempfile
import time
from pathlib import Path

from .models import SessionLaunchResult, VivadoSession


METADATA_FILE_NAME = "session_meta.txt"
BOOTSTRAP_FILE_NAME = "bootstrap_session.tcl"


def create_session_dir(session_id: str) -> Path:
    root = Path(tempfile.gettempdir()) / "fpga_mcp_vivado_sessions" / session_id
    root.mkdir(parents=True, exist_ok=True)
    return root


def metadata_path_for(session_dir: Path) -> Path:
    return session_dir / METADATA_FILE_NAME


def bootstrap_script_path_for(session_dir: Path) -> Path:
    return session_dir / BOOTSTRAP_FILE_NAME


def write_bootstrap_script(script_path: Path, session_dir: Path, project_path: str | None) -> None:
    project_arg = project_path or ""
    script = f"""
set fpga_mcp_session_dir [lindex $argv 0]
set fpga_mcp_initial_project [lindex $argv 1]
set fpga_mcp_metadata_path [file join $fpga_mcp_session_dir "{METADATA_FILE_NAME}"]

proc fpga_mcp_reply {{sock status payload}} {{
    set payload [string map [list "\\n" " " "\\r" " "] $payload]
    puts $sock "$status\\t$payload"
    flush $sock
}}

proc fpga_mcp_try_close {{sock}} {{
    catch {{close $sock}}
}}

proc fpga_mcp_handle_line {{sock line}} {{
    if {{$line eq "PING"}} {{
        fpga_mcp_reply $sock "OK" "PONG"
        fpga_mcp_try_close $sock
        return
    }}
    if {{$line eq "SHUTDOWN"}} {{
        fpga_mcp_reply $sock "OK" "BYE"
        fpga_mcp_try_close $sock
        after 50 exit
        return
    }}
    if {{![string match "EVAL *" $line]}} {{
        fpga_mcp_reply $sock "ERR" "Unsupported command"
        fpga_mcp_try_close $sock
        return
    }}
    set payload [string range $line 5 end]
    if {{[catch {{
        set script [binary decode base64 $payload]
        set result [uplevel #0 $script]
    }} err opts]}} {{
        set detail $err
        if {{[dict exists $opts -errorinfo]}} {{
            set detail [dict get $opts -errorinfo]
        }}
        fpga_mcp_reply $sock "ERR" $detail
    }} else {{
        fpga_mcp_reply $sock "OK" $result
    }}
    fpga_mcp_try_close $sock
}}

proc fpga_mcp_on_readable {{sock}} {{
    if {{[eof $sock]}} {{
        fpga_mcp_try_close $sock
        return
    }}
    if {{[gets $sock line] < 0}} {{
        return
    }}
    fpga_mcp_handle_line $sock $line
}}

proc fpga_mcp_accept {{sock addr port}} {{
    fconfigure $sock -buffering line -translation lf -encoding utf-8
    fileevent $sock readable [list fpga_mcp_on_readable $sock]
}}

file mkdir $fpga_mcp_session_dir
set fpga_mcp_server [socket -server fpga_mcp_accept -myaddr 127.0.0.1 0]
set fpga_mcp_sockname [fconfigure $fpga_mcp_server -sockname]
set fpga_mcp_port [lindex $fpga_mcp_sockname 2]
set fpga_mcp_meta [open $fpga_mcp_metadata_path w]
puts $fpga_mcp_meta "port=$fpga_mcp_port"
puts $fpga_mcp_meta "pid=[pid]"
puts $fpga_mcp_meta "project=$fpga_mcp_initial_project"
close $fpga_mcp_meta

if {{$fpga_mcp_initial_project ne ""}} {{
    catch {{open_project $fpga_mcp_initial_project}}
}}
"""
    script_path.write_text(script.strip() + "\n", encoding="utf-8")


def await_metadata(session_dir: Path, *, timeout_sec: float = 20.0) -> dict[str, str]:
    metadata_path = metadata_path_for(session_dir)
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if metadata_path.exists():
            data: dict[str, str] = {}
            for line in metadata_path.read_text(encoding="utf-8").splitlines():
                if "=" in line:
                    key, value = line.split("=", 1)
                    data[key.strip()] = value.strip()
            if "port" in data:
                return data
        time.sleep(0.1)
    raise TimeoutError(f"Vivado session bootstrap metadata was not created in time: {metadata_path}")


def send_control_command(
    session: VivadoSession,
    command: str,
    *,
    timeout_sec: float = 10.0,
) -> tuple[bool, str]:
    if session.control_port is None:
        return False, "Session does not expose a control port."
    try:
        with socket.create_connection(("127.0.0.1", session.control_port), timeout=timeout_sec) as sock:
            sock.settimeout(timeout_sec)
            sock.sendall((command + "\n").encode("utf-8"))
            response = sock.recv(65535).decode("utf-8", errors="replace").strip()
    except OSError as exc:
        return False, str(exc)

    if response.startswith("OK\t"):
        return True, response[3:]
    if response == "OK":
        return True, ""
    if response.startswith("ERR\t"):
        return False, response[4:]
    return False, response or "Empty response from Vivado control socket."


def encode_eval_command(script: str) -> str:
    payload = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return f"EVAL {payload}"

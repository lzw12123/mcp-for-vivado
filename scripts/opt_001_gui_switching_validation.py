from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import phase_e_gui_validation as phase_e

from fpga_mcp.mcp.server import FpgaMcpServer
from fpga_mcp.orchestration import Orchestrator
from fpga_mcp.session.runner import SessionScriptVivadoRunner


RESULT_JSON = phase_e.WORK_ROOT / "opt_001_gui_switching_results.json"


class TracingSessionScriptVivadoRunner:
    def __init__(self, session, sink: list[dict[str, Any]]) -> None:
        self._delegate = SessionScriptVivadoRunner(session)
        self._sink = sink

    def run(self, action) -> Any:
        self._sink.append(
            {
                "operation": action.operation,
                "project_path": action.context.get("project_path"),
                "script_text": action.script_text,
            }
        )
        return self._delegate.run(action)


def _operation_trace(traces: list[dict[str, Any]], operation: str) -> dict[str, Any]:
    for trace in traces:
        if trace["operation"] == operation:
            return trace
    raise AssertionError(f"Missing trace for operation: {operation}")


def _summarize_trace(trace: dict[str, Any]) -> dict[str, Any]:
    script = trace["script_text"]
    return {
        "operation": trace["operation"],
        "uses_case_insensitive_project_match": "string equal -nocase" in script,
        "has_unconditional_reopen_prefix": "catch {close_project}\nopen_project" in script,
        "has_terminal_close": "\nclose_project\nputs {" in script,
        "uses_save_project": "save_project" in script,
        "contains_open_project_fallback": "open_project {" in script,
    }


def _close_live_sessions(server: FpgaMcpServer, workspace_ids: tuple[str, ...]) -> None:
    for workspace_id in workspace_ids:
        snapshot_response = server.invoke("get_session_snapshot", {"workspace_id": workspace_id})
        if snapshot_response.get("status") != "ok":
            continue
        session = snapshot_response.get("result", {}).get("session")
        if not session:
            continue
        session_id = session.get("session_id")
        if session_id:
            server.orchestrator.session_manager.close_session(session_id)


def main() -> int:
    phase_e._assert(phase_e.VIVADO_BAT.exists(), f"Vivado executable not found: {phase_e.VIVADO_BAT}")
    fixture = phase_e.prepare_fixture()
    traces: list[dict[str, Any]] = []
    orchestrator = Orchestrator(
        session_runner_factory=lambda session: TracingSessionScriptVivadoRunner(session, traces)
    )
    server = FpgaMcpServer(orchestrator=orchestrator)
    try:
        positive_flow = phase_e._validate_positive_flow(server, "ws_opt_001")
        close_project = phase_e._validate_close_project(server, "ws_opt_001")

        traced_operations = {
            name: _summarize_trace(_operation_trace(traces, name))
            for name in (
                "open_project",
                "add_sources",
                "add_constraints",
                "run_synthesis",
                "run_implementation",
                "close_project",
            )
        }

        phase_e._assert(
            traced_operations["add_sources"]["has_unconditional_reopen_prefix"] is False,
            "add_sources still uses an unconditional close_project -> open_project prefix.",
        )
        phase_e._assert(
            traced_operations["add_constraints"]["has_unconditional_reopen_prefix"] is False,
            "add_constraints still uses an unconditional close_project -> open_project prefix.",
        )
        phase_e._assert(
            traced_operations["run_synthesis"]["has_unconditional_reopen_prefix"] is False,
            "run_synthesis still uses an unconditional close_project -> open_project prefix.",
        )
        phase_e._assert(
            traced_operations["run_implementation"]["has_unconditional_reopen_prefix"] is False,
            "run_implementation still uses an unconditional close_project -> open_project prefix.",
        )
        phase_e._assert(
            traced_operations["add_sources"]["has_terminal_close"] is False,
            "add_sources still closes the project at the end of the session-script path.",
        )
        phase_e._assert(
            traced_operations["add_constraints"]["has_terminal_close"] is False,
            "add_constraints still closes the project at the end of the session-script path.",
        )
        phase_e._assert(
            traced_operations["run_synthesis"]["has_terminal_close"] is False,
            "run_synthesis still closes the project at the end of the session-script path.",
        )
        phase_e._assert(
            traced_operations["run_implementation"]["has_terminal_close"] is False,
            "run_implementation still closes the project at the end of the session-script path.",
        )
        phase_e._assert(
            traced_operations["add_sources"]["uses_save_project"] is False,
            "add_sources unexpectedly reintroduced save_project into the session-script path.",
        )
        phase_e._assert(
            traced_operations["add_constraints"]["uses_save_project"] is False,
            "add_constraints unexpectedly reintroduced save_project into the session-script path.",
        )
        phase_e._assert(
            traced_operations["close_project"]["contains_open_project_fallback"] is False,
            "close_project should not reopen the project before closing it.",
        )

        results = {
            "run_id": phase_e.RUN_ID,
            "fixture": fixture,
            "positive_flow": positive_flow,
            "close_project": close_project,
            "script_observations": traced_operations,
            "trace_count": len(traces),
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        _close_live_sessions(server, ("ws_opt_001",))


if __name__ == "__main__":
    raise SystemExit(main())

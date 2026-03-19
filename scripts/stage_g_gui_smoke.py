from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from fpga_mcp.mcp.server import FpgaMcpServer
from fpga_mcp.session import CallableVivadoGuiDriver

import scripts.phase_e_gui_validation as phase_e


RESULT_JSON = phase_e.WORK_ROOT / "stage_g_gui_smoke_results.json"


def main() -> int:
    phase_e._assert(phase_e.VIVADO_BAT.exists(), f"Vivado executable not found: {phase_e.VIVADO_BAT}")
    fixture = phase_e.prepare_fixture()
    server = FpgaMcpServer()
    try:
        positive = phase_e._validate_positive_flow(server, "ws_stage_g")
        session_id = positive["project_opened"]["snapshot"]["session_id"]
        phase_e._assert(
            positive["implementation_completed"]["snapshot"]["session_id"] == session_id,
            "Expected implementation_completed to reuse the same session.",
        )
        phase_e._assert(
            positive["timing_report_opened"]["snapshot"]["session_id"] == session_id,
            "Expected timing_report_opened to reuse the same session.",
        )

        degraded = phase_e._validate_degraded_partial_success(server, "ws_stage_g")
        lost = phase_e._validate_lost_session(server, "ws_stage_g")

        results = {
            "run_id": phase_e.RUN_ID,
            "fixture": fixture,
            "smoke_checks": {
                "gui_started": positive["project_opened"]["snapshot"]["process_id"] is not None,
                "session_reused": True,
                "visible_steps": {
                    "project_opened": positive["project_opened"]["task"]["result"]["visible_step_status"],
                    "implementation_completed": positive["implementation_completed"]["task"]["result"]["visible_step_status"],
                    "timing_report_opened": positive["timing_report_opened"]["task"]["result"]["visible_step_status"],
                },
            },
            "project_opened": positive["project_opened"],
            "implementation_completed": positive["implementation_completed"],
            "timing_report_opened": positive["timing_report_opened"],
            "degraded_partial_success": degraded,
            "lost_session": lost,
        }
        RESULT_JSON.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({"status": "ok", "result_json": str(RESULT_JSON)}, ensure_ascii=False))
        return 0
    finally:
        for workspace_id in ("ws_stage_g",):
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

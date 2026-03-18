from __future__ import annotations

from dataclasses import dataclass

from fpga_mcp.toolchain.models import CommandExecution, PreparedVivadoAction, VivadoExecutionMode

from .bootstrap import encode_eval_command, send_control_command
from .models import VivadoSession


@dataclass(slots=True)
class SessionScriptVivadoRunner:
    session: VivadoSession
    timeout_sec: float = 300.0

    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        if action.execution_mode is not VivadoExecutionMode.SESSION_SCRIPT:
            msg = "SessionScriptVivadoRunner only supports session-script execution mode."
            raise RuntimeError(msg)

        ok, detail = send_control_command(
            self.session,
            encode_eval_command(action.script_text),
            timeout_sec=self.timeout_sec,
        )
        return CommandExecution(
            success=ok,
            return_code=0 if ok else 1,
            stdout=detail if ok else "",
            stderr="" if ok else detail,
            launched_process_id=self.session.process_id,
        )

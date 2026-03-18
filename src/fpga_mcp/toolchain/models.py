from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from fpga_mcp.orchestration.models import ErrorEnvelope


def normalize_path(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve(strict=False))


class SupportedPlatform(StrEnum):
    WINDOWS = "windows"
    UBUNTU = "ubuntu"


class VivadoExecutionMode(StrEnum):
    LAUNCH_GUI = "launch_gui"
    SESSION_SCRIPT = "session_script"


@dataclass(slots=True, frozen=True)
class DetectedToolchain:
    toolchain_id: str
    tool_name: str
    version: str
    install_path: str
    executable_path: str
    platform: SupportedPlatform
    capabilities: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "toolchain_id": self.toolchain_id,
            "tool_name": self.tool_name,
            "version": self.version,
            "install_path": self.install_path,
            "executable_path": self.executable_path,
            "platform": self.platform.value,
            "capabilities": self.capabilities,
        }


@dataclass(slots=True, frozen=True)
class VivadoCommandSpec:
    argv: list[str]
    cwd: str | None
    env: dict[str, str]
    execution_mode: VivadoExecutionMode
    suppress_console_window: bool = False
    script_path: str | None = None
    log_path: str | None = None
    journal_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": self.argv,
            "cwd": self.cwd,
            "env": self.env,
            "execution_mode": self.execution_mode.value,
            "suppress_console_window": self.suppress_console_window,
            "script_path": self.script_path,
            "log_path": self.log_path,
            "journal_path": self.journal_path,
        }


@dataclass(slots=True, frozen=True)
class PreparedVivadoAction:
    operation: str
    toolchain: DetectedToolchain
    execution_mode: VivadoExecutionMode
    command: VivadoCommandSpec | None
    script_text: str
    script_path: str
    context: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "toolchain": self.toolchain.to_dict(),
            "execution_mode": self.execution_mode.value,
            "command": self.command.to_dict() if self.command else None,
            "script_text": self.script_text,
            "script_path": self.script_path,
            "context": self.context,
        }


@dataclass(slots=True, frozen=True)
class CommandExecution:
    success: bool
    return_code: int
    stdout: str
    stderr: str
    launched_process_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "return_code": self.return_code,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "launched_process_id": self.launched_process_id,
        }


@dataclass(slots=True, frozen=True)
class ProjectSummary:
    project_path: str
    project_dir: str
    project_name: str
    part: str | None
    board: str | None
    top: str | None
    sources: list[str]
    constraints: list[str]

    @property
    def source_count(self) -> int:
        return len(self.sources)

    @property
    def constraint_count(self) -> int:
        return len(self.constraints)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_path": self.project_path,
            "project_dir": self.project_dir,
            "project_name": self.project_name,
            "part": self.part,
            "board": self.board,
            "top": self.top,
            "sources": self.sources,
            "constraints": self.constraints,
            "source_count": self.source_count,
            "constraint_count": self.constraint_count,
        }


@dataclass(slots=True, frozen=True)
class TimingSummary:
    report_path: str
    wns: float | None
    tns: float | None
    setup_violations: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_path": self.report_path,
            "wns": self.wns,
            "tns": self.tns,
            "setup_violations": self.setup_violations,
        }


@dataclass(slots=True, frozen=True)
class ResourceUsage:
    used: int | None
    available: int | None
    utilization_pct: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "used": self.used,
            "available": self.available,
            "utilization_pct": self.utilization_pct,
        }


@dataclass(slots=True, frozen=True)
class UtilizationSummary:
    report_path: str
    resources: dict[str, ResourceUsage]

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_path": self.report_path,
            "resources": {name: usage.to_dict() for name, usage in self.resources.items()},
        }


@dataclass(slots=True, frozen=True)
class AdapterOperationResult:
    success: bool
    summary: str
    project_path: str | None
    execution_mode: VivadoExecutionMode
    prepared_action: PreparedVivadoAction | None = None
    reports: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    data: dict[str, Any] = field(default_factory=dict)
    warnings: list[dict[str, Any]] = field(default_factory=list)
    error: ErrorEnvelope | None = None
    execution: CommandExecution | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "summary": self.summary,
            "project_path": self.project_path,
            "execution_mode": self.execution_mode.value,
            "prepared_action": self.prepared_action.to_dict() if self.prepared_action else None,
            "reports": self.reports,
            "artifacts": self.artifacts,
            "metrics": self.metrics,
            "data": self.data,
            "warnings": self.warnings,
            "error": self.error.to_dict() if self.error else None,
            "execution": self.execution.to_dict() if self.execution else None,
        }

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from fpga_mcp.orchestration.models import ErrorEnvelope, VisibleStep, utc_now


class VivadoSessionState(StrEnum):
    STARTING = "starting"
    READY = "ready"
    BUSY = "busy"
    DEGRADED = "degraded"
    LOST = "lost"
    CLOSING = "closing"
    CLOSED = "closed"


class VivadoSessionHealth(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    LOST = "lost"


class VisibleStepVersionProfile(StrEnum):
    LEGACY = "legacy_2018_3"
    MODERN = "modern_2020_2_plus"


@dataclass(slots=True, frozen=True)
class SessionLaunchRequest:
    workspace_id: str
    toolchain_id: str
    tool_name: str
    version: str
    install_path: str
    executable_path: str
    platform: str
    project_path: str | None
    session_id: str


@dataclass(slots=True, frozen=True)
class SessionLaunchResult:
    process_id: int | None
    command: list[str]
    cwd: str | None
    control_port: int | None = None
    session_dir: str | None = None
    bootstrap_script_path: str | None = None
    metadata_path: str | None = None
    process_handle: Any = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "process_id": self.process_id,
            "command": self.command,
            "cwd": self.cwd,
            "control_port": self.control_port,
            "session_dir": self.session_dir,
            "bootstrap_script_path": self.bootstrap_script_path,
            "metadata_path": self.metadata_path,
        }


@dataclass(slots=True, frozen=True)
class SessionProbeResult:
    session_id: str
    state: VivadoSessionState
    health: VivadoSessionHealth
    process_alive: bool
    reusable: bool
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "state": self.state.value,
            "health": self.health.value,
            "process_alive": self.process_alive,
            "reusable": self.reusable,
            "reason": self.reason,
        }


@dataclass(slots=True, frozen=True)
class GuiDriverResult:
    success: bool
    detail: str | None = None
    session_lost: bool = False


@dataclass(slots=True, frozen=True)
class VisibleStepRoute:
    step: VisibleStep
    target_context: str
    version_profile: VisibleStepVersionProfile
    preferred_views: tuple[str, ...]
    fallback_views: tuple[str, ...]
    tcl_hints: tuple[str, ...]
    implemented: bool = True
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step.value,
            "target_context": self.target_context,
            "version_profile": self.version_profile.value,
            "preferred_views": list(self.preferred_views),
            "fallback_views": list(self.fallback_views),
            "tcl_hints": list(self.tcl_hints),
            "implemented": self.implemented,
            "notes": self.notes,
        }


@dataclass(slots=True)
class VivadoSession:
    session_id: str
    workspace_id: str
    toolchain_id: str
    tool_name: str
    toolchain_version: str
    install_path: str
    executable_path: str
    platform: str
    process_id: int | None
    control_port: int | None
    session_dir: str | None
    bootstrap_script_path: str | None
    metadata_path: str | None
    state: VivadoSessionState
    health: VivadoSessionHealth
    started_at: str = field(default_factory=utc_now)
    last_active_at: str = field(default_factory=utc_now)
    project_path: str | None = None
    lease_owner_task_id: str | None = None
    last_visible_step: VisibleStep | None = None
    last_target_context: str | None = None
    degradation_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "workspace_id": self.workspace_id,
            "toolchain_id": self.toolchain_id,
            "tool_name": self.tool_name,
            "toolchain_version": self.toolchain_version,
            "install_path": self.install_path,
            "executable_path": self.executable_path,
            "platform": self.platform,
            "process_id": self.process_id,
            "control_port": self.control_port,
            "session_dir": self.session_dir,
            "bootstrap_script_path": self.bootstrap_script_path,
            "metadata_path": self.metadata_path,
            "state": self.state.value,
            "health": self.health.value,
            "started_at": self.started_at,
            "last_active_at": self.last_active_at,
            "project_path": self.project_path,
            "lease_owner_task_id": self.lease_owner_task_id,
            "last_visible_step": self.last_visible_step.value if self.last_visible_step else None,
            "last_target_context": self.last_target_context,
            "degradation_reason": self.degradation_reason,
        }


@dataclass(slots=True, frozen=True)
class SessionAcquireResult:
    session: VivadoSession | None
    reused: bool
    recreated: bool
    reason: str
    probe: SessionProbeResult | None = None
    error: ErrorEnvelope | None = None


@dataclass(slots=True, frozen=True)
class SessionActionResult:
    success: bool
    degraded: bool
    target_context: str
    route: VisibleStepRoute
    session_state: VivadoSessionState
    detail: str | None = None
    error: ErrorEnvelope | None = None

    @property
    def status(self) -> str:
        return "succeeded" if self.success else "failed"

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "status": self.status,
            "degraded": self.degraded,
            "target_context": self.target_context,
            "route": self.route.to_dict(),
            "session_state": self.session_state.value,
            "detail": self.detail,
            "error": self.error.to_dict() if self.error else None,
        }

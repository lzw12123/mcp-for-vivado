from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


class TaskType(StrEnum):
    DISCOVER_TOOLCHAINS = "discover_toolchains"
    SELECT_TOOLCHAIN = "select_toolchain"
    OPEN_PROJECT = "open_project"
    CREATE_PROJECT = "create_project"
    ADD_SOURCES = "add_sources"
    ADD_CONSTRAINTS = "add_constraints"
    REMOVE_PROJECT_REFERENCE = "remove_project_reference"
    RUN_SYNTHESIS = "run_synthesis"
    RUN_IMPLEMENTATION = "run_implementation"
    GENERATE_BITSTREAM = "generate_bitstream"
    CONFIGURE_DEBUG_ILA = "configure_debug_ila"
    DOWNLOAD_BITSTREAM = "download_bitstream"
    PROBE_HARDWARE = "probe_hardware"
    CAPTURE_ILA = "capture_ila"
    READ_TIMING_SUMMARY = "read_timing_summary"
    READ_UTILIZATION_SUMMARY = "read_utilization_summary"


class TaskState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_INPUT = "waiting_for_input"
    CANCEL_REQUESTED = "cancel_requested"
    SUCCEEDED = "succeeded"
    PARTIAL_SUCCESS = "partial_success"
    FAILED = "failed"
    CANCELED = "canceled"


class TaskStage(StrEnum):
    VALIDATION = "validation"
    BINDING_RESOLUTION = "binding_resolution"
    SESSION_PREPARE = "session_prepare"
    PROJECT_PREPARE = "project_prepare"
    TOOL_EXECUTION = "tool_execution"
    REPORT_COLLECT = "report_collect"
    VISIBILITY_SYNC = "visibility_sync"
    RESULT_FINALIZE = "result_finalize"


class VisibleStep(StrEnum):
    PROJECT_OPENED = "project_opened"
    SOURCES_UPDATED = "sources_updated"
    CONSTRAINTS_UPDATED = "constraints_updated"
    SYNTHESIS_COMPLETED = "synthesis_completed"
    IMPLEMENTATION_COMPLETED = "implementation_completed"
    BITSTREAM_COMPLETED = "bitstream_completed"
    TIMING_REPORT_OPENED = "timing_report_opened"
    BLOCK_DESIGN_OPENED = "block_design_opened"
    SIMULATION_RESULT_OPENED = "simulation_result_opened"
    ILA_CONFIG_OPENED = "ila_config_opened"
    ILA_CAPTURE_OPENED = "ila_capture_opened"


class ErrorCategory(StrEnum):
    VALIDATION = "validation_error"
    BINDING = "binding_error"
    ENVIRONMENT = "environment_error"
    SESSION = "session_error"
    EXECUTION = "execution_error"
    REPORT = "report_error"
    VISIBILITY = "visibility_error"


@dataclass(slots=True)
class WorkspaceContext:
    workspace_id: str
    root_path: str | None = None
    bound_toolchain_id: str | None = None
    active_project_path: str | None = None
    active_session_id: str | None = None


@dataclass(slots=True)
class ErrorEnvelope:
    code: str
    category: ErrorCategory
    message: str
    detail: str | None
    retryable: bool
    failed_stage: TaskStage
    task_id: str | None
    raw_log_ref: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category.value,
            "message": self.message,
            "detail": self.detail,
            "retryable": self.retryable,
            "failed_stage": self.failed_stage.value,
            "task_id": self.task_id,
            "raw_log_ref": self.raw_log_ref,
        }


@dataclass(slots=True)
class VisibleStepStatus:
    step: VisibleStep
    status: str
    degraded: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step.value,
            "status": self.status,
            "degraded": self.degraded,
        }


@dataclass(slots=True)
class LogEntry:
    timestamp: str
    task_id: str
    stage: TaskStage
    level: str
    source: str
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "task_id": self.task_id,
            "stage": self.stage.value,
            "level": self.level,
            "source": self.source,
            "message": self.message,
        }


@dataclass(slots=True)
class ProgressEvent:
    timestamp: str
    task_id: str
    state: TaskState
    stage: TaskStage
    progress_hint: str
    visible_step: VisibleStep | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "task_id": self.task_id,
            "state": self.state.value,
            "stage": self.stage.value,
            "progress_hint": self.progress_hint,
            "visible_step": self.visible_step.value if self.visible_step else None,
        }


@dataclass(slots=True)
class VisibleStepEvent:
    timestamp: str
    task_id: str
    visible_step: VisibleStep
    status: str
    degraded: bool
    target_context: str
    error: ErrorEnvelope | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "task_id": self.task_id,
            "visible_step": self.visible_step.value,
            "status": self.status,
            "degraded": self.degraded,
            "target_context": self.target_context,
            "error": self.error.to_dict() if self.error else None,
        }


@dataclass(slots=True)
class TaskResult:
    task_id: str
    task_type: str
    state: TaskState
    stage: TaskStage
    visible_step_status: VisibleStepStatus | None
    summary: str
    outputs: dict[str, Any]
    metrics: dict[str, Any]
    warnings: list[dict[str, Any]]
    error: ErrorEnvelope | None
    log_ref: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "task_type": self.task_type,
            "state": self.state.value,
            "stage": self.stage.value,
            "visible_step_status": (
                self.visible_step_status.to_dict() if self.visible_step_status else None
            ),
            "summary": self.summary,
            "outputs": self.outputs,
            "metrics": self.metrics,
            "warnings": self.warnings,
            "error": self.error.to_dict() if self.error else None,
            "log_ref": self.log_ref,
        }


@dataclass(slots=True)
class RequiresUserInput:
    workspace_id: str
    candidate_toolchains: list[dict[str, Any]]
    message: str
    status: str = "requires_user_input"
    input_type: str = "toolchain_selection"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class TaskRecord:
    task_id: str
    workspace_id: str
    task_type: TaskType
    state: TaskState = TaskState.QUEUED
    stage: TaskStage = TaskStage.VALIDATION
    visible_step: VisibleStep | None = None
    session_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    started_at: str | None = None
    ended_at: str | None = None
    cancel_requested: bool = False
    log_ref: str = ""

    def __post_init__(self) -> None:
        if not self.log_ref:
            self.log_ref = f"log://{self.task_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "workspace_id": self.workspace_id,
            "session_id": self.session_id,
            "task_type": self.task_type.value,
            "state": self.state.value,
            "stage": self.stage.value,
            "visible_step": self.visible_step.value if self.visible_step else None,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "cancel_requested": self.cancel_requested,
            "log_ref": self.log_ref,
        }

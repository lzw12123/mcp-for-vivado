from __future__ import annotations

import re

from fpga_mcp.orchestration.models import ErrorCategory, ErrorEnvelope, TaskStage


_PATTERN_RULES: list[tuple[re.Pattern[str], dict[str, object]]] = [
    (
        re.compile(r"(not recognized as an internal|command not found|No such file or directory)", re.I),
        {
            "code": "VIVADO_EXECUTABLE_NOT_FOUND",
            "category": ErrorCategory.ENVIRONMENT,
            "message": "Vivado executable was not found.",
            "retryable": True,
        },
    ),
    (
        re.compile(r"(needs to be reset before launching|reset using the Tcl command 'reset_run')", re.I),
        {
            "code": "VIVADO_RUN_RESET_REQUIRED",
            "category": ErrorCategory.EXECUTION,
            "message": "Vivado run must be reset before relaunching.",
            "retryable": True,
        },
    ),
    (
        re.compile(r"(license checkout failed|flexnet licensing error)", re.I),
        {
            "code": "VIVADO_LICENSE_UNAVAILABLE",
            "category": ErrorCategory.ENVIRONMENT,
            "message": "Vivado license checkout failed.",
            "retryable": True,
        },
    ),
    (
        re.compile(r"(unsupported toolchain version|version .* is not supported)", re.I),
        {
            "code": "UNSUPPORTED_TOOLCHAIN_VERSION",
            "category": ErrorCategory.VALIDATION,
            "message": "Vivado version is below the supported baseline.",
            "retryable": False,
        },
    ),
    (
        re.compile(r"(session unavailable|failed to attach to existing session|session runner does not support)", re.I),
        {
            "code": "VIVADO_SESSION_UNAVAILABLE",
            "category": ErrorCategory.SESSION,
            "message": "Vivado session is unavailable for scripted execution.",
            "retryable": True,
        },
    ),
    (
        re.compile(r"(report file not found|timing summary report missing|utilization report missing)", re.I),
        {
            "code": "VIVADO_REPORT_MISSING",
            "category": ErrorCategory.REPORT,
            "message": "Expected Vivado report file is missing.",
            "retryable": False,
        },
    ),
    (
        re.compile(r"(cannot open project|failed to open project|project .* does not exist)", re.I),
        {
            "code": "VIVADO_PROJECT_OPEN_FAILED",
            "category": ErrorCategory.EXECUTION,
            "message": "Vivado failed to open the project.",
            "retryable": False,
        },
    ),
]


def map_native_error(
    raw_message: str,
    *,
    failed_stage: TaskStage,
    task_id: str | None = None,
    raw_log_ref: str | None = None,
    default_code: str = "VIVADO_COMMAND_FAILED",
    default_category: ErrorCategory = ErrorCategory.EXECUTION,
    default_message: str = "Vivado command failed.",
    retryable: bool = False,
) -> ErrorEnvelope:
    detail = raw_message.strip() or default_message
    for pattern, rule in _PATTERN_RULES:
        if pattern.search(detail):
            return ErrorEnvelope(
                code=rule["code"],  # type: ignore[arg-type]
                category=rule["category"],  # type: ignore[arg-type]
                message=rule["message"],  # type: ignore[arg-type]
                detail=detail,
                retryable=bool(rule["retryable"]),
                failed_stage=failed_stage,
                task_id=task_id,
                raw_log_ref=raw_log_ref,
            )

    return ErrorEnvelope(
        code=default_code,
        category=default_category,
        message=default_message,
        detail=detail,
        retryable=retryable,
        failed_stage=failed_stage,
        task_id=task_id,
        raw_log_ref=raw_log_ref,
    )

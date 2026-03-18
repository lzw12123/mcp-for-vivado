from __future__ import annotations

from collections import defaultdict
from threading import RLock
from uuid import uuid4

from .models import (
    ErrorEnvelope,
    LogEntry,
    ProgressEvent,
    TaskRecord,
    TaskResult,
    TaskStage,
    TaskState,
    TaskType,
    VisibleStep,
    VisibleStepEvent,
    VisibleStepStatus,
    utc_now,
)


class InMemoryTaskManager:
    def __init__(self) -> None:
        self._lock = RLock()
        self._tasks: dict[str, TaskRecord] = {}
        self._logs: dict[str, list[LogEntry]] = defaultdict(list)
        self._progress: dict[str, list[ProgressEvent]] = defaultdict(list)
        self._visible_events: dict[str, list[VisibleStepEvent]] = defaultdict(list)
        self._results: dict[str, TaskResult] = {}

    def create_task(self, workspace_id: str, task_type: TaskType, session_id: str | None = None) -> TaskRecord:
        with self._lock:
            task_id = f"task_{uuid4().hex[:12]}"
            task = TaskRecord(
                task_id=task_id,
                workspace_id=workspace_id,
                task_type=task_type,
                session_id=session_id,
            )
            self._tasks[task_id] = task
            self._emit_progress(task, "Task queued")
            return task

    def get_task(self, task_id: str) -> TaskRecord:
        return self._tasks[task_id]

    def find_task(self, task_id: str) -> TaskRecord | None:
        return self._tasks.get(task_id)

    def list_tasks(self, workspace_id: str | None = None) -> list[dict]:
        tasks = self._tasks.values()
        if workspace_id is not None:
            tasks = (task for task in tasks if task.workspace_id == workspace_id)
        return [task.to_dict() for task in sorted(tasks, key=lambda item: item.created_at)]

    def list_logs(self, task_id: str) -> list[dict]:
        return [entry.to_dict() for entry in self._logs[task_id]]

    def list_progress(self, task_id: str) -> list[dict]:
        return [event.to_dict() for event in self._progress[task_id]]

    def list_visible_events(self, task_id: str) -> list[dict]:
        return [event.to_dict() for event in self._visible_events[task_id]]

    def get_result(self, task_id: str) -> dict | None:
        result = self._results.get(task_id)
        return result.to_dict() if result else None

    def start_task(self, task: TaskRecord) -> None:
        with self._lock:
            task.state = TaskState.RUNNING
            task.started_at = utc_now()
            self._emit_progress(task, "Task started")

    def set_stage(self, task: TaskRecord, stage: TaskStage, progress_hint: str) -> None:
        with self._lock:
            task.stage = stage
            self._emit_progress(task, progress_hint)

    def append_log(self, task: TaskRecord, level: str, source: str, message: str) -> None:
        with self._lock:
            self._logs[task.task_id].append(
                LogEntry(
                    timestamp=utc_now(),
                    task_id=task.task_id,
                    stage=task.stage,
                    level=level,
                    source=source,
                    message=message,
                )
            )

    def request_cancel(self, task_id: str) -> TaskRecord:
        with self._lock:
            task = self._tasks[task_id]
            task.cancel_requested = True
            if task.state == TaskState.QUEUED:
                task.state = TaskState.CANCELED
                task.ended_at = utc_now()
            elif task.state == TaskState.WAITING_FOR_INPUT:
                task.state = TaskState.CANCELED
                task.ended_at = utc_now()
            elif task.state == TaskState.RUNNING:
                task.state = TaskState.CANCEL_REQUESTED
            self._emit_progress(task, "Cancellation requested")
            return task

    def cancel_at_safe_boundary(self, task: TaskRecord) -> None:
        with self._lock:
            task.state = TaskState.CANCELED
            task.ended_at = utc_now()
            self._emit_progress(task, "Task canceled")

    def emit_visible_step(
        self,
        task: TaskRecord,
        step: VisibleStep,
        status: str,
        target_context: str,
        degraded: bool = False,
        error: ErrorEnvelope | None = None,
    ) -> None:
        with self._lock:
            task.visible_step = step
            event = VisibleStepEvent(
                timestamp=utc_now(),
                task_id=task.task_id,
                visible_step=step,
                status=status,
                degraded=degraded,
                target_context=target_context,
                error=error,
            )
            self._visible_events[task.task_id].append(event)
            self._emit_progress(task, f"Visible step {step.value}: {status}")

    def wait_for_input(self, task: TaskRecord, progress_hint: str) -> None:
        with self._lock:
            task.state = TaskState.WAITING_FOR_INPUT
            self._emit_progress(task, progress_hint)

    def requeue(self, task: TaskRecord, progress_hint: str) -> None:
        with self._lock:
            task.state = TaskState.QUEUED
            self._emit_progress(task, progress_hint)

    def complete(
        self,
        task: TaskRecord,
        state: TaskState,
        summary: str,
        outputs: dict,
        metrics: dict,
        warnings: list[dict],
        error: ErrorEnvelope | None,
        visible_step_status: VisibleStepStatus | None,
    ) -> TaskResult:
        with self._lock:
            task.state = state
            task.stage = TaskStage.RESULT_FINALIZE
            task.ended_at = utc_now()
            result = TaskResult(
                task_id=task.task_id,
                task_type=task.task_type.value,
                state=state,
                stage=task.stage,
                visible_step_status=visible_step_status,
                summary=summary,
                outputs=outputs,
                metrics=metrics,
                warnings=warnings,
                error=error,
                log_ref=task.log_ref,
            )
            self._results[task.task_id] = result
            self._emit_progress(task, summary)
            return result

    def _emit_progress(self, task: TaskRecord, progress_hint: str) -> None:
        self._progress[task.task_id].append(
            ProgressEvent(
                timestamp=utc_now(),
                task_id=task.task_id,
                state=task.state,
                stage=task.stage,
                progress_hint=progress_hint,
                visible_step=task.visible_step,
            )
        )

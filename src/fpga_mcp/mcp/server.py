from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fpga_mcp.orchestration import ErrorCategory, ErrorEnvelope, Orchestrator, RequiresUserInput, TaskStage


def _serialize(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _error_response(error: ErrorEnvelope) -> dict[str, Any]:
    return {"status": "error", "error": error.to_dict()}


@dataclass(slots=True, frozen=True)
class McpMethod:
    name: str
    mode: str
    handler: Callable[[dict[str, Any]], Any]


class FpgaMcpServer:
    def __init__(self, orchestrator: Orchestrator | None = None) -> None:
        self.orchestrator = orchestrator or Orchestrator()
        self._methods = {
            method.name: method
            for method in (
                McpMethod("discover_toolchains", "sync", self._discover_toolchains),
                McpMethod("set_toolchain_binding", "sync", self._set_toolchain_binding),
                McpMethod("open_project", "async", self._open_project),
                McpMethod("close_project", "sync", self._close_project),
                McpMethod("add_sources", "async", self._add_sources),
                McpMethod("add_constraints", "async", self._add_constraints),
                McpMethod("remove_project_reference", "async", self._remove_project_reference),
                McpMethod("run_synthesis", "async", self._run_synthesis),
                McpMethod("run_implementation", "async", self._run_implementation),
                McpMethod("read_timing_summary", "async", self._read_timing_summary),
                McpMethod("read_utilization_summary", "async", self._read_utilization_summary),
                McpMethod("get_task", "sync", self._get_task),
                McpMethod("list_tasks", "sync", self._list_tasks),
                McpMethod("cancel_task", "sync", self._cancel_task),
                McpMethod("get_session_snapshot", "sync", self._get_session_snapshot),
            )
        }

    def list_methods(self) -> list[dict[str, str]]:
        return [
            {"name": method.name, "mode": method.mode}
            for method in sorted(self._methods.values(), key=lambda item: item.name)
        ]

    def invoke(self, method_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = params or {}
        method = self._methods.get(method_name)
        if method is None:
            return _error_response(
                self._validation_error(
                    code="METHOD_NOT_FOUND",
                    message="The requested MCP method is not registered in v1.",
                    detail=method_name,
                )
            )
        try:
            result = method.handler(params)
        except ValueError as exc:
            return _error_response(
                self._validation_error(
                    code="INVALID_PARAMS",
                    message="Request parameters failed validation.",
                    detail=str(exc),
                )
            )

        if isinstance(result, ErrorEnvelope):
            return _error_response(result)
        if isinstance(result, RequiresUserInput):
            return result.to_dict()
        if method.mode == "async":
            task_id = result
            task = self.orchestrator.get_task(task_id)
            return {"status": "accepted", "task_id": task_id, "task": task}
        return {"status": "ok", "result": _serialize(result)}

    def _discover_toolchains(self, params: dict[str, Any]) -> dict[str, Any]:
        search_paths = self._optional_string_list(params, "search_paths")
        platform_name = self._optional_string(params, "platform_name")
        toolchains = self.orchestrator.discover_toolchains(search_paths=search_paths, platform_name=platform_name)
        return {"toolchains": [_serialize(toolchain) for toolchain in toolchains]}

    def _set_toolchain_binding(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workspace_id = self._required_string(params, "workspace_id")
        toolchain_id = self._required_string(params, "toolchain_id")
        scope = self._optional_string(params, "scope") or "workspace"
        result = self.orchestrator.set_toolchain_binding(workspace_id, toolchain_id, scope=scope)
        if isinstance(result, ErrorEnvelope):
            return result
        return {
            "workspace_id": workspace_id,
            "scope": scope,
            "toolchain_id": result.bound_toolchain_id or self.orchestrator.global_toolchain_id,
        }

    def _open_project(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        project_path = self._required_string(params, "project_path")
        return self.orchestrator.open_project(workspace_id, project_path)

    def _close_project(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workspace_id = self._required_string(params, "workspace_id")
        return self.orchestrator.close_project(workspace_id)

    def _add_sources(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        paths = self._required_string_list(params, "paths")
        return self.orchestrator.add_sources(workspace_id, paths)

    def _add_constraints(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        paths = self._required_string_list(params, "paths")
        return self.orchestrator.add_constraints(workspace_id, paths)

    def _remove_project_reference(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        paths = self._required_string_list(params, "paths")
        return self.orchestrator.remove_project_reference(workspace_id, paths)

    def _run_synthesis(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        return self.orchestrator.run_synthesis(workspace_id)

    def _run_implementation(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        return self.orchestrator.run_implementation(workspace_id)

    def _read_timing_summary(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        return self.orchestrator.read_timing_summary(workspace_id)

    def _read_utilization_summary(self, params: dict[str, Any]) -> str | RequiresUserInput:
        workspace_id = self._required_string(params, "workspace_id")
        return self.orchestrator.read_utilization_summary(workspace_id)

    def _get_task(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        task_id = self._required_string(params, "task_id")
        task = self.orchestrator.get_task(task_id)
        if task is None:
            return self._validation_error(
                code="TASK_NOT_FOUND",
                message="The requested task does not exist.",
                detail=task_id,
            )
        return {
            "task": task,
            "result": self.orchestrator.task_manager.get_result(task_id),
        }

    def _list_tasks(self, params: dict[str, Any]) -> dict[str, Any]:
        workspace_id = self._optional_string(params, "workspace_id")
        return {"tasks": self.orchestrator.list_tasks(workspace_id=workspace_id)}

    def _cancel_task(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        task_id = self._required_string(params, "task_id")
        return self.orchestrator.cancel_task(task_id)

    def _get_session_snapshot(self, params: dict[str, Any]) -> dict[str, Any]:
        workspace_id = self._required_string(params, "workspace_id")
        return {
            "workspace_id": workspace_id,
            "session": self.orchestrator.get_session_snapshot(workspace_id),
        }

    def _required_string(self, params: dict[str, Any], key: str) -> str:
        value = params.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"'{key}' must be a non-empty string.")
        return value

    def _optional_string(self, params: dict[str, Any], key: str) -> str | None:
        value = params.get(key)
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"'{key}' must be a non-empty string when provided.")
        return value

    def _required_string_list(self, params: dict[str, Any], key: str) -> list[str]:
        values = params.get(key)
        if not isinstance(values, list) or not values:
            raise ValueError(f"'{key}' must be a non-empty array of strings.")
        normalized: list[str] = []
        for index, value in enumerate(values):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"'{key}[{index}]' must be a non-empty string.")
            normalized.append(value)
        return normalized

    def _optional_string_list(self, params: dict[str, Any], key: str) -> list[str] | None:
        values = params.get(key)
        if values is None:
            return None
        if not isinstance(values, list):
            raise ValueError(f"'{key}' must be an array of strings when provided.")
        normalized: list[str] = []
        for index, value in enumerate(values):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"'{key}[{index}]' must be a non-empty string.")
            normalized.append(value)
        return normalized

    def _validation_error(self, *, code: str, message: str, detail: str) -> ErrorEnvelope:
        return ErrorEnvelope(
            code=code,
            category=ErrorCategory.VALIDATION,
            message=message,
            detail=detail,
            retryable=False,
            failed_stage=TaskStage.VALIDATION,
            task_id=None,
            raw_log_ref=None,
        )

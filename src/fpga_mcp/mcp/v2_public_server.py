from __future__ import annotations

import base64
from dataclasses import dataclass
import json
from typing import Any, Callable

from fpga_mcp.orchestration import (
    ErrorCategory,
    ErrorEnvelope,
    FileWorkflowStore,
    TaskStage,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowManager,
    default_workflow_store_dir,
)

from .v2_draft_server import FpgaMcpV2DraftServer


def _serialize(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _error_response(error: ErrorEnvelope) -> dict[str, Any]:
    return {"status": "error", "error": error.to_dict(), "stability": "public"}


@dataclass(slots=True, frozen=True)
class PublicMethod:
    name: str
    mode: str
    handler: Callable[[dict[str, Any]], dict[str, Any] | ErrorEnvelope]
    stability: str = "public"


class FpgaMcpV2PublicServer:
    """Frozen v2 phase-1 public MCP surface."""

    _DEFAULT_EVENTS_LIMIT = 100
    _MAX_EVENTS_LIMIT = 200
    _PUBLIC_EVENT_TYPES = {event_type.value for event_type in WorkflowEventType}

    PUBLIC_TO_DRAFT_METHOD: dict[str, str] = {
        "design_block_design": "draft_intent_design_block_design",
        "design_ip": "draft_intent_design_ip",
        "run_simulation": "draft_intent_run_simulation",
        "get_workflow": "draft_get_workflow",
        "list_workflows": "draft_list_workflows",
        "get_workflow_events": "draft_get_workflow_events",
        "confirm_workflow": "draft_confirm_workflow",
        "reject_workflow": "draft_reject_workflow",
        "cancel_workflow": "draft_cancel_workflow",
        "submit_workflow_input": "draft_submit_workflow_input",
    }

    def __init__(self, workflow_manager: WorkflowManager | None = None) -> None:
        self.workflow_manager = workflow_manager or WorkflowManager(
            store=FileWorkflowStore(default_workflow_store_dir())
        )
        self._draft_server = FpgaMcpV2DraftServer(workflow_manager=self.workflow_manager)
        self._methods = {
            method.name: method
            for method in (
                PublicMethod("create_workflow", "sync", self._create_workflow),
                PublicMethod("get_workflow", "sync", self._get_workflow),
                PublicMethod("list_workflows", "sync", self._list_workflows),
                PublicMethod("get_workflow_events", "sync", self._get_workflow_events),
                PublicMethod("design_block_design", "async", self._design_block_design),
                PublicMethod("design_ip", "async", self._design_ip),
                PublicMethod("run_simulation", "async", self._run_simulation),
                PublicMethod("confirm_workflow", "sync", self._confirm_workflow),
                PublicMethod("reject_workflow", "sync", self._reject_workflow),
                PublicMethod("cancel_workflow", "sync", self._cancel_workflow),
                PublicMethod("submit_workflow_input", "sync", self._submit_workflow_input),
            )
        }

    def list_methods(self) -> list[dict[str, str]]:
        return [
            {"name": method.name, "mode": method.mode, "stability": method.stability}
            for method in sorted(self._methods.values(), key=lambda item: item.name)
        ]

    def invoke(self, method_name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = params or {}
        method = self._methods.get(method_name)
        if method is None:
            return _error_response(
                self._validation_error(
                    code="METHOD_NOT_FOUND",
                    message="The requested v2 public MCP method is not registered.",
                    detail=method_name,
                )
            )
        try:
            result = method.handler(params)
        except ValueError as exc:
            return _error_response(
                self._validation_error(
                    code="INVALID_PARAMS",
                    message="Public request parameters failed validation.",
                    detail=str(exc),
                )
            )
        if isinstance(result, ErrorEnvelope):
            return _error_response(result)
        return result

    def _create_workflow(self, params: dict[str, Any]) -> dict[str, Any]:
        workspace_id = self._required_string(params, "workspace_id")
        record = self.workflow_manager.create_workflow(
            workspace_id=workspace_id,
            project_path=self._optional_string(params, "project_path"),
            active_bd_path=self._optional_string(params, "active_bd_path"),
            toolchain_id=self._optional_string(params, "toolchain_id"),
            session_id=self._optional_string(params, "session_id"),
            design_intent=self._optional_object(params, "design_intent"),
            hardware_context=self._optional_object(params, "hardware_context"),
            risk_policy=self._optional_object(params, "risk_policy"),
        )
        return self._workflow_snapshot_response(record.workflow_id, include_context=True)

    def _get_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        return self._proxy_workflow_snapshot("draft_get_workflow", {"workflow_id": workflow_id}, include_context=True)

    def _list_workflows(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_result(
            "draft_list_workflows",
            {"workspace_id": self._optional_string(params, "workspace_id")} if "workspace_id" in params else {},
        )

    def _get_workflow_events(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        limit = self._events_limit(params.get("limit"))
        try:
            after_sequence = self._decode_events_cursor(
                workflow_id=workflow_id,
                cursor=self._optional_string(params, "cursor"),
            )
            self.workflow_manager.get_workflow(workflow_id)
            all_events = self.workflow_manager.list_workflow_events(workflow_id)
        except KeyError:
            return self._validation_error(
                code="WORKFLOW_NOT_FOUND",
                message="The requested workflow does not exist.",
                detail=workflow_id,
            )
        except ValueError as exc:
            return self._validation_error(
                code="INVALID_CURSOR",
                message="The workflow events cursor is invalid for this request.",
                detail=str(exc),
            )

        start_index = 0
        if after_sequence > 0:
            start_index = min(after_sequence, len(all_events))
        page_events = all_events[start_index : start_index + limit]
        projected = [
            self._project_public_event(
                workflow_id=workflow_id,
                event=event,
                sequence=start_index + index + 1,
            )
            for index, event in enumerate(page_events)
        ]
        has_more = start_index + len(page_events) < len(all_events)
        next_cursor = None
        if has_more and projected:
            next_cursor = self._encode_events_cursor(
                workflow_id=workflow_id,
                after_sequence=projected[-1]["sequence"],
            )
        return {
            "status": "ok",
            "stability": "public",
            "result": {
                "workflow_id": workflow_id,
                "events": projected,
                "page_info": {
                    "limit": limit,
                    "returned": len(projected),
                    "next_cursor": next_cursor,
                    "has_more": has_more,
                },
            },
        }

    def _design_block_design(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_async_workflow("draft_intent_design_block_design", params)

    def _design_ip(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_async_workflow("draft_intent_design_ip", params)

    def _run_simulation(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_async_workflow("draft_intent_run_simulation", params)

    def _confirm_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_control_workflow("draft_confirm_workflow", params)

    def _reject_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_control_workflow("draft_reject_workflow", params)

    def _cancel_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_control_workflow("draft_cancel_workflow", params)

    def _submit_workflow_input(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        return self._proxy_control_workflow("draft_submit_workflow_input", params)

    def _proxy_async_workflow(self, draft_method_name: str, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        response = self._draft_server.invoke(draft_method_name, params)
        if response["status"] == "error":
            return self._from_error_response(response)
        workflow = _serialize(response["workflow"])
        workflow_id = str(response["workflow_id"])
        return self._workflow_envelope(
            status="accepted",
            workflow_id=workflow_id,
            workflow=workflow,
            context=None,
        )

    def _proxy_workflow_snapshot(
        self,
        draft_method_name: str,
        params: dict[str, Any],
        *,
        include_context: bool,
    ) -> dict[str, Any] | ErrorEnvelope:
        response = self._draft_server.invoke(draft_method_name, params)
        if response["status"] == "error":
            return self._from_error_response(response)
        payload = response["result"]
        workflow = _serialize(payload["workflow"])
        context = _serialize(payload.get("context")) if include_context else None
        return self._workflow_envelope(
            status="ok",
            workflow_id=str(workflow["workflow_id"]),
            workflow=workflow,
            context=context,
        )

    def _proxy_control_workflow(self, draft_method_name: str, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        response = self._draft_server.invoke(draft_method_name, params)
        if response["status"] == "error":
            return self._from_error_response(response)
        workflow = _serialize(response["result"]["workflow"])
        return self._workflow_snapshot_response(str(workflow["workflow_id"]), workflow=workflow, include_context=True)

    def _proxy_result(self, draft_method_name: str, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        response = self._draft_server.invoke(draft_method_name, params)
        if response["status"] == "error":
            return self._from_error_response(response)
        return {"status": "ok", "stability": "public", "result": _serialize(response["result"])}

    def _workflow_snapshot_response(
        self,
        workflow_id: str,
        *,
        workflow: dict[str, Any] | None = None,
        include_context: bool,
    ) -> dict[str, Any]:
        serialized_workflow = workflow or _serialize(self.workflow_manager.get_workflow_result(workflow_id))
        context = _serialize(self.workflow_manager.get_workflow_context(workflow_id)) if include_context else None
        return self._workflow_envelope(
            status="ok",
            workflow_id=workflow_id,
            workflow=serialized_workflow,
            context=context,
        )

    def _workflow_envelope(
        self,
        *,
        status: str,
        workflow_id: str,
        workflow: dict[str, Any],
        context: dict[str, Any] | None,
    ) -> dict[str, Any]:
        pending_confirmation = workflow.get("pending_confirmation")
        pending_user_input = None
        data = workflow.get("data")
        if isinstance(data, dict):
            pending_user_input = data.get("pending_user_input")
        response = {
            "status": status,
            "stability": "public",
            "workflow_id": workflow_id,
            "workflow": workflow,
            "pending_confirmation": pending_confirmation,
            "pending_user_input": pending_user_input,
        }
        if context is not None:
            response["context"] = context
        return response

    def _from_error_response(self, response: dict[str, Any]) -> ErrorEnvelope:
        error = response["error"]
        return ErrorEnvelope(
            code=str(error["code"]),
            category=ErrorCategory(error["category"]),
            message=str(error["message"]),
            detail=str(error.get("detail")) if error.get("detail") is not None else None,
            retryable=bool(error["retryable"]),
            failed_stage=TaskStage(error["failed_stage"]),
            task_id=error.get("task_id"),
            raw_log_ref=error.get("raw_log_ref"),
        )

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

    def _optional_object(self, params: dict[str, Any], key: str) -> dict[str, Any] | None:
        value = params.get(key)
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError(f"'{key}' must be an object when provided.")
        return value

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

    def _events_limit(self, value: Any) -> int:
        if value is None:
            return self._DEFAULT_EVENTS_LIMIT
        if not isinstance(value, int) or isinstance(value, bool):
            raise ValueError("'limit' must be an integer when provided.")
        if value < 1 or value > self._MAX_EVENTS_LIMIT:
            raise ValueError(
                f"'limit' must be between 1 and {self._MAX_EVENTS_LIMIT} when provided."
            )
        return value

    def _encode_events_cursor(self, *, workflow_id: str, after_sequence: int) -> str:
        payload = {
            "v": 1,
            "workflow_id": workflow_id,
            "after_sequence": after_sequence,
        }
        encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
        return encoded.decode("ascii")

    def _decode_events_cursor(self, *, workflow_id: str, cursor: str | None) -> int:
        if cursor is None:
            return 0
        try:
            payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("cursor must be a valid opaque pagination token.") from exc
        if not isinstance(payload, dict):
            raise ValueError("cursor payload must decode to an object.")
        if payload.get("v") != 1:
            raise ValueError("cursor version is not supported.")
        if payload.get("workflow_id") != workflow_id:
            raise ValueError("cursor workflow_id does not match the requested workflow.")
        after_sequence = payload.get("after_sequence")
        if not isinstance(after_sequence, int) or after_sequence < 0:
            raise ValueError("cursor after_sequence must be a non-negative integer.")
        return after_sequence

    def _project_public_event(
        self,
        *,
        workflow_id: str,
        event: WorkflowEvent,
        sequence: int,
    ) -> dict[str, Any]:
        event_type = event.event_type.value
        if event_type not in self._PUBLIC_EVENT_TYPES:
            raise ValueError(f"unsupported public workflow event type: {event_type}")

        return {
            "event_id": f"{workflow_id}:evt:{sequence}",
            "workflow_id": workflow_id,
            "sequence": sequence,
            "timestamp": event.timestamp,
            "event_type": event_type,
            "workflow_state": event.workflow_state.value,
            "iteration_id": event.iteration_id,
            "task_id": event.task_id,
            "summary": event.summary,
            "refs": {
                "parameter_inference_ref": self._event_parameter_inference_ref(event),
                "action_proposal_ref": self._event_action_proposal_ref(event),
                "confirmation_id": self._event_confirmation_id(event),
                "delta_refs": list(event.delta_refs),
                "evidence_refs": list(event.evidence_refs),
            },
            "details": {
                "target_domain": self._event_target_domain(event),
                "control_action": self._event_control_action(event),
                "visible_steps": self._event_visible_steps(event),
                "missing_inputs": self._event_missing_inputs(event),
                "blocked_reason_code": self._event_blocked_reason_code(event),
            },
            "extensions": {},
        }

    def _event_parameter_inference_ref(self, event: WorkflowEvent) -> str | None:
        payload = event.parameter_inference_result
        if not isinstance(payload, dict):
            return None
        value = payload.get("request_id")
        return value if isinstance(value, str) and value else None

    def _event_action_proposal_ref(self, event: WorkflowEvent) -> str | None:
        payload = event.action_proposal
        if not isinstance(payload, dict):
            return None
        value = payload.get("proposal_id")
        return value if isinstance(value, str) and value else None

    def _event_confirmation_id(self, event: WorkflowEvent) -> str | None:
        payload = event.confirmation_request
        if not isinstance(payload, dict):
            return None
        value = payload.get("confirmation_id")
        return value if isinstance(value, str) and value else None

    def _event_target_domain(self, event: WorkflowEvent) -> str | None:
        action_proposal = event.action_proposal
        if isinstance(action_proposal, dict):
            target_domain = action_proposal.get("target_domain")
            if isinstance(target_domain, str) and target_domain:
                return target_domain
        data = event.data
        if isinstance(data, dict):
            target_domain = data.get("target_domain")
            if isinstance(target_domain, str) and target_domain:
                return target_domain
            dispatch_plan = data.get("dispatch_plan")
            if isinstance(dispatch_plan, dict):
                value = dispatch_plan.get("target_domain")
                if isinstance(value, str) and value:
                    return value
        return None

    def _event_control_action(self, event: WorkflowEvent) -> str | None:
        data = event.data
        if not isinstance(data, dict):
            return None
        value = data.get("control_action")
        return value if isinstance(value, str) and value else None

    def _event_visible_steps(self, event: WorkflowEvent) -> list[str]:
        action_proposal = event.action_proposal
        if isinstance(action_proposal, dict):
            preview = action_proposal.get("visible_step_targets")
            if isinstance(preview, list):
                return [str(item) for item in preview if isinstance(item, str) and item]
        data = event.data
        if not isinstance(data, dict):
            return []
        values = data.get("visible_steps")
        if isinstance(values, list):
            return [str(item) for item in values if isinstance(item, str) and item]
        return []

    def _event_missing_inputs(self, event: WorkflowEvent) -> list[str]:
        data = event.data
        if not isinstance(data, dict):
            return []
        values = data.get("missing_inputs")
        if isinstance(values, list):
            return [str(item) for item in values if isinstance(item, str) and item]
        pending = data.get("pending_user_input")
        if isinstance(pending, dict):
            values = pending.get("missing_inputs")
            if isinstance(values, list):
                return [str(item) for item in values if isinstance(item, str) and item]
            values = pending.get("missing_fields")
            if isinstance(values, list):
                return [str(item) for item in values if isinstance(item, str) and item]
        return []

    def _event_blocked_reason_code(self, event: WorkflowEvent) -> str | None:
        data = event.data
        if not isinstance(data, dict):
            return None
        blocked_reason = data.get("blocked_reason")
        if isinstance(blocked_reason, dict):
            reason = blocked_reason.get("reason")
            if isinstance(reason, str) and reason:
                return reason
        value = data.get("blocked_reason_code")
        return value if isinstance(value, str) and value else None

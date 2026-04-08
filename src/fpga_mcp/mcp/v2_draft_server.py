from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from fpga_mcp.orchestration import (
    ErrorCategory,
    ErrorEnvelope,
    FileWorkflowStore,
    TaskStage,
    WorkflowIterationPhase,
    WorkflowManager,
    default_workflow_store_dir,
)


def _serialize(value: Any) -> Any:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value


def _error_response(error: ErrorEnvelope) -> dict[str, Any]:
    return {"status": "error", "error": error.to_dict(), "stability": "draft_internal"}


@dataclass(slots=True, frozen=True)
class DraftMcpMethod:
    name: str
    mode: str
    handler: Callable[[dict[str, Any]], Any]
    stability: str = "draft_internal"


class FpgaMcpV2DraftServer:
    """Internal v2 MCP shell.

    The server intentionally keeps all method names in `draft_*` form so they
    cannot be confused with the future frozen public v2 MCP API.
    """

    _RISK_ORDER = {
        "L0": 0,
        "L1": 1,
        "L2": 2,
        "L3": 3,
        "L4": 4,
    }

    _DEFAULT_RISK_BY_DOMAIN = {
        "ip": "L2",
        "block_design": "L2",
        "simulation": "L1",
        "ila_debug": "L2",
        "timing_closure": "L3",
    }

    def __init__(self, workflow_manager: WorkflowManager | None = None) -> None:
        self.workflow_manager = workflow_manager or WorkflowManager(
            store=FileWorkflowStore(default_workflow_store_dir())
        )
        self._methods = {
            method.name: method
            for method in (
                DraftMcpMethod("draft_intent_design_ip", "async", self._draft_intent_design_ip),
                DraftMcpMethod("draft_intent_design_block_design", "async", self._draft_intent_design_block_design),
                DraftMcpMethod("draft_intent_run_simulation", "async", self._draft_intent_run_simulation),
                DraftMcpMethod("draft_intent_execute_ila_debug", "async", self._draft_intent_execute_ila_debug),
                DraftMcpMethod(
                    "draft_intent_execute_timing_closure",
                    "async",
                    self._draft_intent_execute_timing_closure,
                ),
                DraftMcpMethod("draft_get_workflow", "sync", self._draft_get_workflow),
                DraftMcpMethod("draft_list_workflows", "sync", self._draft_list_workflows),
                DraftMcpMethod("draft_get_workflow_events", "sync", self._draft_get_workflow_events),
                DraftMcpMethod("draft_confirm_workflow", "sync", self._draft_confirm_workflow),
                DraftMcpMethod("draft_reject_workflow", "sync", self._draft_reject_workflow),
                DraftMcpMethod("draft_cancel_workflow", "sync", self._draft_cancel_workflow),
                DraftMcpMethod("draft_submit_workflow_input", "sync", self._draft_submit_workflow_input),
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
                    message="The requested v2 draft MCP method is not registered.",
                    detail=method_name,
                )
            )
        try:
            result = method.handler(params)
        except ValueError as exc:
            return _error_response(
                self._validation_error(
                    code="INVALID_PARAMS",
                    message="Draft request parameters failed validation.",
                    detail=str(exc),
                )
            )

        if isinstance(result, ErrorEnvelope):
            return _error_response(result)
        if method.mode == "async":
            return {
                "status": "accepted",
                "stability": method.stability,
                "workflow_id": result.workflow_id,
                "workflow": _serialize(result),
            }
        return {"status": "ok", "stability": method.stability, "result": _serialize(result)}

    def _draft_intent_design_ip(self, params: dict[str, Any]):
        return self._start_workflow("draft_intent_design_ip", "ip", params)

    def _draft_intent_design_block_design(self, params: dict[str, Any]):
        return self._start_workflow("draft_intent_design_block_design", "block_design", params)

    def _draft_intent_run_simulation(self, params: dict[str, Any]):
        return self._start_workflow("draft_intent_run_simulation", "simulation", params)

    def _draft_intent_execute_ila_debug(self, params: dict[str, Any]):
        return self._start_workflow("draft_intent_execute_ila_debug", "ila_debug", params)

    def _draft_intent_execute_timing_closure(self, params: dict[str, Any]):
        return self._start_workflow("draft_intent_execute_timing_closure", "timing_closure", params)

    def _draft_get_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        try:
            record = self.workflow_manager.get_workflow(workflow_id)
            if record is None:
                raise KeyError(workflow_id)
            workflow = self.workflow_manager.get_workflow_result(workflow_id)
            context = self.workflow_manager.get_workflow_context(workflow_id)
        except KeyError:
            return self._validation_error(
                code="WORKFLOW_NOT_FOUND",
                message="The requested workflow does not exist.",
                detail=workflow_id,
            )
        return {"workflow": workflow, "context": context}

    def _draft_list_workflows(self, params: dict[str, Any]) -> dict[str, Any]:
        workspace_id = self._optional_string(params, "workspace_id")
        records = self.workflow_manager.list_workflows(workspace_id=workspace_id)
        return {"workflows": [record.latest_result for record in records if record.latest_result is not None]}

    def _draft_get_workflow_events(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        try:
            record = self.workflow_manager.get_workflow(workflow_id)
            if record is None:
                raise KeyError(workflow_id)
        except KeyError:
            return self._validation_error(
                code="WORKFLOW_NOT_FOUND",
                message="The requested workflow does not exist.",
                detail=workflow_id,
            )
        return {"workflow_id": workflow_id, "events": self.workflow_manager.list_workflow_events(workflow_id)}

    def _draft_confirm_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        summary = self._optional_string(params, "summary") or "Workflow confirmation approved."
        try:
            workflow = self.workflow_manager.confirm_workflow(workflow_id, summary=summary)
        except (KeyError, ValueError) as exc:
            return self._validation_error(
                code="WORKFLOW_CONTROL_INVALID",
                message="The requested workflow confirmation is not valid in the current state.",
                detail=str(exc),
            )
        return {"workflow": workflow}

    def _draft_reject_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        summary = self._optional_string(params, "summary") or "Workflow confirmation rejected."
        try:
            workflow = self.workflow_manager.reject_workflow(workflow_id, summary=summary)
        except (KeyError, ValueError) as exc:
            return self._validation_error(
                code="WORKFLOW_CONTROL_INVALID",
                message="The requested workflow rejection is not valid in the current state.",
                detail=str(exc),
            )
        return {"workflow": workflow}

    def _draft_cancel_workflow(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        summary = self._optional_string(params, "summary") or "Workflow canceled."
        try:
            workflow = self.workflow_manager.cancel_workflow(workflow_id, summary=summary)
        except (KeyError, ValueError) as exc:
            return self._validation_error(
                code="WORKFLOW_CONTROL_INVALID",
                message="The requested workflow cancel action is not valid in the current state.",
                detail=str(exc),
            )
        return {"workflow": workflow}

    def _draft_submit_workflow_input(self, params: dict[str, Any]) -> dict[str, Any] | ErrorEnvelope:
        workflow_id = self._required_string(params, "workflow_id")
        summary = self._optional_string(params, "summary") or "Workflow input received."
        provided_input = self._optional_object(params, "provided_input")
        if provided_input is None:
            return self._validation_error(
                code="INVALID_PARAMS",
                message="Draft workflow input submission requires a provided_input object.",
                detail="provided_input",
            )
        try:
            workflow = self.workflow_manager.submit_user_input(
                workflow_id,
                provided_input=provided_input,
                summary=summary,
            )
        except (KeyError, ValueError) as exc:
            return self._validation_error(
                code="WORKFLOW_CONTROL_INVALID",
                message="The requested workflow input submission is not valid in the current state.",
                detail=str(exc),
            )
        return {"workflow": workflow}

    def _start_workflow(self, draft_method_name: str, target_domain: str, params: dict[str, Any]):
        workspace_id = self._required_string(params, "workspace_id")
        intent_summary = self._required_string(params, "intent_summary")
        project_path = self._optional_string(params, "project_path")
        active_bd_path = self._optional_string(params, "active_bd_path")
        toolchain_id = self._optional_string(params, "toolchain_id")
        session_id = self._optional_string(params, "session_id")
        design_intent = self._optional_object(params, "design_intent")
        hardware_context = self._optional_object(params, "hardware_context")
        risk_policy = self._optional_object(params, "risk_policy") or {"auto_execute_max_level": "L2"}
        request_data = self._optional_object(params, "request_data") or {}
        if design_intent is None:
            design_intent = {"goal": intent_summary}
        elif "goal" not in design_intent:
            design_intent = {**design_intent, "goal": intent_summary}

        record = self.workflow_manager.create_workflow(
            workspace_id=workspace_id,
            project_path=project_path,
            active_bd_path=active_bd_path,
            toolchain_id=toolchain_id,
            session_id=session_id,
            design_intent=design_intent,
            hardware_context=hardware_context,
            risk_policy=risk_policy,
        )
        iteration = self.workflow_manager.create_iteration(
            record.workflow_id,
            phase=WorkflowIterationPhase.ACTION_PLANNING,
            trigger=draft_method_name,
            summary=f"Draft workflow initialized for {draft_method_name}.",
        )
        requested_risk = self._requested_risk_level(target_domain, design_intent, risk_policy)
        proposal = self._make_action_proposal(
            workflow_id=record.workflow_id,
            draft_method_name=draft_method_name,
            target_domain=target_domain,
            requested_risk=requested_risk,
            intent_summary=intent_summary,
            payload=request_data,
            requires_confirmation=self._risk_rank(requested_risk)
            > self._risk_rank(str(risk_policy.get("auto_execute_max_level", "L2"))),
        )
        self.workflow_manager.record_action_proposal(
            record.workflow_id,
            iteration.iteration_id,
            proposal,
            summary="Draft action proposal prepared.",
        )
        if proposal["requires_confirmation"]:
            return self.workflow_manager.wait_for_confirmation(
                record.workflow_id,
                iteration.iteration_id,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=proposal,
                    intent_summary=intent_summary,
                ),
                action_proposal=proposal,
                summary="Draft workflow is waiting for confirmation before execution dispatch.",
            )
        try:
            return self.workflow_manager.dispatch_action_proposal(
                record.workflow_id,
                iteration.iteration_id,
                summary="Draft workflow dispatched action proposal for execution.",
            )
        except ValueError:
            return self.workflow_manager.get_workflow_result(record.workflow_id)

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

    def _requested_risk_level(self, target_domain: str, design_intent: dict[str, Any], risk_policy: dict[str, Any]) -> str:
        if isinstance(design_intent.get("requested_risk_level"), str):
            return str(design_intent["requested_risk_level"])
        if isinstance(risk_policy.get("requested_risk_level"), str):
            return str(risk_policy["requested_risk_level"])
        return self._DEFAULT_RISK_BY_DOMAIN.get(target_domain, "L2")

    def _risk_rank(self, level: str) -> int:
        return self._RISK_ORDER.get(level, self._RISK_ORDER["L4"])

    def _make_action_proposal(
        self,
        *,
        workflow_id: str,
        draft_method_name: str,
        target_domain: str,
        requested_risk: str,
        intent_summary: str,
        payload: dict[str, Any],
        requires_confirmation: bool,
    ) -> dict[str, Any]:
        return {
            "proposal_id": f"proposal_{workflow_id[-6:]}_{target_domain}",
            "workflow_id": workflow_id,
            "action_type": draft_method_name,
            "target_domain": target_domain,
            "input_refs": [],
            "design_delta_preview": [],
            "expected_outputs": self._expected_outputs(target_domain),
            "risk_level": requested_risk,
            "requires_confirmation": requires_confirmation,
            "summary": intent_summary,
            "payload": {
                "draft_method_name": draft_method_name,
                "stability": "draft_internal",
                **payload,
            },
        }

    def _make_confirmation_request(self, *, workflow_id: str, proposal: dict[str, Any], intent_summary: str) -> dict[str, Any]:
        return {
            "confirmation_id": f"confirm_{workflow_id[-6:]}",
            "workflow_id": workflow_id,
            "status": "requires_confirmation",
            "risk_level": proposal["risk_level"],
            "action_type": proposal["action_type"],
            "action_summary": intent_summary,
            "action_proposal_ref": proposal["proposal_id"],
        }

    def _expected_outputs(self, target_domain: str) -> list[str]:
        mapping = {
            "ip": ["design_deltas", "evidence_bundles", "generated_sources"],
            "block_design": ["design_deltas", "evidence_bundles", "bd_artifacts"],
            "simulation": ["evidence_bundles", "simulation_artifacts"],
            "ila_debug": ["design_deltas", "evidence_bundles", "capture_artifacts"],
            "timing_closure": ["design_deltas", "evidence_bundles", "constraint_artifacts"],
        }
        return mapping.get(target_domain, ["design_deltas", "evidence_bundles"])

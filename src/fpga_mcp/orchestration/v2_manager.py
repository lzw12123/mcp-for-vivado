from __future__ import annotations

from collections import defaultdict
from threading import RLock
from uuid import uuid4

from .models import utc_now
from .v2_models import (
    WorkflowContext,
    WorkflowDecisionMode,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowIterationPhase,
    WorkflowIterationRecord,
    WorkflowResult,
    WorkflowState,
)


class InMemoryWorkflowManager:
    """Internal v2 workflow registry used by the draft MCP shell."""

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

    def __init__(self) -> None:
        self._lock = RLock()
        self._contexts: dict[str, WorkflowContext] = {}
        self._iterations: dict[str, list[WorkflowIterationRecord]] = defaultdict(list)
        self._events: dict[str, list[WorkflowEvent]] = defaultdict(list)
        self._results: dict[str, WorkflowResult] = {}

    def start_draft_workflow(
        self,
        *,
        draft_method_name: str,
        workspace_id: str,
        target_domain: str,
        intent_summary: str,
        project_path: str | None = None,
        active_bd_path: str | None = None,
        toolchain_id: str | None = None,
        session_id: str | None = None,
        design_intent: dict | None = None,
        hardware_context: dict | None = None,
        risk_policy: dict | None = None,
        data: dict | None = None,
    ) -> WorkflowResult:
        with self._lock:
            workflow_id = f"wf_{uuid4().hex[:12]}"
            iteration_id = f"iter_{uuid4().hex[:12]}"
            normalized_intent = dict(design_intent or {})
            if "goal" not in normalized_intent:
                normalized_intent["goal"] = intent_summary

            context = WorkflowContext(
                workflow_id=workflow_id,
                workspace_id=workspace_id,
                project_path=project_path,
                active_bd_path=active_bd_path,
                toolchain_id=toolchain_id,
                session_id=session_id,
                design_intent=normalized_intent,
                hardware_context=dict(hardware_context or {}),
                risk_policy=dict(risk_policy or {"auto_execute_max_level": "L2"}),
                loop_state=WorkflowState.DRAFT,
            )
            self._contexts[workflow_id] = context

            self._append_event(
                WorkflowEvent(
                    timestamp=utc_now(),
                    workflow_id=workflow_id,
                    event_type=WorkflowEventType.WORKFLOW_STARTED,
                    workflow_state=WorkflowState.RUNNING,
                    summary=f"Draft workflow created for {draft_method_name}.",
                    data={
                        "draft_method_name": draft_method_name,
                        "target_domain": target_domain,
                        "intent_summary": intent_summary,
                    },
                )
            )

            iteration = WorkflowIterationRecord(
                iteration_id=iteration_id,
                workflow_id=workflow_id,
                index=1,
                phase=WorkflowIterationPhase.ACTION_PLANNING,
                trigger=draft_method_name,
                summary=intent_summary,
            )
            self._iterations[workflow_id].append(iteration)

            self._append_event(
                WorkflowEvent(
                    timestamp=utc_now(),
                    workflow_id=workflow_id,
                    iteration_id=iteration_id,
                    event_type=WorkflowEventType.ITERATION_STARTED,
                    workflow_state=WorkflowState.RUNNING,
                    iteration_phase=WorkflowIterationPhase.INTENT_SYNC,
                    summary="Draft workflow iteration initialized.",
                    data={"draft_method_name": draft_method_name},
                )
            )

            requested_risk = self._requested_risk_level(target_domain, normalized_intent, risk_policy or {})
            decision_mode = self._decide_mode(requested_risk, context.risk_policy)
            proposal = self._make_action_proposal(
                workflow_id=workflow_id,
                draft_method_name=draft_method_name,
                target_domain=target_domain,
                requested_risk=requested_risk,
                intent_summary=intent_summary,
                payload=data or {},
                requires_confirmation=decision_mode == WorkflowDecisionMode.REQUIRES_CONFIRMATION,
            )
            iteration.action_proposal = proposal
            iteration.decision_mode = decision_mode
            iteration.phase = WorkflowIterationPhase.RISK_EVALUATION

            self._append_event(
                WorkflowEvent(
                    timestamp=utc_now(),
                    workflow_id=workflow_id,
                    iteration_id=iteration_id,
                    event_type=WorkflowEventType.ACTION_PROPOSED,
                    workflow_state=WorkflowState.RUNNING,
                    iteration_phase=iteration.phase,
                    summary="Draft action proposal prepared.",
                    action_proposal=proposal,
                    data={"draft_method_name": draft_method_name},
                )
            )

            if decision_mode == WorkflowDecisionMode.REQUIRES_CONFIRMATION:
                confirmation_request = self._make_confirmation_request(
                    workflow_id=workflow_id,
                    proposal=proposal,
                    intent_summary=intent_summary,
                )
                iteration.confirmation_request = confirmation_request
                context.apply_iteration(iteration, WorkflowState.WAITING_FOR_CONFIRMATION)
                summary = "Draft workflow is waiting for confirmation before execution wiring."
                self._append_event(
                    WorkflowEvent(
                        timestamp=utc_now(),
                        workflow_id=workflow_id,
                        iteration_id=iteration_id,
                        event_type=WorkflowEventType.REQUIRES_CONFIRMATION,
                        workflow_state=context.loop_state,
                        iteration_phase=iteration.phase,
                        summary=summary,
                        action_proposal=proposal,
                        confirmation_request=confirmation_request,
                    )
                )
            else:
                context.apply_iteration(iteration, WorkflowState.RUNNING)
                summary = "Draft workflow accepted; execution remains behind the internal workflow shell."

            result = WorkflowResult.from_context(
                context,
                summary=summary,
                latest_iteration=iteration,
                data={
                    "draft_method_name": draft_method_name,
                    "stability": "draft_internal",
                    "target_domain": target_domain,
                    "execution_mode": "workflow_shell_only",
                    "requested_risk_level": requested_risk,
                    **dict(data or {}),
                },
            )
            self._results[workflow_id] = result
            return result

    def get_workflow_result(self, workflow_id: str) -> WorkflowResult | None:
        return self._results.get(workflow_id)

    def get_workflow_context(self, workflow_id: str) -> WorkflowContext | None:
        return self._contexts.get(workflow_id)

    def list_workflow_results(self, workspace_id: str | None = None) -> list[WorkflowResult]:
        results = self._results.values()
        if workspace_id is not None:
            results = (item for item in results if item.workspace_id == workspace_id)
        return sorted(results, key=lambda item: (item.workspace_id, item.workflow_id))

    def list_workflow_events(self, workflow_id: str) -> list[WorkflowEvent]:
        return list(self._events.get(workflow_id, []))

    def _append_event(self, event: WorkflowEvent) -> None:
        self._events[event.workflow_id].append(event)

    def _requested_risk_level(self, target_domain: str, design_intent: dict, risk_policy: dict) -> str:
        if isinstance(design_intent.get("requested_risk_level"), str):
            return str(design_intent["requested_risk_level"])
        if isinstance(risk_policy.get("requested_risk_level"), str):
            return str(risk_policy["requested_risk_level"])
        return self._DEFAULT_RISK_BY_DOMAIN.get(target_domain, "L2")

    def _decide_mode(self, requested_risk: str, risk_policy: dict) -> WorkflowDecisionMode:
        auto_max = str(risk_policy.get("auto_execute_max_level", "L2"))
        if self._risk_rank(requested_risk) > self._risk_rank(auto_max):
            return WorkflowDecisionMode.REQUIRES_CONFIRMATION
        return WorkflowDecisionMode.AUTO_EXECUTE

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
        payload: dict,
        requires_confirmation: bool,
    ) -> dict:
        return {
            "proposal_id": f"proposal_{uuid4().hex[:12]}",
            "workflow_id": workflow_id,
            "action_type": draft_method_name,
            "target_domain": target_domain,
            "input_refs": [],
            "design_delta_preview": [],
            "expected_outputs": self._expected_outputs(target_domain),
            "risk_level": requested_risk,
            "requires_confirmation": requires_confirmation,
            "summary": intent_summary,
            "payload": payload,
        }

    def _make_confirmation_request(self, *, workflow_id: str, proposal: dict, intent_summary: str) -> dict:
        return {
            "confirmation_id": f"confirm_{uuid4().hex[:12]}",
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

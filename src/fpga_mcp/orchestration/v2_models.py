from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from .models import VisibleStep, utc_now


StructuredObject = dict[str, Any]


def _coerce_enum(enum_type: type[StrEnum], value: Any, default: StrEnum) -> StrEnum:
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError:
            return default
    return default


class WorkflowState(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    WAITING_FOR_INPUT = "waiting_for_input"
    WAITING_FOR_CONFIRMATION = "waiting_for_confirmation"
    BLOCKED = "blocked"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


class WorkflowIterationPhase(StrEnum):
    INTENT_SYNC = "intent_sync"
    PARAMETER_INFERENCE = "parameter_inference"
    ACTION_PLANNING = "action_planning"
    RISK_EVALUATION = "risk_evaluation"
    EXECUTION_DISPATCH = "execution_dispatch"
    EVIDENCE_INGEST = "evidence_ingest"
    CONTEXT_UPDATE = "context_update"
    ITERATION_FINALIZE = "iteration_finalize"


class WorkflowDecisionMode(StrEnum):
    AUTO_EXECUTE = "auto_execute"
    REQUIRES_CONFIRMATION = "requires_confirmation"
    REQUIRES_USER_INPUT = "requires_user_input"
    BLOCKED = "blocked"


class SimulationReentryPriority(StrEnum):
    TIMING_FIRST = "timing_first"
    SIMULATION_FIRST = "simulation_first"
    POLICY_DRIVEN = "policy_driven"


class WorkflowEventType(StrEnum):
    WORKFLOW_STARTED = "workflow_started"
    ITERATION_STARTED = "iteration_started"
    PARAMETER_INFERENCE_COMPLETED = "parameter_inference_completed"
    ACTION_PROPOSED = "action_proposed"
    TRANSITION_EVALUATED = "transition_evaluated"
    TRANSITION_SELECTED = "transition_selected"
    TRANSITION_REJECTED = "transition_rejected"
    REQUIRES_CONFIRMATION = "requires_confirmation"
    REQUIRES_USER_INPUT = "requires_user_input"
    EXECUTION_DISPATCHED = "execution_dispatched"
    EVIDENCE_INGESTED = "evidence_ingested"
    CONTEXT_UPDATED = "context_updated"
    WORKFLOW_BLOCKED = "workflow_blocked"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"
    WORKFLOW_CANCELED = "workflow_canceled"


def _dedupe_append(items: list[str], values: list[str]) -> None:
    for value in values:
        if value not in items:
            items.append(value)


def _collect_refs(objects: list[StructuredObject], key: str) -> list[str]:
    refs: list[str] = []
    for item in objects:
        value = item.get(key)
        if isinstance(value, str) and value:
            refs.append(value)
    return refs


@dataclass(slots=True)
class WorkflowIterationRecord:
    iteration_id: str
    workflow_id: str
    index: int
    phase: WorkflowIterationPhase = WorkflowIterationPhase.INTENT_SYNC
    decision_mode: WorkflowDecisionMode | None = None
    trigger: str | None = None
    child_task_ids: list[str] = field(default_factory=list)
    parameter_inference_result: StructuredObject | None = None
    action_proposal: StructuredObject | None = None
    confirmation_request: StructuredObject | None = None
    design_deltas: list[StructuredObject] = field(default_factory=list)
    evidence_bundles: list[StructuredObject] = field(default_factory=list)
    visible_steps: list[str] = field(default_factory=list)
    summary: str = ""
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    @property
    def delta_refs(self) -> list[str]:
        return _collect_refs(self.design_deltas, "delta_id")

    @property
    def evidence_refs(self) -> list[str]:
        return _collect_refs(self.evidence_bundles, "evidence_id")

    @property
    def parameter_inference_ref(self) -> str | None:
        result = self.parameter_inference_result or {}
        value = result.get("request_id")
        return value if isinstance(value, str) and value else None

    @property
    def action_proposal_ref(self) -> str | None:
        proposal = self.action_proposal or {}
        value = proposal.get("proposal_id")
        return value if isinstance(value, str) and value else None

    @property
    def confirmation_request_id(self) -> str | None:
        request = self.confirmation_request or {}
        value = request.get("confirmation_id")
        return value if isinstance(value, str) and value else None

    def ingest_task_payload(
        self,
        task_id: str,
        data: StructuredObject,
        *,
        visible_step: VisibleStep | None = None,
    ) -> None:
        if task_id not in self.child_task_ids:
            self.child_task_ids.append(task_id)

        deltas = data.get("design_deltas")
        if isinstance(deltas, list):
            self.design_deltas.extend(item for item in deltas if isinstance(item, dict))

        evidence = data.get("evidence_bundles")
        if isinstance(evidence, list):
            self.evidence_bundles.extend(item for item in evidence if isinstance(item, dict))

        parameter_inference = data.get("parameter_inference_result")
        if isinstance(parameter_inference, dict):
            self.parameter_inference_result = parameter_inference

        action_proposal = data.get("action_proposal")
        if isinstance(action_proposal, dict):
            self.action_proposal = action_proposal

        confirmation_request = data.get("confirmation_request")
        if isinstance(confirmation_request, dict):
            self.confirmation_request = confirmation_request

        if visible_step is not None and visible_step.value not in self.visible_steps:
            self.visible_steps.append(visible_step.value)

        self.updated_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "iteration_id": self.iteration_id,
            "workflow_id": self.workflow_id,
            "index": self.index,
            "phase": self.phase.value,
            "decision_mode": self.decision_mode.value if self.decision_mode else None,
            "trigger": self.trigger,
            "child_task_ids": self.child_task_ids,
            "parameter_inference_result": self.parameter_inference_result,
            "action_proposal": self.action_proposal,
            "confirmation_request": self.confirmation_request,
            "design_deltas": self.design_deltas,
            "evidence_bundles": self.evidence_bundles,
            "delta_refs": self.delta_refs,
            "evidence_refs": self.evidence_refs,
            "visible_steps": self.visible_steps,
            "summary": self.summary,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: StructuredObject) -> "WorkflowIterationRecord":
        return cls(
            iteration_id=str(data["iteration_id"]),
            workflow_id=str(data["workflow_id"]),
            index=int(data["index"]),
            phase=_coerce_enum(WorkflowIterationPhase, data.get("phase"), WorkflowIterationPhase.INTENT_SYNC),
            decision_mode=(
                _coerce_enum(WorkflowDecisionMode, data.get("decision_mode"), WorkflowDecisionMode.AUTO_EXECUTE)
                if data.get("decision_mode") is not None
                else None
            ),
            trigger=str(data["trigger"]) if isinstance(data.get("trigger"), str) else None,
            child_task_ids=[str(item) for item in data.get("child_task_ids", []) if isinstance(item, str)],
            parameter_inference_result=dict(data["parameter_inference_result"])
            if isinstance(data.get("parameter_inference_result"), dict)
            else None,
            action_proposal=dict(data["action_proposal"]) if isinstance(data.get("action_proposal"), dict) else None,
            confirmation_request=dict(data["confirmation_request"])
            if isinstance(data.get("confirmation_request"), dict)
            else None,
            design_deltas=[dict(item) for item in data.get("design_deltas", []) if isinstance(item, dict)],
            evidence_bundles=[dict(item) for item in data.get("evidence_bundles", []) if isinstance(item, dict)],
            visible_steps=[str(item) for item in data.get("visible_steps", []) if isinstance(item, str)],
            summary=str(data.get("summary", "")),
            created_at=str(data.get("created_at") or utc_now()),
            updated_at=str(data.get("updated_at") or utc_now()),
        )


@dataclass(slots=True)
class WorkflowContext:
    workflow_id: str
    workspace_id: str
    project_path: str | None = None
    active_bd_path: str | None = None
    toolchain_id: str | None = None
    session_id: str | None = None
    design_intent: StructuredObject = field(default_factory=dict)
    hardware_context: StructuredObject = field(default_factory=dict)
    risk_policy: StructuredObject = field(default_factory=dict)
    loop_state: WorkflowState = WorkflowState.DRAFT
    current_iteration_index: int = 0
    last_parameter_inference_ref: str | None = None
    last_action_proposal_ref: str | None = None
    pending_confirmation_id: str | None = None
    delta_refs: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    simulation_context_inventory_ref: str | None = None
    coverage_inventory_ref: str | None = None
    coverage_proof_refs: list[str] = field(default_factory=list)
    last_post_design_simulation_ref: str | None = None
    post_design_functional_policy_ref: str | None = None
    simulation_reentry_priority: SimulationReentryPriority | None = None
    task_ids: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=utc_now)

    def apply_iteration(self, iteration: WorkflowIterationRecord, state: WorkflowState) -> None:
        self.current_iteration_index = max(self.current_iteration_index, iteration.index)
        self.loop_state = state

        if iteration.parameter_inference_ref is not None:
            self.last_parameter_inference_ref = iteration.parameter_inference_ref

        if iteration.action_proposal_ref is not None:
            self.last_action_proposal_ref = iteration.action_proposal_ref

        self.pending_confirmation_id = iteration.confirmation_request_id

        _dedupe_append(self.delta_refs, iteration.delta_refs)
        _dedupe_append(self.evidence_refs, iteration.evidence_refs)
        _dedupe_append(self.task_ids, iteration.child_task_ids)
        self.updated_at = utc_now()

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "workspace_id": self.workspace_id,
            "project_path": self.project_path,
            "active_bd_path": self.active_bd_path,
            "toolchain_id": self.toolchain_id,
            "session_id": self.session_id,
            "design_intent": self.design_intent,
            "hardware_context": self.hardware_context,
            "risk_policy": self.risk_policy,
            "loop_state": self.loop_state.value,
            "current_iteration_index": self.current_iteration_index,
            "last_parameter_inference_ref": self.last_parameter_inference_ref,
            "last_action_proposal_ref": self.last_action_proposal_ref,
            "pending_confirmation_id": self.pending_confirmation_id,
            "delta_refs": self.delta_refs,
            "evidence_refs": self.evidence_refs,
            "artifact_refs": self.artifact_refs,
            "simulation_context_inventory_ref": self.simulation_context_inventory_ref,
            "coverage_inventory_ref": self.coverage_inventory_ref,
            "coverage_proof_refs": self.coverage_proof_refs,
            "last_post_design_simulation_ref": self.last_post_design_simulation_ref,
            "post_design_functional_policy_ref": self.post_design_functional_policy_ref,
            "simulation_reentry_priority": (
                self.simulation_reentry_priority.value if self.simulation_reentry_priority else None
            ),
            "task_ids": self.task_ids,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: StructuredObject) -> "WorkflowContext":
        return cls(
            workflow_id=str(data["workflow_id"]),
            workspace_id=str(data["workspace_id"]),
            project_path=str(data["project_path"]) if isinstance(data.get("project_path"), str) else None,
            active_bd_path=str(data["active_bd_path"]) if isinstance(data.get("active_bd_path"), str) else None,
            toolchain_id=str(data["toolchain_id"]) if isinstance(data.get("toolchain_id"), str) else None,
            session_id=str(data["session_id"]) if isinstance(data.get("session_id"), str) else None,
            design_intent=dict(data["design_intent"]) if isinstance(data.get("design_intent"), dict) else {},
            hardware_context=dict(data["hardware_context"]) if isinstance(data.get("hardware_context"), dict) else {},
            risk_policy=dict(data["risk_policy"]) if isinstance(data.get("risk_policy"), dict) else {},
            loop_state=_coerce_enum(WorkflowState, data.get("loop_state"), WorkflowState.DRAFT),
            current_iteration_index=int(data.get("current_iteration_index", 0)),
            last_parameter_inference_ref=str(data["last_parameter_inference_ref"])
            if isinstance(data.get("last_parameter_inference_ref"), str)
            else None,
            last_action_proposal_ref=str(data["last_action_proposal_ref"])
            if isinstance(data.get("last_action_proposal_ref"), str)
            else None,
            pending_confirmation_id=str(data["pending_confirmation_id"])
            if isinstance(data.get("pending_confirmation_id"), str)
            else None,
            delta_refs=[str(item) for item in data.get("delta_refs", []) if isinstance(item, str)],
            evidence_refs=[str(item) for item in data.get("evidence_refs", []) if isinstance(item, str)],
            artifact_refs=[str(item) for item in data.get("artifact_refs", []) if isinstance(item, str)],
            simulation_context_inventory_ref=str(data["simulation_context_inventory_ref"])
            if isinstance(data.get("simulation_context_inventory_ref"), str)
            else None,
            coverage_inventory_ref=str(data["coverage_inventory_ref"])
            if isinstance(data.get("coverage_inventory_ref"), str)
            else None,
            coverage_proof_refs=[str(item) for item in data.get("coverage_proof_refs", []) if isinstance(item, str)],
            last_post_design_simulation_ref=str(data["last_post_design_simulation_ref"])
            if isinstance(data.get("last_post_design_simulation_ref"), str)
            else None,
            post_design_functional_policy_ref=str(data["post_design_functional_policy_ref"])
            if isinstance(data.get("post_design_functional_policy_ref"), str)
            else None,
            simulation_reentry_priority=(
                _coerce_enum(
                    SimulationReentryPriority,
                    data.get("simulation_reentry_priority"),
                    SimulationReentryPriority.POLICY_DRIVEN,
                )
                if data.get("simulation_reentry_priority") is not None
                else None
            ),
            task_ids=[str(item) for item in data.get("task_ids", []) if isinstance(item, str)],
            updated_at=str(data.get("updated_at") or utc_now()),
        )


@dataclass(slots=True)
class WorkflowEvent:
    timestamp: str
    workflow_id: str
    event_type: WorkflowEventType
    workflow_state: WorkflowState
    summary: str
    iteration_id: str | None = None
    iteration_phase: WorkflowIterationPhase | None = None
    task_id: str | None = None
    parameter_inference_result: StructuredObject | None = None
    action_proposal: StructuredObject | None = None
    confirmation_request: StructuredObject | None = None
    delta_refs: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    data: StructuredObject = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "workflow_id": self.workflow_id,
            "iteration_id": self.iteration_id,
            "event_type": self.event_type.value,
            "workflow_state": self.workflow_state.value,
            "iteration_phase": self.iteration_phase.value if self.iteration_phase else None,
            "task_id": self.task_id,
            "summary": self.summary,
            "parameter_inference_result": self.parameter_inference_result,
            "action_proposal": self.action_proposal,
            "confirmation_request": self.confirmation_request,
            "delta_refs": self.delta_refs,
            "evidence_refs": self.evidence_refs,
            "data": self.data,
        }

    @classmethod
    def from_dict(cls, data: StructuredObject) -> "WorkflowEvent":
        return cls(
            timestamp=str(data.get("timestamp") or utc_now()),
            workflow_id=str(data["workflow_id"]),
            event_type=_coerce_enum(WorkflowEventType, data.get("event_type"), WorkflowEventType.CONTEXT_UPDATED),
            workflow_state=_coerce_enum(WorkflowState, data.get("workflow_state"), WorkflowState.DRAFT),
            summary=str(data.get("summary", "")),
            iteration_id=str(data["iteration_id"]) if isinstance(data.get("iteration_id"), str) else None,
            iteration_phase=(
                _coerce_enum(WorkflowIterationPhase, data.get("iteration_phase"), WorkflowIterationPhase.INTENT_SYNC)
                if data.get("iteration_phase") is not None
                else None
            ),
            task_id=str(data["task_id"]) if isinstance(data.get("task_id"), str) else None,
            parameter_inference_result=dict(data["parameter_inference_result"])
            if isinstance(data.get("parameter_inference_result"), dict)
            else None,
            action_proposal=dict(data["action_proposal"]) if isinstance(data.get("action_proposal"), dict) else None,
            confirmation_request=dict(data["confirmation_request"])
            if isinstance(data.get("confirmation_request"), dict)
            else None,
            delta_refs=[str(item) for item in data.get("delta_refs", []) if isinstance(item, str)],
            evidence_refs=[str(item) for item in data.get("evidence_refs", []) if isinstance(item, str)],
            data=dict(data["data"]) if isinstance(data.get("data"), dict) else {},
        )


@dataclass(slots=True)
class WorkflowResult:
    workflow_id: str
    workspace_id: str
    state: WorkflowState
    summary: str
    current_iteration_index: int
    last_iteration_id: str | None = None
    last_completed_task_id: str | None = None
    delta_refs: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    latest_parameter_inference: StructuredObject | None = None
    latest_action_proposal: StructuredObject | None = None
    pending_confirmation: StructuredObject | None = None
    task_ids: list[str] = field(default_factory=list)
    data: StructuredObject = field(default_factory=dict)

    @classmethod
    def from_context(
        cls,
        context: WorkflowContext,
        *,
        summary: str,
        latest_iteration: WorkflowIterationRecord | None = None,
        data: StructuredObject | None = None,
    ) -> "WorkflowResult":
        last_completed_task_id = None
        latest_parameter_inference = None
        latest_action_proposal = None
        pending_confirmation = None
        last_iteration_id = None

        if latest_iteration is not None:
            last_iteration_id = latest_iteration.iteration_id
            if latest_iteration.child_task_ids:
                last_completed_task_id = latest_iteration.child_task_ids[-1]
            latest_parameter_inference = latest_iteration.parameter_inference_result
            latest_action_proposal = latest_iteration.action_proposal
            if (
                context.pending_confirmation_id is not None
                and latest_iteration.confirmation_request_id == context.pending_confirmation_id
            ):
                pending_confirmation = latest_iteration.confirmation_request

        return cls(
            workflow_id=context.workflow_id,
            workspace_id=context.workspace_id,
            state=context.loop_state,
            summary=summary,
            current_iteration_index=context.current_iteration_index,
            last_iteration_id=last_iteration_id,
            last_completed_task_id=last_completed_task_id,
            delta_refs=list(context.delta_refs),
            evidence_refs=list(context.evidence_refs),
            latest_parameter_inference=latest_parameter_inference,
            latest_action_proposal=latest_action_proposal,
            pending_confirmation=pending_confirmation,
            task_ids=list(context.task_ids),
            data=data or {},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow_id": self.workflow_id,
            "workspace_id": self.workspace_id,
            "state": self.state.value,
            "summary": self.summary,
            "current_iteration_index": self.current_iteration_index,
            "last_iteration_id": self.last_iteration_id,
            "last_completed_task_id": self.last_completed_task_id,
            "delta_refs": self.delta_refs,
            "evidence_refs": self.evidence_refs,
            "latest_parameter_inference": self.latest_parameter_inference,
            "latest_action_proposal": self.latest_action_proposal,
            "pending_confirmation": self.pending_confirmation,
            "task_ids": self.task_ids,
            "data": self.data,
        }

    @classmethod
    def from_dict(cls, data: StructuredObject) -> "WorkflowResult":
        return cls(
            workflow_id=str(data["workflow_id"]),
            workspace_id=str(data["workspace_id"]),
            state=_coerce_enum(WorkflowState, data.get("state"), WorkflowState.DRAFT),
            summary=str(data.get("summary", "")),
            current_iteration_index=int(data.get("current_iteration_index", 0)),
            last_iteration_id=str(data["last_iteration_id"]) if isinstance(data.get("last_iteration_id"), str) else None,
            last_completed_task_id=str(data["last_completed_task_id"])
            if isinstance(data.get("last_completed_task_id"), str)
            else None,
            delta_refs=[str(item) for item in data.get("delta_refs", []) if isinstance(item, str)],
            evidence_refs=[str(item) for item in data.get("evidence_refs", []) if isinstance(item, str)],
            latest_parameter_inference=dict(data["latest_parameter_inference"])
            if isinstance(data.get("latest_parameter_inference"), dict)
            else None,
            latest_action_proposal=dict(data["latest_action_proposal"])
            if isinstance(data.get("latest_action_proposal"), dict)
            else None,
            pending_confirmation=dict(data["pending_confirmation"])
            if isinstance(data.get("pending_confirmation"), dict)
            else None,
            task_ids=[str(item) for item in data.get("task_ids", []) if isinstance(item, str)],
            data=dict(data["data"]) if isinstance(data.get("data"), dict) else {},
        )

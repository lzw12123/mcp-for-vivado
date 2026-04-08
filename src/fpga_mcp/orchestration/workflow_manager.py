from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import json
from pathlib import Path
from threading import RLock
from typing import Any, Protocol
from uuid import uuid4

from .models import TaskResult, VisibleStep, utc_now
from .workflow_execution_bridge import WorkflowExecutionBridge
from .v2_models import (
    StructuredObject,
    WorkflowContext,
    WorkflowDecisionMode,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowIterationPhase,
    WorkflowIterationRecord,
    WorkflowResult,
    WorkflowState,
)


@dataclass(slots=True)
class WorkflowRecord:
    context: WorkflowContext
    iterations: list[WorkflowIterationRecord] = field(default_factory=list)
    events: list[WorkflowEvent] = field(default_factory=list)
    latest_result: WorkflowResult | None = None
    pending_user_input: StructuredObject | None = None
    blocked_reason: StructuredObject | None = None
    created_at: str = field(default_factory=utc_now)

    @property
    def workflow_id(self) -> str:
        return self.context.workflow_id

    @property
    def latest_iteration(self) -> WorkflowIterationRecord | None:
        return self.iterations[-1] if self.iterations else None

    def to_dict(self) -> dict[str, Any]:
        return {
            "context": self.context.to_dict(),
            "iterations": [iteration.to_dict() for iteration in self.iterations],
            "events": [event.to_dict() for event in self.events],
            "latest_result": self.latest_result.to_dict() if self.latest_result else None,
            "pending_user_input": self.pending_user_input,
            "blocked_reason": self.blocked_reason,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: StructuredObject) -> "WorkflowRecord":
        return cls(
            context=WorkflowContext.from_dict(dict(data["context"])),
            iterations=[
                WorkflowIterationRecord.from_dict(item)
                for item in data.get("iterations", [])
                if isinstance(item, dict)
            ],
            events=[WorkflowEvent.from_dict(item) for item in data.get("events", []) if isinstance(item, dict)],
            latest_result=WorkflowResult.from_dict(data["latest_result"])
            if isinstance(data.get("latest_result"), dict)
            else None,
            pending_user_input=dict(data["pending_user_input"])
            if isinstance(data.get("pending_user_input"), dict)
            else None,
            blocked_reason=dict(data["blocked_reason"]) if isinstance(data.get("blocked_reason"), dict) else None,
            created_at=str(data.get("created_at") or utc_now()),
        )


@dataclass(slots=True)
class AutoAdvanceDecision:
    disposition: str
    summary: str
    state: WorkflowState | None = None
    next_action_proposal: StructuredObject | None = None
    confirmation_request: StructuredObject | None = None
    pending_user_input: StructuredObject | None = None
    blocked_reason: StructuredObject | None = None
    result_data: StructuredObject = field(default_factory=dict)


class WorkflowStore(Protocol):
    def save(self, record: WorkflowRecord) -> None: ...

    def get(self, workflow_id: str) -> WorkflowRecord | None: ...

    def list(self, workspace_id: str | None = None) -> list[WorkflowRecord]: ...


class InMemoryWorkflowStore:
    def __init__(self) -> None:
        self._records: dict[str, WorkflowRecord] = {}

    def save(self, record: WorkflowRecord) -> None:
        self._records[record.workflow_id] = record

    def get(self, workflow_id: str) -> WorkflowRecord | None:
        return self._records.get(workflow_id)

    def list(self, workspace_id: str | None = None) -> list[WorkflowRecord]:
        records = self._records.values()
        if workspace_id is not None:
            records = (record for record in records if record.context.workspace_id == workspace_id)
        return sorted(records, key=lambda record: (record.context.updated_at, record.workflow_id))


class FileWorkflowStore:
    def __init__(self, root_dir: str | Path) -> None:
        self._root_dir = Path(root_dir)
        self._root_dir.mkdir(parents=True, exist_ok=True)

    @property
    def root_dir(self) -> Path:
        return self._root_dir

    def save(self, record: WorkflowRecord) -> None:
        target = self._record_path(record.workflow_id)
        temp = target.with_suffix(".json.tmp")
        payload = json.dumps(record.to_dict(), ensure_ascii=False, indent=2)
        temp.write_text(payload, encoding="utf-8")
        temp.replace(target)

    def get(self, workflow_id: str) -> WorkflowRecord | None:
        target = self._record_path(workflow_id)
        if not target.exists():
            return None
        return WorkflowRecord.from_dict(json.loads(target.read_text(encoding="utf-8")))

    def list(self, workspace_id: str | None = None) -> list[WorkflowRecord]:
        records: list[WorkflowRecord] = []
        for target in self._root_dir.glob("*.json"):
            try:
                record = WorkflowRecord.from_dict(json.loads(target.read_text(encoding="utf-8")))
            except (json.JSONDecodeError, KeyError, ValueError, TypeError):
                continue
            if workspace_id is not None and record.context.workspace_id != workspace_id:
                continue
            records.append(record)
        return sorted(records, key=lambda record: (record.context.updated_at, record.workflow_id))

    def _record_path(self, workflow_id: str) -> Path:
        safe_name = "".join(ch if ch.isalnum() or ch in {"-", "_"} else "_" for ch in workflow_id)
        return self._root_dir / f"{safe_name}.json"


def default_workflow_store_dir() -> Path:
    return Path.cwd() / ".fpga_mcp" / "workflow_store" / "v2"


class WorkflowManager:
    """In-memory v2 workflow lifecycle manager with a pluggable persistence store."""

    def __init__(
        self,
        store: WorkflowStore | None = None,
        *,
        execution_bridge: WorkflowExecutionBridge | None = None,
    ) -> None:
        self._lock = RLock()
        self._store = store or InMemoryWorkflowStore()
        self._execution_bridge = execution_bridge

    def create_workflow(
        self,
        *,
        workspace_id: str,
        project_path: str | None = None,
        active_bd_path: str | None = None,
        toolchain_id: str | None = None,
        session_id: str | None = None,
        design_intent: StructuredObject | None = None,
        hardware_context: StructuredObject | None = None,
        risk_policy: StructuredObject | None = None,
        simulation_context_inventory_ref: str | None = None,
        coverage_inventory_ref: str | None = None,
        coverage_proof_refs: list[str] | None = None,
        last_post_design_simulation_ref: str | None = None,
        post_design_functional_policy_ref: str | None = None,
        workflow_id: str | None = None,
    ) -> WorkflowRecord:
        with self._lock:
            design_intent_data = dict(design_intent or {})
            context = WorkflowContext(
                workflow_id=workflow_id or self._next_id("wf"),
                workspace_id=workspace_id,
                project_path=project_path,
                active_bd_path=active_bd_path,
                toolchain_id=toolchain_id,
                session_id=session_id,
                design_intent=design_intent_data,
                hardware_context=dict(hardware_context or {}),
                risk_policy=dict(risk_policy or {}),
                simulation_context_inventory_ref=(
                    str(simulation_context_inventory_ref).strip()
                    if isinstance(simulation_context_inventory_ref, str) and str(simulation_context_inventory_ref).strip()
                    else str(design_intent_data.get("simulation_context_inventory_ref")).strip()
                    if isinstance(design_intent_data.get("simulation_context_inventory_ref"), str)
                    and str(design_intent_data.get("simulation_context_inventory_ref")).strip()
                    else None
                ),
                coverage_inventory_ref=(
                    str(coverage_inventory_ref).strip()
                    if isinstance(coverage_inventory_ref, str) and str(coverage_inventory_ref).strip()
                    else str(design_intent_data.get("coverage_inventory_ref")).strip()
                    if isinstance(design_intent_data.get("coverage_inventory_ref"), str)
                    and str(design_intent_data.get("coverage_inventory_ref")).strip()
                    else None
                ),
                coverage_proof_refs=(
                    self._coerce_string_list(coverage_proof_refs)
                    if isinstance(coverage_proof_refs, list)
                    else self._coerce_string_list(design_intent_data.get("coverage_proof_refs"))
                ),
                last_post_design_simulation_ref=(
                    str(last_post_design_simulation_ref).strip()
                    if isinstance(last_post_design_simulation_ref, str) and str(last_post_design_simulation_ref).strip()
                    else str(design_intent_data.get("last_post_design_simulation_ref")).strip()
                    if isinstance(design_intent_data.get("last_post_design_simulation_ref"), str)
                    and str(design_intent_data.get("last_post_design_simulation_ref")).strip()
                    else None
                ),
                post_design_functional_policy_ref=(
                    str(post_design_functional_policy_ref).strip()
                    if isinstance(post_design_functional_policy_ref, str) and str(post_design_functional_policy_ref).strip()
                    else str(design_intent_data.get("post_design_functional_policy_ref")).strip()
                    if isinstance(design_intent_data.get("post_design_functional_policy_ref"), str)
                    and str(design_intent_data.get("post_design_functional_policy_ref")).strip()
                    else None
                ),
            )
            record = WorkflowRecord(context=context)
            record.latest_result = self._build_result(record, summary="Workflow created in draft state.")
            self._save(record)
            return record

    def get_workflow(self, workflow_id: str) -> WorkflowRecord | None:
        with self._lock:
            return self._store.get(workflow_id)

    def list_workflows(self, workspace_id: str | None = None) -> list[WorkflowRecord]:
        with self._lock:
            return self._store.list(workspace_id=workspace_id)

    def get_workflow_context(self, workflow_id: str) -> WorkflowContext:
        with self._lock:
            return self._require_record(workflow_id).context

    def get_workflow_result(self, workflow_id: str) -> WorkflowResult | None:
        with self._lock:
            record = self._require_record(workflow_id)
            return record.latest_result

    def list_workflow_events(self, workflow_id: str) -> list[WorkflowEvent]:
        with self._lock:
            record = self._require_record(workflow_id)
            return list(record.events)

    def create_iteration(
        self,
        workflow_id: str,
        *,
        phase: WorkflowIterationPhase = WorkflowIterationPhase.INTENT_SYNC,
        trigger: str | None = None,
        iteration_id: str | None = None,
        summary: str = "Iteration started.",
    ) -> WorkflowIterationRecord:
        with self._lock:
            record = self._require_record(workflow_id)
            if record.context.loop_state is WorkflowState.DRAFT:
                self._set_workflow_state(record, WorkflowState.RUNNING)
                self._append_event(
                    record,
                    event_type=WorkflowEventType.WORKFLOW_STARTED,
                    summary="Workflow moved from draft to running.",
                )
            elif record.context.loop_state in {
                WorkflowState.WAITING_FOR_INPUT,
                WorkflowState.WAITING_FOR_CONFIRMATION,
                WorkflowState.BLOCKED,
            }:
                record.pending_user_input = None
                record.blocked_reason = None
                record.context.pending_confirmation_id = None
                self._set_workflow_state(record, WorkflowState.RUNNING)
            elif record.context.loop_state in {
                WorkflowState.SUCCEEDED,
                WorkflowState.FAILED,
                WorkflowState.CANCELED,
            }:
                raise ValueError(f"cannot create a new iteration from terminal workflow state: {record.context.loop_state.value}")

            iteration = WorkflowIterationRecord(
                iteration_id=iteration_id or self._next_id("iter"),
                workflow_id=workflow_id,
                index=len(record.iterations) + 1,
                phase=phase,
                trigger=trigger,
                summary=summary,
            )
            record.iterations.append(iteration)
            record.context.current_iteration_index = iteration.index
            record.context.updated_at = utc_now()
            self._append_event(
                record,
                event_type=WorkflowEventType.ITERATION_STARTED,
                iteration=iteration,
                summary=summary,
            )
            record.latest_result = self._build_result(record, summary=summary, latest_iteration=iteration)
            self._save(record)
            return iteration

    def record_parameter_inference(
        self,
        workflow_id: str,
        iteration_id: str,
        parameter_inference_result: StructuredObject,
        *,
        summary: str = "Parameter inference completed.",
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.PARAMETER_INFERENCE
            iteration.parameter_inference_result = dict(parameter_inference_result)
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.context.apply_iteration(iteration, WorkflowState.RUNNING)
            self._append_event(
                record,
                event_type=WorkflowEventType.PARAMETER_INFERENCE_COMPLETED,
                iteration=iteration,
                summary=summary,
                parameter_inference_result=iteration.parameter_inference_result,
            )
            record.latest_result = self._build_result(record, summary=summary, latest_iteration=iteration)
            self._save(record)
            return record.latest_result

    def record_action_proposal(
        self,
        workflow_id: str,
        iteration_id: str,
        action_proposal: StructuredObject,
        *,
        summary: str = "Action proposal recorded.",
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.ACTION_PLANNING
            iteration.action_proposal = dict(action_proposal)
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.context.apply_iteration(iteration, WorkflowState.RUNNING)
            self._append_event(
                record,
                event_type=WorkflowEventType.ACTION_PROPOSED,
                iteration=iteration,
                summary=summary,
                action_proposal=iteration.action_proposal,
            )
            record.latest_result = self._build_result(record, summary=summary, latest_iteration=iteration)
            self._save(record)
            return record.latest_result

    def dispatch_leaf_task(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        task_id: str,
        summary: str = "Leaf task dispatched.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.EXECUTION_DISPATCH
            if task_id not in iteration.child_task_ids:
                iteration.child_task_ids.append(task_id)
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.context.apply_iteration(iteration, WorkflowState.RUNNING)
            self._append_event(
                record,
                event_type=WorkflowEventType.EXECUTION_DISPATCHED,
                iteration=iteration,
                task_id=task_id,
                summary=summary,
                data=data,
            )
            record.latest_result = self._build_result(record, summary=summary, latest_iteration=iteration)
            self._save(record)
            return record.latest_result

    def dispatch_action_proposal(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        summary: str = "Workflow dispatched action proposal to execution bridge.",
    ) -> WorkflowResult:
        if self._execution_bridge is None:
            raise ValueError("workflow execution bridge is not configured.")

        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            if not isinstance(iteration.action_proposal, dict):
                raise ValueError("workflow iteration has no action proposal to dispatch.")
            action_proposal = dict(iteration.action_proposal)
            context = record.context

        plan = self._execution_bridge.preflight_action(
            workflow_context=context,
            iteration=iteration,
            action_proposal=action_proposal,
        )
        if plan.disposition == "waiting_for_input":
            return self.wait_for_user_input(
                workflow_id,
                iteration_id,
                pending_user_input=dict(plan.pending_user_input or {}),
                summary=plan.summary or "Workflow is waiting for input before dispatch.",
                data={"dispatch_plan": {"target_domain": plan.target_domain}},
            )
        if plan.disposition == "blocked":
            return self.block_workflow(
                workflow_id,
                iteration_id,
                blocked_reason=dict(plan.blocked_reason or {}),
                summary=plan.summary or "Workflow execution dispatch is blocked.",
                data={"dispatch_plan": {"target_domain": plan.target_domain}},
            )

        task_id = plan.task_id
        if not isinstance(task_id, str) or not task_id:
            raise ValueError("workflow execution plan did not provide a task id.")

        self.dispatch_leaf_task(
            workflow_id,
            iteration_id,
            task_id=task_id,
            summary=summary,
            data={
                "target_domain": plan.target_domain,
                "task_type": plan.task_type,
                "project_path": plan.project_path,
            },
        )
        execution_result = self._execution_bridge.execute_plan(
            workflow_context=context,
            iteration=iteration,
            action_proposal=action_proposal,
            plan=plan,
        )
        ingested = self.ingest_leaf_task_result(
            workflow_id,
            iteration_id,
            execution_result.task_result,
            summary=execution_result.summary,
        )
        decision = self._build_post_execution_decision(
            workflow_id,
            iteration_id,
            action_proposal=action_proposal,
            task_result=execution_result.task_result,
            dispatch_task_id=task_id,
        )
        if decision.disposition == "continue":
            return self._auto_continue_workflow(
                workflow_id,
                iteration_id,
                decision=decision,
            )
        if decision.disposition == "waiting_for_confirmation":
            return self._advance_to_confirmation(
                workflow_id,
                iteration_id,
                decision=decision,
            )
        if decision.disposition == "waiting_for_input":
            return self.wait_for_user_input(
                workflow_id,
                iteration_id,
                pending_user_input=dict(decision.pending_user_input or {}),
                summary=decision.summary,
                data=decision.result_data,
            )
        if decision.disposition == "blocked":
            return self.block_workflow(
                workflow_id,
                iteration_id,
                blocked_reason=dict(decision.blocked_reason or {}),
                summary=decision.summary,
                data=decision.result_data,
            )
        terminal_state = decision.state or self._terminal_state_for_task_result(execution_result.task_result)
        return self.finalize_iteration(
            workflow_id,
            iteration_id,
            state=terminal_state,
            summary=decision.summary,
            data=decision.result_data,
        )

    def ingest_leaf_task_result(
        self,
        workflow_id: str,
        iteration_id: str,
        task_result: TaskResult | StructuredObject,
        *,
        summary: str | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            task_id, payload, visible_step, result_data = self._extract_task_result(task_result)

            iteration.phase = WorkflowIterationPhase.EVIDENCE_INGEST
            iteration.ingest_task_payload(task_id, payload, visible_step=visible_step)
            additional_visible_step_statuses = result_data.get("additional_visible_step_statuses")
            if isinstance(additional_visible_step_statuses, list):
                for item in additional_visible_step_statuses:
                    if not isinstance(item, dict):
                        continue
                    step = self._coerce_visible_step(item.get("step"))
                    if step is not None and step.value not in iteration.visible_steps:
                        iteration.visible_steps.append(step.value)
            iteration.summary = summary or result_data["summary"] or "Leaf task result ingested."

            record.context.apply_iteration(iteration, WorkflowState.RUNNING)
            self._apply_task_payload_to_context(record.context, result_data)
            self._append_event(
                record,
                event_type=WorkflowEventType.EVIDENCE_INGESTED,
                iteration=iteration,
                task_id=task_id,
                summary=iteration.summary,
                delta_refs=iteration.delta_refs,
                evidence_refs=iteration.evidence_refs,
                data={
                    "task_state": result_data["task_state"],
                    "task_type": result_data["task_type"],
                },
            )

            iteration.phase = WorkflowIterationPhase.CONTEXT_UPDATE
            iteration.updated_at = utc_now()
            self._append_event(
                record,
                event_type=WorkflowEventType.CONTEXT_UPDATED,
                iteration=iteration,
                task_id=task_id,
                summary="Workflow context updated from ingested leaf task results.",
                delta_refs=list(record.context.delta_refs),
                evidence_refs=list(record.context.evidence_refs),
            )
            record.latest_result = self._build_result(record, summary=iteration.summary, latest_iteration=iteration)
            self._save(record)
            return record.latest_result

    def wait_for_confirmation(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        confirmation_request: StructuredObject,
        action_proposal: StructuredObject | None = None,
        summary: str = "Workflow is waiting for confirmation.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.RISK_EVALUATION
            iteration.decision_mode = WorkflowDecisionMode.REQUIRES_CONFIRMATION
            if action_proposal is not None:
                iteration.action_proposal = dict(action_proposal)
            iteration.confirmation_request = dict(confirmation_request)
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.pending_user_input = None
            record.blocked_reason = None
            record.context.apply_iteration(iteration, WorkflowState.WAITING_FOR_CONFIRMATION)
            self._append_event(
                record,
                event_type=WorkflowEventType.REQUIRES_CONFIRMATION,
                iteration=iteration,
                summary=summary,
                action_proposal=iteration.action_proposal,
                confirmation_request=iteration.confirmation_request,
                data=data,
            )
            record.latest_result = self._build_result(
                record,
                summary=summary,
                latest_iteration=iteration,
                extra_data=data,
            )
            self._save(record)
            return record.latest_result

    def wait_for_user_input(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        pending_user_input: StructuredObject,
        summary: str = "Workflow is waiting for user input.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.RISK_EVALUATION
            iteration.decision_mode = WorkflowDecisionMode.REQUIRES_USER_INPUT
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.pending_user_input = dict(pending_user_input)
            record.blocked_reason = None
            record.context.pending_confirmation_id = None
            self._set_workflow_state(record, WorkflowState.WAITING_FOR_INPUT)
            self._append_event(
                record,
                event_type=WorkflowEventType.REQUIRES_USER_INPUT,
                iteration=iteration,
                summary=summary,
                data={"pending_user_input": record.pending_user_input, **dict(data or {})},
            )
            record.latest_result = self._build_result(
                record,
                summary=summary,
                latest_iteration=iteration,
                extra_data=data,
            )
            self._save(record)
            return record.latest_result

    def block_workflow(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        blocked_reason: StructuredObject,
        summary: str = "Workflow is blocked.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.RISK_EVALUATION
            iteration.decision_mode = WorkflowDecisionMode.BLOCKED
            iteration.summary = summary
            iteration.updated_at = utc_now()
            record.pending_user_input = None
            record.blocked_reason = dict(blocked_reason)
            record.context.pending_confirmation_id = None
            self._set_workflow_state(record, WorkflowState.BLOCKED)
            self._append_event(
                record,
                event_type=WorkflowEventType.WORKFLOW_BLOCKED,
                iteration=iteration,
                summary=summary,
                data={"blocked_reason": record.blocked_reason, **dict(data or {})},
            )
            record.latest_result = self._build_result(
                record,
                summary=summary,
                latest_iteration=iteration,
                extra_data=data,
            )
            self._save(record)
            return record.latest_result

    def finalize_iteration(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        state: WorkflowState = WorkflowState.RUNNING,
        summary: str = "Iteration finalized.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            iteration.phase = WorkflowIterationPhase.ITERATION_FINALIZE
            iteration.summary = summary
            iteration.updated_at = utc_now()

            if state is not WorkflowState.WAITING_FOR_INPUT:
                record.pending_user_input = None
            if state is not WorkflowState.BLOCKED:
                record.blocked_reason = None
            if state is not WorkflowState.WAITING_FOR_CONFIRMATION:
                record.context.pending_confirmation_id = None

            self._set_workflow_state(record, state)
            self._append_event(
                record,
                event_type=self._event_type_for_state(state),
                iteration=iteration,
                summary=summary,
                data=data,
            )
            record.latest_result = self._build_result(
                record,
                summary=summary,
                latest_iteration=iteration,
                extra_data=data,
            )
            self._save(record)
            return record.latest_result

    def confirm_workflow(
        self,
        workflow_id: str,
        *,
        summary: str = "Workflow confirmation approved.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            if record.context.loop_state is not WorkflowState.WAITING_FOR_CONFIRMATION:
                raise ValueError("workflow is not waiting for confirmation.")
            iteration = record.latest_iteration
            if iteration is None or record.context.pending_confirmation_id is None:
                raise ValueError("workflow has no pending confirmation to approve.")
            result = self.finalize_iteration(
                workflow_id,
                iteration.iteration_id,
                state=WorkflowState.RUNNING,
                summary=summary,
                data={"control_action": "confirmed", **dict(data or {})},
            )
        if (
            self._execution_bridge is not None
            and isinstance(iteration.action_proposal, dict)
            and iteration.action_proposal.get("target_domain") in {"block_design", "ip", "simulation", "timing_closure", "ila_debug"}
        ):
            try:
                return self.dispatch_action_proposal(
                    workflow_id,
                    iteration.iteration_id,
                    summary="Workflow confirmation approved; dispatching action proposal.",
                )
            except ValueError:
                return result
        return result

    def submit_user_input(
        self,
        workflow_id: str,
        *,
        provided_input: StructuredObject,
        summary: str = "Workflow input received.",
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            if record.context.loop_state is not WorkflowState.WAITING_FOR_INPUT:
                raise ValueError("workflow is not waiting for input.")
            iteration = record.latest_iteration
            if iteration is None or not isinstance(record.pending_user_input, dict):
                raise ValueError("workflow has no pending user input to apply.")
            pending_user_input = dict(record.pending_user_input)
            recovery_plan = self._build_input_recovery_plan(
                record,
                iteration,
                pending_user_input=pending_user_input,
                provided_input=dict(provided_input),
            )

        if recovery_plan["disposition"] == "waiting_for_input":
            return self.wait_for_user_input(
                workflow_id,
                iteration.iteration_id,
                pending_user_input=dict(recovery_plan["pending_user_input"]),
                summary=str(recovery_plan["summary"]),
            )
        if recovery_plan["disposition"] == "blocked":
            return self.block_workflow(
                workflow_id,
                iteration.iteration_id,
                blocked_reason=dict(recovery_plan["blocked_reason"]),
                summary=str(recovery_plan["summary"]),
            )

        applied_summary = str(recovery_plan.get("summary") or summary)
        applied_data = {
            "control_action": "input_submitted",
            "provided_input": dict(provided_input),
            "input_type": pending_user_input.get("input_type"),
        }
        self.finalize_iteration(
            workflow_id,
            iteration.iteration_id,
            state=WorkflowState.RUNNING,
            summary=applied_summary,
            data=applied_data,
        )

        if recovery_plan["disposition"] == "resume_current_iteration":
            try:
                return self.dispatch_action_proposal(
                    workflow_id,
                    iteration.iteration_id,
                    summary="Workflow resumed dispatch after applying user input.",
                )
            except ValueError:
                return self.get_workflow_result(workflow_id)

        if recovery_plan["disposition"] == "resume_next_iteration":
            next_iteration = self.create_iteration(
                workflow_id,
                phase=WorkflowIterationPhase.ACTION_PLANNING,
                trigger="user_input_resume",
                summary="Workflow started a follow-up iteration after user input recovery.",
            )
            next_action_proposal = dict(recovery_plan["next_action_proposal"])
            self.record_action_proposal(
                workflow_id,
                next_iteration.iteration_id,
                next_action_proposal,
                summary="Workflow generated a follow-up action proposal from user-provided input.",
            )
            if bool(next_action_proposal.get("requires_confirmation", False)):
                return self.wait_for_confirmation(
                    workflow_id,
                    next_iteration.iteration_id,
                    confirmation_request=dict(recovery_plan["confirmation_request"] or {}),
                    action_proposal=next_action_proposal,
                    summary="Recovered workflow now requires confirmation before the next execution round.",
                )
            try:
                return self.dispatch_action_proposal(
                    workflow_id,
                    next_iteration.iteration_id,
                    summary="Workflow resumed execution after applying user input to the next iteration.",
                )
            except ValueError:
                return self.get_workflow_result(workflow_id)

        raise ValueError(f"unsupported recovery disposition: {recovery_plan['disposition']}")

    def reject_workflow(
        self,
        workflow_id: str,
        *,
        summary: str = "Workflow confirmation rejected.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            if record.context.loop_state is not WorkflowState.WAITING_FOR_CONFIRMATION:
                raise ValueError("workflow is not waiting for confirmation.")
            iteration = record.latest_iteration
            if iteration is None or record.context.pending_confirmation_id is None:
                raise ValueError("workflow has no pending confirmation to reject.")
            return self.finalize_iteration(
                workflow_id,
                iteration.iteration_id,
                state=WorkflowState.CANCELED,
                summary=summary,
                data={"control_action": "rejected", **dict(data or {})},
            )

    def cancel_workflow(
        self,
        workflow_id: str,
        *,
        summary: str = "Workflow canceled.",
        data: StructuredObject | None = None,
    ) -> WorkflowResult:
        with self._lock:
            record = self._require_record(workflow_id)
            if record.context.loop_state in {WorkflowState.SUCCEEDED, WorkflowState.FAILED}:
                raise ValueError(f"cannot cancel workflow from terminal state: {record.context.loop_state.value}")
            if record.context.loop_state is WorkflowState.CANCELED and record.latest_result is not None:
                return record.latest_result

            record.pending_user_input = None
            record.blocked_reason = None
            record.context.pending_confirmation_id = None

            iteration = record.latest_iteration
            if iteration is None:
                self._set_workflow_state(record, WorkflowState.CANCELED)
                self._append_event(
                    record,
                    event_type=WorkflowEventType.WORKFLOW_CANCELED,
                    summary=summary,
                    data={"control_action": "canceled", **dict(data or {})},
                )
                record.latest_result = self._build_result(record, summary=summary, extra_data=data)
                self._save(record)
                return record.latest_result

            return self.finalize_iteration(
                workflow_id,
                iteration.iteration_id,
                state=WorkflowState.CANCELED,
                summary=summary,
                data={"control_action": "canceled", **dict(data or {})},
            )

    def _build_result(
        self,
        record: WorkflowRecord,
        *,
        summary: str,
        latest_iteration: WorkflowIterationRecord | None = None,
        extra_data: StructuredObject | None = None,
    ) -> WorkflowResult:
        data: StructuredObject = {
            "iteration_count": len(record.iterations),
            "pending_user_input": record.pending_user_input,
            "blocked_reason": record.blocked_reason,
            "persistence_backend": type(self._store).__name__,
        }
        if latest_iteration is not None:
            data["latest_iteration"] = latest_iteration.to_dict()
            transition_data = self._extract_cross_domain_result_data(latest_iteration.action_proposal)
            if transition_data:
                data["domain_transition"] = transition_data
        if extra_data:
            data.update(extra_data)
        return WorkflowResult.from_context(
            record.context,
            summary=summary,
            latest_iteration=latest_iteration or record.latest_iteration,
            data=data,
        )

    def _append_event(
        self,
        record: WorkflowRecord,
        *,
        event_type: WorkflowEventType,
        summary: str,
        iteration: WorkflowIterationRecord | None = None,
        task_id: str | None = None,
        parameter_inference_result: StructuredObject | None = None,
        action_proposal: StructuredObject | None = None,
        confirmation_request: StructuredObject | None = None,
        delta_refs: list[str] | None = None,
        evidence_refs: list[str] | None = None,
        data: StructuredObject | None = None,
    ) -> WorkflowEvent:
        event = WorkflowEvent(
            timestamp=utc_now(),
            workflow_id=record.workflow_id,
            iteration_id=iteration.iteration_id if iteration else None,
            event_type=event_type,
            workflow_state=record.context.loop_state,
            iteration_phase=iteration.phase if iteration else None,
            task_id=task_id,
            summary=summary,
            parameter_inference_result=parameter_inference_result,
            action_proposal=action_proposal,
            confirmation_request=confirmation_request,
            delta_refs=list(delta_refs or []),
            evidence_refs=list(evidence_refs or []),
            data=dict(data or {}),
        )
        record.events.append(event)
        return event

    def _extract_cross_domain_result_data(self, action_proposal: StructuredObject | None) -> StructuredObject | None:
        if not isinstance(action_proposal, dict):
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        provenance = payload.get("cross_domain_provenance")
        if not isinstance(provenance, dict):
            return None
        result = dict(provenance)
        result.setdefault("next_action_type", action_proposal.get("action_type"))
        result.setdefault("action_target_domain", action_proposal.get("target_domain"))
        result.setdefault("next_risk_level", action_proposal.get("risk_level"))
        result.setdefault("design_delta_preview", list(action_proposal.get("design_delta_preview") or []))
        return result

    def _set_workflow_state(self, record: WorkflowRecord, state: WorkflowState) -> None:
        record.context.loop_state = state
        record.context.updated_at = utc_now()

    def _extract_task_result(
        self,
        task_result: TaskResult | StructuredObject,
    ) -> tuple[str, StructuredObject, VisibleStep | None, dict[str, Any]]:
        if isinstance(task_result, TaskResult):
            outputs = task_result.outputs
            payload = outputs.get("data") if isinstance(outputs, dict) else None
            visible_step = task_result.visible_step_status.step if task_result.visible_step_status else None
            return (
                task_result.task_id,
                dict(payload) if isinstance(payload, dict) else {},
                visible_step,
                {
                    "summary": task_result.summary,
                    "task_state": task_result.state.value,
                    "task_type": task_result.task_type,
                    "outputs": dict(outputs) if isinstance(outputs, dict) else {},
                },
            )

        outputs = task_result.get("outputs")
        payload = outputs.get("data") if isinstance(outputs, dict) else None
        visible_step_status = task_result.get("visible_step_status")
        visible_step_value = visible_step_status.get("step") if isinstance(visible_step_status, dict) else None
        visible_step = self._coerce_visible_step(visible_step_value)
        task_id = task_result.get("task_id")
        if not isinstance(task_id, str) or not task_id:
            raise KeyError("task_result.task_id")

        return (
            task_id,
            dict(payload) if isinstance(payload, dict) else {},
            visible_step,
            {
                "summary": task_result.get("summary"),
                "task_state": task_result.get("state"),
                "task_type": task_result.get("task_type"),
                "outputs": dict(outputs) if isinstance(outputs, dict) else {},
                "additional_visible_step_statuses": list(task_result.get("additional_visible_step_statuses", []))
                if isinstance(task_result.get("additional_visible_step_statuses"), list)
                else [],
            },
        )

    def _coerce_visible_step(self, value: Any) -> VisibleStep | None:
        if value is None:
            return None
        if isinstance(value, VisibleStep):
            return value
        if isinstance(value, str):
            try:
                return VisibleStep(value)
            except ValueError:
                return None
        return None

    def _event_type_for_state(self, state: WorkflowState) -> WorkflowEventType:
        if state is WorkflowState.SUCCEEDED:
            return WorkflowEventType.WORKFLOW_COMPLETED
        if state is WorkflowState.FAILED:
            return WorkflowEventType.WORKFLOW_FAILED
        if state is WorkflowState.CANCELED:
            return WorkflowEventType.WORKFLOW_CANCELED
        if state is WorkflowState.BLOCKED:
            return WorkflowEventType.WORKFLOW_BLOCKED
        if state is WorkflowState.WAITING_FOR_CONFIRMATION:
            return WorkflowEventType.REQUIRES_CONFIRMATION
        if state is WorkflowState.WAITING_FOR_INPUT:
            return WorkflowEventType.REQUIRES_USER_INPUT
        return WorkflowEventType.CONTEXT_UPDATED

    def _terminal_state_for_task_result(self, task_result: StructuredObject) -> WorkflowState:
        state = task_result.get("state")
        return WorkflowState.SUCCEEDED if state == "succeeded" else WorkflowState.FAILED

    def _build_input_recovery_plan(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        pending_user_input: StructuredObject,
        provided_input: StructuredObject,
    ) -> StructuredObject:
        input_type = pending_user_input.get("input_type")
        if input_type == "workflow_execution_context":
            return self._recover_execution_context_input(
                record,
                iteration,
                pending_user_input=pending_user_input,
                provided_input=provided_input,
            )
        if input_type == "timing_closure_candidate_constraints":
            return self._recover_timing_closure_candidate_input(
                record,
                iteration,
                pending_user_input=pending_user_input,
                provided_input=provided_input,
            )
        return {
            "disposition": "blocked",
            "summary": "Workflow cannot recover from this input type yet.",
            "blocked_reason": {
                "reason": "unsupported_input_recovery_type",
                "message": "The current workflow manager round does not support recovery for this pending input type.",
                "input_type": input_type,
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            },
        }

    def _recover_execution_context_input(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        pending_user_input: StructuredObject,
        provided_input: StructuredObject,
    ) -> StructuredObject:
        action_proposal = iteration.action_proposal
        if not isinstance(action_proposal, dict):
            return {
                "disposition": "blocked",
                "summary": "Workflow cannot apply user input because the iteration has no action proposal.",
                "blocked_reason": {
                    "reason": "missing_action_proposal",
                    "message": "Execution-context recovery requires an action proposal on the waiting iteration.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
            }

        updated_proposal = deepcopy(action_proposal)
        payload = dict(updated_proposal.get("payload") or {})
        request_data = provided_input.get("request_data")
        if isinstance(request_data, dict):
            payload = self._deep_merge_dicts(payload, request_data)
        direct_spec = provided_input.get("spec")
        if isinstance(direct_spec, dict):
            existing_spec = payload.get("spec")
            if not isinstance(existing_spec, dict):
                existing_spec = {}
            payload["spec"] = self._deep_merge_dicts(existing_spec, direct_spec)
        if isinstance(provided_input.get("project_path"), str) and provided_input["project_path"].strip():
            record.context.project_path = str(provided_input["project_path"]).strip()
            payload["project_path"] = record.context.project_path
        selected_toolchain_id = self._resolve_toolchain_input(provided_input)
        if selected_toolchain_id is not None:
            record.context.toolchain_id = selected_toolchain_id
            payload["toolchain_id"] = record.context.toolchain_id
        if isinstance(provided_input.get("session_id"), str) and provided_input["session_id"].strip():
            record.context.session_id = str(provided_input["session_id"]).strip()
        if isinstance(provided_input.get("active_bd_path"), str) and provided_input["active_bd_path"].strip():
            record.context.active_bd_path = str(provided_input["active_bd_path"]).strip()
        if isinstance(provided_input.get("hardware_context"), dict):
            record.context.hardware_context = self._deep_merge_dicts(record.context.hardware_context, provided_input["hardware_context"])
        if isinstance(provided_input.get("design_intent"), dict):
            record.context.design_intent = self._deep_merge_dicts(record.context.design_intent, provided_input["design_intent"])
        updated_proposal["payload"] = payload
        iteration.action_proposal = updated_proposal
        iteration.updated_at = utc_now()
        record.context.updated_at = utc_now()

        missing_fields = self._merge_missing_field_hints(
            pending_user_input.get("missing_fields"),
            provided_input=provided_input,
            merged_payload=payload,
            context=record.context,
        )
        if missing_fields:
            return {
                "disposition": "waiting_for_input",
                "summary": "Workflow input was applied, but required execution context is still incomplete.",
                "pending_user_input": {
                    **pending_user_input,
                    "missing_fields": missing_fields,
                },
            }
        return {
            "disposition": "resume_current_iteration",
            "summary": "Workflow applied user input and is resuming the waiting iteration.",
        }

    def _resolve_toolchain_input(self, provided_input: StructuredObject) -> str | None:
        if isinstance(provided_input.get("toolchain_id"), str) and provided_input["toolchain_id"].strip():
            selected = str(provided_input["toolchain_id"]).strip()
            if selected != "other_version_path":
                return selected
        toolchain_version = provided_input.get("toolchain_version")
        if not isinstance(toolchain_version, str) or not toolchain_version.strip() or self._execution_bridge is None:
            custom_path = self._resolve_custom_toolchain_path_input(provided_input)
            if custom_path is None or self._execution_bridge is None:
                return None
            toolchain = self._execution_bridge.register_toolchain_from_path(custom_path, platform_name="windows")
            return toolchain.toolchain_id if toolchain is not None else None
        normalized_version = toolchain_version.strip()
        matches = [
            toolchain.toolchain_id
            for toolchain in self._execution_bridge.list_registered_toolchains()
            if toolchain.version == normalized_version
        ]
        if len(matches) == 1:
            return matches[0]
        custom_path = self._resolve_custom_toolchain_path_input(provided_input)
        if custom_path is not None and self._execution_bridge is not None:
            toolchain = self._execution_bridge.register_toolchain_from_path(custom_path, platform_name="windows")
            if toolchain is not None:
                return toolchain.toolchain_id
        return None

    def _resolve_custom_toolchain_path_input(self, provided_input: StructuredObject) -> str | None:
        for key in ("toolchain_install_path", "toolchain_executable_path"):
            value = provided_input.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _recover_timing_closure_candidate_input(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        pending_user_input: StructuredObject,
        provided_input: StructuredObject,
    ) -> StructuredObject:
        action_proposal = iteration.action_proposal
        if not isinstance(action_proposal, dict):
            return {
                "disposition": "blocked",
                "summary": "Workflow cannot generate the next timing-closure round because the current proposal is missing.",
                "blocked_reason": {
                    "reason": "missing_action_proposal",
                    "message": "Timing-closure recovery requires the current iteration action proposal.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
            }

        updated_proposal = deepcopy(action_proposal)
        payload = dict(updated_proposal.get("payload") or {})
        auto_advance = dict(payload.get("auto_advance") or {})
        library = self._coerce_timing_candidate_entries(auto_advance.get("candidate_constraints_library"))
        provided_candidates = self._coerce_timing_candidate_entries(provided_input.get("candidate_constraints_library"))
        if not provided_candidates:
            provided_candidates = self._coerce_timing_candidate_entries(provided_input.get("candidate_constraints"))
        if not provided_candidates and isinstance(provided_input.get("request_data"), dict):
            request_data = dict(provided_input["request_data"])
            provided_candidates = self._coerce_timing_candidate_entries(request_data.get("candidate_constraints_library"))
            if not provided_candidates:
                provided_candidates = self._coerce_timing_candidate_entries(request_data.get("candidate_constraints"))
        known_constraints = {
            candidate["constraint"]
            for candidate in library
            if isinstance(candidate.get("constraint"), str)
        }
        for candidate in provided_candidates:
            constraint = candidate.get("constraint")
            if not isinstance(constraint, str) or not constraint:
                continue
            if constraint in known_constraints:
                continue
            library.append(candidate)
            known_constraints.add(constraint)
        auto_advance["candidate_constraints_library"] = library
        payload["auto_advance"] = auto_advance
        updated_proposal["payload"] = payload
        iteration.action_proposal = updated_proposal
        iteration.updated_at = utc_now()
        record.context.updated_at = utc_now()

        next_candidate = self._next_timing_candidate_entry(payload, auto_advance)
        if next_candidate is None:
            return {
                "disposition": "waiting_for_input",
                "summary": "Workflow input was applied, but no new timing candidate constraint is available yet.",
                "pending_user_input": {
                    **pending_user_input,
                    "message": "Provide at least one unused timing constraint candidate to continue auto-advance.",
                },
            }

        after_wns = self._coerce_float(pending_user_input.get("after_wns"), default=0.0) or 0.0
        target_wns = self._coerce_float(pending_user_input.get("target_wns"), default=0.0) or 0.0
        next_action_proposal = self._generate_next_timing_closure_action_proposal(
            record,
            iteration,
            action_proposal=updated_proposal,
            next_candidate=next_candidate,
            after_wns=after_wns,
            target_wns=target_wns,
        )
        confirmation_request = None
        if bool(next_action_proposal.get("requires_confirmation", False)):
            confirmation_request = self._make_confirmation_request(
                workflow_id=record.workflow_id,
                proposal=next_action_proposal,
                action_summary=str(next_action_proposal.get("summary") or "Recovered timing-closure action."),
                index=iteration.index + 1,
            )
        return {
            "disposition": "resume_next_iteration",
            "summary": "Workflow applied new timing candidates and prepared the next timing-closure iteration.",
            "next_action_proposal": next_action_proposal,
            "confirmation_request": confirmation_request,
        }

    def _merge_missing_field_hints(
        self,
        current_missing_fields: Any,
        *,
        provided_input: StructuredObject,
        merged_payload: StructuredObject,
        context: WorkflowContext,
    ) -> list[str]:
        known_fields: list[str] = []
        if isinstance(current_missing_fields, list):
            known_fields = [str(item) for item in current_missing_fields if isinstance(item, str)]
        if not known_fields:
            return []

        remaining: list[str] = []
        merged_spec = merged_payload.get("spec")
        for field_name in known_fields:
            if field_name == "project_path":
                if not context.project_path:
                    remaining.append(field_name)
                continue
            if field_name == "toolchain":
                if not context.toolchain_id and not isinstance(merged_payload.get("toolchain"), dict):
                    remaining.append(field_name)
                continue
            if field_name == "spec":
                if not isinstance(merged_spec, dict) or not merged_spec:
                    remaining.append(field_name)
                continue
            remaining.append(field_name)
        return remaining

    def _deep_merge_dicts(self, base: StructuredObject, updates: StructuredObject) -> StructuredObject:
        merged = deepcopy(base)
        for key, value in updates.items():
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = self._deep_merge_dicts(dict(merged[key]), value)
            else:
                merged[key] = deepcopy(value)
        return merged

    def _build_post_execution_decision(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        dispatch_task_id: str,
    ) -> AutoAdvanceDecision:
        result_data = {
            "dispatch_task_id": dispatch_task_id,
            "task_result": task_result,
        }
        terminal_state = self._terminal_state_for_task_result(task_result)
        if terminal_state is WorkflowState.FAILED:
            return AutoAdvanceDecision(
                disposition="finalize",
                state=WorkflowState.FAILED,
                summary=str(task_result.get("summary") or "Workflow execution failed."),
                result_data=result_data,
            )

        with self._lock:
            record = self._require_record(workflow_id)
            iteration = self._require_iteration(record, iteration_id)
            decision = self._maybe_auto_advance_timing_closure(
                record,
                iteration,
                action_proposal=action_proposal,
                task_result=task_result,
                result_data=result_data,
            )
            if decision is None:
                decision = self._maybe_auto_advance_ila_debug(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_simulation_to_timing_closure(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_simulation_to_ila_debug(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_ila_to_simulation(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_ila_to_timing_closure(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_timing_to_design_block_design(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_transition_timing_to_design_ip(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_reenter_design_ip_to_timing_closure(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_reenter_design_ip_to_simulation(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_reenter_design_block_design_to_timing_closure(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
            if decision is None:
                decision = self._maybe_auto_reenter_design_block_design_to_simulation(
                    record,
                    iteration,
                    action_proposal=action_proposal,
                    task_result=task_result,
                    result_data=result_data,
                )
        if decision is not None:
            return decision
        return AutoAdvanceDecision(
            disposition="finalize",
            state=WorkflowState.SUCCEEDED,
            summary=str(task_result.get("summary") or "Workflow execution completed successfully."),
            result_data=result_data,
        )

    def _maybe_auto_advance_timing_closure(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "timing_closure":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        auto_advance = payload.get("auto_advance")
        if not isinstance(auto_advance, dict) or not bool(auto_advance.get("enabled", False)):
            return None

        outputs = task_result.get("outputs")
        if not isinstance(outputs, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing-closure auto-advance could not inspect execution outputs.",
                blocked_reason={
                    "reason": "missing_timing_outputs",
                    "message": "Timing-closure auto-advance requires task outputs.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )
        data = outputs.get("data")
        if not isinstance(data, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing-closure auto-advance could not inspect task payload data.",
                blocked_reason={
                    "reason": "missing_timing_payload",
                    "message": "Timing-closure auto-advance requires outputs.data.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )
        timing_closure = data.get("timing_closure")
        if not isinstance(timing_closure, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing-closure auto-advance could not find timing comparison data.",
                blocked_reason={
                    "reason": "missing_timing_closure_data",
                    "message": "Timing-closure auto-advance requires outputs.data.timing_closure.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )
        comparison = timing_closure.get("comparison")
        after_timing = timing_closure.get("after_timing")
        if not isinstance(comparison, dict) or not isinstance(after_timing, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing-closure auto-advance could not parse before/after timing comparison.",
                blocked_reason={
                    "reason": "invalid_timing_comparison",
                    "message": "Timing-closure auto-advance requires comparison and after_timing dictionaries.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )

        target_wns = self._coerce_float(auto_advance.get("target_wns"), default=0.0)
        max_setup_violations = self._coerce_int(auto_advance.get("max_setup_violations"), default=0)
        after_wns = self._coerce_float(after_timing.get("wns"), default=None)
        after_setup_violations = self._coerce_int(after_timing.get("setup_violations"), default=None)
        comparison_improved = comparison.get("improved")
        stop_on_no_improvement = bool(auto_advance.get("stop_on_no_improvement", True))
        if after_wns is None or after_setup_violations is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing-closure auto-advance could not read post-rerun timing metrics.",
                blocked_reason={
                    "reason": "missing_after_metrics",
                    "message": "Timing-closure auto-advance requires after_timing.wns and after_timing.setup_violations.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )

        target_met = after_wns >= target_wns and after_setup_violations <= max_setup_violations
        if target_met:
            return AutoAdvanceDecision(
                disposition="finalize",
                state=WorkflowState.SUCCEEDED,
                summary=(
                    "Timing-closure workflow met the configured post-rerun target "
                    f"(WNS {after_wns:.3f} ns, setup violations {after_setup_violations})."
                ),
                result_data={
                    **result_data,
                    "auto_advance": {
                        "enabled": True,
                        "status": "target_met",
                        "target_wns": target_wns,
                        "max_setup_violations": max_setup_violations,
                        "stop_on_no_improvement": stop_on_no_improvement,
                        "comparison_improved": comparison_improved,
                    },
                },
            )

        if comparison_improved is False and stop_on_no_improvement:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary=(
                    "Timing-closure auto-advance stopped because the latest rerun did not improve timing, "
                    "so another automatic constraint trial is unlikely to help."
                ),
                blocked_reason={
                    "reason": "auto_advance_no_improvement",
                    "message": "Timing-closure auto-advance stops when comparison.improved is false and stop_on_no_improvement is enabled.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "after_wns": after_wns,
                    "after_setup_violations": after_setup_violations,
                    "target_wns": target_wns,
                    "max_setup_violations": max_setup_violations,
                    "comparison_improved": comparison_improved,
                },
                result_data={
                    **result_data,
                    "auto_advance": {
                        "enabled": True,
                        "status": "no_improvement_blocked",
                        "target_wns": target_wns,
                        "max_setup_violations": max_setup_violations,
                        "stop_on_no_improvement": stop_on_no_improvement,
                        "comparison_improved": comparison_improved,
                    },
                },
            )

        max_iterations = self._coerce_int(auto_advance.get("max_iterations"), default=2)
        if iteration.index >= max_iterations:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary=(
                    "Timing-closure auto-advance stopped because the configured iteration budget was exhausted "
                    f"before reaching WNS {target_wns:.3f} ns."
                ),
                blocked_reason={
                    "reason": "auto_advance_iteration_limit_reached",
                    "message": "Timing-closure auto-advance reached the configured max_iterations without meeting the target.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "max_iterations": max_iterations,
                    "after_wns": after_wns,
                    "after_setup_violations": after_setup_violations,
                    "target_wns": target_wns,
                    "max_setup_violations": max_setup_violations,
                },
                result_data={
                    **result_data,
                    "auto_advance": {
                        "enabled": True,
                        "status": "iteration_limit_reached",
                        "target_wns": target_wns,
                        "max_setup_violations": max_setup_violations,
                        "max_iterations": max_iterations,
                        "stop_on_no_improvement": stop_on_no_improvement,
                        "comparison_improved": comparison_improved,
                    },
                },
            )

        next_candidate = self._next_timing_candidate_entry(payload, auto_advance)
        if next_candidate is None:
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary=(
                    "Timing-closure auto-advance needs another candidate constraint because the current rerun "
                    f"stopped at WNS {after_wns:.3f} ns."
                ),
                pending_user_input={
                    "status": "requires_user_input",
                    "input_type": "timing_closure_candidate_constraints",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "message": "Provide at least one additional timing constraint candidate to continue auto-advance.",
                    "after_wns": after_wns,
                    "after_setup_violations": after_setup_violations,
                    "target_wns": target_wns,
                    "max_setup_violations": max_setup_violations,
                    "comparison_improved": comparison_improved,
                },
                result_data={
                    **result_data,
                    "auto_advance": {
                        "enabled": True,
                        "status": "waiting_for_input",
                        "target_wns": target_wns,
                        "max_setup_violations": max_setup_violations,
                        "stop_on_no_improvement": stop_on_no_improvement,
                        "comparison_improved": comparison_improved,
                    },
                },
            )

        next_action_proposal = self._generate_next_timing_closure_action_proposal(
            record,
            iteration,
            action_proposal=action_proposal,
            next_candidate=next_candidate,
            after_wns=after_wns,
            target_wns=target_wns,
        )
        if bool(next_action_proposal.get("requires_confirmation", False)):
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary=(
                    "Timing-closure auto-advance prepared the next constraint patch round but it exceeds the "
                    "workflow auto-execute risk threshold."
                ),
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(next_action_proposal.get("summary") or "Auto-generated timing-closure action."),
                    index=iteration.index + 1,
                ),
                result_data={
                    **result_data,
                    "auto_advance": {
                        "enabled": True,
                        "status": "requires_confirmation",
                        "target_wns": target_wns,
                        "max_setup_violations": max_setup_violations,
                        "stop_on_no_improvement": stop_on_no_improvement,
                        "comparison_improved": comparison_improved,
                        "next_candidate_constraint": next_candidate["constraint"],
                        "next_candidate_risk_level": next_action_proposal.get("risk_level"),
                    },
                },
            )
        return AutoAdvanceDecision(
            disposition="continue",
            summary=(
                "Timing-closure auto-advance prepared another iteration because the rerun "
                f"reached WNS {after_wns:.3f} ns but the configured target is {target_wns:.3f} ns."
            ),
            next_action_proposal=next_action_proposal,
            result_data={
                **result_data,
                "auto_advance": {
                    "enabled": True,
                    "status": "continuing",
                    "target_wns": target_wns,
                    "max_setup_violations": max_setup_violations,
                    "stop_on_no_improvement": stop_on_no_improvement,
                    "comparison_improved": comparison_improved,
                    "next_candidate_constraint": next_candidate["constraint"],
                    "next_candidate_risk_level": next_action_proposal.get("risk_level"),
                },
            },
        )

    def _maybe_auto_transition_simulation_to_timing_closure(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "simulation":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        cross_domain = payload.get("cross_domain")
        if not isinstance(cross_domain, dict):
            return None
        transition_config = cross_domain.get("simulation_to_timing_closure")
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="simulation",
            target_domain="timing",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for simulation to timing closure.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for simulation -> timing.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "simulation",
                    "target_domain": "timing",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_simulation_transition_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "simulation",
            "target_domain": "timing",
            "action_target_domain": "timing_closure",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the simulation to timing-closure transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            if blocked_reason.get("reason") in {
                "simulation_requires_hardware_corroboration",
            } and self._transition_config_enabled(
                payload,
                "simulation_to_ila_debug",
                "run_simulation_to_execute_ila_debug",
            ):
                return None
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the simulation to timing-closure transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Simulation evidence indicates a pure functional issue, so the workflow will not auto-jump into timing closure.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": ["evidence_classification"],
                "message": "Clarify whether the simulation failure is timing-related before workflow can transition into timing closure.",
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from simulation into timing closure.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Simulation evidence is not classified clearly enough to choose timing closure automatically.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "timing_transition_missing_execution_context",
                "message": "Timing-closure transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into timing closure because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Simulation suggested a timing follow-up, but timing closure cannot run without project and toolchain context.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        timing_goal = self._resolve_cross_domain_timing_goal(record.context, transition_config)
        primary_clock = self._resolve_cross_domain_primary_clock(record.context, transition_config)
        constraint_baseline = self._resolve_cross_domain_constraint_baseline(record.context, transition_config)
        candidate_constraints = self._resolve_cross_domain_candidate_constraints(transition_config)
        missing_fields: list[str] = []
        if not timing_goal:
            missing_fields.append("design_intent.timing_goal")
        if not primary_clock:
            missing_fields.append("design_intent.primary_clock")
        if not constraint_baseline:
            missing_fields.append("design_intent.constraint_baseline")
        if not candidate_constraints:
            missing_fields.append("request_data.cross_domain.simulation_to_timing_closure.candidate_constraints")
        if missing_fields:
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": missing_fields,
                "message": "Timing-closure transition needs timing goal, primary clock, constraint baseline, and at least one candidate constraint.",
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before timing closure because transition context is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Simulation triggered a timing follow-up, but workflow still needs timing targets or baseline context.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        next_action_proposal = self._generate_simulation_to_timing_closure_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "simulation.functional_pass"),
            timing_goal=timing_goal,
            primary_clock=primary_clock,
            constraint_baseline=constraint_baseline,
            candidate_constraints=candidate_constraints,
        )
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")
        transition_data["candidate_constraint_count"] = len(candidate_constraints)
        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected a timing-closure follow-up that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Simulation evidence selected timing closure as the next domain, but the proposed constraint patch exceeds the auto-execute risk threshold.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(next_action_proposal.get("summary") or "Cross-domain timing-closure follow-up."),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk timing-closure follow-up from simulation evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Simulation evidence selected timing closure as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_transition_simulation_to_ila_debug(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "simulation":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        transition_config = self._get_transition_config(
            payload,
            "simulation_to_ila_debug",
            "run_simulation_to_execute_ila_debug",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="simulation",
            target_domain="ila",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for simulation to ILA debug.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for simulation -> ILA.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "simulation",
                    "target_domain": "ila",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_simulation_to_ila_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "simulation",
            "target_domain": "ila",
            "action_target_domain": "ila_debug",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        provenance = payload.get("cross_domain_provenance")
        if isinstance(provenance, dict):
            if isinstance(provenance.get("coverage_proof_refs"), list):
                transition_data["coverage_proof_refs"] = list(provenance.get("coverage_proof_refs") or [])
            if provenance.get("coverage_assessment_ref") is not None:
                transition_data["coverage_assessment_ref"] = provenance.get("coverage_assessment_ref")
            transition_data.update(
                self._topology_metadata_response_fragment(
                    {
                        "gap_codes": self._coerce_string_list(provenance.get("gap_codes")),
                        "gap_families": self._normalize_coverage_gap_families(provenance.get("gap_families")),
                        "interface_path_refs": self._coerce_string_list(provenance.get("interface_path_refs")),
                        "bd_topology_refs": self._coerce_string_list(provenance.get("bd_topology_refs")),
                        "alignment_strategy": provenance.get("alignment_strategy"),
                        "alignment_confidence": self._normalize_coverage_alignment_confidence(
                            provenance.get("alignment_confidence"),
                            provenance.get("target_alignment_confidence"),
                        ),
                        "blocked_gap_codes": self._coerce_string_list(provenance.get("blocked_gap_codes")),
                        "confirmation_gap_codes": self._coerce_string_list(provenance.get("confirmation_gap_codes")),
                        "blocked_gap_families": self._normalize_coverage_gap_families(
                            provenance.get("blocked_gap_families")
                        ),
                        "confirmation_gap_families": self._normalize_coverage_gap_families(
                            provenance.get("confirmation_gap_families")
                        ),
                        "requires_input_gap_families": self._normalize_coverage_gap_families(
                            provenance.get("requires_input_gap_families")
                        ),
                        "target_alignment": provenance.get("target_alignment"),
                        "matched_target_refs": self._coerce_string_list(provenance.get("matched_target_refs")),
                    }
                )
            )
        source_coverage_guard = self._resolve_simulation_source_topology_guard(action_proposal)
        if isinstance(source_coverage_guard.get("metadata"), dict):
            transition_data.update(self._topology_metadata_response_fragment(source_coverage_guard["metadata"]))
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the simulation to ILA-debug transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the simulation to ILA-debug transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Simulation evidence does not justify an automatic ILA follow-up.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(evidence_decision.get("missing_fields") or []),
                "message": str(
                    evidence_decision.get("message")
                    or "Provide hardware target, ILA spec baseline, and runtime-symptom-to-probe mapping before workflow can escalate into hardware debug."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from simulation into ILA debug.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Simulation evidence suggests a hardware follow-up, but workflow still needs ILA mapping or hardware context.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if source_coverage_guard["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(source_coverage_guard["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the simulation to ILA-debug transition because source coverage proof is outside the topology-aware policy boundary.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Simulation evidence suggests hardware corroboration, but the upstream coverage proof remains outside the topology-aware boundary for automatic ILA escalation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if source_coverage_guard["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(source_coverage_guard.get("missing_fields") or []),
                "message": str(
                    source_coverage_guard.get("message")
                    or "Source simulation result still needs a stable topology-aware target mapping before workflow can escalate into ILA debug."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before ILA debug because source coverage proof is still topology-conservative.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Simulation evidence points to hardware corroboration, but topology-aware source coverage proof still needs clarification.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "ila_transition_missing_execution_context",
                "message": "ILA transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into ILA debug because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Simulation suggested a hardware follow-up, but ILA debug cannot run without project and toolchain context.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate_selection = self._select_simulation_to_ila_candidate(
            record.context,
            transition_config,
            trigger_kind=str(trigger_kind or ""),
        )
        if candidate_selection["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(candidate_selection.get("missing_fields") or []),
                "message": str(
                    candidate_selection.get("message")
                    or "Provide a usable hardware target, ILA spec, and runtime-symptom-to-probe mapping."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before ILA debug because the simulation-to-hardware candidate is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Simulation evidence points to hardware corroboration, but workflow still needs a complete ILA follow-up candidate.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(candidate_selection["candidate"])
        transition_data["candidate_id"] = candidate.get("candidate_id")
        transition_data["translation_mode"] = candidate.get("translation_mode")
        transition_data["probe_mapping_count"] = len(candidate.get("probe_mapping") or [])
        transition_data["reuse_existing_capture_config"] = bool(candidate.get("reuse_existing_capture_config"))
        transition_data["reuse_existing_ila_setup"] = bool(candidate.get("reuse_existing_ila_setup"))

        next_action_proposal = self._generate_simulation_to_ila_debug_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "simulation.functional_fail_reproducible"),
            candidate=candidate,
        )
        next_payload = next_action_proposal.get("payload")
        next_provenance = next_payload.get("cross_domain_provenance") if isinstance(next_payload, dict) else None
        if isinstance(next_provenance, dict):
            if isinstance(transition_data.get("coverage_proof_refs"), list):
                next_provenance["coverage_proof_refs"] = list(transition_data.get("coverage_proof_refs") or [])
            if transition_data.get("coverage_assessment_ref") is not None:
                next_provenance["coverage_assessment_ref"] = transition_data.get("coverage_assessment_ref")
            for key in (
                "gap_codes",
                "gap_families",
                "blocked_gap_codes",
                "confirmation_gap_codes",
                "blocked_gap_families",
                "confirmation_gap_families",
                "requires_input_gap_families",
                "matched_target_refs",
                "interface_path_refs",
                "bd_topology_refs",
            ):
                if isinstance(transition_data.get(key), list):
                    next_provenance[key] = list(transition_data.get(key) or [])
            for key in ("alignment_strategy", "alignment_confidence", "target_alignment"):
                if transition_data.get(key) is not None:
                    next_provenance[key] = deepcopy(transition_data.get(key))
        if source_coverage_guard["status"] == "requires_confirmation":
            next_action_proposal["requires_confirmation"] = True
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected an ILA-debug follow-up from simulation evidence that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Simulation evidence selected ILA debug as the next domain, but the proposed hardware action exceeds the auto-execute safety boundary.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(
                        next_action_proposal.get("summary")
                        or "Cross-domain ILA-debug follow-up from simulation runtime evidence."
                    ),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk ILA-debug follow-up from simulation evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Simulation evidence selected ILA debug as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_transition_ila_to_simulation(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "ila_debug":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        transition_config = self._get_transition_config(
            payload,
            "ila_to_simulation",
            "execute_ila_debug_to_run_simulation",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="ila",
            target_domain="simulation",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for ILA debug to simulation.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for ILA -> simulation.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "ila",
                    "target_domain": "simulation",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_ila_to_simulation_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "ila",
            "target_domain": "simulation",
            "action_target_domain": "simulation",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the ILA debug to simulation transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            if blocked_reason.get("reason") in {"ila_not_simulation_replayable"} and self._transition_config_enabled(
                payload,
                "ila_to_timing_closure",
                "execute_ila_debug_to_timing_closure",
            ):
                return None
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the ILA debug to simulation transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA evidence does not justify an automatic simulation follow-up.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(evidence_decision.get("missing_fields") or []),
                "message": str(
                    evidence_decision.get("message")
                    or "Provide simulation entry, capture-to-simulation mapping, and expected behavior guidance before workflow can replay the hardware symptom."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from ILA debug into simulation.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="ILA evidence suggests a simulation follow-up, but workflow still needs simulation mapping or replay context.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "simulation_transition_missing_execution_context",
                "message": "Simulation transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into simulation because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA suggested a simulation follow-up, but simulation cannot run without project and toolchain context.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate_selection = self._select_ila_to_simulation_candidate(
            transition_config,
            trigger_kind=str(trigger_kind or ""),
        )
        if candidate_selection["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(candidate_selection.get("missing_fields") or []),
                "message": str(
                    candidate_selection.get("message")
                    or "Provide a usable simulation candidate, capture mapping, and expected behavior summary."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before simulation because replay candidate selection is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="ILA evidence is replayable, but workflow still needs a complete simulation replay candidate.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(candidate_selection["candidate"])
        transition_data["candidate_id"] = candidate.get("candidate_id")
        transition_data["translation_mode"] = candidate.get("translation_mode")
        transition_data["capture_signal_map_count"] = len(candidate.get("capture_signal_map") or [])

        next_action_proposal = self._generate_ila_to_simulation_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "ila.reproducible_behavior_trace"),
            candidate=candidate,
        )
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected a simulation follow-up from ILA evidence that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="ILA evidence selected simulation as the next domain, but replaying the trace would modify or replace user-managed test assets.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(
                        next_action_proposal.get("summary")
                        or "Cross-domain simulation follow-up from ILA runtime evidence."
                    ),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk simulation follow-up from ILA evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="ILA evidence selected simulation as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_transition_ila_to_timing_closure(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "ila_debug":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        transition_config = self._get_transition_config(
            payload,
            "ila_to_timing_closure",
            "execute_ila_debug_to_timing_closure",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="ila",
            target_domain="timing",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for ILA debug to timing closure.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for ILA -> timing.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "ila",
                    "target_domain": "timing",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_ila_transition_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "ila",
            "target_domain": "timing",
            "action_target_domain": "timing_closure",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        if isinstance(evidence_decision.get("clock_domain"), str):
            transition_data["clock_domain"] = evidence_decision["clock_domain"]
        if isinstance(evidence_decision.get("path_group"), str):
            transition_data["path_group"] = evidence_decision["path_group"]
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the ILA debug to timing-closure transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the ILA debug to timing-closure transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA evidence does not justify a timing-closure follow-up, so the workflow will not auto-jump into timing closure.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(evidence_decision.get("missing_fields") or []),
                "message": str(
                    evidence_decision.get("message")
                    or "Provide clock-domain or path-group mapping so workflow can decide whether timing closure is the right follow-up."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from ILA debug into timing closure.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="ILA evidence is not yet mapped clearly enough to enter timing closure automatically.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "timing_transition_missing_execution_context",
                "message": "Timing-closure transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into timing closure because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA suggested a timing follow-up, but timing closure cannot run without project and toolchain context.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        timing_goal = self._resolve_cross_domain_timing_goal(record.context, transition_config)
        primary_clock = self._resolve_cross_domain_primary_clock(record.context, transition_config)
        constraint_baseline = self._resolve_cross_domain_constraint_baseline(record.context, transition_config)
        candidate_constraints = self._resolve_cross_domain_candidate_constraints(transition_config)
        missing_fields: list[str] = []
        if not timing_goal:
            missing_fields.append("design_intent.timing_goal")
        if not primary_clock:
            missing_fields.append("design_intent.primary_clock")
        if not constraint_baseline:
            missing_fields.append("design_intent.constraint_baseline")
        if not candidate_constraints:
            missing_fields.append("request_data.cross_domain.ila_to_timing_closure.candidate_constraints")
        if missing_fields:
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": missing_fields,
                "message": "Timing-closure transition needs timing goal, primary clock, constraint baseline, and at least one candidate constraint.",
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before timing closure because transition context is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="ILA triggered a timing follow-up, but workflow still needs timing targets or baseline context.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        next_action_proposal = self._generate_ila_to_timing_closure_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "ila.timing_like_runtime_issue"),
            timing_goal=timing_goal,
            primary_clock=primary_clock,
            constraint_baseline=constraint_baseline,
            candidate_constraints=candidate_constraints,
            clock_domain=str(evidence_decision.get("clock_domain") or "") or None,
            path_group=str(evidence_decision.get("path_group") or "") or None,
        )
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")
        transition_data["candidate_constraint_count"] = len(candidate_constraints)
        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected a timing-closure follow-up from ILA evidence that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="ILA evidence selected timing closure as the next domain, but the proposed constraint patch exceeds the auto-execute risk threshold.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(
                        next_action_proposal.get("summary")
                        or "Cross-domain timing-closure follow-up from ILA runtime evidence."
                    ),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk timing-closure follow-up from ILA runtime evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="ILA runtime evidence selected timing closure as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_transition_timing_to_design_block_design(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "timing_closure":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        transition_config = self._get_transition_config(
            payload,
            "timing_to_design_block_design",
            "execute_timing_closure_to_design_block_design",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="timing",
            target_domain="design_block_design",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for timing closure to design block design.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for timing -> design_block_design.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "timing",
                    "target_domain": "design_block_design",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_timing_to_design_block_design_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "timing",
            "target_domain": "design_block_design",
            "action_target_domain": "block_design",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        hotspot_bd_region = evidence_decision.get("hotspot_bd_region")
        if isinstance(hotspot_bd_region, str) and hotspot_bd_region:
            transition_data["hotspot_bd_region"] = hotspot_bd_region
        hotspot_scope = evidence_decision.get("hotspot_scope")
        if isinstance(hotspot_scope, str) and hotspot_scope:
            transition_data["hotspot_scope"] = hotspot_scope
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the timing-closure to design-block-design transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            if blocked_reason.get("reason") in {
                "timing_not_localized_to_block_design",
                "timing_hotspot_not_block_design_scoped",
            } and self._transition_config_enabled(
                payload,
                "timing_to_design_ip",
                "execute_timing_closure_to_design_ip",
            ):
                return None
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the timing-closure to design-block-design transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing evidence does not justify an automatic design-block-design follow-up.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(evidence_decision.get("missing_fields") or []),
                "message": str(
                    evidence_decision.get("message")
                    or "Provide a unique managed block-design region and any missing system-level tradeoff input."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from timing closure into design block design.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary=(
                    "Timing evidence localized a potential design-block-design follow-up, "
                    "but workflow still needs region or tradeoff clarification."
                ),
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "design_block_design_transition_missing_execution_context",
                "message": "Design-block-design transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into design block design because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing suggested a block-design follow-up, but block-design execution context is incomplete.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        hotspot_bd_region = str(evidence_decision.get("hotspot_bd_region") or "").strip() or None
        candidate_selection = self._select_timing_to_design_block_design_candidate(
            transition_config,
            hotspot_bd_region=hotspot_bd_region,
            trigger_kind=str(trigger_kind or "timing.localized_hotspot"),
            task_result=task_result,
        )
        if isinstance(candidate_selection.get("candidate_generation"), dict):
            transition_data["candidate_generation"] = dict(candidate_selection.get("candidate_generation") or {})
        if candidate_selection["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(candidate_selection.get("missing_fields") or []),
                "message": str(
                    candidate_selection.get("message")
                    or "Provide a unique AI-managed design-block-design candidate for the localized timing hotspot."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before design block design because candidate targeting is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary=(
                    "Timing evidence localized a block-design hotspot, but workflow still needs "
                    "a unique managed block-design candidate."
                ),
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(candidate_selection["candidate"])
        candidate["candidate_source"] = candidate_selection.get("source")
        managed_scope_proof = self._managed_design_block_scope_proof(record.context, candidate, hotspot_bd_region)
        transition_data["managed_scope_proof"] = managed_scope_proof
        transition_data["candidate_id"] = candidate.get("candidate_id")
        transition_data["candidate_source"] = candidate_selection.get("source")
        transition_data["candidate_target_bd_region"] = candidate.get("target_bd_region")
        transition_data["change_scope"] = candidate.get("change_scope")
        transition_data["candidate_generation"] = dict(candidate_selection.get("candidate_generation") or {})
        if isinstance(candidate.get("summary"), str) and candidate.get("summary"):
            transition_data["candidate_summary"] = candidate.get("summary")

        next_action_proposal = self._generate_timing_to_design_block_design_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "timing.localized_hotspot"),
            hotspot_bd_region=hotspot_bd_region,
            candidate=candidate,
            managed_scope_proof=managed_scope_proof,
        )
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected a design-block-design follow-up from timing evidence that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary=(
                    "Timing evidence selected design block design as the next domain, "
                    "but the proposed structural change exceeds the auto-execute boundary."
                ),
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(
                        next_action_proposal.get("summary")
                        or "Cross-domain design-block-design follow-up from timing evidence."
                    ),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk design-block-design follow-up from timing evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Timing evidence selected design block design as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_transition_timing_to_design_ip(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "timing_closure":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        transition_config = self._get_transition_config(
            payload,
            "timing_to_design_ip",
            "execute_timing_closure_to_design_ip",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="timing",
            target_domain="design_ip",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Cross-domain auto-loop could not find a policy edge for timing closure to design IP.",
                blocked_reason={
                    "reason": "domain_transition_policy_missing",
                    "message": "No DomainTransitionPolicyGraph edge is available for timing -> design_ip.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "timing",
                    "target_domain": "design_ip",
                },
                result_data=result_data,
            )

        evidence_decision = self._classify_timing_to_design_ip_evidence(
            iteration=iteration,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "timing",
            "target_domain": "design_ip",
            "action_target_domain": "ip",
            "evaluation": evidence_decision["status"],
            "policy_ref": transition_ref,
        }
        trigger_evidence = dict(evidence_decision["evidence"]) if isinstance(evidence_decision.get("evidence"), dict) else None
        if isinstance(trigger_evidence, dict):
            transition_data["trigger_evidence_id"] = trigger_evidence.get("evidence_id")
            transition_data["trigger_evidence_status"] = trigger_evidence.get("status")
        trigger_kind = evidence_decision.get("trigger_kind")
        if isinstance(trigger_kind, str) and trigger_kind:
            transition_data["trigger_kind"] = trigger_kind
        hotspot_ip = evidence_decision.get("hotspot_ip")
        if isinstance(hotspot_ip, str) and hotspot_ip:
            transition_data["hotspot_ip"] = hotspot_ip
        matched_categories = evidence_decision.get("matched_categories")
        if isinstance(matched_categories, list):
            transition_data["matched_categories"] = list(matched_categories)
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the timing-closure to design-IP transition policy.",
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )

        if evidence_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(evidence_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected the timing-closure to design-IP transition.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing evidence does not justify an automatic design-IP follow-up.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if evidence_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(evidence_decision.get("missing_fields") or []),
                "message": str(
                    evidence_decision.get("message")
                    or "Provide a unique managed IP target and any missing performance/functional tradeoff input."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more input before it can transition from timing closure into design IP.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Timing evidence localized a potential design-IP follow-up, but workflow still needs target or tradeoff clarification.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if not record.context.project_path or not record.context.toolchain_id:
            blocked_reason = {
                "reason": "design_ip_transition_missing_execution_context",
                "message": "Design-IP transition requires runnable project and toolchain context.",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow cannot transition into design IP because execution context is incomplete.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Timing suggested an IP-level follow-up, but design-IP execution context is incomplete.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        hotspot_ip = str(evidence_decision.get("hotspot_ip") or "").strip() or None
        candidate_selection = self._select_timing_to_design_ip_candidate(
            transition_config,
            hotspot_ip=hotspot_ip,
            trigger_kind=str(trigger_kind or "timing.localized_hotspot"),
            task_result=task_result,
        )
        if isinstance(candidate_selection.get("candidate_generation"), dict):
            transition_data["candidate_generation"] = dict(candidate_selection.get("candidate_generation") or {})
        if candidate_selection["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(candidate_selection.get("missing_fields") or []),
                "message": str(
                    candidate_selection.get("message")
                    or "Provide a unique AI-managed design-IP candidate for the localized timing hotspot."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow paused before design IP because candidate targeting is incomplete.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Timing evidence localized an IP hotspot, but workflow still needs a unique managed design-IP candidate.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(candidate_selection["candidate"])
        candidate["candidate_source"] = candidate_selection.get("source")
        managed_scope_proof = self._managed_design_ip_scope_proof(record.context, candidate, hotspot_ip)
        transition_data["managed_scope_proof"] = managed_scope_proof
        transition_data["candidate_id"] = candidate.get("candidate_id")
        transition_data["candidate_source"] = candidate_selection.get("source")
        transition_data["candidate_target_ip"] = candidate.get("target_ip")
        transition_data["change_scope"] = candidate.get("change_scope")
        transition_data["candidate_generation"] = dict(candidate_selection.get("candidate_generation") or {})
        if isinstance(candidate.get("summary"), str) and candidate.get("summary"):
            transition_data["candidate_summary"] = candidate.get("summary")

        next_action_proposal = self._generate_timing_to_design_ip_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_evidence=trigger_evidence,
            trigger_kind=str(trigger_kind or "timing.localized_hotspot"),
            hotspot_ip=hotspot_ip,
            candidate=candidate,
            managed_scope_proof=managed_scope_proof,
        )
        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if bool(next_action_proposal.get("requires_confirmation", False)):
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            transition_data["disposition"] = "requires_confirmation"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected a design-IP follow-up from timing evidence that requires confirmation.",
                action_proposal=next_action_proposal,
                data={"domain_transition": transition_data},
                evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Timing evidence selected design IP as the next domain, but the proposed IP change exceeds the auto-execute boundary.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(
                        next_action_proposal.get("summary")
                        or "Cross-domain design-IP follow-up from timing evidence."
                    ),
                    index=iteration.index + 1,
                ),
                result_data={**result_data, "domain_transition": transition_data},
            )

        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected a low-risk design-IP follow-up from timing evidence.",
            action_proposal=next_action_proposal,
            data={"domain_transition": transition_data},
            evidence_refs=[trigger_evidence.get("evidence_id")] if isinstance(trigger_evidence, dict) else None,
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Timing evidence selected design IP as the next low-risk workflow step.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_reenter_design_ip_to_timing_closure(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "ip":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None

        transition_config = self._get_transition_config(
            payload,
            "design_ip_to_timing_closure",
            "post_design_timing_revalidation",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="design_ip",
            target_domain="timing",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Workflow could not find a policy edge for design-IP timing revalidation.",
                blocked_reason={
                    "reason": "missing_domain_transition_policy",
                    "message": "No DomainTransitionPolicyGraph edge is available for design_ip -> timing.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "design_ip",
                    "target_domain": "timing",
                },
                result_data=result_data,
            )

        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "design_ip",
            "target_domain": "timing",
            "action_target_domain": "timing_closure",
            "evaluation": "pending",
            "policy_ref": transition_ref,
            "trigger_kind": "design_delta",
            "follow_up_class": str(
                transition_policy.get("follow_up_class") or "post_design_timing_revalidation"
            ),
            "revalidate_only": True,
        }
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the design-IP post-design timing revalidation policy.",
            data={"domain_transition": transition_data},
        )

        delta_decision = self._classify_design_ip_to_timing_revalidation_delta(
            record=record,
            iteration=iteration,
            action_proposal=action_proposal,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_data["evaluation"] = delta_decision["status"]
        if isinstance(delta_decision.get("target_ip"), str) and delta_decision.get("target_ip"):
            transition_data["target_ip"] = delta_decision.get("target_ip")
        if isinstance(delta_decision.get("trigger_delta_ids"), list):
            transition_data["trigger_delta_ids"] = list(delta_decision.get("trigger_delta_ids") or [])
        if isinstance(delta_decision.get("trigger_delta_id"), str) and delta_decision.get("trigger_delta_id"):
            transition_data["trigger_delta_id"] = delta_decision.get("trigger_delta_id")
        if isinstance(delta_decision.get("delta_change_types"), list):
            transition_data["delta_change_types"] = list(delta_decision.get("delta_change_types") or [])

        if delta_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(delta_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected post-design timing revalidation after design-IP execution.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The completed design-IP change is not suitable for automatic timing revalidation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        missing_fields = self._missing_post_design_timing_context_fields(record.context)
        if missing_fields:
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": missing_fields,
                "message": "Provide timing goal, primary clock, and constraint baseline before post-design timing revalidation can run.",
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more timing context before it can revalidate the design-IP change.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Post-design timing revalidation is waiting for timing context input.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        timing_goal = str(record.context.design_intent.get("timing_goal") or "").strip()
        primary_clock = str(record.context.design_intent.get("primary_clock") or "").strip()
        constraint_baseline = str(record.context.design_intent.get("constraint_baseline") or "").strip()
        trigger_delta = dict(delta_decision["trigger_delta"])
        trigger_delta_ids = [
            str(item).strip()
            for item in delta_decision.get("trigger_delta_ids", [])
            if isinstance(item, str) and str(item).strip()
        ]
        target_ip = str(delta_decision.get("target_ip") or "").strip() or None
        managed_scope_proof = self._managed_post_design_ip_scope_proof(
            record.context,
            action_proposal=action_proposal,
            target_ip=target_ip,
        )
        transition_data["managed_scope_proof"] = managed_scope_proof

        next_action_proposal = self._generate_design_ip_to_timing_revalidation_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_delta=trigger_delta,
            trigger_delta_ids=trigger_delta_ids,
            target_ip=target_ip,
            managed_scope_proof=managed_scope_proof,
            timing_goal=timing_goal,
            primary_clock=primary_clock,
            constraint_baseline=constraint_baseline,
        )
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if not managed_scope_proof:
            confirmation_request = self._make_confirmation_request(
                workflow_id=record.workflow_id,
                proposal=next_action_proposal,
                action_summary=(
                    "Post-design timing revalidation needs confirmation because the completed design-IP "
                    "change is not proven to remain inside AI-managed scope."
                ),
                index=iteration.index + 1,
            )
            transition_data["disposition"] = "requires_confirmation"
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected post-design timing revalidation but requires confirmation before dispatch.",
                data={
                    "domain_transition": transition_data,
                    "action_proposal": next_action_proposal,
                    "confirmation_request": confirmation_request,
                },
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Design-IP execution completed, but post-design timing revalidation still needs confirmation.",
                next_action_proposal=next_action_proposal,
                confirmation_request=confirmation_request,
                result_data={**result_data, "domain_transition": transition_data},
            )

        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected post-design timing revalidation after design-IP execution.",
            data={"domain_transition": transition_data, "action_proposal": next_action_proposal},
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Workflow is auto-dispatching post-design timing revalidation after design-IP execution.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_reenter_design_block_design_to_timing_closure(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "block_design":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None

        transition_config = self._get_transition_config(
            payload,
            "design_block_design_to_timing_closure",
            "post_design_timing_revalidation",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="design_block_design",
            target_domain="timing",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Workflow could not find a policy edge for design-block-design timing revalidation.",
                blocked_reason={
                    "reason": "missing_domain_transition_policy",
                    "message": "No DomainTransitionPolicyGraph edge is available for design_block_design -> timing.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "design_block_design",
                    "target_domain": "timing",
                },
                result_data=result_data,
            )

        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "design_block_design",
            "target_domain": "timing",
            "action_target_domain": "timing_closure",
            "evaluation": "pending",
            "policy_ref": transition_ref,
            "trigger_kind": "design_delta",
            "follow_up_class": str(
                transition_policy.get("follow_up_class") or "post_design_timing_revalidation"
            ),
            "revalidate_only": True,
        }
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the design-block-design post-design timing revalidation policy.",
            data={"domain_transition": transition_data},
        )

        delta_decision = self._classify_design_block_design_to_timing_revalidation_delta(
            action_proposal=action_proposal,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_data["evaluation"] = delta_decision["status"]
        if isinstance(delta_decision.get("target_bd_name"), str) and delta_decision.get("target_bd_name"):
            transition_data["target_bd_name"] = delta_decision.get("target_bd_name")
        if isinstance(delta_decision.get("target_bd_region"), str) and delta_decision.get("target_bd_region"):
            transition_data["target_bd_region"] = delta_decision.get("target_bd_region")
        if isinstance(delta_decision.get("trigger_delta_ids"), list):
            transition_data["trigger_delta_ids"] = list(delta_decision.get("trigger_delta_ids") or [])
        if isinstance(delta_decision.get("trigger_delta_id"), str) and delta_decision.get("trigger_delta_id"):
            transition_data["trigger_delta_id"] = delta_decision.get("trigger_delta_id")
        if isinstance(delta_decision.get("delta_change_types"), list):
            transition_data["delta_change_types"] = list(delta_decision.get("delta_change_types") or [])

        if delta_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(delta_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected post-design timing revalidation after design-block-design execution.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The completed design-block-design change is not suitable for automatic timing revalidation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        missing_fields = self._missing_post_design_timing_context_fields(record.context)
        if missing_fields:
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": missing_fields,
                "message": "Provide timing goal, primary clock, and constraint baseline before post-design timing revalidation can run.",
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more timing context before it can revalidate the design-block-design change.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Post-design timing revalidation is waiting for timing context input.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        timing_goal = str(record.context.design_intent.get("timing_goal") or "").strip()
        primary_clock = str(record.context.design_intent.get("primary_clock") or "").strip()
        constraint_baseline = str(record.context.design_intent.get("constraint_baseline") or "").strip()
        trigger_delta = dict(delta_decision["trigger_delta"])
        trigger_delta_ids = [
            str(item).strip()
            for item in delta_decision.get("trigger_delta_ids", [])
            if isinstance(item, str) and str(item).strip()
        ]
        target_bd_name = str(delta_decision.get("target_bd_name") or "").strip() or None
        target_bd_region = str(delta_decision.get("target_bd_region") or "").strip() or None
        managed_scope_proof = self._managed_post_design_block_design_scope_proof(
            record.context,
            action_proposal=action_proposal,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
        )
        transition_data["managed_scope_proof"] = managed_scope_proof

        next_action_proposal = self._generate_design_block_design_to_timing_revalidation_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_delta=trigger_delta,
            trigger_delta_ids=trigger_delta_ids,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
            managed_scope_proof=managed_scope_proof,
            timing_goal=timing_goal,
            primary_clock=primary_clock,
            constraint_baseline=constraint_baseline,
        )
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        requires_confirmation = self._design_block_design_revalidation_requires_confirmation(
            action_proposal=action_proposal,
            managed_scope_proof=managed_scope_proof,
        )
        if requires_confirmation:
            confirmation_request = self._make_confirmation_request(
                workflow_id=record.workflow_id,
                proposal=next_action_proposal,
                action_summary=(
                    "Post-design timing revalidation needs confirmation because the completed block-design "
                    "change may extend beyond the low-risk AI-managed revalidation boundary."
                ),
                index=iteration.index + 1,
            )
            transition_data["disposition"] = "requires_confirmation"
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected post-design timing revalidation for the block-design change but requires confirmation before dispatch.",
                data={
                    "domain_transition": transition_data,
                    "action_proposal": next_action_proposal,
                    "confirmation_request": confirmation_request,
                },
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Design-block-design execution completed, but post-design timing revalidation still needs confirmation.",
                next_action_proposal=next_action_proposal,
                confirmation_request=confirmation_request,
                result_data={**result_data, "domain_transition": transition_data},
            )

        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected post-design timing revalidation after design-block-design execution.",
            data={"domain_transition": transition_data, "action_proposal": next_action_proposal},
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Workflow is auto-dispatching post-design timing revalidation after design-block-design execution.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_reenter_design_ip_to_simulation(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "ip":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None

        transition_config = self._get_transition_config(
            payload,
            "design_ip_to_run_simulation",
            "post_design_functional_revalidation",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="design_ip",
            target_domain="simulation",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Workflow could not find a policy edge for design-IP simulation revalidation.",
                blocked_reason={
                    "reason": "missing_domain_transition_policy",
                    "message": "No DomainTransitionPolicyGraph edge is available for design_ip -> simulation.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "design_ip",
                    "target_domain": "simulation",
                },
                result_data=result_data,
            )

        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "design_ip",
            "target_domain": "simulation",
            "action_target_domain": "simulation",
            "evaluation": "pending",
            "policy_ref": transition_ref,
            "trigger_kind": "design_delta",
            "follow_up_class": str(
                transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
            ),
        }
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the design-IP post-design functional revalidation policy.",
            data={"domain_transition": transition_data},
        )

        delta_decision = self._classify_design_ip_to_simulation_revalidation_delta(
            action_proposal=action_proposal,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_data["evaluation"] = delta_decision["status"]
        if isinstance(delta_decision.get("target_ip"), str) and delta_decision.get("target_ip"):
            transition_data["target_ip"] = delta_decision.get("target_ip")
        if isinstance(delta_decision.get("trigger_delta_ids"), list):
            transition_data["trigger_delta_ids"] = list(delta_decision.get("trigger_delta_ids") or [])
        if isinstance(delta_decision.get("trigger_delta_id"), str) and delta_decision.get("trigger_delta_id"):
            transition_data["trigger_delta_id"] = delta_decision.get("trigger_delta_id")
        if isinstance(delta_decision.get("delta_change_types"), list):
            transition_data["delta_change_types"] = list(delta_decision.get("delta_change_types") or [])
        if isinstance(delta_decision.get("functional_relevance_signals"), list):
            transition_data["functional_relevance_signals"] = list(
                delta_decision.get("functional_relevance_signals") or []
            )

        if delta_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(delta_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected post-design functional revalidation after design-IP execution.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The completed design-IP change is not suitable for automatic functional revalidation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        context_decision = self._resolve_post_design_simulation_revalidation_context(
            record.context,
            transition_config=transition_config,
            transition_policy=transition_policy,
            target_ip=str(delta_decision.get("target_ip") or "").strip() or None,
        )
        if isinstance(context_decision.get("coverage_requirements"), dict):
            transition_data["coverage_requirements"] = deepcopy(context_decision["coverage_requirements"])
        for key in (
            "coverage_scope",
            "coverage_assessment_ref",
            "used_testbench_ref",
            "expected_behavior_ref",
            "stimulus_mapping_ref",
            "oracle_contract_validation_ref",
            "stimulus_contract_validation_ref",
            "oracle_referent_ref",
            "stimulus_referent_ref",
            "simulation_context_inventory_ref",
            "coverage_inventory_ref",
            "last_post_design_simulation_ref",
            "post_design_functional_policy_ref",
            "coverage_source_priority",
            "selected_coverage_proof_ref",
            "proof_candidate_count",
            "selection_requires_confirmation",
            "selected_testbench_source",
            "selected_expected_behavior_source",
            "selected_stimulus_mapping_source",
            "proof_strength",
            "proof_source",
            "alignment_strategy",
            "alignment_confidence",
            "target_alignment",
            "contract_requires_confirmation",
            "contract_requires_user_input",
            "semantic_requires_confirmation",
            "semantic_requires_user_input",
            "referent_requires_confirmation",
            "referent_requires_user_input",
            "oracle_semantic_class",
            "oracle_observation_scope",
            "oracle_strictness",
            "stimulus_semantic_class",
            "stimulus_drive_scope",
            "stimulus_determinism",
        ):
            value = context_decision.get(key)
            if value is not None:
                transition_data[key] = deepcopy(value)
        for key in (
            "coverage_proof_refs",
            "gap_codes",
            "gap_families",
            "blocked_gap_codes",
            "confirmation_gap_codes",
            "blocked_gap_families",
            "confirmation_gap_families",
            "requires_input_gap_families",
            "matched_target_refs",
            "interface_path_refs",
            "bd_topology_refs",
            "selection_trace",
            "contract_validation_refs",
            "contract_validation_basis_refs",
            "contract_validation_gap_codes",
            "contract_gap_families",
            "semantic_validation_basis_refs",
            "semantic_gap_codes",
            "semantic_gap_families",
            "referent_refs",
            "referent_basis_refs",
            "referent_gap_codes",
            "referent_gap_families",
            "blocked_contract_gap_codes",
            "confirmation_contract_gap_codes",
            "requires_input_contract_gap_codes",
            "blocked_contract_kinds",
            "confirmation_contract_kinds",
            "requires_input_contract_kinds",
            "contract_selection_trace",
            "blocked_semantic_gap_codes",
            "confirmation_semantic_gap_codes",
            "requires_input_semantic_gap_codes",
            "blocked_semantic_kinds",
            "confirmation_semantic_kinds",
            "requires_input_semantic_kinds",
            "semantic_selection_trace",
            "blocked_referent_gap_codes",
            "confirmation_referent_gap_codes",
            "requires_input_referent_gap_codes",
            "blocked_referent_kinds",
            "confirmation_referent_kinds",
            "requires_input_referent_kinds",
            "referent_selection_trace",
        ):
            if isinstance(context_decision.get(key), list):
                transition_data[key] = list(context_decision.get(key) or [])
        for key in (
            "contract_validation_summary",
            "contract_validation_statuses",
            "contract_binding_modes",
            "contract_scopes",
            "contract_sources",
            "semantic_validation_statuses",
            "semantic_classes",
            "semantic_scopes",
            "authored_content_referent_summary",
            "referent_origins",
            "referent_scopes",
            "referent_surface_refs",
            "referent_reuse_modes",
            "referent_stabilities",
        ):
            if isinstance(context_decision.get(key), dict):
                transition_data[key] = deepcopy(context_decision.get(key) or {})
        if context_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(context_decision.get("missing_fields") or []),
                "message": str(
                    context_decision.get("message")
                    or "Provide simulation entry, coverage proof, expected behavior, and stimulus/oracle mapping before post-design functional revalidation can run."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more simulation context before it can revalidate the design-IP change.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Post-design functional revalidation is waiting for simulation context input.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )
        if context_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(context_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected post-design functional revalidation because the selected coverage proof is outside the allowed boundary.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The selected coverage proof does not support automatic post-design functional revalidation for this IP change.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(context_decision["candidate"])

        target_ip = str(delta_decision.get("target_ip") or "").strip() or None
        managed_scope_proof = self._managed_post_design_ip_scope_proof(
            record.context,
            action_proposal=action_proposal,
            target_ip=target_ip,
        )
        transition_data["managed_scope_proof"] = managed_scope_proof

        next_action_proposal = self._generate_design_ip_to_simulation_revalidation_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_delta=dict(delta_decision["trigger_delta"]),
            trigger_delta_ids=[
                str(item).strip()
                for item in delta_decision.get("trigger_delta_ids", [])
                if isinstance(item, str) and str(item).strip()
            ],
            target_ip=target_ip,
            managed_scope_proof=managed_scope_proof,
            candidate=candidate,
            coverage_requirements=dict(context_decision.get("coverage_requirements") or {}),
        )
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if self._design_ip_simulation_revalidation_requires_confirmation(
            managed_scope_proof=managed_scope_proof,
            candidate=candidate,
            coverage_requirements=dict(context_decision.get("coverage_requirements") or {}),
        ):
            confirmation_request = self._make_confirmation_request(
                workflow_id=record.workflow_id,
                proposal=next_action_proposal,
                action_summary=(
                    "Post-design functional revalidation needs confirmation because the simulation follow-up "
                    "would step outside the low-risk coverage and asset-reuse boundary."
                ),
                index=iteration.index + 1,
            )
            transition_data["disposition"] = "requires_confirmation"
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected post-design functional revalidation but requires confirmation before dispatch.",
                data={
                    "domain_transition": transition_data,
                    "action_proposal": next_action_proposal,
                    "confirmation_request": confirmation_request,
                },
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Design-IP execution completed, but post-design functional revalidation still needs confirmation.",
                next_action_proposal=next_action_proposal,
                confirmation_request=confirmation_request,
                result_data={**result_data, "domain_transition": transition_data},
            )

        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected post-design functional revalidation after design-IP execution.",
            data={"domain_transition": transition_data, "action_proposal": next_action_proposal},
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Workflow is auto-dispatching post-design functional revalidation after design-IP execution.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _maybe_auto_reenter_design_block_design_to_simulation(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "block_design":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None

        transition_config = self._get_transition_config(
            payload,
            "design_block_design_to_run_simulation",
            "post_design_functional_revalidation",
        )
        if not isinstance(transition_config, dict) or not bool(transition_config.get("enabled", False)):
            return None

        policy_graph = self._default_domain_transition_policy_graph()
        transition_policy = self._get_domain_transition_policy(
            policy_graph,
            source_domain="design_block_design",
            target_domain="simulation",
        )
        if transition_policy is None:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="Workflow could not find a policy edge for design-block-design simulation revalidation.",
                blocked_reason={
                    "reason": "missing_domain_transition_policy",
                    "message": "No DomainTransitionPolicyGraph edge is available for design_block_design -> simulation.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "source_domain": "design_block_design",
                    "target_domain": "simulation",
                },
                result_data=result_data,
            )

        transition_ref = self._domain_transition_ref(policy_graph, transition_policy)
        transition_data: StructuredObject = {
            "policy_id": policy_graph["policy_id"],
            "policy_version": policy_graph["version"],
            "transition_id": transition_policy["transition_id"],
            "source_domain": "design_block_design",
            "target_domain": "simulation",
            "action_target_domain": "simulation",
            "evaluation": "pending",
            "policy_ref": transition_ref,
            "trigger_kind": "design_delta",
            "follow_up_class": str(
                transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
            ),
        }
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_EVALUATED,
            iteration=iteration,
            summary="Workflow evaluated the design-block-design post-design functional revalidation policy.",
            data={"domain_transition": transition_data},
        )

        delta_decision = self._classify_design_block_design_to_simulation_revalidation_delta(
            action_proposal=action_proposal,
            task_result=task_result,
            transition_policy=transition_policy,
        )
        transition_data["evaluation"] = delta_decision["status"]
        if isinstance(delta_decision.get("target_bd_name"), str) and delta_decision.get("target_bd_name"):
            transition_data["target_bd_name"] = delta_decision.get("target_bd_name")
        if isinstance(delta_decision.get("target_bd_region"), str) and delta_decision.get("target_bd_region"):
            transition_data["target_bd_region"] = delta_decision.get("target_bd_region")
        if isinstance(delta_decision.get("trigger_delta_ids"), list):
            transition_data["trigger_delta_ids"] = list(delta_decision.get("trigger_delta_ids") or [])
        if isinstance(delta_decision.get("trigger_delta_id"), str) and delta_decision.get("trigger_delta_id"):
            transition_data["trigger_delta_id"] = delta_decision.get("trigger_delta_id")
        if isinstance(delta_decision.get("delta_change_types"), list):
            transition_data["delta_change_types"] = list(delta_decision.get("delta_change_types") or [])
        if isinstance(delta_decision.get("functional_relevance_signals"), list):
            transition_data["functional_relevance_signals"] = list(
                delta_decision.get("functional_relevance_signals") or []
            )

        if delta_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(delta_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected post-design functional revalidation after design-block-design execution.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The completed design-block-design change is not suitable for automatic functional revalidation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        target_bd_name = str(delta_decision.get("target_bd_name") or "").strip() or None
        target_bd_region = str(delta_decision.get("target_bd_region") or "").strip() or None
        context_decision = self._resolve_post_design_block_design_simulation_revalidation_context(
            record.context,
            transition_config=transition_config,
            transition_policy=transition_policy,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
            task_result=task_result,
        )
        if isinstance(context_decision.get("coverage_requirements"), dict):
            transition_data["coverage_requirements"] = deepcopy(context_decision["coverage_requirements"])
        for key in (
            "coverage_scope",
            "coverage_assessment_ref",
            "used_testbench_ref",
            "expected_behavior_ref",
            "stimulus_mapping_ref",
            "oracle_contract_validation_ref",
            "stimulus_contract_validation_ref",
            "oracle_referent_ref",
            "stimulus_referent_ref",
            "simulation_context_inventory_ref",
            "coverage_inventory_ref",
            "last_post_design_simulation_ref",
            "post_design_functional_policy_ref",
            "coverage_source_priority",
            "proof_strength",
            "proof_source",
            "alignment_strategy",
            "alignment_confidence",
            "target_alignment",
            "selected_coverage_proof_ref",
            "proof_candidate_count",
            "selection_requires_confirmation",
            "selected_expected_behavior_source",
            "selected_stimulus_mapping_source",
            "candidate_testbench_count",
            "candidate_source",
            "contract_requires_confirmation",
            "contract_requires_user_input",
            "semantic_requires_confirmation",
            "semantic_requires_user_input",
            "referent_requires_confirmation",
            "referent_requires_user_input",
            "oracle_semantic_class",
            "oracle_observation_scope",
            "oracle_strictness",
            "stimulus_semantic_class",
            "stimulus_drive_scope",
            "stimulus_determinism",
        ):
            value = context_decision.get(key)
            if value is not None:
                transition_data[key] = deepcopy(value)
        if isinstance(context_decision.get("coverage_proof_refs"), list):
            transition_data["coverage_proof_refs"] = list(context_decision.get("coverage_proof_refs") or [])
        if isinstance(context_decision.get("candidate_generation"), dict):
            transition_data["candidate_generation"] = dict(context_decision.get("candidate_generation") or {})
        if isinstance(context_decision.get("oracle_hints"), list):
            transition_data["oracle_hints"] = deepcopy(context_decision.get("oracle_hints") or [])
        if isinstance(context_decision.get("stimulus_hints"), list):
            transition_data["stimulus_hints"] = deepcopy(context_decision.get("stimulus_hints") or [])
        if isinstance(context_decision.get("coverage_gap_analysis"), dict):
            transition_data["coverage_gap_analysis"] = dict(context_decision.get("coverage_gap_analysis") or {})
        if isinstance(context_decision.get("target_alignment_hints"), dict):
            transition_data["target_alignment_hints"] = dict(context_decision.get("target_alignment_hints") or {})
        if isinstance(context_decision.get("gap_codes"), list):
            transition_data["gap_codes"] = list(context_decision.get("gap_codes") or [])
        if isinstance(context_decision.get("gap_families"), list):
            transition_data["gap_families"] = list(context_decision.get("gap_families") or [])
        if isinstance(context_decision.get("blocked_gap_codes"), list):
            transition_data["blocked_gap_codes"] = list(context_decision.get("blocked_gap_codes") or [])
        if isinstance(context_decision.get("confirmation_gap_codes"), list):
            transition_data["confirmation_gap_codes"] = list(context_decision.get("confirmation_gap_codes") or [])
        if isinstance(context_decision.get("blocked_gap_families"), list):
            transition_data["blocked_gap_families"] = list(context_decision.get("blocked_gap_families") or [])
        if isinstance(context_decision.get("confirmation_gap_families"), list):
            transition_data["confirmation_gap_families"] = list(context_decision.get("confirmation_gap_families") or [])
        if isinstance(context_decision.get("requires_input_gap_families"), list):
            transition_data["requires_input_gap_families"] = list(context_decision.get("requires_input_gap_families") or [])
        if isinstance(context_decision.get("matched_target_refs"), list):
            transition_data["matched_target_refs"] = list(context_decision.get("matched_target_refs") or [])
        if isinstance(context_decision.get("interface_path_refs"), list):
            transition_data["interface_path_refs"] = list(context_decision.get("interface_path_refs") or [])
        if isinstance(context_decision.get("bd_topology_refs"), list):
            transition_data["bd_topology_refs"] = list(context_decision.get("bd_topology_refs") or [])
        if isinstance(context_decision.get("selection_trace"), list):
            transition_data["selection_trace"] = list(context_decision.get("selection_trace") or [])
        for key in (
            "contract_validation_refs",
            "contract_validation_basis_refs",
            "contract_validation_gap_codes",
            "contract_gap_families",
            "semantic_validation_basis_refs",
            "semantic_gap_codes",
            "semantic_gap_families",
            "referent_refs",
            "referent_basis_refs",
            "referent_gap_codes",
            "referent_gap_families",
            "blocked_contract_gap_codes",
            "confirmation_contract_gap_codes",
            "requires_input_contract_gap_codes",
            "blocked_contract_kinds",
            "confirmation_contract_kinds",
            "requires_input_contract_kinds",
            "contract_selection_trace",
            "blocked_semantic_gap_codes",
            "confirmation_semantic_gap_codes",
            "requires_input_semantic_gap_codes",
            "blocked_semantic_kinds",
            "confirmation_semantic_kinds",
            "requires_input_semantic_kinds",
            "semantic_selection_trace",
            "blocked_referent_gap_codes",
            "confirmation_referent_gap_codes",
            "requires_input_referent_gap_codes",
            "blocked_referent_kinds",
            "confirmation_referent_kinds",
            "requires_input_referent_kinds",
            "referent_selection_trace",
        ):
            if isinstance(context_decision.get(key), list):
                transition_data[key] = list(context_decision.get(key) or [])
        for key in (
            "contract_validation_summary",
            "contract_validation_statuses",
            "contract_binding_modes",
            "contract_scopes",
            "contract_sources",
            "semantic_validation_statuses",
            "semantic_classes",
            "semantic_scopes",
            "authored_content_referent_summary",
            "referent_origins",
            "referent_scopes",
            "referent_surface_refs",
            "referent_reuse_modes",
            "referent_stabilities",
        ):
            if isinstance(context_decision.get(key), dict):
                transition_data[key] = deepcopy(context_decision.get(key) or {})

        if context_decision["status"] == "blocked":
            blocked_reason = {
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                **dict(context_decision["blocked_reason"]),
            }
            transition_data["disposition"] = "blocked"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow rejected system-level post-design functional revalidation for the block-design change.",
                data={"domain_transition": transition_data, "blocked_reason": blocked_reason},
            )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="The completed block-design change is outside the policy boundary for automatic simulation revalidation.",
                blocked_reason=blocked_reason,
                result_data={**result_data, "domain_transition": transition_data},
            )

        if context_decision["status"] == "requires_user_input":
            pending_user_input = {
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "workflow_id": record.workflow_id,
                "iteration_id": iteration.iteration_id,
                "missing_fields": list(context_decision.get("missing_fields") or []),
                "message": str(
                    context_decision.get("message")
                    or "Provide simulation entry, coverage proof, expected behavior, and stable functional mapping before workflow can revalidate the completed block-design change."
                ),
                "domain_transition": transition_data,
            }
            transition_data["disposition"] = "requires_user_input"
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_REJECTED,
                iteration=iteration,
                summary="Workflow needs more system-level simulation context before it can revalidate the block-design change.",
                data={"domain_transition": transition_data, "pending_user_input": pending_user_input},
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_input",
                summary="Post-design functional revalidation is waiting for system-level simulation input.",
                pending_user_input=pending_user_input,
                result_data={**result_data, "domain_transition": transition_data},
            )

        candidate = dict(context_decision["candidate"])
        managed_scope_proof = self._managed_post_design_block_design_scope_proof(
            record.context,
            action_proposal=action_proposal,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
        )
        transition_data["managed_scope_proof"] = managed_scope_proof
        transition_data["side_effect_flags"] = self._collect_block_design_simulation_side_effect_flags(
            action_proposal=action_proposal
        )

        next_action_proposal = self._generate_design_block_design_to_simulation_revalidation_action_proposal(
            record,
            iteration,
            transition_policy=transition_policy,
            transition_ref=transition_ref,
            transition_config=transition_config,
            trigger_delta=dict(delta_decision["trigger_delta"]),
            trigger_delta_ids=[
                str(item).strip()
                for item in delta_decision.get("trigger_delta_ids", [])
                if isinstance(item, str) and str(item).strip()
            ],
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
            managed_scope_proof=managed_scope_proof,
            candidate=candidate,
            coverage_requirements=dict(context_decision.get("coverage_requirements") or {}),
        )
        transition_data["design_delta_preview"] = list(next_action_proposal.get("design_delta_preview") or [])
        transition_data["next_risk_level"] = next_action_proposal.get("risk_level")
        transition_data["next_action_type"] = next_action_proposal.get("action_type")

        if not self._design_block_design_simulation_revalidation_can_auto_execute(
            action_proposal=action_proposal,
            managed_scope_proof=managed_scope_proof,
            candidate=candidate,
            coverage_requirements=dict(context_decision.get("coverage_requirements") or {}),
            risk_level=str(next_action_proposal.get("risk_level") or ""),
        ):
            confirmation_request = self._make_confirmation_request(
                workflow_id=record.workflow_id,
                proposal=next_action_proposal,
                action_summary=(
                    "Post-design functional revalidation needs confirmation because the completed block-design "
                    "change sits on the confirmation-first system/integration simulation boundary."
                ),
                index=iteration.index + 1,
            )
            transition_data["disposition"] = "requires_confirmation"
            self._set_cross_domain_provenance_disposition(next_action_proposal, "requires_confirmation")
            self._append_event(
                record,
                event_type=WorkflowEventType.TRANSITION_SELECTED,
                iteration=iteration,
                summary="Workflow selected post-design functional revalidation for the block-design change but requires confirmation before dispatch.",
                data={
                    "domain_transition": transition_data,
                    "action_proposal": next_action_proposal,
                    "confirmation_request": confirmation_request,
                },
            )
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="Design-block-design execution completed, but post-design functional revalidation still needs confirmation.",
                next_action_proposal=next_action_proposal,
                confirmation_request=confirmation_request,
                result_data={**result_data, "domain_transition": transition_data},
            )

        self._set_cross_domain_provenance_disposition(next_action_proposal, "auto_execute")
        transition_data["disposition"] = "auto_execute"
        self._append_event(
            record,
            event_type=WorkflowEventType.TRANSITION_SELECTED,
            iteration=iteration,
            summary="Workflow selected post-design functional revalidation after design-block-design execution.",
            data={"domain_transition": transition_data, "action_proposal": next_action_proposal},
        )
        return AutoAdvanceDecision(
            disposition="continue",
            summary="Workflow is auto-dispatching post-design functional revalidation after design-block-design execution.",
            next_action_proposal=next_action_proposal,
            result_data={**result_data, "domain_transition": transition_data},
        )

    def _auto_continue_workflow(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        decision: AutoAdvanceDecision,
    ) -> WorkflowResult:
        domain_label = self._auto_advance_domain_label(decision.next_action_proposal)
        self.finalize_iteration(
            workflow_id,
            iteration_id,
            state=WorkflowState.RUNNING,
            summary=decision.summary,
            data=decision.result_data,
        )
        next_iteration = self.create_iteration(
            workflow_id,
            phase=WorkflowIterationPhase.ACTION_PLANNING,
            trigger="auto_advance",
            summary=f"Auto-advance started a new {domain_label} iteration.",
        )
        self.record_action_proposal(
            workflow_id,
            next_iteration.iteration_id,
            dict(decision.next_action_proposal or {}),
            summary=f"Workflow auto-generated the next {domain_label} action proposal.",
        )
        return self.dispatch_action_proposal(
            workflow_id,
            next_iteration.iteration_id,
            summary=f"Workflow auto-advanced to the next {domain_label} execution round.",
        )

    def _advance_to_confirmation(
        self,
        workflow_id: str,
        iteration_id: str,
        *,
        decision: AutoAdvanceDecision,
    ) -> WorkflowResult:
        domain_label = self._auto_advance_domain_label(decision.next_action_proposal)
        self.finalize_iteration(
            workflow_id,
            iteration_id,
            state=WorkflowState.RUNNING,
            summary=decision.summary,
            data=decision.result_data,
        )
        next_iteration = self.create_iteration(
            workflow_id,
            phase=WorkflowIterationPhase.ACTION_PLANNING,
            trigger="auto_advance",
            summary=f"Auto-advance prepared a follow-up {domain_label} iteration that requires confirmation.",
        )
        proposal = dict(decision.next_action_proposal or {})
        self.record_action_proposal(
            workflow_id,
            next_iteration.iteration_id,
            proposal,
            summary=f"Workflow auto-generated the next {domain_label} action proposal.",
        )
        return self.wait_for_confirmation(
            workflow_id,
            next_iteration.iteration_id,
            confirmation_request=dict(decision.confirmation_request or {}),
            action_proposal=proposal,
            summary=decision.summary,
            data=decision.result_data,
        )

    def _auto_advance_domain_label(self, proposal: StructuredObject | None) -> str:
        if isinstance(proposal, dict):
            target_domain = proposal.get("target_domain")
            if isinstance(target_domain, str) and target_domain:
                return target_domain.replace("_", "-")
        return "workflow"

    def _maybe_auto_advance_ila_debug(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        result_data: StructuredObject,
    ) -> AutoAdvanceDecision | None:
        if action_proposal.get("target_domain") != "ila_debug":
            return None
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return None
        auto_debug = payload.get("auto_debug")
        if not isinstance(auto_debug, dict) or not bool(auto_debug.get("enabled", False)):
            return None

        outputs = task_result.get("outputs")
        if not isinstance(outputs, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug could not inspect execution outputs.",
                blocked_reason={
                    "reason": "missing_ila_outputs",
                    "message": "ILA auto-debug requires task outputs.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )
        data = outputs.get("data")
        if not isinstance(data, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug could not inspect task payload data.",
                blocked_reason={
                    "reason": "missing_ila_payload",
                    "message": "ILA auto-debug requires outputs.data.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )
        ila_debug = data.get("ila_debug")
        if not isinstance(ila_debug, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug could not find ILA execution data.",
                blocked_reason={
                    "reason": "missing_ila_debug_data",
                    "message": "ILA auto-debug requires outputs.data.ila_debug.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )

        capture_summary = ila_debug.get("capture_summary")
        if not isinstance(capture_summary, dict):
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug could not read the capture summary.",
                blocked_reason={
                    "reason": "missing_ila_capture_summary",
                    "message": "ILA auto-debug requires outputs.data.ila_debug.capture_summary.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                },
                result_data=result_data,
            )

        goal = str(auto_debug.get("goal") or "capture_ready").strip() or "capture_ready"
        if goal != "capture_ready":
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug received an unsupported automation goal.",
                blocked_reason={
                    "reason": "unsupported_ila_auto_debug_goal",
                    "message": "This round only supports the capture_ready automation goal for ILA workflows.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "goal": goal,
                },
                result_data={
                    **result_data,
                    "auto_debug": {
                        "enabled": True,
                        "goal": goal,
                        "status": "unsupported_goal",
                    },
                },
            )

        selected_hw_ila = ila_debug.get("selected_hw_ila")
        if not isinstance(selected_hw_ila, str) or not selected_hw_ila.strip():
            selected_hw_ila = None
        hw_programming = ila_debug.get("hw_programming")
        if not isinstance(hw_programming, dict):
            hw_programming = {}
        hw_ila_count = self._coerce_int(hw_programming.get("hw_ila_count"), default=0) or 0
        capture_status = str(capture_summary.get("status") or "").strip()
        capture_ready = bool(selected_hw_ila) or capture_status == "ready_for_capture_upload"

        if capture_ready:
            if self._transition_config_enabled(payload, "ila_to_timing_closure", "execute_ila_debug_to_timing_closure"):
                return None
            return AutoAdvanceDecision(
                disposition="finalize",
                state=WorkflowState.SUCCEEDED,
                summary=(
                    "ILA auto-debug reached the capture-ready goal because a hardware ILA is visible "
                    f"after programming ({selected_hw_ila or 'hw_ila_detected'})."
                ),
                result_data={
                    **result_data,
                    "auto_debug": {
                        "enabled": True,
                        "goal": goal,
                        "status": "capture_ready",
                        "selected_hw_ila": selected_hw_ila,
                        "hw_ila_count": hw_ila_count,
                        "capture_status": capture_status,
                    },
                },
            )

        max_iterations = self._coerce_int(auto_debug.get("max_iterations"), default=2)
        if iteration.index >= max_iterations:
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug stopped because the configured retry budget was exhausted before any hardware ILA became visible.",
                blocked_reason={
                    "reason": "ila_auto_debug_iteration_limit_reached",
                    "message": "ILA auto-debug reached the configured max_iterations without discovering a visible hardware ILA.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "max_iterations": max_iterations,
                    "hw_ila_count": hw_ila_count,
                    "capture_status": capture_status,
                },
                result_data={
                    **result_data,
                    "auto_debug": {
                        "enabled": True,
                        "goal": goal,
                        "status": "iteration_limit_reached",
                        "hw_ila_count": hw_ila_count,
                        "capture_status": capture_status,
                        "max_iterations": max_iterations,
                    },
                },
            )

        next_retry = self._next_ila_retry_entry(auto_debug)
        if next_retry is None:
            if bool(auto_debug.get("request_retry_input_on_missing_ila", True)):
                return AutoAdvanceDecision(
                    disposition="waiting_for_input",
                    summary="ILA auto-debug needs more hardware selection input because programming completed but no hardware ILA is currently visible.",
                    pending_user_input={
                        "status": "requires_user_input",
                        "input_type": "workflow_execution_context",
                        "workflow_id": record.workflow_id,
                        "iteration_id": iteration.iteration_id,
                        "missing_fields": ["spec"],
                        "message": "Provide updated ILA debug spec fields such as hw_target_substring or device_part to continue the next hardware retry.",
                        "capture_status": capture_status,
                        "hw_ila_count": hw_ila_count,
                        "goal": goal,
                    },
                    result_data={
                        **result_data,
                        "auto_debug": {
                            "enabled": True,
                            "goal": goal,
                            "status": "waiting_for_input",
                            "hw_ila_count": hw_ila_count,
                            "capture_status": capture_status,
                        },
                    },
                )
            return AutoAdvanceDecision(
                disposition="blocked",
                summary="ILA auto-debug stopped because no visible hardware ILA was found and no follow-up retry is available.",
                blocked_reason={
                    "reason": "ila_auto_debug_no_retry_available",
                    "message": "ILA auto-debug has no retry candidate and input-based retry is disabled.",
                    "workflow_id": record.workflow_id,
                    "iteration_id": iteration.iteration_id,
                    "hw_ila_count": hw_ila_count,
                    "capture_status": capture_status,
                },
                result_data={
                    **result_data,
                    "auto_debug": {
                        "enabled": True,
                        "goal": goal,
                        "status": "blocked_no_retry",
                        "hw_ila_count": hw_ila_count,
                        "capture_status": capture_status,
                    },
                },
            )

        next_action_proposal = self._generate_next_ila_debug_action_proposal(
            record,
            iteration,
            action_proposal=action_proposal,
            next_retry=next_retry,
        )
        if bool(next_action_proposal.get("requires_confirmation", False)):
            return AutoAdvanceDecision(
                disposition="waiting_for_confirmation",
                summary="ILA auto-debug prepared a follow-up hardware retry, but it exceeds the workflow auto-execute risk threshold.",
                next_action_proposal=next_action_proposal,
                confirmation_request=self._make_confirmation_request(
                    workflow_id=record.workflow_id,
                    proposal=next_action_proposal,
                    action_summary=str(next_action_proposal.get("summary") or "Auto-generated ILA-debug retry."),
                    index=iteration.index + 1,
                ),
                result_data={
                    **result_data,
                    "auto_debug": {
                        "enabled": True,
                        "goal": goal,
                        "status": "requires_confirmation",
                        "hw_ila_count": hw_ila_count,
                        "capture_status": capture_status,
                        "next_retry_candidate_id": next_retry.get("candidate_id"),
                        "next_retry_risk_level": next_action_proposal.get("risk_level"),
                    },
                },
            )

        return AutoAdvanceDecision(
            disposition="continue",
            summary="ILA auto-debug prepared a low-risk follow-up hardware retry because no visible hardware ILA was discovered yet.",
            next_action_proposal=next_action_proposal,
            result_data={
                **result_data,
                "auto_debug": {
                    "enabled": True,
                    "goal": goal,
                    "status": "continuing",
                    "hw_ila_count": hw_ila_count,
                    "capture_status": capture_status,
                    "next_retry_candidate_id": next_retry.get("candidate_id"),
                    "next_retry_risk_level": next_action_proposal.get("risk_level"),
                },
            },
        )

    def _generate_next_timing_closure_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        next_candidate: StructuredObject,
        after_wns: float,
        target_wns: float,
    ) -> StructuredObject:
        payload = deepcopy(dict(action_proposal.get("payload") or {}))
        spec = dict(payload.get("spec") or {})
        current_constraints = [
            str(item)
            for item in spec.get("candidate_constraints", [])
            if isinstance(item, str) and item.strip()
        ]
        next_constraint = str(next_candidate.get("constraint") or "").strip()
        if next_constraint and next_constraint not in current_constraints:
            current_constraints.append(next_constraint)
        spec["candidate_constraints"] = current_constraints
        payload["spec"] = spec

        risk_level = self._resolve_generated_risk_level(payload, action_proposal, next_candidate=next_candidate)
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        candidate_summary = next_candidate.get("summary")
        if isinstance(candidate_summary, str) and candidate_summary.strip():
            summary = candidate_summary.strip()
        else:
            summary = (
                "Auto-generated follow-up timing-closure iteration because the previous rerun "
                f"ended at WNS {after_wns:.3f} ns and the target is {target_wns:.3f} ns."
            )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_timing_closure_auto_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(action_proposal.get("action_type") or "draft_intent_execute_timing_closure"),
            "target_domain": "timing_closure",
            "input_refs": list(dict.fromkeys([*record.context.delta_refs, *record.context.evidence_refs])),
            "design_delta_preview": [],
            "expected_outputs": list(action_proposal.get("expected_outputs") or ["design_deltas", "evidence_bundles", "constraint_artifacts"]),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_simulation_to_timing_closure_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        timing_goal: str,
        primary_clock: str,
        constraint_baseline: str,
        candidate_constraints: list[str],
    ) -> StructuredObject:
        auto_advance = transition_config.get("auto_advance")
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "stability": "draft_internal",
            "spec": {
                "goal": timing_goal,
                "constraint_strategy": str(transition_config.get("constraint_strategy") or "simulation_guided_timing_analysis"),
                "candidate_constraints": list(candidate_constraints),
                "report_scope": str(transition_config.get("report_scope") or "full"),
                "rerun_implementation": bool(transition_config.get("rerun_implementation", True)),
                "jobs": max(self._coerce_int(transition_config.get("jobs"), default=4), 1),
            },
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "primary_clock": primary_clock,
                "constraint_baseline": constraint_baseline,
            },
        }
        if isinstance(auto_advance, dict):
            payload["auto_advance"] = deepcopy(auto_advance)

        risk_level = self._resolve_cross_domain_timing_risk_level(transition_config, candidate_constraints)
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        if self._contains_high_risk_timing_constraint(candidate_constraints):
            requires_confirmation = True

        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        source_provenance = payload.get("cross_domain_provenance") if isinstance(payload.get("cross_domain_provenance"), dict) else {}
        source_coverage_refs = [
            str(item).strip()
            for item in source_provenance.get("coverage_proof_refs", [])
            if isinstance(item, str) and str(item).strip()
        ]
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *source_coverage_refs,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            transition_config.get("summary")
            or (
                "Auto-generated timing-closure follow-up from simulation evidence "
                f"({trigger_kind}) using primary clock {primary_clock}."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_sim_to_timing_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "target_domain": "timing_closure",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "simulation",
                    "target_domain": "timing_closure",
                    "change_type": "analyze",
                    "summary": "Run timing analysis and minimal constraint patch follow-up derived from simulation evidence.",
                    "trigger_kind": trigger_kind,
                    "primary_clock": primary_clock,
                    "constraint_baseline": constraint_baseline,
                    "candidate_constraints": list(candidate_constraints),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "constraint_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_ila_to_simulation_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        candidate: StructuredObject,
    ) -> StructuredObject:
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "stability": "draft_internal",
            "spec": dict(candidate.get("spec") or {}),
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "translation_mode": candidate.get("translation_mode"),
                "capture_signal_map": list(candidate.get("capture_signal_map") or []),
                "expected_behavior_summary": candidate.get("expected_behavior_summary"),
            },
        }

        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L1")
        policy_auto_execute = dict(transition_policy.get("auto_execute_when") or {})
        policy_max_risk = str(policy_auto_execute.get("max_risk_level") or "L1")
        auto_execute_rank = min(self._auto_execute_risk_rank(record.context), self._risk_rank(policy_max_risk))
        requires_confirmation = (
            self._risk_rank(risk_level) > auto_execute_rank
            or bool(candidate.get("writes_user_assets"))
            or bool(candidate.get("overrides_existing_test_assets"))
            or not self._is_low_risk_simulation_translation_mode(candidate.get("translation_mode"))
        )
        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        source_provenance = payload.get("cross_domain_provenance") if isinstance(payload, dict) else None
        source_coverage_refs = (
            [
                str(item).strip()
                for item in source_provenance.get("coverage_proof_refs", [])
                if isinstance(item, str) and str(item).strip()
            ]
            if isinstance(source_provenance, dict)
            else []
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *source_coverage_refs,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated simulation follow-up from ILA evidence "
                f"({trigger_kind}) using existing testbench {candidate.get('spec', {}).get('testbench_path_or_name', 'simulation_harness')}."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_ila_to_sim_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "target_domain": "simulation",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "ila",
                    "target_domain": "simulation",
                    "change_type": "analyze",
                    "summary": (
                        "Replay an ILA-observed behavior trace in an existing simulation harness without modifying "
                        "user-managed assets."
                    ),
                    "trigger_kind": trigger_kind,
                    "translation_mode": candidate.get("translation_mode"),
                    "capture_signal_map": list(candidate.get("capture_signal_map") or []),
                    "expected_behavior_summary": candidate.get("expected_behavior_summary"),
                    "writes_user_assets": bool(candidate.get("writes_user_assets")),
                    "overrides_existing_test_assets": bool(candidate.get("overrides_existing_test_assets")),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "simulation_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_simulation_to_ila_debug_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        candidate: StructuredObject,
    ) -> StructuredObject:
        spec = dict(candidate.get("spec") or {})
        analysis_focus = spec.get("analysis_focus")
        if not isinstance(analysis_focus, list) or not analysis_focus:
            if trigger_kind == "simulation.timing_suspect":
                spec["analysis_focus"] = ["timing_like_runtime_issue"]
            else:
                spec["analysis_focus"] = ["hardware_only_symptom"]
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_execute_ila_debug"),
            "stability": "draft_internal",
            "spec": spec,
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "translation_mode": candidate.get("translation_mode"),
                "probe_mapping": list(candidate.get("probe_mapping") or []),
                "runtime_symptom_summary": candidate.get("runtime_symptom_summary"),
                "reuse_existing_capture_config": bool(candidate.get("reuse_existing_capture_config")),
                "reuse_existing_ila_setup": bool(candidate.get("reuse_existing_ila_setup")),
            },
        }

        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L2")
        policy_auto_execute = dict(transition_policy.get("auto_execute_when") or {})
        policy_max_risk = str(policy_auto_execute.get("max_risk_level") or "L2")
        auto_execute_rank = min(self._auto_execute_risk_rank(record.context), self._risk_rank(policy_max_risk))
        hardware_context = dict(record.context.hardware_context or {})
        target_locked = bool(
            hardware_context.get("target_locked")
            or hardware_context.get("hardware_target_locked")
            or hardware_context.get("non_shared_target")
        )
        autonomous_allowed = bool(
            hardware_context.get("autonomous_hardware_debug_allowed")
            or hardware_context.get("autonomous_debug_allowed")
        )
        requires_confirmation = (
            self._risk_rank(risk_level) > auto_execute_rank
            or bool(candidate.get("writes_debug_assets"))
            or bool(candidate.get("reconfigures_existing_capture"))
            or not bool(candidate.get("reuse_existing_capture_config"))
            or not bool(candidate.get("reuse_existing_ila_setup"))
            or not self._is_low_risk_ila_translation_mode(candidate.get("translation_mode"))
            or not autonomous_allowed
            or not target_locked
        )
        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated ILA-debug follow-up from simulation evidence "
                f"({trigger_kind}) using existing hardware visibility or capture configuration."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_sim_to_ila_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_execute_ila_debug"),
            "target_domain": "ila_debug",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "simulation",
                    "target_domain": "ila_debug",
                    "change_type": "observe",
                    "summary": (
                        "Corroborate a simulation-observed runtime symptom on hardware by reusing an existing ILA "
                        "setup or low-risk visibility check without changing user-managed debug assets."
                    ),
                    "trigger_kind": trigger_kind,
                    "translation_mode": candidate.get("translation_mode"),
                    "probe_mapping": list(candidate.get("probe_mapping") or []),
                    "runtime_symptom_summary": candidate.get("runtime_symptom_summary"),
                    "reuse_existing_capture_config": bool(candidate.get("reuse_existing_capture_config")),
                    "reuse_existing_ila_setup": bool(candidate.get("reuse_existing_ila_setup")),
                    "writes_debug_assets": bool(candidate.get("writes_debug_assets")),
                    "reconfigures_existing_capture": bool(candidate.get("reconfigures_existing_capture")),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "ila_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_ila_to_timing_closure_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        timing_goal: str,
        primary_clock: str,
        constraint_baseline: str,
        candidate_constraints: list[str],
        clock_domain: str | None,
        path_group: str | None,
    ) -> StructuredObject:
        auto_advance = transition_config.get("auto_advance")
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "stability": "draft_internal",
            "spec": {
                "goal": timing_goal,
                "constraint_strategy": str(transition_config.get("constraint_strategy") or "ila_guided_runtime_timing_analysis"),
                "candidate_constraints": list(candidate_constraints),
                "report_scope": str(transition_config.get("report_scope") or "full"),
                "rerun_implementation": bool(transition_config.get("rerun_implementation", True)),
                "jobs": max(self._coerce_int(transition_config.get("jobs"), default=4), 1),
            },
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "primary_clock": primary_clock,
                "constraint_baseline": constraint_baseline,
                "clock_domain": clock_domain,
                "path_group": path_group,
            },
        }
        if isinstance(auto_advance, dict):
            payload["auto_advance"] = deepcopy(auto_advance)

        risk_level = self._resolve_cross_domain_timing_risk_level(transition_config, candidate_constraints)
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        if self._contains_high_risk_timing_constraint(candidate_constraints):
            requires_confirmation = True

        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            transition_config.get("summary")
            or (
                "Auto-generated timing-closure follow-up from ILA runtime evidence "
                f"({trigger_kind}) using primary clock {primary_clock}."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_ila_to_timing_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "target_domain": "timing_closure",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "ila",
                    "target_domain": "timing_closure",
                    "change_type": "analyze",
                    "summary": "Run timing analysis and minimal constraint patch follow-up derived from ILA runtime evidence.",
                    "trigger_kind": trigger_kind,
                    "primary_clock": primary_clock,
                    "constraint_baseline": constraint_baseline,
                    "clock_domain": clock_domain,
                    "path_group": path_group,
                    "candidate_constraints": list(candidate_constraints),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "constraint_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_timing_to_design_ip_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        hotspot_ip: str | None,
        candidate: StructuredObject,
        managed_scope_proof: list[str],
    ) -> StructuredObject:
        auto_advance = transition_config.get("auto_advance")
        spec = dict(candidate.get("spec") or {})
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_design_ip"),
            "stability": "draft_internal",
            "spec": spec,
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "hotspot_ip": hotspot_ip,
                "managed_scope_proof": list(managed_scope_proof),
                "change_scope": candidate.get("change_scope"),
                "candidate_source": candidate.get("candidate_source"),
            },
        }
        if isinstance(auto_advance, dict):
            payload["auto_advance"] = deepcopy(auto_advance)

        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L2")
        requires_confirmation = (
            self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
            or bool(candidate.get("user_owned_target"))
            or bool(candidate.get("affects_external_interface"))
            or not bool(managed_scope_proof)
            or not self._is_low_risk_design_ip_change_scope(candidate.get("change_scope"))
        )
        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated design-IP follow-up from timing evidence "
                f"({trigger_kind}) targeting {hotspot_ip or spec.get('ip_name') or 'managed_ip'}."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_timing_to_ip_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_design_ip"),
            "target_domain": "ip",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "design_delta_preview",
                    "source_domain": "timing",
                    "target_domain": "design_ip",
                    "change_type": "update",
                    "summary": "Adjust an AI-managed IP parameter/configuration or local wrapper to address a localized timing hotspot.",
                    "trigger_kind": trigger_kind,
                    "hotspot_ip": hotspot_ip,
                    "managed_scope_proof": list(managed_scope_proof),
                    "change_scope": candidate.get("change_scope"),
                    "affects_external_interface": bool(candidate.get("affects_external_interface")),
                    "user_owned_target": bool(candidate.get("user_owned_target")),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                    "spec_preview": spec,
                    "candidate_source": candidate.get("candidate_source"),
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "ip_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_timing_to_design_block_design_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_evidence: StructuredObject | None,
        trigger_kind: str,
        hotspot_bd_region: str | None,
        candidate: StructuredObject,
        managed_scope_proof: list[str],
    ) -> StructuredObject:
        auto_advance = transition_config.get("auto_advance")
        spec = dict(candidate.get("spec") or {})
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_design_block_design"),
            "stability": "draft_internal",
            "spec": spec,
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": trigger_kind,
                "trigger_evidence_id": trigger_evidence.get("evidence_id") if isinstance(trigger_evidence, dict) else None,
                "hotspot_bd_region": hotspot_bd_region,
                "managed_scope_proof": list(managed_scope_proof),
                "change_scope": candidate.get("change_scope"),
                "candidate_source": candidate.get("candidate_source"),
            },
        }
        if isinstance(auto_advance, dict):
            payload["auto_advance"] = deepcopy(auto_advance)

        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L2")
        requires_confirmation = (
            self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
            or bool(candidate.get("user_owned_target"))
            or bool(candidate.get("affects_external_interface"))
            or bool(candidate.get("adds_external_ports"))
            or bool(candidate.get("modifies_address_map"))
            or bool(candidate.get("touches_clock_tree"))
            or bool(candidate.get("touches_system_topology"))
            or not bool(managed_scope_proof)
            or not self._is_low_risk_design_block_change_scope(candidate.get("change_scope"))
        )
        trigger_evidence_ref = (
            trigger_evidence.get("evidence_id")
            if isinstance(trigger_evidence, dict) and isinstance(trigger_evidence.get("evidence_id"), str)
            else None
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        trigger_evidence_ref,
                        transition_ref,
                        *record.context.evidence_refs,
                        *record.context.delta_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated design-block-design follow-up from timing evidence "
                f"({trigger_kind}) targeting {hotspot_bd_region or spec.get('bd_name') or 'managed_bd'}."
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_timing_to_bd_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_design_block_design"),
            "target_domain": "block_design",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "design_delta_preview",
                    "source_domain": "timing",
                    "target_domain": "design_block_design",
                    "change_type": "update",
                    "summary": (
                        "Adjust an AI-managed block-design subgraph through internal connection, parameter, "
                        "or local topology refinement to relieve a localized timing hotspot without changing "
                        "external interfaces or address mapping."
                    ),
                    "trigger_kind": trigger_kind,
                    "hotspot_bd_region": hotspot_bd_region,
                    "managed_scope_proof": list(managed_scope_proof),
                    "change_scope": candidate.get("change_scope"),
                    "affects_external_interface": bool(candidate.get("affects_external_interface")),
                    "adds_external_ports": bool(candidate.get("adds_external_ports")),
                    "modifies_address_map": bool(candidate.get("modifies_address_map")),
                    "touches_clock_tree": bool(candidate.get("touches_clock_tree")),
                    "touches_system_topology": bool(candidate.get("touches_system_topology")),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                    "spec_preview": spec,
                    "candidate_source": candidate.get("candidate_source"),
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "block_design_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_design_ip_to_timing_revalidation_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_delta: StructuredObject,
        trigger_delta_ids: list[str],
        target_ip: str | None,
        managed_scope_proof: list[str],
        timing_goal: str,
        primary_clock: str,
        constraint_baseline: str,
    ) -> StructuredObject:
        revalidate_constraints = self._make_post_design_revalidation_constraints(
            trigger_delta_ids=trigger_delta_ids,
            target_domain="design_ip",
            target_name=target_ip,
        )
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "stability": "draft_internal",
            "spec": {
                "goal": timing_goal,
                "constraint_strategy": str(
                    transition_config.get("constraint_strategy") or "post_design_timing_revalidation"
                ),
                "candidate_constraints": revalidate_constraints,
                "report_scope": str(transition_config.get("report_scope") or "full"),
                "rerun_implementation": bool(transition_config.get("rerun_implementation", True)),
                "jobs": max(self._coerce_int(transition_config.get("jobs"), default=4), 1),
                "revalidate_only": True,
            },
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": "design_delta",
                "trigger_delta_id": trigger_delta.get("delta_id"),
                "trigger_delta_ids": list(trigger_delta_ids),
                "follow_up_class": str(transition_policy.get("follow_up_class") or "post_design_timing_revalidation"),
                "revalidate_only": True,
                "target_ip": target_ip,
                "managed_scope_proof": list(managed_scope_proof),
                "primary_clock": primary_clock,
                "constraint_baseline": constraint_baseline,
            },
        }
        risk_level = "L2"
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        summary = str(
            transition_config.get("summary")
            or (
                "Auto-generated post-design timing revalidation after design-IP change "
                f"for {target_ip or 'the managed IP target'}."
            )
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        *trigger_delta_ids,
                        transition_ref,
                        *record.context.delta_refs,
                        *record.context.evidence_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_design_ip_to_timing_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "target_domain": "timing_closure",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "design_ip",
                    "target_domain": "timing_closure",
                    "change_type": "revalidate",
                    "summary": (
                        "Revalidate timing after the managed design-IP change without introducing "
                        "a new high-risk timing patch."
                    ),
                    "trigger_kind": "design_delta",
                    "follow_up_class": str(
                        transition_policy.get("follow_up_class") or "post_design_timing_revalidation"
                    ),
                    "revalidate_only": True,
                    "trigger_delta_id": trigger_delta.get("delta_id"),
                    "trigger_delta_ids": list(trigger_delta_ids),
                    "target_ip": target_ip,
                    "primary_clock": primary_clock,
                    "constraint_baseline": constraint_baseline,
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "constraint_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_design_block_design_to_timing_revalidation_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_delta: StructuredObject,
        trigger_delta_ids: list[str],
        target_bd_name: str | None,
        target_bd_region: str | None,
        managed_scope_proof: list[str],
        timing_goal: str,
        primary_clock: str,
        constraint_baseline: str,
    ) -> StructuredObject:
        revalidate_constraints = self._make_post_design_revalidation_constraints(
            trigger_delta_ids=trigger_delta_ids,
            target_domain="design_block_design",
            target_name=target_bd_region or target_bd_name,
        )
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "stability": "draft_internal",
            "spec": {
                "goal": timing_goal,
                "constraint_strategy": str(
                    transition_config.get("constraint_strategy") or "post_design_timing_revalidation"
                ),
                "candidate_constraints": revalidate_constraints,
                "report_scope": str(transition_config.get("report_scope") or "full"),
                "rerun_implementation": bool(transition_config.get("rerun_implementation", True)),
                "jobs": max(self._coerce_int(transition_config.get("jobs"), default=4), 1),
                "revalidate_only": True,
            },
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": "design_delta",
                "trigger_delta_id": trigger_delta.get("delta_id"),
                "trigger_delta_ids": list(trigger_delta_ids),
                "follow_up_class": str(transition_policy.get("follow_up_class") or "post_design_timing_revalidation"),
                "revalidate_only": True,
                "target_bd_name": target_bd_name,
                "target_bd_region": target_bd_region,
                "managed_scope_proof": list(managed_scope_proof),
                "primary_clock": primary_clock,
                "constraint_baseline": constraint_baseline,
            },
        }
        risk_level = "L2"
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        target_scope = target_bd_region or target_bd_name or "managed_bd_scope"
        summary = str(
            transition_config.get("summary")
            or (
                "Auto-generated post-design timing revalidation after design-block-design change "
                f"for {target_scope}."
            )
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        *trigger_delta_ids,
                        transition_ref,
                        *record.context.delta_refs,
                        *record.context.evidence_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_design_bd_to_timing_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_execute_timing_closure"),
            "target_domain": "timing_closure",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "design_block_design",
                    "target_domain": "timing_closure",
                    "change_type": "revalidate",
                    "summary": (
                        "Revalidate timing after the AI-managed block-design change without introducing "
                        "a new high-risk timing patch."
                    ),
                    "trigger_kind": "design_delta",
                    "follow_up_class": str(
                        transition_policy.get("follow_up_class") or "post_design_timing_revalidation"
                    ),
                    "revalidate_only": True,
                    "trigger_delta_id": trigger_delta.get("delta_id"),
                    "trigger_delta_ids": list(trigger_delta_ids),
                    "target_bd_name": target_bd_name,
                    "target_bd_region": target_bd_region,
                    "primary_clock": primary_clock,
                    "constraint_baseline": constraint_baseline,
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "constraint_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_design_ip_to_simulation_revalidation_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_delta: StructuredObject,
        trigger_delta_ids: list[str],
        target_ip: str | None,
        managed_scope_proof: list[str],
        candidate: StructuredObject,
        coverage_requirements: StructuredObject,
    ) -> StructuredObject:
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "stability": "draft_internal",
            "spec": dict(candidate.get("spec") or {}),
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": "design_delta",
                "trigger_delta_id": trigger_delta.get("delta_id"),
                "trigger_delta_ids": list(trigger_delta_ids),
                "follow_up_class": str(
                    transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
                ),
                "target_ip": target_ip,
                "managed_scope_proof": list(managed_scope_proof),
                "coverage_scope": candidate.get("coverage_scope"),
                "coverage_assessment_ref": candidate.get("coverage_assessment_ref"),
                "used_testbench_ref": candidate.get("used_testbench_ref"),
                "expected_behavior_ref": candidate.get("expected_behavior_ref"),
                "stimulus_mapping_ref": candidate.get("stimulus_mapping_ref"),
                "oracle_contract_validation_ref": candidate.get("oracle_contract_validation_ref"),
                "stimulus_contract_validation_ref": candidate.get("stimulus_contract_validation_ref"),
                "oracle_referent_ref": candidate.get("oracle_referent_ref"),
                "stimulus_referent_ref": candidate.get("stimulus_referent_ref"),
                "oracle_semantic_class": candidate.get("oracle_semantic_class"),
                "oracle_observation_scope": candidate.get("oracle_observation_scope"),
                "oracle_strictness": candidate.get("oracle_strictness"),
                "stimulus_semantic_class": candidate.get("stimulus_semantic_class"),
                "stimulus_drive_scope": candidate.get("stimulus_drive_scope"),
                "stimulus_determinism": candidate.get("stimulus_determinism"),
                "simulation_context_inventory_ref": candidate.get("simulation_context_inventory_ref"),
                "coverage_inventory_ref": candidate.get("coverage_inventory_ref"),
                "coverage_proof_refs": list(candidate.get("coverage_proof_refs") or []),
                "last_post_design_simulation_ref": candidate.get("last_post_design_simulation_ref"),
                "post_design_functional_policy_ref": candidate.get("post_design_functional_policy_ref"),
                "coverage_source_priority": candidate.get("coverage_source_priority"),
                "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
                "proof_candidate_count": candidate.get("proof_candidate_count"),
                "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
                "selection_trace": deepcopy(candidate.get("selection_trace") or []),
                "selected_testbench_source": candidate.get("selected_testbench_source"),
                "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
                "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
                "contract_validation_summary": deepcopy(candidate.get("contract_validation_summary") or {}),
                "contract_validation_statuses": deepcopy(candidate.get("contract_validation_statuses") or {}),
                "contract_binding_modes": deepcopy(candidate.get("contract_binding_modes") or {}),
                "contract_scopes": deepcopy(candidate.get("contract_scopes") or {}),
                "contract_sources": deepcopy(candidate.get("contract_sources") or {}),
                "contract_requires_confirmation": bool(candidate.get("contract_requires_confirmation")),
                "contract_requires_user_input": bool(candidate.get("contract_requires_user_input")),
                "semantic_validation_statuses": deepcopy(candidate.get("semantic_validation_statuses") or {}),
                "semantic_classes": deepcopy(candidate.get("semantic_classes") or {}),
                "semantic_scopes": deepcopy(candidate.get("semantic_scopes") or {}),
                "semantic_requires_confirmation": bool(candidate.get("semantic_requires_confirmation")),
                "semantic_requires_user_input": bool(candidate.get("semantic_requires_user_input")),
                "authored_content_referent_summary": deepcopy(candidate.get("authored_content_referent_summary") or {}),
                "referent_origins": deepcopy(candidate.get("referent_origins") or {}),
                "referent_scopes": deepcopy(candidate.get("referent_scopes") or {}),
                "referent_surface_refs": deepcopy(candidate.get("referent_surface_refs") or {}),
                "referent_reuse_modes": deepcopy(candidate.get("referent_reuse_modes") or {}),
                "referent_stabilities": deepcopy(candidate.get("referent_stabilities") or {}),
                "referent_requires_confirmation": bool(candidate.get("referent_requires_confirmation")),
                "referent_requires_user_input": bool(candidate.get("referent_requires_user_input")),
                "translation_mode": candidate.get("translation_mode"),
                "writes_user_assets": bool(candidate.get("writes_user_assets")),
                "overrides_existing_test_assets": bool(candidate.get("overrides_existing_test_assets")),
                "proof_strength": candidate.get("proof_strength"),
                "proof_source": candidate.get("proof_source"),
                "gap_codes": list(candidate.get("gap_codes") or []),
                "gap_families": list(candidate.get("gap_families") or []),
                "blocked_gap_codes": list(candidate.get("blocked_gap_codes") or []),
                "confirmation_gap_codes": list(candidate.get("confirmation_gap_codes") or []),
                "blocked_gap_families": list(candidate.get("blocked_gap_families") or []),
                "confirmation_gap_families": list(candidate.get("confirmation_gap_families") or []),
                "requires_input_gap_families": list(candidate.get("requires_input_gap_families") or []),
                "interface_path_refs": list(candidate.get("interface_path_refs") or []),
                "bd_topology_refs": list(candidate.get("bd_topology_refs") or []),
                "alignment_strategy": candidate.get("alignment_strategy"),
                "alignment_confidence": candidate.get("alignment_confidence"),
                "target_alignment": candidate.get("target_alignment"),
                "matched_target_refs": list(candidate.get("matched_target_refs") or []),
                "contract_validation_refs": list(candidate.get("contract_validation_refs") or []),
                "contract_validation_basis_refs": list(candidate.get("contract_validation_basis_refs") or []),
                "contract_validation_gap_codes": list(candidate.get("contract_validation_gap_codes") or []),
                "contract_gap_families": list(candidate.get("contract_gap_families") or []),
                "semantic_validation_basis_refs": list(candidate.get("semantic_validation_basis_refs") or []),
                "semantic_gap_codes": list(candidate.get("semantic_gap_codes") or []),
                "semantic_gap_families": list(candidate.get("semantic_gap_families") or []),
                "referent_refs": list(candidate.get("referent_refs") or []),
                "referent_basis_refs": list(candidate.get("referent_basis_refs") or []),
                "referent_gap_codes": list(candidate.get("referent_gap_codes") or []),
                "referent_gap_families": list(candidate.get("referent_gap_families") or []),
                "blocked_contract_gap_codes": list(candidate.get("blocked_contract_gap_codes") or []),
                "confirmation_contract_gap_codes": list(candidate.get("confirmation_contract_gap_codes") or []),
                "requires_input_contract_gap_codes": list(candidate.get("requires_input_contract_gap_codes") or []),
                "blocked_contract_kinds": list(candidate.get("blocked_contract_kinds") or []),
                "confirmation_contract_kinds": list(candidate.get("confirmation_contract_kinds") or []),
                "requires_input_contract_kinds": list(candidate.get("requires_input_contract_kinds") or []),
                "contract_selection_trace": list(candidate.get("contract_selection_trace") or []),
                "blocked_semantic_gap_codes": list(candidate.get("blocked_semantic_gap_codes") or []),
                "confirmation_semantic_gap_codes": list(candidate.get("confirmation_semantic_gap_codes") or []),
                "requires_input_semantic_gap_codes": list(candidate.get("requires_input_semantic_gap_codes") or []),
                "blocked_semantic_kinds": list(candidate.get("blocked_semantic_kinds") or []),
                "confirmation_semantic_kinds": list(candidate.get("confirmation_semantic_kinds") or []),
                "requires_input_semantic_kinds": list(candidate.get("requires_input_semantic_kinds") or []),
                "semantic_selection_trace": list(candidate.get("semantic_selection_trace") or []),
                "blocked_referent_gap_codes": list(candidate.get("blocked_referent_gap_codes") or []),
                "confirmation_referent_gap_codes": list(candidate.get("confirmation_referent_gap_codes") or []),
                "requires_input_referent_gap_codes": list(candidate.get("requires_input_referent_gap_codes") or []),
                "blocked_referent_kinds": list(candidate.get("blocked_referent_kinds") or []),
                "confirmation_referent_kinds": list(candidate.get("confirmation_referent_kinds") or []),
                "requires_input_referent_kinds": list(candidate.get("requires_input_referent_kinds") or []),
                "referent_selection_trace": list(candidate.get("referent_selection_trace") or []),
                "coverage_requirements": deepcopy(coverage_requirements),
            },
        }
        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L1")
        policy_auto_execute = dict(transition_policy.get("auto_execute_when") or {})
        policy_max_risk = str(policy_auto_execute.get("max_risk_level") or "L1")
        auto_execute_rank = min(self._auto_execute_risk_rank(record.context), self._risk_rank(policy_max_risk))
        requires_confirmation = self._risk_rank(risk_level) > auto_execute_rank
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated post-design functional revalidation after design-IP change "
                f"for {target_ip or 'the managed IP target'} using existing simulation assets."
            )
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        *trigger_delta_ids,
                        transition_ref,
                        str(candidate.get("used_testbench_ref") or "").strip() or None,
                        str(candidate.get("expected_behavior_ref") or "").strip() or None,
                        str(candidate.get("stimulus_mapping_ref") or "").strip() or None,
                        str(candidate.get("coverage_assessment_ref") or "").strip() or None,
                        str(candidate.get("simulation_context_inventory_ref") or "").strip() or None,
                        str(candidate.get("coverage_inventory_ref") or "").strip() or None,
                        *[
                            str(item).strip()
                            for item in candidate.get("coverage_proof_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("contract_validation_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("contract_validation_basis_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        str(candidate.get("last_post_design_simulation_ref") or "").strip() or None,
                        str(candidate.get("post_design_functional_policy_ref") or "").strip() or None,
                        *[
                            str(item).strip()
                            for item in candidate.get("referent_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("referent_basis_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *record.context.delta_refs,
                        *record.context.evidence_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_design_ip_to_sim_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "target_domain": "simulation",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "design_ip",
                    "target_domain": "simulation",
                    "change_type": "revalidate",
                    "summary": (
                        "Re-run existing functional validation after the managed design-IP change without "
                        "creating or overwriting user-owned simulation assets."
                    ),
                    "trigger_kind": "design_delta",
                    "follow_up_class": str(
                        transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
                    ),
                    "trigger_delta_id": trigger_delta.get("delta_id"),
                    "trigger_delta_ids": list(trigger_delta_ids),
                    "target_ip": target_ip,
                    "coverage_scope": candidate.get("coverage_scope"),
                    "used_testbench_ref": candidate.get("used_testbench_ref"),
                    "expected_behavior_ref": candidate.get("expected_behavior_ref"),
                    "stimulus_mapping_ref": candidate.get("stimulus_mapping_ref"),
                    "oracle_contract_validation_ref": candidate.get("oracle_contract_validation_ref"),
                    "stimulus_contract_validation_ref": candidate.get("stimulus_contract_validation_ref"),
                    "oracle_referent_ref": candidate.get("oracle_referent_ref"),
                    "stimulus_referent_ref": candidate.get("stimulus_referent_ref"),
                    "oracle_semantic_class": candidate.get("oracle_semantic_class"),
                    "oracle_observation_scope": candidate.get("oracle_observation_scope"),
                    "oracle_strictness": candidate.get("oracle_strictness"),
                    "stimulus_semantic_class": candidate.get("stimulus_semantic_class"),
                    "stimulus_drive_scope": candidate.get("stimulus_drive_scope"),
                    "stimulus_determinism": candidate.get("stimulus_determinism"),
                    "simulation_context_inventory_ref": candidate.get("simulation_context_inventory_ref"),
                    "coverage_inventory_ref": candidate.get("coverage_inventory_ref"),
                    "coverage_proof_refs": list(candidate.get("coverage_proof_refs") or []),
                    "last_post_design_simulation_ref": candidate.get("last_post_design_simulation_ref"),
                    "post_design_functional_policy_ref": candidate.get("post_design_functional_policy_ref"),
                    "coverage_source_priority": candidate.get("coverage_source_priority"),
                    "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
                    "proof_candidate_count": candidate.get("proof_candidate_count"),
                    "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
                    "selection_trace": deepcopy(candidate.get("selection_trace") or []),
                    "selected_testbench_source": candidate.get("selected_testbench_source"),
                    "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
                    "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
                    "contract_validation_summary": deepcopy(candidate.get("contract_validation_summary") or {}),
                    "contract_validation_statuses": deepcopy(candidate.get("contract_validation_statuses") or {}),
                    "contract_binding_modes": deepcopy(candidate.get("contract_binding_modes") or {}),
                    "contract_scopes": deepcopy(candidate.get("contract_scopes") or {}),
                    "contract_sources": deepcopy(candidate.get("contract_sources") or {}),
                    "contract_requires_confirmation": bool(candidate.get("contract_requires_confirmation")),
                    "contract_requires_user_input": bool(candidate.get("contract_requires_user_input")),
                    "semantic_validation_statuses": deepcopy(candidate.get("semantic_validation_statuses") or {}),
                    "semantic_classes": deepcopy(candidate.get("semantic_classes") or {}),
                    "semantic_scopes": deepcopy(candidate.get("semantic_scopes") or {}),
                    "semantic_requires_confirmation": bool(candidate.get("semantic_requires_confirmation")),
                    "semantic_requires_user_input": bool(candidate.get("semantic_requires_user_input")),
                    "authored_content_referent_summary": deepcopy(candidate.get("authored_content_referent_summary") or {}),
                    "referent_origins": deepcopy(candidate.get("referent_origins") or {}),
                    "referent_scopes": deepcopy(candidate.get("referent_scopes") or {}),
                    "referent_surface_refs": deepcopy(candidate.get("referent_surface_refs") or {}),
                    "referent_reuse_modes": deepcopy(candidate.get("referent_reuse_modes") or {}),
                    "referent_stabilities": deepcopy(candidate.get("referent_stabilities") or {}),
                    "referent_requires_confirmation": bool(candidate.get("referent_requires_confirmation")),
                    "referent_requires_user_input": bool(candidate.get("referent_requires_user_input")),
                    "translation_mode": candidate.get("translation_mode"),
                    "writes_user_assets": bool(candidate.get("writes_user_assets")),
                    "overrides_existing_test_assets": bool(candidate.get("overrides_existing_test_assets")),
                    "proof_strength": candidate.get("proof_strength"),
                    "proof_source": candidate.get("proof_source"),
                    "gap_codes": list(candidate.get("gap_codes") or []),
                    "gap_families": list(candidate.get("gap_families") or []),
                    "blocked_gap_codes": list(candidate.get("blocked_gap_codes") or []),
                    "confirmation_gap_codes": list(candidate.get("confirmation_gap_codes") or []),
                    "blocked_gap_families": list(candidate.get("blocked_gap_families") or []),
                    "confirmation_gap_families": list(candidate.get("confirmation_gap_families") or []),
                    "requires_input_gap_families": list(candidate.get("requires_input_gap_families") or []),
                    "interface_path_refs": list(candidate.get("interface_path_refs") or []),
                    "bd_topology_refs": list(candidate.get("bd_topology_refs") or []),
                    "alignment_strategy": candidate.get("alignment_strategy"),
                    "alignment_confidence": candidate.get("alignment_confidence"),
                    "target_alignment": candidate.get("target_alignment"),
                    "matched_target_refs": list(candidate.get("matched_target_refs") or []),
                    "contract_validation_refs": list(candidate.get("contract_validation_refs") or []),
                    "contract_validation_basis_refs": list(candidate.get("contract_validation_basis_refs") or []),
                    "contract_validation_gap_codes": list(candidate.get("contract_validation_gap_codes") or []),
                    "contract_gap_families": list(candidate.get("contract_gap_families") or []),
                    "semantic_validation_basis_refs": list(candidate.get("semantic_validation_basis_refs") or []),
                    "semantic_gap_codes": list(candidate.get("semantic_gap_codes") or []),
                    "semantic_gap_families": list(candidate.get("semantic_gap_families") or []),
                    "referent_refs": list(candidate.get("referent_refs") or []),
                    "referent_basis_refs": list(candidate.get("referent_basis_refs") or []),
                    "referent_gap_codes": list(candidate.get("referent_gap_codes") or []),
                    "referent_gap_families": list(candidate.get("referent_gap_families") or []),
                    "blocked_contract_gap_codes": list(candidate.get("blocked_contract_gap_codes") or []),
                    "confirmation_contract_gap_codes": list(candidate.get("confirmation_contract_gap_codes") or []),
                    "requires_input_contract_gap_codes": list(candidate.get("requires_input_contract_gap_codes") or []),
                    "blocked_contract_kinds": list(candidate.get("blocked_contract_kinds") or []),
                    "confirmation_contract_kinds": list(candidate.get("confirmation_contract_kinds") or []),
                    "requires_input_contract_kinds": list(candidate.get("requires_input_contract_kinds") or []),
                    "contract_selection_trace": list(candidate.get("contract_selection_trace") or []),
                    "blocked_semantic_gap_codes": list(candidate.get("blocked_semantic_gap_codes") or []),
                    "confirmation_semantic_gap_codes": list(candidate.get("confirmation_semantic_gap_codes") or []),
                    "requires_input_semantic_gap_codes": list(candidate.get("requires_input_semantic_gap_codes") or []),
                    "blocked_semantic_kinds": list(candidate.get("blocked_semantic_kinds") or []),
                    "confirmation_semantic_kinds": list(candidate.get("confirmation_semantic_kinds") or []),
                    "requires_input_semantic_kinds": list(candidate.get("requires_input_semantic_kinds") or []),
                    "semantic_selection_trace": list(candidate.get("semantic_selection_trace") or []),
                    "blocked_referent_gap_codes": list(candidate.get("blocked_referent_gap_codes") or []),
                    "confirmation_referent_gap_codes": list(candidate.get("confirmation_referent_gap_codes") or []),
                    "requires_input_referent_gap_codes": list(candidate.get("requires_input_referent_gap_codes") or []),
                    "blocked_referent_kinds": list(candidate.get("blocked_referent_kinds") or []),
                    "confirmation_referent_kinds": list(candidate.get("confirmation_referent_kinds") or []),
                    "requires_input_referent_kinds": list(candidate.get("requires_input_referent_kinds") or []),
                    "referent_selection_trace": list(candidate.get("referent_selection_trace") or []),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "simulation_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _generate_design_block_design_to_simulation_revalidation_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        transition_policy: StructuredObject,
        transition_ref: str,
        transition_config: StructuredObject,
        trigger_delta: StructuredObject,
        trigger_delta_ids: list[str],
        target_bd_name: str | None,
        target_bd_region: str | None,
        managed_scope_proof: list[str],
        candidate: StructuredObject,
        coverage_requirements: StructuredObject,
    ) -> StructuredObject:
        payload: StructuredObject = {
            "draft_method_name": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "stability": "draft_internal",
            "spec": dict(candidate.get("spec") or {}),
            "cross_domain_provenance": {
                "transition_id": transition_policy.get("transition_id"),
                "policy_ref": transition_ref,
                "source_iteration_id": iteration.iteration_id,
                "trigger_kind": "design_delta",
                "trigger_delta_id": trigger_delta.get("delta_id"),
                "trigger_delta_ids": list(trigger_delta_ids),
                "follow_up_class": str(
                    transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
                ),
                "target_bd_name": target_bd_name,
                "target_bd_region": target_bd_region,
                "managed_scope_proof": list(managed_scope_proof),
                "coverage_scope": candidate.get("coverage_scope"),
                "coverage_assessment_ref": candidate.get("coverage_assessment_ref"),
                "used_testbench_ref": candidate.get("used_testbench_ref"),
                "expected_behavior_ref": candidate.get("expected_behavior_ref"),
                "stimulus_mapping_ref": candidate.get("stimulus_mapping_ref"),
                "oracle_contract_validation_ref": candidate.get("oracle_contract_validation_ref"),
                "stimulus_contract_validation_ref": candidate.get("stimulus_contract_validation_ref"),
                "oracle_referent_ref": candidate.get("oracle_referent_ref"),
                "stimulus_referent_ref": candidate.get("stimulus_referent_ref"),
                "oracle_semantic_class": candidate.get("oracle_semantic_class"),
                "oracle_observation_scope": candidate.get("oracle_observation_scope"),
                "oracle_strictness": candidate.get("oracle_strictness"),
                "stimulus_semantic_class": candidate.get("stimulus_semantic_class"),
                "stimulus_drive_scope": candidate.get("stimulus_drive_scope"),
                "stimulus_determinism": candidate.get("stimulus_determinism"),
                "simulation_context_inventory_ref": candidate.get("simulation_context_inventory_ref"),
                "coverage_inventory_ref": candidate.get("coverage_inventory_ref"),
                "coverage_proof_refs": list(candidate.get("coverage_proof_refs") or []),
                "last_post_design_simulation_ref": candidate.get("last_post_design_simulation_ref"),
                "post_design_functional_policy_ref": candidate.get("post_design_functional_policy_ref"),
                "coverage_source_priority": candidate.get("coverage_source_priority"),
                "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
                "proof_candidate_count": candidate.get("proof_candidate_count"),
                "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
                "selection_trace": deepcopy(candidate.get("selection_trace") or []),
                "selected_testbench_source": candidate.get("selected_testbench_source"),
                "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
                "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
                "contract_validation_summary": deepcopy(candidate.get("contract_validation_summary") or {}),
                "contract_validation_statuses": deepcopy(candidate.get("contract_validation_statuses") or {}),
                "contract_binding_modes": deepcopy(candidate.get("contract_binding_modes") or {}),
                "contract_scopes": deepcopy(candidate.get("contract_scopes") or {}),
                "contract_sources": deepcopy(candidate.get("contract_sources") or {}),
                "contract_requires_confirmation": bool(candidate.get("contract_requires_confirmation")),
                "contract_requires_user_input": bool(candidate.get("contract_requires_user_input")),
                "semantic_validation_statuses": deepcopy(candidate.get("semantic_validation_statuses") or {}),
                "semantic_classes": deepcopy(candidate.get("semantic_classes") or {}),
                "semantic_scopes": deepcopy(candidate.get("semantic_scopes") or {}),
                "semantic_requires_confirmation": bool(candidate.get("semantic_requires_confirmation")),
                "semantic_requires_user_input": bool(candidate.get("semantic_requires_user_input")),
                "authored_content_referent_summary": deepcopy(candidate.get("authored_content_referent_summary") or {}),
                "referent_origins": deepcopy(candidate.get("referent_origins") or {}),
                "referent_scopes": deepcopy(candidate.get("referent_scopes") or {}),
                "referent_surface_refs": deepcopy(candidate.get("referent_surface_refs") or {}),
                "referent_reuse_modes": deepcopy(candidate.get("referent_reuse_modes") or {}),
                "referent_stabilities": deepcopy(candidate.get("referent_stabilities") or {}),
                "referent_requires_confirmation": bool(candidate.get("referent_requires_confirmation")),
                "referent_requires_user_input": bool(candidate.get("referent_requires_user_input")),
                "candidate_source": candidate.get("candidate_source"),
                "candidate_generation": dict(candidate.get("candidate_generation") or {}),
                "translation_mode": candidate.get("translation_mode"),
                "writes_user_assets": bool(candidate.get("writes_user_assets")),
                "overrides_existing_test_assets": bool(candidate.get("overrides_existing_test_assets")),
                "proof_strength": candidate.get("proof_strength"),
                "proof_source": candidate.get("proof_source"),
                "gap_codes": list(candidate.get("gap_codes") or []),
                "gap_families": list(candidate.get("gap_families") or []),
                "blocked_gap_codes": list(candidate.get("blocked_gap_codes") or []),
                "confirmation_gap_codes": list(candidate.get("confirmation_gap_codes") or []),
                "blocked_gap_families": list(candidate.get("blocked_gap_families") or []),
                "confirmation_gap_families": list(candidate.get("confirmation_gap_families") or []),
                "requires_input_gap_families": list(candidate.get("requires_input_gap_families") or []),
                "interface_path_refs": list(candidate.get("interface_path_refs") or []),
                "bd_topology_refs": list(candidate.get("bd_topology_refs") or []),
                "alignment_strategy": candidate.get("alignment_strategy"),
                "alignment_confidence": candidate.get("alignment_confidence"),
                "target_alignment": candidate.get("target_alignment"),
                "matched_target_refs": list(candidate.get("matched_target_refs") or []),
                "candidate_testbench_count": candidate.get("candidate_testbench_count"),
                "oracle_hints": deepcopy(candidate.get("oracle_hints") or []),
                "stimulus_hints": deepcopy(candidate.get("stimulus_hints") or []),
                "coverage_gap_analysis": dict(candidate.get("coverage_gap_analysis") or {}),
                "target_alignment_hints": dict(candidate.get("target_alignment_hints") or {}),
                "contract_validation_refs": list(candidate.get("contract_validation_refs") or []),
                "contract_validation_basis_refs": list(candidate.get("contract_validation_basis_refs") or []),
                "contract_validation_gap_codes": list(candidate.get("contract_validation_gap_codes") or []),
                "contract_gap_families": list(candidate.get("contract_gap_families") or []),
                "semantic_validation_basis_refs": list(candidate.get("semantic_validation_basis_refs") or []),
                "semantic_gap_codes": list(candidate.get("semantic_gap_codes") or []),
                "semantic_gap_families": list(candidate.get("semantic_gap_families") or []),
                "referent_refs": list(candidate.get("referent_refs") or []),
                "referent_basis_refs": list(candidate.get("referent_basis_refs") or []),
                "referent_gap_codes": list(candidate.get("referent_gap_codes") or []),
                "referent_gap_families": list(candidate.get("referent_gap_families") or []),
                "blocked_contract_gap_codes": list(candidate.get("blocked_contract_gap_codes") or []),
                "confirmation_contract_gap_codes": list(candidate.get("confirmation_contract_gap_codes") or []),
                "requires_input_contract_gap_codes": list(candidate.get("requires_input_contract_gap_codes") or []),
                "blocked_contract_kinds": list(candidate.get("blocked_contract_kinds") or []),
                "confirmation_contract_kinds": list(candidate.get("confirmation_contract_kinds") or []),
                "requires_input_contract_kinds": list(candidate.get("requires_input_contract_kinds") or []),
                "contract_selection_trace": list(candidate.get("contract_selection_trace") or []),
                "blocked_semantic_gap_codes": list(candidate.get("blocked_semantic_gap_codes") or []),
                "confirmation_semantic_gap_codes": list(candidate.get("confirmation_semantic_gap_codes") or []),
                "requires_input_semantic_gap_codes": list(candidate.get("requires_input_semantic_gap_codes") or []),
                "blocked_semantic_kinds": list(candidate.get("blocked_semantic_kinds") or []),
                "confirmation_semantic_kinds": list(candidate.get("confirmation_semantic_kinds") or []),
                "requires_input_semantic_kinds": list(candidate.get("requires_input_semantic_kinds") or []),
                "semantic_selection_trace": list(candidate.get("semantic_selection_trace") or []),
                "blocked_referent_gap_codes": list(candidate.get("blocked_referent_gap_codes") or []),
                "confirmation_referent_gap_codes": list(candidate.get("confirmation_referent_gap_codes") or []),
                "requires_input_referent_gap_codes": list(candidate.get("requires_input_referent_gap_codes") or []),
                "blocked_referent_kinds": list(candidate.get("blocked_referent_kinds") or []),
                "confirmation_referent_kinds": list(candidate.get("confirmation_referent_kinds") or []),
                "requires_input_referent_kinds": list(candidate.get("requires_input_referent_kinds") or []),
                "referent_selection_trace": list(candidate.get("referent_selection_trace") or []),
                "coverage_requirements": deepcopy(coverage_requirements),
            },
        }
        risk_level = str(candidate.get("risk_level") or transition_config.get("generated_risk_level") or "L2")
        policy_auto_execute = dict(transition_policy.get("auto_execute_when") or {})
        policy_max_risk = str(policy_auto_execute.get("max_risk_level") or "L1")
        auto_execute_rank = min(self._auto_execute_risk_rank(record.context), self._risk_rank(policy_max_risk))
        requires_confirmation = self._risk_rank(risk_level) > auto_execute_rank
        summary = str(
            candidate.get("summary")
            or transition_config.get("summary")
            or (
                "Auto-generated post-design functional revalidation after design-block-design change "
                f"for {target_bd_region or target_bd_name or 'the managed BD target'} using existing simulation assets."
            )
        )
        input_refs = list(
            dict.fromkeys(
                [
                    item
                    for item in [
                        *trigger_delta_ids,
                        transition_ref,
                        str(candidate.get("used_testbench_ref") or "").strip() or None,
                        str(candidate.get("expected_behavior_ref") or "").strip() or None,
                        str(candidate.get("stimulus_mapping_ref") or "").strip() or None,
                        str(candidate.get("coverage_assessment_ref") or "").strip() or None,
                        str(candidate.get("simulation_context_inventory_ref") or "").strip() or None,
                        str(candidate.get("coverage_inventory_ref") or "").strip() or None,
                        *[
                            str(item).strip()
                            for item in candidate.get("coverage_proof_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("contract_validation_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("contract_validation_basis_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("referent_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        *[
                            str(item).strip()
                            for item in candidate.get("referent_basis_refs", [])
                            if isinstance(item, str) and str(item).strip()
                        ],
                        str(candidate.get("last_post_design_simulation_ref") or "").strip() or None,
                        str(candidate.get("post_design_functional_policy_ref") or "").strip() or None,
                        *[
                            str(item.get("ref")).strip()
                            for item in candidate.get("oracle_hints", [])
                            if isinstance(item, dict)
                            and isinstance(item.get("ref"), str)
                            and str(item.get("ref")).strip()
                        ],
                        *[
                            str(item.get("ref")).strip()
                            for item in candidate.get("stimulus_hints", [])
                            if isinstance(item, dict)
                            and isinstance(item.get("ref"), str)
                            and str(item.get("ref")).strip()
                        ],
                        *record.context.delta_refs,
                        *record.context.evidence_refs,
                    ]
                    if isinstance(item, str) and item
                ]
            )
        )
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_design_bd_to_sim_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(transition_policy.get("action_type") or "draft_intent_run_simulation"),
            "target_domain": "simulation",
            "input_refs": input_refs,
            "design_delta_preview": [
                {
                    "preview_type": "operational_delta",
                    "source_domain": "design_block_design",
                    "target_domain": "simulation",
                    "change_type": "revalidate",
                    "summary": (
                        "Re-run existing integration or system functional validation after the managed block-design "
                        "change without creating or overwriting user-owned simulation assets."
                    ),
                    "trigger_kind": "design_delta",
                    "follow_up_class": str(
                        transition_policy.get("follow_up_class") or "post_design_functional_revalidation"
                    ),
                    "trigger_delta_id": trigger_delta.get("delta_id"),
                    "trigger_delta_ids": list(trigger_delta_ids),
                    "target_bd_name": target_bd_name,
                    "target_bd_region": target_bd_region,
                    "coverage_scope": candidate.get("coverage_scope"),
                    "coverage_assessment_ref": candidate.get("coverage_assessment_ref"),
                    "used_testbench_ref": candidate.get("used_testbench_ref"),
                    "expected_behavior_ref": candidate.get("expected_behavior_ref"),
                    "stimulus_mapping_ref": candidate.get("stimulus_mapping_ref"),
                    "oracle_contract_validation_ref": candidate.get("oracle_contract_validation_ref"),
                    "stimulus_contract_validation_ref": candidate.get("stimulus_contract_validation_ref"),
                    "oracle_referent_ref": candidate.get("oracle_referent_ref"),
                    "stimulus_referent_ref": candidate.get("stimulus_referent_ref"),
                    "oracle_semantic_class": candidate.get("oracle_semantic_class"),
                    "oracle_observation_scope": candidate.get("oracle_observation_scope"),
                    "oracle_strictness": candidate.get("oracle_strictness"),
                    "stimulus_semantic_class": candidate.get("stimulus_semantic_class"),
                    "stimulus_drive_scope": candidate.get("stimulus_drive_scope"),
                    "stimulus_determinism": candidate.get("stimulus_determinism"),
                    "simulation_context_inventory_ref": candidate.get("simulation_context_inventory_ref"),
                    "coverage_inventory_ref": candidate.get("coverage_inventory_ref"),
                    "coverage_proof_refs": list(candidate.get("coverage_proof_refs") or []),
                    "last_post_design_simulation_ref": candidate.get("last_post_design_simulation_ref"),
                    "post_design_functional_policy_ref": candidate.get("post_design_functional_policy_ref"),
                    "coverage_source_priority": candidate.get("coverage_source_priority"),
                    "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
                    "proof_candidate_count": candidate.get("proof_candidate_count"),
                    "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
                    "selection_trace": deepcopy(candidate.get("selection_trace") or []),
                    "selected_testbench_source": candidate.get("selected_testbench_source"),
                    "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
                    "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
                    "contract_validation_summary": deepcopy(candidate.get("contract_validation_summary") or {}),
                    "contract_validation_statuses": deepcopy(candidate.get("contract_validation_statuses") or {}),
                    "contract_binding_modes": deepcopy(candidate.get("contract_binding_modes") or {}),
                    "contract_scopes": deepcopy(candidate.get("contract_scopes") or {}),
                    "contract_sources": deepcopy(candidate.get("contract_sources") or {}),
                    "contract_requires_confirmation": bool(candidate.get("contract_requires_confirmation")),
                    "contract_requires_user_input": bool(candidate.get("contract_requires_user_input")),
                    "semantic_validation_statuses": deepcopy(candidate.get("semantic_validation_statuses") or {}),
                    "semantic_classes": deepcopy(candidate.get("semantic_classes") or {}),
                    "semantic_scopes": deepcopy(candidate.get("semantic_scopes") or {}),
                    "semantic_requires_confirmation": bool(candidate.get("semantic_requires_confirmation")),
                    "semantic_requires_user_input": bool(candidate.get("semantic_requires_user_input")),
                    "authored_content_referent_summary": deepcopy(candidate.get("authored_content_referent_summary") or {}),
                    "referent_origins": deepcopy(candidate.get("referent_origins") or {}),
                    "referent_scopes": deepcopy(candidate.get("referent_scopes") or {}),
                    "referent_surface_refs": deepcopy(candidate.get("referent_surface_refs") or {}),
                    "referent_reuse_modes": deepcopy(candidate.get("referent_reuse_modes") or {}),
                    "referent_stabilities": deepcopy(candidate.get("referent_stabilities") or {}),
                    "referent_requires_confirmation": bool(candidate.get("referent_requires_confirmation")),
                    "referent_requires_user_input": bool(candidate.get("referent_requires_user_input")),
                    "translation_mode": candidate.get("translation_mode"),
                    "writes_user_assets": bool(candidate.get("writes_user_assets")),
                    "overrides_existing_test_assets": bool(candidate.get("overrides_existing_test_assets")),
                    "proof_strength": candidate.get("proof_strength"),
                    "proof_source": candidate.get("proof_source"),
                    "gap_codes": list(candidate.get("gap_codes") or []),
                    "gap_families": list(candidate.get("gap_families") or []),
                    "blocked_gap_codes": list(candidate.get("blocked_gap_codes") or []),
                    "confirmation_gap_codes": list(candidate.get("confirmation_gap_codes") or []),
                    "blocked_gap_families": list(candidate.get("blocked_gap_families") or []),
                    "confirmation_gap_families": list(candidate.get("confirmation_gap_families") or []),
                    "requires_input_gap_families": list(candidate.get("requires_input_gap_families") or []),
                    "interface_path_refs": list(candidate.get("interface_path_refs") or []),
                    "bd_topology_refs": list(candidate.get("bd_topology_refs") or []),
                    "alignment_strategy": candidate.get("alignment_strategy"),
                    "alignment_confidence": candidate.get("alignment_confidence"),
                    "target_alignment": candidate.get("target_alignment"),
                    "matched_target_refs": list(candidate.get("matched_target_refs") or []),
                    "candidate_testbench_count": candidate.get("candidate_testbench_count"),
                    "contract_validation_refs": list(candidate.get("contract_validation_refs") or []),
                    "contract_validation_basis_refs": list(candidate.get("contract_validation_basis_refs") or []),
                    "contract_validation_gap_codes": list(candidate.get("contract_validation_gap_codes") or []),
                    "contract_gap_families": list(candidate.get("contract_gap_families") or []),
                    "semantic_validation_basis_refs": list(candidate.get("semantic_validation_basis_refs") or []),
                    "semantic_gap_codes": list(candidate.get("semantic_gap_codes") or []),
                    "semantic_gap_families": list(candidate.get("semantic_gap_families") or []),
                    "referent_refs": list(candidate.get("referent_refs") or []),
                    "referent_basis_refs": list(candidate.get("referent_basis_refs") or []),
                    "referent_gap_codes": list(candidate.get("referent_gap_codes") or []),
                    "referent_gap_families": list(candidate.get("referent_gap_families") or []),
                    "blocked_contract_gap_codes": list(candidate.get("blocked_contract_gap_codes") or []),
                    "confirmation_contract_gap_codes": list(candidate.get("confirmation_contract_gap_codes") or []),
                    "requires_input_contract_gap_codes": list(candidate.get("requires_input_contract_gap_codes") or []),
                    "blocked_contract_kinds": list(candidate.get("blocked_contract_kinds") or []),
                    "confirmation_contract_kinds": list(candidate.get("confirmation_contract_kinds") or []),
                    "requires_input_contract_kinds": list(candidate.get("requires_input_contract_kinds") or []),
                    "contract_selection_trace": list(candidate.get("contract_selection_trace") or []),
                    "blocked_semantic_gap_codes": list(candidate.get("blocked_semantic_gap_codes") or []),
                    "confirmation_semantic_gap_codes": list(candidate.get("confirmation_semantic_gap_codes") or []),
                    "requires_input_semantic_gap_codes": list(candidate.get("requires_input_semantic_gap_codes") or []),
                    "blocked_semantic_kinds": list(candidate.get("blocked_semantic_kinds") or []),
                    "confirmation_semantic_kinds": list(candidate.get("confirmation_semantic_kinds") or []),
                    "requires_input_semantic_kinds": list(candidate.get("requires_input_semantic_kinds") or []),
                    "semantic_selection_trace": list(candidate.get("semantic_selection_trace") or []),
                    "blocked_referent_gap_codes": list(candidate.get("blocked_referent_gap_codes") or []),
                    "confirmation_referent_gap_codes": list(candidate.get("confirmation_referent_gap_codes") or []),
                    "requires_input_referent_gap_codes": list(candidate.get("requires_input_referent_gap_codes") or []),
                    "blocked_referent_kinds": list(candidate.get("blocked_referent_kinds") or []),
                    "confirmation_referent_kinds": list(candidate.get("confirmation_referent_kinds") or []),
                    "requires_input_referent_kinds": list(candidate.get("requires_input_referent_kinds") or []),
                    "referent_selection_trace": list(candidate.get("referent_selection_trace") or []),
                    "policy_ref": transition_ref,
                    "risk_level": risk_level,
                }
            ],
            "expected_outputs": list(
                transition_policy.get("expected_outputs")
                or ["design_deltas", "evidence_bundles", "simulation_artifacts"]
            ),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _coerce_design_ip_transition_candidates(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_design_ip_transition_candidate(item, index=index)
            if candidate is None:
                continue
            candidate_id = str(candidate.get("candidate_id") or f"design_ip_candidate_{index + 1}")
            if candidate_id in seen_ids:
                continue
            seen_ids.add(candidate_id)
            entries.append(candidate)
        return entries

    def _normalize_design_ip_transition_candidate(self, value: Any, *, index: int) -> StructuredObject | None:
        if not isinstance(value, dict):
            return None
        spec = value.get("spec")
        if not isinstance(spec, dict):
            spec = {
                key: deepcopy(value[key])
                for key in (
                    "ip_name",
                    "module_name",
                    "description",
                    "parameters",
                    "ports",
                    "body_lines",
                    "language",
                    "vendor",
                    "library",
                    "version",
                    "display_name",
                    "include_clock",
                    "include_reset",
                    "clock_name",
                    "reset_name",
                    "reset_active_low",
                )
                if key in value
            }
        ip_name = spec.get("ip_name")
        module_name = spec.get("module_name")
        description = spec.get("description")
        if not all(isinstance(item, str) and item.strip() for item in (ip_name, module_name, description)):
            return None
        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"design_ip_candidate_{index + 1}"),
            "target_ip": str(value.get("target_ip") or ip_name).strip(),
            "spec": spec,
            "change_scope": str(value.get("change_scope") or "parameter_or_wrapper_only"),
            "ai_managed": bool(value.get("ai_managed", False)),
            "user_owned_target": bool(value.get("user_owned_target", False)),
            "affects_external_interface": bool(value.get("affects_external_interface", False)),
            "managed_scope_proof": [
                str(item).strip()
                for item in value.get("managed_scope_proof", [])
                if isinstance(item, str) and str(item).strip()
            ],
            "supported_trigger_kinds": [
                str(item).strip()
                for item in value.get("supported_trigger_kinds", [])
                if isinstance(item, str) and str(item).strip()
            ],
        }
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        return candidate

    def _coerce_design_block_design_transition_candidates(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_design_block_design_transition_candidate(item, index=index)
            if candidate is None:
                continue
            candidate_id = str(candidate.get("candidate_id") or f"design_block_candidate_{index + 1}")
            if candidate_id in seen_ids:
                continue
            seen_ids.add(candidate_id)
            entries.append(candidate)
        return entries

    def _normalize_design_block_design_transition_candidate(
        self,
        value: Any,
        *,
        index: int,
    ) -> StructuredObject | None:
        if not isinstance(value, dict):
            return None
        spec = value.get("spec")
        if not isinstance(spec, dict):
            spec = {
                key: deepcopy(value[key])
                for key in (
                    "bd_name",
                    "ip_instances",
                    "interface_connections",
                    "net_connections",
                    "assign_addresses",
                    "generate_wrapper",
                )
                if key in value
            }
        bd_name = spec.get("bd_name")
        ip_instances = spec.get("ip_instances")
        if not isinstance(bd_name, str) or not bd_name.strip():
            return None
        if not isinstance(ip_instances, list) or not ip_instances:
            return None
        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"design_block_candidate_{index + 1}"),
            "target_bd_region": str(value.get("target_bd_region") or value.get("target_bd") or bd_name).strip(),
            "spec": spec,
            "change_scope": str(value.get("change_scope") or "internal_connection_or_param_only"),
            "ai_managed": bool(value.get("ai_managed", False)),
            "user_owned_target": bool(value.get("user_owned_target", False)),
            "affects_external_interface": bool(value.get("affects_external_interface", False)),
            "adds_external_ports": bool(value.get("adds_external_ports", False)),
            "modifies_address_map": bool(value.get("modifies_address_map", False)),
            "touches_clock_tree": bool(value.get("touches_clock_tree", False)),
            "touches_system_topology": bool(value.get("touches_system_topology", False)),
            "managed_scope_proof": [
                str(item).strip()
                for item in value.get("managed_scope_proof", [])
                if isinstance(item, str) and str(item).strip()
            ],
            "supported_trigger_kinds": [
                str(item).strip()
                for item in value.get("supported_trigger_kinds", [])
                if isinstance(item, str) and str(item).strip()
            ],
        }
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        return candidate

    def _coerce_simulation_transition_candidates(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_simulation_transition_candidate(item, index=index)
            if candidate is None:
                continue
            candidate_id = str(candidate.get("candidate_id") or f"simulation_candidate_{index + 1}")
            if candidate_id in seen_ids:
                continue
            seen_ids.add(candidate_id)
            entries.append(candidate)
        return entries

    def _normalize_simulation_transition_candidate(
        self,
        value: Any,
        *,
        index: int,
    ) -> StructuredObject | None:
        if not isinstance(value, dict):
            return None
        spec = value.get("spec")
        if not isinstance(spec, dict):
            spec = {
                key: deepcopy(value[key])
                for key in (
                    "simulation_top",
                    "testbench_path_or_name",
                    "runtime",
                    "mode",
                    "signals",
                    "waveform",
                    "assertion_focus",
                )
                if key in value
            }
        simulation_top = spec.get("simulation_top")
        testbench_path_or_name = spec.get("testbench_path_or_name")
        if not isinstance(simulation_top, str) or not simulation_top.strip():
            return None
        if not isinstance(testbench_path_or_name, str) or not testbench_path_or_name.strip():
            return None
        capture_signal_map = [
            str(item).strip()
            for item in value.get("capture_signal_map", [])
            if isinstance(item, str) and str(item).strip()
        ]
        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"simulation_candidate_{index + 1}"),
            "spec": spec,
            "translation_mode": str(value.get("translation_mode") or "rerun_existing_test"),
            "capture_signal_map": capture_signal_map,
            "expected_behavior_summary": str(value.get("expected_behavior_summary")).strip()
            if isinstance(value.get("expected_behavior_summary"), str) and str(value.get("expected_behavior_summary")).strip()
            else None,
            "writes_user_assets": bool(value.get("writes_user_assets", False)),
            "overrides_existing_test_assets": bool(value.get("overrides_existing_test_assets", False)),
            "supported_trigger_kinds": [
                str(item).strip()
                for item in value.get("supported_trigger_kinds", [])
                if isinstance(item, str) and str(item).strip()
            ],
        }
        for key in (
            "follow_up_class",
            "coverage_scope",
            "coverage_assessment_ref",
            "expected_behavior_ref",
            "stimulus_mapping_ref",
            "oracle_contract_validation_ref",
            "stimulus_contract_validation_ref",
            "oracle_referent_ref",
            "stimulus_referent_ref",
            "used_testbench_ref",
            "simulation_context_inventory_ref",
            "coverage_inventory_ref",
            "last_post_design_simulation_ref",
            "post_design_functional_policy_ref",
            "coverage_source_priority",
            "proof_strength",
            "proof_source",
            "target_alignment_confidence",
            "alignment_strategy",
            "alignment_confidence",
        ):
            if key in value and value.get(key) is not None:
                candidate[key] = deepcopy(value.get(key))
        for key in (
            "coverage_proof_refs",
            "target_object_refs",
            "block_design_refs",
            "functional_surface_refs",
            "interface_surface_refs",
            "interface_path_refs",
            "bd_topology_refs",
            "oracle_refs",
            "stimulus_refs",
            "contract_validation_refs",
            "referent_refs",
            "gap_codes",
            "gap_families",
            "recommended_confirmation_gap_codes",
            "recommended_blocked_gap_codes",
            "matched_target_refs",
            "supported_trigger_kinds",
        ):
            values = self._coerce_string_list(value.get(key))
            if values:
                candidate[key] = values
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        if "alignment_confidence" not in candidate and candidate.get("target_alignment_confidence") is not None:
            candidate["alignment_confidence"] = deepcopy(candidate.get("target_alignment_confidence"))
        return candidate

    def _coerce_ila_transition_candidates(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_ila_transition_candidate(item, index=index)
            if candidate is None:
                continue
            candidate_id = str(candidate.get("candidate_id") or f"ila_candidate_{index + 1}")
            if candidate_id in seen_ids:
                continue
            seen_ids.add(candidate_id)
            entries.append(candidate)
        return entries

    def _normalize_ila_transition_candidate(
        self,
        value: Any,
        *,
        index: int,
    ) -> StructuredObject | None:
        if not isinstance(value, dict):
            return None
        spec = value.get("spec")
        if not isinstance(spec, dict):
            spec = {
                key: deepcopy(value[key])
                for key in (
                    "hw_server_url",
                    "hw_target_substring",
                    "device_part",
                    "jobs",
                    "program_after_build",
                    "top_name",
                    "ila_core_name",
                    "ila_instance_name",
                    "counter_width",
                    "sample_depth",
                    "clock_source",
                    "manifest_name",
                    "analysis_focus",
                    "clock_domain",
                    "path_group",
                )
                if key in value
            }
        hw_server_url = spec.get("hw_server_url")
        if not isinstance(hw_server_url, str) or not hw_server_url.strip():
            return None
        probe_mapping = [
            str(item).strip()
            for item in value.get("probe_mapping", [])
            if isinstance(item, str) and str(item).strip()
        ]
        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"ila_candidate_{index + 1}"),
            "spec": spec,
            "translation_mode": str(value.get("translation_mode") or "reuse_existing_capture_config"),
            "probe_mapping": probe_mapping,
            "runtime_symptom_summary": str(value.get("runtime_symptom_summary")).strip()
            if isinstance(value.get("runtime_symptom_summary"), str) and str(value.get("runtime_symptom_summary")).strip()
            else None,
            "reuse_existing_capture_config": bool(value.get("reuse_existing_capture_config", False)),
            "reuse_existing_ila_setup": bool(value.get("reuse_existing_ila_setup", False)),
            "writes_debug_assets": bool(value.get("writes_debug_assets", False)),
            "reconfigures_existing_capture": bool(value.get("reconfigures_existing_capture", False)),
            "supported_trigger_kinds": [
                str(item).strip()
                for item in value.get("supported_trigger_kinds", [])
                if isinstance(item, str) and str(item).strip()
            ],
        }
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        return candidate

    def _select_timing_to_design_ip_candidate(
        self,
        transition_config: StructuredObject,
        *,
        hotspot_ip: str | None,
        trigger_kind: str,
        task_result: StructuredObject | None = None,
    ) -> StructuredObject:
        auto_payload = self._resolve_timing_follow_up_payload(task_result, "timing_to_design_ip")
        auto_candidates = self._coerce_design_ip_transition_candidates(
            auto_payload.get("design_ip_candidates") if isinstance(auto_payload, dict) else None
        )
        auto_candidates = self._filter_candidates_by_trigger_kind(auto_candidates, trigger_kind)
        auto_selection = self._select_timing_design_ip_candidate_pool(
            auto_candidates,
            hotspot_ip=hotspot_ip,
            missing_field="data.timing_to_design_ip.design_ip_candidates",
        )
        if auto_selection["status"] == "selected":
            return {
                **auto_selection,
                "source": "adapter_generated",
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
            }

        manual_candidates = self._coerce_design_ip_transition_candidates(transition_config.get("design_ip_candidates"))
        manual_candidates = self._filter_candidates_by_trigger_kind(manual_candidates, trigger_kind)
        manual_selection = self._select_timing_design_ip_candidate_pool(
            manual_candidates,
            hotspot_ip=hotspot_ip,
            missing_field="request_data.cross_domain.timing_to_design_ip.design_ip_candidates",
        )
        if manual_selection["status"] == "selected":
            return {
                **manual_selection,
                "source": "request_config",
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
                "auto_candidate_status": auto_selection["status"],
            }
        if auto_candidates:
            return {
                **auto_selection,
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
            }
        return manual_selection

    def _select_ila_to_simulation_candidate(
        self,
        transition_config: StructuredObject,
        *,
        trigger_kind: str,
    ) -> StructuredObject:
        candidates = self._coerce_simulation_transition_candidates(transition_config.get("simulation_candidates"))
        if not candidates:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.ila_to_simulation.simulation_candidates"],
                "message": "Provide at least one simulation replay candidate for the translated ILA capture.",
            }
        normalized_trigger = trigger_kind.strip()
        matching = [
            candidate
            for candidate in candidates
            if not candidate.get("supported_trigger_kinds")
            or normalized_trigger in candidate.get("supported_trigger_kinds", [])
        ]
        if not matching:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.ila_to_simulation.simulation_candidates"],
                "message": "No simulation candidate matches the current ILA trigger kind. Provide a matching replay candidate.",
            }
        if len(matching) > 1:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.ila_to_simulation.simulation_candidates"],
                "message": "Multiple simulation replay candidates match the current ILA trigger. Narrow the workflow to one candidate.",
            }
        candidate = dict(matching[0])
        missing_fields: list[str] = []
        if not candidate.get("capture_signal_map"):
            missing_fields.append("request_data.cross_domain.ila_to_simulation.capture_signal_map")
        if not candidate.get("expected_behavior_summary"):
            missing_fields.append("request_data.cross_domain.ila_to_simulation.expected_behavior_summary")
        if missing_fields:
            return {
                "status": "requires_user_input",
                "missing_fields": missing_fields,
                "message": "Simulation replay requires a capture-to-simulation signal map and expected behavior summary.",
            }
        return {"status": "selected", "candidate": candidate}

    def _select_simulation_to_ila_candidate(
        self,
        context: WorkflowContext,
        transition_config: StructuredObject,
        *,
        trigger_kind: str,
    ) -> StructuredObject:
        candidates = self._coerce_ila_transition_candidates(transition_config.get("ila_debug_candidates"))
        if not candidates:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.simulation_to_ila_debug.ila_debug_candidates"],
                "message": "Provide at least one ILA follow-up candidate for the runtime symptom that needs hardware corroboration.",
            }
        normalized_trigger = trigger_kind.strip()
        matching = [
            candidate
            for candidate in candidates
            if not candidate.get("supported_trigger_kinds")
            or normalized_trigger in candidate.get("supported_trigger_kinds", [])
        ]
        if not matching:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.simulation_to_ila_debug.ila_debug_candidates"],
                "message": "No ILA follow-up candidate matches the current simulation trigger kind. Provide a matching candidate.",
            }
        if len(matching) > 1:
            return {
                "status": "requires_user_input",
                "missing_fields": ["request_data.cross_domain.simulation_to_ila_debug.ila_debug_candidates"],
                "message": "Multiple ILA follow-up candidates match the current simulation trigger. Narrow the workflow to one candidate.",
            }
        candidate = dict(matching[0])
        spec = dict(candidate.get("spec") or {})
        hardware_context = dict(context.hardware_context or {})
        missing_fields: list[str] = []
        if not candidate.get("probe_mapping"):
            missing_fields.append("request_data.cross_domain.simulation_to_ila_debug.probe_mapping")
        if not candidate.get("runtime_symptom_summary"):
            missing_fields.append("request_data.cross_domain.simulation_to_ila_debug.runtime_symptom_summary")
        hw_target_substring = spec.get("hw_target_substring")
        if not (isinstance(hw_target_substring, str) and hw_target_substring.strip()):
            fallback_target = (
                hardware_context.get("hw_target_substring")
                or hardware_context.get("target_substring")
                or hardware_context.get("target_id")
            )
            if isinstance(fallback_target, str) and fallback_target.strip():
                spec["hw_target_substring"] = fallback_target.strip()
            else:
                missing_fields.append("request_data.cross_domain.simulation_to_ila_debug.hw_target_substring")
        if missing_fields:
            return {
                "status": "requires_user_input",
                "missing_fields": missing_fields,
                "message": "ILA follow-up requires a hardware target plus runtime-symptom-to-probe mapping.",
            }
        candidate["spec"] = spec
        return {"status": "selected", "candidate": candidate}

    def _select_timing_to_design_block_design_candidate(
        self,
        transition_config: StructuredObject,
        *,
        hotspot_bd_region: str | None,
        trigger_kind: str,
        task_result: StructuredObject | None = None,
    ) -> StructuredObject:
        auto_payload = self._resolve_timing_follow_up_payload(task_result, "timing_to_design_block_design")
        auto_candidates = self._coerce_design_block_design_transition_candidates(
            auto_payload.get("design_block_design_candidates") if isinstance(auto_payload, dict) else None
        )
        auto_candidates = self._filter_candidates_by_trigger_kind(auto_candidates, trigger_kind)
        auto_selection = self._select_timing_design_block_candidate_pool(
            auto_candidates,
            hotspot_bd_region=hotspot_bd_region,
            missing_field="data.timing_to_design_block_design.design_block_design_candidates",
        )
        if auto_selection["status"] == "selected":
            return {
                **auto_selection,
                "source": "adapter_generated",
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
            }

        manual_candidates = self._coerce_design_block_design_transition_candidates(
            transition_config.get("design_block_design_candidates")
        )
        manual_candidates = self._filter_candidates_by_trigger_kind(manual_candidates, trigger_kind)
        manual_selection = self._select_timing_design_block_candidate_pool(
            manual_candidates,
            hotspot_bd_region=hotspot_bd_region,
            missing_field="request_data.cross_domain.timing_to_design_block_design.design_block_design_candidates",
        )
        if manual_selection["status"] == "selected":
            return {
                **manual_selection,
                "source": "request_config",
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
                "auto_candidate_status": auto_selection["status"],
            }
        if auto_candidates:
            return {
                **auto_selection,
                "candidate_generation": dict(auto_payload.get("candidate_generation") or {}) if isinstance(auto_payload, dict) else {},
            }
        return manual_selection

    def _resolve_timing_follow_up_payload(
        self,
        task_result: StructuredObject | None,
        key: str,
    ) -> StructuredObject | None:
        return self._resolve_task_data_payload(task_result, key)

    def _resolve_task_data_payload(
        self,
        task_result: StructuredObject | None,
        key: str,
    ) -> StructuredObject | None:
        if not isinstance(task_result, dict):
            return None
        outputs = task_result.get("outputs")
        data = outputs.get("data") if isinstance(outputs, dict) else None
        payload = data.get(key) if isinstance(data, dict) else None
        return dict(payload) if isinstance(payload, dict) else None

    def _post_design_block_design_simulation_candidate_target_refs(
        self,
        candidate: StructuredObject,
    ) -> list[str]:
        refs: list[str] = []
        for key in (
            "target_object_refs",
            "block_design_refs",
            "functional_surface_refs",
            "interface_surface_refs",
            "matched_target_refs",
        ):
            refs.extend(self._coerce_string_list(candidate.get(key)))
        target_alignment_hints = candidate.get("target_alignment_hints")
        if isinstance(target_alignment_hints, dict):
            for key in (
                "candidate_target_refs",
                "block_design_refs",
                "functional_surface_refs",
                "interface_surface_refs",
            ):
                refs.extend(self._coerce_string_list(target_alignment_hints.get(key)))
        return list(dict.fromkeys(refs))

    def _post_design_simulation_hint_ref(
        self,
        hints: list[StructuredObject],
        *,
        preferred_ref: str | None = None,
    ) -> tuple[str | None, str | None]:
        if not hints:
            return None, None
        preferred = str(preferred_ref or "").strip()
        normalized_hints = [
            dict(item)
            for item in hints
            if isinstance(item, dict)
            and isinstance(item.get("ref"), str)
            and str(item.get("ref")).strip()
        ]
        if not normalized_hints:
            return None, None
        if preferred:
            for item in normalized_hints:
                if str(item.get("ref") or "").strip() == preferred:
                    return preferred, "hint_matches_proof"
        unique_refs = list(
            dict.fromkeys(
                str(item.get("ref") or "").strip()
                for item in normalized_hints
                if str(item.get("ref") or "").strip()
            )
        )
        if len(unique_refs) == 1:
            return unique_refs[0], "hint_unique"
        return None, None

    def _post_design_block_design_simulation_candidate_score(
        self,
        context: WorkflowContext,
        candidate: StructuredObject,
        *,
        selected_coverage_proof: StructuredObject,
        coverage_inventory_payload: StructuredObject,
        oracle_hints: list[StructuredObject],
        stimulus_hints: list[StructuredObject],
    ) -> StructuredObject:
        proof_testbench_ref = str(selected_coverage_proof.get("testbench_ref") or "").strip()
        default_testbench_ref = str(coverage_inventory_payload.get("default_testbench_ref") or "").strip()
        candidate_testbench_ref = str(
            candidate.get("used_testbench_ref")
            or (candidate.get("spec") or {}).get("testbench_path_or_name")
            or ""
        ).strip()
        proof_expected_ref = str(selected_coverage_proof.get("expected_behavior_ref") or "").strip()
        proof_stimulus_ref = str(selected_coverage_proof.get("stimulus_mapping_ref") or "").strip()
        hint_expected_ref, hint_expected_source = self._post_design_simulation_hint_ref(
            oracle_hints,
            preferred_ref=proof_expected_ref,
        )
        hint_stimulus_ref, hint_stimulus_source = self._post_design_simulation_hint_ref(
            stimulus_hints,
            preferred_ref=proof_stimulus_ref,
        )
        expected_behavior_ref = (
            str(candidate.get("expected_behavior_ref") or "").strip()
            or proof_expected_ref
            or hint_expected_ref
        )
        stimulus_mapping_ref = (
            str(candidate.get("stimulus_mapping_ref") or "").strip()
            or proof_stimulus_ref
            or hint_stimulus_ref
        )
        expected_behavior_source = (
            "candidate_explicit"
            if str(candidate.get("expected_behavior_ref") or "").strip()
            else "coverage_proof"
            if proof_expected_ref
            else hint_expected_source
        )
        stimulus_mapping_source = (
            "candidate_explicit"
            if str(candidate.get("stimulus_mapping_ref") or "").strip()
            else "coverage_proof"
            if proof_stimulus_ref
            else hint_stimulus_source
        )
        contract_metadata = self._collect_contract_validation_metadata(
            context,
            selected_coverage_proof=selected_coverage_proof,
            expected_behavior_ref=expected_behavior_ref or None,
            stimulus_mapping_ref=stimulus_mapping_ref or None,
            target_domain="design_block_design",
            expected_behavior_source=expected_behavior_source,
            stimulus_mapping_source=stimulus_mapping_source,
            candidate=candidate,
        )
        coverage_scope = str(candidate.get("coverage_scope") or "").strip()
        proof_scope = str(selected_coverage_proof.get("coverage_scope") or "").strip()
        score = (
            len(self._coerce_string_list(candidate.get("matched_target_refs"))),
            1 if candidate_testbench_ref and candidate_testbench_ref == proof_testbench_ref else 0,
            1 if candidate_testbench_ref and candidate_testbench_ref == default_testbench_ref else 0,
            self._contract_validation_arbitration_score(
                contract_metadata,
                target_domain="design_block_design",
            ),
            1 if coverage_scope and coverage_scope == proof_scope else 0,
            self._post_design_coverage_scope_rank(coverage_scope, target_domain="design_block_design"),
            1 if expected_behavior_ref and expected_behavior_ref == proof_expected_ref else 0,
            1 if stimulus_mapping_ref and stimulus_mapping_ref == proof_stimulus_ref else 0,
            self._coverage_proof_strength_rank(candidate.get("proof_strength")),
            -self._risk_rank(candidate.get("risk_level") or "L2"),
        )
        selection_requires_confirmation = (
            expected_behavior_source not in {None, "coverage_proof", "candidate_explicit"}
            or stimulus_mapping_source not in {None, "coverage_proof", "candidate_explicit"}
            or bool(contract_metadata.get("contract_requires_confirmation"))
            or bool(contract_metadata.get("semantic_requires_confirmation"))
            or bool(contract_metadata.get("referent_requires_confirmation"))
        )
        selection_trace: list[str] = []
        if candidate_testbench_ref and candidate_testbench_ref == proof_testbench_ref:
            selection_trace.append("matched_proof_testbench")
        elif candidate_testbench_ref and candidate_testbench_ref == default_testbench_ref:
            selection_trace.append("matched_inventory_default_testbench")
        if coverage_scope and coverage_scope == proof_scope:
            selection_trace.append("matched_proof_scope")
        if expected_behavior_ref and expected_behavior_ref == proof_expected_ref:
            selection_trace.append("matched_proof_expected_behavior")
        elif expected_behavior_source:
            selection_trace.append(f"selected_expected_behavior:{expected_behavior_source}")
        if stimulus_mapping_ref and stimulus_mapping_ref == proof_stimulus_ref:
            selection_trace.append("matched_proof_stimulus")
        elif stimulus_mapping_source:
            selection_trace.append(f"selected_stimulus_mapping:{stimulus_mapping_source}")
        if contract_metadata.get("contract_validation_summary"):
            selection_trace.append("preferred_contract_validation")
        if contract_metadata.get("semantic_validation_statuses"):
            selection_trace.append("preferred_semantic_validation")
        if contract_metadata.get("authored_content_referent_summary"):
            selection_trace.append("preferred_referent_freeze")
        return {
            "score": score,
            "used_testbench_ref": candidate_testbench_ref or None,
            "expected_behavior_ref": expected_behavior_ref or None,
            "stimulus_mapping_ref": stimulus_mapping_ref or None,
            "selected_expected_behavior_source": expected_behavior_source,
            "selected_stimulus_mapping_source": stimulus_mapping_source,
            "selection_requires_confirmation": selection_requires_confirmation,
            "selection_trace": selection_trace,
            "signature": self._context_signature_from_refs(
                testbench_ref=candidate_testbench_ref,
                expected_behavior_ref=expected_behavior_ref,
                stimulus_mapping_ref=stimulus_mapping_ref,
                coverage_scope=coverage_scope,
            ),
        }

    def _select_post_design_block_design_simulation_candidate_pool(
        self,
        context: WorkflowContext,
        candidates: list[StructuredObject],
        *,
        target_bd_name: str | None,
        target_bd_region: str | None,
        missing_field: str,
        selected_coverage_proof: StructuredObject,
        coverage_inventory_payload: StructuredObject,
        oracle_hints: list[StructuredObject],
        stimulus_hints: list[StructuredObject],
    ) -> StructuredObject:
        if not candidates:
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "Provide at least one post-design simulation revalidation candidate for the completed block-design change.",
            }

        target_refs = self._coverage_target_alignment_refs(
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
        )
        matching: list[StructuredObject] = []
        for candidate in candidates:
            candidate_target_refs = self._post_design_block_design_simulation_candidate_target_refs(candidate)
            matched_target_refs = self._coverage_target_matches(candidate_target_refs, target_refs=target_refs)
            enriched = dict(candidate)
            enriched["matched_target_refs"] = matched_target_refs
            enriched["target_alignment"] = bool(matched_target_refs)
            if not target_refs or matched_target_refs:
                ranking = self._post_design_block_design_simulation_candidate_score(
                    context,
                    enriched,
                    selected_coverage_proof=selected_coverage_proof,
                    coverage_inventory_payload=coverage_inventory_payload,
                    oracle_hints=oracle_hints,
                    stimulus_hints=stimulus_hints,
                )
                enriched.update(ranking)
                matching.append(enriched)

        if len(matching) == 1:
            return {"status": "selected", "candidate": dict(matching[0])}
        if len(matching) > 1:
            best_score = max((item.get("score") for item in matching), default=None)
            top = [item for item in matching if item.get("score") == best_score]
            top_signatures = {
                item.get("signature")
                for item in top
            }
            if len(top_signatures) == 1:
                selected = dict(
                    sorted(top, key=lambda item: str(item.get("candidate_id") or ""))[0]
                )
                selected["simulation_candidate_count"] = len(matching)
                selected["selection_requires_confirmation"] = bool(
                    selected.get("selection_requires_confirmation")
                ) or len(matching) > 1
                selected["selection_trace"] = list(
                    dict.fromkeys(
                        [*selected.get("selection_trace", []), "ranked_multiple_simulation_candidates"]
                    )
                )
                return {"status": "selected", "candidate": selected}
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "Multiple simulation revalidation candidates remain tied after testbench/oracle/stimulus arbitration. Narrow the workflow to one reusable candidate.",
            }
        return {
            "status": "requires_user_input",
            "missing_fields": ["functional_surface_mapping"],
            "message": "Provide a stable mapping from the completed block-design change to the integration/system functional surface covered by the reusable simulation candidate.",
        }

    def _select_post_design_block_design_simulation_candidate(
        self,
        context: WorkflowContext,
        transition_config: StructuredObject,
        *,
        target_bd_name: str | None,
        target_bd_region: str | None,
        selected_coverage_proof: StructuredObject,
        coverage_inventory_payload: StructuredObject,
        task_result: StructuredObject | None = None,
    ) -> StructuredObject:
        auto_payload = self._resolve_task_data_payload(task_result, "design_block_design_to_run_simulation")
        coverage_gap_analysis = None
        oracle_hints: list[StructuredObject] = []
        stimulus_hints: list[StructuredObject] = []
        target_alignment_hints = None
        candidate_generation = None
        if isinstance(auto_payload, dict):
            coverage_gap_analysis = auto_payload.get("coverage_gap_analysis") or auto_payload.get("gap_analysis")
            oracle_hints = [
                dict(item) for item in auto_payload.get("oracle_hints", []) if isinstance(item, dict)
            ]
            stimulus_hints = [
                dict(item) for item in auto_payload.get("stimulus_hints", []) if isinstance(item, dict)
            ]
            target_alignment_hints = auto_payload.get("target_alignment_hints")
            candidate_generation = auto_payload.get("candidate_generation")
            auto_candidates = self._coerce_simulation_transition_candidates(auto_payload.get("simulation_candidates"))
            auto_selection = self._select_post_design_block_design_simulation_candidate_pool(
                context,
                auto_candidates,
                target_bd_name=target_bd_name,
                target_bd_region=target_bd_region,
                missing_field="data.design_block_design_to_run_simulation.simulation_candidates",
                selected_coverage_proof=selected_coverage_proof,
                coverage_inventory_payload=coverage_inventory_payload,
                oracle_hints=oracle_hints,
                stimulus_hints=stimulus_hints,
            )
            if auto_selection["status"] == "selected":
                candidate = dict(auto_selection["candidate"])
                candidate["oracle_hints"] = deepcopy(oracle_hints)
                candidate["stimulus_hints"] = deepcopy(stimulus_hints)
                if isinstance(coverage_gap_analysis, dict):
                    candidate["coverage_gap_analysis"] = dict(coverage_gap_analysis)
                if isinstance(target_alignment_hints, dict):
                    candidate["target_alignment_hints"] = dict(target_alignment_hints)
                if isinstance(candidate_generation, dict):
                    candidate["candidate_generation"] = dict(candidate_generation)
                return {
                    "status": "selected",
                    "candidate": candidate,
                    "source": "adapter_generated",
                    "candidate_generation": dict(candidate_generation or {}),
                    "oracle_hints": deepcopy(oracle_hints),
                    "stimulus_hints": deepcopy(stimulus_hints),
                    "coverage_gap_analysis": dict(coverage_gap_analysis or {}) if isinstance(coverage_gap_analysis, dict) else {},
                    "target_alignment_hints": dict(target_alignment_hints or {}) if isinstance(target_alignment_hints, dict) else {},
                }
            return {
                **auto_selection,
                "source": "adapter_generated",
                "candidate_generation": dict(candidate_generation or {}) if isinstance(candidate_generation, dict) else {},
                "oracle_hints": deepcopy(oracle_hints),
                "stimulus_hints": deepcopy(stimulus_hints),
                "coverage_gap_analysis": dict(coverage_gap_analysis or {}) if isinstance(coverage_gap_analysis, dict) else {},
                "target_alignment_hints": dict(target_alignment_hints or {}) if isinstance(target_alignment_hints, dict) else {},
            }

        manual_candidates = self._coerce_simulation_transition_candidates(transition_config.get("simulation_candidates"))
        configured_candidate = transition_config.get("simulation_candidate")
        if not manual_candidates and isinstance(configured_candidate, dict):
            single_candidate = self._normalize_simulation_transition_candidate(configured_candidate, index=0)
            if isinstance(single_candidate, dict):
                manual_candidates = [single_candidate]
        manual_selection = self._select_post_design_block_design_simulation_candidate_pool(
            context,
            manual_candidates,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
            missing_field="request_data.cross_domain.design_block_design_to_run_simulation.simulation_candidates",
            selected_coverage_proof=selected_coverage_proof,
            coverage_inventory_payload=coverage_inventory_payload,
            oracle_hints=[],
            stimulus_hints=[],
        )
        if manual_selection["status"] == "selected":
            return {
                **manual_selection,
                "source": "request_config",
                "candidate_generation": {},
                "oracle_hints": [],
                "stimulus_hints": [],
                "coverage_gap_analysis": {},
                "target_alignment_hints": {},
            }
        return manual_selection

    def _filter_candidates_by_trigger_kind(
        self,
        candidates: list[StructuredObject],
        trigger_kind: str,
    ) -> list[StructuredObject]:
        normalized_trigger = trigger_kind.strip()
        if not normalized_trigger:
            return list(candidates)
        return [
            candidate
            for candidate in candidates
            if not candidate.get("supported_trigger_kinds")
            or normalized_trigger in candidate.get("supported_trigger_kinds", [])
        ]

    def _select_timing_design_ip_candidate_pool(
        self,
        candidates: list[StructuredObject],
        *,
        hotspot_ip: str | None,
        missing_field: str,
    ) -> StructuredObject:
        if not candidates:
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "Provide at least one managed design-IP candidate for the localized timing hotspot.",
            }
        if hotspot_ip:
            matching = [
                candidate
                for candidate in candidates
                if str(candidate.get("target_ip") or "").strip() == hotspot_ip
            ]
            if len(matching) == 1:
                return {"status": "selected", "candidate": matching[0]}
            if len(matching) > 1:
                return {
                    "status": "requires_user_input",
                    "missing_fields": [missing_field],
                    "message": "Multiple design-IP candidates match the localized hotspot. Narrow the target to a single managed IP object.",
                }
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "No design-IP candidate matches the localized hotspot IP. Provide a matching managed candidate.",
            }
        if len(candidates) == 1:
            return {"status": "selected", "candidate": candidates[0]}
        return {
            "status": "requires_user_input",
            "missing_fields": ["timing_hotspot_target"],
            "message": "Timing evidence does not resolve to a unique design-IP target, and multiple candidates are configured.",
        }

    def _select_timing_design_block_candidate_pool(
        self,
        candidates: list[StructuredObject],
        *,
        hotspot_bd_region: str | None,
        missing_field: str,
    ) -> StructuredObject:
        if not candidates:
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "Provide at least one managed design-block-design candidate for the localized timing hotspot.",
            }
        if hotspot_bd_region:
            matching = [
                candidate
                for candidate in candidates
                if str(candidate.get("target_bd_region") or "").strip() == hotspot_bd_region
            ]
            if len(matching) == 1:
                return {"status": "selected", "candidate": matching[0]}
            if len(matching) > 1:
                return {
                    "status": "requires_user_input",
                    "missing_fields": [missing_field],
                    "message": "Multiple design-block-design candidates match the localized hotspot. Narrow the target to a single managed BD region.",
                }
            return {
                "status": "requires_user_input",
                "missing_fields": [missing_field],
                "message": "No design-block-design candidate matches the localized hotspot region. Provide a matching managed candidate.",
            }
        if len(candidates) == 1:
            return {"status": "selected", "candidate": candidates[0]}
        return {
            "status": "requires_user_input",
            "missing_fields": ["timing_hotspot_bd_region"],
            "message": "Timing evidence does not resolve to a unique design-block-design target, and multiple candidates are configured.",
        }

    def _managed_design_ip_scope_proof(
        self,
        context: WorkflowContext,
        candidate: StructuredObject,
        hotspot_ip: str | None,
    ) -> list[str]:
        proofs: list[str] = [
            str(item).strip()
            for item in candidate.get("managed_scope_proof", [])
            if isinstance(item, str) and str(item).strip()
        ]
        if bool(candidate.get("ai_managed")):
            proofs.append("candidate.ai_managed=true")
        design_intent = context.design_intent
        managed_keys = ("ai_managed_ips", "managed_ip_objects", "ai_managed_objects")
        for key in managed_keys:
            values = design_intent.get(key)
            if not isinstance(values, list):
                continue
            normalized = {
                str(item).strip()
                for item in values
                if isinstance(item, str) and str(item).strip()
            }
            target_ip = str(candidate.get("target_ip") or hotspot_ip or "").strip()
            if target_ip and target_ip in normalized:
                proofs.append(f"design_intent.{key} includes {target_ip}")
        return list(dict.fromkeys(proofs))

    def _managed_design_block_scope_proof(
        self,
        context: WorkflowContext,
        candidate: StructuredObject,
        hotspot_bd_region: str | None,
    ) -> list[str]:
        proofs: list[str] = [
            str(item).strip()
            for item in candidate.get("managed_scope_proof", [])
            if isinstance(item, str) and str(item).strip()
        ]
        if bool(candidate.get("ai_managed")):
            proofs.append("candidate.ai_managed=true")
        design_intent = context.design_intent
        managed_keys = (
            "ai_managed_block_design_regions",
            "managed_block_design_regions",
            "ai_managed_bd_regions",
            "managed_bd_objects",
            "ai_managed_objects",
        )
        target_region = str(candidate.get("target_bd_region") or hotspot_bd_region or "").strip()
        for key in managed_keys:
            values = design_intent.get(key)
            if not isinstance(values, list):
                continue
            normalized = {
                str(item).strip()
                for item in values
                if isinstance(item, str) and str(item).strip()
            }
            if target_region and target_region in normalized:
                proofs.append(f"design_intent.{key} includes {target_region}")
        return list(dict.fromkeys(proofs))

    def _managed_post_design_ip_scope_proof(
        self,
        context: WorkflowContext,
        *,
        action_proposal: StructuredObject,
        target_ip: str | None,
    ) -> list[str]:
        proofs: list[str] = []
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                proofs.extend(
                    str(item).strip()
                    for item in provenance.get("managed_scope_proof", [])
                    if isinstance(item, str) and str(item).strip()
                )
        if target_ip:
            for key in ("ai_managed_ips", "managed_ip_objects", "ai_managed_objects"):
                values = context.design_intent.get(key)
                if not isinstance(values, list):
                    continue
                normalized = {
                    str(item).strip()
                    for item in values
                    if isinstance(item, str) and str(item).strip()
                }
                if target_ip in normalized:
                    proofs.append(f"design_intent.{key} includes {target_ip}")
        return list(dict.fromkeys(proofs))

    def _managed_post_design_block_design_scope_proof(
        self,
        context: WorkflowContext,
        *,
        action_proposal: StructuredObject,
        target_bd_name: str | None,
        target_bd_region: str | None,
    ) -> list[str]:
        proofs: list[str] = []
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                proofs.extend(
                    str(item).strip()
                    for item in provenance.get("managed_scope_proof", [])
                    if isinstance(item, str) and str(item).strip()
                )
                if bool(provenance.get("ai_managed")):
                    proofs.append("cross_domain_provenance.ai_managed=true")
        targets = [item for item in (target_bd_region, target_bd_name) if isinstance(item, str) and item]
        for key in (
            "ai_managed_block_design_regions",
            "managed_block_design_regions",
            "ai_managed_bd_regions",
            "ai_managed_block_designs",
            "managed_block_designs",
            "managed_bd_objects",
            "ai_managed_objects",
        ):
            values = context.design_intent.get(key)
            if not isinstance(values, list):
                continue
            normalized = {
                str(item).strip()
                for item in values
                if isinstance(item, str) and str(item).strip()
            }
            for target in targets:
                if target in normalized:
                    proofs.append(f"design_intent.{key} includes {target}")
        return list(dict.fromkeys(proofs))

    def _extract_design_deltas(self, task_result: StructuredObject) -> list[StructuredObject]:
        outputs = task_result.get("outputs")
        if not isinstance(outputs, dict):
            return []
        data = outputs.get("data")
        if not isinstance(data, dict):
            return []
        design_deltas = data.get("design_deltas")
        if not isinstance(design_deltas, list):
            return []
        return [dict(item) for item in design_deltas if isinstance(item, dict)]

    def _missing_post_design_timing_context_fields(self, context: WorkflowContext) -> list[str]:
        missing: list[str] = []
        if not isinstance(context.design_intent.get("timing_goal"), str) or not str(
            context.design_intent.get("timing_goal") or ""
        ).strip():
            missing.append("design_intent.timing_goal")
        if not isinstance(context.design_intent.get("primary_clock"), str) or not str(
            context.design_intent.get("primary_clock") or ""
        ).strip():
            missing.append("design_intent.primary_clock")
        if not isinstance(context.design_intent.get("constraint_baseline"), str) or not str(
            context.design_intent.get("constraint_baseline") or ""
        ).strip():
            missing.append("design_intent.constraint_baseline")
        return missing

    def _classify_design_ip_to_timing_revalidation_delta(
        self,
        *,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        design_deltas = self._extract_design_deltas(task_result)
        allowed_change_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_change_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        allowed_object_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_object_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        ip_deltas = [
            dict(delta)
            for delta in design_deltas
            if str(delta.get("target_domain") or "").strip() == "ip"
            and (not allowed_change_types or str(delta.get("change_type") or "").strip() in allowed_change_types)
        ]
        if not ip_deltas:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_ip_delta_not_revalidation_candidate",
                    "message": "No suitable design-IP delta was emitted for post-design timing revalidation.",
                },
            }

        trigger_delta = dict(ip_deltas[-1])
        affected_objects = trigger_delta.get("affected_objects")
        if allowed_object_types and isinstance(affected_objects, list):
            object_types = {
                str(item.get("object_type") or "").strip()
                for item in affected_objects
                if isinstance(item, dict)
            }
            if not object_types.intersection(allowed_object_types):
                return {
                    "status": "blocked",
                    "blocked_reason": {
                        "reason": "design_ip_delta_not_revalidation_candidate",
                        "message": "Design-IP delta object types are outside the post-design timing revalidation policy boundary.",
                    },
                }

        target_ip = self._resolve_post_design_ip_target(action_proposal=action_proposal, task_result=task_result)
        return {
            "status": "selected",
            "trigger_delta": trigger_delta,
            "trigger_delta_id": trigger_delta.get("delta_id"),
            "trigger_delta_ids": [
                str(delta.get("delta_id")).strip()
                for delta in ip_deltas
                if isinstance(delta.get("delta_id"), str) and str(delta.get("delta_id")).strip()
            ],
            "delta_change_types": [
                str(delta.get("change_type")).strip()
                for delta in ip_deltas
                if isinstance(delta.get("change_type"), str) and str(delta.get("change_type")).strip()
            ],
            "target_ip": target_ip,
        }

    def _classify_design_ip_to_simulation_revalidation_delta(
        self,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        design_deltas = self._extract_design_deltas(task_result)
        allowed_change_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_change_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        allowed_object_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_object_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        ip_deltas = [
            dict(delta)
            for delta in design_deltas
            if str(delta.get("target_domain") or "").strip() == "ip"
            and (not allowed_change_types or str(delta.get("change_type") or "").strip() in allowed_change_types)
        ]
        if not ip_deltas:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_ip_delta_not_functional_revalidation_candidate",
                    "message": "No suitable design-IP delta was emitted for post-design functional revalidation.",
                },
            }

        trigger_delta = dict(ip_deltas[-1])
        affected_objects = trigger_delta.get("affected_objects")
        if allowed_object_types and isinstance(affected_objects, list):
            object_types = {
                str(item.get("object_type") or "").strip()
                for item in affected_objects
                if isinstance(item, dict)
            }
            if not object_types.intersection(allowed_object_types):
                return {
                    "status": "blocked",
                    "blocked_reason": {
                        "reason": "design_ip_delta_not_functional_revalidation_candidate",
                        "message": "Design-IP delta object types are outside the post-design simulation revalidation policy boundary.",
                    },
                }

        functional_relevance_signals = self._design_ip_functional_relevance_signals(
            action_proposal=action_proposal,
            trigger_delta=trigger_delta,
        )
        if not functional_relevance_signals:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_ip_delta_lacks_functional_relevance",
                    "message": "Design-IP delta does not expose a functional-relevance signal for simulation revalidation.",
                },
            }

        target_ip = self._resolve_post_design_ip_target(action_proposal=action_proposal, task_result=task_result)
        return {
            "status": "selected",
            "trigger_delta": trigger_delta,
            "trigger_delta_id": trigger_delta.get("delta_id"),
            "trigger_delta_ids": [
                str(delta.get("delta_id")).strip()
                for delta in ip_deltas
                if isinstance(delta.get("delta_id"), str) and str(delta.get("delta_id")).strip()
            ],
            "delta_change_types": [
                str(delta.get("change_type")).strip()
                for delta in ip_deltas
                if isinstance(delta.get("change_type"), str) and str(delta.get("change_type")).strip()
            ],
            "target_ip": target_ip,
            "functional_relevance_signals": functional_relevance_signals,
        }

    def _classify_design_block_design_to_timing_revalidation_delta(
        self,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        design_deltas = self._extract_design_deltas(task_result)
        allowed_change_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_change_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        allowed_object_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_object_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        block_design_deltas = [
            dict(delta)
            for delta in design_deltas
            if str(delta.get("target_domain") or "").strip() == "block_design"
            and (not allowed_change_types or str(delta.get("change_type") or "").strip() in allowed_change_types)
        ]
        if not block_design_deltas:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_block_design_delta_not_revalidation_candidate",
                    "message": "No suitable design-block-design delta was emitted for post-design timing revalidation.",
                },
            }

        trigger_delta = dict(block_design_deltas[-1])
        affected_objects = trigger_delta.get("affected_objects")
        if allowed_object_types and isinstance(affected_objects, list):
            object_types = {
                str(item.get("object_type") or "").strip()
                for item in affected_objects
                if isinstance(item, dict)
            }
            if not object_types.intersection(allowed_object_types):
                return {
                    "status": "blocked",
                    "blocked_reason": {
                        "reason": "design_block_design_delta_not_revalidation_candidate",
                        "message": "Design-block-design delta object types are outside the post-design timing revalidation policy boundary.",
                    },
                }

        target_bd_name, target_bd_region = self._resolve_post_design_block_design_target(
            action_proposal=action_proposal,
            task_result=task_result,
        )
        return {
            "status": "selected",
            "trigger_delta": trigger_delta,
            "trigger_delta_id": trigger_delta.get("delta_id"),
            "trigger_delta_ids": [
                str(delta.get("delta_id")).strip()
                for delta in block_design_deltas
                if isinstance(delta.get("delta_id"), str) and str(delta.get("delta_id")).strip()
            ],
            "delta_change_types": [
                str(delta.get("change_type")).strip()
                for delta in block_design_deltas
                if isinstance(delta.get("change_type"), str) and str(delta.get("change_type")).strip()
            ],
            "target_bd_name": target_bd_name,
            "target_bd_region": target_bd_region,
        }

    def _classify_design_block_design_to_simulation_revalidation_delta(
        self,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        design_deltas = self._extract_design_deltas(task_result)
        allowed_change_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_change_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        allowed_object_types = {
            str(item).strip()
            for item in (
                (transition_policy.get("trigger_design_delta") or {}).get("allowed_object_types", [])
                if isinstance(transition_policy.get("trigger_design_delta"), dict)
                else []
            )
            if isinstance(item, str) and str(item).strip()
        }
        block_design_deltas = [
            dict(delta)
            for delta in design_deltas
            if str(delta.get("target_domain") or "").strip() == "block_design"
            and (not allowed_change_types or str(delta.get("change_type") or "").strip() in allowed_change_types)
        ]
        if not block_design_deltas:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_block_design_delta_not_functional_revalidation_candidate",
                    "message": "No suitable design-block-design delta was emitted for post-design functional revalidation.",
                },
            }

        trigger_delta = dict(block_design_deltas[-1])
        affected_objects = trigger_delta.get("affected_objects")
        if allowed_object_types and isinstance(affected_objects, list):
            object_types = {
                str(item.get("object_type") or "").strip()
                for item in affected_objects
                if isinstance(item, dict)
            }
            if not object_types.intersection(allowed_object_types):
                return {
                    "status": "blocked",
                    "blocked_reason": {
                        "reason": "design_block_design_delta_not_functional_revalidation_candidate",
                        "message": "Design-block-design delta object types are outside the post-design simulation revalidation policy boundary.",
                    },
                }

        functional_relevance_signals = self._design_block_design_functional_relevance_signals(
            action_proposal=action_proposal,
            trigger_delta=trigger_delta,
        )
        if not functional_relevance_signals:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "design_block_design_delta_lacks_functional_relevance",
                    "message": "Design-block-design delta does not expose a functional-relevance signal for simulation revalidation.",
                },
            }

        target_bd_name, target_bd_region = self._resolve_post_design_block_design_target(
            action_proposal=action_proposal,
            task_result=task_result,
        )
        return {
            "status": "selected",
            "trigger_delta": trigger_delta,
            "trigger_delta_id": trigger_delta.get("delta_id"),
            "trigger_delta_ids": [
                str(delta.get("delta_id")).strip()
                for delta in block_design_deltas
                if isinstance(delta.get("delta_id"), str) and str(delta.get("delta_id")).strip()
            ],
            "delta_change_types": [
                str(delta.get("change_type")).strip()
                for delta in block_design_deltas
                if isinstance(delta.get("change_type"), str) and str(delta.get("change_type")).strip()
            ],
            "target_bd_name": target_bd_name,
            "target_bd_region": target_bd_region,
            "functional_relevance_signals": functional_relevance_signals,
        }

    def _resolve_post_design_ip_target(
        self,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
    ) -> str | None:
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            spec = payload.get("spec")
            if isinstance(spec, dict):
                for key in ("ip_name", "module_name"):
                    value = spec.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                value = provenance.get("target_ip")
                if isinstance(value, str) and value.strip():
                    return value.strip()
        outputs = task_result.get("outputs")
        if isinstance(outputs, dict):
            data = outputs.get("data")
            if isinstance(data, dict):
                custom_ip = data.get("custom_ip")
                if isinstance(custom_ip, dict):
                    spec = custom_ip.get("spec")
                    if isinstance(spec, dict):
                        for key in ("ip_name", "module_name"):
                            value = spec.get(key)
                            if isinstance(value, str) and value.strip():
                                return value.strip()
        return None

    def _resolve_post_design_block_design_target(
        self,
        *,
        action_proposal: StructuredObject,
        task_result: StructuredObject,
    ) -> tuple[str | None, str | None]:
        target_bd_name: str | None = None
        target_bd_region: str | None = None
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            spec = payload.get("spec")
            if isinstance(spec, dict):
                value = spec.get("bd_name")
                if isinstance(value, str) and value.strip():
                    target_bd_name = value.strip()
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                value = provenance.get("target_bd_name")
                if isinstance(value, str) and value.strip():
                    target_bd_name = value.strip()
                for key in ("target_bd_region", "hotspot_bd_region"):
                    value = provenance.get(key)
                    if isinstance(value, str) and value.strip():
                        target_bd_region = value.strip()
                        break
        outputs = task_result.get("outputs")
        if isinstance(outputs, dict):
            data = outputs.get("data")
            if isinstance(data, dict) and target_bd_name is None:
                value = data.get("bd_name")
                if isinstance(value, str) and value.strip():
                    target_bd_name = value.strip()
        return target_bd_name, target_bd_region

    def _design_block_design_functional_relevance_signals(
        self,
        *,
        action_proposal: StructuredObject,
        trigger_delta: StructuredObject,
    ) -> list[str]:
        signals: list[str] = []
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            spec = payload.get("spec")
            if isinstance(spec, dict):
                if isinstance(spec.get("interface_connections"), list) and bool(spec.get("interface_connections")):
                    signals.append("payload.spec.interface_connections")
                if isinstance(spec.get("net_connections"), list) and bool(spec.get("net_connections")):
                    signals.append("payload.spec.net_connections")
                if isinstance(spec.get("ip_instances"), list) and bool(spec.get("ip_instances")):
                    signals.append("payload.spec.ip_instances")
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                if bool(provenance.get("functional_impact")):
                    signals.append("cross_domain_provenance.functional_impact")
                if bool(provenance.get("interface_visible")):
                    signals.append("cross_domain_provenance.interface_visible")
        audit = trigger_delta.get("audit")
        if isinstance(audit, dict):
            if bool(audit.get("functional_impact")):
                signals.append("design_delta.audit.functional_impact")
            if bool(audit.get("interface_visible")):
                signals.append("design_delta.audit.interface_visible")
        return list(dict.fromkeys(signals))

    def _design_ip_functional_relevance_signals(
        self,
        *,
        action_proposal: StructuredObject,
        trigger_delta: StructuredObject,
    ) -> list[str]:
        signals: list[str] = []
        payload = action_proposal.get("payload")
        if isinstance(payload, dict):
            spec = payload.get("spec")
            if isinstance(spec, dict):
                if isinstance(spec.get("ports"), list) and bool(spec.get("ports")):
                    signals.append("payload.spec.ports")
                if isinstance(spec.get("body_lines"), list) and bool(spec.get("body_lines")):
                    signals.append("payload.spec.body_lines")
            provenance = payload.get("cross_domain_provenance")
            if isinstance(provenance, dict):
                if bool(provenance.get("functional_impact")):
                    signals.append("cross_domain_provenance.functional_impact")
                if bool(provenance.get("interface_visible")):
                    signals.append("cross_domain_provenance.interface_visible")
        audit = trigger_delta.get("audit")
        if isinstance(audit, dict):
            if bool(audit.get("functional_impact")):
                signals.append("design_delta.audit.functional_impact")
            if bool(audit.get("interface_visible")):
                signals.append("design_delta.audit.interface_visible")
        return list(dict.fromkeys(signals))

    def _resolve_named_ref_payload(
        self,
        design_intent: StructuredObject,
        ref_value: str | None,
        *,
        singular_keys: list[str],
        collection_keys: list[str],
        id_keys: list[str],
    ) -> StructuredObject | None:
        ref_text = str(ref_value or "").strip()
        if not ref_text:
            return None
        for key in collection_keys:
            collection = design_intent.get(key)
            if isinstance(collection, dict):
                direct = collection.get(ref_text)
                if isinstance(direct, dict):
                    return dict(direct)
                for item in collection.values():
                    if not isinstance(item, dict):
                        continue
                    for id_key in id_keys:
                        if str(item.get(id_key) or "").strip() == ref_text:
                            return dict(item)
            elif isinstance(collection, list):
                for item in collection:
                    if not isinstance(item, dict):
                        continue
                    for id_key in id_keys:
                        if str(item.get(id_key) or "").strip() == ref_text:
                            return dict(item)
        for key in singular_keys:
            item = design_intent.get(key)
            if not isinstance(item, dict):
                continue
            for id_key in id_keys:
                if str(item.get(id_key) or "").strip() == ref_text:
                    return dict(item)
        return None

    def _resolve_simulation_context_inventory_payload(self, context: WorkflowContext) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            context.simulation_context_inventory_ref,
            singular_keys=["simulation_context_inventory"],
            collection_keys=[
                "simulation_context_inventory_by_ref",
                "simulation_context_inventories_by_ref",
                "simulation_context_inventory_index",
                "simulation_context_inventories",
            ],
            id_keys=["inventory_id", "simulation_context_inventory_id", "ref_id", "id"],
        )

    def _resolve_coverage_inventory_payload(self, context: WorkflowContext) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            context.coverage_inventory_ref,
            singular_keys=["coverage_inventory"],
            collection_keys=[
                "coverage_inventory_by_ref",
                "coverage_inventories_by_ref",
                "coverage_inventory_index",
                "coverage_inventories",
            ],
            id_keys=["inventory_id", "coverage_inventory_id", "ref_id", "id"],
        )

    def _resolve_coverage_proof_payloads(self, context: WorkflowContext) -> list[StructuredObject]:
        proofs: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for ref_value in context.coverage_proof_refs:
            payload = self._resolve_named_ref_payload(
                context.design_intent,
                ref_value,
                singular_keys=["coverage_proof"],
                collection_keys=[
                    "coverage_proof_by_ref",
                    "coverage_proofs_by_ref",
                    "coverage_proof_index",
                    "coverage_proofs",
                ],
                id_keys=["coverage_proof_id", "ref_id", "id"],
            )
            if not isinstance(payload, dict):
                continue
            proof_id = str(payload.get("coverage_proof_id") or ref_value).strip() or ref_value
            if proof_id in seen_ids:
                continue
            seen_ids.add(proof_id)
            proofs.append(payload)
        return proofs

    def _resolve_post_design_functional_policy_payload(self, context: WorkflowContext) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            context.post_design_functional_policy_ref,
            singular_keys=["post_design_functional_policy"],
            collection_keys=[
                "post_design_functional_policy_by_ref",
                "post_design_functional_policies_by_ref",
                "post_design_functional_policy_index",
                "post_design_functional_policies",
            ],
            id_keys=["policy_id", "policy_ref", "ref_id", "id"],
        )

    def _resolve_last_post_design_simulation_payload(self, context: WorkflowContext) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            context.last_post_design_simulation_ref,
            singular_keys=["last_post_design_simulation"],
            collection_keys=[
                "last_post_design_simulation_by_ref",
                "last_post_design_simulations_by_ref",
                "last_post_design_simulation_index",
                "post_design_simulations_by_ref",
                "post_design_simulations",
            ],
            id_keys=["simulation_ref", "result_ref", "simulation_result_id", "ref_id", "id"],
        )

    def _resolve_contract_validation_payload(self, context: WorkflowContext, ref_value: str | None) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            ref_value,
            singular_keys=["contract_validation"],
            collection_keys=[
                "contract_validation_by_ref",
                "contract_validations_by_ref",
                "contract_validation_index",
                "contract_validations",
            ],
            id_keys=["validation_ref", "contract_validation_ref", "ref_id", "id"],
        )

    def _resolve_contract_validation_payloads(self, context: WorkflowContext) -> list[StructuredObject]:
        validations: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for key in (
            "contract_validation",
            "contract_validation_by_ref",
            "contract_validations_by_ref",
            "contract_validation_index",
            "contract_validations",
        ):
            payload = context.design_intent.get(key)
            if isinstance(payload, dict):
                values: list[Any] = [payload]
                if key != "contract_validation":
                    values = list(payload.values())
            elif isinstance(payload, list):
                values = list(payload)
            else:
                continue
            for item in values:
                if not isinstance(item, dict):
                    continue
                validation_ref = (
                    str(item.get("validation_ref") or item.get("contract_validation_ref") or item.get("ref_id") or "")
                    .strip()
                )
                if not validation_ref:
                    continue
                if validation_ref in seen_ids:
                    continue
                seen_ids.add(validation_ref)
                validations.append(dict(item))
        return validations

    def _resolve_authored_content_referent_payload(
        self,
        context: WorkflowContext,
        ref_value: str | None,
    ) -> StructuredObject | None:
        return self._resolve_named_ref_payload(
            context.design_intent,
            ref_value,
            singular_keys=["authored_content_referent"],
            collection_keys=[
                "authored_content_referent_by_ref",
                "authored_content_referents_by_ref",
                "authored_content_referent_index",
                "authored_content_referents",
            ],
            id_keys=["referent_ref", "ref_id", "id"],
        )

    def _resolve_authored_content_referent_payloads(self, context: WorkflowContext) -> list[StructuredObject]:
        referents: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for key in (
            "authored_content_referent",
            "authored_content_referent_by_ref",
            "authored_content_referents_by_ref",
            "authored_content_referent_index",
            "authored_content_referents",
        ):
            payload = context.design_intent.get(key)
            if isinstance(payload, dict):
                values: list[Any] = [payload]
                if key != "authored_content_referent":
                    values = list(payload.values())
            elif isinstance(payload, list):
                values = list(payload)
            else:
                continue
            for item in values:
                if not isinstance(item, dict):
                    continue
                referent_ref = str(item.get("referent_ref") or item.get("ref_id") or item.get("id") or "").strip()
                if not referent_ref or referent_ref in seen_ids:
                    continue
                seen_ids.add(referent_ref)
                referents.append(dict(item))
        return referents

    def _contract_validation_status_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "validated":
            return 4
        if normalized == "conservative":
            return 3
        if normalized == "ambiguous":
            return 2
        if normalized == "invalid":
            return 1
        return 0

    def _contract_binding_mode_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized in {"explicit_user_binding", "proof_pinned"}:
            return 4
        if normalized == "inventory_singleton":
            return 3
        if normalized == "candidate_selected":
            return 2
        if normalized == "compatibility_fallback":
            return 1
        return 0

    def _normalize_contract_validation_gap_codes(self, value: Any) -> list[str]:
        return [
            item
            for item in dict.fromkeys(self._coerce_string_list(value))
            if isinstance(item, str) and item
        ]

    def _derive_contract_gap_families_from_codes(self, gap_codes: list[str]) -> list[str]:
        families: list[str] = []
        for code in gap_codes:
            normalized = str(code or "").strip().lower()
            if normalized in {"multiple_contract_candidates", "binding_not_unique", "contract_binding_inferred"}:
                families.append("contract_binding")
            elif normalized in {"no_user_authored_contract_found", "contract_ref_semantic_freeze"}:
                families.append("contract_fallback")
            elif normalized == "contract_scope_mismatch":
                families.append("contract_scope")
            elif normalized == "contract_content_unvalidated":
                families.append("contract_content")
        return list(dict.fromkeys(families))

    def _normalize_contract_scope(self, value: Any) -> str | None:
        normalized = str(value or "").strip().lower()
        if normalized in {"unit", "integration", "system"}:
            return normalized
        return None

    def _semantic_validation_status_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "validated":
            return 4
        if normalized == "conservative":
            return 3
        if normalized == "ambiguous":
            return 2
        if normalized == "invalid":
            return 1
        return 0

    def _normalize_semantic_validation_gap_codes(self, value: Any) -> list[str]:
        return [
            item
            for item in dict.fromkeys(self._coerce_string_list(value))
            if isinstance(item, str) and item
        ]

    def _derive_semantic_gap_families_from_codes(self, gap_codes: list[str]) -> list[str]:
        families: list[str] = []
        for code in gap_codes:
            normalized = str(code or "").strip().lower()
            if normalized in {"semantic_multiple_class_candidates", "semantic_binding_not_unique"}:
                families.append("semantic_binding")
            elif normalized == "semantic_scope_mismatch":
                families.append("semantic_scope")
            elif normalized in {
                "semantic_scope_inferred_from_context",
                "semantic_observation_scope_inferred_from_context",
                "semantic_drive_scope_inferred_from_context",
            }:
                families.append("semantic_inference")
            elif normalized in {
                "semantic_content_unavailable",
                "semantic_ref_semantic_freeze",
                "semantic_content_parse_shallow",
            }:
                families.append("semantic_content")
            elif normalized in {
                "semantic_observation_scope_missing",
                "semantic_drive_scope_missing",
                "semantic_strictness_unknown",
                "semantic_determinism_unknown",
            }:
                families.append("semantic_quality")
        return list(dict.fromkeys(families))

    def _normalize_semantic_surface_scope(self, value: Any) -> str | None:
        normalized = str(value or "").strip().lower()
        if normalized.startswith("interface_surface:") and len(normalized) > len("interface_surface:"):
            return normalized
        if normalized.startswith("functional_surface:") and len(normalized) > len("functional_surface:"):
            return normalized
        return None

    def _normalize_referent_surface_refs(self, value: Any) -> list[str]:
        refs: list[str] = []
        for item in self._coerce_string_list(value):
            normalized = self._normalize_semantic_surface_scope(item)
            if normalized is not None:
                refs.append(normalized)
        return list(dict.fromkeys(refs))

    def _normalize_referent_scope(self, value: Any) -> str | None:
        return self._normalize_contract_scope(value)

    def _referent_kind_rank(self, value: Any, *, contract_kind: str | None = None) -> int:
        normalized = str(value or "").strip().lower()
        expected = str(contract_kind or "").strip().lower()
        if expected == "oracle":
            if normalized == "oracle_asset":
                return 2
            return 1 if normalized else 0
        if expected == "stimulus":
            if normalized == "stimulus_asset":
                return 2
            return 1 if normalized else 0
        if normalized in {"oracle_asset", "stimulus_asset"}:
            return 1
        return 0

    def _referent_stability_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "stable":
            return 4
        if normalized == "conservative":
            return 3
        if normalized == "ambiguous":
            return 2
        if normalized == "invalid":
            return 1
        return 0

    def _referent_origin_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "user_authored":
            return 4
        if normalized == "proof_selected":
            return 3
        if normalized == "inventory_registered":
            return 2
        if normalized == "candidate_selected":
            return 1
        return 0

    def _referent_reuse_mode_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "direct_reuse":
            return 4
        if normalized == "proof_pinned_reuse":
            return 3
        if normalized == "compatibility_reuse":
            return 2
        if normalized == "candidate_reuse":
            return 1
        return 0

    def _derive_referent_gap_families_from_codes(self, gap_codes: list[str]) -> list[str]:
        families: list[str] = []
        for code in gap_codes:
            normalized = str(code or "").strip().lower()
            if normalized in {
                "referent_missing_user_authored_basis",
                "referent_compatibility_only",
                "referent_binding_inferred",
                "referent_candidate_not_unique",
            }:
                families.append("referent_identity")
            elif normalized in {
                "referent_scope_mismatch",
                "referent_surface_inferred",
                "referent_surface_missing",
            }:
                families.append("referent_scope")
            elif normalized in {
                "referent_semantic_shallow",
                "referent_semantic_ambiguous",
                "referent_semantic_invalid",
            }:
                families.append("referent_semantics")
            else:
                families.append("referent_validation")
        return list(dict.fromkeys(families))

    def _oracle_semantic_class_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "exact_match":
            return 4
        if normalized == "scoreboard_compare":
            return 3
        if normalized == "protocol_rule_check":
            return 2
        if normalized == "predicate_check":
            return 1
        return 0

    def _stimulus_semantic_class_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "vector_replay":
            return 4
        if normalized == "transaction_sequence":
            return 3
        if normalized == "scenario_trigger":
            return 2
        if normalized == "traffic_profile":
            return 1
        return 0

    def _semantic_scope_rank(self, value: Any) -> int:
        return 1 if self._normalize_semantic_surface_scope(value) is not None else 0

    def _oracle_strictness_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "strict":
            return 3
        if normalized == "tolerant":
            return 2
        if normalized == "advisory":
            return 1
        return 0

    def _stimulus_determinism_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "deterministic":
            return 3
        if normalized == "bounded_nondeterministic":
            return 2
        if normalized == "environment_dependent":
            return 1
        return 0

    def _collect_semantic_target_surface_refs(
        self,
        *,
        selected_coverage_proof: StructuredObject,
        candidate: StructuredObject,
    ) -> set[str]:
        refs: list[str] = []
        for payload in (selected_coverage_proof, candidate):
            if not isinstance(payload, dict):
                continue
            refs.extend(self._coerce_string_list(payload.get("functional_surface_refs")))
            refs.extend(self._coerce_string_list(payload.get("interface_surface_refs")))
        return {
            str(item).strip().lower()
            for item in refs
            if isinstance(item, str) and str(item).strip()
        }

    def _semantic_scope_target_disposition(
        self,
        *,
        semantic_scope: str | None,
        target_surface_refs: set[str],
    ) -> str:
        scope = self._normalize_semantic_surface_scope(semantic_scope)
        if scope is None:
            return "neutral"
        if target_surface_refs and scope not in target_surface_refs:
            return "blocked"
        return "neutral"

    def _contract_selection_status_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "neutral":
            return 4
        if normalized == "requires_confirmation":
            return 3
        if normalized == "requires_user_input":
            return 2
        if normalized == "blocked":
            return 1
        return 0

    def _contract_source_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "user_authored":
            return 3
        if normalized == "adapter_reported":
            return 2
        if normalized in {"workflow_derived", "system_inferred"}:
            return 1
        return 0

    def _contract_scope_rank(
        self,
        value: Any,
        *,
        target_domain: str,
    ) -> int:
        normalized = self._normalize_contract_scope(value)
        if normalized is None:
            return 0
        if target_domain == "design_block_design":
            if normalized == "system":
                return 3
            if normalized == "integration":
                return 2
            return 0
        if normalized == "unit":
            return 3
        if normalized == "integration":
            return 2
        if normalized == "system":
            return 1
        return 0

    def _contract_validation_arbitration_score(
        self,
        metadata: StructuredObject,
        *,
        target_domain: str,
    ) -> tuple[int, ...]:
        summaries = metadata.get("contract_validation_summary")
        if not isinstance(summaries, dict):
            summaries = {}
        normalized_summary_items = [
            (str(kind or "").strip().lower(), dict(item))
            for kind, item in summaries.items()
            if isinstance(item, dict)
        ]
        normalized_summaries = [item for _, item in normalized_summary_items]

        status_ranks = [
            self._contract_validation_status_rank(item.get("validation_status"))
            for item in normalized_summaries
        ]
        semantic_status_ranks = [
            self._semantic_validation_status_rank(item.get("semantic_validation_status"))
            for item in normalized_summaries
        ]
        binding_ranks = [
            self._contract_binding_mode_rank(item.get("binding_mode"))
            for item in normalized_summaries
        ]
        source_ranks = [
            self._contract_source_rank(item.get("contract_source"))
            for item in normalized_summaries
        ]
        scope_ranks = [
            self._contract_scope_rank(
                item.get("contract_scope"),
                target_domain=target_domain,
            )
            for item in normalized_summaries
        ]
        basis_count = sum(
            1
            for item in normalized_summaries
            if str(item.get("validation_basis_ref") or "").strip()
        )
        gap_count = sum(
            len(
                self._normalize_contract_validation_gap_codes(
                    item.get("validation_gap_codes")
                )
            )
            for item in normalized_summaries
        )
        semantic_basis_count = sum(
            1
            for item in normalized_summaries
            if str(item.get("semantic_basis_ref") or "").strip()
        )
        semantic_gap_count = sum(
            len(
                self._normalize_semantic_validation_gap_codes(
                    item.get("semantic_gap_codes")
                )
            )
            for item in normalized_summaries
        )
        oracle_semantic_class_rank = sum(
            self._oracle_semantic_class_rank(item.get("oracle_semantic_class"))
            for item in normalized_summaries
        )
        stimulus_semantic_class_rank = sum(
            self._stimulus_semantic_class_rank(item.get("stimulus_semantic_class"))
            for item in normalized_summaries
        )
        semantic_scope_count = sum(
            self._semantic_scope_rank(item.get("oracle_observation_scope"))
            + self._semantic_scope_rank(item.get("stimulus_drive_scope"))
            for item in normalized_summaries
        )
        semantic_quality_rank = sum(
            self._oracle_strictness_rank(item.get("oracle_strictness"))
            + self._stimulus_determinism_rank(item.get("stimulus_determinism"))
            for item in normalized_summaries
        )
        referent_summaries = metadata.get("authored_content_referent_summary")
        if not isinstance(referent_summaries, dict):
            referent_summaries = {}
        normalized_referent_items = [
            (str(kind or "").strip().lower(), dict(item))
            for kind, item in referent_summaries.items()
            if isinstance(item, dict)
        ]
        normalized_referent_summaries = [item for _, item in normalized_referent_items]
        if not normalized_summaries and not normalized_referent_summaries:
            return (
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
            )
        referent_kind_ranks = [
            self._referent_kind_rank(item.get("referent_kind"), contract_kind=kind)
            for kind, item in normalized_referent_items
        ]
        referent_stability_ranks = [
            self._referent_stability_rank(item.get("referent_stability"))
            for item in normalized_referent_summaries
        ]
        referent_reuse_ranks = [
            self._referent_reuse_mode_rank(item.get("referent_reuse_mode"))
            for item in normalized_referent_summaries
        ]
        referent_origin_ranks = [
            self._referent_origin_rank(item.get("referent_origin"))
            for item in normalized_referent_summaries
        ]
        referent_scope_ranks = [
            self._contract_scope_rank(
                item.get("referent_scope"),
                target_domain=target_domain,
            )
            for item in normalized_referent_summaries
        ]
        referent_surface_count = sum(
            len(self._normalize_referent_surface_refs(item.get("referent_surface_refs")))
            for item in normalized_referent_summaries
        )
        referent_basis_count = sum(
            1
            for item in normalized_referent_summaries
            if str(item.get("referent_basis_ref") or "").strip()
        )
        referent_gap_count = sum(
            len(
                [
                    code
                    for code in self._coerce_string_list(item.get("referent_gap_codes"))
                    if isinstance(code, str) and code
                ]
            )
            for item in normalized_referent_summaries
        )
        return (
            len(normalized_summaries),
            min(status_ranks) if status_ranks else 0,
            sum(status_ranks),
            min(semantic_status_ranks) if semantic_status_ranks else 0,
            sum(semantic_status_ranks),
            oracle_semantic_class_rank,
            stimulus_semantic_class_rank,
            semantic_scope_count,
            min(binding_ranks) if binding_ranks else 0,
            min(source_ranks) if source_ranks else 0,
            min(scope_ranks) if scope_ranks else 0,
            basis_count,
            semantic_basis_count,
            semantic_quality_rank,
            len(normalized_referent_summaries),
            min(referent_kind_ranks) if referent_kind_ranks else 0,
            sum(referent_kind_ranks),
            min(referent_stability_ranks) if referent_stability_ranks else 0,
            sum(referent_stability_ranks),
            min(referent_reuse_ranks) if referent_reuse_ranks else 0,
            min(referent_origin_ranks) if referent_origin_ranks else 0,
            min(referent_scope_ranks) if referent_scope_ranks else 0,
            referent_surface_count,
            referent_basis_count,
            -semantic_gap_count,
            -referent_gap_count,
            -gap_count,
            1
            if (
                not metadata.get("contract_requires_user_input")
                and not metadata.get("semantic_requires_user_input")
                and not metadata.get("referent_requires_user_input")
            )
            else 0,
            self._contract_selection_status_rank(metadata.get("status")),
        )

    def _select_matching_contract_validation_payload(
        self,
        validations: list[StructuredObject],
        *,
        explicit_ref: str | None,
        contract_kind: str,
        contract_ref: str | None,
    ) -> StructuredObject | None:
        explicit_text = str(explicit_ref or "").strip()
        if explicit_text:
            for item in validations:
                validation_ref = str(
                    item.get("validation_ref") or item.get("contract_validation_ref") or item.get("ref_id") or ""
                ).strip()
                if validation_ref == explicit_text:
                    return dict(item)

        contract_text = str(contract_ref or "").strip()
        if not contract_text:
            return None
        matches: list[StructuredObject] = []
        for item in validations:
            if str(item.get("contract_kind") or "").strip().lower() != contract_kind:
                continue
            if str(item.get("contract_ref") or "").strip() != contract_text:
                continue
            matches.append(dict(item))
        if not matches:
            return None
        return sorted(
            matches,
            key=lambda item: (
                self._contract_validation_status_rank(item.get("validation_status")),
                self._contract_binding_mode_rank(item.get("binding_mode")),
                1 if str(item.get("contract_source") or "").strip().lower() == "user_authored" else 0,
                str(item.get("validation_ref") or item.get("contract_validation_ref") or item.get("ref_id") or ""),
            ),
            reverse=True,
        )[0]

    def _contract_scope_target_disposition(
        self,
        *,
        contract_scope: str | None,
        target_domain: str,
    ) -> str:
        scope = self._normalize_contract_scope(contract_scope)
        if scope is None:
            return "neutral"
        if target_domain == "design_block_design":
            return "neutral" if scope in {"integration", "system"} else "blocked"
        if target_domain == "design_ip":
            return "neutral" if scope == "unit" else "requires_confirmation"
        return "neutral"

    def _referent_scope_target_disposition(
        self,
        *,
        referent_scope: str | None,
        target_domain: str,
    ) -> str:
        return self._contract_scope_target_disposition(
            contract_scope=referent_scope,
            target_domain=target_domain,
        )

    def _referent_surface_target_disposition(
        self,
        *,
        referent_surface_refs: list[str],
        target_surface_refs: set[str],
    ) -> str:
        normalized = {
            item
            for item in self._normalize_referent_surface_refs(referent_surface_refs)
            if isinstance(item, str) and item
        }
        if not normalized or not target_surface_refs:
            return "neutral"
        return "neutral" if normalized & target_surface_refs else "blocked"

    def _select_matching_authored_content_referent_payload(
        self,
        referents: list[StructuredObject],
        *,
        explicit_ref: str | None,
        referent_kind: str,
        contract_validation_ref: str | None,
        contract_ref: str | None,
    ) -> StructuredObject | None:
        explicit_text = str(explicit_ref or "").strip()
        if explicit_text:
            for item in referents:
                referent_ref = str(item.get("referent_ref") or item.get("ref_id") or item.get("id") or "").strip()
                if referent_ref == explicit_text:
                    return dict(item)

        validation_text = str(contract_validation_ref or "").strip()
        if validation_text:
            for item in referents:
                if str(item.get("contract_validation_ref") or "").strip() == validation_text:
                    return dict(item)

        contract_text = str(contract_ref or "").strip()
        matches: list[StructuredObject] = []
        for item in referents:
            if str(item.get("referent_kind") or "").strip().lower() != referent_kind:
                continue
            item_contract_ref = str(item.get("contract_ref") or "").strip()
            if contract_text and item_contract_ref and item_contract_ref != contract_text:
                continue
            matches.append(dict(item))
        if not matches:
            return None
        return sorted(
            matches,
            key=lambda item: (
                self._referent_stability_rank(item.get("referent_stability")),
                self._referent_reuse_mode_rank(item.get("referent_reuse_mode")),
                self._referent_origin_rank(item.get("referent_origin")),
                1 if self._normalize_referent_scope(item.get("referent_scope")) is not None else 0,
                1 if str(item.get("referent_basis_ref") or "").strip() else 0,
                len(self._normalize_referent_surface_refs(item.get("referent_surface_refs"))),
                -len([code for code in self._coerce_string_list(item.get("referent_gap_codes")) if isinstance(code, str) and code]),
                str(item.get("referent_ref") or item.get("ref_id") or item.get("id") or ""),
            ),
            reverse=True,
        )[0]

    def _collect_contract_validation_metadata(
        self,
        context: WorkflowContext,
        *,
        selected_coverage_proof: StructuredObject,
        expected_behavior_ref: str | None,
        stimulus_mapping_ref: str | None,
        target_domain: str,
        expected_behavior_source: str | None = None,
        stimulus_mapping_source: str | None = None,
        candidate: StructuredObject | None = None,
    ) -> StructuredObject:
        proof = dict(selected_coverage_proof or {})
        candidate_payload = dict(candidate or {})
        validations = self._resolve_contract_validation_payloads(context)
        referents = self._resolve_authored_content_referent_payloads(context)
        target_surface_refs = self._collect_semantic_target_surface_refs(
            selected_coverage_proof=proof,
            candidate=candidate_payload,
        )

        explicit_oracle_validation_ref = (
            str(
                candidate_payload.get("oracle_contract_validation_ref")
                or proof.get("oracle_contract_validation_ref")
                or ""
            ).strip()
            or None
        )
        explicit_stimulus_validation_ref = (
            str(
                candidate_payload.get("stimulus_contract_validation_ref")
                or proof.get("stimulus_contract_validation_ref")
                or ""
            ).strip()
            or None
        )
        explicit_oracle_referent_ref = (
            str(
                candidate_payload.get("oracle_referent_ref")
                or proof.get("oracle_referent_ref")
                or ""
            ).strip()
            or None
        )
        explicit_stimulus_referent_ref = (
            str(
                candidate_payload.get("stimulus_referent_ref")
                or proof.get("stimulus_referent_ref")
                or ""
            ).strip()
            or None
        )

        summaries: StructuredObject = {}
        refs: list[str] = []
        basis_refs: list[str] = []
        gap_codes: list[str] = []
        gap_families: list[str] = []
        statuses: StructuredObject = {}
        binding_modes: StructuredObject = {}
        scopes: StructuredObject = {}
        sources: StructuredObject = {}
        semantic_statuses: StructuredObject = {}
        semantic_classes: StructuredObject = {}
        semantic_scopes: StructuredObject = {}
        semantic_basis_refs: list[str] = []
        semantic_gap_codes: list[str] = []
        semantic_gap_families: list[str] = []
        semantic_selection_trace: list[str] = []
        referent_summaries: StructuredObject = {}
        referent_refs: list[str] = []
        referent_basis_refs: list[str] = []
        referent_gap_codes: list[str] = []
        referent_gap_families: list[str] = []
        referent_origins: StructuredObject = {}
        referent_scopes: StructuredObject = {}
        referent_surface_refs: StructuredObject = {}
        referent_reuse_modes: StructuredObject = {}
        referent_stabilities: StructuredObject = {}
        referent_selection_trace: list[str] = []
        blocked_contract_gap_codes: list[str] = []
        confirmation_contract_gap_codes: list[str] = []
        requires_input_contract_gap_codes: list[str] = []
        blocked_contract_kinds: list[str] = []
        confirmation_contract_kinds: list[str] = []
        requires_input_contract_kinds: list[str] = []
        blocked_semantic_gap_codes: list[str] = []
        confirmation_semantic_gap_codes: list[str] = []
        requires_input_semantic_gap_codes: list[str] = []
        blocked_semantic_kinds: list[str] = []
        confirmation_semantic_kinds: list[str] = []
        requires_input_semantic_kinds: list[str] = []
        blocked_referent_gap_codes: list[str] = []
        confirmation_referent_gap_codes: list[str] = []
        requires_input_referent_gap_codes: list[str] = []
        blocked_referent_kinds: list[str] = []
        confirmation_referent_kinds: list[str] = []
        requires_input_referent_kinds: list[str] = []
        selection_trace: list[str] = []
        missing_fields: list[str] = []
        blocked_reason: StructuredObject | None = None
        requires_confirmation = False
        requires_user_input = False
        semantic_requires_confirmation = False
        semantic_requires_user_input = False
        referent_requires_confirmation = False
        referent_requires_user_input = False
        oracle_semantic_class: str | None = None
        oracle_observation_scope: str | None = None
        oracle_strictness: str | None = None
        stimulus_semantic_class: str | None = None
        stimulus_drive_scope: str | None = None
        stimulus_determinism: str | None = None

        for contract_kind, contract_ref, explicit_ref, explicit_referent_ref, source_label in (
            (
                "oracle",
                expected_behavior_ref,
                explicit_oracle_validation_ref,
                explicit_oracle_referent_ref,
                expected_behavior_source,
            ),
            (
                "stimulus",
                stimulus_mapping_ref,
                explicit_stimulus_validation_ref,
                explicit_stimulus_referent_ref,
                stimulus_mapping_source,
            ),
        ):
            validation = self._select_matching_contract_validation_payload(
                validations,
                explicit_ref=explicit_ref,
                contract_kind=contract_kind,
                contract_ref=contract_ref,
            )
            if validation is None:
                if explicit_ref:
                    refs.append(explicit_ref)
                    requires_confirmation = True
                    confirmation_contract_kinds.append(contract_kind)
                    selection_trace.append(f"{contract_kind}:validation_ref_unresolved")
                continue

            validation_ref = (
                str(validation.get("validation_ref") or validation.get("contract_validation_ref") or validation.get("ref_id") or "")
                .strip()
                or explicit_ref
            )
            if validation_ref:
                refs.append(validation_ref)

            status = str(validation.get("validation_status") or "").strip().lower() or "conservative"
            binding_mode = str(validation.get("binding_mode") or "").strip().lower() or None
            contract_scope = self._normalize_contract_scope(validation.get("contract_scope"))
            contract_source = str(validation.get("contract_source") or "").strip().lower() or None
            validation_basis_ref = str(validation.get("validation_basis_ref") or "").strip() or None
            validation_gap_codes = self._normalize_contract_validation_gap_codes(
                validation.get("validation_gap_codes")
            )
            validation_gap_families = self._derive_contract_gap_families_from_codes(validation_gap_codes)
            semantic_status = str(validation.get("semantic_validation_status") or "").strip().lower() or None
            semantic_basis_ref = str(validation.get("semantic_basis_ref") or "").strip() or None
            normalized_semantic_gap_codes = self._normalize_semantic_validation_gap_codes(
                validation.get("semantic_gap_codes")
            )
            normalized_semantic_gap_families = self._derive_semantic_gap_families_from_codes(
                normalized_semantic_gap_codes
            )
            current_oracle_semantic_class = str(validation.get("oracle_semantic_class") or "").strip().lower() or None
            current_oracle_observation_scope = self._normalize_semantic_surface_scope(
                validation.get("oracle_observation_scope")
            )
            current_oracle_strictness = str(validation.get("oracle_strictness") or "").strip().lower() or None
            current_stimulus_semantic_class = (
                str(validation.get("stimulus_semantic_class") or "").strip().lower() or None
            )
            current_stimulus_drive_scope = self._normalize_semantic_surface_scope(
                validation.get("stimulus_drive_scope")
            )
            current_stimulus_determinism = (
                str(validation.get("stimulus_determinism") or "").strip().lower() or None
            )
            referent = self._select_matching_authored_content_referent_payload(
                referents,
                explicit_ref=explicit_referent_ref,
                referent_kind="oracle_asset" if contract_kind == "oracle" else "stimulus_asset",
                contract_validation_ref=validation_ref,
                contract_ref=str(validation.get("contract_ref") or contract_ref or "").strip() or None,
            )
            referent_ref = (
                str((referent or {}).get("referent_ref") or explicit_referent_ref or "").strip()
                or None
            )
            referent_kind = str((referent or {}).get("referent_kind") or "").strip().lower() or (
                "oracle_asset" if contract_kind == "oracle" else "stimulus_asset"
            )
            referent_origin = str((referent or {}).get("referent_origin") or "").strip().lower() or None
            referent_scope = self._normalize_referent_scope((referent or {}).get("referent_scope"))
            normalized_referent_surface_refs = self._normalize_referent_surface_refs(
                (referent or {}).get("referent_surface_refs")
            )
            referent_reuse_mode = str((referent or {}).get("referent_reuse_mode") or "").strip().lower() or None
            referent_stability = str((referent or {}).get("referent_stability") or "").strip().lower() or None
            referent_basis_ref = str((referent or {}).get("referent_basis_ref") or "").strip() or None
            normalized_referent_gap_codes = [
                item
                for item in dict.fromkeys(self._coerce_string_list((referent or {}).get("referent_gap_codes")))
                if isinstance(item, str) and item
            ]
            normalized_referent_gap_families = self._derive_referent_gap_families_from_codes(
                normalized_referent_gap_codes
            )
            semantic_summary_present = any(
                (
                    semantic_status,
                    semantic_basis_ref,
                    normalized_semantic_gap_codes,
                    current_oracle_semantic_class,
                    current_oracle_observation_scope,
                    current_oracle_strictness,
                    current_stimulus_semantic_class,
                    current_stimulus_drive_scope,
                    current_stimulus_determinism,
                )
            )
            referent_summary_present = any(
                (
                    referent_ref,
                    referent_origin,
                    referent_scope,
                    normalized_referent_surface_refs,
                    referent_reuse_mode,
                    referent_stability,
                    referent_basis_ref,
                    normalized_referent_gap_codes,
                )
            )

            summaries[contract_kind] = {
                "validation_ref": validation_ref,
                "contract_ref": str(validation.get("contract_ref") or contract_ref or "").strip() or None,
                "contract_kind": contract_kind,
                "contract_source": contract_source,
                "contract_scope": contract_scope,
                "binding_mode": binding_mode,
                "validation_status": status,
                "validation_basis_ref": validation_basis_ref,
                "validation_gap_codes": list(validation_gap_codes),
                "semantic_validation_status": semantic_status,
                "semantic_basis_ref": semantic_basis_ref,
                "semantic_gap_codes": list(normalized_semantic_gap_codes),
                "oracle_semantic_class": current_oracle_semantic_class,
                "oracle_observation_scope": current_oracle_observation_scope,
                "oracle_strictness": current_oracle_strictness,
                "stimulus_semantic_class": current_stimulus_semantic_class,
                "stimulus_drive_scope": current_stimulus_drive_scope,
                "stimulus_determinism": current_stimulus_determinism,
                "selected_ref_source": source_label,
            }
            statuses[contract_kind] = status
            if binding_mode is not None:
                binding_modes[contract_kind] = binding_mode
            if contract_scope is not None:
                scopes[contract_kind] = contract_scope
            if contract_source is not None:
                sources[contract_kind] = contract_source
            if validation_basis_ref:
                basis_refs.append(validation_basis_ref)
            gap_codes.extend(validation_gap_codes)
            gap_families.extend(validation_gap_families)
            selection_trace.append(f"{contract_kind}:{status}")
            if binding_mode:
                selection_trace.append(f"{contract_kind}_binding:{binding_mode}")
            if semantic_summary_present:
                semantic_selection_trace.append(
                    f"{contract_kind}_semantic:{semantic_status or 'present'}"
                )
            if semantic_status is not None:
                semantic_statuses[contract_kind] = semantic_status
            if semantic_basis_ref:
                semantic_basis_refs.append(semantic_basis_ref)
            semantic_gap_codes.extend(normalized_semantic_gap_codes)
            semantic_gap_families.extend(normalized_semantic_gap_families)
            if referent_summary_present:
                referent_summaries[contract_kind] = {
                    "referent_ref": referent_ref,
                    "referent_kind": referent_kind,
                    "referent_origin": referent_origin,
                    "referent_scope": referent_scope,
                    "referent_surface_refs": list(normalized_referent_surface_refs),
                    "referent_reuse_mode": referent_reuse_mode,
                    "referent_stability": referent_stability,
                    "referent_basis_ref": referent_basis_ref,
                    "referent_gap_codes": list(normalized_referent_gap_codes),
                    "selected_ref_source": source_label,
                }
                referent_selection_trace.append(f"{contract_kind}_referent:{referent_stability or 'present'}")
                if referent_reuse_mode:
                    referent_selection_trace.append(f"{contract_kind}_referent_reuse:{referent_reuse_mode}")
            elif explicit_referent_ref:
                referent_selection_trace.append(f"{contract_kind}_referent:unresolved")
                referent_requires_confirmation = True
                requires_confirmation = True
                confirmation_referent_kinds.append(contract_kind)
            if referent_ref:
                referent_refs.append(referent_ref)
            if referent_origin is not None:
                referent_origins[contract_kind] = referent_origin
            if referent_scope is not None:
                referent_scopes[contract_kind] = referent_scope
            if normalized_referent_surface_refs:
                referent_surface_refs[contract_kind] = list(normalized_referent_surface_refs)
            if referent_reuse_mode is not None:
                referent_reuse_modes[contract_kind] = referent_reuse_mode
            if referent_stability is not None:
                referent_stabilities[contract_kind] = referent_stability
            if referent_basis_ref:
                referent_basis_refs.append(referent_basis_ref)
            referent_gap_codes.extend(normalized_referent_gap_codes)
            referent_gap_families.extend(normalized_referent_gap_families)

            if contract_kind == "oracle":
                if current_oracle_semantic_class is not None:
                    oracle_semantic_class = current_oracle_semantic_class
                    semantic_classes[contract_kind] = current_oracle_semantic_class
                if current_oracle_observation_scope is not None:
                    oracle_observation_scope = current_oracle_observation_scope
                    semantic_scopes[contract_kind] = current_oracle_observation_scope
                if current_oracle_strictness is not None:
                    oracle_strictness = current_oracle_strictness
            else:
                if current_stimulus_semantic_class is not None:
                    stimulus_semantic_class = current_stimulus_semantic_class
                    semantic_classes[contract_kind] = current_stimulus_semantic_class
                if current_stimulus_drive_scope is not None:
                    stimulus_drive_scope = current_stimulus_drive_scope
                    semantic_scopes[contract_kind] = current_stimulus_drive_scope
                if current_stimulus_determinism is not None:
                    stimulus_determinism = current_stimulus_determinism

            if status == "invalid":
                blocked_contract_kinds.append(contract_kind)
                blocked_contract_gap_codes.extend(validation_gap_codes or ["contract_scope_mismatch"])
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "contract_validation_invalid",
                        "message": "Oracle or stimulus contract validation is invalid for the selected post-design simulation revalidation context.",
                        "contract_kind": contract_kind,
                    }
            elif status == "ambiguous":
                requires_user_input = True
                requires_input_contract_kinds.append(contract_kind)
                requires_input_contract_gap_codes.extend(
                    validation_gap_codes or ["multiple_contract_candidates", "binding_not_unique"]
                )
                missing_fields.append(f"{contract_kind}_contract_binding")
            elif status == "conservative":
                requires_confirmation = True
                confirmation_contract_kinds.append(contract_kind)

            for gap_code in validation_gap_codes:
                if gap_code == "contract_scope_mismatch":
                    blocked_contract_kinds.append(contract_kind)
                    blocked_contract_gap_codes.append(gap_code)
                    if blocked_reason is None:
                        blocked_reason = {
                            "reason": "contract_validation_invalid",
                            "message": "Oracle or stimulus contract scope conflicts with the selected post-design simulation revalidation target.",
                            "contract_kind": contract_kind,
                        }
                elif gap_code in {"multiple_contract_candidates", "binding_not_unique"}:
                    requires_user_input = True
                    requires_input_contract_kinds.append(contract_kind)
                    requires_input_contract_gap_codes.append(gap_code)
                    missing_fields.append(f"{contract_kind}_contract_binding")
                elif gap_code in {
                    "no_user_authored_contract_found",
                    "contract_ref_semantic_freeze",
                    "contract_binding_inferred",
                    "contract_content_unvalidated",
                }:
                    requires_confirmation = True
                    confirmation_contract_kinds.append(contract_kind)
                    confirmation_contract_gap_codes.append(gap_code)

            if binding_mode in {"inventory_singleton", "compatibility_fallback"}:
                requires_confirmation = True
                confirmation_contract_kinds.append(contract_kind)
            elif binding_mode == "candidate_selected":
                if status == "validated":
                    requires_confirmation = True
                    confirmation_contract_kinds.append(contract_kind)
                else:
                    requires_user_input = True
                    requires_input_contract_kinds.append(contract_kind)
                    missing_fields.append(f"{contract_kind}_contract_binding")

            scope_disposition = self._contract_scope_target_disposition(
                contract_scope=contract_scope,
                target_domain=target_domain,
            )
            if scope_disposition == "blocked":
                blocked_contract_kinds.append(contract_kind)
                blocked_contract_gap_codes.append("contract_scope_mismatch")
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "contract_scope_not_suitable",
                        "message": "Validated oracle or stimulus contract scope is below the policy boundary required for block-design simulation revalidation.",
                        "contract_kind": contract_kind,
                    }
            elif scope_disposition == "requires_confirmation":
                requires_confirmation = True
                confirmation_contract_kinds.append(contract_kind)

            if semantic_status == "invalid":
                blocked_semantic_kinds.append(contract_kind)
                blocked_semantic_gap_codes.extend(normalized_semantic_gap_codes or ["semantic_scope_mismatch"])
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "semantic_validation_invalid",
                        "message": "Oracle or stimulus semantic validation is invalid for the selected post-design simulation revalidation context.",
                        "contract_kind": contract_kind,
                    }
            elif semantic_status == "ambiguous":
                semantic_requires_user_input = True
                requires_user_input = True
                requires_input_semantic_kinds.append(contract_kind)
                requires_input_semantic_gap_codes.extend(
                    normalized_semantic_gap_codes or ["semantic_multiple_class_candidates"]
                )
                missing_fields.append(f"{contract_kind}_semantic_interpretation")
            elif semantic_status == "conservative":
                semantic_requires_confirmation = True
                requires_confirmation = True
                confirmation_semantic_kinds.append(contract_kind)

            for gap_code in normalized_semantic_gap_codes:
                if gap_code == "semantic_scope_mismatch":
                    blocked_semantic_kinds.append(contract_kind)
                    blocked_semantic_gap_codes.append(gap_code)
                    if blocked_reason is None:
                        blocked_reason = {
                            "reason": "semantic_scope_mismatch",
                            "message": "Oracle or stimulus semantic scope conflicts with the selected post-design simulation revalidation target.",
                            "contract_kind": contract_kind,
                        }
                elif gap_code in {"semantic_multiple_class_candidates", "semantic_binding_not_unique"}:
                    semantic_requires_user_input = True
                    requires_user_input = True
                    requires_input_semantic_kinds.append(contract_kind)
                    requires_input_semantic_gap_codes.append(gap_code)
                    missing_fields.append(f"{contract_kind}_semantic_interpretation")
                elif gap_code in {
                    "semantic_content_unavailable",
                    "semantic_ref_semantic_freeze",
                    "semantic_scope_inferred_from_context",
                    "semantic_observation_scope_inferred_from_context",
                    "semantic_drive_scope_inferred_from_context",
                    "semantic_observation_scope_missing",
                    "semantic_drive_scope_missing",
                    "semantic_content_parse_shallow",
                    "semantic_strictness_unknown",
                    "semantic_determinism_unknown",
                }:
                    semantic_requires_confirmation = True
                    requires_confirmation = True
                    confirmation_semantic_kinds.append(contract_kind)
                    confirmation_semantic_gap_codes.append(gap_code)

            semantic_scope_disposition = self._semantic_scope_target_disposition(
                semantic_scope=(
                    current_oracle_observation_scope
                    if contract_kind == "oracle"
                    else current_stimulus_drive_scope
                ),
                target_surface_refs=target_surface_refs,
            )
            if semantic_scope_disposition == "blocked":
                blocked_semantic_kinds.append(contract_kind)
                blocked_semantic_gap_codes.append("semantic_scope_mismatch")
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "semantic_scope_not_suitable",
                        "message": "Oracle or stimulus semantic scope does not align with the selected reusable simulation target surfaces.",
                        "contract_kind": contract_kind,
                    }

            if contract_kind == "oracle" and current_oracle_strictness in {"tolerant", "advisory"}:
                semantic_requires_confirmation = True
                requires_confirmation = True
                confirmation_semantic_kinds.append(contract_kind)
            if contract_kind == "stimulus" and current_stimulus_determinism in {
                "bounded_nondeterministic",
                "environment_dependent",
            }:
                semantic_requires_confirmation = True
                requires_confirmation = True
                confirmation_semantic_kinds.append(contract_kind)

            if referent_stability == "invalid":
                blocked_referent_kinds.append(contract_kind)
                blocked_referent_gap_codes.extend(
                    normalized_referent_gap_codes or ["referent_scope_mismatch"]
                )
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "referent_freeze_invalid",
                        "message": "Authored-content referent freeze is invalid for the selected post-design simulation revalidation context.",
                        "contract_kind": contract_kind,
                    }
            elif referent_stability == "ambiguous":
                referent_requires_user_input = True
                requires_user_input = True
                requires_input_referent_kinds.append(contract_kind)
                requires_input_referent_gap_codes.extend(
                    normalized_referent_gap_codes or ["referent_candidate_not_unique"]
                )
                missing_fields.append(f"{contract_kind}_referent_binding")
            elif referent_stability == "conservative":
                referent_requires_confirmation = True
                requires_confirmation = True
                confirmation_referent_kinds.append(contract_kind)

            for gap_code in normalized_referent_gap_codes:
                if gap_code in {"referent_scope_mismatch", "referent_semantic_invalid"}:
                    blocked_referent_kinds.append(contract_kind)
                    blocked_referent_gap_codes.append(gap_code)
                    if blocked_reason is None:
                        blocked_reason = {
                            "reason": (
                                "referent_scope_not_suitable"
                                if gap_code == "referent_scope_mismatch"
                                else "referent_freeze_invalid"
                            ),
                            "message": "Authored-content referent freeze does not match the active post-design simulation revalidation target.",
                            "contract_kind": contract_kind,
                        }
                elif gap_code in {"referent_candidate_not_unique", "referent_semantic_ambiguous"}:
                    referent_requires_user_input = True
                    requires_user_input = True
                    requires_input_referent_kinds.append(contract_kind)
                    requires_input_referent_gap_codes.append(gap_code)
                    missing_fields.append(f"{contract_kind}_referent_binding")
                elif gap_code in {
                    "referent_missing_user_authored_basis",
                    "referent_compatibility_only",
                    "referent_binding_inferred",
                    "referent_surface_inferred",
                    "referent_surface_missing",
                    "referent_semantic_shallow",
                }:
                    referent_requires_confirmation = True
                    requires_confirmation = True
                    confirmation_referent_kinds.append(contract_kind)
                    confirmation_referent_gap_codes.append(gap_code)

            referent_scope_disposition = self._referent_scope_target_disposition(
                referent_scope=referent_scope,
                target_domain=target_domain,
            )
            if referent_scope_disposition == "blocked":
                blocked_referent_kinds.append(contract_kind)
                blocked_referent_gap_codes.append("referent_scope_mismatch")
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "referent_scope_not_suitable",
                        "message": "Authored-content referent scope is below the policy boundary required for the selected post-design simulation revalidation target.",
                        "contract_kind": contract_kind,
                    }
            elif referent_scope_disposition == "requires_confirmation":
                referent_requires_confirmation = True
                requires_confirmation = True
                confirmation_referent_kinds.append(contract_kind)

            referent_surface_disposition = self._referent_surface_target_disposition(
                referent_surface_refs=normalized_referent_surface_refs,
                target_surface_refs=target_surface_refs,
            )
            if referent_surface_disposition == "blocked":
                blocked_referent_kinds.append(contract_kind)
                blocked_referent_gap_codes.append("referent_scope_mismatch")
                if blocked_reason is None:
                    blocked_reason = {
                        "reason": "referent_surface_not_suitable",
                        "message": "Authored-content referent surfaces do not align with the selected reusable simulation target surfaces.",
                        "contract_kind": contract_kind,
                    }

            if referent_reuse_mode in {"proof_pinned_reuse", "compatibility_reuse"}:
                referent_requires_confirmation = True
                requires_confirmation = True
                confirmation_referent_kinds.append(contract_kind)
            elif referent_reuse_mode == "candidate_reuse" and not referent_requires_user_input:
                referent_requires_confirmation = True
                requires_confirmation = True
                confirmation_referent_kinds.append(contract_kind)

        refs = [item for item in dict.fromkeys(refs) if isinstance(item, str) and item]
        basis_refs = [item for item in dict.fromkeys(basis_refs) if isinstance(item, str) and item]
        gap_codes = [item for item in dict.fromkeys(gap_codes) if isinstance(item, str) and item]
        gap_families = list(dict.fromkeys(gap_families))
        semantic_basis_refs = [
            item for item in dict.fromkeys(semantic_basis_refs) if isinstance(item, str) and item
        ]
        semantic_gap_codes = [
            item for item in dict.fromkeys(semantic_gap_codes) if isinstance(item, str) and item
        ]
        semantic_gap_families = list(dict.fromkeys(semantic_gap_families))
        referent_refs = [item for item in dict.fromkeys(referent_refs) if isinstance(item, str) and item]
        referent_basis_refs = [
            item for item in dict.fromkeys(referent_basis_refs) if isinstance(item, str) and item
        ]
        referent_gap_codes = [
            item for item in dict.fromkeys(referent_gap_codes) if isinstance(item, str) and item
        ]
        referent_gap_families = list(dict.fromkeys(referent_gap_families))
        blocked_contract_gap_codes = list(dict.fromkeys(blocked_contract_gap_codes))
        confirmation_contract_gap_codes = list(dict.fromkeys(confirmation_contract_gap_codes))
        requires_input_contract_gap_codes = list(dict.fromkeys(requires_input_contract_gap_codes))
        blocked_contract_kinds = list(dict.fromkeys(blocked_contract_kinds))
        confirmation_contract_kinds = list(dict.fromkeys(confirmation_contract_kinds))
        requires_input_contract_kinds = list(dict.fromkeys(requires_input_contract_kinds))
        blocked_semantic_gap_codes = list(dict.fromkeys(blocked_semantic_gap_codes))
        confirmation_semantic_gap_codes = list(dict.fromkeys(confirmation_semantic_gap_codes))
        requires_input_semantic_gap_codes = list(dict.fromkeys(requires_input_semantic_gap_codes))
        blocked_semantic_kinds = list(dict.fromkeys(blocked_semantic_kinds))
        confirmation_semantic_kinds = list(dict.fromkeys(confirmation_semantic_kinds))
        requires_input_semantic_kinds = list(dict.fromkeys(requires_input_semantic_kinds))
        blocked_referent_gap_codes = list(dict.fromkeys(blocked_referent_gap_codes))
        confirmation_referent_gap_codes = list(dict.fromkeys(confirmation_referent_gap_codes))
        requires_input_referent_gap_codes = list(dict.fromkeys(requires_input_referent_gap_codes))
        blocked_referent_kinds = list(dict.fromkeys(blocked_referent_kinds))
        confirmation_referent_kinds = list(dict.fromkeys(confirmation_referent_kinds))
        requires_input_referent_kinds = list(dict.fromkeys(requires_input_referent_kinds))
        selection_trace = list(dict.fromkeys(selection_trace))
        semantic_selection_trace = list(dict.fromkeys(semantic_selection_trace))
        referent_selection_trace = list(dict.fromkeys(referent_selection_trace))
        missing_fields = list(dict.fromkeys(missing_fields))

        status = "neutral"
        if (
            blocked_reason is not None
            or blocked_contract_kinds
            or blocked_contract_gap_codes
            or blocked_semantic_kinds
            or blocked_semantic_gap_codes
            or blocked_referent_kinds
            or blocked_referent_gap_codes
        ):
            status = "blocked"
        elif (
            requires_user_input
            or requires_input_contract_gap_codes
            or semantic_requires_user_input
            or requires_input_semantic_gap_codes
            or referent_requires_user_input
            or requires_input_referent_gap_codes
        ):
            status = "requires_user_input"
        elif (
            requires_confirmation
            or confirmation_contract_gap_codes
            or semantic_requires_confirmation
            or confirmation_semantic_gap_codes
            or referent_requires_confirmation
            or confirmation_referent_gap_codes
        ):
            status = "requires_confirmation"

        contract_requires_user_input = bool(
            requires_input_contract_gap_codes
            or requires_input_contract_kinds
            or any(item == "ambiguous" for item in statuses.values())
            or any(
                mode == "candidate_selected" and statuses.get(kind) != "validated"
                for kind, mode in binding_modes.items()
            )
        )
        contract_requires_confirmation = bool(
            confirmation_contract_gap_codes
            or confirmation_contract_kinds
            or any(item == "conservative" for item in statuses.values())
            or any(
                mode in {"inventory_singleton", "compatibility_fallback"}
                for mode in binding_modes.values()
            )
            or any(
                mode == "candidate_selected" and statuses.get(kind) == "validated"
                for kind, mode in binding_modes.items()
            )
            or any(
                self._contract_scope_target_disposition(
                    contract_scope=scope,
                    target_domain=target_domain,
                )
                == "requires_confirmation"
                for scope in scopes.values()
            )
        )
        referent_requires_user_input = bool(
            referent_requires_user_input
            or requires_input_referent_gap_codes
            or requires_input_referent_kinds
            or any(item == "ambiguous" for item in referent_stabilities.values())
        )
        referent_requires_confirmation = bool(
            referent_requires_confirmation
            or confirmation_referent_gap_codes
            or confirmation_referent_kinds
            or any(item == "conservative" for item in referent_stabilities.values())
            or any(mode in {"proof_pinned_reuse", "compatibility_reuse", "candidate_reuse"} for mode in referent_reuse_modes.values())
            or any(
                self._referent_scope_target_disposition(
                    referent_scope=scope,
                    target_domain=target_domain,
                )
                == "requires_confirmation"
                for scope in referent_scopes.values()
            )
        )

        metadata: StructuredObject = {
            "status": status,
            "oracle_contract_validation_ref": (
                str((summaries.get("oracle") or {}).get("validation_ref") or explicit_oracle_validation_ref or "").strip()
                or None
            ),
            "stimulus_contract_validation_ref": (
                str((summaries.get("stimulus") or {}).get("validation_ref") or explicit_stimulus_validation_ref or "").strip()
                or None
            ),
            "contract_validation_refs": refs,
            "contract_validation_summary": summaries,
            "contract_validation_statuses": statuses,
            "contract_binding_modes": binding_modes,
            "contract_scopes": scopes,
            "contract_sources": sources,
            "contract_validation_basis_refs": basis_refs,
            "contract_validation_gap_codes": gap_codes,
            "contract_gap_families": gap_families,
            "oracle_semantic_class": oracle_semantic_class,
            "oracle_observation_scope": oracle_observation_scope,
            "oracle_strictness": oracle_strictness,
            "stimulus_semantic_class": stimulus_semantic_class,
            "stimulus_drive_scope": stimulus_drive_scope,
            "stimulus_determinism": stimulus_determinism,
            "semantic_validation_statuses": semantic_statuses,
            "semantic_classes": semantic_classes,
            "semantic_scopes": semantic_scopes,
            "semantic_validation_basis_refs": semantic_basis_refs,
            "semantic_gap_codes": semantic_gap_codes,
            "semantic_gap_families": semantic_gap_families,
            "oracle_referent_ref": (
                str((referent_summaries.get("oracle") or {}).get("referent_ref") or explicit_oracle_referent_ref or "").strip()
                or None
            ),
            "stimulus_referent_ref": (
                str((referent_summaries.get("stimulus") or {}).get("referent_ref") or explicit_stimulus_referent_ref or "").strip()
                or None
            ),
            "authored_content_referent_summary": referent_summaries,
            "referent_refs": referent_refs,
            "referent_origins": referent_origins,
            "referent_scopes": referent_scopes,
            "referent_surface_refs": referent_surface_refs,
            "referent_reuse_modes": referent_reuse_modes,
            "referent_stabilities": referent_stabilities,
            "referent_basis_refs": referent_basis_refs,
            "referent_gap_codes": referent_gap_codes,
            "referent_gap_families": referent_gap_families,
            "blocked_contract_gap_codes": blocked_contract_gap_codes,
            "confirmation_contract_gap_codes": confirmation_contract_gap_codes,
            "requires_input_contract_gap_codes": requires_input_contract_gap_codes,
            "blocked_contract_kinds": blocked_contract_kinds,
            "confirmation_contract_kinds": confirmation_contract_kinds,
            "requires_input_contract_kinds": requires_input_contract_kinds,
            "blocked_semantic_gap_codes": blocked_semantic_gap_codes,
            "confirmation_semantic_gap_codes": confirmation_semantic_gap_codes,
            "requires_input_semantic_gap_codes": requires_input_semantic_gap_codes,
            "blocked_semantic_kinds": blocked_semantic_kinds,
            "confirmation_semantic_kinds": confirmation_semantic_kinds,
            "requires_input_semantic_kinds": requires_input_semantic_kinds,
            "blocked_referent_gap_codes": blocked_referent_gap_codes,
            "confirmation_referent_gap_codes": confirmation_referent_gap_codes,
            "requires_input_referent_gap_codes": requires_input_referent_gap_codes,
            "blocked_referent_kinds": blocked_referent_kinds,
            "confirmation_referent_kinds": confirmation_referent_kinds,
            "requires_input_referent_kinds": requires_input_referent_kinds,
            "contract_selection_trace": selection_trace,
            "contract_requires_confirmation": contract_requires_confirmation,
            "contract_requires_user_input": contract_requires_user_input,
            "semantic_requires_confirmation": bool(
                semantic_requires_confirmation or bool(confirmation_semantic_gap_codes)
            ),
            "semantic_requires_user_input": bool(
                semantic_requires_user_input or bool(requires_input_semantic_gap_codes)
            ),
            "semantic_selection_trace": semantic_selection_trace,
            "referent_requires_confirmation": referent_requires_confirmation,
            "referent_requires_user_input": referent_requires_user_input,
            "referent_selection_trace": referent_selection_trace,
        }
        if blocked_reason is not None:
            metadata["blocked_reason"] = blocked_reason
        if missing_fields:
            metadata["missing_fields"] = missing_fields
        if status == "requires_user_input" and "message" not in metadata:
            metadata["message"] = (
                "Provide one stable oracle/stimulus authored-content binding and interpretation before workflow can trust the selected reusable simulation context."
            )
        return metadata

    def _contract_metadata_response_fragment(self, metadata: StructuredObject) -> StructuredObject:
        fragment: StructuredObject = {}
        for key in (
            "oracle_contract_validation_ref",
            "stimulus_contract_validation_ref",
            "oracle_referent_ref",
            "stimulus_referent_ref",
            "oracle_semantic_class",
            "oracle_observation_scope",
            "oracle_strictness",
            "stimulus_semantic_class",
            "stimulus_drive_scope",
            "stimulus_determinism",
            "contract_validation_summary",
            "contract_validation_statuses",
            "contract_binding_modes",
            "contract_scopes",
            "contract_sources",
            "contract_requires_confirmation",
            "contract_requires_user_input",
            "semantic_validation_statuses",
            "semantic_classes",
            "semantic_scopes",
            "semantic_requires_confirmation",
            "semantic_requires_user_input",
            "authored_content_referent_summary",
            "referent_origins",
            "referent_scopes",
            "referent_surface_refs",
            "referent_reuse_modes",
            "referent_stabilities",
            "referent_requires_confirmation",
            "referent_requires_user_input",
        ):
            value = metadata.get(key)
            if value is not None:
                fragment[key] = deepcopy(value)
        for key in (
            "contract_validation_refs",
            "contract_validation_basis_refs",
            "contract_validation_gap_codes",
            "contract_gap_families",
            "semantic_validation_basis_refs",
            "semantic_gap_codes",
            "semantic_gap_families",
            "blocked_contract_gap_codes",
            "confirmation_contract_gap_codes",
            "requires_input_contract_gap_codes",
            "blocked_contract_kinds",
            "confirmation_contract_kinds",
            "requires_input_contract_kinds",
            "contract_selection_trace",
            "blocked_semantic_gap_codes",
            "confirmation_semantic_gap_codes",
            "requires_input_semantic_gap_codes",
            "blocked_semantic_kinds",
            "confirmation_semantic_kinds",
            "requires_input_semantic_kinds",
            "semantic_selection_trace",
            "referent_refs",
            "referent_basis_refs",
            "referent_gap_codes",
            "referent_gap_families",
            "blocked_referent_gap_codes",
            "confirmation_referent_gap_codes",
            "requires_input_referent_gap_codes",
            "blocked_referent_kinds",
            "confirmation_referent_kinds",
            "requires_input_referent_kinds",
            "referent_selection_trace",
        ):
            if isinstance(metadata.get(key), list):
                fragment[key] = list(metadata.get(key) or [])
        return fragment

    def _coverage_proof_strength_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "strong":
            return 3
        if normalized == "moderate":
            return 2
        if normalized == "weak":
            return 1
        return 0

    def _coverage_proof_source_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized in {"user_declared", "workflow_derived"}:
            return 3
        if normalized == "adapter_reported":
            return 2
        if normalized == "system_inferred":
            return 1
        return 0

    def _post_design_coverage_scope_rank(
        self,
        value: Any,
        *,
        target_domain: str,
    ) -> int:
        normalized = str(value or "").strip().lower()
        if target_domain == "design_block_design":
            if normalized == "system_testbench":
                return 3
            if normalized == "integration_testbench":
                return 2
            return 0
        if normalized == "target_object":
            return 3
        if normalized == "interface_surface":
            return 2
        if normalized == "unit_testbench":
            return 1
        return 0

    def _context_signature_from_refs(
        self,
        *,
        testbench_ref: Any,
        expected_behavior_ref: Any,
        stimulus_mapping_ref: Any,
        coverage_scope: Any,
    ) -> tuple[str, str, str, str]:
        return (
            str(testbench_ref or "").strip(),
            str(expected_behavior_ref or "").strip(),
            str(stimulus_mapping_ref or "").strip(),
            str(coverage_scope or "").strip(),
        )

    def _unique_context_refs(self, value: Any) -> list[str]:
        return [
            item
            for item in dict.fromkeys(self._coerce_string_list(value))
            if isinstance(item, str) and item
        ]

    def _select_preferred_context_ref(
        self,
        *,
        direct_refs: list[tuple[str, Any, bool]],
        collection_refs: list[tuple[str, Any, bool]],
        ambiguous_field: str,
        missing_field: str,
        ambiguous_message: str,
    ) -> StructuredObject:
        for source, value, requires_confirmation in direct_refs:
            text = str(value or "").strip()
            if text:
                return {
                    "status": "selected",
                    "ref": text,
                    "source": source,
                    "requires_confirmation": requires_confirmation,
                }

        ambiguous_sources: list[str] = []
        for source, values, requires_confirmation in collection_refs:
            refs = self._unique_context_refs(values)
            if len(refs) == 1:
                return {
                    "status": "selected",
                    "ref": refs[0],
                    "source": source,
                    "requires_confirmation": requires_confirmation,
                }
            if len(refs) > 1:
                ambiguous_sources.append(source)

        if ambiguous_sources:
            return {
                "status": "requires_user_input",
                "missing_fields": [ambiguous_field],
                "message": ambiguous_message,
                "ambiguous_sources": ambiguous_sources,
            }

        return {
            "status": "missing",
            "missing_fields": [missing_field],
        }

    def _select_post_design_coverage_proof_arbitration(
        self,
        context: WorkflowContext,
        coverage_proofs: list[StructuredObject],
        *,
        target_refs: list[str],
        target_domain: str,
        accepted_scopes: set[str],
        preferred_testbench_refs: list[str] | None = None,
    ) -> StructuredObject:
        if not coverage_proofs:
            return {
                "status": "missing",
                "message": "No coverage proof candidates are available for post-design simulation revalidation.",
            }

        preferred_refs = {
            str(item).strip()
            for item in (preferred_testbench_refs or [])
            if isinstance(item, str) and str(item).strip()
        }
        scored: list[StructuredObject] = []
        for proof in coverage_proofs:
            matched_target_refs = self._coverage_target_matches(
                self._coerce_string_list(proof.get("target_object_refs")),
                target_refs=target_refs,
            )
            testbench_ref = str(proof.get("testbench_ref") or "").strip()
            contract_metadata = self._collect_contract_validation_metadata(
                context,
                selected_coverage_proof=proof,
                expected_behavior_ref=str(proof.get("expected_behavior_ref") or "").strip() or None,
                stimulus_mapping_ref=str(proof.get("stimulus_mapping_ref") or "").strip() or None,
                target_domain=target_domain,
                expected_behavior_source="coverage_proof"
                if str(proof.get("expected_behavior_ref") or "").strip()
                else None,
                stimulus_mapping_source="coverage_proof"
                if str(proof.get("stimulus_mapping_ref") or "").strip()
                else None,
                candidate={},
            )
            score = (
                1 if matched_target_refs else 0,
                1 if testbench_ref and testbench_ref in preferred_refs else 0,
                self._contract_validation_arbitration_score(
                    contract_metadata,
                    target_domain=target_domain,
                ),
                self._coverage_proof_strength_rank(proof.get("proof_strength")),
                self._post_design_coverage_scope_rank(
                    proof.get("coverage_scope"),
                    target_domain=target_domain,
                ),
                1
                if not accepted_scopes
                or str(proof.get("coverage_scope") or "").strip() in accepted_scopes
                else 0,
                self._coverage_proof_source_rank(proof.get("proof_source")),
                sum(
                    1
                    for key in ("testbench_ref", "expected_behavior_ref", "stimulus_mapping_ref")
                    if isinstance(proof.get(key), str) and str(proof.get(key)).strip()
                ),
            )
            scored.append(
                {
                    "proof": dict(proof),
                    "score": score,
                    "matched_target_refs": matched_target_refs,
                    "contract_metadata": contract_metadata,
                    "signature": self._context_signature_from_refs(
                        testbench_ref=proof.get("testbench_ref"),
                        expected_behavior_ref=proof.get("expected_behavior_ref"),
                        stimulus_mapping_ref=proof.get("stimulus_mapping_ref"),
                        coverage_scope=proof.get("coverage_scope"),
                    ),
                }
            )

        best_score = max((item["score"] for item in scored), default=None)
        if best_score is None:
            return {
                "status": "missing",
                "message": "No usable coverage proof candidates are available for post-design simulation revalidation.",
            }

        top = [item for item in scored if item["score"] == best_score]
        top_signatures = {
            item["signature"]
            for item in top
        }
        if len(top_signatures) > 1:
            return {
                "status": "requires_user_input",
                "missing_fields": ["coverage_proof_selection"],
                "message": "Multiple coverage proofs imply different reusable simulation contexts. Narrow the workflow to one stable proof-backed context.",
                "proof_candidate_count": len(scored),
            }

        selected_entry = sorted(
            top,
            key=lambda item: str((item["proof"] or {}).get("coverage_proof_id") or ""),
        )[0]
        selected_proof = dict(selected_entry["proof"])
        selection_trace: list[str] = []
        if selected_entry["matched_target_refs"]:
            selection_trace.append("matched_target_object")
        if preferred_refs and str(selected_proof.get("testbench_ref") or "").strip() in preferred_refs:
            selection_trace.append("matched_preferred_testbench")
        if self._coverage_proof_strength_rank(selected_proof.get("proof_strength")) >= 2:
            selection_trace.append("preferred_proof_strength")
        if self._coverage_proof_source_rank(selected_proof.get("proof_source")) >= 2:
            selection_trace.append("preferred_proof_source")
        if selected_entry.get("contract_metadata", {}).get("contract_validation_summary"):
            selection_trace.append("preferred_contract_validation")
        if selected_entry.get("contract_metadata", {}).get("semantic_validation_statuses"):
            selection_trace.append("preferred_semantic_validation")
        if selected_entry.get("contract_metadata", {}).get("authored_content_referent_summary"):
            selection_trace.append("preferred_referent_freeze")
        if len(scored) > 1:
            selection_trace.append("ranked_multiple_coverage_proofs")
        return {
            "status": "selected",
            "proof": selected_proof,
            "matched_target_refs": list(selected_entry["matched_target_refs"]),
            "selected_coverage_proof_ref": str(selected_proof.get("coverage_proof_id") or "").strip() or None,
            "proof_candidate_count": len(scored),
            "selection_requires_confirmation": bool(
                len(scored) > 1
                or selected_entry.get("contract_metadata", {}).get("contract_requires_confirmation")
                or selected_entry.get("contract_metadata", {}).get("semantic_requires_confirmation")
                or selected_entry.get("contract_metadata", {}).get("referent_requires_confirmation")
            ),
            "selection_trace": selection_trace,
        }

    def _resolve_post_design_simulation_revalidation_context(
        self,
        context: WorkflowContext,
        *,
        transition_config: StructuredObject,
        transition_policy: StructuredObject,
        target_ip: str | None,
    ) -> StructuredObject:
        design_intent = context.design_intent
        coverage_requirements = dict(transition_policy.get("coverage_requirements") or {})
        simulation_inventory_ref_payload = self._resolve_simulation_context_inventory_payload(context)
        coverage_inventory_ref_payload = self._resolve_coverage_inventory_payload(context)
        coverage_proof_ref_payloads = self._resolve_coverage_proof_payloads(context)
        post_design_functional_policy_payload = self._resolve_post_design_functional_policy_payload(context)
        last_post_design_simulation_payload = self._resolve_last_post_design_simulation_payload(context)

        legacy_inventory_data = (
            dict(design_intent.get("simulation_context_inventory"))
            if isinstance(design_intent.get("simulation_context_inventory"), dict)
            else {}
        )
        legacy_policy_payload = (
            dict(design_intent.get("post_design_functional_policy"))
            if isinstance(design_intent.get("post_design_functional_policy"), dict)
            else {}
        )
        inventory_data = (
            dict(simulation_inventory_ref_payload)
            if isinstance(simulation_inventory_ref_payload, dict)
            else legacy_inventory_data
            if not context.simulation_context_inventory_ref
            else {}
        )
        coverage_inventory_data = (
            dict(coverage_inventory_ref_payload)
            if isinstance(coverage_inventory_ref_payload, dict)
            else {}
        )
        policy_payload = (
            dict(post_design_functional_policy_payload)
            if isinstance(post_design_functional_policy_payload, dict)
            else legacy_policy_payload
            if not context.post_design_functional_policy_ref
            else {}
        )
        last_post_design_simulation_data = (
            dict(last_post_design_simulation_payload)
            if isinstance(last_post_design_simulation_payload, dict)
            else {}
        )
        configured_candidate = transition_config.get("simulation_candidate")
        simulation_candidate = (
            self._normalize_simulation_transition_candidate(configured_candidate, index=0)
            if isinstance(configured_candidate, dict)
            else None
        )
        spec = dict(simulation_candidate.get("spec") or {}) if isinstance(simulation_candidate, dict) else {}
        target_refs: list[str] = []
        if isinstance(target_ip, str) and target_ip.strip():
            ip_text = target_ip.strip()
            target_refs = [ip_text, f"ip:{ip_text}", f"rtl_module:{ip_text}", f"module:{ip_text}"]
        accepted_scopes = {
            str(item).strip()
            for item in coverage_requirements.get("accepted_scopes", [])
            if isinstance(item, str) and str(item).strip()
        }
        proof_selection = self._select_post_design_coverage_proof_arbitration(
            context,
            coverage_proof_ref_payloads,
            target_refs=target_refs,
            target_domain="design_ip",
            accepted_scopes=accepted_scopes,
            preferred_testbench_refs=[
                str(inventory_data.get("default_testbench_ref") or "").strip(),
                str(coverage_inventory_data.get("default_testbench_ref") or "").strip(),
            ],
        )
        if proof_selection["status"] == "requires_user_input":
            return {
                "status": "requires_user_input",
                "missing_fields": list(proof_selection.get("missing_fields") or ["coverage_proof_selection"]),
                "message": str(
                    proof_selection.get("message")
                    or "Provide one stable coverage proof before workflow can choose a reusable simulation context."
                ),
                "coverage_requirements": coverage_requirements,
                "proof_candidate_count": proof_selection.get("proof_candidate_count"),
            }
        selected_coverage_proof = dict(proof_selection.get("proof") or {})

        simulation_top = (
            str(spec.get("simulation_top") or "").strip()
            or str(transition_config.get("sim_top_ref") or "").strip()
            or str(selected_coverage_proof.get("sim_top_ref") or "").strip()
            or str(inventory_data.get("sim_top_ref") or inventory_data.get("simulation_top") or "").strip()
            or str(coverage_inventory_data.get("sim_top_ref") or "").strip()
            or str(last_post_design_simulation_data.get("sim_top_ref") or last_post_design_simulation_data.get("simulation_top") or "").strip()
            or (
                str(design_intent.get("sim_top_ref") or design_intent.get("simulation_top") or "").strip()
                if not context.simulation_context_inventory_ref
                else ""
            )
        )
        testbench_selection = self._select_preferred_context_ref(
            direct_refs=[
                ("configured_candidate", spec.get("testbench_path_or_name"), False),
                ("transition_config", transition_config.get("testbench_ref"), False),
                ("coverage_proof", selected_coverage_proof.get("testbench_ref"), False),
                ("simulation_inventory_default", inventory_data.get("default_testbench_ref"), True),
                ("simulation_inventory_explicit", inventory_data.get("testbench_ref"), True),
                ("coverage_inventory_default", coverage_inventory_data.get("default_testbench_ref"), True),
                ("last_post_design_simulation", last_post_design_simulation_data.get("used_testbench_ref"), True),
                ("last_post_design_simulation", last_post_design_simulation_data.get("testbench_ref"), True),
                (
                    "legacy_design_intent",
                    (
                        str(design_intent.get("testbench_ref") or design_intent.get("testbench_path_or_name") or "").strip()
                        if not context.simulation_context_inventory_ref
                        and not context.coverage_inventory_ref
                        and not context.coverage_proof_refs
                        else ""
                    ),
                    False,
                ),
            ],
            collection_refs=[
                ("simulation_inventory_singleton", inventory_data.get("testbench_refs"), True),
                ("coverage_inventory_singleton", coverage_inventory_data.get("testbench_refs"), True),
            ],
            ambiguous_field="simulation_context_selection",
            missing_field=(
                "context.coverage_inventory_ref"
                if context.coverage_inventory_ref and not context.coverage_proof_refs
                else "context.simulation_context_inventory_ref"
            ),
            ambiguous_message="Multiple reusable testbenches are available for this IP revalidation. Narrow the workflow to one stable simulation context.",
        )
        expected_behavior_selection = self._select_preferred_context_ref(
            direct_refs=[
                ("transition_config", transition_config.get("expected_behavior_ref"), False),
                ("coverage_proof", selected_coverage_proof.get("expected_behavior_ref"), False),
                ("last_post_design_simulation", last_post_design_simulation_data.get("expected_behavior_ref"), True),
                (
                    "legacy_design_intent",
                    (
                        str(design_intent.get("expected_behavior_ref") or "").strip()
                        if not context.coverage_proof_refs and not context.coverage_inventory_ref
                        else ""
                    ),
                    False,
                ),
            ],
            collection_refs=[
                ("simulation_inventory_singleton", inventory_data.get("expected_behavior_refs"), True),
                ("coverage_inventory_singleton", coverage_inventory_data.get("expected_behavior_refs"), True),
            ],
            ambiguous_field="expected_behavior_selection",
            missing_field="context.coverage_proof_refs",
            ambiguous_message="Multiple oracle or expected-behavior refs are available. Narrow the workflow to one stable proof-backed oracle.",
        )
        stimulus_selection = self._select_preferred_context_ref(
            direct_refs=[
                ("transition_config", transition_config.get("stimulus_mapping_ref"), False),
                ("coverage_proof", selected_coverage_proof.get("stimulus_mapping_ref"), False),
                ("last_post_design_simulation", last_post_design_simulation_data.get("stimulus_mapping_ref"), True),
                (
                    "legacy_design_intent",
                    (
                        str(design_intent.get("stimulus_mapping_ref") or "").strip()
                        if not context.coverage_proof_refs and not context.coverage_inventory_ref
                        else ""
                    ),
                    False,
                ),
            ],
            collection_refs=[
                ("simulation_inventory_singleton", inventory_data.get("stimulus_mapping_refs"), True),
                ("coverage_inventory_singleton", coverage_inventory_data.get("stimulus_mapping_refs"), True),
            ],
            ambiguous_field="stimulus_mapping_selection",
            missing_field="context.coverage_proof_refs",
            ambiguous_message="Multiple stimulus mappings are available. Narrow the workflow to one stable proof-backed stimulus context.",
        )
        for selection in (testbench_selection, expected_behavior_selection, stimulus_selection):
            if selection["status"] == "requires_user_input":
                return {
                    "status": "requires_user_input",
                    "missing_fields": list(selection.get("missing_fields") or []),
                    "message": str(
                        selection.get("message")
                        or "Provide one stable simulation context before workflow can run post-design functional revalidation."
                    ),
                    "coverage_requirements": coverage_requirements,
                    "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref"),
                    "proof_candidate_count": proof_selection.get("proof_candidate_count"),
                    "selection_trace": list(proof_selection.get("selection_trace") or []),
                }
        testbench_ref = str(testbench_selection.get("ref") or "").strip()
        expected_behavior_ref = str(expected_behavior_selection.get("ref") or "").strip()
        stimulus_mapping_ref = str(stimulus_selection.get("ref") or "").strip()
        coverage_scope = (
            str(transition_config.get("coverage_scope") or "").strip()
            or str(selected_coverage_proof.get("coverage_scope") or "").strip()
            or str(last_post_design_simulation_data.get("coverage_scope") or "").strip()
            or (
                str(design_intent.get("coverage_scope") or "").strip()
                if not context.coverage_proof_refs
                else ""
            )
        )
        coverage_assessment_ref = (
            str(transition_config.get("coverage_assessment_ref") or "").strip()
            or str(selected_coverage_proof.get("coverage_proof_id") or "").strip()
            or str(last_post_design_simulation_data.get("coverage_assessment_ref") or "").strip()
            or (
                str(design_intent.get("coverage_assessment_ref") or "").strip()
                if not context.coverage_proof_refs
                else ""
            )
        )
        translation_mode = (
            str((simulation_candidate or {}).get("translation_mode") or "").strip()
            or str(transition_config.get("translation_mode") or "").strip()
            or str(policy_payload.get("translation_mode") or "").strip()
            or "rerun_existing_test"
        )
        writes_user_assets = bool(
            (simulation_candidate or {}).get("writes_user_assets")
            or transition_config.get("writes_user_assets", False)
            or policy_payload.get("writes_user_assets", False)
        )
        overrides_existing_test_assets = bool(
            (simulation_candidate or {}).get("overrides_existing_test_assets")
            or transition_config.get("overrides_existing_test_assets", False)
            or policy_payload.get("overrides_existing_test_assets", False)
        )
        risk_level = (
            str((simulation_candidate or {}).get("risk_level") or "").strip()
            or str(transition_config.get("generated_risk_level") or "").strip()
            or str(policy_payload.get("risk_level") or "").strip()
            or "L1"
        )
        summary = (
            str((simulation_candidate or {}).get("summary") or "").strip()
            or str(transition_config.get("summary") or "").strip()
            or str(policy_payload.get("summary") or "").strip()
            or None
        )
        topology_metadata = self._collect_topology_aware_coverage_metadata(
            selected_coverage_proof=selected_coverage_proof,
            coverage_requirements=coverage_requirements,
            coverage_gap_analysis={},
            target_alignment_hints={},
            candidate=simulation_candidate if isinstance(simulation_candidate, dict) else {},
            target_refs=target_refs,
        )

        missing_fields: list[str] = []
        if not simulation_top:
            missing_fields.append("context.simulation_context_inventory_ref")
        if not testbench_ref:
            missing_fields.append(
                "context.coverage_inventory_ref"
                if context.coverage_inventory_ref and not context.coverage_proof_refs
                else "context.simulation_context_inventory_ref"
            )
        if bool(coverage_requirements.get("require_expected_behavior", False)) and not expected_behavior_ref:
            missing_fields.append("context.coverage_proof_refs")
        if bool(coverage_requirements.get("require_stimulus_mapping", False)) and not stimulus_mapping_ref:
            missing_fields.append("context.coverage_proof_refs")
        if bool(coverage_requirements.get("required", False)) and not coverage_scope:
            missing_fields.append("context.coverage_proof_refs")
        if bool(coverage_requirements.get("required", False)) and not coverage_assessment_ref:
            missing_fields.append("context.coverage_proof_refs")
        if missing_fields:
            return {
                "status": "requires_user_input",
                "missing_fields": list(dict.fromkeys(missing_fields)),
                "message": "Provide simulation entry, coverage proof, expected behavior, and stimulus/oracle mapping before workflow can run post-design functional revalidation.",
                "coverage_requirements": coverage_requirements,
            }
        contract_metadata = self._collect_contract_validation_metadata(
            context,
            selected_coverage_proof=selected_coverage_proof,
            expected_behavior_ref=expected_behavior_ref,
            stimulus_mapping_ref=stimulus_mapping_ref,
            target_domain="design_ip",
            expected_behavior_source=str(expected_behavior_selection.get("source") or "").strip() or None,
            stimulus_mapping_source=str(stimulus_selection.get("source") or "").strip() or None,
            candidate=simulation_candidate if isinstance(simulation_candidate, dict) else {},
        )
        contract_fragment = self._contract_metadata_response_fragment(contract_metadata)
        if contract_metadata["status"] == "blocked":
            return {
                "status": "blocked",
                "blocked_reason": dict(contract_metadata.get("blocked_reason") or {
                    "reason": "contract_validation_invalid",
                    "message": "Oracle or stimulus contract validation blocks post-design functional revalidation.",
                }),
                "coverage_requirements": coverage_requirements,
                **topology_metadata,
                **contract_fragment,
            }
        if contract_metadata["status"] == "requires_user_input":
            return {
                "status": "requires_user_input",
                "missing_fields": list(contract_metadata.get("missing_fields") or ["oracle_contract_binding"]),
                "message": str(
                    contract_metadata.get("message")
                    or "Provide one stable oracle/stimulus contract binding before workflow can trust the selected reusable simulation context."
                ),
                "coverage_requirements": coverage_requirements,
                **topology_metadata,
                **contract_fragment,
            }
        if topology_metadata["blocked_gap_codes"] or topology_metadata["blocked_gap_families"]:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_proof_blocked_gap",
                    "message": "Coverage proof contains blocked topology or coverage gaps for post-design simulation revalidation.",
                },
                "coverage_requirements": coverage_requirements,
                **topology_metadata,
            }
        if (
            bool(coverage_requirements.get("require_target_object_alignment"))
            and (
                not bool(topology_metadata.get("target_alignment"))
                or bool(topology_metadata.get("requires_input_gap_families"))
                or (
                    self._coverage_alignment_confidence_rank(topology_metadata.get("alignment_confidence")) <= 1
                    and (
                        topology_metadata.get("interface_path_refs")
                        or topology_metadata.get("bd_topology_refs")
                        or topology_metadata.get("alignment_strategy")
                    )
                )
            )
        ):
            return {
                "status": "requires_user_input",
                "missing_fields": ["functional_surface_mapping"],
                "message": "Provide a stable target-to-simulation surface mapping before workflow can revalidate the completed IP change.",
                "coverage_requirements": coverage_requirements,
                **topology_metadata,
            }

        candidate: StructuredObject = {
            "candidate_id": str((simulation_candidate or {}).get("candidate_id") or "post_design_simulation_revalidation"),
            "spec": {
                "simulation_top": simulation_top,
                "testbench_path_or_name": testbench_ref,
                "runtime": str(spec.get("runtime") or transition_config.get("runtime") or inventory_data.get("runtime") or "all"),
                "mode": str(spec.get("mode") or transition_config.get("mode") or inventory_data.get("mode") or "behavioral"),
                "signals": deepcopy(
                    spec.get("signals")
                    if isinstance(spec.get("signals"), list)
                    else transition_config.get("signals")
                    if isinstance(transition_config.get("signals"), list)
                    else inventory_data.get("signals")
                    if isinstance(inventory_data.get("signals"), list)
                    else []
                ),
                "waveform": bool(
                    spec.get("waveform")
                    if "waveform" in spec
                    else transition_config.get("waveform")
                    if "waveform" in transition_config
                    else inventory_data.get("waveform")
                    if "waveform" in inventory_data
                    else True
                ),
                "assertion_focus": str(
                    spec.get("assertion_focus")
                    or transition_config.get("assertion_focus")
                    or inventory_data.get("assertion_focus")
                    or "post_design_functional_revalidation"
                ),
            },
            "translation_mode": translation_mode,
            "writes_user_assets": writes_user_assets,
            "overrides_existing_test_assets": overrides_existing_test_assets,
            "expected_behavior_summary": expected_behavior_ref,
            "coverage_scope": coverage_scope,
            "coverage_assessment_ref": coverage_assessment_ref,
            "expected_behavior_ref": expected_behavior_ref,
            "stimulus_mapping_ref": stimulus_mapping_ref,
            "used_testbench_ref": testbench_ref,
            "risk_level": risk_level,
            "simulation_context_inventory_ref": context.simulation_context_inventory_ref,
            "coverage_inventory_ref": context.coverage_inventory_ref,
            "coverage_proof_refs": list(context.coverage_proof_refs),
            "last_post_design_simulation_ref": context.last_post_design_simulation_ref,
            "post_design_functional_policy_ref": context.post_design_functional_policy_ref,
            "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref"),
            "proof_candidate_count": proof_selection.get("proof_candidate_count"),
            "selection_requires_confirmation": bool(
                proof_selection.get("selection_requires_confirmation")
                or testbench_selection.get("requires_confirmation")
                or expected_behavior_selection.get("requires_confirmation")
                or stimulus_selection.get("requires_confirmation")
                or contract_metadata.get("contract_requires_confirmation")
                or contract_metadata.get("semantic_requires_confirmation")
                or contract_metadata.get("referent_requires_confirmation")
            ),
            "selection_trace": list(
                dict.fromkeys(
                    [
                        *proof_selection.get("selection_trace", []),
                        f"selected_testbench:{testbench_selection.get('source')}",
                        f"selected_expected_behavior:{expected_behavior_selection.get('source')}",
                        f"selected_stimulus_mapping:{stimulus_selection.get('source')}",
                        *contract_metadata.get("contract_selection_trace", []),
                        *contract_metadata.get("semantic_selection_trace", []),
                        *contract_metadata.get("referent_selection_trace", []),
                    ]
                )
            ),
            "selected_testbench_source": testbench_selection.get("source"),
            "selected_expected_behavior_source": expected_behavior_selection.get("source"),
            "selected_stimulus_mapping_source": stimulus_selection.get("source"),
            "coverage_source_priority": "ref_first"
            if (
                context.simulation_context_inventory_ref
                or context.coverage_inventory_ref
                or context.coverage_proof_refs
                or context.post_design_functional_policy_ref
            )
            else "legacy_fallback",
        }
        if summary:
            candidate["summary"] = summary
        for key in (
            "gap_codes",
            "gap_families",
            "interface_path_refs",
            "bd_topology_refs",
            "alignment_strategy",
            "alignment_confidence",
            "blocked_gap_codes",
            "confirmation_gap_codes",
            "blocked_gap_families",
            "confirmation_gap_families",
            "requires_input_gap_families",
            "target_alignment",
            "matched_target_refs",
        ):
            value = topology_metadata.get(key)
            if value is not None:
                candidate[key] = deepcopy(value)
        for key, value in contract_fragment.items():
            candidate[key] = deepcopy(value)
        return {
            "status": "selected",
            "candidate": candidate,
            "coverage_requirements": coverage_requirements,
            "coverage_scope": coverage_scope,
            "coverage_assessment_ref": coverage_assessment_ref,
            "used_testbench_ref": testbench_ref,
            "expected_behavior_ref": expected_behavior_ref,
            "stimulus_mapping_ref": stimulus_mapping_ref,
            "simulation_context_inventory_ref": context.simulation_context_inventory_ref,
            "coverage_inventory_ref": context.coverage_inventory_ref,
            "coverage_proof_refs": list(context.coverage_proof_refs),
            "last_post_design_simulation_ref": context.last_post_design_simulation_ref,
            "post_design_functional_policy_ref": context.post_design_functional_policy_ref,
            "coverage_source_priority": candidate.get("coverage_source_priority"),
            "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
            "proof_candidate_count": candidate.get("proof_candidate_count"),
            "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
            "selection_trace": deepcopy(candidate.get("selection_trace") or []),
            "selected_testbench_source": candidate.get("selected_testbench_source"),
            "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
            "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
            "proof_strength": candidate.get("proof_strength"),
            "proof_source": candidate.get("proof_source"),
            **topology_metadata,
            **contract_fragment,
        }

    def _coverage_target_alignment_refs(
        self,
        *,
        target_bd_name: str | None,
        target_bd_region: str | None,
    ) -> list[str]:
        refs: list[str] = []
        if isinstance(target_bd_name, str) and target_bd_name.strip():
            text = target_bd_name.strip()
            refs.extend([text, f"block_design:{text}", f"bd:{text}", f"system:{text}"])
        if isinstance(target_bd_region, str) and target_bd_region.strip():
            text = target_bd_region.strip()
            refs.extend(
                [
                    text,
                    f"bd_region:{text}",
                    f"functional_surface:{text}",
                    f"interface_surface:{text}",
                    f"block_design:{text}",
                ]
            )
        return list(dict.fromkeys(refs))

    def _coverage_target_matches(
        self,
        proof_refs: list[str],
        *,
        target_refs: list[str],
    ) -> list[str]:
        normalized_targets = {
            str(item).strip().lower()
            for item in target_refs
            if isinstance(item, str) and str(item).strip()
        }
        matches: list[str] = []
        for proof_ref in proof_refs:
            if not isinstance(proof_ref, str) or not proof_ref.strip():
                continue
            normalized = proof_ref.strip().lower()
            for target in normalized_targets:
                if normalized == target or normalized.endswith(f":{target}") or target.endswith(f":{normalized}"):
                    matches.append(proof_ref.strip())
                    break
        return list(dict.fromkeys(matches))

    def _normalize_coverage_gap_codes(self, gaps: Any) -> list[str]:
        if not isinstance(gaps, list):
            return []
        codes: list[str] = []
        for item in gaps:
            if not isinstance(item, str) or not item.strip():
                continue
            text = item.strip()
            normalized = text.lower()
            if "no block-design source" in normalized:
                codes.append("missing_block_design_source")
            elif "multiple block-design sources" in normalized:
                codes.append("multiple_block_design_candidates")
            elif "naming heuristics" in normalized or "functional surface mapping fell back" in normalized:
                codes.append("functional_surface_mapping_unstable")
            elif "system-level coverage proof remains conservative" in normalized:
                codes.append("system_contract_conservative")
            elif "adapter-derived placeholders" in normalized:
                codes.append("adapter_derived_expectation_assets")
            else:
                codes.append(normalized.replace(" ", "_").replace("-", "_"))
        return list(dict.fromkeys(codes))

    def _normalize_coverage_gap_families(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        families: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                continue
            families.append(item.strip().lower().replace("-", "_").replace(" ", "_"))
        return list(dict.fromkeys(families))

    def _derive_gap_families_from_codes(self, gap_codes: list[str]) -> list[str]:
        families: list[str] = []
        for code in gap_codes:
            normalized = str(code).strip().lower()
            if not normalized:
                continue
            if normalized in {
                "system_contract_conservative",
                "system_level_functional_revalidation_forbidden",
            }:
                families.append("system_contract")
            elif normalized in {"adapter_derived_expectation_assets"}:
                families.append("oracle_stimulus_derivation")
            elif normalized in {
                "multiple_testbench_candidates",
                "multiple_block_design_candidates",
            }:
                families.append("candidate_selection")
            elif normalized in {
                "functional_surface_mapping_unstable",
                "coverage_target_mismatch",
                "missing_block_design_source",
            }:
                families.append("surface_mapping")
            elif "interface" in normalized and "path" in normalized:
                families.append("interface_mapping")
            elif "topology" in normalized:
                families.append("topology_mapping")
        return list(dict.fromkeys(families))

    def _coverage_alignment_confidence_rank(self, value: Any) -> int:
        normalized = str(value or "").strip().lower()
        if normalized == "strong":
            return 3
        if normalized == "moderate":
            return 2
        if normalized == "conservative":
            return 1
        return 0

    def _normalize_coverage_alignment_strategy(self, *values: Any) -> str | None:
        for value in values:
            if isinstance(value, str) and value.strip():
                return value.strip()
        return None

    def _normalize_coverage_alignment_confidence(self, *values: Any) -> str | None:
        for value in values:
            normalized = str(value or "").strip().lower()
            if normalized in {"strong", "moderate", "conservative"}:
                return normalized
        return None

    def _collect_topology_aware_coverage_metadata(
        self,
        *,
        selected_coverage_proof: StructuredObject,
        coverage_requirements: StructuredObject,
        coverage_gap_analysis: StructuredObject | None = None,
        target_alignment_hints: StructuredObject | None = None,
        candidate: StructuredObject | None = None,
        target_refs: list[str],
    ) -> StructuredObject:
        proof = dict(selected_coverage_proof or {})
        gap_analysis = dict(coverage_gap_analysis or {})
        hints = dict(target_alignment_hints or {})
        candidate_payload = dict(candidate or {})

        gap_codes = list(
            dict.fromkeys(
                [
                    *self._coerce_string_list(candidate_payload.get("gap_codes")),
                    *self._coerce_string_list(gap_analysis.get("gap_codes")),
                    *self._coerce_string_list(proof.get("gap_codes")),
                    *self._normalize_coverage_gap_codes(proof.get("gaps")),
                ]
            )
        )
        gap_families = list(
            dict.fromkeys(
                [
                    *self._normalize_coverage_gap_families(candidate_payload.get("gap_families")),
                    *self._normalize_coverage_gap_families(gap_analysis.get("gap_families")),
                    *self._normalize_coverage_gap_families(proof.get("gap_families")),
                    *self._derive_gap_families_from_codes(gap_codes),
                ]
            )
        )
        interface_path_refs = list(
            dict.fromkeys(
                [
                    *self._coerce_string_list(candidate_payload.get("interface_path_refs")),
                    *self._coerce_string_list(proof.get("interface_path_refs")),
                    *self._coerce_string_list(hints.get("interface_path_refs")),
                ]
            )
        )
        bd_topology_refs = list(
            dict.fromkeys(
                [
                    *self._coerce_string_list(candidate_payload.get("bd_topology_refs")),
                    *self._coerce_string_list(proof.get("bd_topology_refs")),
                    *self._coerce_string_list(hints.get("bd_topology_refs")),
                ]
            )
        )
        alignment_strategy = self._normalize_coverage_alignment_strategy(
            candidate_payload.get("alignment_strategy"),
            gap_analysis.get("alignment_strategy"),
            hints.get("alignment_strategy"),
            hints.get("mapping_strategy"),
            proof.get("alignment_strategy"),
        )
        alignment_confidence = self._normalize_coverage_alignment_confidence(
            candidate_payload.get("alignment_confidence"),
            candidate_payload.get("target_alignment_confidence"),
            gap_analysis.get("alignment_confidence"),
            hints.get("alignment_confidence"),
            hints.get("mapping_quality"),
            proof.get("alignment_confidence"),
        )
        candidate_target_refs = list(
            dict.fromkeys(
                [
                    *self._coerce_string_list(candidate_payload.get("target_object_refs")),
                    *self._coerce_string_list(candidate_payload.get("block_design_refs")),
                    *self._coerce_string_list(candidate_payload.get("functional_surface_refs")),
                    *self._coerce_string_list(candidate_payload.get("interface_surface_refs")),
                    *self._coerce_string_list(candidate_payload.get("matched_target_refs")),
                    *self._coerce_string_list(proof.get("target_object_refs")),
                    *self._coerce_string_list(proof.get("block_design_refs")),
                    *self._coerce_string_list(proof.get("functional_surface_refs")),
                    *self._coerce_string_list(proof.get("interface_surface_refs")),
                    *self._coerce_string_list(hints.get("candidate_target_refs")),
                    *self._coerce_string_list(hints.get("block_design_refs")),
                    *self._coerce_string_list(hints.get("functional_surface_refs")),
                    *self._coerce_string_list(hints.get("interface_surface_refs")),
                    *interface_path_refs,
                    *bd_topology_refs,
                ]
            )
        )
        matched_target_refs = self._coverage_target_matches(candidate_target_refs, target_refs=target_refs)
        require_target_alignment = bool(coverage_requirements.get("require_target_object_alignment"))
        target_alignment = bool(matched_target_refs) if require_target_alignment and target_refs else True
        blocked_gap_codes = [
            code
            for code in (
                self._coerce_string_list(gap_analysis.get("recommended_blocked_gap_codes")) or gap_codes
            )
            if code in {
                str(item).strip()
                for item in coverage_requirements.get("blocked_gap_codes", [])
                if isinstance(item, str) and str(item).strip()
            }
        ]
        confirmation_gap_codes = [
            code
            for code in (
                self._coerce_string_list(gap_analysis.get("recommended_confirmation_gap_codes")) or gap_codes
            )
            if code in {
                str(item).strip()
                for item in coverage_requirements.get("confirmation_gap_codes", [])
                if isinstance(item, str) and str(item).strip()
            }
        ]
        blocked_gap_families = [
            family
            for family in gap_families
            if family in {"policy_boundary", "external_contract", "topology_forbidden"}
        ]
        confirmation_gap_families = [
            family
            for family in gap_families
            if family in {"system_contract", "oracle_stimulus_derivation", "candidate_selection"}
        ]
        requires_input_gap_families = [
            family
            for family in gap_families
            if family in {"surface_mapping", "interface_mapping", "topology_mapping"}
        ]
        return {
            "gap_codes": gap_codes,
            "gap_families": gap_families,
            "interface_path_refs": interface_path_refs,
            "bd_topology_refs": bd_topology_refs,
            "alignment_strategy": alignment_strategy,
            "alignment_confidence": alignment_confidence,
            "blocked_gap_codes": blocked_gap_codes,
            "confirmation_gap_codes": confirmation_gap_codes,
            "blocked_gap_families": blocked_gap_families,
            "confirmation_gap_families": confirmation_gap_families,
            "requires_input_gap_families": requires_input_gap_families,
            "target_alignment": target_alignment,
            "matched_target_refs": matched_target_refs,
        }

    def _topology_metadata_response_fragment(self, metadata: StructuredObject) -> StructuredObject:
        fragment: StructuredObject = {}
        for key in (
            "gap_codes",
            "gap_families",
            "interface_path_refs",
            "bd_topology_refs",
            "alignment_strategy",
            "alignment_confidence",
            "blocked_gap_codes",
            "confirmation_gap_codes",
            "blocked_gap_families",
            "confirmation_gap_families",
            "requires_input_gap_families",
            "target_alignment",
            "matched_target_refs",
        ):
            value = metadata.get(key)
            if value is not None:
                fragment[key] = deepcopy(value)
        return fragment

    def _resolve_simulation_source_topology_guard(
        self,
        action_proposal: StructuredObject,
    ) -> StructuredObject:
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return {"status": "neutral"}
        provenance = payload.get("cross_domain_provenance")
        if not isinstance(provenance, dict):
            return {"status": "neutral"}
        metadata = self._topology_metadata_response_fragment(
            {
                "gap_codes": self._coerce_string_list(provenance.get("gap_codes")),
                "gap_families": self._normalize_coverage_gap_families(provenance.get("gap_families")),
                "interface_path_refs": self._coerce_string_list(provenance.get("interface_path_refs")),
                "bd_topology_refs": self._coerce_string_list(provenance.get("bd_topology_refs")),
                "alignment_strategy": provenance.get("alignment_strategy"),
                "alignment_confidence": self._normalize_coverage_alignment_confidence(
                    provenance.get("alignment_confidence"),
                    provenance.get("target_alignment_confidence"),
                ),
                "blocked_gap_codes": self._coerce_string_list(provenance.get("blocked_gap_codes")),
                "confirmation_gap_codes": self._coerce_string_list(provenance.get("confirmation_gap_codes")),
                "blocked_gap_families": self._normalize_coverage_gap_families(
                    provenance.get("blocked_gap_families")
                ),
                "confirmation_gap_families": self._normalize_coverage_gap_families(
                    provenance.get("confirmation_gap_families")
                ),
                "requires_input_gap_families": self._normalize_coverage_gap_families(
                    provenance.get("requires_input_gap_families")
                ),
                "target_alignment": provenance.get("target_alignment"),
                "matched_target_refs": self._coerce_string_list(provenance.get("matched_target_refs")),
            }
        )
        if not metadata:
            return {"status": "neutral"}
        if metadata.get("blocked_gap_codes") or metadata.get("blocked_gap_families"):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "simulation_source_coverage_blocked_gap",
                    "message": "Source simulation coverage proof is outside the allowed topology-aware boundary for automatic hardware escalation.",
                },
                "metadata": metadata,
            }
        if (
            metadata.get("requires_input_gap_families")
            or (
                metadata.get("target_alignment") is False
                and (
                    metadata.get("alignment_strategy")
                    or metadata.get("interface_path_refs")
                    or metadata.get("bd_topology_refs")
                )
            )
            or (
                self._coverage_alignment_confidence_rank(metadata.get("alignment_confidence")) <= 1
                and (
                    metadata.get("alignment_strategy")
                    or metadata.get("interface_path_refs")
                    or metadata.get("bd_topology_refs")
                )
            )
        ):
            return {
                "status": "requires_user_input",
                "missing_fields": ["cross_domain_provenance.interface_path_refs"],
                "message": "Source simulation result still needs a stable topology-aware target mapping before workflow can escalate into ILA debug.",
                "metadata": metadata,
            }
        if (
            metadata.get("confirmation_gap_codes")
            or metadata.get("confirmation_gap_families")
            or self._coverage_alignment_confidence_rank(metadata.get("alignment_confidence")) == 2
        ):
            return {
                "status": "requires_confirmation",
                "metadata": metadata,
            }
        return {"status": "neutral", "metadata": metadata}

    def _post_design_functional_policy_forbids_system_revalidation(
        self,
        policy_payload: StructuredObject,
    ) -> bool:
        if not isinstance(policy_payload, dict):
            return False
        if bool(policy_payload.get("forbid_system_level_functional_revalidation")):
            return True
        if "allow_system_level_functional_revalidation" in policy_payload and not bool(
            policy_payload.get("allow_system_level_functional_revalidation")
        ):
            return True
        if "allow_system_functional_revalidation" in policy_payload and not bool(
            policy_payload.get("allow_system_functional_revalidation")
        ):
            return True
        return False

    def _resolve_post_design_block_design_simulation_revalidation_context(
        self,
        context: WorkflowContext,
        *,
        transition_config: StructuredObject,
        transition_policy: StructuredObject,
        target_bd_name: str | None,
        target_bd_region: str | None,
        task_result: StructuredObject | None = None,
    ) -> StructuredObject:
        coverage_requirements = dict(transition_policy.get("coverage_requirements") or {})
        coverage_inventory_payload = self._resolve_coverage_inventory_payload(context)
        if not isinstance(coverage_inventory_payload, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_inventory_missing",
                    "message": "Post-design block-design simulation revalidation requires a formal coverage inventory reference.",
                },
                "coverage_requirements": coverage_requirements,
            }

        coverage_proofs = self._resolve_coverage_proof_payloads(context)
        if not coverage_proofs:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_proof_missing",
                    "message": "Post-design block-design simulation revalidation requires at least one formal coverage proof.",
                },
                "coverage_requirements": coverage_requirements,
            }

        target_refs = self._coverage_target_alignment_refs(
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
        )
        accepted_scopes = {
            str(item).strip()
            for item in coverage_requirements.get("accepted_scopes", [])
            if isinstance(item, str) and str(item).strip()
        }
        proof_selection = self._select_post_design_coverage_proof_arbitration(
            context,
            coverage_proofs,
            target_refs=target_refs,
            target_domain="design_block_design",
            accepted_scopes=accepted_scopes,
            preferred_testbench_refs=[
                str(coverage_inventory_payload.get("default_testbench_ref") or "").strip(),
            ],
        )
        if proof_selection["status"] == "requires_user_input":
            return {
                "status": "requires_user_input",
                "missing_fields": list(proof_selection.get("missing_fields") or ["coverage_proof_selection"]),
                "message": str(
                    proof_selection.get("message")
                    or "Workflow could not choose one stable coverage proof for the completed block-design change."
                ),
                "coverage_requirements": coverage_requirements,
                "proof_candidate_count": proof_selection.get("proof_candidate_count"),
            }
        selected_coverage_proof = dict(proof_selection.get("proof") or {})
        if not selected_coverage_proof:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_proof_missing",
                    "message": "Workflow could not select a coverage proof for the completed block-design change.",
                },
                "coverage_requirements": coverage_requirements,
            }

        candidate_selection = self._select_post_design_block_design_simulation_candidate(
            context,
            transition_config,
            target_bd_name=target_bd_name,
            target_bd_region=target_bd_region,
            selected_coverage_proof=selected_coverage_proof,
            coverage_inventory_payload=coverage_inventory_payload,
            task_result=task_result,
        )
        candidate_generation = (
            dict(candidate_selection.get("candidate_generation") or {})
            if isinstance(candidate_selection.get("candidate_generation"), dict)
            else {}
        )
        oracle_hints = [
            dict(item) for item in candidate_selection.get("oracle_hints", []) if isinstance(item, dict)
        ]
        stimulus_hints = [
            dict(item) for item in candidate_selection.get("stimulus_hints", []) if isinstance(item, dict)
        ]
        coverage_gap_analysis = (
            dict(candidate_selection.get("coverage_gap_analysis") or {})
            if isinstance(candidate_selection.get("coverage_gap_analysis"), dict)
            else {}
        )
        target_alignment_hints = (
            dict(candidate_selection.get("target_alignment_hints") or {})
            if isinstance(candidate_selection.get("target_alignment_hints"), dict)
            else {}
        )
        candidate_source = str(candidate_selection.get("source") or "").strip() or None
        topology_metadata = self._collect_topology_aware_coverage_metadata(
            selected_coverage_proof=selected_coverage_proof,
            coverage_requirements=coverage_requirements,
            coverage_gap_analysis=coverage_gap_analysis,
            target_alignment_hints=target_alignment_hints,
            candidate=candidate_selection.get("candidate") if isinstance(candidate_selection.get("candidate"), dict) else {},
            target_refs=target_refs,
        )
        matched_target_refs = list(topology_metadata.get("matched_target_refs") or [])
        target_alignment = bool(topology_metadata.get("target_alignment"))
        proof_strength = (
            str(candidate_generation.get("proof_strength") or "").strip()
            or str(selected_coverage_proof.get("proof_strength") or "").strip()
            or "weak"
        )
        proof_source = str(selected_coverage_proof.get("proof_source") or "").strip() or "adapter_reported"
        coverage_scope = (
            str(candidate_generation.get("coverage_scope") or "").strip()
            or str(selected_coverage_proof.get("coverage_scope") or "").strip()
        )
        gap_codes = list(topology_metadata.get("gap_codes") or [])
        gap_families = list(topology_metadata.get("gap_families") or [])
        blocked_gap_codes = list(topology_metadata.get("blocked_gap_codes") or [])
        confirmation_gap_codes = list(topology_metadata.get("confirmation_gap_codes") or [])
        blocked_gap_families = list(topology_metadata.get("blocked_gap_families") or [])
        confirmation_gap_families = list(topology_metadata.get("confirmation_gap_families") or [])
        requires_input_gap_families = list(topology_metadata.get("requires_input_gap_families") or [])
        interface_path_refs = list(topology_metadata.get("interface_path_refs") or [])
        bd_topology_refs = list(topology_metadata.get("bd_topology_refs") or [])
        alignment_strategy = topology_metadata.get("alignment_strategy")
        alignment_confidence = topology_metadata.get("alignment_confidence")
        topology_fragment = self._topology_metadata_response_fragment(topology_metadata)

        post_design_functional_policy_payload = self._resolve_post_design_functional_policy_payload(context) or {}
        if self._post_design_functional_policy_forbids_system_revalidation(
            dict(post_design_functional_policy_payload)
        ):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "system_level_functional_revalidation_forbidden",
                    "message": "Workflow policy forbids system-level post-design functional revalidation for block-design changes.",
                },
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref")
                or selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        if proof_strength == "weak":
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_proof_too_weak",
                    "message": "Coverage proof strength is too weak for system-level post-design functional revalidation.",
                },
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        accepted_scopes = {
            str(item).strip()
            for item in coverage_requirements.get("accepted_scopes", [])
            if isinstance(item, str) and str(item).strip()
        }
        if accepted_scopes and coverage_scope not in accepted_scopes:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_scope_not_system_level",
                    "message": "Coverage scope is below the integration/system boundary required for block-design simulation revalidation.",
                },
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        if blocked_gap_codes or blocked_gap_families:
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "coverage_proof_blocked_gap",
                    "message": "Coverage proof contains blocked gaps that prevent system-level post-design functional revalidation.",
                },
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        if (
            not target_alignment
            or requires_input_gap_families
            or (
                self._coverage_alignment_confidence_rank(alignment_confidence) <= 1
                and (alignment_strategy or interface_path_refs or bd_topology_refs)
            )
        ):
            return {
                "status": "requires_user_input",
                "missing_fields": ["functional_surface_mapping"],
                "message": "Provide a stable topology-aware mapping from the completed block-design change to the covered integration/system surface.",
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        base_decision = None
        if (
            candidate_selection.get("status") == "requires_user_input"
            and str(candidate_selection.get("source") or "").strip() == "adapter_generated"
        ):
            return {
                "status": "requires_user_input",
                "missing_fields": list(candidate_selection.get("missing_fields") or []),
                "message": str(
                    candidate_selection.get("message")
                    or "Provide a stable reusable simulation follow-up candidate for the completed block-design change."
                ),
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref")
                or selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": "adapter_generated",
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }
        if candidate_selection["status"] == "selected":
            candidate = dict(candidate_selection["candidate"])
        else:
            base_decision = self._resolve_post_design_simulation_revalidation_context(
                context,
                transition_config=transition_config,
                transition_policy=transition_policy,
                target_ip=None,
            )
            if base_decision["status"] != "selected":
                return {
                    **base_decision,
                    "coverage_requirements": coverage_requirements,
                    "proof_strength": proof_strength,
                    "proof_source": proof_source,
                    **topology_fragment,
                    "coverage_proof_refs": list(context.coverage_proof_refs),
                    "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref")
                    or selected_coverage_proof.get("coverage_proof_id"),
                    "candidate_source": candidate_source,
                    "candidate_generation": candidate_generation,
                    "oracle_hints": oracle_hints,
                    "stimulus_hints": stimulus_hints,
                    "coverage_gap_analysis": coverage_gap_analysis,
                    "target_alignment_hints": target_alignment_hints,
                }
            candidate = dict(base_decision["candidate"])
        candidate_testbench_count = len(
            self._coerce_string_list(coverage_inventory_payload.get("testbench_refs"))
        )
        if not candidate.get("candidate_source"):
            candidate["candidate_source"] = str(candidate_selection.get("source") or "ref_inventory_fallback")
        if oracle_hints:
            candidate["oracle_hints"] = deepcopy(oracle_hints)
        if stimulus_hints:
            candidate["stimulus_hints"] = deepcopy(stimulus_hints)
        if coverage_gap_analysis:
            candidate["coverage_gap_analysis"] = dict(coverage_gap_analysis)
        if target_alignment_hints:
            candidate["target_alignment_hints"] = dict(target_alignment_hints)
        if candidate_generation:
            candidate["candidate_generation"] = dict(candidate_generation)
        candidate["coverage_scope"] = str(candidate.get("coverage_scope") or coverage_scope).strip() or None
        candidate["coverage_assessment_ref"] = str(
            selected_coverage_proof.get("coverage_proof_id")
            or candidate.get("coverage_assessment_ref")
            or ""
        ).strip() or None
        candidate["used_testbench_ref"] = (
            str(candidate.get("used_testbench_ref") or "").strip()
            or str((candidate.get("spec") or {}).get("testbench_path_or_name") or "").strip()
            or str(selected_coverage_proof.get("testbench_ref") or "").strip()
            or str(candidate.get("used_testbench_ref") or "").strip()
            or None
        )
        candidate["expected_behavior_ref"] = (
            str(candidate.get("expected_behavior_ref") or "").strip()
            or str(selected_coverage_proof.get("expected_behavior_ref") or "").strip()
            or str(
                (oracle_hints[0].get("ref") if oracle_hints and isinstance(oracle_hints[0], dict) else "") or ""
            ).strip()
            or str(candidate.get("expected_behavior_ref") or "").strip()
            or None
        )
        candidate["stimulus_mapping_ref"] = (
            str(candidate.get("stimulus_mapping_ref") or "").strip()
            or str(selected_coverage_proof.get("stimulus_mapping_ref") or "").strip()
            or str(
                (stimulus_hints[0].get("ref") if stimulus_hints and isinstance(stimulus_hints[0], dict) else "") or ""
            ).strip()
            or str(candidate.get("stimulus_mapping_ref") or "").strip()
            or None
        )
        contract_metadata = self._collect_contract_validation_metadata(
            context,
            selected_coverage_proof=selected_coverage_proof,
            expected_behavior_ref=str(candidate.get("expected_behavior_ref") or "").strip() or None,
            stimulus_mapping_ref=str(candidate.get("stimulus_mapping_ref") or "").strip() or None,
            target_domain="design_block_design",
            expected_behavior_source=str(candidate.get("selected_expected_behavior_source") or "").strip() or None,
            stimulus_mapping_source=str(candidate.get("selected_stimulus_mapping_source") or "").strip() or None,
            candidate=candidate,
        )
        contract_fragment = self._contract_metadata_response_fragment(contract_metadata)
        if contract_metadata["status"] == "blocked":
            return {
                "status": "blocked",
                "blocked_reason": dict(contract_metadata.get("blocked_reason") or {
                    "reason": "contract_validation_invalid",
                    "message": "Oracle or stimulus contract validation blocks block-design post-design functional revalidation.",
                }),
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                **contract_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref")
                or selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }
        if contract_metadata["status"] == "requires_user_input":
            return {
                "status": "requires_user_input",
                "missing_fields": list(contract_metadata.get("missing_fields") or ["oracle_contract_binding"]),
                "message": str(
                    contract_metadata.get("message")
                    or "Provide one stable oracle/stimulus contract binding before workflow can trust the selected reusable integration/system simulation context."
                ),
                "coverage_requirements": coverage_requirements,
                "proof_strength": proof_strength,
                "proof_source": proof_source,
                **topology_fragment,
                **contract_fragment,
                "coverage_proof_refs": list(context.coverage_proof_refs),
                "selected_coverage_proof_ref": proof_selection.get("selected_coverage_proof_ref")
                or selected_coverage_proof.get("coverage_proof_id"),
                "candidate_source": candidate_source,
                "candidate_generation": candidate_generation,
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "coverage_gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }
        candidate["proof_strength"] = proof_strength
        candidate["proof_source"] = proof_source
        candidate["gap_codes"] = gap_codes
        candidate["gap_families"] = gap_families
        candidate["blocked_gap_codes"] = blocked_gap_codes
        candidate["confirmation_gap_codes"] = confirmation_gap_codes
        candidate["blocked_gap_families"] = blocked_gap_families
        candidate["confirmation_gap_families"] = confirmation_gap_families
        candidate["requires_input_gap_families"] = requires_input_gap_families
        candidate["interface_path_refs"] = interface_path_refs
        candidate["bd_topology_refs"] = bd_topology_refs
        candidate["alignment_strategy"] = alignment_strategy
        candidate["alignment_confidence"] = alignment_confidence
        candidate["target_alignment"] = target_alignment
        candidate["matched_target_refs"] = matched_target_refs
        candidate["coverage_proof_refs"] = list(context.coverage_proof_refs)
        candidate["selected_coverage_proof_ref"] = (
            proof_selection.get("selected_coverage_proof_ref")
            or selected_coverage_proof.get("coverage_proof_id")
        )
        candidate["proof_candidate_count"] = proof_selection.get("proof_candidate_count")
        candidate["selection_requires_confirmation"] = bool(
            candidate.get("selection_requires_confirmation")
            or proof_selection.get("selection_requires_confirmation")
            or contract_metadata.get("contract_requires_confirmation")
            or contract_metadata.get("semantic_requires_confirmation")
            or contract_metadata.get("referent_requires_confirmation")
        )
        candidate["selection_trace"] = list(
            dict.fromkeys(
                [
                    *proof_selection.get("selection_trace", []),
                    *candidate.get("selection_trace", []),
                    *contract_metadata.get("contract_selection_trace", []),
                    *contract_metadata.get("semantic_selection_trace", []),
                    *contract_metadata.get("referent_selection_trace", []),
                ]
            )
        )
        candidate["candidate_testbench_count"] = candidate_testbench_count
        candidate["candidate_generation"] = dict(candidate_generation)
        candidate["risk_level"] = str(candidate.get("risk_level") or "L2")
        for key, value in contract_fragment.items():
            candidate[key] = deepcopy(value)
        if not candidate.get("summary"):
            candidate["summary"] = (
                "Post-design functional revalidation will reuse the selected integration/system simulation entry "
                f"after the block-design change in {target_bd_region or target_bd_name or 'the managed BD scope'}."
            )

        return {
            "status": "selected",
            "candidate": candidate,
            "coverage_requirements": coverage_requirements,
            "proof_strength": proof_strength,
            "proof_source": proof_source,
            **topology_fragment,
            "coverage_proof_refs": list(context.coverage_proof_refs),
            "selected_coverage_proof_ref": candidate.get("selected_coverage_proof_ref"),
            "coverage_scope": coverage_scope,
            "coverage_assessment_ref": candidate.get("coverage_assessment_ref"),
            "used_testbench_ref": candidate.get("used_testbench_ref"),
            "expected_behavior_ref": candidate.get("expected_behavior_ref"),
            "stimulus_mapping_ref": candidate.get("stimulus_mapping_ref"),
            "simulation_context_inventory_ref": candidate.get("simulation_context_inventory_ref"),
            "coverage_inventory_ref": candidate.get("coverage_inventory_ref"),
            "last_post_design_simulation_ref": candidate.get("last_post_design_simulation_ref"),
            "post_design_functional_policy_ref": candidate.get("post_design_functional_policy_ref"),
            "coverage_source_priority": candidate.get("coverage_source_priority"),
            "proof_candidate_count": candidate.get("proof_candidate_count"),
            "selection_requires_confirmation": candidate.get("selection_requires_confirmation"),
            "selection_trace": deepcopy(candidate.get("selection_trace") or []),
            "selected_expected_behavior_source": candidate.get("selected_expected_behavior_source"),
            "selected_stimulus_mapping_source": candidate.get("selected_stimulus_mapping_source"),
            "candidate_testbench_count": candidate_testbench_count,
            "candidate_source": candidate.get("candidate_source"),
            "candidate_generation": dict(candidate_generation),
            "oracle_hints": deepcopy(oracle_hints),
            "stimulus_hints": deepcopy(stimulus_hints),
            "coverage_gap_analysis": dict(coverage_gap_analysis),
            "target_alignment_hints": dict(target_alignment_hints),
            **contract_fragment,
        }

    def _design_ip_simulation_revalidation_requires_confirmation(
        self,
        *,
        managed_scope_proof: list[str],
        candidate: StructuredObject,
        coverage_requirements: StructuredObject,
    ) -> bool:
        if not managed_scope_proof:
            return True
        if bool(candidate.get("selection_requires_confirmation")):
            return True
        if bool(candidate.get("writes_user_assets")):
            return True
        if bool(candidate.get("overrides_existing_test_assets")):
            return True
        if not self._is_low_risk_simulation_translation_mode(candidate.get("translation_mode")):
            return True
        accepted_scopes = {
            str(item).strip()
            for item in coverage_requirements.get("accepted_scopes", [])
            if isinstance(item, str) and str(item).strip()
        }
        coverage_scope = str(candidate.get("coverage_scope") or "").strip()
        if accepted_scopes and coverage_scope not in accepted_scopes:
            return True
        if bool(candidate.get("confirmation_gap_codes")):
            return True
        if bool(candidate.get("confirmation_gap_families")):
            return True
        if self._coverage_alignment_confidence_rank(candidate.get("alignment_confidence")) not in {0, 3}:
            return True
        if (
            bool(coverage_requirements.get("require_target_object_alignment"))
            and not bool(candidate.get("target_alignment"))
        ):
            return True
        return False

    def _collect_block_design_simulation_side_effect_flags(
        self,
        *,
        action_proposal: StructuredObject,
    ) -> list[str]:
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return []
        provenance = payload.get("cross_domain_provenance")
        if not isinstance(provenance, dict):
            return []
        flags = [
            "adds_external_ports",
            "modifies_address_map",
            "affects_external_interface",
            "touches_exported_clock_reset",
            "touches_clock_tree",
            "touches_reset_routing",
            "touches_reset_sequencing",
            "touches_interconnect_fabric",
            "touches_integration_stitching",
            "touches_system_orchestration_glue",
            "touches_system_topology",
        ]
        return [flag for flag in flags if bool(provenance.get(flag))]

    def _design_block_design_simulation_revalidation_can_auto_execute(
        self,
        *,
        action_proposal: StructuredObject,
        managed_scope_proof: list[str],
        candidate: StructuredObject,
        coverage_requirements: StructuredObject,
        risk_level: str,
    ) -> bool:
        if not managed_scope_proof:
            return False
        if bool(candidate.get("selection_requires_confirmation")):
            return False
        if bool(candidate.get("writes_user_assets")):
            return False
        if bool(candidate.get("overrides_existing_test_assets")):
            return False
        if not self._is_low_risk_simulation_translation_mode(candidate.get("translation_mode")):
            return False
        if str(candidate.get("proof_strength") or "").strip() != "strong":
            return False
        if not bool(candidate.get("target_alignment")):
            return False
        if bool(candidate.get("blocked_gap_codes")):
            return False
        if bool(candidate.get("blocked_gap_families")):
            return False
        if bool(candidate.get("confirmation_gap_codes")):
            return False
        if bool(candidate.get("confirmation_gap_families")):
            return False
        if bool(candidate.get("requires_input_gap_families")):
            return False
        accepted_scopes = {
            str(item).strip()
            for item in coverage_requirements.get("accepted_scopes", [])
            if isinstance(item, str) and str(item).strip()
        }
        coverage_scope = str(candidate.get("coverage_scope") or "").strip()
        if accepted_scopes and coverage_scope not in accepted_scopes:
            return False
        if coverage_scope not in {"integration_testbench", "system_testbench"}:
            return False
        if str(candidate.get("proof_source") or "").strip() in {"adapter_reported", "system_inferred"}:
            return False
        alignment_confidence = self._coverage_alignment_confidence_rank(candidate.get("alignment_confidence"))
        if alignment_confidence not in {0, 3}:
            return False
        if int(candidate.get("candidate_testbench_count") or 0) > 1:
            return False
        if self._collect_block_design_simulation_side_effect_flags(action_proposal=action_proposal):
            return False
        return self._risk_rank(risk_level or "L2") <= self._risk_rank("L1")

    def _design_block_design_revalidation_requires_confirmation(
        self,
        *,
        action_proposal: StructuredObject,
        managed_scope_proof: list[str],
    ) -> bool:
        payload = action_proposal.get("payload")
        if not isinstance(payload, dict):
            return True
        provenance = payload.get("cross_domain_provenance")
        if not isinstance(provenance, dict):
            provenance = {}
        if not managed_scope_proof:
            return True
        if bool(provenance.get("selection_requires_confirmation")):
            return True
        if bool(provenance.get("adds_external_ports")):
            return True
        if bool(provenance.get("modifies_address_map")):
            return True
        if bool(provenance.get("affects_external_interface")):
            return True
        if bool(provenance.get("touches_clock_tree")):
            return True
        if bool(provenance.get("touches_system_topology")):
            return True
        if bool(provenance.get("user_owned_target")):
            return True
        change_scope = provenance.get("change_scope")
        if isinstance(change_scope, str) and change_scope.strip() and not self._is_low_risk_design_block_change_scope(change_scope):
            return True
        return False

    def _make_post_design_revalidation_constraints(
        self,
        *,
        trigger_delta_ids: list[str],
        target_domain: str,
        target_name: str | None,
    ) -> list[str]:
        delta_ref_text = ", ".join(item for item in trigger_delta_ids if isinstance(item, str) and item) or "unknown_delta"
        target_text = target_name or "managed_target"
        return [
            f"# post_design_timing_revalidation for {target_domain}:{target_text}",
            f"# trigger_design_deltas: {delta_ref_text}",
            "# revalidate_only=true",
        ]

    def _is_low_risk_design_ip_change_scope(self, value: Any) -> bool:
        if not isinstance(value, str) or not value.strip():
            return False
        normalized = value.strip().lower()
        return normalized in {"parameter", "config", "parameter_or_wrapper_only", "wrapper_only", "local_wrapper"}

    def _is_low_risk_design_block_change_scope(self, value: Any) -> bool:
        if not isinstance(value, str) or not value.strip():
            return False
        normalized = value.strip().lower()
        return normalized in {
            "internal_connection_or_param_only",
            "internal_connection_only",
            "parameter_only",
            "local_topology_tidy_up",
            "local_structure_only",
        }

    def _is_low_risk_simulation_translation_mode(self, value: Any) -> bool:
        if not isinstance(value, str) or not value.strip():
            return False
        normalized = value.strip().lower()
        return normalized in {"rerun_existing_test", "replay_existing_test", "replay_existing_harness"}

    def _is_low_risk_ila_translation_mode(self, value: Any) -> bool:
        if not isinstance(value, str) or not value.strip():
            return False
        normalized = value.strip().lower()
        return normalized in {
            "visibility_check_existing_setup",
            "reuse_existing_capture_config",
            "observe_existing_probe_set",
        }

    def _get_transition_config(
        self,
        payload: StructuredObject,
        *keys: str,
    ) -> StructuredObject | None:
        cross_domain = payload.get("cross_domain")
        if not isinstance(cross_domain, dict):
            return None
        for key in keys:
            candidate = cross_domain.get(key)
            if isinstance(candidate, dict):
                return candidate
        return None

    def _transition_config_enabled(
        self,
        payload: StructuredObject,
        *keys: str,
    ) -> bool:
        config = self._get_transition_config(payload, *keys)
        return isinstance(config, dict) and bool(config.get("enabled", False))

    def _set_cross_domain_provenance_disposition(
        self,
        proposal: StructuredObject,
        disposition: str,
    ) -> None:
        payload = proposal.get("payload")
        if not isinstance(payload, dict):
            return
        provenance = payload.get("cross_domain_provenance")
        if not isinstance(provenance, dict):
            return
        provenance["disposition"] = disposition

    def _resolve_generated_risk_level(
        self,
        payload: StructuredObject,
        action_proposal: StructuredObject,
        *,
        next_candidate: StructuredObject | None = None,
    ) -> str:
        if isinstance(next_candidate, dict):
            level = next_candidate.get("risk_level")
            if isinstance(level, str) and level:
                return level
        auto_advance = payload.get("auto_advance")
        if isinstance(auto_advance, dict):
            level = auto_advance.get("generated_risk_level")
            if isinstance(level, str) and level:
                return level
        existing_level = action_proposal.get("risk_level")
        if isinstance(existing_level, str) and existing_level:
            return existing_level
        return "L3"

    def _resolve_cross_domain_timing_risk_level(
        self,
        transition_config: StructuredObject,
        candidate_constraints: list[str],
    ) -> str:
        configured_level = transition_config.get("generated_risk_level")
        if isinstance(configured_level, str) and configured_level:
            return configured_level
        if self._contains_high_risk_timing_constraint(candidate_constraints):
            return "L3"
        return "L2"

    def _auto_execute_risk_rank(self, context: WorkflowContext) -> int:
        level = context.risk_policy.get("auto_execute_max_level")
        if not isinstance(level, str) or not level:
            level = "L2"
        return self._risk_rank(level)

    def _risk_rank(self, level: str) -> int:
        order = {
            "L0": 0,
            "L1": 1,
            "L2": 2,
            "L3": 3,
            "L4": 4,
        }
        return order.get(level, order["L4"])

    def _make_confirmation_request(
        self,
        *,
        workflow_id: str,
        proposal: StructuredObject,
        action_summary: str,
        index: int,
    ) -> StructuredObject:
        return {
            "confirmation_id": f"confirm_{workflow_id[-6:]}_{index}",
            "workflow_id": workflow_id,
            "status": "requires_confirmation",
            "risk_level": proposal.get("risk_level"),
            "action_type": proposal.get("action_type"),
            "action_summary": action_summary,
            "action_proposal_ref": proposal.get("proposal_id"),
        }

    def _default_domain_transition_policy_graph(self) -> StructuredObject:
        return {
            "policy_id": "v2_cross_domain_minimal",
            "version": "phase2.sim_ila_timing_to_ip_bd_sim_ila_design_reentry.v4",
            "transitions": [
                {
                    "transition_id": "simulation_to_timing_closure",
                    "source_domain": "simulation",
                    "target_domain": "timing",
                    "action_type": "draft_intent_execute_timing_closure",
                    "trigger_evidence": {
                        "evidence_domains": ["simulation"],
                        "allowed_status": ["passed", "failed", "inconclusive"],
                        "finding_categories": [
                            "timing_suspect",
                            "timing",
                            "cdc",
                            "throughput",
                            "latency",
                            "functional_bug",
                            "algorithmic_error",
                        ],
                        "metric_hints": {
                            "timing_like": ["timing_suspect", "timing", "cdc", "throughput", "latency"],
                            "functional_bug": ["functional_bug", "algorithmic_error", "logic_bug", "semantic_bug"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.timing_goal",
                            "description": "Timing/performance target required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.primary_clock",
                            "description": "Primary clock identifier required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.constraint_baseline",
                            "description": "Constraint baseline reference required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["simulation", "timing_closure"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "high_risk_timing_constraint",
                            "description": "High-risk timing constraints still require confirmation.",
                        }
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "timing_goal",
                            "description": "Missing timing goal or target slack/frequency.",
                        },
                        {
                            "input_key": "primary_clock",
                            "description": "Missing primary clock or timing baseline.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "pure_functional_bug",
                            "description": "Simulation evidence indicates a functional bug instead of a timing issue.",
                        }
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "constraint_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "simulation_to_ila_debug",
                    "source_domain": "simulation",
                    "target_domain": "ila",
                    "action_type": "draft_intent_execute_ila_debug",
                    "trigger_evidence": {
                        "evidence_domains": ["simulation"],
                        "allowed_status": ["failed", "passed", "inconclusive"],
                        "finding_categories": [
                            "timing_suspect",
                            "functional_fail_reproducible",
                            "hardware_corroboration_needed",
                            "runtime_only_symptom",
                            "functional_bug",
                            "algorithmic_error",
                        ],
                        "metric_hints": {
                            "hardware_corroboration_needed": [
                                "hardware_corroboration_needed",
                                "runtime_only_symptom",
                            ],
                            "timing_like": ["timing_suspect", "timing", "cdc", "throughput", "latency"],
                            "functional_bug": ["functional_bug", "algorithmic_error", "logic_bug", "semantic_bug"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "hardware_context.autonomous_hardware_debug_allowed",
                            "description": "Workflow should know whether autonomous hardware debug is permitted.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "hardware_context.hw_target_substring",
                            "description": "A concrete hardware target is required before automatic ILA follow-up can run.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "requires_confirmation",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": False,
                        "required_capabilities": ["simulation", "ila_debug"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "hardware_side_effect_boundary_unclear",
                            "description": "Any unclear hardware side-effect boundary requires confirmation.",
                        },
                        {
                            "reason_code": "reconfigures_or_generates_debug_assets",
                            "description": "Creating or rewriting debug assets requires confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "hardware_target",
                            "description": "Hardware target or cable selection is missing.",
                        },
                        {
                            "input_key": "probe_mapping",
                            "description": "Runtime symptom to probe mapping or ILA spec guidance is missing.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "pure_functional_bug",
                            "description": "Simulation evidence points to a purely functional issue that does not need hardware corroboration.",
                        },
                        {
                            "reason_code": "simulation_not_hardware_corroboration_candidate",
                            "description": "Simulation evidence cannot be translated into a meaningful hardware debug follow-up.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "ila_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "ila_to_simulation",
                    "source_domain": "ila",
                    "target_domain": "simulation",
                    "action_type": "draft_intent_run_simulation",
                    "trigger_evidence": {
                        "evidence_domains": ["ila"],
                        "allowed_status": ["passed", "inconclusive"],
                        "finding_categories": [
                            "reproducible_behavior_trace",
                            "hardware_only_symptom",
                            "functional_bug",
                            "insufficient_capture",
                        ],
                        "metric_hints": {
                            "reproducible_behavior_trace": ["reproducible_behavior_trace"],
                            "hardware_only_symptom": ["hardware_only_symptom"],
                            "functional_bug": ["functional_bug"],
                            "insufficient_capture": ["insufficient_capture"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.simulation_top",
                            "description": "Simulation entry should be available for automatic ILA replay follow-up.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.capture_signal_map",
                            "description": "Capture-to-simulation mapping should be available before replay can be automated.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L1",
                        "managed_scope_only": False,
                        "required_capabilities": ["ila_debug", "simulation"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "writes_user_test_assets",
                            "description": "Generating or overwriting user-managed test assets requires confirmation.",
                        },
                        {
                            "reason_code": "replay_risk_above_l1",
                            "description": "ILA-to-simulation replay may only auto-execute at L1 or below.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "simulation_entry",
                            "description": "Simulation top, testbench, or harness is missing.",
                        },
                        {
                            "input_key": "capture_to_simulation_mapping",
                            "description": "Capture-to-simulation signal mapping or expected behavior guidance is missing.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "ila_not_simulation_replayable",
                            "description": "ILA capture cannot be translated into simulation semantics.",
                        },
                        {
                            "reason_code": "insufficient_capture_evidence",
                            "description": "Capture evidence is insufficient to support simulation replay.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "simulation_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "ila_to_timing_closure",
                    "source_domain": "ila",
                    "target_domain": "timing",
                    "action_type": "draft_intent_execute_timing_closure",
                    "trigger_evidence": {
                        "evidence_domains": ["ila"],
                        "allowed_status": ["passed", "inconclusive"],
                        "finding_categories": [
                            "timing_like_runtime_issue",
                            "timing",
                            "cdc",
                            "throughput_stall",
                            "latency",
                            "metastability",
                            "clock_glitch",
                            "functional_bug",
                            "protocol_bug",
                            "logic_bug",
                            "insufficient_capture",
                        ],
                        "metric_hints": {
                            "timing_like": [
                                "timing_like_runtime_issue",
                                "timing",
                                "cdc",
                                "throughput_stall",
                                "latency",
                                "metastability",
                                "clock_glitch",
                            ],
                            "functional_bug": ["functional_bug", "protocol_bug", "logic_bug", "semantic_bug"],
                            "insufficient_capture": ["insufficient_capture", "capture_incomplete", "no_visible_ila"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.timing_goal",
                            "description": "Timing/performance target required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.primary_clock",
                            "description": "Primary clock identifier required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.constraint_baseline",
                            "description": "Constraint baseline reference required for timing closure follow-up.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["ila_debug", "timing_closure"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "high_risk_timing_constraint",
                            "description": "High-risk timing constraints still require confirmation.",
                        },
                        {
                            "reason_code": "aggressive_timing_strategy",
                            "description": "Aggressive timing strategies must be reviewed before execution.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "clock_domain_or_path_group",
                            "description": "Probe/capture evidence must map to a known clock domain or path group.",
                        },
                        {
                            "input_key": "timing_goal",
                            "description": "Missing timing goal or target slack/frequency.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "insufficient_capture_evidence",
                            "description": "Capture evidence is insufficient to support a timing inference.",
                        },
                        {
                            "reason_code": "pure_functional_bug",
                            "description": "ILA evidence indicates a functional issue instead of a timing issue.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "constraint_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "timing_to_design_ip",
                    "source_domain": "timing",
                    "target_domain": "design_ip",
                    "action_type": "draft_intent_design_ip",
                    "trigger_evidence": {
                        "evidence_domains": ["timing"],
                        "allowed_status": ["passed", "inconclusive"],
                        "finding_categories": [
                            "localized_hotspot",
                            "constraint_gap",
                            "timing",
                        ],
                        "metric_hints": {
                            "localized_hotspot": ["localized_hotspot"],
                            "constraint_gap": ["constraint_gap"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.ai_managed_ips",
                            "description": "AI-managed IP scope inventory should be available for automatic IP follow-up.",
                            "when_missing": "requires_user_input",
                        }
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["timing_closure", "ip"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "high_risk_ip_change",
                            "description": "High-risk or contract-affecting IP changes require confirmation.",
                        },
                        {
                            "reason_code": "user_owned_ip",
                            "description": "Changes affecting user-owned IP require confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "target_ip",
                            "description": "Timing hotspot must resolve to a unique IP target.",
                        },
                        {
                            "input_key": "tradeoff_preference",
                            "description": "Missing performance/resource/latency tradeoff preference for the proposed IP change.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "timing_not_localized_to_ip",
                            "description": "Timing evidence does not localize the hotspot to an IP-scoped target.",
                        },
                        {
                            "reason_code": "design_ip_not_in_managed_scope",
                            "description": "Localized IP target is outside the AI-managed modification scope.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "ip_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "timing_to_design_block_design",
                    "source_domain": "timing",
                    "target_domain": "design_block_design",
                    "action_type": "draft_intent_design_block_design",
                    "trigger_evidence": {
                        "evidence_domains": ["timing"],
                        "allowed_status": ["passed", "inconclusive"],
                        "finding_categories": [
                            "localized_hotspot",
                            "constraint_gap",
                            "timing",
                        ],
                        "metric_hints": {
                            "localized_hotspot": ["localized_hotspot"],
                            "constraint_gap": ["constraint_gap"],
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.ai_managed_block_design_regions",
                            "description": "AI-managed block-design scope inventory should be available for automatic BD follow-up.",
                            "when_missing": "requires_user_input",
                        }
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["timing_closure", "block_design"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "high_risk_block_design_change",
                            "description": "High-risk or topology-affecting block-design changes require confirmation.",
                        },
                        {
                            "reason_code": "external_interface_or_address_map_change",
                            "description": "Changes touching address map or external interfaces must be reviewed before execution.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "target_bd_region",
                            "description": "Timing hotspot must resolve to a unique block-design region.",
                        },
                        {
                            "input_key": "system_tradeoff_preference",
                            "description": "Missing system-level latency/resource/topology tradeoff preference for the proposed BD change.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "timing_not_localized_to_block_design",
                            "description": "Timing evidence does not localize the hotspot to a BD-scoped target.",
                        },
                        {
                            "reason_code": "design_block_design_not_in_managed_scope",
                            "description": "Localized BD target is outside the AI-managed modification scope.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "block_design_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "design_ip_to_timing_closure",
                    "trigger_kind": "design_delta",
                    "follow_up_class": "post_design_timing_revalidation",
                    "source_domain": "design_ip",
                    "target_domain": "timing",
                    "action_type": "draft_intent_execute_timing_closure",
                    "trigger_evidence": None,
                    "trigger_design_delta": {
                        "source_domains": ["design_ip"],
                        "allowed_change_types": ["generate", "update", "configure", "package"],
                        "allowed_object_types": ["rtl_module", "ip_manifest", "ip_repo", "component_xml"],
                        "metadata_hints": {
                            "managed_scope_required": True,
                            "revalidate_only": True,
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.timing_goal",
                            "description": "Timing goal is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.primary_clock",
                            "description": "Primary clock is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.constraint_baseline",
                            "description": "Constraint baseline is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["ip", "timing_closure"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "managed_scope_unproven",
                            "description": "Post-design timing revalidation must be confirmed when AI-managed scope proof is insufficient.",
                        },
                        {
                            "reason_code": "non_revalidate_timing_follow_up",
                            "description": "Any attempt to skip straight into open-ended timing repair requires confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "timing_goal",
                            "description": "Timing goal or slack target is missing.",
                        },
                        {
                            "input_key": "primary_clock",
                            "description": "Primary clock context is missing.",
                        },
                        {
                            "input_key": "constraint_baseline",
                            "description": "Constraint baseline is missing.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "design_ip_delta_not_revalidation_candidate",
                            "description": "Completed design-IP delta is not suitable for post-design timing revalidation.",
                        }
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "constraint_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "design_ip_to_simulation",
                    "trigger_kind": "design_delta",
                    "follow_up_class": "post_design_functional_revalidation",
                    "source_domain": "design_ip",
                    "target_domain": "simulation",
                    "action_type": "draft_intent_run_simulation",
                    "trigger_evidence": None,
                    "trigger_design_delta": {
                        "source_domains": ["design_ip"],
                        "allowed_change_types": ["generate", "update", "configure", "package"],
                        "allowed_object_types": ["rtl_module", "sv_module", "ip_manifest", "component_xml"],
                        "metadata_hints": {
                            "managed_scope_required": True,
                            "functional_relevance_required": True,
                            "reuses_existing_testbench": True,
                            "reuses_existing_oracle": True,
                            "reuses_existing_stimulus_mapping": True,
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "simulation_context_inventory_ref",
                            "description": "Simulation context inventory reference is the formal source for the reusable simulation entry.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "coverage_proof_refs",
                            "description": "Coverage proof references are the formal source for expected behavior, stimulus mapping, and coverage scope.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "coverage_requirements": {
                        "required": True,
                        "accepted_scopes": ["target_object", "interface_surface", "unit_testbench"],
                        "require_expected_behavior": True,
                        "require_stimulus_mapping": True,
                        "allow_generated_stimulus": False,
                    },
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L1",
                        "managed_scope_only": True,
                        "required_capabilities": ["ip", "simulation"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "managed_scope_unproven",
                            "description": "Post-design functional revalidation must be confirmed when AI-managed scope proof is insufficient.",
                        },
                        {
                            "reason_code": "simulation_asset_mutation",
                            "description": "Generating or overwriting simulation assets requires confirmation.",
                        },
                        {
                            "reason_code": "coverage_proof_insufficient",
                            "description": "Coverage proof outside the accepted low-risk scope requires confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "simulation_entry",
                            "description": "Simulation top or testbench is missing.",
                        },
                        {
                            "input_key": "coverage_assessment",
                            "description": "Coverage proof is missing.",
                        },
                        {
                            "input_key": "expected_behavior",
                            "description": "Expected behavior or oracle reference is missing.",
                        },
                        {
                            "input_key": "stimulus_mapping",
                            "description": "Stimulus or oracle mapping is missing.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "design_ip_delta_not_functional_revalidation_candidate",
                            "description": "Completed design-IP delta is not suitable for post-design functional revalidation.",
                        },
                        {
                            "reason_code": "design_ip_delta_lacks_functional_relevance",
                            "description": "Completed design-IP delta does not expose functional relevance for simulation revalidation.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "simulation_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "design_block_design_to_timing_closure",
                    "trigger_kind": "design_delta",
                    "follow_up_class": "post_design_timing_revalidation",
                    "source_domain": "design_block_design",
                    "target_domain": "timing",
                    "action_type": "draft_intent_execute_timing_closure",
                    "trigger_evidence": None,
                    "trigger_design_delta": {
                        "source_domains": ["design_block_design"],
                        "allowed_change_types": ["create", "insert", "connect", "configure", "update"],
                        "allowed_object_types": ["block_design", "bd_cell"],
                        "metadata_hints": {
                            "managed_scope_required": True,
                            "revalidate_only": True,
                            "forbid_external_ports": True,
                            "forbid_address_map_change": True,
                            "forbid_external_interface_change": True,
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "design_intent.timing_goal",
                            "description": "Timing goal is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.primary_clock",
                            "description": "Primary clock is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "design_intent.constraint_baseline",
                            "description": "Constraint baseline is required for post-design timing revalidation.",
                            "when_missing": "requires_user_input",
                        },
                    ],
                    "default_disposition": "blocked",
                    "auto_execute_when": {
                        "max_risk_level": "L2",
                        "managed_scope_only": True,
                        "required_capabilities": ["block_design", "timing_closure"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "managed_scope_unproven",
                            "description": "Post-design timing revalidation must be confirmed when AI-managed block-design scope proof is insufficient.",
                        },
                        {
                            "reason_code": "block_design_scope_high_risk",
                            "description": "Clocking, address, external interface, or topology-affecting block-design changes require confirmation.",
                        },
                        {
                            "reason_code": "non_revalidate_timing_follow_up",
                            "description": "Any attempt to skip straight into open-ended timing repair requires confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "timing_goal",
                            "description": "Timing goal or slack target is missing.",
                        },
                        {
                            "input_key": "primary_clock",
                            "description": "Primary clock context is missing.",
                        },
                        {
                            "input_key": "constraint_baseline",
                            "description": "Constraint baseline is missing.",
                        },
                        {
                            "input_key": "system_tradeoff_preference",
                            "description": "System-level tradeoff input is required when the BD impact cannot be fully inferred.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "design_block_design_delta_not_revalidation_candidate",
                            "description": "Completed design-block-design delta is not suitable for post-design timing revalidation.",
                        }
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "constraint_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
                {
                    "transition_id": "design_block_design_to_simulation",
                    "trigger_kind": "design_delta",
                    "follow_up_class": "post_design_functional_revalidation",
                    "source_domain": "design_block_design",
                    "target_domain": "simulation",
                    "action_type": "draft_intent_run_simulation",
                    "trigger_evidence": None,
                    "trigger_design_delta": {
                        "source_domains": ["design_block_design"],
                        "allowed_change_types": ["create", "insert", "connect", "configure", "update"],
                        "allowed_object_types": ["block_design", "bd_cell"],
                        "metadata_hints": {
                            "managed_scope_required": True,
                            "functional_relevance_required": True,
                            "confirmation_first": True,
                            "reuses_existing_testbench": True,
                            "reuses_existing_oracle": True,
                            "reuses_existing_stimulus_mapping": True,
                        },
                    },
                    "context_requirements": [
                        {
                            "field_path": "simulation_context_inventory_ref",
                            "description": "Simulation context inventory reference is the formal source for the reusable integration/system simulation entry.",
                            "when_missing": "requires_user_input",
                        },
                        {
                            "field_path": "coverage_inventory_ref",
                            "description": "Coverage inventory reference is required to reason about integration/system-level reusable testbenches.",
                            "when_missing": "blocked",
                        },
                        {
                            "field_path": "coverage_proof_refs",
                            "description": "Coverage proof references are required to prove integration/system-level expected behavior and target alignment.",
                            "when_missing": "blocked",
                        },
                    ],
                    "coverage_requirements": {
                        "required": True,
                        "accepted_scopes": ["integration_testbench", "system_testbench"],
                        "require_expected_behavior": True,
                        "require_stimulus_mapping": True,
                        "allow_generated_stimulus": False,
                        "require_coverage_assessment_ref": True,
                        "require_target_object_alignment": True,
                        "minimum_proof_strength": "moderate",
                        "allowed_gap_codes": [
                            "multiple_block_design_candidates",
                            "system_contract_conservative",
                            "adapter_derived_expectation_assets",
                            "multiple_testbench_candidates",
                        ],
                        "confirmation_gap_codes": [
                            "multiple_block_design_candidates",
                            "system_contract_conservative",
                            "adapter_derived_expectation_assets",
                            "multiple_testbench_candidates",
                        ],
                        "blocked_gap_codes": [
                            "missing_block_design_source",
                            "coverage_target_mismatch",
                            "system_level_functional_revalidation_forbidden",
                        ],
                    },
                    "default_disposition": "requires_confirmation",
                    "auto_execute_when": {
                        "max_risk_level": "L1",
                        "managed_scope_only": True,
                        "required_capabilities": ["block_design", "simulation"],
                    },
                    "requires_confirmation_when": [
                        {
                            "reason_code": "confirmation_first_system_revalidation",
                            "description": "System-level post-design functional revalidation defaults to confirmation unless the narrow auto-execute boundary is fully satisfied.",
                        },
                        {
                            "reason_code": "coverage_proof_moderate_or_adapter_derived",
                            "description": "Moderate proofs, explainable gaps, multiple testbenches, or adapter-derived oracle/stimulus evidence require confirmation.",
                        },
                        {
                            "reason_code": "block_design_scope_side_effect",
                            "description": "Interconnect, reset, clock-routing, integration-stitching, or system-glue changes require confirmation.",
                        },
                    ],
                    "requires_user_input_when": [
                        {
                            "input_key": "simulation_entry",
                            "description": "Reusable simulation entry or testbench is missing.",
                        },
                        {
                            "input_key": "expected_behavior",
                            "description": "Expected behavior or oracle reference is missing.",
                        },
                        {
                            "input_key": "stimulus_mapping",
                            "description": "Stimulus mapping reference is missing.",
                        },
                        {
                            "input_key": "functional_surface_mapping",
                            "description": "Stable mapping from the block-design delta to the covered functional surface is missing.",
                        },
                    ],
                    "blocked_when": [
                        {
                            "reason_code": "design_block_design_delta_not_functional_revalidation_candidate",
                            "description": "Completed design-block-design delta is not suitable for post-design functional revalidation.",
                        },
                        {
                            "reason_code": "design_block_design_delta_lacks_functional_relevance",
                            "description": "Completed design-block-design delta does not expose functional relevance for simulation revalidation.",
                        },
                        {
                            "reason_code": "coverage_proof_too_weak",
                            "description": "Weak coverage proof cannot support system-level post-design functional revalidation.",
                        },
                    ],
                    "expected_outputs": ["design_deltas", "evidence_bundles", "simulation_artifacts"],
                    "public_event_projection": [
                        "action_proposed",
                        "requires_confirmation",
                        "requires_user_input",
                        "execution_dispatched",
                        "evidence_ingested",
                        "context_updated",
                        "workflow_blocked",
                    ],
                },
            ],
        }

    def _get_domain_transition_policy(
        self,
        policy_graph: StructuredObject,
        *,
        source_domain: str,
        target_domain: str,
    ) -> StructuredObject | None:
        transitions = policy_graph.get("transitions")
        if not isinstance(transitions, list):
            return None
        for candidate in transitions:
            if not isinstance(candidate, dict):
                continue
            if candidate.get("source_domain") == source_domain and candidate.get("target_domain") == target_domain:
                return candidate
        return None

    def _domain_transition_ref(self, policy_graph: StructuredObject, transition_policy: StructuredObject) -> str:
        policy_id = str(policy_graph.get("policy_id") or "policy")
        transition_id = str(transition_policy.get("transition_id") or "transition")
        return f"policy:{policy_id}:{transition_id}"

    def _next_timing_candidate_entry(
        self,
        payload: StructuredObject,
        auto_advance: StructuredObject,
    ) -> StructuredObject | None:
        spec = payload.get("spec")
        if not isinstance(spec, dict):
            return None
        used_constraints = {
            str(item).strip()
            for item in spec.get("candidate_constraints", [])
            if isinstance(item, str) and item.strip()
        }
        for candidate in self._coerce_timing_candidate_entries(auto_advance.get("candidate_constraints_library")):
            constraint = candidate.get("constraint")
            if isinstance(constraint, str) and constraint and constraint not in used_constraints:
                return candidate
        return None

    def _classify_simulation_transition_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="simulation")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_simulation_evidence",
                    "message": "Cross-domain timing transition requires a simulation EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "simulation_status_not_allowed",
                    "message": "Simulation evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        timing_like_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("timing_like", [])
            if isinstance(item, str) and item.strip()
        }
        functional_bug_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("functional_bug", [])
            if isinstance(item, str) and item.strip()
        }
        hardware_corroboration_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("hardware_corroboration_needed", [])
            if isinstance(item, str) and item.strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(
            finding_categories & (timing_like_categories | functional_bug_categories | hardware_corroboration_categories)
        )
        has_timing_like = bool(finding_categories & timing_like_categories)
        has_functional_bug = bool(finding_categories & functional_bug_categories)
        has_hardware_corroboration = bool(finding_categories & hardware_corroboration_categories)

        if has_hardware_corroboration:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "simulation_requires_hardware_corroboration",
                    "message": "Simulation evidence indicates the next useful step is hardware corroboration rather than direct timing closure.",
                    "finding_categories": matched_categories,
                },
            }

        if has_functional_bug and not has_timing_like:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "pure_functional_bug",
                    "message": "Simulation evidence points to a functional bug rather than a timing issue.",
                    "finding_categories": matched_categories,
                },
            }
        if evidence_status == "failed":
            if has_timing_like and has_functional_bug:
                return {
                    "status": "requires_user_input",
                    "evidence": trigger_evidence,
                    "matched_categories": matched_categories,
                }
            if has_timing_like:
                return {
                    "status": "triggered",
                    "trigger_kind": "simulation.functional_fail_reproducible",
                    "evidence": trigger_evidence,
                    "matched_categories": matched_categories,
                }
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        if has_timing_like:
            return {
                "status": "triggered",
                "trigger_kind": "simulation.timing_suspect",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        if evidence_status == "passed":
            return {
                "status": "triggered",
                "trigger_kind": "simulation.functional_pass",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        return {
            "status": "requires_user_input",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
        }

    def _classify_simulation_to_ila_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="simulation")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_simulation_evidence",
                    "message": "Cross-domain ILA transition requires a simulation EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "simulation_status_not_allowed",
                    "message": "Simulation evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        hardware_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("hardware_corroboration_needed", [])
            if isinstance(item, str) and str(item).strip()
        }
        timing_like_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("timing_like", [])
            if isinstance(item, str) and str(item).strip()
        }
        functional_bug_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("functional_bug", [])
            if isinstance(item, str) and str(item).strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(
            finding_categories & (hardware_categories | timing_like_categories | functional_bug_categories)
        )
        has_hardware_corroboration = bool(finding_categories & hardware_categories)
        has_timing_like = bool(finding_categories & timing_like_categories)
        has_functional_bug = bool(finding_categories & functional_bug_categories)

        if has_functional_bug and not has_hardware_corroboration:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "pure_functional_bug",
                    "message": "Simulation evidence points to a purely functional issue that does not need hardware corroboration.",
                    "finding_categories": matched_categories,
                },
            }
        if not has_hardware_corroboration:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "simulation_not_hardware_corroboration_candidate",
                    "message": "Simulation evidence does not justify escalating into hardware debug.",
                    "finding_categories": matched_categories,
                },
            }
        if evidence_status == "failed":
            return {
                "status": "triggered",
                "trigger_kind": "simulation.functional_fail_reproducible",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        if has_timing_like or evidence_status == "passed":
            return {
                "status": "triggered",
                "trigger_kind": "simulation.timing_suspect",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        return {
            "status": "requires_user_input",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
            "missing_fields": ["request_data.spec.assertion_focus"],
            "message": "Clarify whether the simulation symptom is timing-like or runtime-only before workflow can transition into ILA debug.",
        }

    def _classify_ila_to_simulation_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="ila")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_ila_evidence",
                    "message": "Cross-domain simulation transition requires an ILA EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "ila_status_not_allowed",
                    "message": "ILA evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        replayable_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("reproducible_behavior_trace", [])
            if isinstance(item, str) and str(item).strip()
        }
        hardware_only_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("hardware_only_symptom", [])
            if isinstance(item, str) and str(item).strip()
        }
        functional_bug_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("functional_bug", [])
            if isinstance(item, str) and str(item).strip()
        }
        insufficient_capture_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("insufficient_capture", [])
            if isinstance(item, str) and str(item).strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(
            finding_categories
            & (
                replayable_categories
                | hardware_only_categories
                | functional_bug_categories
                | insufficient_capture_categories
            )
        )
        has_replayable_trace = bool(finding_categories & replayable_categories)
        has_hardware_only = bool(finding_categories & hardware_only_categories)
        has_functional_bug = bool(finding_categories & functional_bug_categories)
        has_insufficient_capture = bool(finding_categories & insufficient_capture_categories)

        metrics = dict(trigger_evidence.get("metrics") or {})
        capture_ready = bool(metrics.get("capture_ready"))
        if not capture_ready or has_insufficient_capture:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "insufficient_capture_evidence",
                    "message": "ILA capture evidence is not sufficient to support a simulation replay transition.",
                    "finding_categories": matched_categories,
                },
            }
        if has_replayable_trace:
            return {
                "status": "triggered",
                "trigger_kind": "ila.reproducible_behavior_trace",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        if has_hardware_only:
            return {
                "status": "triggered",
                "trigger_kind": "ila.hardware_only_symptom",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
            }
        if has_functional_bug:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "pure_functional_bug",
                    "message": "ILA evidence points to a functional issue that cannot yet be translated into simulation replay semantics.",
                    "finding_categories": matched_categories,
                },
            }
        return {
            "status": "blocked",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
            "blocked_reason": {
                "reason": "ila_not_simulation_replayable",
                "message": "ILA evidence is not classified as a replayable hardware trace or hardware-only symptom.",
                "finding_categories": matched_categories,
            },
        }

    def _classify_ila_transition_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="ila")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_ila_evidence",
                    "message": "Cross-domain timing transition requires an ILA EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "ila_status_not_allowed",
                    "message": "ILA evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        timing_like_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("timing_like", [])
            if isinstance(item, str) and str(item).strip()
        }
        functional_bug_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("functional_bug", [])
            if isinstance(item, str) and str(item).strip()
        }
        insufficient_capture_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("insufficient_capture", [])
            if isinstance(item, str) and str(item).strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(
            finding_categories
            & (timing_like_categories | functional_bug_categories | insufficient_capture_categories)
        )
        has_timing_like = bool(finding_categories & timing_like_categories)
        has_functional_bug = bool(finding_categories & functional_bug_categories)
        has_insufficient_capture = bool(finding_categories & insufficient_capture_categories)

        metrics = dict(trigger_evidence.get("metrics") or {})
        capture_ready = bool(metrics.get("capture_ready"))
        subject_refs = [
            str(item)
            for item in trigger_evidence.get("subject_refs", [])
            if isinstance(item, str) and item.strip()
        ]
        clock_domain = next(
            (
                item.split(":", 1)[1].strip()
                for item in subject_refs
                if item.lower().startswith("clock_domain:") and item.split(":", 1)[1].strip()
            ),
            None,
        )
        path_group = next(
            (
                item.split(":", 1)[1].strip()
                for item in subject_refs
                if item.lower().startswith("path_group:") and item.split(":", 1)[1].strip()
            ),
            None,
        )
        clock_domain_mapped = bool(metrics.get("clock_domain_mapped")) or bool(clock_domain)
        path_group_mapped = bool(metrics.get("path_group_mapped")) or bool(path_group)

        if not capture_ready or has_insufficient_capture:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "insufficient_capture_evidence",
                    "message": "ILA capture evidence is not sufficient to support a timing-closure transition.",
                    "finding_categories": matched_categories,
                },
            }
        if has_timing_like and has_functional_bug:
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["request_data.spec.clock_domain", "request_data.spec.path_group"],
                "message": "ILA findings mix timing-like and functional signals. Clarify the relevant clock domain or path group before timing closure.",
                "clock_domain": clock_domain,
                "path_group": path_group,
            }
        if has_functional_bug:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "pure_functional_bug",
                    "message": "ILA evidence points to a functional issue rather than a timing-led runtime issue.",
                    "finding_categories": matched_categories,
                },
            }
        if not has_timing_like:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "ila_not_timing_like",
                    "message": "ILA evidence is capture-ready but not classified as a timing-like runtime issue.",
                    "finding_categories": matched_categories,
                },
            }
        if not clock_domain_mapped and not path_group_mapped:
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["request_data.spec.clock_domain", "request_data.spec.path_group"],
                "message": "Provide a clock domain or path group mapping for the captured ILA symptom before timing closure can be selected.",
            }
        return {
            "status": "triggered",
            "trigger_kind": "ila.timing_like_runtime_issue",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
            "clock_domain": clock_domain,
            "path_group": path_group,
        }

    def _classify_timing_to_design_ip_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="timing")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_timing_evidence",
                    "message": "Cross-domain design-IP transition requires a timing EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "timing_status_not_allowed",
                    "message": "Timing evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        localized_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("localized_hotspot", [])
            if isinstance(item, str) and str(item).strip()
        }
        constraint_gap_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("constraint_gap", [])
            if isinstance(item, str) and str(item).strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(finding_categories & (localized_categories | constraint_gap_categories))
        has_localized_hotspot = bool(finding_categories & localized_categories)
        if not has_localized_hotspot:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "timing_not_localized_to_ip",
                    "message": "Timing evidence is not classified as a localized hotspot suitable for design-IP follow-up.",
                    "finding_categories": matched_categories,
                },
            }

        metrics = dict(trigger_evidence.get("metrics") or {})
        hotspot_scope = str(metrics.get("hotspot_scope") or "").strip().lower()
        localized_target_count = self._coerce_int(metrics.get("localized_target_count"), default=0) or 0
        if hotspot_scope not in {"ip", "managed_wrapper", "wrapper"}:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "timing_hotspot_not_ip_scoped",
                    "message": "Timing hotspot is not localized to an IP-scoped or managed-wrapper target.",
                    "hotspot_scope": hotspot_scope or None,
                },
            }

        subject_refs = [
            str(item)
            for item in trigger_evidence.get("subject_refs", [])
            if isinstance(item, str) and item.strip()
        ]
        hotspot_ips = [
            item.split(":", 1)[1].strip()
            for item in subject_refs
            if item.lower().startswith("ip:") and item.split(":", 1)[1].strip()
        ]
        hotspot_ips = list(dict.fromkeys(hotspot_ips))
        if localized_target_count <= 0:
            localized_target_count = len(hotspot_ips)
        if localized_target_count != 1 or len(hotspot_ips) != 1:
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["timing_hotspot_target"],
                "message": "Timing hotspot is not uniquely localized to a single IP target.",
            }

        hotspot_ip = hotspot_ips[0]
        if bool(metrics.get("requires_tradeoff_input")):
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["design_intent.tradeoff_preference"],
                "message": "Provide performance/resource/latency tradeoff guidance before workflow can modify the localized IP.",
                "hotspot_ip": hotspot_ip,
            }
        return {
            "status": "triggered",
            "trigger_kind": "timing.localized_hotspot",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
            "hotspot_ip": hotspot_ip,
        }

    def _classify_timing_to_design_block_design_evidence(
        self,
        *,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        transition_policy: StructuredObject,
    ) -> StructuredObject:
        trigger_evidence = self._latest_evidence_bundle(iteration, task_result, domain="timing")
        if not isinstance(trigger_evidence, dict):
            return {
                "status": "blocked",
                "blocked_reason": {
                    "reason": "missing_timing_evidence",
                    "message": "Cross-domain design-block-design transition requires a timing EvidenceBundle.",
                },
            }

        trigger_spec = dict(transition_policy.get("trigger_evidence") or {})
        allowed_status = {
            str(item)
            for item in trigger_spec.get("allowed_status", [])
            if isinstance(item, str) and item
        }
        evidence_status = str(trigger_evidence.get("status") or "").strip()
        if allowed_status and evidence_status not in allowed_status:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "blocked_reason": {
                    "reason": "timing_status_not_allowed",
                    "message": "Timing evidence status is not allowed by the transition policy.",
                    "evidence_status": evidence_status,
                },
            }

        metric_hints = dict(trigger_spec.get("metric_hints") or {})
        localized_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("localized_hotspot", [])
            if isinstance(item, str) and str(item).strip()
        }
        constraint_gap_categories = {
            str(item).strip().lower()
            for item in metric_hints.get("constraint_gap", [])
            if isinstance(item, str) and str(item).strip()
        }
        finding_categories = {
            str(item.get("category")).strip().lower()
            for item in trigger_evidence.get("findings", [])
            if isinstance(item, dict) and isinstance(item.get("category"), str) and str(item.get("category")).strip()
        }
        matched_categories = sorted(finding_categories & (localized_categories | constraint_gap_categories))
        has_localized_hotspot = bool(finding_categories & localized_categories)
        if not has_localized_hotspot:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "timing_not_localized_to_block_design",
                    "message": "Timing evidence is not classified as a localized hotspot suitable for design-block-design follow-up.",
                    "finding_categories": matched_categories,
                },
            }

        metrics = dict(trigger_evidence.get("metrics") or {})
        hotspot_scope = str(metrics.get("hotspot_scope") or "").strip().lower()
        localized_target_count = self._coerce_int(metrics.get("localized_target_count"), default=0) or 0
        if hotspot_scope not in {"bd", "block_design", "interconnect", "clocking", "reset", "axi_fabric", "fabric"}:
            return {
                "status": "blocked",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "blocked_reason": {
                    "reason": "timing_hotspot_not_block_design_scoped",
                    "message": "Timing hotspot is not localized to a block-design/system-structure target.",
                    "hotspot_scope": hotspot_scope or None,
                },
            }

        subject_refs = [
            str(item)
            for item in trigger_evidence.get("subject_refs", [])
            if isinstance(item, str) and item.strip()
        ]
        hotspot_bd_regions = [
            item.split(":", 1)[1].strip()
            for item in subject_refs
            if item.lower().startswith("bd_region:") and item.split(":", 1)[1].strip()
        ]
        hotspot_bd_regions = list(dict.fromkeys(hotspot_bd_regions))
        if localized_target_count <= 0:
            localized_target_count = len(hotspot_bd_regions)
        if localized_target_count != 1 or len(hotspot_bd_regions) != 1:
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["timing_hotspot_bd_region"],
                "message": "Timing hotspot is not uniquely localized to a single block-design region.",
            }

        hotspot_bd_region = hotspot_bd_regions[0]
        if bool(metrics.get("requires_tradeoff_input")):
            return {
                "status": "requires_user_input",
                "evidence": trigger_evidence,
                "matched_categories": matched_categories,
                "missing_fields": ["design_intent.system_tradeoff_preference"],
                "message": "Provide system-level tradeoff guidance before workflow can modify the localized block-design region.",
                "hotspot_bd_region": hotspot_bd_region,
                "hotspot_scope": hotspot_scope,
            }
        return {
            "status": "triggered",
            "trigger_kind": "timing.localized_hotspot",
            "evidence": trigger_evidence,
            "matched_categories": matched_categories,
            "hotspot_bd_region": hotspot_bd_region,
            "hotspot_scope": hotspot_scope,
        }

    def _latest_evidence_bundle(
        self,
        iteration: WorkflowIterationRecord,
        task_result: StructuredObject,
        *,
        domain: str,
    ) -> StructuredObject | None:
        candidates: list[StructuredObject] = [
            dict(item)
            for item in iteration.evidence_bundles
            if isinstance(item, dict) and item.get("domain") == domain
        ]
        outputs = task_result.get("outputs")
        data = outputs.get("data") if isinstance(outputs, dict) else None
        if isinstance(data, dict):
            for item in data.get("evidence_bundles", []):
                if isinstance(item, dict) and item.get("domain") == domain:
                    candidates.append(dict(item))
        return candidates[-1] if candidates else None

    def _resolve_cross_domain_timing_goal(
        self,
        context: WorkflowContext,
        transition_config: StructuredObject,
    ) -> str | None:
        direct_goal = transition_config.get("goal")
        if isinstance(direct_goal, str) and direct_goal.strip():
            return direct_goal.strip()
        design_intent = context.design_intent
        for key in ("timing_goal", "closure_goal", "performance_goal"):
            value = design_intent.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        goal = design_intent.get("goal")
        if isinstance(goal, str) and goal.strip() and self._looks_like_timing_goal(goal):
            return goal.strip()
        return None

    def _resolve_cross_domain_primary_clock(
        self,
        context: WorkflowContext,
        transition_config: StructuredObject,
    ) -> str | None:
        for container in (transition_config, context.design_intent):
            for key in ("primary_clock", "clock_name", "main_clock"):
                value = container.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        return None

    def _resolve_cross_domain_constraint_baseline(
        self,
        context: WorkflowContext,
        transition_config: StructuredObject,
    ) -> str | None:
        for container in (transition_config, context.design_intent):
            for key in ("constraint_baseline", "constraint_baseline_path", "timing_baseline"):
                value = container.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        for item in context.artifact_refs:
            if isinstance(item, str) and item.lower().endswith(".xdc"):
                return item
        return None

    def _resolve_cross_domain_candidate_constraints(self, transition_config: StructuredObject) -> list[str]:
        return [
            str(item).strip()
            for item in transition_config.get("candidate_constraints", [])
            if isinstance(item, str) and str(item).strip()
        ]

    def _looks_like_timing_goal(self, value: str) -> bool:
        lowered = value.lower()
        return any(keyword in lowered for keyword in ("timing", "slack", "wns", "tns", "frequency", "closure", "performance"))

    def _contains_high_risk_timing_constraint(self, candidate_constraints: list[str]) -> bool:
        for item in candidate_constraints:
            lowered = item.lower()
            if any(
                token in lowered
                for token in ("set_false_path", "set_clock_groups", "clock_groups", "set_max_delay", "set_min_delay")
            ):
                return True
        return False

    def _coerce_timing_candidate_entries(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_constraints: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_timing_candidate_entry(item, index=index)
            if candidate is None:
                continue
            constraint = candidate["constraint"]
            if constraint in seen_constraints:
                continue
            seen_constraints.add(constraint)
            entries.append(candidate)
        return entries

    def _normalize_timing_candidate_entry(self, value: Any, *, index: int) -> StructuredObject | None:
        if isinstance(value, str):
            constraint = value.strip()
            if not constraint:
                return None
            return {
                "candidate_id": f"candidate_{index + 1}",
                "constraint": constraint,
            }
        if not isinstance(value, dict):
            return None
        raw_constraint = value.get("constraint")
        if not isinstance(raw_constraint, str) or not raw_constraint.strip():
            return None
        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"candidate_{index + 1}"),
            "constraint": raw_constraint.strip(),
        }
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        return candidate

    def _generate_next_ila_debug_action_proposal(
        self,
        record: WorkflowRecord,
        iteration: WorkflowIterationRecord,
        *,
        action_proposal: StructuredObject,
        next_retry: StructuredObject,
    ) -> StructuredObject:
        payload = deepcopy(dict(action_proposal.get("payload") or {}))
        spec = dict(payload.get("spec") or {})
        spec_updates = dict(next_retry.get("spec") or {})
        if spec_updates:
            spec = self._deep_merge_dicts(spec, spec_updates)
        payload["spec"] = spec

        auto_debug = dict(payload.get("auto_debug") or {})
        used_retry_candidate_ids = [
            str(item)
            for item in auto_debug.get("used_retry_candidate_ids", [])
            if isinstance(item, str) and item
        ]
        next_candidate_id = str(next_retry.get("candidate_id") or "")
        if next_candidate_id and next_candidate_id not in used_retry_candidate_ids:
            used_retry_candidate_ids.append(next_candidate_id)
        auto_debug["used_retry_candidate_ids"] = used_retry_candidate_ids
        payload["auto_debug"] = auto_debug

        risk_level = self._resolve_generated_risk_level(payload, action_proposal, next_candidate=next_retry)
        requires_confirmation = self._risk_rank(risk_level) > self._auto_execute_risk_rank(record.context)
        candidate_summary = next_retry.get("summary")
        if isinstance(candidate_summary, str) and candidate_summary.strip():
            summary = candidate_summary.strip()
        else:
            summary = "Auto-generated follow-up ILA-debug iteration because no visible hardware ILA was discovered in the previous retry."
        return {
            "proposal_id": f"proposal_{record.workflow_id[-6:]}_ila_debug_auto_{iteration.index + 1}",
            "workflow_id": record.workflow_id,
            "action_type": str(action_proposal.get("action_type") or "draft_intent_execute_ila_debug"),
            "target_domain": "ila_debug",
            "input_refs": list(dict.fromkeys([*record.context.delta_refs, *record.context.evidence_refs])),
            "design_delta_preview": [],
            "expected_outputs": list(action_proposal.get("expected_outputs") or ["design_deltas", "evidence_bundles", "ila_artifacts"]),
            "risk_level": risk_level,
            "requires_confirmation": requires_confirmation,
            "summary": summary,
            "payload": payload,
        }

    def _next_ila_retry_entry(self, auto_debug: StructuredObject) -> StructuredObject | None:
        used_retry_candidate_ids = {
            str(item)
            for item in auto_debug.get("used_retry_candidate_ids", [])
            if isinstance(item, str) and item
        }
        for candidate in self._coerce_ila_retry_entries(auto_debug.get("retry_spec_library")):
            candidate_id = candidate.get("candidate_id")
            if isinstance(candidate_id, str) and candidate_id in used_retry_candidate_ids:
                continue
            return candidate
        return None

    def _coerce_ila_retry_entries(self, value: Any) -> list[StructuredObject]:
        if not isinstance(value, list):
            return []
        entries: list[StructuredObject] = []
        seen_ids: set[str] = set()
        for index, item in enumerate(value):
            candidate = self._normalize_ila_retry_entry(item, index=index)
            if candidate is None:
                continue
            candidate_id = str(candidate.get("candidate_id") or f"ila_retry_{index + 1}")
            if candidate_id in seen_ids:
                continue
            seen_ids.add(candidate_id)
            entries.append(candidate)
        return entries

    def _normalize_ila_retry_entry(self, value: Any, *, index: int) -> StructuredObject | None:
        if isinstance(value, str):
            target_hint = value.strip()
            if not target_hint:
                return None
            return {
                "candidate_id": f"ila_retry_{index + 1}",
                "spec": {"hw_target_substring": target_hint},
            }
        if not isinstance(value, dict):
            return None

        spec_updates: StructuredObject = {}
        nested_spec = value.get("spec")
        if isinstance(nested_spec, dict):
            spec_updates = self._deep_merge_dicts({}, nested_spec)
        else:
            for key in (
                "hw_target_substring",
                "device_part",
                "jobs",
                "program_after_build",
                "top_name",
                "ila_core_name",
                "ila_instance_name",
                "counter_width",
                "sample_depth",
                "clock_source",
                "manifest_name",
            ):
                if key in value:
                    spec_updates[key] = deepcopy(value[key])
        if not spec_updates:
            return None

        candidate: StructuredObject = {
            "candidate_id": str(value.get("candidate_id") or f"ila_retry_{index + 1}"),
            "spec": spec_updates,
        }
        risk_level = value.get("risk_level")
        if isinstance(risk_level, str) and risk_level:
            candidate["risk_level"] = risk_level
        summary = value.get("summary")
        if isinstance(summary, str) and summary.strip():
            candidate["summary"] = summary.strip()
        return candidate

    def _coerce_float(self, value: Any, *, default: float | None) -> float | None:
        if value is None:
            return default
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            try:
                return float(value)
            except ValueError:
                return default
        return default

    def _coerce_int(self, value: Any, *, default: int | None) -> int | None:
        if value is None:
            return default
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                return default
        return default

    def _coerce_string_list(self, value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if isinstance(item, str) and str(item).strip()]

    def _apply_task_payload_to_context(
        self,
        context: WorkflowContext,
        result_data: StructuredObject,
    ) -> None:
        outputs = result_data.get("outputs")
        if not isinstance(outputs, dict):
            return
        if isinstance(outputs.get("project_path"), str) and outputs["project_path"]:
            context.project_path = outputs["project_path"]

        data = outputs.get("data")
        if not isinstance(data, dict):
            return
        if isinstance(data.get("bd_path"), str) and data["bd_path"]:
            context.active_bd_path = data["bd_path"]
        artifact_refs = outputs.get("artifacts")
        if isinstance(artifact_refs, list):
            for item in artifact_refs:
                if isinstance(item, str) and item and item not in context.artifact_refs:
                    context.artifact_refs.append(item)
        report_refs = outputs.get("reports")
        if isinstance(report_refs, list):
            for item in report_refs:
                if isinstance(item, str) and item and item not in context.artifact_refs:
                    context.artifact_refs.append(item)
        custom_ip = data.get("custom_ip")
        if isinstance(custom_ip, dict):
            for key in ("ip_root", "rtl_path", "component_xml"):
                value = custom_ip.get(key)
                if isinstance(value, str) and value and value not in context.artifact_refs:
                    context.artifact_refs.append(value)
        simulation = data.get("simulation")
        if isinstance(simulation, dict):
            for key in ("waveform_path", "summary_json", "log_path"):
                value = simulation.get(key)
                if isinstance(value, str) and value and value not in context.artifact_refs:
                    context.artifact_refs.append(value)
        timing_closure = data.get("timing_closure")
        if isinstance(timing_closure, dict):
            for key in ("constraint_patch_path", "comparison_json"):
                value = timing_closure.get(key)
                if isinstance(value, str) and value and value not in context.artifact_refs:
                    context.artifact_refs.append(value)
        ila_debug = data.get("ila_debug")
        if isinstance(ila_debug, dict):
            for key in ("metadata_path", "capture_summary_path", "bitstream_path", "ltx_path", "rtl_path", "manifest_path", "xci_path"):
                value = ila_debug.get(key)
                if isinstance(value, str) and value and value not in context.artifact_refs:
                    context.artifact_refs.append(value)

    def _next_id(self, prefix: str) -> str:
        return f"{prefix}_{uuid4().hex[:12]}"

    def _require_record(self, workflow_id: str) -> WorkflowRecord:
        record = self._store.get(workflow_id)
        if record is None:
            raise KeyError(f"workflow not found: {workflow_id}")
        return record

    def _require_iteration(self, record: WorkflowRecord, iteration_id: str) -> WorkflowIterationRecord:
        for iteration in record.iterations:
            if iteration.iteration_id == iteration_id:
                return iteration
        raise KeyError(f"iteration not found: {iteration_id}")

    def _save(self, record: WorkflowRecord) -> None:
        self._store.save(record)

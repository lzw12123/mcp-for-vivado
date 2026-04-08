from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.orchestration import (
    SimulationReentryPriority,
    TaskState,
    VisibleStep,
    WorkflowContext,
    WorkflowDecisionMode,
    WorkflowEvent,
    WorkflowEventType,
    WorkflowIterationPhase,
    WorkflowIterationRecord,
    WorkflowResult,
    WorkflowState,
)


class WorkflowModelTests(unittest.TestCase):
    def make_context(self) -> WorkflowContext:
        return WorkflowContext(
            workflow_id="wf_gpio_demo",
            workspace_id="ws_gpio_demo",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            session_id="vs_001",
            design_intent={"goal": "build gpio path"},
            hardware_context={"device": "xc7z020clg400-1"},
            risk_policy={"auto_execute_max_level": "L2"},
            simulation_context_inventory_ref="sim_ctx_001",
            coverage_inventory_ref="coverage_inventory_001",
            coverage_proof_refs=["coverage_proof_001", "coverage_proof_002"],
            last_post_design_simulation_ref="post_sim_001",
            post_design_functional_policy_ref="policy_post_sim_001",
            simulation_reentry_priority=SimulationReentryPriority.POLICY_DRIVEN,
        )

    def test_workflow_context_is_standalone_and_tracks_iteration_refs(self) -> None:
        context = self.make_context()
        iteration = WorkflowIterationRecord(
            iteration_id="iter_001",
            workflow_id=context.workflow_id,
            index=1,
            phase=WorkflowIterationPhase.EVIDENCE_INGEST,
        )
        iteration.ingest_task_payload(
            "task_synth_001",
            {
                "parameter_inference_result": {
                    "request_id": "pir_001",
                    "status": "resolved",
                },
                "action_proposal": {
                    "proposal_id": "proposal_001",
                    "workflow_id": context.workflow_id,
                },
                "design_deltas": [{"delta_id": "delta_001"}],
                "evidence_bundles": [{"evidence_id": "ev_001"}],
            },
            visible_step=VisibleStep.SYNTHESIS_COMPLETED,
        )

        context.apply_iteration(iteration, WorkflowState.RUNNING)

        self.assertEqual(context.current_iteration_index, 1)
        self.assertEqual(context.last_parameter_inference_ref, "pir_001")
        self.assertEqual(context.last_action_proposal_ref, "proposal_001")
        self.assertEqual(context.delta_refs, ["delta_001"])
        self.assertEqual(context.evidence_refs, ["ev_001"])
        self.assertEqual(context.task_ids, ["task_synth_001"])

    def test_requires_confirmation_is_workflow_level_not_v1_task_state(self) -> None:
        context = self.make_context()
        iteration = WorkflowIterationRecord(
            iteration_id="iter_002",
            workflow_id=context.workflow_id,
            index=2,
            phase=WorkflowIterationPhase.RISK_EVALUATION,
            decision_mode=WorkflowDecisionMode.REQUIRES_CONFIRMATION,
            action_proposal={
                "proposal_id": "proposal_002",
                "workflow_id": context.workflow_id,
                "requires_confirmation": True,
            },
            confirmation_request={
                "status": "requires_confirmation",
                "confirmation_id": "confirm_001",
                "workflow_id": context.workflow_id,
            },
        )

        context.apply_iteration(iteration, WorkflowState.WAITING_FOR_CONFIRMATION)
        event = WorkflowEvent(
            timestamp="2026-03-20T10:00:00Z",
            workflow_id=context.workflow_id,
            iteration_id=iteration.iteration_id,
            event_type=WorkflowEventType.REQUIRES_CONFIRMATION,
            workflow_state=context.loop_state,
            iteration_phase=iteration.phase,
            summary="Awaiting user confirmation",
            confirmation_request=iteration.confirmation_request,
        )

        self.assertNotIn("requires_confirmation", {state.value for state in TaskState})
        self.assertEqual(context.loop_state, WorkflowState.WAITING_FOR_CONFIRMATION)
        self.assertEqual(context.pending_confirmation_id, "confirm_001")
        self.assertEqual(event.to_dict()["confirmation_request"]["status"], "requires_confirmation")

    def test_leaf_task_payload_remains_source_while_workflow_promotes_refs(self) -> None:
        context = self.make_context()
        leaf_task_data = {
            "design_deltas": [{"delta_id": "delta_bd_001"}],
            "evidence_bundles": [{"evidence_id": "ev_sim_001"}],
            "parameter_inference_result": {
                "request_id": "pir_002",
                "status": "resolved",
            },
        }
        iteration = WorkflowIterationRecord(
            iteration_id="iter_003",
            workflow_id=context.workflow_id,
            index=3,
        )
        iteration.ingest_task_payload("task_sim_001", leaf_task_data, visible_step=VisibleStep.SIMULATION_RESULT_OPENED)
        context.apply_iteration(iteration, WorkflowState.RUNNING)
        result = WorkflowResult.from_context(
            context,
            summary="simulation evidence ingested",
            latest_iteration=iteration,
            data={"leaf_task_data": leaf_task_data},
        )

        self.assertEqual(result.delta_refs, ["delta_bd_001"])
        self.assertEqual(result.evidence_refs, ["ev_sim_001"])
        self.assertIn("design_deltas", result.data["leaf_task_data"])
        self.assertEqual(result.data["leaf_task_data"]["design_deltas"][0]["delta_id"], "delta_bd_001")

    def test_single_workflow_multi_iteration_model_aggregates_child_tasks(self) -> None:
        context = self.make_context()
        first = WorkflowIterationRecord(iteration_id="iter_004", workflow_id=context.workflow_id, index=1)
        second = WorkflowIterationRecord(iteration_id="iter_005", workflow_id=context.workflow_id, index=2)

        first.ingest_task_payload("task_bd_001", {"design_deltas": [{"delta_id": "delta_004"}]})
        second.ingest_task_payload("task_timing_001", {"evidence_bundles": [{"evidence_id": "ev_005"}]})

        context.apply_iteration(first, WorkflowState.RUNNING)
        context.apply_iteration(second, WorkflowState.SUCCEEDED)

        self.assertEqual(first.child_task_ids, ["task_bd_001"])
        self.assertEqual(second.child_task_ids, ["task_timing_001"])
        self.assertEqual(context.current_iteration_index, 2)
        self.assertEqual(context.task_ids, ["task_bd_001", "task_timing_001"])
        self.assertEqual(context.loop_state, WorkflowState.SUCCEEDED)

    def test_workflow_context_to_dict_matches_schema_fields(self) -> None:
        context = self.make_context()
        serialized = context.to_dict()
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "orchestration"
            / "workflow-context.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        self.assertEqual(set(serialized.keys()), set(schema["properties"].keys()))
        self.assertEqual(set(serialized.keys()), set(schema["required"]))
        self.assertIn("updated_at", serialized)
        self.assertIn("coverage_proof_refs", serialized)
        self.assertIn("simulation_reentry_priority", serialized)

    def test_workflow_context_round_trip_preserves_post_design_simulation_fields(self) -> None:
        context = self.make_context()
        restored = WorkflowContext.from_dict(context.to_dict())

        self.assertEqual(restored.simulation_context_inventory_ref, "sim_ctx_001")
        self.assertEqual(restored.coverage_inventory_ref, "coverage_inventory_001")
        self.assertEqual(restored.coverage_proof_refs, ["coverage_proof_001", "coverage_proof_002"])
        self.assertEqual(restored.last_post_design_simulation_ref, "post_sim_001")
        self.assertEqual(restored.post_design_functional_policy_ref, "policy_post_sim_001")
        self.assertEqual(restored.simulation_reentry_priority, SimulationReentryPriority.POLICY_DRIVEN)


if __name__ == "__main__":
    unittest.main()

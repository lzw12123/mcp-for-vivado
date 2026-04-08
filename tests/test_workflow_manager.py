from __future__ import annotations

import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.orchestration import (
    FileWorkflowStore,
    WorkflowDecisionMode,
    WorkflowEventType,
    WorkflowIterationPhase,
    WorkflowManager,
    WorkflowState,
)


class WorkflowManagerTests(unittest.TestCase):
    def make_manager(self) -> WorkflowManager:
        return WorkflowManager()

    def make_file_store(self) -> FileWorkflowStore:
        temp_root = Path(__file__).resolve().parents[1] / ".tmp_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        return FileWorkflowStore(temp_root / f"workflow_store_{uuid4().hex[:8]}")

    def make_workflow(self) -> tuple[WorkflowManager, str]:
        manager = self.make_manager()
        workflow = manager.create_workflow(
            workspace_id="ws_demo",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            session_id="vs_001",
            design_intent={"goal": "close a v2 loop"},
            hardware_context={"device": "xc7z020clg400-1"},
            risk_policy={"auto_execute_max_level": "L2"},
        )
        return manager, workflow.workflow_id

    def test_create_get_and_list_workflows(self) -> None:
        manager, workflow_id = self.make_workflow()

        fetched = manager.get_workflow(workflow_id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.context.loop_state, WorkflowState.DRAFT)
        self.assertEqual(manager.get_workflow_result(workflow_id).summary, "Workflow created in draft state.")
        self.assertEqual([item.workflow_id for item in manager.list_workflows("ws_demo")], [workflow_id])

    def test_create_iteration_auto_starts_workflow_and_emits_events(self) -> None:
        manager, workflow_id = self.make_workflow()

        iteration = manager.create_iteration(
            workflow_id,
            phase=WorkflowIterationPhase.INTENT_SYNC,
            trigger="user_request",
        )
        result = manager.get_workflow_result(workflow_id)
        events = manager.list_workflow_events(workflow_id)

        self.assertEqual(iteration.index, 1)
        self.assertEqual(result.state, WorkflowState.RUNNING)
        self.assertEqual(events[0].event_type, WorkflowEventType.WORKFLOW_STARTED)
        self.assertEqual(events[1].event_type, WorkflowEventType.ITERATION_STARTED)

    def test_leaf_task_ingestion_promotes_adapter_deltas_and_evidence_into_workflow(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id)
        manager.dispatch_leaf_task(workflow_id, iteration.iteration_id, task_id="task_bd_001")

        result = manager.ingest_leaf_task_result(
            workflow_id,
            iteration.iteration_id,
            {
                "task_id": "task_bd_001",
                "task_type": "create_block_design",
                "state": "succeeded",
                "summary": "Block Design minimal closure completed successfully.",
                "visible_step_status": {"step": "block_design_opened", "status": "ready", "degraded": False},
                "outputs": {
                    "data": {
                        "design_deltas": [
                            {"delta_id": "delta_bd_001"},
                            {"delta_id": "delta_wrapper_001"},
                        ],
                        "evidence_bundles": [{"evidence_id": "ev_bd_validation_001"}],
                        "parameter_inference_result": {
                            "request_id": "pir_001",
                            "status": "resolved",
                        },
                    }
                },
            },
        )
        context = manager.get_workflow_context(workflow_id)
        events = manager.list_workflow_events(workflow_id)

        self.assertEqual(context.delta_refs, ["delta_bd_001", "delta_wrapper_001"])
        self.assertEqual(context.evidence_refs, ["ev_bd_validation_001"])
        self.assertEqual(context.last_parameter_inference_ref, "pir_001")
        self.assertEqual(result.delta_refs, context.delta_refs)
        self.assertEqual(result.evidence_refs, context.evidence_refs)
        self.assertEqual(result.last_completed_task_id, "task_bd_001")
        self.assertEqual(events[-2].event_type, WorkflowEventType.EVIDENCE_INGESTED)
        self.assertEqual(events[-1].event_type, WorkflowEventType.CONTEXT_UPDATED)

    def test_wait_for_confirmation_hangs_pending_confirmation_on_workflow_result(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.record_action_proposal(
            workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_001",
                "workflow_id": workflow_id,
                "requires_confirmation": True,
            },
        )

        result = manager.wait_for_confirmation(
            workflow_id,
            iteration.iteration_id,
            confirmation_request={
                "confirmation_id": "confirm_001",
                "workflow_id": workflow_id,
                "status": "requires_confirmation",
            },
            summary="High-risk change requires confirmation.",
        )
        stored = manager.get_workflow(workflow_id)

        self.assertEqual(stored.context.loop_state, WorkflowState.WAITING_FOR_CONFIRMATION)
        self.assertEqual(stored.latest_iteration.decision_mode, WorkflowDecisionMode.REQUIRES_CONFIRMATION)
        self.assertEqual(result.pending_confirmation["confirmation_id"], "confirm_001")
        self.assertEqual(result.state, WorkflowState.WAITING_FOR_CONFIRMATION)

    def test_wait_for_user_input_and_finalize_cover_non_v1_workflow_states(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)

        waiting = manager.wait_for_user_input(
            workflow_id,
            iteration.iteration_id,
            pending_user_input={
                "missing_inputs": ["simulation_top"],
                "reason": "Cannot choose a simulation target from current context.",
            },
        )
        self.assertEqual(waiting.state, WorkflowState.WAITING_FOR_INPUT)
        self.assertEqual(waiting.data["pending_user_input"]["missing_inputs"], ["simulation_top"])

        succeeded = manager.finalize_iteration(
            workflow_id,
            iteration.iteration_id,
            state=WorkflowState.SUCCEEDED,
            summary="Workflow loop reached a terminal success state.",
        )
        self.assertEqual(succeeded.state, WorkflowState.SUCCEEDED)
        self.assertIsNone(succeeded.pending_confirmation)
        self.assertIsNone(succeeded.data["pending_user_input"])

    def test_new_iteration_resumes_workflow_from_waiting_state(self) -> None:
        manager, workflow_id = self.make_workflow()
        first = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.wait_for_user_input(
            workflow_id,
            first.iteration_id,
            pending_user_input={"missing_inputs": ["clock_frequency"]},
        )

        second = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.INTENT_SYNC)
        result = manager.get_workflow_result(workflow_id)

        self.assertEqual(second.index, 2)
        self.assertEqual(result.state, WorkflowState.RUNNING)
        self.assertIsNone(result.data["pending_user_input"])

    def test_confirm_workflow_clears_pending_confirmation_and_returns_running(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.record_action_proposal(
            workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_confirm",
                "workflow_id": workflow_id,
                "requires_confirmation": True,
            },
        )
        manager.wait_for_confirmation(
            workflow_id,
            iteration.iteration_id,
            confirmation_request={
                "confirmation_id": "confirm_approve",
                "workflow_id": workflow_id,
                "status": "requires_confirmation",
            },
        )

        result = manager.confirm_workflow(workflow_id)
        events = manager.list_workflow_events(workflow_id)

        self.assertEqual(result.state, WorkflowState.RUNNING)
        self.assertIsNone(result.pending_confirmation)
        self.assertEqual(result.data["control_action"], "confirmed")
        self.assertEqual(events[-1].event_type, WorkflowEventType.CONTEXT_UPDATED)

    def test_reject_workflow_transitions_to_canceled(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.wait_for_confirmation(
            workflow_id,
            iteration.iteration_id,
            confirmation_request={
                "confirmation_id": "confirm_reject",
                "workflow_id": workflow_id,
                "status": "requires_confirmation",
            },
        )

        result = manager.reject_workflow(workflow_id)

        self.assertEqual(result.state, WorkflowState.CANCELED)
        self.assertIsNone(result.pending_confirmation)
        self.assertEqual(result.data["control_action"], "rejected")

    def test_cancel_workflow_cancels_waiting_and_blocked_states(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.wait_for_user_input(
            workflow_id,
            iteration.iteration_id,
            pending_user_input={"missing_inputs": ["top_name"]},
        )

        canceled = manager.cancel_workflow(workflow_id)
        self.assertEqual(canceled.state, WorkflowState.CANCELED)
        self.assertIsNone(canceled.pending_confirmation)
        self.assertIsNone(canceled.data["pending_user_input"])

        manager2, workflow_id2 = self.make_workflow()
        iteration2 = manager2.create_iteration(workflow_id2, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager2.block_workflow(
            workflow_id2,
            iteration2.iteration_id,
            blocked_reason={"reason": "missing precondition"},
        )
        canceled_blocked = manager2.cancel_workflow(workflow_id2)
        self.assertEqual(canceled_blocked.state, WorkflowState.CANCELED)
        self.assertIsNone(canceled_blocked.data["blocked_reason"])

    def test_timing_closure_auto_advance_blocks_when_iteration_budget_is_exhausted(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_auto_1",
            "workflow_id": workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L3",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach at least 0.5 ns WNS.",
                    "constraint_strategy": "baseline_clock_patch",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "auto_advance": {
                    "enabled": True,
                    "max_iterations": 1,
                    "target_wns": 0.5,
                    "max_setup_violations": 0,
                    "candidate_constraints_library": [
                        "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
                    ],
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_auto_1",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "timing_closure": {
                        "after_timing": {"wns": 0.25, "setup_violations": 0},
                        "comparison": {
                            "improved": True,
                        },
                    }
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_auto_1",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(
            decision.blocked_reason["reason"],
            "auto_advance_iteration_limit_reached",
        )

    def test_timing_closure_auto_advance_blocks_when_comparison_shows_no_improvement(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_auto_2",
            "workflow_id": workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach at least 0.5 ns WNS.",
                    "constraint_strategy": "baseline_clock_patch",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]",
                        "set_case_analysis 0 [get_ports clk]",
                    ],
                },
                "auto_advance": {
                    "enabled": True,
                    "max_iterations": 3,
                    "target_wns": 0.5,
                    "max_setup_violations": 0,
                    "stop_on_no_improvement": True,
                    "candidate_constraints_library": [
                        "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
                    ],
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_auto_2",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure rerun completed without further improvement.",
            "outputs": {
                "data": {
                    "timing_closure": {
                        "after_timing": {"wns": 0.25, "setup_violations": 0},
                        "comparison": {
                            "improved": False,
                        },
                    }
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_auto_2",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "auto_advance_no_improvement")

    def test_timing_closure_generated_round_can_inherit_candidate_risk_metadata(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_auto_meta",
            "workflow_id": workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach at least 0.5 ns WNS.",
                    "constraint_strategy": "baseline_clock_patch",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "auto_advance": {
                    "enabled": True,
                    "max_iterations": 2,
                    "target_wns": 0.5,
                    "max_setup_violations": 0,
                    "candidate_constraints_library": [
                        {
                            "candidate_id": "cand_meta",
                            "constraint": "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
                            "risk_level": "L3",
                            "summary": "Candidate metadata summary.",
                        }
                    ],
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_auto_meta",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure needs one more round.",
            "outputs": {
                "data": {
                    "timing_closure": {
                        "after_timing": {"wns": 0.25, "setup_violations": 0},
                        "comparison": {
                            "improved": True,
                        },
                    }
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_auto_meta",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["risk_level"], "L3")
        self.assertEqual(decision.next_action_proposal["summary"], "Candidate metadata summary.")

    def test_ila_auto_debug_blocks_when_retry_budget_is_exhausted(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_auto_1",
            "workflow_id": workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {
                    "hw_server_url": "127.0.0.1:3121",
                    "hw_target_substring": "missing_target",
                    "device_part": "xc7z020",
                },
                "auto_debug": {
                    "enabled": True,
                    "goal": "capture_ready",
                    "max_iterations": 1,
                    "retry_spec_library": [
                        "210512180081"
                    ],
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_auto_1",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "ila_debug": {
                        "selected_hw_ila": None,
                        "hw_programming": {"hw_ila_count": 0},
                        "capture_summary": {
                            "status": "programmed_without_visible_ila",
                            "hw_ila_count": 0,
                            "capture_triggered": False,
                            "capture_uploaded": False,
                        },
                    }
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_auto_1",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "ila_auto_debug_iteration_limit_reached")

    def test_submit_user_input_updates_waiting_iteration_payload(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        manager.record_action_proposal(
            workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_sim_waiting",
                "workflow_id": workflow_id,
                "action_type": "draft_intent_run_simulation",
                "target_domain": "simulation",
                "payload": {
                    "draft_method_name": "draft_intent_run_simulation",
                    "stability": "draft_internal",
                },
            },
        )
        manager.wait_for_user_input(
            workflow_id,
            iteration.iteration_id,
            pending_user_input={
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "missing_fields": ["project_path", "toolchain", "spec"],
            },
        )

        result = manager.submit_user_input(
            workflow_id,
            provided_input={
                "project_path": "D:/repo/demo/top_recovered.xpr",
                "toolchain_id": "vivado_recovered",
                "spec": {
                    "simulation_top": "tb_demo",
                    "testbench_path_or_name": "tb_demo.v",
                },
            },
        )
        record = manager.get_workflow(workflow_id)

        self.assertEqual(result.state, WorkflowState.RUNNING)
        self.assertIsNone(result.data["pending_user_input"])
        self.assertEqual(record.context.project_path, "D:/repo/demo/top_recovered.xpr")
        self.assertEqual(record.context.toolchain_id, "vivado_recovered")
        self.assertEqual(
            record.latest_iteration.action_proposal["payload"]["spec"]["simulation_top"],
            "tb_demo",
        )

    def test_submit_user_input_keeps_waiting_state_when_candidates_are_still_missing(self) -> None:
        manager, workflow_id = self.make_workflow()
        iteration = manager.create_iteration(workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.record_action_proposal(
            workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_timing_waiting",
                "workflow_id": workflow_id,
                "action_type": "draft_intent_execute_timing_closure",
                "target_domain": "timing_closure",
                "risk_level": "L3",
                "payload": {
                    "draft_method_name": "draft_intent_execute_timing_closure",
                    "stability": "draft_internal",
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS.",
                        "constraint_strategy": "baseline_clock_patch",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    },
                    "auto_advance": {
                        "enabled": True,
                        "max_iterations": 2,
                        "target_wns": 0.5,
                        "max_setup_violations": 0,
                    },
                },
            },
        )
        manager.wait_for_user_input(
            workflow_id,
            iteration.iteration_id,
            pending_user_input={
                "status": "requires_user_input",
                "input_type": "timing_closure_candidate_constraints",
                "after_wns": 0.25,
                "target_wns": 0.5,
            },
        )

        result = manager.submit_user_input(
            workflow_id,
            provided_input={"candidate_constraints": []},
        )

        self.assertEqual(result.state, WorkflowState.WAITING_FOR_INPUT)
        self.assertEqual(
            result.data["pending_user_input"]["input_type"],
            "timing_closure_candidate_constraints",
        )

    def test_file_workflow_store_recovers_waiting_confirmation_snapshot_after_restart(self) -> None:
        store = self.make_file_store()
        manager = WorkflowManager(store=store)
        workflow = manager.create_workflow(
            workspace_id="ws_persist",
            project_path="D:/repo/demo/persist.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"goal": "persist confirmation"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.record_action_proposal(
            workflow.workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_persist_confirm",
                "workflow_id": workflow.workflow_id,
                "requires_confirmation": True,
            },
        )
        manager.wait_for_confirmation(
            workflow.workflow_id,
            iteration.iteration_id,
            confirmation_request={
                "confirmation_id": "confirm_persist_001",
                "workflow_id": workflow.workflow_id,
                "status": "requires_confirmation",
            },
        )

        restarted = WorkflowManager(store=store)
        result = restarted.get_workflow_result(workflow.workflow_id)
        context = restarted.get_workflow_context(workflow.workflow_id)

        self.assertEqual(result.state, WorkflowState.WAITING_FOR_CONFIRMATION)
        self.assertEqual(result.pending_confirmation["confirmation_id"], "confirm_persist_001")
        self.assertEqual(context.pending_confirmation_id, "confirm_persist_001")
        self.assertEqual(restarted.list_workflows("ws_persist")[0].workflow_id, workflow.workflow_id)

    def test_file_workflow_store_recovers_waiting_input_and_canceled_states_after_restart(self) -> None:
        store = self.make_file_store()
        manager = WorkflowManager(store=store)
        waiting = manager.create_workflow(
            workspace_id="ws_persist",
            design_intent={"goal": "persist input"},
        )
        waiting_iteration = manager.create_iteration(waiting.workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.wait_for_user_input(
            waiting.workflow_id,
            waiting_iteration.iteration_id,
            pending_user_input={
                "status": "requires_user_input",
                "input_type": "workflow_execution_context",
                "missing_fields": ["project_path", "toolchain"],
            },
        )

        canceled = manager.create_workflow(
            workspace_id="ws_persist",
            design_intent={"goal": "persist cancel"},
        )
        canceled_iteration = manager.create_iteration(canceled.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        manager.cancel_workflow(canceled.workflow_id, summary="Persist canceled workflow.")

        restarted = WorkflowManager(store=store)
        waiting_result = restarted.get_workflow_result(waiting.workflow_id)
        canceled_result = restarted.get_workflow_result(canceled.workflow_id)

        self.assertEqual(waiting_result.state, WorkflowState.WAITING_FOR_INPUT)
        self.assertEqual(waiting_result.data["pending_user_input"]["missing_fields"], ["project_path", "toolchain"])
        self.assertEqual(canceled_result.state, WorkflowState.CANCELED)
        self.assertIsNone(canceled_result.data["pending_user_input"])

    def test_file_workflow_store_preserves_confirmed_state_after_restart(self) -> None:
        store = self.make_file_store()
        manager = WorkflowManager(store=store)
        workflow = manager.create_workflow(
            workspace_id="ws_persist",
            design_intent={"goal": "persist confirm transition"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.RISK_EVALUATION)
        manager.record_action_proposal(
            workflow.workflow_id,
            iteration.iteration_id,
            {
                "proposal_id": "proposal_confirm_transition",
                "workflow_id": workflow.workflow_id,
                "requires_confirmation": True,
            },
        )
        manager.wait_for_confirmation(
            workflow.workflow_id,
            iteration.iteration_id,
            confirmation_request={
                "confirmation_id": "confirm_transition_001",
                "workflow_id": workflow.workflow_id,
                "status": "requires_confirmation",
            },
        )
        manager.confirm_workflow(workflow.workflow_id, summary="Persist confirmed transition.")

        restarted = WorkflowManager(store=store)
        result = restarted.get_workflow_result(workflow.workflow_id)

        self.assertEqual(result.state, WorkflowState.RUNNING)
        self.assertIsNone(result.pending_confirmation)
        self.assertEqual(result.data["control_action"], "confirmed")

    def test_simulation_to_timing_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_cross_domain",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain": {
                    "simulation_to_timing_closure": {
                        "enabled": True,
                        "constraint_strategy": "simulation_guided_timing_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_cross_domain",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_001",
                            "domain": "simulation",
                            "status": "passed",
                            "findings": [
                                {
                                    "id": "finding_sim_001",
                                    "category": "timing_suspect",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_cross_domain",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertEqual(decision.next_action_proposal["risk_level"], "L2")
        self.assertTrue(decision.next_action_proposal["design_delta_preview"])
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "simulation.timing_suspect")

    def test_simulation_to_timing_cross_domain_blocks_on_pure_functional_bug(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain": {
                    "simulation_to_timing_closure": {
                        "enabled": True,
                        "constraint_strategy": "simulation_guided_timing_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_blocked",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation ended with a reproducible functional defect.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_002",
                            "domain": "simulation",
                            "status": "failed",
                            "findings": [
                                {
                                    "id": "finding_sim_002",
                                    "category": "functional_bug",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "pure_functional_bug")

    def test_simulation_to_ila_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            hardware_context={
                "autonomous_hardware_debug_allowed": True,
                "target_locked": True,
                "hw_target_substring": "210512180081",
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_to_ila",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain": {
                    "simulation_to_ila_debug": {
                        "enabled": True,
                        "ila_debug_candidates": [
                            {
                                "candidate_id": "ila_probe_reuse_1",
                                "hw_server_url": "127.0.0.1:3121",
                                "hw_target_substring": "210512180081",
                                "translation_mode": "visibility_check_existing_setup",
                                "probe_mapping": ["stall_window->u_ila_0/probe0"],
                                "runtime_symptom_summary": "Capture the board-only stall window around the AXI handshake.",
                                "reuse_existing_capture_config": True,
                                "reuse_existing_ila_setup": True,
                                "risk_level": "L1",
                                "supported_trigger_kinds": ["simulation.functional_fail_reproducible"],
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_to_ila",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation ended with a reproducible runtime-only failure.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_ila_001",
                            "domain": "simulation",
                            "status": "failed",
                            "findings": [
                                {"id": "finding_sim_ila_001", "category": "functional_fail_reproducible"},
                                {"id": "finding_sim_ila_002", "category": "hardware_corroboration_needed"},
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_to_ila",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "ila_debug")
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "simulation.functional_fail_reproducible")
        self.assertEqual(decision.result_data["domain_transition"]["probe_mapping_count"], 1)

    def test_simulation_to_ila_cross_domain_requires_confirmation_when_hardware_side_effects_are_not_low_risk(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            hardware_context={
                "autonomous_hardware_debug_allowed": True,
                "target_locked": False,
                "hw_target_substring": "210512180081",
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_to_ila_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain_provenance": {
                    "coverage_proof_refs": ["coverage_proof_topology_sim"],
                    "coverage_assessment_ref": "coverage_proof_topology_sim",
                    "gap_codes": ["system_contract_conservative"],
                    "gap_families": ["system_contract"],
                    "alignment_strategy": "topology_aware_interface_mapping",
                    "alignment_confidence": "moderate",
                    "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                    "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                    "target_alignment": True,
                    "matched_target_refs": ["interface_surface:control_plane"],
                },
                "cross_domain": {
                    "simulation_to_ila_debug": {
                        "enabled": True,
                        "ila_debug_candidates": [
                            {
                                "candidate_id": "ila_probe_rebuild_1",
                                "hw_server_url": "127.0.0.1:3121",
                                "hw_target_substring": "210512180081",
                                "translation_mode": "observe_existing_probe_set",
                                "probe_mapping": ["stall_window->u_ila_0/probe0"],
                                "runtime_symptom_summary": "Confirm the board-only stall window on hardware.",
                                "reuse_existing_capture_config": True,
                                "reuse_existing_ila_setup": False,
                                "writes_debug_assets": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_to_ila_confirm",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation indicates a hardware-only symptom.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_ila_002",
                            "domain": "simulation",
                            "status": "passed",
                            "findings": [
                                {"id": "finding_sim_ila_003", "category": "timing_suspect"},
                                {"id": "finding_sim_ila_004", "category": "runtime_only_symptom"},
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_to_ila_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "ila_debug")
        self.assertTrue(decision.next_action_proposal["requires_confirmation"])
        self.assertEqual(
            decision.result_data["domain_transition"]["alignment_confidence"],
            "moderate",
        )
        self.assertIn(
            "system_contract",
            decision.result_data["domain_transition"]["gap_families"],
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["alignment_strategy"],
            "topology_aware_interface_mapping",
        )

    def test_simulation_to_ila_cross_domain_requires_input_when_probe_mapping_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            hardware_context={
                "autonomous_hardware_debug_allowed": True,
                "target_locked": True,
                "hw_target_substring": "210512180081",
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_to_ila_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain": {
                    "simulation_to_ila_debug": {
                        "enabled": True,
                        "ila_debug_candidates": [
                            {
                                "candidate_id": "ila_probe_missing",
                                "hw_server_url": "127.0.0.1:3121",
                                "translation_mode": "visibility_check_existing_setup",
                                "reuse_existing_capture_config": True,
                                "reuse_existing_ila_setup": True,
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_to_ila_input",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation indicates a runtime-only symptom.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_ila_003",
                            "domain": "simulation",
                            "status": "failed",
                            "findings": [
                                {"id": "finding_sim_ila_005", "category": "functional_fail_reproducible"},
                                {"id": "finding_sim_ila_006", "category": "hardware_corroboration_needed"},
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_to_ila_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn(
            "request_data.cross_domain.simulation_to_ila_debug.probe_mapping",
            decision.pending_user_input["missing_fields"],
        )

    def test_simulation_to_ila_cross_domain_blocks_on_pure_functional_bug(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_sim_to_ila_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_run_simulation",
            "target_domain": "simulation",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_run_simulation",
                "stability": "draft_internal",
                "spec": {
                    "simulation_top": "tb_counter",
                    "testbench_path_or_name": "D:/repo/demo/tb_counter.v",
                },
                "cross_domain": {
                    "simulation_to_ila_debug": {
                        "enabled": True,
                        "ila_debug_candidates": [
                            {
                                "candidate_id": "ila_probe_unused",
                                "hw_server_url": "127.0.0.1:3121",
                                "hw_target_substring": "210512180081",
                                "translation_mode": "visibility_check_existing_setup",
                                "probe_mapping": ["symptom->probe0"],
                                "runtime_symptom_summary": "Would have captured the board-level pulse.",
                                "reuse_existing_capture_config": True,
                                "reuse_existing_ila_setup": True,
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_sim_to_ila_blocked",
            "task_type": "draft_intent_run_simulation",
            "state": "succeeded",
            "summary": "Simulation found a purely functional bug.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_sim_ila_004",
                            "domain": "simulation",
                            "status": "failed",
                            "findings": [
                                {"id": "finding_sim_ila_007", "category": "functional_bug"},
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_sim_to_ila_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "pure_functional_bug")

    def test_ila_to_timing_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_cross_domain",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {
                    "hw_server_url": "127.0.0.1:3121",
                    "hw_target_substring": "210512180081",
                    "clock_domain": "sys_clk",
                    "path_group": "data_path",
                },
                "cross_domain": {
                    "ila_to_timing_closure": {
                        "enabled": True,
                        "constraint_strategy": "ila_guided_runtime_timing_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_cross_domain",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "ila_debug": {
                        "selected_hw_ila": "u_ila_0",
                        "hw_programming": {"hw_ila_count": 1},
                        "capture_summary": {
                            "status": "ready_for_capture_upload",
                            "selected_hw_ila": "u_ila_0",
                            "hw_ila_count": 1,
                        },
                    },
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_001",
                            "domain": "ila",
                            "status": "passed",
                            "subject_refs": ["clock_domain:sys_clk", "path_group:data_path"],
                            "metrics": {
                                "capture_ready": True,
                                "clock_domain_mapped": True,
                                "path_group_mapped": True,
                            },
                            "findings": [
                                {
                                    "id": "finding_ila_001",
                                    "category": "timing_like_runtime_issue",
                                }
                            ],
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_cross_domain",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "ila.timing_like_runtime_issue")
        self.assertEqual(decision.result_data["domain_transition"]["clock_domain"], "sys_clk")

    def test_ila_to_timing_cross_domain_requires_input_when_clock_mapping_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {
                    "hw_server_url": "127.0.0.1:3121",
                    "hw_target_substring": "210512180081",
                },
                "cross_domain": {
                    "ila_to_timing_closure": {
                        "enabled": True,
                        "constraint_strategy": "ila_guided_runtime_timing_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_input",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "ila_debug": {
                        "selected_hw_ila": "u_ila_0",
                        "hw_programming": {"hw_ila_count": 1},
                        "capture_summary": {
                            "status": "ready_for_capture_upload",
                            "selected_hw_ila": "u_ila_0",
                            "hw_ila_count": 1,
                        },
                    },
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_002",
                            "domain": "ila",
                            "status": "passed",
                            "subject_refs": [],
                            "metrics": {
                                "capture_ready": True,
                                "clock_domain_mapped": False,
                                "path_group_mapped": False,
                            },
                            "findings": [
                                {
                                    "id": "finding_ila_002",
                                    "category": "timing_like_runtime_issue",
                                }
                            ],
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn("request_data.spec.clock_domain", decision.pending_user_input["missing_fields"])

    def test_ila_to_simulation_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_to_sim",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {
                    "hw_server_url": "127.0.0.1:3121",
                    "hw_target_substring": "210512180081",
                },
                "cross_domain": {
                    "ila_to_simulation": {
                        "enabled": True,
                        "simulation_candidates": [
                            {
                                "candidate_id": "sim_replay_1",
                                "simulation_top": "tb_counter",
                                "testbench_path_or_name": "tb_counter.v",
                                "runtime": "200ns",
                                "translation_mode": "rerun_existing_test",
                                "capture_signal_map": ["counter_value->dut/count"],
                                "expected_behavior_summary": "The counter should reproduce the captured stall window.",
                                "risk_level": "L1",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_to_sim",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_sim_001",
                            "domain": "ila",
                            "status": "passed",
                            "metrics": {"capture_ready": True},
                            "findings": [
                                {
                                    "id": "finding_ila_sim_001",
                                    "category": "reproducible_behavior_trace",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_to_sim",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "ila.reproducible_behavior_trace")

    def test_ila_to_simulation_cross_domain_requires_confirmation_when_user_assets_would_change(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_to_sim_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {"hw_server_url": "127.0.0.1:3121"},
                "cross_domain": {
                    "ila_to_simulation": {
                        "enabled": True,
                        "simulation_candidates": [
                            {
                                "candidate_id": "sim_replay_2",
                                "simulation_top": "tb_counter",
                                "testbench_path_or_name": "tb_counter.v",
                                "translation_mode": "rerun_existing_test",
                                "capture_signal_map": ["counter_value->dut/count"],
                                "expected_behavior_summary": "Recreate the captured pulse train.",
                                "writes_user_assets": True,
                                "risk_level": "L1",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_to_sim_confirm",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_sim_002",
                            "domain": "ila",
                            "status": "passed",
                            "metrics": {"capture_ready": True},
                            "findings": [
                                {
                                    "id": "finding_ila_sim_002",
                                    "category": "hardware_only_symptom",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_to_sim_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertTrue(decision.next_action_proposal["requires_confirmation"])

    def test_ila_to_simulation_cross_domain_requires_input_when_mapping_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_to_sim_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {"hw_server_url": "127.0.0.1:3121"},
                "cross_domain": {
                    "ila_to_simulation": {
                        "enabled": True,
                        "simulation_candidates": [
                            {
                                "simulation_top": "tb_counter",
                                "testbench_path_or_name": "tb_counter.v",
                                "translation_mode": "rerun_existing_test",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_to_sim_input",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_sim_003",
                            "domain": "ila",
                            "status": "passed",
                            "metrics": {"capture_ready": True},
                            "findings": [
                                {
                                    "id": "finding_ila_sim_003",
                                    "category": "reproducible_behavior_trace",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_to_sim_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn(
            "request_data.cross_domain.ila_to_simulation.capture_signal_map",
            decision.pending_user_input["missing_fields"],
        )

    def test_ila_to_simulation_cross_domain_blocks_when_capture_is_not_replayable(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_ila_to_sim_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_ila_debug",
            "target_domain": "ila_debug",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_ila_debug",
                "stability": "draft_internal",
                "spec": {"hw_server_url": "127.0.0.1:3121"},
                "cross_domain": {
                    "ila_to_simulation": {
                        "enabled": True,
                        "simulation_candidates": [
                            {
                                "simulation_top": "tb_counter",
                                "testbench_path_or_name": "tb_counter.v",
                                "translation_mode": "rerun_existing_test",
                                "capture_signal_map": ["counter_value->dut/count"],
                                "expected_behavior_summary": "Recreate the captured pulse train.",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_ila_to_sim_blocked",
            "task_type": "draft_intent_execute_ila_debug",
            "state": "succeeded",
            "summary": "ILA debug minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_ila_sim_004",
                            "domain": "ila",
                            "status": "passed",
                            "metrics": {"capture_ready": True},
                            "findings": [
                                {
                                    "id": "finding_ila_sim_004",
                                    "category": "timing_like_runtime_issue",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_ila_to_sim_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "ila_not_simulation_replayable")

    def test_timing_to_design_ip_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "ai_managed_ips": ["axi_pipe_stage"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_cross_domain",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach non-negative WNS on the primary clock.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "cross_domain": {
                    "timing_to_design_ip": {
                        "enabled": True,
                        "design_ip_candidates": [
                            {
                                "candidate_id": "cand_axi_pipe_stage",
                                "target_ip": "axi_pipe_stage",
                                "ip_name": "axi_pipe_stage",
                                "module_name": "axi_pipe_stage",
                                "description": "Retune the AI-managed wrapper register slice depth.",
                                "body_lines": ["assign data_out = data_in;"],
                                "change_scope": "wrapper_only",
                                "ai_managed": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_cross_domain",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_001",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["ip:axi_pipe_stage"],
                            "metrics": {
                                "hotspot_scope": "ip",
                                "localized_target_count": 1,
                            },
                            "findings": [
                                {
                                    "id": "finding_timing_001",
                                    "category": "localized_hotspot",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_cross_domain",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "ip")
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "timing.localized_hotspot")
        self.assertEqual(decision.result_data["domain_transition"]["hotspot_ip"], "axi_pipe_stage")

    def test_timing_to_design_ip_prefers_adapter_generated_candidate_over_manual_candidate(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"ai_managed_ips": ["axi_pipe_stage"]},
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_auto_ip",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach non-negative WNS on the primary clock.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": ["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
                },
                "cross_domain": {
                    "timing_to_design_ip": {
                        "enabled": True,
                        "design_ip_candidates": [
                            {
                                "candidate_id": "manual_axi_pipe_stage",
                                "target_ip": "axi_pipe_stage",
                                "ip_name": "axi_pipe_stage",
                                "module_name": "axi_pipe_stage",
                                "description": "Manual fallback candidate.",
                                "change_scope": "wrapper_only",
                                "ai_managed": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_auto_ip",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure completed with a localized IP hotspot.",
            "outputs": {
                "data": {
                    "timing_to_design_ip": {
                        "enabled": True,
                        "candidate_generation": {"status": "generated", "hotspot_scope": "ip"},
                        "design_ip_candidates": [
                            {
                                "candidate_id": "auto_axi_pipe_stage",
                                "target_ip": "axi_pipe_stage",
                                "spec": {
                                    "ip_name": "axi_pipe_stage",
                                    "module_name": "axi_pipe_stage",
                                    "description": "Adapter-generated wrapper retiming scaffold.",
                                    "body_lines": ["assign data_out = data_in;"],
                                },
                                "change_scope": "wrapper_only",
                                "ai_managed": True,
                                "managed_scope_proof": ["timing_spec.ai_managed_target=true"],
                                "risk_level": "L3",
                                "summary": "Auto candidate from timing adapter.",
                                "supported_trigger_kinds": ["timing.localized_hotspot"],
                            }
                        ],
                    },
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_auto_ip_001",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["ip:axi_pipe_stage"],
                            "metrics": {"hotspot_scope": "ip", "localized_target_count": 1},
                            "findings": [{"id": "finding_timing_auto_ip_001", "category": "localized_hotspot"}],
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_auto_ip",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "ip")
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["candidate_source"],
            "adapter_generated",
        )
        self.assertEqual(decision.result_data["domain_transition"]["candidate_source"], "adapter_generated")
        self.assertEqual(decision.result_data["domain_transition"]["candidate_generation"]["status"], "generated")
        self.assertEqual(decision.result_data["domain_transition"]["candidate_summary"], "Auto candidate from timing adapter.")

    def test_timing_to_design_ip_cross_domain_blocks_when_hotspot_scope_is_not_ip(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Reach non-negative WNS on the primary clock.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "cross_domain": {
                    "timing_to_design_ip": {
                        "enabled": True,
                        "design_ip_candidates": [
                            {
                                "target_ip": "axi_pipe_stage",
                                "ip_name": "axi_pipe_stage",
                                "module_name": "axi_pipe_stage",
                                "description": "Retune the wrapper.",
                                "change_scope": "wrapper_only",
                                "ai_managed": True,
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_blocked",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_002",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["ip:axi_pipe_stage"],
                            "metrics": {
                                "hotspot_scope": "constraint",
                                "localized_target_count": 1,
                            },
                            "findings": [
                                {
                                    "id": "finding_timing_002",
                                    "category": "localized_hotspot",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "timing_hotspot_not_ip_scoped")

    def test_timing_to_design_block_design_cross_domain_decision_generates_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workflow_id="wf_cross_bd",
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "ai_managed_block_design_regions": ["axi_fabric_region"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_to_bd",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Improve AXI fabric timing.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "cross_domain": {
                    "timing_to_design_block_design": {
                        "enabled": True,
                        "design_block_design_candidates": [
                            {
                                "candidate_id": "cand_axi_fabric_region",
                                "target_bd_region": "axi_fabric_region",
                                "bd_name": "soc_bd",
                                "ip_instances": [
                                    {
                                        "instance_name": "processing_system7_0",
                                        "vlnv": "xilinx.com:ip:processing_system7:5.5",
                                    },
                                    {
                                        "instance_name": "axi_gpio_0",
                                        "vlnv": "xilinx.com:ip:axi_gpio:2.0",
                                        "properties": {"C_GPIO_WIDTH": "8"},
                                    },
                                ],
                                "interface_connections": [
                                    {
                                        "kind": "interface",
                                        "source": "processing_system7_0/M_AXI_GP0",
                                        "target": "axi_gpio_0/S_AXI",
                                    }
                                ],
                                "net_connections": [
                                    {
                                        "kind": "net",
                                        "source": "processing_system7_0/FCLK_CLK0",
                                        "target": "axi_gpio_0/s_axi_aclk",
                                    }
                                ],
                                "change_scope": "internal_connection_or_param_only",
                                "ai_managed": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_to_bd",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_bd_001",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["bd_region:axi_fabric_region"],
                            "metrics": {
                                "hotspot_scope": "interconnect",
                                "localized_target_count": 1,
                            },
                            "findings": [
                                {
                                    "id": "finding_timing_bd_001",
                                    "category": "localized_hotspot",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_to_bd",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "block_design")
        self.assertEqual(decision.result_data["domain_transition"]["trigger_kind"], "timing.localized_hotspot")
        self.assertEqual(decision.result_data["domain_transition"]["hotspot_bd_region"], "axi_fabric_region")

    def test_timing_to_design_block_design_falls_back_to_manual_candidate_when_auto_candidates_do_not_match(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workflow_id="wf_cross_bd_fallback",
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"ai_managed_block_design_regions": ["axi_fabric_region"]},
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_to_bd_fallback",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Improve AXI fabric timing.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": ["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
                },
                "cross_domain": {
                    "timing_to_design_block_design": {
                        "enabled": True,
                        "design_block_design_candidates": [
                            {
                                "candidate_id": "manual_axi_fabric_region",
                                "target_bd_region": "axi_fabric_region",
                                "bd_name": "soc_bd",
                                "ip_instances": [
                                    {
                                        "instance_name": "smartconnect_0",
                                        "vlnv": "xilinx.com:ip:smartconnect:1.0",
                                    }
                                ],
                                "change_scope": "internal_connection_or_param_only",
                                "ai_managed": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_to_bd_fallback",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure completed with a localized BD hotspot.",
            "outputs": {
                "data": {
                    "timing_to_design_block_design": {
                        "enabled": True,
                        "candidate_generation": {"status": "generated", "hotspot_scope": "interconnect"},
                        "design_block_design_candidates": [
                            {
                                "candidate_id": "auto_clocking_region",
                                "target_bd_region": "clocking_region",
                                "spec": {
                                    "bd_name": "soc_bd",
                                    "ip_instances": [
                                        {
                                            "instance_name": "clk_wiz_0",
                                            "vlnv": "xilinx.com:ip:clk_wiz:6.0",
                                        }
                                    ],
                                },
                                "change_scope": "parameter_only",
                                "ai_managed": True,
                                "managed_scope_proof": ["timing_spec.hotspot_bd_candidates includes clocking_region"],
                                "risk_level": "L3",
                                "supported_trigger_kinds": ["timing.localized_hotspot"],
                            }
                        ],
                    },
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_bd_fallback_001",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["bd_region:axi_fabric_region"],
                            "metrics": {"hotspot_scope": "interconnect", "localized_target_count": 1},
                            "findings": [{"id": "finding_timing_bd_fallback_001", "category": "localized_hotspot"}],
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_to_bd_fallback",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "block_design")
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["candidate_source"],
            "request_config",
        )
        self.assertEqual(decision.result_data["domain_transition"]["candidate_source"], "request_config")
        self.assertEqual(decision.result_data["domain_transition"]["candidate_generation"]["status"], "generated")

    def test_timing_to_design_block_design_cross_domain_requires_confirmation_for_clock_tree_changes(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "ai_managed_block_design_regions": ["clocking_region"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_to_bd_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Improve clocking-region timing.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "cross_domain": {
                    "timing_to_design_block_design": {
                        "enabled": True,
                        "design_block_design_candidates": [
                            {
                                "candidate_id": "cand_clocking_region",
                                "target_bd_region": "clocking_region",
                                "bd_name": "soc_bd",
                                "ip_instances": [
                                    {
                                        "instance_name": "processing_system7_0",
                                        "vlnv": "xilinx.com:ip:processing_system7:5.5",
                                    }
                                ],
                                "change_scope": "internal_connection_or_param_only",
                                "ai_managed": True,
                                "touches_clock_tree": True,
                                "risk_level": "L2",
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_to_bd_confirm",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_bd_002",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["bd_region:clocking_region"],
                            "metrics": {
                                "hotspot_scope": "clocking",
                                "localized_target_count": 1,
                            },
                            "findings": [
                                {
                                    "id": "finding_timing_bd_002",
                                    "category": "localized_hotspot",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_to_bd_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "block_design")
        self.assertTrue(decision.next_action_proposal["requires_confirmation"])

    def test_timing_to_design_block_design_cross_domain_blocks_when_hotspot_scope_is_not_block_design(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_cross_domain",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_timing_to_bd_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_execute_timing_closure",
            "target_domain": "timing_closure",
            "risk_level": "L2",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_execute_timing_closure",
                "stability": "draft_internal",
                "spec": {
                    "goal": "Improve localized timing.",
                    "constraint_strategy": "localized_hotspot_analysis",
                    "candidate_constraints": [
                        "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                    ],
                },
                "cross_domain": {
                    "timing_to_design_block_design": {
                        "enabled": True,
                        "design_block_design_candidates": [
                            {
                                "target_bd_region": "axi_fabric_region",
                                "bd_name": "soc_bd",
                                "ip_instances": [
                                    {
                                        "instance_name": "processing_system7_0",
                                        "vlnv": "xilinx.com:ip:processing_system7:5.5",
                                    }
                                ],
                                "change_scope": "internal_connection_or_param_only",
                                "ai_managed": True,
                            }
                        ],
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_timing_to_bd_blocked",
            "task_type": "draft_intent_execute_timing_closure",
            "state": "succeeded",
            "summary": "Timing closure minimal closure completed successfully.",
            "outputs": {
                "data": {
                    "evidence_bundles": [
                        {
                            "evidence_id": "evidence_timing_bd_003",
                            "domain": "timing",
                            "status": "passed",
                            "subject_refs": ["bd_region:axi_fabric_region"],
                            "metrics": {
                                "hotspot_scope": "ip",
                                "localized_target_count": 1,
                            },
                            "findings": [
                                {
                                    "id": "finding_timing_bd_003",
                                    "category": "localized_hotspot",
                                }
                            ],
                        }
                    ]
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_timing_to_bd_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "timing_hotspot_not_block_design_scoped")

    def test_design_ip_to_timing_revalidation_generates_revalidate_only_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
                "ai_managed_ips": ["axi_pipe_stage"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_reentry",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "axi_pipe_stage",
                    "module_name": "axi_pipe_stage",
                    "description": "Retune an AI-managed wrapper stage.",
                    "body_lines": ["assign data_out = data_in;"],
                },
                "cross_domain": {
                    "design_ip_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_reentry",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "custom_ip": {
                        "spec": {
                            "ip_name": "axi_pipe_stage",
                            "module_name": "axi_pipe_stage",
                        }
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_generate",
                            "target_domain": "ip",
                            "change_type": "generate",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/axi_pipe_stage.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        },
                        {
                            "delta_id": "delta_ip_package",
                            "target_domain": "ip",
                            "change_type": "package",
                            "affected_objects": [
                                {"object_type": "component_xml", "object_ref": "D:/repo/demo/component.xml"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        },
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_reentry",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertEqual(
            decision.next_action_proposal["payload"]["spec"]["constraint_strategy"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(decision.next_action_proposal["payload"]["spec"]["revalidate_only"])
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["follow_up_class"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(decision.next_action_proposal["payload"]["cross_domain_provenance"]["revalidate_only"])
        self.assertEqual(decision.result_data["domain_transition"]["trigger_delta_id"], "delta_ip_package")
        self.assertEqual(
            decision.result_data["domain_transition"]["delta_change_types"],
            ["generate", "package"],
        )
        self.assertTrue(decision.result_data["domain_transition"]["managed_scope_proof"])
        self.assertTrue(
            all(
                item.lstrip().startswith("#")
                for item in decision.next_action_proposal["payload"]["spec"]["candidate_constraints"]
            )
        )

    def test_design_ip_to_timing_revalidation_requires_confirmation_when_managed_scope_is_unproven(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_reentry_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "user_like_ip",
                    "module_name": "user_like_ip",
                    "description": "Generated IP without managed-scope proof.",
                    "body_lines": ["assign data_out = data_in;"],
                },
                "cross_domain": {
                    "design_ip_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_reentry_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_generate_unproven",
                            "target_domain": "ip",
                            "change_type": "generate",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/user_like_ip.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_reentry_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertTrue(decision.next_action_proposal["payload"]["spec"]["revalidate_only"])
        self.assertEqual(decision.result_data["domain_transition"]["disposition"], "requires_confirmation")
        self.assertEqual(decision.result_data["domain_transition"]["managed_scope_proof"], [])

    def test_design_ip_to_timing_revalidation_requires_input_when_timing_context_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"ai_managed_ips": ["axi_pipe_stage"]},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_reentry_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "axi_pipe_stage",
                    "module_name": "axi_pipe_stage",
                    "description": "Generated IP missing timing context.",
                    "body_lines": ["assign data_out = data_in;"],
                },
                "cross_domain": {
                    "design_ip_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_reentry_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_generate_input",
                            "target_domain": "ip",
                            "change_type": "generate",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/axi_pipe_stage.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_reentry_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.pending_user_input["missing_fields"],
            [
                "design_intent.timing_goal",
                "design_intent.primary_clock",
                "design_intent.constraint_baseline",
            ],
        )

    def test_design_ip_to_timing_revalidation_blocks_when_no_ip_design_delta_is_available(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
                "ai_managed_ips": ["axi_pipe_stage"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_reentry_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "axi_pipe_stage",
                    "module_name": "axi_pipe_stage",
                    "description": "Generated IP without a suitable IP delta.",
                    "body_lines": ["assign data_out = data_in;"],
                },
                "cross_domain": {
                    "design_ip_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_reentry_blocked",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_project_only",
                            "target_domain": "project",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "project", "object_ref": "D:/repo/demo/top.xpr"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_reentry_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "design_ip_delta_not_revalidation_candidate")

    def test_design_ip_to_simulation_revalidation_generates_post_design_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "sim_top_ref": "tb_pulse_counter",
                "testbench_ref": "D:/repo/demo/tb_pulse_counter.sv",
                "expected_behavior_ref": "oracle:pulse_counter_basic",
                "stimulus_mapping_ref": "stimulus:pulse_counter_basic",
                "coverage_scope": "interface_surface",
                "coverage_assessment_ref": "coverage:pulse_counter_basic",
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "custom_ip": {"spec": {"ip_name": "pulse_counter_ip", "module_name": "pulse_counter"}},
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["follow_up_class"],
            "post_design_functional_revalidation",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["coverage_scope"],
            "interface_surface",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["used_testbench_ref"],
            "D:/repo/demo/tb_pulse_counter.sv",
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["coverage_assessment_ref"],
            "coverage:pulse_counter_basic",
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["trigger_delta_id"],
            "delta_ip_update",
        )

    def test_design_ip_to_simulation_revalidation_prefers_coverage_refs_over_legacy_semantic_fields(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_refs",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "sim_top_ref": "legacy_tb_top",
                "testbench_ref": "D:/repo/demo/legacy_tb.sv",
                "expected_behavior_ref": "oracle:legacy_behavior",
                "stimulus_mapping_ref": "stimulus:legacy_behavior",
                "coverage_scope": "integration_testbench",
                "coverage_assessment_ref": "coverage:legacy_behavior",
                "simulation_context_inventory_ref": "sim_ctx_ref_001",
                "coverage_inventory_ref": "coverage_inventory_ref_001",
                "coverage_proof_refs": ["coverage_proof_ref_001"],
                "last_post_design_simulation_ref": "post_sim_ref_001",
                "post_design_functional_policy_ref": "policy_ref_001",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_001": {
                        "inventory_id": "sim_ctx_ref_001",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_001": {
                        "inventory_id": "coverage_inventory_ref_001",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-02T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_001": {
                        "coverage_proof_id": "coverage_proof_ref_001",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior",
                        "stimulus_mapping_ref": "stimulus:ref_behavior",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-02T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_001": {
                        "policy_id": "policy_ref_001",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                        "summary": "Ref-based post-design functional revalidation.",
                    }
                },
                "post_design_simulations_by_ref": {
                    "post_sim_ref_001": {
                        "simulation_ref": "post_sim_ref_001",
                        "coverage_scope": "interface_surface",
                        "coverage_assessment_ref": "coverage_proof_ref_001",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_ref_first",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_ref_first",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_ref_first",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_ref_first",
        )

        self.assertEqual(decision.disposition, "continue")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["coverage_scope"], "interface_surface")
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/ref_tb.sv")
        self.assertEqual(provenance["expected_behavior_ref"], "oracle:ref_behavior")
        self.assertEqual(provenance["stimulus_mapping_ref"], "stimulus:ref_behavior")
        self.assertEqual(provenance["simulation_context_inventory_ref"], "sim_ctx_ref_001")
        self.assertEqual(provenance["coverage_inventory_ref"], "coverage_inventory_ref_001")
        self.assertEqual(provenance["coverage_proof_refs"], ["coverage_proof_ref_001"])
        self.assertEqual(provenance["post_design_functional_policy_ref"], "policy_ref_001")
        self.assertEqual(provenance["coverage_source_priority"], "ref_first")

    def test_design_ip_to_simulation_revalidation_requires_confirmation_with_conservative_contract_validation(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_contract_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_contract_confirm",
                "coverage_inventory_ref": "coverage_inventory_ref_contract_confirm",
                "coverage_proof_refs": ["coverage_proof_ref_contract_confirm"],
                "post_design_functional_policy_ref": "policy_ref_contract_confirm",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_contract_confirm": {
                        "inventory_id": "sim_ctx_ref_contract_confirm",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_contract.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_contract.sv"],
                        "expected_behavior_refs": ["oracle:contract_behavior"],
                        "stimulus_mapping_refs": ["stimulus:contract_behavior"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_contract_confirm": {
                        "inventory_id": "coverage_inventory_ref_contract_confirm",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_contract.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_contract.sv",
                        "expected_behavior_refs": ["oracle:contract_behavior"],
                        "stimulus_mapping_refs": ["stimulus:contract_behavior"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_contract_confirm": {
                        "coverage_proof_id": "coverage_proof_ref_contract_confirm",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_contract.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:contract_behavior",
                        "stimulus_mapping_ref": "stimulus:contract_behavior",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "oracle_contract_validation_ref": "oracle_validation_ref_confirm",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_confirm",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_confirm": {
                        "validation_ref": "oracle_validation_ref_confirm",
                        "contract_ref": "oracle:contract_behavior",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/pulse_counter.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_confirm": {
                        "validation_ref": "stimulus_validation_ref_confirm",
                        "contract_ref": "stimulus:contract_behavior",
                        "contract_kind": "stimulus",
                        "contract_source": "adapter_reported",
                        "contract_scope": "unit",
                        "binding_mode": "compatibility_fallback",
                        "validation_status": "conservative",
                        "validation_basis_ref": "contract_ref:stimulus:contract_behavior",
                        "validation_gap_codes": [
                            "no_user_authored_contract_found",
                            "contract_ref_semantic_freeze",
                        ],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_contract_confirm": {
                        "policy_id": "policy_ref_contract_confirm",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_contract_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_contract_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_contract_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_contract_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["contract_validation_statuses"]["stimulus"], "conservative")
        self.assertIn("no_user_authored_contract_found", transition["confirmation_contract_gap_codes"])
        self.assertEqual(provenance["oracle_contract_validation_ref"], "oracle_validation_ref_confirm")
        self.assertEqual(provenance["stimulus_contract_validation_ref"], "stimulus_validation_ref_confirm")
        self.assertIn("stimulus:conservative", provenance["contract_selection_trace"])

    def test_design_ip_to_simulation_revalidation_requires_input_when_contract_binding_is_ambiguous(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_contract_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_contract_input",
                "coverage_inventory_ref": "coverage_inventory_ref_contract_input",
                "coverage_proof_refs": ["coverage_proof_ref_contract_input"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_contract_input": {
                        "inventory_id": "sim_ctx_ref_contract_input",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_contract_input.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_contract_input.sv"],
                        "expected_behavior_refs": ["oracle:contract_input"],
                        "stimulus_mapping_refs": ["stimulus:contract_input"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_contract_input": {
                        "inventory_id": "coverage_inventory_ref_contract_input",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_contract_input.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_contract_input.sv",
                        "expected_behavior_refs": ["oracle:contract_input"],
                        "stimulus_mapping_refs": ["stimulus:contract_input"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_contract_input": {
                        "coverage_proof_id": "coverage_proof_ref_contract_input",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_contract_input.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:contract_input",
                        "stimulus_mapping_ref": "stimulus:contract_input",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "oracle_contract_validation_ref": "oracle_validation_ref_input",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_input",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_input": {
                        "validation_ref": "oracle_validation_ref_input",
                        "contract_ref": "oracle:contract_input",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "candidate_selected",
                        "validation_status": "ambiguous",
                        "validation_basis_ref": "contract_search:oracle:tb_ref_top",
                        "validation_gap_codes": [
                            "multiple_contract_candidates",
                            "binding_not_unique",
                        ],
                    },
                    "stimulus_validation_ref_input": {
                        "validation_ref": "stimulus_validation_ref_input",
                        "contract_ref": "stimulus:contract_input",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/pulse_counter.stimulus.json",
                        "validation_gap_codes": [],
                    },
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_contract_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_contract_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_contract_input",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_contract_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn("oracle_contract_binding", decision.pending_user_input["missing_fields"])
        self.assertIn(
            "binding_not_unique",
            decision.result_data["domain_transition"]["requires_input_contract_gap_codes"],
        )

    def test_design_ip_to_simulation_revalidation_requires_confirmation_with_conservative_semantic_validation(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_semantic_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_semantic_confirm",
                "coverage_inventory_ref": "coverage_inventory_ref_semantic_confirm",
                "coverage_proof_refs": ["coverage_proof_ref_semantic_confirm"],
                "post_design_functional_policy_ref": "policy_ref_semantic_confirm",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_semantic_confirm": {
                        "inventory_id": "sim_ctx_ref_semantic_confirm",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_semantic_confirm.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_semantic_confirm.sv"],
                        "expected_behavior_refs": ["oracle:semantic_confirm"],
                        "stimulus_mapping_refs": ["stimulus:semantic_confirm"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_semantic_confirm": {
                        "inventory_id": "coverage_inventory_ref_semantic_confirm",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_semantic_confirm.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_semantic_confirm.sv",
                        "expected_behavior_refs": ["oracle:semantic_confirm"],
                        "stimulus_mapping_refs": ["stimulus:semantic_confirm"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_semantic_confirm": {
                        "coverage_proof_id": "coverage_proof_ref_semantic_confirm",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_semantic_confirm.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:semantic_confirm",
                        "stimulus_mapping_ref": "stimulus:semantic_confirm",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_semantic_confirm",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_semantic_confirm",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_semantic_confirm": {
                        "validation_ref": "oracle_validation_ref_semantic_confirm",
                        "contract_ref": "oracle:semantic_confirm",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_confirm.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:semantic_confirm",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_semantic_confirm": {
                        "validation_ref": "stimulus_validation_ref_semantic_confirm",
                        "contract_ref": "stimulus:semantic_confirm",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_confirm.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "bounded_nondeterministic",
                        "semantic_validation_status": "conservative",
                        "semantic_basis_ref": "semantic_validation:stimulus:semantic_confirm",
                        "semantic_gap_codes": ["semantic_content_parse_shallow"],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_semantic_confirm": {
                        "policy_id": "policy_ref_semantic_confirm",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_semantic_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_semantic_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_semantic_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_semantic_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["semantic_validation_statuses"]["stimulus"], "conservative")
        self.assertEqual(provenance["oracle_observation_scope"], "functional_surface:control_plane")
        self.assertEqual(provenance["stimulus_determinism"], "bounded_nondeterministic")
        self.assertTrue(provenance["semantic_requires_confirmation"])
        self.assertIn("semantic_content_parse_shallow", transition["confirmation_semantic_gap_codes"])
        self.assertIn("stimulus_semantic:conservative", provenance["semantic_selection_trace"])

    def test_design_ip_to_simulation_revalidation_requires_input_when_semantic_interpretation_is_ambiguous(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_semantic_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_semantic_input",
                "coverage_inventory_ref": "coverage_inventory_ref_semantic_input",
                "coverage_proof_refs": ["coverage_proof_ref_semantic_input"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_semantic_input": {
                        "inventory_id": "sim_ctx_ref_semantic_input",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_semantic_input.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_semantic_input.sv"],
                        "expected_behavior_refs": ["oracle:semantic_input"],
                        "stimulus_mapping_refs": ["stimulus:semantic_input"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_semantic_input": {
                        "inventory_id": "coverage_inventory_ref_semantic_input",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_semantic_input.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_semantic_input.sv",
                        "expected_behavior_refs": ["oracle:semantic_input"],
                        "stimulus_mapping_refs": ["stimulus:semantic_input"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_semantic_input": {
                        "coverage_proof_id": "coverage_proof_ref_semantic_input",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_semantic_input.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:semantic_input",
                        "stimulus_mapping_ref": "stimulus:semantic_input",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_semantic_input",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_semantic_input",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_semantic_input": {
                        "validation_ref": "oracle_validation_ref_semantic_input",
                        "contract_ref": "oracle:semantic_input",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_input.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "ambiguous",
                        "semantic_basis_ref": "semantic_validation:oracle:semantic_input",
                        "semantic_gap_codes": ["semantic_multiple_class_candidates"],
                    },
                    "stimulus_validation_ref_semantic_input": {
                        "validation_ref": "stimulus_validation_ref_semantic_input",
                        "contract_ref": "stimulus:semantic_input",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_input.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:semantic_input",
                        "semantic_gap_codes": [],
                    },
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_semantic_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_semantic_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_semantic_input",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_semantic_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn("oracle_semantic_interpretation", decision.pending_user_input["missing_fields"])
        self.assertIn(
            "semantic_multiple_class_candidates",
            decision.result_data["domain_transition"]["requires_input_semantic_gap_codes"],
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["semantic_validation_statuses"]["oracle"],
            "ambiguous",
        )

    def test_design_ip_to_simulation_revalidation_prefers_semantically_stronger_proof_when_contracts_are_equivalent(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_multi_proof_semantic_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_multi_proof_semantic_rank",
                "coverage_proof_refs": [
                    "coverage_proof_ref_semantic_winner",
                    "coverage_proof_ref_semantic_loser",
                ],
                "post_design_functional_policy_ref": "policy_ref_multi_proof_semantic_rank",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_multi_proof_semantic_rank": {
                        "inventory_id": "sim_ctx_ref_multi_proof_semantic_rank",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "",
                        "testbench_refs": [],
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_semantic_winner": {
                        "coverage_proof_id": "coverage_proof_ref_semantic_winner",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_semantic_winner.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:semantic_winner",
                        "stimulus_mapping_ref": "stimulus:semantic_winner",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_semantic_winner",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_semantic_winner",
                        "validated_at": "2026-04-07T10:05:00Z",
                    },
                    "coverage_proof_ref_semantic_loser": {
                        "coverage_proof_id": "coverage_proof_ref_semantic_loser",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_semantic_loser.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:semantic_loser",
                        "stimulus_mapping_ref": "stimulus:semantic_loser",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_semantic_loser",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_semantic_loser",
                        "validated_at": "2026-04-07T10:06:00Z",
                    },
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_semantic_winner": {
                        "validation_ref": "oracle_validation_ref_semantic_winner",
                        "contract_ref": "oracle:semantic_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_winner.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "exact_match",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:semantic_winner",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_semantic_winner": {
                        "validation_ref": "stimulus_validation_ref_semantic_winner",
                        "contract_ref": "stimulus:semantic_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_winner.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "vector_replay",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:semantic_winner",
                        "semantic_gap_codes": [],
                    },
                    "oracle_validation_ref_semantic_loser": {
                        "validation_ref": "oracle_validation_ref_semantic_loser",
                        "contract_ref": "oracle:semantic_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_loser.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:semantic_loser",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_semantic_loser": {
                        "validation_ref": "stimulus_validation_ref_semantic_loser",
                        "contract_ref": "stimulus:semantic_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/semantic_loser.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "scenario_trigger",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:semantic_loser",
                        "semantic_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_multi_proof_semantic_rank": {
                        "policy_id": "policy_ref_multi_proof_semantic_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_multi_proof_semantic_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_multi_proof_semantic_rank",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_multi_proof_semantic_rank",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_multi_proof_semantic_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(
            provenance["selected_coverage_proof_ref"],
            "coverage_proof_ref_semantic_winner",
        )
        self.assertEqual(provenance["oracle_semantic_class"], "exact_match")
        self.assertEqual(provenance["stimulus_semantic_class"], "vector_replay")
        self.assertIn("preferred_semantic_validation", provenance["selection_trace"])

    def test_design_ip_to_simulation_revalidation_requires_confirmation_with_conservative_referent_freeze(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_referent_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_referent_confirm",
                "coverage_inventory_ref": "coverage_inventory_ref_referent_confirm",
                "coverage_proof_refs": ["coverage_proof_ref_referent_confirm"],
                "post_design_functional_policy_ref": "policy_ref_referent_confirm",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_referent_confirm": {
                        "inventory_id": "sim_ctx_ref_referent_confirm",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_referent_confirm.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_referent_confirm.sv"],
                        "expected_behavior_refs": ["oracle:referent_confirm"],
                        "stimulus_mapping_refs": ["stimulus:referent_confirm"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_referent_confirm": {
                        "inventory_id": "coverage_inventory_ref_referent_confirm",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_referent_confirm.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_referent_confirm.sv",
                        "expected_behavior_refs": ["oracle:referent_confirm"],
                        "stimulus_mapping_refs": ["stimulus:referent_confirm"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_referent_confirm": {
                        "coverage_proof_id": "coverage_proof_ref_referent_confirm",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_referent_confirm.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:referent_confirm",
                        "stimulus_mapping_ref": "stimulus:referent_confirm",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_referent_confirm",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_referent_confirm",
                        "oracle_referent_ref": "oracle_referent_ref_confirm",
                        "stimulus_referent_ref": "stimulus_referent_ref_confirm",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_referent_confirm": {
                        "validation_ref": "oracle_validation_ref_referent_confirm",
                        "contract_ref": "oracle:referent_confirm",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_confirm.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:referent_confirm",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_referent_confirm": {
                        "validation_ref": "stimulus_validation_ref_referent_confirm",
                        "contract_ref": "stimulus:referent_confirm",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_confirm.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:referent_confirm",
                        "semantic_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_confirm": {
                        "referent_ref": "oracle_referent_ref_confirm",
                        "contract_validation_ref": "oracle_validation_ref_referent_confirm",
                        "contract_ref": "oracle:referent_confirm",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:referent_confirm",
                        "referent_gap_codes": [],
                    },
                    "stimulus_referent_ref_confirm": {
                        "referent_ref": "stimulus_referent_ref_confirm",
                        "contract_validation_ref": "stimulus_validation_ref_referent_confirm",
                        "contract_ref": "stimulus:referent_confirm",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "inventory_registered",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "compatibility_reuse",
                        "referent_stability": "conservative",
                        "referent_basis_ref": "semantic_validation:stimulus:referent_confirm",
                        "referent_gap_codes": ["referent_compatibility_only"],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_referent_confirm": {
                        "policy_id": "policy_ref_referent_confirm",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_referent_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {"design_ip_to_run_simulation": {"enabled": True}},
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_referent_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_referent_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_referent_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["referent_stabilities"]["stimulus"], "conservative")
        self.assertIn("referent_compatibility_only", transition["confirmation_referent_gap_codes"])
        self.assertEqual(provenance["oracle_referent_ref"], "oracle_referent_ref_confirm")
        self.assertEqual(provenance["stimulus_referent_ref"], "stimulus_referent_ref_confirm")
        self.assertTrue(provenance["referent_requires_confirmation"])

    def test_design_ip_to_simulation_revalidation_requires_input_when_referent_freeze_is_ambiguous(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_referent_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_referent_input",
                "coverage_inventory_ref": "coverage_inventory_ref_referent_input",
                "coverage_proof_refs": ["coverage_proof_ref_referent_input"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_referent_input": {
                        "inventory_id": "sim_ctx_ref_referent_input",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_referent_input.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb_referent_input.sv"],
                        "expected_behavior_refs": ["oracle:referent_input"],
                        "stimulus_mapping_refs": ["stimulus:referent_input"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_referent_input": {
                        "inventory_id": "coverage_inventory_ref_referent_input",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb_referent_input.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb_referent_input.sv",
                        "expected_behavior_refs": ["oracle:referent_input"],
                        "stimulus_mapping_refs": ["stimulus:referent_input"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_referent_input": {
                        "coverage_proof_id": "coverage_proof_ref_referent_input",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_referent_input.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:referent_input",
                        "stimulus_mapping_ref": "stimulus:referent_input",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_referent_input",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_referent_input",
                        "oracle_referent_ref": "oracle_referent_ref_input",
                        "stimulus_referent_ref": "stimulus_referent_ref_input",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_referent_input": {
                        "validation_ref": "oracle_validation_ref_referent_input",
                        "contract_ref": "oracle:referent_input",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_input.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:referent_input",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_referent_input": {
                        "validation_ref": "stimulus_validation_ref_referent_input",
                        "contract_ref": "stimulus:referent_input",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_input.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:referent_input",
                        "semantic_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_input": {
                        "referent_ref": "oracle_referent_ref_input",
                        "contract_validation_ref": "oracle_validation_ref_referent_input",
                        "contract_ref": "oracle:referent_input",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "candidate_selected",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "candidate_reuse",
                        "referent_stability": "ambiguous",
                        "referent_basis_ref": "semantic_validation:oracle:referent_input",
                        "referent_gap_codes": [
                            "referent_candidate_not_unique",
                            "referent_semantic_ambiguous",
                        ],
                    },
                    "stimulus_referent_ref_input": {
                        "referent_ref": "stimulus_referent_ref_input",
                        "contract_validation_ref": "stimulus_validation_ref_referent_input",
                        "contract_ref": "stimulus:referent_input",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:referent_input",
                        "referent_gap_codes": [],
                    },
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_referent_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {"design_ip_to_run_simulation": {"enabled": True}},
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_referent_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_referent_input",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_referent_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertIn("oracle_referent_binding", decision.pending_user_input["missing_fields"])
        self.assertIn(
            "referent_candidate_not_unique",
            decision.result_data["domain_transition"]["requires_input_referent_gap_codes"],
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["referent_stabilities"]["oracle"],
            "ambiguous",
        )

    def test_design_ip_to_simulation_revalidation_selects_best_coverage_proof_under_confirmation(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_multi_proof_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_multi_proof",
                "coverage_proof_refs": ["coverage_proof_ref_best", "coverage_proof_ref_other"],
                "post_design_functional_policy_ref": "policy_ref_multi_proof",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_multi_proof": {
                        "inventory_id": "sim_ctx_ref_multi_proof",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb_best.sv",
                        "testbench_refs": [
                            "D:/repo/demo/ref_tb_best.sv",
                            "D:/repo/demo/ref_tb_other.sv",
                        ],
                        "expected_behavior_refs": ["oracle:ref_behavior_best"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior_best"],
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_best": {
                        "coverage_proof_id": "coverage_proof_ref_best",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_best.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior_best",
                        "stimulus_mapping_ref": "stimulus:ref_behavior_best",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-07T10:05:00Z",
                    },
                    "coverage_proof_ref_other": {
                        "coverage_proof_id": "coverage_proof_ref_other",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:other_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_other.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior_other",
                        "stimulus_mapping_ref": "stimulus:ref_behavior_other",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-07T10:06:00Z",
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_multi_proof": {
                        "policy_id": "policy_ref_multi_proof",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_multi_proof_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_multi_proof_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_multi_proof_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_multi_proof_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["selected_coverage_proof_ref"], "coverage_proof_ref_best")
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/ref_tb_best.sv")
        self.assertTrue(provenance["selection_requires_confirmation"])
        self.assertIn("ranked_multiple_coverage_proofs", provenance["selection_trace"])
        self.assertEqual(decision.result_data["domain_transition"]["proof_candidate_count"], 2)

    def test_design_ip_to_simulation_revalidation_prefers_contract_validated_proof_when_contexts_diverge(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_multi_proof_contract_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_multi_proof_contract_rank",
                "coverage_proof_refs": [
                    "coverage_proof_ref_contract_winner",
                    "coverage_proof_ref_contract_loser",
                ],
                "post_design_functional_policy_ref": "policy_ref_multi_proof_contract_rank",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_multi_proof_contract_rank": {
                        "inventory_id": "sim_ctx_ref_multi_proof_contract_rank",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "",
                        "testbench_refs": [],
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_contract_winner": {
                        "coverage_proof_id": "coverage_proof_ref_contract_winner",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_contract_winner.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:contract_winner",
                        "stimulus_mapping_ref": "stimulus:contract_winner",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "oracle_contract_validation_ref": "oracle_validation_ref_contract_winner",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_contract_winner",
                        "validated_at": "2026-04-07T10:05:00Z",
                    },
                    "coverage_proof_ref_contract_loser": {
                        "coverage_proof_id": "coverage_proof_ref_contract_loser",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_contract_loser.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:contract_loser",
                        "stimulus_mapping_ref": "stimulus:contract_loser",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "oracle_contract_validation_ref": "oracle_validation_ref_contract_loser",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_contract_loser",
                        "validated_at": "2026-04-07T10:06:00Z",
                    },
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_contract_winner": {
                        "validation_ref": "oracle_validation_ref_contract_winner",
                        "contract_ref": "oracle:contract_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/contract_winner.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_contract_winner": {
                        "validation_ref": "stimulus_validation_ref_contract_winner",
                        "contract_ref": "stimulus:contract_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/contract_winner.stimulus.json",
                        "validation_gap_codes": [],
                    },
                    "oracle_validation_ref_contract_loser": {
                        "validation_ref": "oracle_validation_ref_contract_loser",
                        "contract_ref": "oracle:contract_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "candidate_selected",
                        "validation_status": "ambiguous",
                        "validation_basis_ref": "contract_search:oracle:tb_ref_top",
                        "validation_gap_codes": [
                            "multiple_contract_candidates",
                            "binding_not_unique",
                        ],
                    },
                    "stimulus_validation_ref_contract_loser": {
                        "validation_ref": "stimulus_validation_ref_contract_loser",
                        "contract_ref": "stimulus:contract_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "adapter_reported",
                        "contract_scope": "unit",
                        "binding_mode": "compatibility_fallback",
                        "validation_status": "conservative",
                        "validation_basis_ref": "contract_ref:stimulus:contract_loser",
                        "validation_gap_codes": [
                            "no_user_authored_contract_found",
                            "contract_ref_semantic_freeze",
                        ],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_multi_proof_contract_rank": {
                        "policy_id": "policy_ref_multi_proof_contract_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_multi_proof_contract_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_multi_proof_contract_rank",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_multi_proof_contract_rank",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_multi_proof_contract_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(
            provenance["selected_coverage_proof_ref"],
            "coverage_proof_ref_contract_winner",
        )
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/ref_tb_contract_winner.sv")
        self.assertIn("preferred_contract_validation", provenance["selection_trace"])
        self.assertEqual(provenance["contract_validation_statuses"]["oracle"], "validated")
        self.assertEqual(provenance["contract_validation_statuses"]["stimulus"], "validated")

    def test_design_ip_to_simulation_revalidation_prefers_stable_referent_proof_without_contract_validations(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_multi_proof_referent_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_multi_proof_referent_rank",
                "coverage_proof_refs": [
                    "coverage_proof_ref_referent_winner",
                    "coverage_proof_ref_referent_loser",
                ],
                "post_design_functional_policy_ref": "policy_ref_multi_proof_referent_rank",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_multi_proof_referent_rank": {
                        "inventory_id": "sim_ctx_ref_multi_proof_referent_rank",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "",
                        "testbench_refs": [],
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_referent_winner": {
                        "coverage_proof_id": "coverage_proof_ref_referent_winner",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_referent_winner.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:referent_winner",
                        "stimulus_mapping_ref": "stimulus:referent_winner",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_referent_winner",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_referent_winner",
                        "oracle_referent_ref": "oracle_referent_ref_winner",
                        "stimulus_referent_ref": "stimulus_referent_ref_winner",
                        "validated_at": "2026-04-07T10:05:00Z",
                    },
                    "coverage_proof_ref_referent_loser": {
                        "coverage_proof_id": "coverage_proof_ref_referent_loser",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_referent_loser.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:referent_loser",
                        "stimulus_mapping_ref": "stimulus:referent_loser",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "oracle_contract_validation_ref": "oracle_validation_ref_referent_loser",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_referent_loser",
                        "oracle_referent_ref": "oracle_referent_ref_loser",
                        "stimulus_referent_ref": "stimulus_referent_ref_loser",
                        "validated_at": "2026-04-07T10:06:00Z",
                    },
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_referent_winner": {
                        "validation_ref": "oracle_validation_ref_referent_winner",
                        "contract_ref": "oracle:referent_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_winner.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_referent_winner": {
                        "validation_ref": "stimulus_validation_ref_referent_winner",
                        "contract_ref": "stimulus:referent_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_winner.stimulus.json",
                        "validation_gap_codes": [],
                    },
                    "oracle_validation_ref_referent_loser": {
                        "validation_ref": "oracle_validation_ref_referent_loser",
                        "contract_ref": "oracle:referent_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_loser.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_referent_loser": {
                        "validation_ref": "stimulus_validation_ref_referent_loser",
                        "contract_ref": "stimulus:referent_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/referent_loser.stimulus.json",
                        "validation_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_winner": {
                        "referent_ref": "oracle_referent_ref_winner",
                        "contract_ref": "oracle:referent_winner",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:referent_winner",
                        "referent_gap_codes": [],
                    },
                    "stimulus_referent_ref_winner": {
                        "referent_ref": "stimulus_referent_ref_winner",
                        "contract_ref": "stimulus:referent_winner",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:referent_winner",
                        "referent_gap_codes": [],
                    },
                    "oracle_referent_ref_loser": {
                        "referent_ref": "oracle_referent_ref_loser",
                        "contract_ref": "oracle:referent_loser",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "inventory_registered",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "candidate_reuse",
                        "referent_stability": "conservative",
                        "referent_basis_ref": "",
                        "referent_gap_codes": ["referent_compatibility_only"],
                    },
                    "stimulus_referent_ref_loser": {
                        "referent_ref": "stimulus_referent_ref_loser",
                        "contract_ref": "stimulus:referent_loser",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "candidate_selected",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "candidate_reuse",
                        "referent_stability": "conservative",
                        "referent_basis_ref": "",
                        "referent_gap_codes": ["referent_binding_inferred"],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_multi_proof_referent_rank": {
                        "policy_id": "policy_ref_multi_proof_referent_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_multi_proof_referent_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {"design_ip_to_run_simulation": {"enabled": True}},
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_multi_proof_referent_rank",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_multi_proof_referent_rank",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_multi_proof_referent_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(
            provenance["selected_coverage_proof_ref"],
            "coverage_proof_ref_referent_winner",
        )
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/ref_tb_referent_winner.sv")
        self.assertEqual(provenance["oracle_referent_ref"], "oracle_referent_ref_winner")
        self.assertEqual(provenance["stimulus_referent_ref"], "stimulus_referent_ref_winner")
        self.assertIn("preferred_referent_freeze", provenance["selection_trace"])

    def test_contract_validation_arbitration_score_prefers_referent_only_metadata_over_neutral(self) -> None:
        manager = WorkflowManager()

        referent_only_score = manager._contract_validation_arbitration_score(
            {
                "status": "neutral",
                "authored_content_referent_summary": {
                    "oracle": {
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:standalone",
                        "referent_gap_codes": [],
                    },
                    "stimulus": {
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "unit",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:standalone",
                        "referent_gap_codes": [],
                    },
                },
            },
            target_domain="design_ip",
        )
        neutral_score = manager._contract_validation_arbitration_score(
            {"status": "neutral"},
            target_domain="design_ip",
        )

        self.assertGreater(referent_only_score, neutral_score)

    def test_design_ip_to_simulation_revalidation_requires_input_when_multiple_coverage_proofs_stay_tied(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_multi_proof_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_multi_proof_input",
                "coverage_proof_refs": ["coverage_proof_ref_a", "coverage_proof_ref_b"],
                "post_design_functional_policy_ref": "policy_ref_multi_proof_input",
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_multi_proof_input": {
                        "inventory_id": "sim_ctx_ref_multi_proof_input",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "",
                        "testbench_refs": [],
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_a": {
                        "coverage_proof_id": "coverage_proof_ref_a",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_a.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior_a",
                        "stimulus_mapping_ref": "stimulus:ref_behavior_a",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-07T10:05:00Z",
                    },
                    "coverage_proof_ref_b": {
                        "coverage_proof_id": "coverage_proof_ref_b",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb_b.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior_b",
                        "stimulus_mapping_ref": "stimulus:ref_behavior_b",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-07T10:06:00Z",
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_multi_proof_input": {
                        "policy_id": "policy_ref_multi_proof_input",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_multi_proof_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_multi_proof_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_multi_proof_input",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_multi_proof_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(decision.pending_user_input["missing_fields"], ["coverage_proof_selection"])
        self.assertEqual(decision.result_data["domain_transition"]["proof_candidate_count"], 2)

    def test_design_ip_to_simulation_revalidation_requires_confirmation_when_assets_or_coverage_exceed_low_risk_boundary(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "sim_top_ref": "tb_pulse_counter",
                "testbench_ref": "D:/repo/demo/tb_pulse_counter.sv",
                "expected_behavior_ref": "oracle:pulse_counter_basic",
                "stimulus_mapping_ref": "stimulus:pulse_counter_basic",
                "coverage_scope": "integration_testbench",
                "coverage_assessment_ref": "coverage:pulse_counter_integration",
                "ai_managed_ips": ["pulse_counter_ip"],
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                        "writes_user_assets": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertEqual(
            decision.result_data["domain_transition"]["disposition"],
            "requires_confirmation",
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["coverage_scope"],
            "integration_testbench",
        )

    def test_design_ip_to_simulation_revalidation_requires_confirmation_with_topology_aware_system_contract_gap(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_topology_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_ip_topology",
                "coverage_inventory_ref": "coverage_inventory_ref_ip_topology",
                "coverage_proof_refs": ["coverage_proof_ref_ip_topology"],
                "post_design_functional_policy_ref": "policy_ref_ip_topology",
                "ai_managed_ips": ["pulse_counter_ip"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_ip_topology": {
                        "inventory_id": "sim_ctx_ref_ip_topology",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_ip_topology": {
                        "inventory_id": "coverage_inventory_ref_ip_topology",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_ip_topology": {
                        "coverage_proof_id": "coverage_proof_ref_ip_topology",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior",
                        "stimulus_mapping_ref": "stimulus:ref_behavior",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": ["system_contract_conservative"],
                        "gap_families": ["system_contract"],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:control_plane"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "moderate",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_ref_ip_topology": {
                        "policy_id": "policy_ref_ip_topology",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_topology_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_topology_confirm",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_topology_confirm",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_topology_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(
            decision.result_data["domain_transition"]["alignment_confidence"],
            "moderate",
        )
        self.assertEqual(
            decision.result_data["domain_transition"]["alignment_strategy"],
            "topology_aware_interface_mapping",
        )
        self.assertIn(
            "system_contract",
            decision.result_data["domain_transition"]["confirmation_gap_families"],
        )
        self.assertIn(
            "interface_path:soc_bd/axi_gpio_0/S_AXI",
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["interface_path_refs"],
        )

    def test_design_ip_to_simulation_revalidation_blocks_on_topology_policy_boundary_gap(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_topology_blocked",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_ref_ip_blocked",
                "coverage_inventory_ref": "coverage_inventory_ref_ip_blocked",
                "coverage_proof_refs": ["coverage_proof_ref_ip_blocked"],
                "ai_managed_ips": ["pulse_counter_ip"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_ref_ip_blocked": {
                        "inventory_id": "sim_ctx_ref_ip_blocked",
                        "sim_top_ref": "tb_ref_top",
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_ref_ip_blocked": {
                        "inventory_id": "coverage_inventory_ref_ip_blocked",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_ref_top",
                        "testbench_refs": ["D:/repo/demo/ref_tb.sv"],
                        "default_testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "expected_behavior_refs": ["oracle:ref_behavior"],
                        "stimulus_mapping_refs": ["stimulus:ref_behavior"],
                        "supported_scopes": ["interface_surface"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_ref_ip_blocked": {
                        "coverage_proof_id": "coverage_proof_ref_ip_blocked",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["ip:pulse_counter_ip"],
                        "coverage_scope": "interface_surface",
                        "testbench_ref": "D:/repo/demo/ref_tb.sv",
                        "sim_top_ref": "tb_ref_top",
                        "expected_behavior_ref": "oracle:ref_behavior",
                        "stimulus_mapping_ref": "stimulus:ref_behavior",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": ["policy_boundary"],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:control_plane"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_topology_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_topology_blocked",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_topology_blocked",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_topology_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "coverage_proof_blocked_gap")

    def test_design_ip_to_simulation_revalidation_requires_input_when_simulation_context_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"ai_managed_ips": ["pulse_counter_ip"]},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_input",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_input",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.pending_user_input["missing_fields"],
            [
                "context.simulation_context_inventory_ref",
                "context.coverage_proof_refs",
            ],
        )

    def test_design_ip_to_simulation_revalidation_blocks_when_no_functional_delta_is_available(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "sim_top_ref": "tb_pulse_counter",
                "testbench_ref": "D:/repo/demo/tb_pulse_counter.sv",
                "expected_behavior_ref": "oracle:pulse_counter_basic",
                "stimulus_mapping_ref": "stimulus:pulse_counter_basic",
                "coverage_scope": "interface_surface",
                "coverage_assessment_ref": "coverage:pulse_counter_basic",
                "ai_managed_ips": ["pulse_counter_ip"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update without functional evidence.",
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_blocked",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_package_only",
                            "target_domain": "ip",
                            "change_type": "package",
                            "affected_objects": [
                                {"object_type": "component_xml", "object_ref": "D:/repo/demo/component.xml"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "design_ip_delta_lacks_functional_relevance")

    def test_design_ip_to_simulation_revalidation_does_not_fallback_when_declared_refs_are_unresolved(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_sim_ref_missing",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "sim_top_ref": "legacy_tb_top",
                "testbench_ref": "D:/repo/demo/legacy_tb.sv",
                "expected_behavior_ref": "oracle:legacy_behavior",
                "stimulus_mapping_ref": "stimulus:legacy_behavior",
                "coverage_scope": "interface_surface",
                "coverage_assessment_ref": "coverage:legacy_behavior",
                "simulation_context_inventory_ref": "sim_ctx_missing",
                "coverage_inventory_ref": "coverage_inventory_missing",
                "coverage_proof_refs": ["coverage_proof_missing"],
                "ai_managed_ips": ["pulse_counter_ip"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_ip_sim_reentry_ref_missing",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_ip",
            "target_domain": "ip",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_ip",
                "stability": "draft_internal",
                "spec": {
                    "ip_name": "pulse_counter_ip",
                    "module_name": "pulse_counter",
                    "description": "Managed pulse counter update.",
                    "ports": [{"name": "event_pulse", "direction": "input"}],
                    "body_lines": ["assign count_value = event_pulse;"],
                },
                "cross_domain": {
                    "design_ip_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_ip_sim_reentry_ref_missing",
            "task_type": "draft_intent_design_ip",
            "state": "succeeded",
            "summary": "Design IP execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_ip_update_ref_missing",
                            "target_domain": "ip",
                            "change_type": "update",
                            "affected_objects": [
                                {"object_type": "rtl_module", "object_ref": "D:/repo/demo/custom_ip/pulse_counter.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_ip_sim_reentry_ref_missing",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.pending_user_input["missing_fields"],
            ["context.simulation_context_inventory_ref", "context.coverage_proof_refs"],
        )

    def test_design_block_design_to_timing_revalidation_generates_revalidate_only_follow_up_proposal(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
                "ai_managed_block_design_regions": ["soc_bd"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_reentry",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [
                        {"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"},
                    ],
                },
                "cross_domain": {
                    "design_block_design_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_reentry",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_create",
                            "target_domain": "block_design",
                            "change_type": "create",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        },
                        {
                            "delta_id": "delta_bd_connect",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        },
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_reentry",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertEqual(
            decision.next_action_proposal["payload"]["spec"]["constraint_strategy"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(decision.next_action_proposal["payload"]["spec"]["revalidate_only"])
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["follow_up_class"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(decision.next_action_proposal["payload"]["cross_domain_provenance"]["revalidate_only"])
        self.assertEqual(decision.result_data["domain_transition"]["trigger_delta_id"], "delta_bd_connect")
        self.assertEqual(
            decision.result_data["domain_transition"]["delta_change_types"],
            ["create", "connect"],
        )
        self.assertTrue(decision.result_data["domain_transition"]["managed_scope_proof"])
        self.assertEqual(decision.result_data["domain_transition"]["target_bd_name"], "soc_bd")
        self.assertTrue(
            all(
                item.lstrip().startswith("#")
                for item in decision.next_action_proposal["payload"]["spec"]["candidate_constraints"]
            )
        )

    def test_design_block_design_to_timing_revalidation_requires_confirmation_when_scope_touches_clock_tree(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
                "ai_managed_block_design_regions": ["clocking_region"],
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_reentry_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "clocking_bd",
                    "ip_instances": [
                        {"instance_name": "clk_wiz_0", "vlnv": "xilinx.com:ip:clk_wiz:6.0"},
                    ],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "clocking_region",
                    "touches_clock_tree": True,
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_reentry_confirm",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "clocking_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_clock",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "clocking_bd/clk_wiz_0"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_reentry_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "timing_closure")
        self.assertTrue(decision.next_action_proposal["payload"]["spec"]["revalidate_only"])
        self.assertEqual(decision.result_data["domain_transition"]["disposition"], "requires_confirmation")
        self.assertEqual(decision.result_data["domain_transition"]["target_bd_region"], "clocking_region")

    def test_design_block_design_to_timing_revalidation_requires_input_when_timing_context_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={"ai_managed_block_design_regions": ["soc_bd"]},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_reentry_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [
                        {"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"},
                    ],
                },
                "cross_domain": {
                    "design_block_design_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_reentry_input",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_connect_input",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_reentry_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.pending_user_input["missing_fields"],
            [
                "design_intent.timing_goal",
                "design_intent.primary_clock",
                "design_intent.constraint_baseline",
            ],
        )

    def test_design_block_design_to_timing_revalidation_blocks_when_no_block_design_delta_is_available(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "timing_goal": "Reach non-negative WNS on the primary clock.",
                "primary_clock": "sys_clk",
                "constraint_baseline": "D:/repo/demo/base_constraints.xdc",
                "ai_managed_block_design_regions": ["soc_bd"],
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_reentry_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [
                        {"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"},
                    ],
                },
                "cross_domain": {
                    "design_block_design_to_timing_closure": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_reentry_blocked",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "design_deltas": [
                        {
                            "delta_id": "delta_project_only",
                            "target_domain": "project",
                            "change_type": "generate",
                            "affected_objects": [
                                {"object_type": "wrapper", "object_ref": "D:/repo/demo/soc_bd_wrapper.v"}
                            ],
                            "audit": {"source_type": "ai_applied"},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_reentry_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "design_block_design_delta_not_revalidation_candidate")

    def test_design_block_design_to_simulation_revalidation_requires_confirmation_by_default(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd",
                "coverage_inventory_ref": "coverage_inventory_bd",
                "coverage_proof_refs": ["coverage_proof_bd"],
                "post_design_functional_policy_ref": "policy_bd",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd": {
                        "inventory_id": "sim_ctx_bd",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd": {
                        "inventory_id": "coverage_inventory_bd",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-02T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd": {
                        "coverage_proof_id": "coverage_proof_bd",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": [
                            "block_design:soc_bd",
                            "functional_surface:integration_region",
                        ],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_smoke",
                        "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                        "proof_source": "workflow_derived",
                        "proof_strength": "moderate",
                        "gaps": [
                            "system-level coverage proof remains conservative until downstream contract scoping is provided"
                        ],
                        "validated_at": "2026-04-02T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd": {
                        "policy_id": "policy_bd",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                        "summary": "Confirmation-first BD post-design revalidation.",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_reentry_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "legacy_tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/legacy_tb_counter.sv",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_reentry_confirm",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "moderate",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "auto_bd_sim_candidate",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_integration.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:integration:control_plane",
                                "stimulus_mapping_ref": "stimulus:integration:control_plane",
                                "simulation_context_inventory_ref": "sim_ctx_bd",
                                "coverage_inventory_ref": "coverage_inventory_bd",
                                "coverage_proof_refs": ["coverage_proof_bd"],
                                "post_design_functional_policy_ref": "policy_bd",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "gap_codes": ["system_contract_conservative", "adapter_derived_expectation_assets"],
                                "recommended_confirmation_gap_codes": [
                                    "system_contract_conservative",
                                    "adapter_derived_expectation_assets",
                                ],
                                "recommended_blocked_gap_codes": [],
                                "proof_strength": "moderate",
                                "proof_source": "adapter_reported",
                                "risk_level": "L2",
                                "summary": "Adapter-generated BD simulation revalidation candidate.",
                            }
                        ],
                        "oracle_hints": [
                            {
                                "hint_id": "oracle_hint_1",
                                "ref": "oracle:integration:control_plane",
                                "confidence": "strong",
                                "summary": "Reuse integration oracle.",
                            }
                        ],
                        "stimulus_hints": [
                            {
                                "hint_id": "stimulus_hint_1",
                                "ref": "stimulus:integration:control_plane",
                                "confidence": "strong",
                                "summary": "Reuse integration stimulus.",
                            }
                        ],
                        "gap_analysis": {
                            "coverage_scope": "integration_testbench",
                            "proof_strength": "moderate",
                            "gap_codes": ["system_contract_conservative", "adapter_derived_expectation_assets"],
                            "gap_families": ["system_contract", "oracle_stimulus_derivation"],
                            "recommended_confirmation_gap_codes": [
                                "system_contract_conservative",
                                "adapter_derived_expectation_assets",
                            ],
                            "recommended_blocked_gap_codes": [],
                        },
                        "target_alignment_hints": {
                            "mapping_quality": "strong",
                            "candidate_target_refs": ["system:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:integration_region"],
                            "interface_surface_refs": ["interface_surface:control_plane"],
                        },
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_connect",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_reentry_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["follow_up_class"],
            "post_design_functional_revalidation",
        )
        self.assertEqual(decision.result_data["domain_transition"]["coverage_scope"], "integration_testbench")
        self.assertEqual(decision.result_data["domain_transition"]["proof_strength"], "moderate")
        self.assertIn("system_contract_conservative", decision.result_data["domain_transition"]["gap_codes"])
        self.assertTrue(decision.result_data["domain_transition"]["target_alignment"])
        self.assertEqual(decision.result_data["domain_transition"]["coverage_assessment_ref"], "coverage_proof_bd")
        self.assertEqual(decision.result_data["domain_transition"]["candidate_source"], "adapter_generated")
        self.assertEqual(
            decision.next_action_proposal["payload"]["spec"]["testbench_path_or_name"],
            "D:/repo/demo/tb_bd_integration.sv",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["candidate_generation"]["status"],
            "generated",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["coverage_gap_analysis"]["proof_strength"],
            "moderate",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["oracle_hints"][0]["ref"],
            "oracle:integration:control_plane",
        )
        self.assertEqual(
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["stimulus_hints"][0]["ref"],
            "stimulus:integration:control_plane",
        )

    def test_design_block_design_to_simulation_revalidation_selects_best_candidate_under_confirmation(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_multi_candidate_confirm",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_multi_candidate_confirm",
                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_confirm",
                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_confirm"],
                "post_design_functional_policy_ref": "policy_bd_multi_candidate_confirm",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_multi_candidate_confirm": {
                        "inventory_id": "coverage_inventory_bd_multi_candidate_confirm",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_bd_integration",
                        "testbench_refs": [
                            "D:/repo/demo/tb_bd_preferred.sv",
                            "D:/repo/demo/tb_bd_secondary.sv",
                        ],
                        "default_testbench_ref": "D:/repo/demo/tb_bd_preferred.sv",
                        "expected_behavior_refs": ["oracle:integration:control_plane"],
                        "stimulus_mapping_refs": ["stimulus:integration:control_plane"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_multi_candidate_confirm": {
                        "coverage_proof_id": "coverage_proof_bd_multi_candidate_confirm",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["system:soc_bd"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_bd_preferred.sv",
                        "sim_top_ref": "tb_bd_integration",
                        "expected_behavior_ref": "oracle:integration:control_plane",
                        "stimulus_mapping_ref": "stimulus:integration:control_plane",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:control_plane"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_multi_candidate_confirm": {
                        "policy_id": "policy_bd_multi_candidate_confirm",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_multi_candidate_confirm",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_multi_candidate_confirm",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "preferred_candidate",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_preferred.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:integration:control_plane",
                                "stimulus_mapping_ref": "stimulus:integration:control_plane",
                                "simulation_context_inventory_ref": "sim_ctx_bd_multi_candidate_confirm",
                                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_confirm",
                                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_confirm"],
                                "post_design_functional_policy_ref": "policy_bd_multi_candidate_confirm",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                            {
                                "candidate_id": "secondary_candidate",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_secondary.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:integration:secondary_plane",
                                "stimulus_mapping_ref": "stimulus:integration:secondary_plane",
                                "simulation_context_inventory_ref": "sim_ctx_bd_multi_candidate_confirm",
                                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_confirm",
                                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_confirm"],
                                "post_design_functional_policy_ref": "policy_bd_multi_candidate_confirm",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                        ],
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_multi_candidate_confirm",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_multi_candidate_confirm",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/tb_bd_preferred.sv")
        self.assertTrue(provenance["selection_requires_confirmation"])
        self.assertIn("ranked_multiple_simulation_candidates", provenance["selection_trace"])
        self.assertEqual(decision.result_data["domain_transition"]["candidate_testbench_count"], 2)

    def test_design_block_design_to_simulation_revalidation_prefers_contract_validated_candidate_when_candidates_diverge(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_multi_candidate_contract_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_contract_rank",
                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_contract_rank"],
                "post_design_functional_policy_ref": "policy_bd_multi_candidate_contract_rank",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_multi_candidate_contract_rank": {
                        "inventory_id": "coverage_inventory_bd_multi_candidate_contract_rank",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_bd_integration",
                        "testbench_refs": [
                            "D:/repo/demo/tb_bd_contract_winner.sv",
                            "D:/repo/demo/tb_bd_contract_loser.sv",
                        ],
                        "default_testbench_ref": "",
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_multi_candidate_contract_rank": {
                        "coverage_proof_id": "coverage_proof_bd_multi_candidate_contract_rank",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["system:soc_bd"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "",
                        "sim_top_ref": "tb_bd_integration",
                        "expected_behavior_ref": "",
                        "stimulus_mapping_ref": "",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:control_plane"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_contract_winner": {
                        "validation_ref": "oracle_validation_ref_bd_contract_winner",
                        "contract_ref": "oracle:bd_contract_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_contract_winner.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_contract_winner": {
                        "validation_ref": "stimulus_validation_ref_bd_contract_winner",
                        "contract_ref": "stimulus:bd_contract_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_contract_winner.stimulus.json",
                        "validation_gap_codes": [],
                    },
                    "oracle_validation_ref_bd_contract_loser": {
                        "validation_ref": "oracle_validation_ref_bd_contract_loser",
                        "contract_ref": "oracle:bd_contract_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "candidate_selected",
                        "validation_status": "ambiguous",
                        "validation_basis_ref": "contract_search:oracle:tb_bd_integration",
                        "validation_gap_codes": [
                            "multiple_contract_candidates",
                            "binding_not_unique",
                        ],
                    },
                    "stimulus_validation_ref_bd_contract_loser": {
                        "validation_ref": "stimulus_validation_ref_bd_contract_loser",
                        "contract_ref": "stimulus:bd_contract_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "adapter_reported",
                        "contract_scope": "integration",
                        "binding_mode": "compatibility_fallback",
                        "validation_status": "conservative",
                        "validation_basis_ref": "contract_ref:stimulus:bd_contract_loser",
                        "validation_gap_codes": [
                            "no_user_authored_contract_found",
                            "contract_ref_semantic_freeze",
                        ],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_multi_candidate_contract_rank": {
                        "policy_id": "policy_bd_multi_candidate_contract_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_multi_candidate_contract_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_multi_candidate_contract_rank",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "contract_rank_winner",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_contract_winner.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_contract_winner",
                                "stimulus_mapping_ref": "stimulus:bd_contract_winner",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_contract_winner",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_contract_winner",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                            {
                                "candidate_id": "contract_rank_loser",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_contract_loser.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_contract_loser",
                                "stimulus_mapping_ref": "stimulus:bd_contract_loser",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_contract_loser",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_contract_loser",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                        ],
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_multi_candidate_contract_rank",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_multi_candidate_contract_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/tb_bd_contract_winner.sv")
        self.assertTrue(provenance["selection_requires_confirmation"])
        self.assertIn("preferred_contract_validation", provenance["selection_trace"])
        self.assertEqual(provenance["contract_validation_statuses"]["oracle"], "validated")
        self.assertEqual(provenance["contract_validation_statuses"]["stimulus"], "validated")

    def test_design_block_design_to_simulation_revalidation_prefers_semantically_stronger_candidate_when_contracts_are_equivalent(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_multi_candidate_semantic_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_semantic_rank",
                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_semantic_rank"],
                "post_design_functional_policy_ref": "policy_bd_multi_candidate_semantic_rank",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_multi_candidate_semantic_rank": {
                        "inventory_id": "coverage_inventory_bd_multi_candidate_semantic_rank",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_bd_integration",
                        "testbench_refs": [
                            "D:/repo/demo/tb_bd_semantic_winner.sv",
                            "D:/repo/demo/tb_bd_semantic_loser.sv",
                        ],
                        "default_testbench_ref": "",
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_multi_candidate_semantic_rank": {
                        "coverage_proof_id": "coverage_proof_bd_multi_candidate_semantic_rank",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "",
                        "sim_top_ref": "tb_bd_integration",
                        "expected_behavior_ref": "",
                        "stimulus_mapping_ref": "",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_semantic_winner": {
                        "validation_ref": "oracle_validation_ref_bd_semantic_winner",
                        "contract_ref": "oracle:bd_semantic_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_semantic_winner.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "exact_match",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:bd_semantic_winner",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_semantic_winner": {
                        "validation_ref": "stimulus_validation_ref_bd_semantic_winner",
                        "contract_ref": "stimulus:bd_semantic_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_semantic_winner.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "vector_replay",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:bd_semantic_winner",
                        "semantic_gap_codes": [],
                    },
                    "oracle_validation_ref_bd_semantic_loser": {
                        "validation_ref": "oracle_validation_ref_bd_semantic_loser",
                        "contract_ref": "oracle:bd_semantic_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_semantic_loser.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:bd_semantic_loser",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_semantic_loser": {
                        "validation_ref": "stimulus_validation_ref_bd_semantic_loser",
                        "contract_ref": "stimulus:bd_semantic_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_semantic_loser.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "scenario_trigger",
                        "stimulus_drive_scope": "",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:bd_semantic_loser",
                        "semantic_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_multi_candidate_semantic_rank": {
                        "policy_id": "policy_bd_multi_candidate_semantic_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_multi_candidate_semantic_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_multi_candidate_semantic_rank",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "semantic_rank_winner",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_semantic_winner.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_semantic_winner",
                                "stimulus_mapping_ref": "stimulus:bd_semantic_winner",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_semantic_winner",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_semantic_winner",
                                "target_object_refs": ["block_design:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:control_plane"],
                                "interface_surface_refs": ["interface_surface:axi_mm"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                            {
                                "candidate_id": "semantic_rank_loser",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_semantic_loser.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_semantic_loser",
                                "stimulus_mapping_ref": "stimulus:bd_semantic_loser",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_semantic_loser",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_semantic_loser",
                                "target_object_refs": ["block_design:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:control_plane"],
                                "interface_surface_refs": ["interface_surface:axi_mm"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                        ],
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_multi_candidate_semantic_rank",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_multi_candidate_semantic_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/tb_bd_semantic_winner.sv")
        self.assertEqual(provenance["oracle_semantic_class"], "exact_match")
        self.assertEqual(provenance["stimulus_semantic_class"], "vector_replay")
        self.assertIn("preferred_semantic_validation", provenance["selection_trace"])

    def test_design_block_design_to_simulation_revalidation_prefers_stable_referent_candidate_without_contract_validations(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_multi_candidate_referent_rank",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_referent_rank",
                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_referent_rank"],
                "post_design_functional_policy_ref": "policy_bd_multi_candidate_referent_rank",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_multi_candidate_referent_rank": {
                        "inventory_id": "coverage_inventory_bd_multi_candidate_referent_rank",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_bd_integration",
                        "testbench_refs": [
                            "D:/repo/demo/tb_bd_referent_winner.sv",
                            "D:/repo/demo/tb_bd_referent_loser.sv",
                        ],
                        "default_testbench_ref": "",
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_multi_candidate_referent_rank": {
                        "coverage_proof_id": "coverage_proof_bd_multi_candidate_referent_rank",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "",
                        "sim_top_ref": "tb_bd_integration",
                        "expected_behavior_ref": "",
                        "stimulus_mapping_ref": "",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_referent_winner": {
                        "validation_ref": "oracle_validation_ref_bd_referent_winner",
                        "contract_ref": "oracle:bd_referent_winner",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_referent_winner.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_referent_winner": {
                        "validation_ref": "stimulus_validation_ref_bd_referent_winner",
                        "contract_ref": "stimulus:bd_referent_winner",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_referent_winner.stimulus.json",
                        "validation_gap_codes": [],
                    },
                    "oracle_validation_ref_bd_referent_loser": {
                        "validation_ref": "oracle_validation_ref_bd_referent_loser",
                        "contract_ref": "oracle:bd_referent_loser",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_referent_loser.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_referent_loser": {
                        "validation_ref": "stimulus_validation_ref_bd_referent_loser",
                        "contract_ref": "stimulus:bd_referent_loser",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/bd_referent_loser.stimulus.json",
                        "validation_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_bd_rank_winner": {
                        "referent_ref": "oracle_referent_ref_bd_rank_winner",
                        "contract_ref": "oracle:bd_referent_winner",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:bd_referent_winner",
                        "referent_gap_codes": [],
                    },
                    "stimulus_referent_ref_bd_rank_winner": {
                        "referent_ref": "stimulus_referent_ref_bd_rank_winner",
                        "contract_ref": "stimulus:bd_referent_winner",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:bd_referent_winner",
                        "referent_gap_codes": [],
                    },
                    "oracle_referent_ref_bd_rank_loser": {
                        "referent_ref": "oracle_referent_ref_bd_rank_loser",
                        "contract_ref": "oracle:bd_referent_loser",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "inventory_registered",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "compatibility_reuse",
                        "referent_stability": "conservative",
                        "referent_basis_ref": "",
                        "referent_gap_codes": ["referent_compatibility_only"],
                    },
                    "stimulus_referent_ref_bd_rank_loser": {
                        "referent_ref": "stimulus_referent_ref_bd_rank_loser",
                        "contract_ref": "stimulus:bd_referent_loser",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "candidate_selected",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "candidate_reuse",
                        "referent_stability": "conservative",
                        "referent_basis_ref": "",
                        "referent_gap_codes": ["referent_binding_inferred"],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_multi_candidate_referent_rank": {
                        "policy_id": "policy_bd_multi_candidate_referent_rank",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_multi_candidate_referent_rank",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {"design_block_design_to_run_simulation": {"enabled": True}},
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_multi_candidate_referent_rank",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "referent_rank_winner",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_referent_winner.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_referent_winner",
                                "stimulus_mapping_ref": "stimulus:bd_referent_winner",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_referent_winner",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_referent_winner",
                                "oracle_referent_ref": "oracle_referent_ref_bd_rank_winner",
                                "stimulus_referent_ref": "stimulus_referent_ref_bd_rank_winner",
                                "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:control_plane"],
                                "interface_surface_refs": ["interface_surface:axi_mm"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                            {
                                "candidate_id": "referent_rank_loser",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_referent_loser.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:bd_referent_loser",
                                "stimulus_mapping_ref": "stimulus:bd_referent_loser",
                                "oracle_contract_validation_ref": "oracle_validation_ref_bd_referent_loser",
                                "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_referent_loser",
                                "oracle_referent_ref": "oracle_referent_ref_bd_rank_loser",
                                "stimulus_referent_ref": "stimulus_referent_ref_bd_rank_loser",
                                "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:control_plane"],
                                "interface_surface_refs": ["interface_surface:axi_mm"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                        ],
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_multi_candidate_referent_rank",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_multi_candidate_referent_rank",
        )

        self.assertEqual(decision.disposition, "waiting_for_confirmation")
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(provenance["used_testbench_ref"], "D:/repo/demo/tb_bd_referent_winner.sv")
        self.assertEqual(provenance["oracle_referent_ref"], "oracle_referent_ref_bd_rank_winner")
        self.assertEqual(provenance["stimulus_referent_ref"], "stimulus_referent_ref_bd_rank_winner")
        self.assertIn("preferred_referent_freeze", provenance["selection_trace"])
        self.assertTrue(provenance["selection_requires_confirmation"])

    def test_design_block_design_to_simulation_revalidation_requires_input_when_candidates_remain_tied(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_multi_candidate_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_input",
                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_input"],
                "post_design_functional_policy_ref": "policy_bd_multi_candidate_input",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_multi_candidate_input": {
                        "inventory_id": "coverage_inventory_bd_multi_candidate_input",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_bd_integration",
                        "testbench_refs": [
                            "D:/repo/demo/tb_bd_candidate_a.sv",
                            "D:/repo/demo/tb_bd_candidate_b.sv",
                        ],
                        "default_testbench_ref": "",
                        "expected_behavior_refs": [],
                        "stimulus_mapping_refs": [],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_multi_candidate_input": {
                        "coverage_proof_id": "coverage_proof_bd_multi_candidate_input",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["system:soc_bd"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "",
                        "sim_top_ref": "tb_bd_integration",
                        "expected_behavior_ref": "",
                        "stimulus_mapping_ref": "",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:control_plane"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_multi_candidate_input": {
                        "policy_id": "policy_bd_multi_candidate_input",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L1"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_multi_candidate_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_multi_candidate_input",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "strong",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "candidate_a",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_candidate_a.sv",
                                "coverage_scope": "integration_testbench",
                                "simulation_context_inventory_ref": "sim_ctx_bd_multi_candidate_input",
                                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_input",
                                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_input"],
                                "post_design_functional_policy_ref": "policy_bd_multi_candidate_input",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                            {
                                "candidate_id": "candidate_b",
                                "simulation_top": "tb_bd_integration",
                                "testbench_path_or_name": "D:/repo/demo/tb_bd_candidate_b.sv",
                                "coverage_scope": "integration_testbench",
                                "simulation_context_inventory_ref": "sim_ctx_bd_multi_candidate_input",
                                "coverage_inventory_ref": "coverage_inventory_bd_multi_candidate_input",
                                "coverage_proof_refs": ["coverage_proof_bd_multi_candidate_input"],
                                "post_design_functional_policy_ref": "policy_bd_multi_candidate_input",
                                "target_object_refs": ["system:soc_bd"],
                                "block_design_refs": ["block_design:soc_bd"],
                                "functional_surface_refs": ["functional_surface:integration_region"],
                                "interface_surface_refs": ["interface_surface:control_plane"],
                                "proof_strength": "strong",
                                "proof_source": "workflow_derived",
                                "risk_level": "L1",
                            },
                        ],
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_multi_candidate_input",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_multi_candidate_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.pending_user_input["missing_fields"],
            ["data.design_block_design_to_run_simulation.simulation_candidates"],
        )

    def test_design_block_design_to_simulation_revalidation_auto_executes_in_narrow_case(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_auto",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd",
                "coverage_inventory_ref": "coverage_inventory_bd",
                "coverage_proof_refs": ["coverage_proof_bd"],
                "post_design_functional_policy_ref": "policy_bd",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd": {
                        "inventory_id": "sim_ctx_bd",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd": {
                        "inventory_id": "coverage_inventory_bd",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-02T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd": {
                        "coverage_proof_id": "coverage_proof_bd",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": [
                            "block_design:soc_bd",
                            "functional_surface:integration_region",
                        ],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_smoke",
                        "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:integration_region"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "validated_at": "2026-04-02T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd": {
                        "policy_id": "policy_bd",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                        "summary": "Narrow low-risk BD post-design revalidation.",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_reentry_auto",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:integration_region"],
                            "interface_surface_refs": ["interface_surface:integration_region"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_reentry_auto",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_auto",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_reentry_auto",
        )

        self.assertEqual(decision.disposition, "continue")
        self.assertEqual(decision.next_action_proposal["target_domain"], "simulation")
        self.assertEqual(decision.result_data["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(decision.result_data["domain_transition"]["proof_strength"], "strong")
        self.assertFalse(decision.result_data["domain_transition"]["gap_codes"])
        self.assertEqual(decision.result_data["domain_transition"]["alignment_confidence"], "strong")
        self.assertIn(
            "interface_path:soc_bd/axi_gpio_0/S_AXI",
            decision.next_action_proposal["payload"]["cross_domain_provenance"]["interface_path_refs"],
        )

    def test_design_block_design_to_simulation_revalidation_auto_executes_with_validated_contract_bindings(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_contract_auto",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_contract_auto",
                "coverage_inventory_ref": "coverage_inventory_bd_contract_auto",
                "coverage_proof_refs": ["coverage_proof_bd_contract_auto"],
                "post_design_functional_policy_ref": "policy_bd_contract_auto",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_contract_auto": {
                        "inventory_id": "sim_ctx_bd_contract_auto",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_contract.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_contract.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_contract"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_contract"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_contract_auto": {
                        "inventory_id": "coverage_inventory_bd_contract_auto",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_contract.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_contract.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_contract"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_contract"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_contract_auto": {
                        "coverage_proof_id": "coverage_proof_bd_contract_auto",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:integration_region"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_contract.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_contract",
                        "stimulus_mapping_ref": "stimulus:tb_counter_contract",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:integration_region"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_auto",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_auto",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_auto": {
                        "validation_ref": "oracle_validation_ref_bd_auto",
                        "contract_ref": "oracle:tb_counter_contract",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_auto": {
                        "validation_ref": "stimulus_validation_ref_bd_auto",
                        "contract_ref": "stimulus:tb_counter_contract",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter.stimulus.json",
                        "validation_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_contract_auto": {
                        "policy_id": "policy_bd_contract_auto",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_contract_auto",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_contract.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:integration_region"],
                            "interface_surface_refs": ["interface_surface:integration_region"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_contract_auto",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_contract_auto",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_contract_auto",
        )

        self.assertEqual(decision.disposition, "continue")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["contract_validation_statuses"]["oracle"], "validated")
        self.assertEqual(transition["contract_validation_statuses"]["stimulus"], "validated")
        self.assertEqual(provenance["oracle_contract_validation_ref"], "oracle_validation_ref_bd_auto")
        self.assertEqual(provenance["stimulus_contract_validation_ref"], "stimulus_validation_ref_bd_auto")
        self.assertFalse(provenance["contract_requires_confirmation"])

    def test_design_block_design_to_simulation_revalidation_auto_executes_with_validated_semantic_alignment(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_semantic_auto",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_semantic_auto",
                "coverage_inventory_ref": "coverage_inventory_bd_semantic_auto",
                "coverage_proof_refs": ["coverage_proof_bd_semantic_auto"],
                "post_design_functional_policy_ref": "policy_bd_semantic_auto",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_semantic_auto": {
                        "inventory_id": "sim_ctx_bd_semantic_auto",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_semantic_auto.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_semantic_auto.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_semantic_auto"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_semantic_auto"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_semantic_auto": {
                        "inventory_id": "coverage_inventory_bd_semantic_auto",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_semantic_auto.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_semantic_auto.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_semantic_auto"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_semantic_auto"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_semantic_auto": {
                        "coverage_proof_id": "coverage_proof_bd_semantic_auto",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_semantic_auto.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_semantic_auto",
                        "stimulus_mapping_ref": "stimulus:tb_counter_semantic_auto",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_semantic_auto",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_semantic_auto",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_semantic_auto": {
                        "validation_ref": "oracle_validation_ref_bd_semantic_auto",
                        "contract_ref": "oracle:tb_counter_semantic_auto",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_semantic_auto.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:tb_counter_semantic_auto",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_semantic_auto": {
                        "validation_ref": "stimulus_validation_ref_bd_semantic_auto",
                        "contract_ref": "stimulus:tb_counter_semantic_auto",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_semantic_auto.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:tb_counter_semantic_auto",
                        "semantic_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_semantic_auto": {
                        "policy_id": "policy_bd_semantic_auto",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_semantic_auto",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_semantic_auto.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:control_plane"],
                            "interface_surface_refs": ["interface_surface:axi_mm"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_semantic_auto",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_semantic_auto",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_semantic_auto",
        )

        self.assertEqual(decision.disposition, "continue")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["semantic_validation_statuses"]["oracle"], "validated")
        self.assertEqual(transition["semantic_validation_statuses"]["stimulus"], "validated")
        self.assertEqual(provenance["oracle_observation_scope"], "functional_surface:control_plane")
        self.assertEqual(provenance["stimulus_drive_scope"], "interface_surface:axi_mm")
        self.assertFalse(provenance["semantic_requires_confirmation"])

    def test_design_block_design_to_simulation_revalidation_blocks_when_semantic_scope_is_not_suitable(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_semantic_blocked",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_semantic_blocked",
                "coverage_inventory_ref": "coverage_inventory_bd_semantic_blocked",
                "coverage_proof_refs": ["coverage_proof_bd_semantic_blocked"],
                "post_design_functional_policy_ref": "policy_bd_semantic_blocked",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_semantic_blocked": {
                        "inventory_id": "sim_ctx_bd_semantic_blocked",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_semantic_blocked.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_semantic_blocked.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_semantic_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_semantic_blocked"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_semantic_blocked": {
                        "inventory_id": "coverage_inventory_bd_semantic_blocked",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_semantic_blocked.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_semantic_blocked.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_semantic_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_semantic_blocked"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_semantic_blocked": {
                        "coverage_proof_id": "coverage_proof_bd_semantic_blocked",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_semantic_blocked.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_semantic_blocked",
                        "stimulus_mapping_ref": "stimulus:tb_counter_semantic_blocked",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_semantic_blocked",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_semantic_blocked",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_semantic_blocked": {
                        "validation_ref": "oracle_validation_ref_bd_semantic_blocked",
                        "contract_ref": "oracle:tb_counter_semantic_blocked",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_semantic_blocked.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "protocol_rule_check",
                        "oracle_observation_scope": "functional_surface:data_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:tb_counter_semantic_blocked",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_semantic_blocked": {
                        "validation_ref": "stimulus_validation_ref_bd_semantic_blocked",
                        "contract_ref": "stimulus:tb_counter_semantic_blocked",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_semantic_blocked.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_stream",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:tb_counter_semantic_blocked",
                        "semantic_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_semantic_blocked": {
                        "policy_id": "policy_bd_semantic_blocked",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_semantic_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_semantic_blocked.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:control_plane"],
                            "interface_surface_refs": ["interface_surface:axi_mm"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_semantic_blocked",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_semantic_blocked",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_semantic_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "semantic_scope_not_suitable")
        self.assertIn(
            "semantic_scope_mismatch",
            decision.result_data["domain_transition"]["blocked_semantic_gap_codes"],
        )

    def test_design_block_design_to_simulation_revalidation_auto_executes_with_stable_referent_freeze(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_referent_auto",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_referent_auto",
                "coverage_inventory_ref": "coverage_inventory_bd_referent_auto",
                "coverage_proof_refs": ["coverage_proof_bd_referent_auto"],
                "post_design_functional_policy_ref": "policy_bd_referent_auto",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_referent_auto": {
                        "inventory_id": "sim_ctx_bd_referent_auto",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_referent_auto.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_referent_auto.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_referent_auto"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_referent_auto"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_referent_auto": {
                        "inventory_id": "coverage_inventory_bd_referent_auto",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_referent_auto.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_referent_auto.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_referent_auto"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_referent_auto"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_referent_auto": {
                        "coverage_proof_id": "coverage_proof_bd_referent_auto",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_referent_auto.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_referent_auto",
                        "stimulus_mapping_ref": "stimulus:tb_counter_referent_auto",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_referent_auto",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_referent_auto",
                        "oracle_referent_ref": "oracle_referent_ref_bd_auto",
                        "stimulus_referent_ref": "stimulus_referent_ref_bd_auto",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_referent_auto": {
                        "validation_ref": "oracle_validation_ref_bd_referent_auto",
                        "contract_ref": "oracle:tb_counter_referent_auto",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_referent_auto.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "predicate_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:tb_counter_referent_auto",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_referent_auto": {
                        "validation_ref": "stimulus_validation_ref_bd_referent_auto",
                        "contract_ref": "stimulus:tb_counter_referent_auto",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_referent_auto.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:tb_counter_referent_auto",
                        "semantic_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_bd_auto": {
                        "referent_ref": "oracle_referent_ref_bd_auto",
                        "contract_validation_ref": "oracle_validation_ref_bd_referent_auto",
                        "contract_ref": "oracle:tb_counter_referent_auto",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["functional_surface:control_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:tb_counter_referent_auto",
                        "referent_gap_codes": [],
                    },
                    "stimulus_referent_ref_bd_auto": {
                        "referent_ref": "stimulus_referent_ref_bd_auto",
                        "contract_validation_ref": "stimulus_validation_ref_bd_referent_auto",
                        "contract_ref": "stimulus:tb_counter_referent_auto",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:tb_counter_referent_auto",
                        "referent_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_referent_auto": {
                        "policy_id": "policy_bd_referent_auto",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
            risk_policy={"auto_execute_max_level": "L2"},
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_referent_auto",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_referent_auto.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:control_plane"],
                            "interface_surface_refs": ["interface_surface:axi_mm"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_referent_auto",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_referent_auto",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_referent_auto",
        )

        self.assertEqual(decision.disposition, "continue")
        transition = decision.result_data["domain_transition"]
        provenance = decision.next_action_proposal["payload"]["cross_domain_provenance"]
        self.assertEqual(transition["referent_stabilities"]["oracle"], "stable")
        self.assertEqual(transition["referent_reuse_modes"]["stimulus"], "direct_reuse")
        self.assertEqual(provenance["oracle_referent_ref"], "oracle_referent_ref_bd_auto")
        self.assertEqual(provenance["stimulus_referent_ref"], "stimulus_referent_ref_bd_auto")
        self.assertFalse(provenance["referent_requires_confirmation"])

    def test_design_block_design_to_simulation_revalidation_blocks_when_referent_surfaces_do_not_match(
        self,
    ) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_referent_blocked",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_referent_blocked",
                "coverage_inventory_ref": "coverage_inventory_bd_referent_blocked",
                "coverage_proof_refs": ["coverage_proof_bd_referent_blocked"],
                "post_design_functional_policy_ref": "policy_bd_referent_blocked",
                "ai_managed_block_design_regions": ["control_plane", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_referent_blocked": {
                        "inventory_id": "sim_ctx_bd_referent_blocked",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_referent_blocked.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_referent_blocked.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_referent_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_referent_blocked"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_referent_blocked": {
                        "inventory_id": "coverage_inventory_bd_referent_blocked",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_referent_blocked.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_referent_blocked.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_referent_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_referent_blocked"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_referent_blocked": {
                        "coverage_proof_id": "coverage_proof_bd_referent_blocked",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:control_plane"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_referent_blocked.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_referent_blocked",
                        "stimulus_mapping_ref": "stimulus:tb_counter_referent_blocked",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:control_plane"],
                        "interface_surface_refs": ["interface_surface:axi_mm"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_referent_blocked",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_referent_blocked",
                        "oracle_referent_ref": "oracle_referent_ref_bd_blocked",
                        "stimulus_referent_ref": "stimulus_referent_ref_bd_blocked",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_referent_blocked": {
                        "validation_ref": "oracle_validation_ref_bd_referent_blocked",
                        "contract_ref": "oracle:tb_counter_referent_blocked",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_referent_blocked.oracle.json",
                        "validation_gap_codes": [],
                        "oracle_semantic_class": "protocol_rule_check",
                        "oracle_observation_scope": "functional_surface:control_plane",
                        "oracle_strictness": "strict",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:oracle:tb_counter_referent_blocked",
                        "semantic_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_referent_blocked": {
                        "validation_ref": "stimulus_validation_ref_bd_referent_blocked",
                        "contract_ref": "stimulus:tb_counter_referent_blocked",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "integration",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_referent_blocked.stimulus.json",
                        "validation_gap_codes": [],
                        "stimulus_semantic_class": "transaction_sequence",
                        "stimulus_drive_scope": "interface_surface:axi_mm",
                        "stimulus_determinism": "deterministic",
                        "semantic_validation_status": "validated",
                        "semantic_basis_ref": "semantic_validation:stimulus:tb_counter_referent_blocked",
                        "semantic_gap_codes": [],
                    },
                },
                "authored_content_referents_by_ref": {
                    "oracle_referent_ref_bd_blocked": {
                        "referent_ref": "oracle_referent_ref_bd_blocked",
                        "contract_validation_ref": "oracle_validation_ref_bd_referent_blocked",
                        "contract_ref": "oracle:tb_counter_referent_blocked",
                        "referent_kind": "oracle_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["functional_surface:data_plane"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:oracle:tb_counter_referent_blocked",
                        "referent_gap_codes": [],
                    },
                    "stimulus_referent_ref_bd_blocked": {
                        "referent_ref": "stimulus_referent_ref_bd_blocked",
                        "contract_validation_ref": "stimulus_validation_ref_bd_referent_blocked",
                        "contract_ref": "stimulus:tb_counter_referent_blocked",
                        "referent_kind": "stimulus_asset",
                        "referent_origin": "user_authored",
                        "referent_scope": "integration",
                        "referent_surface_refs": ["interface_surface:axi_mm"],
                        "referent_reuse_mode": "direct_reuse",
                        "referent_stability": "stable",
                        "referent_basis_ref": "semantic_validation:stimulus:tb_counter_referent_blocked",
                        "referent_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_referent_blocked": {
                        "policy_id": "policy_bd_referent_blocked",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_referent_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "control_plane",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_referent_blocked.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:control_plane"],
                            "interface_surface_refs": ["interface_surface:axi_mm"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/control_plane"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_referent_blocked",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_referent_blocked",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_referent_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "referent_surface_not_suitable")
        self.assertIn(
            "referent_scope_mismatch",
            decision.result_data["domain_transition"]["blocked_referent_gap_codes"],
        )

    def test_design_block_design_to_simulation_revalidation_blocks_when_contract_scope_is_too_narrow(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_contract_blocked",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd_contract_blocked",
                "coverage_inventory_ref": "coverage_inventory_bd_contract_blocked",
                "coverage_proof_refs": ["coverage_proof_bd_contract_blocked"],
                "post_design_functional_policy_ref": "policy_bd_contract_blocked",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd_contract_blocked": {
                        "inventory_id": "sim_ctx_bd_contract_blocked",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter_contract_blocked.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter_contract_blocked.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_contract_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_contract_blocked"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd_contract_blocked": {
                        "inventory_id": "coverage_inventory_bd_contract_blocked",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter_contract_blocked.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter_contract_blocked.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_contract_blocked"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_contract_blocked"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd_contract_blocked": {
                        "coverage_proof_id": "coverage_proof_bd_contract_blocked",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd", "functional_surface:integration_region"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter_contract_blocked.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_contract_blocked",
                        "stimulus_mapping_ref": "stimulus:tb_counter_contract_blocked",
                        "proof_source": "user_declared",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": [],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:integration_region"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "strong",
                        "oracle_contract_validation_ref": "oracle_validation_ref_bd_blocked",
                        "stimulus_contract_validation_ref": "stimulus_validation_ref_bd_blocked",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "contract_validations_by_ref": {
                    "oracle_validation_ref_bd_blocked": {
                        "validation_ref": "oracle_validation_ref_bd_blocked",
                        "contract_ref": "oracle:tb_counter_contract_blocked",
                        "contract_kind": "oracle",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_blocked.oracle.json",
                        "validation_gap_codes": [],
                    },
                    "stimulus_validation_ref_bd_blocked": {
                        "validation_ref": "stimulus_validation_ref_bd_blocked",
                        "contract_ref": "stimulus:tb_counter_contract_blocked",
                        "contract_kind": "stimulus",
                        "contract_source": "user_authored",
                        "contract_scope": "unit",
                        "binding_mode": "explicit_user_binding",
                        "validation_status": "validated",
                        "validation_basis_ref": "contract_file:D:/repo/demo/contracts/tb_counter_blocked.stimulus.json",
                        "validation_gap_codes": [],
                    },
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd_contract_blocked": {
                        "policy_id": "policy_bd_contract_blocked",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_contract_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "simulation_candidate": {
                            "simulation_top": "tb_counter",
                            "testbench_path_or_name": "D:/repo/demo/tb_counter_contract_blocked.sv",
                            "target_object_refs": ["block_design:soc_bd"],
                            "block_design_refs": ["block_design:soc_bd"],
                            "functional_surface_refs": ["functional_surface:integration_region"],
                            "interface_surface_refs": ["interface_surface:integration_region"],
                            "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                            "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                            "alignment_strategy": "topology_aware_interface_mapping",
                            "alignment_confidence": "strong",
                            "risk_level": "L1",
                        },
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_contract_blocked",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_contract_blocked",
                            "target_domain": "block_design",
                            "change_type": "configure",
                            "affected_objects": [
                                {"object_type": "bd_cell", "object_ref": "soc_bd/axi_gpio_0"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_contract_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "contract_scope_not_suitable")

    def test_design_block_design_to_simulation_revalidation_requires_input_when_topology_alignment_is_conservative(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_topology_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd",
                "coverage_inventory_ref": "coverage_inventory_bd",
                "coverage_proof_refs": ["coverage_proof_bd"],
                "post_design_functional_policy_ref": "policy_bd",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd": {
                        "inventory_id": "sim_ctx_bd",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd": {
                        "inventory_id": "coverage_inventory_bd",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-07T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd": {
                        "coverage_proof_id": "coverage_proof_bd",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": [
                            "block_design:soc_bd",
                            "functional_surface:integration_region",
                        ],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_smoke",
                        "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "gap_codes": [],
                        "gap_families": ["surface_mapping"],
                        "block_design_refs": ["block_design:soc_bd"],
                        "functional_surface_refs": ["functional_surface:integration_region"],
                        "interface_surface_refs": ["interface_surface:integration_region"],
                        "interface_path_refs": ["interface_path:soc_bd/axi_gpio_0/S_AXI"],
                        "bd_topology_refs": ["bd_topology:soc_bd/integration_region"],
                        "alignment_strategy": "topology_aware_interface_mapping",
                        "alignment_confidence": "conservative",
                        "validated_at": "2026-04-07T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd": {
                        "policy_id": "policy_bd",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_reentry_topology_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_reentry_topology_input",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_topology_input",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_reentry_topology_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(
            decision.result_data["domain_transition"]["alignment_confidence"],
            "conservative",
        )
        self.assertIn(
            "surface_mapping",
            decision.result_data["domain_transition"]["requires_input_gap_families"],
        )

    def test_design_block_design_to_simulation_revalidation_requires_input_when_target_mapping_is_missing(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_input",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd",
                "coverage_inventory_ref": "coverage_inventory_bd",
                "coverage_proof_refs": ["coverage_proof_bd"],
                "post_design_functional_policy_ref": "policy_bd",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd": {
                        "inventory_id": "sim_ctx_bd",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd": {
                        "inventory_id": "coverage_inventory_bd",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-02T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd": {
                        "coverage_proof_id": "coverage_proof_bd",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:other_bd"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_smoke",
                        "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                        "proof_source": "workflow_derived",
                        "proof_strength": "strong",
                        "gaps": [],
                        "validated_at": "2026-04-02T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd": {
                        "policy_id": "policy_bd",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                        "risk_level": "L1",
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_reentry_input",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_reentry_input",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                        "candidate_generation": {
                            "status": "generated",
                            "coverage_scope": "integration_testbench",
                            "mapping_quality": "moderate",
                            "proof_strength": "strong",
                        },
                        "simulation_candidates": [
                            {
                                "candidate_id": "auto_bd_sim_candidate_input",
                                "simulation_top": "tb_counter",
                                "testbench_path_or_name": "D:/repo/demo/tb_counter.sv",
                                "coverage_scope": "integration_testbench",
                                "expected_behavior_ref": "oracle:tb_counter_smoke",
                                "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                                "simulation_context_inventory_ref": "sim_ctx_bd",
                                "coverage_inventory_ref": "coverage_inventory_bd",
                                "coverage_proof_refs": ["coverage_proof_bd"],
                                "post_design_functional_policy_ref": "policy_bd",
                                "target_object_refs": ["system:other_bd"],
                                "block_design_refs": ["block_design:other_bd"],
                                "functional_surface_refs": ["functional_surface:other_region"],
                                "interface_surface_refs": ["interface_surface:other_plane"],
                                "gap_codes": ["functional_surface_mapping_unstable"],
                                "recommended_confirmation_gap_codes": ["functional_surface_mapping_unstable"],
                                "recommended_blocked_gap_codes": [],
                                "proof_strength": "strong",
                                "proof_source": "adapter_reported",
                                "risk_level": "L2",
                            }
                        ],
                        "oracle_hints": [
                            {"hint_id": "oracle_hint_1", "ref": "oracle:tb_counter_smoke", "confidence": "moderate"}
                        ],
                        "stimulus_hints": [
                            {"hint_id": "stimulus_hint_1", "ref": "stimulus:tb_counter_smoke", "confidence": "moderate"}
                        ],
                        "gap_analysis": {
                            "coverage_scope": "integration_testbench",
                            "proof_strength": "strong",
                            "gap_codes": ["functional_surface_mapping_unstable"],
                            "gap_families": ["surface_mapping"],
                            "recommended_confirmation_gap_codes": ["functional_surface_mapping_unstable"],
                            "recommended_blocked_gap_codes": [],
                        },
                        "target_alignment_hints": {
                            "mapping_quality": "moderate",
                            "candidate_target_refs": ["system:other_bd"],
                            "block_design_refs": ["block_design:other_bd"],
                            "functional_surface_refs": ["functional_surface:other_region"],
                            "interface_surface_refs": ["interface_surface:other_plane"],
                        },
                    },
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_input",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_reentry_input",
        )

        self.assertEqual(decision.disposition, "waiting_for_input")
        self.assertEqual(decision.pending_user_input["missing_fields"], ["functional_surface_mapping"])
        self.assertEqual(decision.result_data["domain_transition"]["candidate_source"], "adapter_generated")
        self.assertEqual(
            decision.result_data["domain_transition"]["coverage_gap_analysis"]["gap_codes"],
            ["functional_surface_mapping_unstable"],
        )

    def test_design_block_design_to_simulation_revalidation_blocks_when_coverage_proof_is_weak(self) -> None:
        manager = WorkflowManager()
        workflow = manager.create_workflow(
            workspace_id="ws_post_design_bd_sim_blocked",
            project_path="D:/repo/demo/top.xpr",
            toolchain_id="vivado_2025_2",
            design_intent={
                "simulation_context_inventory_ref": "sim_ctx_bd",
                "coverage_inventory_ref": "coverage_inventory_bd",
                "coverage_proof_refs": ["coverage_proof_bd"],
                "post_design_functional_policy_ref": "policy_bd",
                "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                "simulation_context_inventories_by_ref": {
                    "sim_ctx_bd": {
                        "inventory_id": "sim_ctx_bd",
                        "sim_top_ref": "tb_counter",
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                    }
                },
                "coverage_inventories_by_ref": {
                    "coverage_inventory_bd": {
                        "inventory_id": "coverage_inventory_bd",
                        "workflow_id": "pending",
                        "sim_top_ref": "tb_counter",
                        "testbench_refs": ["D:/repo/demo/tb_counter.sv"],
                        "default_testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                        "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        "supported_scopes": ["integration_testbench", "system_testbench"],
                        "updated_at": "2026-04-02T10:00:00Z",
                    }
                },
                "coverage_proofs_by_ref": {
                    "coverage_proof_bd": {
                        "coverage_proof_id": "coverage_proof_bd",
                        "workflow_id": "pending",
                        "target_domain": "simulation",
                        "target_object_refs": ["block_design:soc_bd"],
                        "coverage_scope": "integration_testbench",
                        "testbench_ref": "D:/repo/demo/tb_counter.sv",
                        "sim_top_ref": "tb_counter",
                        "expected_behavior_ref": "oracle:tb_counter_smoke",
                        "stimulus_mapping_ref": "stimulus:tb_counter_smoke",
                        "proof_source": "workflow_derived",
                        "proof_strength": "weak",
                        "gaps": [],
                        "validated_at": "2026-04-02T10:05:00Z",
                    }
                },
                "post_design_functional_policies_by_ref": {
                    "policy_bd": {
                        "policy_id": "policy_bd",
                        "translation_mode": "rerun_existing_test",
                        "writes_user_assets": False,
                        "overrides_existing_test_assets": False,
                    }
                },
            },
        )
        iteration = manager.create_iteration(workflow.workflow_id, phase=WorkflowIterationPhase.ACTION_PLANNING)
        action_proposal = {
            "proposal_id": "proposal_design_bd_sim_reentry_blocked",
            "workflow_id": workflow.workflow_id,
            "action_type": "draft_intent_design_block_design",
            "target_domain": "block_design",
            "risk_level": "L1",
            "requires_confirmation": False,
            "payload": {
                "draft_method_name": "draft_intent_design_block_design",
                "stability": "draft_internal",
                "spec": {
                    "bd_name": "soc_bd",
                    "ip_instances": [{"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"}],
                    "interface_connections": [{"source": "ps7/M_AXI_GP0", "target": "axi_gpio_0/S_AXI"}],
                },
                "cross_domain_provenance": {
                    "target_bd_region": "integration_region",
                    "managed_scope_proof": ["candidate.ai_managed=true"],
                },
                "cross_domain": {
                    "design_block_design_to_run_simulation": {
                        "enabled": True,
                    }
                },
            },
        }
        task_result = {
            "task_id": "leaf_design_bd_sim_reentry_blocked",
            "task_type": "draft_intent_design_block_design",
            "state": "succeeded",
            "summary": "Design Block Design execution completed successfully.",
            "outputs": {
                "data": {
                    "bd_name": "soc_bd",
                    "design_deltas": [
                        {
                            "delta_id": "delta_bd_sim_blocked",
                            "target_domain": "block_design",
                            "change_type": "connect",
                            "affected_objects": [
                                {"object_type": "block_design", "object_ref": "D:/repo/demo/soc_bd.bd"}
                            ],
                            "audit": {"source_type": "ai_applied", "functional_impact": True},
                        }
                    ],
                }
            },
        }

        decision = manager._build_post_execution_decision(
            workflow.workflow_id,
            iteration.iteration_id,
            action_proposal=action_proposal,
            task_result=task_result,
            dispatch_task_id="leaf_design_bd_sim_reentry_blocked",
        )

        self.assertEqual(decision.disposition, "blocked")
        self.assertEqual(decision.blocked_reason["reason"], "coverage_proof_too_weak")


if __name__ == "__main__":
    unittest.main()

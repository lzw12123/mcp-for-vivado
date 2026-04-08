from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.mcp import FpgaMcpServer, FpgaMcpV2DraftServer
from fpga_mcp.orchestration import WorkflowExecutionBridge, WorkflowManager
from fpga_mcp.toolchain import DetectedToolchain, SupportedPlatform, VivadoV2Adapter

from tests.test_toolchain_v2_adapter import FakeVivadoV2Runner, _write_project


class FakeSessionActionResult:
    def __init__(self, *, success: bool = True, degraded: bool = False, status: str | None = None) -> None:
        self.success = success
        self.degraded = degraded
        self.status = status or ("succeeded" if success else "failed")
        self.detail = None


class FakeSessionManager:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def sync_visible_step(
        self,
        session_id: str,
        step,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> FakeSessionActionResult:
        self.calls.append(
            {
                "session_id": session_id,
                "step": step.value,
                "project_path": project_path,
                "report_paths": list(report_paths or []),
                "file_paths": list(file_paths or []),
            }
        )
        return FakeSessionActionResult()


class V2DraftServerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / ".tmp_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        self.root = temp_root / f"v2_draft_server_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.project_dir = self.root / "workspace" / "proj"
        self.project_path = self.project_dir / "demo.xpr"
        self.top_path = self.project_dir / "top.v"
        self.tb_path = self.project_dir / "tb_counter.v"
        self.top_path.parent.mkdir(parents=True, exist_ok=True)
        self.top_path.write_text(
            "module top(input wire clk, input wire rst_n, output reg done);\n"
            "always @(posedge clk) begin\n"
            "  if (!rst_n) begin\n"
            "    done <= 1'b0;\n"
            "  end else begin\n"
            "    done <= 1'b1;\n"
            "  end\n"
            "end\n"
            "endmodule\n",
            encoding="utf-8",
        )
        self.tb_path.write_text(
            "`timescale 1ns/1ps\n"
            "module tb_counter;\n"
            "  reg clk = 0;\n"
            "  reg rst_n = 0;\n"
            "  wire done;\n"
            "  top dut(.clk(clk), .rst_n(rst_n), .done(done));\n"
            "  always #5 clk = ~clk;\n"
            "  initial begin\n"
            "    #20 rst_n = 1;\n"
            "    #80 $finish;\n"
            "  end\n"
            "endmodule\n",
            encoding="utf-8",
        )
        _write_project(
            self.project_path,
            part="xc7z020clg400-1",
            top="top",
            sources=[str(self.top_path), str(self.tb_path)],
            constraints=[],
        )
        self.toolchain = DetectedToolchain(
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path=str(self.root / "Vivado" / "2025.2"),
            executable_path=str(self.root / "Vivado" / "2025.2" / "bin" / "vivado.bat"),
            platform=SupportedPlatform.WINDOWS,
            capabilities=["project", "sources", "constraints", "build", "reports", "ip", "block_design", "simulation", "timing_closure", "ila_debug"],
        )
        self.session_manager = FakeSessionManager()
        self.execution_bridge = WorkflowExecutionBridge(
            adapter=VivadoV2Adapter(runner=FakeVivadoV2Runner()),
            session_manager=self.session_manager,
            toolchain_registry={self.toolchain.toolchain_id: self.toolchain},
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def make_server(self) -> FpgaMcpV2DraftServer:
        return FpgaMcpV2DraftServer(workflow_manager=WorkflowManager(execution_bridge=self.execution_bridge))

    def test_v2_draft_methods_stay_internal_and_do_not_pollute_v1(self) -> None:
        draft_server = self.make_server()
        v1_server = FpgaMcpServer()

        methods = draft_server.list_methods()
        self.assertTrue(methods)
        self.assertTrue(all(item["name"].startswith("draft_") for item in methods))
        self.assertTrue(all(item["stability"] == "draft_internal" for item in methods))
        self.assertNotIn("draft_intent_design_ip", {item["name"] for item in v1_server.list_methods()})
        self.assertIn("draft_confirm_workflow", {item["name"] for item in methods})
        self.assertIsInstance(draft_server.workflow_manager, WorkflowManager)

    def test_design_block_draft_returns_workflow_envelope(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_block_design",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a PS/PL GPIO control block design.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_bd_1",
                "design_intent": {"goal": "Create a PS/PL GPIO control block design."},
                "request_data": {
                    "spec": {
                        "bd_name": "soc_bd",
                        "ip_instances": [
                            {"instance_name": "processing_system7_0", "vlnv": "xilinx.com:ip:processing_system7:5.5"},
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
                    }
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        self.assertEqual(response["stability"], "draft_internal")
        self.assertEqual(response["workflow"]["state"], "succeeded")
        self.assertEqual(
            response["workflow"]["latest_action_proposal"]["target_domain"],
            "block_design",
        )
        self.assertIsNone(response["workflow"]["pending_confirmation"])
        self.assertTrue(response["workflow"]["delta_refs"])
        self.assertTrue(response["workflow"]["evidence_refs"])
        latest_iteration = response["workflow"]["data"]["latest_iteration"]
        self.assertIn("block_design_opened", latest_iteration["visible_steps"])
        self.assertEqual(latest_iteration["phase"], "iteration_finalize")
        self.assertEqual(len(self.session_manager.calls), 1)

    def test_timing_closure_draft_carries_pending_confirmation_under_workflow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Patch timing constraints and rerun closure.",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "design_intent": {"requested_risk_level": "L3"},
            },
        )

        self.assertEqual(response["status"], "accepted")
        self.assertEqual(response["workflow"]["state"], "waiting_for_confirmation")
        self.assertIsNotNone(response["workflow"]["pending_confirmation"])
        self.assertEqual(response["workflow"]["pending_confirmation"]["status"], "requires_confirmation")

    def test_design_ip_draft_dispatches_to_adapter_and_ingests_workflow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_ip",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a pulse counter custom IP.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "request_data": {
                    "validate_with_synthesis": True,
                    "spec": {
                        "ip_name": "pulse_counter_ip",
                        "module_name": "pulse_counter",
                        "description": "Counts valid pulses on a single clock domain.",
                        "parameters": [{"name": "COUNTER_WIDTH", "default": "8"}],
                        "ports": [
                            {"name": "event_pulse", "direction": "input"},
                            {"name": "count_value", "direction": "output", "width_expr": "COUNTER_WIDTH", "kind": "reg"},
                        ],
                        "body_lines": [
                            "always @(posedge clk) begin",
                            "    if (!rst_n) begin",
                            "        count_value <= {COUNTER_WIDTH{1'b0}};",
                            "    end else if (event_pulse) begin",
                            "        count_value <= count_value + 1'b1;",
                            "    end",
                            "end",
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertTrue(workflow["delta_refs"])
        self.assertTrue(workflow["evidence_refs"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ip")

        workflow_detail = server.invoke("draft_get_workflow", {"workflow_id": response["workflow_id"]})
        context = workflow_detail["result"]["context"]
        self.assertEqual(context["project_path"], str(self.project_path.resolve(strict=False)))
        self.assertGreaterEqual(len(context["artifact_refs"]), 3)
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_design_ip")
        self.assertIn("custom_ip", workflow["data"]["task_result"]["outputs"]["data"])

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("execution_dispatched", event_types)
        self.assertIn("evidence_ingested", event_types)
        self.assertIn("workflow_completed", event_types)

    def test_design_ip_post_design_revalidation_auto_executes_timing_follow_up(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_ip",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a managed IP and automatically revalidate timing afterwards.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                    "ai_managed_ips": ["pulse_counter_ip"],
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "pulse_counter_ip",
                        "module_name": "pulse_counter",
                        "description": "Counts valid pulses on a single clock domain.",
                        "parameters": [{"name": "COUNTER_WIDTH", "default": "8"}],
                        "ports": [
                            {"name": "event_pulse", "direction": "input"},
                            {"name": "count_value", "direction": "output", "width_expr": "COUNTER_WIDTH", "kind": "reg"},
                        ],
                        "body_lines": [
                            "always @(posedge clk) begin",
                            "    if (!rst_n) begin",
                            "        count_value <= {COUNTER_WIDTH{1'b0}};",
                            "    end else if (event_pulse) begin",
                            "        count_value <= count_value + 1'b1;",
                            "    end",
                            "end",
                        ],
                    },
                    "cross_domain": {
                        "design_ip_to_timing_closure": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "design_delta")
        self.assertEqual(
            workflow["data"]["domain_transition"]["follow_up_class"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(workflow["data"]["domain_transition"]["revalidate_only"])
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_execute_timing_closure")
        self.assertTrue(workflow["latest_action_proposal"]["payload"]["spec"]["revalidate_only"])
        self.assertEqual(len(workflow["task_ids"]), 2)

    def test_design_ip_post_design_functional_revalidation_auto_executes_simulation_follow_up(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_ip",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a managed IP and automatically rerun functional validation afterwards.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "sim_top_ref": "legacy_tb_counter",
                    "testbench_ref": "D:/repo/demo/legacy_tb_counter.sv",
                    "expected_behavior_ref": "oracle:legacy_tb_counter",
                    "stimulus_mapping_ref": "stimulus:legacy_tb_counter",
                    "coverage_scope": "integration_testbench",
                    "coverage_assessment_ref": "coverage:legacy_tb_counter",
                    "simulation_context_inventory_ref": "sim_ctx_tb_counter",
                    "coverage_inventory_ref": "coverage_inventory_tb_counter",
                    "coverage_proof_refs": ["coverage_proof_tb_counter"],
                    "last_post_design_simulation_ref": "post_sim_tb_counter_prev",
                    "post_design_functional_policy_ref": "policy_tb_counter",
                    "simulation_context_inventories_by_ref": {
                        "sim_ctx_tb_counter": {
                            "inventory_id": "sim_ctx_tb_counter",
                            "sim_top_ref": "tb_counter",
                            "default_testbench_ref": str(self.tb_path),
                            "testbench_refs": [str(self.tb_path)],
                            "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                            "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        }
                    },
                    "coverage_inventories_by_ref": {
                        "coverage_inventory_tb_counter": {
                            "inventory_id": "coverage_inventory_tb_counter",
                            "workflow_id": "pending",
                            "sim_top_ref": "tb_counter",
                            "testbench_refs": [str(self.tb_path)],
                            "default_testbench_ref": str(self.tb_path),
                            "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                            "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                            "supported_scopes": ["interface_surface"],
                            "updated_at": "2026-04-02T10:00:00Z",
                        }
                    },
                    "coverage_proofs_by_ref": {
                        "coverage_proof_tb_counter": {
                            "coverage_proof_id": "coverage_proof_tb_counter",
                            "workflow_id": "pending",
                            "target_domain": "simulation",
                            "target_object_refs": ["ip:pulse_counter_ip"],
                            "coverage_scope": "interface_surface",
                            "testbench_ref": str(self.tb_path),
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
                        "policy_tb_counter": {
                            "policy_id": "policy_tb_counter",
                            "translation_mode": "rerun_existing_test",
                            "writes_user_assets": False,
                            "overrides_existing_test_assets": False,
                            "risk_level": "L1",
                            "summary": "Ref-based post-design functional revalidation.",
                        }
                    },
                    "ai_managed_ips": ["pulse_counter_ip"],
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "pulse_counter_ip",
                        "module_name": "pulse_counter",
                        "description": "Counts valid pulses on a single clock domain.",
                        "parameters": [{"name": "COUNTER_WIDTH", "default": "8"}],
                        "ports": [
                            {"name": "event_pulse", "direction": "input"},
                            {"name": "count_value", "direction": "output", "width_expr": "COUNTER_WIDTH", "kind": "reg"},
                        ],
                        "body_lines": [
                            "always @(posedge clk) begin",
                            "    if (!rst_n) begin",
                            "        count_value <= {COUNTER_WIDTH{1'b0}};",
                            "    end else if (event_pulse) begin",
                            "        count_value <= count_value + 1'b1;",
                            "    end",
                            "end",
                        ],
                    },
                    "cross_domain": {
                        "design_ip_to_run_simulation": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "design_delta")
        self.assertEqual(
            workflow["data"]["domain_transition"]["follow_up_class"],
            "post_design_functional_revalidation",
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["coverage_scope"],
            "interface_surface",
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["used_testbench_ref"],
            str(self.tb_path),
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["coverage_inventory_ref"],
            "coverage_inventory_tb_counter",
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["coverage_proof_refs"],
            ["coverage_proof_tb_counter"],
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["simulation_context_inventory_ref"],
            "sim_ctx_tb_counter",
        )
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_run_simulation")
        self.assertEqual(
            workflow["latest_action_proposal"]["payload"]["cross_domain_provenance"]["follow_up_class"],
            "post_design_functional_revalidation",
        )
        self.assertEqual(len(workflow["task_ids"]), 2)

    def test_design_block_design_post_design_functional_revalidation_requires_confirmation_then_resumes_simulation(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_block_design",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Update a managed BD and then revalidate the existing integration simulation entry.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "simulation_context_inventory_ref": "sim_ctx_bd",
                    "coverage_inventory_ref": "coverage_inventory_bd",
                    "coverage_proof_refs": ["coverage_proof_bd"],
                    "post_design_functional_policy_ref": "policy_bd",
                    "ai_managed_block_design_regions": ["integration_region", "soc_bd"],
                    "simulation_context_inventories_by_ref": {
                        "sim_ctx_bd": {
                            "inventory_id": "sim_ctx_bd",
                            "sim_top_ref": "tb_counter",
                            "default_testbench_ref": str(self.tb_path),
                            "testbench_refs": [str(self.tb_path)],
                            "expected_behavior_refs": ["oracle:tb_counter_smoke"],
                            "stimulus_mapping_refs": ["stimulus:tb_counter_smoke"],
                        }
                    },
                    "coverage_inventories_by_ref": {
                        "coverage_inventory_bd": {
                            "inventory_id": "coverage_inventory_bd",
                            "workflow_id": "pending",
                            "sim_top_ref": "tb_counter",
                            "testbench_refs": [str(self.tb_path)],
                            "default_testbench_ref": str(self.tb_path),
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
                            "testbench_ref": str(self.tb_path),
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
                            "summary": "Confirmation-first BD post-design functional revalidation.",
                        }
                    },
                },
                "request_data": {
                    "spec": {
                        "bd_name": "soc_bd",
                        "ip_instances": [
                            {"instance_name": "processing_system7_0", "vlnv": "xilinx.com:ip:processing_system7:5.5"},
                            {"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"},
                        ],
                        "interface_connections": [
                            {
                                "kind": "interface",
                                "source": "processing_system7_0/M_AXI_GP0",
                                "target": "axi_gpio_0/S_AXI",
                            }
                        ],
                    },
                    "cross_domain": {
                        "design_block_design_to_run_simulation": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertEqual(workflow["data"]["domain_transition"]["proof_strength"], "moderate")
        self.assertEqual(workflow["data"]["domain_transition"]["coverage_scope"], "integration_testbench")
        self.assertTrue(workflow["data"]["domain_transition"]["target_alignment"])
        self.assertIn("system_contract_conservative", workflow["data"]["domain_transition"]["gap_codes"])
        self.assertIsNotNone(workflow["pending_confirmation"])

        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": response["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        resumed = confirmed["result"]["workflow"]
        self.assertEqual(resumed["state"], "succeeded")
        self.assertEqual(resumed["current_iteration_index"], 2)
        self.assertEqual(resumed["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(resumed["data"]["task_result"]["task_type"], "draft_intent_run_simulation")
        self.assertEqual(resumed["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNone(resumed["pending_confirmation"])

    def test_design_block_design_post_design_revalidation_auto_executes_timing_follow_up(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_block_design",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a managed block design and automatically revalidate timing afterwards.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                    "ai_managed_block_design_regions": ["soc_bd"],
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "bd_name": "soc_bd",
                        "ip_instances": [
                            {"instance_name": "processing_system7_0", "vlnv": "xilinx.com:ip:processing_system7:5.5"},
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
                    },
                    "cross_domain": {
                        "design_block_design_to_timing_closure": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "design_delta")
        self.assertEqual(
            workflow["data"]["domain_transition"]["follow_up_class"],
            "post_design_timing_revalidation",
        )
        self.assertTrue(workflow["data"]["domain_transition"]["revalidate_only"])
        self.assertEqual(workflow["data"]["domain_transition"]["target_bd_name"], "soc_bd")
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_execute_timing_closure")
        self.assertTrue(workflow["latest_action_proposal"]["payload"]["spec"]["revalidate_only"])
        self.assertEqual(len(workflow["task_ids"]), 2)

    def test_run_simulation_draft_dispatches_to_adapter_and_ingests_workflow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run a smoke simulation for reset sequencing.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_sim_1",
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "signals": ["tb_counter/done"],
                        "waveform": True,
                    }
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertFalse(workflow["delta_refs"])
        self.assertTrue(workflow["evidence_refs"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")

        latest_iteration = workflow["data"]["latest_iteration"]
        self.assertIn("simulation_result_opened", latest_iteration["visible_steps"])
        self.assertEqual(self.session_manager.calls[-1]["step"], "simulation_result_opened")

        workflow_detail = server.invoke("draft_get_workflow", {"workflow_id": response["workflow_id"]})
        context = workflow_detail["result"]["context"]
        self.assertEqual(context["project_path"], str(self.project_path.resolve(strict=False)))
        self.assertGreaterEqual(len(context["artifact_refs"]), 3)
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_run_simulation")
        self.assertIn("simulation", workflow["data"]["task_result"]["outputs"]["data"])

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("execution_dispatched", event_types)
        self.assertIn("evidence_ingested", event_types)
        self.assertIn("workflow_completed", event_types)

    def test_timing_closure_draft_dispatches_to_adapter_and_ingests_workflow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Patch the primary clock constraint and rerun implementation.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L3"},
                "request_data": {
                    "spec": {
                        "goal": "Improve primary clock timing margin.",
                        "constraint_strategy": "baseline_clock_patch",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertTrue(workflow["delta_refs"])
        self.assertTrue(workflow["evidence_refs"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_execute_timing_closure")
        self.assertIn("timing_closure", workflow["data"]["task_result"]["outputs"]["data"])

        workflow_detail = server.invoke("draft_get_workflow", {"workflow_id": response["workflow_id"]})
        context = workflow_detail["result"]["context"]
        self.assertEqual(context["project_path"], str(self.project_path.resolve(strict=False)))
        self.assertGreaterEqual(len(context["artifact_refs"]), 6)

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("execution_dispatched", event_types)
        self.assertIn("evidence_ingested", event_types)
        self.assertIn("workflow_completed", event_types)

    def test_ila_debug_draft_dispatches_to_adapter_and_ingests_workflow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Build and program a minimal Native ILA debug image.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_ila_1",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "device_part": "xc7z020",
                    }
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertTrue(workflow["delta_refs"])
        self.assertTrue(workflow["evidence_refs"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ila_debug")

        latest_iteration = workflow["data"]["latest_iteration"]
        self.assertIn("ila_config_opened", latest_iteration["visible_steps"])
        self.assertIn("ila_capture_opened", latest_iteration["visible_steps"])
        self.assertEqual([call["step"] for call in self.session_manager.calls[-2:]], ["ila_config_opened", "ila_capture_opened"])

        workflow_detail = server.invoke("draft_get_workflow", {"workflow_id": response["workflow_id"]})
        context = workflow_detail["result"]["context"]
        self.assertEqual(context["project_path"], str(self.project_path.resolve(strict=False)))
        self.assertGreaterEqual(len(context["artifact_refs"]), 6)
        self.assertEqual(workflow["data"]["task_result"]["task_type"], "draft_intent_execute_ila_debug")
        self.assertIn("ila_debug", workflow["data"]["task_result"]["outputs"]["data"])

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("execution_dispatched", event_types)
        self.assertIn("evidence_ingested", event_types)
        self.assertIn("workflow_completed", event_types)

    def test_ila_debug_auto_debug_retries_with_fallback_target_and_succeeds(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Retry ILA debug on a fallback target until a hardware ILA becomes visible.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_ila_auto_1",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "missing_target",
                        "device_part": "xc7z020",
                    },
                    "auto_debug": {
                        "enabled": True,
                        "goal": "capture_ready",
                        "max_iterations": 2,
                        "retry_spec_library": [
                            "210512180081"
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ila_debug")
        self.assertEqual(workflow["latest_action_proposal"]["payload"]["spec"]["hw_target_substring"], "210512180081")
        self.assertEqual(workflow["data"]["auto_debug"]["status"], "capture_ready")
        self.assertEqual(workflow["data"]["auto_debug"]["selected_hw_ila"], "u_ila_0")
        self.assertGreaterEqual(len(self.session_manager.calls), 4)

    def test_ila_debug_auto_debug_waits_for_input_when_no_retry_candidate_exists(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Ask for more hardware targeting input when the ILA is still not visible.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "missing_target",
                        "device_part": "xc7z020",
                    },
                    "auto_debug": {
                        "enabled": True,
                        "goal": "capture_ready",
                        "max_iterations": 2,
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["pending_user_input"]["input_type"], "workflow_execution_context")
        self.assertEqual(workflow["data"]["pending_user_input"]["missing_fields"], ["spec"])
        self.assertEqual(workflow["data"]["auto_debug"]["status"], "waiting_for_input")

    def test_ila_debug_auto_debug_can_pause_for_confirmation_on_generated_retry(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Require confirmation before a higher-risk ILA fallback retry.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L2"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "missing_target",
                        "device_part": "xc7z020",
                    },
                    "auto_debug": {
                        "enabled": True,
                        "goal": "capture_ready",
                        "max_iterations": 2,
                        "retry_spec_library": [
                            {
                                "candidate_id": "fallback_hw_target",
                                "spec": {"hw_target_substring": "210512180081"},
                                "risk_level": "L3",
                                "summary": "Switch to a higher-risk fallback hardware target for the next ILA retry.",
                            }
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(
            workflow["latest_action_proposal"]["summary"],
            "Switch to a higher-risk fallback hardware target for the next ILA retry.",
        )
        self.assertEqual(workflow["data"]["auto_debug"]["status"], "requires_confirmation")
        self.assertEqual(workflow["data"]["auto_debug"]["next_retry_candidate_id"], "fallback_hw_target")

    def test_workflow_event_query_is_separate_sync_method(self) -> None:
        server = self.make_server()
        accepted = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run a smoke simulation for reset sequencing.",
            },
        )

        workflow_id = accepted["workflow_id"]
        workflow_response = server.invoke("draft_get_workflow", {"workflow_id": workflow_id})
        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": workflow_id})
        list_response = server.invoke("draft_list_workflows", {"workspace_id": "ws_v2"})

        self.assertEqual(workflow_response["status"], "ok")
        self.assertEqual(workflow_response["result"]["workflow"]["workflow_id"], workflow_id)
        self.assertEqual(events_response["status"], "ok")
        self.assertGreaterEqual(len(events_response["result"]["events"]), 3)
        self.assertEqual(list_response["status"], "ok")
        self.assertEqual(len(list_response["result"]["workflows"]), 1)

    def test_confirm_reject_and_cancel_control_methods_follow_minimal_state_rules(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Patch timing constraints and rerun closure.",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "design_intent": {"requested_risk_level": "L3"},
            },
        )
        workflow_id = waiting["workflow_id"]

        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": workflow_id})
        self.assertEqual(confirmed["status"], "ok")
        self.assertEqual(confirmed["result"]["workflow"]["state"], "waiting_for_input")
        self.assertIsNone(confirmed["result"]["workflow"]["pending_confirmation"])

        waiting_again = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Apply a second high-risk timing patch.",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "design_intent": {"requested_risk_level": "L3"},
            },
        )
        rejected = server.invoke("draft_reject_workflow", {"workflow_id": waiting_again["workflow_id"]})
        self.assertEqual(rejected["status"], "ok")
        self.assertEqual(rejected["result"]["workflow"]["state"], "canceled")

        running = server.invoke(
            "draft_intent_design_ip",
            {"workspace_id": "ws_v2", "intent_summary": "Generate a simple counter IP."},
        )
        canceled = server.invoke("draft_cancel_workflow", {"workflow_id": running["workflow_id"]})
        self.assertEqual(canceled["status"], "ok")
        self.assertEqual(canceled["result"]["workflow"]["state"], "canceled")

    def test_confirm_workflow_resumes_real_block_design_execution(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_design_block_design",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a confirmed GPIO block design.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_bd_2",
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "bd_name": "confirmed_bd",
                        "ip_instances": [
                            {"instance_name": "processing_system7_0", "vlnv": "xilinx.com:ip:processing_system7:5.5"},
                            {"instance_name": "axi_gpio_0", "vlnv": "xilinx.com:ip:axi_gpio:2.0"},
                        ],
                    }
                },
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        workflow = confirmed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["pending_confirmation"])
        self.assertTrue(workflow["task_ids"])
        self.assertTrue(workflow["delta_refs"])
        self.assertTrue(workflow["evidence_refs"])

    def test_confirm_workflow_resumes_real_custom_ip_execution(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_design_ip",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Create a confirmed pulse counter IP.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "confirmed_counter_ip",
                        "module_name": "confirmed_counter",
                        "description": "Counts pulses after confirmation.",
                    }
                },
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        workflow = confirmed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["pending_confirmation"])
        self.assertTrue(workflow["task_ids"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ip")

    def test_confirm_workflow_resumes_real_simulation_execution(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run a confirmed smoke simulation.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_sim_2",
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "waveform": True,
                    }
                },
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        workflow = confirmed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["pending_confirmation"])
        self.assertTrue(workflow["task_ids"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")

    def test_confirm_workflow_resumes_real_timing_closure_execution(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Apply a confirmed timing constraint patch.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Improve primary clock timing margin.",
                        "constraint_strategy": "baseline_clock_patch",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    }
                },
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        workflow = confirmed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["pending_confirmation"])
        self.assertTrue(workflow["task_ids"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")

    def test_timing_closure_auto_advance_runs_second_iteration_and_succeeds(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Automatically continue timing closure until the target WNS is met.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L3"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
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
                            "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(
            workflow["latest_action_proposal"]["payload"]["spec"]["candidate_constraints"],
            [
                "create_clock -name sys_clk -period 10.000 [get_ports clk]",
                "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
            ],
        )
        self.assertEqual(
            workflow["data"]["task_result"]["outputs"]["data"]["timing_closure"]["after_timing"]["wns"],
            0.55,
        )
        self.assertEqual(workflow["data"]["auto_advance"]["status"], "target_met")

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertEqual(event_types.count("iteration_started"), 2)
        self.assertEqual(event_types.count("action_proposed"), 2)
        self.assertIn("workflow_completed", event_types)

    def test_timing_closure_auto_advance_can_pause_for_confirmation_on_generated_round(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure once and require confirmation for the generated follow-up round.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L2"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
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
                        "generated_risk_level": "L3",
                        "candidate_constraints_library": [
                            "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(
            workflow["latest_action_proposal"]["payload"]["spec"]["candidate_constraints"],
            [
                "create_clock -name sys_clk -period 10.000 [get_ports clk]",
                "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
            ],
        )
        self.assertEqual(workflow["data"]["latest_iteration"]["phase"], "risk_evaluation")

    def test_timing_closure_auto_advance_uses_candidate_metadata_to_trigger_confirmation(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Use candidate metadata to gate the next timing round behind confirmation.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L2"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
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
                                "candidate_id": "cand_uncertainty_1",
                                "constraint": "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
                                "risk_level": "L3",
                                "summary": "Candidate metadata requests a higher-risk follow-up timing patch.",
                            }
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(
            workflow["latest_action_proposal"]["summary"],
            "Candidate metadata requests a higher-risk follow-up timing patch.",
        )
        self.assertEqual(
            workflow["data"]["auto_advance"]["next_candidate_constraint"],
            "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
        )
        self.assertEqual(workflow["data"]["auto_advance"]["next_candidate_risk_level"], "L3")

    def test_timing_closure_auto_advance_waits_for_input_when_no_new_candidates_exist(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure once and stop for input when no further candidates exist.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L3"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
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

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertIsNotNone(workflow["data"]["pending_user_input"])
        self.assertEqual(
            workflow["data"]["pending_user_input"]["input_type"],
            "timing_closure_candidate_constraints",
        )

    def test_timing_closure_auto_advance_blocks_when_follow_up_round_has_no_improvement(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Stop auto-advance when a follow-up timing patch produces no additional improvement.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L3"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
                        "constraint_strategy": "baseline_clock_patch",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                    },
                    "auto_advance": {
                        "enabled": True,
                        "max_iterations": 3,
                        "target_wns": 0.5,
                        "max_setup_violations": 0,
                        "stop_on_no_improvement": True,
                        "candidate_constraints_library": [
                            "set_case_analysis 0 [get_ports clk]",
                            "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
                        ],
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "auto_advance_no_improvement")
        self.assertEqual(workflow["data"]["auto_advance"]["status"], "no_improvement_blocked")
        self.assertEqual(workflow["data"]["auto_advance"]["comparison_improved"], False)
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertAlmostEqual(
            workflow["data"]["task_result"]["outputs"]["data"]["timing_closure"]["after_timing"]["wns"],
            0.24,
        )

    def test_confirm_workflow_resumes_real_ila_debug_execution(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run a confirmed minimal Native ILA debug closure.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_ila_2",
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "device_part": "xc7z020",
                    }
                },
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        confirmed = server.invoke("draft_confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        workflow = confirmed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["pending_confirmation"])
        self.assertTrue(workflow["task_ids"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ila_debug")

    def test_invalid_params_and_unknown_method_are_structured(self) -> None:
        server = self.make_server()

        invalid = server.invoke("draft_intent_design_ip", {"workspace_id": "ws_v2", "intent_summary": ""})
        missing = server.invoke("draft_intent_formalized_name", {})
        invalid_confirm = server.invoke("draft_confirm_workflow", {"workflow_id": "wf_missing"})

        self.assertEqual(invalid["status"], "error")
        self.assertEqual(invalid["error"]["category"], "validation_error")
        self.assertEqual(missing["status"], "error")
        self.assertEqual(missing["error"]["code"], "METHOD_NOT_FOUND")
        self.assertEqual(invalid_confirm["status"], "error")
        self.assertEqual(invalid_confirm["error"]["code"], "WORKFLOW_CONTROL_INVALID")

    def test_execution_missing_inputs_drops_into_waiting_for_user_input(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_design_block_design",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Try to dispatch without execution context.",
                "request_data": {},
            },
        )

        self.assertEqual(response["status"], "accepted")
        self.assertEqual(response["workflow"]["state"], "waiting_for_input")
        self.assertEqual(response["workflow"]["data"]["pending_user_input"]["status"], "requires_user_input")

    def test_submit_workflow_input_recovers_simulation_waiting_state_and_resumes_execution(self) -> None:
        server = self.make_server()

        waiting = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Recover a simulation workflow after missing execution context.",
            },
        )

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_input")
        resumed = server.invoke(
            "draft_submit_workflow_input",
            {
                "workflow_id": waiting["workflow_id"],
                "provided_input": {
                    "project_path": str(self.project_path),
                    "toolchain_id": self.toolchain.toolchain_id,
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "waveform": True,
                    },
                    "session_id": "sess_sim_recover",
                },
            },
        )

        self.assertEqual(resumed["status"], "ok")
        workflow = resumed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertIsNone(workflow["data"]["pending_user_input"])
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(workflow["data"]["task_result"]["outputs"]["data"]["simulation"]["simulation_top"], "tb_counter")

    def test_submit_workflow_input_recovers_timing_auto_advance_and_continues(self) -> None:
        server = self.make_server()

        waiting = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Recover timing auto-advance after user supplies more candidate constraints.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L3"},
                "request_data": {
                    "spec": {
                        "goal": "Reach at least 0.5 ns WNS on the primary clock.",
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

        self.assertEqual(waiting["workflow"]["state"], "waiting_for_input")
        resumed = server.invoke(
            "draft_submit_workflow_input",
            {
                "workflow_id": waiting["workflow_id"],
                "provided_input": {
                    "candidate_constraints": [
                        "set_clock_uncertainty 0.200 [get_clocks sys_clk]"
                    ]
                },
            },
        )

        self.assertEqual(resumed["status"], "ok")
        workflow = resumed["result"]["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertEqual(
            workflow["latest_action_proposal"]["payload"]["spec"]["candidate_constraints"],
            [
                "create_clock -name sys_clk -period 10.000 [get_ports clk]",
                "set_clock_uncertainty 0.200 [get_clocks sys_clk]",
            ],
        )
        self.assertEqual(workflow["data"]["task_result"]["outputs"]["data"]["timing_closure"]["after_timing"]["wns"], 0.55)

    def test_simulation_cross_domain_auto_executes_timing_closure_when_policy_and_context_allow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and automatically follow with timing closure.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_sim_to_timing_1",
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "waveform": True,
                        "assertion_focus": ["timing_suspect"],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "simulation.timing_suspect")
        self.assertTrue(workflow["data"]["domain_transition"]["design_delta_preview"])
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertIn("timing_closure", workflow["data"]["task_result"]["outputs"]["data"])

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("transition_evaluated", event_types)
        self.assertIn("transition_selected", event_types)

    def test_simulation_cross_domain_requires_confirmation_for_high_risk_timing_constraints(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and prepare a high-risk timing closure patch.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": ["timing_suspect"],
                    },
                    "cross_domain": {
                        "simulation_to_timing_closure": {
                            "enabled": True,
                            "constraint_strategy": "simulation_guided_timing_analysis",
                            "candidate_constraints": [
                                "set_false_path -from [get_clocks sys_clk] -to [get_clocks aux_clk]"
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_simulation_cross_domain_waits_for_input_when_timing_context_is_incomplete(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and decide later whether timing closure is needed.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"goal": "Run reset smoke simulation only."},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                    },
                    "cross_domain": {
                        "simulation_to_timing_closure": {
                            "enabled": True,
                            "constraint_strategy": "simulation_guided_timing_analysis",
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertEqual(workflow["data"]["pending_user_input"]["input_type"], "workflow_execution_context")
        self.assertIn("design_intent.primary_clock", workflow["data"]["pending_user_input"]["missing_fields"])
        self.assertIn("design_intent.constraint_baseline", workflow["data"]["pending_user_input"]["missing_fields"])

    def test_simulation_cross_domain_blocks_on_functional_bug_evidence(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and only continue if timing-like evidence exists.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": ["functional_bug"],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "pure_functional_bug")

    def test_simulation_cross_domain_auto_executes_ila_debug_when_runtime_symptom_needs_hardware_corroboration(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and automatically confirm the runtime-only symptom on hardware.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_sim_to_ila_1",
                "hardware_context": {
                    "autonomous_hardware_debug_allowed": True,
                    "target_locked": True,
                    "hw_target_substring": "210512180081",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": [
                            "functional_fail_reproducible",
                            "hardware_corroboration_needed",
                            "runtime_only_symptom",
                        ],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ila_debug")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "simulation.functional_fail_reproducible")
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertIn("ila_debug", workflow["data"]["task_result"]["outputs"]["data"])

    def test_simulation_cross_domain_requires_confirmation_when_ila_follow_up_would_rebuild_debug_assets(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and prepare a hardware follow-up that would rebuild debug assets.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "hardware_context": {
                    "autonomous_hardware_debug_allowed": True,
                    "target_locked": True,
                    "hw_target_substring": "210512180081",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": ["timing_suspect", "runtime_only_symptom"],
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
                                    "runtime_symptom_summary": "Inspect the timing-like board symptom on hardware.",
                                    "reuse_existing_capture_config": True,
                                    "reuse_existing_ila_setup": False,
                                    "writes_debug_assets": True,
                                    "risk_level": "L2",
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ila_debug")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_simulation_cross_domain_waits_for_input_when_probe_mapping_is_missing(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and ask for probe mapping before hardware follow-up.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "hardware_context": {
                    "autonomous_hardware_debug_allowed": True,
                    "target_locked": True,
                    "hw_target_substring": "210512180081",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": ["functional_fail_reproducible", "hardware_corroboration_needed"],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertIn(
            "request_data.cross_domain.simulation_to_ila_debug.probe_mapping",
            workflow["data"]["pending_user_input"]["missing_fields"],
        )

    def test_simulation_cross_domain_blocks_when_evidence_is_purely_functional_and_not_hardware_related(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_run_simulation",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run simulation and only escalate to hardware when corroboration is actually needed.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "request_data": {
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "assertion_focus": ["functional_bug"],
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
                                    "probe_mapping": ["symptom->u_ila_0/probe0"],
                                    "runtime_symptom_summary": "Would observe the pulse on hardware.",
                                    "reuse_existing_capture_config": True,
                                    "reuse_existing_ila_setup": True,
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "pure_functional_bug")

    def test_ila_cross_domain_auto_executes_timing_closure_when_policy_and_context_allow(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and automatically follow with timing closure when timing-like runtime evidence appears.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_ila_to_timing_1",
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "device_part": "xc7z020",
                        "analysis_focus": ["timing_like_runtime_issue"],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "ila.timing_like_runtime_issue")
        self.assertEqual(workflow["data"]["domain_transition"]["clock_domain"], "sys_clk")
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertIn("timing_closure", workflow["data"]["task_result"]["outputs"]["data"])

        events_response = server.invoke("draft_get_workflow_events", {"workflow_id": response["workflow_id"]})
        event_types = [item["event_type"] for item in events_response["result"]["events"]]
        self.assertIn("transition_evaluated", event_types)
        self.assertIn("transition_selected", event_types)

    def test_ila_cross_domain_requires_confirmation_for_high_risk_timing_constraints(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and prepare a high-risk timing closure patch.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["timing_like_runtime_issue"],
                        "clock_domain": "sys_clk",
                        "path_group": "data_path",
                    },
                    "cross_domain": {
                        "ila_to_timing_closure": {
                            "enabled": True,
                            "constraint_strategy": "ila_guided_runtime_timing_analysis",
                            "candidate_constraints": [
                                "set_false_path -from [get_clocks sys_clk] -to [get_clocks aux_clk]"
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "timing_closure")
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_ila_cross_domain_waits_for_input_when_clock_mapping_is_missing(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and only continue to timing closure when mapping is available.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["timing_like_runtime_issue"],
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertEqual(workflow["data"]["pending_user_input"]["input_type"], "workflow_execution_context")
        self.assertIn("request_data.spec.clock_domain", workflow["data"]["pending_user_input"]["missing_fields"])

    def test_ila_cross_domain_blocks_on_functional_bug_evidence(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and continue only when the hardware trace looks timing-like.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "timing_goal": "Reach non-negative WNS on the primary clock.",
                    "primary_clock": "sys_clk",
                    "constraint_baseline": str(self.project_dir / "base_constraints.xdc"),
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["functional_bug"],
                        "clock_domain": "sys_clk",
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "pure_functional_bug")

    def test_ila_cross_domain_auto_executes_simulation_when_trace_is_replayable(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and automatically replay the captured behavior in simulation.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "session_id": "sess_ila_to_sim_1",
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["reproducible_behavior_trace"],
                    },
                    "cross_domain": {
                        "ila_to_simulation": {
                            "enabled": True,
                            "simulation_candidates": [
                                {
                                    "candidate_id": "sim_replay_1",
                                    "simulation_top": "tb_counter",
                                    "testbench_path_or_name": str(self.tb_path),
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "succeeded")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "auto_execute")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "ila.reproducible_behavior_trace")
        self.assertEqual(len(workflow["task_ids"]), 2)
        self.assertIn("simulation", workflow["data"]["task_result"]["outputs"]["data"])

    def test_ila_cross_domain_requires_confirmation_when_simulation_replay_writes_user_assets(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and prepare a replay that would write user-managed test assets.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["hardware_only_symptom"],
                    },
                    "cross_domain": {
                        "ila_to_simulation": {
                            "enabled": True,
                            "simulation_candidates": [
                                {
                                    "candidate_id": "sim_replay_2",
                                    "simulation_top": "tb_counter",
                                    "testbench_path_or_name": str(self.tb_path),
                                    "translation_mode": "rerun_existing_test",
                                    "capture_signal_map": ["counter_value->dut/count"],
                                    "expected_behavior_summary": "Replay the hardware-only pulse train.",
                                    "writes_user_assets": True,
                                    "risk_level": "L1",
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "simulation")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_ila_cross_domain_waits_for_input_when_simulation_mapping_is_missing(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and ask for replay mapping when simulation context is incomplete.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["reproducible_behavior_trace"],
                    },
                    "cross_domain": {
                        "ila_to_simulation": {
                            "enabled": True,
                            "simulation_candidates": [
                                {
                                    "simulation_top": "tb_counter",
                                    "testbench_path_or_name": str(self.tb_path),
                                    "translation_mode": "rerun_existing_test",
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertIn(
            "request_data.cross_domain.ila_to_simulation.capture_signal_map",
            workflow["data"]["pending_user_input"]["missing_fields"],
        )

    def test_ila_cross_domain_blocks_when_capture_cannot_be_translated_to_simulation(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_ila_debug",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run ILA debug and block simulation replay when the capture is not replayable.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "hw_server_url": "127.0.0.1:3121",
                        "hw_target_substring": "210512180081",
                        "analysis_focus": ["timing_like_runtime_issue"],
                    },
                    "cross_domain": {
                        "ila_to_simulation": {
                            "enabled": True,
                            "simulation_candidates": [
                                {
                                    "simulation_top": "tb_counter",
                                    "testbench_path_or_name": str(self.tb_path),
                                    "translation_mode": "rerun_existing_test",
                                    "capture_signal_map": ["counter_value->dut/count"],
                                    "expected_behavior_summary": "Replay the captured timing anomaly.",
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "ila_not_simulation_replayable")

    def test_timing_cross_domain_consumes_adapter_generated_design_ip_candidate_by_default(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Consume adapter-generated timing-to-IP follow-up candidates by default.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_ips": ["axi_pipe_stage"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_ip_candidates": ["axi_pipe_stage"],
                        "hotspot_scope": "ip",
                        "ai_managed_target": True,
                    },
                    "cross_domain": {
                        "timing_to_design_ip": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ip")
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "timing.localized_hotspot")
        self.assertEqual(workflow["data"]["domain_transition"]["hotspot_ip"], "axi_pipe_stage")
        self.assertEqual(workflow["data"]["domain_transition"]["candidate_source"], "adapter_generated")
        self.assertEqual(
            workflow["data"]["domain_transition"]["candidate_generation"]["status"],
            "generated",
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["candidate_summary"],
            "Scaffold an IP-local timing follow-up for hotspot axi_pipe_stage.",
        )
        self.assertTrue(workflow["data"]["domain_transition"]["managed_scope_proof"])
        self.assertIsNotNone(workflow["pending_confirmation"])

    def test_timing_cross_domain_requires_confirmation_for_high_risk_design_ip_change(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and require confirmation for a higher-risk IP change.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_ips": ["axi_pipe_stage"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_ip_candidates": ["axi_pipe_stage"],
                        "hotspot_scope": "ip",
                        "ai_managed_target": True,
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
                                    "description": "Switch to a deeper wrapper retiming stage that needs review.",
                                    "body_lines": ["assign data_out = data_in;"],
                                    "change_scope": "wrapper_only",
                                    "ai_managed": True,
                                    "risk_level": "L3",
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "ip")
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_timing_cross_domain_waits_for_input_when_hotspot_is_not_unique(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and ask for target clarification when multiple IPs are plausible.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_ip_candidates": ["axi_pipe_stage", "cdc_guard"],
                        "hotspot_scope": "ip",
                        "ai_managed_target": True,
                    },
                    "cross_domain": {
                        "timing_to_design_ip": {
                            "enabled": True,
                            "design_ip_candidates": [
                                {
                                    "target_ip": "axi_pipe_stage",
                                    "ip_name": "axi_pipe_stage",
                                    "module_name": "axi_pipe_stage",
                                    "description": "Retune axi_pipe_stage.",
                                    "body_lines": ["assign data_out = data_in;"],
                                    "change_scope": "wrapper_only",
                                    "ai_managed": True,
                                },
                                {
                                    "target_ip": "cdc_guard",
                                    "ip_name": "cdc_guard",
                                    "module_name": "cdc_guard",
                                    "description": "Retune cdc_guard.",
                                    "body_lines": ["assign data_out = data_in;"],
                                    "change_scope": "wrapper_only",
                                    "ai_managed": True,
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertIn("timing_hotspot_target", workflow["data"]["pending_user_input"]["missing_fields"])

    def test_timing_cross_domain_blocks_when_hotspot_scope_is_not_ip(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and block IP follow-up when the hotspot is not IP-scoped.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_ips": ["axi_pipe_stage"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_ip_candidates": ["axi_pipe_stage"],
                        "hotspot_scope": "constraint",
                        "ai_managed_target": True,
                    },
                    "cross_domain": {
                        "timing_to_design_ip": {
                            "enabled": True,
                            "design_ip_candidates": [
                                {
                                    "target_ip": "axi_pipe_stage",
                                    "ip_name": "axi_pipe_stage",
                                    "module_name": "axi_pipe_stage",
                                    "description": "Retune axi_pipe_stage.",
                                    "body_lines": ["assign data_out = data_in;"],
                                    "change_scope": "wrapper_only",
                                    "ai_managed": True,
                                }
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "timing_hotspot_not_ip_scoped")

    def test_timing_cross_domain_consumes_adapter_generated_design_block_design_candidate_by_default(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Consume adapter-generated timing-to-BD follow-up candidates by default.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_block_design_regions": ["axi_fabric_region"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_bd_candidates": ["axi_fabric_region"],
                        "hotspot_scope": "interconnect",
                        "ai_managed_target": True,
                    },
                    "cross_domain": {
                        "timing_to_design_block_design": {
                            "enabled": True,
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "block_design")
        self.assertEqual(workflow["latest_action_proposal"]["risk_level"], "L3")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertEqual(workflow["data"]["domain_transition"]["trigger_kind"], "timing.localized_hotspot")
        self.assertEqual(workflow["data"]["domain_transition"]["hotspot_bd_region"], "axi_fabric_region")
        self.assertEqual(workflow["data"]["domain_transition"]["candidate_source"], "adapter_generated")
        self.assertEqual(
            workflow["data"]["domain_transition"]["candidate_generation"]["status"],
            "generated",
        )
        self.assertEqual(
            workflow["data"]["domain_transition"]["candidate_summary"],
            "Scaffold a BD-local timing follow-up for hotspot region axi_fabric_region.",
        )
        self.assertTrue(workflow["data"]["domain_transition"]["managed_scope_proof"])
        self.assertIsNotNone(workflow["pending_confirmation"])

    def test_timing_cross_domain_requires_confirmation_for_high_risk_design_block_design_change(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and require confirmation for a higher-risk block design change.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_block_design_regions": ["clocking_region"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_bd_candidates": ["clocking_region"],
                        "hotspot_scope": "clocking",
                        "ai_managed_target": True,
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_confirmation")
        self.assertEqual(workflow["current_iteration_index"], 2)
        self.assertEqual(workflow["latest_action_proposal"]["target_domain"], "block_design")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_confirmation")
        self.assertIsNotNone(workflow["pending_confirmation"])
        self.assertEqual(len(workflow["task_ids"]), 1)

    def test_timing_cross_domain_waits_for_input_when_block_design_hotspot_is_not_unique(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and ask for target clarification when multiple BD regions are plausible.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_bd_candidates": ["axi_fabric_region", "clocking_region"],
                        "hotspot_scope": "interconnect",
                        "ai_managed_target": True,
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
                                },
                                {
                                    "target_bd_region": "clocking_region",
                                    "bd_name": "soc_bd",
                                    "ip_instances": [
                                        {
                                            "instance_name": "axi_gpio_0",
                                            "vlnv": "xilinx.com:ip:axi_gpio:2.0",
                                        }
                                    ],
                                    "change_scope": "internal_connection_or_param_only",
                                    "ai_managed": True,
                                },
                            ],
                        }
                    },
                },
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "waiting_for_input")
        self.assertEqual(workflow["current_iteration_index"], 1)
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "requires_user_input")
        self.assertIn("timing_hotspot_bd_region", workflow["data"]["pending_user_input"]["missing_fields"])

    def test_timing_cross_domain_blocks_when_hotspot_scope_is_not_block_design(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "draft_intent_execute_timing_closure",
            {
                "workspace_id": "ws_v2",
                "intent_summary": "Run timing closure and block block-design follow-up when the hotspot is not BD-scoped.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {
                    "ai_managed_block_design_regions": ["axi_fabric_region"],
                    "requested_risk_level": "L2",
                },
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "goal": "Reach non-negative WNS on the primary clock.",
                        "constraint_strategy": "localized_hotspot_analysis",
                        "candidate_constraints": [
                            "create_clock -name sys_clk -period 10.000 [get_ports clk]"
                        ],
                        "analysis_focus": ["localized_hotspot"],
                        "hotspot_bd_candidates": ["axi_fabric_region"],
                        "hotspot_scope": "ip",
                        "ai_managed_target": True,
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
            },
        )

        self.assertEqual(response["status"], "accepted")
        workflow = response["workflow"]
        self.assertEqual(workflow["state"], "blocked")
        self.assertEqual(workflow["data"]["domain_transition"]["disposition"], "blocked")
        self.assertEqual(workflow["data"]["blocked_reason"]["reason"], "timing_hotspot_not_block_design_scoped")


if __name__ == "__main__":
    unittest.main()

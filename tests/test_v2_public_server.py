from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.mcp import FpgaMcpV2DraftServer, FpgaMcpV2PublicServer
from fpga_mcp.orchestration import FileWorkflowStore, WorkflowExecutionBridge, WorkflowManager
from fpga_mcp.toolchain import DetectedToolchain, SupportedPlatform, VivadoV2Adapter

from tests.test_toolchain_v2_adapter import FakeVivadoV2Runner, _write_project
from tests.test_v2_draft_server import FakeSessionManager


class V2PublicServerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp_root = Path(__file__).resolve().parents[1] / ".tmp_tests"
        temp_root.mkdir(parents=True, exist_ok=True)
        self.root = temp_root / f"v2_public_server_{uuid4().hex[:8]}"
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
        extra_vivado = self.root / "2024.1" / "Vivado" / "bin"
        extra_vivado.mkdir(parents=True, exist_ok=True)
        (extra_vivado / "vivado.bat").write_text("@echo off\r\n", encoding="utf-8")
        self.toolchain = DetectedToolchain(
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path=str(self.root / "Vivado" / "2025.2"),
            executable_path=str(self.root / "Vivado" / "2025.2" / "bin" / "vivado.bat"),
            platform=SupportedPlatform.WINDOWS,
            capabilities=["project", "sources", "constraints", "build", "reports", "ip", "block_design", "simulation"],
        )
        self.toolchains = [
            self.toolchain,
            DetectedToolchain(
                toolchain_id="vivado_2020_2",
                tool_name="Vivado",
                version="2020.2",
                install_path=str(self.root / "Vivado" / "2020.2"),
                executable_path=str(self.root / "Vivado" / "2020.2" / "bin" / "vivado.bat"),
                platform=SupportedPlatform.WINDOWS,
                capabilities=["project", "sources", "constraints", "build", "reports", "ip", "block_design", "simulation"],
            ),
            DetectedToolchain(
                toolchain_id="vivado_2018_3",
                tool_name="Vivado",
                version="2018.3",
                install_path=str(self.root / "Vivado" / "2018.3"),
                executable_path=str(self.root / "Vivado" / "2018.3" / "bin" / "vivado.bat"),
                platform=SupportedPlatform.WINDOWS,
                capabilities=["project", "sources", "constraints", "build", "reports", "ip", "block_design", "simulation"],
            ),
        ]
        self.session_manager = FakeSessionManager()
        self.execution_bridge = WorkflowExecutionBridge(
            adapter=VivadoV2Adapter(runner=FakeVivadoV2Runner()),
            session_manager=self.session_manager,
            toolchain_registry={toolchain.toolchain_id: toolchain for toolchain in self.toolchains},
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def make_server(self) -> FpgaMcpV2PublicServer:
        return FpgaMcpV2PublicServer(
            workflow_manager=WorkflowManager(execution_bridge=self.execution_bridge)
        )

    def make_persistent_server(self, store: FileWorkflowStore) -> FpgaMcpV2PublicServer:
        return FpgaMcpV2PublicServer(
            workflow_manager=WorkflowManager(store=store, execution_bridge=self.execution_bridge)
        )

    def test_public_methods_are_frozen_and_isolated_from_v2_draft(self) -> None:
        public_server = self.make_server()
        draft_server = FpgaMcpV2DraftServer(workflow_manager=public_server.workflow_manager)

        public_methods = {item["name"] for item in public_server.list_methods()}
        draft_methods = {item["name"] for item in draft_server.list_methods()}

        self.assertEqual(
            public_methods,
            {
                "cancel_workflow",
                "confirm_workflow",
                "create_workflow",
                "design_block_design",
                "design_ip",
                "get_workflow",
                "get_workflow_events",
                "list_workflows",
                "reject_workflow",
                "run_simulation",
                "submit_workflow_input",
            },
        )
        self.assertTrue(all(item["stability"] == "public" for item in public_server.list_methods()))
        self.assertIn("get_workflow_events", public_methods)
        self.assertIn("draft_get_workflow_events", draft_methods)
        self.assertIn("draft_intent_execute_timing_closure", draft_methods)
        self.assertIn("draft_intent_execute_ila_debug", draft_methods)

    def test_create_workflow_returns_public_snapshot(self) -> None:
        server = self.make_server()

        response = server.invoke(
            "create_workflow",
            {
                "workspace_id": "ws_public",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"goal": "Create a frozen v2 public workflow shell."},
            },
        )

        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["stability"], "public")
        self.assertEqual(response["workflow"]["state"], "draft")
        self.assertIsNone(response["pending_confirmation"])
        self.assertIsNone(response["pending_user_input"])
        self.assertEqual(response["context"]["workspace_id"], "ws_public")

    def test_async_public_envelope_keeps_top_level_pending_confirmation_mirror(self) -> None:
        server = self.make_server()

        waiting = server.invoke(
            "design_ip",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Create a public confirmed IP.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "public_counter_ip",
                        "module_name": "public_counter",
                        "description": "Counts pulses after public confirmation.",
                    }
                },
            },
        )

        self.assertEqual(waiting["status"], "accepted")
        self.assertEqual(waiting["stability"], "public")
        self.assertEqual(waiting["workflow"]["state"], "waiting_for_confirmation")
        self.assertIsNotNone(waiting["pending_confirmation"])
        self.assertEqual(waiting["pending_confirmation"], waiting["workflow"]["pending_confirmation"])
        self.assertIsNone(waiting["pending_user_input"])

        confirmed = server.invoke("confirm_workflow", {"workflow_id": waiting["workflow_id"]})

        self.assertEqual(confirmed["status"], "ok")
        self.assertEqual(confirmed["stability"], "public")
        self.assertEqual(confirmed["workflow"]["state"], "succeeded")
        self.assertIsNone(confirmed["pending_confirmation"])
        self.assertTrue(confirmed["workflow"]["task_ids"])
        self.assertEqual(confirmed["context"]["project_path"], str(self.project_path.resolve(strict=False)))

    def test_public_envelope_keeps_top_level_pending_user_input_mirror(self) -> None:
        server = self.make_server()

        waiting = server.invoke(
            "run_simulation",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Run simulation but wait for execution input first.",
            },
        )

        self.assertEqual(waiting["status"], "accepted")
        self.assertEqual(waiting["workflow"]["state"], "waiting_for_input")
        self.assertIsNone(waiting["pending_confirmation"])
        self.assertIsNotNone(waiting["pending_user_input"])
        self.assertEqual(waiting["pending_user_input"]["status"], "requires_user_input")
        self.assertTrue(waiting["pending_user_input"]["toolchain_selection_required"])
        self.assertEqual(
            [item["toolchain_id"] for item in waiting["pending_user_input"]["candidate_toolchains"]],
            ["vivado_2025_2", "vivado_2020_2", "vivado_2018_3", "other_version_path"],
        )
        self.assertEqual(
            waiting["pending_user_input"]["custom_toolchain_fields"],
            ["toolchain_install_path", "toolchain_executable_path"],
        )

        resumed = server.invoke(
            "submit_workflow_input",
            {
                "workflow_id": waiting["workflow_id"],
                "provided_input": {
                    "project_path": str(self.project_path),
                    "toolchain_version": self.toolchain.version,
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "waveform": True,
                    },
                    "session_id": "sess_sim_public",
                },
            },
        )

        self.assertEqual(resumed["status"], "ok")
        self.assertEqual(resumed["stability"], "public")
        self.assertEqual(resumed["workflow"]["state"], "succeeded")
        self.assertIsNone(resumed["pending_user_input"])
        self.assertIsNone(resumed["workflow"]["data"]["pending_user_input"])

    def test_submit_workflow_input_can_register_custom_toolchain_path(self) -> None:
        server = self.make_server()

        waiting = server.invoke(
            "run_simulation",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Run simulation and register another Vivado version.",
            },
        )

        resumed = server.invoke(
            "submit_workflow_input",
            {
                "workflow_id": waiting["workflow_id"],
                "provided_input": {
                    "project_path": str(self.project_path),
                    "toolchain_id": "other_version_path",
                    "toolchain_install_path": str(self.root / "2024.1" / "Vivado" / "bin"),
                    "spec": {
                        "simulation_top": "tb_counter",
                        "testbench_path_or_name": str(self.tb_path),
                        "runtime": "200ns",
                        "waveform": True,
                    },
                    "session_id": "sess_sim_public_custom",
                },
            },
        )

        self.assertEqual(resumed["status"], "ok")
        self.assertEqual(resumed["workflow"]["state"], "succeeded")
        self.assertEqual(resumed["context"]["toolchain_id"], "vivado_2024_1")

    def test_list_workflows_uses_public_result_envelope(self) -> None:
        server = self.make_server()

        server.invoke(
            "create_workflow",
            {
                "workspace_id": "ws_public",
                "project_path": str(self.project_path),
            },
        )
        listed = server.invoke("list_workflows", {"workspace_id": "ws_public"})

        self.assertEqual(listed["status"], "ok")
        self.assertEqual(listed["stability"], "public")
        self.assertIn("result", listed)
        self.assertEqual(len(listed["result"]["workflows"]), 1)

    def test_public_errors_are_structured(self) -> None:
        server = self.make_server()

        invalid = server.invoke("create_workflow", {})
        missing = server.invoke("missing_public_method", {})

        self.assertEqual(invalid["status"], "error")
        self.assertEqual(invalid["stability"], "public")
        self.assertEqual(invalid["error"]["category"], "validation_error")
        self.assertEqual(missing["status"], "error")
        self.assertEqual(missing["error"]["code"], "METHOD_NOT_FOUND")

    def test_get_workflow_events_returns_public_projection_with_cursor_paging(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "run_simulation",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Expose a public workflow timeline that pauses for user input.",
            },
        )
        workflow_id = waiting["workflow_id"]

        first = server.invoke("get_workflow_events", {"workflow_id": workflow_id, "limit": 2})

        self.assertEqual(first["status"], "ok")
        self.assertEqual(first["stability"], "public")
        self.assertEqual(first["result"]["workflow_id"], workflow_id)
        self.assertEqual(first["result"]["page_info"]["limit"], 2)
        self.assertEqual(first["result"]["page_info"]["returned"], 2)
        self.assertTrue(first["result"]["page_info"]["has_more"])
        self.assertIsNotNone(first["result"]["page_info"]["next_cursor"])
        self.assertEqual(
            [event["sequence"] for event in first["result"]["events"]],
            [1, 2],
        )

        second = server.invoke(
            "get_workflow_events",
            {
                "workflow_id": workflow_id,
                "cursor": first["result"]["page_info"]["next_cursor"],
                "limit": 2,
            },
        )
        self.assertEqual(second["status"], "ok")
        self.assertEqual(
            [event["sequence"] for event in second["result"]["events"]],
            [3, 4],
        )

        event = second["result"]["events"][0]
        self.assertEqual(
            set(event.keys()),
            {
                "event_id",
                "workflow_id",
                "sequence",
                "timestamp",
                "event_type",
                "workflow_state",
                "iteration_id",
                "task_id",
                "summary",
                "refs",
                "details",
                "extensions",
            },
        )
        self.assertEqual(
            set(event["refs"].keys()),
            {
                "parameter_inference_ref",
                "action_proposal_ref",
                "confirmation_id",
                "delta_refs",
                "evidence_refs",
            },
        )
        self.assertEqual(
            set(event["details"].keys()),
            {
                "target_domain",
                "control_action",
                "visible_steps",
                "missing_inputs",
                "blocked_reason_code",
            },
        )
        self.assertNotIn("data", event)
        self.assertNotIn("action_proposal", event)
        self.assertNotIn("confirmation_request", event)
        self.assertNotIn("parameter_inference_result", event)

        all_events = [*first["result"]["events"], *second["result"]["events"]]
        page = second
        while page["result"]["page_info"]["has_more"]:
            page = server.invoke(
                "get_workflow_events",
                {
                    "workflow_id": workflow_id,
                    "cursor": page["result"]["page_info"]["next_cursor"],
                    "limit": 2,
                },
            )
            all_events.extend(page["result"]["events"])
        requires_input = next(
            item for item in all_events if item["event_type"] == "requires_user_input"
        )
        self.assertEqual(requires_input["details"]["missing_inputs"], ["project_path", "toolchain", "spec"])
        self.assertEqual(requires_input["details"]["target_domain"], "simulation")
        self.assertTrue(requires_input["event_id"].startswith(f"{workflow_id}:evt:"))
        self.assertFalse(page["result"]["page_info"]["has_more"])
        self.assertIsNone(page["result"]["page_info"]["next_cursor"])

    def test_get_workflow_events_rejects_invalid_cursor_and_limit(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "run_simulation",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Create a workflow timeline for pagination validation.",
            },
        )

        invalid_limit = server.invoke(
            "get_workflow_events",
            {"workflow_id": waiting["workflow_id"], "limit": 201},
        )
        invalid_cursor = server.invoke(
            "get_workflow_events",
            {"workflow_id": waiting["workflow_id"], "cursor": "not-a-valid-cursor"},
        )

        self.assertEqual(invalid_limit["status"], "error")
        self.assertEqual(invalid_limit["error"]["code"], "INVALID_PARAMS")
        self.assertEqual(invalid_cursor["status"], "error")
        self.assertEqual(invalid_cursor["error"]["code"], "INVALID_CURSOR")

    def test_get_workflow_events_uses_confirmation_projection_without_internal_payload_leak(self) -> None:
        server = self.make_server()
        waiting = server.invoke(
            "design_ip",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Require confirmation before public IP execution.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "events_counter_ip",
                        "module_name": "events_counter",
                        "description": "Use workflow events to inspect public confirmation projection.",
                    }
                },
            },
        )
        events = server.invoke("get_workflow_events", {"workflow_id": waiting["workflow_id"]})
        requires_confirmation = next(
            item for item in events["result"]["events"] if item["event_type"] == "requires_confirmation"
        )

        self.assertIsNotNone(requires_confirmation["refs"]["action_proposal_ref"])
        self.assertIsNotNone(requires_confirmation["refs"]["confirmation_id"])
        self.assertEqual(requires_confirmation["details"]["target_domain"], "ip")
        self.assertIsNone(requires_confirmation["details"]["control_action"])
        self.assertEqual(requires_confirmation["details"]["missing_inputs"], [])
        self.assertEqual(requires_confirmation["details"]["blocked_reason_code"], None)
        self.assertEqual(requires_confirmation["extensions"], {})

    def test_public_surface_smoke_matches_frozen_doc(self) -> None:
        server = self.make_server()
        doc_text = (Path(__file__).resolve().parents[1] / "docs" / "mcp" / "V2_PUBLIC_API.md").read_text(
            encoding="utf-8"
        )
        public_methods = {item["name"] for item in server.list_methods()}

        self.assertEqual(len(public_methods), 11)
        self.assertIn("get_workflow_events", public_methods)
        self.assertNotIn("draft_intent_execute_timing_closure", public_methods)
        self.assertNotIn("draft_intent_execute_ila_debug", public_methods)
        for method_name in public_methods:
            self.assertIn(f"`{method_name}`", doc_text)
        self.assertIn("`get_workflow` = current snapshot", doc_text)
        self.assertIn("`get_workflow_events` = ordered public timeline", doc_text)
        self.assertIn("Default `limit=100`", doc_text)
        self.assertIn("Max `limit=200`", doc_text)
        self.assertIn("cursor", doc_text)
        self.assertIn("`draft_intent_execute_timing_closure`", doc_text)
        self.assertIn("`draft_intent_execute_ila_debug`", doc_text)

        confirmed = server.invoke(
            "design_ip",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Smoke test confirmed IP flow.",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"requested_risk_level": "L3"},
                "risk_policy": {"auto_execute_max_level": "L2"},
                "request_data": {
                    "spec": {
                        "ip_name": "smoke_counter_ip",
                        "module_name": "smoke_counter",
                        "description": "Smoke path requiring confirmation.",
                    }
                },
            },
        )
        self.assertEqual(confirmed["status"], "accepted")
        self.assertIsNotNone(confirmed["pending_confirmation"])

        waiting_input = server.invoke(
            "run_simulation",
            {
                "workspace_id": "ws_public",
                "intent_summary": "Smoke test input-recovery flow.",
            },
        )
        self.assertEqual(waiting_input["status"], "accepted")
        self.assertIsNotNone(waiting_input["pending_user_input"])

        events = server.invoke("get_workflow_events", {"workflow_id": waiting_input["workflow_id"]})
        self.assertEqual(events["status"], "ok")
        self.assertEqual(events["stability"], "public")

    def test_public_server_reads_persisted_workflows_after_restart(self) -> None:
        store = FileWorkflowStore(self.root / "workflow_store")
        first_server = self.make_persistent_server(store)

        created = first_server.invoke(
            "create_workflow",
            {
                "workspace_id": "ws_public_persist",
                "project_path": str(self.project_path),
                "toolchain_id": self.toolchain.toolchain_id,
                "design_intent": {"goal": "Persist public workflow snapshot."},
            },
        )
        workflow_id = created["workflow_id"]
        second_server = self.make_persistent_server(store)

        fetched = second_server.invoke("get_workflow", {"workflow_id": workflow_id})
        listed = second_server.invoke("list_workflows", {"workspace_id": "ws_public_persist"})

        self.assertEqual(fetched["status"], "ok")
        self.assertEqual(fetched["workflow"]["workflow_id"], workflow_id)
        self.assertEqual(fetched["context"]["project_path"], str(self.project_path.resolve(strict=False)))
        self.assertEqual(len(listed["result"]["workflows"]), 1)


if __name__ == "__main__":
    unittest.main()

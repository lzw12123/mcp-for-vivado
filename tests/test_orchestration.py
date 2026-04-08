from __future__ import annotations

import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.orchestration import InMemoryTaskManager, Orchestrator, TaskState, TaskType, ToolchainCandidate
from fpga_mcp.session import CallableVivadoGuiDriver, InMemoryVivadoSessionManager, NoopVivadoGuiLauncher
from fpga_mcp.toolchain.models import CommandExecution


def _write_project(project_path: Path, *, part: str, top: str | None, sources: list[str], constraints: list[str]) -> None:
    project_dir = project_path.parent
    root = ET.Element("Project")
    options = ET.SubElement(root, "Options")
    ET.SubElement(options, "Option", Name="Part", Val=part)
    if top:
        ET.SubElement(options, "Option", Name="TopModule", Val=top)

    filesets = ET.SubElement(root, "FileSets")
    sources_set = ET.SubElement(filesets, "FileSet", Name="sources_1")
    constraints_set = ET.SubElement(filesets, "FileSet", Name="constrs_1")

    for source in sources:
        rel = Path(source).resolve(strict=False).as_posix().replace(project_dir.as_posix(), "$PPRDIR")
        ET.SubElement(sources_set, "File", Path=rel)
    for constraint in constraints:
        rel = Path(constraint).resolve(strict=False).as_posix().replace(project_dir.as_posix(), "$PPRDIR")
        ET.SubElement(constraints_set, "File", Path=rel)

    project_dir.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(project_path, encoding="utf-8", xml_declaration=True)


class FakeSessionRunner:
    def run(self, action) -> CommandExecution:
        context = action.context
        project_path = Path(context.get("project_path", "")) if context.get("project_path") else None

        if action.operation in {"open_project", "close_project"}:
            return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")

        if action.operation in {"add_sources", "add_constraints", "remove_project_reference"} and project_path is not None:
            current_tree = ET.parse(project_path)
            current_root = current_tree.getroot()
            current_sources, current_constraints = [], []
            for fileset in current_root.iter("FileSet"):
                name = fileset.attrib["Name"]
                for file_element in list(fileset):
                    raw_path = file_element.attrib["Path"].replace("$PPRDIR", project_path.parent.as_posix())
                    resolved = str(Path(raw_path).resolve(strict=False))
                    if name == "sources_1":
                        current_sources.append(resolved)
                    else:
                        current_constraints.append(resolved)

            new_paths = [str(Path(path).resolve(strict=False)) for path in context["paths"]]
            if action.operation == "add_sources":
                current_sources = sorted(set(current_sources + new_paths))
            elif action.operation == "add_constraints":
                current_constraints = sorted(set(current_constraints + new_paths))
            else:
                current_sources = [path for path in current_sources if path not in new_paths]
                current_constraints = [path for path in current_constraints if path not in new_paths]

            summary_top = None
            part = "xc7z020clg400-1"
            for option in current_root.iter("Option"):
                if option.attrib.get("Name") == "TopModule":
                    summary_top = option.attrib.get("Val")
                if option.attrib.get("Name") == "Part":
                    part = option.attrib["Val"]

            _write_project(
                project_path,
                part=part,
                top=summary_top,
                sources=current_sources,
                constraints=current_constraints,
            )
            return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")

        if action.operation == "configure_debug_ila":
            return CommandExecution(
                success=True,
                return_code=0,
                stdout="\n".join(
                    [
                        "FPGA_MCP_ILA_PROBE:led0",
                        "FPGA_MCP_ILA_PROBE:led1",
                        "FPGA_MCP_ILA_PROBE:led2",
                        "FPGA_MCP_CONFIGURE_DEBUG_ILA_DONE",
                    ]
                ),
                stderr="",
            )

        if action.operation in {"run_synthesis", "run_implementation", "generate_bitstream"}:
            for report_path in context["report_paths"]:
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                if report.name == "timing_summary.rpt":
                    report.write_text(
                        "WNS(ns): 0.217\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
                        encoding="utf-8",
                    )
                elif report.name == "utilization_summary.rpt":
                    report.write_text(
                        "| Slice LUTs | 120 | 53200 | 0.23 |\n| Slice Registers | 240 | 106400 | 0.23 |\n",
                        encoding="utf-8",
                    )
                else:
                    report.write_text("Run completed\n", encoding="utf-8")
            for artifact_path in context.get("artifact_paths", []):
                artifact = Path(artifact_path)
                artifact.parent.mkdir(parents=True, exist_ok=True)
                artifact.write_text("BIT\n", encoding="utf-8")
                if artifact.suffix == ".bit":
                    artifact.with_suffix(".ltx").write_text("LTX\n", encoding="utf-8")
            return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")

        if action.operation == "program_hardware_device":
            return CommandExecution(
                success=True,
                return_code=0,
                stdout="\n".join(
                    [
                        "FPGA_MCP_HW_TARGET:xilinx_tcf/Digilent/210203xxxxx",
                        "FPGA_MCP_HW_DEVICE:xc7z020clg400-1",
                        "FPGA_MCP_HW_ILA_COUNT:1",
                        "FPGA_MCP_HW_ILA:u_ila_leds",
                        "FPGA_MCP_PROGRAM_HARDWARE_DEVICE_DONE",
                    ]
                ),
                stderr="",
            )

        if action.operation == "probe_hardware_device":
            return CommandExecution(
                success=True,
                return_code=0,
                stdout="\n".join(
                    [
                        "FPGA_MCP_HW_TARGET:xilinx_tcf/Digilent/210203xxxxx",
                        "FPGA_MCP_HW_DEVICE:xc7z020clg400-1",
                        "FPGA_MCP_PROGRAM_FILE:D:/repo/demo/demo.bit",
                        "FPGA_MCP_PROBES_FILE:",
                        "FPGA_MCP_HW_ILA_COUNT:1",
                        "FPGA_MCP_HW_ILA:u_ila_leds",
                        "FPGA_MCP_PROBE_HARDWARE_DEVICE_DONE",
                    ]
                ),
                stderr="",
            )

        return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")


class OrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base_tmp = Path(__file__).resolve().parents[1] / ".tmp_tests"
        self.base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = self.base_tmp / f"orch_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.project_path = self.root / "demo" / "top.xpr"
        self.source_path = self.root / "rtl" / "top.v"
        self.source_path.parent.mkdir(parents=True, exist_ok=True)
        self.source_path.write_text(
            "\n".join(
                [
                    "module top(",
                    "    input wire clk,",
                    "    output wire led0,",
                    "    output wire led1,",
                    "    output wire led2",
                    ");",
                    "assign led0 = clk;",
                    "assign led1 = clk;",
                    "assign led2 = clk;",
                    "endmodule",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        _write_project(self.project_path, part="xc7z020clg400-1", top="top", sources=[str(self.source_path)], constraints=[])
        self.constraint_path = self.root / "constraints" / "top.xdc"
        self.constraint_path.parent.mkdir(parents=True, exist_ok=True)
        self.constraint_path.write_text("create_clock -period 10 [get_ports clk]\n", encoding="utf-8")

        self.toolchains = [
            ToolchainCandidate(
                toolchain_id="vivado_2025_2",
                tool_name="Vivado",
                version="2025.2",
                install_path="C:/Xilinx/Vivado/2025.2",
                executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
                platform="windows",
                capabilities=["L1", "L2", "L3"],
            )
        ]

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def make_orchestrator(self, *, gui_callback=None) -> Orchestrator:
        session_manager = InMemoryVivadoSessionManager(
            launcher=NoopVivadoGuiLauncher(),
            driver=CallableVivadoGuiDriver(gui_callback or (lambda *_args, **_kwargs: True)),
        )
        return Orchestrator(
            available_toolchains=self.toolchains,
            session_manager=session_manager,
            session_runner_factory=lambda _session: FakeSessionRunner(),
        )

    def test_open_project_requires_user_input_without_binding(self) -> None:
        orchestrator = self.make_orchestrator()
        response = orchestrator.open_project("ws_demo", str(self.project_path))
        self.assertEqual(response.status, "requires_user_input")
        self.assertEqual(response.input_type, "toolchain_selection")
        self.assertEqual(response.workspace_id, "ws_demo")
        self.assertEqual(response.candidate_toolchains[0]["toolchain_id"], "vivado_2025_2")

    def test_open_project_completes_successfully_after_binding(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        task_id = orchestrator.open_project("ws_demo", str(self.project_path))

        task = orchestrator.task_manager.get_task(task_id)
        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(task.state, TaskState.SUCCEEDED)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["visible_step_status"]["step"], "project_opened")
        self.assertEqual(result["outputs"]["session_id"], orchestrator.get_session_snapshot("ws_demo")["session_id"])

    def test_binding_then_replay_original_request_succeeds(self) -> None:
        orchestrator = self.make_orchestrator()
        first_response = orchestrator.run_synthesis("ws_demo")
        self.assertEqual(first_response.status, "requires_user_input")

        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        replay_task_id = orchestrator.run_synthesis("ws_demo")
        replay_result = orchestrator.task_manager.get_result(replay_task_id)

        self.assertEqual(replay_result["state"], "succeeded")
        self.assertEqual(replay_result["task_type"], "run_synthesis")

    def test_invalid_binding_scope_returns_validation_error(self) -> None:
        orchestrator = self.make_orchestrator()
        result = orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2", scope="invalid")
        self.assertEqual(result.category.value, "validation_error")
        self.assertEqual(result.code, "INVALID_BINDING_SCOPE")

    def test_binding_loss_returns_binding_error(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.available_toolchains.clear()

        task_id = orchestrator.open_project("ws_demo", str(self.project_path))
        result = orchestrator.task_manager.get_result(task_id)

        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["error"]["category"], "binding_error")
        self.assertEqual(result["error"]["failed_stage"], "binding_resolution")

    def test_session_reuse_keeps_single_workspace_session(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")

        open_task = orchestrator.open_project("ws_demo", str(self.project_path))
        synth_task = orchestrator.run_synthesis("ws_demo")

        open_result = orchestrator.task_manager.get_result(open_task)
        synth_result = orchestrator.task_manager.get_result(synth_task)
        self.assertEqual(open_result["outputs"]["session_id"], synth_result["outputs"]["session_id"])
        snapshot = orchestrator.get_session_snapshot("ws_demo")
        self.assertEqual(snapshot["state"], "ready")

    def test_visible_step_flows_cover_v1_mandatory_steps(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        source_task = orchestrator.add_sources("ws_demo", [str(self.source_path)])
        constraint_task = orchestrator.add_constraints("ws_demo", [str(self.constraint_path)])
        impl_task = orchestrator.run_implementation("ws_demo")
        timing_task = orchestrator.read_timing_summary("ws_demo")

        self.assertEqual(
            orchestrator.task_manager.get_result(source_task)["visible_step_status"]["step"],
            "sources_updated",
        )
        self.assertEqual(
            orchestrator.task_manager.get_result(constraint_task)["visible_step_status"]["step"],
            "constraints_updated",
        )
        self.assertEqual(
            orchestrator.task_manager.get_result(impl_task)["visible_step_status"]["step"],
            "implementation_completed",
        )
        bitstream_task = orchestrator.generate_bitstream("ws_demo")
        self.assertEqual(
            orchestrator.task_manager.get_result(bitstream_task)["visible_step_status"]["step"],
            "bitstream_completed",
        )
        self.assertEqual(
            orchestrator.task_manager.get_result(timing_task)["visible_step_status"]["step"],
            "timing_report_opened",
        )

    def test_timing_summary_becomes_partial_success_when_gui_sync_fails(self) -> None:
        orchestrator = self.make_orchestrator(gui_callback=lambda *_args, **_kwargs: False)
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        orchestrator.run_implementation("ws_demo")
        task_id = orchestrator.read_timing_summary("ws_demo")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "partial_success")
        self.assertEqual(result["warnings"][0]["category"], "visibility_error")

    def test_read_utilization_summary_returns_structured_outputs_without_new_visible_step(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        orchestrator.run_implementation("ws_demo")
        task_id = orchestrator.read_utilization_summary("ws_demo")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["task_type"], "read_utilization_summary")
        self.assertIsNone(result["visible_step_status"])
        self.assertIn("resources", result["outputs"]["data"])
        self.assertIn("lut", result["outputs"]["data"]["resources"])

    def test_generate_bitstream_completes_with_bitstream_visible_step(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        task_id = orchestrator.generate_bitstream("ws_demo")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["visible_step_status"]["step"], "bitstream_completed")
        self.assertTrue(result["outputs"]["artifact_paths"][0].endswith(".bit"))

    def test_configure_debug_ila_restores_project_view(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))

        task_id = orchestrator.configure_debug_ila(
            "ws_demo",
            clock_port="clk",
            probe_ports=["led0", "led1", "led2"],
        )

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["task_type"], "configure_debug_ila")
        self.assertEqual(result["visible_step_status"]["step"], "project_opened")
        self.assertEqual(result["outputs"]["data"]["probe_ports"], ["led0", "led1", "led2"])

    def test_download_bitstream_uses_default_bitstream_path_and_returns_hw_data(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        orchestrator.generate_bitstream("ws_demo")
        task_id = orchestrator.download_bitstream("ws_demo", hw_server_url="127.0.0.1:3121")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["task_type"], "download_bitstream")
        self.assertEqual(result["visible_step_status"]["step"], "project_opened")
        self.assertEqual(result["outputs"]["data"]["device_part"], "xc7z020clg400-1")
        self.assertTrue(result["outputs"]["data"]["ltx_path"].endswith(".ltx"))
        self.assertTrue(result["outputs"]["data"]["bitstream_path"].endswith(".bit"))

    def test_probe_hardware_returns_programming_visibility(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        task_id = orchestrator.probe_hardware("ws_demo", hw_server_url="127.0.0.1:3121")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["task_type"], "probe_hardware")
        self.assertEqual(result["outputs"]["data"]["device_part"], "xc7z020clg400-1")
        self.assertEqual(result["outputs"]["data"]["program_file"], "D:/repo/demo/demo.bit")

    def test_capture_ila_opens_hardware_capture_view(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        orchestrator.open_project("ws_demo", str(self.project_path))
        task_id = orchestrator.capture_ila("ws_demo", hw_server_url="127.0.0.1:3121")

        result = orchestrator.task_manager.get_result(task_id)
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(result["task_type"], "capture_ila")
        self.assertEqual(result["visible_step_status"]["step"], "ila_capture_opened")
        self.assertEqual(result["outputs"]["data"]["selected_hw_ila"], "u_ila_leds")
        self.assertTrue(result["outputs"]["data"]["capture_uploaded"])

    def test_v1_runtime_code_does_not_expose_resume_with_selection(self) -> None:
        runtime_files = [
            Path(__file__).resolve().parents[1] / "src" / "fpga_mcp" / "orchestration" / "orchestrator.py",
            Path(__file__).resolve().parents[1] / "src" / "fpga_mcp" / "mcp" / "server.py",
            Path(__file__).resolve().parents[1] / "src" / "fpga_mcp" / "orchestration" / "models.py",
        ]
        for file_path in runtime_files:
            self.assertNotIn("resume_with_selection", file_path.read_text(encoding="utf-8"))

    def test_frozen_boundary_close_project_cancel_task_and_remove_project_reference(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        open_task_id = orchestrator.open_project("ws_demo", str(self.project_path))
        task_count_before = len(orchestrator.list_tasks())

        close_response = orchestrator.close_project("ws_demo")
        self.assertEqual(close_response["workspace_id"], "ws_demo")
        self.assertNotIn("task_id", close_response)
        self.assertEqual(orchestrator.get_or_create_workspace("ws_demo").active_project_path, None)

        queued_task = orchestrator.task_manager.create_task("ws_demo", TaskType.RUN_SYNTHESIS)
        cancel_response = orchestrator.cancel_task(queued_task.task_id)
        self.assertEqual(cancel_response["task_id"], queued_task.task_id)
        self.assertEqual(cancel_response["state"], "canceled")
        self.assertEqual(len(orchestrator.list_tasks()), task_count_before + 1)

        orchestrator.open_project("ws_demo", str(self.project_path))
        remove_task_id = orchestrator.remove_project_reference("ws_demo", [str(self.source_path)])
        remove_result = orchestrator.task_manager.get_result(remove_task_id)
        self.assertEqual(remove_result["task_type"], "remove_project_reference")
        self.assertIn(remove_result["state"], {"succeeded", "partial_success"})

    def test_close_project_without_active_project_is_idempotent(self) -> None:
        orchestrator = self.make_orchestrator()
        response = orchestrator.close_project("ws_demo")

        self.assertEqual(response["workspace_id"], "ws_demo")
        self.assertEqual(response["closed_project_path"], None)
        self.assertEqual(response["warnings"], [])
        self.assertIn("No active project", response["summary"])

    def test_state_stage_and_visible_step_are_separated(self) -> None:
        orchestrator = self.make_orchestrator()
        orchestrator.set_toolchain_binding("ws_demo", "vivado_2025_2")
        task_id = orchestrator.open_project("ws_demo", str(self.project_path))

        task = orchestrator.task_manager.get_task(task_id)
        progress = orchestrator.task_manager.list_progress(task_id)
        visible_events = orchestrator.task_manager.list_visible_events(task_id)
        result = orchestrator.task_manager.get_result(task_id)

        running_events = [event for event in progress if event["state"] == "running"]
        self.assertTrue(any(event["stage"] == "binding_resolution" and event["visible_step"] is None for event in running_events))
        self.assertEqual(task.state, TaskState.SUCCEEDED)
        self.assertEqual(task.stage.value, "result_finalize")
        self.assertEqual(result["visible_step_status"]["step"], "project_opened")
        self.assertEqual(visible_events[-1]["visible_step"], "project_opened")
        self.assertNotEqual(result["stage"], result["visible_step_status"]["step"])

    def test_stage_f_status_coverage_samples_exist(self) -> None:
        orchestrator = self.make_orchestrator(gui_callback=lambda *_args, **_kwargs: False)

        requires_input = orchestrator.open_project("ws_input", str(self.project_path))
        self.assertEqual(requires_input.status, "requires_user_input")

        invalid_binding = orchestrator.set_toolchain_binding("ws_invalid", "vivado_2025_2", scope="invalid")
        self.assertEqual(invalid_binding.category.value, "validation_error")

        orchestrator.set_toolchain_binding("ws_partial", "vivado_2025_2")
        partial_task = orchestrator.open_project("ws_partial", str(self.project_path))
        self.assertEqual(orchestrator.task_manager.get_result(partial_task)["state"], "partial_success")

        queued_task = orchestrator.task_manager.create_task("ws_partial", TaskType.RUN_SYNTHESIS)
        cancel_state = orchestrator.cancel_task(queued_task.task_id)
        self.assertEqual(cancel_state["state"], "canceled")

        success_orchestrator = self.make_orchestrator()
        success_orchestrator.set_toolchain_binding("ws_success", "vivado_2025_2")
        success_task = success_orchestrator.open_project("ws_success", str(self.project_path))
        self.assertEqual(success_orchestrator.task_manager.get_result(success_task)["state"], "succeeded")

        failure_orchestrator = self.make_orchestrator()
        failure_orchestrator.set_toolchain_binding("ws_fail", "vivado_2025_2")
        failure_orchestrator.available_toolchains.clear()
        failed_task = failure_orchestrator.open_project("ws_fail", str(self.project_path))
        self.assertEqual(failure_orchestrator.task_manager.get_result(failed_task)["state"], "failed")

    def test_cancel_queued_task_marks_task_canceled(self) -> None:
        task_manager = InMemoryTaskManager()
        task = task_manager.create_task("ws_demo", TaskType.RUN_SYNTHESIS)
        task_manager.request_cancel(task.task_id)

        self.assertEqual(task_manager.get_task(task.task_id).state, TaskState.CANCELED)


if __name__ == "__main__":
    unittest.main()

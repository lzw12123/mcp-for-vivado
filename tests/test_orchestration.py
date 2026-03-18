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

        if action.operation in {"run_synthesis", "run_implementation"}:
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
            return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")

        return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")


class OrchestrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base_tmp = Path(__file__).resolve().parents[1] / ".tmp_tests"
        self.base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = self.base_tmp / f"orch_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.project_path = self.root / "demo" / "top.xpr"
        _write_project(self.project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        self.source_path = self.root / "rtl" / "top.v"
        self.source_path.parent.mkdir(parents=True, exist_ok=True)
        self.source_path.write_text("module top; endmodule\n", encoding="utf-8")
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

    def test_cancel_queued_task_marks_task_canceled(self) -> None:
        task_manager = InMemoryTaskManager()
        task = task_manager.create_task("ws_demo", TaskType.RUN_SYNTHESIS)
        task_manager.request_cancel(task.task_id)

        self.assertEqual(task_manager.get_task(task.task_id).state, TaskState.CANCELED)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
import shutil
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.orchestration.models import ErrorCategory
from fpga_mcp.orchestration.models import TaskStage
from fpga_mcp.toolchain import (
    DetectedToolchain,
    SupportedPlatform,
    VivadoAdapter,
    VivadoCommandBuilder,
    VivadoExecutionMode,
    VivadoToolchainDiscovery,
    map_native_error,
)
from fpga_mcp.toolchain.report_parser import VivadoReportParser
from fpga_mcp.toolchain.models import CommandExecution, PreparedVivadoAction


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


class FakeVivadoRunner:
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        context = action.context
        project_path = Path(context.get("project_path", "")) if context.get("project_path") else None

        if action.operation == "create_project" and project_path is not None:
            _write_project(
                project_path,
                part=str(context["part_or_board"]),
                top=context.get("top"),
                sources=[],
                constraints=[],
            )
        elif action.operation in {"add_sources", "add_constraints", "remove_project_reference"} and project_path is not None:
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
            for option in current_root.iter("Option"):
                if option.attrib.get("Name") == "TopModule":
                    summary_top = option.attrib.get("Val")
            _write_project(
                project_path,
                part=next(option.attrib["Val"] for option in current_root.iter("Option") if option.attrib.get("Name") == "Part"),
                top=summary_top,
                sources=current_sources,
                constraints=current_constraints,
            )
        elif action.operation in {"run_synthesis", "run_implementation"}:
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
                        "| Slice LUTs | 120 | 53200 | 0.23 |\n| Slice Registers | 240 | 106400 | 0.23 |\n| DSP | 4 | 220 | 1.81 |\n",
                        encoding="utf-8",
                    )
                else:
                    report.write_text("Run completed\n", encoding="utf-8")
        elif action.operation == "generate_bitstream":
            for report_path in context["report_paths"]:
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("Bitstream run completed\n", encoding="utf-8")
            for artifact_path in context["artifact_paths"]:
                artifact = Path(artifact_path)
                artifact.parent.mkdir(parents=True, exist_ok=True)
                artifact.write_text("BITSTREAM", encoding="utf-8")

        return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")


class FailingGuiCompletionRunner:
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        if action.command and action.command.log_path:
            log_path = Path(action.command.log_path)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text(
                f"FPGA_MCP_{action.operation.upper()}_DONE\n",
                encoding="utf-8",
            )
        return CommandExecution(success=False, return_code=1, stdout="", stderr="")


class FailingGuiFreshBuildRunner:
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        runme_log = None
        success_artifacts = action.context.get("success_artifacts", [])
        if action.context.get("report_paths"):
            maybe_log = action.context["report_paths"][0]
            if isinstance(maybe_log, str):
                runme_log = Path(maybe_log)
        if runme_log is not None:
            runme_log.parent.mkdir(parents=True, exist_ok=True)
            if action.operation == "run_synthesis":
                runme_log.write_text("synth_design completed successfully\n", encoding="utf-8")
            elif action.operation == "run_implementation":
                runme_log.write_text("route_design completed successfully\n", encoding="utf-8")
            else:
                runme_log.write_text("write_bitstream completed successfully\n", encoding="utf-8")
        for artifact in success_artifacts:
            if isinstance(artifact, str):
                artifact_path = Path(artifact)
                artifact_path.parent.mkdir(parents=True, exist_ok=True)
                artifact_path.write_text("fresh\n", encoding="utf-8")
        return CommandExecution(success=False, return_code=1, stdout="", stderr="")


class ToolchainAdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base_tmp = Path(__file__).resolve().parents[1] / ".tmp_tests"
        self.base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = self.base_tmp / f"case_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.toolchain = DetectedToolchain(
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path=str(self.root / "Vivado" / "2025.2"),
            executable_path=str(self.root / "Vivado" / "2025.2" / "bin" / "vivado.bat"),
            platform=SupportedPlatform.WINDOWS,
            capabilities=["project", "sources", "constraints", "build", "reports"],
        )
        self.adapter = VivadoAdapter(runner=FakeVivadoRunner())

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_discovery_filters_unsupported_versions_and_sorts_desc(self) -> None:
        supported = self.root / "Xilinx" / "Vivado" / "2025.2" / "bin"
        supported.mkdir(parents=True)
        (supported / "vivado.bat").write_text("", encoding="utf-8")
        older = self.root / "Xilinx" / "Vivado" / "2017.4" / "bin"
        older.mkdir(parents=True)
        (older / "vivado.bat").write_text("", encoding="utf-8")
        mid = self.root / "Xilinx" / "Vivado" / "2020.2" / "bin"
        mid.mkdir(parents=True)
        (mid / "vivado.bat").write_text("", encoding="utf-8")

        discovery = VivadoToolchainDiscovery(env={})
        found = discovery.discover(search_paths=[str(self.root / "Xilinx" / "Vivado")], platform_name="windows")

        versions = [candidate.version for candidate in found]
        self.assertIn("2025.2", versions)
        self.assertIn("2020.2", versions)
        self.assertNotIn("2017.4", versions)
        self.assertEqual(versions, sorted(versions, key=lambda item: tuple(map(int, item.split("."))), reverse=True))
        self.assertEqual(found[0].toolchain_id, "vivado_2025_2")

    def test_command_builder_uses_gui_mode_and_suppresses_windows_console(self) -> None:
        command = VivadoCommandBuilder().build(
            self.toolchain,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            script_path="D:/work/open_project.tcl",
            cwd="D:/work",
            log_path="D:/work/open_project.log",
            journal_path="D:/work/open_project.jou",
        )

        self.assertIsNotNone(command)
        self.assertEqual(command.argv[:4], [self.toolchain.executable_path, "-mode", "gui", "-source"])
        self.assertTrue(command.suppress_console_window)

    def test_create_and_open_project_returns_structured_summary(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        result = self.adapter.create_project(
            self.toolchain,
            project_dir=str(project_dir),
            project_name="demo",
            part_or_board="xc7z020clg400-1",
            top="top",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["project_name"], "demo")
        project_path = str(project_dir / "demo.xpr")
        reopened = self.adapter.open_project(self.toolchain, project_path=project_path)
        self.assertTrue(reopened.success)
        self.assertEqual(reopened.data["top"], "top")

    def test_source_and_constraint_management_updates_project_summary(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        source = self.root / "rtl" / "top.v"
        constraint = self.root / "constraints" / "top.xdc"
        source.parent.mkdir(parents=True, exist_ok=True)
        constraint.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("module top; endmodule\n", encoding="utf-8")
        constraint.write_text("create_clock -period 10 [get_ports clk]\n", encoding="utf-8")

        add_sources_result = self.adapter.add_sources(self.toolchain, project_path=str(project_path), paths=[str(source)])
        add_constraints_result = self.adapter.add_constraints(
            self.toolchain,
            project_path=str(project_path),
            paths=[str(constraint)],
        )
        summary = self.adapter.get_project_summary(str(project_path))
        remove_result = self.adapter.remove_project_reference(
            self.toolchain,
            project_path=str(project_path),
            paths=[str(source)],
        )

        self.assertTrue(add_sources_result.success)
        self.assertTrue(add_constraints_result.success)
        self.assertEqual(summary.data["source_count"], 1)
        self.assertEqual(summary.data["constraint_count"], 1)
        self.assertTrue(remove_result.success)
        self.assertEqual(remove_result.data["source_count"], 0)

    def test_build_and_report_extraction_return_metrics_and_artifacts(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        synth = self.adapter.run_synthesis(self.toolchain, project_path=str(project_path))
        impl = self.adapter.run_implementation(self.toolchain, project_path=str(project_path))
        bit = self.adapter.generate_bitstream(self.toolchain, project_path=str(project_path))
        timing = self.adapter.read_timing_summary(str(project_path))
        utilization = self.adapter.read_utilization_summary(str(project_path))

        self.assertTrue(synth.success)
        self.assertEqual(synth.metrics["wns"], 0.217)
        self.assertTrue(impl.success)
        self.assertTrue(bit.success)
        self.assertTrue(Path(bit.artifacts[0]).exists())
        self.assertEqual(timing.data["setup_violations"], 0)
        self.assertIn("lut", utilization.data["resources"])

    def test_configure_debug_ila_generates_pure_rtl_wrapper_and_manifest(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        source = self.root / "rtl" / "breathing_led_top.v"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(
            "\n".join(
                [
                    "module breathing_led_top(",
                    "    input wire clk,",
                    "    input wire rst_n,",
                    "    output wire led0,",
                    "    output wire led1,",
                    "    output wire led2",
                    ");",
                    "assign led0 = clk;",
                    "assign led1 = rst_n;",
                    "assign led2 = 1'b0;",
                    "endmodule",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        _write_project(
            project_path,
            part="xc7z020clg400-1",
            top="breathing_led_top",
            sources=[str(source)],
            constraints=[],
        )

        result = self.adapter.configure_debug_ila(
            self.toolchain,
            project_path=str(project_path),
            clock_port="clk",
            probe_ports=["led0", "led1", "led2"],
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        wrapper_path = Path(result.data["wrapper_path"])
        manifest_path = Path(result.data["manifest_path"])
        self.assertTrue(wrapper_path.exists())
        self.assertTrue(manifest_path.exists())

        wrapper_text = wrapper_path.read_text(encoding="utf-8")
        self.assertIn("module breathing_led_top_ila_wrapper", wrapper_text)
        self.assertIn("breathing_led_top u_design", wrapper_text)
        self.assertIn("u_ila", wrapper_text)
        self.assertIn(".clk(clk)", wrapper_text)
        self.assertIn(".probe0(fpga_mcp_probe_led0)", wrapper_text)
        self.assertIn(".probe1(fpga_mcp_probe_led1)", wrapper_text)
        self.assertIn(".probe2(fpga_mcp_probe_led2)", wrapper_text)
        self.assertIn("assign led0 = fpga_mcp_probe_led0;", wrapper_text)

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(manifest["top_name"], "breathing_led_top")
        self.assertEqual(manifest["clock_port"], "clk")
        self.assertEqual(manifest["probe_ports"], ["led0", "led1", "led2"])
        self.assertIn("create_ip -name ila", result.prepared_action.script_text)
        self.assertIn("add_files -fileset sources_1 $fpga_mcp_wrapper_path", result.prepared_action.script_text)
        self.assertIn(
            "set_property top {breathing_led_top_ila_wrapper} [get_filesets sources_1]",
            result.prepared_action.script_text,
        )

    def test_configure_debug_ila_reuses_single_managed_wrapper_without_nesting(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        source = self.root / "rtl" / "breathing_led_top.v"
        wrapper_dir = project_dir / "fpga_mcp_ila" / "hdl"
        wrapper_path = wrapper_dir / "breathing_led_top_ila_wrapper.v"
        source.parent.mkdir(parents=True, exist_ok=True)
        wrapper_dir.mkdir(parents=True, exist_ok=True)
        source.write_text(
            "\n".join(
                [
                    "module breathing_led_top(",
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
        wrapper_path.write_text(
            "\n".join(
                [
                    "module breathing_led_top_ila_wrapper(",
                    "    input wire clk,",
                    "    output wire led0,",
                    "    output wire led1,",
                    "    output wire led2",
                    ");",
                    "  wire fpga_mcp_probe_led0;",
                    "  wire fpga_mcp_probe_led1;",
                    "  wire fpga_mcp_probe_led2;",
                    "  breathing_led_top u_design(",
                    "    .clk(clk),",
                    "    .led0(fpga_mcp_probe_led0),",
                    "    .led1(fpga_mcp_probe_led1),",
                    "    .led2(fpga_mcp_probe_led2)",
                    "  );",
                    "  assign led0 = fpga_mcp_probe_led0;",
                    "  assign led1 = fpga_mcp_probe_led1;",
                    "  assign led2 = fpga_mcp_probe_led2;",
                    "endmodule",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        _write_project(
            project_path,
            part="xc7z020clg400-1",
            top="breathing_led_top_ila_wrapper",
            sources=[str(source), str(wrapper_path)],
            constraints=[],
        )

        result = self.adapter.configure_debug_ila(
            self.toolchain,
            project_path=str(project_path),
            clock_port="clk",
            probe_ports=["led0", "led1", "led2"],
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["top_name"], "breathing_led_top")
        self.assertEqual(result.data["wrapper_name"], "breathing_led_top_ila_wrapper")
        self.assertFalse(result.data["wrapper_name"].endswith("_ila_wrapper_ila_wrapper"))
        self.assertIn(
            "foreach fpga_mcp_old_wrapper [glob -nocomplain -directory $fpga_mcp_wrapper_dir *_ila_wrapper*.v]",
            result.prepared_action.script_text,
        )

    def test_timing_summary_parser_supports_vivado_2025_2_table_format(self) -> None:
        report_path = self.root / "reports" / "timing_summary_2025_2.rpt"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            """Timing Summary Report

------------------------------------------------------------------------------------------------
| Design Timing Summary
| ---------------------
------------------------------------------------------------------------------------------------

    WNS(ns)      TNS(ns)  TNS Failing Endpoints  TNS Total Endpoints      WHS(ns)
    -------      -------  ---------------------  -------------------      -------
      8.171        0.000                      0                    1        0.644

All user specified timing constraints are met.

---------------------------------------------------------------------------------------------------
From Clock:  clk
  To Clock:  clk

Setup :            0  Failing Endpoints,  Worst Slack        8.171ns,  Total Violation        0.000ns
Hold  :            0  Failing Endpoints,  Worst Slack        0.644ns,  Total Violation        0.000ns
""",
            encoding="utf-8",
        )

        summary = VivadoReportParser().parse_timing_summary(str(report_path))

        self.assertEqual(summary.wns, 8.171)
        self.assertEqual(summary.tns, 0.0)
        self.assertEqual(summary.setup_violations, 0)

    def test_utilization_summary_parser_supports_vivado_2025_2_table_format(self) -> None:
        report_path = self.root / "reports" / "utilization_summary_2025_2.rpt"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            """1. Slice Logic
--------------

+-------------------------+------+-------+------------+-----------+-------+
|        Site Type        | Used | Fixed | Prohibited | Available | Util% |
+-------------------------+------+-------+------------+-----------+-------+
| Slice LUTs              |    1 |     0 |          0 |     53200 | <0.01 |
| Slice Registers         |    1 |     0 |          0 |    106400 | <0.01 |
| Unique Control Sets     |    1 |       |          0 |     13300 | <0.01 |
+-------------------------+------+-------+------------+-----------+-------+

3. Memory
---------

+----------------+------+-------+------------+-----------+-------+
|    Site Type   | Used | Fixed | Prohibited | Available | Util% |
+----------------+------+-------+------------+-----------+-------+
| Block RAM Tile |    0 |     0 |          0 |       140 |  0.00 |
|   RAMB36/FIFO* |    0 |     0 |          0 |       140 |  0.00 |
|   RAMB18       |    0 |     0 |          0 |       280 |  0.00 |
+----------------+------+-------+------------+-----------+-------+

4. DSP
------

+-----------+------+-------+------------+-----------+-------+
| Site Type | Used | Fixed | Prohibited | Available | Util% |
+-----------+------+-------+------------+-----------+-------+
| DSPs      |    0 |     0 |          0 |       220 |  0.00 |
+-----------+------+-------+------------+-----------+-------+
""",
            encoding="utf-8",
        )

        summary = VivadoReportParser().parse_utilization_summary(str(report_path))

        self.assertEqual(summary.resources["lut"].used, 1)
        self.assertEqual(summary.resources["lut"].available, 53200)
        self.assertEqual(summary.resources["lut"].utilization_pct, 0.01)
        self.assertEqual(summary.resources["ff"].available, 106400)
        self.assertEqual(summary.resources["ff"].utilization_pct, 0.01)
        self.assertEqual(summary.resources["bram_36"].available, 140)
        self.assertEqual(summary.resources["bram_18"].available, 280)
        self.assertEqual(summary.resources["dsp"].available, 220)

    def test_session_mode_prepares_script_without_subprocess_command(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        result = self.adapter.open_project(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertIsNone(result.prepared_action.command)
        self.assertEqual(result.execution_mode, VivadoExecutionMode.SESSION_SCRIPT)

    def test_session_mode_reuses_matching_project_without_unconditional_reopen(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        source = self.root / "rtl" / "helper.v"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("module helper; endmodule\n", encoding="utf-8")

        result = self.adapter.add_sources(
            self.toolchain,
            project_path=str(project_path),
            paths=[str(source)],
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )
        script_text = result.prepared_action.script_text

        self.assertTrue(result.success)
        self.assertIn("proc fpga_mcp_current_project_path", script_text)
        self.assertIn("current_project", script_text)
        self.assertIn("string equal -nocase", script_text)
        self.assertIn(f"open_project {{{project_path.resolve(strict=False)}}}", script_text)
        self.assertNotIn("catch {close_project}\nopen_project", script_text)
        self.assertNotIn("save_project", script_text)
        self.assertNotIn("close_project\nputs {FPGA_MCP_ADD_SOURCES_DONE}", script_text)

    def test_launch_gui_update_scripts_still_close_project_to_persist(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        source = self.root / "rtl" / "gui_helper.v"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("module gui_helper; endmodule\n", encoding="utf-8")

        result = self.adapter.add_sources(
            self.toolchain,
            project_path=str(project_path),
            paths=[str(source)],
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )

        self.assertTrue(result.success)
        self.assertIn("close_project\nputs {FPGA_MCP_ADD_SOURCES_DONE}", result.prepared_action.script_text)

    def test_launch_gui_completion_marker_can_override_nonzero_exit_code(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        adapter = VivadoAdapter(runner=FailingGuiCompletionRunner())

        result = adapter.open_project(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.execution.return_code, 0)
        self.assertIn("completion_marker", result.execution.stdout)

    def test_launch_gui_fresh_build_outputs_can_override_nonzero_exit_code(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])
        adapter = VivadoAdapter(runner=FailingGuiFreshBuildRunner())

        synth = adapter.run_synthesis(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )
        bit = adapter.generate_bitstream(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )

        self.assertTrue(synth.success)
        self.assertIn("fresh_log:runme.log", synth.execution.stdout)
        self.assertTrue(bit.success)
        self.assertIn("fresh_artifact:top.bit", bit.execution.stdout)

    def test_session_mode_close_project_does_not_reopen_project(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        result = self.adapter.close_project(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertIn("proc fpga_mcp_current_project_path", result.prepared_action.script_text)
        self.assertIn("catch {close_project}", result.prepared_action.script_text)
        self.assertNotIn("open_project", result.prepared_action.script_text)

    def test_build_scripts_open_design_before_collecting_reports(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        synth = self.adapter.run_synthesis(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )
        impl = self.adapter.run_implementation(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertIn("open_synth_design", synth.prepared_action.script_text)
        self.assertIn("open_impl_design", impl.prepared_action.script_text)
        self.assertIn("catch {reset_run synth_1}", synth.prepared_action.script_text)
        self.assertIn("catch {reset_run impl_1}", impl.prepared_action.script_text)
        self.assertIn("file mkdir", synth.prepared_action.script_text)
        self.assertIn("file mkdir", impl.prepared_action.script_text)
        self.assertIn("proc fpga_mcp_current_project_path", synth.prepared_action.script_text)
        self.assertIn("string equal -nocase", impl.prepared_action.script_text)
        self.assertNotIn("catch {close_project}\nopen_project", synth.prepared_action.script_text)
        self.assertNotIn("save_project", synth.prepared_action.script_text)
        self.assertIn("launch_runs impl_1 -to_step route_design", impl.prepared_action.script_text)
        self.assertIn("success_markers", synth.prepared_action.context)

    def test_generate_bitstream_resets_impl_run_before_launch(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        bit = self.adapter.generate_bitstream(
            self.toolchain,
            project_path=str(project_path),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertIn("catch {reset_run impl_1}", bit.prepared_action.script_text)

    def test_native_error_mapping_uses_standard_category(self) -> None:
        error = map_native_error(
            "vivado: command not found",
            failed_stage=TaskStage.TOOL_EXECUTION,
        )

        self.assertEqual(error.category, ErrorCategory.ENVIRONMENT)
        self.assertEqual(error.code, "VIVADO_EXECUTABLE_NOT_FOUND")

    def test_run_reset_error_mapping_is_not_misclassified_as_license(self) -> None:
        error = map_native_error(
            "ERROR: [Common 17-69] Command failed: Run 'synth_1' needs to be reset before launching. The run can be reset using the Tcl command 'reset_run synth_1'.",
            failed_stage=TaskStage.TOOL_EXECUTION,
        )

        self.assertEqual(error.category, ErrorCategory.EXECUTION)
        self.assertEqual(error.code, "VIVADO_RUN_RESET_REQUIRED")

    def test_read_reports_can_fallback_to_run_directory_outputs(self) -> None:
        project_dir = self.root / "workspace" / "proj"
        project_path = project_dir / "demo.xpr"
        _write_project(project_path, part="xc7z020clg400-1", top="top", sources=[], constraints=[])

        synth_run_dir = project_path.with_suffix(".runs") / "synth_1"
        impl_run_dir = project_path.with_suffix(".runs") / "impl_1"
        synth_run_dir.mkdir(parents=True, exist_ok=True)
        impl_run_dir.mkdir(parents=True, exist_ok=True)

        (impl_run_dir / "demo_timing_summary_routed.rpt").write_text(
            "WNS(ns): 1.234\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
            encoding="utf-8",
        )
        (synth_run_dir / "demo_utilization_synth.rpt").write_text(
            "| Slice LUTs | 10 | 53200 | 0.02 |\n| Slice Registers | 12 | 106400 | 0.02 |\n",
            encoding="utf-8",
        )

        timing = self.adapter.read_timing_summary(str(project_path))
        utilization = self.adapter.read_utilization_summary(str(project_path))

        self.assertTrue(timing.success)
        self.assertEqual(timing.data["wns"], 1.234)
        self.assertTrue(timing.reports[0].endswith("demo_timing_summary_routed.rpt"))
        self.assertTrue(utilization.success)
        self.assertTrue(utilization.reports[0].endswith("demo_utilization_synth.rpt"))


if __name__ == "__main__":
    unittest.main()

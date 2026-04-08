from __future__ import annotations

import json
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
import shutil
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.toolchain import (  # noqa: E402
    BlockDesignConnectionSpec,
    BlockDesignIpSpec,
    BlockDesignMinimalSpec,
    CustomIpDesignSpec,
    CustomIpParameterSpec,
    CustomIpPortSpec,
    DetectedToolchain,
    IlaDebugMinimalSpec,
    NativeIlaMinimalSpec,
    SimulationMinimalSpec,
    SupportedPlatform,
    TimingClosureMinimalSpec,
    VivadoExecutionMode,
    VivadoV2Adapter,
)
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


class FakeVivadoV2Runner:
    IP_MATCHES = {
        "gpio": [
            "xilinx.com:ip:axi_gpio:2.0",
            "xilinx.com:ip:gpio:1.0",
        ],
        "reset": [
            "xilinx.com:ip:proc_sys_reset:5.0",
        ],
    }

    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        context = action.context
        project_path = Path(context.get("project_path", "")) if context.get("project_path") else None

        if action.operation in {"add_sources", "add_constraints", "remove_project_reference"} and project_path is not None:
            self._update_project_references(action, project_path)
        elif action.operation == "create_native_ila_core" and project_path is not None:
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("<xci/>", encoding="utf-8")
            self._register_project_sources(action, project_path)
        elif action.operation == "package_custom_ip":
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("<component/>", encoding="utf-8")
        elif action.operation == "run_synthesis":
            for report_path in context.get("report_paths", []):
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                if report.name == "timing_summary.rpt":
                    report.write_text(
                        "WNS(ns): 0.125\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
                        encoding="utf-8",
                    )
                elif report.name == "utilization_summary.rpt":
                    report.write_text(
                        "| Slice LUTs | 8 | 53200 | 0.02 |\n| Slice Registers | 16 | 106400 | 0.02 |\n",
                        encoding="utf-8",
                    )
                else:
                    report.write_text("Run completed\n", encoding="utf-8")
        elif action.operation == "run_implementation":
            constraint_paths: list[str] = []
            if project_path is not None and project_path.exists():
                current_tree = ET.parse(project_path)
                current_root = current_tree.getroot()
                for fileset in current_root.iter("FileSet"):
                    if fileset.attrib.get("Name") != "constrs_1":
                        continue
                    for file_element in list(fileset):
                        raw_path = file_element.attrib["Path"].replace("$PPRDIR", project_path.parent.as_posix())
                        constraint_paths.append(str(Path(raw_path).resolve(strict=False)))
            timing_command_count = 0
            patch_commands: list[str] = []
            for constraint_path in constraint_paths:
                path = Path(constraint_path)
                if "timing_patch" not in path.name or not path.exists():
                    continue
                lines = [
                    line.strip()
                    for line in path.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.strip().startswith("#")
                ]
                timing_command_count += len(lines)
                patch_commands.extend(lines)
            for report_path in context.get("report_paths", []):
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                if report.name == "timing_summary.rpt":
                    if timing_command_count >= 2 and any(
                        "set_case_analysis 0 [get_ports clk]" in command for command in patch_commands
                    ):
                        report.write_text(
                            "WNS(ns): 0.240\nTNS(ns): -0.010\nNumber of Failing Endpoints: 0\n",
                            encoding="utf-8",
                        )
                    elif timing_command_count >= 2:
                        report.write_text(
                            "WNS(ns): 0.550\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
                            encoding="utf-8",
                        )
                    elif timing_command_count == 1:
                        report.write_text(
                            "WNS(ns): 0.250\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
                            encoding="utf-8",
                        )
                    else:
                        report.write_text(
                            "WNS(ns): -0.450\nTNS(ns): -12.500\nNumber of Failing Endpoints: 3\n",
                            encoding="utf-8",
                        )
                elif report.name == "utilization_summary.rpt":
                    report.write_text(
                        "| Slice LUTs | 12 | 53200 | 0.03 |\n| Slice Registers | 18 | 106400 | 0.02 |\n",
                        encoding="utf-8",
                    )
                else:
                    report.write_text("Implementation completed\n", encoding="utf-8")
        elif action.operation == "create_block_design":
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("<bd/>", encoding="utf-8")
        elif action.operation == "generate_block_design_wrapper":
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("module base_bd_wrapper; endmodule\n", encoding="utf-8")
        elif action.operation == "run_simulation_minimal":
            summary_json = context.get("summary_json")
            simulation_status = str(context.get("simulation_status", "passed"))
            simulation_classes = context.get("simulation_classes")
            simulation_to_ila_debug = context.get("simulation_to_ila_debug")
            simulation_coverage_context = context.get("simulation_coverage_context")
            if not isinstance(simulation_classes, list):
                simulation_classes = ["functional_pass"]
            if isinstance(summary_json, str) and summary_json:
                summary_path = Path(summary_json)
                summary_path.parent.mkdir(parents=True, exist_ok=True)
                summary_path.write_text(
                    json.dumps(
                        {
                            "status": simulation_status,
                            "simulation_top": context.get("simulation_top", ""),
                            "testbench_path_or_name": context.get("testbench_path_or_name", ""),
                            "runtime": context.get("runtime", ""),
                            "classification": simulation_classes,
                            "simulation_to_ila_debug": simulation_to_ila_debug or {},
                            "simulation_coverage_context": simulation_coverage_context or {},
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                    + "\n",
                    encoding="utf-8",
                )
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                if path.suffix == ".wdb":
                    path.write_text("WAVEFORM\n", encoding="utf-8")
                elif path.suffix == ".json" and path != Path(summary_json or ""):
                    path.write_text("{\"status\":\"passed\"}\n", encoding="utf-8")
            for report_path in context.get("report_paths", []):
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                report.write_text("SIMULATION PASSED\n", encoding="utf-8")
        elif action.operation == "generate_native_ila_bitstream":
            for report_path in context.get("report_paths", []):
                report = Path(report_path)
                report.parent.mkdir(parents=True, exist_ok=True)
                if report.name == "timing_summary.rpt":
                    report.write_text(
                        "WNS(ns): 0.333\nTNS(ns): 0.000\nNumber of Failing Endpoints: 0\n",
                        encoding="utf-8",
                    )
                elif report.name == "utilization_summary.rpt":
                    report.write_text(
                        "| Slice LUTs | 10 | 53200 | 0.02 |\n| Slice Registers | 32 | 106400 | 0.03 |\n",
                        encoding="utf-8",
                    )
                else:
                    report.write_text("Bitstream completed\n", encoding="utf-8")
            for artifact_path in context.get("artifact_paths", []):
                path = Path(artifact_path)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("DEBUG_ARTIFACT\n", encoding="utf-8")
        elif action.operation == "program_hardware_device":
            target_hint = str(context.get("hw_target_substring", ""))
            if "missing" in target_hint.lower():
                stdout = (
                    "FPGA_MCP_HW_TARGET:127.0.0.1:3121/xilinx_tcf/Digilent/missing_target\n"
                    "FPGA_MCP_HW_DEVICE:xc7z020\n"
                    "FPGA_MCP_HW_ILA_COUNT:0\n"
                )
            else:
                stdout = (
                    "FPGA_MCP_HW_TARGET:127.0.0.1:3121/xilinx_tcf/Digilent/210512180081\n"
                    "FPGA_MCP_HW_DEVICE:xc7z020\n"
                    "FPGA_MCP_HW_ILA_COUNT:1\n"
                    "FPGA_MCP_HW_ILA:u_ila_0\n"
                )
            return CommandExecution(success=True, return_code=0, stdout=stdout, stderr="")
        elif action.operation == "search_ip_catalog":
            keyword = str(context.get("keyword", "")).lower()
            matches = self.IP_MATCHES.get(keyword, [])
            stdout = "\n".join(f"FPGA_MCP_IPDEF:{item}" for item in matches)
            return CommandExecution(success=True, return_code=0, stdout=stdout, stderr="")

        return CommandExecution(success=True, return_code=0, stdout="ok", stderr="")

    def _update_project_references(self, action: PreparedVivadoAction, project_path: Path) -> None:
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

        new_paths = [str(Path(path).resolve(strict=False)) for path in action.context["paths"]]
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

    def _register_project_sources(self, action: PreparedVivadoAction, project_path: Path) -> None:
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

        new_paths = [str(Path(path).resolve(strict=False)) for path in action.context.get("source_paths_to_register", [])]
        current_sources = sorted(set(current_sources + new_paths))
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


class FailingGuiSimulationSummaryRunner(FakeVivadoV2Runner):
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        if action.operation == "run_simulation_minimal":
            summary_json = action.context.get("summary_json")
            simulation_status = str(action.context.get("simulation_status", "passed"))
            simulation_classes = action.context.get("simulation_classes")
            simulation_to_ila_debug = action.context.get("simulation_to_ila_debug")
            simulation_coverage_context = action.context.get("simulation_coverage_context")
            if not isinstance(simulation_classes, list):
                simulation_classes = ["functional_pass"]
            if isinstance(summary_json, str) and summary_json:
                summary_path = Path(summary_json)
                summary_path.parent.mkdir(parents=True, exist_ok=True)
                summary_path.write_text(
                    json.dumps(
                        {
                            "status": simulation_status,
                            "simulation_top": action.context.get("simulation_top", ""),
                            "testbench_path_or_name": action.context.get("testbench_path_or_name", ""),
                            "runtime": action.context.get("runtime", ""),
                            "classification": simulation_classes,
                            "simulation_to_ila_debug": simulation_to_ila_debug or {},
                            "simulation_coverage_context": simulation_coverage_context or {},
                        },
                        indent=2,
                        ensure_ascii=False,
                    )
                    + "\n",
                    encoding="utf-8",
                )
            return CommandExecution(success=False, return_code=1, stdout="", stderr="")

        return super().run(action)

    def _register_project_sources(self, action: PreparedVivadoAction, project_path: Path) -> None:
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

        new_paths = [str(Path(path).resolve(strict=False)) for path in action.context.get("source_paths_to_register", [])]
        current_sources = sorted(set(current_sources + new_paths))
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


class ToolchainV2AdapterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base_tmp = Path(__file__).resolve().parents[1] / ".tmp_tests"
        self.base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = self.base_tmp / f"v2_case_{uuid4().hex[:8]}"
        self.root.mkdir(parents=True, exist_ok=True)
        self.toolchain = DetectedToolchain(
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path=str(self.root / "Vivado" / "2025.2"),
            executable_path=str(self.root / "Vivado" / "2025.2" / "bin" / "vivado.bat"),
            platform=SupportedPlatform.WINDOWS,
            capabilities=["project", "sources", "constraints", "build", "reports", "ip", "block_design", "simulation", "timing_closure", "ila_debug"],
        )
        self.adapter = VivadoV2Adapter(runner=FakeVivadoV2Runner())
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

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def test_design_custom_ip_minimal_generates_rtl_packages_and_runs_synthesis(self) -> None:
        spec = CustomIpDesignSpec(
            ip_name="pulse_counter_ip",
            module_name="pulse_counter",
            description="Counts valid pulses on a single clock domain.",
            parameters=[CustomIpParameterSpec(name="COUNTER_WIDTH", default="8")],
            ports=[
                CustomIpPortSpec(name="event_pulse", direction="input"),
                CustomIpPortSpec(name="count_value", direction="output", width_expr="COUNTER_WIDTH", kind="reg"),
            ],
            body_lines=[
                "always @(posedge clk) begin",
                "    if (!rst_n) begin",
                "        count_value <= {COUNTER_WIDTH{1'b0}};",
                "    end else if (event_pulse) begin",
                "        count_value <= count_value + 1'b1;",
                "    end",
                "end",
            ],
        )

        result = self.adapter.design_custom_ip_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            validate_with_synthesis=True,
        )

        self.assertTrue(result.success)
        self.assertIn("custom_ip", result.data)
        rtl_path = Path(result.data["custom_ip"]["rtl_path"])
        self.assertTrue(rtl_path.exists())
        rtl_text = rtl_path.read_text(encoding="utf-8")
        self.assertIn("module pulse_counter #(", rtl_text)
        self.assertIn("input wire clk", rtl_text)
        self.assertIn("input wire rst_n", rtl_text)
        self.assertTrue(Path(result.data["custom_ip"]["component_xml"]).exists())
        self.assertEqual(result.metrics["wns"], 0.125)
        summary = self.adapter.get_project_summary(str(self.project_path))
        self.assertIn(str(rtl_path.resolve(strict=False)), summary.data["sources"])
        self.assertEqual(len(result.data["design_deltas"]), 3)
        self.assertEqual(result.data["design_deltas"][0]["target_domain"], "ip")
        self.assertEqual(result.data["evidence_bundles"][0]["domain"], "validation")
        self.assertEqual(result.data["evidence_bundles"][1]["domain"], "synthesis")

    def test_block_design_low_level_flow_creates_opens_saves_and_validates(self) -> None:
        create = self.adapter.create_block_design(self.toolchain, project_path=str(self.project_path), bd_name="base_bd")
        opened = self.adapter.open_block_design(self.toolchain, project_path=str(self.project_path), bd_name="base_bd")
        saved = self.adapter.save_block_design(self.toolchain, project_path=str(self.project_path), bd_name="base_bd")
        validated = self.adapter.validate_block_design(self.toolchain, project_path=str(self.project_path), bd_name="base_bd")

        self.assertTrue(create.success)
        self.assertTrue(Path(create.data["bd_path"]).exists())
        self.assertTrue(opened.success)
        self.assertTrue(saved.success)
        self.assertTrue(validated.success)
        self.assertTrue(validated.data["validated"])

    def test_build_block_design_minimal_closure_generates_wrapper(self) -> None:
        spec = BlockDesignMinimalSpec(
            bd_name="soc_bd",
            ip_instances=[
                BlockDesignIpSpec(instance_name="processing_system7_0", vlnv="xilinx.com:ip:processing_system7:5.5"),
                BlockDesignIpSpec(instance_name="axi_gpio_0", vlnv="xilinx.com:ip:axi_gpio:2.0", properties={"C_GPIO_WIDTH": "8"}),
            ],
            interface_connections=[
                BlockDesignConnectionSpec(
                    kind="interface",
                    source="processing_system7_0/M_AXI_GP0",
                    target="axi_gpio_0/S_AXI",
                )
            ],
            net_connections=[
                BlockDesignConnectionSpec(
                    kind="net",
                    source="processing_system7_0/FCLK_CLK0",
                    target="axi_gpio_0/s_axi_aclk",
                )
            ],
        )

        result = self.adapter.build_block_design_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertTrue(Path(result.data["bd_path"]).exists())
        self.assertTrue(Path(result.data["wrapper_path"]).exists())
        self.assertTrue(result.data["validated"])
        self.assertTrue(result.data["addresses_assigned"])
        self.assertGreaterEqual(len(result.data["design_deltas"]), 3)
        self.assertEqual(result.data["design_deltas"][0]["target_domain"], "block_design")
        self.assertEqual(result.data["evidence_bundles"][0]["domain"], "validation")

    def test_search_ip_catalog_returns_structured_matches(self) -> None:
        result = self.adapter.search_ip_catalog(
            self.toolchain,
            project_path=str(self.project_path),
            keyword="gpio",
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertIn("xilinx.com:ip:axi_gpio:2.0", result.data["ips"])

    def test_run_simulation_minimal_generates_summary_waveform_and_evidence(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["tb_counter/done"],
            waveform=True,
            assertion_focus=["reset_release"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["design_deltas"], [])
        self.assertEqual(result.data["simulation"]["simulation_top"], "tb_counter")
        self.assertEqual(result.data["simulation"]["runtime"], "200ns")
        self.assertTrue(Path(result.data["simulation"]["summary_json"]).exists())
        self.assertTrue(Path(result.data["simulation"]["waveform_path"]).exists())
        self.assertTrue(Path(result.data["simulation"]["log_path"]).exists())
        self.assertEqual(result.data["evidence_bundles"][0]["domain"], "simulation")
        self.assertTrue(result.metrics["waveform_generated"])
        self.assertEqual(result.metrics["signal_probe_count"], 1)

    def test_run_simulation_minimal_accepts_fresh_summary_json_when_launch_gui_returns_nonzero(self) -> None:
        adapter = VivadoV2Adapter(runner=FailingGuiSimulationSummaryRunner())
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["tb_counter/done"],
            waveform=True,
            assertion_focus=["reset_release"],
        )

        result = adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.execution.return_code, 0)
        self.assertIn("summary_json", result.execution.stdout)
        summary_payload = json.loads(Path(result.data["simulation"]["summary_json"]).read_text(encoding="utf-8"))
        self.assertEqual(summary_payload["status"], "passed")

    def test_run_simulation_minimal_generates_coverage_inventory_proof_and_context_refs(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["dut/valid", "dut/ready"],
            waveform=True,
            assertion_focus=["functional_fail_reproducible", "hardware_corroboration_needed"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_cov_refs",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["simulation_context_inventory_ref"], "sim_ctx_tb_counter_wf_cov_refs")
        self.assertEqual(result.data["coverage_inventory_ref"], "coverage_inventory_tb_counter_wf_cov_refs")
        self.assertEqual(result.data["coverage_proof_refs"], ["coverage_proof_tb_counter_wf_cov_refs"])
        self.assertEqual(result.data["last_post_design_simulation_ref"], "post_sim_tb_counter_wf_cov_refs")
        self.assertEqual(
            result.data["post_design_functional_policy_ref"],
            "policy_post_design_sim_tb_counter_wf_cov_refs",
        )
        self.assertEqual(result.data["coverage_scope"], "interface_surface")
        self.assertEqual(result.data["coverage_assessment_ref"], "coverage_proof_tb_counter_wf_cov_refs")

        coverage_context = result.data["simulation_coverage_context"]
        self.assertEqual(
            coverage_context["coverage_source_priority"],
            [
                "simulation_context_inventory_ref",
                "coverage_inventory_ref",
                "coverage_proof_refs",
                "last_post_design_simulation_ref",
                "post_design_functional_policy_ref",
            ],
        )
        self.assertIn("sim_ctx_tb_counter_wf_cov_refs", coverage_context["simulation_context_inventories_by_ref"])
        self.assertIn("coverage_inventory_tb_counter_wf_cov_refs", coverage_context["coverage_inventories_by_ref"])
        self.assertIn("coverage_proof_tb_counter_wf_cov_refs", coverage_context["coverage_proofs_by_ref"])
        self.assertIn(
            "policy_post_design_sim_tb_counter_wf_cov_refs",
            coverage_context["post_design_functional_policies_by_ref"],
        )
        self.assertIn("post_sim_tb_counter_wf_cov_refs", coverage_context["post_design_simulations_by_ref"])

        sim_ctx_path = Path(coverage_context["artifact_paths"]["simulation_context_inventory"])
        coverage_inventory_path = Path(coverage_context["artifact_paths"]["coverage_inventory"])
        coverage_proof_path = Path(coverage_context["artifact_paths"]["coverage_proof"])
        self.assertTrue(sim_ctx_path.exists())
        self.assertTrue(coverage_inventory_path.exists())
        self.assertTrue(coverage_proof_path.exists())

        sim_ctx_payload = json.loads(sim_ctx_path.read_text(encoding="utf-8"))
        coverage_inventory_payload = json.loads(coverage_inventory_path.read_text(encoding="utf-8"))
        coverage_proof_payload = json.loads(coverage_proof_path.read_text(encoding="utf-8"))
        self.assertEqual(sim_ctx_payload["runtime"], "200ns")
        self.assertEqual(sim_ctx_payload["mode"], "behavioral")
        self.assertEqual(
            coverage_inventory_payload["supported_scopes"],
            ["interface_surface", "target_object", "unit_testbench"],
        )
        self.assertEqual(coverage_proof_payload["proof_strength"], "strong")
        self.assertIn("ip:top", coverage_proof_payload["target_object_refs"])
        self.assertIn("interface_surface:generic_handshake", coverage_proof_payload["target_object_refs"])
        self.assertIn(
            "functional_surface:observable_interface_behavior",
            result.data["simulation_coverage_context"]["functional_surface_refs"],
        )

        summary = json.loads(Path(result.data["simulation"]["summary_json"]).read_text(encoding="utf-8"))
        self.assertEqual(
            summary["simulation_coverage_context"]["coverage_inventory_ref"],
            "coverage_inventory_tb_counter_wf_cov_refs",
        )

    def test_run_simulation_minimal_generates_conservative_coverage_proof_when_signals_are_missing(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_system_smoke",
            testbench_path_or_name=str(self.tb_path.with_name("tb_system_smoke.sv")),
            runtime="all",
            signals=[],
            waveform=False,
            assertion_focus=[],
        )
        Path(spec.testbench_path_or_name).write_text(
            "module tb_system_smoke; initial begin end endmodule\n",
            encoding="utf-8",
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_cov_conservative",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["coverage_scope"], "system_testbench")
        proof = result.data["simulation_coverage_context"]["coverage_proofs"][0]
        self.assertEqual(proof["proof_strength"], "weak")
        self.assertTrue(proof["oracle_contract_validation_ref"])
        self.assertTrue(proof["stimulus_contract_validation_ref"])
        self.assertIn(
            "probe-level signal inventory not supplied; coverage proof relies on assertion-focus heuristics",
            proof["gaps"],
        )
        self.assertIn(
            "expected behavior and stimulus mapping were inferred from a smoke-baseline fallback",
            proof["gaps"],
        )
        self.assertIn("interface_path_inventory_missing", proof["gap_codes"])
        self.assertIn("topology_alignment_coarse", proof["gap_codes"])
        self.assertIn("topology_alignment", proof["gap_families"])
        self.assertIn(
            "interface path inventory is missing; topology alignment falls back to surface-level inference",
            proof["gaps"],
        )
        self.assertIn(
            "block-design topology alignment remains coarse because no path-anchored BD topology refs were inferred",
            proof["gaps"],
        )
        self.assertIn(
            "no user-authored oracle contract was found; proof depends on compatibility fallback",
            proof["gaps"],
        )
        self.assertEqual(proof["alignment_strategy"], "match_block_design_and_surface_refs")
        self.assertEqual(proof["alignment_confidence"], "moderate")
        contract_validations = result.data["simulation_coverage_context"]["contract_validations"]
        self.assertEqual(contract_validations[0]["validation_status"], "conservative")
        self.assertEqual(contract_validations[1]["validation_status"], "conservative")
        self.assertIn("no_user_authored_contract_found", contract_validations[0]["validation_gap_codes"])
        self.assertEqual(contract_validations[0]["semantic_validation_status"], "conservative")
        self.assertIn("semantic_content_unavailable", contract_validations[0]["semantic_gap_codes"])
        authored_content_referents = result.data["simulation_coverage_context"]["authored_content_referents"]
        self.assertEqual(authored_content_referents[0]["referent_kind"], "oracle_asset")
        self.assertEqual(authored_content_referents[0]["referent_origin"], "proof_selected")
        self.assertEqual(authored_content_referents[0]["referent_reuse_mode"], "compatibility_reuse")
        self.assertEqual(authored_content_referents[0]["referent_stability"], "conservative")
        self.assertEqual(
            authored_content_referents[0]["referent_surface_refs"],
            ["functional_surface:system_orchestration"],
        )
        self.assertIn("referent_missing_user_authored_basis", authored_content_referents[0]["referent_gap_codes"])
        self.assertIn("referent_compatibility_only", authored_content_referents[0]["referent_gap_codes"])
        self.assertIn("referent_surface_inferred", authored_content_referents[0]["referent_gap_codes"])
        self.assertEqual(
            result.data["simulation_coverage_context"]["post_design_functional_policy"]["risk_level"],
            "L2",
        )
        self.assertEqual(
            result.data["expected_behavior_ref"],
            "oracle:system:demo:system_orchestration",
        )

    def test_run_simulation_minimal_enhances_system_level_coverage_with_block_design_refs_and_surfaces(self) -> None:
        system_top_path = self.project_dir / "system_top.v"
        integration_tb_path = self.project_dir / "tb_bd_integration.v"
        bd_path = self.project_dir / "system.bd"
        oracle_contract_path = self.project_dir / "tb_bd_integration_oracle.json"
        stimulus_contract_path = self.project_dir / "tb_bd_integration_stimulus.json"
        system_top_path.write_text("module system_top; endmodule\n", encoding="utf-8")
        integration_tb_path.write_text("module tb_bd_integration; initial begin end endmodule\n", encoding="utf-8")
        bd_path.write_text("<bd/>", encoding="utf-8")
        oracle_contract_path.write_text(
            "{\"expected\": \"exact match\", \"scope\": \"axi\", \"strictness\": \"strict\"}\n",
            encoding="utf-8",
        )
        stimulus_contract_path.write_text(
            "{\"transaction\": \"write read burst\", \"drive\": \"axi\", \"mode\": \"deterministic\"}\n",
            encoding="utf-8",
        )
        _write_project(
            self.project_path,
            part="xc7z020clg400-1",
            top="system_top",
            sources=[
                str(system_top_path),
                str(integration_tb_path),
                str(bd_path),
                str(oracle_contract_path),
                str(stimulus_contract_path),
            ],
            constraints=[],
        )

        spec = SimulationMinimalSpec(
            simulation_top="tb_bd_integration",
            testbench_path_or_name=str(integration_tb_path),
            runtime="all",
            signals=["dut/axi_awvalid", "dut/m_axis_tvalid", "dut/irq_out"],
            waveform=False,
            assertion_focus=["handshake_stall"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_system_block",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["coverage_scope"], "integration_testbench")
        coverage_context = result.data["simulation_coverage_context"]
        self.assertEqual(coverage_context["block_design_refs"], ["block_design:system"])
        self.assertIn("interface_surface:axi_mm", coverage_context["interface_surface_refs"])
        self.assertIn("interface_surface:axi_stream", coverage_context["interface_surface_refs"])
        self.assertIn("interface_surface:interrupt", coverage_context["interface_surface_refs"])
        self.assertIn("interface_path:axi_mm.write_address", coverage_context["interface_path_refs"])
        self.assertIn("interface_path:axi_stream.master", coverage_context["interface_path_refs"])
        self.assertIn("interface_path:interrupt.delivery", coverage_context["interface_path_refs"])
        self.assertIn("functional_surface:block_design_integration", coverage_context["functional_surface_refs"])
        self.assertIn("functional_surface:integration_stitching", coverage_context["functional_surface_refs"])
        self.assertIn("bd_topology:system:root", coverage_context["bd_topology_refs"])
        self.assertIn(
            "bd_topology:system:block_design_integration",
            coverage_context["bd_topology_refs"],
        )

        coverage_inventory = coverage_context["coverage_inventory"]
        self.assertEqual(
            coverage_inventory["supported_scopes"],
            ["integration_testbench", "interface_surface", "target_object"],
        )
        self.assertEqual(coverage_inventory["block_design_refs"], ["block_design:system"])
        self.assertIn(
            "functional_surface:block_design_integration",
            coverage_inventory["functional_surface_refs"],
        )
        self.assertIn("interface_surface:axi_mm", coverage_inventory["interface_surface_refs"])
        self.assertIn("interface_path:axi_mm.write_address", coverage_inventory["interface_path_refs"])
        self.assertIn("bd_topology:system:root", coverage_inventory["bd_topology_refs"])
        self.assertIn("oracle:integration:demo:control_plane", coverage_inventory["expected_behavior_refs"])
        self.assertIn("oracle:integration:demo:data_plane", coverage_inventory["expected_behavior_refs"])
        self.assertIn("stimulus:integration:demo:event_plane", coverage_inventory["stimulus_mapping_refs"])

        proof = coverage_context["coverage_proofs"][0]
        self.assertEqual(proof["proof_strength"], "strong")
        self.assertIn("system:demo", proof["target_object_refs"])
        self.assertIn("block_design:system", proof["target_object_refs"])
        self.assertIn("functional_surface:block_design_integration", proof["target_object_refs"])
        self.assertIn("interface_surface:axi_mm", proof["target_object_refs"])
        self.assertIn("interface_path:axi_mm.write_address", proof["target_object_refs"])
        self.assertIn("bd_topology:system:root", proof["target_object_refs"])
        self.assertEqual(proof["expected_behavior_ref"], "oracle:integration:demo:control_plane")
        self.assertEqual(proof["block_design_refs"], ["block_design:system"])
        self.assertIn("interface_path:axi_mm.write_address", proof["interface_path_refs"])
        self.assertIn("bd_topology:system:root", proof["bd_topology_refs"])
        self.assertEqual(proof["alignment_strategy"], "match_bd_topology_and_interface_paths")
        self.assertEqual(proof["alignment_confidence"], "strong")
        self.assertIn("adapter_derived_expectation_assets", proof["gap_codes"])
        self.assertIn("oracle_stimulus_derivation", proof["gap_families"])
        self.assertTrue(proof["oracle_contract_validation_ref"])
        self.assertTrue(proof["stimulus_contract_validation_ref"])

        contract_validations = coverage_context["contract_validations"]
        self.assertEqual(contract_validations[0]["contract_source"], "user_authored")
        self.assertEqual(contract_validations[0]["validation_status"], "validated")
        self.assertEqual(contract_validations[0]["binding_mode"], "explicit_user_binding")
        self.assertTrue(contract_validations[0]["validation_basis_ref"].startswith("contract_file:"))
        self.assertEqual(contract_validations[0]["oracle_semantic_class"], "exact_match")
        self.assertEqual(contract_validations[0]["oracle_observation_scope"], "interface_surface:axi_mm")
        self.assertEqual(contract_validations[0]["oracle_strictness"], "strict")
        self.assertEqual(contract_validations[0]["semantic_validation_status"], "validated")
        self.assertEqual(contract_validations[1]["contract_source"], "user_authored")
        self.assertEqual(contract_validations[1]["validation_status"], "validated")
        self.assertEqual(contract_validations[1]["binding_mode"], "explicit_user_binding")
        self.assertEqual(contract_validations[1]["stimulus_semantic_class"], "transaction_sequence")
        self.assertEqual(contract_validations[1]["stimulus_drive_scope"], "interface_surface:axi_mm")
        self.assertEqual(contract_validations[1]["stimulus_determinism"], "deterministic")
        self.assertEqual(contract_validations[1]["semantic_validation_status"], "validated")
        authored_content_referents = coverage_context["authored_content_referents"]
        self.assertEqual(authored_content_referents[0]["referent_kind"], "oracle_asset")
        self.assertEqual(authored_content_referents[0]["referent_origin"], "user_authored")
        self.assertEqual(authored_content_referents[0]["referent_scope"], "integration")
        self.assertEqual(authored_content_referents[0]["referent_reuse_mode"], "direct_reuse")
        self.assertEqual(authored_content_referents[0]["referent_stability"], "stable")
        self.assertEqual(authored_content_referents[0]["referent_surface_refs"], ["interface_surface:axi_mm"])
        self.assertEqual(authored_content_referents[0]["referent_gap_codes"], [])
        self.assertEqual(authored_content_referents[1]["referent_kind"], "stimulus_asset")
        self.assertEqual(authored_content_referents[1]["referent_stability"], "stable")
        self.assertEqual(authored_content_referents[1]["referent_surface_refs"], ["interface_surface:axi_mm"])

        follow_up = result.data["design_block_design_to_run_simulation"]
        self.assertTrue(follow_up["enabled"])
        self.assertEqual(follow_up["candidate_generation"]["status"], "generated")
        self.assertEqual(follow_up["candidate_generation"]["mapping_quality"], "strong")
        self.assertEqual(len(follow_up["simulation_candidates"]), 1)
        candidate = follow_up["simulation_candidates"][0]
        self.assertEqual(candidate["follow_up_class"], "post_design_functional_revalidation")
        self.assertEqual(candidate["coverage_scope"], "integration_testbench")
        self.assertEqual(candidate["simulation_top"], "tb_bd_integration")
        self.assertEqual(candidate["testbench_path_or_name"], str(integration_tb_path))
        self.assertEqual(candidate["expected_behavior_ref"], "oracle:integration:demo:control_plane")
        self.assertEqual(candidate["stimulus_mapping_ref"], "stimulus:integration:demo:control_plane")
        self.assertIn("block_design:system", candidate["block_design_refs"])
        self.assertIn("functional_surface:block_design_integration", candidate["functional_surface_refs"])
        self.assertIn("interface_surface:axi_mm", candidate["interface_surface_refs"])
        self.assertIn("interface_path:axi_mm.write_address", candidate["interface_path_refs"])
        self.assertIn("bd_topology:system:root", candidate["bd_topology_refs"])
        self.assertIn("system:demo", candidate["target_object_refs"])
        self.assertEqual(candidate["target_alignment_mode"], "match_bd_topology_and_interface_paths")
        self.assertEqual(candidate["target_alignment_confidence"], "strong")
        self.assertEqual(candidate["proof_strength"], "strong")
        self.assertEqual(candidate["risk_level"], "L2")

        gap_analysis = follow_up["gap_analysis"]
        self.assertIn("adapter_derived_expectation_assets", gap_analysis["gap_codes"])
        self.assertIn("oracle_stimulus_derivation", gap_analysis["gap_families"])
        self.assertIn("adapter_derived_expectation_assets", gap_analysis["recommended_confirmation_gap_codes"])

        alignment_hints = follow_up["target_alignment_hints"]
        self.assertEqual(alignment_hints["mapping_quality"], "strong")
        self.assertEqual(alignment_hints["alignment_strategy"], "match_bd_topology_and_interface_paths")
        self.assertIn("block_design:system", alignment_hints["block_design_refs"])
        self.assertIn("functional_surface:block_design_integration", alignment_hints["functional_surface_refs"])
        self.assertIn("interface_path:axi_mm.write_address", alignment_hints["interface_path_refs"])
        self.assertIn("bd_topology:system:root", alignment_hints["bd_topology_refs"])

        oracle_hint = follow_up["oracle_hints"][0]
        self.assertEqual(oracle_hint["confidence"], "strong")
        self.assertIn("functional_surface:block_design_integration", oracle_hint["surface_refs"])
        self.assertIn("control_plane", oracle_hint["summary"])

        follow_up_path = Path(result.data["simulation_coverage_context"]["artifact_paths"]["post_design_simulation_follow_up"])
        gap_analysis_path = Path(result.data["simulation_coverage_context"]["artifact_paths"]["coverage_gap_analysis"])
        self.assertTrue(follow_up_path.exists())
        self.assertTrue(gap_analysis_path.exists())
        follow_up_payload = json.loads(follow_up_path.read_text(encoding="utf-8"))
        self.assertTrue(follow_up_payload["enabled"])
        self.assertEqual(follow_up_payload["simulation_candidates"][0]["candidate_id"], candidate["candidate_id"])

    def test_run_simulation_minimal_marks_semantic_validation_ambiguous_when_multiple_user_contracts_match(self) -> None:
        integration_tb_path = self.project_dir / "tb_bd_integration.v"
        integration_tb_path.write_text("module tb_bd_integration; initial begin end endmodule\n", encoding="utf-8")
        oracle_a_path = self.project_dir / "tb_bd_integration_oracle_a.json"
        oracle_b_path = self.project_dir / "tb_bd_integration_oracle_b.json"
        oracle_payload = "{\"expected\": \"exact match\", \"scope\": \"axi\", \"strictness\": \"strict\"}\n"
        oracle_a_path.write_text(oracle_payload, encoding="utf-8")
        oracle_b_path.write_text(oracle_payload, encoding="utf-8")
        _write_project(
            self.project_path,
            part="xc7z020clg400-1",
            top="top",
            sources=[str(self.top_path), str(integration_tb_path), str(oracle_a_path), str(oracle_b_path)],
            constraints=[],
        )

        spec = SimulationMinimalSpec(
            simulation_top="tb_bd_integration",
            testbench_path_or_name=str(integration_tb_path),
            runtime="all",
            signals=["dut/axi_awvalid", "dut/axi_wdata"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_semantic_ambiguous",
        )

        self.assertTrue(result.success)
        coverage_context = result.data["simulation_coverage_context"]
        oracle_validation = coverage_context["contract_validations"][0]
        self.assertEqual(oracle_validation["validation_status"], "ambiguous")
        self.assertEqual(oracle_validation["semantic_validation_status"], "ambiguous")
        self.assertEqual(oracle_validation["binding_mode"], "candidate_selected")
        self.assertEqual(oracle_validation["contract_source"], "user_authored")
        self.assertEqual(
            oracle_validation["validation_basis_ref"],
            "contract_search:oracle:tb_bd_integration",
        )
        self.assertIn("multiple_contract_candidates", oracle_validation["validation_gap_codes"])
        self.assertIn("binding_not_unique", oracle_validation["validation_gap_codes"])
        self.assertIn("semantic_multiple_class_candidates", oracle_validation["semantic_gap_codes"])
        self.assertIn("semantic_binding_not_unique", oracle_validation["semantic_gap_codes"])
        self.assertIn(
            "multiple user-authored oracle contract candidates were discovered",
            coverage_context["coverage_proofs"][0]["gaps"],
        )
        oracle_referent = coverage_context["authored_content_referents"][0]
        self.assertEqual(oracle_referent["referent_origin"], "candidate_selected")
        self.assertEqual(oracle_referent["referent_reuse_mode"], "candidate_reuse")
        self.assertEqual(oracle_referent["referent_stability"], "ambiguous")
        self.assertIn("referent_candidate_not_unique", oracle_referent["referent_gap_codes"])
        self.assertIn("referent_semantic_ambiguous", oracle_referent["referent_gap_codes"])

    def test_run_simulation_minimal_marks_semantic_validation_invalid_on_scope_mismatch(self) -> None:
        integration_tb_path = self.project_dir / "tb_bd_integration.v"
        integration_tb_path.write_text("module tb_bd_integration; initial begin end endmodule\n", encoding="utf-8")
        invalid_oracle_path = self.project_dir / "tb_bd_integration_system_oracle.json"
        invalid_oracle_path.write_text(
            "{\"expected\": \"exact match\", \"scope\": \"axi\", \"strictness\": \"strict\"}\n",
            encoding="utf-8",
        )
        _write_project(
            self.project_path,
            part="xc7z020clg400-1",
            top="top",
            sources=[str(self.top_path), str(integration_tb_path), str(invalid_oracle_path)],
            constraints=[],
        )

        spec = SimulationMinimalSpec(
            simulation_top="tb_bd_integration",
            testbench_path_or_name=str(integration_tb_path),
            runtime="all",
            signals=["dut/axi_awvalid", "dut/axi_wdata"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_semantic_invalid",
        )

        self.assertTrue(result.success)
        coverage_context = result.data["simulation_coverage_context"]
        oracle_validation = coverage_context["contract_validations"][0]
        self.assertEqual(oracle_validation["validation_status"], "invalid")
        self.assertEqual(oracle_validation["semantic_validation_status"], "invalid")
        self.assertEqual(oracle_validation["binding_mode"], "explicit_user_binding")
        self.assertTrue(oracle_validation["validation_basis_ref"].startswith("contract_file:"))
        self.assertIn("contract_scope_mismatch", oracle_validation["validation_gap_codes"])
        self.assertIn("semantic_scope_mismatch", oracle_validation["semantic_gap_codes"])
        self.assertIn(
            "oracle contract binding is invalid because the discovered user-authored contract scope does not match the active revalidation scope",
            coverage_context["coverage_proofs"][0]["gaps"],
        )
        oracle_referent = coverage_context["authored_content_referents"][0]
        self.assertEqual(oracle_referent["referent_stability"], "invalid")
        self.assertEqual(oracle_referent["referent_reuse_mode"], "direct_reuse")
        self.assertIn("referent_scope_mismatch", oracle_referent["referent_gap_codes"])
        self.assertIn("referent_semantic_invalid", oracle_referent["referent_gap_codes"])

    def test_run_simulation_minimal_can_emit_timing_suspect_or_functional_bug_findings(self) -> None:
        timing_spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            assertion_focus=["timing_suspect"],
        )
        timing_result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=timing_spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(timing_result.success)
        self.assertEqual(timing_result.data["evidence_bundles"][0]["status"], "passed")
        self.assertEqual(timing_result.data["evidence_bundles"][0]["findings"][0]["category"], "timing_suspect")

        functional_spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            assertion_focus=["functional_bug"],
        )
        functional_result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=functional_spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(functional_result.success)
        self.assertEqual(functional_result.data["evidence_bundles"][0]["status"], "failed")
        self.assertEqual(functional_result.data["evidence_bundles"][0]["findings"][0]["category"], "functional_bug")

        hardware_spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            assertion_focus=["functional_fail_reproducible", "hardware_corroboration_needed", "runtime_only_symptom"],
        )
        hardware_result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=hardware_spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(hardware_result.success)
        self.assertEqual(hardware_result.data["evidence_bundles"][0]["status"], "failed")
        hardware_categories = {
            item["category"] for item in hardware_result.data["evidence_bundles"][0]["findings"]
        }
        self.assertIn("hardware_corroboration_needed", hardware_categories)
        self.assertIn("runtime_only_symptom", hardware_categories)

    def test_run_simulation_minimal_generates_simulation_to_ila_candidate_from_signals(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["dut/axi_awvalid", "dut/axi_awready", "clk", "rst_n"],
            assertion_focus=["functional_fail_reproducible", "hardware_corroboration_needed", "runtime_only_symptom"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        payload = result.data["simulation_to_ila_debug"]
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["candidate_generation"]["status"], "generated")
        self.assertEqual(payload["candidate_generation"]["symptom_source"], "signals")
        self.assertEqual(len(payload["ila_debug_candidates"]), 1)
        candidate = payload["ila_debug_candidates"][0]
        self.assertEqual(candidate["simulation_top"], "tb_counter")
        self.assertEqual(candidate["testbench_path_or_name"], str(self.tb_path))
        self.assertEqual(candidate["hw_target_substring"], "xc7z020")
        self.assertIn("simulation.functional_fail_reproducible", candidate["supported_trigger_kinds"])
        self.assertEqual(
            candidate["probe_mapping"],
            ["axi_awvalid->u_ila_0/probe0", "axi_awready->u_ila_0/probe1"],
        )
        self.assertIn("axi_awvalid", candidate["runtime_symptom_summary"])
        summary = json.loads(Path(result.data["simulation"]["summary_json"]).read_text(encoding="utf-8"))
        self.assertTrue(summary["simulation_to_ila_debug"]["enabled"])

    def test_run_simulation_minimal_can_fallback_to_assertion_focus_for_ila_candidate(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            assertion_focus=["timing_suspect", "handshake_stall", "hardware_corroboration_needed", "runtime_only_symptom"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        payload = result.data["simulation_to_ila_debug"]
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["candidate_generation"]["symptom_source"], "assertion_focus")
        candidate = payload["ila_debug_candidates"][0]
        self.assertIn("simulation.timing_suspect", candidate["supported_trigger_kinds"])
        self.assertEqual(candidate["probe_mapping"][0], "timing_suspect_window->u_ila_0/probe0")
        self.assertIn("timing-like runtime symptom", candidate["runtime_symptom_summary"])

    def test_run_simulation_minimal_does_not_generate_ila_candidate_without_hardware_corroboration(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["dut/error_flag"],
            assertion_focus=["functional_fail_reproducible"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        payload = result.data["simulation_to_ila_debug"]
        self.assertFalse(payload["enabled"])
        self.assertEqual(payload["ila_debug_candidates"], [])
        self.assertEqual(payload["candidate_generation"]["status"], "not_applicable")

    def test_run_simulation_minimal_does_not_generate_block_design_follow_up_candidate_for_unit_scope(self) -> None:
        spec = SimulationMinimalSpec(
            simulation_top="tb_counter",
            testbench_path_or_name=str(self.tb_path),
            runtime="200ns",
            signals=["dut/count", "dut/enable"],
            assertion_focus=["functional_bug"],
        )

        result = self.adapter.run_simulation_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            workflow_id="wf_unit_follow_up",
        )

        self.assertTrue(result.success)
        self.assertEqual(result.data["coverage_scope"], "unit_testbench")
        follow_up = result.data["design_block_design_to_run_simulation"]
        self.assertFalse(follow_up["enabled"])
        self.assertEqual(follow_up["candidate_generation"]["status"], "not_applicable")
        self.assertEqual(follow_up["simulation_candidates"], [])

    def test_execute_timing_closure_minimal_generates_patch_and_comparison(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Improve primary clock timing margin.",
            constraint_strategy="baseline_clock_patch",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertTrue(result.data["design_deltas"])
        self.assertEqual(result.data["design_deltas"][0]["target_domain"], "timing_closure")
        self.assertEqual(result.data["evidence_bundles"][0]["domain"], "timing")
        self.assertTrue(Path(result.data["timing_closure"]["constraint_patch_path"]).exists())
        self.assertTrue(Path(result.data["timing_closure"]["comparison_json"]).exists())
        self.assertEqual(result.data["timing_closure"]["before_timing"]["wns"], -0.45)
        self.assertEqual(result.data["timing_closure"]["after_timing"]["wns"], 0.25)
        self.assertTrue(result.metrics["improved"])
        summary = self.adapter.get_project_summary(str(self.project_path))
        self.assertIn(
            str(Path(result.data["timing_closure"]["constraint_patch_path"]).resolve(strict=False)),
            summary.data["constraints"],
        )

    def test_execute_timing_closure_minimal_can_emit_block_design_localized_hotspot_findings(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Improve interconnect timing margin.",
            constraint_strategy="localized_hotspot_analysis",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
            analysis_focus=["localized_hotspot"],
            hotspot_bd_candidates=["axi_fabric_region"],
            hotspot_scope="interconnect",
            ai_managed_target=True,
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        evidence = result.data["evidence_bundles"][0]
        self.assertEqual(evidence["domain"], "timing")
        self.assertEqual(evidence["metrics"]["hotspot_scope"], "interconnect")
        self.assertEqual(evidence["metrics"]["localized_target_count"], 1)
        self.assertIn("bd_region:axi_fabric_region", evidence["subject_refs"])
        self.assertEqual(evidence["findings"][0]["category"], "localized_hotspot")

    def test_execute_timing_closure_minimal_generates_design_ip_candidate_from_localized_hotspot(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Improve wrapper timing margin.",
            constraint_strategy="localized_hotspot_analysis",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
            analysis_focus=["localized_hotspot"],
            hotspot_ip_candidates=["axi_pipe_stage"],
            hotspot_scope="ip",
            ai_managed_target=True,
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        payload = result.data["timing_to_design_ip"]
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["candidate_generation"]["status"], "generated")
        self.assertEqual(payload["candidate_generation"]["hotspot_scope"], "ip")
        self.assertEqual(len(payload["design_ip_candidates"]), 1)
        candidate = payload["design_ip_candidates"][0]
        self.assertEqual(candidate["target_ip"], "axi_pipe_stage")
        self.assertEqual(candidate["spec"]["ip_name"], "axi_pipe_stage")
        self.assertEqual(candidate["change_scope"], "parameter_or_wrapper_only")
        self.assertTrue(candidate["ai_managed"])
        self.assertEqual(candidate["risk_level"], "L3")
        self.assertIn("timing_spec.ai_managed_target=true", candidate["managed_scope_proof"])
        self.assertIn("timing.localized_hotspot", candidate["supported_trigger_kinds"])

    def test_execute_timing_closure_minimal_generates_design_block_design_candidate_from_localized_hotspot(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Improve fabric timing margin.",
            constraint_strategy="localized_hotspot_analysis",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
            analysis_focus=["localized_hotspot"],
            hotspot_bd_candidates=["axi_fabric_region"],
            hotspot_scope="interconnect",
            ai_managed_target=True,
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        payload = result.data["timing_to_design_block_design"]
        self.assertTrue(payload["enabled"])
        self.assertEqual(payload["candidate_generation"]["status"], "generated")
        self.assertEqual(payload["candidate_generation"]["hotspot_scope"], "interconnect")
        self.assertEqual(len(payload["design_block_design_candidates"]), 1)
        candidate = payload["design_block_design_candidates"][0]
        self.assertEqual(candidate["target_bd_region"], "axi_fabric_region")
        self.assertEqual(candidate["change_scope"], "internal_connection_or_param_only")
        self.assertTrue(candidate["ai_managed"])
        self.assertEqual(candidate["risk_level"], "L3")
        self.assertEqual(candidate["spec"]["ip_instances"][0]["vlnv"], "xilinx.com:ip:smartconnect:1.0")
        self.assertIn("timing_spec.hotspot_bd_candidates includes axi_fabric_region", candidate["managed_scope_proof"])

    def test_execute_timing_closure_minimal_does_not_generate_design_candidates_for_constraint_scope(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Improve baseline timing margin.",
            constraint_strategy="baseline_clock_patch",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
            analysis_focus=["constraint_gap"],
            hotspot_scope="constraint",
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertFalse(result.data["timing_to_design_ip"]["enabled"])
        self.assertFalse(result.data["timing_to_design_block_design"]["enabled"])
        self.assertEqual(result.data["timing_to_design_ip"]["design_ip_candidates"], [])
        self.assertEqual(result.data["timing_to_design_block_design"]["design_block_design_candidates"], [])

    def test_reserved_v2_interfaces_expose_stable_drafts(self) -> None:
        result = self.adapter.describe_reserved_v2_interfaces(str(self.project_path))

        self.assertTrue(result.success)
        self.assertIn("simulation", result.data)
        self.assertTrue(result.data["simulation"]["depends_on_architecture_contract"])
        self.assertIn("capture_csv", result.data["ila_debug"]["outputs"])
        self.assertIn("constraint_patch_path", result.data["timing_closure"]["outputs"])
        self.assertIn("minimal Native ILA insertion/build/download closure", result.data["ila_debug"]["notes"][0])

    def test_build_native_ila_minimal_generates_bitstream_and_ltx(self) -> None:
        result = self.adapter.build_native_ila_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=NativeIlaMinimalSpec(),
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        rtl_path = Path(result.data["ila_debug"]["rtl_path"])
        xci_path = Path(result.data["ila_debug"]["xci_path"])
        bitstream_path = Path(result.data["ila_debug"]["bitstream_path"])
        ltx_path = Path(result.data["ila_debug"]["ltx_path"])
        self.assertTrue(rtl_path.exists())
        self.assertTrue(xci_path.exists())
        self.assertTrue(bitstream_path.exists())
        self.assertTrue(ltx_path.exists())
        rtl_text = rtl_path.read_text(encoding="utf-8")
        self.assertIn("STARTUPE2 startup_inst", rtl_text)
        self.assertIn(".probe0(counter_value)", rtl_text)
        self.assertEqual(result.metrics["wns"], 0.333)
        self.assertEqual(len(result.data["design_deltas"]), 3)
        self.assertEqual(result.data["evidence_bundles"][2]["domain"], "implementation")

    def test_execute_ila_debug_minimal_generates_metadata_and_capture_summary(self) -> None:
        spec = IlaDebugMinimalSpec(
            hw_server_url="127.0.0.1:3121",
            hw_target_substring="210512180081",
        )

        result = self.adapter.execute_ila_debug_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertTrue(result.data["design_deltas"])
        self.assertTrue(Path(result.data["ila_debug"]["metadata_path"]).exists())
        self.assertTrue(Path(result.data["ila_debug"]["capture_summary_path"]).exists())
        self.assertEqual(result.data["ila_debug"]["capture_summary"]["status"], "ready_for_capture_upload")
        self.assertEqual(result.data["evidence_bundles"][-1]["domain"], "ila")
        self.assertEqual(result.metrics["hw_ila_count"], 1)
        self.assertTrue(result.metrics["capture_ready"])

    def test_execute_ila_debug_minimal_can_emit_replayable_trace_or_hardware_only_findings(self) -> None:
        replayable_spec = IlaDebugMinimalSpec(
            hw_server_url="127.0.0.1:3121",
            hw_target_substring="210512180081",
            analysis_focus=("reproducible_behavior_trace",),
        )
        replayable_result = self.adapter.execute_ila_debug_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=replayable_spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(replayable_result.success)
        self.assertEqual(replayable_result.data["evidence_bundles"][-1]["findings"][0]["category"], "reproducible_behavior_trace")

        hardware_only_spec = IlaDebugMinimalSpec(
            hw_server_url="127.0.0.1:3121",
            hw_target_substring="210512180081",
            analysis_focus=("hardware_only_symptom",),
        )
        hardware_only_result = self.adapter.execute_ila_debug_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=hardware_only_spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(hardware_only_result.success)
        self.assertEqual(hardware_only_result.data["evidence_bundles"][-1]["findings"][0]["category"], "hardware_only_symptom")

    def test_execute_ila_debug_minimal_can_emit_timing_like_runtime_findings(self) -> None:
        spec = IlaDebugMinimalSpec(
            hw_server_url="127.0.0.1:3121",
            hw_target_substring="210512180081",
            analysis_focus=("timing_like_runtime_issue",),
            clock_domain="sys_clk",
            path_group="data_path",
        )

        result = self.adapter.execute_ila_debug_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        evidence = result.data["evidence_bundles"][-1]
        self.assertEqual(evidence["domain"], "ila")
        self.assertEqual(evidence["findings"][0]["category"], "timing_like_runtime_issue")
        self.assertIn("clock_domain:sys_clk", evidence["subject_refs"])
        self.assertIn("path_group:data_path", evidence["subject_refs"])
        self.assertTrue(evidence["metrics"]["clock_domain_mapped"])
        self.assertTrue(evidence["metrics"]["path_group_mapped"])

    def test_execute_timing_closure_minimal_can_emit_localized_hotspot_findings(self) -> None:
        spec = TimingClosureMinimalSpec(
            goal="Reach non-negative WNS on the primary clock.",
            constraint_strategy="localized_hotspot_analysis",
            candidate_constraints=["create_clock -name sys_clk -period 10.000 [get_ports clk]"],
            analysis_focus=["localized_hotspot"],
            hotspot_ip_candidates=["axi_pipe_stage"],
            hotspot_scope="ip",
            ai_managed_target=True,
        )

        result = self.adapter.execute_timing_closure_minimal(
            self.toolchain,
            project_path=str(self.project_path),
            spec=spec,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        evidence = result.data["evidence_bundles"][0]
        self.assertEqual(evidence["domain"], "timing")
        categories = [item["category"] for item in evidence["findings"]]
        self.assertIn("localized_hotspot", categories)
        self.assertIn("ip:axi_pipe_stage", evidence["subject_refs"])
        self.assertEqual(evidence["metrics"]["hotspot_scope"], "ip")
        self.assertEqual(evidence["metrics"]["localized_target_count"], 1)

    def test_program_hardware_device_returns_detected_hw_ila_metadata(self) -> None:
        artifact_root = self.root / "hardware"
        bitstream_path = artifact_root / "demo.bit"
        ltx_path = artifact_root / "demo.ltx"
        artifact_root.mkdir(parents=True, exist_ok=True)
        bitstream_path.write_text("BIT\n", encoding="utf-8")
        ltx_path.write_text("LTX\n", encoding="utf-8")

        result = self.adapter.program_hardware_device(
            self.toolchain,
            bitstream_path=str(bitstream_path),
            ltx_path=str(ltx_path),
            hw_server_url="127.0.0.1:3121",
            hw_target_substring="210512180081",
            device_part="xc7z020",
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )

        self.assertTrue(result.success)
        self.assertEqual(result.metrics["hw_ila_count"], 1)
        self.assertEqual(result.data["device_part"], "xc7z020")
        self.assertIn("u_ila_0", result.data["hw_ila_names"])


if __name__ == "__main__":
    unittest.main()

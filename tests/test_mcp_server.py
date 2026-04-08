from __future__ import annotations

import shutil
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.mcp import FpgaMcpServer
from fpga_mcp.orchestration import Orchestrator, ToolchainCandidate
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
    def __init__(self, *, fail_operation: str | None = None, fail_message: str = "") -> None:
        self.fail_operation = fail_operation
        self.fail_message = fail_message

    def run(self, action) -> CommandExecution:
        if self.fail_operation == action.operation:
            return CommandExecution(success=False, return_code=1, stdout="", stderr=self.fail_message)

        context = action.context
        project_path = Path(context.get("project_path", "")) if context.get("project_path") else None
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
            _write_project(project_path, part="xc7z020clg400-1", top="top", sources=current_sources, constraints=current_constraints)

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


class McpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.base_tmp = Path(__file__).resolve().parents[1] / ".tmp_tests"
        self.base_tmp.mkdir(parents=True, exist_ok=True)
        self.root = self.base_tmp / f"mcp_{uuid4().hex[:8]}"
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

    def make_server(self, *, fail_operation: str | None = None, fail_message: str = "") -> FpgaMcpServer:
        session_manager = InMemoryVivadoSessionManager(
            launcher=NoopVivadoGuiLauncher(),
            driver=CallableVivadoGuiDriver(lambda *_args, **_kwargs: True),
        )
        orchestrator = Orchestrator(
            available_toolchains=self.toolchains,
            session_manager=session_manager,
            session_runner_factory=lambda _session: FakeSessionRunner(
                fail_operation=fail_operation,
                fail_message=fail_message,
            ),
        )
        return FpgaMcpServer(orchestrator)

    def test_list_methods_matches_documented_v1_methods(self) -> None:
        server = self.make_server()
        methods = {item["name"]: item["mode"] for item in server.list_methods()}
        documented_methods: set[str] = set()
        methods_doc = Path(__file__).resolve().parents[1] / "docs" / "mcp" / "V1_MCP_METHODS.md"
        for line in methods_doc.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped.startswith("| `"):
                continue
            documented_methods.add(stripped.split("`")[1])

        self.assertEqual(set(methods), documented_methods)
        self.assertEqual(methods["close_project"], "sync")
        self.assertEqual(methods["cancel_task"], "sync")
        self.assertEqual(methods["remove_project_reference"], "async")
        self.assertNotIn("open_block_design", methods)
        self.assertNotIn("run_simulation", methods)

    def test_open_project_requires_binding_then_accepts_replayed_request(self) -> None:
        server = self.make_server()
        first = server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        self.assertEqual(first["status"], "requires_user_input")

        binding = server.invoke(
            "set_toolchain_binding",
            {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"},
        )
        self.assertEqual(binding["status"], "ok")

        replay = server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        self.assertEqual(replay["status"], "accepted")
        self.assertEqual(replay["task"]["state"], "succeeded")

    def test_sync_and_async_method_shapes_are_distinct(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})

        close_response = server.invoke("close_project", {"workspace_id": "ws_demo"})
        self.assertEqual(close_response["status"], "ok")
        self.assertIn("closed_project_path", close_response["result"])

        remove_response = server.invoke(
            "remove_project_reference",
            {"workspace_id": "ws_demo", "paths": [str(self.source_path)]},
        )
        self.assertEqual(remove_response["status"], "accepted")
        self.assertEqual(remove_response["task"]["task_type"], "remove_project_reference")

    def test_report_queries_are_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        server.invoke("run_implementation", {"workspace_id": "ws_demo"})

        timing = server.invoke("read_timing_summary", {"workspace_id": "ws_demo"})
        utilization = server.invoke("read_utilization_summary", {"workspace_id": "ws_demo"})

        self.assertEqual(timing["status"], "accepted")
        self.assertEqual(utilization["status"], "accepted")
        self.assertEqual(utilization["task"]["task_type"], "read_utilization_summary")
        self.assertIsNone(utilization["task"]["visible_step"])

        task = server.invoke("get_task", {"task_id": utilization["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertIn("resources", task["result"]["result"]["outputs"]["data"])

    def test_generate_bitstream_is_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})

        bitstream = server.invoke("generate_bitstream", {"workspace_id": "ws_demo"})

        self.assertEqual(bitstream["status"], "accepted")
        self.assertEqual(bitstream["task"]["task_type"], "generate_bitstream")
        task = server.invoke("get_task", {"task_id": bitstream["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertEqual(task["result"]["result"]["visible_step_status"]["step"], "bitstream_completed")
        self.assertTrue(task["result"]["result"]["outputs"]["artifact_paths"][0].endswith(".bit"))

    def test_configure_debug_ila_is_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})

        response = server.invoke(
            "configure_debug_ila",
            {
                "workspace_id": "ws_demo",
                "clock_port": "clk",
                "probe_ports": ["led0", "led1", "led2"],
            },
        )

        self.assertEqual(response["status"], "accepted")
        task = server.invoke("get_task", {"task_id": response["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertEqual(task["result"]["result"]["state"], "succeeded")
        self.assertEqual(task["result"]["result"]["visible_step_status"]["step"], "project_opened")
        self.assertEqual(task["result"]["result"]["outputs"]["data"]["probe_ports"], ["led0", "led1", "led2"])

    def test_download_bitstream_is_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        server.invoke("generate_bitstream", {"workspace_id": "ws_demo"})

        download = server.invoke(
            "download_bitstream",
            {"workspace_id": "ws_demo", "hw_server_url": "127.0.0.1:3121"},
        )

        self.assertEqual(download["status"], "accepted")
        self.assertEqual(download["task"]["task_type"], "download_bitstream")
        task = server.invoke("get_task", {"task_id": download["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertEqual(task["result"]["result"]["state"], "succeeded")
        self.assertEqual(task["result"]["result"]["visible_step_status"]["step"], "project_opened")
        self.assertEqual(task["result"]["result"]["outputs"]["data"]["device_part"], "xc7z020clg400-1")
        self.assertTrue(task["result"]["result"]["outputs"]["data"]["ltx_path"].endswith(".ltx"))

    def test_probe_hardware_is_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})

        probe = server.invoke(
            "probe_hardware",
            {"workspace_id": "ws_demo", "hw_server_url": "127.0.0.1:3121"},
        )

        self.assertEqual(probe["status"], "accepted")
        self.assertEqual(probe["task"]["task_type"], "probe_hardware")
        task = server.invoke("get_task", {"task_id": probe["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertEqual(task["result"]["result"]["state"], "succeeded")
        self.assertEqual(task["result"]["result"]["outputs"]["data"]["program_file"], "D:/repo/demo/demo.bit")

    def test_capture_ila_is_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})

        capture = server.invoke(
            "capture_ila",
            {"workspace_id": "ws_demo", "hw_server_url": "127.0.0.1:3121"},
        )

        self.assertEqual(capture["status"], "accepted")
        self.assertEqual(capture["task"]["task_type"], "capture_ila")
        task = server.invoke("get_task", {"task_id": capture["task_id"]})
        self.assertEqual(task["status"], "ok")
        self.assertEqual(task["result"]["result"]["state"], "succeeded")
        self.assertEqual(task["result"]["result"]["visible_step_status"]["step"], "ila_capture_opened")
        self.assertEqual(task["result"]["result"]["outputs"]["data"]["selected_hw_ila"], "u_ila_leds")

    def test_close_project_clears_session_project_context(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})

        open_response = server.invoke(
            "open_project",
            {"workspace_id": "ws_demo", "project_path": str(self.project_path)},
        )
        self.assertEqual(open_response["status"], "accepted")

        close_response = server.invoke("close_project", {"workspace_id": "ws_demo"})
        snapshot = server.invoke("get_session_snapshot", {"workspace_id": "ws_demo"})

        self.assertEqual(close_response["status"], "ok")
        self.assertEqual(snapshot["status"], "ok")
        self.assertIsNone(snapshot["result"]["session"]["project_path"])
        self.assertIsNone(snapshot["result"]["session"]["last_visible_step"])
        self.assertIsNone(snapshot["result"]["session"]["last_target_context"])

    def test_task_queries_and_cancel_are_available_via_mcp(self) -> None:
        server = self.make_server()
        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        accepted = server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        task_id = accepted["task_id"]

        get_response = server.invoke("get_task", {"task_id": task_id})
        list_response = server.invoke("list_tasks", {"workspace_id": "ws_demo"})
        cancel_response = server.invoke("cancel_task", {"task_id": task_id})
        snapshot = server.invoke("get_session_snapshot", {"workspace_id": "ws_demo"})

        self.assertEqual(get_response["status"], "ok")
        self.assertEqual(get_response["result"]["task"]["task_id"], task_id)
        self.assertEqual(list_response["status"], "ok")
        self.assertEqual(len(list_response["result"]["tasks"]), 1)
        self.assertEqual(cancel_response["status"], "ok")
        self.assertIn(cancel_response["result"]["state"], {"succeeded", "canceled"})
        self.assertEqual(snapshot["status"], "ok")
        self.assertEqual(snapshot["result"]["workspace_id"], "ws_demo")

    def test_param_validation_and_error_mapping_are_structured(self) -> None:
        server = self.make_server(fail_operation="run_synthesis", fail_message="license checkout failed")
        invalid = server.invoke("open_project", {"workspace_id": "", "project_path": str(self.project_path)})
        self.assertEqual(invalid["status"], "error")
        self.assertEqual(invalid["error"]["category"], "validation_error")

        server.invoke("set_toolchain_binding", {"workspace_id": "ws_demo", "toolchain_id": "vivado_2025_2"})
        server.invoke("open_project", {"workspace_id": "ws_demo", "project_path": str(self.project_path)})
        accepted = server.invoke("run_synthesis", {"workspace_id": "ws_demo"})
        task_id = accepted["task_id"]
        task = server.invoke("get_task", {"task_id": task_id})
        self.assertEqual(task["result"]["result"]["error"]["code"], "VIVADO_LICENSE_UNAVAILABLE")
        self.assertEqual(task["result"]["result"]["error"]["category"], "environment_error")

    def test_method_not_found_returns_structured_error(self) -> None:
        server = self.make_server()
        response = server.invoke("open_block_design", {})
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["error"]["code"], "METHOD_NOT_FOUND")
        self.assertEqual(response["error"]["category"], "validation_error")

    def test_stage_g_smoke_mcp_shells_and_errors(self) -> None:
        server = self.make_server()

        methods = {item["name"] for item in server.list_methods()}
        documented_methods: set[str] = set()
        methods_doc = Path(__file__).resolve().parents[1] / "docs" / "mcp" / "V1_MCP_METHODS.md"
        for line in methods_doc.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("| `"):
                documented_methods.add(stripped.split("`")[1])
        self.assertEqual(methods, documented_methods)

        sync_response = server.invoke("discover_toolchains", {})
        self.assertEqual(sync_response["status"], "ok")
        self.assertIn("toolchains", sync_response["result"])

        requires_binding = server.invoke(
            "open_project",
            {"workspace_id": "ws_smoke", "project_path": str(self.project_path)},
        )
        self.assertEqual(requires_binding["status"], "requires_user_input")
        selected_toolchain_id = requires_binding["candidate_toolchains"][0]["toolchain_id"]

        binding = server.invoke(
            "set_toolchain_binding",
            {"workspace_id": "ws_smoke", "toolchain_id": selected_toolchain_id},
        )
        self.assertEqual(binding["status"], "ok")

        accepted = server.invoke(
            "open_project",
            {"workspace_id": "ws_smoke", "project_path": str(self.project_path)},
        )
        self.assertEqual(accepted["status"], "accepted")
        self.assertEqual(accepted["task"]["state"], "succeeded")

        missing_method = server.invoke("open_block_design", {})
        self.assertEqual(missing_method["status"], "error")
        self.assertEqual(missing_method["error"]["code"], "METHOD_NOT_FOUND")

        invalid_params = server.invoke("add_sources", {"workspace_id": "ws_smoke", "paths": [""]})
        self.assertEqual(invalid_params["status"], "error")
        self.assertEqual(invalid_params["error"]["category"], "validation_error")


if __name__ == "__main__":
    unittest.main()

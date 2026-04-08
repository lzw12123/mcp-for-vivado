import base64
import os
import socketserver
import threading
import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from fpga_mcp.orchestration import VisibleStep
from fpga_mcp.session import (
    CallableVivadoGuiDriver,
    InMemoryVivadoSessionManager,
    NoopVivadoGuiLauncher,
    SessionLaunchResult,
    TclSocketVivadoGuiDriver,
    VivadoSessionHealth,
    VivadoSessionState,
    resolve_visible_step_route,
)
from fpga_mcp.session.manager import _build_navigation_script


class DeadLauncher(NoopVivadoGuiLauncher):
    def launch(self, request):
        result = super().launch(request)
        return SessionLaunchResult(
            process_id=-1,
            command=result.command,
            cwd=result.cwd,
            control_port=result.control_port,
            session_dir=result.session_dir,
            bootstrap_script_path=result.bootstrap_script_path,
            metadata_path=result.metadata_path,
        )


class _SocketHandler(socketserver.StreamRequestHandler):
    def handle(self) -> None:
        line = self.rfile.readline().decode("utf-8").strip()
        server = self.server
        if line == "PING":
            self.wfile.write(b"OK\tPONG\n")
            self.wfile.flush()
            return
        if line.startswith("EVAL "):
            payload = line[5:]
            script = base64.b64decode(payload.encode("ascii")).decode("utf-8")
            server.received_scripts.append(script)
            self.wfile.write(b"OK\tNAVIGATED\n")
            self.wfile.flush()
            return
        self.wfile.write(b"ERR\tUNKNOWN\n")
        self.wfile.flush()


class FakeVivadoSocketServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _SocketHandler)
        self.received_scripts: list[str] = []
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()

    @property
    def port(self) -> int:
        return self.server_address[1]

    def close(self) -> None:
        self.shutdown()
        self.server_close()
        self._thread.join(timeout=2.0)


class SocketLauncher(NoopVivadoGuiLauncher):
    def __init__(self, server: FakeVivadoSocketServer) -> None:
        self.server = server

    def launch(self, request):
        result = super().launch(request)
        return SessionLaunchResult(
            process_id=os.getpid(),
            command=result.command,
            cwd=result.cwd,
            control_port=self.server.port,
        )


class SessionManagerTests(unittest.TestCase):
    def test_workspace_reuses_single_primary_session(self) -> None:
        manager = InMemoryVivadoSessionManager(
            launcher=NoopVivadoGuiLauncher(),
            driver=CallableVivadoGuiDriver(lambda *_args, **_kwargs: True),
        )

        first = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_open",
        )
        manager.release_session(first.session.session_id, "task_open")
        second = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_synth",
        )

        self.assertFalse(first.reused)
        self.assertTrue(second.reused)
        self.assertEqual(first.session.session_id, second.session.session_id)

    def test_probe_marks_session_lost_when_process_is_dead(self) -> None:
        manager = InMemoryVivadoSessionManager(
            launcher=DeadLauncher(),
            driver=CallableVivadoGuiDriver(lambda *_args, **_kwargs: True),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_open",
        )

        probe = manager.probe_session(acquire.session.session_id)
        self.assertEqual(probe.state, VivadoSessionState.LOST)
        self.assertEqual(probe.health, VivadoSessionHealth.LOST)

    def test_gui_failure_degrades_but_does_not_close_session(self) -> None:
        manager = InMemoryVivadoSessionManager(
            launcher=NoopVivadoGuiLauncher(),
            driver=CallableVivadoGuiDriver(lambda *_args, **_kwargs: False),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_sync",
        )

        result = manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.SYNTHESIS_COMPLETED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=["D:/repo/demo/top.runs/synth_1/runme.log"],
        )
        session = manager.get_session(acquire.session.session_id)
        self.assertFalse(result.success)
        self.assertTrue(result.degraded)
        self.assertEqual(session.state, VivadoSessionState.DEGRADED)

    def test_release_preserves_degraded_state_after_visibility_failure(self) -> None:
        manager = InMemoryVivadoSessionManager(
            launcher=NoopVivadoGuiLauncher(),
            driver=CallableVivadoGuiDriver(lambda *_args, **_kwargs: False),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_sync",
        )

        manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.SYNTHESIS_COMPLETED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=["D:/repo/demo/top.runs/synth_1/runme.log"],
        )
        manager.release_session(acquire.session.session_id, "task_sync")

        session = manager.get_session(acquire.session.session_id)
        self.assertEqual(session.state, VivadoSessionState.DEGRADED)
        self.assertEqual(session.health, VivadoSessionHealth.DEGRADED)

    def test_block_design_step_has_mapping_and_syncs(self) -> None:
        server = FakeVivadoSocketServer()
        self.addCleanup(server.close)
        manager = InMemoryVivadoSessionManager(
            launcher=SocketLauncher(server),
            driver=TclSocketVivadoGuiDriver(),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2018_3",
            tool_name="Vivado",
            version="2018.3",
            install_path="C:/Xilinx/Vivado/2018.3",
            executable_path="C:/Xilinx/Vivado/2018.3/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_bd",
        )

        route = resolve_visible_step_route(VisibleStep.BLOCK_DESIGN_OPENED, "2018.3")
        result = manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.BLOCK_DESIGN_OPENED,
            project_path="D:/repo/demo/top.xpr",
            file_paths=["D:/repo/demo/design_1.bd"],
        )
        self.assertTrue(route.implemented)
        self.assertTrue(result.success)
        self.assertGreater(len(server.received_scripts), 0)
        self.assertIn("open_bd_design", server.received_scripts[-1])
        self.assertIn("design_1.bd", server.received_scripts[-1])

    def test_default_driver_sends_real_tcl_navigation_commands(self) -> None:
        server = FakeVivadoSocketServer()
        self.addCleanup(server.close)
        manager = InMemoryVivadoSessionManager(
            launcher=SocketLauncher(server),
            driver=TclSocketVivadoGuiDriver(),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_nav",
        )

        result = manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.SOURCES_UPDATED,
            project_path="D:/repo/demo/top.xpr",
            file_paths=["D:/repo/demo/rtl/top.v"],
        )

        self.assertTrue(result.success)
        self.assertGreater(len(server.received_scripts), 0)
        self.assertIn("fpga_mcp_ensure_project_open", server.received_scripts[-1])
        self.assertIn("open_files", server.received_scripts[-1])
        self.assertIn("top.v", server.received_scripts[-1])
        self.assertNotIn("catch {open_project {D:/repo/demo/top.xpr}}", server.received_scripts[-1])

    def test_project_opened_navigation_does_not_reopen_project(self) -> None:
        server = FakeVivadoSocketServer()
        self.addCleanup(server.close)
        manager = InMemoryVivadoSessionManager(
            launcher=SocketLauncher(server),
            driver=TclSocketVivadoGuiDriver(),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_open",
        )

        result = manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.PROJECT_OPENED,
            project_path="D:/repo/demo/top.xpr",
        )

        self.assertTrue(result.success)
        self.assertGreater(len(server.received_scripts), 0)
        self.assertNotIn("fpga_mcp_ensure_project_open {D:/repo/demo/top.xpr}", server.received_scripts[-1])
        self.assertIn("current_project", server.received_scripts[-1])

    def test_simulation_result_navigation_prefers_project_reuse_and_launch(self) -> None:
        server = FakeVivadoSocketServer()
        self.addCleanup(server.close)
        manager = InMemoryVivadoSessionManager(
            launcher=SocketLauncher(server),
            driver=TclSocketVivadoGuiDriver(),
        )
        acquire = manager.ensure_session(
            workspace_id="ws_demo",
            toolchain_id="vivado_2025_2",
            tool_name="Vivado",
            version="2025.2",
            install_path="C:/Xilinx/Vivado/2025.2",
            executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
            platform="windows",
            project_path="D:/repo/demo/top.xpr",
            lease_owner_task_id="task_sim",
        )

        result = manager.sync_visible_step(
            acquire.session.session_id,
            VisibleStep.SIMULATION_RESULT_OPENED,
            project_path="D:/repo/demo/top.xpr",
        )

        self.assertTrue(result.success)
        self.assertGreater(len(server.received_scripts), 0)
        self.assertIn("fpga_mcp_ensure_project_open", server.received_scripts[-1])
        self.assertIn("launch_simulation", server.received_scripts[-1])

    def test_ila_routes_exist_for_modern_vivado(self) -> None:
        config_route = resolve_visible_step_route(VisibleStep.ILA_CONFIG_OPENED, "2025.2")
        capture_route = resolve_visible_step_route(VisibleStep.ILA_CAPTURE_OPENED, "2025.2")

        self.assertTrue(config_route.implemented)
        self.assertEqual(config_route.target_context, "hardware_ila_config_view")
        self.assertIn("Hardware Manager", config_route.preferred_views)
        self.assertTrue(capture_route.implemented)
        self.assertEqual(capture_route.target_context, "hardware_ila_capture_view")
        self.assertIn("display_hw_ila_data", capture_route.tcl_hints)

    def test_build_navigation_uses_project_reuse_helper_before_design_views(self) -> None:
        script = _build_navigation_script(
            VisibleStep.IMPLEMENTATION_COMPLETED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=[],
            file_paths=[],
        )

        self.assertIn("fpga_mcp_ensure_project_open {D:/repo/demo/top.xpr}", script)
        self.assertIn("string equal -nocase", script)
        self.assertIn("open_impl_design", script)

    def test_bitstream_navigation_uses_project_reuse_helper_before_design_views(self) -> None:
        script = _build_navigation_script(
            VisibleStep.BITSTREAM_COMPLETED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=[],
            file_paths=[],
        )

        self.assertIn("fpga_mcp_ensure_project_open {D:/repo/demo/top.xpr}", script)
        self.assertIn("open_run impl_1", script)
        self.assertIn("open_impl_design", script)
        self.assertIn('set fpga_mcp_nav_result "bitstream_completed"', script)

    def test_build_navigation_supports_v2_block_sim_and_ila_steps(self) -> None:
        bd_script = _build_navigation_script(
            VisibleStep.BLOCK_DESIGN_OPENED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=[],
            file_paths=["D:/repo/demo/design_1.bd"],
        )
        sim_script = _build_navigation_script(
            VisibleStep.SIMULATION_RESULT_OPENED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=[],
            file_paths=[],
        )
        ila_script = _build_navigation_script(
            VisibleStep.ILA_CAPTURE_OPENED,
            project_path=None,
            report_paths=[],
            file_paths=["hw_ila_1"],
        )

        self.assertIn("fpga_mcp_resolve_bd_design", bd_script)
        self.assertIn("open_bd_design", bd_script)
        self.assertIn("launch_simulation", sim_script)
        self.assertIn("fpga_mcp_ensure_hw_context", ila_script)
        self.assertIn('proc fpga_mcp_select_hw_device {{part_hint "xc7z020"}}', ila_script)
        self.assertIn("global fpga_mcp_active_hw_device", ila_script)
        self.assertIn("current_hw_device $fpga_mcp_active_hw_device", ila_script)
        self.assertIn("refresh_hw_device $fpga_mcp_active_hw_device", ila_script)
        self.assertIn("refresh_hw_ila $fpga_mcp_hw_ila", ila_script)
        self.assertIn("upload_hw_ila_data", ila_script)

    def test_navigation_scripts_finish_without_top_level_return(self) -> None:
        project_script = _build_navigation_script(
            VisibleStep.PROJECT_OPENED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=[],
            file_paths=[],
        )
        timing_script = _build_navigation_script(
            VisibleStep.TIMING_REPORT_OPENED,
            project_path="D:/repo/demo/top.xpr",
            report_paths=["D:/repo/demo/reports/timing_summary.rpt"],
            file_paths=[],
        )

        self.assertNotIn('return "project_opened"', project_script)
        self.assertNotIn('return "timing_report_opened"', timing_script)
        self.assertIn('set fpga_mcp_nav_result "project_opened"', project_script)
        self.assertIn('set fpga_mcp_nav_result "timing_report_opened"', timing_script)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from fpga_mcp.mcp import stdio_server
from fpga_mcp.toolchain import DetectedToolchain, SupportedPlatform


class _FakeAdapter:
    def __init__(self) -> None:
        self.discover_calls: list[str | None] = []
        self.search_paths: list[list[str] | None] = []

    def discover_toolchains(self, search_paths: list[str] | None = None, platform_name: str | None = None):
        self.discover_calls.append(platform_name)
        self.search_paths.append(search_paths)
        return [
            DetectedToolchain(
                toolchain_id="vivado_2025_2",
                tool_name="Vivado",
                version="2025.2",
                install_path="C:/Xilinx/Vivado/2025.2",
                executable_path="C:/Xilinx/Vivado/2025.2/bin/vivado.bat",
                platform=SupportedPlatform.WINDOWS,
                capabilities=["project", "simulation"],
            ),
            DetectedToolchain(
                toolchain_id="vivado_2020_2",
                tool_name="Vivado",
                version="2020.2",
                install_path="C:/Xilinx/Vivado/2020.2",
                executable_path="C:/Xilinx/Vivado/2020.2/bin/vivado.bat",
                platform=SupportedPlatform.WINDOWS,
                capabilities=["project", "simulation"],
            ),
            DetectedToolchain(
                toolchain_id="vivado_2018_3",
                tool_name="Vivado",
                version="2018.3",
                install_path="C:/Xilinx/Vivado/2018.3",
                executable_path="C:/Xilinx/Vivado/2018.3/bin/vivado.bat",
                platform=SupportedPlatform.WINDOWS,
                capabilities=["project", "simulation"],
            ),
        ]


class StdioServerAssemblyTests(unittest.TestCase):
    def tearDown(self) -> None:
        stdio_server.create_public_server.cache_clear()
        os.environ.pop("FPGA_MCP_VIVADO_SEARCH_PATHS", None)

    def test_create_public_server_wires_execution_bridge_and_registers_toolchains(self) -> None:
        fake_adapter = _FakeAdapter()

        with patch.object(stdio_server, "VivadoV2Adapter", return_value=fake_adapter), patch.object(
            stdio_server, "InMemoryVivadoSessionManager", return_value=object()
        ):
            server = stdio_server.create_public_server()

        self.assertIsNotNone(server.workflow_manager._execution_bridge)
        self.assertEqual(fake_adapter.discover_calls, ["windows"])
        self.assertEqual(fake_adapter.search_paths, [[]])
        self.assertEqual(
            server.workflow_manager._execution_bridge._execution_mode.value,
            "launch_gui",
        )
        registry = server.workflow_manager._execution_bridge._toolchain_registry
        self.assertEqual(
            sorted(registry),
            ["vivado_2018_3", "vivado_2020_2", "vivado_2025_2"],
        )

    def test_create_public_server_uses_configured_search_paths(self) -> None:
        fake_adapter = _FakeAdapter()
        os.environ["FPGA_MCP_VIVADO_SEARCH_PATHS"] = r"C:\Xilinx\Vivado\2018.3;D:\Xilinx\Vivado\2025.2"

        with patch.object(stdio_server, "VivadoV2Adapter", return_value=fake_adapter), patch.object(
            stdio_server, "InMemoryVivadoSessionManager", return_value=object()
        ):
            stdio_server.create_public_server()

        self.assertEqual(
            fake_adapter.search_paths,
            [[r"C:\Xilinx\Vivado\2018.3", r"D:\Xilinx\Vivado\2025.2"]],
        )

    def test_execution_bridge_can_persist_and_remove_custom_toolchains(self) -> None:
        fake_adapter = _FakeAdapter()

        with patch.object(stdio_server, "VivadoV2Adapter", return_value=fake_adapter), patch.object(
            stdio_server, "InMemoryVivadoSessionManager", return_value=object()
        ), patch.object(stdio_server, "_persist_custom_toolchain") as persist_mock, patch.object(
            stdio_server, "_remove_custom_toolchain"
        ) as remove_mock:
            server = stdio_server.create_public_server()
            bridge = server.workflow_manager._execution_bridge
            toolchain = bridge.register_toolchain_from_path(r"D:\Xilinx\Vivado\2025.2", platform_name="windows")
            removed = bridge.remove_registered_toolchain("vivado_2025_2")

        self.assertIsNotNone(toolchain)
        persist_mock.assert_called_once()
        remove_mock.assert_called_once_with("vivado_2025_2")
        self.assertTrue(removed)

    def test_stdio_server_lists_public_methods_from_configured_public_server(self) -> None:
        fake_adapter = _FakeAdapter()

        with patch.object(stdio_server, "VivadoV2Adapter", return_value=fake_adapter), patch.object(
            stdio_server, "InMemoryVivadoSessionManager", return_value=object()
        ):
            mcp = stdio_server.create_stdio_server()

        tools = {tool.name for tool in mcp._tool_manager.list_tools()}
        self.assertIn("run_simulation", tools)
        self.assertIn("design_ip", tools)
        self.assertIn("get_workflow_events", tools)


if __name__ == "__main__":
    unittest.main()

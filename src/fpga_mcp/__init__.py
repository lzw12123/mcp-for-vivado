"""FPGA MCP package."""

from .mcp import FpgaMcpServer, FpgaMcpV2DraftServer, FpgaMcpV2PublicServer

__version__ = "2.0.0"

__all__ = ["FpgaMcpServer", "FpgaMcpV2DraftServer", "FpgaMcpV2PublicServer", "__version__"]

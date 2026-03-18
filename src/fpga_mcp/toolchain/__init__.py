"""Vivado toolchain adapter package for FPGA MCP v1."""

from .discovery import VivadoToolchainDiscovery, detect_platform, is_supported_version, make_toolchain_id, parse_version
from .error_mapping import map_native_error
from .models import (
    AdapterOperationResult,
    CommandExecution,
    DetectedToolchain,
    PreparedVivadoAction,
    ProjectSummary,
    ResourceUsage,
    SupportedPlatform,
    TimingSummary,
    UtilizationSummary,
    VivadoCommandSpec,
    VivadoExecutionMode,
)
from .project_parser import VivadoProjectFileParser
from .report_parser import VivadoReportParser
from .vivado_adapter import SubprocessVivadoRunner, VivadoAdapter, VivadoCommandBuilder, VivadoRunner

__all__ = [
    "AdapterOperationResult",
    "CommandExecution",
    "DetectedToolchain",
    "PreparedVivadoAction",
    "ProjectSummary",
    "ResourceUsage",
    "SubprocessVivadoRunner",
    "SupportedPlatform",
    "TimingSummary",
    "UtilizationSummary",
    "VivadoAdapter",
    "VivadoCommandBuilder",
    "VivadoCommandSpec",
    "VivadoExecutionMode",
    "VivadoProjectFileParser",
    "VivadoReportParser",
    "VivadoRunner",
    "VivadoToolchainDiscovery",
    "detect_platform",
    "is_supported_version",
    "make_toolchain_id",
    "map_native_error",
    "parse_version",
]

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from fpga_mcp.orchestration.models import ErrorCategory, TaskStage

from .discovery import VivadoToolchainDiscovery, is_supported_version
from .error_mapping import map_native_error
from .models import (
    AdapterOperationResult,
    CommandExecution,
    DetectedToolchain,
    PreparedVivadoAction,
    VivadoCommandSpec,
    VivadoExecutionMode,
    normalize_path,
)
from .project_parser import VivadoProjectFileParser
from .report_parser import VivadoReportParser


class VivadoRunner(Protocol):
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        ...


class SubprocessVivadoRunner:
    def run(self, action: PreparedVivadoAction) -> CommandExecution:
        if action.command is None:
            msg = "Session runner does not support subprocess execution without a command."
            raise RuntimeError(msg)

        kwargs: dict[str, object] = {
            "cwd": action.command.cwd,
            "env": {**os.environ, **action.command.env},
            "capture_output": True,
            "text": True,
            "check": False,
        }
        if action.command.suppress_console_window and hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        completed = subprocess.run(action.command.argv, **kwargs)
        return CommandExecution(
            success=completed.returncode == 0,
            return_code=completed.returncode,
            stdout=completed.stdout,
            stderr=completed.stderr,
            launched_process_id=None,
        )


class VivadoCommandBuilder:
    def build(
        self,
        toolchain: DetectedToolchain,
        *,
        execution_mode: VivadoExecutionMode,
        script_path: str,
        cwd: str | None = None,
        log_path: str | None = None,
        journal_path: str | None = None,
    ) -> VivadoCommandSpec | None:
        if execution_mode is VivadoExecutionMode.SESSION_SCRIPT:
            return None

        argv = [
            toolchain.executable_path,
            "-mode",
            "gui",
            "-source",
            script_path,
        ]
        if log_path:
            argv.extend(["-log", log_path])
        if journal_path:
            argv.extend(["-journal", journal_path])

        return VivadoCommandSpec(
            argv=argv,
            cwd=cwd,
            env={"XILINX_VIVADO": toolchain.install_path},
            execution_mode=execution_mode,
            suppress_console_window=toolchain.platform.value == "windows",
            script_path=script_path,
            log_path=log_path,
            journal_path=journal_path,
        )


class VivadoAdapter:
    def __init__(
        self,
        *,
        discovery: VivadoToolchainDiscovery | None = None,
        runner: VivadoRunner | None = None,
        command_builder: VivadoCommandBuilder | None = None,
        project_parser: VivadoProjectFileParser | None = None,
        report_parser: VivadoReportParser | None = None,
    ) -> None:
        self.discovery = discovery or VivadoToolchainDiscovery()
        self.runner = runner or SubprocessVivadoRunner()
        self.command_builder = command_builder or VivadoCommandBuilder()
        self.project_parser = project_parser or VivadoProjectFileParser()
        self.report_parser = report_parser or VivadoReportParser()

    def discover_toolchains(
        self,
        search_paths: list[str] | None = None,
        platform_name: str | None = None,
    ) -> list[DetectedToolchain]:
        return self.discovery.discover(search_paths=search_paths, platform_name=platform_name)

    def create_project(
        self,
        toolchain: DetectedToolchain,
        *,
        project_dir: str,
        project_name: str,
        part_or_board: str,
        top: str | None = None,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        if not is_supported_version(toolchain.version):
            return self._validation_failure(
                "UNSUPPORTED_TOOLCHAIN_VERSION",
                "Vivado version is below the supported baseline.",
                toolchain.install_path,
            )

        normalized_project_dir = normalize_path(project_dir)
        project_path = normalize_path(Path(normalized_project_dir) / f"{project_name}.xpr")
        if Path(project_path).exists():
            return self._validation_failure(
                "PROJECT_ALREADY_EXISTS",
                "Target project already exists.",
                project_path,
            )

        create_clause = (
            f"create_project {{{project_name}}} {{{normalized_project_dir}}} -board_part {{{part_or_board}}}"
            if ":" in part_or_board
            else f"create_project {{{project_name}}} {{{normalized_project_dir}}} -part {{{part_or_board}}}"
        )
        tcl_lines = [create_clause]
        if top:
            tcl_lines.append(f"set_property top {{{top}}} [current_fileset]")
        tcl_lines.extend(["close_project", "puts {FPGA_MCP_CREATE_PROJECT_DONE}"])
        result = self._execute_operation(
            toolchain=toolchain,
            operation="create_project",
            project_path=project_path,
            script_text="\n".join(tcl_lines) + "\n",
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={
                "project_path": project_path,
                "project_dir": normalized_project_dir,
                "project_name": project_name,
                "part_or_board": part_or_board,
                "top": top,
            },
        )
        if result.success and Path(project_path).exists():
            summary = self.project_parser.get_summary(project_path)
            return self._with_data(result, summary=summary.to_dict())
        return result

    def open_project(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        if not normalized_project_path.endswith(".xpr"):
            return self._validation_failure(
                "INVALID_PROJECT_PATH",
                "Project path must point to a .xpr file.",
                normalized_project_path,
            )
        if not Path(normalized_project_path).exists():
            return self._validation_failure(
                "PROJECT_NOT_FOUND",
                "Project file does not exist.",
                normalized_project_path,
            )

        result = self._execute_operation(
            toolchain=toolchain,
            operation="open_project",
            project_path=normalized_project_path,
            script_text=self._ensure_project_open_clause(normalized_project_path) + "puts {FPGA_MCP_OPEN_PROJECT_DONE}\n",
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path},
        )
        if result.success:
            summary = self.project_parser.get_summary(normalized_project_path)
            return self._with_data(result, summary=summary.to_dict())
        return result

    def close_project(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        return self._execute_operation(
            toolchain=toolchain,
            operation="close_project",
            project_path=normalized_project_path,
            script_text=self._close_current_project_clause() + "puts {FPGA_MCP_CLOSE_PROJECT_DONE}\n",
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path},
        )

    def get_project_summary(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        try:
            summary = self.project_parser.get_summary(normalized_project_path)
        except FileNotFoundError:
            return self._validation_failure("PROJECT_NOT_FOUND", "Project file does not exist.", normalized_project_path)
        except Exception as exc:
            return self._error_result(
                summary="Failed to parse Vivado project file.",
                project_path=normalized_project_path,
                execution_mode=VivadoExecutionMode.LAUNCH_GUI,
                failed_stage=TaskStage.PROJECT_PREPARE,
                raw_message=str(exc),
                default_code="PROJECT_FILE_PARSE_FAILED",
                default_category=ErrorCategory.EXECUTION,
            )

        return AdapterOperationResult(
            success=True,
            summary="Project summary collected successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            data=summary.to_dict(),
        )

    def add_sources(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        paths: list[str],
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._update_project_references(
            toolchain=toolchain,
            operation="add_sources",
            project_path=project_path,
            paths=paths,
            fileset="sources_1",
            execution_mode=execution_mode,
        )

    def add_constraints(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        paths: list[str],
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._update_project_references(
            toolchain=toolchain,
            operation="add_constraints",
            project_path=project_path,
            paths=paths,
            fileset="constrs_1",
            execution_mode=execution_mode,
        )

    def remove_project_reference(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        paths: list[str],
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        normalized_paths = self._validate_file_list(paths)
        if isinstance(normalized_paths, AdapterOperationResult):
            return normalized_paths

        remove_targets = " ".join(f"[get_files {{{path}}}]" for path in normalized_paths)
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"remove_files [list {remove_targets}]\n"
            + self._persist_project_clause(execution_mode)
            + "puts {FPGA_MCP_REMOVE_REFERENCE_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="remove_project_reference",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path, "paths": normalized_paths},
        )
        if result.success:
            summary = self.project_parser.get_summary(normalized_project_path)
            return self._with_data(result, summary=summary.to_dict())
        return result

    def list_sources(self, project_path: str) -> AdapterOperationResult:
        summary = self.get_project_summary(project_path)
        if not summary.success:
            return summary
        return AdapterOperationResult(
            success=True,
            summary="Source list collected successfully.",
            project_path=summary.project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            data={"sources": summary.data["sources"]},
        )

    def list_constraints(self, project_path: str) -> AdapterOperationResult:
        summary = self.get_project_summary(project_path)
        if not summary.success:
            return summary
        return AdapterOperationResult(
            success=True,
            summary="Constraint list collected successfully.",
            project_path=summary.project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            data={"constraints": summary.data["constraints"]},
        )

    def run_synthesis(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        jobs: int = 4,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._run_build_stage(
            toolchain=toolchain,
            operation="run_synthesis",
            project_path=project_path,
            run_name="synth_1",
            launch_clause=f"launch_runs synth_1 -jobs {jobs}",
            failed_stage=TaskStage.TOOL_EXECUTION,
            execution_mode=execution_mode,
        )

    def run_implementation(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        jobs: int = 4,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._run_build_stage(
            toolchain=toolchain,
            operation="run_implementation",
            project_path=project_path,
            run_name="impl_1",
            launch_clause=f"launch_runs impl_1 -to_step route_design -jobs {jobs}",
            failed_stage=TaskStage.TOOL_EXECUTION,
            execution_mode=execution_mode,
        )

    def generate_bitstream(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        jobs: int = 4,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        project = self.project_parser.get_summary(normalized_project_path)
        run_dir = self._run_dir(normalized_project_path, "impl_1")
        bitstream_path = normalize_path(Path(run_dir) / f"{project.top or project.project_name}.bit")
        ltx_path = normalize_path(Path(run_dir) / f"{project.top or project.project_name}.ltx")
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + "catch {reset_run impl_1}\n"
            + f"launch_runs impl_1 -to_step write_bitstream -jobs {jobs}\n"
            "wait_on_run impl_1\n"
            + f"catch {{write_debug_probes -force {{{ltx_path}}}}}\n"
            "puts {FPGA_MCP_BITSTREAM_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="generate_bitstream",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
              context={
                  "project_path": normalized_project_path,
                  "artifact_paths": [bitstream_path, ltx_path],
                  "report_paths": [normalize_path(Path(run_dir) / "runme.log")],
                  "success_artifacts": [bitstream_path],
                  "success_log_paths": [normalize_path(Path(run_dir) / "runme.log")],
                  "success_markers": ["write_bitstream completed successfully"],
              },
          )
        if result.success:
            artifacts = [bitstream_path]
            if Path(ltx_path).exists():
                artifacts.append(ltx_path)
            return AdapterOperationResult(
                success=True,
                summary="Bitstream generated successfully.",
                project_path=normalized_project_path,
                execution_mode=execution_mode,
                prepared_action=result.prepared_action,
                execution=result.execution,
                reports=result.reports,
                artifacts=artifacts,
            )
        return result

    def configure_debug_ila(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        clock_port: str,
        probe_ports: list[str],
        ila_core_name: str = "u_ila_leds",
        sample_depth: int = 1024,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        if not probe_ports:
            return self._validation_failure(
                "ILA_PROBES_REQUIRED",
                "At least one probe port is required for ILA configuration.",
                normalized_project_path,
            )

        project = self.project_parser.get_summary(normalized_project_path)
        top_name = project.top or project.project_name
        top_source_path = self._find_top_module_source(project, top_name)
        if top_source_path is None:
            return self._validation_failure(
                "ILA_TOP_SOURCE_NOT_FOUND",
                "Unable to locate the current top module source file for ILA configuration.",
                normalized_project_path,
            )
        top_name, top_source_path = self._resolve_debug_ila_base_design(
            project=project,
            top_name=top_name,
            top_source_path=top_source_path,
        )

        ports = self._parse_verilog_module_ports(top_source_path, top_name)
        if not ports:
            return self._validation_failure(
                "ILA_TOP_PORT_PARSE_FAILED",
                "Unable to parse the current top module port list for ILA configuration.",
                top_source_path,
            )
        parsed_port_names = {item["name"] for item in ports}
        if clock_port not in parsed_port_names:
            return self._validation_failure(
                "ILA_CLOCK_PORT_NOT_FOUND",
                "ILA clock port was not found on the current top module.",
                clock_port,
            )
        missing_probe_ports = [name for name in probe_ports if name not in parsed_port_names]
        if missing_probe_ports:
            return self._validation_failure(
                "ILA_PROBE_PORT_NOT_FOUND",
                "One or more ILA probe ports were not found on the current top module.",
                ", ".join(missing_probe_ports),
            )

        wrapper_name = f"{top_name}_ila_wrapper"
        ila_root = Path(project.project_dir) / "fpga_mcp_ila"
        hdl_dir = ila_root / "hdl"
        hdl_dir.mkdir(parents=True, exist_ok=True)
        wrapper_path = normalize_path(hdl_dir / f"{wrapper_name}.v")
        manifest_path = normalize_path(ila_root / "fpga_mcp_ila_manifest.json")
        xci_path = normalize_path(ila_root / f"{ila_core_name}.xci")

        Path(wrapper_path).write_text(
            self._render_debug_ila_wrapper(
                module_name=top_name,
                wrapper_name=wrapper_name,
                ila_core_name=ila_core_name,
                ports=ports,
                clock_port=clock_port,
                probe_ports=probe_ports,
            ),
            encoding="utf-8",
        )
        Path(manifest_path).write_text(
            json.dumps(
                {
                    "project_path": normalized_project_path,
                    "project_name": project.project_name,
                    "top_name": top_name,
                    "wrapper_name": wrapper_name,
                    "wrapper_path": wrapper_path,
                    "top_source_path": top_source_path,
                    "clock_port": clock_port,
                    "probe_ports": list(probe_ports),
                    "ila_core_name": ila_core_name,
                    "sample_depth": sample_depth,
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        probe_width_clause = " ".join(
            f"CONFIG.C_PROBE{index}_WIDTH {{1}}" for index in range(len(probe_ports))
        )
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"set fpga_mcp_wrapper_path [file normalize {{{wrapper_path}}}]\n"
            + "set fpga_mcp_wrapper_dir [file dirname $fpga_mcp_wrapper_path]\n"
            + f"set fpga_mcp_manifest_path [file normalize {{{manifest_path}}}]\n"
            + f"set fpga_mcp_ila_core_name {{{ila_core_name}}}\n"
            + "if {[llength [get_ips $fpga_mcp_ila_core_name]] == 0} {\n"
            + "    create_ip -name ila -vendor xilinx.com -library ip -module_name $fpga_mcp_ila_core_name\n"
            + "}\n"
            + (
                "set_property -dict [list "
                + "CONFIG.C_MONITOR_TYPE {Native} "
                + f"CONFIG.C_DATA_DEPTH {{{int(sample_depth)}}} "
                + f"CONFIG.C_NUM_OF_PROBES {{{len(probe_ports)}}} "
                + probe_width_clause
                + "] [get_ips $fpga_mcp_ila_core_name]\n"
            )
            + "generate_target all [get_ips $fpga_mcp_ila_core_name]\n"
            + "catch {export_ip_user_files -of_objects [get_ips $fpga_mcp_ila_core_name] -no_script -sync -force -quiet}\n"
            + "foreach fpga_mcp_old_wrapper [glob -nocomplain -directory $fpga_mcp_wrapper_dir *_ila_wrapper*.v] {\n"
            + "    set fpga_mcp_old_wrapper [file normalize $fpga_mcp_old_wrapper]\n"
            + "    if {![string equal -nocase $fpga_mcp_old_wrapper $fpga_mcp_wrapper_path]} {\n"
            + "        if {[llength [get_files -quiet $fpga_mcp_old_wrapper]] > 0} {\n"
            + "            catch {remove_files -fileset sources_1 $fpga_mcp_old_wrapper}\n"
            + "        }\n"
            + "        catch {file delete -force $fpga_mcp_old_wrapper}\n"
            + "    }\n"
            + "}\n"
            + "if {[llength [get_files -quiet $fpga_mcp_wrapper_path]] == 0} {\n"
            + "    add_files -fileset sources_1 $fpga_mcp_wrapper_path\n"
            + "}\n"
            + f"set_property top {{{wrapper_name}}} [get_filesets sources_1]\n"
            + "update_compile_order -fileset sources_1\n"
            + self._persist_project_clause(execution_mode)
            + "puts {FPGA_MCP_CONFIGURE_DEBUG_ILA_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="configure_debug_ila",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
              context={
                  "project_path": normalized_project_path,
                  "top_name": top_name,
                  "top_source_path": top_source_path,
                  "wrapper_name": wrapper_name,
                  "wrapper_path": wrapper_path,
                  "manifest_path": manifest_path,
                  "artifact_paths": [wrapper_path, manifest_path, xci_path],
                  "clock_port": clock_port,
                  "probe_ports": list(probe_ports),
                  "ila_core_name": ila_core_name,
                  "sample_depth": sample_depth,
              },
        )
        if result.success:
            return AdapterOperationResult(
                success=True,
                summary="ILA debug core configured successfully.",
                project_path=normalized_project_path,
                execution_mode=execution_mode,
                prepared_action=result.prepared_action,
                execution=result.execution,
                reports=result.reports,
                artifacts=result.artifacts,
                  data={
                      "top_name": top_name,
                      "top_source_path": top_source_path,
                      "wrapper_name": wrapper_name,
                      "wrapper_path": wrapper_path,
                      "manifest_path": manifest_path,
                      "clock_port": clock_port,
                      "probe_ports": list(probe_ports),
                      "ila_core_name": ila_core_name,
                      "sample_depth": sample_depth,
                  },
            )
        return result

    def program_hardware_device(
        self,
        toolchain: DetectedToolchain,
        *,
        bitstream_path: str,
        hw_server_url: str,
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
        ltx_path: str | None = None,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_bitstream_path = normalize_path(bitstream_path)
        normalized_ltx_path = normalize_path(ltx_path) if ltx_path else None
        if not Path(normalized_bitstream_path).exists():
            return self._validation_failure(
                "BITSTREAM_NOT_FOUND",
                "Bitstream file does not exist.",
                normalized_bitstream_path,
            )
        if normalized_ltx_path and not Path(normalized_ltx_path).exists():
            return self._validation_failure(
                "DEBUG_PROBES_NOT_FOUND",
                "Debug probes file does not exist.",
                normalized_ltx_path,
            )

        target_hint = hw_target_substring or ""
        ltx_bind_clause = (
            f"set fpga_mcp_ltx_path [file normalize {{{normalized_ltx_path}}}]\n"
            + "if {[file exists $fpga_mcp_ltx_path]} {\n"
            + "    set_property PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device\n"
            + "    catch {set_property FULL_PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device}\n"
            + "}\n"
            if normalized_ltx_path
            else ""
        )
        script = (
            "proc fpga_mcp_find_hw_target {selector} {\n"
            + "    set fpga_mcp_selector [string trim $selector]\n"
            + "    set fpga_mcp_targets [get_hw_targets]\n"
            + "    if {$fpga_mcp_selector eq \"\"} {\n"
            + "        if {[llength $fpga_mcp_targets] == 0} {\n"
            + "            return \"\"\n"
            + "        }\n"
            + "        return [lindex $fpga_mcp_targets 0]\n"
            + "    }\n"
            + "    foreach fpga_mcp_target $fpga_mcp_targets {\n"
            + "        set fpga_mcp_target_name \"\"\n"
            + "        catch {set fpga_mcp_target_name [get_property NAME $fpga_mcp_target]}\n"
            + "        if {[string first [string tolower $fpga_mcp_selector] [string tolower $fpga_mcp_target_name]] >= 0} {\n"
            + "            return $fpga_mcp_target\n"
            + "        }\n"
            + "    }\n"
            + "    return \"\"\n"
            + "}\n"
            + "proc fpga_mcp_find_hw_device {part_hint} {\n"
            + "    set fpga_mcp_part_hint [string tolower [string trim $part_hint]]\n"
            + "    foreach fpga_mcp_device [get_hw_devices] {\n"
            + "        set fpga_mcp_part \"\"\n"
            + "        catch {set fpga_mcp_part [string tolower [get_property PART $fpga_mcp_device]]}\n"
            + "        if {$fpga_mcp_part_hint eq \"\" || [string first $fpga_mcp_part_hint $fpga_mcp_part] >= 0} {\n"
            + "            return $fpga_mcp_device\n"
            + "        }\n"
            + "    }\n"
            + "    return \"\"\n"
            + "}\n"
            + "open_hw_manager\n"
            + "catch {close_hw_target}\n"
            + "catch {disconnect_hw_server [current_hw_server]}\n"
            + "catch {disconnect_hw_server}\n"
            + f"connect_hw_server -url {{{hw_server_url}}}\n"
            + f"set fpga_mcp_hw_target [fpga_mcp_find_hw_target {{{target_hint}}}]\n"
            + "if {$fpga_mcp_hw_target eq \"\"} {\n"
            + f"    error \"Hardware target not found: {target_hint or 'default'}\"\n"
            + "}\n"
            + "current_hw_target $fpga_mcp_hw_target\n"
            + "open_hw_target\n"
            + f"set fpga_mcp_device [fpga_mcp_find_hw_device {{{device_part}}}]\n"
            + "if {$fpga_mcp_device eq \"\"} {\n"
            + f"    error \"Hardware device not found: {device_part}\"\n"
            + "}\n"
            + "current_hw_device $fpga_mcp_device\n"
            + f"set fpga_mcp_bit_path [file normalize {{{normalized_bitstream_path}}}]\n"
            + "set_property PROGRAM.FILE $fpga_mcp_bit_path $fpga_mcp_device\n"
            + "program_hw_devices $fpga_mcp_device\n"
            + ltx_bind_clause
            + "refresh_hw_device $fpga_mcp_device\n"
            + "set fpga_mcp_hw_ilas [get_hw_ilas]\n"
            + "set fpga_mcp_hw_output [list]\n"
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_TARGET:[get_property NAME $fpga_mcp_hw_target]"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_DEVICE:[get_property PART $fpga_mcp_device]"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_ILA_COUNT:[llength $fpga_mcp_hw_ilas]"\n'
            + "foreach fpga_mcp_ila $fpga_mcp_hw_ilas {\n"
            + "    set fpga_mcp_ila_name \"\"\n"
            + "    catch {set fpga_mcp_ila_name [get_property CELL_NAME $fpga_mcp_ila]}\n"
            + '    lappend fpga_mcp_hw_output "FPGA_MCP_HW_ILA:$fpga_mcp_ila_name"\n'
            + "}\n"
            + "set fpga_mcp_hw_output_multiline [join $fpga_mcp_hw_output \"\\n\"]\n"
            + "puts $fpga_mcp_hw_output_multiline\n"
            + "join $fpga_mcp_hw_output \";;\"\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="program_hardware_device",
            project_path=normalized_bitstream_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "bitstream_path": normalized_bitstream_path,
                "ltx_path": normalized_ltx_path,
                "hw_server_url": hw_server_url,
                "hw_target_substring": target_hint,
                "device_part": device_part,
            },
        )
        if not result.success:
            return result

        stdout_text = result.execution.stdout.replace(";;", "\n") if result.execution else ""
        stdout_lines = stdout_text.splitlines()
        target_name = ""
        programmed_part = ""
        hw_ila_names: list[str] = []
        hw_ila_count = 0
        for line in stdout_lines:
            if line.startswith("FPGA_MCP_HW_TARGET:"):
                target_name = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_HW_DEVICE:"):
                programmed_part = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_HW_ILA_COUNT:"):
                count_value = line.split(":", 1)[1].strip()
                hw_ila_count = int(count_value or "0")
            elif line.startswith("FPGA_MCP_HW_ILA:"):
                hw_ila_names.append(line.split(":", 1)[1].strip())

        return AdapterOperationResult(
            success=True,
            summary="Hardware device programmed successfully.",
            project_path=None,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[normalized_bitstream_path] + ([normalized_ltx_path] if normalized_ltx_path else []),
            metrics={"hw_ila_count": hw_ila_count},
            data={
                "hw_server_url": hw_server_url,
                "hw_target_name": target_name,
                "device_part": programmed_part or device_part,
                "bitstream_path": normalized_bitstream_path,
                "ltx_path": normalized_ltx_path,
                "hw_ila_count": hw_ila_count,
                "hw_ila_names": hw_ila_names,
            },
        )

    def probe_hardware_device(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str | None = None,
        hw_server_url: str,
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        target_hint = hw_target_substring or ""
        normalized_project_path = normalize_path(project_path) if project_path else None
        normalized_ltx_path = self._default_ltx_from_project(normalized_project_path)
        ltx_bind_clause = (
            f"set fpga_mcp_ltx_path [file normalize {{{normalized_ltx_path}}}]\n"
            + "if {[file exists $fpga_mcp_ltx_path]} {\n"
            + "    set_property PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device\n"
            + "    catch {set_property FULL_PROBES.FILE $fpga_mcp_ltx_path $fpga_mcp_device}\n"
            + "}\n"
            if normalized_ltx_path
            else ""
        )
        script = (
            "proc fpga_mcp_find_hw_target {selector} {\n"
            + "    set fpga_mcp_selector [string trim $selector]\n"
            + "    set fpga_mcp_targets [get_hw_targets]\n"
            + "    if {$fpga_mcp_selector eq \"\"} {\n"
            + "        if {[llength $fpga_mcp_targets] == 0} {\n"
            + "            return \"\"\n"
            + "        }\n"
            + "        return [lindex $fpga_mcp_targets 0]\n"
            + "    }\n"
            + "    foreach fpga_mcp_target $fpga_mcp_targets {\n"
            + "        set fpga_mcp_target_name \"\"\n"
            + "        catch {set fpga_mcp_target_name [get_property NAME $fpga_mcp_target]}\n"
            + "        if {[string first [string tolower $fpga_mcp_selector] [string tolower $fpga_mcp_target_name]] >= 0} {\n"
            + "            return $fpga_mcp_target\n"
            + "        }\n"
            + "    }\n"
            + "    return \"\"\n"
            + "}\n"
            + "proc fpga_mcp_find_hw_device {part_hint} {\n"
            + "    set fpga_mcp_part_hint [string tolower [string trim $part_hint]]\n"
            + "    foreach fpga_mcp_device [get_hw_devices] {\n"
            + "        set fpga_mcp_part \"\"\n"
            + "        catch {set fpga_mcp_part [string tolower [get_property PART $fpga_mcp_device]]}\n"
            + "        if {$fpga_mcp_part_hint eq \"\" || [string first $fpga_mcp_part_hint $fpga_mcp_part] >= 0} {\n"
            + "            return $fpga_mcp_device\n"
            + "        }\n"
            + "    }\n"
            + "    return \"\"\n"
            + "}\n"
            + "open_hw_manager\n"
            + "catch {close_hw_target}\n"
            + "catch {disconnect_hw_server [current_hw_server]}\n"
            + "catch {disconnect_hw_server}\n"
            + f"connect_hw_server -url {{{hw_server_url}}}\n"
            + f"set fpga_mcp_hw_target [fpga_mcp_find_hw_target {{{target_hint}}}]\n"
            + "if {$fpga_mcp_hw_target eq \"\"} {\n"
            + f"    error \"Hardware target not found: {target_hint or 'default'}\"\n"
            + "}\n"
            + "current_hw_target $fpga_mcp_hw_target\n"
            + "open_hw_target\n"
            + f"set fpga_mcp_device [fpga_mcp_find_hw_device {{{device_part}}}]\n"
            + "if {$fpga_mcp_device eq \"\"} {\n"
            + f"    error \"Hardware device not found: {device_part}\"\n"
            + "}\n"
            + "current_hw_device $fpga_mcp_device\n"
            + ltx_bind_clause
            + "refresh_hw_device $fpga_mcp_device\n"
            + "set fpga_mcp_program_file \"\"\n"
            + "catch {set fpga_mcp_program_file [get_property PROGRAM.FILE $fpga_mcp_device]}\n"
            + "set fpga_mcp_probes_file \"\"\n"
            + "catch {set fpga_mcp_probes_file [get_property PROBES.FILE $fpga_mcp_device]}\n"
            + "set fpga_mcp_hw_ilas [get_hw_ilas]\n"
            + "set fpga_mcp_hw_output [list]\n"
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_TARGET:[get_property NAME $fpga_mcp_hw_target]"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_DEVICE:[get_property PART $fpga_mcp_device]"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_PROGRAM_FILE:$fpga_mcp_program_file"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_PROBES_FILE:$fpga_mcp_probes_file"\n'
            + 'lappend fpga_mcp_hw_output "FPGA_MCP_HW_ILA_COUNT:[llength $fpga_mcp_hw_ilas]"\n'
            + "foreach fpga_mcp_ila $fpga_mcp_hw_ilas {\n"
            + "    set fpga_mcp_ila_name \"\"\n"
            + "    catch {set fpga_mcp_ila_name [get_property CELL_NAME $fpga_mcp_ila]}\n"
            + '    lappend fpga_mcp_hw_output "FPGA_MCP_HW_ILA:$fpga_mcp_ila_name"\n'
            + "}\n"
            + "set fpga_mcp_hw_output_multiline [join $fpga_mcp_hw_output \"\\n\"]\n"
            + "puts $fpga_mcp_hw_output_multiline\n"
            + "join $fpga_mcp_hw_output \";;\"\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="probe_hardware_device",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "hw_server_url": hw_server_url,
                "hw_target_substring": target_hint,
                "device_part": device_part,
                "ltx_path": normalized_ltx_path,
            },
        )
        if not result.success:
            return result

        stdout_text = result.execution.stdout.replace(";;", "\n") if result.execution else ""
        stdout_lines = stdout_text.splitlines()
        target_name = ""
        programmed_part = ""
        program_file = ""
        probes_file = ""
        hw_ila_names: list[str] = []
        hw_ila_count = 0
        for line in stdout_lines:
            if line.startswith("FPGA_MCP_HW_TARGET:"):
                target_name = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_HW_DEVICE:"):
                programmed_part = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_PROGRAM_FILE:"):
                program_file = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_PROBES_FILE:"):
                probes_file = line.split(":", 1)[1].strip()
            elif line.startswith("FPGA_MCP_HW_ILA_COUNT:"):
                count_value = line.split(":", 1)[1].strip()
                hw_ila_count = int(count_value or "0")
            elif line.startswith("FPGA_MCP_HW_ILA:"):
                hw_ila_names.append(line.split(":", 1)[1].strip())

        return AdapterOperationResult(
            success=True,
            summary="Hardware status probed successfully.",
            project_path=None,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            metrics={"hw_ila_count": hw_ila_count},
            data={
                "hw_server_url": hw_server_url,
                "hw_target_name": target_name,
                "device_part": programmed_part or device_part,
                "program_file": program_file,
                "probes_file": probes_file,
                "hw_ila_count": hw_ila_count,
                "hw_ila_names": hw_ila_names,
            },
        )

    def read_timing_summary(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        report_path = self._resolve_report_path(normalized_project_path, report_kind="timing")
        if report_path is None:
            return self._error_result(
                summary="Timing summary report is missing.",
                project_path=normalized_project_path,
                execution_mode=VivadoExecutionMode.LAUNCH_GUI,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message=f"Timing summary report missing: {normalize_path(Path(self._reports_dir(normalized_project_path)) / 'timing_summary.rpt')}",
                default_code="VIVADO_REPORT_MISSING",
                default_category=ErrorCategory.REPORT,
            )
        timing = self.report_parser.parse_timing_summary(report_path)
        return AdapterOperationResult(
            success=True,
            summary="Timing summary collected successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            reports=[report_path],
            metrics=timing.to_dict(),
            data=timing.to_dict(),
        )

    def _default_ltx_from_project(self, project_path: str | None) -> str | None:
        if not project_path:
            return None
        try:
            project = self.project_parser.get_summary(project_path)
        except Exception:
            return None
        run_dir = Path(project_path).parent / f"{Path(project_path).stem}.runs" / "impl_1"
        candidate = run_dir / f"{project.top or project.project_name}.ltx"
        if not candidate.exists():
            return None
        return normalize_path(candidate)

    def read_utilization_summary(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        report_path = self._resolve_report_path(normalized_project_path, report_kind="utilization")
        if report_path is None:
            return self._error_result(
                summary="Utilization summary report is missing.",
                project_path=normalized_project_path,
                execution_mode=VivadoExecutionMode.LAUNCH_GUI,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message=f"Utilization report missing: {normalize_path(Path(self._reports_dir(normalized_project_path)) / 'utilization_summary.rpt')}",
                default_code="VIVADO_REPORT_MISSING",
                default_category=ErrorCategory.REPORT,
            )
        utilization = self.report_parser.parse_utilization_summary(report_path)
        return AdapterOperationResult(
            success=True,
            summary="Utilization summary collected successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            reports=[report_path],
            data=utilization.to_dict(),
        )

    def _update_project_references(
        self,
        *,
        toolchain: DetectedToolchain,
        operation: str,
        project_path: str,
        paths: list[str],
        fileset: str,
        execution_mode: VivadoExecutionMode,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        normalized_paths = self._validate_file_list(paths)
        if isinstance(normalized_paths, AdapterOperationResult):
            return normalized_paths

        file_list = " ".join(f"{{{path}}}" for path in normalized_paths)
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"add_files -fileset {fileset} [list {file_list}]\n"
            + "update_compile_order -fileset sources_1\n"
            + self._persist_project_clause(execution_mode)
            + f"puts {{FPGA_MCP_{operation.upper()}_DONE}}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation=operation,
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path, "paths": normalized_paths},
        )
        if result.success:
            summary = self.project_parser.get_summary(normalized_project_path)
            return self._with_data(result, summary=summary.to_dict())
        return result

    def _run_build_stage(
        self,
        *,
        toolchain: DetectedToolchain,
        operation: str,
        project_path: str,
        run_name: str,
        launch_clause: str,
        failed_stage: TaskStage,
        execution_mode: VivadoExecutionMode,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        project = self.project_parser.get_summary(normalized_project_path)
        run_dir = self._run_dir(normalized_project_path, run_name)
        reports_dir = self._reports_dir(normalized_project_path)
        report_paths = [
            normalize_path(Path(run_dir) / "runme.log"),
            normalize_path(Path(reports_dir) / "timing_summary.rpt"),
            normalize_path(Path(reports_dir) / "utilization_summary.rpt"),
        ]
        success_artifacts = [normalize_path(Path(run_dir) / ".vivado.end.rst")]
        success_markers: list[str]
        if run_name == "synth_1":
            success_artifacts.extend(
                [
                    normalize_path(Path(run_dir) / f"{project.top or project.project_name}.dcp"),
                    normalize_path(Path(run_dir) / "__synthesis_is_complete__"),
                ]
            )
            success_markers = ["synth_design completed successfully"]
        else:
            success_artifacts.append(normalize_path(Path(run_dir) / ".route_design.end.rst"))
            success_markers = ["route_design completed successfully"]
        post_run_open_clause = (
            "catch {open_run synth_1}\ncatch {open_synth_design}\n"
            if run_name == "synth_1"
            else "catch {open_run impl_1}\ncatch {open_impl_design}\n"
        )
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"catch {{reset_run {run_name}}}\n"
            + f"{launch_clause}\n"
            f"wait_on_run {run_name}\n"
            f"{post_run_open_clause}"
            f"file mkdir {{{reports_dir}}}\n"
            f"report_timing_summary -file {{{report_paths[1]}}}\n"
            f"report_utilization -file {{{report_paths[2]}}}\n"
            f"puts {{FPGA_MCP_{operation.upper()}_DONE}}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation=operation,
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=failed_stage,
            context={
                "project_path": normalized_project_path,
                "report_paths": report_paths,
                "success_artifacts": success_artifacts,
                "success_log_paths": [report_paths[0]],
                "success_markers": success_markers,
            },
        )
        if not result.success:
            return result

        metrics: dict[str, object] = {}
        if Path(report_paths[1]).exists():
            timing = self.report_parser.parse_timing_summary(report_paths[1])
            metrics.update(
                {
                    "wns": timing.wns,
                    "tns": timing.tns,
                    "setup_violations": timing.setup_violations,
                }
            )
        return AdapterOperationResult(
            success=True,
            summary=f"{operation.replace('_', ' ').title()} finished successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            reports=report_paths,
            metrics=metrics,
        )

    def _execute_operation(
        self,
        *,
        toolchain: DetectedToolchain,
        operation: str,
        project_path: str | None,
        script_text: str,
        execution_mode: VivadoExecutionMode,
        failed_stage: TaskStage,
        context: dict[str, object],
    ) -> AdapterOperationResult:
        action = self._prepare_action(
            toolchain=toolchain,
            operation=operation,
            script_text=script_text,
            execution_mode=execution_mode,
            cwd=str(Path(project_path).parent) if project_path else None,
            context=context,
        )

        try:
            execution = self.runner.run(action)
        except Exception as exc:
            return self._error_result(
                summary=f"{operation.replace('_', ' ').title()} failed before Vivado completed.",
                project_path=project_path,
                execution_mode=execution_mode,
                failed_stage=failed_stage,
                raw_message=str(exc),
                default_code="VIVADO_RUNNER_FAILED",
                default_category=ErrorCategory.SESSION
                if execution_mode is VivadoExecutionMode.SESSION_SCRIPT
                else ErrorCategory.ENVIRONMENT,
                prepared_action=action,
            )

        execution = self._normalize_launch_gui_execution(action, execution)
        if not execution.success:
            return self._error_result(
                summary=f"{operation.replace('_', ' ').title()} failed.",
                project_path=project_path,
                execution_mode=execution_mode,
                failed_stage=failed_stage,
                raw_message="\n".join(part for part in (execution.stderr, execution.stdout) if part.strip()),
                prepared_action=action,
                execution=execution,
                default_code="VIVADO_COMMAND_FAILED",
                default_category=ErrorCategory.EXECUTION,
            )

        return AdapterOperationResult(
            success=True,
            summary=f"{operation.replace('_', ' ').title()} finished successfully.",
            project_path=project_path,
            execution_mode=execution_mode,
            prepared_action=action,
            reports=list(context.get("report_paths", [])),
            artifacts=list(context.get("artifact_paths", [])),
            execution=execution,
        )

    def _normalize_launch_gui_execution(
        self,
        action: PreparedVivadoAction,
        execution: CommandExecution,
    ) -> CommandExecution:
        if action.execution_mode is not VivadoExecutionMode.LAUNCH_GUI or execution.success:
            return execution

        completion_signals = self._collect_launch_gui_completion_signals(action)
        if not completion_signals:
            return execution

        details = []
        if execution.stdout.strip():
            details.append(execution.stdout.strip())
        if completion_signals:
            details.append("GUI completion detected via " + ", ".join(completion_signals) + ".")

        return CommandExecution(
            success=True,
            return_code=0,
            stdout="\n".join(details),
            stderr=execution.stderr,
            launched_process_id=execution.launched_process_id,
        )

    def _collect_launch_gui_completion_signals(self, action: PreparedVivadoAction) -> list[str]:
        reference_mtime = self._reference_mtime(action.script_path)
        completion_marker = f"FPGA_MCP_{action.operation.upper()}_DONE"
        signals: list[str] = []

        command_log_path = action.command.log_path if action.command else None
        if command_log_path and self._fresh_text_file_contains(command_log_path, completion_marker, reference_mtime):
            signals.append("completion_marker")

        summary_path = action.context.get("summary_json")
        if isinstance(summary_path, str) and self._is_fresh_path(summary_path, reference_mtime):
            if self._summary_status_available(summary_path):
                signals.append("summary_json")

        success_markers = action.context.get("success_markers")
        success_logs = action.context.get("success_log_paths")
        if isinstance(success_markers, list) and isinstance(success_logs, list):
            for log_path in success_logs:
                if not isinstance(log_path, str):
                    continue
                for marker in success_markers:
                    if isinstance(marker, str) and marker and self._fresh_text_file_contains(log_path, marker, reference_mtime):
                        signals.append(f"fresh_log:{Path(log_path).name}")
                        break

        success_artifacts = action.context.get("success_artifacts")
        if isinstance(success_artifacts, list):
            for artifact_path in success_artifacts:
                if isinstance(artifact_path, str) and self._is_fresh_path(artifact_path, reference_mtime):
                    signals.append(f"fresh_artifact:{Path(artifact_path).name}")

        if signals:
            return list(dict.fromkeys(signals))

        return []

    def _reference_mtime(self, path: str) -> float:
        try:
            return Path(path).stat().st_mtime
        except OSError:
            return 0.0

    def _is_fresh_path(self, path: str, reference_mtime: float) -> bool:
        try:
            return Path(path).exists() and Path(path).stat().st_mtime >= reference_mtime
        except OSError:
            return False

    def _fresh_text_file_contains(self, path: str, marker: str, reference_mtime: float) -> bool:
        if not self._is_fresh_path(path, reference_mtime):
            return False
        try:
            return marker in Path(path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return False

    def _summary_status_available(self, path: str) -> bool:
        try:
            payload = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        status = payload.get("status")
        return isinstance(status, str) and bool(status.strip())

    def _prepare_action(
        self,
        *,
        toolchain: DetectedToolchain,
        operation: str,
        script_text: str,
        execution_mode: VivadoExecutionMode,
        cwd: str | None,
        context: dict[str, object],
    ) -> PreparedVivadoAction:
        work_dir = Path(cwd or tempfile.mkdtemp(prefix="fpga_mcp_vivado_"))
        work_dir.mkdir(parents=True, exist_ok=True)
        script_path = work_dir / f"{operation}.tcl"
        script_path.write_text(script_text, encoding="utf-8")
        log_path = work_dir / f"{operation}.log"
        journal_path = work_dir / f"{operation}.jou"
        command = self.command_builder.build(
            toolchain,
            execution_mode=execution_mode,
            script_path=normalize_path(script_path),
            cwd=normalize_path(work_dir),
            log_path=normalize_path(log_path),
            journal_path=normalize_path(journal_path),
        )
        return PreparedVivadoAction(
            operation=operation,
            toolchain=toolchain,
            execution_mode=execution_mode,
            command=command,
            script_text=script_text,
            script_path=normalize_path(script_path),
            context=context,
        )

    def _project_state_helpers_clause(self) -> str:
        return (
            "proc fpga_mcp_current_project_path {} {\n"
            "    set fpga_mcp_current [current_project]\n"
            "    if {$fpga_mcp_current eq \"\"} {\n"
            "        return \"\"\n"
            "    }\n"
            "    set fpga_mcp_current_name [get_property NAME $fpga_mcp_current]\n"
            "    set fpga_mcp_current_dir [get_property DIRECTORY $fpga_mcp_current]\n"
            "    if {$fpga_mcp_current_name eq \"\" || $fpga_mcp_current_dir eq \"\"} {\n"
            "        error \"Unable to resolve current project path.\"\n"
            "    }\n"
            "    return [file normalize [file join $fpga_mcp_current_dir \"${fpga_mcp_current_name}.xpr\"]]\n"
            "}\n"
        )

    def _ensure_project_open_clause(self, project_path: str) -> str:
        normalized_project_path = normalize_path(project_path)
        return (
            self._project_state_helpers_clause()
            + f"set fpga_mcp_target_project_path [file normalize {{{normalized_project_path}}}]\n"
            + "if {[catch {set fpga_mcp_current_project_path [fpga_mcp_current_project_path]}]} {\n"
            + "    catch {close_project}\n"
            + f"    open_project {{{normalized_project_path}}}\n"
            + "} elseif {$fpga_mcp_current_project_path eq \"\"} {\n"
            + f"    open_project {{{normalized_project_path}}}\n"
            + "} elseif {![string equal -nocase $fpga_mcp_current_project_path $fpga_mcp_target_project_path]} {\n"
            + "    catch {close_project}\n"
            + f"    open_project {{{normalized_project_path}}}\n"
            + "}\n"
        )

    def _close_current_project_clause(self) -> str:
        return (
            self._project_state_helpers_clause()
            + "if {[catch {set fpga_mcp_current_project_path [fpga_mcp_current_project_path]}]} {\n"
            + "    catch {close_project}\n"
            + "} elseif {$fpga_mcp_current_project_path ne \"\"} {\n"
            + "    catch {close_project}\n"
            + "}\n"
        )

    def _persist_project_clause(self, execution_mode: VivadoExecutionMode) -> str:
        if execution_mode is VivadoExecutionMode.SESSION_SCRIPT:
            return ""
        return "close_project\n"

    def _find_top_module_source(self, project: object, top_name: str) -> str | None:
        sources = getattr(project, "sources", [])
        for source_path in sources:
            if not isinstance(source_path, str):
                continue
            suffix = Path(source_path).suffix.lower()
            if suffix not in {".v", ".sv"}:
                continue
            try:
                text = Path(source_path).read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if re.search(rf"\bmodule\s+{re.escape(top_name)}\b", text):
                return normalize_path(source_path)
        return None

    def _resolve_debug_ila_base_design(
        self,
        *,
        project: object,
        top_name: str,
        top_source_path: str,
    ) -> tuple[str, str]:
        current_name = top_name
        current_source_path = top_source_path
        while self._is_managed_debug_ila_wrapper(project, current_source_path):
            wrapped_name = self._extract_wrapped_module_name(current_source_path)
            if not wrapped_name:
                break
            wrapped_source_path = self._find_top_module_source(project, wrapped_name)
            if wrapped_source_path is None or normalize_path(wrapped_source_path) == normalize_path(current_source_path):
                break
            current_name = wrapped_name
            current_source_path = wrapped_source_path
        return current_name, current_source_path

    def _is_managed_debug_ila_wrapper(self, project: object, source_path: str) -> bool:
        project_dir = getattr(project, "project_dir", "")
        if not project_dir:
            return False
        wrapper_root = Path(project_dir) / "fpga_mcp_ila" / "hdl"
        try:
            normalized_source = Path(source_path).resolve(strict=False)
            normalized_root = wrapper_root.resolve(strict=False)
        except OSError:
            return False
        return normalized_root == normalized_source.parent

    def _extract_wrapped_module_name(self, source_path: str) -> str | None:
        try:
            text = Path(source_path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return None
        text = re.sub(r"//.*", "", text)
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        match = re.search(r"\b([A-Za-z_]\w*)\s+u_design\s*\(", text)
        if not match:
            return None
        return match.group(1)

    def _parse_verilog_module_ports(self, source_path: str, module_name: str) -> list[dict[str, str | None]]:
        try:
            text = Path(source_path).read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []
        text = re.sub(r"//.*", "", text)
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        match = re.search(
            rf"module\s+{re.escape(module_name)}(?:\s*#\s*\(.*?\))?\s*\((.*?)\)\s*;",
            text,
            flags=re.S,
        )
        if not match:
            return []
        header = match.group(1)
        entries: list[str] = []
        current: list[str] = []
        bracket_depth = 0
        for char in header:
            if char == "[":
                bracket_depth += 1
            elif char == "]" and bracket_depth > 0:
                bracket_depth -= 1
            if char == "," and bracket_depth == 0:
                token = "".join(current).strip()
                if token:
                    entries.append(token)
                current = []
                continue
            current.append(char)
        tail = "".join(current).strip()
        if tail:
            entries.append(tail)

        ports: list[dict[str, str | None]] = []
        port_pattern = re.compile(
            r"^(input|output|inout)\s+(?:(wire|reg|logic)\s+)?(?:(signed)\s+)?(?:\[(.*?)\]\s+)?([A-Za-z_]\w*)$"
        )
        for entry in entries:
            normalized = " ".join(entry.split())
            port_match = port_pattern.match(normalized)
            if not port_match:
                return []
            direction, kind, signed, width, name = port_match.groups()
            ports.append(
                {
                    "direction": direction,
                    "kind": kind or ("wire" if direction != "output" else "wire"),
                    "signed": "true" if signed else None,
                    "width": width,
                    "name": name,
                }
            )
        return ports

    def _render_debug_ila_wrapper(
        self,
        *,
        module_name: str,
        wrapper_name: str,
        ila_core_name: str,
        ports: list[dict[str, str | None]],
        clock_port: str,
        probe_ports: list[str],
    ) -> str:
        port_lines: list[str] = []
        instance_lines: list[str] = []
        probe_wires: list[str] = []
        probe_set = set(probe_ports)
        for port in ports:
            width = f" [{port['width']}]" if isinstance(port.get("width"), str) and port["width"] else ""
            kind = str(port.get("kind") or "wire")
            signed = " signed" if port.get("signed") else ""
            direction = str(port["direction"])
            name = str(port["name"])
            port_lines.append(f"    {direction} {kind}{signed}{width} {name}")
            if name in probe_set:
                probe_wire_name = f"fpga_mcp_probe_{name}"
                probe_wires.append(f"  wire{signed}{width} {probe_wire_name};")
                if direction == "output":
                    instance_lines.append(f"    .{name}({probe_wire_name})")
                else:
                    instance_lines.append(f"    .{name}({name})")
            else:
                instance_lines.append(f"    .{name}({name})")

        assign_lines = []
        for port in ports:
            name = str(port["name"])
            if name in probe_set and str(port["direction"]) == "output":
                assign_lines.append(f"  assign {name} = fpga_mcp_probe_{name};")

        ila_lines = [f"    .clk({clock_port})"]
        for index, probe_name in enumerate(probe_ports):
            signal_name = probe_name if next(item for item in ports if item["name"] == probe_name)["direction"] != "output" else f"fpga_mcp_probe_{probe_name}"
            ila_lines.append(f"    .probe{index}({signal_name})")

        body = [f"module {wrapper_name} (", ",\n".join(port_lines), ");", ""]
        if probe_wires:
            body.extend(probe_wires)
            body.append("")
        body.append(f"  {module_name} u_design (")
        body.append(",\n".join(instance_lines))
        body.append("  );")
        if assign_lines:
            body.append("")
            body.extend(assign_lines)
        body.append("")
        body.append(f"  {ila_core_name} u_ila (")
        body.append(",\n".join(f"    {line.strip()}" for line in ila_lines))
        body.append("  );")
        body.append("endmodule")
        body.append("")
        return "\n".join(body)

    def _validation_failure(self, code: str, message: str, detail: str) -> AdapterOperationResult:
        return self._error_result(
            summary=message,
            project_path=detail if detail.endswith(".xpr") else None,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            failed_stage=TaskStage.VALIDATION,
            raw_message=detail,
            default_code=code,
            default_category=ErrorCategory.VALIDATION,
            default_message=message,
        )

    def _error_result(
        self,
        *,
        summary: str,
        project_path: str | None,
        execution_mode: VivadoExecutionMode,
        failed_stage: TaskStage,
        raw_message: str,
        default_code: str,
        default_category: ErrorCategory,
        default_message: str | None = None,
        prepared_action: PreparedVivadoAction | None = None,
        execution: CommandExecution | None = None,
    ) -> AdapterOperationResult:
        error = map_native_error(
            raw_message,
            failed_stage=failed_stage,
            task_id=None,
            raw_log_ref=None,
            default_code=default_code,
            default_category=default_category,
            default_message=default_message or summary,
            retryable=default_category in {ErrorCategory.ENVIRONMENT, ErrorCategory.SESSION},
        )
        return AdapterOperationResult(
            success=False,
            summary=summary,
            project_path=project_path,
            execution_mode=execution_mode,
            prepared_action=prepared_action,
            error=error,
            execution=execution,
        )

    def _with_data(self, result: AdapterOperationResult, *, summary: dict[str, object]) -> AdapterOperationResult:
        return AdapterOperationResult(
            success=result.success,
            summary=result.summary,
            project_path=result.project_path,
            execution_mode=result.execution_mode,
            prepared_action=result.prepared_action,
            reports=result.reports,
            artifacts=result.artifacts,
            metrics=result.metrics,
            data=summary,
            warnings=result.warnings,
            error=result.error,
            execution=result.execution,
        )

    def _validate_file_list(self, paths: list[str]) -> list[str] | AdapterOperationResult:
        if not paths:
            return self._validation_failure("EMPTY_FILE_LIST", "At least one file path is required.", "")
        normalized_paths: list[str] = []
        for path in paths:
            normalized = normalize_path(path)
            if not Path(normalized).exists():
                return self._validation_failure("FILE_NOT_FOUND", "Referenced file does not exist.", normalized)
            normalized_paths.append(normalized)
        return normalized_paths

    def _run_dir(self, project_path: str, run_name: str) -> str:
        path = Path(project_path)
        return normalize_path(path.with_suffix(".runs") / run_name)

    def _reports_dir(self, project_path: str) -> str:
        path = Path(project_path)
        return normalize_path(path.parent / "reports")

    def _resolve_report_path(self, project_path: str, *, report_kind: str) -> str | None:
        if report_kind == "timing":
            exact_candidates = [
                normalize_path(Path(self._reports_dir(project_path)) / "timing_summary.rpt"),
            ]
            glob_specs = [
                (self._run_dir(project_path, "impl_1"), "*timing_summary*.rpt"),
                (self._run_dir(project_path, "synth_1"), "*timing_summary*.rpt"),
            ]
        else:
            exact_candidates = [
                normalize_path(Path(self._reports_dir(project_path)) / "utilization_summary.rpt"),
            ]
            glob_specs = [
                (self._run_dir(project_path, "impl_1"), "*utilization*.rpt"),
                (self._run_dir(project_path, "synth_1"), "*utilization*.rpt"),
            ]

        for candidate in exact_candidates:
            if Path(candidate).exists():
                return candidate

        glob_matches: list[Path] = []
        for root_dir, pattern in glob_specs:
            root = Path(root_dir)
            if not root.exists():
                continue
            glob_matches.extend(path for path in root.glob(pattern) if path.is_file())

        if not glob_matches:
            return None

        freshest = max(glob_matches, key=lambda path: path.stat().st_mtime)
        return normalize_path(freshest)

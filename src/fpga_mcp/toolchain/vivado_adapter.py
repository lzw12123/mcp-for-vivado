from __future__ import annotations

import os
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
            script_text=self._safe_open_project_clause(normalized_project_path) + "puts {FPGA_MCP_OPEN_PROJECT_DONE}\n",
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
            script_text=self._safe_open_project_clause(normalized_project_path) + "close_project\nputs {FPGA_MCP_CLOSE_PROJECT_DONE}\n",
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
            self._safe_open_project_clause(normalized_project_path)
            +
            f"remove_files [list {remove_targets}]\n"
            "close_project\n"
            "puts {FPGA_MCP_REMOVE_REFERENCE_DONE}\n"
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
        script = (
            self._safe_open_project_clause(normalized_project_path)
            +
            f"launch_runs impl_1 -to_step write_bitstream -jobs {jobs}\n"
            "wait_on_run impl_1\n"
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
                "artifact_paths": [bitstream_path],
                "report_paths": [normalize_path(Path(run_dir) / "runme.log")],
            },
        )
        if result.success:
            return AdapterOperationResult(
                success=True,
                summary="Bitstream generated successfully.",
                project_path=normalized_project_path,
                execution_mode=execution_mode,
                prepared_action=result.prepared_action,
                execution=result.execution,
                reports=result.reports,
                artifacts=[bitstream_path],
            )
        return result

    def read_timing_summary(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        report_path = normalize_path(Path(self._reports_dir(normalized_project_path)) / "timing_summary.rpt")
        if not Path(report_path).exists():
            return self._error_result(
                summary="Timing summary report is missing.",
                project_path=normalized_project_path,
                execution_mode=VivadoExecutionMode.LAUNCH_GUI,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message=f"Timing summary report missing: {report_path}",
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

    def read_utilization_summary(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        report_path = normalize_path(Path(self._reports_dir(normalized_project_path)) / "utilization_summary.rpt")
        if not Path(report_path).exists():
            return self._error_result(
                summary="Utilization summary report is missing.",
                project_path=normalized_project_path,
                execution_mode=VivadoExecutionMode.LAUNCH_GUI,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message=f"Utilization report missing: {report_path}",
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
            self._safe_open_project_clause(normalized_project_path)
            +
            f"add_files -fileset {fileset} [list {file_list}]\n"
            "update_compile_order -fileset sources_1\n"
            "close_project\n"
            f"puts {{FPGA_MCP_{operation.upper()}_DONE}}\n"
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
        run_dir = self._run_dir(normalized_project_path, run_name)
        reports_dir = self._reports_dir(normalized_project_path)
        report_paths = [
            normalize_path(Path(run_dir) / "runme.log"),
            normalize_path(Path(reports_dir) / "timing_summary.rpt"),
            normalize_path(Path(reports_dir) / "utilization_summary.rpt"),
        ]
        post_run_open_clause = (
            "catch {open_run synth_1}\ncatch {open_synth_design}\n"
            if run_name == "synth_1"
            else "catch {open_run impl_1}\ncatch {open_impl_design}\n"
        )
        script = (
            self._safe_open_project_clause(normalized_project_path)
            +
            f"{launch_clause}\n"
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
            context={"project_path": normalized_project_path, "report_paths": report_paths},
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

    def _safe_open_project_clause(self, project_path: str) -> str:
        return f"catch {{close_project}}\nopen_project {{{project_path}}}\n"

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

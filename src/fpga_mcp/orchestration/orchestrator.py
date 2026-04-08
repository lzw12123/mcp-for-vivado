from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from fpga_mcp.session import (
    CallableVivadoGuiDriver,
    InMemoryVivadoSessionManager,
    SessionScriptVivadoRunner,
    VivadoSession,
)
from fpga_mcp.toolchain import DetectedToolchain, SupportedPlatform, VivadoAdapter, VivadoExecutionMode

from .manager import InMemoryTaskManager
from .models import (
    ErrorCategory,
    ErrorEnvelope,
    RequiresUserInput,
    TaskRecord,
    TaskResult,
    TaskStage,
    TaskState,
    TaskType,
    VisibleStep,
    VisibleStepStatus,
    WorkspaceContext,
)


@dataclass(slots=True)
class ToolchainCandidate:
    toolchain_id: str
    tool_name: str
    version: str
    install_path: str
    capabilities: list[str]
    executable_path: str | None = None
    platform: str = SupportedPlatform.WINDOWS.value

    def to_dict(self) -> dict[str, Any]:
        return {
            "toolchain_id": self.toolchain_id,
            "tool_name": self.tool_name,
            "version": self.version,
            "install_path": self.install_path,
            "capabilities": self.capabilities,
        }

    def to_detected_toolchain(self) -> DetectedToolchain:
        platform = SupportedPlatform(self.platform)
        executable_path = self.executable_path
        if not executable_path:
            suffix = "vivado.bat" if platform is SupportedPlatform.WINDOWS else "vivado"
            executable_path = str(Path(self.install_path) / "bin" / suffix)
        return DetectedToolchain(
            toolchain_id=self.toolchain_id,
            tool_name=self.tool_name,
            version=self.version,
            install_path=self.install_path,
            executable_path=executable_path,
            platform=platform,
            capabilities=self.capabilities,
        )


class Orchestrator:
    def __init__(
        self,
        task_manager: InMemoryTaskManager | None = None,
        available_toolchains: list[DetectedToolchain | ToolchainCandidate] | None = None,
        visible_step_executor: Callable | None = None,
        session_manager: InMemoryVivadoSessionManager | None = None,
        adapter: VivadoAdapter | None = None,
        session_runner_factory: Callable[[VivadoSession], Any] | None = None,
    ) -> None:
        self.task_manager = task_manager or InMemoryTaskManager()
        self.adapter = adapter or VivadoAdapter()
        self.session_runner_factory = session_runner_factory or (lambda session: SessionScriptVivadoRunner(session))
        if session_manager is not None:
            self.session_manager = session_manager
        elif visible_step_executor is not None:
            self.session_manager = InMemoryVivadoSessionManager(
                driver=CallableVivadoGuiDriver(visible_step_executor)
            )
        else:
            self.session_manager = InMemoryVivadoSessionManager()
        self.workspaces: dict[str, WorkspaceContext] = {}
        self.global_toolchain_id: str | None = None
        self.available_toolchains: dict[str, DetectedToolchain] = {
            candidate.toolchain_id: self._normalize_toolchain(candidate)
            for candidate in (available_toolchains or [])
        }

    def discover_toolchains(
        self,
        search_paths: list[str] | None = None,
        platform_name: str | None = None,
    ) -> list[DetectedToolchain]:
        discovered = self.adapter.discover_toolchains(search_paths=search_paths, platform_name=platform_name)
        self.available_toolchains = {candidate.toolchain_id: candidate for candidate in discovered}
        return list(self.available_toolchains.values())

    def get_or_create_workspace(self, workspace_id: str, root_path: str | None = None) -> WorkspaceContext:
        if workspace_id not in self.workspaces:
            self.workspaces[workspace_id] = WorkspaceContext(workspace_id=workspace_id, root_path=root_path)
        workspace = self.workspaces[workspace_id]
        if root_path and not workspace.root_path:
            workspace.root_path = root_path
        return workspace

    def get_toolchain_binding(self, workspace_id: str) -> dict[str, Any]:
        workspace = self.get_or_create_workspace(workspace_id)
        effective = workspace.bound_toolchain_id or self.global_toolchain_id
        return {
            "workspace_id": workspace_id,
            "scope": "workspace" if workspace.bound_toolchain_id else ("global" if self.global_toolchain_id else None),
            "toolchain_id": effective,
        }

    def set_toolchain_binding(
        self,
        workspace_id: str,
        toolchain_id: str,
        *,
        scope: str = "workspace",
    ) -> WorkspaceContext | ErrorEnvelope:
        self._ensure_available_toolchains()
        if scope not in {"workspace", "global"}:
            return self._sync_error(
                code="INVALID_BINDING_SCOPE",
                category=ErrorCategory.VALIDATION,
                message="Binding scope must be 'workspace' or 'global'.",
                detail=scope,
                failed_stage=TaskStage.VALIDATION,
                retryable=False,
            )
        if toolchain_id not in self.available_toolchains:
            return self._sync_error(
                code="TOOLCHAIN_NOT_FOUND",
                category=ErrorCategory.VALIDATION,
                message="The requested toolchain binding was not discovered.",
                detail=toolchain_id,
                failed_stage=TaskStage.VALIDATION,
                retryable=True,
            )

        workspace = self.get_or_create_workspace(workspace_id)
        if scope == "global":
            self.global_toolchain_id = toolchain_id
        else:
            workspace.bound_toolchain_id = toolchain_id
        return workspace

    def open_project(self, workspace_id: str, project_path: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(
            workspace_id,
            root_path=str(Path(project_path).resolve(strict=False).parent),
        )
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(workspace_id, TaskType.OPEN_PROJECT, session_id=workspace.active_session_id)
        self._run_open_project(task, workspace, project_path)
        return task.task_id

    def close_project(self, workspace_id: str) -> dict[str, Any] | ErrorEnvelope:
        workspace = self.get_or_create_workspace(workspace_id)
        if not workspace.active_project_path:
            return {
                "workspace_id": workspace_id,
                "closed_project_path": None,
                "session_id": workspace.active_session_id,
                "warnings": [],
                "summary": "No active project was open for this workspace.",
            }

        toolchain = self._resolve_bound_toolchain_for_sync(workspace)
        if isinstance(toolchain, ErrorEnvelope):
            return toolchain
        if toolchain is None:
            closed = workspace.active_project_path
            session = (
                self.session_manager.get_session(workspace.active_session_id)
                if workspace.active_session_id
                else None
            )
            if session is not None:
                self._clear_session_project_context(session)
            workspace.active_project_path = None
            return {
                "workspace_id": workspace_id,
                "closed_project_path": closed,
                "session_id": workspace.active_session_id,
                "warnings": [
                    {
                        "category": ErrorCategory.SESSION.value,
                        "message": "Project context was cleared locally because no reusable Vivado session was available.",
                    }
                ],
                "summary": "Active project context cleared without GUI-side close_project execution.",
            }

        session_result = self.session_manager.ensure_session(
            workspace_id=workspace.workspace_id,
            toolchain_id=toolchain.toolchain_id,
            tool_name=toolchain.tool_name,
            version=toolchain.version,
            install_path=toolchain.install_path,
            executable_path=toolchain.executable_path,
            platform=toolchain.platform.value,
            project_path=workspace.active_project_path,
            lease_owner_task_id=None,
            allow_reuse=True,
            require_project_match=False,
        )
        if session_result.error or session_result.session is None:
            return session_result.error or self._sync_error(
                code="VIVADO_SESSION_PREPARE_FAILED",
                category=ErrorCategory.SESSION,
                message="Failed to prepare Vivado session for close_project.",
                detail=session_result.reason,
                failed_stage=TaskStage.SESSION_PREPARE,
                retryable=True,
            )

        session = session_result.session
        session_adapter = self._adapter_for_session(session)
        result = session_adapter.close_project(
            toolchain,
            project_path=workspace.active_project_path,
            execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
        )
        self.session_manager.release_session(session.session_id)
        if not result.success:
            return self._error_with_task_context(result.error, task_id=None, raw_log_ref=None) or self._sync_error(
                code="VIVADO_PROJECT_CLOSE_FAILED",
                category=ErrorCategory.EXECUTION,
                message=result.summary,
                detail=workspace.active_project_path,
                failed_stage=TaskStage.PROJECT_PREPARE,
                retryable=False,
            )

        closed_path = workspace.active_project_path
        self._clear_session_project_context(session)
        workspace.active_project_path = None
        return {
            "workspace_id": workspace_id,
            "closed_project_path": closed_path,
            "session_id": workspace.active_session_id,
            "warnings": result.warnings,
            "summary": result.summary,
        }

    def add_sources(self, workspace_id: str, paths: list[str]) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)
        task = self.task_manager.create_task(workspace_id, TaskType.ADD_SOURCES, session_id=workspace.active_session_id)
        self._run_add_paths(task, workspace, paths, task_type=TaskType.ADD_SOURCES)
        return task.task_id

    def add_constraints(self, workspace_id: str, paths: list[str]) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)
        task = self.task_manager.create_task(
            workspace_id,
            TaskType.ADD_CONSTRAINTS,
            session_id=workspace.active_session_id,
        )
        self._run_add_paths(task, workspace, paths, task_type=TaskType.ADD_CONSTRAINTS)
        return task.task_id

    def remove_project_reference(self, workspace_id: str, paths: list[str]) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)
        task = self.task_manager.create_task(
            workspace_id,
            TaskType.REMOVE_PROJECT_REFERENCE,
            session_id=workspace.active_session_id,
        )
        self._run_remove_project_reference(task, workspace, paths)
        return task.task_id

    def run_synthesis(self, workspace_id: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(workspace_id, TaskType.RUN_SYNTHESIS, session_id=workspace.active_session_id)
        self._run_build(task, workspace, task_type=TaskType.RUN_SYNTHESIS)
        return task.task_id

    def run_implementation(self, workspace_id: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.RUN_IMPLEMENTATION,
            session_id=workspace.active_session_id,
        )
        self._run_build(task, workspace, task_type=TaskType.RUN_IMPLEMENTATION)
        return task.task_id

    def generate_bitstream(self, workspace_id: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.GENERATE_BITSTREAM,
            session_id=workspace.active_session_id,
        )
        self._run_build(task, workspace, task_type=TaskType.GENERATE_BITSTREAM)
        return task.task_id

    def configure_debug_ila(
        self,
        workspace_id: str,
        *,
        clock_port: str,
        probe_ports: list[str],
        ila_core_name: str = "u_ila_leds",
        sample_depth: int = 1024,
    ) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.CONFIGURE_DEBUG_ILA,
            session_id=workspace.active_session_id,
        )
        self._run_configure_debug_ila(
            task,
            workspace,
            clock_port=clock_port,
            probe_ports=probe_ports,
            ila_core_name=ila_core_name,
            sample_depth=sample_depth,
        )
        return task.task_id

    def download_bitstream(
        self,
        workspace_id: str,
        *,
        bitstream_path: str | None = None,
        hw_server_url: str = "127.0.0.1:3121",
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
        ltx_path: str | None = None,
    ) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.DOWNLOAD_BITSTREAM,
            session_id=workspace.active_session_id,
        )
        self._run_download_bitstream(
            task,
            workspace,
            bitstream_path=bitstream_path,
            hw_server_url=hw_server_url,
            hw_target_substring=hw_target_substring,
            device_part=device_part,
            ltx_path=ltx_path,
        )
        return task.task_id

    def probe_hardware(
        self,
        workspace_id: str,
        *,
        hw_server_url: str = "127.0.0.1:3121",
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
    ) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.PROBE_HARDWARE,
            session_id=workspace.active_session_id,
        )
        self._run_probe_hardware(
            task,
            workspace,
            hw_server_url=hw_server_url,
            hw_target_substring=hw_target_substring,
            device_part=device_part,
        )
        return task.task_id

    def capture_ila(
        self,
        workspace_id: str,
        *,
        hw_server_url: str = "127.0.0.1:3121",
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
        ila_selector: str | None = None,
    ) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.CAPTURE_ILA,
            session_id=workspace.active_session_id,
        )
        self._run_capture_ila(
            task,
            workspace,
            hw_server_url=hw_server_url,
            hw_target_substring=hw_target_substring,
            device_part=device_part,
            ila_selector=ila_selector,
        )
        return task.task_id

    def read_timing_summary(self, workspace_id: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.READ_TIMING_SUMMARY,
            session_id=workspace.active_session_id,
        )
        self._run_read_timing_summary(task, workspace)
        return task.task_id

    def read_utilization_summary(self, workspace_id: str) -> RequiresUserInput | str:
        workspace = self.get_or_create_workspace(workspace_id)
        if not self._has_effective_binding(workspace):
            return self._requires_toolchain_selection(workspace_id)

        task = self.task_manager.create_task(
            workspace_id,
            TaskType.READ_UTILIZATION_SUMMARY,
            session_id=workspace.active_session_id,
        )
        self._run_read_utilization_summary(task, workspace)
        return task.task_id

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        task = self.task_manager.find_task(task_id)
        return task.to_dict() if task else None

    def list_tasks(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        return self.task_manager.list_tasks(workspace_id=workspace_id)

    def cancel_task(self, task_id: str) -> dict[str, Any] | ErrorEnvelope:
        task = self.task_manager.find_task(task_id)
        if task is None:
            return self._sync_error(
                code="TASK_NOT_FOUND",
                category=ErrorCategory.VALIDATION,
                message="The requested task does not exist.",
                detail=task_id,
                failed_stage=TaskStage.VALIDATION,
                retryable=False,
            )
        task = self.task_manager.request_cancel(task_id)
        return task.to_dict()

    def get_session_snapshot(self, workspace_id: str) -> dict[str, Any] | None:
        workspace = self.get_or_create_workspace(workspace_id)
        if not workspace.active_session_id:
            return None
        session = self.session_manager.get_session(workspace.active_session_id)
        return session.to_dict() if session else None

    def _run_open_project(self, task: TaskRecord, workspace: WorkspaceContext, project_path: str) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=project_path,
                require_project_match=False,
                progress_hint="Preparing Vivado GUI session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.PROJECT_PREPARE, "Opening Vivado project")
            result = self._adapter_for_session(session).open_project(
                toolchain,
                project_path=project_path,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            workspace.active_project_path = result.project_path
            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=VisibleStep.PROJECT_OPENED,
                degraded_message="Failed to focus Vivado project view.",
                success_summary="Project opened successfully.",
                degraded_summary="Project opened, but GUI sync degraded.",
                extra_outputs={"project_summary": result.data, "session_id": workspace.active_session_id},
            )
        finally:
            self._release_session(task)

    def _run_add_paths(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        paths: list[str],
        *,
        task_type: TaskType,
    ) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Open a project before updating sources or constraints.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing Vivado session for project update",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.PROJECT_PREPARE, "Updating project references")
            session_adapter = self._adapter_for_session(session)
            if task_type is TaskType.ADD_SOURCES:
                result = session_adapter.add_sources(
                    toolchain,
                    project_path=workspace.active_project_path,
                    paths=paths,
                    execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
                )
                step = VisibleStep.SOURCES_UPDATED
                degraded_message = "Failed to focus Vivado Sources view."
                success_summary = "Sources updated successfully."
                degraded_summary = "Sources updated, but GUI sync degraded."
            else:
                result = session_adapter.add_constraints(
                    toolchain,
                    project_path=workspace.active_project_path,
                    paths=paths,
                    execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
                )
                step = VisibleStep.CONSTRAINTS_UPDATED
                degraded_message = "Failed to focus Vivado Constraints view."
                success_summary = "Constraints updated successfully."
                degraded_summary = "Constraints updated, but GUI sync degraded."

            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=step,
                degraded_message=degraded_message,
                success_summary=success_summary,
                degraded_summary=degraded_summary,
                extra_outputs={"project_summary": result.data},
                file_paths=paths,
            )
        finally:
            self._release_session(task)

    def _run_remove_project_reference(self, task: TaskRecord, workspace: WorkspaceContext, paths: list[str]) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Open a project before removing project references.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing Vivado session for reference removal",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.PROJECT_PREPARE, "Removing project references")
            result = self._adapter_for_session(session).remove_project_reference(
                toolchain,
                project_path=workspace.active_project_path,
                paths=paths,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            step = self._visible_step_for_paths(paths)
            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=step,
                degraded_message="Failed to refresh the relevant Vivado file view.",
                success_summary="Project references removed successfully.",
                degraded_summary="Project references were removed, but GUI sync degraded.",
                extra_outputs={"project_summary": result.data},
                file_paths=paths,
            )
        finally:
            self._release_session(task)

    def _run_build(self, task: TaskRecord, workspace: WorkspaceContext, *, task_type: TaskType) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Open or create a project before running build steps.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing Vivado build session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.TOOL_EXECUTION, "Executing Vivado build stage")
            session_adapter = self._adapter_for_session(session)
            if task_type is TaskType.RUN_SYNTHESIS:
                result = session_adapter.run_synthesis(
                    toolchain,
                    project_path=workspace.active_project_path,
                    execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
                )
                step = VisibleStep.SYNTHESIS_COMPLETED
                degraded_message = "Failed to switch Vivado GUI to synthesized design view."
                success_summary = "Synthesis finished successfully."
                degraded_summary = "Synthesis finished, but GUI sync degraded."
            elif task_type is TaskType.RUN_IMPLEMENTATION:
                result = session_adapter.run_implementation(
                    toolchain,
                    project_path=workspace.active_project_path,
                    execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
                )
                step = VisibleStep.IMPLEMENTATION_COMPLETED
                degraded_message = "Failed to switch Vivado GUI to implemented design view."
                success_summary = "Implementation finished successfully."
                degraded_summary = "Implementation finished, but GUI sync degraded."
            else:
                result = session_adapter.generate_bitstream(
                    toolchain,
                    project_path=workspace.active_project_path,
                    execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
                )
                step = VisibleStep.BITSTREAM_COMPLETED
                degraded_message = "Failed to refresh Vivado after bitstream generation."
                success_summary = "Bitstream generated successfully."
                degraded_summary = "Bitstream generated, but GUI sync degraded."

            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=step,
                degraded_message=degraded_message,
                success_summary=success_summary,
                degraded_summary=degraded_summary,
                extra_outputs={"session_id": workspace.active_session_id},
                report_paths=result.reports,
            )
        finally:
            self._release_session(task)

    def _run_read_timing_summary(self, task: TaskRecord, workspace: WorkspaceContext) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Timing summary requires an active project context.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing timing-report session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.REPORT_COLLECT, "Collecting timing summary")
            result = self.adapter.read_timing_summary(workspace.active_project_path)
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=VisibleStep.TIMING_REPORT_OPENED,
                degraded_message="Failed to switch Vivado GUI to timing report view.",
                success_summary="Timing summary collected successfully.",
                degraded_summary="Timing summary collected, but GUI failed to open the timing view.",
                report_paths=result.reports,
            )
        finally:
            self._release_session(task)

    def _run_read_utilization_summary(self, task: TaskRecord, workspace: WorkspaceContext) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Utilization summary requires an active project context.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing utilization-report session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.REPORT_COLLECT, "Collecting utilization summary")
            result = self.adapter.read_utilization_summary(workspace.active_project_path)
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            outputs = {
                "project_path": result.project_path,
                "report_paths": result.reports,
                "artifact_paths": result.artifacts,
                "session_id": workspace.active_session_id,
            }
            if result.data:
                outputs["data"] = result.data
            self.task_manager.complete(
                task=task,
                state=TaskState.SUCCEEDED,
                summary="Utilization summary collected successfully.",
                outputs=outputs,
                metrics=result.metrics,
                warnings=result.warnings,
                error=None,
                visible_step_status=None,
            )
        finally:
            self._release_session(task)

    def _run_download_bitstream(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        *,
        bitstream_path: str | None,
        hw_server_url: str,
        hw_target_substring: str | None,
        device_part: str,
        ltx_path: str | None,
    ) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path and not bitstream_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Download requires an active project or an explicit bitstream path.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=bool(workspace.active_project_path),
                progress_hint="Preparing Vivado hardware-programming session",
            )
            if session is None:
                return

            resolved_bitstream_path = bitstream_path or self._default_bitstream_path(workspace.active_project_path or "")
            resolved_ltx_path = ltx_path or self._default_ltx_path(
                workspace.active_project_path or "",
                resolved_bitstream_path,
            )
            if resolved_bitstream_path is None:
                self._fail(
                    task,
                    code="BITSTREAM_PATH_UNRESOLVED",
                    category=ErrorCategory.VALIDATION,
                    message="Unable to infer bitstream path from the active project.",
                    detail=workspace.active_project_path,
                    retryable=False,
                )
                return

            self.task_manager.set_stage(task, TaskStage.TOOL_EXECUTION, "Programming hardware device")
            result = self._adapter_for_session(session).program_hardware_device(
                toolchain,
                bitstream_path=resolved_bitstream_path,
                hw_server_url=hw_server_url,
                hw_target_substring=hw_target_substring,
                device_part=device_part,
                ltx_path=resolved_ltx_path,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            outputs = {
                "project_path": workspace.active_project_path,
                "report_paths": result.reports,
                "artifact_paths": result.artifacts,
                "session_id": workspace.active_session_id,
            }
            if result.data:
                outputs["data"] = result.data
            if workspace.active_project_path:
                self._complete_successful_adapter_result(
                    task,
                    workspace,
                    result,
                    step=VisibleStep.PROJECT_OPENED,
                    degraded_message="Bitstream downloaded, but GUI sync back to the project view degraded.",
                    success_summary="Bitstream downloaded successfully and project view restored.",
                    degraded_summary="Bitstream downloaded, but project-view restore degraded.",
                    extra_outputs={"session_id": workspace.active_session_id},
                )
            else:
                self.task_manager.complete(
                    task=task,
                    state=TaskState.SUCCEEDED,
                    summary="Bitstream downloaded successfully.",
                    outputs=outputs,
                    metrics=result.metrics,
                    warnings=result.warnings,
                    error=None,
                    visible_step_status=None,
                )
        finally:
            self._release_session(task)

    def _run_configure_debug_ila(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        *,
        clock_port: str,
        probe_ports: list[str],
        ila_core_name: str,
        sample_depth: int,
    ) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Open a project before configuring ILA debug probes.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=True,
                progress_hint="Preparing Vivado session for ILA configuration",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.PROJECT_PREPARE, "Configuring project ILA debug core")
            result = self._adapter_for_session(session).configure_debug_ila(
                toolchain,
                project_path=workspace.active_project_path,
                clock_port=clock_port,
                probe_ports=probe_ports,
                ila_core_name=ila_core_name,
                sample_depth=sample_depth,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            self._complete_successful_adapter_result(
                task,
                workspace,
                result,
                step=VisibleStep.PROJECT_OPENED,
                degraded_message="ILA debug core was configured, but GUI sync back to the project view degraded.",
                success_summary="ILA debug core configured successfully.",
                degraded_summary="ILA debug core configured, but project-view restore degraded.",
                extra_outputs={"session_id": workspace.active_session_id},
            )
        finally:
            self._release_session(task)

    def _run_probe_hardware(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        *,
        hw_server_url: str,
        hw_target_substring: str | None,
        device_part: str,
    ) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=False,
                progress_hint="Preparing Vivado hardware probe session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.TOOL_EXECUTION, "Probing hardware status")
            result = self._adapter_for_session(session).probe_hardware_device(
                toolchain,
                project_path=workspace.active_project_path,
                hw_server_url=hw_server_url,
                hw_target_substring=hw_target_substring,
                device_part=device_part,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            outputs = {
                "project_path": workspace.active_project_path,
                "report_paths": result.reports,
                "artifact_paths": result.artifacts,
                "session_id": workspace.active_session_id,
            }
            if result.data:
                outputs["data"] = result.data
            self.task_manager.complete(
                task=task,
                state=TaskState.SUCCEEDED,
                summary="Hardware status collected successfully.",
                outputs=outputs,
                metrics=result.metrics,
                warnings=result.warnings,
                error=None,
                visible_step_status=None,
            )
        finally:
            self._release_session(task)

    def _run_capture_ila(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        *,
        hw_server_url: str,
        hw_target_substring: str | None,
        device_part: str,
        ila_selector: str | None,
    ) -> None:
        self.task_manager.start_task(task)
        try:
            if self._cancel_if_requested(task):
                return
            if not workspace.active_project_path:
                self._fail(
                    task,
                    code="PROJECT_NOT_OPEN",
                    category=ErrorCategory.VALIDATION,
                    message="No active project is open for this workspace.",
                    detail="Open a project before opening the hardware ILA capture view.",
                    retryable=False,
                )
                return

            toolchain = self._resolve_toolchain(workspace, task)
            if toolchain is None:
                return
            session = self._prepare_session(
                task,
                workspace,
                toolchain,
                project_path=workspace.active_project_path,
                require_project_match=False,
                progress_hint="Preparing Vivado ILA capture session",
            )
            if session is None:
                return

            self.task_manager.set_stage(task, TaskStage.TOOL_EXECUTION, "Refreshing hardware and uploading ILA data")
            result = self._adapter_for_session(session).probe_hardware_device(
                toolchain,
                project_path=workspace.active_project_path,
                hw_server_url=hw_server_url,
                hw_target_substring=hw_target_substring,
                device_part=device_part,
                execution_mode=VivadoExecutionMode.SESSION_SCRIPT,
            )
            if not result.success:
                self._complete_failed_adapter_result(task, result)
                return

            result_data = dict(result.data) if isinstance(result.data, dict) else {}
            hw_ila_names = result_data.get("hw_ila_names")
            resolved_ila_selector = ila_selector.strip() if isinstance(ila_selector, str) and ila_selector.strip() else None
            if resolved_ila_selector is None and isinstance(hw_ila_names, list):
                resolved_ila_selector = next(
                    (str(item).strip() for item in hw_ila_names if isinstance(item, str) and str(item).strip()),
                    None,
                )
            if resolved_ila_selector is None:
                self._fail(
                    task,
                    code="HW_ILA_NOT_FOUND",
                    category=ErrorCategory.ENVIRONMENT,
                    message="No hardware ILA cores are visible on the programmed device.",
                    detail=device_part,
                    retryable=True,
                )
                return

            visible_status, warnings, summary, state = self._finalize_with_visibility(
                task,
                workspace,
                step=VisibleStep.ILA_CAPTURE_OPENED,
                success_summary="ILA capture opened successfully.",
                degraded_summary="ILA data uploaded, but GUI capture view degraded.",
                degraded_message="Failed to open Vivado ILA capture view.",
                file_paths=[resolved_ila_selector],
            )
            result_data["selected_hw_ila"] = resolved_ila_selector
            result_data["capture_uploaded"] = True
            outputs = {
                "project_path": workspace.active_project_path,
                "report_paths": result.reports,
                "artifact_paths": result.artifacts,
                "session_id": workspace.active_session_id,
                "data": result_data,
            }
            self.task_manager.complete(
                task=task,
                state=state,
                summary=summary,
                outputs=outputs,
                metrics=result.metrics,
                warnings=list(result.warnings) + warnings,
                error=None,
                visible_step_status=visible_status,
            )
        finally:
            self._release_session(task)

    def _resolve_toolchain(self, workspace: WorkspaceContext, task: TaskRecord) -> DetectedToolchain | None:
        self.task_manager.set_stage(task, TaskStage.BINDING_RESOLUTION, "Resolving workspace toolchain binding")
        toolchain = self._resolve_bound_toolchain(workspace)
        if toolchain is None:
            self._fail(
                task,
                code="BOUND_TOOLCHAIN_NOT_FOUND",
                category=ErrorCategory.BINDING,
                message="Workspace binding does not match any discovered Vivado toolchain.",
                detail=self._effective_toolchain_id(workspace) or "unbound",
                retryable=True,
            )
            return None
        self.task_manager.append_log(task, "info", "orchestrator", f"Using toolchain {toolchain.toolchain_id}.")
        return toolchain

    def _prepare_session(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        toolchain: DetectedToolchain,
        *,
        project_path: str | None,
        require_project_match: bool,
        progress_hint: str,
    ) -> VivadoSession | None:
        self.task_manager.set_stage(task, TaskStage.SESSION_PREPARE, progress_hint)
        acquire = self.session_manager.ensure_session(
            workspace_id=workspace.workspace_id,
            toolchain_id=toolchain.toolchain_id,
            tool_name=toolchain.tool_name,
            version=toolchain.version,
            install_path=toolchain.install_path,
            executable_path=toolchain.executable_path,
            platform=toolchain.platform.value,
            project_path=project_path,
            lease_owner_task_id=task.task_id,
            allow_reuse=True,
            require_project_match=require_project_match,
        )
        if acquire.error or acquire.session is None:
            error = acquire.error or ErrorEnvelope(
                code="VIVADO_SESSION_PREPARE_FAILED",
                category=ErrorCategory.SESSION,
                message="Failed to prepare Vivado session.",
                detail=acquire.reason,
                retryable=True,
                failed_stage=TaskStage.SESSION_PREPARE,
                task_id=task.task_id,
                raw_log_ref=task.log_ref,
            )
            self._fail(
                task,
                code=error.code,
                category=error.category,
                message=error.message,
                detail=error.detail or acquire.reason,
                retryable=error.retryable,
            )
            return None

        workspace.active_session_id = acquire.session.session_id
        task.session_id = acquire.session.session_id
        self.task_manager.append_log(
            task,
            "info",
            "session_manager",
            f"Session {acquire.session.session_id}: {acquire.reason}. state={acquire.session.state.value}.",
        )
        return acquire.session

    def _complete_successful_adapter_result(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        adapter_result: Any,
        *,
        step: VisibleStep,
        degraded_message: str,
        success_summary: str,
        degraded_summary: str,
        extra_outputs: dict[str, Any] | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> TaskResult:
        visible_status, warnings, summary, state = self._finalize_with_visibility(
            task,
            workspace,
            step=step,
            success_summary=success_summary,
            degraded_summary=degraded_summary,
            degraded_message=degraded_message,
            report_paths=report_paths or adapter_result.reports,
            file_paths=file_paths,
        )
        outputs = {
            "project_path": adapter_result.project_path,
            "report_paths": adapter_result.reports,
            "artifact_paths": adapter_result.artifacts,
        }
        if adapter_result.data:
            outputs["data"] = adapter_result.data
        if extra_outputs:
            outputs.update(extra_outputs)
        return self.task_manager.complete(
            task=task,
            state=state,
            summary=summary,
            outputs=outputs,
            metrics=adapter_result.metrics,
            warnings=list(adapter_result.warnings) + warnings,
            error=None,
            visible_step_status=visible_status,
        )

    def _complete_failed_adapter_result(self, task: TaskRecord, adapter_result: Any) -> TaskResult:
        error = self._error_with_task_context(adapter_result.error, task.task_id, task.log_ref)
        summary = adapter_result.summary or (error.message if error else "Vivado operation failed.")
        outputs = {
            "project_path": adapter_result.project_path,
            "report_paths": adapter_result.reports,
            "artifact_paths": adapter_result.artifacts,
        }
        if adapter_result.data:
            outputs["data"] = adapter_result.data
        return self.task_manager.complete(
            task=task,
            state=TaskState.FAILED,
            summary=summary,
            outputs=outputs,
            metrics=adapter_result.metrics,
            warnings=adapter_result.warnings,
            error=error,
            visible_step_status=None,
        )

    def _finalize_with_visibility(
        self,
        task: TaskRecord,
        workspace: WorkspaceContext,
        *,
        step: VisibleStep,
        success_summary: str,
        degraded_summary: str,
        degraded_message: str,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> tuple[VisibleStepStatus, list[dict[str, Any]], str, TaskState]:
        self.task_manager.set_stage(task, TaskStage.VISIBILITY_SYNC, "Syncing GUI visible step")
        result = self.session_manager.sync_visible_step(
            task.session_id,
            step,
            project_path=workspace.active_project_path,
            report_paths=report_paths,
            file_paths=file_paths,
        )
        self.task_manager.emit_visible_step(
            task,
            step,
            result.status,
            result.target_context,
            degraded=result.degraded,
            error=result.error,
        )
        visible_status = VisibleStepStatus(step=step, status=result.status, degraded=result.degraded)
        if result.degraded:
            warning: dict[str, Any] = {
                "category": ErrorCategory.VISIBILITY.value,
                "message": degraded_message,
            }
            if result.error is not None and result.error.detail:
                warning["detail"] = result.error.detail
            return visible_status, [warning], degraded_summary, TaskState.PARTIAL_SUCCESS
        return visible_status, [], success_summary, TaskState.SUCCEEDED

    def _adapter_for_session(self, session: VivadoSession) -> VivadoAdapter:
        return VivadoAdapter(
            discovery=self.adapter.discovery,
            runner=self.session_runner_factory(session),
            command_builder=self.adapter.command_builder,
            project_parser=self.adapter.project_parser,
            report_parser=self.adapter.report_parser,
        )

    def _requires_toolchain_selection(self, workspace_id: str) -> RequiresUserInput:
        candidates = [self._candidate_dict(toolchain) for toolchain in self._ensure_available_toolchains().values()]
        return RequiresUserInput(
            workspace_id=workspace_id,
            candidate_toolchains=candidates,
            message="Select a Vivado version for this workspace before continuing.",
        )

    def _ensure_available_toolchains(self) -> dict[str, DetectedToolchain]:
        if not self.available_toolchains:
            self.discover_toolchains()
        return self.available_toolchains

    def _normalize_toolchain(self, candidate: DetectedToolchain | ToolchainCandidate) -> DetectedToolchain:
        if isinstance(candidate, ToolchainCandidate):
            return candidate.to_detected_toolchain()
        return candidate

    def _candidate_dict(self, toolchain: DetectedToolchain) -> dict[str, Any]:
        return {
            "toolchain_id": toolchain.toolchain_id,
            "tool_name": toolchain.tool_name,
            "version": toolchain.version,
            "install_path": toolchain.install_path,
            "capabilities": toolchain.capabilities,
        }

    def _has_effective_binding(self, workspace: WorkspaceContext) -> bool:
        return bool(self._effective_toolchain_id(workspace))

    def _effective_toolchain_id(self, workspace: WorkspaceContext) -> str | None:
        return workspace.bound_toolchain_id or self.global_toolchain_id

    def _resolve_bound_toolchain(self, workspace: WorkspaceContext) -> DetectedToolchain | None:
        binding = self._effective_toolchain_id(workspace)
        if not binding:
            return None
        return self._ensure_available_toolchains().get(binding)

    def _resolve_bound_toolchain_for_sync(self, workspace: WorkspaceContext) -> DetectedToolchain | ErrorEnvelope | None:
        binding = self._effective_toolchain_id(workspace)
        if not binding:
            session = (
                self.session_manager.get_session(workspace.active_session_id)
                if workspace.active_session_id
                else None
            )
            if session is None:
                return None
            binding = session.toolchain_id
        toolchain = self._ensure_available_toolchains().get(binding)
        if toolchain is None:
            return self._sync_error(
                code="BOUND_TOOLCHAIN_NOT_FOUND",
                category=ErrorCategory.BINDING,
                message="Workspace binding does not match any discovered Vivado toolchain.",
                detail=binding,
                failed_stage=TaskStage.BINDING_RESOLUTION,
                retryable=True,
            )
        return toolchain

    def _visible_step_for_paths(self, paths: list[str]) -> VisibleStep:
        if paths and all(path.lower().endswith(".xdc") for path in paths):
            return VisibleStep.CONSTRAINTS_UPDATED
        return VisibleStep.SOURCES_UPDATED

    def _default_bitstream_path(self, project_path: str) -> str | None:
        if not project_path:
            return None
        normalized_project_path = str(Path(project_path).resolve(strict=False))
        try:
            project = self.adapter.project_parser.get_summary(normalized_project_path)
        except Exception:
            return None
        run_dir = Path(normalized_project_path).parent / f"{Path(normalized_project_path).stem}.runs" / "impl_1"
        return str((run_dir / f"{project.top or project.project_name}.bit").resolve(strict=False))

    def _default_ltx_path(self, project_path: str, bitstream_path: str | None) -> str | None:
        candidate = None
        if bitstream_path:
            candidate = Path(bitstream_path).with_suffix(".ltx")
        elif project_path:
            bit_path = self._default_bitstream_path(project_path)
            if bit_path:
                candidate = Path(bit_path).with_suffix(".ltx")
        if candidate is None or not candidate.exists():
            return None
        return str(candidate.resolve(strict=False))

    def _cancel_if_requested(self, task: TaskRecord) -> bool:
        if task.cancel_requested or task.state == TaskState.CANCEL_REQUESTED:
            self.task_manager.cancel_at_safe_boundary(task)
            return True
        return False

    def _release_session(self, task: TaskRecord) -> None:
        if task.session_id:
            self.session_manager.release_session(task.session_id, task.task_id)

    def _clear_session_project_context(self, session: VivadoSession) -> None:
        session.project_path = None
        session.last_visible_step = None
        session.last_target_context = None

    def _error_with_task_context(
        self,
        error: ErrorEnvelope | None,
        task_id: str | None,
        raw_log_ref: str | None,
    ) -> ErrorEnvelope | None:
        if error is None:
            return None
        return ErrorEnvelope(
            code=error.code,
            category=error.category,
            message=error.message,
            detail=error.detail,
            retryable=error.retryable,
            failed_stage=error.failed_stage,
            task_id=task_id,
            raw_log_ref=raw_log_ref,
        )

    def _sync_error(
        self,
        *,
        code: str,
        category: ErrorCategory,
        message: str,
        detail: str,
        failed_stage: TaskStage,
        retryable: bool,
    ) -> ErrorEnvelope:
        return ErrorEnvelope(
            code=code,
            category=category,
            message=message,
            detail=detail,
            retryable=retryable,
            failed_stage=failed_stage,
            task_id=None,
            raw_log_ref=None,
        )

    def _fail(
        self,
        task: TaskRecord,
        code: str,
        category: ErrorCategory,
        message: str,
        detail: str,
        retryable: bool,
    ) -> None:
        self.task_manager.append_log(task, "error", "orchestrator", message)
        error = ErrorEnvelope(
            code=code,
            category=category,
            message=message,
            detail=detail,
            retryable=retryable,
            failed_stage=task.stage,
            task_id=task.task_id,
            raw_log_ref=task.log_ref,
        )
        self.task_manager.complete(
            task=task,
            state=TaskState.FAILED,
            summary=message,
            outputs={},
            metrics={},
            warnings=[],
            error=error,
            visible_step_status=None,
        )

from __future__ import annotations

import ctypes
import errno
import os
import subprocess
from pathlib import Path
from threading import RLock
from typing import Protocol
from uuid import uuid4

from fpga_mcp.orchestration.models import ErrorCategory, ErrorEnvelope, TaskStage, VisibleStep, utc_now

from .bootstrap import (
    await_metadata,
    create_session_dir,
    encode_eval_command,
    metadata_path_for,
    send_control_command,
    write_bootstrap_script,
)
from .models import (
    GuiDriverResult,
    SessionAcquireResult,
    SessionActionResult,
    SessionLaunchRequest,
    SessionLaunchResult,
    SessionProbeResult,
    VivadoSession,
    VivadoSessionHealth,
    VivadoSessionState,
)
from .visible_steps import resolve_visible_step_route


class VivadoGuiLauncher(Protocol):
    def launch(self, request: SessionLaunchRequest) -> SessionLaunchResult:
        ...

    def close(self, session: VivadoSession) -> None:
        ...


class VivadoGuiDriver(Protocol):
    def ping(self, session: VivadoSession) -> GuiDriverResult:
        ...

    def sync_visible_step(
        self,
        session: VivadoSession,
        step: VisibleStep,
        target_context: str,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> GuiDriverResult:
        ...


class NoopVivadoGuiLauncher:
    def launch(self, request: SessionLaunchRequest) -> SessionLaunchResult:
        return SessionLaunchResult(
            process_id=os.getpid(),
            command=[request.executable_path or "vivado", "-mode", "gui"],
            cwd=str(Path(request.project_path).parent) if request.project_path else None,
        )

    def close(self, session: VivadoSession) -> None:
        return None


class SubprocessVivadoGuiLauncher:
    def launch(self, request: SessionLaunchRequest) -> SessionLaunchResult:
        session_dir = create_session_dir(request.session_id)
        metadata_path = metadata_path_for(session_dir)
        bootstrap_script_path = session_dir / "bootstrap_session.tcl"
        write_bootstrap_script(bootstrap_script_path, session_dir, request.project_path)

        argv = [
            request.executable_path,
            "-mode",
            "gui",
            "-source",
            str(bootstrap_script_path),
            "-tclargs",
            str(session_dir),
            request.project_path or "",
        ]
        cwd = str(Path(request.project_path).parent) if request.project_path else None
        kwargs: dict[str, object] = {
            "cwd": cwd,
            "env": {**os.environ, "XILINX_VIVADO": request.install_path},
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if request.platform == "windows" and hasattr(subprocess, "CREATE_NO_WINDOW"):
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW

        process = subprocess.Popen(argv, **kwargs)
        metadata = await_metadata(session_dir)
        return SessionLaunchResult(
            process_id=process.pid,
            command=argv,
            cwd=cwd,
            control_port=int(metadata["port"]),
            session_dir=str(session_dir),
            bootstrap_script_path=str(bootstrap_script_path),
            metadata_path=str(metadata_path),
            process_handle=process,
        )

    def close(self, session: VivadoSession) -> None:
        if session.process_id is None:
            return
        if session.control_port is not None:
            send_control_command(session, "SHUTDOWN", timeout_sec=2.0)
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(session.process_id), "/T", "/F"],
                check=False,
                capture_output=True,
                text=True,
            )
            return
        try:
            os.kill(session.process_id, 15)
        except OSError:
            return


class MappingOnlyVivadoGuiDriver:
    def ping(self, session: VivadoSession) -> GuiDriverResult:
        if session.state in {VivadoSessionState.LOST, VivadoSessionState.CLOSED}:
            return GuiDriverResult(
                success=False,
                detail="Session is not available for GUI synchronization.",
                session_lost=session.state is VivadoSessionState.LOST,
            )
        return GuiDriverResult(success=True)

    def sync_visible_step(
        self,
        session: VivadoSession,
        step: VisibleStep,
        target_context: str,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> GuiDriverResult:
        return self.ping(session)


class CallableVivadoGuiDriver:
    def __init__(self, callback) -> None:
        self._callback = callback

    def ping(self, session: VivadoSession) -> GuiDriverResult:
        return GuiDriverResult(success=True)

    def sync_visible_step(
        self,
        session: VivadoSession,
        step: VisibleStep,
        target_context: str,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> GuiDriverResult:
        ok = bool(self._callback(session, step, target_context, project_path, report_paths, file_paths))
        if ok:
            return GuiDriverResult(success=True)
        return GuiDriverResult(success=False, detail="Injected GUI driver reported a visibility sync failure.")


class TclSocketVivadoGuiDriver:
    def __init__(self, *, timeout_sec: float = 60.0) -> None:
        self.timeout_sec = timeout_sec

    def ping(self, session: VivadoSession) -> GuiDriverResult:
        ok, detail = send_control_command(session, "PING", timeout_sec=self.timeout_sec)
        return GuiDriverResult(success=ok, detail=detail, session_lost=not ok)

    def sync_visible_step(
        self,
        session: VivadoSession,
        step: VisibleStep,
        target_context: str,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> GuiDriverResult:
        script = _build_navigation_script(
            step,
            project_path=project_path or session.project_path,
            report_paths=report_paths or [],
            file_paths=file_paths or [],
        )
        ok, detail = send_control_command(session, encode_eval_command(script), timeout_sec=self.timeout_sec)
        return GuiDriverResult(success=ok, detail=detail, session_lost=not ok and "refused" in detail.lower())


class InMemoryVivadoSessionManager:
    def __init__(
        self,
        *,
        launcher: VivadoGuiLauncher | None = None,
        driver: VivadoGuiDriver | None = None,
    ) -> None:
        self._lock = RLock()
        self._launcher = launcher or SubprocessVivadoGuiLauncher()
        self._driver = driver or TclSocketVivadoGuiDriver()
        self._sessions: dict[str, VivadoSession] = {}
        self._workspace_index: dict[str, str] = {}
        self._process_handles: dict[str, object] = {}

    def ensure_session(
        self,
        *,
        workspace_id: str,
        toolchain_id: str,
        tool_name: str,
        version: str,
        install_path: str,
        executable_path: str,
        platform: str,
        project_path: str | None,
        lease_owner_task_id: str | None,
        allow_reuse: bool = True,
        require_project_match: bool = False,
    ) -> SessionAcquireResult:
        with self._lock:
            existing = self._get_workspace_session_locked(workspace_id)
            if existing is not None:
                probe = self._probe_locked(existing)
                reusable, reason = self._can_reuse(
                    existing,
                    probe,
                    toolchain_id=toolchain_id,
                    lease_owner_task_id=lease_owner_task_id,
                    project_path=project_path,
                    allow_reuse=allow_reuse,
                    require_project_match=require_project_match,
                )
                if reusable:
                    existing.project_path = project_path or existing.project_path
                    existing.lease_owner_task_id = lease_owner_task_id
                    existing.last_active_at = utc_now()
                    if existing.health is VivadoSessionHealth.DEGRADED:
                        existing.state = VivadoSessionState.DEGRADED
                    elif lease_owner_task_id:
                        existing.state = VivadoSessionState.BUSY
                    else:
                        existing.state = VivadoSessionState.READY
                    return SessionAcquireResult(
                        session=existing,
                        reused=True,
                        recreated=False,
                        reason=reason,
                        probe=probe,
                    )
                self._close_locked(existing)

            session_id = f"vs_{uuid4().hex[:8]}"
            request = SessionLaunchRequest(
                workspace_id=workspace_id,
                toolchain_id=toolchain_id,
                tool_name=tool_name,
                version=version,
                install_path=install_path,
                executable_path=executable_path,
                platform=platform,
                project_path=project_path,
                session_id=session_id,
            )
            try:
                launch = self._launcher.launch(request)
            except Exception as exc:
                error = ErrorEnvelope(
                    code="VIVADO_GUI_LAUNCH_FAILED",
                    category=ErrorCategory.SESSION,
                    message="Failed to launch Vivado GUI session.",
                    detail=str(exc),
                    retryable=True,
                    failed_stage=TaskStage.SESSION_PREPARE,
                    task_id=lease_owner_task_id,
                    raw_log_ref=None,
                )
                return SessionAcquireResult(
                    session=None,
                    reused=False,
                    recreated=existing is not None,
                    reason="launch_failed",
                    probe=None,
                    error=error,
                )

            session = VivadoSession(
                session_id=session_id,
                workspace_id=workspace_id,
                toolchain_id=toolchain_id,
                tool_name=tool_name,
                toolchain_version=version,
                install_path=install_path,
                executable_path=executable_path,
                platform=platform,
                process_id=launch.process_id,
                control_port=launch.control_port,
                session_dir=launch.session_dir,
                bootstrap_script_path=launch.bootstrap_script_path,
                metadata_path=launch.metadata_path,
                project_path=project_path,
                state=VivadoSessionState.STARTING,
                health=VivadoSessionHealth.HEALTHY,
                lease_owner_task_id=lease_owner_task_id,
            )
            self._sessions[session_id] = session
            self._workspace_index[workspace_id] = session_id
            if launch.process_handle is not None:
                self._process_handles[session_id] = launch.process_handle
            probe = self._probe_locked(session)
            return SessionAcquireResult(
                session=session,
                reused=False,
                recreated=existing is not None,
                reason="launched_new_session",
                probe=probe,
            )

    def probe_session(self, session_id: str) -> SessionProbeResult:
        with self._lock:
            return self._probe_locked(self._sessions[session_id])

    def release_session(self, session_id: str, lease_owner_task_id: str | None = None) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            if lease_owner_task_id is None or session.lease_owner_task_id == lease_owner_task_id:
                session.lease_owner_task_id = None
            if session.health is VivadoSessionHealth.DEGRADED:
                session.state = VivadoSessionState.DEGRADED
                return
            probe = self._probe_locked(session)
            if probe.state in {VivadoSessionState.READY, VivadoSessionState.DEGRADED}:
                session.state = probe.state

    def close_session(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                return
            self._close_locked(session)

    def get_session(self, session_id: str) -> VivadoSession | None:
        with self._lock:
            return self._sessions.get(session_id)

    def get_workspace_session(self, workspace_id: str) -> VivadoSession | None:
        with self._lock:
            return self._get_workspace_session_locked(workspace_id)

    def sync_visible_step(
        self,
        session_id: str,
        step: VisibleStep,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> SessionActionResult:
        with self._lock:
            session = self._sessions[session_id]
            probe = self._probe_locked(session)
            route = resolve_visible_step_route(step, session.toolchain_version)
            if probe.state in {VivadoSessionState.LOST, VivadoSessionState.CLOSED}:
                error = self._visibility_error(
                    task_id=session.lease_owner_task_id,
                    detail="Session is lost before GUI context sync.",
                    target_context=route.target_context,
                )
                return SessionActionResult(
                    success=False,
                    degraded=True,
                    target_context=route.target_context,
                    route=route,
                    session_state=probe.state,
                    detail=error.detail,
                    error=error,
                )
            if not route.implemented:
                session.state = VivadoSessionState.DEGRADED
                session.health = VivadoSessionHealth.DEGRADED
                session.degradation_reason = route.notes or "Visible step is reserved only in v1."
                error = self._visibility_error(
                    task_id=session.lease_owner_task_id,
                    detail=session.degradation_reason,
                    target_context=route.target_context,
                )
                return SessionActionResult(
                    success=False,
                    degraded=True,
                    target_context=route.target_context,
                    route=route,
                    session_state=session.state,
                    detail=session.degradation_reason,
                    error=error,
                )

            driver_result = self._driver.sync_visible_step(
                session,
                step,
                route.target_context,
                project_path=project_path,
                report_paths=report_paths,
                file_paths=file_paths,
            )
            if driver_result.success:
                session.last_visible_step = step
                session.last_target_context = route.target_context
                session.last_active_at = utc_now()
                session.project_path = project_path or session.project_path
                if session.health is VivadoSessionHealth.DEGRADED:
                    session.state = VivadoSessionState.DEGRADED
                elif session.lease_owner_task_id:
                    session.state = VivadoSessionState.BUSY
                else:
                    session.state = VivadoSessionState.READY
                return SessionActionResult(
                    success=True,
                    degraded=False,
                    target_context=route.target_context,
                    route=route,
                    session_state=session.state,
                    detail=driver_result.detail,
                )

            process_alive = self._is_process_alive(session)
            if driver_result.session_lost or not process_alive:
                session.state = VivadoSessionState.LOST
                session.health = VivadoSessionHealth.LOST
                session.degradation_reason = driver_result.detail or "Vivado GUI session is no longer reachable."
            else:
                session.state = VivadoSessionState.DEGRADED
                session.health = VivadoSessionHealth.DEGRADED
                session.degradation_reason = driver_result.detail or "Vivado GUI context sync failed."

            error = self._visibility_error(
                task_id=session.lease_owner_task_id,
                detail=session.degradation_reason,
                target_context=route.target_context,
            )
            return SessionActionResult(
                success=False,
                degraded=True,
                target_context=route.target_context,
                route=route,
                session_state=session.state,
                detail=session.degradation_reason,
                error=error,
            )

    def _get_workspace_session_locked(self, workspace_id: str) -> VivadoSession | None:
        session_id = self._workspace_index.get(workspace_id)
        if session_id is None:
            return None
        return self._sessions.get(session_id)

    def _can_reuse(
        self,
        session: VivadoSession,
        probe: SessionProbeResult,
        *,
        toolchain_id: str,
        lease_owner_task_id: str | None,
        project_path: str | None,
        allow_reuse: bool,
        require_project_match: bool,
    ) -> tuple[bool, str]:
        if not allow_reuse:
            return False, "reuse_disabled"
        if session.toolchain_id != toolchain_id:
            return False, "toolchain_mismatch"
        if not probe.process_alive:
            return False, "process_not_alive"
        if probe.state is VivadoSessionState.LOST:
            return False, "session_lost"
        if session.lease_owner_task_id not in {None, lease_owner_task_id}:
            return False, "session_busy"
        if require_project_match and session.project_path not in {None, project_path}:
            return False, "project_mismatch"
        if session.health is VivadoSessionHealth.DEGRADED:
            return True, "reusing_degraded_session"
        return True, "reusing_ready_session"

    def _probe_locked(self, session: VivadoSession) -> SessionProbeResult:
        process_alive = self._is_process_alive(session)
        if not process_alive:
            session.state = VivadoSessionState.LOST
            session.health = VivadoSessionHealth.LOST
            session.lease_owner_task_id = None
            return SessionProbeResult(
                session_id=session.session_id,
                state=session.state,
                health=session.health,
                process_alive=False,
                reusable=False,
                reason="process_not_alive",
            )

        ping = self._driver.ping(session)
        if not ping.success:
            session.health = VivadoSessionHealth.DEGRADED
            session.state = VivadoSessionState.DEGRADED
            session.degradation_reason = ping.detail or "Vivado GUI control channel is unhealthy."
            return SessionProbeResult(
                session_id=session.session_id,
                state=session.state,
                health=session.health,
                process_alive=True,
                reusable=True,
                reason="control_channel_unhealthy",
            )

        session.degradation_reason = None
        session.health = VivadoSessionHealth.HEALTHY
        if session.lease_owner_task_id:
            session.state = VivadoSessionState.BUSY
        else:
            session.state = VivadoSessionState.READY

        return SessionProbeResult(
            session_id=session.session_id,
            state=session.state,
            health=session.health,
            process_alive=True,
            reusable=True,
            reason=None,
        )

    def _close_locked(self, session: VivadoSession) -> None:
        if session.state in {VivadoSessionState.CLOSED, VivadoSessionState.CLOSING}:
            return
        session.state = VivadoSessionState.CLOSING
        self._launcher.close(session)
        session.state = VivadoSessionState.CLOSED
        session.lease_owner_task_id = None
        session.last_active_at = utc_now()

    def _is_process_alive(self, session: VivadoSession) -> bool:
        handle = self._process_handles.get(session.session_id)
        if handle is not None and hasattr(handle, "poll"):
            return handle.poll() is None
        if session.process_id is None:
            return False
        return _is_pid_alive(session.process_id)

    def _visibility_error(self, *, task_id: str | None, detail: str, target_context: str) -> ErrorEnvelope:
        return ErrorEnvelope(
            code="VISIBLE_STEP_SYNC_FAILED",
            category=ErrorCategory.VISIBILITY,
            message="Failed to switch Vivado GUI to the requested context.",
            detail=f"{target_context}: {detail}",
            retryable=True,
            failed_stage=TaskStage.VISIBILITY_SYNC,
            task_id=task_id,
            raw_log_ref=None,
        )


def _quote(value: str) -> str:
    return "{" + value.replace("}", "\\}") + "}"


def _build_navigation_script(
    step: VisibleStep,
    *,
    project_path: str | None,
    report_paths: list[str],
    file_paths: list[str],
) -> str:
    helpers = """
proc fpga_mcp_try_commands {commands} {
    set errors {}
    foreach cmd $commands {
        if {[catch {uplevel #0 $cmd} result opts]} {
            lappend errors "$cmd => $result"
        } else {
            return [list 1 $result]
        }
    }
    return [list 0 [join $errors " | "]]
}
proc fpga_mcp_current_project_path {} {
    if {[catch {current_project} fpga_mcp_current_project] || $fpga_mcp_current_project eq ""} {
        return ""
    }
    set fpga_mcp_current_dir ""
    catch {set fpga_mcp_current_dir [get_property DIRECTORY $fpga_mcp_current_project]}
    set fpga_mcp_current_name ""
    catch {set fpga_mcp_current_name [get_property NAME $fpga_mcp_current_project]}
    if {$fpga_mcp_current_dir eq "" || $fpga_mcp_current_name eq ""} {
        return ""
    }
    return [file normalize [file join $fpga_mcp_current_dir "${fpga_mcp_current_name}.xpr"]]
}
proc fpga_mcp_ensure_project_open {project_path} {
    if {$project_path eq ""} {
        return
    }
    set fpga_mcp_target_project_path [file normalize $project_path]
    set fpga_mcp_current_project_path [fpga_mcp_current_project_path]
    if {$fpga_mcp_current_project_path ne "" && [string equal -nocase $fpga_mcp_current_project_path $fpga_mcp_target_project_path]} {
        return
    }
    catch {close_project}
    if {[catch {open_project $project_path} fpga_mcp_open_error]} {
        error "open_project $project_path => $fpga_mcp_open_error"
    }
}
proc fpga_mcp_resolve_bd_design {selector} {
    if {$selector eq ""} {
        set fpga_mcp_bd_files [get_files -quiet *.bd]
        if {[llength $fpga_mcp_bd_files] == 0} {
            error "No Block Design file is available in the current project."
        }
        return [lindex $fpga_mcp_bd_files 0]
    }
    if {[file exists $selector]} {
        return $selector
    }
    set fpga_mcp_bd_matches [get_files -quiet $selector]
    if {[llength $fpga_mcp_bd_matches] == 0} {
        set fpga_mcp_bd_matches [get_files -quiet "*$selector*"]
    }
    if {[llength $fpga_mcp_bd_matches] == 0} {
        error "Cannot resolve Block Design target: $selector"
    }
    return [lindex $fpga_mcp_bd_matches 0]
}
proc fpga_mcp_safe_prop {prop obj} {
    set value ""
    catch {set value [get_property $prop $obj]}
    return $value
}
proc fpga_mcp_select_hw_device {{part_hint "xc7z020"}} {
    set fpga_mcp_hw_devices {}
    catch {set fpga_mcp_hw_devices [get_hw_devices]}
    if {[llength $fpga_mcp_hw_devices] == 0} {
        error "No hardware devices are available in Hardware Manager."
    }

    set fpga_mcp_part_match ""
    set fpga_mcp_fpga_fallback ""
    foreach fpga_mcp_device $fpga_mcp_hw_devices {
        set fpga_mcp_part [string tolower [fpga_mcp_safe_prop PART $fpga_mcp_device]]
        set fpga_mcp_name [string tolower [fpga_mcp_safe_prop NAME $fpga_mcp_device]]
        if {$part_hint ne "" && $fpga_mcp_part eq [string tolower $part_hint]} {
            set fpga_mcp_part_match $fpga_mcp_device
            break
        }
        if {$fpga_mcp_fpga_fallback eq "" && $fpga_mcp_part ne "" && ![string match "*arm_dap*" $fpga_mcp_name]} {
            set fpga_mcp_fpga_fallback $fpga_mcp_device
        }
    }
    if {$fpga_mcp_part_match ne ""} {
        return $fpga_mcp_part_match
    }
    if {$fpga_mcp_fpga_fallback ne ""} {
        return $fpga_mcp_fpga_fallback
    }
    error "Unable to resolve an FPGA hardware device from the current target."
}
proc fpga_mcp_ensure_hw_context {} {
    global fpga_mcp_active_hw_device
    catch {open_hw_manager}
    catch {connect_hw_server}
    catch {open_hw_target}
    set fpga_mcp_active_hw_device [fpga_mcp_select_hw_device]
    catch {current_hw_device $fpga_mcp_active_hw_device}
    catch {refresh_hw_device $fpga_mcp_active_hw_device}
    return $fpga_mcp_active_hw_device
}
proc fpga_mcp_resolve_hw_ila {selector} {
    set fpga_mcp_hw_ilas {}
    if {$selector ne ""} {
        catch {set fpga_mcp_hw_ilas [get_hw_ilas $selector]}
    }
    if {[llength $fpga_mcp_hw_ilas] == 0} {
        catch {set fpga_mcp_hw_ilas [get_hw_ilas]}
    }
    if {[llength $fpga_mcp_hw_ilas] == 0} {
        error "No hardware ILA cores are available."
    }
    return [lindex $fpga_mcp_hw_ilas 0]
}
"""

    def finish(value: str) -> str:
        return f'set fpga_mcp_nav_result "{value}"\nset fpga_mcp_nav_result'

    if step is VisibleStep.PROJECT_OPENED:
        if not project_path:
            raise ValueError("project_opened requires a project_path")
        body = f"""
set fpga_mcp_result [fpga_mcp_try_commands [list \
    [list update_compile_order -fileset sources_1] \
    [list current_project]]]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display project context: [lindex $fpga_mcp_result 1]"
}}
{finish("project_opened")}
"""
        return helpers + body

    if step in {VisibleStep.SOURCES_UPDATED, VisibleStep.CONSTRAINTS_UPDATED}:
        target_file = file_paths[-1] if file_paths else ""
        fileset = "sources_1" if step is VisibleStep.SOURCES_UPDATED else "constrs_1"
        if not target_file:
            raise ValueError(f"{step.value} requires file_paths")
        quoted_project_path = _quote(project_path or "")
        body = f"""
if {{{quoted_project_path} ne {{}}}} {{
    fpga_mcp_ensure_project_open {quoted_project_path}
}}
set fpga_mcp_target {_quote(target_file)}
set fpga_mcp_result [fpga_mcp_try_commands [list \
    [list open_files $fpga_mcp_target] \
    [list open_file $fpga_mcp_target] \
    [list update_compile_order -fileset {fileset}]]]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display file context for {step.value}: [lindex $fpga_mcp_result 1]"
}}
{finish(step.value)}
"""
        return helpers + body

    if step is VisibleStep.BLOCK_DESIGN_OPENED:
        quoted_project_path = _quote(project_path or "")
        bd_target = file_paths[-1] if file_paths else ""
        quoted_bd_target = _quote(bd_target)
        body = f"""
if {{{quoted_project_path} ne {{}}}} {{
    fpga_mcp_ensure_project_open {quoted_project_path}
}}
set fpga_mcp_bd_target {quoted_bd_target}
set fpga_mcp_bd_design [fpga_mcp_resolve_bd_design $fpga_mcp_bd_target]
set fpga_mcp_result [fpga_mcp_try_commands [list \
    [list open_bd_design $fpga_mcp_bd_design] \
    [list open_files $fpga_mcp_bd_design]]]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display Block Design context: [lindex $fpga_mcp_result 1]"
}}
{finish("block_design_opened")}
"""
        return helpers + body

    if step is VisibleStep.SIMULATION_RESULT_OPENED:
        quoted_project_path = _quote(project_path or "")
        simulation_target = file_paths[-1] if file_paths else ""
        quoted_simulation_target = _quote(simulation_target)
        body = f"""
if {{{quoted_project_path} ne {{}}}} {{
    fpga_mcp_ensure_project_open {quoted_project_path}
}}
set fpga_mcp_simulation_target {quoted_simulation_target}
set fpga_mcp_commands [list]
if {{$fpga_mcp_simulation_target ne ""}} {{
    lappend fpga_mcp_commands [list open_wave_config $fpga_mcp_simulation_target]
    lappend fpga_mcp_commands [list open_wave_database $fpga_mcp_simulation_target]
}}
lappend fpga_mcp_commands [list launch_simulation -simset sim_1]
lappend fpga_mcp_commands [list launch_simulation]
set fpga_mcp_result [fpga_mcp_try_commands $fpga_mcp_commands]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display simulation result context: [lindex $fpga_mcp_result 1]"
}}
{finish("simulation_result_opened")}
"""
        return helpers + body

    if step is VisibleStep.SYNTHESIS_COMPLETED:
        quoted_project_path = _quote(project_path or "")
        body = (
            f"if {{{quoted_project_path} ne {{}}}} {{\n"
            f"    fpga_mcp_ensure_project_open {quoted_project_path}\n"
            "}\n"
            "set fpga_mcp_result [fpga_mcp_try_commands [list \\\n"
            "    [list open_run synth_1] \\\n"
            "    [list open_synth_design]]]\n"
            "if {![lindex $fpga_mcp_result 0]} {\n"
            "    error \"Failed to display synthesized design context: [lindex $fpga_mcp_result 1]\"\n"
            "}\n"
            "catch {open_synth_design}\n"
            + finish("synthesis_completed")
            + "\n"
        )
        return helpers + body

    if step is VisibleStep.IMPLEMENTATION_COMPLETED:
        quoted_project_path = _quote(project_path or "")
        body = (
            f"if {{{quoted_project_path} ne {{}}}} {{\n"
            f"    fpga_mcp_ensure_project_open {quoted_project_path}\n"
            "}\n"
            "set fpga_mcp_result [fpga_mcp_try_commands [list \\\n"
            "    [list open_run impl_1] \\\n"
            "    [list open_impl_design]]]\n"
            "if {![lindex $fpga_mcp_result 0]} {\n"
            "    error \"Failed to display implemented design context: [lindex $fpga_mcp_result 1]\"\n"
            "}\n"
            "catch {open_impl_design}\n"
            + finish("implementation_completed")
            + "\n"
        )
        return helpers + body

    if step is VisibleStep.BITSTREAM_COMPLETED:
        quoted_project_path = _quote(project_path or "")
        body = (
            f"if {{{quoted_project_path} ne {{}}}} {{\n"
            f"    fpga_mcp_ensure_project_open {quoted_project_path}\n"
            "}\n"
            "set fpga_mcp_result [fpga_mcp_try_commands [list \\\n"
            "    [list open_run impl_1] \\\n"
            "    [list open_impl_design]]]\n"
            "if {![lindex $fpga_mcp_result 0]} {\n"
            "    error \"Failed to display bitstream generation context: [lindex $fpga_mcp_result 1]\"\n"
            "}\n"
            "catch {open_impl_design}\n"
            + finish("bitstream_completed")
            + "\n"
        )
        return helpers + body

    if step is VisibleStep.TIMING_REPORT_OPENED:
        quoted_project_path = _quote(project_path or "")
        body = (
            f"if {{{quoted_project_path} ne {{}}}} {{\n"
            f"    fpga_mcp_ensure_project_open {quoted_project_path}\n"
            "}\n"
            "catch {open_run impl_1}\n"
            "catch {open_impl_design}\n"
            "set fpga_mcp_result [fpga_mcp_try_commands [list \\\n"
            "    [list report_timing_summary -name FPGA_MCP_TIMING_SUMMARY] \\\n"
            "    [list report_timing_summary]]]\n"
            "if {![lindex $fpga_mcp_result 0]} {\n"
            "    error \"Failed to display timing report context: [lindex $fpga_mcp_result 1]\"\n"
            "}\n"
            + finish("timing_report_opened")
            + "\n"
        )
        return helpers + body

    if step is VisibleStep.ILA_CONFIG_OPENED:
        ila_selector = file_paths[-1] if file_paths else ""
        quoted_ila_selector = _quote(ila_selector)
        body = f"""
fpga_mcp_ensure_hw_context
set fpga_mcp_ila_selector {quoted_ila_selector}
set fpga_mcp_hw_ila [fpga_mcp_resolve_hw_ila $fpga_mcp_ila_selector]
set fpga_mcp_result [fpga_mcp_try_commands [list \
    [list refresh_hw_ila $fpga_mcp_hw_ila] \
    [list get_property CELL_NAME $fpga_mcp_hw_ila]]]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display ILA configuration context: [lindex $fpga_mcp_result 1]"
}}
{finish("ila_config_opened")}
"""
        return helpers + body

    if step is VisibleStep.ILA_CAPTURE_OPENED:
        ila_selector = file_paths[-1] if file_paths else ""
        quoted_ila_selector = _quote(ila_selector)
        body = f"""
fpga_mcp_ensure_hw_context
set fpga_mcp_ila_selector {quoted_ila_selector}
set fpga_mcp_hw_ila [fpga_mcp_resolve_hw_ila $fpga_mcp_ila_selector]
set fpga_mcp_result [fpga_mcp_try_commands [list \
    [list refresh_hw_device $fpga_mcp_active_hw_device] \
    [list refresh_hw_ila $fpga_mcp_hw_ila] \
    [list upload_hw_ila_data $fpga_mcp_hw_ila]]]
if {{![lindex $fpga_mcp_result 0]}} {{
    error "Failed to display ILA capture context: [lindex $fpga_mcp_result 1]"
}}
catch {{display_hw_ila_data [lindex $fpga_mcp_result 1]}}
{finish("ila_capture_opened")}
"""
        return helpers + body

    raise ValueError(f"Unsupported navigation script step: {step.value}")


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        synchronize = 0x00100000
        query_information = 0x1000
        still_active = 259
        handle = ctypes.windll.kernel32.OpenProcess(synchronize | query_information, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)) == 0:
                return False
            return exit_code.value == still_active
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except OSError as exc:
        return exc.errno != errno.ESRCH
    return True

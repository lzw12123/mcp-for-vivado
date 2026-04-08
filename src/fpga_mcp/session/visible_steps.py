from __future__ import annotations

from fpga_mcp.orchestration.models import VisibleStep

from .models import VisibleStepRoute, VisibleStepVersionProfile


def _route(
    *,
    step: VisibleStep,
    target_context: str,
    version_profile: VisibleStepVersionProfile,
    preferred_views: tuple[str, ...],
    fallback_views: tuple[str, ...],
    tcl_hints: tuple[str, ...],
    implemented: bool = True,
    notes: str | None = None,
) -> VisibleStepRoute:
    return VisibleStepRoute(
        step=step,
        target_context=target_context,
        version_profile=version_profile,
        preferred_views=preferred_views,
        fallback_views=fallback_views,
        tcl_hints=tcl_hints,
        implemented=implemented,
        notes=notes,
    )


VISIBLE_STEP_ROUTES: dict[VisibleStepVersionProfile, dict[VisibleStep, VisibleStepRoute]] = {
    VisibleStepVersionProfile.LEGACY: {
        VisibleStep.PROJECT_OPENED: _route(
            step=VisibleStep.PROJECT_OPENED,
            target_context="project_sources_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Project Summary", "Sources"),
            fallback_views=("Flow Navigator",),
            tcl_hints=("open_project {project_path}", "set_view Sources"),
            notes="2018.3 优先落到 Project Manager/Sources 组合上下文。",
        ),
        VisibleStep.SOURCES_UPDATED: _route(
            step=VisibleStep.SOURCES_UPDATED,
            target_context="sources_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Sources",),
            fallback_views=("Project Summary",),
            tcl_hints=("update_compile_order -fileset sources_1", "set_view Sources"),
        ),
        VisibleStep.CONSTRAINTS_UPDATED: _route(
            step=VisibleStep.CONSTRAINTS_UPDATED,
            target_context="constraints_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Sources", "Constraints"),
            fallback_views=("Project Summary",),
            tcl_hints=("set_view Constraints",),
        ),
        VisibleStep.SYNTHESIS_COMPLETED: _route(
            step=VisibleStep.SYNTHESIS_COMPLETED,
            target_context="synth_design_or_report",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Schematic", "Utilization", "Timing Summary"),
            fallback_views=("Run Summary",),
            tcl_hints=("open_run synth_1", "open_synth_design"),
        ),
        VisibleStep.IMPLEMENTATION_COMPLETED: _route(
            step=VisibleStep.IMPLEMENTATION_COMPLETED,
            target_context="impl_design_device_or_timing",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Device", "Timing", "Implemented Design"),
            fallback_views=("Run Summary",),
            tcl_hints=("open_run impl_1", "open_impl_design"),
        ),
        VisibleStep.BITSTREAM_COMPLETED: _route(
            step=VisibleStep.BITSTREAM_COMPLETED,
            target_context="bitstream_generated_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Implemented Design", "Device", "Run Summary"),
            fallback_views=("Project Summary",),
            tcl_hints=("open_run impl_1", "open_impl_design"),
        ),
        VisibleStep.TIMING_REPORT_OPENED: _route(
            step=VisibleStep.TIMING_REPORT_OPENED,
            target_context="timing_summary_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Timing Summary", "Report Timing"),
            fallback_views=("Implemented Design",),
            tcl_hints=("report_timing_summary", "set_view Timing"),
        ),
        VisibleStep.BLOCK_DESIGN_OPENED: _route(
            step=VisibleStep.BLOCK_DESIGN_OPENED,
            target_context="block_design_editor",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("IP Integrator",),
            fallback_views=("Sources",),
            tcl_hints=("open_bd_design", "set_view IP Integrator"),
            notes="v2 起支持把 GUI 聚焦到 Block Design 编辑器。若已在同一工程内，则只做 BD 上下文切换。",
        ),
        VisibleStep.SIMULATION_RESULT_OPENED: _route(
            step=VisibleStep.SIMULATION_RESULT_OPENED,
            target_context="simulation_waveform_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Simulation", "Waveform"),
            fallback_views=("Log",),
            tcl_hints=("launch_simulation", "open_wave_database", "open_wave_config"),
            notes="v2 起支持把 GUI 聚焦到仿真波形或仿真结果上下文。优先复用当前工程并避免 reopen。",
        ),
        VisibleStep.ILA_CONFIG_OPENED: _route(
            step=VisibleStep.ILA_CONFIG_OPENED,
            target_context="hardware_ila_config_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Hardware Manager", "Debug Probes", "ILA"),
            fallback_views=("Device", "Hardware"),
            tcl_hints=("open_hw_manager", "connect_hw_server", "open_hw_target", "refresh_hw_ila"),
            notes="需要已连接的 Hardware Manager 与至少一个 ILA 核；首轮以最小可执行导航为主。",
        ),
        VisibleStep.ILA_CAPTURE_OPENED: _route(
            step=VisibleStep.ILA_CAPTURE_OPENED,
            target_context="hardware_ila_capture_view",
            version_profile=VisibleStepVersionProfile.LEGACY,
            preferred_views=("Hardware Manager", "ILA Data", "Waveform"),
            fallback_views=("Hardware", "Device"),
            tcl_hints=("open_hw_manager", "open_hw_target", "upload_hw_ila_data", "display_hw_ila_data"),
            notes="需要已连接的 Hardware Manager、至少一个 ILA 核和可上传的 capture 数据。",
        ),
    },
    VisibleStepVersionProfile.MODERN: {
        VisibleStep.PROJECT_OPENED: _route(
            step=VisibleStep.PROJECT_OPENED,
            target_context="project_sources_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Project Manager", "Sources"),
            fallback_views=("Flow Navigator",),
            tcl_hints=("open_project {project_path}", "set_active_window Sources"),
            notes="2020.2+ 优先聚焦现代布局下的 Project Manager/Sources。",
        ),
        VisibleStep.SOURCES_UPDATED: _route(
            step=VisibleStep.SOURCES_UPDATED,
            target_context="sources_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Sources", "Text Editor"),
            fallback_views=("Project Manager",),
            tcl_hints=("update_compile_order -fileset sources_1", "set_active_window Sources"),
        ),
        VisibleStep.CONSTRAINTS_UPDATED: _route(
            step=VisibleStep.CONSTRAINTS_UPDATED,
            target_context="constraints_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Sources", "Constraints"),
            fallback_views=("Project Manager",),
            tcl_hints=("set_active_window Constraints",),
        ),
        VisibleStep.SYNTHESIS_COMPLETED: _route(
            step=VisibleStep.SYNTHESIS_COMPLETED,
            target_context="synth_design_or_report",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Synthesized Design", "Timing Summary", "Utilization"),
            fallback_views=("Run Summary",),
            tcl_hints=("open_run synth_1", "open_synth_design"),
        ),
        VisibleStep.IMPLEMENTATION_COMPLETED: _route(
            step=VisibleStep.IMPLEMENTATION_COMPLETED,
            target_context="impl_design_device_or_timing",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Implemented Design", "Device", "Timing"),
            fallback_views=("Run Summary",),
            tcl_hints=("open_run impl_1", "open_impl_design"),
        ),
        VisibleStep.BITSTREAM_COMPLETED: _route(
            step=VisibleStep.BITSTREAM_COMPLETED,
            target_context="bitstream_generated_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Implemented Design", "Device", "Run Summary"),
            fallback_views=("Project Manager",),
            tcl_hints=("open_run impl_1", "open_impl_design"),
        ),
        VisibleStep.TIMING_REPORT_OPENED: _route(
            step=VisibleStep.TIMING_REPORT_OPENED,
            target_context="timing_summary_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Timing Summary", "Report Timing Summary"),
            fallback_views=("Implemented Design",),
            tcl_hints=("report_timing_summary", "set_active_window Timing"),
        ),
        VisibleStep.BLOCK_DESIGN_OPENED: _route(
            step=VisibleStep.BLOCK_DESIGN_OPENED,
            target_context="block_design_editor",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("IP Integrator", "Block Design"),
            fallback_views=("Sources",),
            tcl_hints=("open_bd_design", "set_active_window IP Integrator"),
            notes="v2 起支持把 GUI 聚焦到 Block Design 编辑器。若已在同一工程内，则只做 BD 上下文切换。",
        ),
        VisibleStep.SIMULATION_RESULT_OPENED: _route(
            step=VisibleStep.SIMULATION_RESULT_OPENED,
            target_context="simulation_waveform_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Simulation", "Waveform"),
            fallback_views=("Log",),
            tcl_hints=("launch_simulation", "open_wave_database", "open_wave_config"),
            notes="v2 起支持把 GUI 聚焦到仿真波形或仿真结果上下文。优先复用当前工程并避免 reopen。",
        ),
        VisibleStep.ILA_CONFIG_OPENED: _route(
            step=VisibleStep.ILA_CONFIG_OPENED,
            target_context="hardware_ila_config_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Hardware Manager", "ILA", "Debug Probes"),
            fallback_views=("Device", "Hardware"),
            tcl_hints=("open_hw_manager", "connect_hw_server", "open_hw_target", "refresh_hw_ila"),
            notes="需要已连接的 Hardware Manager 与至少一个 ILA 核；首轮以最小可执行导航为主。",
        ),
        VisibleStep.ILA_CAPTURE_OPENED: _route(
            step=VisibleStep.ILA_CAPTURE_OPENED,
            target_context="hardware_ila_capture_view",
            version_profile=VisibleStepVersionProfile.MODERN,
            preferred_views=("Hardware Manager", "ILA Data", "Waveform"),
            fallback_views=("Hardware", "Device"),
            tcl_hints=("open_hw_manager", "open_hw_target", "upload_hw_ila_data", "display_hw_ila_data"),
            notes="需要已连接的 Hardware Manager、至少一个 ILA 核和可上传的 capture 数据。",
        ),
    },
}


def select_version_profile(version: str) -> VisibleStepVersionProfile:
    try:
        major, minor = (int(part) for part in version.split(".")[:2])
    except ValueError:
        return VisibleStepVersionProfile.MODERN
    if (major, minor) >= (2020, 2):
        return VisibleStepVersionProfile.MODERN
    return VisibleStepVersionProfile.LEGACY


def resolve_visible_step_route(step: VisibleStep, version: str) -> VisibleStepRoute:
    profile = select_version_profile(version)
    return VISIBLE_STEP_ROUTES[profile][step]

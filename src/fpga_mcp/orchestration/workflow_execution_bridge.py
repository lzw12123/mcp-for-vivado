from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Protocol

from fpga_mcp.orchestration.models import TaskStage, VisibleStep
from fpga_mcp.toolchain import (
    AdapterOperationResult,
    BlockDesignConnectionSpec,
    BlockDesignIpSpec,
    BlockDesignMinimalSpec,
    CustomIpDesignSpec,
    CustomIpParameterSpec,
    CustomIpPortSpec,
    DetectedToolchain,
    IlaDebugMinimalSpec,
    SimulationMinimalSpec,
    TimingClosureMinimalSpec,
    SupportedPlatform,
    VivadoExecutionMode,
    VivadoV2Adapter,
    parse_version,
)

StructuredObject = dict[str, Any]


class WorkflowSessionManager(Protocol):
    def sync_visible_step(
        self,
        session_id: str,
        step: VisibleStep,
        *,
        project_path: str | None = None,
        report_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
    ) -> Any:
        ...


@dataclass(slots=True, frozen=True)
class WorkflowExecutionPlan:
    disposition: str
    task_id: str | None = None
    task_type: str | None = None
    target_domain: str | None = None
    project_path: str | None = None
    toolchain: DetectedToolchain | None = None
    block_design_spec: BlockDesignMinimalSpec | None = None
    custom_ip_spec: CustomIpDesignSpec | None = None
    simulation_spec: SimulationMinimalSpec | None = None
    timing_closure_spec: TimingClosureMinimalSpec | None = None
    ila_debug_spec: IlaDebugMinimalSpec | None = None
    validate_with_synthesis: bool = False
    visible_step: VisibleStep | None = None
    additional_visible_steps: tuple[VisibleStep, ...] = ()
    pending_user_input: StructuredObject | None = None
    blocked_reason: StructuredObject | None = None
    summary: str = ""


@dataclass(slots=True, frozen=True)
class WorkflowExecutionTaskResult:
    task_result: StructuredObject
    summary: str


class WorkflowExecutionBridge:
    """Internal bridge from v2 workflow action proposals to executable adapter calls."""

    def __init__(
        self,
        *,
        adapter: VivadoV2Adapter | None = None,
        toolchain_registry: dict[str, DetectedToolchain] | None = None,
        session_manager: WorkflowSessionManager | None = None,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.SESSION_SCRIPT,
        persist_toolchain_callback: Callable[[DetectedToolchain], None] | None = None,
        remove_persisted_toolchain_callback: Callable[[str], None] | None = None,
    ) -> None:
        self._adapter = adapter or VivadoV2Adapter()
        self._toolchain_registry = dict(toolchain_registry or {})
        self._session_manager = session_manager
        self._execution_mode = execution_mode
        self._persist_toolchain_callback = persist_toolchain_callback
        self._remove_persisted_toolchain_callback = remove_persisted_toolchain_callback

    def register_toolchain(self, toolchain: DetectedToolchain) -> None:
        self._toolchain_registry[toolchain.toolchain_id] = toolchain

    def list_registered_toolchains(self) -> list[DetectedToolchain]:
        return sorted(
            self._toolchain_registry.values(),
            key=lambda item: (parse_version(item.version), item.install_path),
            reverse=True,
        )

    def register_toolchain_from_path(
        self,
        install_or_executable_path: str,
        *,
        platform_name: str | None = None,
        persist: bool = True,
    ) -> DetectedToolchain | None:
        discovered = self._adapter.discover_toolchains(
            search_paths=[install_or_executable_path],
            platform_name=platform_name,
        )
        if not discovered:
            return None
        toolchain = discovered[0]
        self.register_toolchain(toolchain)
        if persist and self._persist_toolchain_callback is not None:
            self._persist_toolchain_callback(toolchain)
        return toolchain

    def remove_registered_toolchain(self, toolchain_id: str, *, remove_persisted: bool = True) -> bool:
        removed = self._toolchain_registry.pop(toolchain_id, None)
        if removed is None:
            return False
        if remove_persisted and self._remove_persisted_toolchain_callback is not None:
            self._remove_persisted_toolchain_callback(toolchain_id)
        return True

    def preflight_action(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
    ) -> WorkflowExecutionPlan:
        payload = action_proposal.get("payload")
        target_domain = action_proposal.get("target_domain")
        if not isinstance(payload, dict):
            return WorkflowExecutionPlan(
                disposition="blocked",
                target_domain=str(target_domain) if target_domain else None,
                blocked_reason={
                    "reason": "missing_action_payload",
                    "message": "Action proposal payload is missing or malformed.",
                },
                summary="Workflow action proposal is missing execution payload.",
            )

        if target_domain == "block_design":
            return self._preflight_block_design(
                workflow_context=workflow_context,
                iteration=iteration,
                action_proposal=action_proposal,
                payload=payload,
            )
        if target_domain == "ip":
            return self._preflight_custom_ip(
                workflow_context=workflow_context,
                iteration=iteration,
                action_proposal=action_proposal,
                payload=payload,
            )
        if target_domain == "simulation":
            return self._preflight_simulation(
                workflow_context=workflow_context,
                iteration=iteration,
                action_proposal=action_proposal,
                payload=payload,
            )
        if target_domain == "timing_closure":
            return self._preflight_timing_closure(
                workflow_context=workflow_context,
                iteration=iteration,
                action_proposal=action_proposal,
                payload=payload,
            )
        if target_domain == "ila_debug":
            return self._preflight_ila_debug(
                workflow_context=workflow_context,
                iteration=iteration,
                action_proposal=action_proposal,
                payload=payload,
            )

        return WorkflowExecutionPlan(
            disposition="blocked",
            target_domain=str(target_domain) if target_domain else None,
            blocked_reason={
                "reason": "unsupported_target_domain",
                "message": "This workflow execution bridge only dispatches block design, custom IP, simulation, timing-closure, and ILA-debug intents in this round.",
                "target_domain": target_domain,
            },
            summary="Workflow execution bridge cannot dispatch this target domain yet.",
        )

    def _preflight_block_design(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        payload: StructuredObject,
    ) -> WorkflowExecutionPlan:
        target_domain = action_proposal.get("target_domain")
        missing_inputs: list[str] = []
        project_path = workflow_context.project_path or payload.get("project_path")
        if not isinstance(project_path, str) or not project_path.strip():
            missing_inputs.append("project_path")
            project_path = None

        toolchain = self._resolve_toolchain(workflow_context=workflow_context, payload=payload)
        if toolchain is None:
            missing_inputs.append("toolchain")

        spec, spec_error = self._resolve_block_design_spec(payload)
        if spec is None:
            missing_inputs.append("spec")

        if missing_inputs:
            return WorkflowExecutionPlan(
                disposition="waiting_for_input",
                target_domain="block_design",
                pending_user_input=self._build_execution_context_pending_input(
                    workflow_context=workflow_context,
                    iteration=iteration,
                    missing_fields=missing_inputs,
                    message="Workflow execution needs project path, toolchain, and block design spec before dispatch.",
                    spec_error=spec_error,
                ),
                summary="Workflow is waiting for execution context before block design dispatch.",
            )

        proposal_id = action_proposal.get("proposal_id")
        if isinstance(proposal_id, str) and proposal_id:
            task_id = f"leaf_{proposal_id}"
        else:
            task_id = f"leaf_{workflow_context.workflow_id[-6:]}_block_design"

        return WorkflowExecutionPlan(
            disposition="ready",
            task_id=task_id,
            task_type=str(action_proposal.get("action_type") or "draft_intent_design_block_design"),
            target_domain="block_design",
            project_path=project_path,
            toolchain=toolchain,
            block_design_spec=spec,
            visible_step=VisibleStep.BLOCK_DESIGN_OPENED,
            summary="Workflow block design execution plan is ready for dispatch.",
        )

    def _preflight_custom_ip(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        payload: StructuredObject,
    ) -> WorkflowExecutionPlan:
        missing_inputs: list[str] = []
        project_path = workflow_context.project_path or payload.get("project_path")
        if not isinstance(project_path, str) or not project_path.strip():
            missing_inputs.append("project_path")
            project_path = None

        toolchain = self._resolve_toolchain(workflow_context=workflow_context, payload=payload)
        if toolchain is None:
            missing_inputs.append("toolchain")

        spec, spec_error = self._resolve_custom_ip_spec(payload)
        if spec is None:
            missing_inputs.append("spec")

        if missing_inputs:
            return WorkflowExecutionPlan(
                disposition="waiting_for_input",
                target_domain="ip",
                pending_user_input=self._build_execution_context_pending_input(
                    workflow_context=workflow_context,
                    iteration=iteration,
                    missing_fields=missing_inputs,
                    message="Workflow execution needs project path, toolchain, and custom IP spec before dispatch.",
                    spec_error=spec_error,
                ),
                summary="Workflow is waiting for execution context before custom IP dispatch.",
            )

        proposal_id = action_proposal.get("proposal_id")
        if isinstance(proposal_id, str) and proposal_id:
            task_id = f"leaf_{proposal_id}"
        else:
            task_id = f"leaf_{workflow_context.workflow_id[-6:]}_ip"

        return WorkflowExecutionPlan(
            disposition="ready",
            task_id=task_id,
            task_type=str(action_proposal.get("action_type") or "draft_intent_design_ip"),
            target_domain="ip",
            project_path=project_path,
            toolchain=toolchain,
            custom_ip_spec=spec,
            validate_with_synthesis=bool(payload.get("validate_with_synthesis", False)),
            summary="Workflow custom IP execution plan is ready for dispatch.",
        )

    def _preflight_simulation(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        payload: StructuredObject,
    ) -> WorkflowExecutionPlan:
        missing_inputs: list[str] = []
        project_path = workflow_context.project_path or payload.get("project_path")
        if not isinstance(project_path, str) or not project_path.strip():
            missing_inputs.append("project_path")
            project_path = None

        toolchain = self._resolve_toolchain(workflow_context=workflow_context, payload=payload)
        if toolchain is None:
            missing_inputs.append("toolchain")

        spec, spec_error = self._resolve_simulation_spec(payload)
        if spec is None:
            missing_inputs.append("spec")

        if missing_inputs:
            return WorkflowExecutionPlan(
                disposition="waiting_for_input",
                target_domain="simulation",
                pending_user_input=self._build_execution_context_pending_input(
                    workflow_context=workflow_context,
                    iteration=iteration,
                    missing_fields=missing_inputs,
                    message="Workflow execution needs project path, toolchain, and simulation spec before dispatch.",
                    spec_error=spec_error,
                ),
                summary="Workflow is waiting for execution context before simulation dispatch.",
            )

        proposal_id = action_proposal.get("proposal_id")
        if isinstance(proposal_id, str) and proposal_id:
            task_id = f"leaf_{proposal_id}"
        else:
            task_id = f"leaf_{workflow_context.workflow_id[-6:]}_simulation"

        return WorkflowExecutionPlan(
            disposition="ready",
            task_id=task_id,
            task_type=str(action_proposal.get("action_type") or "draft_intent_run_simulation"),
            target_domain="simulation",
            project_path=project_path,
            toolchain=toolchain,
            simulation_spec=spec,
            visible_step=VisibleStep.SIMULATION_RESULT_OPENED,
            summary="Workflow simulation execution plan is ready for dispatch.",
        )

    def _preflight_timing_closure(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        payload: StructuredObject,
    ) -> WorkflowExecutionPlan:
        missing_inputs: list[str] = []
        project_path = workflow_context.project_path or payload.get("project_path")
        if not isinstance(project_path, str) or not project_path.strip():
            missing_inputs.append("project_path")
            project_path = None

        toolchain = self._resolve_toolchain(workflow_context=workflow_context, payload=payload)
        if toolchain is None:
            missing_inputs.append("toolchain")

        spec, spec_error = self._resolve_timing_closure_spec(payload)
        if spec is None:
            missing_inputs.append("spec")

        if missing_inputs:
            return WorkflowExecutionPlan(
                disposition="waiting_for_input",
                target_domain="timing_closure",
                pending_user_input=self._build_execution_context_pending_input(
                    workflow_context=workflow_context,
                    iteration=iteration,
                    missing_fields=missing_inputs,
                    message="Workflow execution needs project path, toolchain, and timing-closure spec before dispatch.",
                    spec_error=spec_error,
                ),
                summary="Workflow is waiting for execution context before timing-closure dispatch.",
            )

        proposal_id = action_proposal.get("proposal_id")
        if isinstance(proposal_id, str) and proposal_id:
            task_id = f"leaf_{proposal_id}"
        else:
            task_id = f"leaf_{workflow_context.workflow_id[-6:]}_timing_closure"

        return WorkflowExecutionPlan(
            disposition="ready",
            task_id=task_id,
            task_type=str(action_proposal.get("action_type") or "draft_intent_execute_timing_closure"),
            target_domain="timing_closure",
            project_path=project_path,
            toolchain=toolchain,
            timing_closure_spec=spec,
            summary="Workflow timing-closure execution plan is ready for dispatch.",
        )

    def _preflight_ila_debug(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        payload: StructuredObject,
    ) -> WorkflowExecutionPlan:
        missing_inputs: list[str] = []
        project_path = workflow_context.project_path or payload.get("project_path")
        if not isinstance(project_path, str) or not project_path.strip():
            missing_inputs.append("project_path")
            project_path = None

        toolchain = self._resolve_toolchain(workflow_context=workflow_context, payload=payload)
        if toolchain is None:
            missing_inputs.append("toolchain")

        spec, spec_error = self._resolve_ila_debug_spec(payload)
        if spec is None:
            missing_inputs.append("spec")

        if missing_inputs:
            return WorkflowExecutionPlan(
                disposition="waiting_for_input",
                target_domain="ila_debug",
                pending_user_input=self._build_execution_context_pending_input(
                    workflow_context=workflow_context,
                    iteration=iteration,
                    missing_fields=missing_inputs,
                    message="Workflow execution needs project path, toolchain, and ILA-debug spec before dispatch.",
                    spec_error=spec_error,
                ),
                summary="Workflow is waiting for execution context before ILA-debug dispatch.",
            )

        proposal_id = action_proposal.get("proposal_id")
        if isinstance(proposal_id, str) and proposal_id:
            task_id = f"leaf_{proposal_id}"
        else:
            task_id = f"leaf_{workflow_context.workflow_id[-6:]}_ila_debug"

        return WorkflowExecutionPlan(
            disposition="ready",
            task_id=task_id,
            task_type=str(action_proposal.get("action_type") or "draft_intent_execute_ila_debug"),
            target_domain="ila_debug",
            project_path=project_path,
            toolchain=toolchain,
            ila_debug_spec=spec,
            visible_step=VisibleStep.ILA_CONFIG_OPENED,
            additional_visible_steps=(VisibleStep.ILA_CAPTURE_OPENED,),
            summary="Workflow ILA-debug execution plan is ready for dispatch.",
        )

    def execute_plan(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        action_proposal: StructuredObject,
        plan: WorkflowExecutionPlan,
    ) -> WorkflowExecutionTaskResult:
        if plan.disposition != "ready" or plan.toolchain is None or plan.project_path is None:
            raise ValueError("workflow execution plan is not executable")

        if plan.target_domain == "block_design":
            if plan.block_design_spec is None:
                raise ValueError("workflow block design execution plan is missing block design spec")
            adapter_result = self._adapter.build_block_design_minimal(
                plan.toolchain,
                project_path=plan.project_path,
                spec=plan.block_design_spec,
                execution_mode=self._execution_mode,
                workflow_id=workflow_context.workflow_id,
                producer_task_id=plan.task_id or "adapter::build_block_design_minimal",
            )
        elif plan.target_domain == "ip":
            if plan.custom_ip_spec is None:
                raise ValueError("workflow custom IP execution plan is missing custom IP spec")
            adapter_result = self._adapter.design_custom_ip_minimal(
                plan.toolchain,
                project_path=plan.project_path,
                spec=plan.custom_ip_spec,
                execution_mode=self._execution_mode,
                validate_with_synthesis=plan.validate_with_synthesis,
                workflow_id=workflow_context.workflow_id,
                producer_task_id=plan.task_id or "adapter::design_custom_ip_minimal",
            )
        elif plan.target_domain == "simulation":
            if plan.simulation_spec is None:
                raise ValueError("workflow simulation execution plan is missing simulation spec")
            adapter_result = self._adapter.run_simulation_minimal(
                plan.toolchain,
                project_path=plan.project_path,
                spec=plan.simulation_spec,
                execution_mode=self._execution_mode,
                workflow_id=workflow_context.workflow_id,
                producer_task_id=plan.task_id or "adapter::run_simulation_minimal",
            )
        elif plan.target_domain == "timing_closure":
            if plan.timing_closure_spec is None:
                raise ValueError("workflow timing-closure execution plan is missing timing-closure spec")
            adapter_result = self._adapter.execute_timing_closure_minimal(
                plan.toolchain,
                project_path=plan.project_path,
                spec=plan.timing_closure_spec,
                execution_mode=self._execution_mode,
                workflow_id=workflow_context.workflow_id,
                producer_task_id=plan.task_id or "adapter::execute_timing_closure_minimal",
            )
        elif plan.target_domain == "ila_debug":
            if plan.ila_debug_spec is None:
                raise ValueError("workflow ILA-debug execution plan is missing ILA-debug spec")
            adapter_result = self._adapter.execute_ila_debug_minimal(
                plan.toolchain,
                project_path=plan.project_path,
                spec=plan.ila_debug_spec,
                execution_mode=self._execution_mode,
                workflow_id=workflow_context.workflow_id,
                producer_task_id=plan.task_id or "adapter::execute_ila_debug_minimal",
            )
        else:
            raise ValueError("workflow execution plan target domain is unsupported")
        visible_step_status, additional_visible_step_statuses, gui_warnings = self._sync_visible_steps(
            workflow_context=workflow_context,
            plan=plan,
            adapter_result=adapter_result,
        )
        task_result = self._build_task_result(
            adapter_result=adapter_result,
            action_proposal=action_proposal,
            plan=plan,
            visible_step_status=visible_step_status,
            additional_visible_step_statuses=additional_visible_step_statuses,
            gui_warnings=gui_warnings,
        )
        return WorkflowExecutionTaskResult(
            task_result=task_result,
            summary=adapter_result.summary,
        )

    def _resolve_toolchain(self, *, workflow_context: Any, payload: StructuredObject) -> DetectedToolchain | None:
        embedded = payload.get("toolchain")
        if isinstance(embedded, dict):
            return self._coerce_toolchain(embedded)
        toolchain_id = payload.get("toolchain_id") or workflow_context.toolchain_id
        if isinstance(toolchain_id, str) and toolchain_id:
            return self._toolchain_registry.get(toolchain_id)
        return None

    def _candidate_toolchains(self) -> list[StructuredObject]:
        return [
            {
                "toolchain_id": toolchain.toolchain_id,
                "tool_name": toolchain.tool_name,
                "version": toolchain.version,
                "install_path": toolchain.install_path,
                "executable_path": toolchain.executable_path,
                "platform": toolchain.platform.value,
                "capabilities": list(toolchain.capabilities),
            }
            for toolchain in self.list_registered_toolchains()
        ]

    def _build_execution_context_pending_input(
        self,
        *,
        workflow_context: Any,
        iteration: Any,
        missing_fields: list[str],
        message: str,
        spec_error: StructuredObject | None = None,
    ) -> StructuredObject:
        pending_user_input: StructuredObject = {
            "status": "requires_user_input",
            "input_type": "workflow_execution_context",
            "missing_fields": missing_fields,
            "message": message,
            "workflow_id": workflow_context.workflow_id,
            "iteration_id": iteration.iteration_id,
        }
        if spec_error is not None:
            pending_user_input["spec_error"] = spec_error
        candidate_toolchains = self._candidate_toolchains()
        if candidate_toolchains:
            pending_user_input["candidate_toolchains"] = candidate_toolchains
            pending_user_input["candidate_toolchains"].append(
                {
                    "toolchain_id": "other_version_path",
                    "tool_name": "Vivado",
                    "version": "custom",
                    "selection_mode": "custom_path",
                    "label": "其他版本（输入安装路径或可执行文件路径）",
                }
            )
        if "toolchain" in missing_fields and candidate_toolchains:
            pending_user_input["toolchain_selection_required"] = True
            pending_user_input["custom_toolchain_fields"] = [
                "toolchain_install_path",
                "toolchain_executable_path",
            ]
        return pending_user_input

    def _coerce_toolchain(self, data: StructuredObject) -> DetectedToolchain | None:
        required = ["toolchain_id", "tool_name", "version", "install_path", "executable_path", "platform"]
        if any(not isinstance(data.get(key), str) or not str(data[key]).strip() for key in required):
            return None
        capabilities = data.get("capabilities")
        if not isinstance(capabilities, list):
            capabilities = []
        try:
            platform = SupportedPlatform(str(data["platform"]))
        except ValueError:
            return None
        return DetectedToolchain(
            toolchain_id=str(data["toolchain_id"]),
            tool_name=str(data["tool_name"]),
            version=str(data["version"]),
            install_path=str(data["install_path"]),
            executable_path=str(data["executable_path"]),
            platform=platform,
            capabilities=[str(item) for item in capabilities if isinstance(item, str)],
        )

    def _resolve_block_design_spec(
        self,
        payload: StructuredObject,
    ) -> tuple[BlockDesignMinimalSpec | None, str | None]:
        raw_spec = payload.get("spec") or payload.get("block_design_spec")
        if not isinstance(raw_spec, dict):
            return None, "Block design spec was not provided."
        bd_name = raw_spec.get("bd_name")
        if not isinstance(bd_name, str) or not bd_name.strip():
            return None, "Block design spec requires a non-empty 'bd_name'."

        try:
            ip_instances = [
                BlockDesignIpSpec(
                    instance_name=str(item["instance_name"]),
                    vlnv=str(item["vlnv"]),
                    properties={
                        str(key): str(value)
                        for key, value in dict(item.get("properties", {})).items()
                    },
                )
                for item in raw_spec.get("ip_instances", [])
                if isinstance(item, dict)
            ]
            interface_connections = self._coerce_connections(raw_spec.get("interface_connections", []))
            net_connections = self._coerce_connections(raw_spec.get("net_connections", []))
            return (
                BlockDesignMinimalSpec(
                    bd_name=bd_name,
                    ip_instances=ip_instances,
                    interface_connections=interface_connections,
                    net_connections=net_connections,
                    assign_addresses=bool(raw_spec.get("assign_addresses", True)),
                    generate_wrapper=bool(raw_spec.get("generate_wrapper", True)),
                ),
                None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            return None, str(exc)

    def _resolve_custom_ip_spec(
        self,
        payload: StructuredObject,
    ) -> tuple[CustomIpDesignSpec | None, str | None]:
        raw_spec = payload.get("spec") or payload.get("custom_ip_spec")
        if not isinstance(raw_spec, dict):
            return None, "Custom IP spec was not provided."

        ip_name = raw_spec.get("ip_name")
        module_name = raw_spec.get("module_name")
        if not isinstance(ip_name, str) or not ip_name.strip():
            return None, "Custom IP spec requires a non-empty 'ip_name'."
        if not isinstance(module_name, str) or not module_name.strip():
            return None, "Custom IP spec requires a non-empty 'module_name'."

        description = raw_spec.get("description")
        if not isinstance(description, str) or not description.strip():
            description = f"Custom IP generated for {ip_name}."

        try:
            parameters = [
                CustomIpParameterSpec(
                    name=str(item["name"]),
                    default=str(item["default"]),
                    data_type=str(item["data_type"]) if isinstance(item.get("data_type"), str) else None,
                    description=str(item["description"]) if isinstance(item.get("description"), str) else None,
                )
                for item in raw_spec.get("parameters", [])
                if isinstance(item, dict)
            ]
            ports = [
                CustomIpPortSpec(
                    name=str(item["name"]),
                    direction=str(item["direction"]),
                    width_expr=str(item["width_expr"]) if isinstance(item.get("width_expr"), str) else None,
                    kind=str(item.get("kind", "wire")),
                    signed=bool(item.get("signed", False)),
                    description=str(item["description"]) if isinstance(item.get("description"), str) else None,
                )
                for item in raw_spec.get("ports", [])
                if isinstance(item, dict)
            ]
            body_lines = [str(item) for item in raw_spec.get("body_lines", []) if isinstance(item, str)]
            return (
                CustomIpDesignSpec(
                    ip_name=ip_name,
                    module_name=module_name,
                    description=description,
                    parameters=parameters,
                    ports=ports,
                    body_lines=body_lines,
                    language=str(raw_spec.get("language", "verilog")),
                    vendor=str(raw_spec.get("vendor", "fpga_mcp.local")),
                    library=str(raw_spec.get("library", "user")),
                    version=str(raw_spec.get("version", "1.0")),
                    display_name=str(raw_spec["display_name"]) if isinstance(raw_spec.get("display_name"), str) else None,
                    include_clock=bool(raw_spec.get("include_clock", True)),
                    include_reset=bool(raw_spec.get("include_reset", True)),
                    clock_name=str(raw_spec.get("clock_name", "clk")),
                    reset_name=str(raw_spec.get("reset_name", "rst_n")),
                    reset_active_low=bool(raw_spec.get("reset_active_low", True)),
                ),
                None,
            )
        except (KeyError, TypeError, ValueError) as exc:
            return None, str(exc)

    def _resolve_simulation_spec(
        self,
        payload: StructuredObject,
    ) -> tuple[SimulationMinimalSpec | None, str | None]:
        raw_spec = payload.get("spec") or payload.get("simulation_spec")
        if not isinstance(raw_spec, dict):
            return None, "Simulation spec was not provided."

        simulation_top = raw_spec.get("simulation_top")
        testbench = raw_spec.get("testbench_path_or_name")
        if not isinstance(simulation_top, str) or not simulation_top.strip():
            return None, "Simulation spec requires a non-empty 'simulation_top'."
        if not isinstance(testbench, str) or not testbench.strip():
            return None, "Simulation spec requires a non-empty 'testbench_path_or_name'."

        runtime = raw_spec.get("runtime", "100ns")
        mode = raw_spec.get("mode", "behavioral")
        signals = raw_spec.get("signals", [])
        assertion_focus = raw_spec.get("assertion_focus", [])
        if not isinstance(runtime, str) or not runtime.strip():
            runtime = "100ns"
        if not isinstance(mode, str) or not mode.strip():
            mode = "behavioral"
        if not isinstance(signals, list):
            signals = []
        if not isinstance(assertion_focus, list):
            assertion_focus = []

        return (
            SimulationMinimalSpec(
                simulation_top=simulation_top,
                testbench_path_or_name=testbench,
                runtime=runtime,
                mode=mode,
                signals=[str(item) for item in signals if isinstance(item, str)],
                waveform=bool(raw_spec.get("waveform", True)),
                assertion_focus=[str(item) for item in assertion_focus if isinstance(item, str)],
            ),
            None,
        )

    def _resolve_timing_closure_spec(
        self,
        payload: StructuredObject,
    ) -> tuple[TimingClosureMinimalSpec | None, str | None]:
        raw_spec = payload.get("spec") or payload.get("timing_closure_spec")
        if not isinstance(raw_spec, dict):
            return None, "Timing-closure spec was not provided."

        goal = raw_spec.get("goal")
        constraint_strategy = raw_spec.get("constraint_strategy")
        if not isinstance(goal, str) or not goal.strip():
            return None, "Timing-closure spec requires a non-empty 'goal'."
        if not isinstance(constraint_strategy, str) or not constraint_strategy.strip():
            return None, "Timing-closure spec requires a non-empty 'constraint_strategy'."

        candidate_constraints = raw_spec.get("candidate_constraints", [])
        if not isinstance(candidate_constraints, list):
            candidate_constraints = []
        report_scope = raw_spec.get("report_scope", "full")
        if not isinstance(report_scope, str) or not report_scope.strip():
            report_scope = "full"
        jobs = raw_spec.get("jobs", 4)
        if not isinstance(jobs, int) or jobs <= 0:
            jobs = 4

        constraints = [str(item) for item in candidate_constraints if isinstance(item, str) and item.strip()]
        if not constraints:
            return None, "Timing-closure spec requires at least one candidate constraint in the current minimal closure."

        return (
            TimingClosureMinimalSpec(
                goal=goal,
                constraint_strategy=constraint_strategy,
                candidate_constraints=constraints,
                report_scope=report_scope,
                rerun_implementation=bool(raw_spec.get("rerun_implementation", True)),
                jobs=jobs,
                analysis_focus=[
                    str(item).strip()
                    for item in raw_spec.get("analysis_focus", [])
                    if isinstance(item, str) and str(item).strip()
                ],
                hotspot_ip_candidates=[
                    str(item).strip()
                    for item in raw_spec.get("hotspot_ip_candidates", [])
                    if isinstance(item, str) and str(item).strip()
                ],
                hotspot_bd_candidates=[
                    str(item).strip()
                    for item in raw_spec.get("hotspot_bd_candidates", [])
                    if isinstance(item, str) and str(item).strip()
                ],
                hotspot_scope=str(raw_spec.get("hotspot_scope"))
                if isinstance(raw_spec.get("hotspot_scope"), str) and str(raw_spec.get("hotspot_scope")).strip()
                else None,
                ai_managed_target=bool(raw_spec.get("ai_managed_target", False)),
                user_owned_target=bool(raw_spec.get("user_owned_target", False)),
                affects_external_interface=bool(raw_spec.get("affects_external_interface", False)),
                adds_external_ports=bool(raw_spec.get("adds_external_ports", False)),
                modifies_address_map=bool(raw_spec.get("modifies_address_map", False)),
                touches_clock_tree=bool(raw_spec.get("touches_clock_tree", False)),
                touches_system_topology=bool(raw_spec.get("touches_system_topology", False)),
                requires_tradeoff_input=bool(raw_spec.get("requires_tradeoff_input", False)),
            ),
            None,
        )

    def _resolve_ila_debug_spec(
        self,
        payload: StructuredObject,
    ) -> tuple[IlaDebugMinimalSpec | None, str | None]:
        raw_spec = payload.get("spec") or payload.get("ila_debug_spec") or {}
        if not isinstance(raw_spec, dict):
            return None, "ILA-debug spec was not provided."

        hw_server_url = raw_spec.get("hw_server_url")
        if not isinstance(hw_server_url, str) or not hw_server_url.strip():
            return None, "ILA-debug spec requires a non-empty 'hw_server_url'."

        jobs = raw_spec.get("jobs", 4)
        if not isinstance(jobs, int) or jobs <= 0:
            jobs = 4

        try:
            return (
                IlaDebugMinimalSpec(
                    hw_server_url=hw_server_url,
                    hw_target_substring=str(raw_spec["hw_target_substring"])
                    if isinstance(raw_spec.get("hw_target_substring"), str)
                    else None,
                    device_part=str(raw_spec.get("device_part", "xc7z020")),
                    jobs=jobs,
                    program_after_build=bool(raw_spec.get("program_after_build", True)),
                    top_name=str(raw_spec.get("top_name", "ila_demo_top")),
                    ila_core_name=str(raw_spec.get("ila_core_name", "ila_0")),
                    ila_instance_name=str(raw_spec.get("ila_instance_name", "u_ila_0")),
                    counter_width=int(raw_spec.get("counter_width", 32)),
                    sample_depth=int(raw_spec.get("sample_depth", 1024)),
                    clock_source=str(raw_spec.get("clock_source", "startup_cfgmclk")),
                    manifest_name=str(raw_spec.get("manifest_name", "fpga_mcp_ila_manifest.json")),
                    analysis_focus=tuple(
                        str(item).strip()
                        for item in raw_spec.get("analysis_focus", [])
                        if isinstance(item, str) and str(item).strip()
                    ),
                    clock_domain=str(raw_spec.get("clock_domain"))
                    if isinstance(raw_spec.get("clock_domain"), str) and str(raw_spec.get("clock_domain")).strip()
                    else None,
                    path_group=str(raw_spec.get("path_group"))
                    if isinstance(raw_spec.get("path_group"), str) and str(raw_spec.get("path_group")).strip()
                    else None,
                ),
                None,
            )
        except (TypeError, ValueError) as exc:
            return None, str(exc)

    def _coerce_connections(self, items: Any) -> list[BlockDesignConnectionSpec]:
        if not isinstance(items, list):
            return []
        connections: list[BlockDesignConnectionSpec] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            connections.append(
                BlockDesignConnectionSpec(
                    kind=str(item["kind"]),
                    source=str(item["source"]),
                    target=str(item["target"]),
                )
            )
        return connections

    def _sync_visible_steps(
        self,
        *,
        workflow_context: Any,
        plan: WorkflowExecutionPlan,
        adapter_result: AdapterOperationResult,
    ) -> tuple[StructuredObject | None, list[StructuredObject], list[StructuredObject]]:
        steps = [plan.visible_step, *plan.additional_visible_steps]
        steps = [step for step in steps if step is not None]
        if not steps:
            return None, [], []
        primary_status: StructuredObject | None = None
        additional_statuses: list[StructuredObject] = []
        warnings: list[StructuredObject] = []
        for index, step in enumerate(steps):
            status, warning = self._sync_visible_step(
                workflow_context=workflow_context,
                step=step,
                adapter_result=adapter_result,
                target_domain=plan.target_domain,
            )
            if status is not None:
                if index == 0:
                    primary_status = status
                else:
                    additional_statuses.append(status)
            if warning is not None:
                warnings.append(warning)
        return primary_status, additional_statuses, warnings

    def _sync_visible_step(
        self,
        *,
        workflow_context: Any,
        step: VisibleStep,
        adapter_result: AdapterOperationResult,
        target_domain: str | None,
    ) -> tuple[StructuredObject | None, StructuredObject | None]:
        if (
            self._session_manager is None
            or not isinstance(workflow_context.session_id, str)
            or not workflow_context.session_id
        ):
            return None, None

        ila_selector = None
        ila_debug = adapter_result.data.get("ila_debug")
        if isinstance(ila_debug, dict):
            selected_hw_ila = ila_debug.get("selected_hw_ila")
            if isinstance(selected_hw_ila, str) and selected_hw_ila:
                ila_selector = selected_hw_ila
            else:
                hw_programming = ila_debug.get("hw_programming")
                if isinstance(hw_programming, dict):
                    hw_ila_names = hw_programming.get("hw_ila_names")
                    if isinstance(hw_ila_names, list):
                        ila_selector = next((str(item) for item in hw_ila_names if isinstance(item, str) and item), None)

        file_paths = [
            path
            for path in [
                adapter_result.data.get("bd_path"),
                adapter_result.data.get("wrapper_path"),
                adapter_result.data.get("simulation", {}).get("waveform_path")
                if isinstance(adapter_result.data.get("simulation"), dict)
                else None,
                *(list(adapter_result.artifacts) if target_domain in {"ip", "ila_debug"} else []),
                ila_selector,
            ]
            if isinstance(path, str)
        ]
        try:
            result = self._session_manager.sync_visible_step(
                workflow_context.session_id,
                step,
                project_path=adapter_result.project_path,
                report_paths=list(adapter_result.reports),
                file_paths=file_paths,
            )
        except Exception as exc:  # pragma: no cover - defensive guard
            return None, {
                "code": "GUI_SYNC_EXCEPTION",
                "message": "GUI visible-step synchronization raised an unexpected exception.",
                "detail": str(exc),
            }

        status = getattr(result, "status", None)
        degraded = bool(getattr(result, "degraded", False))
        visible_step_status = {
            "step": step.value,
            "status": str(status or ("succeeded" if getattr(result, "success", False) else "failed")),
            "degraded": degraded,
        }
        if getattr(result, "success", False):
            return visible_step_status, None
        return visible_step_status, {
            "code": "GUI_SYNC_FAILED",
            "message": "GUI visible-step synchronization failed after adapter execution.",
            "detail": getattr(result, "detail", None),
            "degraded": degraded,
        }

    def _build_task_result(
        self,
        *,
        adapter_result: AdapterOperationResult,
        action_proposal: StructuredObject,
        plan: WorkflowExecutionPlan,
        visible_step_status: StructuredObject | None,
        additional_visible_step_statuses: list[StructuredObject],
        gui_warnings: list[StructuredObject],
    ) -> StructuredObject:
        warnings = list(adapter_result.warnings)
        warnings.extend(gui_warnings)

        outputs = {
            "project_path": adapter_result.project_path,
            "artifacts": list(adapter_result.artifacts),
            "reports": list(adapter_result.reports),
            "execution_mode": adapter_result.execution_mode.value,
            "data": dict(adapter_result.data),
        }
        if adapter_result.execution is not None:
            outputs["execution"] = adapter_result.execution.to_dict()
        if adapter_result.prepared_action is not None:
            outputs["prepared_action"] = adapter_result.prepared_action.to_dict()

        error = adapter_result.error.to_dict() if adapter_result.error is not None else None
        log_ref = ""
        if adapter_result.prepared_action is not None:
            log_ref = adapter_result.prepared_action.command.log_path if adapter_result.prepared_action.command else ""

        return {
            "task_id": plan.task_id,
            "task_type": plan.task_type or str(action_proposal.get("action_type") or "draft_intent_design_block_design"),
            "state": "succeeded" if adapter_result.success else "failed",
            "stage": TaskStage.RESULT_FINALIZE.value if adapter_result.success else TaskStage.TOOL_EXECUTION.value,
            "visible_step_status": visible_step_status,
            "additional_visible_step_statuses": additional_visible_step_statuses,
            "summary": adapter_result.summary,
            "outputs": outputs,
            "metrics": dict(adapter_result.metrics),
            "warnings": warnings,
            "error": error,
            "log_ref": log_ref or f"log://{plan.task_id}",
        }

from __future__ import annotations

from datetime import datetime, UTC
import json
from pathlib import Path
import re
from uuid import uuid4
import xml.etree.ElementTree as ET

from fpga_mcp.orchestration.models import TaskStage

from .models import AdapterOperationResult, DetectedToolchain, VivadoExecutionMode, normalize_path
from .v2_models import (
    AdapterInterfaceDraft,
    AuthoredContentReferentSpec,
    BlockDesignConnectionSpec,
    BlockDesignIpSpec,
    BlockDesignMinimalSpec,
    ContractValidationSpec,
    CoverageInventorySpec,
    CoverageProofSpec,
    CustomIpDesignSpec,
    CustomIpParameterSpec,
    CustomIpPortSpec,
    DesignBlockDesignToSimulationCandidateSpec,
    IlaDebugMinimalSpec,
    NativeIlaMinimalSpec,
    SimulationContextInventorySpec,
    SimulationMinimalSpec,
    SimulationToIlaReplayCandidateSpec,
    TimingToDesignBlockDesignCandidateSpec,
    TimingToDesignIpCandidateSpec,
    TimingClosureMinimalSpec,
)
from .vivado_adapter import VivadoAdapter


class VivadoV2Adapter(VivadoAdapter):
    """Bottom-layer v2 adapter for custom IP and Block Design workflows."""

    def generate_custom_ip_rtl(
        self,
        *,
        project_path: str,
        spec: CustomIpDesignSpec,
        output_dir: str | None = None,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        try:
            project = self.project_parser.get_summary(normalized_project_path)
        except FileNotFoundError:
            return self._validation_failure("PROJECT_NOT_FOUND", "Project file does not exist.", normalized_project_path)

        ip_root = Path(output_dir or self._custom_ip_root(normalized_project_path, spec.ip_name))
        hdl_dir = ip_root / "hdl"
        hdl_dir.mkdir(parents=True, exist_ok=True)
        rtl_path = hdl_dir / f"{spec.module_name}{self._language_suffix(spec.language)}"
        manifest_path = ip_root / "fpga_mcp_ip_manifest.json"
        rtl_text = self._render_custom_ip_rtl(spec)
        rtl_path.write_text(rtl_text, encoding="utf-8")
        manifest_path.write_text(
            json.dumps(
                {
                    "project_path": normalized_project_path,
                    "project_name": project.project_name,
                    "spec": spec.to_dict(),
                    "rtl_path": normalize_path(rtl_path),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        return AdapterOperationResult(
            success=True,
            summary="Custom IP RTL generated successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            artifacts=[normalize_path(rtl_path), normalize_path(manifest_path)],
            data={
                "project_path": normalized_project_path,
                "ip_name": spec.ip_name,
                "module_name": spec.module_name,
                "language": spec.language,
                "ip_root": normalize_path(ip_root),
                "rtl_path": normalize_path(rtl_path),
                "manifest_path": normalize_path(manifest_path),
                "parameters": [item.to_dict() for item in self._normalized_parameters(spec)],
                "ports": [item.to_dict() for item in self._normalized_ports(spec)],
            },
        )

    def package_custom_ip(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: CustomIpDesignSpec,
        ip_root: str | None = None,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        repo_root = normalize_path(ip_root or self._custom_ip_root(normalized_project_path, spec.ip_name))
        rtl_path = normalize_path(Path(repo_root) / "hdl" / f"{spec.module_name}{self._language_suffix(spec.language)}")
        if not Path(rtl_path).exists():
            return self._validation_failure("RTL_NOT_FOUND", "Custom IP RTL file does not exist.", rtl_path)

        component_xml = normalize_path(Path(repo_root) / "component.xml")
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"file mkdir {{{repo_root}}}\n"
            + f"set fpga_mcp_ip_root [file normalize {{{repo_root}}}]\n"
            + (
                "set fpga_mcp_core [ipx::package_project "
                + f"-root_dir $fpga_mcp_ip_root -vendor {{{spec.vendor}}} -library {{{spec.library}}} "
                + f"-taxonomy {{/UserIP}} -module {{{spec.module_name}}} -import_files]\n"
            )
            + "set_property name {" + spec.ip_name + "} $fpga_mcp_core\n"
            + "set_property display_name {" + (spec.display_name or spec.ip_name) + "} $fpga_mcp_core\n"
            + "set_property version {" + spec.version + "} $fpga_mcp_core\n"
            + "set_property description {" + spec.description + "} $fpga_mcp_core\n"
            + "ipx::save_core $fpga_mcp_core\n"
            + "set_property ip_repo_paths [list $fpga_mcp_ip_root] [current_project]\n"
            + "update_ip_catalog -rebuild\n"
            + "puts {FPGA_MCP_PACKAGE_CUSTOM_IP_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="package_custom_ip",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "project_path": normalized_project_path,
                "ip_name": spec.ip_name,
                "module_name": spec.module_name,
                "artifact_paths": [component_xml],
                "repo_root": repo_root,
                "rtl_path": rtl_path,
            },
        )
        if not result.success:
            return result
        return AdapterOperationResult(
            success=True,
            summary="Custom IP packaged successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[component_xml],
            data={
                "project_path": normalized_project_path,
                "ip_name": spec.ip_name,
                "module_name": spec.module_name,
                "repo_root": repo_root,
                "component_xml": component_xml,
            },
        )

    def design_custom_ip_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: CustomIpDesignSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        validate_with_synthesis: bool = False,
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::design_custom_ip_minimal",
    ) -> AdapterOperationResult:
        generated = self.generate_custom_ip_rtl(project_path=project_path, spec=spec)
        if not generated.success:
            return generated

        rtl_path = generated.data["rtl_path"]
        add_sources = super().add_sources(
            toolchain,
            project_path=project_path,
            paths=[rtl_path],
            execution_mode=execution_mode,
        )
        if not add_sources.success:
            return add_sources

        packaged = self.package_custom_ip(
            toolchain,
            project_path=project_path,
            spec=spec,
            ip_root=generated.data["ip_root"],
            execution_mode=execution_mode,
        )
        if not packaged.success:
            return packaged

        synth_result: AdapterOperationResult | None = None
        if validate_with_synthesis:
            synth_result = super().run_synthesis(
                toolchain,
                project_path=project_path,
                execution_mode=execution_mode,
            )
            if not synth_result.success:
                return synth_result

        project_summary = self.project_parser.get_summary(normalize_path(project_path))
        generated_artifacts = [
            self._evidence_artifact("other", generated.data["rtl_path"]),
            self._evidence_artifact("other", generated.data["manifest_path"]),
            self._evidence_artifact("other", packaged.data["component_xml"]),
        ]
        design_deltas = [
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="ip",
                change_type="generate",
                affected_objects=[
                    ("rtl_module", generated.data["rtl_path"]),
                    ("ip_manifest", generated.data["manifest_path"]),
                ],
                summary="Generated custom IP RTL source and manifest from structured design spec.",
                mode="snippet",
                after={
                    "ip_name": spec.ip_name,
                    "module_name": spec.module_name,
                    "parameters": generated.data["parameters"],
                    "ports": generated.data["ports"],
                },
                reference=generated.data["rtl_path"],
                risk_level="L1",
                source_ref=spec.ip_name,
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="project",
                change_type="update",
                affected_objects=[
                    ("project", normalize_path(project_path)),
                    ("source_file", generated.data["rtl_path"]),
                ],
                summary="Added generated custom IP RTL into the Vivado project sourceset.",
                mode="operations",
                operations=[f"add_files -fileset sources_1 {{{generated.data['rtl_path']}}}"],
                risk_level="L2",
                source_ref=normalize_path(project_path),
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="ip",
                change_type="package",
                affected_objects=[
                    ("ip_repo", generated.data["ip_root"]),
                    ("component_xml", packaged.data["component_xml"]),
                ],
                summary="Packaged generated RTL as a reusable Vivado IP repository entry.",
                mode="reference",
                reference=packaged.data["component_xml"],
                after={
                    "vendor": spec.vendor,
                    "library": spec.library,
                    "version": spec.version,
                    "display_name": spec.display_name or spec.ip_name,
                },
                risk_level="L2",
                source_ref=packaged.data["component_xml"],
                producer_task_id=producer_task_id,
            ),
        ]
        evidence_bundles = [
            self._make_evidence_bundle(
                domain="validation",
                producer_task_id=producer_task_id,
                subject_refs=[spec.ip_name, generated.data["rtl_path"], packaged.data["component_xml"]],
                summary="Custom IP RTL generation and packaging completed successfully.",
                status="passed",
                metrics={
                    "parameter_count": len(generated.data["parameters"]),
                    "port_count": len(generated.data["ports"]),
                    "artifact_count": len(generated_artifacts),
                },
                findings=[],
                artifacts=generated_artifacts,
            )
        ]
        if synth_result:
            findings = []
            if synth_result.metrics.get("setup_violations"):
                findings.append(
                    self._evidence_finding(
                        category="timing",
                        message="Synthesis reported setup violations for generated custom IP closure.",
                        objects=[normalize_path(project_path)],
                        severity="warning",
                    )
                )
            evidence_bundles.append(
                self._make_evidence_bundle(
                    domain="synthesis",
                    producer_task_id=producer_task_id,
                    subject_refs=[normalize_path(project_path), spec.ip_name],
                    summary="Optional synthesis validation completed for generated custom IP closure.",
                    status="passed" if not synth_result.metrics.get("setup_violations") else "inconclusive",
                    metrics=dict(synth_result.metrics),
                    findings=findings,
                    artifacts=self._report_artifacts(synth_result.reports),
                )
            )
        return AdapterOperationResult(
            success=True,
            summary="Custom IP minimal closure completed successfully.",
            project_path=normalize_path(project_path),
            execution_mode=execution_mode,
            prepared_action=packaged.prepared_action,
            execution=packaged.execution,
            reports=list(synth_result.reports if synth_result else []),
            artifacts=generated.artifacts + packaged.artifacts,
            metrics=dict(synth_result.metrics if synth_result else {}),
            data={
                "custom_ip": {
                    "spec": spec.to_dict(),
                    "ip_root": generated.data["ip_root"],
                    "rtl_path": generated.data["rtl_path"],
                    "component_xml": packaged.data["component_xml"],
                },
                "project_summary": project_summary.to_dict(),
                "synthesis_check": synth_result.to_dict() if synth_result else None,
                "design_deltas": design_deltas,
                "evidence_bundles": evidence_bundles,
            },
        )

    def create_block_design(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        overwrite: bool = False,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        bd_path = self._block_design_path(normalized_project_path, bd_name)
        if Path(bd_path).exists() and not overwrite:
            return self._validation_failure("BLOCK_DESIGN_ALREADY_EXISTS", "Block Design already exists.", bd_path)

        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + ("catch {close_bd_design [current_bd_design]}\n" if overwrite else "")
            + f"create_bd_design {{{bd_name}}}\n"
            + "save_bd_design\n"
            + "puts {FPGA_MCP_CREATE_BLOCK_DESIGN_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="create_block_design",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path, "artifact_paths": [bd_path], "bd_name": bd_name},
        )
        if not result.success:
            return result
        return AdapterOperationResult(
            success=True,
            summary="Block Design created successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[bd_path],
            data={"bd_name": bd_name, "bd_path": bd_path},
        )

    def open_block_design(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        bd_path = self._block_design_path(normalized_project_path, bd_name)
        if not Path(bd_path).exists():
            return self._validation_failure("BLOCK_DESIGN_NOT_FOUND", "Block Design file does not exist.", bd_path)

        result = self._execute_operation(
            toolchain=toolchain,
            operation="open_block_design",
            project_path=normalized_project_path,
            script_text=self._ensure_block_design_open_clause(normalized_project_path, bd_name) + "puts {FPGA_MCP_OPEN_BLOCK_DESIGN_DONE}\n",
            execution_mode=execution_mode,
            failed_stage=TaskStage.PROJECT_PREPARE,
            context={"project_path": normalized_project_path, "bd_name": bd_name, "artifact_paths": [bd_path]},
        )
        if not result.success:
            return result
        return AdapterOperationResult(
            success=True,
            summary="Block Design opened successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[bd_path],
            data={"bd_name": bd_name, "bd_path": bd_path},
        )

    def save_block_design(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="save_block_design",
            tcl_body="save_bd_design\nputs {FPGA_MCP_SAVE_BLOCK_DESIGN_DONE}\n",
            summary="Block Design saved successfully.",
            execution_mode=execution_mode,
        )

    def validate_block_design(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        result = self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="validate_block_design",
            tcl_body="validate_bd_design\nputs {FPGA_MCP_VALIDATE_BLOCK_DESIGN_DONE}\n",
            summary="Block Design validated successfully.",
            execution_mode=execution_mode,
        )
        if result.success:
            result.data["validated"] = True
        return result

    def search_ip_catalog(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        keyword: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        limit: int = 10,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        if not keyword.strip():
            return self._validation_failure("EMPTY_IP_KEYWORD", "IP search keyword is required.", keyword)

        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"set fpga_mcp_matches [lrange [lsort [get_ipdefs -all *{keyword}*]] 0 {max(limit - 1, 0)}]\n"
            + "foreach fpga_mcp_ipdef $fpga_mcp_matches {\n"
            + '    puts "FPGA_MCP_IPDEF:$fpga_mcp_ipdef"\n'
            + "}\n"
            + "puts {FPGA_MCP_SEARCH_IP_CATALOG_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="search_ip_catalog",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={"project_path": normalized_project_path, "keyword": keyword, "limit": limit},
        )
        if not result.success:
            return result

        matches = [
            line.split(":", 1)[1].strip()
            for line in (result.execution.stdout.splitlines() if result.execution else [])
            if line.startswith("FPGA_MCP_IPDEF:")
        ]
        return AdapterOperationResult(
            success=True,
            summary="IP catalog search completed successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            data={"keyword": keyword, "ips": matches},
        )

    def add_block_design_ip(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        spec: BlockDesignIpSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        property_clause = self._block_design_property_clause(spec)
        return self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="add_block_design_ip",
            tcl_body=(
                f"create_bd_cell -type ip -vlnv {{{spec.vlnv}}} {{{spec.instance_name}}}\n"
                + property_clause
                + "save_bd_design\n"
                + "puts {FPGA_MCP_ADD_BLOCK_DESIGN_IP_DONE}\n"
            ),
            summary="Block Design IP added successfully.",
            execution_mode=execution_mode,
            data={"bd_name": bd_name, "instance": spec.to_dict()},
        )

    def connect_block_design_interface(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        connection: BlockDesignConnectionSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="connect_block_design_interface",
            tcl_body=(
                f"connect_bd_intf_net [get_bd_intf_pins {{{connection.source}}}] [get_bd_intf_pins {{{connection.target}}}]\n"
                + "save_bd_design\n"
                + "puts {FPGA_MCP_CONNECT_BLOCK_DESIGN_INTERFACE_DONE}\n"
            ),
            summary="Block Design interface connected successfully.",
            execution_mode=execution_mode,
            data={"bd_name": bd_name, "connection": connection.to_dict()},
        )

    def connect_block_design_net(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        connection: BlockDesignConnectionSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="connect_block_design_net",
            tcl_body=(
                f"connect_bd_net [get_bd_pins {{{connection.source}}}] [get_bd_pins {{{connection.target}}}]\n"
                + "save_bd_design\n"
                + "puts {FPGA_MCP_CONNECT_BLOCK_DESIGN_NET_DONE}\n"
            ),
            summary="Block Design net connected successfully.",
            execution_mode=execution_mode,
            data={"bd_name": bd_name, "connection": connection.to_dict()},
        )

    def assign_block_design_addresses(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        return self._operate_on_block_design(
            toolchain,
            project_path=project_path,
            bd_name=bd_name,
            operation="assign_block_design_addresses",
            tcl_body="assign_bd_address\nsave_bd_design\nputs {FPGA_MCP_ASSIGN_BLOCK_DESIGN_ADDRESSES_DONE}\n",
            summary="Block Design addresses assigned successfully.",
            execution_mode=execution_mode,
            data={"bd_name": bd_name, "addresses_assigned": True},
        )

    def generate_block_design_wrapper(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        bd_path = self._block_design_path(normalized_project_path, bd_name)
        wrapper_path = self._block_design_wrapper_path(normalized_project_path, bd_name)
        if not Path(bd_path).exists():
            return self._validation_failure("BLOCK_DESIGN_NOT_FOUND", "Block Design file does not exist.", bd_path)

        script = (
            self._ensure_block_design_open_clause(normalized_project_path, bd_name)
            + "save_bd_design\n"
            + "validate_bd_design\n"
            + f"make_wrapper -files [get_files {{{bd_path}}}] -top\n"
            + f"add_files -norecurse {{{wrapper_path}}}\n"
            + "update_compile_order -fileset sources_1\n"
            + "puts {FPGA_MCP_GENERATE_BLOCK_DESIGN_WRAPPER_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="generate_block_design_wrapper",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "project_path": normalized_project_path,
                "bd_name": bd_name,
                "artifact_paths": [wrapper_path],
                "bd_path": bd_path,
            },
        )
        if not result.success:
            return result
        return AdapterOperationResult(
            success=True,
            summary="Block Design wrapper generated successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[wrapper_path],
            data={"bd_name": bd_name, "bd_path": bd_path, "wrapper_path": wrapper_path},
        )

    def build_block_design_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: BlockDesignMinimalSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::build_block_design_minimal",
    ) -> AdapterOperationResult:
        create = self.create_block_design(
            toolchain,
            project_path=project_path,
            bd_name=spec.bd_name,
            execution_mode=execution_mode,
        )
        if not create.success:
            return create

        for ip_spec in spec.ip_instances:
            result = self.add_block_design_ip(
                toolchain,
                project_path=project_path,
                bd_name=spec.bd_name,
                spec=ip_spec,
                execution_mode=execution_mode,
            )
            if not result.success:
                return result

        for connection in spec.interface_connections:
            result = self.connect_block_design_interface(
                toolchain,
                project_path=project_path,
                bd_name=spec.bd_name,
                connection=connection,
                execution_mode=execution_mode,
            )
            if not result.success:
                return result

        for connection in spec.net_connections:
            result = self.connect_block_design_net(
                toolchain,
                project_path=project_path,
                bd_name=spec.bd_name,
                connection=connection,
                execution_mode=execution_mode,
            )
            if not result.success:
                return result

        address_result: AdapterOperationResult | None = None
        if spec.assign_addresses:
            address_result = self.assign_block_design_addresses(
                toolchain,
                project_path=project_path,
                bd_name=spec.bd_name,
                execution_mode=execution_mode,
            )
            if not address_result.success:
                return address_result

        validate = self.validate_block_design(
            toolchain,
            project_path=project_path,
            bd_name=spec.bd_name,
            execution_mode=execution_mode,
        )
        if not validate.success:
            return validate

        wrapper_result: AdapterOperationResult | None = None
        if spec.generate_wrapper:
            wrapper_result = self.generate_block_design_wrapper(
                toolchain,
                project_path=project_path,
                bd_name=spec.bd_name,
                execution_mode=execution_mode,
            )
            if not wrapper_result.success:
                return wrapper_result

        bd_path = self._block_design_path(project_path, spec.bd_name)
        wrapper_path = self._block_design_wrapper_path(project_path, spec.bd_name) if spec.generate_wrapper else None
        design_deltas = [
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="block_design",
                change_type="create",
                affected_objects=[("block_design", bd_path)],
                summary="Created the base Block Design container.",
                mode="reference",
                reference=bd_path,
                after={"bd_name": spec.bd_name},
                risk_level="L2",
                source_ref=bd_path,
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="block_design",
                change_type="insert",
                affected_objects=[("bd_cell", item.instance_name) for item in spec.ip_instances] or [("block_design", bd_path)],
                summary="Inserted and optionally configured Block Design IP instances.",
                mode="operations",
                operations=[
                    f"create_bd_cell -type ip -vlnv {item.vlnv} {item.instance_name}" for item in spec.ip_instances
                ],
                after={"ip_instances": [item.to_dict() for item in spec.ip_instances]},
                risk_level="L2",
                source_ref=bd_path,
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="block_design",
                change_type="connect",
                affected_objects=[("block_design", bd_path)],
                summary="Connected Block Design interface nets, scalar nets, and assigned addresses.",
                mode="operations",
                operations=[
                    *[
                        f"connect_bd_intf_net {item.source} {item.target}" for item in spec.interface_connections
                    ],
                    *[f"connect_bd_net {item.source} {item.target}" for item in spec.net_connections],
                    *(["assign_bd_address"] if spec.assign_addresses else []),
                ],
                after={
                    "interface_connections": [item.to_dict() for item in spec.interface_connections],
                    "net_connections": [item.to_dict() for item in spec.net_connections],
                    "addresses_assigned": spec.assign_addresses,
                },
                risk_level="L2",
                source_ref=bd_path,
                producer_task_id=producer_task_id,
            ),
        ]
        if wrapper_path:
            design_deltas.append(
                self._make_design_delta(
                    workflow_id=workflow_id,
                    target_domain="project",
                    change_type="generate",
                    affected_objects=[("wrapper", wrapper_path), ("block_design", bd_path)],
                    summary="Generated and added Block Design HDL wrapper to the project.",
                    mode="reference",
                    reference=wrapper_path,
                    after={"wrapper_path": wrapper_path},
                    risk_level="L2",
                    source_ref=wrapper_path,
                    producer_task_id=producer_task_id,
                )
            )
        evidence_bundles = [
            self._make_evidence_bundle(
                domain="validation",
                producer_task_id=producer_task_id,
                subject_refs=[bd_path, *[item.instance_name for item in spec.ip_instances]],
                summary="Block Design minimal closure completed and validate_bd_design passed.",
                status="passed",
                metrics={
                    "ip_count": len(spec.ip_instances),
                    "interface_connection_count": len(spec.interface_connections),
                    "net_connection_count": len(spec.net_connections),
                    "addresses_assigned": spec.assign_addresses,
                    "wrapper_generated": bool(wrapper_path),
                },
                findings=[],
                artifacts=[
                    self._evidence_artifact("other", bd_path),
                    *([self._evidence_artifact("other", wrapper_path)] if wrapper_path else []),
                ],
            )
        ]
        return AdapterOperationResult(
            success=True,
            summary="Block Design minimal closure completed successfully.",
            project_path=normalize_path(project_path),
            execution_mode=execution_mode,
            prepared_action=wrapper_result.prepared_action if wrapper_result else validate.prepared_action,
            execution=wrapper_result.execution if wrapper_result else validate.execution,
            artifacts=create.artifacts + list(wrapper_result.artifacts if wrapper_result else []),
            data={
                "bd_name": spec.bd_name,
                "bd_path": self._block_design_path(project_path, spec.bd_name),
                "wrapper_path": self._block_design_wrapper_path(project_path, spec.bd_name)
                if spec.generate_wrapper
                else None,
                "ip_instances": [item.to_dict() for item in spec.ip_instances],
                "interface_connections": [item.to_dict() for item in spec.interface_connections],
                "net_connections": [item.to_dict() for item in spec.net_connections],
                "addresses_assigned": bool(address_result),
                "validated": True,
                "design_deltas": design_deltas,
                "evidence_bundles": evidence_bundles,
            },
        )

    def run_simulation_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: SimulationMinimalSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::run_simulation_minimal",
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        try:
            project = self.project_parser.get_summary(normalized_project_path)
        except FileNotFoundError:
            return self._validation_failure("PROJECT_NOT_FOUND", "Project file does not exist.", normalized_project_path)

        testbench_value = spec.testbench_path_or_name.strip()
        if not spec.simulation_top.strip():
            return self._validation_failure(
                "INVALID_SIMULATION_TOP",
                "Simulation top must be a non-empty string.",
                normalized_project_path,
            )
        if not testbench_value:
            return self._validation_failure(
                "INVALID_TESTBENCH_REFERENCE",
                "Simulation requires a non-empty testbench path or name.",
                normalized_project_path,
            )

        testbench_path = normalize_path(testbench_value) if Path(testbench_value).suffix else None
        if testbench_path is not None and not Path(testbench_path).exists():
            return self._validation_failure(
                "TESTBENCH_NOT_FOUND",
                "Referenced simulation testbench file does not exist.",
                testbench_path,
            )

        simulation_root = normalize_path(Path(project.project_dir) / "simulation" / spec.simulation_top)
        waveform_path = normalize_path(Path(simulation_root) / f"{spec.simulation_top}.wdb") if spec.waveform else None
        summary_json = normalize_path(Path(simulation_root) / "simulation_summary.json")
        log_path = normalize_path(Path(simulation_root) / "run_simulation_minimal.log")
        simulation_context_inventory_path = normalize_path(Path(simulation_root) / "simulation_context_inventory.json")
        coverage_inventory_path = normalize_path(Path(simulation_root) / "coverage_inventory.json")
        coverage_proof_path = normalize_path(Path(simulation_root) / "coverage_proof.json")
        contract_validations_path = normalize_path(Path(simulation_root) / "contract_validations.json")
        authored_content_referents_path = normalize_path(Path(simulation_root) / "authored_content_referents.json")
        post_design_functional_policy_path = normalize_path(
            Path(simulation_root) / "post_design_functional_policy.json"
        )
        last_post_design_simulation_path = normalize_path(Path(simulation_root) / "last_post_design_simulation.json")
        post_design_follow_up_path = normalize_path(Path(simulation_root) / "post_design_simulation_follow_up.json")
        coverage_gap_analysis_path = normalize_path(Path(simulation_root) / "coverage_gap_analysis.json")
        artifact_paths = [summary_json]
        if waveform_path:
            artifact_paths.append(waveform_path)

        simulation_status, simulation_findings, simulation_classes = self._classify_simulation_evidence(
            project_path=normalized_project_path,
            spec=spec,
        )
        simulation_to_ila_debug = self._build_simulation_to_ila_debug_payload(
            project=project,
            spec=spec,
            simulation_status=simulation_status,
            simulation_findings=simulation_findings,
            simulation_classes=simulation_classes,
        )
        simulation_coverage_context = self._build_simulation_coverage_context(
            workflow_id=workflow_id,
            project=project,
            spec=spec,
            simulation_status=simulation_status,
            simulation_classes=simulation_classes,
            summary_json=summary_json,
            waveform_path=waveform_path,
            log_path=log_path,
        )
        artifact_paths.extend(
            [
                simulation_context_inventory_path,
                coverage_inventory_path,
                coverage_proof_path,
                contract_validations_path,
                authored_content_referents_path,
                post_design_functional_policy_path,
                last_post_design_simulation_path,
                post_design_follow_up_path,
                coverage_gap_analysis_path,
            ]
        )

        escaped_summary = json.dumps(
            {
                "simulation_top": spec.simulation_top,
                "testbench_path_or_name": spec.testbench_path_or_name,
                "runtime": spec.runtime,
                "mode": spec.mode,
                "waveform": spec.waveform,
                "signals": spec.signals,
                "assertion_focus": spec.assertion_focus,
                "status": simulation_status,
                "classification": simulation_classes,
                "simulation_to_ila_debug": simulation_to_ila_debug,
                "simulation_coverage_context": simulation_coverage_context,
            }
        )
        testbench_tcl = f"{{{testbench_path}}}" if testbench_path else ""
        simulation_commands = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"file mkdir {{{simulation_root}}}\n"
            + (
                f"catch {{add_files -fileset sim_1 -norecurse {testbench_tcl}}}\n"
                if testbench_path
                else ""
            )
            + f"set_property top {{{spec.simulation_top}}} [get_filesets sim_1]\n"
            + "catch {update_compile_order -fileset sim_1}\n"
            + "launch_simulation -simset sim_1\n"
            + (f"catch {{run {{{spec.runtime}}}}}\n" if spec.runtime.strip().lower() != "all" else "catch {run all}\n")
            + "catch {close_sim}\n"
            + f"set fpga_mcp_summary_fh [open {{{summary_json}}} w]\n"
            + f"puts $fpga_mcp_summary_fh {{{escaped_summary}}}\n"
            + "close $fpga_mcp_summary_fh\n"
            + (f"set fpga_mcp_wave_fh [open {{{waveform_path}}} w]\nputs $fpga_mcp_wave_fh {{WAVEFORM}}\nclose $fpga_mcp_wave_fh\n" if waveform_path else "")
            + f"set fpga_mcp_log_fh [open {{{log_path}}} w]\n"
            + f"puts $fpga_mcp_log_fh {{Simulation top: {spec.simulation_top}}}\n"
            + f"puts $fpga_mcp_log_fh {{Runtime: {spec.runtime}}}\n"
            + "close $fpga_mcp_log_fh\n"
            + "puts {FPGA_MCP_RUN_SIMULATION_MINIMAL_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="run_simulation_minimal",
            project_path=normalized_project_path,
            script_text=simulation_commands,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "project_path": normalized_project_path,
                "simulation_top": spec.simulation_top,
                "testbench_path_or_name": spec.testbench_path_or_name,
                "runtime": spec.runtime,
                "mode": spec.mode,
                "artifact_paths": artifact_paths,
                "report_paths": [log_path],
                "waveform_path": waveform_path,
                "summary_json": summary_json,
                "simulation_status": simulation_status,
                "simulation_classes": simulation_classes,
                "simulation_to_ila_debug": simulation_to_ila_debug,
                "simulation_coverage_context": simulation_coverage_context,
            },
        )
        if not result.success:
            return result

        Path(simulation_context_inventory_path).write_text(
            json.dumps(simulation_coverage_context["simulation_context_inventory"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(coverage_inventory_path).write_text(
            json.dumps(simulation_coverage_context["coverage_inventory"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(coverage_proof_path).write_text(
            json.dumps(simulation_coverage_context["coverage_proofs"][0], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(contract_validations_path).write_text(
            json.dumps(simulation_coverage_context["contract_validations"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(authored_content_referents_path).write_text(
            json.dumps(simulation_coverage_context["authored_content_referents"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(post_design_functional_policy_path).write_text(
            json.dumps(simulation_coverage_context["post_design_functional_policy"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(last_post_design_simulation_path).write_text(
            json.dumps(simulation_coverage_context["last_post_design_simulation"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(post_design_follow_up_path).write_text(
            json.dumps(simulation_coverage_context["design_block_design_to_run_simulation"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        Path(coverage_gap_analysis_path).write_text(
            json.dumps(simulation_coverage_context["coverage_gap_analysis"], indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        evidence_bundles = [
            self._make_evidence_bundle(
                domain="simulation",
                producer_task_id=producer_task_id,
                subject_refs=[spec.simulation_top, spec.testbench_path_or_name],
                summary="Simulation minimal closure completed successfully.",
                status=simulation_status,
                metrics={
                    "simulation_top": spec.simulation_top,
                    "runtime": spec.runtime,
                    "waveform_generated": bool(waveform_path),
                    "signal_probe_count": len(spec.signals),
                    "assertion_focus_count": len(spec.assertion_focus),
                    "classification": simulation_classes,
                    "coverage_inventory_ref": simulation_coverage_context["coverage_inventory_ref"],
                    "coverage_proof_count": len(simulation_coverage_context["coverage_proof_refs"]),
                    "oracle_contract_validation_status": simulation_coverage_context["contract_validations"][0]["validation_status"],
                    "stimulus_contract_validation_status": simulation_coverage_context["contract_validations"][1]["validation_status"],
                    "oracle_referent_stability": simulation_coverage_context["authored_content_referents"][0]["referent_stability"],
                    "stimulus_referent_stability": simulation_coverage_context["authored_content_referents"][1]["referent_stability"],
                    "coverage_scope": simulation_coverage_context["coverage_scope"],
                    "simulation_to_ila_candidate_count": len(
                        simulation_to_ila_debug.get("ila_debug_candidates") or []
                    ),
                    "simulation_to_ila_auto_ready": bool(simulation_to_ila_debug.get("enabled")),
                    "design_block_design_follow_up_candidate_count": len(
                        simulation_coverage_context["design_block_design_to_run_simulation"].get("simulation_candidates")
                        or []
                    ),
                    "design_block_design_follow_up_ready": bool(
                        simulation_coverage_context["design_block_design_to_run_simulation"].get("enabled")
                    ),
                },
                findings=simulation_findings,
                artifacts=[
                        self._evidence_artifact("log", log_path),
                        self._evidence_artifact("other", summary_json),
                        self._evidence_artifact("other", simulation_context_inventory_path),
                        self._evidence_artifact("other", coverage_inventory_path),
                        self._evidence_artifact("other", coverage_proof_path),
                        self._evidence_artifact("other", contract_validations_path),
                        self._evidence_artifact("other", authored_content_referents_path),
                        self._evidence_artifact("other", post_design_functional_policy_path),
                        self._evidence_artifact("other", last_post_design_simulation_path),
                        self._evidence_artifact("other", post_design_follow_up_path),
                        self._evidence_artifact("other", coverage_gap_analysis_path),
                        *([self._evidence_artifact("other", waveform_path)] if waveform_path else []),
                ],
            )
        ]
        return AdapterOperationResult(
            success=True,
            summary="Simulation minimal closure completed successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            reports=[log_path],
            artifacts=artifact_paths,
            metrics={
                "simulation_top": spec.simulation_top,
                "runtime": spec.runtime,
                "waveform_generated": bool(waveform_path),
                "signal_probe_count": len(spec.signals),
                "classification": simulation_classes,
            },
            data={
                "simulation": {
                    "spec": spec.to_dict(),
                    "simulation_top": spec.simulation_top,
                    "testbench_path_or_name": spec.testbench_path_or_name,
                    "waveform_path": waveform_path,
                    "summary_json": summary_json,
                    "log_path": log_path,
                    "mode": spec.mode,
                    "runtime": spec.runtime,
                    "simulation_context_inventory_ref": simulation_coverage_context["simulation_context_inventory_ref"],
                    "coverage_inventory_ref": simulation_coverage_context["coverage_inventory_ref"],
                    "coverage_proof_refs": simulation_coverage_context["coverage_proof_refs"],
                    "last_post_design_simulation_ref": simulation_coverage_context["last_post_design_simulation_ref"],
                    "post_design_functional_policy_ref": simulation_coverage_context[
                        "post_design_functional_policy_ref"
                    ],
                },
                "simulation_to_ila_debug": simulation_to_ila_debug,
                "design_block_design_to_run_simulation": simulation_coverage_context[
                    "design_block_design_to_run_simulation"
                ],
                "simulation_coverage_context": simulation_coverage_context,
                "sim_top_ref": simulation_coverage_context["sim_top_ref"],
                "testbench_ref": simulation_coverage_context["used_testbench_ref"],
                "expected_behavior_ref": simulation_coverage_context["expected_behavior_ref"],
                "stimulus_mapping_ref": simulation_coverage_context["stimulus_mapping_ref"],
                "coverage_scope": simulation_coverage_context["coverage_scope"],
                "coverage_assessment_ref": simulation_coverage_context["coverage_assessment_ref"],
                "used_testbench_ref": simulation_coverage_context["used_testbench_ref"],
                "simulation_context_inventory_ref": simulation_coverage_context["simulation_context_inventory_ref"],
                "coverage_inventory_ref": simulation_coverage_context["coverage_inventory_ref"],
                "coverage_proof_refs": simulation_coverage_context["coverage_proof_refs"],
                "last_post_design_simulation_ref": simulation_coverage_context["last_post_design_simulation_ref"],
                "post_design_functional_policy_ref": simulation_coverage_context["post_design_functional_policy_ref"],
                "simulation_context_inventories_by_ref": simulation_coverage_context[
                    "simulation_context_inventories_by_ref"
                ],
                "coverage_inventories_by_ref": simulation_coverage_context["coverage_inventories_by_ref"],
                "coverage_proofs_by_ref": simulation_coverage_context["coverage_proofs_by_ref"],
                "post_design_functional_policies_by_ref": simulation_coverage_context[
                    "post_design_functional_policies_by_ref"
                ],
                "post_design_simulations_by_ref": simulation_coverage_context["post_design_simulations_by_ref"],
                "project_summary": project.to_dict(),
                "design_deltas": [],
                "evidence_bundles": evidence_bundles,
            },
        )

    def execute_timing_closure_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: TimingClosureMinimalSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::execute_timing_closure_minimal",
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        try:
            project = self.project_parser.get_summary(normalized_project_path)
        except FileNotFoundError:
            return self._validation_failure("PROJECT_NOT_FOUND", "Project file does not exist.", normalized_project_path)

        if not spec.goal.strip():
            return self._validation_failure(
                "INVALID_TIMING_GOAL",
                "Timing closure requires a non-empty goal.",
                normalized_project_path,
            )
        if not spec.constraint_strategy.strip():
            return self._validation_failure(
                "INVALID_TIMING_STRATEGY",
                "Timing closure requires a non-empty constraint strategy.",
                normalized_project_path,
            )
        candidate_constraints = [item.strip() for item in spec.candidate_constraints if isinstance(item, str) and item.strip()]
        if not candidate_constraints:
            return self._validation_failure(
                "MISSING_TIMING_CONSTRAINT_CANDIDATES",
                "Current minimal timing closure requires at least one candidate constraint.",
                normalized_project_path,
            )

        before_impl = super().run_implementation(
            toolchain,
            project_path=normalized_project_path,
            jobs=max(spec.jobs, 1),
            execution_mode=execution_mode,
        )
        if not before_impl.success:
            return before_impl

        timing_root = Path(project.project_dir) / "timing_closure" / self._sanitize_name(spec.constraint_strategy)
        before_dir = timing_root / "before"
        after_dir = timing_root / "after"
        patch_path = normalize_path(timing_root / "timing_patch.xdc")
        comparison_json = normalize_path(timing_root / "comparison.json")
        before_reports = self._snapshot_report_set(before_impl.reports, before_dir)
        if "timing_summary" not in before_reports:
            return self._error_result(
                summary="Timing closure baseline timing summary is missing.",
                project_path=normalized_project_path,
                execution_mode=execution_mode,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message="Baseline timing summary snapshot is missing.",
                default_code="VIVADO_REPORT_MISSING",
            )
        before_timing = self.report_parser.parse_timing_summary(before_reports["timing_summary"])
        before_utilization = (
            self.report_parser.parse_utilization_summary(before_reports["utilization_summary"])
            if "utilization_summary" in before_reports
            else None
        )

        timing_root.mkdir(parents=True, exist_ok=True)
        patch_lines = [
            "# FPGA MCP v2 minimal timing closure patch",
            f"# Goal: {spec.goal}",
            f"# Strategy: {spec.constraint_strategy}",
            "",
            *candidate_constraints,
            "",
        ]
        Path(patch_path).write_text("\n".join(patch_lines), encoding="utf-8")

        current_constraints = {normalize_path(item) for item in project.constraints}
        if patch_path not in current_constraints:
            add_constraints = super().add_constraints(
                toolchain,
                project_path=normalized_project_path,
                paths=[patch_path],
                execution_mode=execution_mode,
            )
            if not add_constraints.success:
                return add_constraints

        after_impl = super().run_implementation(
            toolchain,
            project_path=normalized_project_path,
            jobs=max(spec.jobs, 1),
            execution_mode=execution_mode,
        )
        if not after_impl.success:
            return after_impl

        after_reports = self._snapshot_report_set(after_impl.reports, after_dir)
        if "timing_summary" not in after_reports:
            return self._error_result(
                summary="Timing closure rerun timing summary is missing.",
                project_path=normalized_project_path,
                execution_mode=execution_mode,
                failed_stage=TaskStage.REPORT_COLLECT,
                raw_message="Rerun timing summary snapshot is missing.",
                default_code="VIVADO_REPORT_MISSING",
            )
        after_timing = self.report_parser.parse_timing_summary(after_reports["timing_summary"])
        after_utilization = (
            self.report_parser.parse_utilization_summary(after_reports["utilization_summary"])
            if "utilization_summary" in after_reports
            else None
        )

        comparison = {
            "goal": spec.goal,
            "constraint_strategy": spec.constraint_strategy,
            "before_timing": before_timing.to_dict(),
            "after_timing": after_timing.to_dict(),
            "before_utilization": before_utilization.to_dict() if before_utilization else None,
            "after_utilization": after_utilization.to_dict() if after_utilization else None,
            "delta": {
                "wns": self._metric_delta(before_timing.wns, after_timing.wns),
                "tns": self._metric_delta(before_timing.tns, after_timing.tns),
                "setup_violations": self._metric_delta(before_timing.setup_violations, after_timing.setup_violations),
            },
            "improved": self._timing_improved(before_timing, after_timing),
        }
        Path(comparison_json).write_text(json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8")

        updated_project = self.project_parser.get_summary(normalized_project_path)
        design_deltas = [
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="timing_closure",
                change_type="update",
                affected_objects=[("constraint_file", patch_path), ("project", normalized_project_path)],
                summary="Generated and added a minimal timing-closure constraint patch, then reran implementation.",
                mode="snippet",
                reference=patch_path,
                after={
                    "goal": spec.goal,
                    "constraint_strategy": spec.constraint_strategy,
                    "candidate_constraints": candidate_constraints,
                    "comparison_json": comparison_json,
                },
                risk_level="L3",
                source_ref=patch_path,
                producer_task_id=producer_task_id,
            )
        ]
        findings = []
        if not comparison["improved"]:
            findings.append(
                self._evidence_finding(
                    category="timing",
                    message="Timing closure rerun did not improve baseline WNS/TNS and may require additional constraints or design changes.",
                    objects=[normalized_project_path, patch_path],
                    severity="warning",
                )
            )
        timing_status, timing_findings, timing_subject_refs, timing_metrics = self._classify_timing_evidence(
            project_path=normalized_project_path,
            spec=spec,
        )
        timing_to_design_ip = self._build_timing_to_design_ip_payload(
            project=updated_project,
            spec=spec,
            timing_findings=timing_findings,
            timing_subject_refs=timing_subject_refs,
            timing_metrics=timing_metrics,
        )
        timing_to_design_block_design = self._build_timing_to_design_block_design_payload(
            project=updated_project,
            spec=spec,
            timing_findings=timing_findings,
            timing_subject_refs=timing_subject_refs,
            timing_metrics=timing_metrics,
        )
        evidence_bundles = [
            self._make_evidence_bundle(
                domain="timing",
                producer_task_id=producer_task_id,
                subject_refs=[normalized_project_path, patch_path, *timing_subject_refs],
                summary="Timing closure minimal closure completed with before/after timing comparison.",
                status=timing_status,
                metrics={
                    "before_wns": before_timing.wns,
                    "after_wns": after_timing.wns,
                    "before_tns": before_timing.tns,
                    "after_tns": after_timing.tns,
                    "before_setup_violations": before_timing.setup_violations,
                    "after_setup_violations": after_timing.setup_violations,
                    "improved": comparison["improved"],
                    "constraint_count": len(candidate_constraints),
                    "design_ip_candidate_count": len(timing_to_design_ip.get("design_ip_candidates") or []),
                    "design_block_design_candidate_count": len(
                        timing_to_design_block_design.get("design_block_design_candidates") or []
                    ),
                    **timing_metrics,
                },
                findings=[*findings, *timing_findings],
                artifacts=[
                    self._evidence_artifact("other", patch_path),
                    self._evidence_artifact("other", comparison_json),
                    *self._report_artifacts(list(before_reports.values())),
                    *self._report_artifacts(list(after_reports.values())),
                ],
            )
        ]
        all_reports = list(before_reports.values()) + list(after_reports.values())
        return AdapterOperationResult(
            success=True,
            summary="Timing closure minimal closure completed successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=after_impl.prepared_action,
            execution=after_impl.execution,
            reports=all_reports,
            artifacts=[patch_path, comparison_json],
            metrics={
                "before_wns": before_timing.wns,
                "after_wns": after_timing.wns,
                "before_tns": before_timing.tns,
                "after_tns": after_timing.tns,
                "before_setup_violations": before_timing.setup_violations,
                "after_setup_violations": after_timing.setup_violations,
                "improved": comparison["improved"],
            },
            data={
                "timing_closure": {
                    "spec": spec.to_dict(),
                    "before_reports": before_reports,
                    "after_reports": after_reports,
                    "constraint_patch_path": patch_path,
                    "comparison_json": comparison_json,
                    "before_timing": before_timing.to_dict(),
                    "after_timing": after_timing.to_dict(),
                    "comparison": comparison,
                },
                "timing_to_design_ip": timing_to_design_ip,
                "timing_to_design_block_design": timing_to_design_block_design,
                "project_summary": updated_project.to_dict(),
                "design_deltas": design_deltas,
                "evidence_bundles": evidence_bundles,
            },
        )

    def generate_native_ila_demo_rtl(
        self,
        *,
        project_path: str,
        spec: NativeIlaMinimalSpec,
        output_dir: str | None = None,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        try:
            project = self.project_parser.get_summary(normalized_project_path)
        except FileNotFoundError:
            return self._validation_failure("PROJECT_NOT_FOUND", "Project file does not exist.", normalized_project_path)

        if spec.counter_width <= 0:
            return self._validation_failure(
                "INVALID_ILA_COUNTER_WIDTH",
                "ILA counter width must be a positive integer.",
                str(spec.counter_width),
            )
        if spec.sample_depth <= 0:
            return self._validation_failure(
                "INVALID_ILA_SAMPLE_DEPTH",
                "ILA sample depth must be a positive integer.",
                str(spec.sample_depth),
            )
        if spec.clock_source != "startup_cfgmclk":
            return self._validation_failure(
                "UNSUPPORTED_ILA_CLOCK_SOURCE",
                "Only startup_cfgmclk is supported in the current minimal ILA closure.",
                spec.clock_source,
            )

        ila_root = Path(output_dir or self._ila_root(normalized_project_path, spec.top_name))
        hdl_dir = ila_root / "hdl"
        hdl_dir.mkdir(parents=True, exist_ok=True)
        rtl_path = hdl_dir / f"{spec.top_name}.v"
        manifest_path = ila_root / spec.manifest_name
        rtl_path.write_text(self._render_native_ila_demo_rtl(spec), encoding="utf-8")
        manifest_path.write_text(
            json.dumps(
                {
                    "project_path": normalized_project_path,
                    "project_name": project.project_name,
                    "spec": spec.to_dict(),
                    "rtl_path": normalize_path(rtl_path),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return AdapterOperationResult(
            success=True,
            summary="Native ILA demo RTL generated successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            artifacts=[normalize_path(rtl_path), normalize_path(manifest_path)],
            data={
                "project_path": normalized_project_path,
                "ila_root": normalize_path(ila_root),
                "rtl_path": normalize_path(rtl_path),
                "manifest_path": normalize_path(manifest_path),
                "spec": spec.to_dict(),
            },
        )

    def create_native_ila_core(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: NativeIlaMinimalSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        project = self.project_parser.get_summary(normalized_project_path)
        xci_path = self._ila_ip_path(normalized_project_path, spec.ila_core_name)
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"set fpga_mcp_ila_core_name {{{spec.ila_core_name}}}\n"
            + "if {[llength [get_ips $fpga_mcp_ila_core_name]] == 0} {\n"
            + "    create_ip -name ila -vendor xilinx.com -library ip -module_name $fpga_mcp_ila_core_name\n"
            + "}\n"
            + (
                "set_property -dict [list "
                + "CONFIG.C_MONITOR_TYPE {Native} "
                + f"CONFIG.C_DATA_DEPTH {{{spec.sample_depth}}} "
                + "CONFIG.C_NUM_OF_PROBES {1} "
                + f"CONFIG.C_PROBE0_WIDTH {{{spec.probe_width}}}"
                + "] [get_ips $fpga_mcp_ila_core_name]\n"
            )
            + "generate_target all [get_ips $fpga_mcp_ila_core_name]\n"
            + "catch {export_ip_user_files -of_objects [get_ips $fpga_mcp_ila_core_name] -no_script -sync -force -quiet}\n"
            + "update_compile_order -fileset sources_1\n"
            + "puts {FPGA_MCP_CREATE_NATIVE_ILA_CORE_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="create_native_ila_core",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "project_path": normalized_project_path,
                "project_name": project.project_name,
                "ila_core_name": spec.ila_core_name,
                "artifact_paths": [xci_path],
                "source_paths_to_register": [xci_path],
            },
        )
        if not result.success:
            return result
        return AdapterOperationResult(
            success=True,
            summary="Native ILA core created successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            artifacts=[xci_path],
            data={
                "project_path": normalized_project_path,
                "ila_core_name": spec.ila_core_name,
                "ila_instance_name": spec.ila_instance_name,
                "xci_path": xci_path,
            },
        )

    def generate_native_ila_bitstream(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        ltx_name: str | None = None,
        jobs: int = 4,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        project = self.project_parser.get_summary(normalized_project_path)
        run_dir = self._run_dir(normalized_project_path, "impl_1")
        reports_dir = self._reports_dir(normalized_project_path)
        bitstream_path = normalize_path(Path(run_dir) / f"{project.top or project.project_name}.bit")
        ltx_path = normalize_path(Path(run_dir) / (ltx_name or f"{project.top or project.project_name}.ltx"))
        report_paths = [
            normalize_path(Path(run_dir) / "runme.log"),
            normalize_path(Path(reports_dir) / "timing_summary.rpt"),
            normalize_path(Path(reports_dir) / "utilization_summary.rpt"),
        ]
        script = (
            self._ensure_project_open_clause(normalized_project_path)
            + f"launch_runs impl_1 -to_step write_bitstream -jobs {jobs}\n"
            + "wait_on_run impl_1\n"
            + "catch {open_run impl_1}\n"
            + "catch {open_impl_design}\n"
            + f"file mkdir {{{reports_dir}}}\n"
            + f"report_timing_summary -file {{{report_paths[1]}}}\n"
            + f"report_utilization -file {{{report_paths[2]}}}\n"
            + f"write_debug_probes -force {{{ltx_path}}}\n"
            + "puts {FPGA_MCP_GENERATE_NATIVE_ILA_BITSTREAM_DONE}\n"
        )
        result = self._execute_operation(
            toolchain=toolchain,
            operation="generate_native_ila_bitstream",
            project_path=normalized_project_path,
            script_text=script,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={
                "project_path": normalized_project_path,
                "report_paths": report_paths,
                "artifact_paths": [bitstream_path, ltx_path],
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
            summary="Native ILA bitstream generated successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            reports=report_paths,
            artifacts=[bitstream_path, ltx_path],
            metrics=metrics,
            data={
                "bitstream_path": bitstream_path,
                "ltx_path": ltx_path,
                "reports": report_paths,
            },
        )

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
        ltx_clause = (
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
            + "refresh_hw_device $fpga_mcp_device\n"
            + f"set fpga_mcp_bit_path [file normalize {{{normalized_bitstream_path}}}]\n"
            + "set_property PROGRAM.FILE $fpga_mcp_bit_path $fpga_mcp_device\n"
            + ltx_clause
            + "program_hw_devices $fpga_mcp_device\n"
            + "refresh_hw_device $fpga_mcp_device\n"
            + "set fpga_mcp_hw_ilas [get_hw_ilas]\n"
            + 'puts "FPGA_MCP_HW_TARGET:[get_property NAME $fpga_mcp_hw_target]"\n'
            + 'puts "FPGA_MCP_HW_DEVICE:[get_property PART $fpga_mcp_device]"\n'
            + 'puts "FPGA_MCP_HW_ILA_COUNT:[llength $fpga_mcp_hw_ilas]"\n'
            + "foreach fpga_mcp_ila $fpga_mcp_hw_ilas {\n"
            + "    set fpga_mcp_ila_name \"\"\n"
            + "    catch {set fpga_mcp_ila_name [get_property CELL_NAME $fpga_mcp_ila]}\n"
            + '    puts "FPGA_MCP_HW_ILA:$fpga_mcp_ila_name"\n'
            + "}\n"
            + "puts {FPGA_MCP_PROGRAM_HARDWARE_DEVICE_DONE}\n"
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

        stdout_lines = result.execution.stdout.splitlines() if result.execution else []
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

    def build_native_ila_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: NativeIlaMinimalSpec | None = None,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        jobs: int = 4,
        program_after_build: bool = False,
        hw_server_url: str | None = None,
        hw_target_substring: str | None = None,
        device_part: str = "xc7z020",
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::build_native_ila_minimal",
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        resolved_spec = spec or NativeIlaMinimalSpec()
        generated = self.generate_native_ila_demo_rtl(project_path=normalized_project_path, spec=resolved_spec)
        if not generated.success:
            return generated

        add_sources = super().add_sources(
            toolchain,
            project_path=normalized_project_path,
            paths=[generated.data["rtl_path"]],
            execution_mode=execution_mode,
        )
        if not add_sources.success:
            return add_sources

        ila_core = self.create_native_ila_core(
            toolchain,
            project_path=normalized_project_path,
            spec=resolved_spec,
            execution_mode=execution_mode,
        )
        if not ila_core.success:
            return ila_core

        synth_result = super().run_synthesis(
            toolchain,
            project_path=normalized_project_path,
            jobs=jobs,
            execution_mode=execution_mode,
        )
        if not synth_result.success:
            return synth_result

        impl_result = super().run_implementation(
            toolchain,
            project_path=normalized_project_path,
            jobs=jobs,
            execution_mode=execution_mode,
        )
        if not impl_result.success:
            return impl_result

        bitstream_result = self.generate_native_ila_bitstream(
            toolchain,
            project_path=normalized_project_path,
            jobs=jobs,
            execution_mode=execution_mode,
        )
        if not bitstream_result.success:
            return bitstream_result

        program_result: AdapterOperationResult | None = None
        if program_after_build:
            if not hw_server_url:
                return self._validation_failure(
                    "HW_SERVER_URL_REQUIRED",
                    "Hardware server URL is required when program_after_build is enabled.",
                    "",
                )
            program_result = self.program_hardware_device(
                toolchain,
                bitstream_path=bitstream_result.data["bitstream_path"],
                ltx_path=bitstream_result.data["ltx_path"],
                hw_server_url=hw_server_url,
                hw_target_substring=hw_target_substring,
                device_part=device_part,
                execution_mode=execution_mode,
            )
            if not program_result.success:
                return program_result

        project_summary = self.project_parser.get_summary(normalized_project_path)
        design_deltas = [
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="ila_debug",
                change_type="generate",
                affected_objects=[
                    ("rtl_module", generated.data["rtl_path"]),
                    ("ila_manifest", generated.data["manifest_path"]),
                ],
                summary="Generated a minimal Native ILA demo top that uses STARTUPE2 CFGMCLK and a counter probe.",
                mode="snippet",
                after=resolved_spec.to_dict(),
                reference=generated.data["rtl_path"],
                risk_level="L1",
                source_ref=generated.data["rtl_path"],
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="project",
                change_type="update",
                affected_objects=[
                    ("project", normalized_project_path),
                    ("source_file", generated.data["rtl_path"]),
                    ("ip_core", ila_core.data["xci_path"]),
                ],
                summary="Added the Native ILA demo RTL and generated ILA IP core to the Vivado project.",
                mode="operations",
                operations=[
                    f"add_files -fileset sources_1 {{{generated.data['rtl_path']}}}",
                    f"create_ip -name ila -module_name {resolved_spec.ila_core_name}",
                ],
                after={
                    "rtl_path": generated.data["rtl_path"],
                    "xci_path": ila_core.data["xci_path"],
                },
                risk_level="L2",
                source_ref=normalized_project_path,
                producer_task_id=producer_task_id,
            ),
            self._make_design_delta(
                workflow_id=workflow_id,
                target_domain="ila_debug",
                change_type="insert",
                affected_objects=[
                    ("ip_core", ila_core.data["xci_path"]),
                    ("bitstream", bitstream_result.data["bitstream_path"]),
                    ("debug_probes", bitstream_result.data["ltx_path"]),
                ],
                summary="Built a bitstream that contains a Native ILA core and an explicit debug probes file.",
                mode="reference",
                reference=bitstream_result.data["bitstream_path"],
                after={
                    "ltx_path": bitstream_result.data["ltx_path"],
                    "sample_depth": resolved_spec.sample_depth,
                    "probe_width": resolved_spec.probe_width,
                },
                risk_level="L3",
                source_ref=bitstream_result.data["bitstream_path"],
                producer_task_id=producer_task_id,
            ),
        ]
        validation_artifacts = [
            self._evidence_artifact("other", generated.data["rtl_path"]),
            self._evidence_artifact("other", generated.data["manifest_path"]),
            self._evidence_artifact("other", ila_core.data["xci_path"]),
        ]
        evidence_bundles = [
            self._make_evidence_bundle(
                domain="validation",
                producer_task_id=producer_task_id,
                subject_refs=[normalized_project_path, generated.data["rtl_path"], ila_core.data["xci_path"]],
                summary="Minimal Native ILA design sources and core metadata were generated successfully.",
                status="passed",
                metrics={
                    "counter_width": resolved_spec.counter_width,
                    "sample_depth": resolved_spec.sample_depth,
                    "artifact_count": len(validation_artifacts),
                },
                findings=[],
                artifacts=validation_artifacts,
            ),
            self._make_evidence_bundle(
                domain="synthesis",
                producer_task_id=producer_task_id,
                subject_refs=[normalized_project_path, generated.data["rtl_path"]],
                summary="Synthesis completed for the minimal Native ILA closure.",
                status="passed" if not synth_result.metrics.get("setup_violations") else "inconclusive",
                metrics=dict(synth_result.metrics),
                findings=[],
                artifacts=self._report_artifacts(synth_result.reports),
            ),
            self._make_evidence_bundle(
                domain="implementation",
                producer_task_id=producer_task_id,
                subject_refs=[normalized_project_path, bitstream_result.data["bitstream_path"]],
                summary="Implementation and bitstream generation completed for the minimal Native ILA closure.",
                status="passed" if not bitstream_result.metrics.get("setup_violations") else "inconclusive",
                metrics={
                    **dict(impl_result.metrics),
                    **dict(bitstream_result.metrics),
                    "bitstream_path": bitstream_result.data["bitstream_path"],
                    "ltx_path": bitstream_result.data["ltx_path"],
                },
                findings=[],
                artifacts=[
                    *self._report_artifacts(impl_result.reports),
                    self._evidence_artifact("bitstream", bitstream_result.data["bitstream_path"]),
                    self._evidence_artifact("other", bitstream_result.data["ltx_path"]),
                ],
            ),
        ]
        if program_result is not None:
            evidence_bundles.append(
                self._make_evidence_bundle(
                    domain="ila",
                    producer_task_id=producer_task_id,
                    subject_refs=[bitstream_result.data["bitstream_path"], device_part],
                    summary="Hardware device was programmed and hardware ILA visibility was probed immediately after download.",
                    status="passed" if program_result.metrics.get("hw_ila_count", 0) > 0 else "inconclusive",
                    metrics=dict(program_result.metrics),
                    findings=[],
                    artifacts=[
                        self._evidence_artifact("bitstream", bitstream_result.data["bitstream_path"]),
                        self._evidence_artifact("other", bitstream_result.data["ltx_path"]),
                    ],
                )
            )
        return AdapterOperationResult(
            success=True,
            summary="Minimal Native ILA closure completed successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=program_result.prepared_action if program_result else bitstream_result.prepared_action,
            execution=program_result.execution if program_result else bitstream_result.execution,
            reports=synth_result.reports + impl_result.reports + bitstream_result.reports,
            artifacts=[
                *generated.artifacts,
                *ila_core.artifacts,
                *bitstream_result.artifacts,
            ],
            metrics=dict(bitstream_result.metrics),
            data={
                "project_summary": project_summary.to_dict(),
                "ila_debug": {
                    "spec": resolved_spec.to_dict(),
                    "rtl_path": generated.data["rtl_path"],
                    "manifest_path": generated.data["manifest_path"],
                    "xci_path": ila_core.data["xci_path"],
                    "bitstream_path": bitstream_result.data["bitstream_path"],
                    "ltx_path": bitstream_result.data["ltx_path"],
                    "hw_programming": program_result.data if program_result else None,
                },
                "design_deltas": design_deltas,
                "evidence_bundles": evidence_bundles,
            },
        )

    def execute_ila_debug_minimal(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        spec: IlaDebugMinimalSpec,
        execution_mode: VivadoExecutionMode = VivadoExecutionMode.LAUNCH_GUI,
        workflow_id: str = "wf_unscoped",
        producer_task_id: str = "adapter::execute_ila_debug_minimal",
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        if not spec.hw_server_url.strip():
            return self._validation_failure(
                "HW_SERVER_URL_REQUIRED",
                "ILA debug minimal closure requires a non-empty hardware server URL.",
                normalized_project_path,
            )

        build_result = self.build_native_ila_minimal(
            toolchain,
            project_path=normalized_project_path,
            spec=spec.to_native_spec(),
            execution_mode=execution_mode,
            jobs=max(spec.jobs, 1),
            program_after_build=spec.program_after_build,
            hw_server_url=spec.hw_server_url,
            hw_target_substring=spec.hw_target_substring,
            device_part=spec.device_part,
            workflow_id=workflow_id,
            producer_task_id=producer_task_id,
        )
        if not build_result.success:
            return build_result

        ila_data = dict(build_result.data.get("ila_debug", {})) if isinstance(build_result.data, dict) else {}
        hw_programming = dict(ila_data.get("hw_programming", {})) if isinstance(ila_data.get("hw_programming"), dict) else {}
        hw_ila_names = hw_programming.get("hw_ila_names") if isinstance(hw_programming.get("hw_ila_names"), list) else []
        selected_hw_ila = next((str(item) for item in hw_ila_names if isinstance(item, str) and item), None)

        ila_root = Path(ila_data.get("manifest_path") or normalized_project_path).parent
        metadata_path = normalize_path(ila_root / "ila_debug_metadata.json")
        capture_summary_path = normalize_path(ila_root / "ila_capture_summary.json")
        metadata = {
            "project_path": normalized_project_path,
            "spec": spec.to_dict(),
            "ila_debug": ila_data,
            "hw_programming": hw_programming,
            "selected_hw_ila": selected_hw_ila,
        }
        capture_summary = {
            "status": "ready_for_capture_upload" if selected_hw_ila else "programmed_without_visible_ila",
            "selected_hw_ila": selected_hw_ila,
            "hw_ila_count": hw_programming.get("hw_ila_count", 0),
            "summary": (
                "Hardware ILA is visible after programming; GUI capture context can upload/display captured data."
                if selected_hw_ila
                else "Bitstream programming completed but no hardware ILA was discovered immediately after download."
            ),
            "capture_triggered": False,
            "capture_uploaded": False,
        }
        Path(metadata_path).write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
        Path(capture_summary_path).write_text(json.dumps(capture_summary, indent=2, ensure_ascii=False), encoding="utf-8")

        design_deltas = list(build_result.data.get("design_deltas", [])) if isinstance(build_result.data, dict) else []
        evidence_bundles = list(build_result.data.get("evidence_bundles", [])) if isinstance(build_result.data, dict) else []
        ila_status, ila_findings, ila_classes, ila_subject_refs, ila_metrics = self._classify_ila_evidence(
            project_path=normalized_project_path,
            spec=spec,
            capture_ready=bool(selected_hw_ila),
        )
        evidence_bundles.append(
            self._make_evidence_bundle(
                domain="ila",
                producer_task_id=producer_task_id,
                subject_refs=[normalized_project_path, spec.device_part, *ila_subject_refs],
                summary="ILA hardware debug minimal closure completed with hardware-target selection metadata and capture-readiness summary.",
                status=ila_status,
                metrics={
                    "hw_ila_count": hw_programming.get("hw_ila_count", 0),
                    "capture_ready": bool(selected_hw_ila),
                    "program_after_build": spec.program_after_build,
                    **ila_metrics,
                },
                findings=ila_findings,
                artifacts=[
                    self._evidence_artifact("other", metadata_path),
                    self._evidence_artifact("other", capture_summary_path),
                ],
            )
        )

        return AdapterOperationResult(
            success=True,
            summary="ILA debug minimal closure completed successfully.",
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=build_result.prepared_action,
            execution=build_result.execution,
            reports=list(build_result.reports),
            artifacts=[*list(build_result.artifacts), metadata_path, capture_summary_path],
            metrics={
                **dict(build_result.metrics),
                "hw_ila_count": hw_programming.get("hw_ila_count", 0),
                "capture_ready": bool(selected_hw_ila),
                "ila_evidence_classes": list(ila_classes),
            },
            data={
                "project_summary": build_result.data.get("project_summary"),
                "ila_debug": {
                    **ila_data,
                    "debug_spec": spec.to_dict(),
                    "selected_hw_ila": selected_hw_ila,
                    "metadata_path": metadata_path,
                    "capture_summary_path": capture_summary_path,
                    "capture_summary": capture_summary,
                },
                "design_deltas": design_deltas,
                "evidence_bundles": evidence_bundles,
            },
        )

    def prepare_simulation_interface_draft(self, project_path: str) -> AdapterOperationResult:
        return self._interface_draft_result(
            project_path,
            AdapterInterfaceDraft(
                name="simulation",
                summary="Reserved adapter contract for v2 simulation planning and execution.",
                required_inputs=["project_path", "simulation_top", "testbench_path_or_name"],
                optional_inputs=["mode", "runtime", "signals", "waveform", "assertion_focus"],
                outputs=["log_path", "waveform_path", "summary_json", "probe_signal_snapshot"],
                artifact_root=normalize_path(Path(self.project_parser.get_summary(normalize_path(project_path)).project_dir) / "simulation"),
                notes=[
                    "Current round only freezes the adapter-side input/output shape.",
                    "AI runtime selection and summary rules depend on architecture-thread protocol finalization.",
                ],
                depends_on_architecture_contract=True,
            ),
        )

    def prepare_ila_interface_draft(self, project_path: str) -> AdapterOperationResult:
        return self._interface_draft_result(
            project_path,
            AdapterInterfaceDraft(
                name="ila_debug",
                summary="Reserved adapter contract for v2 ILA insertion, capture, and readback.",
                required_inputs=["project_path", "clock_signal", "probe_signals"],
                optional_inputs=["trigger", "sample_depth", "capture_path", "post_route_only"],
                outputs=["probe_manifest", "capture_csv", "capture_summary_json"],
                artifact_root=normalize_path(Path(self.project_parser.get_summary(normalize_path(project_path)).project_dir) / "ila"),
                notes=[
                    "Current round supports a minimal Native ILA insertion/build/download closure.",
                    "Trigger planning, probe inference, and capture analysis remain architecture-dependent follow-up work.",
                    "Probe selection heuristics depend on architecture and parameter-inference contracts.",
                ],
                depends_on_architecture_contract=True,
            ),
        )

    def prepare_timing_closure_interface_draft(self, project_path: str) -> AdapterOperationResult:
        return self._interface_draft_result(
            project_path,
            AdapterInterfaceDraft(
                name="timing_closure",
                summary="Reserved adapter contract for v2 timing-analysis, constraint-patch, and rerun closure.",
                required_inputs=["project_path", "goal", "constraint_strategy"],
                optional_inputs=["report_scope", "candidate_constraints", "confirm_high_risk_constraints"],
                outputs=["before_reports", "after_reports", "constraint_patch_path", "comparison_json"],
                artifact_root=normalize_path(Path(self.project_parser.get_summary(normalize_path(project_path)).project_dir) / "timing_closure"),
                notes=[
                    "Current round only provides the stable adapter-side draft.",
                    "High-risk constraint confirmation semantics must follow architecture-thread decisions.",
                ],
                depends_on_architecture_contract=True,
            ),
        )

    def describe_reserved_v2_interfaces(self, project_path: str) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        sim = self.prepare_simulation_interface_draft(normalized_project_path)
        if not sim.success:
            return sim
        ila = self.prepare_ila_interface_draft(normalized_project_path)
        if not ila.success:
            return ila
        timing = self.prepare_timing_closure_interface_draft(normalized_project_path)
        if not timing.success:
            return timing
        return AdapterOperationResult(
            success=True,
            summary="Reserved v2 interfaces described successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            data={
                "simulation": sim.data,
                "ila_debug": ila.data,
                "timing_closure": timing.data,
            },
        )

    def _snapshot_report_set(self, reports: list[str], destination_dir: Path) -> dict[str, str]:
        destination_dir.mkdir(parents=True, exist_ok=True)
        snapshots: dict[str, str] = {}
        for report_path in reports:
            source = Path(report_path)
            if not source.exists():
                continue
            destination = destination_dir / source.name
            destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
            if source.name == "timing_summary.rpt":
                snapshots["timing_summary"] = normalize_path(destination)
            elif source.name == "utilization_summary.rpt":
                snapshots["utilization_summary"] = normalize_path(destination)
            elif source.name == "runme.log":
                snapshots["run_log"] = normalize_path(destination)
        return snapshots

    def _metric_delta(self, before: float | int | None, after: float | int | None) -> float | int | None:
        if before is None or after is None:
            return None
        return after - before

    def _timing_improved(self, before: object, after: object) -> bool:
        before_wns = getattr(before, "wns", None)
        after_wns = getattr(after, "wns", None)
        before_tns = getattr(before, "tns", None)
        after_tns = getattr(after, "tns", None)
        before_violations = getattr(before, "setup_violations", None)
        after_violations = getattr(after, "setup_violations", None)
        improved_wns = before_wns is not None and after_wns is not None and after_wns >= before_wns
        improved_tns = before_tns is not None and after_tns is not None and after_tns >= before_tns
        improved_violations = (
            before_violations is not None
            and after_violations is not None
            and after_violations <= before_violations
        )
        return improved_wns and improved_tns and improved_violations

    def _sanitize_name(self, value: str) -> str:
        sanitized = "".join(ch if ch.isalnum() or ch in {"_", "-"} else "_" for ch in value.strip())
        return sanitized or "timing_closure"

    def _operate_on_block_design(
        self,
        toolchain: DetectedToolchain,
        *,
        project_path: str,
        bd_name: str,
        operation: str,
        tcl_body: str,
        summary: str,
        execution_mode: VivadoExecutionMode,
        data: dict[str, object] | None = None,
    ) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        bd_path = self._block_design_path(normalized_project_path, bd_name)
        if not Path(bd_path).exists():
            return self._validation_failure("BLOCK_DESIGN_NOT_FOUND", "Block Design file does not exist.", bd_path)

        result = self._execute_operation(
            toolchain=toolchain,
            operation=operation,
            project_path=normalized_project_path,
            script_text=self._ensure_block_design_open_clause(normalized_project_path, bd_name) + tcl_body,
            execution_mode=execution_mode,
            failed_stage=TaskStage.TOOL_EXECUTION,
            context={"project_path": normalized_project_path, "bd_name": bd_name, "bd_path": bd_path},
        )
        if not result.success:
            return result
        payload = {"bd_name": bd_name, "bd_path": bd_path}
        if data:
            payload.update(data)
        return AdapterOperationResult(
            success=True,
            summary=summary,
            project_path=normalized_project_path,
            execution_mode=execution_mode,
            prepared_action=result.prepared_action,
            execution=result.execution,
            data=payload,
        )

    def _interface_draft_result(self, project_path: str, draft: AdapterInterfaceDraft) -> AdapterOperationResult:
        normalized_project_path = normalize_path(project_path)
        return AdapterOperationResult(
            success=True,
            summary=f"{draft.name} adapter draft prepared successfully.",
            project_path=normalized_project_path,
            execution_mode=VivadoExecutionMode.LAUNCH_GUI,
            data=draft.to_dict(),
        )

    def _custom_ip_root(self, project_path: str, ip_name: str) -> str:
        project = self.project_parser.get_summary(normalize_path(project_path))
        return normalize_path(Path(project.project_dir) / "custom_ip" / ip_name)

    def _ila_root(self, project_path: str, top_name: str) -> str:
        project = self.project_parser.get_summary(normalize_path(project_path))
        return normalize_path(Path(project.project_dir) / "ila" / top_name)

    def _ila_ip_path(self, project_path: str, ila_core_name: str) -> str:
        project = self.project_parser.get_summary(normalize_path(project_path))
        return normalize_path(
            Path(project.project_dir)
            / f"{project.project_name}.srcs"
            / "sources_1"
            / "ip"
            / ila_core_name
            / f"{ila_core_name}.xci"
        )

    def _block_design_path(self, project_path: str, bd_name: str) -> str:
        project = self.project_parser.get_summary(normalize_path(project_path))
        return normalize_path(Path(project.project_dir) / f"{project.project_name}.srcs" / "sources_1" / "bd" / bd_name / f"{bd_name}.bd")

    def _block_design_wrapper_path(self, project_path: str, bd_name: str) -> str:
        project = self.project_parser.get_summary(normalize_path(project_path))
        return normalize_path(
            Path(project.project_dir) / f"{project.project_name}.gen" / "sources_1" / "bd" / bd_name / "hdl" / f"{bd_name}_wrapper.v"
        )

    def _ensure_block_design_open_clause(self, project_path: str, bd_name: str) -> str:
        bd_path = self._block_design_path(project_path, bd_name)
        return self._ensure_project_open_clause(project_path) + f"open_bd_design [get_files {{{bd_path}}}]\n"

    def _language_suffix(self, language: str) -> str:
        return ".sv" if language == "systemverilog" else ".v"

    def _render_native_ila_demo_rtl(self, spec: NativeIlaMinimalSpec) -> str:
        counter_width = spec.counter_width
        return (
            f"module {spec.top_name};\n"
            "  wire cfgmclk;\n"
            "  wire eos;\n"
            f"  reg [{counter_width - 1}:0] counter_value = {counter_width}'d0;\n\n"
            "  STARTUPE2 startup_inst (\n"
            "    .CFGCLK(),\n"
            "    .CFGMCLK(cfgmclk),\n"
            "    .EOS(eos),\n"
            "    .PREQ(),\n"
            "    .CLK(1'b0),\n"
            "    .GSR(1'b0),\n"
            "    .GTS(1'b0),\n"
            "    .KEYCLEARB(1'b1),\n"
            "    .PACK(1'b0),\n"
            "    .USRCCLKO(1'b0),\n"
            "    .USRCCLKTS(1'b1),\n"
            "    .USRDONEO(1'b1),\n"
            "    .USRDONETS(1'b1)\n"
            "  );\n\n"
            "  always @(posedge cfgmclk) begin\n"
            "    if (!eos) begin\n"
            f"      counter_value <= {counter_width}'d0;\n"
            "    end else begin\n"
            "      counter_value <= counter_value + 1'b1;\n"
            "    end\n"
            "  end\n\n"
            f"  {spec.ila_core_name} {spec.ila_instance_name} (\n"
            "    .clk(cfgmclk),\n"
            "    .probe0(counter_value)\n"
            "  );\n"
            "endmodule\n"
        )

    def _normalized_parameters(self, spec: CustomIpDesignSpec) -> list[CustomIpParameterSpec]:
        return list(spec.parameters)

    def _normalized_ports(self, spec: CustomIpDesignSpec) -> list[CustomIpPortSpec]:
        ports = list(spec.ports)
        existing = {item.name for item in ports}
        if spec.include_clock and spec.clock_name not in existing:
            ports.insert(0, CustomIpPortSpec(name=spec.clock_name, direction="input", kind="wire", description="Auto-added clock"))
            existing.add(spec.clock_name)
        if spec.include_reset and spec.reset_name not in existing:
            insert_at = 1 if spec.include_clock else 0
            ports.insert(
                insert_at,
                CustomIpPortSpec(name=spec.reset_name, direction="input", kind="wire", description="Auto-added reset"),
            )
        return ports

    def _render_custom_ip_rtl(self, spec: CustomIpDesignSpec) -> str:
        parameters = self._normalized_parameters(spec)
        ports = self._normalized_ports(spec)
        parameter_clause = ""
        if parameters:
            rendered = [self._render_parameter(item, spec.language) for item in parameters]
            parameter_clause = " #(\n" + ",\n".join(f"    {item}" for item in rendered) + "\n)"

        port_lines = [self._render_port(item, spec.language) for item in ports]
        body_lines = list(spec.body_lines)
        if not body_lines:
            body_lines = ["// TODO: implement logic"]
        rendered_body = "\n".join(f"    {line}" if line else "" for line in body_lines)
        return (
            f"module {spec.module_name}{parameter_clause} (\n"
            + ",\n".join(f"    {line}" for line in port_lines)
            + "\n);\n\n"
            + rendered_body
            + "\nendmodule\n"
        )

    def _render_parameter(self, parameter: CustomIpParameterSpec, language: str) -> str:
        if language == "systemverilog" and parameter.data_type:
            return f"parameter {parameter.data_type} {parameter.name} = {parameter.default}"
        return f"parameter {parameter.name} = {parameter.default}"

    def _render_port(self, port: CustomIpPortSpec, language: str) -> str:
        width = f" [{port.width_expr}-1:0]" if port.width_expr else ""
        signed = " signed" if port.signed else ""
        kind = port.kind
        if language == "verilog" and kind == "logic":
            kind = "wire"
        return f"{port.direction} {kind}{signed}{width} {port.name}"

    def _block_design_property_clause(self, spec: BlockDesignIpSpec) -> str:
        if not spec.properties:
            return ""
        assignments = " ".join(f"CONFIG.{key} {{{value}}}" for key, value in sorted(spec.properties.items()))
        return f"set_property -dict [list {assignments}] [get_bd_cells {{{spec.instance_name}}}]\n"

    def _make_design_delta(
        self,
        *,
        workflow_id: str,
        target_domain: str,
        change_type: str,
        affected_objects: list[tuple[str, str]],
        summary: str,
        mode: str,
        risk_level: str,
        source_ref: str,
        producer_task_id: str,
        before: dict[str, object] | None = None,
        after: dict[str, object] | None = None,
        operations: list[str] | None = None,
        reference: str | None = None,
    ) -> dict[str, object]:
        change_representation: dict[str, object] = {
            "mode": mode,
            "summary": summary,
        }
        if before is not None:
            change_representation["before"] = before
        if after is not None:
            change_representation["after"] = after
        if operations:
            change_representation["operations"] = operations
        if reference:
            change_representation["reference"] = reference
        produced_at = self._utc_now()
        return {
            "delta_id": f"delta_{uuid4().hex[:12]}",
            "workflow_id": workflow_id,
            "target_domain": target_domain,
            "change_type": change_type,
            "affected_objects": [
                {"object_type": object_type, "object_ref": object_ref} for object_type, object_ref in affected_objects
            ],
            "change_representation": change_representation,
            "risk_level": risk_level,
            "audit": {
                "source_type": "ai_applied",
                "source_ref": source_ref,
                "produced_by_task_id": producer_task_id,
                "produced_at": produced_at,
            },
        }

    def _make_evidence_bundle(
        self,
        *,
        domain: str,
        producer_task_id: str,
        subject_refs: list[str],
        summary: str,
        status: str,
        metrics: dict[str, object],
        findings: list[dict[str, object]],
        artifacts: list[dict[str, str]],
    ) -> dict[str, object]:
        return {
            "evidence_id": f"evidence_{uuid4().hex[:12]}",
            "domain": domain,
            "producer_task_id": producer_task_id,
            "subject_refs": subject_refs,
            "summary": summary,
            "status": status,
            "metrics": metrics,
            "findings": findings,
            "artifacts": artifacts,
            "captured_at": self._utc_now(),
        }

    def _evidence_finding(
        self,
        *,
        category: str,
        message: str,
        objects: list[str],
        severity: str = "info",
    ) -> dict[str, object]:
        return {
            "id": f"finding_{uuid4().hex[:12]}",
            "severity": severity,
            "category": category,
            "message": message,
            "objects": objects,
        }

    def _evidence_artifact(self, kind: str, path: str) -> dict[str, str]:
        return {
            "kind": kind,
            "path": normalize_path(path),
        }

    def _report_artifacts(self, report_paths: list[str]) -> list[dict[str, str]]:
        artifacts: list[dict[str, str]] = []
        for path in report_paths:
            kind = "log" if Path(path).name.endswith(".log") else "report"
            artifacts.append(self._evidence_artifact(kind, path))
        return artifacts

    def _classify_simulation_evidence(
        self,
        *,
        project_path: str,
        spec: SimulationMinimalSpec,
    ) -> tuple[str, list[dict[str, object]], list[str]]:
        focus_tokens = {
            str(item).strip().lower()
            for item in spec.assertion_focus
            if isinstance(item, str) and str(item).strip()
        }
        status = "passed"
        classes: list[str] = []
        findings: list[dict[str, object]] = []

        timing_like_tokens = {"timing_suspect", "timing", "cdc", "throughput", "latency", "handshake_stall"}
        functional_bug_tokens = {"functional_bug", "algorithmic_error", "logic_bug", "semantic_bug"}
        failed_tokens = {"functional_fail_reproducible", "reproducible_fail", "failed_reproducible"}
        hardware_corroboration_tokens = {
            "hardware_corroboration_needed",
            "runtime_only_symptom",
            "board_only_confirmation",
            "hardware_probe_needed",
            "probe_needed",
        }

        timing_like = bool(focus_tokens & timing_like_tokens)
        functional_bug = bool(focus_tokens & functional_bug_tokens)
        hardware_corroboration = bool(focus_tokens & hardware_corroboration_tokens)
        reproducible_fail = bool(focus_tokens & failed_tokens) or functional_bug

        if timing_like:
            classes.append("timing_suspect")
            findings.append(
                self._evidence_finding(
                    category="timing_suspect",
                    message="Simulation assertion focus indicates a timing, CDC, latency, or throughput suspect condition.",
                    objects=[project_path, spec.simulation_top, spec.testbench_path_or_name],
                    severity="warning",
                )
            )
        if hardware_corroboration:
            categories = []
            if "runtime_only_symptom" in focus_tokens:
                categories.append("runtime_only_symptom")
            categories.append("hardware_corroboration_needed")
            for category in dict.fromkeys(categories):
                findings.append(
                    self._evidence_finding(
                        category=category,
                        message=(
                            "Simulation assertion focus indicates the issue likely needs hardware corroboration, "
                            "runtime-only observability, or board-level probe confirmation."
                        ),
                        objects=[project_path, spec.simulation_top, spec.testbench_path_or_name],
                        severity="warning",
                    )
                )
                classes.append(category)
        if functional_bug:
            classes.append("functional_bug")
            findings.append(
                self._evidence_finding(
                    category="functional_bug",
                    message="Simulation assertion focus indicates a reproducible functional defect rather than a clean pass.",
                    objects=[project_path, spec.simulation_top, spec.testbench_path_or_name],
                    severity="error",
                )
            )
        if reproducible_fail:
            status = "failed"
            classes.append("functional_fail_reproducible")
        elif not timing_like:
            classes.append("functional_pass")
        return status, findings, classes

    def _build_simulation_to_ila_debug_payload(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        simulation_status: str,
        simulation_findings: list[dict[str, object]],
        simulation_classes: list[str],
    ) -> dict[str, object]:
        candidates, generation = self._generate_simulation_to_ila_candidates(
            project=project,
            spec=spec,
            simulation_status=simulation_status,
            simulation_findings=simulation_findings,
            simulation_classes=simulation_classes,
        )
        return {
            "enabled": bool(candidates),
            "ila_debug_candidates": [item.to_dict() for item in candidates],
            "candidate_generation": generation,
        }

    def _generate_simulation_to_ila_candidates(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        simulation_status: str,
        simulation_findings: list[dict[str, object]],
        simulation_classes: list[str],
    ) -> tuple[list[SimulationToIlaReplayCandidateSpec], dict[str, object]]:
        finding_categories = {
            str(item.get("category")).strip()
            for item in simulation_findings
            if isinstance(item, dict) and str(item.get("category", "")).strip()
        }
        trigger_kinds: list[str] = []
        if "functional_fail_reproducible" in simulation_classes:
            trigger_kinds.append("simulation.functional_fail_reproducible")
        if "timing_suspect" in simulation_classes:
            trigger_kinds.append("simulation.timing_suspect")

        generation: dict[str, object] = {
            "status": "not_applicable",
            "simulation_status": simulation_status,
            "supported_trigger_kinds": trigger_kinds,
            "required_finding_categories": ["hardware_corroboration_needed", "runtime_only_symptom"],
            "symptom_source": None,
            "generated_candidate_count": 0,
            "manual_input_gaps": [],
            "notes": [],
        }
        if not trigger_kinds:
            generation["notes"] = [
                "Simulation did not emit a timing-suspect or reproducible-fail trigger that can drive ILA follow-up."
            ]
            return [], generation
        if not ({"hardware_corroboration_needed", "runtime_only_symptom"} & finding_categories):
            generation["notes"] = [
                "Simulation emitted a trigger kind but no hardware-corroboration findings, so no ILA candidate was inferred."
            ]
            return [], generation

        symptom_signals, symptom_source = self._infer_simulation_symptom_signals(spec)
        generation["symptom_source"] = symptom_source
        generation["symptom_signal_count"] = len(symptom_signals)
        if not symptom_signals:
            generation["status"] = "needs_user_input"
            generation["manual_input_gaps"] = ["probe_mapping", "runtime_symptom_summary"]
            generation["notes"] = [
                "No stable symptom signal or symptom label could be inferred from simulation signals/assertion focus."
            ]
            return [], generation

        probe_mapping = [
            f"{signal_name}->{self._default_ila_instance_name()}/probe{index}"
            for index, signal_name in enumerate(symptom_signals[:4])
        ]
        device_part = self._infer_device_part(project.part)
        if not device_part:
            generation["manual_input_gaps"] = ["hw_target_substring"]
            generation["notes"] = [
                "Project part could not be normalized into a stable hardware target substring; hardware context still may need user input."
            ]
        runtime_symptom_summary = self._build_runtime_symptom_summary(
            spec=spec,
            trigger_kinds=trigger_kinds,
            symptom_signals=symptom_signals,
            symptom_source=symptom_source,
        )
        candidate = SimulationToIlaReplayCandidateSpec(
            candidate_id=f"sim_to_ila_{self._sanitize_candidate_token(spec.simulation_top)}",
            simulation_top=spec.simulation_top,
            testbench_path_or_name=spec.testbench_path_or_name,
            runtime_symptom_summary=runtime_symptom_summary,
            probe_mapping=probe_mapping,
            supported_trigger_kinds=trigger_kinds,
            summary=self._build_simulation_to_ila_candidate_summary(trigger_kinds, symptom_signals),
            hw_target_substring=device_part,
            device_part=device_part,
            symptom_signals=symptom_signals,
            generation_notes=self._build_simulation_to_ila_generation_notes(
                symptom_source=symptom_source,
                device_part=device_part,
            ),
        )
        generation["status"] = "generated"
        generation["generated_candidate_count"] = 1
        generation["notes"] = list(candidate.generation_notes)
        return [candidate], generation

    def _infer_simulation_symptom_signals(self, spec: SimulationMinimalSpec) -> tuple[list[str], str]:
        signal_candidates = self._normalized_simulation_signal_labels(spec.signals)
        if signal_candidates:
            return signal_candidates, "signals"

        derived_labels = self._derived_assertion_focus_labels(spec.assertion_focus)
        if derived_labels:
            return derived_labels, "assertion_focus"
        return [], "none"

    def _normalized_simulation_signal_labels(self, signals: list[str]) -> list[str]:
        normalized: list[tuple[int, int, str]] = []
        for index, raw_signal in enumerate(signals):
            if not isinstance(raw_signal, str):
                continue
            raw_value = raw_signal.strip()
            if not raw_value:
                continue
            label = self._sanitize_candidate_token(Path(raw_value.replace("\\", "/")).name or raw_value)
            if not label:
                continue
            if label in {"clk", "clock", "rst", "reset", "rst_n", "aresetn", "aclk"}:
                continue
            normalized.append((self._score_symptom_label(label), index, label))
        normalized.sort(key=lambda item: (-item[0], item[1], item[2]))
        ordered = [label for _, _, label in normalized]
        deduped = list(dict.fromkeys(ordered))
        return deduped[:4]

    def _derived_assertion_focus_labels(self, assertion_focus: list[str]) -> list[str]:
        focus_map = {
            "timing_suspect": "timing_suspect_window",
            "handshake_stall": "handshake_stall_window",
            "latency": "latency_window",
            "throughput": "throughput_window",
            "cdc": "cdc_window",
            "functional_fail_reproducible": "reproducible_failure_window",
            "reproducible_fail": "reproducible_failure_window",
            "failed_reproducible": "reproducible_failure_window",
            "board_only_confirmation": "board_only_window",
            "runtime_only_symptom": "runtime_only_window",
        }
        labels: list[str] = []
        for raw_token in assertion_focus:
            if not isinstance(raw_token, str):
                continue
            token = raw_token.strip().lower()
            if not token:
                continue
            label = focus_map.get(token)
            if label is None and token in {
                "functional_bug",
                "hardware_corroboration_needed",
                "probe_needed",
                "hardware_probe_needed",
            }:
                continue
            if label is None:
                label = self._sanitize_candidate_token(token)
            if label:
                labels.append(label)
        return list(dict.fromkeys(labels))[:4]

    def _build_runtime_symptom_summary(
        self,
        *,
        spec: SimulationMinimalSpec,
        trigger_kinds: list[str],
        symptom_signals: list[str],
        symptom_source: str,
    ) -> str:
        if "simulation.timing_suspect" in trigger_kinds:
            symptom_kind = "timing-like runtime symptom"
        else:
            symptom_kind = "reproducible failing behavior"
        symptom_text = ", ".join(symptom_signals[:3])
        source_phrase = "captured from simulation signals" if symptom_source == "signals" else "derived from assertion focus"
        return (
            f"Corroborate the {symptom_kind} from {spec.simulation_top} on hardware. "
            f"Prioritize {symptom_text}. Candidate was {source_phrase} in {spec.testbench_path_or_name}."
        )

    def _build_simulation_to_ila_candidate_summary(self, trigger_kinds: list[str], symptom_signals: list[str]) -> str:
        if "simulation.timing_suspect" in trigger_kinds:
            prefix = "Observe the timing-like symptom on hardware"
        else:
            prefix = "Observe the reproducible failure symptom on hardware"
        return f"{prefix} using ILA probes for {', '.join(symptom_signals[:2])}."

    def _build_simulation_to_ila_generation_notes(self, *, symptom_source: str, device_part: str | None) -> list[str]:
        notes = []
        if symptom_source == "signals":
            notes.append("Probe mapping was inferred directly from simulation signal names.")
        elif symptom_source == "assertion_focus":
            notes.append("Probe mapping was inferred from assertion-focus symptom labels because no simulation signals were supplied.")
        if device_part:
            notes.append(f"Hardware target substring was inferred from project part as {device_part}.")
        return notes

    def _build_simulation_coverage_context(
        self,
        *,
        workflow_id: str,
        project,
        spec: SimulationMinimalSpec,
        simulation_status: str,
        simulation_classes: list[str],
        summary_json: str,
        waveform_path: str | None,
        log_path: str,
    ) -> dict[str, object]:
        sim_token = self._sanitize_candidate_token(spec.simulation_top) or "simulation"
        workflow_token = self._sanitize_candidate_token(workflow_id) or "workflow"
        timestamp = self._utc_now()
        coverage_scope_context = self._infer_simulation_coverage_scope_context(project=project, spec=spec)
        coverage_scope = str(coverage_scope_context["coverage_scope"])
        supported_scopes = list(coverage_scope_context["supported_scopes"])
        target_object_refs = self._infer_simulation_target_object_refs(
            project=project,
            spec=spec,
            scope_context=coverage_scope_context,
        )
        expected_behavior_refs = self._derive_expected_behavior_refs(
            project=project,
            spec=spec,
            scope_context=coverage_scope_context,
        )
        stimulus_mapping_refs = self._derive_stimulus_mapping_refs(
            project=project,
            spec=spec,
            scope_context=coverage_scope_context,
        )
        expected_behavior_ref = expected_behavior_refs[0]
        stimulus_mapping_ref = stimulus_mapping_refs[0]
        proof_strength = self._infer_coverage_proof_strength(spec=spec, scope_context=coverage_scope_context)
        proof_gaps = self._infer_coverage_proof_gaps(
            project=project,
            spec=spec,
            coverage_scope=coverage_scope,
            scope_context=coverage_scope_context,
        )
        policy_risk_level = self._infer_post_design_policy_risk_level(
            coverage_scope=coverage_scope,
            proof_strength=proof_strength,
        )
        oracle_hints = self._build_oracle_hints(
            project=project,
            spec=spec,
            coverage_scope=coverage_scope,
            expected_behavior_refs=expected_behavior_refs,
            scope_context=coverage_scope_context,
        )
        stimulus_hints = self._build_stimulus_hints(
            project=project,
            spec=spec,
            coverage_scope=coverage_scope,
            stimulus_mapping_refs=stimulus_mapping_refs,
            scope_context=coverage_scope_context,
        )
        coverage_gap_analysis = self._build_coverage_gap_analysis(
            coverage_scope=coverage_scope,
            proof_strength=proof_strength,
            proof_gaps=proof_gaps,
            block_design_refs=list(coverage_scope_context["block_design_refs"]),
            functional_surface_refs=list(coverage_scope_context["functional_surface_refs"]),
            interface_surface_refs=list(coverage_scope_context["interface_surface_refs"]),
            interface_path_refs=list(coverage_scope_context["interface_path_refs"]),
            bd_topology_refs=list(coverage_scope_context["bd_topology_refs"]),
        )
        target_alignment_hints = self._build_target_alignment_hints(
            block_design_refs=list(coverage_scope_context["block_design_refs"]),
            functional_surface_refs=list(coverage_scope_context["functional_surface_refs"]),
            interface_surface_refs=list(coverage_scope_context["interface_surface_refs"]),
            interface_path_refs=list(coverage_scope_context["interface_path_refs"]),
            bd_topology_refs=list(coverage_scope_context["bd_topology_refs"]),
            target_object_refs=target_object_refs,
        )
        oracle_contract_validation = self._build_contract_validation(
            workflow_id=workflow_id,
            project=project,
            spec=spec,
            contract_kind="oracle",
            contract_ref=expected_behavior_ref,
            contract_ref_family=expected_behavior_refs,
            coverage_scope=coverage_scope,
            scope_context=coverage_scope_context,
        )
        stimulus_contract_validation = self._build_contract_validation(
            workflow_id=workflow_id,
            project=project,
            spec=spec,
            contract_kind="stimulus",
            contract_ref=stimulus_mapping_ref,
            contract_ref_family=stimulus_mapping_refs,
            coverage_scope=coverage_scope,
            scope_context=coverage_scope_context,
        )
        oracle_referent = self._build_authored_content_referent(
            workflow_id=workflow_id,
            spec=spec,
            contract_validation=oracle_contract_validation,
            scope_context=coverage_scope_context,
        )
        oracle_contract_validation = ContractValidationSpec(
            **{
                **oracle_contract_validation.to_dict(),
                "referent_ref": oracle_referent.referent_ref,
            }
        )
        stimulus_referent = self._build_authored_content_referent(
            workflow_id=workflow_id,
            spec=spec,
            contract_validation=stimulus_contract_validation,
            scope_context=coverage_scope_context,
        )
        stimulus_contract_validation = ContractValidationSpec(
            **{
                **stimulus_contract_validation.to_dict(),
                "referent_ref": stimulus_referent.referent_ref,
            }
        )
        proof_gaps = self._merge_contract_validation_gaps(
            proof_gaps,
            contract_validations=[oracle_contract_validation, stimulus_contract_validation],
        )
        coverage_gap_analysis = self._merge_contract_validation_gap_analysis(
            coverage_gap_analysis,
            contract_validations=[oracle_contract_validation, stimulus_contract_validation],
        )
        proof_gaps = self._merge_authored_content_referent_gaps(
            proof_gaps,
            referents=[oracle_referent, stimulus_referent],
        )
        coverage_gap_analysis = self._merge_authored_content_referent_gap_analysis(
            coverage_gap_analysis,
            referents=[oracle_referent, stimulus_referent],
        )

        simulation_context_inventory = SimulationContextInventorySpec(
            inventory_id=f"sim_ctx_{sim_token}_{workflow_token}",
            workflow_id=workflow_id,
            sim_top_ref=spec.simulation_top,
            testbench_refs=[spec.testbench_path_or_name],
            default_testbench_ref=spec.testbench_path_or_name,
            expected_behavior_refs=expected_behavior_refs,
            stimulus_mapping_refs=stimulus_mapping_refs,
            runtime=spec.runtime,
            mode=spec.mode,
            waveform=spec.waveform,
            signals=list(spec.signals),
            assertion_focus=list(spec.assertion_focus),
            updated_at=timestamp,
        )
        coverage_inventory = CoverageInventorySpec(
            inventory_id=f"coverage_inventory_{sim_token}_{workflow_token}",
            workflow_id=workflow_id,
            sim_top_ref=spec.simulation_top,
            testbench_refs=[spec.testbench_path_or_name],
            default_testbench_ref=spec.testbench_path_or_name,
            expected_behavior_refs=expected_behavior_refs,
            stimulus_mapping_refs=stimulus_mapping_refs,
            supported_scopes=supported_scopes,
            block_design_refs=list(coverage_scope_context["block_design_refs"]),
            functional_surface_refs=list(coverage_scope_context["functional_surface_refs"]),
            interface_surface_refs=list(coverage_scope_context["interface_surface_refs"]),
            interface_path_refs=list(coverage_scope_context["interface_path_refs"]),
            bd_topology_refs=list(coverage_scope_context["bd_topology_refs"]),
            updated_at=timestamp,
        )
        coverage_proof = CoverageProofSpec(
            coverage_proof_id=f"coverage_proof_{sim_token}_{workflow_token}",
            workflow_id=workflow_id,
            target_domain="simulation",
            target_object_refs=target_object_refs,
            coverage_scope=coverage_scope,
            testbench_ref=spec.testbench_path_or_name,
            sim_top_ref=spec.simulation_top,
            expected_behavior_ref=expected_behavior_ref,
            stimulus_mapping_ref=stimulus_mapping_ref,
            proof_source="adapter_reported",
            proof_strength=proof_strength,
            gaps=proof_gaps,
            gap_codes=list(coverage_gap_analysis["gap_codes"]),
            gap_families=list(coverage_gap_analysis["gap_families"]),
            block_design_refs=list(coverage_scope_context["block_design_refs"]),
            functional_surface_refs=list(coverage_scope_context["functional_surface_refs"]),
            interface_surface_refs=list(coverage_scope_context["interface_surface_refs"]),
            interface_path_refs=list(coverage_scope_context["interface_path_refs"]),
            bd_topology_refs=list(coverage_scope_context["bd_topology_refs"]),
            alignment_strategy=str(target_alignment_hints["alignment_strategy"]),
            alignment_confidence=str(target_alignment_hints["mapping_quality"]),
            oracle_contract_validation_ref=oracle_contract_validation.validation_ref,
            stimulus_contract_validation_ref=stimulus_contract_validation.validation_ref,
            validated_at=timestamp,
        )
        post_design_functional_policy = {
            "policy_id": f"policy_post_design_sim_{sim_token}_{workflow_token}",
            "translation_mode": "rerun_existing_test",
            "writes_user_assets": False,
            "overrides_existing_test_assets": False,
            "risk_level": policy_risk_level,
            "summary": (
                "Adapter-generated reuse-only post-design functional revalidation policy "
                f"for {spec.simulation_top} with {coverage_scope} coverage."
            ),
        }
        last_post_design_simulation = {
            "simulation_ref": f"post_sim_{sim_token}_{workflow_token}",
            "workflow_id": workflow_id,
            "simulation_top": spec.simulation_top,
            "sim_top_ref": spec.simulation_top,
            "used_testbench_ref": spec.testbench_path_or_name,
            "testbench_ref": spec.testbench_path_or_name,
            "expected_behavior_ref": expected_behavior_ref,
            "stimulus_mapping_ref": stimulus_mapping_ref,
            "coverage_scope": coverage_scope,
            "coverage_assessment_ref": coverage_proof.coverage_proof_id,
            "status": simulation_status,
            "classification": list(simulation_classes),
            "summary_json": summary_json,
            "waveform_path": waveform_path,
            "log_path": log_path,
            "validated_at": timestamp,
        }
        design_block_design_to_run_simulation = self._build_design_block_design_to_run_simulation_payload(
            workflow_id=workflow_id,
            spec=spec,
            coverage_scope=coverage_scope,
            proof_strength=proof_strength,
            proof_source=coverage_proof.proof_source,
            expected_behavior_refs=expected_behavior_refs,
            stimulus_mapping_refs=stimulus_mapping_refs,
            coverage_gap_analysis=coverage_gap_analysis,
            target_alignment_hints=target_alignment_hints,
            target_object_refs=target_object_refs,
            block_design_refs=list(coverage_scope_context["block_design_refs"]),
            functional_surface_refs=list(coverage_scope_context["functional_surface_refs"]),
            interface_surface_refs=list(coverage_scope_context["interface_surface_refs"]),
            interface_path_refs=list(coverage_scope_context["interface_path_refs"]),
            bd_topology_refs=list(coverage_scope_context["bd_topology_refs"]),
            simulation_context_inventory_ref=simulation_context_inventory.inventory_id,
            coverage_inventory_ref=coverage_inventory.inventory_id,
            coverage_proof_refs=[coverage_proof.coverage_proof_id],
            last_post_design_simulation_ref=last_post_design_simulation["simulation_ref"],
            post_design_functional_policy_ref=post_design_functional_policy["policy_id"],
            oracle_hints=oracle_hints,
            stimulus_hints=stimulus_hints,
        )
        return {
            "simulation_context_inventory_ref": simulation_context_inventory.inventory_id,
            "coverage_inventory_ref": coverage_inventory.inventory_id,
            "coverage_proof_refs": [coverage_proof.coverage_proof_id],
            "last_post_design_simulation_ref": last_post_design_simulation["simulation_ref"],
            "post_design_functional_policy_ref": post_design_functional_policy["policy_id"],
            "sim_top_ref": spec.simulation_top,
            "testbench_ref": spec.testbench_path_or_name,
            "used_testbench_ref": spec.testbench_path_or_name,
            "expected_behavior_ref": expected_behavior_ref,
            "stimulus_mapping_ref": stimulus_mapping_ref,
            "coverage_scope": coverage_scope,
            "coverage_assessment_ref": coverage_proof.coverage_proof_id,
            "oracle_contract_validation_ref": oracle_contract_validation.validation_ref,
            "stimulus_contract_validation_ref": stimulus_contract_validation.validation_ref,
            "oracle_referent_ref": oracle_referent.referent_ref,
            "stimulus_referent_ref": stimulus_referent.referent_ref,
            "block_design_refs": list(coverage_scope_context["block_design_refs"]),
            "interface_surface_refs": list(coverage_scope_context["interface_surface_refs"]),
            "functional_surface_refs": list(coverage_scope_context["functional_surface_refs"]),
            "interface_path_refs": list(coverage_scope_context["interface_path_refs"]),
            "bd_topology_refs": list(coverage_scope_context["bd_topology_refs"]),
            "system_scope_notes": list(coverage_scope_context["notes"]),
            "oracle_hints": oracle_hints,
            "stimulus_hints": stimulus_hints,
            "coverage_gap_analysis": coverage_gap_analysis,
            "target_alignment_hints": target_alignment_hints,
            "design_block_design_to_run_simulation": design_block_design_to_run_simulation,
            "coverage_source_priority": [
                "simulation_context_inventory_ref",
                "coverage_inventory_ref",
                "coverage_proof_refs",
                "last_post_design_simulation_ref",
                "post_design_functional_policy_ref",
            ],
            "contract_validation_refs": [
                oracle_contract_validation.validation_ref,
                stimulus_contract_validation.validation_ref,
            ],
            "referent_refs": [
                oracle_referent.referent_ref,
                stimulus_referent.referent_ref,
            ],
            "simulation_context_inventory": simulation_context_inventory.to_dict(),
            "coverage_inventory": coverage_inventory.to_dict(),
            "coverage_proofs": [coverage_proof.to_dict()],
            "contract_validations": [
                oracle_contract_validation.to_dict(),
                stimulus_contract_validation.to_dict(),
            ],
            "authored_content_referents": [
                oracle_referent.to_dict(),
                stimulus_referent.to_dict(),
            ],
            "post_design_functional_policy": post_design_functional_policy,
            "last_post_design_simulation": last_post_design_simulation,
            "simulation_context_inventories_by_ref": {
                simulation_context_inventory.inventory_id: simulation_context_inventory.to_dict()
            },
            "coverage_inventories_by_ref": {coverage_inventory.inventory_id: coverage_inventory.to_dict()},
            "coverage_proofs_by_ref": {coverage_proof.coverage_proof_id: coverage_proof.to_dict()},
            "contract_validations_by_ref": {
                oracle_contract_validation.validation_ref: oracle_contract_validation.to_dict(),
                stimulus_contract_validation.validation_ref: stimulus_contract_validation.to_dict(),
            },
            "authored_content_referents_by_ref": {
                oracle_referent.referent_ref: oracle_referent.to_dict(),
                stimulus_referent.referent_ref: stimulus_referent.to_dict(),
            },
            "post_design_functional_policies_by_ref": {
                post_design_functional_policy["policy_id"]: post_design_functional_policy
            },
            "post_design_simulations_by_ref": {
                last_post_design_simulation["simulation_ref"]: last_post_design_simulation
            },
            "artifact_paths": {
                "simulation_context_inventory": normalize_path(Path(summary_json).with_name("simulation_context_inventory.json")),
                "coverage_inventory": normalize_path(Path(summary_json).with_name("coverage_inventory.json")),
                "coverage_proof": normalize_path(Path(summary_json).with_name("coverage_proof.json")),
                "contract_validations": normalize_path(Path(summary_json).with_name("contract_validations.json")),
                "authored_content_referents": normalize_path(
                    Path(summary_json).with_name("authored_content_referents.json")
                ),
                "post_design_functional_policy": normalize_path(
                    Path(summary_json).with_name("post_design_functional_policy.json")
                ),
                "last_post_design_simulation": normalize_path(
                    Path(summary_json).with_name("last_post_design_simulation.json")
                ),
                "post_design_simulation_follow_up": normalize_path(
                    Path(summary_json).with_name("post_design_simulation_follow_up.json")
                ),
                "coverage_gap_analysis": normalize_path(Path(summary_json).with_name("coverage_gap_analysis.json")),
            },
        }

    def _build_oracle_hints(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        coverage_scope: str,
        expected_behavior_refs: list[str],
        scope_context: dict[str, object],
    ) -> list[dict[str, object]]:
        source = "adapter_smoke_fallback" if not spec.assertion_focus else "adapter_surface_inference"
        confidence = self._hint_confidence(
            has_block_design_refs=bool(scope_context.get("block_design_refs")),
            has_surface_refs=bool(scope_context.get("functional_surface_refs") or scope_context.get("interface_surface_refs")),
            has_signal_inventory=bool(self._normalized_simulation_signal_labels(spec.signals)),
        )
        surface_refs = list(scope_context.get("functional_surface_refs") or scope_context.get("interface_surface_refs") or [])
        hints: list[dict[str, object]] = []
        for index, ref in enumerate(expected_behavior_refs):
            token = ref.rsplit(":", 1)[-1]
            hints.append(
                {
                    "hint_id": f"oracle_hint_{index + 1}",
                    "ref": ref,
                    "scope": coverage_scope,
                    "source": source,
                    "confidence": confidence,
                    "surface_refs": surface_refs,
                    "summary": (
                        f"Reuse {token} as the expected-behavior/oracle anchor for {spec.simulation_top} "
                        f"within {coverage_scope}."
                    ),
                }
            )
        return hints

    def _build_stimulus_hints(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        coverage_scope: str,
        stimulus_mapping_refs: list[str],
        scope_context: dict[str, object],
    ) -> list[dict[str, object]]:
        source = "adapter_smoke_fallback" if not spec.assertion_focus else "adapter_surface_inference"
        confidence = self._hint_confidence(
            has_block_design_refs=bool(scope_context.get("block_design_refs")),
            has_surface_refs=bool(scope_context.get("functional_surface_refs") or scope_context.get("interface_surface_refs")),
            has_signal_inventory=bool(self._normalized_simulation_signal_labels(spec.signals)),
        )
        surface_refs = list(scope_context.get("interface_surface_refs") or scope_context.get("functional_surface_refs") or [])
        hints: list[dict[str, object]] = []
        for index, ref in enumerate(stimulus_mapping_refs):
            token = ref.rsplit(":", 1)[-1]
            hints.append(
                {
                    "hint_id": f"stimulus_hint_{index + 1}",
                    "ref": ref,
                    "scope": coverage_scope,
                    "source": source,
                    "confidence": confidence,
                    "surface_refs": surface_refs,
                    "summary": (
                        f"Reuse {token} as the stimulus/replay mapping for {spec.simulation_top} "
                        f"within {coverage_scope}."
                    ),
                }
            )
        return hints

    def _build_contract_validation(
        self,
        *,
        workflow_id: str,
        project,
        spec: SimulationMinimalSpec,
        contract_kind: str,
        contract_ref: str,
        contract_ref_family: list[str],
        coverage_scope: str,
        scope_context: dict[str, object],
    ) -> ContractValidationSpec:
        scope = self._contract_scope_from_coverage_scope(coverage_scope)
        contract_token = self._sanitize_candidate_token(contract_ref.rsplit(":", 1)[-1]) or contract_kind
        sim_token = self._sanitize_candidate_token(spec.simulation_top) or "simulation"
        workflow_token = self._sanitize_candidate_token(workflow_id) or "workflow"
        validation_ref = f"{contract_kind}_contract_validation_{sim_token}_{workflow_token}"
        project_path = Path(getattr(project, "project_path", ""))
        project_root = project_path.parent if project_path else Path(".")
        testbench_path = Path(spec.testbench_path_or_name)
        candidates = self._discover_user_authored_contract_candidates(
            project_root=project_root,
            testbench_path=testbench_path,
            simulation_top=spec.simulation_top,
            contract_kind=contract_kind,
            contract_token=contract_token,
            contract_scope=scope,
        )

        if not candidates:
            semantic = self._build_semantic_validation_payload(
                contract_kind=contract_kind,
                contract_scope=scope,
                selected_contract_path=None,
                scope_context=scope_context,
                contract_ref=contract_ref,
                precomputed_status="conservative",
                precomputed_gap_codes=[
                    "semantic_content_unavailable",
                    "semantic_ref_semantic_freeze",
                ],
            )
            return ContractValidationSpec(
                validation_ref=validation_ref,
                contract_ref=contract_ref,
                contract_kind=contract_kind,
                contract_source="adapter_reported",
                contract_scope=scope,
                binding_mode="compatibility_fallback",
                validation_status="conservative",
                validation_basis_ref=f"contract_ref:{contract_ref}",
                validation_gap_codes=[
                    "no_user_authored_contract_found",
                    "contract_ref_semantic_freeze",
                ],
                oracle_semantic_class=semantic["oracle_semantic_class"],
                oracle_observation_scope=semantic["oracle_observation_scope"],
                oracle_strictness=semantic["oracle_strictness"],
                stimulus_semantic_class=semantic["stimulus_semantic_class"],
                stimulus_drive_scope=semantic["stimulus_drive_scope"],
                stimulus_determinism=semantic["stimulus_determinism"],
                semantic_validation_status=semantic["semantic_validation_status"],
                semantic_basis_ref=semantic["semantic_basis_ref"],
                semantic_gap_codes=semantic["semantic_gap_codes"],
                summary=(
                    f"No user-authored {contract_kind} contract was discovered for {spec.simulation_top}; "
                    "the current semantic-freeze ref remains compatibility-only."
                ),
            )

        top_score = int(candidates[0]["score"])
        top_candidates = [item for item in candidates if int(item["score"]) == top_score]
        if len(top_candidates) > 1:
            semantic = self._build_semantic_validation_payload(
                contract_kind=contract_kind,
                contract_scope=scope,
                selected_contract_path=None,
                scope_context=scope_context,
                contract_ref=contract_ref,
                precomputed_status="ambiguous",
                precomputed_gap_codes=[
                    "semantic_multiple_class_candidates",
                    "semantic_binding_not_unique",
                ],
            )
            return ContractValidationSpec(
                validation_ref=validation_ref,
                contract_ref=contract_ref,
                contract_kind=contract_kind,
                contract_source="user_authored",
                contract_scope=scope,
                binding_mode="candidate_selected",
                validation_status="ambiguous",
                validation_basis_ref=f"contract_search:{contract_kind}:{sim_token}",
                validation_gap_codes=[
                    "multiple_contract_candidates",
                    "binding_not_unique",
                ],
                oracle_semantic_class=semantic["oracle_semantic_class"],
                oracle_observation_scope=semantic["oracle_observation_scope"],
                oracle_strictness=semantic["oracle_strictness"],
                stimulus_semantic_class=semantic["stimulus_semantic_class"],
                stimulus_drive_scope=semantic["stimulus_drive_scope"],
                stimulus_determinism=semantic["stimulus_determinism"],
                semantic_validation_status=semantic["semantic_validation_status"],
                semantic_basis_ref=semantic["semantic_basis_ref"],
                semantic_gap_codes=semantic["semantic_gap_codes"],
                summary=(
                    f"Multiple user-authored {contract_kind} contracts were plausible for {spec.simulation_top}; "
                    "the adapter did not freeze a unique binding."
                ),
            )

        candidate = top_candidates[0]
        candidate_scope = candidate.get("scope")
        direct_match = bool(candidate.get("direct_match"))
        basis_ref = f"contract_file:{normalize_path(candidate['path'])}"
        if candidate_scope and candidate_scope != scope:
            semantic = self._build_semantic_validation_payload(
                contract_kind=contract_kind,
                contract_scope=scope,
                selected_contract_path=Path(str(candidate["path"])),
                scope_context=scope_context,
                contract_ref=contract_ref,
                precomputed_status="invalid",
                precomputed_gap_codes=["semantic_scope_mismatch"],
            )
            return ContractValidationSpec(
                validation_ref=validation_ref,
                contract_ref=contract_ref,
                contract_kind=contract_kind,
                contract_source="user_authored",
                contract_scope=scope,
                binding_mode="explicit_user_binding" if direct_match else "candidate_selected",
                validation_status="invalid",
                validation_basis_ref=basis_ref,
                validation_gap_codes=["contract_scope_mismatch"],
                oracle_semantic_class=semantic["oracle_semantic_class"],
                oracle_observation_scope=semantic["oracle_observation_scope"],
                oracle_strictness=semantic["oracle_strictness"],
                stimulus_semantic_class=semantic["stimulus_semantic_class"],
                stimulus_drive_scope=semantic["stimulus_drive_scope"],
                stimulus_determinism=semantic["stimulus_determinism"],
                semantic_validation_status=semantic["semantic_validation_status"],
                semantic_basis_ref=semantic["semantic_basis_ref"],
                semantic_gap_codes=semantic["semantic_gap_codes"],
                summary=(
                    f"User-authored {contract_kind} contract scope `{candidate_scope}` does not match "
                    f"the active `{scope}` revalidation scope."
                ),
            )

        if direct_match and top_score >= 9:
            semantic = self._build_semantic_validation_payload(
                contract_kind=contract_kind,
                contract_scope=scope,
                selected_contract_path=Path(str(candidate["path"])),
                scope_context=scope_context,
                contract_ref=contract_ref,
                precomputed_status="validated",
                precomputed_gap_codes=[],
            )
            return ContractValidationSpec(
                validation_ref=validation_ref,
                contract_ref=contract_ref,
                contract_kind=contract_kind,
                contract_source="user_authored",
                contract_scope=scope,
                binding_mode="explicit_user_binding",
                validation_status="validated",
                validation_basis_ref=basis_ref,
                validation_gap_codes=[],
                oracle_semantic_class=semantic["oracle_semantic_class"],
                oracle_observation_scope=semantic["oracle_observation_scope"],
                oracle_strictness=semantic["oracle_strictness"],
                stimulus_semantic_class=semantic["stimulus_semantic_class"],
                stimulus_drive_scope=semantic["stimulus_drive_scope"],
                stimulus_determinism=semantic["stimulus_determinism"],
                semantic_validation_status=semantic["semantic_validation_status"],
                semantic_basis_ref=semantic["semantic_basis_ref"],
                semantic_gap_codes=semantic["semantic_gap_codes"],
                summary=(
                    f"User-authored {contract_kind} contract is explicitly bound to {spec.simulation_top} "
                    "and matches the current revalidation scope."
                ),
            )

        semantic = self._build_semantic_validation_payload(
            contract_kind=contract_kind,
            contract_scope=scope,
            selected_contract_path=Path(str(candidate["path"])),
            scope_context=scope_context,
            contract_ref=contract_ref,
            precomputed_status="conservative",
            precomputed_gap_codes=[
                "semantic_scope_inferred_from_context",
                "semantic_content_parse_shallow",
            ],
        )
        return ContractValidationSpec(
            validation_ref=validation_ref,
            contract_ref=contract_ref,
            contract_kind=contract_kind,
            contract_source="user_authored",
            contract_scope=scope,
            binding_mode="inventory_singleton" if len(candidates) == 1 else "candidate_selected",
            validation_status="conservative",
            validation_basis_ref=basis_ref,
            validation_gap_codes=["contract_binding_inferred", "contract_content_unvalidated"],
            oracle_semantic_class=semantic["oracle_semantic_class"],
            oracle_observation_scope=semantic["oracle_observation_scope"],
            oracle_strictness=semantic["oracle_strictness"],
            stimulus_semantic_class=semantic["stimulus_semantic_class"],
            stimulus_drive_scope=semantic["stimulus_drive_scope"],
            stimulus_determinism=semantic["stimulus_determinism"],
            semantic_validation_status=semantic["semantic_validation_status"],
            semantic_basis_ref=semantic["semantic_basis_ref"],
            semantic_gap_codes=semantic["semantic_gap_codes"],
            summary=(
                f"User-authored {contract_kind} contract was found for {spec.simulation_top}, "
                "but binding still depends on filename/scope inference."
            ),
        )

    def _merge_contract_validation_gaps(
        self,
        proof_gaps: list[str],
        *,
        contract_validations: list[ContractValidationSpec],
    ) -> list[str]:
        merged = list(proof_gaps)
        for validation in contract_validations:
            for code in validation.validation_gap_codes:
                text = self._contract_gap_text_from_code(code, validation.contract_kind)
                if text and text not in merged:
                    merged.append(text)
            for code in validation.semantic_gap_codes:
                text = self._semantic_gap_text_from_code(code, validation.contract_kind)
                if text and text not in merged:
                    merged.append(text)
            if validation.validation_status == "ambiguous":
                text = (
                    f"{validation.contract_kind} contract binding remains ambiguous because more than one "
                    "user-authored candidate was discovered"
                )
                if text not in merged:
                    merged.append(text)
            if validation.validation_status == "invalid":
                text = (
                    f"{validation.contract_kind} contract binding is invalid because the discovered user-authored "
                    "contract scope does not match the active revalidation scope"
                )
                if text not in merged:
                    merged.append(text)
            if validation.semantic_validation_status == "invalid":
                text = (
                    f"{validation.contract_kind} semantic validation is invalid because semantic scope does not align "
                    "with the active revalidation target"
                )
                if text not in merged:
                    merged.append(text)
        return merged

    def _build_authored_content_referent(
        self,
        *,
        workflow_id: str,
        spec: SimulationMinimalSpec,
        contract_validation: ContractValidationSpec,
        scope_context: dict[str, object],
    ) -> AuthoredContentReferentSpec:
        sim_token = self._sanitize_candidate_token(spec.simulation_top) or "simulation"
        workflow_token = self._sanitize_candidate_token(workflow_id) or "workflow"
        referent_ref = f"{contract_validation.contract_kind}_referent_{sim_token}_{workflow_token}"
        referent_kind = (
            "oracle_asset"
            if contract_validation.contract_kind == "oracle"
            else "stimulus_asset"
        )
        if contract_validation.contract_source == "adapter_reported":
            referent_origin = "proof_selected"
        elif contract_validation.binding_mode == "candidate_selected":
            referent_origin = "candidate_selected"
        elif contract_validation.binding_mode == "inventory_singleton":
            referent_origin = "inventory_registered"
        else:
            referent_origin = "user_authored"

        if contract_validation.binding_mode == "compatibility_fallback":
            referent_reuse_mode = "compatibility_reuse"
        elif contract_validation.binding_mode == "candidate_selected":
            referent_reuse_mode = "candidate_reuse"
        elif contract_validation.binding_mode == "inventory_singleton":
            referent_reuse_mode = "proof_pinned_reuse"
        else:
            referent_reuse_mode = "direct_reuse"

        if (
            contract_validation.validation_status == "invalid"
            or contract_validation.semantic_validation_status == "invalid"
        ):
            referent_stability = "invalid"
        elif (
            contract_validation.validation_status == "ambiguous"
            or contract_validation.semantic_validation_status == "ambiguous"
        ):
            referent_stability = "ambiguous"
        elif (
            contract_validation.validation_status == "validated"
            and contract_validation.semantic_validation_status == "validated"
        ):
            referent_stability = "stable"
        else:
            referent_stability = "conservative"

        referent_surface_refs, surface_gap_codes = self._normalize_referent_surface_refs(
            contract_validation=contract_validation,
            scope_context=scope_context,
        )
        referent_gap_codes = list(
            dict.fromkeys(
                self._referent_gap_codes_from_contract_validation(contract_validation) + surface_gap_codes
            )
        )
        referent_basis_ref = (
            contract_validation.semantic_basis_ref
            if contract_validation.semantic_basis_ref
            else contract_validation.validation_basis_ref
        )
        return AuthoredContentReferentSpec(
            referent_ref=referent_ref,
            contract_validation_ref=contract_validation.validation_ref,
            contract_ref=contract_validation.contract_ref,
            referent_kind=referent_kind,
            referent_origin=referent_origin,
            referent_scope=contract_validation.contract_scope,
            referent_surface_refs=referent_surface_refs,
            referent_reuse_mode=referent_reuse_mode,
            referent_stability=referent_stability,
            referent_basis_ref=referent_basis_ref,
            referent_gap_codes=referent_gap_codes,
            summary=(
                f"{contract_validation.contract_kind} referent normalized as {referent_stability} "
                f"with {referent_reuse_mode} reuse."
            ),
        )

    def _normalize_referent_surface_refs(
        self,
        *,
        contract_validation: ContractValidationSpec,
        scope_context: dict[str, object],
    ) -> tuple[list[str], list[str]]:
        surface_refs: list[str] = []
        gap_codes: list[str] = []
        semantic_surface_ref = (
            contract_validation.oracle_observation_scope
            if contract_validation.contract_kind == "oracle"
            else contract_validation.stimulus_drive_scope
        )
        if semantic_surface_ref:
            surface_refs.append(semantic_surface_ref)
        fallback_surface_refs = list(scope_context.get("interface_surface_refs") or [])
        fallback_surface_refs.extend(list(scope_context.get("functional_surface_refs") or []))
        if not surface_refs and fallback_surface_refs:
            surface_refs.extend(fallback_surface_refs)
            gap_codes.append("referent_surface_inferred")
        if not surface_refs:
            gap_codes.append("referent_surface_missing")
        return list(dict.fromkeys(surface_refs)), gap_codes

    def _referent_gap_codes_from_contract_validation(
        self,
        contract_validation: ContractValidationSpec,
    ) -> list[str]:
        gap_codes: list[str] = []
        if contract_validation.contract_source == "adapter_reported":
            gap_codes.append("referent_missing_user_authored_basis")
        if contract_validation.binding_mode == "compatibility_fallback":
            gap_codes.append("referent_compatibility_only")
        if contract_validation.binding_mode == "inventory_singleton":
            gap_codes.append("referent_binding_inferred")
        if contract_validation.binding_mode == "candidate_selected":
            gap_codes.append("referent_candidate_not_unique")
        if "contract_scope_mismatch" in contract_validation.validation_gap_codes or "semantic_scope_mismatch" in contract_validation.semantic_gap_codes:
            gap_codes.append("referent_scope_mismatch")
        if "contract_content_unvalidated" in contract_validation.validation_gap_codes or "semantic_content_parse_shallow" in contract_validation.semantic_gap_codes:
            gap_codes.append("referent_semantic_shallow")
        if any(
            code in contract_validation.semantic_gap_codes
            for code in {
                "semantic_observation_scope_inferred_from_context",
                "semantic_drive_scope_inferred_from_context",
                "semantic_scope_inferred_from_context",
            }
        ):
            gap_codes.append("referent_surface_inferred")
        if any(
            code in contract_validation.semantic_gap_codes
            for code in {
                "semantic_observation_scope_missing",
                "semantic_drive_scope_missing",
            }
        ):
            gap_codes.append("referent_surface_missing")
        if contract_validation.semantic_validation_status == "ambiguous":
            gap_codes.append("referent_semantic_ambiguous")
        if contract_validation.semantic_validation_status == "invalid":
            gap_codes.append("referent_semantic_invalid")
        return gap_codes

    def _merge_authored_content_referent_gaps(
        self,
        proof_gaps: list[str],
        *,
        referents: list[AuthoredContentReferentSpec],
    ) -> list[str]:
        merged = list(proof_gaps)
        for referent in referents:
            for code in referent.referent_gap_codes:
                text = self._referent_gap_text_from_code(code, referent.referent_kind)
                if text and text not in merged:
                    merged.append(text)
            if referent.referent_stability == "invalid":
                text = f"{referent.referent_kind} is invalid for the current revalidation scope."
                if text not in merged:
                    merged.append(text)
        return merged

    def _merge_authored_content_referent_gap_analysis(
        self,
        coverage_gap_analysis: dict[str, object],
        *,
        referents: list[AuthoredContentReferentSpec],
    ) -> dict[str, object]:
        gap_codes = list(coverage_gap_analysis["gap_codes"])
        gap_families = list(coverage_gap_analysis["gap_families"])
        recommended_confirmation_gap_codes = list(coverage_gap_analysis["recommended_confirmation_gap_codes"])
        recommended_blocked_gap_codes = list(coverage_gap_analysis["recommended_blocked_gap_codes"])
        notes = list(coverage_gap_analysis["notes"])

        for referent in referents:
            for code in referent.referent_gap_codes:
                gap_codes.append(code)
                gap_families.append(self._referent_gap_family_from_code(code))
                if code in {
                    "referent_compatibility_only",
                    "referent_binding_inferred",
                    "referent_surface_inferred",
                    "referent_semantic_shallow",
                }:
                    recommended_confirmation_gap_codes.append(code)
                if code in {
                    "referent_scope_mismatch",
                    "referent_semantic_invalid",
                }:
                    recommended_blocked_gap_codes.append(code)
            notes.append(
                f"{referent.referent_kind} referent stability is `{referent.referent_stability}`."
            )

        return {
            "coverage_scope": coverage_gap_analysis["coverage_scope"],
            "proof_strength": coverage_gap_analysis["proof_strength"],
            "gap_codes": list(dict.fromkeys(gap_codes)),
            "gap_families": list(dict.fromkeys(gap_families)),
            "recommended_confirmation_gap_codes": list(dict.fromkeys(recommended_confirmation_gap_codes)),
            "recommended_blocked_gap_codes": list(dict.fromkeys(recommended_blocked_gap_codes)),
            "notes": notes,
        }

    def _merge_contract_validation_gap_analysis(
        self,
        gap_analysis: dict[str, object],
        *,
        contract_validations: list[ContractValidationSpec],
    ) -> dict[str, object]:
        merged = {
            "coverage_scope": gap_analysis["coverage_scope"],
            "proof_strength": gap_analysis["proof_strength"],
            "gap_codes": list(gap_analysis["gap_codes"]),
            "gap_families": list(gap_analysis["gap_families"]),
            "recommended_confirmation_gap_codes": list(gap_analysis["recommended_confirmation_gap_codes"]),
            "recommended_blocked_gap_codes": list(gap_analysis["recommended_blocked_gap_codes"]),
            "notes": list(gap_analysis["notes"]),
        }
        for validation in contract_validations:
            for code in validation.validation_gap_codes:
                merged["gap_codes"].append(code)
                family = self._contract_gap_family_from_code(code)
                if family:
                    merged["gap_families"].append(family)
                if validation.validation_status in {"conservative", "ambiguous"}:
                    merged["recommended_confirmation_gap_codes"].append(code)
                if validation.validation_status == "invalid":
                    merged["recommended_blocked_gap_codes"].append(code)
            for code in validation.semantic_gap_codes:
                merged["gap_codes"].append(code)
                family = self._semantic_gap_family_from_code(code)
                if family:
                    merged["gap_families"].append(family)
                if validation.semantic_validation_status in {"conservative", "ambiguous"}:
                    merged["recommended_confirmation_gap_codes"].append(code)
                if validation.semantic_validation_status == "invalid":
                    merged["recommended_blocked_gap_codes"].append(code)
            merged["notes"].append(
                f"{validation.contract_kind} contract validation is `{validation.validation_status}` "
                f"via {validation.binding_mode}."
            )
            merged["notes"].append(
                f"{validation.contract_kind} semantic validation is `{validation.semantic_validation_status}`."
            )
        merged["gap_codes"] = list(dict.fromkeys(merged["gap_codes"]))
        merged["gap_families"] = list(dict.fromkeys(merged["gap_families"]))
        merged["recommended_confirmation_gap_codes"] = list(
            dict.fromkeys(merged["recommended_confirmation_gap_codes"])
        )
        merged["recommended_blocked_gap_codes"] = list(dict.fromkeys(merged["recommended_blocked_gap_codes"]))
        return merged

    def _contract_scope_from_coverage_scope(self, coverage_scope: str) -> str:
        if coverage_scope == "system_testbench":
            return "system"
        if coverage_scope == "integration_testbench":
            return "integration"
        return "unit"

    def _discover_user_authored_contract_candidates(
        self,
        *,
        project_root: Path,
        testbench_path: Path,
        simulation_top: str,
        contract_kind: str,
        contract_token: str,
        contract_scope: str,
    ) -> list[dict[str, object]]:
        kind_tokens = {
            "oracle": ("oracle", "expected", "golden", "reference", "scoreboard"),
            "stimulus": ("stimulus", "vector", "vectors", "traffic", "sequence", "scenario", "pattern"),
        }[contract_kind]
        search_roots = self._contract_search_roots(project_root=project_root, testbench_path=testbench_path)
        simulation_token = self._sanitize_candidate_token(simulation_top)
        testbench_token = self._sanitize_candidate_token(testbench_path.stem)
        matches: list[dict[str, object]] = []
        seen: set[str] = set()
        for root in search_roots:
            if not root.exists():
                continue
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                normalized_path = normalize_path(path)
                if normalized_path in seen:
                    continue
                seen.add(normalized_path)
                name = path.name.lower()
                stem = self._sanitize_candidate_token(path.stem)
                if not any(token in name for token in kind_tokens):
                    continue
                if path.suffix.lower() not in {".json", ".yaml", ".yml", ".txt", ".csv", ".sv", ".svh", ".v", ".py"}:
                    continue
                score = 0
                if simulation_token and simulation_token in stem:
                    score += 5
                if testbench_token and testbench_token in stem:
                    score += 4
                if contract_token and contract_token in stem:
                    score += 3
                if any(token in name for token in kind_tokens):
                    score += 2
                inferred_scope = self._infer_contract_candidate_scope(path)
                if inferred_scope == contract_scope:
                    score += 2
                elif inferred_scope:
                    score += 1
                direct_match = bool(
                    (simulation_token and simulation_token in stem)
                    or (testbench_token and testbench_token in stem)
                    or (contract_token and contract_token in stem)
                )
                matches.append(
                    {
                        "path": normalized_path,
                        "score": score,
                        "scope": inferred_scope,
                        "direct_match": direct_match,
                    }
                )
        matches.sort(key=lambda item: (-int(item["score"]), str(item["path"])))
        return [item for item in matches if int(item["score"]) >= 2]

    def _contract_search_roots(self, *, project_root: Path, testbench_path: Path) -> list[Path]:
        roots: list[Path] = []
        for candidate in [
            testbench_path.parent,
            project_root,
            project_root / "sim",
            project_root / "simulation",
            project_root / "tb",
            project_root / "verification",
            project_root / "contracts",
            project_root / "oracle",
            project_root / "stimulus",
        ]:
            if candidate and candidate.exists() and candidate not in roots:
                roots.append(candidate)
        return roots

    def _infer_contract_candidate_scope(self, path: Path) -> str | None:
        token = path.name.lower()
        if "system" in token or "soc" in token or "board" in token:
            return "system"
        if "integration" in token or "subsystem" in token or "bd" in token:
            return "integration"
        if "unit" in token or "ip" in token:
            return "unit"
        return None

    def _contract_gap_text_from_code(self, code: str, contract_kind: str) -> str | None:
        if code == "no_user_authored_contract_found":
            return f"no user-authored {contract_kind} contract was found; proof depends on compatibility fallback"
        if code == "contract_ref_semantic_freeze":
            return f"{contract_kind} contract ref remains under semantic-freeze and is not yet validated against a user-authored contract"
        if code == "multiple_contract_candidates":
            return f"multiple user-authored {contract_kind} contract candidates were discovered"
        if code == "binding_not_unique":
            return f"{contract_kind} contract binding is not unique"
        if code == "contract_scope_mismatch":
            return f"{contract_kind} contract scope does not match the active revalidation scope"
        if code == "contract_binding_inferred":
            return f"{contract_kind} contract binding was inferred from filename/scope heuristics"
        if code == "contract_content_unvalidated":
            return f"{contract_kind} contract content was not semantically validated"
        return None

    def _contract_gap_family_from_code(self, code: str) -> str:
        if code in {
            "no_user_authored_contract_found",
            "contract_ref_semantic_freeze",
            "contract_binding_inferred",
            "binding_not_unique",
        }:
            return "contract_binding"
        if code in {"multiple_contract_candidates", "contract_scope_mismatch"}:
            return "contract_selection"
        if code == "contract_content_unvalidated":
            return "contract_content"
        return "contract_validation"

    def _referent_gap_text_from_code(self, code: str, referent_kind: str) -> str | None:
        if code == "referent_missing_user_authored_basis":
            return f"{referent_kind} does not currently resolve to a user-authored basis."
        if code == "referent_compatibility_only":
            return f"{referent_kind} is still pinned by compatibility reuse rather than authored-content freeze."
        if code == "referent_binding_inferred":
            return f"{referent_kind} reuse still depends on inferred authored-content binding."
        if code == "referent_candidate_not_unique":
            return f"{referent_kind} still has more than one authored-content candidate."
        if code == "referent_scope_mismatch":
            return f"{referent_kind} scope does not match the active revalidation target."
        if code == "referent_surface_inferred":
            return f"{referent_kind} surface refs were inferred from context rather than explicitly normalized."
        if code == "referent_surface_missing":
            return f"{referent_kind} surface refs are missing."
        if code == "referent_semantic_shallow":
            return f"{referent_kind} semantic normalization remains shallow."
        if code == "referent_semantic_ambiguous":
            return f"{referent_kind} semantic interpretation remains ambiguous."
        if code == "referent_semantic_invalid":
            return f"{referent_kind} semantic interpretation is invalid for the current scope."
        return None

    def _referent_gap_family_from_code(self, code: str) -> str:
        if code in {
            "referent_missing_user_authored_basis",
            "referent_compatibility_only",
            "referent_binding_inferred",
            "referent_candidate_not_unique",
        }:
            return "referent_identity"
        if code in {"referent_scope_mismatch", "referent_surface_inferred", "referent_surface_missing"}:
            return "referent_scope"
        if code in {"referent_semantic_shallow", "referent_semantic_ambiguous", "referent_semantic_invalid"}:
            return "referent_semantics"
        return "referent_validation"

    def _build_semantic_validation_payload(
        self,
        *,
        contract_kind: str,
        contract_scope: str,
        selected_contract_path: Path | None,
        scope_context: dict[str, object],
        contract_ref: str,
        precomputed_status: str,
        precomputed_gap_codes: list[str],
    ) -> dict[str, object]:
        if selected_contract_path is None or not selected_contract_path.exists():
            return {
                "oracle_semantic_class": None,
                "oracle_observation_scope": None,
                "oracle_strictness": None,
                "stimulus_semantic_class": None,
                "stimulus_drive_scope": None,
                "stimulus_determinism": None,
                "semantic_validation_status": precomputed_status,
                "semantic_basis_ref": f"contract_ref:{contract_ref}",
                "semantic_gap_codes": list(precomputed_gap_codes),
            }

        content = selected_contract_path.read_text(encoding="utf-8", errors="ignore").lower()
        semantic_basis_ref = f"contract_file:{normalize_path(selected_contract_path)}"
        if contract_kind == "oracle":
            semantic_class, class_gap_codes = self._infer_oracle_semantic_class(content)
            observation_scope, scope_gap_codes = self._infer_semantic_surface_scope(
                content=content,
                scope_context=scope_context,
                role="observation",
            )
            strictness, strictness_gap_codes = self._infer_oracle_strictness(content)
            semantic_gap_codes = list(dict.fromkeys(precomputed_gap_codes + class_gap_codes + scope_gap_codes + strictness_gap_codes))
            semantic_status = self._infer_semantic_validation_status(
                current_status=precomputed_status,
                gap_codes=semantic_gap_codes,
            )
            return {
                "oracle_semantic_class": semantic_class,
                "oracle_observation_scope": observation_scope,
                "oracle_strictness": strictness,
                "stimulus_semantic_class": None,
                "stimulus_drive_scope": None,
                "stimulus_determinism": None,
                "semantic_validation_status": semantic_status,
                "semantic_basis_ref": semantic_basis_ref,
                "semantic_gap_codes": semantic_gap_codes,
            }

        semantic_class, class_gap_codes = self._infer_stimulus_semantic_class(content)
        drive_scope, scope_gap_codes = self._infer_semantic_surface_scope(
            content=content,
            scope_context=scope_context,
            role="drive",
        )
        determinism, determinism_gap_codes = self._infer_stimulus_determinism(content)
        semantic_gap_codes = list(dict.fromkeys(precomputed_gap_codes + class_gap_codes + scope_gap_codes + determinism_gap_codes))
        semantic_status = self._infer_semantic_validation_status(
            current_status=precomputed_status,
            gap_codes=semantic_gap_codes,
        )
        return {
            "oracle_semantic_class": None,
            "oracle_observation_scope": None,
            "oracle_strictness": None,
            "stimulus_semantic_class": semantic_class,
            "stimulus_drive_scope": drive_scope,
            "stimulus_determinism": determinism,
            "semantic_validation_status": semantic_status,
            "semantic_basis_ref": semantic_basis_ref,
            "semantic_gap_codes": semantic_gap_codes,
        }

    def _infer_oracle_semantic_class(self, content: str) -> tuple[str | None, list[str]]:
        tokens = self._semantic_tokens(content)
        matches: list[str] = []
        if "exact match" in content or tokens.intersection({"expected", "exact", "equal", "equals", "match", "golden"}):
            matches.append("exact_match")
        if tokens.intersection({"predicate", "assert", "must", "should", "check", "rule"}):
            matches.append("predicate_check")
        if "expected_vs_actual" in content or tokens.intersection({"scoreboard", "reference", "compare"}):
            matches.append("scoreboard_compare")
        if tokens.intersection({"protocol", "handshake", "ordering", "latency"}):
            matches.append("protocol_rule_check")
        if len(matches) > 1:
            return matches[0], ["semantic_multiple_class_candidates"]
        if matches:
            return matches[0], []
        return None, ["semantic_content_parse_shallow"]

    def _infer_stimulus_semantic_class(self, content: str) -> tuple[str | None, list[str]]:
        tokens = self._semantic_tokens(content)
        matches: list[str] = []
        if tokens.intersection({"vector", "vectors", "pattern", "csv", "hex"}):
            matches.append("vector_replay")
        if tokens.intersection({"transaction", "sequence", "burst", "write", "read"}):
            matches.append("transaction_sequence")
        if tokens.intersection({"scenario", "trigger", "event", "case"}):
            matches.append("scenario_trigger")
        if tokens.intersection({"traffic", "rate", "load", "throughput", "random"}):
            matches.append("traffic_profile")
        if len(matches) > 1:
            return matches[0], ["semantic_multiple_class_candidates"]
        if matches:
            return matches[0], []
        return None, ["semantic_content_parse_shallow"]

    def _infer_semantic_surface_scope(
        self,
        *,
        content: str,
        scope_context: dict[str, object],
        role: str,
    ) -> tuple[str | None, list[str]]:
        tokens = self._semantic_tokens(content)
        explicit_map = [
            ("interface_surface:axi_mm", {"axi", "awvalid", "wdata", "arvalid", "rdata", "bresp"}),
            ("interface_surface:axi_stream", {"tvalid", "tready", "tdata", "tlast"}),
            ("interface_surface:interrupt", {"irq", "interrupt"}),
            ("interface_surface:reset", {"reset", "rst_n", "rst"}),
            ("functional_surface:control_plane", {"control", "register", "cfg", "config"}),
            ("functional_surface:data_plane", {"data", "payload", "sample"}),
            ("functional_surface:event_plane", {"event", "notify", "interrupt"}),
        ]
        matches = [ref for ref, ref_tokens in explicit_map if tokens.intersection(ref_tokens)]
        if len(matches) > 1:
            return matches[0], ["semantic_multiple_scope_candidates"]
        if matches:
            return matches[0], []
        fallback_refs = list(scope_context.get("interface_surface_refs") or scope_context.get("functional_surface_refs") or [])
        if fallback_refs:
            return str(fallback_refs[0]), [f"semantic_{role}_scope_inferred_from_context"]
        return None, [f"semantic_{role}_scope_missing"]

    def _infer_oracle_strictness(self, content: str) -> tuple[str | None, list[str]]:
        tokens = self._semantic_tokens(content)
        if "exact match" in content or tokens.intersection({"strict", "exact", "must", "shall", "equal"}):
            return "strict", []
        if tokens.intersection({"tolerant", "within", "range", "approx", "eventually"}):
            return "tolerant", []
        if tokens.intersection({"advisory", "warn", "monitor", "informational"}):
            return "advisory", []
        return None, ["semantic_strictness_unknown"]

    def _infer_stimulus_determinism(self, content: str) -> tuple[str | None, list[str]]:
        tokens = self._semantic_tokens(content)
        if tokens.intersection({"deterministic", "fixed", "seed", "replay"}):
            return "deterministic", []
        if tokens.intersection({"bounded", "random", "range", "constrained"}):
            return "bounded_nondeterministic", []
        if tokens.intersection({"environment", "external", "live", "interactive"}):
            return "environment_dependent", []
        return None, ["semantic_determinism_unknown"]

    def _semantic_tokens(self, content: str) -> set[str]:
        return {token for token in re.findall(r"[a-z0-9_]+", content.lower()) if token}

    def _infer_semantic_validation_status(
        self,
        *,
        current_status: str,
        gap_codes: list[str],
    ) -> str:
        if current_status in {"invalid", "ambiguous"}:
            return current_status
        if any(code in gap_codes for code in {"semantic_scope_mismatch"}):
            return "invalid"
        if any(code in gap_codes for code in {"semantic_multiple_class_candidates", "semantic_multiple_scope_candidates"}):
            return "ambiguous"
        if gap_codes:
            return "conservative"
        return "validated"

    def _semantic_gap_text_from_code(self, code: str, contract_kind: str) -> str | None:
        if code == "semantic_content_unavailable":
            return f"{contract_kind} semantic content was unavailable for validation"
        if code == "semantic_ref_semantic_freeze":
            return f"{contract_kind} semantic validation still depends on a semantic-freeze compatibility ref"
        if code == "semantic_multiple_class_candidates":
            return f"{contract_kind} semantic class remains ambiguous because multiple content patterns matched"
        if code == "semantic_binding_not_unique":
            return f"{contract_kind} semantic validation could not pick a unique content basis"
        if code == "semantic_scope_mismatch":
            return f"{contract_kind} semantic scope does not match the active revalidation scope"
        if code == "semantic_scope_inferred_from_context":
            return f"{contract_kind} semantic scope was inferred from adapter context instead of explicit content"
        if code == "semantic_observation_scope_inferred_from_context":
            return f"{contract_kind} observation scope was inferred from adapter context"
        if code == "semantic_drive_scope_inferred_from_context":
            return f"{contract_kind} drive scope was inferred from adapter context"
        if code == "semantic_observation_scope_missing":
            return f"{contract_kind} observation scope could not be derived from content"
        if code == "semantic_drive_scope_missing":
            return f"{contract_kind} drive scope could not be derived from content"
        if code == "semantic_content_parse_shallow":
            return f"{contract_kind} semantic parsing remained shallow and did not produce a unique class"
        if code == "semantic_strictness_unknown":
            return f"{contract_kind} strictness could not be derived from content"
        if code == "semantic_determinism_unknown":
            return f"{contract_kind} determinism could not be derived from content"
        return None

    def _semantic_gap_family_from_code(self, code: str) -> str:
        if code in {
            "semantic_content_unavailable",
            "semantic_ref_semantic_freeze",
            "semantic_content_parse_shallow",
        }:
            return "semantic_content"
        if code in {
            "semantic_scope_mismatch",
            "semantic_scope_inferred_from_context",
            "semantic_observation_scope_inferred_from_context",
            "semantic_drive_scope_inferred_from_context",
            "semantic_observation_scope_missing",
            "semantic_drive_scope_missing",
            "semantic_multiple_scope_candidates",
        }:
            return "semantic_scope"
        if code in {"semantic_multiple_class_candidates", "semantic_binding_not_unique"}:
            return "semantic_classification"
        if code in {"semantic_strictness_unknown", "semantic_determinism_unknown"}:
            return "semantic_behavior"
        return "semantic_validation"

    def _hint_confidence(
        self,
        *,
        has_block_design_refs: bool,
        has_surface_refs: bool,
        has_signal_inventory: bool,
    ) -> str:
        if has_block_design_refs and has_surface_refs and has_signal_inventory:
            return "strong"
        if has_block_design_refs and (has_surface_refs or has_signal_inventory):
            return "moderate"
        return "conservative"

    def _build_coverage_gap_analysis(
        self,
        *,
        coverage_scope: str,
        proof_strength: str,
        proof_gaps: list[str],
        block_design_refs: list[str],
        functional_surface_refs: list[str],
        interface_surface_refs: list[str],
        interface_path_refs: list[str],
        bd_topology_refs: list[str],
    ) -> dict[str, object]:
        gap_codes: list[str] = []
        gap_families: list[str] = []
        recommended_confirmation_gap_codes: list[str] = []
        recommended_blocked_gap_codes: list[str] = []
        notes: list[str] = []

        for gap in proof_gaps:
            normalized = gap.lower()
            code = self._coverage_gap_code_from_text(gap)
            if code:
                gap_codes.append(code)
                if code == "oracle_assets_inferred":
                    gap_codes.append("stimulus_assets_inferred")
                if code == "adapter_derived_expectation_assets":
                    gap_codes.extend(["oracle_assets_inferred", "stimulus_assets_inferred"])
                family = self._coverage_gap_family_from_code(code)
                if family:
                    gap_families.append(family)
                if code in {
                    "system_contract_conservative",
                    "adapter_derived_expectation_assets",
                    "oracle_assets_inferred",
                    "stimulus_assets_inferred",
                    "functional_surface_mapping_unstable",
                    "missing_explicit_interface_signal_inventory",
                }:
                    recommended_confirmation_gap_codes.append(code)
                if code in {"multiple_block_design_candidates", "missing_block_design_source"}:
                    recommended_blocked_gap_codes.append(code)
            if "adapter-derived placeholders" in normalized:
                notes.append("Expected behavior and stimulus reuse are still adapter-inferred, not user-authored assets.")

        if coverage_scope in {"integration_testbench", "system_testbench"} and not interface_path_refs:
            gap_codes.append("interface_path_inventory_missing")
            gap_families.append("topology_alignment")
            recommended_confirmation_gap_codes.append("interface_path_inventory_missing")
            notes.append("No interface-path refs were inferred; topology alignment remains surface-level.")
        if coverage_scope in {"integration_testbench", "system_testbench"} and not bd_topology_refs:
            gap_codes.append("topology_alignment_coarse")
            gap_families.append("topology_alignment")
            recommended_confirmation_gap_codes.append("topology_alignment_coarse")
            notes.append("No BD-topology refs were inferred; target alignment remains coarse.")
        if coverage_scope in {"integration_testbench", "system_testbench"} and block_design_refs and functional_surface_refs and not interface_path_refs:
            gap_codes.append("surface_to_topology_inferred")
            gap_families.append("topology_alignment")
            recommended_confirmation_gap_codes.append("surface_to_topology_inferred")
        if coverage_scope in {"integration_testbench", "system_testbench"} and not block_design_refs:
            recommended_blocked_gap_codes.append("missing_block_design_source")

        if coverage_scope in {"integration_testbench", "system_testbench"} and proof_strength == "strong":
            notes.append("Strong proof exists, but confirmation may still be required if inferred oracle/stimulus assets remain conservative.")
        elif coverage_scope in {"integration_testbench", "system_testbench"}:
            notes.append("System/integration proof is present but still below strong confidence.")

        return {
            "coverage_scope": coverage_scope,
            "proof_strength": proof_strength,
            "gap_codes": list(dict.fromkeys(gap_codes)),
            "gap_families": list(dict.fromkeys(gap_families)),
            "recommended_confirmation_gap_codes": list(dict.fromkeys(recommended_confirmation_gap_codes)),
            "recommended_blocked_gap_codes": list(dict.fromkeys(recommended_blocked_gap_codes)),
            "notes": notes,
        }

    def _coverage_gap_code_from_text(self, gap: str) -> str | None:
        normalized = gap.strip().lower()
        if not normalized:
            return None
        if "no block-design source" in normalized:
            return "missing_block_design_source"
        if "multiple block-design sources" in normalized:
            return "multiple_block_design_candidates"
        if "functional surface mapping fell back" in normalized or "naming heuristics" in normalized:
            return "functional_surface_mapping_unstable"
        if "system-level coverage proof remains conservative" in normalized:
            return "system_contract_conservative"
        if "adapter-derived placeholders" in normalized:
            return "adapter_derived_expectation_assets"
        if "probe-level signal inventory not supplied" in normalized:
            return "missing_explicit_interface_signal_inventory"
        if "interface path inventory is missing" in normalized:
            return "interface_path_inventory_missing"
        if "topology alignment remains coarse" in normalized:
            return "topology_alignment_coarse"
        if "surface-to-topology mapping remains inferred" in normalized:
            return "surface_to_topology_inferred"
        if "smoke-baseline fallback" in normalized:
            return "oracle_assets_inferred"
        return normalized.replace(" ", "_").replace("-", "_")

    def _coverage_gap_family_from_code(self, code: str) -> str | None:
        if code in {"missing_block_design_source", "multiple_block_design_candidates"}:
            return "scope_mapping"
        if code in {"functional_surface_mapping_unstable", "missing_explicit_interface_signal_inventory"}:
            return "surface_mapping"
        if code in {"interface_path_inventory_missing", "topology_alignment_coarse", "surface_to_topology_inferred"}:
            return "topology_alignment"
        if code in {"system_contract_conservative"}:
            return "system_contract"
        if code in {"adapter_derived_expectation_assets", "oracle_assets_inferred", "stimulus_assets_inferred"}:
            return "oracle_stimulus_derivation"
        return "other"

    def _build_target_alignment_hints(
        self,
        *,
        block_design_refs: list[str],
        functional_surface_refs: list[str],
        interface_surface_refs: list[str],
        interface_path_refs: list[str],
        bd_topology_refs: list[str],
        target_object_refs: list[str],
    ) -> dict[str, object]:
        mapping_quality = "conservative"
        if bd_topology_refs and interface_path_refs and functional_surface_refs:
            mapping_quality = "strong"
        elif bd_topology_refs and (functional_surface_refs or interface_surface_refs or interface_path_refs):
            mapping_quality = "moderate"
        elif block_design_refs and (functional_surface_refs or interface_surface_refs):
            mapping_quality = "moderate"
        elif functional_surface_refs or interface_surface_refs:
            mapping_quality = "moderate"

        notes: list[str] = []
        if block_design_refs:
            notes.append("Block-design refs are available for target-object alignment.")
        if functional_surface_refs:
            notes.append("Functional surface refs can be matched against design-delta regions.")
        if interface_surface_refs:
            notes.append("Interface surface refs can be matched when the BD change is expressed as an exported or stitched interface.")
        if interface_path_refs:
            notes.append("Interface-path refs can be matched against channel-level topology or integration stitch points.")
        if bd_topology_refs:
            notes.append("BD-topology refs are available for topology-aware alignment beyond coarse BD names.")
        if not block_design_refs:
            notes.append("No block-design refs were found; downstream alignment will depend on functional/interface surface matching.")

        return {
            "alignment_strategy": (
                "match_bd_topology_and_interface_paths"
                if bd_topology_refs and interface_path_refs
                else "match_block_design_and_surface_refs"
            ),
            "mapping_quality": mapping_quality,
            "block_design_refs": block_design_refs,
            "functional_surface_refs": functional_surface_refs,
            "interface_surface_refs": interface_surface_refs,
            "interface_path_refs": interface_path_refs,
            "bd_topology_refs": bd_topology_refs,
            "candidate_target_refs": target_object_refs,
            "notes": notes,
        }

    def _build_design_block_design_to_run_simulation_payload(
        self,
        *,
        workflow_id: str,
        spec: SimulationMinimalSpec,
        coverage_scope: str,
        proof_strength: str,
        proof_source: str,
        expected_behavior_refs: list[str],
        stimulus_mapping_refs: list[str],
        coverage_gap_analysis: dict[str, object],
        target_alignment_hints: dict[str, object],
        target_object_refs: list[str],
        block_design_refs: list[str],
        functional_surface_refs: list[str],
        interface_surface_refs: list[str],
        interface_path_refs: list[str],
        bd_topology_refs: list[str],
        simulation_context_inventory_ref: str,
        coverage_inventory_ref: str,
        coverage_proof_refs: list[str],
        last_post_design_simulation_ref: str,
        post_design_functional_policy_ref: str,
        oracle_hints: list[dict[str, object]],
        stimulus_hints: list[dict[str, object]],
    ) -> dict[str, object]:
        enabled = coverage_scope in {"integration_testbench", "system_testbench"} and bool(
            block_design_refs or functional_surface_refs or interface_surface_refs
        )
        if not enabled:
            return {
                "enabled": False,
                "candidate_generation": {
                    "status": "not_applicable",
                    "coverage_scope": coverage_scope,
                    "reason": "simulation evidence is below the system/block-design revalidation boundary",
                },
                "simulation_candidates": [],
                "oracle_hints": oracle_hints,
                "stimulus_hints": stimulus_hints,
                "gap_analysis": coverage_gap_analysis,
                "target_alignment_hints": target_alignment_hints,
            }

        risk_level = "L1"
        if proof_strength != "strong" or coverage_gap_analysis["recommended_confirmation_gap_codes"]:
            risk_level = "L2"

        candidate = DesignBlockDesignToSimulationCandidateSpec(
            candidate_id=f"bd_sim_candidate_{self._sanitize_candidate_token(workflow_id) or 'workflow'}_{self._sanitize_candidate_token(spec.simulation_top) or 'simulation'}",
            simulation_top=spec.simulation_top,
            testbench_path_or_name=spec.testbench_path_or_name,
            coverage_scope=coverage_scope,
            expected_behavior_ref=expected_behavior_refs[0],
            stimulus_mapping_ref=stimulus_mapping_refs[0],
            simulation_context_inventory_ref=simulation_context_inventory_ref,
            coverage_inventory_ref=coverage_inventory_ref,
            coverage_proof_refs=list(coverage_proof_refs),
            last_post_design_simulation_ref=last_post_design_simulation_ref,
            post_design_functional_policy_ref=post_design_functional_policy_ref,
            target_object_refs=target_object_refs,
            block_design_refs=block_design_refs,
            functional_surface_refs=functional_surface_refs,
            interface_surface_refs=interface_surface_refs,
            interface_path_refs=interface_path_refs,
            bd_topology_refs=bd_topology_refs,
            oracle_refs=expected_behavior_refs,
            stimulus_refs=stimulus_mapping_refs,
            gap_codes=list(coverage_gap_analysis["gap_codes"]),
            gap_families=list(coverage_gap_analysis["gap_families"]),
            recommended_confirmation_gap_codes=list(
                coverage_gap_analysis["recommended_confirmation_gap_codes"]
            ),
            recommended_blocked_gap_codes=list(coverage_gap_analysis["recommended_blocked_gap_codes"]),
            target_alignment_mode=str(target_alignment_hints["alignment_strategy"]),
            target_alignment_confidence=str(target_alignment_hints["mapping_quality"]),
            proof_strength=proof_strength,
            proof_source=proof_source,
            risk_level=risk_level,
            summary=(
                f"Reuse the existing {coverage_scope} simulation entry {spec.simulation_top} for post-design "
                "functional revalidation after a managed block-design change."
            ),
            generation_notes=[
                "Candidate is reuse-only and does not create or overwrite user-owned test assets.",
                "Oracle and stimulus refs remain machine-readable hints unless replaced by validated user assets.",
            ],
        )
        return {
            "enabled": True,
            "candidate_generation": {
                "status": "generated",
                "coverage_scope": coverage_scope,
                "mapping_quality": target_alignment_hints["mapping_quality"],
                "proof_strength": proof_strength,
            },
            "simulation_candidates": [candidate.to_dict()],
            "oracle_hints": oracle_hints,
            "stimulus_hints": stimulus_hints,
            "gap_analysis": coverage_gap_analysis,
            "target_alignment_hints": target_alignment_hints,
        }

    def _infer_simulation_coverage_scope_context(self, *, project, spec: SimulationMinimalSpec) -> dict[str, object]:
        project_token = self._sanitize_candidate_token(project.project_name) or "project"
        simulation_text = " ".join(
            [
                str(spec.simulation_top or "").strip().lower(),
                str(Path(spec.testbench_path_or_name).name or "").strip().lower(),
                project_token,
            ]
        )
        block_design_refs = self._infer_project_block_design_refs(project)
        interface_surface_refs = self._infer_interface_surface_refs(spec.signals)
        interface_path_refs = self._infer_interface_path_refs(spec.signals)
        functional_surface_refs = self._infer_functional_surface_refs(
            simulation_text=simulation_text,
            block_design_refs=block_design_refs,
            interface_surface_refs=interface_surface_refs,
        )
        bd_topology_refs = self._infer_bd_topology_refs(
            block_design_refs=block_design_refs,
            functional_surface_refs=functional_surface_refs,
            interface_path_refs=interface_path_refs,
        )

        if any(token in simulation_text for token in ("system", "soc", "chip", "board")):
            coverage_scope = "system_testbench"
        elif block_design_refs or any(token in simulation_text for token in ("integration", "subsystem", "bd")):
            coverage_scope = "integration_testbench"
        elif interface_surface_refs:
            coverage_scope = "interface_surface"
        else:
            coverage_scope = "unit_testbench"

        supported_scopes = self._infer_simulation_supported_scopes(
            primary_scope=coverage_scope,
            interface_surface_refs=interface_surface_refs,
        )
        notes: list[str] = []
        if block_design_refs:
            notes.append("Block-design sources were found in the project and are included in system/integration targeting.")
        if coverage_scope in {"system_testbench", "integration_testbench"} and not interface_surface_refs:
            notes.append("System/integration scope was inferred from testbench naming and project composition without explicit interface signals.")
        if functional_surface_refs:
            notes.append("Functional surface refs were inferred conservatively from signal names and testbench/project naming.")
        if interface_path_refs:
            notes.append("Interface-path refs were inferred from simulation signal naming for topology-aware alignment.")
        if bd_topology_refs:
            notes.append("Block-design topology refs were synthesized from BD names plus functional/interface alignment hints.")
        return {
            "coverage_scope": coverage_scope,
            "supported_scopes": supported_scopes,
            "block_design_refs": block_design_refs,
            "interface_surface_refs": interface_surface_refs,
            "functional_surface_refs": functional_surface_refs,
            "interface_path_refs": interface_path_refs,
            "bd_topology_refs": bd_topology_refs,
            "notes": notes,
        }

    def _infer_simulation_supported_scopes(
        self,
        *,
        primary_scope: str,
        interface_surface_refs: list[str],
    ) -> list[str]:
        scopes = [primary_scope]
        if primary_scope == "interface_surface":
            scopes.extend(["target_object", "unit_testbench"])
        elif primary_scope == "integration_testbench":
            scopes.extend(["interface_surface", "target_object"])
        elif primary_scope == "system_testbench":
            scopes.extend(["integration_testbench", "interface_surface", "target_object"])
        else:
            scopes.append("target_object")
        if not interface_surface_refs and "interface_surface" in scopes and primary_scope != "interface_surface":
            scopes.remove("interface_surface")
        return list(dict.fromkeys(scopes))

    def _derive_expected_behavior_refs(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        scope_context: dict[str, object],
    ) -> list[str]:
        return self._derive_coverage_reference_family(
            family="oracle",
            project=project,
            spec=spec,
            scope_context=scope_context,
        )

    def _derive_stimulus_mapping_refs(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        scope_context: dict[str, object],
    ) -> list[str]:
        return self._derive_coverage_reference_family(
            family="stimulus",
            project=project,
            spec=spec,
            scope_context=scope_context,
        )

    def _simulation_behavior_token(self, spec: SimulationMinimalSpec) -> str:
        focus_labels = self._derived_assertion_focus_labels(spec.assertion_focus)
        if focus_labels:
            return focus_labels[0]
        signal_labels = self._normalized_simulation_signal_labels(spec.signals)
        if signal_labels:
            return signal_labels[0]
        return "smoke_baseline"

    def _derive_coverage_reference_family(
        self,
        *,
        family: str,
        project,
        spec: SimulationMinimalSpec,
        scope_context: dict[str, object],
    ) -> list[str]:
        simulation_token = self._sanitize_candidate_token(spec.simulation_top) or "simulation"
        project_token = self._sanitize_candidate_token(project.project_name) or "project"
        coverage_scope = str(scope_context["coverage_scope"])
        functional_surface_refs = [
            str(item).split(":", 1)[1]
            for item in scope_context.get("functional_surface_refs", [])
            if isinstance(item, str) and ":" in item
        ]
        interface_surface_refs = [
            str(item).split(":", 1)[1]
            for item in scope_context.get("interface_surface_refs", [])
            if isinstance(item, str) and ":" in item
        ]
        tokens = functional_surface_refs or interface_surface_refs or [self._simulation_behavior_token(spec)]

        refs: list[str] = []
        if coverage_scope == "system_testbench":
            refs.extend(f"{family}:system:{project_token}:{token}" for token in tokens)
        elif coverage_scope == "integration_testbench":
            refs.extend(f"{family}:integration:{project_token}:{token}" for token in tokens)
        else:
            refs.extend(f"{family}:{simulation_token}:{token}" for token in tokens)
        return list(dict.fromkeys(refs))

    def _infer_simulation_target_object_refs(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        scope_context: dict[str, object],
    ) -> list[str]:
        refs: list[str] = []
        coverage_scope = str(scope_context["coverage_scope"])
        if coverage_scope in {"system_testbench", "integration_testbench"}:
            refs.append(f"system:{self._sanitize_candidate_token(project.project_name) or project.project_name}")
        refs.extend(
            item
            for item in scope_context.get("block_design_refs", [])
            if isinstance(item, str) and item.strip()
        )
        refs.extend(
            item
            for item in scope_context.get("functional_surface_refs", [])
            if isinstance(item, str) and item.strip()
        )
        refs.extend(
            item
            for item in scope_context.get("interface_surface_refs", [])
            if isinstance(item, str) and item.strip()
        )
        refs.extend(
            item
            for item in scope_context.get("interface_path_refs", [])
            if isinstance(item, str) and item.strip()
        )
        refs.extend(
            item
            for item in scope_context.get("bd_topology_refs", [])
            if isinstance(item, str) and item.strip()
        )
        if isinstance(project.top, str) and project.top.strip():
            refs.append(f"ip:{project.top.strip()}")
        refs.append(f"sim_top:{spec.simulation_top}")
        return list(dict.fromkeys(refs))

    def _infer_project_block_design_refs(self, project) -> list[str]:
        refs: list[str] = []
        project_path = getattr(project, "project_path", None)
        if not isinstance(project_path, str) or not project_path.strip():
            return refs
        path = Path(project_path)
        if not path.exists():
            return refs
        tree = ET.parse(path)
        root = tree.getroot()
        for fileset in root.iter():
            fileset_name = (fileset.attrib.get("Name") or fileset.attrib.get("name") or "").lower()
            if not fileset_name.startswith("sources"):
                continue
            for file_element in fileset.iter():
                raw_path = file_element.attrib.get("Path") or file_element.attrib.get("path")
                if not raw_path:
                    continue
                raw_normalized = raw_path.replace("$PPRDIR", str(path.parent)).replace("\\", "/")
                if Path(raw_normalized).suffix.lower() != ".bd":
                    continue
                refs.append(f"block_design:{Path(raw_normalized).stem}")
        return list(dict.fromkeys(refs))

    def _infer_interface_surface_refs(self, signals: list[str]) -> list[str]:
        labels = self._normalized_simulation_signal_labels(signals)
        refs: list[str] = []
        if any("axi" in label or label.startswith(("aw", "ar", "w", "r", "b")) for label in labels):
            refs.append("interface_surface:axi_mm")
        if any(token in label for label in labels for token in ("tvalid", "tready", "tdata", "tlast", "tkeep")):
            refs.append("interface_surface:axi_stream")
        if any(token in label for label in labels for token in ("valid", "ready", "req", "ack", "done")):
            refs.append("interface_surface:generic_handshake")
        if any(token in label for label in labels for token in ("irq", "interrupt")):
            refs.append("interface_surface:interrupt")
        if any(token in label for label in labels for token in ("gpio", "led", "switch", "button")):
            refs.append("interface_surface:gpio")
        if any(token in label for label in labels for token in ("reset", "rst")):
            refs.append("interface_surface:reset")
        return list(dict.fromkeys(refs))

    def _infer_interface_path_refs(self, signals: list[str]) -> list[str]:
        labels = self._normalized_simulation_signal_labels(signals)
        refs: list[str] = []
        if any("axi_aw" in label or label.startswith(("awaddr", "awvalid", "awready")) for label in labels):
            refs.append("interface_path:axi_mm.write_address")
        if any("axi_w" in label or label.startswith(("wdata", "wvalid", "wready", "wlast", "wstrb")) for label in labels):
            refs.append("interface_path:axi_mm.write_data")
        if any("axi_b" in label or label.startswith(("bvalid", "bready", "bresp")) for label in labels):
            refs.append("interface_path:axi_mm.write_response")
        if any("axi_ar" in label or label.startswith(("araddr", "arvalid", "arready")) for label in labels):
            refs.append("interface_path:axi_mm.read_address")
        if any("axi_r" in label or label.startswith(("rdata", "rvalid", "rready", "rresp", "rlast")) for label in labels):
            refs.append("interface_path:axi_mm.read_data")
        if any("m_axis" in label for label in labels):
            refs.append("interface_path:axi_stream.master")
        if any("s_axis" in label for label in labels):
            refs.append("interface_path:axi_stream.slave")
        if any(token in label for label in labels for token in ("valid", "ready", "req", "ack", "done")):
            refs.append("interface_path:generic_handshake.transaction")
        if any(token in label for label in labels for token in ("irq", "interrupt")):
            refs.append("interface_path:interrupt.delivery")
        if any(token in label for label in labels for token in ("reset", "rst")):
            refs.append("interface_path:reset.distribution")
        if any(token in label for label in labels for token in ("gpio", "led", "switch", "button")):
            refs.append("interface_path:gpio.observation")
        return list(dict.fromkeys(refs))

    def _infer_bd_topology_refs(
        self,
        *,
        block_design_refs: list[str],
        functional_surface_refs: list[str],
        interface_path_refs: list[str],
    ) -> list[str]:
        refs: list[str] = []
        surfaces = [
            item.split(":", 1)[1]
            for item in functional_surface_refs
            if isinstance(item, str) and ":" in item
        ]
        paths = [
            item.split(":", 1)[1]
            for item in interface_path_refs
            if isinstance(item, str) and ":" in item
        ]
        for raw_bd_ref in block_design_refs:
            if not isinstance(raw_bd_ref, str) or ":" not in raw_bd_ref:
                continue
            bd_name = raw_bd_ref.split(":", 1)[1]
            refs.append(f"bd_topology:{bd_name}:root")
            for surface in surfaces:
                refs.append(f"bd_topology:{bd_name}:{surface}")
            for path in paths:
                refs.append(f"bd_topology:{bd_name}:{path}")
        return list(dict.fromkeys(refs))

    def _infer_functional_surface_refs(
        self,
        *,
        simulation_text: str,
        block_design_refs: list[str],
        interface_surface_refs: list[str],
    ) -> list[str]:
        refs: list[str] = []
        if "interface_surface:axi_mm" in interface_surface_refs:
            refs.append("functional_surface:control_plane")
        if "interface_surface:axi_stream" in interface_surface_refs:
            refs.append("functional_surface:data_plane")
        if "interface_surface:generic_handshake" in interface_surface_refs:
            refs.append("functional_surface:observable_interface_behavior")
        if "interface_surface:interrupt" in interface_surface_refs:
            refs.append("functional_surface:event_plane")
        if "interface_surface:reset" in interface_surface_refs:
            refs.append("functional_surface:reset_sequence")
        if block_design_refs:
            refs.append("functional_surface:block_design_integration")
        if any(token in simulation_text for token in ("integration", "subsystem", "bd")):
            refs.append("functional_surface:integration_stitching")
        if any(token in simulation_text for token in ("system", "soc", "chip", "board")):
            refs.append("functional_surface:system_orchestration")
        if not refs and interface_surface_refs:
            refs.append("functional_surface:observable_interface_behavior")
        return list(dict.fromkeys(refs))

    def _infer_coverage_proof_strength(
        self,
        *,
        spec: SimulationMinimalSpec,
        scope_context: dict[str, object],
    ) -> str:
        if self._normalized_simulation_signal_labels(spec.signals):
            return "strong"
        if scope_context.get("block_design_refs"):
            return "moderate"
        if self._derived_assertion_focus_labels(spec.assertion_focus):
            return "moderate"
        return "weak"

    def _infer_coverage_proof_gaps(
        self,
        *,
        project,
        spec: SimulationMinimalSpec,
        coverage_scope: str,
        scope_context: dict[str, object],
    ) -> list[str]:
        gaps: list[str] = []
        if not self._normalized_simulation_signal_labels(spec.signals):
            gaps.append("probe-level signal inventory not supplied; coverage proof relies on assertion-focus heuristics")
        if not spec.assertion_focus:
            gaps.append("expected behavior and stimulus mapping were inferred from a smoke-baseline fallback")
        if coverage_scope in {"system_testbench", "integration_testbench"} and not scope_context.get("block_design_refs"):
            gaps.append("no block-design source was found in the project; system/integration targeting remains coarse")
        if coverage_scope in {"system_testbench", "integration_testbench"} and not scope_context.get(
            "interface_surface_refs"
        ):
            gaps.append("functional surface mapping fell back to naming heuristics because no explicit integration-surface signals were supplied")
        if len(scope_context.get("block_design_refs", [])) > 1:
            gaps.append("multiple block-design sources were detected; proof does not disambiguate which BD owns the observed behavior")
        if coverage_scope in {"system_testbench", "integration_testbench"} and not scope_context.get("interface_path_refs"):
            gaps.append("interface path inventory is missing; topology alignment falls back to surface-level inference")
        if coverage_scope in {"system_testbench", "integration_testbench"} and not scope_context.get("bd_topology_refs"):
            gaps.append("block-design topology alignment remains coarse because no path-anchored BD topology refs were inferred")
        if (
            coverage_scope in {"system_testbench", "integration_testbench"}
            and scope_context.get("block_design_refs")
            and scope_context.get("functional_surface_refs")
            and not scope_context.get("interface_path_refs")
        ):
            gaps.append("surface-to-topology mapping remains inferred because no explicit interface-path signals were supplied")
        if coverage_scope == "system_testbench":
            gaps.append("system-level coverage proof remains conservative until downstream contract scoping is provided")
        if coverage_scope in {"system_testbench", "integration_testbench"}:
            gaps.append("expected behavior and stimulus refs are adapter-derived placeholders, not validated user-authored system assets")
        return gaps

    def _infer_post_design_policy_risk_level(self, *, coverage_scope: str, proof_strength: str) -> str:
        if coverage_scope in {"interface_surface", "unit_testbench"} and proof_strength == "strong":
            return "L1"
        return "L2"

    def _score_symptom_label(self, label: str) -> int:
        suspicious_tokens = (
            "stall",
            "timeout",
            "valid",
            "ready",
            "error",
            "fail",
            "state",
            "latency",
            "delay",
            "cdc",
            "handshake",
        )
        return sum(1 for token in suspicious_tokens if token in label)

    def _sanitize_candidate_token(self, value: str) -> str:
        sanitized = re.sub(r"[^0-9A-Za-z_]+", "_", value.strip())
        sanitized = sanitized.strip("_").lower()
        return sanitized

    def _default_ila_instance_name(self) -> str:
        return "u_ila_0"

    def _infer_device_part(self, part: str | None) -> str | None:
        if not isinstance(part, str) or not part.strip():
            return None
        normalized_part = part.strip().lower().split("-")[0]
        match = re.match(r"^(xc[a-z0-9]+?)(?:[a-z]{3}\d+)?$", normalized_part)
        if match:
            return match.group(1)
        return normalized_part or None

    def _classify_ila_evidence(
        self,
        *,
        project_path: str,
        spec: IlaDebugMinimalSpec,
        capture_ready: bool,
    ) -> tuple[str, list[dict[str, object]], list[str], list[str], dict[str, object]]:
        focus_tokens = {
            str(item).strip().lower()
            for item in spec.analysis_focus
            if isinstance(item, str) and str(item).strip()
        }
        status = "passed" if capture_ready else "inconclusive"
        findings: list[dict[str, object]] = []
        classes: list[str] = []
        subject_refs: list[str] = []
        metrics: dict[str, object] = {
            "clock_domain_mapped": bool(spec.clock_domain),
            "path_group_mapped": bool(spec.path_group),
        }

        timing_like_tokens = {
            "timing_like_runtime_issue",
            "timing",
            "cdc",
            "throughput_stall",
            "latency",
            "metastability",
            "clock_glitch",
        }
        replayable_trace_tokens = {
            "reproducible_behavior_trace",
            "replayable_trace",
            "simulation_replay_candidate",
        }
        hardware_only_tokens = {
            "hardware_only_symptom",
            "hardware_only",
            "board_only_symptom",
        }
        functional_bug_tokens = {"functional_bug", "logic_bug", "protocol_bug", "semantic_bug"}
        insufficient_capture_tokens = {"insufficient_capture", "capture_incomplete", "no_visible_ila"}

        if spec.clock_domain:
            subject_refs.append(f"clock_domain:{spec.clock_domain}")
        if spec.path_group:
            subject_refs.append(f"path_group:{spec.path_group}")

        if focus_tokens & timing_like_tokens:
            classes.append("timing_like_runtime_issue")
            findings.append(
                self._evidence_finding(
                    category="timing_like_runtime_issue",
                    message=(
                        "ILA analysis focus indicates a runtime symptom that is more consistent with timing, "
                        "CDC, metastability, or throughput/latency instability."
                    ),
                    objects=[
                        item
                        for item in [project_path, spec.top_name, spec.ila_instance_name, spec.clock_domain, spec.path_group]
                        if isinstance(item, str) and item
                    ],
                    severity="warning",
                )
            )
        if focus_tokens & replayable_trace_tokens:
            classes.append("reproducible_behavior_trace")
            findings.append(
                self._evidence_finding(
                    category="reproducible_behavior_trace",
                    message=(
                        "ILA analysis focus indicates the captured hardware trace can be translated into "
                        "simulation stimuli, assertions, or expected-behavior checks."
                    ),
                    objects=[
                        item
                        for item in [project_path, spec.top_name, spec.ila_instance_name, spec.clock_domain, spec.path_group]
                        if isinstance(item, str) and item
                    ],
                    severity="warning",
                )
            )
        if focus_tokens & hardware_only_tokens:
            classes.append("hardware_only_symptom")
            findings.append(
                self._evidence_finding(
                    category="hardware_only_symptom",
                    message=(
                        "ILA analysis focus indicates a hardware-only symptom that may need simulation replay "
                        "or existing harness rerun for comparison."
                    ),
                    objects=[
                        item
                        for item in [project_path, spec.top_name, spec.ila_instance_name, spec.clock_domain, spec.path_group]
                        if isinstance(item, str) and item
                    ],
                    severity="warning",
                )
            )
        if focus_tokens & functional_bug_tokens:
            classes.append("functional_bug")
            findings.append(
                self._evidence_finding(
                    category="functional_bug",
                    message="ILA analysis focus indicates a reproducible functional issue rather than a timing-led runtime anomaly.",
                    objects=[
                        item
                        for item in [project_path, spec.top_name, spec.ila_instance_name, spec.clock_domain, spec.path_group]
                        if isinstance(item, str) and item
                    ],
                    severity="error",
                )
            )
        if (not capture_ready) or (focus_tokens & insufficient_capture_tokens):
            classes.append("insufficient_capture")
            findings.append(
                self._evidence_finding(
                    category="insufficient_capture",
                    message=(
                        "ILA capture evidence is not yet sufficient to support a timing or functional conclusion."
                        if capture_ready
                        else "Bitstream programming completed but no visible hardware ILA capture context is available yet."
                    ),
                    objects=[
                        item
                        for item in [project_path, spec.top_name, spec.ila_instance_name]
                        if isinstance(item, str) and item
                    ],
                    severity="warning",
                )
            )

        return status, findings, classes, subject_refs, metrics

    def _build_timing_to_design_ip_payload(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        timing_findings: list[dict[str, object]],
        timing_subject_refs: list[str],
        timing_metrics: dict[str, object],
    ) -> dict[str, object]:
        candidates, generation = self._generate_timing_to_design_ip_candidates(
            project=project,
            spec=spec,
            timing_findings=timing_findings,
            timing_subject_refs=timing_subject_refs,
            timing_metrics=timing_metrics,
        )
        return {
            "enabled": bool(candidates),
            "design_ip_candidates": [item.to_dict() for item in candidates],
            "candidate_generation": generation,
        }

    def _build_timing_to_design_block_design_payload(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        timing_findings: list[dict[str, object]],
        timing_subject_refs: list[str],
        timing_metrics: dict[str, object],
    ) -> dict[str, object]:
        candidates, generation = self._generate_timing_to_design_block_design_candidates(
            project=project,
            spec=spec,
            timing_findings=timing_findings,
            timing_subject_refs=timing_subject_refs,
            timing_metrics=timing_metrics,
        )
        return {
            "enabled": bool(candidates),
            "design_block_design_candidates": [item.to_dict() for item in candidates],
            "candidate_generation": generation,
        }

    def _generate_timing_to_design_ip_candidates(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        timing_findings: list[dict[str, object]],
        timing_subject_refs: list[str],
        timing_metrics: dict[str, object],
    ) -> tuple[list[TimingToDesignIpCandidateSpec], dict[str, object]]:
        finding_categories = {
            str(item.get("category")).strip()
            for item in timing_findings
            if isinstance(item, dict) and str(item.get("category", "")).strip()
        }
        hotspot_scope = str(timing_metrics.get("hotspot_scope") or "").strip().lower()
        hotspot_targets = self._extract_timing_subject_targets(
            explicit_targets=spec.hotspot_ip_candidates,
            subject_refs=timing_subject_refs,
            prefix="ip:",
        )
        generation: dict[str, object] = {
            "status": "not_applicable",
            "recommended_follow_up_domain": "ip",
            "hotspot_scope": hotspot_scope or None,
            "localized_target_count": len(hotspot_targets),
            "manual_input_gaps": [],
            "notes": [],
        }
        if "localized_hotspot" not in finding_categories:
            generation["notes"] = ["Timing evidence did not emit a localized hotspot finding for design-IP follow-up."]
            return [], generation
        if hotspot_scope not in {"ip", "managed_wrapper", "wrapper"}:
            generation["notes"] = ["Timing hotspot scope is not IP-scoped, so no design-IP candidate was generated."]
            return [], generation
        if not hotspot_targets:
            generation["status"] = "needs_user_input"
            generation["manual_input_gaps"] = ["timing_hotspot_target"]
            generation["notes"] = ["No unique IP hotspot target could be inferred from timing evidence."]
            return [], generation

        candidates = [
            self._make_timing_to_design_ip_candidate(
                project=project,
                spec=spec,
                hotspot_scope=hotspot_scope,
                target_ip=target_ip,
            )
            for target_ip in hotspot_targets
        ]
        generation["status"] = "generated"
        generation["generated_candidate_count"] = len(candidates)
        generation["managed_scope_proof"] = candidates[0].managed_scope_proof if len(candidates) == 1 else []
        generation["notes"] = list(
            dict.fromkeys(note for candidate in candidates for note in candidate.generation_notes if note)
        )
        return candidates, generation

    def _generate_timing_to_design_block_design_candidates(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        timing_findings: list[dict[str, object]],
        timing_subject_refs: list[str],
        timing_metrics: dict[str, object],
    ) -> tuple[list[TimingToDesignBlockDesignCandidateSpec], dict[str, object]]:
        finding_categories = {
            str(item.get("category")).strip()
            for item in timing_findings
            if isinstance(item, dict) and str(item.get("category", "")).strip()
        }
        hotspot_scope = str(timing_metrics.get("hotspot_scope") or "").strip().lower()
        hotspot_targets = self._extract_timing_subject_targets(
            explicit_targets=spec.hotspot_bd_candidates,
            subject_refs=timing_subject_refs,
            prefix="bd_region:",
        )
        generation: dict[str, object] = {
            "status": "not_applicable",
            "recommended_follow_up_domain": "block_design",
            "hotspot_scope": hotspot_scope or None,
            "localized_target_count": len(hotspot_targets),
            "manual_input_gaps": [],
            "notes": [],
        }
        if "localized_hotspot" not in finding_categories:
            generation["notes"] = [
                "Timing evidence did not emit a localized hotspot finding for design-block-design follow-up."
            ]
            return [], generation
        if hotspot_scope not in {"bd", "block_design", "interconnect", "clocking", "reset", "axi_fabric", "fabric"}:
            generation["notes"] = ["Timing hotspot scope is not block-design-scoped, so no BD candidate was generated."]
            return [], generation
        if not hotspot_targets:
            generation["status"] = "needs_user_input"
            generation["manual_input_gaps"] = ["timing_hotspot_bd_region"]
            generation["notes"] = ["No unique block-design hotspot region could be inferred from timing evidence."]
            return [], generation

        candidates = [
            self._make_timing_to_design_block_design_candidate(
                project=project,
                spec=spec,
                hotspot_scope=hotspot_scope,
                target_region=target_region,
            )
            for target_region in hotspot_targets
        ]
        generation["status"] = "generated"
        generation["generated_candidate_count"] = len(candidates)
        generation["managed_scope_proof"] = candidates[0].managed_scope_proof if len(candidates) == 1 else []
        generation["notes"] = list(
            dict.fromkeys(note for candidate in candidates for note in candidate.generation_notes if note)
        )
        return candidates, generation

    def _make_timing_to_design_ip_candidate(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        hotspot_scope: str,
        target_ip: str,
    ) -> TimingToDesignIpCandidateSpec:
        change_scope = self._timing_ip_change_scope(hotspot_scope)
        managed_scope_proof = self._timing_managed_ip_scope_proof(
            project=project,
            spec=spec,
            target_ip=target_ip,
            hotspot_scope=hotspot_scope,
        )
        risk_level = self._timing_design_ip_risk_hint(spec=spec)
        candidate_spec = {
            "ip_name": target_ip,
            "module_name": self._sanitize_name(target_ip),
            "description": (
                f"Timing follow-up scaffold for localized hotspot {target_ip}. "
                "Refine a managed parameter or local wrapper path instead of broad structural edits."
            ),
            "parameters": [
                {
                    "name": "TIMING_TUNING_LEVEL",
                    "default": "1",
                    "data_type": "integer",
                    "description": "Scaffold timing tuning knob inferred from localized hotspot evidence.",
                }
            ],
            "ports": [],
            "body_lines": [
                f"// Timing hotspot scaffold candidate for {target_ip}.",
                "// Replace this scaffold with a localized parameter or wrapper refinement.",
            ],
            "language": "verilog",
            "vendor": "fpga_mcp.local",
            "library": "user",
            "version": "1.0",
            "display_name": target_ip,
            "include_clock": True,
            "include_reset": True,
            "clock_name": "clk",
            "reset_name": "rst_n",
            "reset_active_low": True,
        }
        return TimingToDesignIpCandidateSpec(
            candidate_id=f"timing_ip_{self._sanitize_candidate_token(target_ip)}",
            target_ip=target_ip,
            spec=candidate_spec,
            change_scope=change_scope,
            ai_managed=bool(spec.ai_managed_target and not spec.user_owned_target),
            user_owned_target=spec.user_owned_target,
            affects_external_interface=spec.affects_external_interface,
            risk_level=risk_level,
            summary=f"Scaffold an IP-local timing follow-up for hotspot {target_ip}.",
            hotspot_scope=hotspot_scope,
            managed_scope_proof=managed_scope_proof,
            generation_notes=[
                "Candidate was generated from timing localized-hotspot evidence.",
                "Spec is a minimal scaffold and may still need confirmation or refinement before execution.",
            ],
        )

    def _make_timing_to_design_block_design_candidate(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        hotspot_scope: str,
        target_region: str,
    ) -> TimingToDesignBlockDesignCandidateSpec:
        change_scope = self._timing_block_design_change_scope(hotspot_scope)
        bd_name = self._infer_project_block_design_name(project)
        managed_scope_proof = self._timing_managed_block_design_scope_proof(
            project=project,
            spec=spec,
            target_region=target_region,
            hotspot_scope=hotspot_scope,
        )
        candidate_spec = {
            "bd_name": bd_name,
            "ip_instances": [self._timing_block_design_seed_ip(hotspot_scope, target_region)],
            "interface_connections": [],
            "net_connections": [],
            "assign_addresses": True,
            "generate_wrapper": True,
        }
        return TimingToDesignBlockDesignCandidateSpec(
            candidate_id=f"timing_bd_{self._sanitize_candidate_token(target_region)}",
            target_bd_region=target_region,
            spec=candidate_spec,
            change_scope=change_scope,
            ai_managed=bool(spec.ai_managed_target and not spec.user_owned_target),
            user_owned_target=spec.user_owned_target,
            affects_external_interface=spec.affects_external_interface,
            adds_external_ports=spec.adds_external_ports,
            modifies_address_map=spec.modifies_address_map,
            touches_clock_tree=bool(spec.touches_clock_tree or hotspot_scope == "clocking"),
            touches_system_topology=spec.touches_system_topology,
            risk_level=self._timing_design_block_design_risk_hint(spec=spec, hotspot_scope=hotspot_scope),
            summary=f"Scaffold a BD-local timing follow-up for hotspot region {target_region}.",
            hotspot_scope=hotspot_scope,
            managed_scope_proof=managed_scope_proof,
            generation_notes=[
                "Candidate was generated from timing localized-hotspot evidence.",
                "Block-design spec is seeded from hotspot scope heuristics and may need refinement before execution.",
            ],
        )

    def _extract_timing_subject_targets(
        self,
        *,
        explicit_targets: list[str],
        subject_refs: list[str],
        prefix: str,
    ) -> list[str]:
        values = [
            str(item).strip()
            for item in explicit_targets
            if isinstance(item, str) and str(item).strip()
        ]
        for subject_ref in subject_refs:
            if not isinstance(subject_ref, str) or not subject_ref.startswith(prefix):
                continue
            candidate = subject_ref[len(prefix) :].strip()
            if candidate:
                values.append(candidate)
        return list(dict.fromkeys(values))

    def _timing_managed_ip_scope_proof(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        target_ip: str,
        hotspot_scope: str,
    ) -> list[str]:
        proofs: list[str] = []
        if spec.ai_managed_target:
            proofs.append("timing_spec.ai_managed_target=true")
        if hotspot_scope:
            proofs.append(f"timing.hotspot_scope={hotspot_scope}")
        if target_ip in {
            Path(path).stem
            for path in project.sources
            if isinstance(path, str) and Path(path).suffix.lower() in {".v", ".sv", ".vhd", ".vhdl"}
        }:
            proofs.append(f"project.sources include {target_ip}")
        if target_ip in {
            str(item).strip()
            for item in spec.hotspot_ip_candidates
            if isinstance(item, str) and str(item).strip()
        }:
            proofs.append(f"timing_spec.hotspot_ip_candidates includes {target_ip}")
        return list(dict.fromkeys(proofs))

    def _timing_managed_block_design_scope_proof(
        self,
        *,
        project,
        spec: TimingClosureMinimalSpec,
        target_region: str,
        hotspot_scope: str,
    ) -> list[str]:
        proofs: list[str] = []
        if spec.ai_managed_target:
            proofs.append("timing_spec.ai_managed_target=true")
        if hotspot_scope:
            proofs.append(f"timing.hotspot_scope={hotspot_scope}")
        if any(isinstance(path, str) and Path(path).suffix.lower() == ".bd" for path in project.sources):
            proofs.append("project.sources include block_design")
        if target_region in {
            str(item).strip()
            for item in spec.hotspot_bd_candidates
            if isinstance(item, str) and str(item).strip()
        }:
            proofs.append(f"timing_spec.hotspot_bd_candidates includes {target_region}")
        return list(dict.fromkeys(proofs))

    def _timing_ip_change_scope(self, hotspot_scope: str) -> str:
        if hotspot_scope == "managed_wrapper":
            return "wrapper_only"
        if hotspot_scope == "wrapper":
            return "local_wrapper"
        return "parameter_or_wrapper_only"

    def _timing_block_design_change_scope(self, hotspot_scope: str) -> str:
        if hotspot_scope in {"interconnect", "axi_fabric", "fabric"}:
            return "internal_connection_or_param_only"
        if hotspot_scope == "reset":
            return "internal_connection_only"
        if hotspot_scope == "clocking":
            return "parameter_only"
        return "local_structure_only"

    def _timing_design_ip_risk_hint(self, *, spec: TimingClosureMinimalSpec) -> str:
        if spec.user_owned_target or spec.affects_external_interface or spec.requires_tradeoff_input:
            return "L4"
        return "L3"

    def _timing_design_block_design_risk_hint(self, *, spec: TimingClosureMinimalSpec, hotspot_scope: str) -> str:
        if (
            spec.user_owned_target
            or spec.affects_external_interface
            or spec.adds_external_ports
            or spec.modifies_address_map
            or spec.touches_clock_tree
            or spec.touches_system_topology
            or spec.requires_tradeoff_input
            or hotspot_scope == "clocking"
        ):
            return "L4"
        return "L3"

    def _infer_project_block_design_name(self, project) -> str:
        for source in project.sources:
            if isinstance(source, str) and Path(source).suffix.lower() == ".bd":
                return Path(source).stem
        if isinstance(project.top, str) and project.top.strip():
            return f"{self._sanitize_name(project.top)}_bd"
        return f"{self._sanitize_name(project.project_name)}_bd"

    def _timing_block_design_seed_ip(self, hotspot_scope: str, target_region: str) -> dict[str, object]:
        instance_name = self._sanitize_name(target_region) or "timing_region_0"
        if hotspot_scope in {"interconnect", "axi_fabric", "fabric"}:
            return {
                "instance_name": f"{instance_name}_smartconnect",
                "vlnv": "xilinx.com:ip:smartconnect:1.0",
                "properties": {},
            }
        if hotspot_scope == "clocking":
            return {
                "instance_name": f"{instance_name}_clk_wiz",
                "vlnv": "xilinx.com:ip:clk_wiz:6.0",
                "properties": {},
            }
        if hotspot_scope == "reset":
            return {
                "instance_name": f"{instance_name}_proc_sys_reset",
                "vlnv": "xilinx.com:ip:proc_sys_reset:5.0",
                "properties": {},
            }
        return {
            "instance_name": f"{instance_name}_util_vector_logic",
            "vlnv": "xilinx.com:ip:util_vector_logic:2.0",
            "properties": {},
        }

    def _classify_timing_evidence(
        self,
        *,
        project_path: str,
        spec: TimingClosureMinimalSpec,
    ) -> tuple[str, list[dict[str, object]], list[str], dict[str, object]]:
        focus_tokens = {
            str(item).strip().lower()
            for item in spec.analysis_focus
            if isinstance(item, str) and str(item).strip()
        }
        findings: list[dict[str, object]] = []
        subject_refs: list[str] = []
        hotspot_ip_candidates = [
            str(item).strip()
            for item in spec.hotspot_ip_candidates
            if isinstance(item, str) and str(item).strip()
        ]
        hotspot_bd_candidates = [
            str(item).strip()
            for item in spec.hotspot_bd_candidates
            if isinstance(item, str) and str(item).strip()
        ]
        for ip_name in hotspot_ip_candidates:
            subject_refs.append(f"ip:{ip_name}")
        for region_name in hotspot_bd_candidates:
            subject_refs.append(f"bd_region:{region_name}")

        localized_objects: list[str] = [*hotspot_ip_candidates, *hotspot_bd_candidates]
        if localized_objects or {"localized_hotspot", "hotspot"} & focus_tokens:
            findings.append(
                self._evidence_finding(
                    category="localized_hotspot",
                    message=(
                        "Timing analysis focus indicates the critical hotspot has been localized to one or more "
                        "IP- or block-design-scoped objects."
                    ),
                    objects=[project_path, *localized_objects] if localized_objects else [project_path],
                    severity="warning",
                )
            )
        if "constraint_gap" in focus_tokens:
            findings.append(
                self._evidence_finding(
                    category="constraint_gap",
                    message="Timing analysis indicates that a missing or weak constraint baseline is part of the current closure issue.",
                    objects=[project_path],
                    severity="warning",
                )
            )

        localized_target_count = len(hotspot_ip_candidates) or len(hotspot_bd_candidates)
        if hotspot_ip_candidates and hotspot_bd_candidates:
            localized_target_count = len(hotspot_ip_candidates) + len(hotspot_bd_candidates)
        status = "passed" if "localized_hotspot" in focus_tokens or localized_objects else "inconclusive"
        metrics: dict[str, object] = {
            "hotspot_scope": spec.hotspot_scope
            or ("ip" if hotspot_ip_candidates else "bd" if hotspot_bd_candidates else "constraint"),
            "localized_target_count": localized_target_count,
            "ai_managed_target": spec.ai_managed_target,
            "user_owned_target": spec.user_owned_target,
            "affects_external_interface": spec.affects_external_interface,
            "adds_external_ports": spec.adds_external_ports,
            "modifies_address_map": spec.modifies_address_map,
            "touches_clock_tree": spec.touches_clock_tree,
            "touches_system_topology": spec.touches_system_topology,
            "requires_tradeoff_input": spec.requires_tradeoff_input,
        }
        return status, findings, subject_refs, metrics

    def _utc_now(self) -> str:
        return datetime.now(UTC).isoformat().replace("+00:00", "Z")

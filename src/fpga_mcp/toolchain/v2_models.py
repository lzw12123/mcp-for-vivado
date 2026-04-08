from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


PortDirection = Literal["input", "output", "inout"]
PortKind = Literal["wire", "logic", "reg"]
HardwareLanguage = Literal["verilog", "systemverilog"]
BlockDesignConnectionKind = Literal["interface", "net"]
IlaClockSource = Literal["startup_cfgmclk"]


@dataclass(slots=True, frozen=True)
class CustomIpParameterSpec:
    name: str
    default: str
    data_type: str | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "default": self.default,
            "data_type": self.data_type,
            "description": self.description,
        }


@dataclass(slots=True, frozen=True)
class CustomIpPortSpec:
    name: str
    direction: PortDirection
    width_expr: str | None = None
    kind: PortKind = "wire"
    signed: bool = False
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "direction": self.direction,
            "width_expr": self.width_expr,
            "kind": self.kind,
            "signed": self.signed,
            "description": self.description,
        }


@dataclass(slots=True, frozen=True)
class CustomIpDesignSpec:
    ip_name: str
    module_name: str
    description: str
    parameters: list[CustomIpParameterSpec] = field(default_factory=list)
    ports: list[CustomIpPortSpec] = field(default_factory=list)
    body_lines: list[str] = field(default_factory=list)
    language: HardwareLanguage = "verilog"
    vendor: str = "fpga_mcp.local"
    library: str = "user"
    version: str = "1.0"
    display_name: str | None = None
    include_clock: bool = True
    include_reset: bool = True
    clock_name: str = "clk"
    reset_name: str = "rst_n"
    reset_active_low: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "ip_name": self.ip_name,
            "module_name": self.module_name,
            "description": self.description,
            "parameters": [item.to_dict() for item in self.parameters],
            "ports": [item.to_dict() for item in self.ports],
            "body_lines": self.body_lines,
            "language": self.language,
            "vendor": self.vendor,
            "library": self.library,
            "version": self.version,
            "display_name": self.display_name,
            "include_clock": self.include_clock,
            "include_reset": self.include_reset,
            "clock_name": self.clock_name,
            "reset_name": self.reset_name,
            "reset_active_low": self.reset_active_low,
        }


@dataclass(slots=True, frozen=True)
class SimulationMinimalSpec:
    simulation_top: str
    testbench_path_or_name: str
    runtime: str = "100ns"
    mode: str = "behavioral"
    signals: list[str] = field(default_factory=list)
    waveform: bool = True
    assertion_focus: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "simulation_top": self.simulation_top,
            "testbench_path_or_name": self.testbench_path_or_name,
            "runtime": self.runtime,
            "mode": self.mode,
            "signals": self.signals,
            "waveform": self.waveform,
            "assertion_focus": self.assertion_focus,
        }


@dataclass(slots=True, frozen=True)
class SimulationContextInventorySpec:
    inventory_id: str
    workflow_id: str
    sim_top_ref: str
    testbench_refs: list[str] = field(default_factory=list)
    default_testbench_ref: str | None = None
    expected_behavior_refs: list[str] = field(default_factory=list)
    stimulus_mapping_refs: list[str] = field(default_factory=list)
    runtime: str = "all"
    mode: str = "behavioral"
    waveform: bool = True
    signals: list[str] = field(default_factory=list)
    assertion_focus: list[str] = field(default_factory=list)
    updated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "inventory_id": self.inventory_id,
            "workflow_id": self.workflow_id,
            "sim_top_ref": self.sim_top_ref,
            "simulation_top": self.sim_top_ref,
            "testbench_refs": self.testbench_refs,
            "default_testbench_ref": self.default_testbench_ref,
            "expected_behavior_refs": self.expected_behavior_refs,
            "stimulus_mapping_refs": self.stimulus_mapping_refs,
            "runtime": self.runtime,
            "mode": self.mode,
            "waveform": self.waveform,
            "signals": self.signals,
            "assertion_focus": self.assertion_focus,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True, frozen=True)
class CoverageInventorySpec:
    inventory_id: str
    workflow_id: str
    sim_top_ref: str
    testbench_refs: list[str] = field(default_factory=list)
    default_testbench_ref: str | None = None
    expected_behavior_refs: list[str] = field(default_factory=list)
    stimulus_mapping_refs: list[str] = field(default_factory=list)
    supported_scopes: list[str] = field(default_factory=list)
    block_design_refs: list[str] = field(default_factory=list)
    functional_surface_refs: list[str] = field(default_factory=list)
    interface_surface_refs: list[str] = field(default_factory=list)
    interface_path_refs: list[str] = field(default_factory=list)
    bd_topology_refs: list[str] = field(default_factory=list)
    updated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "inventory_id": self.inventory_id,
            "workflow_id": self.workflow_id,
            "sim_top_ref": self.sim_top_ref,
            "testbench_refs": self.testbench_refs,
            "default_testbench_ref": self.default_testbench_ref,
            "expected_behavior_refs": self.expected_behavior_refs,
            "stimulus_mapping_refs": self.stimulus_mapping_refs,
            "supported_scopes": self.supported_scopes,
            "block_design_refs": self.block_design_refs,
            "functional_surface_refs": self.functional_surface_refs,
            "interface_surface_refs": self.interface_surface_refs,
            "interface_path_refs": self.interface_path_refs,
            "bd_topology_refs": self.bd_topology_refs,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True, frozen=True)
class CoverageProofSpec:
    coverage_proof_id: str
    workflow_id: str
    target_domain: str
    target_object_refs: list[str] = field(default_factory=list)
    coverage_scope: str = "unit_testbench"
    testbench_ref: str = ""
    sim_top_ref: str = ""
    expected_behavior_ref: str = ""
    stimulus_mapping_ref: str = ""
    proof_source: str = "adapter_reported"
    proof_strength: str = "weak"
    gaps: list[str] = field(default_factory=list)
    gap_codes: list[str] = field(default_factory=list)
    gap_families: list[str] = field(default_factory=list)
    block_design_refs: list[str] = field(default_factory=list)
    functional_surface_refs: list[str] = field(default_factory=list)
    interface_surface_refs: list[str] = field(default_factory=list)
    interface_path_refs: list[str] = field(default_factory=list)
    bd_topology_refs: list[str] = field(default_factory=list)
    alignment_strategy: str = "coarse_target_ref_match"
    alignment_confidence: str = "conservative"
    oracle_contract_validation_ref: str = ""
    stimulus_contract_validation_ref: str = ""
    validated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "coverage_proof_id": self.coverage_proof_id,
            "workflow_id": self.workflow_id,
            "target_domain": self.target_domain,
            "target_object_refs": self.target_object_refs,
            "coverage_scope": self.coverage_scope,
            "testbench_ref": self.testbench_ref,
            "sim_top_ref": self.sim_top_ref,
            "expected_behavior_ref": self.expected_behavior_ref,
            "stimulus_mapping_ref": self.stimulus_mapping_ref,
            "proof_source": self.proof_source,
            "proof_strength": self.proof_strength,
            "gaps": self.gaps,
            "gap_codes": self.gap_codes,
            "gap_families": self.gap_families,
            "block_design_refs": self.block_design_refs,
            "functional_surface_refs": self.functional_surface_refs,
            "interface_surface_refs": self.interface_surface_refs,
            "interface_path_refs": self.interface_path_refs,
            "bd_topology_refs": self.bd_topology_refs,
            "alignment_strategy": self.alignment_strategy,
            "alignment_confidence": self.alignment_confidence,
            "oracle_contract_validation_ref": self.oracle_contract_validation_ref,
            "stimulus_contract_validation_ref": self.stimulus_contract_validation_ref,
            "validated_at": self.validated_at,
        }


@dataclass(slots=True, frozen=True)
class ContractValidationSpec:
    validation_ref: str
    contract_ref: str
    contract_kind: str
    contract_source: str
    contract_scope: str
    binding_mode: str
    validation_status: str
    validation_basis_ref: str
    validation_gap_codes: list[str] = field(default_factory=list)
    oracle_semantic_class: str | None = None
    oracle_observation_scope: str | None = None
    oracle_strictness: str | None = None
    stimulus_semantic_class: str | None = None
    stimulus_drive_scope: str | None = None
    stimulus_determinism: str | None = None
    semantic_validation_status: str = "conservative"
    semantic_basis_ref: str = ""
    semantic_gap_codes: list[str] = field(default_factory=list)
    referent_ref: str = ""
    summary: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "validation_ref": self.validation_ref,
            "contract_ref": self.contract_ref,
            "contract_kind": self.contract_kind,
            "contract_source": self.contract_source,
            "contract_scope": self.contract_scope,
            "binding_mode": self.binding_mode,
            "validation_status": self.validation_status,
            "validation_basis_ref": self.validation_basis_ref,
            "validation_gap_codes": self.validation_gap_codes,
            "oracle_semantic_class": self.oracle_semantic_class,
            "oracle_observation_scope": self.oracle_observation_scope,
            "oracle_strictness": self.oracle_strictness,
            "stimulus_semantic_class": self.stimulus_semantic_class,
            "stimulus_drive_scope": self.stimulus_drive_scope,
            "stimulus_determinism": self.stimulus_determinism,
            "semantic_validation_status": self.semantic_validation_status,
            "semantic_basis_ref": self.semantic_basis_ref,
            "semantic_gap_codes": self.semantic_gap_codes,
            "referent_ref": self.referent_ref,
            "summary": self.summary,
        }


@dataclass(slots=True, frozen=True)
class AuthoredContentReferentSpec:
    referent_ref: str
    contract_validation_ref: str
    contract_ref: str
    referent_kind: str
    referent_origin: str
    referent_scope: str
    referent_surface_refs: list[str] = field(default_factory=list)
    referent_reuse_mode: str = "compatibility_reuse"
    referent_stability: str = "conservative"
    referent_basis_ref: str = ""
    referent_gap_codes: list[str] = field(default_factory=list)
    summary: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "referent_ref": self.referent_ref,
            "contract_validation_ref": self.contract_validation_ref,
            "contract_ref": self.contract_ref,
            "referent_kind": self.referent_kind,
            "referent_origin": self.referent_origin,
            "referent_scope": self.referent_scope,
            "referent_surface_refs": self.referent_surface_refs,
            "referent_reuse_mode": self.referent_reuse_mode,
            "referent_stability": self.referent_stability,
            "referent_basis_ref": self.referent_basis_ref,
            "referent_gap_codes": self.referent_gap_codes,
            "summary": self.summary,
        }


@dataclass(slots=True, frozen=True)
class SimulationToIlaReplayCandidateSpec:
    candidate_id: str
    simulation_top: str
    testbench_path_or_name: str
    runtime_symptom_summary: str
    probe_mapping: list[str] = field(default_factory=list)
    supported_trigger_kinds: list[str] = field(default_factory=list)
    translation_mode: str = "observe_existing_probe_set"
    summary: str | None = None
    hw_target_substring: str | None = None
    device_part: str | None = None
    reuse_existing_capture_config: bool = True
    reuse_existing_ila_setup: bool = True
    writes_debug_assets: bool = False
    reconfigures_existing_capture: bool = False
    risk_level: str = "L2"
    symptom_signals: list[str] = field(default_factory=list)
    generation_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "simulation_top": self.simulation_top,
            "testbench_path_or_name": self.testbench_path_or_name,
            "runtime_symptom_summary": self.runtime_symptom_summary,
            "probe_mapping": self.probe_mapping,
            "supported_trigger_kinds": self.supported_trigger_kinds,
            "translation_mode": self.translation_mode,
            "summary": self.summary,
            "hw_target_substring": self.hw_target_substring,
            "device_part": self.device_part,
            "reuse_existing_capture_config": self.reuse_existing_capture_config,
            "reuse_existing_ila_setup": self.reuse_existing_ila_setup,
            "writes_debug_assets": self.writes_debug_assets,
            "reconfigures_existing_capture": self.reconfigures_existing_capture,
            "risk_level": self.risk_level,
            "symptom_signals": self.symptom_signals,
            "generation_notes": self.generation_notes,
        }


@dataclass(slots=True, frozen=True)
class DesignBlockDesignToSimulationCandidateSpec:
    candidate_id: str
    simulation_top: str
    testbench_path_or_name: str
    coverage_scope: str
    expected_behavior_ref: str
    stimulus_mapping_ref: str
    simulation_context_inventory_ref: str
    coverage_inventory_ref: str
    coverage_proof_refs: list[str] = field(default_factory=list)
    last_post_design_simulation_ref: str | None = None
    post_design_functional_policy_ref: str | None = None
    translation_mode: str = "rerun_existing_test"
    follow_up_class: str = "post_design_functional_revalidation"
    target_object_refs: list[str] = field(default_factory=list)
    block_design_refs: list[str] = field(default_factory=list)
    functional_surface_refs: list[str] = field(default_factory=list)
    interface_surface_refs: list[str] = field(default_factory=list)
    interface_path_refs: list[str] = field(default_factory=list)
    bd_topology_refs: list[str] = field(default_factory=list)
    oracle_refs: list[str] = field(default_factory=list)
    stimulus_refs: list[str] = field(default_factory=list)
    gap_codes: list[str] = field(default_factory=list)
    gap_families: list[str] = field(default_factory=list)
    recommended_confirmation_gap_codes: list[str] = field(default_factory=list)
    recommended_blocked_gap_codes: list[str] = field(default_factory=list)
    target_alignment_mode: str = "surface_and_bd_ref_match"
    target_alignment_confidence: str = "conservative"
    writes_user_assets: bool = False
    overrides_existing_test_assets: bool = False
    proof_strength: str = "weak"
    proof_source: str = "adapter_reported"
    risk_level: str = "L2"
    coverage_source_priority: str = "ref_first"
    summary: str | None = None
    generation_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "simulation_top": self.simulation_top,
            "testbench_path_or_name": self.testbench_path_or_name,
            "coverage_scope": self.coverage_scope,
            "expected_behavior_ref": self.expected_behavior_ref,
            "stimulus_mapping_ref": self.stimulus_mapping_ref,
            "simulation_context_inventory_ref": self.simulation_context_inventory_ref,
            "coverage_inventory_ref": self.coverage_inventory_ref,
            "coverage_proof_refs": self.coverage_proof_refs,
            "last_post_design_simulation_ref": self.last_post_design_simulation_ref,
            "post_design_functional_policy_ref": self.post_design_functional_policy_ref,
            "translation_mode": self.translation_mode,
            "follow_up_class": self.follow_up_class,
            "target_object_refs": self.target_object_refs,
            "block_design_refs": self.block_design_refs,
            "functional_surface_refs": self.functional_surface_refs,
            "interface_surface_refs": self.interface_surface_refs,
            "interface_path_refs": self.interface_path_refs,
            "bd_topology_refs": self.bd_topology_refs,
            "oracle_refs": self.oracle_refs,
            "stimulus_refs": self.stimulus_refs,
            "gap_codes": self.gap_codes,
            "gap_families": self.gap_families,
            "recommended_confirmation_gap_codes": self.recommended_confirmation_gap_codes,
            "recommended_blocked_gap_codes": self.recommended_blocked_gap_codes,
            "target_alignment_mode": self.target_alignment_mode,
            "target_alignment_confidence": self.target_alignment_confidence,
            "writes_user_assets": self.writes_user_assets,
            "overrides_existing_test_assets": self.overrides_existing_test_assets,
            "proof_strength": self.proof_strength,
            "proof_source": self.proof_source,
            "risk_level": self.risk_level,
            "coverage_source_priority": self.coverage_source_priority,
            "summary": self.summary,
            "generation_notes": self.generation_notes,
        }


@dataclass(slots=True, frozen=True)
class TimingToDesignIpCandidateSpec:
    candidate_id: str
    target_ip: str
    spec: dict[str, Any]
    change_scope: str = "parameter_or_wrapper_only"
    ai_managed: bool = False
    user_owned_target: bool = False
    affects_external_interface: bool = False
    risk_level: str = "L3"
    summary: str | None = None
    recommended_follow_up_domain: str = "ip"
    hotspot_scope: str | None = None
    managed_scope_proof: list[str] = field(default_factory=list)
    supported_trigger_kinds: list[str] = field(default_factory=lambda: ["timing.localized_hotspot"])
    generation_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "target_ip": self.target_ip,
            "spec": self.spec,
            "change_scope": self.change_scope,
            "ai_managed": self.ai_managed,
            "user_owned_target": self.user_owned_target,
            "affects_external_interface": self.affects_external_interface,
            "risk_level": self.risk_level,
            "summary": self.summary,
            "recommended_follow_up_domain": self.recommended_follow_up_domain,
            "hotspot_scope": self.hotspot_scope,
            "managed_scope_proof": self.managed_scope_proof,
            "supported_trigger_kinds": self.supported_trigger_kinds,
            "generation_notes": self.generation_notes,
        }


@dataclass(slots=True, frozen=True)
class TimingToDesignBlockDesignCandidateSpec:
    candidate_id: str
    target_bd_region: str
    spec: dict[str, Any]
    change_scope: str = "internal_connection_or_param_only"
    ai_managed: bool = False
    user_owned_target: bool = False
    affects_external_interface: bool = False
    adds_external_ports: bool = False
    modifies_address_map: bool = False
    touches_clock_tree: bool = False
    touches_system_topology: bool = False
    risk_level: str = "L3"
    summary: str | None = None
    recommended_follow_up_domain: str = "block_design"
    hotspot_scope: str | None = None
    managed_scope_proof: list[str] = field(default_factory=list)
    supported_trigger_kinds: list[str] = field(default_factory=lambda: ["timing.localized_hotspot"])
    generation_notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "target_bd_region": self.target_bd_region,
            "spec": self.spec,
            "change_scope": self.change_scope,
            "ai_managed": self.ai_managed,
            "user_owned_target": self.user_owned_target,
            "affects_external_interface": self.affects_external_interface,
            "adds_external_ports": self.adds_external_ports,
            "modifies_address_map": self.modifies_address_map,
            "touches_clock_tree": self.touches_clock_tree,
            "touches_system_topology": self.touches_system_topology,
            "risk_level": self.risk_level,
            "summary": self.summary,
            "recommended_follow_up_domain": self.recommended_follow_up_domain,
            "hotspot_scope": self.hotspot_scope,
            "managed_scope_proof": self.managed_scope_proof,
            "supported_trigger_kinds": self.supported_trigger_kinds,
            "generation_notes": self.generation_notes,
        }


@dataclass(slots=True, frozen=True)
class TimingClosureMinimalSpec:
    goal: str
    constraint_strategy: str
    candidate_constraints: list[str] = field(default_factory=list)
    report_scope: str = "full"
    rerun_implementation: bool = True
    jobs: int = 4
    analysis_focus: list[str] = field(default_factory=list)
    hotspot_ip_candidates: list[str] = field(default_factory=list)
    hotspot_bd_candidates: list[str] = field(default_factory=list)
    hotspot_scope: str | None = None
    ai_managed_target: bool = False
    user_owned_target: bool = False
    affects_external_interface: bool = False
    adds_external_ports: bool = False
    modifies_address_map: bool = False
    touches_clock_tree: bool = False
    touches_system_topology: bool = False
    requires_tradeoff_input: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "constraint_strategy": self.constraint_strategy,
            "candidate_constraints": self.candidate_constraints,
            "report_scope": self.report_scope,
            "rerun_implementation": self.rerun_implementation,
            "jobs": self.jobs,
            "analysis_focus": self.analysis_focus,
            "hotspot_ip_candidates": self.hotspot_ip_candidates,
            "hotspot_bd_candidates": self.hotspot_bd_candidates,
            "hotspot_scope": self.hotspot_scope,
            "ai_managed_target": self.ai_managed_target,
            "user_owned_target": self.user_owned_target,
            "affects_external_interface": self.affects_external_interface,
            "adds_external_ports": self.adds_external_ports,
            "modifies_address_map": self.modifies_address_map,
            "touches_clock_tree": self.touches_clock_tree,
            "touches_system_topology": self.touches_system_topology,
            "requires_tradeoff_input": self.requires_tradeoff_input,
        }


@dataclass(slots=True, frozen=True)
class BlockDesignIpSpec:
    instance_name: str
    vlnv: str
    properties: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "instance_name": self.instance_name,
            "vlnv": self.vlnv,
            "properties": self.properties,
        }


@dataclass(slots=True, frozen=True)
class BlockDesignConnectionSpec:
    kind: BlockDesignConnectionKind
    source: str
    target: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "source": self.source,
            "target": self.target,
        }


@dataclass(slots=True, frozen=True)
class BlockDesignMinimalSpec:
    bd_name: str
    ip_instances: list[BlockDesignIpSpec] = field(default_factory=list)
    interface_connections: list[BlockDesignConnectionSpec] = field(default_factory=list)
    net_connections: list[BlockDesignConnectionSpec] = field(default_factory=list)
    assign_addresses: bool = True
    generate_wrapper: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "bd_name": self.bd_name,
            "ip_instances": [item.to_dict() for item in self.ip_instances],
            "interface_connections": [item.to_dict() for item in self.interface_connections],
            "net_connections": [item.to_dict() for item in self.net_connections],
            "assign_addresses": self.assign_addresses,
            "generate_wrapper": self.generate_wrapper,
        }


@dataclass(slots=True, frozen=True)
class AdapterInterfaceDraft:
    name: str
    summary: str
    required_inputs: list[str]
    optional_inputs: list[str]
    outputs: list[str]
    artifact_root: str
    notes: list[str] = field(default_factory=list)
    depends_on_architecture_contract: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "summary": self.summary,
            "required_inputs": self.required_inputs,
            "optional_inputs": self.optional_inputs,
            "outputs": self.outputs,
            "artifact_root": self.artifact_root,
            "notes": self.notes,
            "depends_on_architecture_contract": self.depends_on_architecture_contract,
        }


@dataclass(slots=True, frozen=True)
class NativeIlaMinimalSpec:
    top_name: str = "ila_demo_top"
    ila_core_name: str = "ila_0"
    ila_instance_name: str = "u_ila_0"
    counter_width: int = 32
    sample_depth: int = 1024
    clock_source: IlaClockSource = "startup_cfgmclk"
    manifest_name: str = "fpga_mcp_ila_manifest.json"

    @property
    def probe_width(self) -> int:
        return self.counter_width

    def to_dict(self) -> dict[str, Any]:
        return {
            "top_name": self.top_name,
            "ila_core_name": self.ila_core_name,
            "ila_instance_name": self.ila_instance_name,
            "counter_width": self.counter_width,
            "probe_width": self.probe_width,
            "sample_depth": self.sample_depth,
            "clock_source": self.clock_source,
            "manifest_name": self.manifest_name,
        }


@dataclass(slots=True, frozen=True)
class IlaDebugMinimalSpec:
    hw_server_url: str
    hw_target_substring: str | None = None
    device_part: str = "xc7z020"
    jobs: int = 4
    program_after_build: bool = True
    top_name: str = "ila_demo_top"
    ila_core_name: str = "ila_0"
    ila_instance_name: str = "u_ila_0"
    counter_width: int = 32
    sample_depth: int = 1024
    clock_source: IlaClockSource = "startup_cfgmclk"
    manifest_name: str = "fpga_mcp_ila_manifest.json"
    analysis_focus: tuple[str, ...] = ()
    clock_domain: str | None = None
    path_group: str | None = None

    def to_native_spec(self) -> NativeIlaMinimalSpec:
        return NativeIlaMinimalSpec(
            top_name=self.top_name,
            ila_core_name=self.ila_core_name,
            ila_instance_name=self.ila_instance_name,
            counter_width=self.counter_width,
            sample_depth=self.sample_depth,
            clock_source=self.clock_source,
            manifest_name=self.manifest_name,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "hw_server_url": self.hw_server_url,
            "hw_target_substring": self.hw_target_substring,
            "device_part": self.device_part,
            "jobs": self.jobs,
            "program_after_build": self.program_after_build,
            "top_name": self.top_name,
            "ila_core_name": self.ila_core_name,
            "ila_instance_name": self.ila_instance_name,
            "counter_width": self.counter_width,
            "sample_depth": self.sample_depth,
            "clock_source": self.clock_source,
            "manifest_name": self.manifest_name,
            "analysis_focus": list(self.analysis_focus),
            "clock_domain": self.clock_domain,
            "path_group": self.path_group,
        }

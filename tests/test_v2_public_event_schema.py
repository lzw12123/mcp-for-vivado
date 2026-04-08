from __future__ import annotations

import json
import unittest
from pathlib import Path


class V2PublicEventSchemaTests(unittest.TestCase):
    def test_transition_explicit_subset_contains_coverage_and_referent_candidates(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition = schema["properties"]["extensions"]["properties"]["transition"]
        transition_properties = set(transition["properties"].keys())

        self.assertEqual(
            transition_properties,
            {
                "coverage_scope",
                "coverage_assessment_ref",
                "used_testbench_ref",
                "trigger_kind",
                "follow_up_class",
                "trigger_ref",
                "referent_scope",
                "referent_reuse_mode",
                "referent_stability",
            },
        )
        self.assertTrue(transition["additionalProperties"])
        self.assertNotIn("expected_behavior_ref", transition_properties)
        self.assertNotIn("stimulus_mapping_ref", transition_properties)

    def test_oracle_stimulus_contract_fields_remain_semantic_freeze(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition_properties = set(
            schema["properties"]["extensions"]["properties"]["transition"]["properties"].keys()
        )

        self.assertNotIn("expected_behavior_ref", transition_properties)
        self.assertNotIn("stimulus_mapping_ref", transition_properties)
        self.assertNotIn("contract_kind", transition_properties)
        self.assertNotIn("contract_source", transition_properties)
        self.assertNotIn("contract_scope", transition_properties)
        self.assertNotIn("binding_mode", transition_properties)
        self.assertNotIn("validation_status", transition_properties)
        self.assertNotIn("validation_basis_ref", transition_properties)
        self.assertNotIn("validation_gap_codes", transition_properties)

    def test_semantic_validation_fields_remain_semantic_freeze(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition_properties = set(
            schema["properties"]["extensions"]["properties"]["transition"]["properties"].keys()
        )

        self.assertNotIn("oracle_semantic_class", transition_properties)
        self.assertNotIn("oracle_observation_scope", transition_properties)
        self.assertNotIn("oracle_strictness", transition_properties)
        self.assertNotIn("stimulus_semantic_class", transition_properties)
        self.assertNotIn("stimulus_drive_scope", transition_properties)
        self.assertNotIn("stimulus_determinism", transition_properties)
        self.assertNotIn("semantic_validation_status", transition_properties)
        self.assertNotIn("semantic_basis_ref", transition_properties)
        self.assertNotIn("semantic_gap_codes", transition_properties)

    def test_referent_freeze_fields_remain_semantic_freeze(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition_properties = set(
            schema["properties"]["extensions"]["properties"]["transition"]["properties"].keys()
        )

        self.assertNotIn("referent_kind", transition_properties)
        self.assertNotIn("referent_origin", transition_properties)
        self.assertNotIn("referent_surface_refs", transition_properties)
        self.assertNotIn("referent_basis_ref", transition_properties)
        self.assertNotIn("referent_gap_codes", transition_properties)

    def test_authored_content_ref_candidate_subset_is_explicit_and_limited(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition_properties = set(
            schema["properties"]["extensions"]["properties"]["transition"]["properties"].keys()
        )

        self.assertIn("referent_scope", transition_properties)
        self.assertIn("referent_reuse_mode", transition_properties)
        self.assertIn("referent_stability", transition_properties)
        self.assertNotIn("referent_origin", transition_properties)
        self.assertNotIn("referent_basis_ref", transition_properties)
        self.assertNotIn("referent_gap_codes", transition_properties)

        transition_schema = schema["properties"]["extensions"]["properties"]["transition"]["properties"]
        self.assertEqual(transition_schema["referent_scope"]["type"], ["string", "null"])
        self.assertEqual(transition_schema["referent_reuse_mode"]["type"], ["string", "null"])
        self.assertEqual(transition_schema["referent_stability"]["type"], ["string", "null"])

    def test_authored_content_ref_candidate_subset_has_frozen_value_sets_and_optional_presence(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition = schema["properties"]["extensions"]["properties"]["transition"]
        transition_properties = transition["properties"]

        self.assertNotIn("required", transition)
        self.assertEqual(
            transition_properties["referent_scope"]["enum"],
            ["unit", "integration", "system", None],
        )
        self.assertEqual(
            transition_properties["referent_reuse_mode"]["enum"],
            ["direct_reuse", "proof_pinned_reuse", "candidate_reuse", "compatibility_reuse", None],
        )
        self.assertEqual(
            transition_properties["referent_stability"]["enum"],
            ["stable", "conservative", "ambiguous", "invalid", None],
        )

    def test_referent_event_type_presence_freeze_uses_conditional_rules(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        self.assertIn("allOf", schema)
        self.assertEqual(len(schema["allOf"]), 3)

    def test_referent_event_type_presence_freeze_targets_only_three_event_types(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        targeted = set()
        for clause in schema["allOf"]:
            targeted.add(clause["if"]["properties"]["event_type"]["const"])
            self.assertEqual(
                clause["then"]["properties"]["extensions"]["required"],
                ["transition"],
            )
            self.assertEqual(
                clause["then"]["properties"]["extensions"]["properties"]["transition"]["required"],
                ["referent_scope", "referent_reuse_mode", "referent_stability"],
            )

        self.assertEqual(
            targeted,
            {"action_proposed", "requires_confirmation", "requires_user_input"},
        )

    def test_referent_presence_freeze_is_not_global_required(self) -> None:
        schema_path = (
            Path(__file__).resolve().parents[1]
            / "schemas"
            / "mcp"
            / "v2-public-workflow-event.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))

        transition = schema["properties"]["extensions"]["properties"]["transition"]
        self.assertNotIn("required", transition)
        self.assertNotIn("required", schema["properties"]["extensions"])


if __name__ == "__main__":
    unittest.main()

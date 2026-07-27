from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from validate_formation_sample import SCHEMA_PATH, dataset_errors, semantic_errors


EXAMPLE_PATH = Path(__file__).parent / "examples" / "i2i_global_local_semantic.json"


class FormationSampleValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())
        cls.example = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))

    def test_example_passes_schema_and_semantic_validation(self) -> None:
        self.assertEqual(list(self.validator.iter_errors(self.example)), [])
        self.assertEqual(semantic_errors(self.example), [])

    def test_unknown_reference_is_rejected(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["events"][0]["input_node_ids"] = ["node:missing"]
        self.assertTrue(
            any("unknown node" in message for message in semantic_errors(record))
        )

    def test_cycle_is_rejected(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["nodes"][0]["lineage_parent_ids"] = [
            "node:observed_000001"
        ]
        self.assertIn("formation graph contains a cycle", semantic_errors(record))

    def test_non_observed_map_cannot_retain_a_mask(self) -> None:
        record = copy.deepcopy(self.example)
        entry = record["dense_labels"]["model_targets"]["S"]
        entry["status"] = "unknown"
        entry["reason"] = "test mutation"
        self.assertTrue(
            any("must not have mask_asset_id" in message for message in semantic_errors(record))
        )

    def test_t2i_requires_undefined_semantic_target(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["history_label"] = "text_to_image"
        errors = semantic_errors(record)
        self.assertTrue(any("model_to_digital_ai_generation" in item for item in errors))
        self.assertTrue(any("S.status=undefined" in item for item in errors))

    def test_public_release_requires_verified_rights(self) -> None:
        record = copy.deepcopy(self.example)
        record["rights"]["release_status"] = "public_redistribution_allowed"
        errors = semantic_errors(record)
        self.assertTrue(any("rights record to be verified" in item for item in errors))
        self.assertTrue(any("public_redistribution=true" in item for item in errors))

    def test_inpaint_requires_outside_mask_identity_check(self) -> None:
        record = copy.deepcopy(self.example)
        record["formation"]["history_label"] = "inpaint_pixel_local"
        record["formation"]["events"][0]["event_type"] = "local_ai_edit"
        record["formation"]["events"][0]["scope"] = "local"
        errors = semantic_errors(record)
        self.assertTrue(
            any("outside_mask_pixel_identity_pre_postprocess" in item for item in errors)
        )

    def test_source_asset_cannot_cross_splits(self) -> None:
        second = copy.deepcopy(self.example)
        second["sample_id"] = "fhv1:00000002"
        second["split"]["name"] = "test"
        second["split"]["lineage_group_id"] = "lineage:other"
        second["split"]["semantic_group_id"] = "semantic:other"
        second["split"]["paired_group_id"] = "pair:other"
        errors = dataset_errors([self.example, second])
        self.assertTrue(any("source asset" in item and "crosses splits" in item for item in errors))


if __name__ == "__main__":
    unittest.main()

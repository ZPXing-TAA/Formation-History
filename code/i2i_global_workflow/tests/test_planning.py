from __future__ import annotations

import copy
import json
import tempfile
import unittest
from collections import Counter, defaultdict
from pathlib import Path

from jsonschema import Draft202012Validator

from i2i_global_workflow.io import file_sha256, read_json, read_jsonl, write_json, write_jsonl
from i2i_global_workflow.planning import build_qualification_plan


WORKFLOW_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = WORKFLOW_ROOT / "registries" / "editors.json"
SCHEMA_ROOT = WORKFLOW_ROOT / "schemas"


class QualificationPlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.assignments_path = self.root / "semantic_assignments.jsonl"
        self.sources_path = self.root / "source_manifest.jsonl"
        self.config_path = self.root / "config.json"
        assignments: list[dict[str, object]] = []
        sources: list[dict[str, object]] = []
        for dataset_id, prefix in (("raise", "raise:r"), ("fivek", "fivek:a")):
            for index in range(400):
                lineage = f"{prefix}{index:04d}"
                semantic_group = f"semantic:{dataset_id}:{index:04d}"
                split = ("train", "validation", "test")[index % 3]
                assignments.append(
                    {
                        "schema_version": "raise_fivek_semantic_assignment_v1",
                        "scope_index": len(assignments),
                        "dataset_id": dataset_id,
                        "lineage_root_id": lineage,
                        "semantic_group_id": semantic_group,
                        "cluster_id": index % 64,
                        "split": split,
                    }
                )
                sources.append(
                    {
                        "schema_version": "semantic_embedding_input_manifest_v1",
                        "dataset_id": dataset_id,
                        "image_id": lineage,
                        "image_path": f"/frozen/{dataset_id}/{index:04d}.jpg",
                        "proxy_sha256": f"{index + (0 if dataset_id == 'raise' else 1000):064x}",
                        "semantic_group_id": semantic_group,
                        "split": split,
                    }
                )
        write_jsonl(self.assignments_path, assignments)
        write_jsonl(self.sources_path, sources)
        registry = read_json(REGISTRY_PATH)
        config_editors = []
        for editor in registry["editors"]:
            item = {
                "editor_id": editor["editor_id"],
                "model_id": editor["model"]["model_id"],
            }
            if editor["model"].get("revision") is not None:
                item["revision"] = editor["model"]["revision"]
            config_editors.append(item)
        config = {
            "plan_id": "part4-test-v1",
            "counts": {
                "initial_primary_shared_anchor_count": 300,
                "initial_reserve_anchor_count": 300,
            },
            "source_policy": {
                "semantic_assignment_sha256": file_sha256(self.assignments_path),
                "source_manifest_sha256": file_sha256(self.sources_path),
                "semantic_assignment_record_count": 800,
                "semantic_assignment_records_by_dataset": {
                    "RAISE": 400,
                    "MIT-Adobe FiveK": 400,
                },
                "semantic_cluster_count": 64,
                "selection_seed": 20260726,
                "current_qualification_datasets": ["RAISE", "MIT-Adobe FiveK"],
            },
            "qualification_pilot": {
                "anchor_count_min": 12,
                "anchor_count_max": 20,
                "default_anchor_count": 16,
            },
            "editors": config_editors,
            "workflow_contracts": {
                "editor_registry": "code/i2i_global_workflow/registries/editors.json"
            },
        }
        write_json(self.config_path, config)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _build(self, name: str) -> tuple[Path, dict[str, object]]:
        output = self.root / name
        report = build_qualification_plan(
            self.assignments_path,
            self.sources_path,
            self.config_path,
            REGISTRY_PATH,
            output,
        )
        return output, report

    def test_exact_counts_disjoint_lineages_and_pending_split(self) -> None:
        output, report = self._build("first")
        self.assertEqual(
            report["audit"]["counts"],
            {
                "pilot_anchors": 16,
                "primary_anchors": 300,
                "reserve_anchors": 300,
                "editors": 4,
                "qualification_tasks": 64,
            },
        )
        manifests = {
            name: read_jsonl(output / f"{name}_anchors.jsonl")
            for name in ("pilot", "primary", "reserve")
        }
        lineages = {
            name: {record["lineage_group_id"] for record in records}
            for name, records in manifests.items()
        }
        self.assertFalse(lineages["pilot"] & lineages["primary"])
        self.assertFalse(lineages["pilot"] & lineages["reserve"])
        self.assertFalse(lineages["primary"] & lineages["reserve"])
        self.assertEqual(Counter(item["source_dataset"] for item in manifests["pilot"]), {"RAISE": 8, "MIT-Adobe FiveK": 8})
        for records in manifests.values():
            self.assertTrue(all(item["split_name"] == "pending_split" for item in records))
            self.assertTrue(all(item["sample_role"] == "collection" for item in records))

    def test_primary_and_reserve_have_identical_stratum_quotas(self) -> None:
        output, _ = self._build("strata")
        primary = read_jsonl(output / "primary_anchors.jsonl")
        reserve = read_jsonl(output / "reserve_anchors.jsonl")
        key = lambda item: (
            item["upstream_lineage_binding"]["frozen_split"],
            item["source_dataset"],
            item["semantic_stratum"],
        )
        self.assertEqual(Counter(map(key, primary)), Counter(map(key, reserve)))

    def test_tasks_bind_one_recipe_per_editor_and_forbid_best_of(self) -> None:
        output, _ = self._build("tasks")
        tasks = read_jsonl(output / "qualification_tasks.jsonl")
        recipes: dict[str, set[tuple[str, str]]] = defaultdict(set)
        cells: set[tuple[str, str]] = set()
        for task in tasks:
            editor = task["editor_binding"]["editor_id"]
            recipes[editor].add(
                (task["recipe_binding"]["recipe_id"], task["recipe_binding"]["recipe_sha256"])
            )
            cells.add((task["anchor_binding"]["anchor_id"], editor))
            self.assertEqual(task["quota_credit"], 0)
            self.assertEqual(task["split"]["name"], "pending_split")
            self.assertFalse(task["attempt_policy"]["best_of_selection_allowed"])
            self.assertFalse(task["preflight"]["execution_authorized"])
            if editor == "gpt_image_2_edit":
                self.assertIsNone(task["seed"])
            else:
                self.assertIsInstance(task["seed"], int)
        self.assertEqual(len(cells), 64)
        self.assertTrue(all(len(values) == 1 for values in recipes.values()))

    def test_selection_and_contracts_are_deterministic(self) -> None:
        first, _ = self._build("deterministic-a")
        second, _ = self._build("deterministic-b")
        for filename in (
            "pilot_anchors.jsonl",
            "primary_anchors.jsonl",
            "reserve_anchors.jsonl",
            "conditioning_packets.jsonl",
            "qualification_tasks.jsonl",
            "plan_audit.json",
        ):
            self.assertEqual(file_sha256(first / filename), file_sha256(second / filename))

    def test_generated_records_validate_against_contract_schemas(self) -> None:
        output, _ = self._build("schemas")
        contracts = {
            "pilot_anchors.jsonl": "anchor_manifest_record_v1.schema.json",
            "primary_anchors.jsonl": "anchor_manifest_record_v1.schema.json",
            "reserve_anchors.jsonl": "anchor_manifest_record_v1.schema.json",
            "conditioning_packets.jsonl": "conditioning_packet_v1.schema.json",
            "qualification_tasks.jsonl": "qualification_task_v1.schema.json",
        }
        for data_name, schema_name in contracts.items():
            validator = Draft202012Validator(read_json(SCHEMA_ROOT / schema_name))
            for record in read_jsonl(output / data_name):
                errors = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
                self.assertEqual(errors, [], f"{data_name}: {[item.message for item in errors]}")

    def test_hash_mismatch_stops_before_selection(self) -> None:
        config = read_json(self.config_path)
        bad = copy.deepcopy(config)
        bad["source_policy"]["semantic_assignment_sha256"] = "sha256:" + "0" * 64
        bad_path = self.root / "bad-config.json"
        write_json(bad_path, bad)
        with self.assertRaisesRegex(ValueError, "semantic assignment SHA256 mismatch"):
            build_qualification_plan(
                self.assignments_path,
                self.sources_path,
                bad_path,
                REGISTRY_PATH,
                self.root / "must-not-exist",
            )


if __name__ == "__main__":
    unittest.main()

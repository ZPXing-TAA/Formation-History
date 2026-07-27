from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

import numpy as np

from semantic_alignment.io import read_jsonl, sha256_file, write_json, write_jsonl
from semantic_alignment.semantic_plan import build_raise_fivek_semantic_plan


class RaiseFiveKSemanticPlanTests(unittest.TestCase):
    def _fixture(self, root: Path) -> dict[str, Path]:
        prototype_path = root / "prototypes.npy"
        group_index_path = root / "groups.jsonl"
        metadata_path = root / "prototypes.npy.meta.json"
        audit_path = root / "post-audit.json"
        values = np.asarray(
            [
                [1.0, 0.0, 0.0],
                [0.98, 0.20, 0.0],
                [0.96, -0.28, 0.0],
                [0.90, 0.43, 0.0],
                [0.0, 1.0, 0.0],
                [0.18, 0.98, 0.0],
                [-0.25, 0.96, 0.0],
                [0.38, 0.92, 0.0],
                [0.0, 0.0, 1.0],
            ],
            dtype=np.float32,
        )
        values /= np.linalg.norm(values, axis=1, keepdims=True)
        np.save(prototype_path, values, allow_pickle=False)
        rows: list[dict[str, Any]] = []
        specifications = [
            ("fivek", "0001", "train", "fivek:a0001"),
            ("fivek", "0002", "validation", "fivek:a0002"),
            ("fivek", "0003", "test", "fivek:a0003"),
            ("fivek", "0004", "train", "fivek:a0004"),
            ("raise", "0001", "test", "raise:0001"),
            ("raise", "0002", "train", "raise:0002"),
            ("raise", "0003", "validation", "raise:0003"),
            ("raise", "0004", "train", "raise:0004"),
            ("fodb", "0001", "train", "fodb:0001"),
        ]
        for index, (dataset, suffix, split, root_id) in enumerate(specifications):
            rows.append(
                {
                    "schema_version": "semantic_group_prototype_index_v1",
                    "prototype_index": index,
                    "semantic_group_id": f"semantic:{dataset}:{suffix}",
                    "dataset_id": dataset,
                    "split": split,
                    "eligible_for_center_fit": split == "train",
                    "member_count": 1,
                    "fit_weight_sum": 1.0,
                    "prototype_method": "singleton_copy",
                    "medoid_image_id": root_id,
                    "medoid_cosine_similarity": 1.0,
                }
            )
        write_jsonl(group_index_path, rows)
        metadata = {
            "schema_version": "semantic_group_prototype_store_v1",
            "prototype_count": len(rows),
            "embedding_dimension": values.shape[1],
            "prototype_sha256": sha256_file(prototype_path),
            "group_index_sha256": sha256_file(group_index_path),
            "lineage_manifest_sha256": "1" * 64,
            "embedding_sha256": "2" * 64,
            "extraction_contract_sha256": "3" * 64,
        }
        write_json(metadata_path, metadata)
        write_json(
            audit_path,
            {
                "schema_version": "formation_history_post_embedding_shortcut_audit_v1",
                "status": "complete_post_embedding_integrity_audit",
                "prototype_store_gate": {
                    "status": "complete",
                    "prototype_sha256": sha256_file(prototype_path),
                    "group_index_sha256": sha256_file(group_index_path),
                    "metadata_sha256": sha256_file(metadata_path),
                },
                "vision_external_holdout": {
                    "status": "unseen_and_reserved",
                    "development_references": 0,
                },
            },
        )
        return {
            "prototypes": prototype_path,
            "groups": group_index_path,
            "metadata": metadata_path,
            "audit": audit_path,
        }

    def _build(self, inputs: dict[str, Path], output: Path) -> dict[str, Any]:
        return build_raise_fivek_semantic_plan(
            inputs["prototypes"],
            inputs["groups"],
            inputs["metadata"],
            inputs["audit"],
            output,
            clusters=2,
            seed=17,
            n_init=3,
            max_iter=30,
            backend="numpy",
            representatives_per_source=2,
            expected_scope_counts={"fivek": 4, "raise": 4},
        )

    def test_full_scope_fit_preserves_splits_and_excludes_fodb(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = self._fixture(root)
            output = root / "semantic-plan"
            bundle = self._build(inputs, output)
            scope = read_jsonl(output / "semantic_scope.jsonl")
            assignments = read_jsonl(output / "semantic_assignments.jsonl")
            representatives = read_jsonl(output / "semantic_representatives.jsonl")
            audit = json.loads((output / "semantic_plan_audit.json").read_text())
            contract = json.loads((output / "semantic_plan_contract.json").read_text())
            self.assertEqual(len(scope), 8)
            self.assertEqual(len(assignments), 8)
            self.assertTrue(all(row["eligible_for_semantic_center_fit"] for row in scope))
            self.assertEqual({row["dataset_id"] for row in scope}, {"fivek", "raise"})
            self.assertEqual(
                {row["semantic_group_id"]: row["split"] for row in scope},
                {row["semantic_group_id"]: row["split"] for row in assignments},
            )
            self.assertTrue(all(not row["generation_prompt_eligible"] for row in representatives))
            self.assertEqual(audit["center_fit_units"], 8)
            self.assertTrue(audit["all_scope_units_used_for_center_fit"])
            self.assertEqual(audit["fodb_references"], 0)
            self.assertEqual(audit["vision_references"], 0)
            self.assertEqual(
                contract["split_contract"]["role"],
                "lineage_isolation_only_not_center_fit_filter",
            )
            self.assertFalse(contract["quota_or_generation_authorized"])
            self.assertFalse(bundle["quota_created"])
            self.assertFalse((output / "semantic_quotas.json").exists())

    def test_repeated_numpy_build_is_content_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = self._fixture(root)
            first = root / "first"
            second = root / "second"
            first_bundle = self._build(inputs, first)
            second_bundle = self._build(inputs, second)
            self.assertEqual(
                first_bundle["output_fingerprint_sha256"],
                second_bundle["output_fingerprint_sha256"],
            )
            for name in (
                "semantic_centers.npy",
                "semantic_scope.jsonl",
                "semantic_assignments.jsonl",
                "semantic_distributions.json",
                "semantic_plan_audit.json",
            ):
                self.assertEqual(sha256_file(first / name), sha256_file(second / name))

    def test_nonformal_dataset_fails_without_partial_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = self._fixture(root)
            rows = read_jsonl(inputs["groups"])
            rows[-1]["dataset_id"] = "vision"
            write_jsonl(inputs["groups"], rows)
            metadata = json.loads(inputs["metadata"].read_text())
            metadata["group_index_sha256"] = sha256_file(inputs["groups"])
            write_json(inputs["metadata"], metadata)
            audit = json.loads(inputs["audit"].read_text())
            audit["prototype_store_gate"]["group_index_sha256"] = sha256_file(inputs["groups"])
            audit["prototype_store_gate"]["metadata_sha256"] = sha256_file(inputs["metadata"])
            write_json(inputs["audit"], audit)
            output = root / "rejected"
            with self.assertRaisesRegex(ValueError, "non-formal dataset"):
                self._build(inputs, output)
            self.assertFalse(output.exists())
            self.assertFalse(list(root.glob(".rejected.staging-*")))

    def test_duplicate_fivek_lineage_root_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = self._fixture(root)
            rows = read_jsonl(inputs["groups"])
            rows[1]["medoid_image_id"] = rows[0]["medoid_image_id"]
            write_jsonl(inputs["groups"], rows)
            metadata = json.loads(inputs["metadata"].read_text())
            metadata["group_index_sha256"] = sha256_file(inputs["groups"])
            write_json(inputs["metadata"], metadata)
            audit = json.loads(inputs["audit"].read_text())
            audit["prototype_store_gate"]["group_index_sha256"] = sha256_file(inputs["groups"])
            audit["prototype_store_gate"]["metadata_sha256"] = sha256_file(inputs["metadata"])
            write_json(inputs["audit"], audit)
            with self.assertRaisesRegex(ValueError, "lineage roots"):
                self._build(inputs, root / "rejected")

    def test_existing_output_is_never_overwritten(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            inputs = self._fixture(root)
            output = root / "existing"
            output.mkdir()
            sentinel = output / "sentinel"
            sentinel.write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                self._build(inputs, output)
            self.assertEqual(sentinel.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np

from semantic_alignment.group_prototypes import embedding_store_paths
from semantic_alignment.io import read_jsonl, sha256_file, write_json, write_jsonl
from tests import test_group_prototypes as group_fixture


SCRIPT = (
    Path(__file__).parents[1]
    / "scripts"
    / "build_formation_history_post_embedding_audit_v1.py"
)
SPEC = importlib.util.spec_from_file_location("post_embedding_audit_fixture", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
post_audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(post_audit)


class PostEmbeddingAuditTests(unittest.TestCase):
    def _prior_audit(self, manifest: Path) -> dict[str, object]:
        records = read_jsonl(manifest)
        record_counts = Counter(str(row["dataset_id"]) for row in records)
        group_counts = Counter(
            str(next(row for row in records if row["semantic_group_id"] == group)["dataset_id"])
            for group in {str(row["semantic_group_id"]) for row in records}
        )
        vision = {key: 0 for key in post_audit.PRIOR_VISION_FIELDS if key != "status"}
        vision["status"] = "unseen_and_reserved"
        return {
            "schema_version": post_audit.PRIOR_AUDIT_SCHEMA,
            "status": "complete_pre_generation_audit",
            "formation_label_fields_present": 0,
            "inputs": {
                "embedding_manifest_path": str(manifest.resolve()),
                "embedding_manifest_sha256": sha256_file(manifest),
                "embedding_records": len(records),
            },
            "embedding_input": {
                "records": len(records),
                "records_by_dataset": dict(record_counts),
                "semantic_groups": len({row["semantic_group_id"] for row in records}),
                "semantic_groups_by_dataset": dict(group_counts),
                "embedding_vectors_verified": False,
                "extraction_status": "pending_gpu_extraction",
            },
            "vision_external_holdout": vision,
        }

    def _diagnostic_bundle(self, root: Path) -> dict[str, Path]:
        fixture = group_fixture.GroupPrototypeTests(methodName="runTest")
        _, manifest, _ = fixture._build_manifest(root)
        embeddings = fixture._write_embedding_store(manifest, root / "qwen.npy")
        outputs = fixture._outputs(root)
        fixture._aggregate(manifest, embeddings, outputs)
        metadata = json.loads(
            embedding_store_paths(embeddings)["metadata"].read_text(encoding="utf-8")
        )
        prior = root / "root-audit.json"
        write_json(prior, self._prior_audit(manifest))
        return {
            "prior": prior,
            "contract": Path(metadata["extraction_contract_path"]),
            "manifest": manifest,
            "embeddings": embeddings,
            **outputs,
        }

    def test_diagnostic_happy_path_is_never_formally_authoritative(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = self._diagnostic_bundle(root)
            output = root / "post-audit.json"
            result = post_audit.build_post_embedding_audit(
                bundle["prior"],
                bundle["contract"],
                bundle["manifest"],
                bundle["embeddings"],
                bundle["prototype"],
                bundle["group_index"],
                bundle["train_index"],
                bundle["medoid_overlay"],
                bundle["report"],
                output,
                expected_records_by_dataset=group_fixture.EXPECTED_RECORDS,
                expected_groups_by_dataset=group_fixture.EXPECTED_GROUPS,
                expected_fodb_group_sizes={3: 1},
                expected_fodb_device_count=3,
                expected_dimension=group_fixture.DIMENSION,
                expected_train_prototypes=2,
                allow_uncontracted_diagnostic=True,
            )

            self.assertEqual(result["schema_version"], post_audit.DIAGNOSTIC_SCHEMA_VERSION)
            self.assertEqual(
                result["status"], "diagnostic_only_not_formally_authoritative"
            )
            self.assertFalse(result["pre_generation_authorized"])
            self.assertFalse(result["downstream_gate"]["pre_generation_authorized"])
            self.assertEqual(result["fodb_medoid_gate"]["exact_top_medoid_ties"], 1)
            self.assertEqual(
                result["fodb_medoid_gate"]["near_top_medoid_ties_at_1e_7"], 1
            )
            self.assertEqual(
                sum(
                    result["fodb_medoid_gate"][
                        "selected_medoid_device_histogram"
                    ].values()
                ),
                1,
            )
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), result)
            with self.assertRaises(FileExistsError):
                post_audit.build_post_embedding_audit(
                    bundle["prior"],
                    bundle["contract"],
                    bundle["manifest"],
                    bundle["embeddings"],
                    bundle["prototype"],
                    bundle["group_index"],
                    bundle["train_index"],
                    bundle["medoid_overlay"],
                    bundle["report"],
                    output,
                    allow_uncontracted_diagnostic=True,
                )

    def test_progress_chain_is_independently_compatible_with_extractor(self) -> None:
        values = np.asarray(
            [
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
            ],
            dtype=np.float32,
        )
        fingerprint = "a" * 64
        observed = post_audit._recompute_progress_chain(
            values,
            shard_start=7,
            shard_end=10,
            batch_size=2,
            extraction_fingerprint_sha256=fingerprint,
        )
        expected = group_fixture.qwen_extractor.recompute_progress_chain(
            values,
            shard_start=7,
            completed=10,
            shard_end=10,
            batch_size=2,
            extraction_fingerprint_sha256=fingerprint,
        )
        self.assertEqual(observed, expected)

    def test_embedding_bundle_rejects_every_tmp_family(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            array = Path(directory) / "part.npy"
            np.save(array, np.asarray([[1.0, 0.0]], dtype=np.float32))
            paths = embedding_store_paths(array)
            write_json(paths["metadata"], {"fixture": True})
            write_jsonl(paths["index"], [{"image_id": "fixture"}])
            post_audit._assert_clean_embedding_bundle(array, "fixture")

            residual = paths["metadata"].with_suffix(
                paths["metadata"].suffix + ".tmp"
            )
            residual.write_text("partial\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "tmp artifacts"):
                post_audit._assert_clean_embedding_bundle(array, "fixture")

    def test_nested_label_prompt_and_vision_references_are_detected(self) -> None:
        values = [
            {"nested": {"formation_label": "x"}},
            {"prompt": "dataset shortcut"},
            {"image_path": "/development/VISION/example.jpg"},
        ]
        self.assertGreater(post_audit._forbidden_label_reference_count(values), 0)
        self.assertGreater(post_audit._vision_reference_count(values), 0)
        self.assertGreater(
            sum(
                text.casefold() in post_audit.FORBIDDEN_MODEL_TEXT_FIELDS
                for value in values
                for _, text in post_audit._iter_nested_strings(value)
            ),
            0,
        )

    def test_prior_vision_gate_requires_exact_integer_zero_fields(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = group_fixture.GroupPrototypeTests(methodName="runTest")
            _, manifest, _ = fixture._build_manifest(root)
            prior = self._prior_audit(manifest)
            records = read_jsonl(manifest)
            arguments = {
                "manifest_path": manifest.resolve(),
                "manifest_sha256": sha256_file(manifest),
                "record_count": len(records),
                "records_by_dataset": group_fixture.EXPECTED_RECORDS,
                "group_count": 3,
                "groups_by_dataset": group_fixture.EXPECTED_GROUPS,
            }
            post_audit._validate_prior_audit(prior, **arguments)

            missing = json.loads(json.dumps(prior))
            del missing["vision_external_holdout"]["embedding_path_references"]
            with self.assertRaisesRegex(ValueError, "reserve VISION"):
                post_audit._validate_prior_audit(missing, **arguments)

            wrong_type = json.loads(json.dumps(prior))
            wrong_type["vision_external_holdout"]["embedding_path_references"] = False
            with self.assertRaisesRegex(ValueError, "references VISION"):
                post_audit._validate_prior_audit(wrong_type, **arguments)


if __name__ == "__main__":
    unittest.main()

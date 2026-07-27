from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock


SCRIPT = (
    Path(__file__).parents[1]
    / "scripts"
    / "build_qwen_embedding_shard_plan.py"
)
SPEC = importlib.util.spec_from_file_location("qwen_embedding_shard_plan", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
planner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(planner)


class QwenEmbeddingShardPlanTests(unittest.TestCase):
    def _build(self, *args: object, **kwargs: object) -> dict[str, object]:
        kwargs.setdefault("expected_records_by_dataset", None)
        kwargs.setdefault("expected_groups_by_dataset", None)
        kwargs.setdefault("expected_fodb_device_count", None)
        return planner.build_shard_plan(*args, **kwargs)

    def _records(self) -> list[dict[str, object]]:
        image_ids = sorted(
            [f"candidate:{index}" for index in range(8)],
            key=planner.embedding_order_key,
        )
        datasets = ["raise", "fivek", "fodb", "raise", "raise", "fivek", "fodb", "raise"]
        splits = [
            "train",
            "validation",
            "test",
            "train",
            "validation",
            "test",
            "train",
            "validation",
        ]
        return [
            {
                "schema_version": planner.MANIFEST_SCHEMA,
                "image_id": image_id,
                "image_path": f"/proxy/{index}.jpg",
                "proxy_sha256": f"{index:064x}",
                "dataset_id": datasets[index],
                "semantic_group_id": f"semantic:{index}",
                "split": splits[index],
                "fit_weight": 1.0,
                "scene_id": (
                    f"fodb:scene-{index}" if datasets[index] == "fodb" else None
                ),
                "camera_device_id": (
                    f"fodb:device-{index}" if datasets[index] == "fodb" else None
                ),
                "lineage_manifest_sha256": "a" * 64,
            }
            for index, image_id in enumerate(image_ids)
        ]

    def _write_manifest(
        self,
        root: Path,
        records: list[dict[str, object]],
        *,
        name: str = "embedding-manifest.jsonl",
    ) -> Path:
        path = root / name
        path.write_text(
            "".join(
                json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                for record in records
            ),
            encoding="utf-8",
        )
        return path

    def _qa_value(
        self,
        manifest: Path,
        records: list[dict[str, object]],
    ) -> dict[str, object]:
        counts = Counter(str(record["dataset_id"]) for record in records)
        group_datasets = {
            str(record["semantic_group_id"]): str(record["dataset_id"])
            for record in records
        }
        group_counts = Counter(group_datasets.values())
        return {
            "schema_version": planner.QA_SCHEMA,
            "status": "complete",
            "output_manifest_path": str(manifest.resolve()),
            "output_manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "records": len(records),
            "records_by_dataset": {
                dataset: counts.get(dataset, 0) for dataset in planner.DATASETS
            },
            "sort_policy": planner.SORT_POLICY,
            "sort_namespace": planner.ORDER_NAMESPACE,
            "lineage_manifest_sha256": "a" * 64,
            "semantic_groups": len(group_datasets),
            "semantic_groups_by_dataset": {
                dataset: group_counts.get(dataset, 0) for dataset in planner.DATASETS
            },
            "dataset_balance_applied": False,
            "fit_weight_scope": "within_semantic_group_only",
        }

    def _write_qa(
        self,
        root: Path,
        value: dict[str, object],
        *,
        name: str = "embedding-manifest.qa.json",
    ) -> Path:
        path = root / name
        path.write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return path

    def test_builds_contiguous_deterministic_plan_with_coverage_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            qa = self._write_qa(root, self._qa_value(manifest, records))
            first_output = root / "shards-one.json"

            first = self._build(
                manifest,
                qa,
                first_output,
                shard_size=3,
            )

            self.assertEqual(first["schema_version"], planner.PLAN_SCHEMA)
            self.assertEqual(first["shard_count"], 3)
            self.assertEqual(planner.DEFAULT_SHARD_SIZE, 2048)
            self.assertIsNone(first["expected_records_by_dataset"])
            self.assertIsNone(first["expected_semantic_groups_by_dataset"])
            self.assertFalse(first["formal_record_count_contract_enforced"])
            self.assertFalse(first["formal_semantic_group_contract_enforced"])
            self.assertEqual(
                [(row["start"], row["end"]) for row in first["shards"]],
                [(0, 3), (3, 6), (6, 8)],
            )
            self.assertEqual(
                [row["record_count"] for row in first["shards"]], [3, 3, 2]
            )
            self.assertEqual(
                first["shards"][0]["dataset_counts"],
                {"raise": 1, "fivek": 1, "fodb": 1},
            )
            self.assertEqual(
                first["shards"][0]["split_counts"],
                {"train": 1, "validation": 1, "test": 1},
            )
            self.assertEqual(
                [row["covers_all_three_datasets"] for row in first["shards"]],
                [True, False, False],
            )
            self.assertEqual(first["shards"][1]["missing_datasets"], ["fodb"])
            self.assertEqual(first["shards"][2]["missing_datasets"], ["fivek"])
            self.assertEqual(first["shards_covering_all_three_datasets"], 1)
            self.assertFalse(first["all_shards_cover_all_three_datasets"])

            for shard in first["shards"]:
                expected_ids = [
                    str(record["image_id"])
                    for record in records[shard["start"] : shard["end"]]
                ]
                self.assertEqual(
                    shard["image_ids_sha256"],
                    planner.canonical_sha256(expected_ids),
                )
            self.assertEqual(
                [row["suggested_part_filename"] for row in first["shards"]],
                [
                    "qwen3vl2b.part-000-00000-00003.npy",
                    "qwen3vl2b.part-001-00003-00006.npy",
                    "qwen3vl2b.part-002-00006-00008.npy",
                ],
            )

            second_output = root / "shards-two.json"
            second = self._build(
                manifest,
                qa,
                second_output,
                shard_size=3,
            )
            self.assertEqual(first, second)
            self.assertEqual(first_output.read_bytes(), second_output.read_bytes())

    def test_rejects_bad_manifest_schema_identity_hash_dataset_and_order(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self._records()
            cases: list[tuple[str, list[dict[str, object]], str]] = []

            bad_schema = [dict(record) for record in base]
            bad_schema[0]["schema_version"] = "wrong"
            cases.append(("schema", bad_schema, "unexpected manifest schema"))

            duplicate = [dict(record) for record in base]
            duplicate[1]["image_id"] = duplicate[0]["image_id"]
            cases.append(("duplicate", duplicate, "duplicate image_id"))

            bad_hash = [dict(record) for record in base]
            bad_hash[0]["proxy_sha256"] = "not-a-sha"
            cases.append(("hash", bad_hash, "invalid proxy_sha256"))

            bad_dataset = [dict(record) for record in base]
            bad_dataset[0]["dataset_id"] = "vision"
            cases.append(("dataset", bad_dataset, "unsupported dataset"))

            bad_split = [dict(record) for record in base]
            bad_split[0]["split"] = "device_holdout"
            cases.append(("split", bad_split, "unsupported split"))

            bad_order = [dict(record) for record in base]
            bad_order[0], bad_order[1] = bad_order[1], bad_order[0]
            cases.append(("order", bad_order, "not in canonical Qwen order"))

            missing_group = [dict(record) for record in base]
            missing_group[0]["semantic_group_id"] = ""
            cases.append(("group", missing_group, "no valid semantic_group_id"))

            bad_weight = [dict(record) for record in base]
            bad_weight[0]["fit_weight"] = 0.0
            cases.append(("weight", bad_weight, "invalid fit_weight"))

            mixed_lineage = [dict(record) for record in base]
            mixed_lineage[1]["lineage_manifest_sha256"] = "b" * 64
            cases.append(("lineage", mixed_lineage, "mixes lineage"))

            cross_dataset = [dict(record) for record in base]
            cross_dataset[1]["semantic_group_id"] = cross_dataset[0][
                "semantic_group_id"
            ]
            cases.append(("group-dataset", cross_dataset, "crosses datasets"))

            cross_split = [dict(record) for record in base]
            cross_split[4]["semantic_group_id"] = cross_split[0][
                "semantic_group_id"
            ]
            cases.append(("group-split", cross_split, "crosses splits"))

            bad_group_weight = [dict(record) for record in base]
            bad_group_weight[3]["semantic_group_id"] = bad_group_weight[0][
                "semantic_group_id"
            ]
            cases.append(
                ("group-weight", bad_group_weight, "fit_weight sum differs from one")
            )

            mixed_fodb_scene = [dict(record) for record in base]
            mixed_fodb_scene[6]["semantic_group_id"] = mixed_fodb_scene[2][
                "semantic_group_id"
            ]
            mixed_fodb_scene[6]["split"] = mixed_fodb_scene[2]["split"]
            mixed_fodb_scene[2]["fit_weight"] = 0.5
            mixed_fodb_scene[6]["fit_weight"] = 0.5
            cases.append(("fodb-scene", mixed_fodb_scene, "crosses scenes"))

            duplicate_fodb_device = [dict(record) for record in mixed_fodb_scene]
            duplicate_fodb_device[6]["scene_id"] = duplicate_fodb_device[2][
                "scene_id"
            ]
            duplicate_fodb_device[6]["camera_device_id"] = duplicate_fodb_device[2][
                "camera_device_id"
            ]
            cases.append(
                ("fodb-device", duplicate_fodb_device, "repeats a camera device")
            )

            for case, records, pattern in cases:
                with self.subTest(case=case):
                    manifest = self._write_manifest(
                        root, records, name=f"{case}.jsonl"
                    )
                    qa = self._write_qa(
                        root,
                        self._qa_value(manifest, records),
                        name=f"{case}.qa.json",
                    )
                    with self.assertRaisesRegex(ValueError, pattern):
                        self._build(
                            manifest,
                            qa,
                            root / f"{case}.plan.json",
                            shard_size=3,
                        )

    def test_strictly_binds_manifest_qa_hash_count_counts_and_sort_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            valid = self._qa_value(manifest, records)
            mutations = [
                ("schema_version", "wrong", "unsupported schema"),
                ("status", "failed", "not complete"),
                ("output_manifest_path", str(root / "other.jsonl"), "output path differs"),
                ("output_manifest_sha256", "0" * 64, "output hash differs"),
                ("records", len(records) - 1, "record count differs"),
                (
                    "records_by_dataset",
                    {"raise": 99, "fivek": 2, "fodb": 2},
                    "dataset counts differ",
                ),
                ("sort_policy", "dataset_blocks", "sort policy differs"),
                ("sort_namespace", "wrong", "sort namespace differs"),
                ("lineage_manifest_sha256", "b" * 64, "lineage hash differs"),
                ("semantic_groups", len(records) - 1, "semantic group count differs"),
                (
                    "semantic_groups_by_dataset",
                    {"raise": 99, "fivek": 2, "fodb": 2},
                    "semantic group dataset counts differ",
                ),
                ("dataset_balance_applied", True, "dataset_balance_applied"),
                ("fit_weight_scope", "dataset_balanced", "fit_weight_scope differs"),
            ]
            for index, (field, value, pattern) in enumerate(mutations):
                with self.subTest(field=field):
                    qa_value = dict(valid)
                    qa_value[field] = value
                    qa = self._write_qa(
                        root, qa_value, name=f"invalid-qa-{index}.json"
                    )
                    with self.assertRaisesRegex(ValueError, pattern):
                        self._build(
                            manifest,
                            qa,
                            root / f"invalid-qa-{index}.plan.json",
                            shard_size=3,
                        )

    def test_rejects_invalid_size_prefix_and_self_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            qa = self._write_qa(root, self._qa_value(manifest, records))

            with self.assertRaisesRegex(ValueError, "positive integer"):
                self._build(
                    manifest, qa, root / "zero.json", shard_size=0
                )
            with self.assertRaisesRegex(ValueError, "part prefix"):
                self._build(
                    manifest,
                    qa,
                    root / "prefix.json",
                    part_prefix="../escape",
                )
            with self.assertRaisesRegex(ValueError, "paths must be distinct"):
                self._build(manifest, qa, manifest, overwrite=True)
            with self.assertRaisesRegex(ValueError, "paths must be distinct"):
                self._build(manifest, qa, qa, overwrite=True)

            output = root / "existing-plan.json"
            output.write_text("do not replace\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                self._build(manifest, qa, output)
            self.assertEqual(output.read_text(encoding="utf-8"), "do not replace\n")

    def test_failed_atomic_replace_preserves_existing_plan(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            qa = self._write_qa(root, self._qa_value(manifest, records))
            output = root / "plan.json"
            output.write_text("old plan\n", encoding="utf-8")

            with mock.patch.object(planner.os, "replace", side_effect=OSError("boom")):
                with self.assertRaisesRegex(OSError, "boom"):
                    self._build(
                        manifest,
                        qa,
                        output,
                        shard_size=3,
                        overwrite=True,
                    )

            self.assertEqual(output.read_text(encoding="utf-8"), "old plan\n")
            self.assertEqual(list(root.glob(".plan.json.*.tmp")), [])

    def test_no_overwrite_commit_does_not_clobber_racing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            qa = self._write_qa(root, self._qa_value(manifest, records))
            output = root / "racing-plan.json"
            original_build_shards = planner._build_shards

            def build_shards_and_create_output(*args: object, **kwargs: object) -> object:
                shards = original_build_shards(*args, **kwargs)
                output.write_text("created by another process\n", encoding="utf-8")
                return shards

            with mock.patch.object(
                planner,
                "_build_shards",
                side_effect=build_shards_and_create_output,
            ):
                with self.assertRaisesRegex(FileExistsError, "appeared during construction"):
                    self._build(manifest, qa, output, shard_size=3)

            self.assertEqual(
                output.read_text(encoding="utf-8"),
                "created by another process\n",
            )
            self.assertEqual(list(root.glob(".racing-plan.json.*.tmp")), [])

    def test_revalidates_both_inputs_immediately_before_commit(self) -> None:
        for target_name in ("manifest", "qa"):
            with self.subTest(target=target_name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                records = self._records()
                manifest = self._write_manifest(root, records)
                qa = self._write_qa(root, self._qa_value(manifest, records))
                output = root / "must-not-write.json"
                target = manifest if target_name == "manifest" else qa
                original_build_shards = planner._build_shards

                def build_shards_and_mutate_input(
                    *args: object, **kwargs: object
                ) -> object:
                    shards = original_build_shards(*args, **kwargs)
                    target.write_bytes(target.read_bytes() + b"\n")
                    return shards

                with mock.patch.object(
                    planner,
                    "_build_shards",
                    side_effect=build_shards_and_mutate_input,
                ):
                    with self.assertRaisesRegex(RuntimeError, "changed after validation"):
                        self._build(manifest, qa, output, shard_size=3)
                self.assertFalse(output.exists())

    def test_default_contract_rejects_nonformal_record_counts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = self._records()
            manifest = self._write_manifest(root, records)
            qa = self._write_qa(root, self._qa_value(manifest, records))

            self.assertEqual(
                planner.FULL_RECORDS_BY_DATASET,
                {"raise": 7822, "fivek": 5000, "fodb": 3851},
            )
            self.assertEqual(
                planner.FULL_GROUPS_BY_DATASET,
                {"raise": 7822, "fivek": 5000, "fodb": 143},
            )
            self.assertEqual(planner.FULL_FODB_DEVICE_COUNT, 27)
            with self.assertRaisesRegex(
                ValueError, "formal embedding record counts differ"
            ):
                planner.build_shard_plan(
                    manifest,
                    qa,
                    root / "must-not-build.json",
                    shard_size=3,
                )
            with self.assertRaisesRegex(ValueError, "FODB device count differs"):
                self._build(
                    manifest,
                    qa,
                    root / "bad-device-count.json",
                    shard_size=3,
                    expected_fodb_device_count=27,
                )


if __name__ == "__main__":
    unittest.main()

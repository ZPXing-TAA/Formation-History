from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


SCRIPT = (
    Path(__file__).parents[1]
    / "scripts"
    / "build_qwen_extraction_contract.py"
)
SPEC = importlib.util.spec_from_file_location("qwen_extraction_contract", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
contract = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(contract)

EXTRACTOR_SCRIPT = (
    Path(__file__).parents[1] / "scripts" / "extract_qwen3_vl_embeddings.py"
)
EXTRACTOR_SPEC = importlib.util.spec_from_file_location(
    "qwen_extractor_contract_compatibility", EXTRACTOR_SCRIPT
)
assert EXTRACTOR_SPEC is not None and EXTRACTOR_SPEC.loader is not None
extractor_runtime = importlib.util.module_from_spec(EXTRACTOR_SPEC)
EXTRACTOR_SPEC.loader.exec_module(extractor_runtime)


RUNTIME = (
    {
        "python_implementation": "CPython",
        "python_version": "3.test",
        "numpy_version": "2.test",
        "pillow_version": "11.test",
        "libjpeg_version": "9.test",
        "torch_version": "2.test",
        "transformers_version": "5.test",
        "qwen_vl_utils_version": "0.test",
    },
    {
        "backend": "cuda",
        "device_name": "NVIDIA RTX A6000",
        "compute_capability": [8, 6],
        "torch_cuda_version": "12.test",
        "cudnn_version": 90_100,
    },
)


def write_json(path: Path, value: object) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


class QwenExtractionContractTests(unittest.TestCase):
    def _dataset_sequence(self) -> list[str]:
        target = dict(contract.FORMAL_RECORDS_BY_DATASET)
        total = sum(target.values())
        assigned = {dataset: 0 for dataset in target}
        order = list(target)
        sequence: list[str] = []
        for index in range(total):
            dataset = max(
                order,
                key=lambda key: (
                    (index + 1) * target[key] / total - assigned[key],
                    -order.index(key),
                ),
            )
            assigned[dataset] += 1
            sequence.append(dataset)
        self.assertEqual(assigned, target)
        return sequence

    def _fixture(self, root: Path) -> SimpleNamespace:
        extractor = root / "extract_qwen3_vl_embeddings.py"
        extractor.write_text("# deterministic extractor fixture\n", encoding="utf-8")

        model = root / "Qwen3-VL-Embedding-2B"
        (model / "scripts").mkdir(parents=True)
        (model / "scripts" / "qwen3_vl_embedding.py").write_text(
            "# official model fixture\n", encoding="utf-8"
        )
        (model / "model.safetensors").write_bytes(b"formal model weights")
        (model / "config.json").write_text('{"model":"fixture"}\n', encoding="utf-8")
        (model / ".cache").mkdir()
        (model / ".cache" / "ignored.bin").write_bytes(b"not runtime provenance")
        (model / "scripts" / "__pycache__").mkdir()
        (model / "scripts" / "__pycache__" / "ignored.pyc").write_bytes(b"cache")

        records: list[dict[str, object]] = []
        lineage_sha256 = hashlib.sha256(b"formal lineage").hexdigest()

        def append_record(
            *,
            dataset: str,
            image_id: str,
            group_id: str,
            fit_weight: float,
            device_id: str | None = None,
            scene_id: str | None = None,
        ) -> None:
            records.append(
                {
                    "schema_version": contract.MANIFEST_SCHEMA,
                    "image_id": image_id,
                    "image_path": str(root / "proxy" / f"{image_id.replace(':', '-')}.jpg"),
                    "proxy_sha256": hashlib.sha256(image_id.encode("utf-8")).hexdigest(),
                    "dataset_id": dataset,
                    "semantic_group_id": group_id,
                    "split": "train",
                    "fit_weight": fit_weight,
                    "camera_device_id": device_id,
                    "scene_id": scene_id,
                    "lineage_manifest_sha256": lineage_sha256,
                }
            )

        for index in range(contract.FORMAL_RECORDS_BY_DATASET["raise"]):
            append_record(
                dataset="raise",
                image_id=f"raise:formal-{index:05d}",
                group_id=f"semantic:raise-{index:05d}",
                fit_weight=1.0,
            )
        for index in range(contract.FORMAL_RECORDS_BY_DATASET["fivek"]):
            append_record(
                dataset="fivek",
                image_id=f"fivek:formal-{index:05d}",
                group_id=f"semantic:fivek-{index:05d}",
                fit_weight=1.0,
            )
        next(row for row in records if row["dataset_id"] == "fivek")[
            "camera_device_id"
        ] = "fivek:device:hmac-sha256-v1:" + "a" * 64
        fodb_sizes = [
            size
            for size, count in contract.FORMAL_FODB_GROUP_SIZES.items()
            for _ in range(count)
        ]
        for scene_index, size in enumerate(fodb_sizes):
            scene_id = f"fodb:scene-{scene_index:04d}"
            group_id = f"semantic:fodb-{scene_index:04d}"
            for device_index in range(size):
                append_record(
                    dataset="fodb",
                    image_id=f"fodb:d{device_index:02d}:scene-{scene_index:04d}",
                    group_id=group_id,
                    fit_weight=1.0 / size,
                    device_id=f"fodb:d{device_index:02d}",
                    scene_id=scene_id,
                )
        records.sort(
            key=lambda record: (
                hashlib.sha256(
                    f"{contract.EMBEDDING_ORDER_NAMESPACE}\0{record['image_id']}".encode(
                        "utf-8"
                    )
                ).hexdigest(),
                str(record["image_id"]),
            )
        )
        image_ids = [str(record["image_id"]) for record in records]
        datasets = [str(record["dataset_id"]) for record in records]
        manifest = root / "qwen3vl2b_input_manifest_v3_formal.jsonl"
        manifest.write_text(
            "".join(
                json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
                for record in records
            ),
            encoding="utf-8",
        )
        manifest_sha256 = hashlib.sha256(manifest.read_bytes()).hexdigest()

        qa = root / "qwen3vl2b_input_manifest_v3_formal.qa.json"
        qa_value = {
            "schema_version": contract.MANIFEST_QA_SCHEMA,
            "status": "complete",
            "output_manifest_path": str(manifest.resolve()),
            "output_manifest_sha256": manifest_sha256,
            "records": len(records),
            "records_by_dataset": dict(Counter(datasets)),
            "semantic_groups": sum(contract.FORMAL_GROUPS_BY_DATASET.values()),
            "semantic_groups_by_dataset": contract.FORMAL_GROUPS_BY_DATASET,
            "sort_namespace": contract.EMBEDDING_ORDER_NAMESPACE,
            "sort_policy": contract.EMBEDDING_ORDER_POLICY,
            "dataset_balance_applied": False,
            "fit_weight_scope": "within_semantic_group_only",
            "lineage_manifest_path": str(root / "joint-lineage.jsonl"),
            "lineage_manifest_sha256": lineage_sha256,
        }
        write_json(qa, qa_value)
        qa_sha256 = hashlib.sha256(qa.read_bytes()).hexdigest()

        shard_rows: list[dict[str, object]] = []
        for shard_index, (start, end) in enumerate(contract._expected_shard_bounds()):
            members = datasets[start:end]
            shard_rows.append(
                {
                    "shard_index": shard_index,
                    "shard_id": f"shard-{shard_index:03d}",
                    "start": start,
                    "end": end,
                    "range_semantics": "[start,end)",
                    "record_count": end - start,
                    "dataset_counts": dict(Counter(members)),
                    "split_counts": {"train": end - start},
                    "covers_all_three_datasets": True,
                    "missing_datasets": [],
                    "image_ids_sha256": contract.canonical_sha256(image_ids[start:end]),
                    "suggested_part_filename": contract._expected_part_filename(
                        shard_index, start, end
                    ),
                }
            )
        plan_value = {
            "schema_version": contract.SHARD_PLAN_SCHEMA,
            "manifest_path": str(manifest.resolve()),
            "manifest_sha256": manifest_sha256,
            "manifest_record_count": len(records),
            "manifest_image_ids_sha256": contract.canonical_sha256(image_ids),
            "manifest_qa_path": str(qa.resolve()),
            "manifest_qa_sha256": qa_sha256,
            "shard_size": contract.FORMAL_SHARD_SIZE,
            "shard_count": contract.FORMAL_SHARD_COUNT,
            "part_prefix": contract.FORMAL_PART_PREFIX,
            "range_semantics": "[start,end)",
            "formal_record_count_contract_enforced": True,
            "records_by_dataset": contract.FORMAL_RECORDS_BY_DATASET,
            "expected_records_by_dataset": contract.FORMAL_RECORDS_BY_DATASET,
            "semantic_groups": sum(contract.FORMAL_GROUPS_BY_DATASET.values()),
            "semantic_groups_by_dataset": contract.FORMAL_GROUPS_BY_DATASET,
            "expected_semantic_groups_by_dataset": contract.FORMAL_GROUPS_BY_DATASET,
            "formal_semantic_group_contract_enforced": True,
            "fodb_camera_devices": contract.FORMAL_FODB_DEVICE_COUNT,
            "expected_fodb_camera_devices": contract.FORMAL_FODB_DEVICE_COUNT,
            "all_shards_cover_all_three_datasets": True,
            "shards_covering_all_three_datasets": contract.FORMAL_SHARD_COUNT,
            "shard_index_sha256": contract.canonical_sha256(shard_rows),
            "shards": shard_rows,
        }
        plan = root / "qwen3vl2b_shard_plan_v1_formal.json"
        write_json(plan, plan_value)

        return SimpleNamespace(
            root=root,
            extractor=extractor,
            model=model,
            manifest=manifest,
            qa=qa,
            plan=plan,
            shard_root=root / "outputs" / "formal-shards",
            merged=root / "outputs" / "qwen3vl2b-formal.npy",
            smoke=root / "qualification" / "qwen3vl2b-smoke-00000-00012.npy",
            image_ids=image_ids,
        )

    def _build(self, fixture: SimpleNamespace, output: Path) -> dict[str, object]:
        return contract.build_contract(
            extractor_path=fixture.extractor,
            model_path=fixture.model,
            manifest_path=fixture.manifest,
            manifest_qa_path=fixture.qa,
            plan_path=fixture.plan,
            shard_root=fixture.shard_root,
            merged_output=fixture.merged,
            smoke_output=fixture.smoke,
            python_executable=Path(sys.executable),
            output_path=output,
            runtime_environment=RUNTIME,
        )

    def test_builds_deterministic_content_bound_contract_and_never_clobbers(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            first_path = fixture.root / "contract-one.json"
            first = self._build(fixture, first_path)
            second_path = fixture.root / "contract-two.json"
            second = self._build(fixture, second_path)

            self.assertEqual(first, second)
            self.assertEqual(first_path.read_bytes(), second_path.read_bytes())
            self.assertEqual(first["schema_version"], contract.CONTRACT_SCHEMA)
            self.assertEqual(first["contract_id"], contract.CONTRACT_ID)
            self.assertEqual(first["inference"]["batch_size"], 4)
            self.assertEqual(first["inference"]["compute_dtype"], "bfloat16")
            self.assertEqual(first["geometry"]["policy"], "square_three_crop")
            self.assertEqual(len(first["outputs"]["parts"]), 9)
            self.assertEqual(
                first["outputs"]["parts"][0]["array_path"],
                str(
                    fixture.shard_root.resolve()
                    / "qwen3vl2b.part-000-00000-02048.npy"
                ),
            )
            self.assertEqual(
                first["outputs"]["parts"][-1]["array_path"],
                str(
                    fixture.shard_root.resolve()
                    / "qwen3vl2b.part-008-16384-16673.npy"
                ),
            )
            smoke = first["outputs"]["smoke"]
            self.assertEqual((smoke["start"], smoke["end"]), (0, 12))
            self.assertFalse(smoke["merge_input"])
            self.assertEqual(
                smoke["image_ids_sha256"],
                contract.canonical_sha256(fixture.image_ids[:12]),
            )
            self.assertEqual(
                first["model"]["bundle_sha256"],
                contract.canonical_sha256(first["model"]["bundle_manifest"]),
            )
            relative_model_files = [
                row["relative_path"] for row in first["model"]["bundle_manifest"]
            ]
            self.assertEqual(
                relative_model_files,
                [
                    "config.json",
                    "model.safetensors",
                    "scripts/qwen3_vl_embedding.py",
                ],
            )
            self.assertEqual(
                first["runtime"]["software_environment_sha256"],
                contract.canonical_sha256(first["runtime"]["software_environment"]),
            )
            self.assertEqual(
                first["runtime"]["accelerator_compatibility_sha256"],
                contract.canonical_sha256(
                    first["runtime"]["accelerator_compatibility"]
                ),
            )
            self.assertEqual(
                first["runtime"]["software_environment_policy"],
                "exact_across_shards",
            )
            self.assertEqual(
                first["runtime"]["accelerator_compatibility_policy"],
                "exact_class_across_shards_excluding_device_index",
            )
            self.assertEqual(first["outputs"]["merged"]["run_id"], "merged")

            protected = first_path.read_bytes()
            with self.assertRaises(FileExistsError):
                self._build(fixture, first_path)
            self.assertEqual(first_path.read_bytes(), protected)

    def test_rejects_duplicate_keys_in_json_and_jsonl_inputs(self) -> None:
        cases = ("manifest", "qa", "plan")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                fixture = self._fixture(Path(directory))
                if case == "manifest":
                    lines = fixture.manifest.read_text(encoding="utf-8").splitlines()
                    first = json.loads(lines[0])
                    lines[0] = (
                        '{"schema_version":"semantic_embedding_input_manifest_v1",'
                        '"image_id":"duplicate-a","image_id":"duplicate-b",'
                        f'"image_path":{json.dumps(first["image_path"])},'
                        f'"proxy_sha256":{json.dumps(first["proxy_sha256"])},'
                        f'"dataset_id":{json.dumps(first["dataset_id"])}' + "}"
                    )
                    fixture.manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
                else:
                    path = fixture.qa if case == "qa" else fixture.plan
                    payload = path.read_text(encoding="utf-8")
                    payload = payload.replace(
                        '"schema_version":',
                        '"schema_version":"duplicate","schema_version":',
                        1,
                    )
                    path.write_text(payload, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                    self._build(fixture, fixture.root / "contract.json")
                self.assertFalse((fixture.root / "contract.json").exists())

    def test_contract_schema_is_accepted_by_current_extractor_validator(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            output = fixture.root / "contract.json"
            built = self._build(fixture, output)
            loaded, contract_sha256, _, resolved_contract = extractor_runtime._load_contract(
                output
            )
            self.assertEqual(loaded, built)
            self.assertEqual(
                contract_sha256, hashlib.sha256(output.read_bytes()).hexdigest()
            )
            self.assertEqual(resolved_contract, output.resolve())

            records = extractor_runtime.read_jsonl(fixture.manifest)
            image_ids = extractor_runtime.manifest_image_ids(records)
            first = built["outputs"]["parts"][0]
            args = argparse.Namespace(
                contract=output,
                run_id=first["run_id"],
                output=Path(first["array_path"]),
                instruction=contract.DEFAULT_INSTRUCTION,
                dtype="bfloat16",
                attn_implementation="sdpa",
                batch_size=4,
                max_edge=512,
                max_pixels=512 * 512,
                geometry_policy="square_three_crop",
            )
            binding = extractor_runtime._validate_extract_contract(
                args,
                manifest_path=fixture.manifest.resolve(),
                manifest_sha256=extractor_runtime.sha256_file(fixture.manifest),
                records=records,
                image_ids=image_ids,
                extractor_path=fixture.extractor.resolve(),
                extractor_sha256=extractor_runtime.sha256_file(fixture.extractor),
                model_path=fixture.model.resolve(),
                model_bundle=extractor_runtime.build_model_bundle_manifest(
                    fixture.model
                ),
                start=int(first["start"]),
                end=int(first["end"]),
            )
            self.assertEqual(binding["run_id"], "shard-000")
            self.assertEqual(binding["run_kind"], "formal_shard")

    def test_rejects_even_self_consistent_wrong_shard_names_and_ranges(self) -> None:
        cases = ("filename", "range")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                fixture = self._fixture(Path(directory))
                plan = json.loads(fixture.plan.read_text(encoding="utf-8"))
                if case == "filename":
                    plan["shards"][3]["suggested_part_filename"] = "wrong-part.npy"
                else:
                    plan["shards"][3]["start"] += 1
                plan["shard_index_sha256"] = contract.canonical_sha256(plan["shards"])
                write_json(fixture.plan, plan)
                with self.assertRaisesRegex(
                    ValueError,
                    "unexpected part filename|unexpected range bounds",
                ):
                    self._build(fixture, fixture.root / "contract.json")

    def test_rejects_broken_manifest_group_semantics_before_contract_write(self) -> None:
        cases = ("weight", "split", "lineage")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                fixture = self._fixture(Path(directory))
                rows = [
                    json.loads(line)
                    for line in fixture.manifest.read_text(encoding="utf-8").splitlines()
                ]
                target = next(
                    row for row in rows if row["dataset_id"] in {"raise", "fivek"}
                )
                if case == "weight":
                    target["fit_weight"] = 0.5
                elif case == "split":
                    target["split"] = "unsupported"
                else:
                    target["lineage_manifest_sha256"] = "f" * 64
                fixture.manifest.write_text(
                    "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
                    encoding="utf-8",
                )
                with self.assertRaisesRegex(
                    ValueError,
                    "weight|split|lineage",
                ):
                    self._build(fixture, fixture.root / "contract.json")
                self.assertFalse((fixture.root / "contract.json").exists())

    def test_rejects_changed_input_or_model_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            output = fixture.root / "contract.json"
            original = contract._assert_file_unchanged
            changed = False

            def mutate_manifest(
                path: Path,
                identity: tuple[int, int, int, int, int],
                digest: str,
            ) -> None:
                nonlocal changed
                if path == fixture.manifest.resolve() and not changed:
                    with path.open("ab") as handle:
                        handle.write(b"\n")
                    changed = True
                original(path, identity, digest)

            with mock.patch.object(
                contract, "_assert_file_unchanged", side_effect=mutate_manifest
            ):
                with self.assertRaisesRegex(RuntimeError, "changed after validation"):
                    self._build(fixture, output)
            self.assertFalse(output.exists())

        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            output = fixture.root / "contract.json"
            original_model_check = contract._assert_model_bundle_unchanged

            def mutate_model(
                model: Path,
                identities: dict[str, tuple[int, int, int, int, int]],
            ) -> None:
                (model / "model.safetensors").write_bytes(b"changed")
                original_model_check(model, identities)

            with mock.patch.object(
                contract,
                "_assert_model_bundle_unchanged",
                side_effect=mutate_model,
            ):
                with self.assertRaisesRegex(RuntimeError, "model file changed"):
                    self._build(fixture, output)
            self.assertFalse(output.exists())

    def test_rejects_unsafe_output_layout_and_wrong_python_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            fixture.smoke = fixture.shard_root / "smoke.npy"
            with self.assertRaisesRegex(ValueError, "smoke output must be outside"):
                self._build(fixture, fixture.root / "contract.json")

        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            colliding_contract = fixture.merged.with_suffix(
                fixture.merged.suffix + ".commit.json"
            )
            with self.assertRaisesRegex(ValueError, "colliding artifact paths"):
                self._build(fixture, colliding_contract)

        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            other_python = fixture.root / "other-python"
            other_python.write_bytes(b"not the active interpreter")
            with self.assertRaisesRegex(ValueError, "interpreter running"):
                contract.build_contract(
                    extractor_path=fixture.extractor,
                    model_path=fixture.model,
                    manifest_path=fixture.manifest,
                    manifest_qa_path=fixture.qa,
                    plan_path=fixture.plan,
                    shard_root=fixture.shard_root,
                    merged_output=fixture.merged,
                    smoke_output=fixture.smoke,
                    python_executable=other_python,
                    output_path=fixture.root / "contract.json",
                    runtime_environment=RUNTIME,
                )

    def test_atomic_no_clobber_preserves_racing_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._fixture(Path(directory))
            output = fixture.root / "contract.json"

            def racing_link(_: object, target: object) -> None:
                Path(target).write_text("created by another process\n", encoding="utf-8")
                raise FileExistsError("synthetic race")

            with mock.patch.object(contract.os, "link", side_effect=racing_link):
                with self.assertRaisesRegex(FileExistsError, "appeared during construction"):
                    self._build(fixture, output)
            self.assertEqual(
                output.read_text(encoding="utf-8"), "created by another process\n"
            )
            self.assertEqual(list(fixture.root.glob(".contract.json.*.tmp")), [])


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import argparse
import builtins
import copy
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image


SCRIPT_PATH = Path(__file__).parents[1] / "scripts" / "extract_qwen3_vl_embeddings.py"
SPEC = importlib.util.spec_from_file_location("extract_qwen3_vl_embeddings_script", SCRIPT_PATH)
assert SPEC is not None and SPEC.loader is not None
qwen = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(qwen)


class FakeTensor:
    def __init__(self, values: np.ndarray) -> None:
        self.values = values

    def detach(self) -> "FakeTensor":
        return self

    def float(self) -> "FakeTensor":
        return self

    def cpu(self) -> "FakeTensor":
        return self

    def numpy(self) -> np.ndarray:
        return self.values


class FakeEmbedder:
    calls: list[int] = []
    fail_batch = False
    fail_pixel_values: set[int] = set()
    nan_pixel_values: set[int] = set()

    def __init__(self, *_: object, **__: object) -> None:
        pass

    @staticmethod
    def _preprocess_inputs(_: list[list[dict]]) -> dict:
        return {"pixel_values": object(), "image_grid_thw": object()}

    def process(self, inputs: list[dict], normalize: bool) -> FakeTensor:
        del normalize
        self.calls.append(len(inputs))
        pixels = [int(item["image"].getpixel((0, 0))[0]) for item in inputs]
        if self.fail_batch and len(inputs) > 1:
            raise RuntimeError("synthetic batch failure")
        if any(pixel in self.fail_pixel_values for pixel in pixels):
            raise RuntimeError("synthetic sample failure")
        values = np.zeros((len(inputs), 2048), dtype=np.float32)
        for index, pixel in enumerate(pixels):
            values[index, pixel % 2048] = 1.0
            if pixel in self.nan_pixel_values:
                values[index, 0] = np.nan
        return FakeTensor(values)


class ExtractQwen3VlEmbeddingTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeEmbedder.calls = []
        FakeEmbedder.fail_batch = False
        FakeEmbedder.fail_pixel_values = set()
        FakeEmbedder.nan_pixel_values = set()

    def _fixture(self, root: Path, count: int = 5) -> tuple[Path, Path, list[dict]]:
        model = root / "model"
        (model / "scripts").mkdir(parents=True)
        (model / "scripts" / "qwen3_vl_embedding.py").write_text("# mock\n", encoding="utf-8")
        (model / "model.safetensors").write_bytes(b"mock weights")
        records: list[dict] = []
        for index in range(count):
            image = root / f"image-{index}.png"
            Image.new("RGB", (8, 8), color=(index + 1, 0, 0)).save(image)
            records.append({"image_id": f"image:{index}", "image_path": str(image)})
        manifest = root / "manifest.jsonl"
        qwen.write_jsonl(manifest, records)
        return manifest, model, records

    def _args(
        self,
        manifest: Path,
        model: Path,
        output: Path,
        *,
        start: int = 0,
        end: int | None = None,
        batch_size: int = 2,
        geometry_policy: str = "square_center_crop",
    ) -> argparse.Namespace:
        return argparse.Namespace(
            manifest=manifest,
            output=output,
            model_path=model,
            contract=None,
            run_id=None,
            allow_uncontracted_diagnostic=True,
            start=start,
            end=end,
            batch_size=batch_size,
            workers=1,
            max_edge=512,
            max_pixels=512 * 512,
            geometry_policy=geometry_policy,
            instruction="test instruction",
            dtype="float32",
            attn_implementation="sdpa",
            overwrite=False,
        )

    def _extract(self, args: argparse.Namespace) -> dict:
        fake_torch = self._fake_torch()
        with patch.dict("sys.modules", {"torch": fake_torch}), patch.object(
            qwen, "load_embedder_class", return_value=FakeEmbedder
        ):
            return qwen.extract(args)

    @staticmethod
    def _fake_torch() -> types.SimpleNamespace:
        return types.SimpleNamespace(
            __version__="test-torch",
            float32="float32",
            float16="float16",
            bfloat16="bfloat16",
        )

    @staticmethod
    def _formal_fake_torch() -> types.SimpleNamespace:
        cuda = types.SimpleNamespace(
            is_available=lambda: True,
            current_device=lambda: 0,
            get_device_name=lambda _index: "NVIDIA RTX A6000",
            get_device_capability=lambda _index: (8, 6),
        )
        return types.SimpleNamespace(
            __version__="2.test",
            float32="float32",
            float16="float16",
            bfloat16="bfloat16",
            cuda=cuda,
            version=types.SimpleNamespace(cuda="12.test"),
            backends=types.SimpleNamespace(
                cudnn=types.SimpleNamespace(version=lambda: 90_100)
            ),
        )

    def _formal_contract_fixture(self, root: Path) -> types.SimpleNamespace:
        """Build a full-size formal manifest without creating 16,673 images."""

        model = root / "model"
        (model / "scripts").mkdir(parents=True)
        (model / "scripts" / "qwen3_vl_embedding.py").write_text(
            "# formal model fixture\n", encoding="utf-8"
        )
        (model / "model.safetensors").write_bytes(b"formal model weights")

        records: list[dict[str, object]] = []
        missing_proxy_root = root / "missing-proxies"
        lineage_sha256 = hashlib.sha256(b"formal lineage fixture").hexdigest()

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
                    "schema_version": qwen.FORMAL_MANIFEST_SCHEMA,
                    "image_id": image_id,
                    "image_path": str(
                        missing_proxy_root / f"{image_id.replace(':', '-')}.jpg"
                    ),
                    "proxy_sha256": hashlib.sha256(
                        image_id.encode("utf-8")
                    ).hexdigest(),
                    "dataset_id": dataset,
                    "semantic_group_id": group_id,
                    "split": "train",
                    "fit_weight": fit_weight,
                    "camera_device_id": device_id,
                    "scene_id": scene_id,
                    "lineage_manifest_sha256": lineage_sha256,
                }
            )

        for index in range(qwen.FORMAL_RECORDS_BY_DATASET["raise"]):
            append_record(
                dataset="raise",
                image_id=f"raise:formal-{index:05d}",
                group_id=f"semantic:raise-{index:05d}",
                fit_weight=1.0,
            )
        for index in range(qwen.FORMAL_RECORDS_BY_DATASET["fivek"]):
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
            for size, count in qwen.FORMAL_FODB_GROUP_SIZES.items()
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
                    f"{qwen.FORMAL_ORDER_NAMESPACE}\0{record['image_id']}".encode(
                        "utf-8"
                    )
                ).hexdigest(),
                str(record["image_id"]),
            )
        )
        image_ids = [str(record["image_id"]) for record in records]
        datasets = [str(record["dataset_id"]) for record in records]
        manifest = root / "formal-manifest.jsonl"
        qwen.write_jsonl(manifest, records)
        manifest_sha256 = qwen.sha256_file(manifest)

        manifest_qa = root / "manifest.qa.json"
        qwen.write_json(
            manifest_qa,
            {
                "schema_version": qwen.FORMAL_MANIFEST_QA_SCHEMA,
                "status": "complete",
                "output_manifest_path": str(manifest.resolve()),
                "output_manifest_sha256": manifest_sha256,
                "records": len(records),
                "records_by_dataset": dict(Counter(datasets)),
                "semantic_groups": sum(qwen.FORMAL_GROUPS_BY_DATASET.values()),
                "semantic_groups_by_dataset": qwen.FORMAL_GROUPS_BY_DATASET,
                "sort_namespace": qwen.FORMAL_ORDER_NAMESPACE,
                "sort_policy": qwen.FORMAL_ORDER_POLICY,
                "dataset_balance_applied": False,
                "fit_weight_scope": "within_semantic_group_only",
                "lineage_manifest_path": str(root / "joint-lineage.jsonl"),
                "lineage_manifest_sha256": lineage_sha256,
            },
        )
        manifest_qa_sha256 = qwen.sha256_file(manifest_qa)

        shard_rows: list[dict[str, object]] = []
        for shard_index, (start, end) in enumerate(qwen._formal_shard_bounds()):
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
                    "image_ids_sha256": qwen.canonical_sha256(image_ids[start:end]),
                    "suggested_part_filename": qwen._formal_part_filename(
                        shard_index, start, end
                    ),
                }
            )
        shard_plan = root / "shard-plan.json"
        qwen.write_json(
            shard_plan,
            {
                "schema_version": qwen.FORMAL_SHARD_PLAN_SCHEMA,
                "manifest_path": str(manifest.resolve()),
                "manifest_sha256": manifest_sha256,
                "manifest_record_count": len(records),
                "manifest_image_ids_sha256": qwen.canonical_sha256(image_ids),
                "manifest_qa_path": str(manifest_qa.resolve()),
                "manifest_qa_sha256": manifest_qa_sha256,
                "shard_size": qwen.FORMAL_SHARD_SIZE,
                "shard_count": qwen.FORMAL_SHARD_COUNT,
                "part_prefix": qwen.FORMAL_PART_PREFIX,
                "range_semantics": "[start,end)",
                "formal_record_count_contract_enforced": True,
                "records_by_dataset": qwen.FORMAL_RECORDS_BY_DATASET,
                "expected_records_by_dataset": qwen.FORMAL_RECORDS_BY_DATASET,
                "semantic_groups": sum(qwen.FORMAL_GROUPS_BY_DATASET.values()),
                "semantic_groups_by_dataset": qwen.FORMAL_GROUPS_BY_DATASET,
                "expected_semantic_groups_by_dataset": qwen.FORMAL_GROUPS_BY_DATASET,
                "formal_semantic_group_contract_enforced": True,
                "fodb_camera_devices": qwen.FORMAL_FODB_DEVICE_COUNT,
                "expected_fodb_camera_devices": qwen.FORMAL_FODB_DEVICE_COUNT,
                "all_shards_cover_all_three_datasets": True,
                "shards_covering_all_three_datasets": qwen.FORMAL_SHARD_COUNT,
                "shard_index_sha256": qwen.canonical_sha256(shard_rows),
                "shards": shard_rows,
            },
        )

        model_bundle = qwen.build_model_bundle_manifest(model)
        instruction = qwen.DEFAULT_INSTRUCTION
        fake_torch = self._formal_fake_torch()
        with patch.object(
            qwen, "distribution_version", return_value="test-package-version"
        ):
            software = qwen.software_environment(fake_torch)
        accelerator, _ = qwen.accelerator_environment(fake_torch)
        shard_root = (root / "formal-shards").resolve()
        shard_root.mkdir(parents=True)

        def sidecars(array_path: Path) -> dict[str, str]:
            resolved = array_path.resolve()
            paths = qwen.output_paths(resolved)
            return {
                "array_path": str(resolved),
                "metadata_path": str(paths["metadata"].resolve()),
                "image_id_index_path": str(paths["index"].resolve()),
            }

        parts: list[dict[str, object]] = []
        for index, (start, end) in enumerate(qwen._formal_shard_bounds()):
            array_path = shard_root / qwen._formal_part_filename(index, start, end)
            parts.append(
                {
                    "run_id": f"shard-{index:03d}",
                    "shard_index": index,
                    "start": start,
                    "end": end,
                    "record_count": end - start,
                    "image_ids_sha256": qwen.canonical_sha256(
                        image_ids[start:end]
                    ),
                    **sidecars(array_path),
                }
            )

        merged = (root / "merged" / "embeddings.npy").resolve()
        smoke = (root / "qualification" / "smoke.npy").resolve()
        python = Path(sys.executable).expanduser().resolve()
        contract_value: dict[str, object] = {
            "schema_version": qwen.FORMAL_CONTRACT_SCHEMA,
            "contract_id": qwen.FORMAL_CONTRACT_ID,
            "manifest": {
                "path": str(manifest.resolve()),
                "sha256": manifest_sha256,
                "record_count": len(records),
                "image_ids_sha256": qwen.canonical_sha256(image_ids),
            },
            "manifest_qa": {
                "path": str(manifest_qa.resolve()),
                "sha256": manifest_qa_sha256,
                "schema_version": qwen.FORMAL_MANIFEST_QA_SCHEMA,
                "status": "complete",
            },
            "shard_plan": {
                "path": str(shard_plan.resolve()),
                "sha256": qwen.sha256_file(shard_plan),
                "schema_version": qwen.FORMAL_SHARD_PLAN_SCHEMA,
                "shard_count": qwen.FORMAL_SHARD_COUNT,
                "shard_index_sha256": qwen.canonical_sha256(shard_rows),
            },
            "extractor": {
                "path": str(SCRIPT_PATH.resolve()),
                "sha256": qwen.sha256_file(SCRIPT_PATH),
            },
            "model": {
                "path": str(model.resolve()),
                "bundle_manifest": model_bundle,
                "bundle_sha256": qwen.canonical_sha256(model_bundle),
                "script_relative_path": "scripts/qwen3_vl_embedding.py",
                "script_sha256": qwen.bundle_file_sha256(
                    model_bundle, "scripts/qwen3_vl_embedding.py"
                ),
                "weights_relative_path": "model.safetensors",
                "weights_sha256": qwen.bundle_file_sha256(
                    model_bundle, "model.safetensors"
                ),
            },
            "instruction": {
                "text": instruction,
                "utf8_sha256": hashlib.sha256(instruction.encode("utf-8")).hexdigest(),
            },
            "inference": {
                "compute_dtype": "bfloat16",
                "storage_dtype": "float32",
                "attn_implementation": "sdpa",
                "batch_size": 4,
                "batch_fallback_policy": qwen.BATCH_FALLBACK_POLICY,
                "normalized": True,
                "embedding_dimension": 2048,
                "progress_chain_schema_version": qwen.PROGRESS_CHAIN_SCHEMA,
            },
            "geometry": {
                "policy": "square_three_crop",
                "policy_version": qwen.GEOMETRY_POLICY_VERSION,
                "max_edge": 512,
                "max_pixels": 512 * 512,
                "target_size": [512, 512],
                "views_per_record": 3,
                "crop_positions": [
                    "leading_square",
                    "center_square",
                    "trailing_square",
                ],
                "view_aggregation": qwen.VIEW_AGGREGATION,
                "strict_image_preprocess_guard": qwen.STRICT_IMAGE_PREPROCESS_GUARD,
                "decode_orientation": "exif_transpose",
                "color_mode": "RGB",
                "resize_resampling": "PIL.Image.Resampling.LANCZOS",
            },
            "runtime": {
                "python_executable": {
                    "path": str(Path(sys.executable).expanduser()),
                    "resolved_path": str(python),
                    "sha256": qwen.sha256_file(python),
                },
                "software_environment": software,
                "software_environment_sha256": qwen.canonical_sha256(software),
                "software_environment_policy": "exact_across_shards",
                "accelerator_compatibility": accelerator,
                "accelerator_compatibility_sha256": qwen.canonical_sha256(
                    accelerator
                ),
                "accelerator_compatibility_policy": (
                    "exact_class_across_shards_excluding_device_index"
                ),
            },
            "outputs": {
                "shard_root": str(shard_root),
                "parts": parts,
                "merged": {"run_id": "merged", **sidecars(merged)},
                "smoke": {
                    "run_id": "smoke-000",
                    "start": qwen.FORMAL_SMOKE_START,
                    "end": qwen.FORMAL_SMOKE_END,
                    "record_count": qwen.FORMAL_SMOKE_END - qwen.FORMAL_SMOKE_START,
                    "image_ids_sha256": qwen.canonical_sha256(
                        image_ids[qwen.FORMAL_SMOKE_START : qwen.FORMAL_SMOKE_END]
                    ),
                    **sidecars(smoke),
                    "qualification_only": True,
                    "merge_input": False,
                },
            },
        }
        contract_path = root / "extraction-contract.json"
        qwen.write_json(contract_path, contract_value)
        return types.SimpleNamespace(
            root=root,
            manifest=manifest,
            model=model,
            records=records,
            image_ids=image_ids,
            manifest_qa=manifest_qa,
            shard_plan=shard_plan,
            contract=contract_path,
            contract_value=contract_value,
            parts=parts,
            merged=merged,
            smoke=smoke,
            instruction=instruction,
            fake_torch=fake_torch,
            distribution_version="test-package-version",
        )

    @staticmethod
    def _contract_extract_args(
        fixture: types.SimpleNamespace, *, part_index: int = 0
    ) -> argparse.Namespace:
        part = fixture.parts[part_index]
        return argparse.Namespace(
            manifest=fixture.manifest,
            output=Path(part["array_path"]),
            model_path=fixture.model,
            contract=fixture.contract,
            run_id=part["run_id"],
            allow_uncontracted_diagnostic=False,
            start=part["start"],
            end=part["end"],
            batch_size=4,
            workers=1,
            max_edge=512,
            max_pixels=512 * 512,
            geometry_policy="square_three_crop",
            instruction=fixture.instruction,
            dtype="bfloat16",
            attn_implementation="sdpa",
            overwrite=False,
        )

    def _contract_part_snapshots(
        self, fixture: types.SimpleNamespace
    ) -> list[qwen.PartSnapshot]:
        contract_sha256 = qwen.sha256_file(fixture.contract)
        model = fixture.contract_value["model"]
        inference = fixture.contract_value["inference"]
        geometry = fixture.contract_value["geometry"]
        runtime = fixture.contract_value["runtime"]
        instruction = fixture.contract_value["instruction"]
        snapshots: list[qwen.PartSnapshot] = []
        for row in fixture.parts:
            metadata = {
                "extractor_sha256": qwen.sha256_file(SCRIPT_PATH),
                "model_path": model["path"],
                "model_bundle_manifest": model["bundle_manifest"],
                "model_bundle_sha256": model["bundle_sha256"],
                "model_script_sha256": model["script_sha256"],
                "model_weights_sha256": model["weights_sha256"],
                "instruction": instruction["text"],
                "dtype": inference["compute_dtype"],
                "storage_dtype": inference["storage_dtype"],
                "attn_implementation": inference["attn_implementation"],
                "batch_size": inference["batch_size"],
                "batch_fallback_policy": inference["batch_fallback_policy"],
                "normalized": inference["normalized"],
                "embedding_dimension": inference["embedding_dimension"],
                "progress_chain_schema_version": inference[
                    "progress_chain_schema_version"
                ],
                "geometry_policy": geometry["policy"],
                "geometry_policy_version": geometry["policy_version"],
                "max_edge": geometry["max_edge"],
                "max_pixels": geometry["max_pixels"],
                "geometry_target_size": geometry["target_size"],
                "geometry_views_per_record": geometry["views_per_record"],
                "view_aggregation": geometry["view_aggregation"],
                "strict_image_preprocess_guard": geometry[
                    "strict_image_preprocess_guard"
                ],
                "software_environment": runtime["software_environment"],
                "software_environment_sha256": runtime[
                    "software_environment_sha256"
                ],
                "accelerator_compatibility": runtime[
                    "accelerator_compatibility"
                ],
                "accelerator_compatibility_sha256": runtime[
                    "accelerator_compatibility_sha256"
                ],
                "shard_start": row["start"],
                "shard_end": row["end"],
                "shard_image_ids_sha256": row["image_ids_sha256"],
                "extraction_contract_sha256": contract_sha256,
                "extraction_contract_id": fixture.contract_value["contract_id"],
                "extraction_contract_run_id": row["run_id"],
                "extraction_contract_run_kind": "formal_shard",
            }
            snapshots.append(
                qwen.PartSnapshot(
                    metadata=metadata,
                    path=Path(row["array_path"]).resolve(),
                    array_payload=b"",
                    array_identity=(0, 0, 0, 0, 0),
                    metadata_path=Path(row["metadata_path"]).resolve(),
                    metadata_payload=b"",
                    metadata_identity=(0, 0, 0, 0, 0),
                    index_path=Path(row["image_id_index_path"]).resolve(),
                    index_payload=b"",
                    index_identity=(0, 0, 0, 0, 0),
                )
            )
        return snapshots

    def _write_part(
        self,
        output: Path,
        manifest: Path,
        records: list[dict],
        *,
        start: int,
        end: int,
        values: np.ndarray,
        failed: int = 0,
        errors: list[dict] | None = None,
    ) -> None:
        np.save(output, values)
        ids = [record["image_id"] for record in records]
        index = qwen.image_id_index_rows(ids[start:end], start)
        qwen.write_jsonl(qwen.output_paths(output)["index"], index)
        model_bundle = [
            {
                "relative_path": "model.safetensors",
                "size_bytes": 12,
                "sha256": "a" * 64,
            },
            {
                "relative_path": "scripts/qwen3_vl_embedding.py",
                "size_bytes": 8,
                "sha256": "b" * 64,
            },
        ]
        metadata = {
            "schema_version": "qwen3_vl_embedding_store_v2",
            "store_kind": "shard",
            "manifest_path": str(manifest.resolve()),
            "manifest_sha256": qwen.sha256_file(manifest),
            "manifest_record_count": len(records),
            "manifest_image_ids_sha256": qwen.canonical_sha256(ids),
            "extractor_sha256": "extractor",
            "model_script_sha256": "b" * 64,
            "model_weights_sha256": "a" * 64,
            "model_bundle_manifest": model_bundle,
            "model_bundle_sha256": qwen.canonical_sha256(model_bundle),
            "instruction": "instruction",
            "dtype": "float32",
            "storage_dtype": "float32",
            "attn_implementation": "sdpa",
            "batch_size": 2,
            "batch_fallback_policy": qwen.BATCH_FALLBACK_POLICY,
            "progress_chain_schema_version": qwen.PROGRESS_CHAIN_SCHEMA,
            "extraction_contract_sha256": "0" * 64,
            "extraction_contract_path": None,
            "extraction_contract_id": "uncontracted-diagnostic",
            "extraction_contract_run_id": "uncontracted-diagnostic",
            "extraction_contract_run_kind": "uncontracted_diagnostic",
            "max_edge": 512,
            "max_pixels": 512 * 512,
            "geometry_policy": "square_center_crop",
            "geometry_policy_version": qwen.GEOMETRY_POLICY_VERSION,
            "geometry_target_size": [512, 512],
            "geometry_views_per_record": 1,
            "view_aggregation": qwen.VIEW_AGGREGATION,
            "strict_image_preprocess_guard": qwen.STRICT_IMAGE_PREPROCESS_GUARD,
            "software_environment": {"fixture": True},
            "software_environment_sha256": qwen.canonical_sha256({"fixture": True}),
            "accelerator_compatibility": {"backend": "fixture"},
            "accelerator_compatibility_sha256": qwen.canonical_sha256(
                {"backend": "fixture"}
            ),
            "embedding_dimension": values.shape[1],
            "normalized": True,
            "shard_start": start,
            "shard_end": end,
            "shard_record_count": end - start,
            "record_count": end - start,
            "shard_image_ids_sha256": qwen.canonical_sha256(ids[start:end]),
            "image_id_index_sha256": qwen.canonical_sha256(index),
            "image_id_index_file_sha256": qwen.sha256_file(
                qwen.output_paths(output)["index"]
            ),
            "failed_record_count": failed,
            "embedding_array_sha256": qwen.sha256_file(output),
        }
        metadata["extraction_fingerprint_sha256"] = qwen.canonical_sha256(
            {key: metadata[key] for key in qwen.EXTRACTION_FINGERPRINT_KEYS}
        )
        metadata["completed_progress_chain_sha256"] = (
            qwen.recompute_progress_chain(
                values,
                shard_start=start,
                completed=end,
                shard_end=end,
                batch_size=metadata["batch_size"],
                extraction_fingerprint_sha256=metadata[
                    "extraction_fingerprint_sha256"
                ],
            )
            if values.ndim == 2 and values.shape[0] == end - start
            else "0" * 64
        )
        qwen.write_json(qwen.output_paths(output)["metadata"], metadata)
        if errors is not None:
            qwen.write_jsonl(qwen.output_paths(output)["errors"], errors)

    def test_formal_contract_extract_validation_accepts_exact_binding(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._formal_contract_fixture(Path(directory))
            args = self._contract_extract_args(fixture)
            binding = qwen._validate_extract_contract(
                args,
                manifest_path=fixture.manifest.resolve(),
                manifest_sha256=qwen.sha256_file(fixture.manifest),
                records=fixture.records,
                image_ids=fixture.image_ids,
                extractor_path=SCRIPT_PATH.resolve(),
                extractor_sha256=qwen.sha256_file(SCRIPT_PATH),
                model_path=fixture.model.resolve(),
                model_bundle=qwen.build_model_bundle_manifest(fixture.model),
                start=args.start,
                end=args.end,
            )

            self.assertEqual(binding["contract_id"], qwen.FORMAL_CONTRACT_ID)
            self.assertEqual(binding["run_id"], "shard-000")
            self.assertEqual(binding["run_kind"], "formal_shard")
            self.assertEqual(binding["sha256"], qwen.sha256_file(fixture.contract))

    def test_contract_cli_mutations_fail_before_torch_import_or_model_load(self) -> None:
        cases = {
            "batch": "contract inference parameters differ",
            "instruction": "contract instruction differs",
            "model": "contract model binding differs",
            "output": "contract run binding differs",
            "run_id": "contract has no unique extraction run_id",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._formal_contract_fixture(root)
            for case, expected in cases.items():
                with self.subTest(case=case):
                    args = self._contract_extract_args(fixture)
                    if case == "batch":
                        args.batch_size += 1
                    elif case == "instruction":
                        args.instruction += " mutated"
                    elif case == "model":
                        _, args.model_path, _ = self._fixture(
                            root / "alternative-model-fixture", count=1
                        )
                    elif case == "output":
                        args.output = root / "unexpected-output.npy"
                    else:
                        args.run_id = "shard-999"

                    real_import = builtins.__import__

                    def reject_torch_import(
                        name: str,
                        globals: dict | None = None,
                        locals: dict | None = None,
                        fromlist: tuple | list = (),
                        level: int = 0,
                    ) -> object:
                        if name == "torch":
                            raise AssertionError(
                                f"{case} contract mutation reached torch import"
                            )
                        return real_import(name, globals, locals, fromlist, level)

                    with patch(
                        "builtins.__import__", side_effect=reject_torch_import
                    ), patch.object(
                        qwen,
                        "load_embedder_class",
                        side_effect=AssertionError(
                            f"{case} contract mutation reached model load"
                        ),
                    ):
                        with self.assertRaisesRegex(ValueError, expected):
                            qwen.extract(args)

                    self.assertFalse(qwen.output_paths(args.output)["partial"].exists())

    def test_formal_contract_mutations_cannot_bypass_gate_with_cli_coordination(
        self,
    ) -> None:
        cases = {
            "contract_id": "unsupported extraction contract ID",
            "shard_root": "contract output part 0 is not canonical",
            "unselected_part": "contract output part 8 is not canonical",
            "artifact_collision": "contract output artifact paths collide",
            "stale_plan_index": "stale shard index",
            "plan_counts": "formal shard 8 differs from the canonical plan",
            "contract_plan_index": "contract shard-plan summary differs",
            "instruction_and_cli": "formal instruction",
            "batch_and_cli": "formal inference",
            "dtype_and_cli": "formal inference",
            "geometry_and_cli": "formal geometry",
            "cpu_runtime": "formal A6000 class",
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = self._formal_contract_fixture(root)
            base_contract = copy.deepcopy(fixture.contract_value)
            base_plan = json.loads(fixture.shard_plan.read_text(encoding="utf-8"))

            for case, expected in cases.items():
                with self.subTest(case=case):
                    contract_value = copy.deepcopy(base_contract)
                    plan_value = copy.deepcopy(base_plan)
                    args = self._contract_extract_args(fixture)

                    if case == "contract_id":
                        contract_value["contract_id"] = "mutated-formal-contract"
                    elif case == "shard_root":
                        contract_value["outputs"]["shard_root"] = str(
                            (root / "different-shard-root").resolve()
                        )
                    elif case == "unselected_part":
                        contract_value["outputs"]["parts"][8]["end"] -= 1
                    elif case == "artifact_collision":
                        smoke = contract_value["outputs"]["smoke"]
                        merged = contract_value["outputs"]["merged"]
                        for field in (
                            "array_path",
                            "metadata_path",
                            "image_id_index_path",
                        ):
                            merged[field] = smoke[field]
                    elif case == "stale_plan_index":
                        plan_value["shards"][8]["record_count"] -= 1
                    elif case == "plan_counts":
                        counts = dict(plan_value["shards"][8]["dataset_counts"])
                        dataset = sorted(counts)[0]
                        counts[dataset] += 1
                        plan_value["shards"][8]["dataset_counts"] = counts
                        plan_value["shard_index_sha256"] = qwen.canonical_sha256(
                            plan_value["shards"]
                        )
                    elif case == "contract_plan_index":
                        contract_value["shard_plan"]["shard_index_sha256"] = "f" * 64
                    elif case == "instruction_and_cli":
                        instruction = fixture.instruction + " coordinated mutation"
                        contract_value["instruction"] = {
                            "text": instruction,
                            "utf8_sha256": hashlib.sha256(
                                instruction.encode("utf-8")
                            ).hexdigest(),
                        }
                        args.instruction = instruction
                    elif case == "batch_and_cli":
                        contract_value["inference"]["batch_size"] = 5
                        args.batch_size = 5
                    elif case == "dtype_and_cli":
                        contract_value["inference"]["compute_dtype"] = "float32"
                        args.dtype = "float32"
                    elif case == "geometry_and_cli":
                        contract_value["geometry"]["policy"] = "square_stretch"
                        args.geometry_policy = "square_stretch"
                    else:
                        accelerator = {
                            "backend": "cpu",
                            "device_name": "CPU",
                            "compute_capability": [],
                            "torch_cuda_version": "none",
                            "cudnn_version": 0,
                        }
                        contract_value["runtime"][
                            "accelerator_compatibility"
                        ] = accelerator
                        contract_value["runtime"][
                            "accelerator_compatibility_sha256"
                        ] = qwen.canonical_sha256(accelerator)

                    qwen.write_json(fixture.shard_plan, plan_value)
                    if case in {"stale_plan_index", "plan_counts"}:
                        contract_value["shard_plan"]["sha256"] = qwen.sha256_file(
                            fixture.shard_plan
                        )
                        if case == "plan_counts":
                            contract_value["shard_plan"][
                                "shard_index_sha256"
                            ] = plan_value["shard_index_sha256"]
                    qwen.write_json(fixture.contract, contract_value)

                    real_import = builtins.__import__

                    def reject_torch_import(
                        name: str,
                        globals: dict | None = None,
                        locals: dict | None = None,
                        fromlist: tuple | list = (),
                        level: int = 0,
                    ) -> object:
                        if name == "torch":
                            raise AssertionError(
                                f"{case} formal mutation reached torch import"
                            )
                        return real_import(name, globals, locals, fromlist, level)

                    with patch(
                        "builtins.__import__", side_effect=reject_torch_import
                    ), patch.object(
                        qwen,
                        "load_embedder_class",
                        side_effect=AssertionError(
                            f"{case} formal mutation reached model load"
                        ),
                    ):
                        with self.assertRaisesRegex(ValueError, expected):
                            qwen.extract(args)

                    self.assertFalse(qwen.output_paths(args.output)["partial"].exists())

    def test_contract_byte_sha_change_rejects_partial_resume(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._formal_contract_fixture(Path(directory))
            args = self._contract_extract_args(fixture)
            old_contract_sha256 = qwen.sha256_file(fixture.contract)

            with patch.dict(
                "sys.modules", {"torch": fixture.fake_torch}
            ), patch.object(
                qwen,
                "distribution_version",
                return_value=fixture.distribution_version,
            ), patch.object(qwen, "load_embedder_class", return_value=FakeEmbedder):
                with self.assertRaisesRegex(RuntimeError, "partial shard retained"):
                    qwen.extract(args)

            paths = qwen.output_paths(args.output)
            self.assertTrue(paths["partial"].is_file())
            self.assertTrue(paths["progress"].is_file())

            # Change only JSON serialization.  The parsed policy remains exactly
            # the same, isolating the contract-file SHA in the resume fingerprint.
            fixture.contract.write_text(
                json.dumps(
                    fixture.contract_value,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n",
                encoding="utf-8",
            )
            self.assertNotEqual(qwen.sha256_file(fixture.contract), old_contract_sha256)

            with patch.dict(
                "sys.modules", {"torch": fixture.fake_torch}
            ), patch.object(
                qwen,
                "distribution_version",
                return_value=fixture.distribution_version,
            ), patch.object(
                qwen,
                "load_embedder_class",
                side_effect=AssertionError("stale resume reached model load"),
            ):
                with self.assertRaisesRegex(ValueError, "stale partial output"):
                    qwen.extract(args)

            self.assertTrue(paths["partial"].is_file())
            self.assertTrue(paths["progress"].is_file())

    def test_merge_contract_rejects_mixed_contract_shards(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._formal_contract_fixture(Path(directory))
            snapshots = self._contract_part_snapshots(fixture)
            changed = dict(snapshots[1].metadata)
            changed["extraction_contract_sha256"] = "f" * 64
            snapshots[1] = snapshots[1]._replace(metadata=changed)

            with self.assertRaisesRegex(
                ValueError, "embedding part contract provenance differs"
            ):
                qwen._validate_merge_contract(
                    argparse.Namespace(
                        contract=fixture.contract,
                        run_id="merged",
                        output=fixture.merged,
                        allow_uncontracted_diagnostic=False,
                    ),
                    manifest_path=fixture.manifest.resolve(),
                    manifest_sha256=qwen.sha256_file(fixture.manifest),
                    records=fixture.records,
                    image_ids=fixture.image_ids,
                    merger_path=SCRIPT_PATH.resolve(),
                    merger_sha256=qwen.sha256_file(SCRIPT_PATH),
                    parts=snapshots,
                )

    def test_merge_contract_requires_exact_parts_and_merged_run_id(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = self._formal_contract_fixture(Path(directory))
            snapshots = self._contract_part_snapshots(fixture)

            def validate(parts: list[qwen.PartSnapshot], run_id: str) -> dict:
                return qwen._validate_merge_contract(
                    argparse.Namespace(
                        contract=fixture.contract,
                        run_id=run_id,
                        output=fixture.merged,
                        allow_uncontracted_diagnostic=False,
                    ),
                    manifest_path=fixture.manifest.resolve(),
                    manifest_sha256=qwen.sha256_file(fixture.manifest),
                    records=fixture.records,
                    image_ids=fixture.image_ids,
                    merger_path=SCRIPT_PATH.resolve(),
                    merger_sha256=qwen.sha256_file(SCRIPT_PATH),
                    parts=parts,
                )

            binding = validate(snapshots, "merged")
            self.assertEqual(binding["run_id"], "merged")
            self.assertEqual(binding["run_kind"], "formal_merged")

            with self.assertRaisesRegex(ValueError, "exact part set"):
                validate(snapshots[:-1], "merged")
            with self.assertRaisesRegex(ValueError, "merged output differs"):
                validate(snapshots, "merge-v2")

    def test_geometry_policies_are_explicit_and_square_policies_hide_input_shape(self) -> None:
        self.assertEqual(qwen.DEFAULT_GEOMETRY_POLICY, "square_three_crop")
        self.assertEqual(
            qwen.square_crop_boxes(6, 4, 3),
            [(0, 0, 4, 4), (1, 0, 5, 4), (2, 0, 6, 4)],
        )
        self.assertEqual(
            qwen.square_crop_boxes(4, 6, 3),
            [(0, 0, 4, 4), (0, 1, 4, 5), (0, 2, 4, 6)],
        )
        with self.assertRaisesRegex(ValueError, "aspect ratio exceeds 3:1"):
            qwen.square_crop_boxes(13, 4, 3)
        source = Image.new("RGB", (12, 8), color=(17, 0, 0))
        try:
            expected_counts = {
                "square_stretch": 1,
                "square_center_crop": 1,
                "square_three_crop": 3,
            }
            for policy, count in expected_counts.items():
                with self.subTest(policy=policy):
                    views = qwen.geometry_views(source, 32, policy)
                    try:
                        self.assertEqual(len(views), count)
                        self.assertEqual({view.size for view in views}, {(32, 32)})
                    finally:
                        for view in views:
                            view.close()
            legacy = qwen.geometry_views(source, 32, "legacy_preserve_aspect")
            try:
                self.assertEqual(legacy[0].size, (12, 8))
            finally:
                legacy[0].close()
        finally:
            source.close()

    def test_three_crop_aggregates_views_and_binds_geometry_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"

            def load_views(*_: object) -> tuple[list[Image.Image], None]:
                return (
                    [
                        Image.new("RGB", (512, 512), color=(pixel, 0, 0))
                        for pixel in (1, 2, 3)
                    ],
                    None,
                )

            with patch.object(qwen, "try_load_image", side_effect=load_views):
                result = self._extract(
                    self._args(
                        manifest,
                        model,
                        output,
                        batch_size=1,
                        geometry_policy="square_three_crop",
                    )
                )

            values = np.load(output)
            expected = np.zeros(2048, dtype=np.float32)
            expected[[1, 2, 3]] = 1.0 / np.sqrt(3.0)
            np.testing.assert_allclose(values[0], expected, atol=1e-6)
            self.assertEqual(FakeEmbedder.calls, [1, 1, 1])
            self.assertEqual(result["geometry_policy"], "square_three_crop")
            self.assertEqual(result["geometry_target_size"], [512, 512])
            self.assertEqual(result["geometry_views_per_record"], 3)
            self.assertEqual(result["schema_version"], "qwen3_vl_embedding_store_v2")
            self.assertIn("software_environment_sha256", result)
            self.assertIn("accelerator_compatibility_sha256", result)

    def test_accelerator_fingerprint_binds_class_not_physical_index(self) -> None:
        class FakeCuda:
            def __init__(self, index: int) -> None:
                self.index = index

            @staticmethod
            def is_available() -> bool:
                return True

            def current_device(self) -> int:
                return self.index

            @staticmethod
            def get_device_name(_: int) -> str:
                return "NVIDIA RTX A6000"

            @staticmethod
            def get_device_capability(_: int) -> tuple[int, int]:
                return (8, 6)

        first = types.SimpleNamespace(cuda=FakeCuda(0))
        second = types.SimpleNamespace(cuda=FakeCuda(9))
        first_compatibility, first_observation = qwen.accelerator_environment(first)
        second_compatibility, second_observation = qwen.accelerator_environment(second)

        self.assertEqual(first_compatibility, second_compatibility)
        self.assertNotEqual(first_observation, second_observation)
        self.assertEqual(first_compatibility["compute_capability"], [8, 6])

    def test_model_bundle_hashes_runtime_files_and_excludes_only_cache_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "scripts" / "__pycache__").mkdir(parents=True)
            (root / ".cache").mkdir()
            (root / "config.json").write_text("{}", encoding="utf-8")
            (root / "README.md").write_text("model", encoding="utf-8")
            (root / "scripts" / "runtime.py").write_text("pass", encoding="utf-8")
            (root / "scripts" / "ignored.pyc").write_bytes(b"cache")
            (root / "scripts" / "__pycache__" / "ignored.py").write_text(
                "pass", encoding="utf-8"
            )
            (root / ".cache" / "ignored.json").write_text("{}", encoding="utf-8")

            manifest = qwen.build_model_bundle_manifest(root)

            self.assertEqual(
                [row["relative_path"] for row in manifest],
                ["README.md", "config.json", "scripts/runtime.py"],
            )
            self.assertEqual(len({row["sha256"] for row in manifest}), 3)

    def test_strict_preprocess_guard_rejects_official_null_fallback(self) -> None:
        class Stub:
            @staticmethod
            def _preprocess_inputs(_: list[list[dict]]) -> dict:
                return {"input_ids": object()}

        embedder = Stub()
        qwen.install_strict_image_preprocess_guard(embedder)
        conversations = [
            [
                {
                    "role": "user",
                    "content": [{"type": "image", "image": object()}],
                }
            ]
        ]
        with self.assertRaisesRegex(RuntimeError, "silent NULL-input fallback"):
            embedder._preprocess_inputs(conversations)

    def test_strict_preprocess_guard_rejects_empty_or_dropped_image_grid(self) -> None:
        class StubTensor:
            def __init__(self, shape: tuple[int, ...], elements: int) -> None:
                self.shape = shape
                self.elements = elements

            def numel(self) -> int:
                return self.elements

        conversations = [
            [
                {
                    "role": "user",
                    "content": [{"type": "image", "image": object()}],
                }
            ],
            [
                {
                    "role": "user",
                    "content": [{"type": "image", "image": object()}],
                }
            ],
        ]
        cases = {
            "empty": {
                "pixel_values": StubTensor((0,), 0),
                "image_grid_thw": StubTensor((0, 3), 0),
            },
            "dropped": {
                "pixel_values": StubTensor((128, 128), 16_384),
                "image_grid_thw": StubTensor((1, 3), 3),
            },
        }
        for name, result in cases.items():
            with self.subTest(case=name):
                embedder = types.SimpleNamespace(
                    _preprocess_inputs=lambda _: result
                )
                qwen.install_strict_image_preprocess_guard(embedder)
                with self.assertRaisesRegex(RuntimeError, "silent NULL-input fallback"):
                    embedder._preprocess_inputs(conversations)

    def test_formal_manifest_proxy_hash_is_checked_before_decode_and_logged(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, records = self._fixture(root, count=1)
            records[0]["schema_version"] = "semantic_embedding_input_manifest_v1"
            records[0]["proxy_sha256"] = "0" * 64
            qwen.write_jsonl(manifest, records)
            output = root / "part.npy"

            with self.assertRaisesRegex(RuntimeError, "partial shard retained"):
                self._extract(self._args(manifest, model, output, batch_size=1))

            errors = qwen.read_jsonl(qwen.output_paths(output)["errors"])
            self.assertEqual(len(errors), 1)
            self.assertIn("proxy SHA-256 mismatch", errors[0]["error_message"])
            self.assertFalse(output.exists())

    def test_proxy_hash_and_decode_use_the_same_encoded_byte_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "proxy.png"
            Image.new("RGB", (8, 8), color=(1, 0, 0)).save(image_path)
            expected_sha256 = qwen.sha256_file(image_path)
            record = {
                "schema_version": "semantic_embedding_input_manifest_v1",
                "image_id": "image:stable-snapshot",
                "image_path": str(image_path),
                "proxy_sha256": expected_sha256,
            }
            real_read_bytes = Path.read_bytes
            replaced = False

            def replace_path_after_snapshot(path: Path) -> bytes:
                nonlocal replaced
                encoded = real_read_bytes(path)
                if path == image_path and not replaced:
                    replaced = True
                    Image.new("RGB", (8, 8), color=(2, 0, 0)).save(image_path)
                return encoded

            with patch.object(Path, "read_bytes", new=replace_path_after_snapshot):
                views, error = qwen.try_load_image(
                    record, 32, "square_center_crop"
                )

            self.assertIsNone(error)
            self.assertIsNotNone(views)
            assert views is not None
            try:
                self.assertEqual(views[0].getpixel((0, 0))[0], 1)
                with Image.open(image_path) as current:
                    self.assertEqual(current.getpixel((0, 0))[0], 2)
            finally:
                for image in views:
                    image.close()

    def test_extract_nonzero_shard_binds_order_and_batch_offsets(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root)
            output = root / "part.npy"
            result = self._extract(
                self._args(manifest, model, output, start=2, end=5, batch_size=2)
            )

            values = np.load(output)
            self.assertEqual(result["status"], "complete")
            self.assertEqual(values.shape, (3, 2048))
            self.assertEqual(np.argmax(values, axis=1).tolist(), [3, 4, 5])
            self.assertEqual(FakeEmbedder.calls, [2, 1])
            index = qwen.read_jsonl(qwen.output_paths(output)["index"])
            self.assertEqual([row["manifest_index"] for row in index], [2, 3, 4])
            self.assertEqual([row["embedding_index"] for row in index], [0, 1, 2])
            metadata = json.loads(
                qwen.output_paths(output)["metadata"].read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["shard_image_ids_sha256"], qwen.canonical_sha256(
                ["image:2", "image:3", "image:4"]
            ))

    def test_batch_failure_masked_by_successful_singletons_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=2)
            output = root / "part.npy"
            FakeEmbedder.fail_batch = True

            with self.assertRaisesRegex(RuntimeError, "reduce --batch-size"):
                self._extract(self._args(manifest, model, output, batch_size=2))

            paths = qwen.output_paths(output)
            self.assertFalse(output.exists())
            self.assertFalse(paths["metadata"].exists())
            self.assertTrue(paths["partial"].exists())
            progress = json.loads(paths["progress"].read_text(encoding="utf-8"))
            self.assertEqual(progress["completed"], 0)

    def test_failed_or_nan_batch_retains_partial_and_never_completes(self) -> None:
        for failure_kind in ("exception", "nan"):
            with self.subTest(failure_kind=failure_kind), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, model, _ = self._fixture(root, count=3)
                output = root / "part.npy"
                if failure_kind == "exception":
                    FakeEmbedder.fail_pixel_values = {2}
                else:
                    FakeEmbedder.nan_pixel_values = {2}

                with self.assertRaisesRegex(RuntimeError, "partial shard retained"):
                    self._extract(self._args(manifest, model, output, batch_size=3))

                paths = qwen.output_paths(output)
                self.assertFalse(output.exists())
                self.assertFalse(paths["metadata"].exists())
                self.assertTrue(paths["partial"].exists())
                progress = json.loads(paths["progress"].read_text(encoding="utf-8"))
                self.assertEqual(progress["completed"], 0)
                self.assertTrue(qwen.read_jsonl(paths["errors"]))
                FakeEmbedder.fail_pixel_values = set()
                FakeEmbedder.nan_pixel_values = set()

    def test_retry_clears_stale_error_ledger_after_success(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=3)
            output = root / "part.npy"
            args = self._args(manifest, model, output, batch_size=3)
            FakeEmbedder.fail_pixel_values = {2}
            with self.assertRaisesRegex(RuntimeError, "partial shard retained"):
                self._extract(args)
            self.assertTrue(qwen.output_paths(output)["errors"].is_file())

            FakeEmbedder.fail_pixel_values = set()
            result = self._extract(args)

            self.assertEqual(result["status"], "complete")
            self.assertFalse(qwen.output_paths(output)["errors"].exists())
            self.assertEqual(result["embedding_array_sha256"], qwen.sha256_file(output))

    def test_extract_overwrite_failure_preserves_old_final_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=2)
            output = root / "part.npy"
            paths = qwen.output_paths(output)
            old = {
                output: b"old-array",
                paths["metadata"]: b"old-metadata",
                paths["index"]: b"old-index",
            }
            for path, payload in old.items():
                path.write_bytes(payload)
            args = self._args(manifest, model, output, batch_size=2)
            args.overwrite = True
            FakeEmbedder.fail_pixel_values = {2}

            with self.assertRaisesRegex(RuntimeError, "partial shard retained"):
                self._extract(args)

            self.assertEqual({path: path.read_bytes() for path in old}, old)
            self.assertTrue(paths["partial"].is_file())
            self.assertTrue(paths["progress"].is_file())

    def test_model_initialization_failure_leaves_no_orphan_partial(self) -> None:
        class BrokenEmbedder:
            def __init__(self, *_: object, **__: object) -> None:
                raise RuntimeError("synthetic initialization failure")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"
            fake_torch = self._fake_torch()
            with patch.dict("sys.modules", {"torch": fake_torch}), patch.object(
                qwen, "load_embedder_class", return_value=BrokenEmbedder
            ):
                with self.assertRaisesRegex(RuntimeError, "initialization failure"):
                    qwen.extract(self._args(manifest, model, output, batch_size=1))

            paths = qwen.output_paths(output)
            self.assertFalse(paths["partial"].exists())
            self.assertFalse(paths["progress"].exists())

    def test_partial_without_initial_progress_recovers_only_empty_nan_store(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"
            args = self._args(manifest, model, output, batch_size=1)
            paths = qwen.output_paths(output)
            real_write_json = qwen.write_json

            def interrupt_initial_progress(path: Path, value: dict) -> None:
                if path == paths["progress"]:
                    raise OSError("synthetic initial-progress interruption")
                real_write_json(path, value)

            with patch.object(
                qwen, "write_json", side_effect=interrupt_initial_progress
            ):
                with self.assertRaisesRegex(OSError, "initial-progress interruption"):
                    self._extract(args)
            self.assertTrue(paths["partial"].is_file())
            self.assertFalse(paths["progress"].exists())

            result = self._extract(args)
            self.assertEqual(result["status"], "complete")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"
            args = self._args(manifest, model, output, batch_size=1)
            paths = qwen.output_paths(output)
            partial = np.lib.format.open_memmap(
                paths["partial"], mode="w+", dtype=np.float32, shape=(1, 2048)
            )
            partial[:] = np.nan
            partial[0, 0] = 1.0
            partial.flush()
            del partial

            with self.assertRaisesRegex(ValueError, "not safely recoverable"):
                self._extract(args)
            self.assertFalse(paths["progress"].exists())

    def test_new_partial_immediately_has_resumable_initial_progress(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=2)
            output = root / "part.npy"
            args = self._args(manifest, model, output, batch_size=2)
            with patch.object(qwen, "embed_record_views", side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    self._extract(args)

            paths = qwen.output_paths(output)
            self.assertTrue(paths["partial"].is_file())
            progress = json.loads(paths["progress"].read_text(encoding="utf-8"))
            self.assertEqual(progress["completed"], 0)
            self.assertEqual(progress["state"], "initialized")

            result = self._extract(args)
            self.assertEqual(result["status"], "complete")

    def test_resume_nonzero_start_uses_global_completed_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, records = self._fixture(root, count=5)
            output = root / "part.npy"
            args = self._args(manifest, model, output, start=2, end=5, batch_size=2)
            image_ids = [record["image_id"] for record in records]
            paths = qwen.output_paths(output)
            partial = np.lib.format.open_memmap(
                paths["partial"], mode="w+", dtype=np.float32, shape=(3, 2048)
            )
            partial[:] = np.nan
            partial[0] = 0.0
            partial[0, 3] = 1.0
            partial[1] = 0.0
            partial[1, 4] = 1.0
            partial.flush()
            fingerprint = self._extraction_fingerprint(args)
            progress_chain = qwen.recompute_progress_chain(
                partial,
                shard_start=2,
                completed=4,
                shard_end=5,
                batch_size=2,
                extraction_fingerprint_sha256=fingerprint,
            )
            del partial
            qwen.write_json(
                paths["progress"],
                {
                    "extraction_fingerprint_sha256": fingerprint,
                    "shard_start": 2,
                    "shard_end": 5,
                    "completed": 4,
                    "progress_chain_schema_version": qwen.PROGRESS_CHAIN_SCHEMA,
                    "completed_progress_chain_sha256": progress_chain,
                },
            )

            result = self._extract(args)

            self.assertEqual(result["status"], "complete")
            values = np.load(output)
            self.assertEqual(np.argmax(values, axis=1).tolist(), [3, 4, 5])
            index = qwen.read_jsonl(paths["index"])
            self.assertEqual(
                index, qwen.image_id_index_rows(image_ids[2:5], 2)
            )

    def test_resume_rejects_unit_rows_reordered_after_progress_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=4)
            output = root / "part.npy"
            args = self._args(manifest, model, output, batch_size=2)
            paths = qwen.output_paths(output)
            partial = np.lib.format.open_memmap(
                paths["partial"], mode="w+", dtype=np.float32, shape=(4, 2048)
            )
            partial[:] = np.nan
            partial[0] = 0.0
            partial[0, 1] = 1.0
            partial[1] = 0.0
            partial[1, 2] = 1.0
            fingerprint = self._extraction_fingerprint(args)
            progress_chain = qwen.recompute_progress_chain(
                partial,
                shard_start=0,
                completed=2,
                shard_end=4,
                batch_size=2,
                extraction_fingerprint_sha256=fingerprint,
            )
            partial[[0, 1]] = partial[[1, 0]]
            partial.flush()
            del partial
            qwen.write_json(
                paths["progress"],
                {
                    "extraction_fingerprint_sha256": fingerprint,
                    "shard_start": 0,
                    "shard_end": 4,
                    "completed": 2,
                    "progress_chain_schema_version": qwen.PROGRESS_CHAIN_SCHEMA,
                    "completed_progress_chain_sha256": progress_chain,
                },
            )

            with self.assertRaisesRegex(ValueError, "progress chain differs"):
                self._extract(args)

            self.assertFalse(output.exists())
            self.assertTrue(paths["partial"].is_file())

    def _extraction_fingerprint(self, args: argparse.Namespace) -> str:
        records = qwen.read_jsonl(args.manifest)
        image_ids = qwen.manifest_image_ids(records)
        end = len(records) if args.end is None else args.end
        index = qwen.image_id_index_rows(image_ids[args.start:end], args.start)
        software = qwen.software_environment(self._fake_torch())
        accelerator, _ = qwen.accelerator_environment(self._fake_torch())
        model_bundle = qwen.build_model_bundle_manifest(args.model_path)
        metadata = {
            "store_kind": "shard",
            "manifest_sha256": qwen.sha256_file(args.manifest),
            "manifest_image_ids_sha256": qwen.canonical_sha256(image_ids),
            "extractor_sha256": qwen.sha256_file(SCRIPT_PATH),
            "model_script_sha256": qwen.bundle_file_sha256(
                model_bundle, "scripts/qwen3_vl_embedding.py"
            ),
            "model_weights_sha256": qwen.bundle_file_sha256(
                model_bundle, "model.safetensors"
            ),
            "model_bundle_sha256": qwen.canonical_sha256(model_bundle),
            "instruction": args.instruction,
            "dtype": args.dtype,
            "storage_dtype": "float32",
            "attn_implementation": args.attn_implementation,
            "batch_size": args.batch_size,
            "batch_fallback_policy": qwen.BATCH_FALLBACK_POLICY,
            "progress_chain_schema_version": qwen.PROGRESS_CHAIN_SCHEMA,
            "extraction_contract_sha256": "0" * 64,
            "extraction_contract_run_id": "uncontracted-diagnostic",
            "extraction_contract_run_kind": "uncontracted_diagnostic",
            "max_edge": args.max_edge,
            "max_pixels": args.max_pixels,
            "geometry_policy": args.geometry_policy,
            "geometry_policy_version": qwen.GEOMETRY_POLICY_VERSION,
            "geometry_target_size": [args.max_edge, args.max_edge],
            "geometry_views_per_record": qwen.GEOMETRY_VIEW_COUNTS[
                args.geometry_policy
            ],
            "view_aggregation": qwen.VIEW_AGGREGATION,
            "strict_image_preprocess_guard": qwen.STRICT_IMAGE_PREPROCESS_GUARD,
            "software_environment_sha256": qwen.canonical_sha256(software),
            "accelerator_compatibility_sha256": qwen.canonical_sha256(accelerator),
            "normalized": True,
            "embedding_dimension": 2048,
            "shard_start": args.start,
            "shard_end": end,
            "shard_image_ids_sha256": qwen.canonical_sha256(image_ids[args.start:end]),
            "image_id_index_sha256": qwen.canonical_sha256(index),
        }
        return qwen.canonical_sha256(
            {key: metadata[key] for key in qwen.EXTRACTION_FINGERPRINT_KEYS}
        )

    def test_extract_rejects_duplicate_image_ids(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, records = self._fixture(root, count=2)
            records[1]["image_id"] = records[0]["image_id"]
            qwen.write_jsonl(manifest, records)

            with self.assertRaisesRegex(ValueError, "duplicate image IDs"):
                self._extract(self._args(manifest, model, root / "part.npy"))

    def test_extract_rejects_output_aliases_before_overwrite(self) -> None:
        cases = ("manifest", "proxy", "model_file", "model_directory")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, model, records = self._fixture(root, count=1)
                if case == "manifest":
                    output = manifest
                    expected_error = "aliases a protected input"
                elif case == "proxy":
                    output = Path(records[0]["image_path"])
                    expected_error = "aliases a protected input"
                elif case == "model_file":
                    output = model / "model.safetensors"
                    expected_error = "aliases a protected input"
                else:
                    output = model / "derived.npy"
                    expected_error = "outside protected root"
                before = {
                    path: path.read_bytes()
                    for path in (manifest, Path(records[0]["image_path"]), model / "model.safetensors")
                }
                args = self._args(manifest, model, output, batch_size=1)
                args.overwrite = True

                with self.assertRaisesRegex(ValueError, expected_error):
                    self._extract(args)

                self.assertEqual({path: path.read_bytes() for path in before}, before)
                self.assertFalse(qwen.output_paths(output)["commit"].exists())

    def test_extract_rejects_a_concurrent_owner_before_writing(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"

            with qwen.hold_bundle_locks([output]):
                with self.assertRaisesRegex(RuntimeError, "another process owns"):
                    self._extract(self._args(manifest, model, output, batch_size=1))

            paths = qwen.output_paths(output)
            self.assertFalse(output.exists())
            self.assertFalse(paths["partial"].exists())
            self.assertFalse(paths["commit"].exists())

    def test_extract_rejects_manifest_replaced_after_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, records = self._fixture(root, count=1)
            output = root / "part.npy"
            real_snapshot = qwen._stable_file_snapshot
            changed = False

            def replace_after_snapshot(path: Path):
                nonlocal changed
                snapshot = real_snapshot(path)
                if path.resolve() == manifest.resolve() and not changed:
                    changed = True
                    replacement = [{**records[0], "image_path": str(root / "changed.png")}]
                    qwen.write_jsonl(manifest, replacement)
                return snapshot

            with patch.object(
                qwen, "_stable_file_snapshot", side_effect=replace_after_snapshot
            ):
                with self.assertRaisesRegex(RuntimeError, "manifest.*changed"):
                    self._extract(self._args(manifest, model, output, batch_size=1))

            self.assertFalse(output.exists())
            self.assertFalse(qwen.output_paths(output)["partial"].exists())

    def test_extract_rejects_model_changed_during_initialization(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"

            def mutate_then_return(_: Path):
                (model / "model.safetensors").write_bytes(b"changed weights")
                return FakeEmbedder

            fake_torch = self._fake_torch()
            with patch.dict("sys.modules", {"torch": fake_torch}), patch.object(
                qwen, "load_embedder_class", side_effect=mutate_then_return
            ):
                with self.assertRaisesRegex(RuntimeError, "model file.*changed"):
                    qwen.extract(self._args(manifest, model, output, batch_size=1))

            self.assertFalse(output.exists())
            self.assertFalse(qwen.output_paths(output)["partial"].exists())

    def test_merge_validates_parts_and_writes_global_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, _, records = self._fixture(root, count=4)
            first = root / "first.npy"
            second = root / "second.npy"
            first_values = np.eye(4, dtype=np.float32)[:2]
            second_values = np.eye(4, dtype=np.float32)[2:]
            self._write_part(first, manifest, records, start=0, end=2, values=first_values)
            self._write_part(second, manifest, records, start=2, end=4, values=second_values)
            output = root / "merged.npy"
            args = argparse.Namespace(
                manifest=manifest,
                output=output,
                parts=[second, first],
                overwrite=False,
            )

            result = qwen.merge(args)

            self.assertEqual(result["status"], "complete")
            np.testing.assert_array_equal(np.load(output), np.eye(4, dtype=np.float32))
            index = qwen.read_jsonl(qwen.output_paths(output)["index"])
            self.assertEqual(
                [row["image_id"] for row in index],
                [record["image_id"] for record in records],
            )
            metadata = json.loads(
                qwen.output_paths(output)["metadata"].read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["geometry_policy"], "square_center_crop")
            self.assertEqual(metadata["schema_version"], "qwen3_vl_embedding_store_v2")
            self.assertEqual(metadata["store_kind"], "merged")
            with self.assertRaisesRegex(ValueError, "not a shard"):
                qwen.validate_extraction_metadata(metadata, "merged fixture")
            self.assertEqual(metadata["embedding_array_sha256"], qwen.sha256_file(output))
            self.assertEqual(len(metadata["part_artifacts"]), 2)
            self.assertEqual(
                metadata["part_artifacts_sha256"],
                qwen.canonical_sha256(metadata["part_artifacts"]),
            )
            self.assertEqual(
                metadata["image_id_index_file_sha256"],
                qwen.sha256_file(qwen.output_paths(output)["index"]),
            )
            self.assertEqual(len(metadata["merge_fingerprint_sha256"]), 64)

    def test_merge_rejects_unit_normalized_array_whose_bytes_changed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, _, records = self._fixture(root, count=2)
            part = root / "part.npy"
            self._write_part(
                part,
                manifest,
                records,
                start=0,
                end=2,
                values=np.eye(2, dtype=np.float32),
            )
            np.save(part, np.flip(np.eye(2, dtype=np.float32), axis=0).copy())

            with self.assertRaisesRegex(ValueError, "array SHA-256 mismatch"):
                qwen.merge(
                    argparse.Namespace(
                        manifest=manifest,
                        output=root / "merged.npy",
                        parts=[part],
                        overwrite=False,
                    )
                )

    def test_merge_rejects_part_replaced_after_its_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, _, records = self._fixture(root, count=2)
            part = root / "part.npy"
            original = np.eye(2, dtype=np.float32)
            changed = np.flip(original, axis=0).copy()
            self._write_part(
                part,
                manifest,
                records,
                start=0,
                end=2,
                values=original,
            )
            original_sha256 = qwen.sha256_file(part)
            output = root / "merged.npy"
            real_snapshot = qwen._stable_file_snapshot
            mutated = False

            def mutate_after_snapshot(
                path: Path,
            ) -> tuple[bytes, tuple[int, int, int, int, int]]:
                nonlocal mutated
                snapshot = real_snapshot(path)
                if path.resolve() == part.resolve() and not mutated:
                    mutated = True
                    np.save(part, changed)
                return snapshot

            with patch.object(
                qwen, "_stable_file_snapshot", side_effect=mutate_after_snapshot
            ):
                with self.assertRaisesRegex(RuntimeError, "changed after preflight"):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=output,
                            parts=[part],
                            overwrite=False,
                        )
                    )

            self.assertFalse(output.exists())
            np.testing.assert_array_equal(np.load(part), changed)
            self.assertNotEqual(qwen.sha256_file(part), original_sha256)

    def test_merge_rejects_part_working_artifacts(self) -> None:
        cases = (
            "partial",
            "progress",
            "errors",
            "metadata_staging",
            "index_staging",
            "commit",
        )
        for name in cases:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, _, records = self._fixture(root, count=2)
                part = root / "part.npy"
                self._write_part(
                    part,
                    manifest,
                    records,
                    start=0,
                    end=2,
                    values=np.eye(2, dtype=np.float32),
                )
                artifact = qwen.output_paths(part)[name]
                artifact.write_text("pending\n", encoding="utf-8")
                expected = "error ledger" if name == "errors" else "working/commit"

                with self.assertRaisesRegex(ValueError, expected):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=root / "merged.npy",
                            parts=[part],
                            overwrite=False,
                        )
                    )

    def test_merge_rejects_output_bundle_aliases_before_overwrite(self) -> None:
        cases = ("manifest", "part_metadata", "bundle_sidecar_manifest")
        for case in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, _, records = self._fixture(root, count=2)
                if case == "bundle_sidecar_manifest":
                    aliased_manifest = root / "merged.meta.json"
                    manifest.replace(aliased_manifest)
                    manifest = aliased_manifest
                part = root / "part.npy"
                self._write_part(
                    part,
                    manifest,
                    records,
                    start=0,
                    end=2,
                    values=np.eye(2, dtype=np.float32),
                )
                if case == "manifest":
                    output = manifest
                elif case == "part_metadata":
                    output = qwen.output_paths(part)["metadata"]
                else:
                    output = root / "merged"
                    self.assertEqual(qwen.output_paths(output)["metadata"], manifest)
                protected = {
                    manifest: manifest.read_bytes(),
                    part: part.read_bytes(),
                    qwen.output_paths(part)["metadata"]: qwen.output_paths(part)[
                        "metadata"
                    ].read_bytes(),
                    qwen.output_paths(part)["index"]: qwen.output_paths(part)[
                        "index"
                    ].read_bytes(),
                }

                with self.assertRaisesRegex(ValueError, "aliases a protected input"):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=output,
                            parts=[part],
                            overwrite=True,
                        )
                    )

                self.assertEqual(
                    {path: path.read_bytes() for path in protected}, protected
                )

    def test_merge_overwrite_prevalidates_all_parts_without_clobbering_old_bundle(self) -> None:
        cases = {
            "shape": np.eye(2, dtype=np.float32)[:1],
            "dtype": np.eye(2, dtype=np.float64),
            "nonfinite": np.array(
                [[1.0, 0.0], [np.nan, 0.0]], dtype=np.float32
            ),
            "nonunit": np.array([[1.0, 0.0], [2.0, 0.0]], dtype=np.float32),
        }
        for name, values in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, _, records = self._fixture(root, count=2)
                part = root / "part.npy"
                self._write_part(
                    part,
                    manifest,
                    records,
                    start=0,
                    end=2,
                    values=values,
                )
                output = root / "merged.npy"
                paths = qwen.output_paths(output)
                old = {
                    output: b"old-array",
                    paths["metadata"]: b"old-metadata",
                    paths["index"]: b"old-index",
                }
                for path, payload in old.items():
                    path.write_bytes(payload)

                with self.assertRaises(ValueError):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=output,
                            parts=[part],
                            overwrite=True,
                        )
                    )

                self.assertEqual(
                    {path: path.read_bytes() for path in old},
                    old,
                )
                self.assertFalse(paths["partial"].exists())
                self.assertFalse(paths["commit"].exists())

    def test_commit_preflights_all_stages_before_replacing_any_old_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "merged.npy"
            paths = qwen.output_paths(output)
            old = {
                output: b"old-array",
                paths["index"]: b"old-index",
                paths["metadata"]: b"old-metadata",
            }
            for path, payload in old.items():
                path.write_bytes(payload)
            staged = {
                paths["partial"]: b"new-array",
                paths["index_staging"]: b"new-index",
                paths["metadata_staging"]: b"new-metadata",
            }
            for path, payload in staged.items():
                path.write_bytes(payload)
            artifacts = [
                {
                    "name": "array",
                    "stage_path": str(paths["partial"].resolve()),
                    "target_path": str(output.resolve()),
                    "sha256": qwen.sha256_file(paths["partial"]),
                },
                {
                    "name": "index",
                    "stage_path": str(paths["index_staging"].resolve()),
                    "target_path": str(paths["index"].resolve()),
                    "sha256": qwen.sha256_file(paths["index_staging"]),
                },
                {
                    "name": "metadata",
                    "stage_path": str(paths["metadata_staging"].resolve()),
                    "target_path": str(paths["metadata"].resolve()),
                    "sha256": qwen.sha256_file(paths["metadata_staging"]),
                },
            ]
            journal = {
                "schema_version": qwen.BUNDLE_COMMIT_SCHEMA,
                "output_path": str(output.resolve()),
                "artifacts": artifacts,
            }
            journal["commit_fingerprint_sha256"] = qwen.canonical_sha256(journal)
            qwen.write_json(paths["commit"], journal)
            paths["index_staging"].write_bytes(b"corrupt-new-index")

            with self.assertRaisesRegex(ValueError, "staged index SHA-256 mismatch"):
                qwen.finish_pending_bundle_commit(output)

            self.assertEqual({path: path.read_bytes() for path in old}, old)
            self.assertTrue(paths["partial"].is_file())
            self.assertTrue(paths["commit"].is_file())

    def test_bundle_commit_recovers_after_array_replace_before_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, _, records = self._fixture(root, count=2)
            part = root / "part.npy"
            self._write_part(
                part,
                manifest,
                records,
                start=0,
                end=2,
                values=np.eye(2, dtype=np.float32),
            )
            output = root / "merged.npy"
            paths = qwen.output_paths(output)
            real_replace = qwen._replace_staged_artifact
            failed = False

            def fail_once_before_index(stage: Path, target: Path) -> None:
                nonlocal failed
                if target == paths["index"].resolve() and not failed:
                    failed = True
                    raise OSError("synthetic commit interruption")
                real_replace(stage, target)

            with patch.object(
                qwen, "_replace_staged_artifact", side_effect=fail_once_before_index
            ):
                with self.assertRaisesRegex(OSError, "commit interruption"):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=output,
                            parts=[part],
                            overwrite=False,
                        )
                    )

            self.assertTrue(output.is_file())
            self.assertTrue(paths["commit"].is_file())
            self.assertFalse(paths["metadata"].exists())
            self.assertTrue(qwen.finish_pending_bundle_commit(output))
            self.assertFalse(paths["commit"].exists())
            metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
            self.assertEqual(metadata["store_kind"], "merged")
            self.assertEqual(metadata["embedding_array_sha256"], qwen.sha256_file(output))
            self.assertEqual(
                metadata["image_id_index_file_sha256"], qwen.sha256_file(paths["index"])
            )

    def test_bundle_commit_keeps_journal_until_cleanup_finishes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest, model, _ = self._fixture(root, count=1)
            output = root / "part.npy"
            paths = qwen.output_paths(output)
            real_unlink = Path.unlink
            interrupted = False

            def interrupt_progress_cleanup(
                path: Path, *args: object, **kwargs: object
            ) -> None:
                nonlocal interrupted
                if (
                    path == paths["progress"]
                    and paths["commit"].exists()
                    and not interrupted
                ):
                    interrupted = True
                    raise OSError("synthetic cleanup interruption")
                real_unlink(path, *args, **kwargs)

            with patch.object(Path, "unlink", new=interrupt_progress_cleanup):
                with self.assertRaisesRegex(OSError, "cleanup interruption"):
                    self._extract(self._args(manifest, model, output, batch_size=1))

            self.assertTrue(output.is_file())
            self.assertTrue(paths["metadata"].is_file())
            self.assertTrue(paths["index"].is_file())
            self.assertTrue(paths["progress"].is_file())
            self.assertTrue(paths["commit"].is_file())
            self.assertTrue(qwen.finish_pending_bundle_commit(output))
            self.assertFalse(paths["progress"].exists())
            self.assertFalse(paths["commit"].exists())

    def test_merge_rejects_geometry_or_software_environment_mismatch(self) -> None:
        for field in (
            "geometry_policy",
            "software_environment",
            "accelerator_compatibility",
        ):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, _, records = self._fixture(root, count=4)
                first = root / "first.npy"
                second = root / "second.npy"
                self._write_part(
                    first,
                    manifest,
                    records,
                    start=0,
                    end=2,
                    values=np.eye(4, dtype=np.float32)[:2],
                )
                self._write_part(
                    second,
                    manifest,
                    records,
                    start=2,
                    end=4,
                    values=np.eye(4, dtype=np.float32)[2:],
                )
                metadata_path = qwen.output_paths(second)["metadata"]
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                if field == "geometry_policy":
                    metadata[field] = "square_stretch"
                elif field == "software_environment":
                    metadata[field] = {"fixture": False}
                    metadata[f"{field}_sha256"] = qwen.canonical_sha256(metadata[field])
                else:
                    metadata[field] = {"backend": "different-gpu-class"}
                    metadata[f"{field}_sha256"] = qwen.canonical_sha256(metadata[field])
                metadata["extraction_fingerprint_sha256"] = qwen.canonical_sha256(
                    {key: metadata[key] for key in qwen.EXTRACTION_FINGERPRINT_KEYS}
                )
                qwen.write_json(metadata_path, metadata)

                with self.assertRaisesRegex(ValueError, "incompatible embedding part"):
                    qwen.merge(
                        argparse.Namespace(
                            manifest=manifest,
                            output=root / "merged.npy",
                            parts=[first, second],
                            overwrite=False,
                        )
                    )

    def test_merge_rejects_dtype_nonfinite_norm_and_error_ledger(self) -> None:
        cases = (
            ("dtype", np.eye(2, dtype=np.float64), 0, None, "dtype"),
            ("nan", np.array([[1.0, 0.0], [np.nan, 0.0]], dtype=np.float32), 0, None, "non-finite"),
            ("norm", np.array([[1.0, 0.0], [2.0, 0.0]], dtype=np.float32), 0, None, "non-unit"),
            ("ledger", np.eye(2, dtype=np.float32), 0, [{"record_index": 0}], "error ledger"),
            ("metadata_failure", np.eye(2, dtype=np.float32), 1, None, "records failures"),
        )
        for name, values, failed, errors, message in cases:
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                manifest, _, records = self._fixture(root, count=2)
                part = root / "part.npy"
                self._write_part(
                    part,
                    manifest,
                    records,
                    start=0,
                    end=2,
                    values=values,
                    failed=failed,
                    errors=errors,
                )
                args = argparse.Namespace(
                    manifest=manifest,
                    output=root / "merged.npy",
                    parts=[part],
                    overwrite=False,
                )

                with self.assertRaisesRegex(ValueError, message):
                    qwen.merge(args)


if __name__ == "__main__":
    unittest.main()

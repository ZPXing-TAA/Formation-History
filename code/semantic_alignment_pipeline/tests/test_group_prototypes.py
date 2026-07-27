from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

import numpy as np
import semantic_alignment.group_prototypes as group_module

from semantic_alignment.group_prototypes import (
    FORMAL_GEOMETRY_POLICY,
    FORMAL_GEOMETRY_POLICY_VERSION,
    FORMAL_PREPROCESS_GUARD,
    FORMAL_VIEW_AGGREGATION,
    QWEN_COMPATIBILITY_KEYS,
    QWEN_MERGE_FINGERPRINT_SCHEMA,
    QWEN_STORE_SCHEMA,
    aggregate_group_prototypes,
    build_embedding_manifest,
    canonical_sha256,
    embedding_manifest_bundle_paths,
    embedding_order_key,
    embedding_store_paths,
    finish_pending_embedding_manifest_bundle_commit,
    finish_pending_prototype_bundle_commit,
    prototype_bundle_paths,
)
from semantic_alignment.io import read_jsonl, sha256_file, write_json, write_jsonl


EXTRACTOR_SCRIPT = (
    Path(__file__).parents[1] / "scripts" / "extract_qwen3_vl_embeddings.py"
)
EXTRACTOR_SPEC = importlib.util.spec_from_file_location(
    "group_prototype_qwen_lock_fixture",
    EXTRACTOR_SCRIPT,
)
assert EXTRACTOR_SPEC is not None and EXTRACTOR_SPEC.loader is not None
qwen_extractor = importlib.util.module_from_spec(EXTRACTOR_SPEC)
EXTRACTOR_SPEC.loader.exec_module(qwen_extractor)


DIMENSION = 4
EXPECTED_RECORDS = {"fivek": 1, "fodb": 3, "raise": 1}
EXPECTED_GROUPS = {"fivek": 1, "fodb": 1, "raise": 1}


class GroupPrototypeTests(unittest.TestCase):
    def _lineage_rows(self) -> list[dict[str, Any]]:
        common = {
            "schema_version": "multisource_camera_lineage_v1",
            "proxy_sha256": "a" * 64,
        }
        return [
            {
                **common,
                "image_id": "raise:alias",
                "image_path": "/proxy/raise-alias.jpg",
                "dataset_id": "raise",
                "semantic_group_id": "semantic:raise",
                "split": "train",
                "eligible_for_semantic_fit": False,
                "fit_weight": 0.0,
            },
            {
                **common,
                "image_id": "fodb:c",
                "image_path": "/proxy/fodb-c.jpg",
                "dataset_id": "fodb",
                "semantic_group_id": "semantic:fodb-scene",
                "split": "train",
                "eligible_for_semantic_fit": True,
                "fit_weight": 1 / 3,
                "camera_device_id": "fodb:device-c",
                "scene_id": "fodb:scene-1",
            },
            {
                **common,
                "image_id": "fivek:a",
                "image_path": "/proxy/fivek-a.jpg",
                "dataset_id": "fivek",
                "semantic_group_id": "semantic:fivek",
                "split": "validation",
                "eligible_for_semantic_fit": True,
                "fit_weight": 1.0,
            },
            {
                **common,
                "image_id": "fodb:a",
                "image_path": "/proxy/fodb-a.jpg",
                "dataset_id": "fodb",
                "semantic_group_id": "semantic:fodb-scene",
                "split": "train",
                "eligible_for_semantic_fit": True,
                "fit_weight": 1 / 3,
                "camera_device_id": "fodb:device-a",
                "scene_id": "fodb:scene-1",
            },
            {
                **common,
                "image_id": "raise:root",
                "image_path": "/proxy/raise-root.jpg",
                "dataset_id": "raise",
                "semantic_group_id": "semantic:raise",
                "split": "train",
                "eligible_for_semantic_fit": True,
                "fit_weight": 1.0,
            },
            {
                **common,
                "image_id": "fodb:b",
                "image_path": "/proxy/fodb-b.jpg",
                "dataset_id": "fodb",
                "semantic_group_id": "semantic:fodb-scene",
                "split": "train",
                "eligible_for_semantic_fit": True,
                "fit_weight": 1 / 3,
                "camera_device_id": "fodb:device-b",
                "scene_id": "fodb:scene-1",
            },
        ]

    def _build_manifest(self, root: Path) -> tuple[Path, Path, dict[str, Any]]:
        lineage = root / "joint-lineage.jsonl"
        manifest = root / "embedding-input.jsonl"
        report = root / "embedding-input.report.json"
        write_jsonl(lineage, self._lineage_rows())
        result = build_embedding_manifest(
            lineage,
            manifest,
            report_path=report,
            expected_records_by_dataset=EXPECTED_RECORDS,
            expected_groups_by_dataset=EXPECTED_GROUPS,
        )
        return lineage, manifest, result

    def _embedding_values(self, manifest: Path) -> np.ndarray:
        by_id = {
            "fivek:a": np.asarray([0.0, 1.0, 0.0, 0.0], dtype=np.float32),
            "fodb:a": np.asarray([0.0, 0.0, 1.0, 0.0], dtype=np.float32),
            "fodb:b": np.asarray([0.0, 0.0, 1.0, 0.0], dtype=np.float32),
            "fodb:c": np.asarray([0.0, 0.0, 0.0, 1.0], dtype=np.float32),
            "raise:root": np.asarray([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        }
        return np.stack([by_id[row["image_id"]] for row in read_jsonl(manifest)])

    def _write_embedding_store(
        self,
        manifest: Path,
        embedding_path: Path,
        *,
        values: np.ndarray | None = None,
        dtype: np.dtype[Any] = np.dtype(np.float32),
    ) -> Path:
        records = read_jsonl(manifest)
        image_ids = [record["image_id"] for record in records]
        index_rows = [
            {
                "embedding_index": index,
                "manifest_index": index,
                "image_id": image_id,
            }
            for index, image_id in enumerate(image_ids)
        ]
        paths = embedding_store_paths(embedding_path)
        array = self._embedding_values(manifest) if values is None else values
        np.save(embedding_path, np.asarray(array, dtype=dtype), allow_pickle=False)
        write_jsonl(paths["index"], index_rows)
        manifest_sha256 = sha256_file(manifest)
        image_ids_sha256 = canonical_sha256(image_ids)
        embedding_sha256 = sha256_file(embedding_path)
        index_file_sha256 = sha256_file(paths["index"])
        model_bundle = [
            {
                "relative_path": "model.safetensors",
                "size_bytes": 7,
                "sha256": "1" * 64,
            },
            {
                "relative_path": "scripts/qwen3_vl_embedding.py",
                "size_bytes": 11,
                "sha256": "2" * 64,
            },
        ]
        software = {"fixture": "software"}
        accelerator = {"fixture": "accelerator"}
        contract_path = embedding_path.parent / "fixture-extraction-contract.json"
        contract_path.write_text('{"fixture":true}\n', encoding="utf-8")
        contract_sha256 = sha256_file(contract_path)
        compatibility = {
            "schema_version": QWEN_STORE_SCHEMA,
            "store_kind": "shard",
            "extractor_sha256": "3" * 64,
            "model_script_sha256": "2" * 64,
            "model_weights_sha256": "1" * 64,
            "instruction": "fixture instruction",
            "dtype": "float32",
            "attn_implementation": "sdpa",
            "batch_size": group_module.FORMAL_BATCH_SIZE,
            "batch_fallback_policy": group_module.FORMAL_BATCH_FALLBACK_POLICY,
            "progress_chain_schema_version": group_module.FORMAL_PROGRESS_CHAIN_SCHEMA,
            "extraction_contract_sha256": contract_sha256,
            "extraction_contract_run_kind": "formal_shard",
            "max_edge": 512,
            "max_pixels": 512 * 512,
            "embedding_dimension": DIMENSION,
            "geometry_policy": FORMAL_GEOMETRY_POLICY,
            "geometry_policy_version": FORMAL_GEOMETRY_POLICY_VERSION,
            "geometry_target_size": [512, 512],
            "geometry_views_per_record": 3,
            "view_aggregation": FORMAL_VIEW_AGGREGATION,
            "strict_image_preprocess_guard": FORMAL_PREPROCESS_GUARD,
            "model_bundle_sha256": canonical_sha256(model_bundle),
            "software_environment_sha256": canonical_sha256(software),
            "accelerator_compatibility_sha256": canonical_sha256(accelerator),
            "normalized": True,
            "storage_dtype": "float32",
        }
        self.assertEqual(set(compatibility), set(QWEN_COMPATIBILITY_KEYS))
        part_artifacts = [
            {
                "path": str((embedding_path.parent / "fixture-part.npy").resolve()),
                "shard_start": 0,
                "shard_end": len(records),
                "embedding_array_sha256": embedding_sha256,
                "metadata_path": str(
                    (embedding_path.parent / "fixture-part.npy.meta.json").resolve()
                ),
                "metadata_file_sha256": "4" * 64,
                "image_id_index_path": str(
                    (embedding_path.parent / "fixture-part.npy.image_ids.jsonl").resolve()
                ),
                "image_id_index_file_sha256": index_file_sha256,
                "extraction_fingerprint_sha256": "5" * 64,
            }
        ]
        part_artifacts_sha256 = canonical_sha256(part_artifacts)
        merge_payload = {
            "schema_version": QWEN_MERGE_FINGERPRINT_SCHEMA,
            "merger_sha256": "6" * 64,
            "manifest_sha256": manifest_sha256,
            "manifest_image_ids_sha256": image_ids_sha256,
            "manifest_record_count": len(records),
            "compatibility": compatibility,
            "part_artifacts_sha256": part_artifacts_sha256,
            "embedding_array_sha256": embedding_sha256,
            "image_id_index_file_sha256": index_file_sha256,
        }
        write_json(
            paths["metadata"],
            {
                **compatibility,
                "schema_version": QWEN_STORE_SCHEMA,
                "store_kind": "merged",
                "source_store_kind": "shard",
                "model_bundle_manifest": model_bundle,
                "software_environment": software,
                "accelerator_compatibility": accelerator,
                "extraction_contract_path": str(contract_path.resolve()),
                "extraction_contract_id": "fixture-contract-v1",
                "merger_path": str((embedding_path.parent / "extractor.py").resolve()),
                "merger_sha256": "6" * 64,
                "manifest_path": str(manifest.resolve()),
                "manifest_sha256": manifest_sha256,
                "manifest_record_count": len(records),
                "record_count": len(records),
                "manifest_image_ids_sha256": image_ids_sha256,
                "image_id_index_path": str(paths["index"].resolve()),
                "image_id_index_sha256": canonical_sha256(index_rows),
                "image_id_index_file_sha256": index_file_sha256,
                "part_artifacts": part_artifacts,
                "part_artifacts_sha256": part_artifacts_sha256,
                "embedding_array_sha256": embedding_sha256,
                "merge_fingerprint_schema_version": QWEN_MERGE_FINGERPRINT_SCHEMA,
                "merge_fingerprint_sha256": canonical_sha256(merge_payload),
                "failed_record_count": 0,
            },
        )
        return embedding_path

    def _outputs(self, root: Path) -> dict[str, Path]:
        return {
            "prototype": root / "semantic-prototypes.npy",
            "group_index": root / "semantic-prototypes.groups.jsonl",
            "train_index": root / "semantic-prototypes.train.jsonl",
            "medoid_overlay": root / "fodb-medoid-overlay.jsonl",
            "report": root / "semantic-prototypes.report.json",
        }

    def _formal_contract_binding(
        self,
        root: Path,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Build a tiny-on-disk but semantically complete formal binding fixture."""

        image_ids = [
            f"formal-image-{index:05d}"
            for index in range(group_module.FORMAL_RECORD_COUNT)
        ]
        manifest_path = (root / "formal-embedding-input.jsonl").resolve()
        manifest_path.write_text('{"fixture":true}\n', encoding="utf-8")
        manifest_sha256 = sha256_file(manifest_path)

        manifest_qa_path = (root / "formal-embedding-input.report.json").resolve()
        manifest_qa_path.write_text('{"status":"complete"}\n', encoding="utf-8")
        shard_plan_path = (root / "formal-shards.json").resolve()
        shard_plan_path.write_text('{"shards":9}\n', encoding="utf-8")
        extractor_path = (root / "extract_qwen3_vl_embeddings.py").resolve()
        extractor_path.write_text("# formal extractor fixture\n", encoding="utf-8")

        model_path = (root / "Qwen3-VL-Embedding-2B").resolve()
        (model_path / "scripts").mkdir(parents=True)
        weights_path = model_path / "model.safetensors"
        model_script_path = model_path / "scripts" / "qwen3_vl_embedding.py"
        weights_path.write_bytes(b"formal weights fixture\n")
        model_script_path.write_text("# formal model script fixture\n", encoding="utf-8")
        model_bundle = [
            {
                "relative_path": "model.safetensors",
                "size_bytes": weights_path.stat().st_size,
                "sha256": sha256_file(weights_path),
            },
            {
                "relative_path": "scripts/qwen3_vl_embedding.py",
                "size_bytes": model_script_path.stat().st_size,
                "sha256": sha256_file(model_script_path),
            },
        ]

        python_path = (root / "formal-python").resolve()
        python_path.write_bytes(b"formal python fixture\n")
        software_environment = {
            "python_implementation": "CPython",
            "python_version": "3.11.0",
            "numpy_version": "2.0.0",
            "pillow_version": "11.0.0",
            "libjpeg_version": "9.0",
            "torch_version": "2.7.0",
            "transformers_version": "4.53.0",
            "qwen_vl_utils_version": "0.0.14",
        }
        accelerator_compatibility = {
            "backend": "cuda",
            "device_name": "NVIDIA RTX A6000",
            "compute_capability": [8, 6],
            "torch_cuda_version": "12.6",
            "cudnn_version": 90501,
        }

        embedding_path = (root / "qwen3vl2b.merged.npy").resolve()
        shard_root = (root / "parts").resolve()
        shard_root.mkdir()
        parts: list[dict[str, Any]] = []
        part_artifacts: list[dict[str, Any]] = []
        part_paths: list[str] = []
        start = 0
        for index in range(group_module.FORMAL_SHARD_COUNT):
            end = min(
                start + group_module.FORMAL_SHARD_SIZE,
                group_module.FORMAL_RECORD_COUNT,
            )
            array_path = (
                shard_root
                / f"qwen3vl2b.part-{index:03d}-{start:05d}-{end:05d}.npy"
            ).resolve()
            sidecars = embedding_store_paths(array_path)
            parts.append(
                {
                    "run_id": f"shard-{index:03d}",
                    "shard_index": index,
                    "start": start,
                    "end": end,
                    "record_count": end - start,
                    "image_ids_sha256": canonical_sha256(image_ids[start:end]),
                    "array_path": str(array_path),
                    "metadata_path": str(sidecars["metadata"].resolve()),
                    "image_id_index_path": str(sidecars["index"].resolve()),
                }
            )
            part_artifacts.append(
                {
                    "path": str(array_path),
                    "shard_start": start,
                    "shard_end": end,
                    "metadata_path": str(sidecars["metadata"].resolve()),
                    "image_id_index_path": str(sidecars["index"].resolve()),
                }
            )
            part_paths.append(str(array_path))
            start = end

        embedding_sidecars = embedding_store_paths(embedding_path)
        smoke_path = (root / "qwen3vl2b.smoke.npy").resolve()
        smoke_sidecars = embedding_store_paths(smoke_path)
        extractor_sha256 = sha256_file(extractor_path)
        instruction_sha256 = hashlib.sha256(
            group_module.FORMAL_INSTRUCTION.encode("utf-8")
        ).hexdigest()
        contract: dict[str, Any] = {
            "schema_version": group_module.FORMAL_CONTRACT_SCHEMA,
            "contract_id": group_module.FORMAL_CONTRACT_ID,
            "manifest": {
                "path": str(manifest_path),
                "sha256": manifest_sha256,
                "record_count": group_module.FORMAL_RECORD_COUNT,
                "image_ids_sha256": canonical_sha256(image_ids),
            },
            "manifest_qa": {
                "path": str(manifest_qa_path),
                "sha256": sha256_file(manifest_qa_path),
                "schema_version": "semantic_embedding_input_manifest_report_v1",
                "status": "complete",
            },
            "shard_plan": {
                "path": str(shard_plan_path),
                "sha256": sha256_file(shard_plan_path),
                "schema_version": "qwen_embedding_shard_plan_v1",
                "shard_count": group_module.FORMAL_SHARD_COUNT,
                "shard_index_sha256": "a" * 64,
            },
            "extractor": {
                "path": str(extractor_path),
                "sha256": extractor_sha256,
            },
            "model": {
                "path": str(model_path),
                "bundle_manifest": model_bundle,
                "bundle_sha256": canonical_sha256(model_bundle),
                "script_relative_path": "scripts/qwen3_vl_embedding.py",
                "script_sha256": sha256_file(model_script_path),
                "weights_relative_path": "model.safetensors",
                "weights_sha256": sha256_file(weights_path),
            },
            "instruction": {
                "text": group_module.FORMAL_INSTRUCTION,
                "utf8_sha256": instruction_sha256,
            },
            "inference": {
                "compute_dtype": "bfloat16",
                "storage_dtype": "float32",
                "attn_implementation": "sdpa",
                "batch_size": group_module.FORMAL_BATCH_SIZE,
                "batch_fallback_policy": group_module.FORMAL_BATCH_FALLBACK_POLICY,
                "normalized": True,
                "embedding_dimension": group_module.FORMAL_EMBEDDING_DIMENSION,
                "progress_chain_schema_version": group_module.FORMAL_PROGRESS_CHAIN_SCHEMA,
            },
            "geometry": {
                "policy": FORMAL_GEOMETRY_POLICY,
                "policy_version": FORMAL_GEOMETRY_POLICY_VERSION,
                "max_edge": 512,
                "max_pixels": 512 * 512,
                "target_size": [512, 512],
                "views_per_record": 3,
                "crop_positions": [
                    "leading_square",
                    "center_square",
                    "trailing_square",
                ],
                "view_aggregation": FORMAL_VIEW_AGGREGATION,
                "strict_image_preprocess_guard": FORMAL_PREPROCESS_GUARD,
                "decode_orientation": "exif_transpose",
                "color_mode": "RGB",
                "resize_resampling": "PIL.Image.Resampling.LANCZOS",
            },
            "runtime": {
                "python_executable": {
                    "path": str(python_path),
                    "resolved_path": str(python_path),
                    "sha256": sha256_file(python_path),
                },
                "software_environment": software_environment,
                "software_environment_sha256": canonical_sha256(
                    software_environment
                ),
                "software_environment_policy": "exact_across_shards",
                "accelerator_compatibility": accelerator_compatibility,
                "accelerator_compatibility_sha256": canonical_sha256(
                    accelerator_compatibility
                ),
                "accelerator_compatibility_policy": (
                    "exact_class_across_shards_excluding_device_index"
                ),
            },
            "outputs": {
                "shard_root": str(shard_root),
                "parts": parts,
                "merged": {
                    "run_id": "merged",
                    "array_path": str(embedding_path),
                    "metadata_path": str(embedding_sidecars["metadata"].resolve()),
                    "image_id_index_path": str(embedding_sidecars["index"].resolve()),
                },
                "smoke": {
                    "run_id": "smoke-000",
                    "start": 0,
                    "end": 12,
                    "record_count": 12,
                    "image_ids_sha256": canonical_sha256(image_ids[:12]),
                    "array_path": str(smoke_path),
                    "metadata_path": str(smoke_sidecars["metadata"].resolve()),
                    "image_id_index_path": str(smoke_sidecars["index"].resolve()),
                    "qualification_only": True,
                    "merge_input": False,
                },
            },
        }
        contract_path = (root / "formal-extraction-contract.json").resolve()
        contract_payload = self._contract_payload(contract)
        contract_path.write_bytes(contract_payload)
        contract_sha256 = hashlib.sha256(contract_payload).hexdigest()
        metadata = {
            "extraction_contract_id": group_module.FORMAL_CONTRACT_ID,
            "extraction_contract_path": str(contract_path),
            "extraction_contract_sha256": contract_sha256,
            "extraction_contract_run_kind": "formal_shard",
            "merge_contract_path": str(contract_path),
            "merge_contract_sha256": contract_sha256,
            "merge_contract_run_id": "merged",
            "merge_contract_run_kind": "formal_merged",
            "extractor_sha256": extractor_sha256,
            "merger_sha256": extractor_sha256,
            "model_path": str(model_path),
            "model_bundle_manifest": model_bundle,
            "model_bundle_sha256": canonical_sha256(model_bundle),
            "model_script_sha256": sha256_file(model_script_path),
            "model_weights_sha256": sha256_file(weights_path),
            "instruction": group_module.FORMAL_INSTRUCTION,
            "dtype": "bfloat16",
            "storage_dtype": "float32",
            "attn_implementation": "sdpa",
            "batch_size": group_module.FORMAL_BATCH_SIZE,
            "batch_fallback_policy": group_module.FORMAL_BATCH_FALLBACK_POLICY,
            "normalized": True,
            "embedding_dimension": group_module.FORMAL_EMBEDDING_DIMENSION,
            "progress_chain_schema_version": group_module.FORMAL_PROGRESS_CHAIN_SCHEMA,
            "geometry_policy": FORMAL_GEOMETRY_POLICY,
            "geometry_policy_version": FORMAL_GEOMETRY_POLICY_VERSION,
            "max_edge": 512,
            "max_pixels": 512 * 512,
            "geometry_target_size": [512, 512],
            "geometry_views_per_record": 3,
            "view_aggregation": FORMAL_VIEW_AGGREGATION,
            "strict_image_preprocess_guard": FORMAL_PREPROCESS_GUARD,
            "software_environment": software_environment,
            "software_environment_sha256": canonical_sha256(software_environment),
            "accelerator_compatibility": accelerator_compatibility,
            "accelerator_compatibility_sha256": canonical_sha256(
                accelerator_compatibility
            ),
            "parts": part_paths,
        }
        arguments = {
            "contract_path": contract_path,
            "contract_payload": contract_payload,
            "contract_sha256": contract_sha256,
            "metadata": metadata,
            "embedding_path": embedding_path,
            "manifest_path": manifest_path,
            "manifest_sha256": manifest_sha256,
            "image_ids": image_ids,
            "part_artifacts": part_artifacts,
            "expected_dimension": group_module.FORMAL_EMBEDDING_DIMENSION,
        }
        return contract, arguments

    @staticmethod
    def _contract_payload(contract: dict[str, Any]) -> bytes:
        return json.dumps(
            contract,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    def _rebind_contract_payload(
        self,
        contract: dict[str, Any],
        arguments: dict[str, Any],
    ) -> None:
        payload = self._contract_payload(contract)
        digest = hashlib.sha256(payload).hexdigest()
        arguments["contract_payload"] = payload
        arguments["contract_sha256"] = digest
        arguments["contract_path"].write_bytes(payload)
        arguments["metadata"]["extraction_contract_sha256"] = digest
        arguments["metadata"]["merge_contract_sha256"] = digest

    def _aggregate(
        self,
        manifest: Path,
        embeddings: Path,
        outputs: dict[str, Path],
        *,
        overwrite: bool = False,
    ) -> dict[str, Any]:
        return aggregate_group_prototypes(
            manifest,
            embeddings,
            outputs["prototype"],
            outputs["group_index"],
            outputs["train_index"],
            outputs["medoid_overlay"],
            outputs["report"],
            expected_records_by_dataset=EXPECTED_RECORDS,
            expected_groups_by_dataset=EXPECTED_GROUPS,
            expected_fodb_group_sizes={3: 1},
            expected_fodb_device_count=3,
            expected_dimension=DIMENSION,
            overwrite=overwrite,
            allow_uncontracted_diagnostic=True,
        )

    def test_build_manifest_filters_aliases_sorts_and_binds_lineage(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage, manifest, report = self._build_manifest(root)
            rows = read_jsonl(manifest)

            self.assertEqual(
                [row["image_id"] for row in rows],
                [
                    row["image_id"]
                    for row in sorted(
                        [row for row in self._lineage_rows() if row["eligible_for_semantic_fit"]],
                        key=embedding_order_key,
                    )
                ],
            )
            self.assertNotIn("raise:alias", {row["image_id"] for row in rows})
            self.assertEqual(
                {row["lineage_manifest_sha256"] for row in rows},
                {sha256_file(lineage)},
            )
            self.assertEqual({row["proxy_sha256"] for row in rows}, {"a" * 64})
            self.assertEqual(report["records_by_dataset"], EXPECTED_RECORDS)
            self.assertEqual(report["semantic_groups_by_dataset"], EXPECTED_GROUPS)
            self.assertEqual(report["semantic_groups"], 3)
            self.assertFalse(report["dataset_balance_applied"])
            self.assertEqual(
                report["sort_policy"],
                "sha256(namespace_nul_image_id)_then_image_id_lexical",
            )

    def test_build_manifest_rejects_bad_alias_and_protects_both_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage = root / "lineage.jsonl"
            rows = self._lineage_rows()
            rows[0]["fit_weight"] = 0.25
            write_jsonl(lineage, rows)
            with self.assertRaisesRegex(ValueError, "ineligible record has non-zero"):
                build_embedding_manifest(
                    lineage,
                    root / "manifest.jsonl",
                    report_path=root / "report.json",
                    expected_records_by_dataset=EXPECTED_RECORDS,
                    expected_groups_by_dataset=EXPECTED_GROUPS,
                )

            rows[0]["fit_weight"] = 0.0
            write_jsonl(lineage, rows)
            report_path = root / "existing-report.json"
            report_path.write_text("do not replace\n", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                build_embedding_manifest(
                    lineage,
                    root / "unused-manifest.jsonl",
                    report_path=report_path,
                    expected_records_by_dataset=EXPECTED_RECORDS,
                    expected_groups_by_dataset=EXPECTED_GROUPS,
                )
            self.assertEqual(report_path.read_text(encoding="utf-8"), "do not replace\n")

            lineage_hash = sha256_file(lineage)
            with self.assertRaisesRegex(ValueError, "input/output paths must be distinct"):
                build_embedding_manifest(
                    lineage,
                    lineage,
                    expected_records_by_dataset=EXPECTED_RECORDS,
                    expected_groups_by_dataset=EXPECTED_GROUPS,
                    overwrite=True,
                )
            self.assertEqual(sha256_file(lineage), lineage_hash)

            temp_aliased_lineage = root / "temp-alias.jsonl.staging.tmp"
            write_jsonl(temp_aliased_lineage, self._lineage_rows())
            with self.assertRaisesRegex(ValueError, "input/output paths must be distinct"):
                build_embedding_manifest(
                    temp_aliased_lineage,
                    root / "temp-alias.jsonl",
                    expected_records_by_dataset=EXPECTED_RECORDS,
                    expected_groups_by_dataset=EXPECTED_GROUPS,
                    overwrite=True,
                )

    def test_embedding_manifest_bundle_recovers_interrupted_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage = root / "lineage.jsonl"
            output = root / "embedding.jsonl"
            report = root / "embedding.qa.json"
            write_jsonl(lineage, self._lineage_rows())
            bundle = embedding_manifest_bundle_paths(output, report)
            original_link = group_module.os.link

            def interrupt(source: object, target: object) -> None:
                if Path(target).resolve() == report.resolve():
                    raise OSError("simulated manifest commit interruption")
                original_link(source, target)

            with mock.patch.object(group_module.os, "link", side_effect=interrupt):
                with self.assertRaisesRegex(OSError, "manifest commit interruption"):
                    build_embedding_manifest(
                        lineage,
                        output,
                        report_path=report,
                        expected_records_by_dataset=EXPECTED_RECORDS,
                        expected_groups_by_dataset=EXPECTED_GROUPS,
                    )
            self.assertTrue(bundle["commit"].is_file())
            self.assertTrue(finish_pending_embedding_manifest_bundle_commit(bundle))
            self.assertFalse(bundle["commit"].exists())
            qa = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(qa["output_manifest_sha256"], sha256_file(output))
            self.assertEqual(qa["lineage_manifest_sha256"], sha256_file(lineage))

    def test_embedding_manifest_commit_preflights_all_stages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / "embedding.jsonl"
            report = root / "embedding.qa.json"
            bundle = embedding_manifest_bundle_paths(output, report)
            old = {output: b"old-manifest", report: b"old-report"}
            for path, payload in old.items():
                path.write_bytes(payload)
            bundle["manifest_stage"].write_bytes(b"new-manifest")
            bundle["report_stage"].write_bytes(b"new-report")
            artifacts = [
                {
                    **row,
                    "sha256": sha256_file(Path(row["stage_path"])),
                }
                for row in group_module._embedding_manifest_commit_layout(bundle)
            ]
            journal = {
                "schema_version": group_module.EMBEDDING_MANIFEST_BUNDLE_COMMIT_SCHEMA,
                "overwrite": True,
                "artifacts": artifacts,
            }
            journal["commit_fingerprint_sha256"] = canonical_sha256(journal)
            write_json(bundle["commit"], journal)
            bundle["report_stage"].write_bytes(b"corrupt-report")

            with self.assertRaisesRegex(ValueError, "staged embedding-manifest"):
                finish_pending_embedding_manifest_bundle_commit(bundle)

            self.assertEqual({path: path.read_bytes() for path in old}, old)
            self.assertTrue(bundle["manifest_stage"].is_file())
            self.assertTrue(bundle["commit"].is_file())

    def test_embedding_manifest_revalidates_lineage_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage = root / "lineage.jsonl"
            output = root / "embedding.jsonl"
            report = root / "embedding.qa.json"
            rows = self._lineage_rows()
            write_jsonl(lineage, rows)
            bundle = embedding_manifest_bundle_paths(output, report)
            original_write_json = group_module.write_json

            def mutate_after_report_stage(path: Path, value: Any) -> None:
                original_write_json(path, value)
                if path == bundle["report_stage"]:
                    changed = self._lineage_rows()
                    changed[2]["image_path"] = "/proxy/changed-fivek.jpg"
                    write_jsonl(lineage, changed)

            with mock.patch.object(
                group_module,
                "write_json",
                side_effect=mutate_after_report_stage,
            ):
                with self.assertRaisesRegex(RuntimeError, "lineage changed"):
                    build_embedding_manifest(
                        lineage,
                        output,
                        report_path=report,
                        expected_records_by_dataset=EXPECTED_RECORDS,
                        expected_groups_by_dataset=EXPECTED_GROUPS,
                    )
            self.assertFalse(output.exists())
            self.assertFalse(report.exists())
            self.assertFalse(bundle["commit"].exists())

    def test_fodb_groups_require_one_scene_and_unique_devices(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for case in ("mixed_scene", "duplicate_device"):
                with self.subTest(case=case):
                    rows = self._lineage_rows()
                    fodb_rows = [row for row in rows if row["dataset_id"] == "fodb"]
                    if case == "mixed_scene":
                        fodb_rows[0]["scene_id"] = "fodb:scene-other"
                        expected = "crosses scenes"
                    else:
                        fodb_rows[0]["camera_device_id"] = fodb_rows[1][
                            "camera_device_id"
                        ]
                        expected = "repeats a camera device"
                    lineage = root / f"{case}.jsonl"
                    write_jsonl(lineage, rows)
                    with self.assertRaisesRegex(ValueError, expected):
                        build_embedding_manifest(
                            lineage,
                            root / f"{case}.embedding.jsonl",
                            expected_records_by_dataset=EXPECTED_RECORDS,
                            expected_groups_by_dataset=EXPECTED_GROUPS,
                        )

    def test_default_aggregate_rejects_diagnostic_fake_contract(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
            outputs = self._outputs(root)

            with self.assertRaisesRegex(ValueError, "embedding extraction contract"):
                aggregate_group_prototypes(
                    manifest,
                    embeddings,
                    outputs["prototype"],
                    outputs["group_index"],
                    outputs["train_index"],
                    outputs["medoid_overlay"],
                    outputs["report"],
                    expected_records_by_dataset=EXPECTED_RECORDS,
                    expected_groups_by_dataset=EXPECTED_GROUPS,
                    expected_fodb_group_sizes={3: 1},
                    expected_fodb_device_count=3,
                    expected_dimension=DIMENSION,
                )

            self.assertTrue(all(not path.exists() for path in outputs.values()))

    def test_formal_contract_binding_accepts_complete_canonical_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            _, arguments = self._formal_contract_binding(Path(directory))
            group_module._validate_formal_contract_binding(**arguments)

    def test_formal_contract_binding_rejects_semantic_and_provenance_mutations(
        self,
    ) -> None:
        cases = {
            "schema": "not the formal contract",
            "contract_id": "not the formal contract",
            "merge_contract_path": "contract provenance differs",
            "merge_contract_sha256": "contract provenance differs",
            "merge_contract_run_id": "contract provenance differs",
            "merge_contract_run_kind": "contract provenance differs",
            "instruction": "instruction differs",
            "dtype": "inference binding differs",
            "attention": "inference binding differs",
            "model": "model binding differs",
            "runtime": "runtime binding differs",
            "merged_output": "merged embedding output differs",
        }
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for case, expected_error in cases.items():
                with self.subTest(case=case):
                    root = base / case
                    root.mkdir()
                    contract, arguments = self._formal_contract_binding(root)
                    metadata = arguments["metadata"]
                    contract_changed = False

                    if case == "schema":
                        contract["schema_version"] = "fake_contract_v1"
                        contract_changed = True
                    elif case == "contract_id":
                        contract["contract_id"] = "fake-contract-id"
                        metadata["extraction_contract_id"] = "fake-contract-id"
                        contract_changed = True
                    elif case == "merge_contract_path":
                        metadata["merge_contract_path"] = str(
                            (root / "other-contract.json").resolve()
                        )
                    elif case == "merge_contract_sha256":
                        metadata["merge_contract_sha256"] = "0" * 64
                    elif case == "merge_contract_run_id":
                        metadata["merge_contract_run_id"] = "shard-000"
                    elif case == "merge_contract_run_kind":
                        metadata["merge_contract_run_kind"] = "formal_shard"
                    elif case == "instruction":
                        changed_instruction = "mutated formal instruction"
                        contract["instruction"]["text"] = changed_instruction
                        contract["instruction"]["utf8_sha256"] = hashlib.sha256(
                            changed_instruction.encode("utf-8")
                        ).hexdigest()
                        metadata["instruction"] = changed_instruction
                        contract_changed = True
                    elif case == "dtype":
                        contract["inference"]["compute_dtype"] = "float32"
                        metadata["dtype"] = "float32"
                        contract_changed = True
                    elif case == "attention":
                        contract["inference"]["attn_implementation"] = (
                            "flash_attention_2"
                        )
                        metadata["attn_implementation"] = "flash_attention_2"
                        contract_changed = True
                    elif case == "model":
                        metadata["model_weights_sha256"] = "f" * 64
                    elif case == "runtime":
                        accelerator = {
                            **contract["runtime"]["accelerator_compatibility"],
                            "device_name": "NVIDIA H100 80GB HBM3",
                        }
                        contract["runtime"]["accelerator_compatibility"] = accelerator
                        contract["runtime"][
                            "accelerator_compatibility_sha256"
                        ] = canonical_sha256(accelerator)
                        metadata["accelerator_compatibility"] = accelerator
                        metadata["accelerator_compatibility_sha256"] = canonical_sha256(
                            accelerator
                        )
                        contract_changed = True
                    else:
                        contract["outputs"]["merged"]["array_path"] = str(
                            (root / "other-merged.npy").resolve()
                        )
                        contract_changed = True

                    if contract_changed:
                        self._rebind_contract_payload(contract, arguments)
                    with self.assertRaisesRegex(ValueError, expected_error):
                        group_module._validate_formal_contract_binding(**arguments)

    def test_aggregate_contends_for_qwen_embedding_writer_lock(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = root / "embedding-input.jsonl"
            embeddings = root / "qwen.npy"
            outputs = self._outputs(root)

            with qwen_extractor.hold_bundle_locks([embeddings]):
                with mock.patch.object(
                    group_module,
                    "_aggregate_group_prototypes_locked",
                ) as locked_aggregate:
                    with self.assertRaisesRegex(
                        RuntimeError,
                        "another process owns the Qwen embedding bundle",
                    ):
                        aggregate_group_prototypes(
                            manifest,
                            embeddings,
                            outputs["prototype"],
                            outputs["group_index"],
                            outputs["train_index"],
                            outputs["medoid_overlay"],
                            outputs["report"],
                        )
                    locked_aggregate.assert_not_called()

            self.assertTrue(all(not path.exists() for path in outputs.values()))

    def test_aggregate_builds_unit_prototypes_and_lexical_tie_medoid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
            outputs = self._outputs(root)

            report = self._aggregate(manifest, embeddings, outputs)
            prototypes = np.load(outputs["prototype"], allow_pickle=False)
            expected_fodb = np.asarray(
                [0.0, 0.0, 2 / np.sqrt(5), 1 / np.sqrt(5)], dtype=np.float32
            )
            np.testing.assert_allclose(
                prototypes,
                np.stack(
                    [
                        [0.0, 1.0, 0.0, 0.0],
                        expected_fodb,
                        [1.0, 0.0, 0.0, 0.0],
                    ]
                ),
                rtol=1e-6,
                atol=1e-7,
            )
            np.testing.assert_allclose(np.linalg.norm(prototypes, axis=1), 1.0)

            group_rows = read_jsonl(outputs["group_index"])
            self.assertEqual(
                [row["semantic_group_id"] for row in group_rows],
                ["semantic:fivek", "semantic:fodb-scene", "semantic:raise"],
            )
            self.assertEqual([row["prototype_index"] for row in group_rows], [0, 1, 2])
            self.assertEqual(
                group_rows[1]["prototype_method"],
                "l2_normalized_unweighted_view_mean",
            )
            self.assertEqual(group_rows[1]["medoid_image_id"], "fodb:a")

            medoid_rows = read_jsonl(outputs["medoid_overlay"])
            self.assertEqual(
                [row["image_id"] for row in medoid_rows],
                ["fodb:a", "fodb:b", "fodb:c"],
            )
            self.assertEqual(
                [row["image_id"] for row in medoid_rows if row["is_generation_medoid"]],
                ["fodb:a"],
            )
            self.assertTrue(all(row["generation_medoid_id"] == "fodb:a" for row in medoid_rows))
            self.assertTrue(all(row["scene_id"] == "fodb:scene-1" for row in medoid_rows))

            train_rows = read_jsonl(outputs["train_index"])
            self.assertEqual([row["prototype_index"] for row in train_rows], [1, 2])
            self.assertTrue(all(row["split"] == "train" for row in train_rows))
            metadata = json.loads(
                outputs["prototype"]
                .with_suffix(outputs["prototype"].suffix + ".meta.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(
                metadata["center_fit_policy"]["prototype_index_space"],
                "global_prototype_store",
            )
            self.assertEqual(report["fodb_medoid_candidates"], 3)
            self.assertEqual(report["fodb_medoids_selected"], 1)
            self.assertEqual(report["fodb_camera_devices"], 3)
            self.assertEqual(report["train_center_fit_prototypes"], 2)
            self.assertFalse(report["dataset_balance_applied"])
            self.assertFalse(report["cluster_count_selected"])

    def test_overwrite_keeps_completed_outputs_when_new_input_is_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
            outputs = self._outputs(root)
            self._aggregate(manifest, embeddings, outputs)
            original_hash = sha256_file(outputs["prototype"])

            aliased_outputs = {**outputs, "prototype": embeddings}
            embedding_hash = sha256_file(embeddings)
            with self.assertRaisesRegex(ValueError, "input/output paths must be distinct"):
                self._aggregate(
                    manifest,
                    embeddings,
                    aliased_outputs,
                    overwrite=True,
                )
            self.assertEqual(sha256_file(embeddings), embedding_hash)

            bundle = prototype_bundle_paths(
                outputs["prototype"],
                outputs["group_index"],
                outputs["train_index"],
                outputs["medoid_overlay"],
                outputs["report"],
            )
            temp_aliased_outputs = {
                **outputs,
                "report": bundle["group_index_stage"].with_suffix(
                    bundle["group_index_stage"].suffix + ".tmp"
                ),
            }
            with self.assertRaisesRegex(ValueError, "input/output paths must be distinct"):
                self._aggregate(
                    manifest,
                    embeddings,
                    temp_aliased_outputs,
                    overwrite=True,
                )
            self.assertEqual(sha256_file(embeddings), embedding_hash)

            metadata_path = embedding_store_paths(embeddings)["metadata"]
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata["manifest_sha256"] = "0" * 64
            write_json(metadata_path, metadata)
            with self.assertRaisesRegex(ValueError, "metadata manifest_sha256 differs"):
                self._aggregate(manifest, embeddings, outputs, overwrite=True)
            self.assertEqual(sha256_file(outputs["prototype"]), original_hash)
            self.assertTrue(outputs["group_index"].is_file())
            self.assertTrue(outputs["report"].is_file())

    def test_prototype_bundle_commit_recovers_after_interrupted_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
            outputs = self._outputs(root)
            self._aggregate(manifest, embeddings, outputs)

            values = self._embedding_values(manifest)
            image_ids = [row["image_id"] for row in read_jsonl(manifest)]
            values[image_ids.index("raise:root")] = np.asarray(
                [-1.0, 0.0, 0.0, 0.0], dtype=np.float32
            )
            self._write_embedding_store(manifest, embeddings, values=values)
            bundle = prototype_bundle_paths(
                outputs["prototype"],
                outputs["group_index"],
                outputs["train_index"],
                outputs["medoid_overlay"],
                outputs["report"],
            )
            original_replace = group_module.os.replace

            def interrupt(source: object, target: object) -> None:
                if (
                    Path(source).resolve() == bundle["group_index_stage"].resolve()
                    and Path(target).resolve() == bundle["group_index"].resolve()
                ):
                    raise OSError("simulated commit interruption")
                original_replace(source, target)

            with mock.patch.object(group_module.os, "replace", side_effect=interrupt):
                with self.assertRaisesRegex(OSError, "simulated commit interruption"):
                    self._aggregate(manifest, embeddings, outputs, overwrite=True)
            self.assertTrue(bundle["commit"].is_file())
            self.assertTrue(finish_pending_prototype_bundle_commit(bundle))
            self.assertFalse(bundle["commit"].exists())
            report = json.loads(outputs["report"].read_text(encoding="utf-8"))
            self.assertEqual(
                report["prototype_sha256"], sha256_file(outputs["prototype"])
            )
            self.assertEqual(
                report["group_index_sha256"], sha256_file(outputs["group_index"])
            )
            metadata_path = outputs["prototype"].with_suffix(".npy.meta.json")
            self.assertEqual(
                report["prototype_metadata_sha256"], sha256_file(metadata_path)
            )

    def test_prototype_commit_preflights_all_six_stages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outputs = self._outputs(root)
            bundle = prototype_bundle_paths(
                outputs["prototype"],
                outputs["group_index"],
                outputs["train_index"],
                outputs["medoid_overlay"],
                outputs["report"],
            )
            names = (
                "prototype",
                "group_index",
                "train_index",
                "medoid_overlay",
                "metadata",
                "report",
            )
            old = {bundle[name]: f"old-{name}".encode() for name in names}
            for path, payload in old.items():
                path.write_bytes(payload)
            for name in names:
                bundle[f"{name}_stage"].write_bytes(f"new-{name}".encode())
            artifacts = [
                {
                    **row,
                    "sha256": sha256_file(Path(row["stage_path"])),
                }
                for row in group_module._prototype_commit_layout(bundle)
            ]
            journal = {
                "schema_version": group_module.PROTOTYPE_BUNDLE_COMMIT_SCHEMA,
                "overwrite": True,
                "artifacts": artifacts,
            }
            journal["commit_fingerprint_sha256"] = canonical_sha256(journal)
            write_json(bundle["commit"], journal)
            bundle["report_stage"].write_bytes(b"corrupt-report")

            with self.assertRaisesRegex(ValueError, "staged prototype"):
                finish_pending_prototype_bundle_commit(bundle)

            self.assertEqual({path: path.read_bytes() for path in old}, old)
            self.assertTrue(bundle["prototype_stage"].is_file())
            self.assertTrue(bundle["commit"].is_file())

    def test_prototype_commit_revalidates_inputs_and_leaves_no_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
            outputs = self._outputs(root)
            bundle = prototype_bundle_paths(
                outputs["prototype"],
                outputs["group_index"],
                outputs["train_index"],
                outputs["medoid_overlay"],
                outputs["report"],
            )
            original_write_json = group_module.write_json

            def mutate_after_report_stage(path: Path, value: Any) -> None:
                original_write_json(path, value)
                if path == bundle["report_stage"]:
                    changed = self._embedding_values(manifest)
                    changed[0] *= -1
                    np.save(embeddings, changed, allow_pickle=False)

            with mock.patch.object(
                group_module,
                "write_json",
                side_effect=mutate_after_report_stage,
            ):
                with self.assertRaisesRegex(RuntimeError, "input changed before commit"):
                    self._aggregate(manifest, embeddings, outputs)
            self.assertTrue(all(not path.exists() for path in outputs.values()))
            self.assertTrue(
                all(
                    not bundle[name].exists()
                    for name in (
                        "prototype_stage",
                        "metadata_stage",
                        "group_index_stage",
                        "train_index_stage",
                        "medoid_overlay_stage",
                        "report_stage",
                        "commit",
                    )
                )
            )

    def test_embedding_store_corruption_is_rejected(self) -> None:
        cases = (
            "manifest_sha",
            "index_order",
            "legacy_schema",
            "shard_store",
            "source_store_kind",
            "geometry",
            "model_bundle",
            "merge_fingerprint",
            "dtype",
            "nonfinite",
            "nonunit",
            "partial",
            "pending_commit",
            "error_artifact",
        )
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for case in cases:
                with self.subTest(case=case):
                    root = base / case
                    root.mkdir()
                    _, manifest, _ = self._build_manifest(root)
                    embeddings = self._write_embedding_store(manifest, root / "qwen.npy")
                    paths = embedding_store_paths(embeddings)
                    expected_error = ""
                    if case == "manifest_sha":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["manifest_sha256"] = "0" * 64
                        write_json(paths["metadata"], metadata)
                        expected_error = "metadata manifest_sha256 differs"
                    elif case == "index_order":
                        write_jsonl(paths["index"], list(reversed(read_jsonl(paths["index"]))))
                        expected_error = "image-id index differs"
                    elif case == "legacy_schema":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["schema_version"] = "qwen3_vl_embedding_store_v1"
                        write_json(paths["metadata"], metadata)
                        expected_error = "unsupported schema"
                    elif case == "shard_store":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["store_kind"] = "shard"
                        write_json(paths["metadata"], metadata)
                        expected_error = "not a merged embedding store"
                    elif case == "source_store_kind":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["source_store_kind"] = "merged"
                        write_json(paths["metadata"], metadata)
                        expected_error = "unsupported source store kind"
                    elif case == "geometry":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["geometry_policy"] = "square_center_crop"
                        write_json(paths["metadata"], metadata)
                        expected_error = "not the formal geometry policy"
                    elif case == "model_bundle":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["model_bundle_manifest"][0]["sha256"] = "9" * 64
                        write_json(paths["metadata"], metadata)
                        expected_error = "stale model bundle fingerprint"
                    elif case == "merge_fingerprint":
                        metadata = json.loads(paths["metadata"].read_text(encoding="utf-8"))
                        metadata["merge_fingerprint_sha256"] = "9" * 64
                        write_json(paths["metadata"], metadata)
                        expected_error = "stale merge fingerprint"
                    elif case == "dtype":
                        np.save(embeddings, self._embedding_values(manifest).astype(np.float64))
                        expected_error = "array dtype differs"
                    elif case == "nonfinite":
                        values = self._embedding_values(manifest)
                        values[0, 0] = np.nan
                        np.save(embeddings, values)
                        expected_error = "non-finite"
                    elif case == "nonunit":
                        values = self._embedding_values(manifest)
                        values[0] *= 2
                        np.save(embeddings, values)
                        expected_error = "non-unit"
                    elif case == "partial":
                        write_json(paths["progress"], {"completed": 1})
                        expected_error = "partial/progress artifacts"
                    elif case == "pending_commit":
                        write_json(paths["commit"], {"state": "pending"})
                        expected_error = "pending commit/staging artifacts"
                    else:
                        write_jsonl(paths["errors"], [])
                        expected_error = "error-ledger artifact"

                    with self.assertRaisesRegex(ValueError, expected_error):
                        self._aggregate(manifest, embeddings, self._outputs(root))
                    self.assertFalse(self._outputs(root)["prototype"].exists())

    def test_aggregate_rejects_noncanonical_manifest_and_mixed_lineage_hashes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, manifest, _ = self._build_manifest(root)
            rows = read_jsonl(manifest)
            write_jsonl(manifest, list(reversed(rows)))
            with self.assertRaisesRegex(ValueError, "not in canonical order"):
                self._aggregate(manifest, root / "unused.npy", self._outputs(root))

            write_jsonl(manifest, rows)
            rows[1]["lineage_manifest_sha256"] = "0" * 64
            write_jsonl(manifest, rows)
            with self.assertRaisesRegex(ValueError, "mixes lineage fingerprints"):
                self._aggregate(manifest, root / "unused.npy", self._outputs(root))


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

import numpy as np


PACKAGE_ROOT = Path(__file__).resolve().parents[1]
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from semantic_alignment.group_prototypes import (  # noqa: E402
    FORMAL_BATCH_SIZE,
    FORMAL_CONTRACT_ID,
    FORMAL_EMBEDDING_DIMENSION,
    FORMAL_GEOMETRY_POLICY,
    FORMAL_INSTRUCTION,
    FORMAL_PROGRESS_CHAIN_SCHEMA,
    FORMAL_SHARD_COUNT,
    FORMAL_SHARD_SIZE,
    FULL_EMBEDDING_RECORDS,
    FULL_FODB_DEVICE_COUNT,
    FULL_FODB_GROUP_SIZES,
    FULL_SEMANTIC_GROUPS,
    PROTOTYPE_STORE_SCHEMA,
    QWEN_COMPATIBILITY_KEYS,
    _fit_weight,
    _group_records,
    _hold_bundle_locks,
    _hold_qwen_bundle_locks,
    _jsonl_from_bytes,
    _load_embedding_store,
    _required_sha256,
    _required_text,
    _stable_file_bytes,
    _validate_distinct_paths,
    _validate_embedding_manifest_records,
    _without_duplicate_json_keys,
    canonical_sha256,
    embedding_order_key,
    embedding_store_paths,
    prototype_bundle_paths,
)
from semantic_alignment.io import sha256_file  # noqa: E402


SCHEMA_VERSION = "formation_history_post_embedding_shortcut_audit_v1"
DIAGNOSTIC_SCHEMA_VERSION = (
    "formation_history_post_embedding_shortcut_audit_diagnostic_v1"
)
PRIOR_AUDIT_SCHEMA = "formation_history_root_shortcut_audit_v2"
MAX_SENSITIVE_MODE = 0o640
FULL_TRAIN_PROTOTYPES = 10_393
FULL_GROUPS_BY_SPLIT = {"train": 10_393, "validation": 1_269, "test": 1_303}
FORMAL_CONTRACT_SHA256 = (
    "39212d5103b6e3d39d26714721fb8a649b8af0062ad8c01336046137612a39b7"
)
FORMAL_SMOKE_START = 0
FORMAL_SMOKE_END = 12
VISION_TOKEN = re.compile(r"(^|[^a-z0-9])vision([^a-z0-9]|$)", re.IGNORECASE)
FORMAL_MANIFEST_FIELDS = {
    "schema_version",
    "image_id",
    "image_path",
    "proxy_sha256",
    "dataset_id",
    "semantic_group_id",
    "split",
    "fit_weight",
    "camera_device_id",
    "scene_id",
    "lineage_manifest_sha256",
}
FORBIDDEN_LABEL_FIELDS = {
    "formation_label",
    "history_label",
    "target_label",
    "model_label",
    "generator_label",
}
FORBIDDEN_MODEL_TEXT_FIELDS = {
    "caption",
    "generator_prompt",
    "instruction_override",
    "model_input_text",
    "prompt",
    "text_input",
}
PRIOR_VISION_FIELDS = {
    "status",
    "embedding_dataset_references",
    "embedding_manifest_references",
    "embedding_path_references",
    "embedding_token_references",
    "input_manifest_references",
    "lineage_dataset_references",
    "lineage_path_references",
    "lineage_record_references",
    "lineage_token_references",
}
QWEN_INDEX_FIELDS = {"embedding_index", "manifest_index", "image_id"}
QWEN_MERGED_METADATA_FIELDS = {
    "accelerator_compatibility",
    "accelerator_compatibility_sha256",
    "attn_implementation",
    "batch_fallback_policy",
    "batch_size",
    "completed_at_unix",
    "dtype",
    "embedding_array_sha256",
    "embedding_dimension",
    "extraction_contract_id",
    "extraction_contract_path",
    "extraction_contract_run_kind",
    "extraction_contract_sha256",
    "extractor_sha256",
    "failed_record_count",
    "geometry_policy",
    "geometry_policy_version",
    "geometry_target_size",
    "geometry_views_per_record",
    "image_id_index_file_sha256",
    "image_id_index_path",
    "image_id_index_sha256",
    "instruction",
    "manifest_image_ids_sha256",
    "manifest_path",
    "manifest_record_count",
    "manifest_sha256",
    "max_edge",
    "max_pixels",
    "merge_contract_path",
    "merge_contract_run_id",
    "merge_contract_run_kind",
    "merge_contract_sha256",
    "merge_fingerprint_schema_version",
    "merge_fingerprint_sha256",
    "merger_path",
    "merger_sha256",
    "model_bundle_manifest",
    "model_bundle_sha256",
    "model_path",
    "model_script_sha256",
    "model_weights_sha256",
    "normalized",
    "part_artifacts",
    "part_artifacts_sha256",
    "parts",
    "progress_chain_schema_version",
    "record_count",
    "schema_version",
    "software_environment",
    "software_environment_sha256",
    "source_store_kind",
    "storage_dtype",
    "store_kind",
    "strict_image_preprocess_guard",
    "view_aggregation",
}
QWEN_SHARD_METADATA_FIELDS = {
    "accelerator_compatibility",
    "accelerator_compatibility_sha256",
    "accelerator_observation",
    "attn_implementation",
    "batch_fallback_policy",
    "batch_size",
    "completed_at_unix",
    "completed_progress_chain_sha256",
    "decode_workers",
    "dtype",
    "embedding_array_sha256",
    "embedding_dimension",
    "extraction_contract_id",
    "extraction_contract_path",
    "extraction_contract_run_id",
    "extraction_contract_run_kind",
    "extraction_contract_sha256",
    "extraction_fingerprint_sha256",
    "extractor_sha256",
    "failed_record_count",
    "geometry_policy",
    "geometry_policy_version",
    "geometry_target_size",
    "geometry_views_per_record",
    "image_id_index_file_sha256",
    "image_id_index_path",
    "image_id_index_sha256",
    "instruction",
    "manifest_image_ids_sha256",
    "manifest_path",
    "manifest_record_count",
    "manifest_sha256",
    "max_edge",
    "max_pixels",
    "model_bundle_manifest",
    "model_bundle_sha256",
    "model_path",
    "model_script_sha256",
    "model_weights_sha256",
    "normalized",
    "progress_chain_schema_version",
    "record_count",
    "schema_version",
    "shard_end",
    "shard_image_ids_sha256",
    "shard_record_count",
    "shard_start",
    "software_environment",
    "software_environment_sha256",
    "storage_dtype",
    "store_kind",
    "strict_image_preprocess_guard",
    "view_aggregation",
}
EXTRACTION_FINGERPRINT_KEYS = (
    "manifest_sha256",
    "manifest_image_ids_sha256",
    "store_kind",
    "extractor_sha256",
    "model_script_sha256",
    "model_weights_sha256",
    "model_bundle_sha256",
    "instruction",
    "dtype",
    "storage_dtype",
    "attn_implementation",
    "batch_size",
    "batch_fallback_policy",
    "progress_chain_schema_version",
    "extraction_contract_sha256",
    "extraction_contract_run_id",
    "extraction_contract_run_kind",
    "max_edge",
    "max_pixels",
    "geometry_policy",
    "geometry_policy_version",
    "geometry_target_size",
    "geometry_views_per_record",
    "view_aggregation",
    "strict_image_preprocess_guard",
    "software_environment_sha256",
    "accelerator_compatibility_sha256",
    "normalized",
    "embedding_dimension",
    "shard_start",
    "shard_end",
    "shard_image_ids_sha256",
    "image_id_index_sha256",
)
GROUP_INDEX_FIELDS = {
    "schema_version",
    "prototype_index",
    "semantic_group_id",
    "dataset_id",
    "split",
    "eligible_for_center_fit",
    "member_count",
    "fit_weight_sum",
    "prototype_method",
    "medoid_image_id",
    "medoid_cosine_similarity",
}
MEDOID_OVERLAY_FIELDS = {
    "schema_version",
    "image_id",
    "image_path",
    "dataset_id",
    "semantic_group_id",
    "split",
    "fit_weight",
    "camera_device_id",
    "scene_id",
    "lineage_manifest_sha256",
    "generation_medoid_id",
    "is_generation_medoid",
    "eligible_for_generation",
    "eligible_for_generation_candidate_pool",
    "generation_selection_status",
    "prototype_cosine_similarity",
    "medoid_cosine_similarity",
    "prototype_index",
}
PROTOTYPE_METADATA_FIELDS = {
    "schema_version",
    "prototype_path",
    "prototype_count",
    "embedding_dimension",
    "storage_dtype",
    "normalized",
    "group_index_path",
    "group_index_canonical_sha256",
    "train_index_path",
    "medoid_overlay_path",
    "embedding_manifest_path",
    "lineage_manifest_sha256",
    "embedding_store_path",
    "embedding_sha256",
    "embedding_metadata_sha256",
    "embedding_index_sha256",
    "embedding_manifest_sha256",
    "extraction_contract_sha256",
    "prototype_sha256",
    "group_index_sha256",
    "train_index_sha256",
    "medoid_overlay_sha256",
    "qwen_store_kind",
    "qwen_source_store_kind",
    "qwen_merge_fingerprint_sha256",
    "qwen_model_bundle_sha256",
    "qwen_geometry_policy",
    "qwen_extraction_contract_id",
    "qwen_extraction_contract_path",
    "qwen_extraction_contract_sha256",
    "qwen_merge_contract_sha256",
    "qwen_merge_contract_run_id",
    "dataset_balance_applied",
    "center_fit_policy",
}
PROTOTYPE_REPORT_FIELDS = {
    "schema_version",
    "status",
    "embedding_records",
    "embedding_records_by_dataset",
    "semantic_groups",
    "semantic_groups_by_dataset",
    "fodb_scene_size_distribution",
    "fodb_camera_devices",
    "fodb_medoid_candidates",
    "fodb_medoids_selected",
    "train_center_fit_prototypes",
    "semantic_groups_crossing_splits",
    "semantic_group_fit_weight_sum_errors",
    "dataset_balance_applied",
    "cluster_count_selected",
    "prototype_metadata_path",
    "prototype_metadata_sha256",
    "embedding_sha256",
    "embedding_metadata_sha256",
    "embedding_index_sha256",
    "embedding_manifest_sha256",
    "extraction_contract_sha256",
    "prototype_sha256",
    "group_index_sha256",
    "train_index_sha256",
    "medoid_overlay_sha256",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a no-clobber post-embedding Formation History shortcut audit"
    )
    parser.add_argument(
        "--root-audit", "--prior-audit", dest="prior_audit", type=Path, required=True
    )
    parser.add_argument("--contract", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--embeddings", type=Path, required=True)
    parser.add_argument("--prototypes", type=Path, required=True)
    parser.add_argument("--group-index", type=Path, required=True)
    parser.add_argument("--train-index", type=Path, required=True)
    parser.add_argument("--medoid-overlay", type=Path, required=True)
    parser.add_argument("--prototype-report", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def _json_object(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"), object_pairs_hook=_without_duplicate_json_keys
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON root is not an object: {path}")
    return value


def _exact_fields(value: Mapping[str, Any], expected: set[str], context: str) -> None:
    if set(value) != expected:
        raise ValueError(f"{context} fields differ")


def _iter_nested_strings(
    value: Any, key_path: tuple[str, ...] = ()
) -> Iterable[tuple[tuple[str, ...], str]]:
    if isinstance(value, Mapping):
        for key, nested in value.items():
            key_text = str(key)
            yield key_path, key_text
            yield from _iter_nested_strings(nested, (*key_path, key_text))
    elif isinstance(value, list):
        for nested in value:
            yield from _iter_nested_strings(nested, key_path)
    elif isinstance(value, str):
        yield key_path, value


def _forbidden_label_reference_count(values: Sequence[Any]) -> int:
    references = 0
    for value in values:
        for key_path, text in _iter_nested_strings(value):
            folded = text.casefold()
            terminal_key = key_path[-1].casefold() if key_path else ""
            if (
                folded in FORBIDDEN_LABEL_FIELDS
                or folded.startswith("formation_label")
                or folded.startswith("history_label")
                or terminal_key in FORBIDDEN_LABEL_FIELDS
            ):
                references += 1
    return references


def _vision_reference_count(values: Sequence[Any]) -> int:
    return sum(
        bool(VISION_TOKEN.search(text))
        for value in values
        for _, text in _iter_nested_strings(value)
    )


def _atomic_write_json_no_clobber(path: Path, value: Mapping[str, Any]) -> None:
    if os.path.lexists(path):
        raise FileExistsError(f"post-embedding audit output already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        os.fchmod(descriptor, MAX_SENSITIVE_MODE)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(
                value,
                handle,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError as exc:
            raise FileExistsError(
                f"post-embedding audit output appeared during construction: {path}"
            ) from exc
    finally:
        temporary.unlink(missing_ok=True)


def _validate_prior_audit(
    prior: Mapping[str, Any],
    *,
    manifest_path: Path,
    manifest_sha256: str,
    record_count: int,
    records_by_dataset: Mapping[str, int],
    group_count: int,
    groups_by_dataset: Mapping[str, int],
) -> None:
    if (
        prior.get("schema_version") != PRIOR_AUDIT_SCHEMA
        or prior.get("status") != "complete_pre_generation_audit"
    ):
        raise ValueError("prior root shortcut audit is not the completed v2 audit")
    prior_inputs = prior.get("inputs")
    if (
        not isinstance(prior_inputs, Mapping)
        or Path(str(prior_inputs.get("embedding_manifest_path") or ""))
        .expanduser()
        .resolve(strict=False)
        != manifest_path
        or prior_inputs.get("embedding_manifest_sha256") != manifest_sha256
        or prior_inputs.get("embedding_records") != record_count
    ):
        raise ValueError("prior root shortcut audit has a different embedding manifest")
    embedding_input = prior.get("embedding_input")
    if (
        not isinstance(embedding_input, Mapping)
        or embedding_input.get("records") != record_count
        or embedding_input.get("records_by_dataset") != dict(records_by_dataset)
        or embedding_input.get("semantic_groups") != group_count
        or embedding_input.get("semantic_groups_by_dataset")
        != dict(groups_by_dataset)
        or embedding_input.get("embedding_vectors_verified") is not False
        or embedding_input.get("extraction_status") != "pending_gpu_extraction"
    ):
        raise ValueError("prior root shortcut audit embedding gate differs")
    if prior.get("formation_label_fields_present") != 0:
        raise ValueError("prior root shortcut audit contains formation-label fields")
    vision = prior.get("vision_external_holdout")
    if (
        not isinstance(vision, Mapping)
        or set(vision) != PRIOR_VISION_FIELDS
        or vision.get("status") != "unseen_and_reserved"
    ):
        raise ValueError("prior root shortcut audit does not reserve VISION")
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value != 0
        for key, value in vision.items()
        if key != "status"
    ):
        raise ValueError("prior root shortcut audit references VISION development data")


def _assert_regular_file(path: Path, context: str) -> None:
    try:
        observed = os.lstat(path)
    except FileNotFoundError as exc:
        raise FileNotFoundError(f"{context} is missing: {path}") from exc
    if not stat.S_ISREG(observed.st_mode):
        raise ValueError(f"{context} is not a regular file: {path}")


def _assert_clean_embedding_bundle(array_path: Path, context: str) -> None:
    paths = embedding_store_paths(array_path)
    final_paths = {array_path, paths["metadata"], paths["index"]}
    for path in final_paths:
        _assert_regular_file(path, context)
    owned_paths = [array_path, *paths.values()]
    residuals = [path for path in owned_paths if path not in final_paths]
    residuals.extend(path.with_suffix(path.suffix + ".tmp") for path in owned_paths)
    present = [path for path in residuals if os.path.lexists(path)]
    if present:
        raise ValueError(
            f"{context} retains partial/progress/error/commit/staging/tmp artifacts: "
            + ", ".join(str(path) for path in present)
        )


def _validate_embedding_array(
    values: np.ndarray, *, rows: int, dimension: int, context: str
) -> None:
    if values.shape != (rows, dimension):
        raise ValueError(f"{context} shape differs: {values.shape}")
    if values.dtype != np.float32:
        raise ValueError(f"{context} dtype differs: {values.dtype}")
    for start in range(0, rows, 1024):
        chunk = np.asarray(values[start : start + 1024])
        if not np.isfinite(chunk).all() or not np.allclose(
            np.linalg.norm(chunk, axis=1), 1.0, rtol=1e-4, atol=1e-5
        ):
            raise ValueError(f"{context} contains non-finite or non-unit rows")


def _expected_embedding_index(
    image_ids: Sequence[str], *, manifest_start: int = 0
) -> list[dict[str, Any]]:
    return [
        {
            "embedding_index": offset,
            "manifest_index": manifest_start + offset,
            "image_id": image_id,
        }
        for offset, image_id in enumerate(image_ids)
    ]


def _recompute_progress_chain(
    values: np.ndarray,
    *,
    shard_start: int,
    shard_end: int,
    batch_size: int,
    extraction_fingerprint_sha256: str,
) -> str:
    chain = canonical_sha256(
        {
            "schema_version": FORMAL_PROGRESS_CHAIN_SCHEMA,
            "extraction_fingerprint_sha256": extraction_fingerprint_sha256,
            "shard_start": shard_start,
            "shard_end": shard_end,
        }
    )
    for batch_start in range(shard_start, shard_end, batch_size):
        batch_end = min(batch_start + batch_size, shard_end)
        local_start = batch_start - shard_start
        local_end = batch_end - shard_start
        batch = np.ascontiguousarray(values[local_start:local_end], dtype=np.float32)
        header = json.dumps(
            {
                "schema_version": FORMAL_PROGRESS_CHAIN_SCHEMA,
                "batch_start": batch_start,
                "batch_end": batch_end,
                "shape": list(batch.shape),
                "dtype": "float32",
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest = hashlib.sha256()
        digest.update(bytes.fromhex(chain))
        digest.update(header)
        digest.update(batch.tobytes(order="C"))
        chain = digest.hexdigest()
    return chain


def _merged_compatibility(metadata: Mapping[str, Any]) -> dict[str, Any]:
    return {
        key: metadata.get("source_store_kind") if key == "store_kind" else metadata.get(key)
        for key in QWEN_COMPATIBILITY_KEYS
    }


def _validate_live_embedding_run(
    *,
    entry: Mapping[str, Any],
    artifact: Mapping[str, Any] | None,
    run_kind: str,
    records: Sequence[Mapping[str, Any]],
    merged_values: np.ndarray,
    merged_metadata: Mapping[str, Any],
    contract_path: Path,
    contract_sha256: str,
    dimension: int,
) -> tuple[dict[str, Any], np.ndarray, dict[Path, str], list[Any]]:
    run_id = str(entry["run_id"])
    start = int(entry["start"])
    end = int(entry["end"])
    array_path = Path(str(entry["array_path"])).expanduser().resolve(strict=False)
    sidecars = embedding_store_paths(array_path)
    context = f"embedding run {run_id}"
    _assert_clean_embedding_bundle(array_path, context)
    if (
        Path(str(entry["metadata_path"])).expanduser().resolve(strict=False)
        != sidecars["metadata"].resolve(strict=False)
        or Path(str(entry["image_id_index_path"])).expanduser().resolve(strict=False)
        != sidecars["index"].resolve(strict=False)
    ):
        raise ValueError(f"{context} sidecar paths differ")

    array_payload = _stable_file_bytes(array_path)
    metadata_payload = _stable_file_bytes(sidecars["metadata"])
    index_payload = _stable_file_bytes(sidecars["index"])
    metadata = _json_object(metadata_payload, sidecars["metadata"])
    _exact_fields(metadata, QWEN_SHARD_METADATA_FIELDS, f"{context} metadata")
    index_rows = _jsonl_from_bytes(index_payload, sidecars["index"])
    if any(set(row) != QWEN_INDEX_FIELDS for row in index_rows):
        raise ValueError(f"{context} index fields differ")
    image_ids = [_required_text(record, "image_id") for record in records]
    expected_index = _expected_embedding_index(
        image_ids[start:end], manifest_start=start
    )
    if index_rows != expected_index:
        raise ValueError(f"{context} index differs from the formal manifest")

    values = np.load(io.BytesIO(array_payload), allow_pickle=False)
    _validate_embedding_array(
        values, rows=end - start, dimension=dimension, context=context
    )
    if not np.array_equal(values, merged_values[start:end]):
        raise ValueError(f"{context} differs from its merged array slice")

    array_sha256 = hashlib.sha256(array_payload).hexdigest()
    metadata_sha256 = hashlib.sha256(metadata_payload).hexdigest()
    index_sha256 = hashlib.sha256(index_payload).hexdigest()
    expected_common = _merged_compatibility(merged_metadata)
    expected_common["extraction_contract_run_kind"] = run_kind
    if any(metadata.get(key) != value for key, value in expected_common.items()):
        raise ValueError(f"{context} compatibility differs from the merged store")
    expected_run_id = run_id
    expected_image_ids_sha256 = canonical_sha256(image_ids[start:end])
    if (
        metadata.get("extraction_contract_id") != FORMAL_CONTRACT_ID
        or Path(str(metadata.get("extraction_contract_path") or ""))
        .expanduser()
        .resolve(strict=False)
        != contract_path
        or metadata.get("extraction_contract_sha256") != contract_sha256
        or metadata.get("extraction_contract_run_id") != expected_run_id
        or metadata.get("extraction_contract_run_kind") != run_kind
        or metadata.get("manifest_path")
        != str(Path(str(merged_metadata["manifest_path"])).resolve())
        or metadata.get("manifest_sha256") != merged_metadata["manifest_sha256"]
        or metadata.get("manifest_record_count") != len(records)
        or metadata.get("manifest_image_ids_sha256")
        != merged_metadata["manifest_image_ids_sha256"]
        or metadata.get("shard_start") != start
        or metadata.get("shard_end") != end
        or metadata.get("shard_record_count") != end - start
        or metadata.get("record_count") != end - start
        or metadata.get("shard_image_ids_sha256") != expected_image_ids_sha256
        or metadata.get("image_id_index_path") != str(sidecars["index"])
        or metadata.get("image_id_index_sha256") != canonical_sha256(expected_index)
        or metadata.get("image_id_index_file_sha256") != index_sha256
        or metadata.get("embedding_array_sha256") != array_sha256
        or metadata.get("failed_record_count") != 0
        or metadata.get("software_environment")
        != merged_metadata["software_environment"]
        or metadata.get("accelerator_compatibility")
        != merged_metadata["accelerator_compatibility"]
        or metadata.get("model_bundle_manifest")
        != merged_metadata["model_bundle_manifest"]
        or metadata.get("model_path") != merged_metadata["model_path"]
    ):
        raise ValueError(f"{context} formal provenance differs")
    observation = metadata.get("accelerator_observation")
    if (
        not isinstance(observation, Mapping)
        or set(observation) != {"device_index"}
        or isinstance(observation.get("device_index"), bool)
        or not isinstance(observation.get("device_index"), int)
        or observation["device_index"] < 0
        or isinstance(metadata.get("decode_workers"), bool)
        or not isinstance(metadata.get("decode_workers"), int)
        or metadata["decode_workers"] < 1
    ):
        raise ValueError(f"{context} accelerator/decode observation differs")
    try:
        expected_fingerprint = canonical_sha256(
            {key: metadata[key] for key in EXTRACTION_FINGERPRINT_KEYS}
        )
    except KeyError as exc:  # pragma: no cover - exact fields guard above
        raise ValueError(f"{context} lacks extraction fingerprint input") from exc
    if metadata.get("extraction_fingerprint_sha256") != expected_fingerprint:
        raise ValueError(f"{context} extraction fingerprint differs")
    progress_chain = _recompute_progress_chain(
        values,
        shard_start=start,
        shard_end=end,
        batch_size=FORMAL_BATCH_SIZE,
        extraction_fingerprint_sha256=expected_fingerprint,
    )
    if metadata.get("completed_progress_chain_sha256") != progress_chain:
        raise ValueError(f"{context} progress chain differs")

    if artifact is not None and (
        artifact.get("path") != str(array_path)
        or artifact.get("shard_start") != start
        or artifact.get("shard_end") != end
        or artifact.get("embedding_array_sha256") != array_sha256
        or artifact.get("metadata_path") != str(sidecars["metadata"])
        or artifact.get("metadata_file_sha256") != metadata_sha256
        or artifact.get("image_id_index_path") != str(sidecars["index"])
        or artifact.get("image_id_index_file_sha256") != index_sha256
        or artifact.get("extraction_fingerprint_sha256") != expected_fingerprint
    ):
        raise ValueError(f"{context} differs from merged part provenance")

    hashes = {
        array_path: array_sha256,
        sidecars["metadata"]: metadata_sha256,
        sidecars["index"]: index_sha256,
    }
    scan_values: list[Any] = [metadata, *index_rows]
    summary = {
        "run_id": run_id,
        "run_kind": run_kind,
        "start": start,
        "end": end,
        "records": end - start,
        "array_sha256": array_sha256,
        "metadata_sha256": metadata_sha256,
        "index_sha256": index_sha256,
        "progress_chain_sha256": progress_chain,
        "failed_records": 0,
        "array_equals_merged_slice": True,
    }
    return summary, values, hashes, scan_values


def _stable_hash_regular_file(
    path: Path, context: str
) -> tuple[str, int, tuple[int, int, int, int, int]]:
    resolved = path.expanduser().resolve(strict=False)
    before = os.stat(resolved, follow_symlinks=False)
    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f"{context} is not a regular file: {resolved}")
    digest = hashlib.sha256()
    with resolved.open("rb") as handle:
        while True:
            chunk = handle.read(4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    after = os.stat(resolved, follow_symlinks=False)
    identity = lambda value: (
        int(value.st_dev),
        int(value.st_ino),
        int(value.st_size),
        int(value.st_mtime_ns),
        int(value.st_ctime_ns),
    )
    if identity(before) != identity(after):
        raise RuntimeError(f"{context} changed while hashing: {resolved}")
    return digest.hexdigest(), int(after.st_size), identity(after)


def _assert_file_identity(
    path: Path, expected: tuple[int, int, int, int, int], context: str
) -> None:
    observed = os.stat(path, follow_symlinks=False)
    identity = (
        int(observed.st_dev),
        int(observed.st_ino),
        int(observed.st_size),
        int(observed.st_mtime_ns),
        int(observed.st_ctime_ns),
    )
    if not stat.S_ISREG(observed.st_mode) or identity != expected:
        raise RuntimeError(f"{context} changed before audit commit: {path}")


def _validate_model_bundle_live(
    contract: Mapping[str, Any],
) -> tuple[dict[str, Any], list[tuple[Path, tuple[int, int, int, int, int]]]]:
    model = contract["model"]
    if not isinstance(model, Mapping):
        raise ValueError("formal contract model section differs")
    model_root = Path(str(model["path"])).expanduser().resolve(strict=False)
    manifest = model.get("bundle_manifest")
    if not isinstance(manifest, list) or not manifest:
        raise ValueError("formal contract model bundle is empty")
    identities: list[tuple[Path, tuple[int, int, int, int, int]]] = []
    total_size = 0
    for row in manifest:
        if not isinstance(row, Mapping) or set(row) != {
            "relative_path",
            "size_bytes",
            "sha256",
        }:
            raise ValueError("formal contract model bundle row differs")
        relative = Path(str(row["relative_path"]))
        candidate = (model_root / relative).resolve(strict=False)
        try:
            candidate.relative_to(model_root)
        except ValueError as exc:
            raise ValueError("formal contract model bundle path escapes model root") from exc
        digest, size, identity = _stable_hash_regular_file(
            candidate, f"model bundle file {relative}"
        )
        if digest != row["sha256"] or size != row["size_bytes"]:
            raise ValueError(f"live model bundle file differs: {relative}")
        total_size += size
        identities.append((candidate, identity))
    return (
        {
            "files_verified": len(manifest),
            "total_size_bytes": total_size,
            "bundle_sha256": canonical_sha256(manifest),
            "live_file_hashes_verified": True,
        },
        identities,
    )


def _validate_formal_embedding_runs(
    *,
    contract_path: Path,
    contract: Mapping[str, Any],
    records: Sequence[Mapping[str, Any]],
    merged_values: np.ndarray,
    merged_metadata: Mapping[str, Any],
    embedding_path: Path,
    dimension: int,
) -> tuple[
    dict[str, Any],
    dict[str, Any],
    dict[Path, str],
    list[Any],
    list[tuple[Path, tuple[int, int, int, int, int]]],
]:
    _exact_fields(merged_metadata, QWEN_MERGED_METADATA_FIELDS, "merged metadata")
    _assert_clean_embedding_bundle(embedding_path, "merged embedding store")
    contract_sha256 = hashlib.sha256(_stable_file_bytes(contract_path)).hexdigest()
    if contract_sha256 != FORMAL_CONTRACT_SHA256:
        raise ValueError("formal extraction contract SHA-256 differs")
    outputs = contract.get("outputs")
    if not isinstance(outputs, Mapping):
        raise ValueError("formal contract has no outputs")
    raw_parts = outputs.get("parts")
    artifacts = merged_metadata.get("part_artifacts")
    if (
        not isinstance(raw_parts, list)
        or len(raw_parts) != FORMAL_SHARD_COUNT
        or not isinstance(artifacts, list)
        or len(artifacts) != FORMAL_SHARD_COUNT
    ):
        raise ValueError("formal embedding store does not contain nine shards")
    summaries: list[dict[str, Any]] = []
    live_hashes: dict[Path, str] = {}
    scan_values: list[Any] = [contract, merged_metadata]
    first_shard_prefix: np.ndarray | None = None
    for index, (entry, artifact) in enumerate(zip(raw_parts, artifacts)):
        if not isinstance(entry, Mapping) or not isinstance(artifact, Mapping):
            raise ValueError("formal shard entry differs")
        expected_start = index * FORMAL_SHARD_SIZE
        expected_end = min(expected_start + FORMAL_SHARD_SIZE, len(records))
        if (
            entry.get("run_id") != f"shard-{index:03d}"
            or entry.get("shard_index") != index
            or entry.get("start") != expected_start
            or entry.get("end") != expected_end
        ):
            raise ValueError(f"formal shard {index} bounds differ")
        summary, values, hashes, run_scan_values = _validate_live_embedding_run(
            entry=entry,
            artifact=artifact,
            run_kind="formal_shard",
            records=records,
            merged_values=merged_values,
            merged_metadata=merged_metadata,
            contract_path=contract_path,
            contract_sha256=contract_sha256,
            dimension=dimension,
        )
        if index == 0:
            first_shard_prefix = np.asarray(values[:FORMAL_SMOKE_END]).copy()
        summaries.append(summary)
        live_hashes.update(hashes)
        scan_values.extend(run_scan_values)

    smoke = outputs.get("smoke")
    if not isinstance(smoke, Mapping):
        raise ValueError("formal contract has no qualification smoke")
    smoke_summary, smoke_values, smoke_hashes, smoke_scan_values = (
        _validate_live_embedding_run(
            entry=smoke,
            artifact=None,
            run_kind="qualification_smoke",
            records=records,
            merged_values=merged_values,
            merged_metadata=merged_metadata,
            contract_path=contract_path,
            contract_sha256=contract_sha256,
            dimension=dimension,
        )
    )
    if (
        smoke.get("start") != FORMAL_SMOKE_START
        or smoke.get("end") != FORMAL_SMOKE_END
        or smoke.get("qualification_only") is not True
        or smoke.get("merge_input") is not False
        or first_shard_prefix is None
        or not np.array_equal(smoke_values, first_shard_prefix)
    ):
        raise ValueError("qualification smoke differs from shard-000 prefix")
    smoke_summary["array_equals_shard_000_prefix"] = True
    live_hashes.update(smoke_hashes)
    scan_values.extend(smoke_scan_values)

    model_summary, model_identities = _validate_model_bundle_live(contract)
    support_hashes: dict[str, str] = {}
    for section, key in (
        (contract["manifest_qa"], "manifest_qa"),
        (contract["shard_plan"], "shard_plan"),
        (contract["extractor"], "extractor"),
    ):
        path = Path(str(section["path"])).expanduser().resolve(strict=False)
        support_payload = _stable_file_bytes(path)
        digest = hashlib.sha256(support_payload).hexdigest()
        if digest != section["sha256"]:
            raise ValueError(f"formal contract {key} live hash differs")
        if key in {"manifest_qa", "shard_plan"}:
            scan_values.append(_json_object(support_payload, path))
        support_hashes[f"{key}_sha256"] = digest
        live_hashes[path] = digest
    runtime = contract["runtime"]
    python_section = runtime["python_executable"]
    python_path = Path(str(python_section["resolved_path"])).expanduser().resolve(
        strict=False
    )
    python_sha256 = sha256_file(python_path)
    if python_sha256 != python_section["sha256"]:
        raise ValueError("formal contract Python live hash differs")
    support_hashes["python_executable_sha256"] = python_sha256
    live_hashes[python_path] = python_sha256
    live_hashes[contract_path] = contract_sha256
    merged_paths = embedding_store_paths(embedding_path)
    live_hashes[embedding_path] = _required_sha256(
        merged_metadata, "embedding_array_sha256"
    )
    live_hashes[merged_paths["metadata"]] = sha256_file(merged_paths["metadata"])
    live_hashes[merged_paths["index"]] = _required_sha256(
        merged_metadata, "image_id_index_file_sha256"
    )
    return (
        {
            "status": "complete",
            "contract_id": FORMAL_CONTRACT_ID,
            "contract_sha256": contract_sha256,
            "formal_shards": summaries,
            "formal_shard_count": len(summaries),
            "merged_slices_equal_live_shards": True,
            "part_artifacts_sha256": merged_metadata["part_artifacts_sha256"],
            "merge_fingerprint_sha256": merged_metadata[
                "merge_fingerprint_sha256"
            ],
            **support_hashes,
            "model_bundle": model_summary,
        },
        smoke_summary,
        live_hashes,
        scan_values,
        model_identities,
    )


def _expected_prototype_rows(
    records: Sequence[Mapping[str, Any]],
    embeddings: np.ndarray,
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, Any],
]:
    image_ids = [_required_text(record, "image_id") for record in records]
    record_index = {image_id: index for index, image_id in enumerate(image_ids)}
    groups = _group_records(records)
    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (_required_text(item[1][0], "dataset_id"), item[0]),
    )
    group_rows: list[dict[str, Any]] = []
    train_rows: list[dict[str, Any]] = []
    medoid_rows: list[dict[str, Any]] = []
    fodb_top_gaps: list[float] = []
    for prototype_index, (group_id, raw_members) in enumerate(ordered_groups):
        members = sorted(raw_members, key=lambda row: _required_text(row, "image_id"))
        dataset_id = _required_text(members[0], "dataset_id")
        split = _required_text(members[0], "split")
        indices = [record_index[_required_text(member, "image_id")] for member in members]
        member_values = np.asarray(embeddings[indices], dtype=np.float32)
        if len(members) == 1:
            prototype = member_values[0].copy()
            method = "singleton_copy"
            similarities = np.asarray([1.0], dtype=np.float32)
        else:
            if dataset_id != "fodb":
                raise ValueError(f"non-FODB group has multiple views: {group_id}")
            mean = np.mean(member_values.astype(np.float64), axis=0)
            norm = float(np.linalg.norm(mean))
            if not np.isfinite(norm) or norm <= 1e-12:
                raise ValueError(f"semantic group has invalid mean: {group_id}")
            prototype = (mean / norm).astype(np.float32)
            method = "l2_normalized_unweighted_view_mean"
            similarities = member_values @ prototype
        medoid_offset = min(
            range(len(members)),
            key=lambda offset: (
                -float(similarities[offset]),
                _required_text(members[offset], "image_id"),
            ),
        )
        medoid_id = _required_text(members[medoid_offset], "image_id")
        medoid_similarity = float(similarities[medoid_offset])
        if dataset_id == "fodb":
            ordered_similarities = sorted(
                (float(value) for value in similarities), reverse=True
            )
            fodb_top_gaps.append(ordered_similarities[0] - ordered_similarities[1])
        row = {
            "schema_version": "semantic_group_prototype_index_v1",
            "prototype_index": prototype_index,
            "semantic_group_id": group_id,
            "dataset_id": dataset_id,
            "split": split,
            "eligible_for_center_fit": split == "train",
            "member_count": len(members),
            "fit_weight_sum": float(sum(_fit_weight(member) for member in members)),
            "prototype_method": method,
            "medoid_image_id": medoid_id,
            "medoid_cosine_similarity": medoid_similarity,
            "_expected_prototype": prototype,
        }
        group_rows.append(row)
        if row["eligible_for_center_fit"]:
            train_rows.append({key: value for key, value in row.items() if not key.startswith("_")})
        if dataset_id == "fodb":
            for offset, member in enumerate(members):
                image_id = _required_text(member, "image_id")
                selected = image_id == medoid_id
                medoid_rows.append(
                    {
                        "schema_version": "fodb_embedding_medoid_overlay_v1",
                        "image_id": image_id,
                        "image_path": _required_text(member, "image_path"),
                        "dataset_id": "fodb",
                        "semantic_group_id": group_id,
                        "split": split,
                        "fit_weight": _fit_weight(member),
                        "camera_device_id": member.get("camera_device_id"),
                        "scene_id": member.get("scene_id"),
                        "lineage_manifest_sha256": _required_sha256(
                            member, "lineage_manifest_sha256"
                        ),
                        "generation_medoid_id": medoid_id,
                        "is_generation_medoid": selected,
                        "eligible_for_generation": selected,
                        "eligible_for_generation_candidate_pool": True,
                        "generation_selection_status": (
                            "selected_embedding_medoid"
                            if selected
                            else "candidate_not_selected_by_embedding_medoid"
                        ),
                        "prototype_cosine_similarity": float(similarities[offset]),
                        "medoid_cosine_similarity": medoid_similarity,
                        "prototype_index": prototype_index,
                    }
                )
    selected_devices = Counter(
        _required_text(row, "camera_device_id")
        for row in medoid_rows
        if row["is_generation_medoid"]
    )
    all_devices = sorted(
        {_required_text(row, "camera_device_id") for row in medoid_rows}
    )
    diagnostics = {
        "exact_top_medoid_ties": sum(gap == 0.0 for gap in fodb_top_gaps),
        "near_top_medoid_ties_at_1e_7": sum(
            0.0 <= gap <= 1e-7 for gap in fodb_top_gaps
        ),
        "minimum_top_medoid_gap": min(fodb_top_gaps),
        "selected_medoid_device_histogram": {
            device: selected_devices.get(device, 0) for device in all_devices
        },
    }
    return group_rows, train_rows, medoid_rows, diagnostics


def build_post_embedding_audit(
    prior_audit_path: Path,
    contract_path: Path,
    embedding_manifest_path: Path,
    embedding_path: Path,
    prototype_path: Path,
    group_index_path: Path,
    train_index_path: Path,
    medoid_overlay_path: Path,
    prototype_report_path: Path,
    output_path: Path,
    *,
    expected_records_by_dataset: Mapping[str, int] = FULL_EMBEDDING_RECORDS,
    expected_groups_by_dataset: Mapping[str, int] = FULL_SEMANTIC_GROUPS,
    expected_fodb_group_sizes: Mapping[int, int] = FULL_FODB_GROUP_SIZES,
    expected_fodb_device_count: int = FULL_FODB_DEVICE_COUNT,
    expected_dimension: int = FORMAL_EMBEDDING_DIMENSION,
    expected_train_prototypes: int = FULL_TRAIN_PROTOTYPES,
    allow_uncontracted_diagnostic: bool = False,
) -> dict[str, Any]:
    logical_output = output_path.expanduser()
    if os.path.lexists(logical_output):
        raise FileExistsError(
            f"post-embedding audit output already exists: {logical_output}"
        )
    paths = [
        prior_audit_path,
        contract_path,
        embedding_manifest_path,
        embedding_path,
        prototype_path,
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        prototype_report_path,
        output_path,
    ]
    _validate_distinct_paths(paths, "post-embedding audit input/output")
    resolved = [path.expanduser().resolve(strict=False) for path in paths]
    (
        prior_audit_path,
        contract_path,
        embedding_manifest_path,
        embedding_path,
        prototype_path,
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        prototype_report_path,
        output_path,
    ) = resolved
    if os.path.lexists(output_path):
        raise FileExistsError(f"post-embedding audit output already exists: {output_path}")
    contract_preview = _json_object(_stable_file_bytes(contract_path), contract_path)
    qwen_lock_targets = [embedding_path]
    preview_outputs = contract_preview.get("outputs")
    if isinstance(preview_outputs, Mapping):
        raw_parts = preview_outputs.get("parts")
        smoke = preview_outputs.get("smoke")
        if isinstance(raw_parts, list):
            qwen_lock_targets.extend(
                Path(str(entry["array_path"])).expanduser().resolve(strict=False)
                for entry in raw_parts
                if isinstance(entry, Mapping) and "array_path" in entry
            )
        if isinstance(smoke, Mapping) and "array_path" in smoke:
            qwen_lock_targets.append(
                Path(str(smoke["array_path"])).expanduser().resolve(strict=False)
            )
    elif not allow_uncontracted_diagnostic:
        raise ValueError("formal extraction contract has no outputs")
    lock_targets = [
        output_path,
        contract_path,
        embedding_manifest_path,
        prototype_path,
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        prototype_report_path,
    ]
    with _hold_bundle_locks(lock_targets):
        with _hold_qwen_bundle_locks(qwen_lock_targets):
            return _build_post_embedding_audit_locked(
                prior_audit_path,
                contract_path,
                embedding_manifest_path,
                embedding_path,
                prototype_path,
                group_index_path,
                train_index_path,
                medoid_overlay_path,
                prototype_report_path,
                output_path,
                expected_records_by_dataset=expected_records_by_dataset,
                expected_groups_by_dataset=expected_groups_by_dataset,
                expected_fodb_group_sizes=expected_fodb_group_sizes,
                expected_fodb_device_count=expected_fodb_device_count,
                expected_dimension=expected_dimension,
                expected_train_prototypes=expected_train_prototypes,
                allow_uncontracted_diagnostic=allow_uncontracted_diagnostic,
            )


def _build_post_embedding_audit_locked(
    prior_audit_path: Path,
    contract_path: Path,
    embedding_manifest_path: Path,
    embedding_path: Path,
    prototype_path: Path,
    group_index_path: Path,
    train_index_path: Path,
    medoid_overlay_path: Path,
    prototype_report_path: Path,
    output_path: Path,
    **policy: Any,
) -> dict[str, Any]:
    bundle = prototype_bundle_paths(
        prototype_path,
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        prototype_report_path,
    )
    final_bundle_keys = {
        "prototype",
        "metadata",
        "group_index",
        "train_index",
        "medoid_overlay",
        "report",
    }
    for key in final_bundle_keys:
        _assert_regular_file(bundle[key], f"prototype bundle {key}")
    working = [path for key, path in bundle.items() if key not in final_bundle_keys]
    working.extend(
        path.with_suffix(path.suffix + ".tmp") for path in list(bundle.values())
    )
    present_working = [path for path in working if os.path.lexists(path)]
    if present_working:
        raise ValueError(
            "prototype bundle retains partial/staging/commit/tmp artifacts: "
            + ", ".join(str(path) for path in present_working)
        )
    manifest_payload = _stable_file_bytes(embedding_manifest_path)
    manifest_sha256 = hashlib.sha256(manifest_payload).hexdigest()
    records = _jsonl_from_bytes(manifest_payload, embedding_manifest_path)
    if not records:
        raise ValueError("embedding manifest is empty")
    if any(set(record) != FORMAL_MANIFEST_FIELDS for record in records):
        raise ValueError("embedding manifest fields differ")
    _validate_embedding_manifest_records(records)
    if records != sorted(records, key=embedding_order_key):
        raise ValueError("embedding manifest is not in canonical order")
    record_counts = Counter(_required_text(row, "dataset_id") for row in records)
    if dict(record_counts) != dict(policy["expected_records_by_dataset"]):
        raise ValueError("embedding record counts differ")
    groups = _group_records(records)
    group_counts = Counter(_required_text(rows[0], "dataset_id") for rows in groups.values())
    if dict(group_counts) != dict(policy["expected_groups_by_dataset"]):
        raise ValueError("semantic group counts differ")
    fodb_sizes = Counter(
        len(rows)
        for rows in groups.values()
        if _required_text(rows[0], "dataset_id") == "fodb"
    )
    if dict(fodb_sizes) != dict(policy["expected_fodb_group_sizes"]):
        raise ValueError("FODB group-size distribution differs")
    device_ids = {
        _required_text(row, "camera_device_id")
        for rows in groups.values()
        if _required_text(rows[0], "dataset_id") == "fodb"
        for row in rows
    }
    if len(device_ids) != policy["expected_fodb_device_count"]:
        raise ValueError("FODB camera-device count differs")
    prior_payload = _stable_file_bytes(prior_audit_path)
    prior = _json_object(prior_payload, prior_audit_path)
    _validate_prior_audit(
        prior,
        manifest_path=embedding_manifest_path,
        manifest_sha256=manifest_sha256,
        record_count=len(records),
        records_by_dataset=dict(record_counts),
        group_count=len(groups),
        groups_by_dataset=dict(group_counts),
    )
    embeddings, qwen_metadata, merged_index_rows, input_hashes = _load_embedding_store(
        embedding_path,
        embedding_manifest_path,
        records,
        manifest_sha256=manifest_sha256,
        expected_dimension=policy["expected_dimension"],
        allow_uncontracted_diagnostic=policy["allow_uncontracted_diagnostic"],
    )
    contract_payload = _stable_file_bytes(contract_path)
    contract = _json_object(contract_payload, contract_path)
    contract_sha256 = hashlib.sha256(contract_payload).hexdigest()
    if (
        Path(str(qwen_metadata.get("extraction_contract_path") or ""))
        .expanduser()
        .resolve(strict=False)
        != contract_path
        or qwen_metadata.get("extraction_contract_sha256") != contract_sha256
    ):
        raise ValueError("explicit extraction contract differs from merged metadata")
    if policy["allow_uncontracted_diagnostic"]:
        formal_run_gate = {
            "status": "diagnostic_not_formally_verified",
            "formal_shard_count": 0,
            "merged_slices_equal_live_shards": False,
        }
        smoke_gate = {
            "status": "diagnostic_not_formally_verified",
            "array_equals_shard_000_prefix": False,
        }
        live_embedding_hashes: dict[Path, str] = {}
        embedding_scan_values: list[Any] = [contract, qwen_metadata, *merged_index_rows]
        model_identities: list[
            tuple[Path, tuple[int, int, int, int, int]]
        ] = []
    else:
        (
            formal_run_gate,
            smoke_gate,
            live_embedding_hashes,
            embedding_scan_values,
            model_identities,
        ) = _validate_formal_embedding_runs(
            contract_path=contract_path,
            contract=contract,
            records=records,
            merged_values=embeddings,
            merged_metadata=qwen_metadata,
            embedding_path=embedding_path,
            dimension=policy["expected_dimension"],
        )
        embedding_scan_values.extend(merged_index_rows)
    payload_by_name = {
        "prototype": _stable_file_bytes(bundle["prototype"]),
        "metadata": _stable_file_bytes(bundle["metadata"]),
        "group_index": _stable_file_bytes(bundle["group_index"]),
        "train_index": _stable_file_bytes(bundle["train_index"]),
        "medoid_overlay": _stable_file_bytes(bundle["medoid_overlay"]),
        "report": _stable_file_bytes(bundle["report"]),
    }
    metadata = _json_object(payload_by_name["metadata"], bundle["metadata"])
    report = _json_object(payload_by_name["report"], bundle["report"])
    _exact_fields(metadata, PROTOTYPE_METADATA_FIELDS, "prototype metadata")
    _exact_fields(report, PROTOTYPE_REPORT_FIELDS, "prototype report")
    group_rows = _jsonl_from_bytes(payload_by_name["group_index"], bundle["group_index"])
    train_rows = _jsonl_from_bytes(payload_by_name["train_index"], bundle["train_index"])
    medoid_rows = _jsonl_from_bytes(payload_by_name["medoid_overlay"], bundle["medoid_overlay"])
    if any(set(row) != GROUP_INDEX_FIELDS for row in group_rows + train_rows):
        raise ValueError("prototype group/train index fields differ")
    if any(set(row) != MEDOID_OVERLAY_FIELDS for row in medoid_rows):
        raise ValueError("FODB medoid overlay fields differ")
    prototypes = np.load(io.BytesIO(payload_by_name["prototype"]), allow_pickle=False)
    expected_groups = sum(policy["expected_groups_by_dataset"].values())
    if prototypes.shape != (expected_groups, policy["expected_dimension"]):
        raise ValueError("prototype array shape differs")
    if prototypes.dtype != np.float32:
        raise ValueError("prototype array dtype differs")
    for start in range(0, len(prototypes), 1024):
        chunk = np.asarray(prototypes[start : start + 1024])
        if not np.isfinite(chunk).all() or not np.allclose(
            np.linalg.norm(chunk, axis=1), 1.0, rtol=1e-5, atol=1e-6
        ):
            raise ValueError("prototype array contains non-finite or non-unit rows")
    (
        expected_group_rows,
        expected_train_rows,
        expected_medoid_rows,
        medoid_diagnostics,
    ) = _expected_prototype_rows(records, embeddings)
    for index, expected in enumerate(expected_group_rows):
        expected_vector = expected.pop("_expected_prototype")
        if not np.array_equal(prototypes[index], expected_vector):
            raise ValueError(f"prototype row differs from recomputation: {index}")
    if group_rows != expected_group_rows:
        raise ValueError("prototype group index differs from independent recomputation")
    if train_rows != expected_train_rows:
        raise ValueError("prototype train index differs from independent recomputation")
    if medoid_rows != expected_medoid_rows:
        raise ValueError("FODB medoid overlay differs from independent recomputation")
    if len(train_rows) != policy["expected_train_prototypes"]:
        raise ValueError("train-only prototype count differs")
    group_split_counts = Counter(_required_text(row, "split") for row in group_rows)
    if (
        not policy["allow_uncontracted_diagnostic"]
        and dict(group_split_counts) != FULL_GROUPS_BY_SPLIT
    ):
        raise ValueError("semantic-group split counts differ")
    output_hashes = {
        "prototype_sha256": hashlib.sha256(payload_by_name["prototype"]).hexdigest(),
        "group_index_sha256": hashlib.sha256(payload_by_name["group_index"]).hexdigest(),
        "train_index_sha256": hashlib.sha256(payload_by_name["train_index"]).hexdigest(),
        "medoid_overlay_sha256": hashlib.sha256(payload_by_name["medoid_overlay"]).hexdigest(),
    }
    metadata_sha256 = hashlib.sha256(payload_by_name["metadata"]).hexdigest()
    report_sha256 = hashlib.sha256(payload_by_name["report"]).hexdigest()
    expected_metadata = {
        "schema_version": PROTOTYPE_STORE_SCHEMA,
        "prototype_path": str(prototype_path),
        "prototype_count": expected_groups,
        "embedding_dimension": policy["expected_dimension"],
        "storage_dtype": "float32",
        "normalized": True,
        "group_index_path": str(group_index_path),
        "group_index_canonical_sha256": canonical_sha256(group_rows),
        "train_index_path": str(train_index_path),
        "medoid_overlay_path": str(medoid_overlay_path),
        "embedding_manifest_path": str(embedding_manifest_path),
        "lineage_manifest_sha256": _required_sha256(records[0], "lineage_manifest_sha256"),
        "embedding_store_path": str(embedding_path),
        **input_hashes,
        **output_hashes,
        "qwen_store_kind": qwen_metadata["store_kind"],
        "qwen_source_store_kind": qwen_metadata["source_store_kind"],
        "qwen_merge_fingerprint_sha256": qwen_metadata["merge_fingerprint_sha256"],
        "qwen_model_bundle_sha256": qwen_metadata["model_bundle_sha256"],
        "qwen_geometry_policy": qwen_metadata["geometry_policy"],
        "qwen_extraction_contract_id": qwen_metadata["extraction_contract_id"],
        "qwen_extraction_contract_path": qwen_metadata["extraction_contract_path"],
        "qwen_extraction_contract_sha256": qwen_metadata["extraction_contract_sha256"],
        "qwen_merge_contract_sha256": qwen_metadata.get("merge_contract_sha256"),
        "qwen_merge_contract_run_id": qwen_metadata.get("merge_contract_run_id"),
        "dataset_balance_applied": False,
        "center_fit_policy": {
            "required_split": "train",
            "input_index": str(train_index_path),
            "prototype_index_field": "prototype_index",
            "prototype_index_space": "global_prototype_store",
            "prototype_weight": "one_per_semantic_group",
            "cluster_count_selected": False,
        },
    }
    if metadata != expected_metadata:
        raise ValueError("prototype metadata differs from independently verified inputs")
    expected_report = {
        "schema_version": "semantic_group_prototype_report_v1",
        "status": "complete",
        "embedding_records": len(records),
        "embedding_records_by_dataset": dict(sorted(record_counts.items())),
        "semantic_groups": expected_groups,
        "semantic_groups_by_dataset": dict(sorted(group_counts.items())),
        "fodb_scene_size_distribution": {
            str(size): count for size, count in sorted(fodb_sizes.items())
        },
        "fodb_camera_devices": len(device_ids),
        "fodb_medoid_candidates": len(medoid_rows),
        "fodb_medoids_selected": sum(row["is_generation_medoid"] for row in medoid_rows),
        "train_center_fit_prototypes": len(train_rows),
        "semantic_groups_crossing_splits": 0,
        "semantic_group_fit_weight_sum_errors": 0,
        "dataset_balance_applied": False,
        "cluster_count_selected": False,
        "prototype_metadata_path": str(bundle["metadata"]),
        "prototype_metadata_sha256": metadata_sha256,
        **input_hashes,
        **output_hashes,
    }
    if report != expected_report:
        raise ValueError("prototype report differs from independently verified inputs")
    development_values: list[Any] = [
        *records,
        *embedding_scan_values,
        metadata,
        report,
        *group_rows,
        *train_rows,
        *medoid_rows,
    ]
    formation_fields = _forbidden_label_reference_count(development_values)
    if formation_fields:
        raise ValueError(
            "formal embedding/prototype artifacts contain formation-label references"
        )
    model_text_fields = sum(
        text.casefold() in FORBIDDEN_MODEL_TEXT_FIELDS
        for value in development_values
        for _, text in _iter_nested_strings(value)
    )
    if model_text_fields:
        raise ValueError(
            "formal embedding/prototype artifacts contain prompt/caption input fields"
        )
    vision_references = _vision_reference_count(development_values)
    if vision_references:
        raise ValueError("formal embedding/prototype artifacts reference VISION")
    instruction = str(qwen_metadata["instruction"])
    instruction_tokens = set(re.split(r"[^a-z0-9_]+", instruction.casefold()))
    forbidden_instruction_tokens = sorted(
        instruction_tokens
        & {
            "dataset_id",
            "device",
            "device_id",
            "fivek",
            "fodb",
            "isp",
            "raise",
            "source_format",
            "split",
        }
    )
    if forbidden_instruction_tokens or (
        not policy["allow_uncontracted_diagnostic"] and instruction != FORMAL_INSTRUCTION
    ):
        raise ValueError("embedding instruction contains shortcut metadata or differs")
    builder_path = Path(__file__).resolve()
    builder_sha256 = sha256_file(builder_path)
    selected_medoids = sum(row["is_generation_medoid"] for row in medoid_rows)
    device_histogram = medoid_diagnostics["selected_medoid_device_histogram"]
    selected_device_counts = list(device_histogram.values())
    zero_selected_devices = [
        device for device, count in device_histogram.items() if count == 0
    ]
    formal = not policy["allow_uncontracted_diagnostic"]
    audit = {
        "schema_version": SCHEMA_VERSION if formal else DIAGNOSTIC_SCHEMA_VERSION,
        "audit_id": (
            "formation-history-post-embedding-shortcut-audit-v1"
            if formal
            else "formation-history-post-embedding-shortcut-audit-diagnostic-v1"
        ),
        "status": (
            "complete_post_embedding_integrity_audit"
            if formal
            else "diagnostic_only_not_formally_authoritative"
        ),
        "pre_generation_authorized": False,
        "inputs": {
            "prior_audit_path": str(prior_audit_path),
            "prior_audit_sha256": hashlib.sha256(prior_payload).hexdigest(),
            "extraction_contract_path": str(contract_path),
            "extraction_contract_sha256": contract_sha256,
            "embedding_manifest_path": str(embedding_manifest_path),
            "embedding_manifest_sha256": manifest_sha256,
            "embedding_store_path": str(embedding_path),
            **input_hashes,
            "prototype_path": str(prototype_path),
            "prototype_metadata_path": str(bundle["metadata"]),
            "prototype_metadata_sha256": metadata_sha256,
            "prototype_report_path": str(prototype_report_path),
            "prototype_report_sha256": report_sha256,
            **output_hashes,
            "audit_tool_path": str(builder_path),
            "audit_tool_sha256": builder_sha256,
        },
        "formal_contract_gate": {
            **formal_run_gate,
            "formal_contract_bound": formal,
            "instruction_sha256": hashlib.sha256(
                instruction.encode("utf-8")
            ).hexdigest(),
            "instruction_has_dataset_device_isp_or_split_tokens": False,
            "geometry_policy": qwen_metadata["geometry_policy"],
            "geometry_policy_version": qwen_metadata["geometry_policy_version"],
            "views_per_record": qwen_metadata["geometry_views_per_record"],
            "view_aggregation": qwen_metadata["view_aggregation"],
            "strict_image_preprocess_guard": qwen_metadata[
                "strict_image_preprocess_guard"
            ],
        },
        "qualification_smoke_gate": smoke_gate,
        "embedding_store_gate": {
            "status": "complete",
            "records": len(records),
            "records_by_dataset": dict(sorted(record_counts.items())),
            "shape": [len(records), policy["expected_dimension"]],
            "storage_dtype": "float32",
            "finite": True,
            "unit_normalized": True,
            "formal_contract_bound": not policy["allow_uncontracted_diagnostic"],
            "geometry_policy": qwen_metadata["geometry_policy"],
            "failed_records": 0,
            "array_sha256": input_hashes["embedding_sha256"],
            "metadata_sha256": input_hashes["embedding_metadata_sha256"],
            "index_sha256": input_hashes["embedding_index_sha256"],
            "image_ids_unique_and_manifest_ordered": True,
            "no_partial_progress_error_commit_staging_or_tmp": True,
        },
        "prototype_store_gate": {
            "status": "complete",
            "semantic_groups": expected_groups,
            "semantic_groups_by_dataset": dict(sorted(group_counts.items())),
            "shape": [expected_groups, policy["expected_dimension"]],
            "storage_dtype": "float32",
            "finite": True,
            "unit_normalized": True,
            "recomputed_from_merged_embeddings": True,
            "train_only_center_fit_prototypes": len(train_rows),
            "dataset_balance_applied": False,
            "cluster_count_selected": False,
            "prototype_sha256": output_hashes["prototype_sha256"],
            "metadata_sha256": metadata_sha256,
            "group_index_sha256": output_hashes["group_index_sha256"],
            "train_index_sha256": output_hashes["train_index_sha256"],
            "medoid_overlay_sha256": output_hashes["medoid_overlay_sha256"],
            "report_sha256": report_sha256,
            "no_partial_commit_staging_or_tmp": True,
        },
        "semantic_group_gate": {
            "status": "complete",
            "groups_by_dataset": dict(sorted(group_counts.items())),
            "groups_by_split": dict(sorted(group_split_counts.items())),
            "ordered_by_dataset_and_semantic_group": True,
            "prototype_indices_contiguous": True,
            "train_index_is_strict_ordered_subset": True,
            "raise_and_fivek_singleton_copy_verified": True,
            "fodb_float64_mean_then_l2_normalize_verified": True,
            "semantic_groups_crossing_splits": 0,
            "semantic_group_fit_weight_sum_errors": 0,
        },
        "fodb_medoid_gate": {
            "status": "complete",
            "candidate_views": len(medoid_rows),
            "scene_groups": group_counts.get("fodb", 0),
            "selected_medoids": selected_medoids,
            "camera_devices": len(device_ids),
            "selection_rule": "nearest_view_to_l2_normalized_scene_embedding_prototype",
            "one_medoid_per_scene": selected_medoids == group_counts.get("fodb", 0),
            "lexical_tie_break_verified": True,
            **medoid_diagnostics,
        },
        "vision_external_holdout": {
            "status": "unseen_and_reserved",
            "development_references": vision_references,
            "prior_audit_structured_zero_reference_gate": True,
        },
        "formation_label_gate": {
            "status": "complete_no_label_or_prompt_fields",
            "formation_label_fields_present": formation_fields,
            "prompt_caption_or_model_text_fields_present": model_text_fields,
            "dataset_identity_in_instruction": False,
            "camera_or_device_metadata_forwarded_as_model_text": False,
            "declared_model_inputs": ["decoded_image_view", "constant_instruction"],
            "square_three_crop_geometry_verified": qwen_metadata["geometry_policy"]
            == FORMAL_GEOMETRY_POLICY,
        },
        "nuisance_diagnostics": {
            "visual_dataset_camera_isp_signal_eliminated": False,
            "selected_medoid_device_histogram": device_histogram,
            "selected_medoid_zero_count_devices": zero_selected_devices,
            "selected_medoid_min_per_device": min(selected_device_counts),
            "selected_medoid_max_per_device": max(selected_device_counts),
            "requires_downstream_device_quota_and_label_counterbalance": True,
            "remaining_risk": (
                "Pixels can still encode dataset, camera, ISP, white-balance, aspect-ratio, "
                "and content-distribution nuisance; downstream quotas and formation labels "
                "must be counterbalanced and audited."
            ),
        },
        "claim_scope": {
            "verified": (
                "Formal extraction-store, live shard/smoke, merged, prototype, group, "
                "and medoid integrity; no explicit formation-label or VISION development "
                "references in audited artifacts."
            ),
            "not_verified": (
                "Embedding invariance to dataset, camera, device, ISP, white balance, "
                "aspect ratio, or content distribution."
            ),
        },
        "downstream_gate": {
            "status": "pending_global_center_quota_label_and_generation_plan",
            "pre_generation_authorized": False,
            "embedding_vectors_verified": True,
            "fodb_embedding_medoids_verified": True,
            "semantic_prototypes_verified": True,
            "required_controls": [
                "Fit semantic centers on the frozen train-only prototype index.",
                "Freeze global cross-source quotas with camera/device/WB/aspect-ratio counterbalancing.",
                "Freeze formation labels and prompts without dataset, camera, device, ISP, or split text.",
                "Run a post-plan contingency and shortcut audit before batched generation.",
            ],
        },
    }
    bound_inputs = {
        prior_audit_path: hashlib.sha256(prior_payload).hexdigest(),
        embedding_manifest_path: manifest_sha256,
        embedding_path: input_hashes["embedding_sha256"],
        embedding_store_paths(embedding_path)["metadata"]: input_hashes[
            "embedding_metadata_sha256"
        ],
        embedding_store_paths(embedding_path)["index"]: input_hashes[
            "embedding_index_sha256"
        ],
        contract_path: qwen_metadata["extraction_contract_sha256"],
        bundle["prototype"]: output_hashes["prototype_sha256"],
        bundle["metadata"]: metadata_sha256,
        bundle["group_index"]: output_hashes["group_index_sha256"],
        bundle["train_index"]: output_hashes["train_index_sha256"],
        bundle["medoid_overlay"]: output_hashes["medoid_overlay_sha256"],
        bundle["report"]: report_sha256,
        builder_path: builder_sha256,
        **live_embedding_hashes,
    }
    for path, expected_sha256 in bound_inputs.items():
        _assert_regular_file(path, "post-embedding audit bound input")
        if sha256_file(path) != expected_sha256:
            raise RuntimeError(f"post-embedding audit input changed before commit: {path}")
    for path, identity in model_identities:
        _assert_file_identity(path, identity, "model bundle file")
    _assert_clean_embedding_bundle(embedding_path, "merged embedding store")
    if formal:
        for entry in contract["outputs"]["parts"]:
            _assert_clean_embedding_bundle(
                Path(str(entry["array_path"])).resolve(strict=False),
                f"embedding run {entry['run_id']}",
            )
        smoke_entry = contract["outputs"]["smoke"]
        _assert_clean_embedding_bundle(
            Path(str(smoke_entry["array_path"])).resolve(strict=False),
            "embedding run smoke-000",
        )
    if any(os.path.lexists(path) for path in working):
        raise RuntimeError("prototype bundle gained a partial/staging/commit/tmp artifact")
    if os.path.lexists(output_path):
        raise FileExistsError(f"post-embedding audit output appeared: {output_path}")
    _atomic_write_json_no_clobber(output_path, audit)
    return audit


def main() -> int:
    args = parse_args()
    report = build_post_embedding_audit(
        args.prior_audit,
        args.contract,
        args.embedding_manifest,
        args.embeddings,
        args.prototypes,
        args.group_index,
        args.train_index,
        args.medoid_overlay,
        args.prototype_report,
        args.output,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import fcntl
import hashlib
import io
import importlib.metadata
import importlib.util
import json
import math
import os
import platform
import stat
import sys
import tempfile
import time
from collections import Counter
from contextlib import ExitStack, contextmanager
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterator, NamedTuple, Sequence

import numpy as np


DEFAULT_INSTRUCTION = (
    "Represent this image for semantic distribution measurement of camera photographs, "
    "focusing on scene, subjects, activities, lighting, composition, texture, and "
    "photographic conditions."
)
DEFAULT_GEOMETRY_POLICY = "square_three_crop"
GEOMETRY_POLICY_VERSION = "qwen_square_input_geometry_v1"
GEOMETRY_VIEW_COUNTS = {
    "legacy_preserve_aspect": 1,
    "square_stretch": 1,
    "square_center_crop": 1,
    "square_three_crop": 3,
}
VIEW_AGGREGATION = "l2_normalized_mean_of_l2_normalized_views"
STRICT_IMAGE_PREPROCESS_GUARD = "require_pixel_values_and_image_grid_thw_v1"
BUNDLE_COMMIT_SCHEMA = "qwen3_vl_embedding_bundle_commit_v1"
MERGE_FINGERPRINT_SCHEMA = "qwen3_vl_embedding_merge_fingerprint_v2"
FILE_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")
BATCH_FALLBACK_POLICY = "reject_batch_failure_masked_by_single_success_v1"
PROGRESS_CHAIN_SCHEMA = "qwen3_vl_embedding_progress_chain_v1"
FORMAL_CONTRACT_SCHEMA = "qwen3_vl_formal_extraction_contract_v1"
FORMAL_CONTRACT_ID = "formation-history-qwen3vl2b-square-three-crop-b4-formal-v1"
FORMAL_MANIFEST_SCHEMA = "semantic_embedding_input_manifest_v1"
FORMAL_MANIFEST_QA_SCHEMA = "semantic_embedding_input_manifest_report_v1"
FORMAL_SHARD_PLAN_SCHEMA = "qwen_embedding_shard_plan_v1"
FORMAL_RECORD_COUNT = 16_673
FORMAL_RECORDS_BY_DATASET = {"raise": 7_822, "fivek": 5_000, "fodb": 3_851}
FORMAL_GROUPS_BY_DATASET = {"raise": 7_822, "fivek": 5_000, "fodb": 143}
FORMAL_FODB_GROUP_SIZES = {27: 136, 26: 5, 25: 1, 24: 1}
FORMAL_FODB_DEVICE_COUNT = 27
FORMAL_ALLOWED_SPLITS = frozenset({"train", "validation", "test"})
FORMAL_ORDER_NAMESPACE = "formation-history-qwen-embedding-order-v1"
FORMAL_ORDER_POLICY = "sha256(namespace_nul_image_id)_then_image_id_lexical"
FORMAL_MANIFEST_FIELDS = frozenset(
    {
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
)
FORMAL_SHARD_SIZE = 2_048
FORMAL_SHARD_COUNT = 9
FORMAL_PART_PREFIX = "qwen3vl2b"
FORMAL_SMOKE_START = 0
FORMAL_SMOKE_END = 12
CONTRACT_TOP_LEVEL_FIELDS = {
    "schema_version",
    "contract_id",
    "manifest",
    "manifest_qa",
    "shard_plan",
    "extractor",
    "model",
    "instruction",
    "inference",
    "geometry",
    "runtime",
    "outputs",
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


class PartSnapshot(NamedTuple):
    metadata: dict[str, Any]
    path: Path
    array_payload: bytes
    array_identity: tuple[int, int, int, int, int]
    metadata_path: Path
    metadata_payload: bytes
    metadata_identity: tuple[int, int, int, int, int]
    index_path: Path
    index_payload: bytes
    index_identity: tuple[int, int, int, int, int]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract resumable Qwen3-VL image embeddings or merge contiguous shards"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract = subparsers.add_parser("extract")
    extract.add_argument("--manifest", type=Path, required=True)
    extract.add_argument("--output", type=Path, required=True)
    extract.add_argument("--model-path", type=Path, required=True)
    extract.add_argument("--contract", type=Path)
    extract.add_argument("--run-id")
    extract.add_argument("--start", type=int, default=0)
    extract.add_argument("--end", type=int)
    extract.add_argument("--batch-size", type=int, default=4)
    extract.add_argument("--workers", type=int, default=8)
    extract.add_argument("--max-edge", type=int, default=512)
    extract.add_argument("--max-pixels", type=int, default=512 * 512)
    extract.add_argument(
        "--geometry-policy",
        choices=tuple(GEOMETRY_VIEW_COUNTS),
        default=DEFAULT_GEOMETRY_POLICY,
        help=(
            "Qwen input geometry. The default aggregates three fixed-size square crops, "
            "removing the direct aspect-ratio/token-grid shortcut while retaining the full "
            "long axis. legacy_preserve_aspect is diagnostic only."
        ),
    )
    extract.add_argument("--instruction", default=DEFAULT_INSTRUCTION)
    extract.add_argument("--dtype", choices=("bfloat16", "float16", "float32"), default="bfloat16")
    extract.add_argument("--attn-implementation", default="sdpa")
    extract.add_argument("--overwrite", action="store_true")

    merge = subparsers.add_parser("merge")
    merge.add_argument("--manifest", type=Path, required=True)
    merge.add_argument("--output", type=Path, required=True)
    merge.add_argument("--parts", type=Path, nargs="+", required=True)
    merge.add_argument("--contract", type=Path)
    merge.add_argument("--run-id")
    merge.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key!r}")
        value[key] = item
    return value


def _identity(value: os.stat_result) -> tuple[int, int, int, int, int]:
    return tuple(int(getattr(value, field)) for field in FILE_IDENTITY_FIELDS)


def _open_readonly_nofollow(path: Path) -> int:
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    return os.open(path, flags)


def _stable_file_snapshot(
    path: Path,
) -> tuple[bytes, tuple[int, int, int, int, int]]:
    resolved = path.expanduser().resolve(strict=False)
    descriptor = _open_readonly_nofollow(resolved)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"input is not a regular file: {resolved}")
        chunks: list[bytes] = []
        while True:
            chunk = os.read(descriptor, 4 * 1024 * 1024)
            if not chunk:
                break
            chunks.append(chunk)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if _identity(before) != _identity(after):
        raise RuntimeError(f"input changed while reading: {resolved}")
    live = os.stat(resolved, follow_symlinks=False)
    if not stat.S_ISREG(live.st_mode) or _identity(live) != _identity(after):
        raise RuntimeError(f"input path changed while reading: {resolved}")
    return b"".join(chunks), _identity(after)


def _jsonl_from_bytes(payload: bytes, path: Path) -> list[dict[str, Any]]:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"JSONL input is not UTF-8: {path}") from exc
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line, object_pairs_hook=_without_duplicate_json_keys)
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid JSON at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"record at {path}:{line_number} is not an object")
        records.append(value)
    return records


def _json_object_from_bytes(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid JSON object {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON document is not an object: {path}")
    return value


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    payload, _ = _stable_file_snapshot(path)
    return _jsonl_from_bytes(payload, path)


def _exact_keys(value: Any, expected: set[str], context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be an object")
    observed = set(value)
    if observed != expected:
        raise ValueError(
            f"{context} fields differ: missing={sorted(expected - observed)}, "
            f"unknown={sorted(observed - expected)}"
        )
    return value


def _contract_sha256(value: Any, context: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{context} must be a SHA-256 string")
    normalized = value.lower()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError(f"{context} must be a SHA-256 string")
    return normalized


def _contract_path(value: Any, context: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be an absolute path")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{context} must be an absolute path")
    return path.resolve(strict=False)


def _load_contract(
    path: Path,
) -> tuple[dict[str, Any], str, tuple[int, int, int, int, int], Path]:
    resolved = path.expanduser().resolve(strict=False)
    payload, identity = _stable_file_snapshot(resolved)
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid extraction contract {resolved}: {exc}") from exc
    contract = _exact_keys(value, CONTRACT_TOP_LEVEL_FIELDS, "extraction contract")
    if contract["schema_version"] != FORMAL_CONTRACT_SCHEMA:
        raise ValueError("unsupported extraction contract schema")
    if contract["contract_id"] != FORMAL_CONTRACT_ID:
        raise ValueError("unsupported extraction contract ID")
    return contract, hashlib.sha256(payload).hexdigest(), identity, resolved


def _formal_shard_bounds() -> list[tuple[int, int]]:
    return [
        (start, min(start + FORMAL_SHARD_SIZE, FORMAL_RECORD_COUNT))
        for start in range(0, FORMAL_RECORD_COUNT, FORMAL_SHARD_SIZE)
    ]


def _formal_part_filename(index: int, start: int, end: int) -> str:
    return f"{FORMAL_PART_PREFIX}.part-{index:03d}-{start:05d}-{end:05d}.npy"


def _validate_formal_manifest_records(records: Sequence[Mapping[str, Any]]) -> None:
    if len(records) != FORMAL_RECORD_COUNT:
        raise ValueError(
            f"formal embedding manifest must contain {FORMAL_RECORD_COUNT} records"
        )
    datasets: Counter[str] = Counter()
    groups: dict[str, list[Mapping[str, Any]]] = {}
    lineage_hashes: set[str] = set()
    image_ids: list[str] = []
    for index, record in enumerate(records):
        if set(record) != FORMAL_MANIFEST_FIELDS:
            raise ValueError(f"formal embedding manifest record {index} fields differ")
        if record.get("schema_version") != FORMAL_MANIFEST_SCHEMA:
            raise ValueError(f"formal embedding manifest record {index} has wrong schema")
        dataset_id = record.get("dataset_id")
        if dataset_id not in FORMAL_RECORDS_BY_DATASET:
            raise ValueError(
                f"formal embedding manifest record {index} has unsupported dataset"
            )
        image_path = record.get("image_path")
        if not isinstance(image_path, str) or not image_path.strip():
            raise ValueError(f"formal embedding manifest record {index} has no image_path")
        _contract_sha256(
            record.get("proxy_sha256"),
            f"formal embedding manifest record {index} proxy SHA-256",
        )
        image_id = record.get("image_id")
        group_id = record.get("semantic_group_id")
        split = record.get("split")
        if not isinstance(image_id, str) or not image_id.strip():
            raise ValueError(f"formal embedding manifest record {index} has no image_id")
        if not isinstance(group_id, str) or not group_id.strip():
            raise ValueError(f"formal embedding manifest record {index} has no group")
        if split not in FORMAL_ALLOWED_SPLITS:
            raise ValueError(f"formal embedding manifest record {index} has wrong split")
        weight = record.get("fit_weight")
        if (
            isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or float(weight) <= 0
        ):
            raise ValueError(f"formal embedding manifest record {index} has bad weight")
        lineage_hashes.add(
            _contract_sha256(
                record.get("lineage_manifest_sha256"),
                f"formal embedding manifest record {index} lineage SHA-256",
            )
        )
        image_ids.append(image_id)
        groups.setdefault(group_id, []).append(record)
        datasets[str(dataset_id)] += 1
    observed = {key: datasets.get(key, 0) for key in FORMAL_RECORDS_BY_DATASET}
    if observed != FORMAL_RECORDS_BY_DATASET:
        raise ValueError(
            "formal embedding manifest dataset counts differ: "
            f"expected={FORMAL_RECORDS_BY_DATASET}, observed={observed}"
        )
    if len(set(image_ids)) != len(image_ids) or len(lineage_hashes) != 1:
        raise ValueError("formal embedding manifest has duplicate IDs or mixed lineage")
    expected_order = sorted(
        image_ids,
        key=lambda image_id: (
            hashlib.sha256(
                f"{FORMAL_ORDER_NAMESPACE}\0{image_id}".encode("utf-8")
            ).hexdigest(),
            image_id,
        ),
    )
    if image_ids != expected_order:
        raise ValueError("formal embedding manifest is not in canonical order")
    group_counts: Counter[str] = Counter()
    fodb_size_counts: Counter[int] = Counter()
    fodb_devices: set[str] = set()
    fodb_scene_to_group: dict[str, str] = {}
    for group_id, members in groups.items():
        member_datasets = {str(member["dataset_id"]) for member in members}
        member_splits = {str(member["split"]) for member in members}
        if len(member_datasets) != 1 or len(member_splits) != 1:
            raise ValueError(f"formal semantic group crosses dataset/split: {group_id}")
        dataset = next(iter(member_datasets))
        group_counts[dataset] += 1
        if not math.isclose(
            sum(float(member["fit_weight"]) for member in members),
            1.0,
            rel_tol=0.0,
            abs_tol=1e-12,
        ):
            raise ValueError(f"formal semantic group weights differ: {group_id}")
        if dataset in {"raise", "fivek"}:
            if (
                len(members) != 1
                or not math.isclose(
                    float(members[0]["fit_weight"]),
                    1.0,
                    rel_tol=0.0,
                    abs_tol=1e-12,
                )
                or members[0].get("scene_id") is not None
            ):
                raise ValueError(f"formal {dataset} group is not singleton: {group_id}")
            device_id = members[0].get("camera_device_id")
            if dataset == "raise" and device_id is not None:
                raise ValueError("formal RAISE group has a camera device ID")
            if dataset == "fivek" and device_id is not None:
                prefix = "fivek:device:hmac-sha256-v1:"
                if (
                    not isinstance(device_id, str)
                    or not device_id.startswith(prefix)
                    or len(device_id) != len(prefix) + 64
                    or any(
                        character not in "0123456789abcdef"
                        for character in device_id[len(prefix) :]
                    )
                ):
                    raise ValueError("formal FiveK group has an invalid sanitized device ID")
            continue
        scenes = {str(member.get("scene_id") or "") for member in members}
        devices = [str(member.get("camera_device_id") or "") for member in members]
        if (
            len(scenes) != 1
            or "" in scenes
            or "" in devices
            or len(set(devices)) != len(devices)
        ):
            raise ValueError(f"formal FODB group identity differs: {group_id}")
        scene = next(iter(scenes))
        prior_group = fodb_scene_to_group.setdefault(scene, group_id)
        if prior_group != group_id:
            raise ValueError(f"formal FODB scene crosses groups: {scene}")
        expected_weight = 1.0 / len(members)
        if any(
            not math.isclose(
                float(member["fit_weight"]),
                expected_weight,
                rel_tol=0.0,
                abs_tol=1e-12,
            )
            for member in members
        ):
            raise ValueError(f"formal FODB group weights differ: {group_id}")
        fodb_size_counts[len(members)] += 1
        fodb_devices.update(devices)
    normalized_groups = {
        dataset: group_counts.get(dataset, 0) for dataset in FORMAL_GROUPS_BY_DATASET
    }
    if (
        normalized_groups != FORMAL_GROUPS_BY_DATASET
        or dict(fodb_size_counts) != FORMAL_FODB_GROUP_SIZES
        or len(fodb_devices) != FORMAL_FODB_DEVICE_COUNT
    ):
        raise ValueError("formal embedding manifest semantic-group contract differs")


def _validate_manifest_qa_payload(
    qa: Mapping[str, Any],
    *,
    qa_path: Path,
    manifest_path: Path,
    manifest_sha256: str,
    records: Sequence[Mapping[str, Any]],
) -> None:
    lineage_hashes = {str(record["lineage_manifest_sha256"]) for record in records}
    if (
        qa.get("schema_version") != FORMAL_MANIFEST_QA_SCHEMA
        or qa.get("status") != "complete"
    ):
        raise ValueError(f"formal manifest QA is incomplete: {qa_path}")
    if (
        _contract_path(qa.get("output_manifest_path"), "manifest QA output path")
        != manifest_path
        or _contract_sha256(
            qa.get("output_manifest_sha256"), "manifest QA output SHA-256"
        )
        != manifest_sha256
        or qa.get("records") != FORMAL_RECORD_COUNT
        or qa.get("records_by_dataset") != FORMAL_RECORDS_BY_DATASET
        or qa.get("semantic_groups") != sum(FORMAL_GROUPS_BY_DATASET.values())
        or qa.get("semantic_groups_by_dataset") != FORMAL_GROUPS_BY_DATASET
        or qa.get("sort_namespace") != FORMAL_ORDER_NAMESPACE
        or qa.get("sort_policy") != FORMAL_ORDER_POLICY
        or qa.get("dataset_balance_applied") is not False
        or qa.get("fit_weight_scope") != "within_semantic_group_only"
        or len(lineage_hashes) != 1
        or _contract_sha256(
            qa.get("lineage_manifest_sha256"), "manifest QA lineage SHA-256"
        )
        != next(iter(lineage_hashes))
    ):
        raise ValueError(f"formal manifest QA does not bind the manifest: {qa_path}")


def _validate_shard_plan_payload(
    plan: Mapping[str, Any],
    *,
    plan_path: Path,
    manifest_path: Path,
    manifest_sha256: str,
    manifest_qa_path: Path,
    manifest_qa_sha256: str,
    image_ids: Sequence[str],
    records: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    expected_bounds = _formal_shard_bounds()
    if len(expected_bounds) != FORMAL_SHARD_COUNT:
        raise AssertionError("internal formal shard contract is inconsistent")
    if (
        plan.get("schema_version") != FORMAL_SHARD_PLAN_SCHEMA
        or _contract_path(plan.get("manifest_path"), "shard plan manifest path")
        != manifest_path
        or _contract_sha256(plan.get("manifest_sha256"), "shard plan manifest SHA-256")
        != manifest_sha256
        or plan.get("manifest_record_count") != FORMAL_RECORD_COUNT
        or _contract_sha256(
            plan.get("manifest_image_ids_sha256"), "shard plan image-ID SHA-256"
        )
        != canonical_sha256(list(image_ids))
        or _contract_path(plan.get("manifest_qa_path"), "shard plan manifest QA path")
        != manifest_qa_path
        or _contract_sha256(
            plan.get("manifest_qa_sha256"), "shard plan manifest QA SHA-256"
        )
        != manifest_qa_sha256
        or plan.get("shard_size") != FORMAL_SHARD_SIZE
        or plan.get("shard_count") != FORMAL_SHARD_COUNT
        or plan.get("part_prefix") != FORMAL_PART_PREFIX
        or plan.get("range_semantics") != "[start,end)"
        or plan.get("formal_record_count_contract_enforced") is not True
        or plan.get("records_by_dataset") != FORMAL_RECORDS_BY_DATASET
        or plan.get("expected_records_by_dataset") != FORMAL_RECORDS_BY_DATASET
        or plan.get("semantic_groups") != sum(FORMAL_GROUPS_BY_DATASET.values())
        or plan.get("semantic_groups_by_dataset") != FORMAL_GROUPS_BY_DATASET
        or plan.get("expected_semantic_groups_by_dataset")
        != FORMAL_GROUPS_BY_DATASET
        or plan.get("formal_semantic_group_contract_enforced") is not True
        or plan.get("fodb_camera_devices") != FORMAL_FODB_DEVICE_COUNT
        or plan.get("expected_fodb_camera_devices") != FORMAL_FODB_DEVICE_COUNT
        or plan.get("all_shards_cover_all_three_datasets") is not True
        or plan.get("shards_covering_all_three_datasets") != FORMAL_SHARD_COUNT
    ):
        raise ValueError(f"formal shard plan policy differs: {plan_path}")
    raw_shards = plan.get("shards")
    if (
        not isinstance(raw_shards, list)
        or len(raw_shards) != FORMAL_SHARD_COUNT
        or any(not isinstance(row, dict) for row in raw_shards)
    ):
        raise ValueError(f"formal shard plan must contain nine shard rows: {plan_path}")
    shards = [dict(row) for row in raw_shards]
    if _contract_sha256(
        plan.get("shard_index_sha256"), "shard plan index SHA-256"
    ) != canonical_sha256(shards):
        raise ValueError(f"formal shard plan has a stale shard index: {plan_path}")
    for index, (row, (start, end)) in enumerate(zip(shards, expected_bounds)):
        expected_dataset_counts = dict(
            sorted(Counter(str(record["dataset_id"]) for record in records[start:end]).items())
        )
        expected_split_counts = dict(
            sorted(Counter(str(record.get("split")) for record in records[start:end]).items())
        )
        if (
            row.get("shard_index") != index
            or row.get("shard_id") != f"shard-{index:03d}"
            or row.get("start") != start
            or row.get("end") != end
            or row.get("record_count") != end - start
            or row.get("range_semantics") != "[start,end)"
            or _contract_sha256(
                row.get("image_ids_sha256"), f"formal shard {index} image-ID SHA-256"
            )
            != canonical_sha256(list(image_ids[start:end]))
            or row.get("suggested_part_filename")
            != _formal_part_filename(index, start, end)
            or row.get("dataset_counts") != expected_dataset_counts
            or row.get("split_counts") != expected_split_counts
            or set(expected_dataset_counts) != set(FORMAL_RECORDS_BY_DATASET)
            or row.get("covers_all_three_datasets") is not True
            or row.get("missing_datasets") != []
        ):
            raise ValueError(f"formal shard {index} differs from the canonical plan")
    return shards


def _is_below(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_formal_contract_outputs(
    outputs_value: Any,
    *,
    image_ids: Sequence[str],
    plan_shards: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    outputs = _exact_keys(
        outputs_value,
        {"shard_root", "parts", "merged", "smoke"},
        "contract outputs",
    )
    shard_root = _contract_path(outputs["shard_root"], "contract shard root")
    raw_parts = outputs["parts"]
    part_fields = {
        "run_id",
        "shard_index",
        "start",
        "end",
        "record_count",
        "image_ids_sha256",
        "array_path",
        "metadata_path",
        "image_id_index_path",
    }
    if not isinstance(raw_parts, list) or len(raw_parts) != FORMAL_SHARD_COUNT:
        raise ValueError("contract outputs must contain nine formal parts")
    parts: list[dict[str, Any]] = []
    artifact_paths: list[Path] = []
    for index, (raw, plan_row) in enumerate(zip(raw_parts, plan_shards)):
        part = _exact_keys(raw, part_fields, f"contract output part {index}")
        start, end = int(plan_row["start"]), int(plan_row["end"])
        array_path = _contract_path(part["array_path"], "contract part array")
        expected_array = (shard_root / _formal_part_filename(index, start, end)).resolve(
            strict=False
        )
        sidecars = output_paths(expected_array)
        if (
            part["run_id"] != f"shard-{index:03d}"
            or part["shard_index"] != index
            or part["start"] != start
            or part["end"] != end
            or part["record_count"] != end - start
            or _contract_sha256(
                part["image_ids_sha256"], f"contract output part {index} image IDs"
            )
            != canonical_sha256(list(image_ids[start:end]))
            or array_path != expected_array
            or _contract_path(part["metadata_path"], "contract part metadata")
            != sidecars["metadata"].resolve(strict=False)
            or _contract_path(part["image_id_index_path"], "contract part index")
            != sidecars["index"].resolve(strict=False)
        ):
            raise ValueError(f"contract output part {index} is not canonical")
        artifact_paths.extend(output_bundle_artifacts(array_path))
        parts.append(part)

    merged = _exact_keys(
        outputs["merged"],
        {"run_id", "array_path", "metadata_path", "image_id_index_path"},
        "contract merged output",
    )
    merged_array = _contract_path(merged["array_path"], "contract merged array")
    merged_sidecars = output_paths(merged_array)
    if (
        merged["run_id"] != "merged"
        or merged_array.suffix != ".npy"
        or _is_below(merged_array, shard_root)
        or _contract_path(merged["metadata_path"], "contract merged metadata")
        != merged_sidecars["metadata"].resolve(strict=False)
        or _contract_path(merged["image_id_index_path"], "contract merged index")
        != merged_sidecars["index"].resolve(strict=False)
    ):
        raise ValueError("contract merged output is not canonical")
    artifact_paths.extend(output_bundle_artifacts(merged_array))

    smoke = _exact_keys(
        outputs["smoke"],
        {
            "run_id",
            "start",
            "end",
            "record_count",
            "image_ids_sha256",
            "array_path",
            "metadata_path",
            "image_id_index_path",
            "qualification_only",
            "merge_input",
        },
        "contract smoke output",
    )
    smoke_array = _contract_path(smoke["array_path"], "contract smoke array")
    smoke_sidecars = output_paths(smoke_array)
    if (
        smoke["run_id"] != "smoke-000"
        or smoke["start"] != FORMAL_SMOKE_START
        or smoke["end"] != FORMAL_SMOKE_END
        or smoke["record_count"] != FORMAL_SMOKE_END - FORMAL_SMOKE_START
        or _contract_sha256(smoke["image_ids_sha256"], "contract smoke image IDs")
        != canonical_sha256(list(image_ids[FORMAL_SMOKE_START:FORMAL_SMOKE_END]))
        or smoke_array.suffix != ".npy"
        or _is_below(smoke_array, shard_root)
        or _contract_path(smoke["metadata_path"], "contract smoke metadata")
        != smoke_sidecars["metadata"].resolve(strict=False)
        or _contract_path(smoke["image_id_index_path"], "contract smoke index")
        != smoke_sidecars["index"].resolve(strict=False)
        or smoke["qualification_only"] is not True
        or smoke["merge_input"] is not False
    ):
        raise ValueError("contract smoke output is not canonical")
    artifact_paths.extend(output_bundle_artifacts(smoke_array))
    if len(set(artifact_paths)) != len(artifact_paths):
        raise ValueError("contract output artifact paths collide")
    for candidate in artifact_paths:
        if any(
            other != candidate and _is_below(other, candidate)
            for other in artifact_paths
        ):
            raise ValueError(f"contract output artifact is an ancestor path: {candidate}")
    return {
        "shard_root": shard_root,
        "parts": parts,
        "merged": merged,
        "smoke": smoke,
    }


def _validate_formal_policy_sections(
    contract: Mapping[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    instruction = _exact_keys(
        contract["instruction"], {"text", "utf8_sha256"}, "contract instruction"
    )
    if (
        instruction["text"] != DEFAULT_INSTRUCTION
        or _contract_sha256(
            instruction["utf8_sha256"], "contract instruction SHA-256"
        )
        != hashlib.sha256(DEFAULT_INSTRUCTION.encode("utf-8")).hexdigest()
    ):
        raise ValueError("contract instruction is not the formal instruction")
    inference = _exact_keys(
        contract["inference"],
        {
            "compute_dtype",
            "storage_dtype",
            "attn_implementation",
            "batch_size",
            "batch_fallback_policy",
            "normalized",
            "embedding_dimension",
            "progress_chain_schema_version",
        },
        "contract inference",
    )
    formal_inference = {
        "compute_dtype": "bfloat16",
        "storage_dtype": "float32",
        "attn_implementation": "sdpa",
        "batch_size": 4,
        "batch_fallback_policy": BATCH_FALLBACK_POLICY,
        "normalized": True,
        "embedding_dimension": 2048,
        "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
    }
    if inference != formal_inference:
        raise ValueError("contract inference is not the formal inference policy")
    geometry = _exact_keys(
        contract["geometry"],
        {
            "policy",
            "policy_version",
            "max_edge",
            "max_pixels",
            "target_size",
            "views_per_record",
            "crop_positions",
            "view_aggregation",
            "strict_image_preprocess_guard",
            "decode_orientation",
            "color_mode",
            "resize_resampling",
        },
        "contract geometry",
    )
    formal_geometry = {
        "policy": "square_three_crop",
        "policy_version": GEOMETRY_POLICY_VERSION,
        "max_edge": 512,
        "max_pixels": 512 * 512,
        "target_size": [512, 512],
        "views_per_record": 3,
        "crop_positions": ["leading_square", "center_square", "trailing_square"],
        "view_aggregation": VIEW_AGGREGATION,
        "strict_image_preprocess_guard": STRICT_IMAGE_PREPROCESS_GUARD,
        "decode_orientation": "exif_transpose",
        "color_mode": "RGB",
        "resize_resampling": "PIL.Image.Resampling.LANCZOS",
    }
    if geometry != formal_geometry:
        raise ValueError("contract geometry is not the formal geometry policy")
    return instruction, inference, geometry


def _validate_contract_model_section(model_value: Any) -> dict[str, Any]:
    model = _exact_keys(
        model_value,
        {
            "path",
            "bundle_manifest",
            "bundle_sha256",
            "script_relative_path",
            "script_sha256",
            "weights_relative_path",
            "weights_sha256",
        },
        "contract model",
    )
    _contract_path(model["path"], "contract model path")
    bundle = model["bundle_manifest"]
    if not isinstance(bundle, list) or not bundle or any(
        not isinstance(row, dict) for row in bundle
    ):
        raise ValueError("contract model bundle manifest is malformed")
    relative_paths: list[str] = []
    for index, row in enumerate(bundle):
        _exact_keys(
            row,
            {"relative_path", "size_bytes", "sha256"},
            f"contract model bundle row {index}",
        )
        relative_path = row["relative_path"]
        size_bytes = row["size_bytes"]
        if (
            not isinstance(relative_path, str)
            or not relative_path
            or Path(relative_path).is_absolute()
            or ".." in Path(relative_path).parts
            or isinstance(size_bytes, bool)
            or not isinstance(size_bytes, int)
            or size_bytes < 0
        ):
            raise ValueError("contract model bundle manifest is malformed")
        _contract_sha256(row["sha256"], f"contract model file {relative_path} SHA-256")
        relative_paths.append(relative_path)
    if relative_paths != sorted(set(relative_paths)):
        raise ValueError("contract model bundle manifest is not canonical")
    if (
        _contract_sha256(model["bundle_sha256"], "contract model bundle SHA-256")
        != canonical_sha256(bundle)
        or model["script_relative_path"] != "scripts/qwen3_vl_embedding.py"
        or model["weights_relative_path"] != "model.safetensors"
        or _contract_sha256(model["script_sha256"], "contract model script SHA-256")
        != bundle_file_sha256(bundle, "scripts/qwen3_vl_embedding.py")
        or _contract_sha256(model["weights_sha256"], "contract model weights SHA-256")
        != bundle_file_sha256(bundle, "model.safetensors")
    ):
        raise ValueError("contract model bundle fingerprint is stale")
    return model


def _diagnostic_contract_binding() -> dict[str, Any]:
    return {
        "contract": None,
        "path": None,
        "sha256": "0" * 64,
        "identity": None,
        "contract_id": "uncontracted-diagnostic",
        "run_id": "uncontracted-diagnostic",
        "run_kind": "uncontracted_diagnostic",
    }


def _validate_contract_common(
    contract: dict[str, Any],
    *,
    contract_sha256: str,
    contract_identity: tuple[int, int, int, int, int],
    contract_path: Path,
    manifest_path: Path,
    manifest_sha256: str,
    records: list[dict[str, Any]],
    image_ids: list[str],
    extractor_path: Path,
    extractor_sha256: str,
) -> dict[str, Any]:
    _validate_formal_manifest_records(records)
    manifest = _exact_keys(
        contract["manifest"],
        {"path", "sha256", "record_count", "image_ids_sha256"},
        "contract manifest",
    )
    expected_manifest = {
        "path": str(manifest_path),
        "sha256": manifest_sha256,
        "record_count": len(records),
        "image_ids_sha256": canonical_sha256(image_ids),
    }
    if manifest != expected_manifest:
        raise ValueError("contract manifest binding differs from the extraction manifest")

    manifest_qa = _exact_keys(
        contract["manifest_qa"],
        {"path", "sha256", "schema_version", "status"},
        "contract manifest_qa",
    )
    if (
        manifest_qa["schema_version"] != FORMAL_MANIFEST_QA_SCHEMA
        or manifest_qa["status"] != "complete"
    ):
        raise ValueError("contract manifest QA is not complete")
    shard_plan = _exact_keys(
        contract["shard_plan"],
        {"path", "sha256", "schema_version", "shard_count", "shard_index_sha256"},
        "contract shard_plan",
    )
    if (
        shard_plan["schema_version"] != FORMAL_SHARD_PLAN_SCHEMA
        or shard_plan["shard_count"] != FORMAL_SHARD_COUNT
    ):
        raise ValueError("contract shard plan is not the formal nine-shard plan")
    contract_support_paths: list[Path] = []
    contract_support_snapshots: list[
        tuple[Path, str, tuple[int, int, int, int, int]]
    ] = []
    support_payloads: dict[str, tuple[Path, bytes, str]] = {}
    for section, name in ((manifest_qa, "manifest QA"), (shard_plan, "shard plan")):
        path = _contract_path(section["path"], f"contract {name} path")
        contract_support_paths.append(path)
        payload, observed_identity = _stable_file_snapshot(path)
        observed_sha256 = hashlib.sha256(payload).hexdigest()
        if observed_sha256 != _contract_sha256(
            section["sha256"], f"contract {name} SHA-256"
        ):
            raise ValueError(f"contract {name} file differs: {path}")
        contract_support_snapshots.append((path, observed_sha256, observed_identity))
        support_payloads[name] = (path, payload, observed_sha256)

    qa_path, qa_payload, qa_sha256 = support_payloads["manifest QA"]
    qa = _json_object_from_bytes(qa_payload, qa_path)
    _validate_manifest_qa_payload(
        qa,
        qa_path=qa_path,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        records=records,
    )
    plan_path, plan_payload, _ = support_payloads["shard plan"]
    plan = _json_object_from_bytes(plan_payload, plan_path)
    plan_shards = _validate_shard_plan_payload(
        plan,
        plan_path=plan_path,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        manifest_qa_path=qa_path,
        manifest_qa_sha256=qa_sha256,
        image_ids=image_ids,
        records=records,
    )
    if (
        shard_plan["schema_version"] != plan.get("schema_version")
        or shard_plan["shard_count"] != plan.get("shard_count")
        or _contract_sha256(
            shard_plan["shard_index_sha256"], "contract shard index SHA-256"
        )
        != _contract_sha256(
            plan.get("shard_index_sha256"), "shard plan index SHA-256"
        )
    ):
        raise ValueError("contract shard-plan summary differs from the bound plan")

    extractor = _exact_keys(
        contract["extractor"], {"path", "sha256"}, "contract extractor"
    )
    if (
        _contract_path(extractor["path"], "contract extractor path") != extractor_path
        or _contract_sha256(extractor["sha256"], "contract extractor SHA-256")
        != extractor_sha256
    ):
        raise ValueError("contract extractor binding differs from the running extractor")

    runtime = _exact_keys(
        contract["runtime"],
        {
            "python_executable",
            "software_environment",
            "software_environment_sha256",
            "accelerator_compatibility",
            "accelerator_compatibility_sha256",
            "software_environment_policy",
            "accelerator_compatibility_policy",
        },
        "contract runtime",
    )
    python_executable = _exact_keys(
        runtime["python_executable"],
        {"path", "resolved_path", "sha256"},
        "contract python executable",
    )
    running_python = Path(sys.executable).expanduser().resolve(strict=False)
    running_python_sha256, running_python_identity = _stable_file_measurement(
        running_python
    )
    if (
        _contract_path(python_executable["path"], "contract configured Python path")
        != running_python
        or
        _contract_path(
            python_executable["resolved_path"], "contract resolved Python path"
        )
        != running_python
        or running_python_sha256 != _contract_sha256(
            python_executable["sha256"], "contract Python executable SHA-256"
        )
    ):
        raise ValueError("contract Python executable differs from the running interpreter")
    if runtime["software_environment_policy"] != "exact_across_shards":
        raise ValueError("contract software environment policy differs")
    if (
        runtime["accelerator_compatibility_policy"]
        != "exact_class_across_shards_excluding_device_index"
    ):
        raise ValueError("contract accelerator compatibility policy differs")
    software = _exact_keys(
        runtime["software_environment"],
        {
            "python_implementation",
            "python_version",
            "numpy_version",
            "pillow_version",
            "libjpeg_version",
            "torch_version",
            "transformers_version",
            "qwen_vl_utils_version",
        },
        "contract software environment",
    )
    if any(not isinstance(value, str) or not value for value in software.values()):
        raise ValueError("contract software environment fields must be non-empty strings")
    accelerator = _exact_keys(
        runtime["accelerator_compatibility"],
        {
            "backend",
            "device_name",
            "compute_capability",
            "torch_cuda_version",
            "cudnn_version",
        },
        "contract accelerator compatibility",
    )
    if (
        accelerator.get("backend") != "cuda"
        or accelerator.get("device_name") != "NVIDIA RTX A6000"
        or accelerator.get("compute_capability") != [8, 6]
        or not isinstance(accelerator.get("torch_cuda_version"), str)
        or not accelerator.get("torch_cuda_version")
        or isinstance(accelerator.get("cudnn_version"), bool)
        or not isinstance(accelerator.get("cudnn_version"), int)
        or accelerator.get("cudnn_version", 0) < 1
    ):
        raise ValueError("contract accelerator is not the formal A6000 class")
    if _contract_sha256(
        runtime["software_environment_sha256"],
        "contract software environment SHA-256",
    ) != canonical_sha256(runtime["software_environment"]):
        raise ValueError("contract software environment fingerprint is stale")
    if _contract_sha256(
        runtime["accelerator_compatibility_sha256"],
        "contract accelerator compatibility SHA-256",
    ) != canonical_sha256(runtime["accelerator_compatibility"]):
        raise ValueError("contract accelerator compatibility fingerprint is stale")
    return {
        "contract": contract,
        "path": contract_path,
        "sha256": contract_sha256,
        "identity": contract_identity,
        "contract_id": contract["contract_id"],
        "runtime": runtime,
        "plan_shards": plan_shards,
        "protected_paths": [*contract_support_paths, running_python],
        "protected_snapshots": [
            *contract_support_snapshots,
            (running_python, running_python_sha256, running_python_identity),
        ],
    }


def _validate_extract_contract(
    args: argparse.Namespace,
    *,
    manifest_path: Path,
    manifest_sha256: str,
    records: list[dict[str, Any]],
    image_ids: list[str],
    extractor_path: Path,
    extractor_sha256: str,
    model_path: Path,
    model_bundle: list[dict[str, Any]],
    start: int,
    end: int,
) -> dict[str, Any]:
    configured_contract = getattr(args, "contract", None)
    has_formal_records = any(
        record.get("schema_version") == FORMAL_MANIFEST_SCHEMA for record in records
    )
    if configured_contract is None:
        if has_formal_records and not getattr(
            args, "allow_uncontracted_diagnostic", False
        ):
            raise ValueError("formal embedding extraction requires --contract and --run-id")
        return _diagnostic_contract_binding()
    if not getattr(args, "run_id", None):
        raise ValueError("contracted extraction requires --run-id")
    contract, contract_sha256, contract_identity, contract_path = _load_contract(
        configured_contract
    )
    binding = _validate_contract_common(
        contract,
        contract_sha256=contract_sha256,
        contract_identity=contract_identity,
        contract_path=contract_path,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        records=records,
        image_ids=image_ids,
        extractor_path=extractor_path,
        extractor_sha256=extractor_sha256,
    )

    model = _validate_contract_model_section(contract["model"])
    if (
        _contract_path(model["path"], "contract model path") != model_path
        or model["bundle_manifest"] != model_bundle
        or _contract_sha256(model["bundle_sha256"], "contract model bundle SHA-256")
        != canonical_sha256(model_bundle)
        or model["script_relative_path"] != "scripts/qwen3_vl_embedding.py"
        or model["weights_relative_path"] != "model.safetensors"
        or _contract_sha256(model["script_sha256"], "contract model script SHA-256")
        != bundle_file_sha256(model_bundle, "scripts/qwen3_vl_embedding.py")
        or _contract_sha256(model["weights_sha256"], "contract model weights SHA-256")
        != bundle_file_sha256(model_bundle, "model.safetensors")
    ):
        raise ValueError("contract model binding differs from the extraction model")

    instruction, inference, geometry = _validate_formal_policy_sections(contract)
    if args.instruction != instruction["text"]:
        raise ValueError("contract instruction differs from the extraction instruction")
    cli_inference = {
        "compute_dtype": args.dtype,
        "attn_implementation": args.attn_implementation,
        "batch_size": args.batch_size,
    }
    if cli_inference != {
        key: inference[key] for key in ("compute_dtype", "attn_implementation", "batch_size")
    }:
        raise ValueError("contract inference parameters differ from the extraction CLI")
    cli_geometry = {
        "policy": args.geometry_policy,
        "max_edge": args.max_edge,
        "max_pixels": args.max_pixels,
    }
    if cli_geometry != {
        key: geometry[key] for key in ("policy", "max_edge", "max_pixels")
    }:
        raise ValueError("contract geometry differs from the extraction CLI")

    outputs = _validate_formal_contract_outputs(
        contract["outputs"],
        image_ids=image_ids,
        plan_shards=binding["plan_shards"],
    )
    validated_parts = outputs["parts"]
    smoke_entry = outputs["smoke"]
    run_id = str(args.run_id)
    if run_id == smoke_entry["run_id"]:
        entry = smoke_entry
        if entry["qualification_only"] is not True or entry["merge_input"] is not False:
            raise ValueError("contract smoke output is not qualification-only")
        run_kind = "qualification_smoke"
    else:
        matches = [part for part in validated_parts if part["run_id"] == run_id]
        if len(matches) != 1:
            raise ValueError(f"contract has no unique extraction run_id {run_id!r}")
        entry = matches[0]
        run_kind = "formal_shard"
    output_path = args.output.expanduser().resolve(strict=False)
    if (
        entry["start"] != start
        or entry["end"] != end
        or entry["record_count"] != end - start
        or _contract_sha256(entry["image_ids_sha256"], "contract run image IDs")
        != canonical_sha256(image_ids[start:end])
        or _contract_path(entry["array_path"], "contract output array") != output_path
        or _contract_path(entry["metadata_path"], "contract output metadata")
        != output_paths(output_path)["metadata"].resolve()
        or _contract_path(entry["image_id_index_path"], "contract output index")
        != output_paths(output_path)["index"].resolve()
    ):
        raise ValueError("contract run binding differs from the requested extraction")
    return {
        **binding,
        "run_id": run_id,
        "run_kind": run_kind,
    }


def _validate_merge_contract(
    args: argparse.Namespace,
    *,
    manifest_path: Path,
    manifest_sha256: str,
    records: list[dict[str, Any]],
    image_ids: list[str],
    merger_path: Path,
    merger_sha256: str,
    parts: list[PartSnapshot],
) -> dict[str, Any]:
    configured_contract = getattr(args, "contract", None)
    has_formal_records = any(
        record.get("schema_version") == FORMAL_MANIFEST_SCHEMA for record in records
    )
    if configured_contract is None:
        if has_formal_records and not getattr(
            args, "allow_uncontracted_diagnostic", False
        ):
            raise ValueError("formal embedding merge requires --contract --run-id merged")
        return _diagnostic_contract_binding()
    if not getattr(args, "run_id", None):
        raise ValueError("contracted merge requires --run-id")
    contract, contract_sha256, contract_identity, contract_path = _load_contract(
        configured_contract
    )
    binding = _validate_contract_common(
        contract,
        contract_sha256=contract_sha256,
        contract_identity=contract_identity,
        contract_path=contract_path,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        records=records,
        image_ids=image_ids,
        extractor_path=merger_path,
        extractor_sha256=merger_sha256,
    )
    first = parts[0].metadata
    model = _validate_contract_model_section(contract["model"])
    expected_model_fields = {
        "model_path": str(_contract_path(model["path"], "contract model path")),
        "model_bundle_manifest": model["bundle_manifest"],
        "model_bundle_sha256": model["bundle_sha256"],
        "model_script_sha256": model["script_sha256"],
        "model_weights_sha256": model["weights_sha256"],
    }
    if any(first.get(field) != value for field, value in expected_model_fields.items()):
        raise ValueError("embedding parts differ from the contract model")
    instruction, inference, geometry = _validate_formal_policy_sections(contract)
    expected_part_fields = {
        "extractor_sha256": merger_sha256,
        "instruction": instruction["text"],
        "dtype": inference["compute_dtype"],
        "storage_dtype": inference["storage_dtype"],
        "attn_implementation": inference["attn_implementation"],
        "batch_size": inference["batch_size"],
        "batch_fallback_policy": inference["batch_fallback_policy"],
        "normalized": inference["normalized"],
        "embedding_dimension": inference["embedding_dimension"],
        "progress_chain_schema_version": inference["progress_chain_schema_version"],
        "geometry_policy": geometry["policy"],
        "geometry_policy_version": geometry["policy_version"],
        "max_edge": geometry["max_edge"],
        "max_pixels": geometry["max_pixels"],
        "geometry_target_size": geometry["target_size"],
        "geometry_views_per_record": geometry["views_per_record"],
        "view_aggregation": geometry["view_aggregation"],
        "strict_image_preprocess_guard": geometry["strict_image_preprocess_guard"],
    }
    runtime = binding["runtime"]
    expected_part_fields.update(
        {
            "software_environment": runtime["software_environment"],
            "software_environment_sha256": runtime["software_environment_sha256"],
            "accelerator_compatibility": runtime["accelerator_compatibility"],
            "accelerator_compatibility_sha256": runtime[
                "accelerator_compatibility_sha256"
            ],
        }
    )
    if any(first.get(field) != value for field, value in expected_part_fields.items()):
        raise ValueError("embedding parts differ from the contract inference policy")

    outputs = _validate_formal_contract_outputs(
        contract["outputs"],
        image_ids=image_ids,
        plan_shards=binding["plan_shards"],
    )
    contract_parts = outputs["parts"]
    expected_paths = [_contract_path(row["array_path"], "contract part path") for row in contract_parts]
    observed_paths = [snapshot.path for snapshot in parts]
    if set(observed_paths) != set(expected_paths) or len(observed_paths) != len(expected_paths):
        raise ValueError("merge parts differ from the contract exact part set")
    contract_by_path = {
        _contract_path(row["array_path"], "contract part path"): row
        for row in contract_parts
    }
    for snapshot in parts:
        row = contract_by_path[snapshot.path]
        metadata = snapshot.metadata
        if (
            row["record_count"] != row["end"] - row["start"]
            or _contract_path(row["metadata_path"], "contract part metadata")
            != snapshot.metadata_path
            or _contract_path(row["image_id_index_path"], "contract part index")
            != snapshot.index_path
            or _contract_sha256(row["image_ids_sha256"], "contract part image IDs")
            != canonical_sha256(image_ids[row["start"] : row["end"]])
            or int(metadata["shard_start"]) != row["start"]
            or int(metadata["shard_end"]) != row["end"]
            or metadata["shard_image_ids_sha256"] != row["image_ids_sha256"]
            or metadata.get("extraction_contract_sha256") != contract_sha256
            or metadata.get("extraction_contract_id") != contract["contract_id"]
            or metadata.get("extraction_contract_run_id") != row["run_id"]
            or metadata.get("extraction_contract_run_kind") != "formal_shard"
        ):
            raise ValueError(f"embedding part contract provenance differs: {snapshot.path}")
    merged = outputs["merged"]
    output = args.output.expanduser().resolve(strict=False)
    if (
        args.run_id != merged["run_id"]
        or merged["run_id"] != "merged"
        or _contract_path(merged["array_path"], "contract merged array") != output
        or _contract_path(merged["metadata_path"], "contract merged metadata")
        != output_paths(output)["metadata"].resolve()
        or _contract_path(merged["image_id_index_path"], "contract merged index")
        != output_paths(output)["index"].resolve()
    ):
        raise ValueError("merged output differs from the contract")
    return {
        **binding,
        "run_id": "merged",
        "run_kind": "formal_merged",
    }


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def write_jsonl(path: Path, values: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for value in values:
            handle.write(json.dumps(value, sort_keys=True) + "\n")
    os.replace(temporary, path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _model_runtime_files(model_path: Path) -> list[Path]:
    resolved_root = model_path.expanduser().resolve(strict=False)
    if not resolved_root.is_dir():
        raise FileNotFoundError(f"model directory is missing: {resolved_root}")
    files: list[Path] = []
    for path in sorted(resolved_root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(resolved_root)
        if ".cache" in relative.parts or "__pycache__" in relative.parts:
            continue
        if path.suffix == ".pyc" or not path.is_file():
            continue
        files.append(path)
    return files


def build_model_bundle_snapshot(
    model_path: Path,
) -> tuple[
    list[dict[str, Any]],
    dict[str, tuple[int, int, int, int, int]],
]:
    """Hash and inventory every runtime-relevant model file exactly once."""

    resolved_root = model_path.expanduser().resolve(strict=False)
    manifest: list[dict[str, Any]] = []
    identities: dict[str, tuple[int, int, int, int, int]] = {}
    for path in _model_runtime_files(resolved_root):
        relative = path.relative_to(resolved_root).as_posix()
        digest, identity = _stable_file_measurement(path)
        manifest.append(
            {
                "relative_path": relative,
                "size_bytes": identity[2],
                "sha256": digest,
            }
        )
        identities[relative] = identity
    if not manifest:
        raise ValueError(f"model directory contains no hashable files: {resolved_root}")
    return manifest, identities


def build_model_bundle_manifest(model_path: Path) -> list[dict[str, Any]]:
    """Compatibility wrapper returning the content-bound model inventory."""

    return build_model_bundle_snapshot(model_path)[0]


def assert_model_bundle_unchanged(
    model_path: Path,
    identities: dict[str, tuple[int, int, int, int, int]],
    *,
    context: str,
) -> None:
    resolved_root = model_path.expanduser().resolve(strict=False)
    observed_paths = [
        path.relative_to(resolved_root).as_posix()
        for path in _model_runtime_files(resolved_root)
    ]
    if observed_paths != list(identities):
        raise RuntimeError(f"model bundle inventory changed {context}: {resolved_root}")
    for relative, identity in identities.items():
        _assert_file_identity(
            resolved_root / relative,
            identity,
            context=f"model file {relative} {context}",
        )


def bundle_file_sha256(manifest: list[dict[str, Any]], relative_path: str) -> str:
    matches = [row["sha256"] for row in manifest if row["relative_path"] == relative_path]
    if len(matches) != 1:
        raise FileNotFoundError(f"model bundle lacks exactly one {relative_path}")
    return str(matches[0])


def distribution_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def software_environment(torch_module: Any) -> dict[str, Any]:
    import PIL
    from PIL import features

    return {
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "pillow_version": PIL.__version__,
        "libjpeg_version": features.version_codec("jpg"),
        "torch_version": getattr(torch_module, "__version__", None)
        or distribution_version("torch"),
        "transformers_version": distribution_version("transformers"),
        "qwen_vl_utils_version": distribution_version("qwen-vl-utils"),
    }


def accelerator_environment(torch_module: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return merge-critical hardware class and non-critical physical-device data."""

    cuda = getattr(torch_module, "cuda", None)
    is_available = getattr(cuda, "is_available", None)
    if not callable(is_available) or not is_available():
        return {"backend": "cpu"}, {"device_index": None}
    device_index = int(cuda.current_device())
    torch_version = getattr(torch_module, "version", None)
    backends = getattr(torch_module, "backends", None)
    cudnn = getattr(backends, "cudnn", None)
    cudnn_version = cudnn.version() if cudnn is not None else None
    compatibility = {
        "backend": "cuda",
        "device_name": str(cuda.get_device_name(device_index)),
        "compute_capability": list(cuda.get_device_capability(device_index)),
        "torch_cuda_version": getattr(torch_version, "cuda", None),
        "cudnn_version": cudnn_version,
    }
    return compatibility, {"device_index": device_index}


def load_embedder_class(model_path: Path) -> Any:
    script = model_path / "scripts" / "qwen3_vl_embedding.py"
    if not script.is_file():
        raise FileNotFoundError(f"official Qwen embedding script is missing: {script}")
    spec = importlib.util.spec_from_file_location("qwen3_vl_embedding_official", script)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot import Qwen embedding script: {script}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module.Qwen3VLEmbedder


def install_strict_image_preprocess_guard(embedder: Any) -> None:
    """Turn the official script's silent image-to-NULL fallback into a hard error."""

    original = getattr(embedder, "_preprocess_inputs", None)
    if not callable(original):
        raise RuntimeError("Qwen embedder lacks the required _preprocess_inputs hook")

    def guarded(conversations: list[list[dict[str, Any]]]) -> dict[str, Any]:
        inputs = original(conversations)
        expected_images = sum(
            item.get("type") == "image"
            for conversation in conversations
            for message in conversation
            for item in message.get("content", [])
            if isinstance(item, dict)
        )
        pixel_values = inputs.get("pixel_values")
        image_grid = inputs.get("image_grid_thw")
        pixel_numel = getattr(pixel_values, "numel", None)
        grid_numel = getattr(image_grid, "numel", None)
        grid_shape = getattr(image_grid, "shape", None)
        missing_pixels = pixel_values is None or (
            callable(pixel_numel) and int(pixel_numel()) == 0
        )
        missing_grid = image_grid is None or (
            callable(grid_numel) and int(grid_numel()) == 0
        )
        wrong_grid_count = bool(
            expected_images
            and grid_shape is not None
            and len(grid_shape) > 0
            and int(grid_shape[0]) != expected_images
        )
        if expected_images and (missing_pixels or missing_grid or wrong_grid_count):
            raise RuntimeError(
                "Qwen image preprocessing returned missing/incomplete pixel_values or "
                "image_grid_thw; "
                "refusing the official script's silent NULL-input fallback"
            )
        return inputs

    embedder._preprocess_inputs = guarded


def square_crop_boxes(width: int, height: int, views: int) -> list[tuple[int, int, int, int]]:
    """Return deterministic square crops spanning the source's long axis."""

    if width < 1 or height < 1:
        raise ValueError(f"image dimensions must be positive, got {(width, height)}")
    if views not in {1, 3}:
        raise ValueError(f"square crop view count must be 1 or 3, got {views}")
    side = min(width, height)
    if views == 3 and max(width, height) > 3 * side:
        raise ValueError(
            "three square crops cannot cover an image whose aspect ratio exceeds 3:1"
        )
    if width >= height:
        extent = width - side
        offsets = [extent // 2] if views == 1 else [0, extent // 2, extent]
        return [(offset, 0, offset + side, side) for offset in offsets]
    extent = height - side
    offsets = [extent // 2] if views == 1 else [0, extent // 2, extent]
    return [(0, offset, side, offset + side) for offset in offsets]


def geometry_views(image: Any, target_size: int, policy: str) -> list[Any]:
    """Create the exact PIL views that define one record's embedding input."""

    from PIL import Image

    if target_size < 1:
        raise ValueError("geometry target size must be positive")
    if policy not in GEOMETRY_VIEW_COUNTS:
        raise ValueError(f"unsupported geometry policy: {policy}")
    if policy == "legacy_preserve_aspect":
        output = image.copy()
        output.thumbnail((target_size, target_size), Image.Resampling.LANCZOS)
        return [output]
    if policy == "square_stretch":
        return [image.resize((target_size, target_size), Image.Resampling.LANCZOS)]
    crop_count = GEOMETRY_VIEW_COUNTS[policy]
    boxes = square_crop_boxes(image.width, image.height, crop_count)
    return [
        image.crop(box).resize((target_size, target_size), Image.Resampling.LANCZOS)
        for box in boxes
    ]


def load_image_bytes(
    encoded_image: bytes, max_edge: int, geometry_policy: str
) -> list[Any]:
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = None
    with io.BytesIO(encoded_image) as payload:
        with Image.open(payload) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            try:
                return geometry_views(image, max_edge, geometry_policy)
            finally:
                image.close()


def load_image(path: str, max_edge: int, geometry_policy: str) -> list[Any]:
    return load_image_bytes(Path(path).read_bytes(), max_edge, geometry_policy)


def try_load_image(
    record: dict[str, Any], max_edge: int, geometry_policy: str
) -> tuple[list[Any] | None, dict[str, Any] | None]:
    image_path = record.get("image_path")
    try:
        if not image_path:
            raise ValueError("record has no image_path")
        # Hash and decode one immutable encoded-byte snapshot. Reading the path
        # once prevents a replacement between a successful hash check and PIL's
        # subsequent open from changing which pixels are embedded.
        encoded_image = Path(str(image_path)).read_bytes()
        expected_sha256 = record.get("proxy_sha256")
        if (
            record.get("schema_version") == "semantic_embedding_input_manifest_v1"
            and expected_sha256 is None
        ):
            raise ValueError("formal embedding record has no proxy_sha256")
        if expected_sha256 is not None:
            expected_sha256 = str(expected_sha256).lower()
            if len(expected_sha256) != 64 or any(
                character not in "0123456789abcdef" for character in expected_sha256
            ):
                raise ValueError("record has an invalid proxy_sha256")
            observed_sha256 = hashlib.sha256(encoded_image).hexdigest()
            if observed_sha256 != expected_sha256:
                raise ValueError(
                    f"proxy SHA-256 mismatch: expected {expected_sha256}, "
                    f"observed {observed_sha256}"
                )
        return load_image_bytes(encoded_image, max_edge, geometry_policy), None
    except Exception as exc:
        return None, {
            "image_id": record.get("image_id"),
            "image_path": image_path,
            "error_type": type(exc).__name__,
            "error_message": str(exc),
        }


def output_paths(output: Path) -> dict[str, Path]:
    return {
        "metadata": output.with_suffix(output.suffix + ".meta.json"),
        "metadata_staging": output.with_suffix(output.suffix + ".meta.json.staging"),
        "progress": output.with_suffix(output.suffix + ".progress.json"),
        "partial": output.with_suffix(output.suffix + ".partial"),
        "errors": output.with_suffix(output.suffix + ".errors.jsonl"),
        "index": output.with_suffix(output.suffix + ".image_ids.jsonl"),
        "index_staging": output.with_suffix(output.suffix + ".image_ids.jsonl.staging"),
        "commit": output.with_suffix(output.suffix + ".commit.json"),
    }


def output_bundle_artifacts(output: Path) -> list[Path]:
    """Return every canonical or atomic-temporary path owned by one store."""

    canonical = [output, *output_paths(output).values()]
    artifacts: list[Path] = []
    seen: set[Path] = set()
    for path in canonical:
        for candidate in (path, path.with_suffix(path.suffix + ".tmp")):
            resolved = candidate.expanduser().resolve()
            if resolved not in seen:
                artifacts.append(resolved)
                seen.add(resolved)
    return artifacts


def output_atomic_temporaries(output: Path) -> list[Path]:
    canonical = [output, *output_paths(output).values()]
    return [
        path.with_suffix(path.suffix + ".tmp").expanduser().resolve(strict=False)
        for path in canonical
    ]


def cleanup_output_atomic_temporaries(output: Path) -> None:
    """Remove non-authoritative atomic-write scratch paths while holding the lock."""

    for path in output_atomic_temporaries(output):
        path.unlink(missing_ok=True)


def bundle_lock_path(output: Path) -> Path:
    lock_root = Path(tempfile.gettempdir()) / f"formation-history-qwen-locks-{os.getuid()}"
    lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_stat = os.stat(lock_root, follow_symlinks=False)
    if (
        not stat.S_ISDIR(root_stat.st_mode)
        or root_stat.st_uid != os.getuid()
        or stat.S_IMODE(root_stat.st_mode) & 0o077
    ):
        raise RuntimeError(f"unsafe Qwen lock directory: {lock_root}")
    key = hashlib.sha256(str(output.expanduser().resolve()).encode("utf-8")).hexdigest()
    return lock_root / f"{key}.lock"


@contextmanager
def hold_bundle_locks(outputs: Sequence[Path]) -> Iterator[None]:
    """Hold non-blocking process locks for every bundle until the operation ends."""

    resolved_outputs = sorted({path.expanduser().resolve() for path in outputs}, key=str)
    with ExitStack() as stack:
        for output in resolved_outputs:
            lock_path = bundle_lock_path(output)
            flags = (
                os.O_RDWR
                | os.O_CREAT
                | getattr(os, "O_CLOEXEC", 0)
                | getattr(os, "O_NOFOLLOW", 0)
            )
            descriptor = os.open(lock_path, flags, 0o600)
            try:
                lock_stat = os.fstat(descriptor)
                if (
                    not stat.S_ISREG(lock_stat.st_mode)
                    or lock_stat.st_uid != os.getuid()
                    or stat.S_IMODE(lock_stat.st_mode) & 0o077
                ):
                    raise RuntimeError(f"unsafe Qwen bundle lock: {lock_path}")
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError(
                        f"another process owns the Qwen output bundle: {output}"
                    ) from exc
            except BaseException:
                os.close(descriptor)
                raise
            stack.callback(os.close, descriptor)
            stack.callback(fcntl.flock, descriptor, fcntl.LOCK_UN)
        yield


def validate_output_bundle_is_disjoint(
    output: Path,
    protected_paths: list[Path],
    *,
    context: str,
    protected_roots: tuple[Path, ...] = (),
) -> None:
    """Reject output aliases before recovery or overwrite can mutate an input."""

    artifacts = output_bundle_artifacts(output)
    protected = {path.expanduser().resolve() for path in protected_paths}
    for artifact in artifacts:
        if artifact in protected:
            raise ValueError(f"{context} output bundle aliases a protected input: {artifact}")
    for root in protected_roots:
        resolved_root = root.expanduser().resolve()
        for artifact in artifacts:
            try:
                artifact.relative_to(resolved_root)
            except ValueError:
                continue
            raise ValueError(
                f"{context} output bundle must be outside protected root "
                f"{resolved_root}: {artifact}"
            )


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def progress_chain_seed(
    extraction_fingerprint_sha256: str,
    shard_start: int,
    shard_end: int,
) -> str:
    return canonical_sha256(
        {
            "schema_version": PROGRESS_CHAIN_SCHEMA,
            "extraction_fingerprint_sha256": extraction_fingerprint_sha256,
            "shard_start": shard_start,
            "shard_end": shard_end,
        }
    )


def extend_progress_chain(
    previous_sha256: str,
    batch_start: int,
    batch_end: int,
    values: np.ndarray,
) -> str:
    if len(previous_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in previous_sha256
    ):
        raise ValueError("progress chain has an invalid previous SHA-256")
    array = np.ascontiguousarray(values, dtype=np.float32)
    if array.ndim != 2 or array.shape[0] != batch_end - batch_start:
        raise ValueError("progress chain batch bounds differ from its array")
    header = json.dumps(
        {
            "schema_version": PROGRESS_CHAIN_SCHEMA,
            "batch_start": batch_start,
            "batch_end": batch_end,
            "shape": list(array.shape),
            "dtype": "float32",
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    digest = hashlib.sha256()
    digest.update(bytes.fromhex(previous_sha256))
    digest.update(header)
    digest.update(array.tobytes(order="C"))
    return digest.hexdigest()


def recompute_progress_chain(
    values: np.ndarray,
    *,
    shard_start: int,
    completed: int,
    shard_end: int,
    batch_size: int,
    extraction_fingerprint_sha256: str,
) -> str:
    chain = progress_chain_seed(
        extraction_fingerprint_sha256,
        shard_start,
        shard_end,
    )
    for batch_start in range(shard_start, completed, batch_size):
        batch_end = min(batch_start + batch_size, completed)
        local_start = batch_start - shard_start
        local_end = batch_end - shard_start
        chain = extend_progress_chain(
            chain,
            batch_start,
            batch_end,
            np.asarray(values[local_start:local_end]),
        )
    return chain


def _replace_staged_artifact(stage: Path, target: Path) -> None:
    os.replace(stage, target)


def _stable_file_measurement(
    path: Path,
) -> tuple[str, tuple[int, int, int, int, int]]:
    """Hash one regular file and bind the digest to a stable path identity."""

    resolved = path.expanduser().resolve(strict=False)
    descriptor = _open_readonly_nofollow(resolved)
    digest = hashlib.sha256()
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"bundle artifact is not a regular file: {resolved}")
        while True:
            chunk = os.read(descriptor, 4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if _identity(before) != _identity(after):
        raise RuntimeError(f"bundle artifact changed while hashing: {resolved}")
    live = os.stat(resolved, follow_symlinks=False)
    if not stat.S_ISREG(live.st_mode) or _identity(live) != _identity(after):
        raise RuntimeError(f"bundle artifact path changed while hashing: {resolved}")
    return digest.hexdigest(), _identity(after)


def _assert_file_identity(
    path: Path,
    expected: tuple[int, int, int, int, int],
    *,
    context: str,
) -> None:
    try:
        observed_stat = os.stat(path.expanduser().resolve(strict=False), follow_symlinks=False)
    except OSError as exc:
        raise RuntimeError(f"{context} disappeared after preflight: {path}") from exc
    if not stat.S_ISREG(observed_stat.st_mode) or _identity(observed_stat) != expected:
        raise RuntimeError(f"{context} changed after preflight: {path}")


def _assert_file_unchanged(
    path: Path,
    expected_identity: tuple[int, int, int, int, int],
    expected_sha256: str,
    *,
    context: str,
) -> None:
    _assert_file_identity(path, expected_identity, context=context)
    observed_sha256, observed_identity = _stable_file_measurement(path)
    if observed_identity != expected_identity or observed_sha256 != expected_sha256:
        raise RuntimeError(f"{context} content changed after preflight: {path}")


def _finish_pending_bundle_commit_locked(output: Path) -> bool:
    """Idempotently finish a metadata-last three-artifact commit journal."""

    paths = output_paths(output)
    journal_path = paths["commit"]
    if not journal_path.is_file():
        return False
    journal_payload, _ = _stable_file_snapshot(journal_path)
    journal = json.loads(
        journal_payload.decode("utf-8"),
        object_pairs_hook=_without_duplicate_json_keys,
    )
    if not isinstance(journal, dict):
        raise ValueError(f"pending bundle commit is not an object: {journal_path}")
    fingerprint = journal.pop("commit_fingerprint_sha256", None)
    if journal.get("schema_version") != BUNDLE_COMMIT_SCHEMA:
        raise ValueError(f"unsupported pending bundle commit: {journal_path}")
    if fingerprint != canonical_sha256(journal):
        raise ValueError(f"corrupt pending bundle commit: {journal_path}")
    if Path(str(journal.get("output_path"))).resolve() != output.resolve():
        raise ValueError(f"pending bundle commit output mismatch: {journal_path}")
    expected_paths = {
        "array": (paths["partial"].resolve(), output.resolve()),
        "index": (paths["index_staging"].resolve(), paths["index"].resolve()),
        "metadata": (
            paths["metadata_staging"].resolve(),
            paths["metadata"].resolve(),
        ),
    }
    artifacts = journal.get("artifacts")
    if (
        not isinstance(artifacts, list)
        or any(not isinstance(row, dict) for row in artifacts)
        or [row.get("name") for row in artifacts]
        != ["array", "index", "metadata"]
    ):
        raise ValueError(f"malformed pending bundle commit: {journal_path}")
    # Validate every artifact before replacing any target.  Without this
    # all-or-nothing preflight, a corrupt later stage could be discovered only
    # after an earlier stage had already overwritten a valid old bundle.
    prepared: list[
        tuple[str, Path, Path, str, tuple[int, int, int, int, int] | None]
    ] = []
    for artifact in artifacts:
        name = artifact["name"]
        expected_stage, expected_target = expected_paths[name]
        if (
            Path(str(artifact.get("stage_path"))).resolve() != expected_stage
            or Path(str(artifact.get("target_path"))).resolve() != expected_target
        ):
            raise ValueError(f"pending bundle commit path mismatch: {journal_path}")
        expected_sha256 = str(artifact.get("sha256") or "")
        if len(expected_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in expected_sha256
        ):
            raise ValueError(f"pending {name} has an invalid SHA-256: {journal_path}")
        if expected_stage.is_file():
            observed_sha256, identity = _stable_file_measurement(expected_stage)
            if observed_sha256 != expected_sha256:
                raise ValueError(f"staged {name} SHA-256 mismatch: {expected_stage}")
            if expected_target.exists() and not expected_target.is_file():
                raise ValueError(f"pending {name} target is not a file: {expected_target}")
            prepared.append(
                (name, expected_stage, expected_target, expected_sha256, identity)
            )
            continue
        if os.path.lexists(expected_stage):
            raise ValueError(f"pending {name} stage is not a file: {expected_stage}")
        if not expected_target.is_file():
            raise ValueError(
                f"pending {name} exists at neither a valid stage nor target: {journal_path}"
            )
        observed_sha256, _ = _stable_file_measurement(expected_target)
        if observed_sha256 != expected_sha256:
            raise ValueError(
                f"pending {name} exists at neither a valid stage nor target: {journal_path}"
            )
        prepared.append((name, expected_stage, expected_target, expected_sha256, None))

    for name, stage, _, _, identity in prepared:
        if identity is not None:
            _assert_file_identity(stage, identity, context=f"staged {name}")
    for name, stage, target, expected_sha256, identity in prepared:
        if identity is not None:
            _assert_file_identity(stage, identity, context=f"staged {name} before replace")
            _replace_staged_artifact(stage, target)
            if _stable_file_measurement(target)[0] != expected_sha256:
                raise RuntimeError(f"committed {name} SHA-256 mismatch: {target}")
    for name, _, target, expected_sha256, _ in prepared:
        if not target.is_file() or _stable_file_measurement(target)[0] != expected_sha256:
            raise RuntimeError(f"committed {name} is missing or corrupt: {target}")
    cleanup_output_atomic_temporaries(output)
    paths["progress"].unlink(missing_ok=True)
    paths["errors"].unlink(missing_ok=True)
    # The journal is the recovery authority and must be removed last. If either
    # cleanup above is interrupted, the next invocation can still finish the
    # already-committed array/index/metadata bundle idempotently.
    journal_path.unlink()
    return True


def finish_pending_bundle_commit(output: Path) -> bool:
    with hold_bundle_locks([output]):
        return _finish_pending_bundle_commit_locked(output)


def finalize_output_bundle(
    output: Path,
    array_stage: Path,
    index_rows: list[dict[str, Any]],
    metadata_builder: Callable[[str, str], dict[str, Any]],
) -> dict[str, Any]:
    """Stage array/index/metadata, journal them, then commit metadata last."""

    paths = output_paths(output)
    if paths["commit"].exists():
        _finish_pending_bundle_commit_locked(output)
    if array_stage.resolve() != paths["partial"].resolve() or not array_stage.is_file():
        raise ValueError(f"array stage is missing or not the canonical partial: {array_stage}")
    paths["index_staging"].unlink(missing_ok=True)
    paths["metadata_staging"].unlink(missing_ok=True)
    write_jsonl(paths["index_staging"], index_rows)
    array_sha256 = sha256_file(array_stage)
    index_file_sha256 = sha256_file(paths["index_staging"])
    metadata = dict(metadata_builder(array_sha256, index_file_sha256))
    metadata["embedding_array_sha256"] = array_sha256
    metadata["image_id_index_file_sha256"] = index_file_sha256
    store_kind = metadata.get("store_kind")
    if store_kind == "shard":
        validate_extraction_metadata(metadata, f"staged shard {output}")
    elif store_kind != "merged":
        raise ValueError(f"staged output has invalid store_kind: {store_kind!r}")
    write_json(paths["metadata_staging"], metadata)
    artifacts = [
        {
            "name": "array",
            "stage_path": str(paths["partial"].resolve()),
            "target_path": str(output.resolve()),
            "sha256": array_sha256,
        },
        {
            "name": "index",
            "stage_path": str(paths["index_staging"].resolve()),
            "target_path": str(paths["index"].resolve()),
            "sha256": index_file_sha256,
        },
        {
            "name": "metadata",
            "stage_path": str(paths["metadata_staging"].resolve()),
            "target_path": str(paths["metadata"].resolve()),
            "sha256": sha256_file(paths["metadata_staging"]),
        },
    ]
    journal = {
        "schema_version": BUNDLE_COMMIT_SCHEMA,
        "output_path": str(output.resolve()),
        "artifacts": artifacts,
    }
    journal["commit_fingerprint_sha256"] = canonical_sha256(journal)
    write_json(paths["commit"], journal)
    _finish_pending_bundle_commit_locked(output)
    return metadata


def validate_extraction_metadata(metadata: dict[str, Any], context: str) -> None:
    if metadata.get("schema_version") != "qwen3_vl_embedding_store_v2":
        raise ValueError(f"{context} has unsupported embedding-store schema")
    if metadata.get("store_kind") != "shard":
        raise ValueError(f"{context} is not a shard embedding store")
    policy = metadata.get("geometry_policy")
    if policy not in GEOMETRY_VIEW_COUNTS:
        raise ValueError(f"{context} has unsupported geometry policy")
    if metadata.get("geometry_policy_version") != GEOMETRY_POLICY_VERSION:
        raise ValueError(f"{context} has incompatible geometry policy version")
    max_edge = int(metadata.get("max_edge", -1))
    if metadata.get("geometry_target_size") != [max_edge, max_edge]:
        raise ValueError(f"{context} has inconsistent geometry target size")
    if metadata.get("geometry_views_per_record") != GEOMETRY_VIEW_COUNTS[policy]:
        raise ValueError(f"{context} has inconsistent geometry view count")
    if metadata.get("view_aggregation") != VIEW_AGGREGATION:
        raise ValueError(f"{context} has incompatible view aggregation")
    if metadata.get("strict_image_preprocess_guard") != STRICT_IMAGE_PREPROCESS_GUARD:
        raise ValueError(f"{context} lacks the strict image preprocess guard")
    batch_size = metadata.get("batch_size")
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError(f"{context} has an invalid batch size")
    if metadata.get("batch_fallback_policy") != BATCH_FALLBACK_POLICY:
        raise ValueError(f"{context} has an incompatible batch fallback policy")
    if metadata.get("progress_chain_schema_version") != PROGRESS_CHAIN_SCHEMA:
        raise ValueError(f"{context} has an incompatible progress-chain schema")
    contract_sha256 = _contract_sha256(
        metadata.get("extraction_contract_sha256"),
        f"{context} extraction contract SHA-256",
    )
    for field in (
        "extraction_contract_id",
        "extraction_contract_run_id",
        "extraction_contract_run_kind",
    ):
        if not isinstance(metadata.get(field), str) or not metadata[field].strip():
            raise ValueError(f"{context} has no {field}")
    if contract_sha256 == "0" * 64:
        if (
            metadata.get("extraction_contract_path") is not None
            or metadata["extraction_contract_run_kind"] != "uncontracted_diagnostic"
        ):
            raise ValueError(f"{context} has an inconsistent diagnostic contract binding")
    elif not isinstance(metadata.get("extraction_contract_path"), str):
        raise ValueError(f"{context} has no extraction contract path")
    progress_chain_sha256 = metadata.get("completed_progress_chain_sha256")
    if (
        not isinstance(progress_chain_sha256, str)
        or len(progress_chain_sha256) != 64
        or any(
            character not in "0123456789abcdef"
            for character in progress_chain_sha256
        )
    ):
        raise ValueError(f"{context} has no valid completed progress-chain SHA-256")
    model_bundle = metadata.get("model_bundle_manifest")
    if not isinstance(model_bundle, list) or not model_bundle:
        raise ValueError(f"{context} has no model bundle manifest")
    if any(not isinstance(row, dict) for row in model_bundle):
        raise ValueError(f"{context} has a malformed model bundle manifest")
    relative_paths = [row.get("relative_path") for row in model_bundle]
    if (
        any(not isinstance(path, str) or not path for path in relative_paths)
        or relative_paths != sorted(set(relative_paths))
        or any(
            not isinstance(row.get("size_bytes"), int)
            or row["size_bytes"] < 0
            or not isinstance(row.get("sha256"), str)
            or len(row["sha256"]) != 64
            for row in model_bundle
        )
    ):
        raise ValueError(f"{context} has a malformed model bundle manifest")
    if metadata.get("model_bundle_sha256") != canonical_sha256(model_bundle):
        raise ValueError(f"{context} has a stale model bundle fingerprint")
    if metadata.get("model_script_sha256") != bundle_file_sha256(
        model_bundle, "scripts/qwen3_vl_embedding.py"
    ):
        raise ValueError(f"{context} model script is inconsistent with its bundle")
    if metadata.get("model_weights_sha256") != bundle_file_sha256(
        model_bundle, "model.safetensors"
    ):
        raise ValueError(f"{context} model weights are inconsistent with their bundle")
    for field in ("software_environment", "accelerator_compatibility"):
        value = metadata.get(field)
        if not isinstance(value, dict):
            raise ValueError(f"{context} has no {field} mapping")
        if metadata.get(f"{field}_sha256") != canonical_sha256(value):
            raise ValueError(f"{context} has a stale {field} fingerprint")
    try:
        expected_fingerprint = canonical_sha256(
            {key: metadata[key] for key in EXTRACTION_FINGERPRINT_KEYS}
        )
    except KeyError as exc:
        raise ValueError(f"{context} lacks extraction fingerprint field {exc.args[0]}") from exc
    if metadata.get("extraction_fingerprint_sha256") != expected_fingerprint:
        raise ValueError(f"{context} has a stale extraction fingerprint")
    array_sha256 = metadata.get("embedding_array_sha256")
    if (
        not isinstance(array_sha256, str)
        or len(array_sha256) != 64
        or any(character not in "0123456789abcdef" for character in array_sha256)
    ):
        raise ValueError(f"{context} has no valid embedding array SHA-256")
    index_file_sha256 = metadata.get("image_id_index_file_sha256")
    if (
        not isinstance(index_file_sha256, str)
        or len(index_file_sha256) != 64
        or any(character not in "0123456789abcdef" for character in index_file_sha256)
    ):
        raise ValueError(f"{context} has no valid image-id index file SHA-256")


def manifest_image_ids(records: list[dict[str, Any]]) -> list[str]:
    image_ids: list[str] = []
    for index, record in enumerate(records):
        image_id = str(record.get("image_id") or "").strip()
        if not image_id:
            raise ValueError(f"manifest record {index} has no image_id")
        image_ids.append(image_id)
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("manifest contains duplicate image IDs")
    return image_ids


def image_id_index_rows(image_ids: list[str], start: int = 0) -> list[dict[str, Any]]:
    return [
        {
            "embedding_index": offset,
            "manifest_index": start + offset,
            "image_id": image_id,
        }
        for offset, image_id in enumerate(image_ids)
    ]


def validate_embedding_array(
    values: np.ndarray,
    *,
    expected_rows: int,
    expected_dimension: int,
    context: str,
) -> None:
    if values.shape != (expected_rows, expected_dimension):
        raise ValueError(
            f"{context} has shape {values.shape}; expected "
            f"({expected_rows}, {expected_dimension})"
        )
    if values.dtype != np.float32:
        raise ValueError(f"{context} has dtype {values.dtype}; expected float32")
    for offset in range(0, expected_rows, 1024):
        chunk = np.asarray(values[offset : offset + 1024])
        if not np.isfinite(chunk).all():
            raise ValueError(f"{context} contains non-finite values")
        norms = np.linalg.norm(chunk, axis=1)
        if not np.allclose(norms, 1.0, rtol=1e-4, atol=1e-5):
            raise ValueError(f"{context} contains non-unit embeddings")


def contiguous_valid_rows(values: np.ndarray) -> int:
    """Return the number of finite, unit-normalized rows before the first hole."""

    for offset in range(values.shape[0]):
        row = np.asarray(values[offset])
        if not np.isfinite(row).all():
            return offset
        norm = float(np.linalg.norm(row))
        if not np.isclose(norm, 1.0, rtol=1e-4, atol=1e-5):
            return offset
    return int(values.shape[0])


def embed_valid_batch(embedder: Any, images: list[Any], instruction: str) -> np.ndarray:
    inputs = [{"image": image, "instruction": instruction} for image in images]
    embeddings = embedder.process(inputs, normalize=True)
    values = np.asarray(embeddings.detach().float().cpu().numpy(), dtype=np.float32)
    if values.ndim != 2 or values.shape[0] != len(images):
        raise ValueError(
            f"embedder returned shape {values.shape} for {len(images)} input images"
        )
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    values = values / np.clip(norms, 1e-12, None)
    if not np.isfinite(values).all() or np.any(np.linalg.norm(values, axis=1) < 0.999):
        raise ValueError("embedder returned non-finite or zero-norm embeddings")
    return values.astype(np.float32, copy=False)


def embed_batch_with_fallback(
    embedder: Any,
    images: list[Any],
    instruction: str,
    embedding_dimension: int,
) -> tuple[np.ndarray, dict[int, Exception]]:
    """Embed one view per record, isolating failures without changing ordering."""

    array = np.full((len(images), embedding_dimension), np.nan, dtype=np.float32)
    failures: dict[int, Exception] = {}
    batch_error: Exception | None = None
    try:
        values = embed_valid_batch(embedder, images, instruction)
        if values.shape != (len(images), embedding_dimension):
            raise ValueError(
                f"unexpected embedding shape {values.shape}; expected "
                f"({len(images)}, {embedding_dimension})"
            )
        array[:] = values
        return array, failures
    except Exception as exc:
        batch_error = exc
        if len(images) == 1:
            raise
    for index, image in enumerate(images):
        try:
            value = embed_valid_batch(embedder, [image], instruction)
            if value.shape != (1, embedding_dimension):
                raise ValueError(
                    f"unexpected single embedding shape {value.shape}; "
                    f"expected (1, {embedding_dimension})"
                )
            array[index] = value[0]
        except Exception as exc:
            failures[index] = exc
    if not failures:
        raise RuntimeError(
            "batch embedding failed although every singleton retry succeeded; "
            "reduce --batch-size and restart the shard so batch shape is explicit"
        ) from batch_error
    return array, failures


def embed_record_views(
    embedder: Any,
    record_views: list[list[Any]],
    instruction: str,
    embedding_dimension: int,
) -> tuple[np.ndarray, dict[int, dict[str, Any]]]:
    """Embed a fixed number of square views and return one unit vector per record."""

    if not record_views:
        return np.empty((0, embedding_dimension), dtype=np.float32), {}
    view_counts = {len(views) for views in record_views}
    if len(view_counts) != 1 or not view_counts or next(iter(view_counts)) < 1:
        raise ValueError("every record must have the same positive number of geometry views")
    views_per_record = next(iter(view_counts))
    cube = np.full(
        (len(record_views), views_per_record, embedding_dimension),
        np.nan,
        dtype=np.float32,
    )
    failures: dict[int, dict[str, Any]] = {}
    # Keep each model call at the requested record-batch size. A three-crop
    # policy therefore costs three calls rather than tripling peak batch memory.
    for view_index in range(views_per_record):
        images = [views[view_index] for views in record_views]
        values, view_failures = embed_batch_with_fallback(
            embedder, images, instruction, embedding_dimension
        )
        cube[:, view_index] = values
        for record_offset, exc in view_failures.items():
            failures.setdefault(
                record_offset,
                {
                    "geometry_view_index": view_index,
                    "error_type": type(exc).__name__,
                    "error_message": str(exc),
                },
            )
    output = np.full((len(record_views), embedding_dimension), np.nan, dtype=np.float32)
    valid = np.isfinite(cube).all(axis=(1, 2))
    if np.any(valid):
        means = cube[valid].mean(axis=1, dtype=np.float32)
        norms = np.linalg.norm(means, axis=1, keepdims=True)
        nonzero = norms[:, 0] > 1e-12
        valid_indices = np.flatnonzero(valid)
        output[valid_indices[nonzero]] = means[nonzero] / norms[nonzero]
        for record_offset in valid_indices[~nonzero]:
            failures[int(record_offset)] = {
                "geometry_view_index": None,
                "error_type": "ValueError",
                "error_message": "geometry-view mean has zero norm",
            }
    return output, failures


def extract(args: argparse.Namespace) -> dict[str, Any]:
    with hold_bundle_locks([args.output]):
        return _extract_locked(args)


def _extract_locked(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = args.manifest.expanduser().resolve(strict=False)
    manifest_payload, manifest_identity = _stable_file_snapshot(manifest_path)
    manifest_sha256 = hashlib.sha256(manifest_payload).hexdigest()
    records = _jsonl_from_bytes(manifest_payload, manifest_path)
    image_ids = manifest_image_ids(records)
    end = len(records) if args.end is None else args.end
    if not 0 <= args.start < end <= len(records):
        raise ValueError(f"invalid shard [{args.start}, {end}) for {len(records)} records")
    if args.batch_size < 1:
        raise ValueError("batch size must be positive")
    if args.workers < 1:
        raise ValueError("workers must be positive")
    if args.max_edge < 64 or args.max_edge % 32 != 0:
        raise ValueError(
            "max edge must be at least 64 and a multiple of Qwen's 32-pixel image factor"
        )
    if args.max_pixels < args.max_edge * args.max_edge:
        raise ValueError(
            "max pixels must be at least max_edge squared so the fixed square input is not "
            "silently resized"
        )
    if args.geometry_policy not in GEOMETRY_VIEW_COUNTS:
        raise ValueError(f"unsupported geometry policy: {args.geometry_policy}")

    model_path = args.model_path.expanduser().resolve(strict=False)
    model_script = model_path / "scripts" / "qwen3_vl_embedding.py"
    model_weights = model_path / "model.safetensors"
    model_bundle, model_identities = build_model_bundle_snapshot(model_path)
    extractor_path = Path(__file__).resolve()
    extractor_sha256, extractor_identity = _stable_file_measurement(extractor_path)
    contract_binding = _validate_extract_contract(
        args,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        records=records,
        image_ids=image_ids,
        extractor_path=extractor_path,
        extractor_sha256=extractor_sha256,
        model_path=model_path,
        model_bundle=model_bundle,
        start=args.start,
        end=end,
    )
    protected_inputs = [
        manifest_path,
        extractor_path,
        *(model_path / row["relative_path"] for row in model_bundle),
        *(
            Path(str(record["image_path"]))
            for record in records
            if record.get("image_path")
        ),
    ]
    if contract_binding["path"] is not None:
        protected_inputs.append(contract_binding["path"])
        protected_inputs.extend(contract_binding["protected_paths"])
    validate_output_bundle_is_disjoint(
        args.output,
        protected_inputs,
        context="extract",
        protected_roots=(model_path,),
    )
    cleanup_output_atomic_temporaries(args.output)
    _finish_pending_bundle_commit_locked(args.output)
    shard_index_rows = image_id_index_rows(image_ids[args.start:end], args.start)
    import torch

    software = software_environment(torch)
    accelerator_compatibility, accelerator_observation = accelerator_environment(torch)
    if contract_binding["contract"] is not None:
        runtime = contract_binding["runtime"]
        if software != runtime["software_environment"]:
            raise ValueError("running software environment differs from the contract")
        if accelerator_compatibility != runtime["accelerator_compatibility"]:
            raise ValueError("running accelerator class differs from the contract")
    metadata = {
        "schema_version": "qwen3_vl_embedding_store_v2",
        "store_kind": "shard",
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha256,
        "manifest_record_count": len(records),
        "manifest_image_ids_sha256": canonical_sha256(image_ids),
        "model_path": str(model_path),
        "extractor_sha256": extractor_sha256,
        "model_script_sha256": bundle_file_sha256(
            model_bundle, model_script.relative_to(model_path).as_posix()
        ),
        "model_weights_sha256": bundle_file_sha256(
            model_bundle, model_weights.relative_to(model_path).as_posix()
        ),
        "model_bundle_manifest": model_bundle,
        "model_bundle_sha256": canonical_sha256(model_bundle),
        "instruction": args.instruction,
        "dtype": args.dtype,
        "storage_dtype": "float32",
        "attn_implementation": args.attn_implementation,
        "batch_size": args.batch_size,
        "batch_fallback_policy": BATCH_FALLBACK_POLICY,
        "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
        "extraction_contract_path": (
            str(contract_binding["path"])
            if contract_binding["path"] is not None
            else None
        ),
        "extraction_contract_sha256": contract_binding["sha256"],
        "extraction_contract_id": contract_binding["contract_id"],
        "extraction_contract_run_id": contract_binding["run_id"],
        "extraction_contract_run_kind": contract_binding["run_kind"],
        "max_edge": args.max_edge,
        "max_pixels": args.max_pixels,
        "geometry_policy": args.geometry_policy,
        "geometry_policy_version": GEOMETRY_POLICY_VERSION,
        "geometry_target_size": [args.max_edge, args.max_edge],
        "geometry_views_per_record": GEOMETRY_VIEW_COUNTS[args.geometry_policy],
        "view_aggregation": VIEW_AGGREGATION,
        "strict_image_preprocess_guard": STRICT_IMAGE_PREPROCESS_GUARD,
        "software_environment": software,
        "software_environment_sha256": canonical_sha256(software),
        "accelerator_compatibility": accelerator_compatibility,
        "accelerator_compatibility_sha256": canonical_sha256(accelerator_compatibility),
        "accelerator_observation": accelerator_observation,
        "decode_workers": args.workers,
        "normalized": True,
        "embedding_dimension": 2048,
        "shard_start": args.start,
        "shard_end": end,
        "shard_record_count": end - args.start,
        "shard_image_ids_sha256": canonical_sha256(image_ids[args.start:end]),
        "image_id_index_sha256": canonical_sha256(shard_index_rows),
    }
    metadata["extraction_fingerprint_sha256"] = canonical_sha256(
        {key: metadata[key] for key in EXTRACTION_FINGERPRINT_KEYS}
    )
    progress_chain = progress_chain_seed(
        metadata["extraction_fingerprint_sha256"],
        args.start,
        end,
    )
    paths = output_paths(args.output)
    if args.overwrite:
        for path in (
            paths["partial"],
            paths["progress"],
            paths["errors"],
            paths["index_staging"],
            paths["metadata_staging"],
        ):
            path.unlink(missing_ok=True)
    else:
        # Stages written before a commit journal are uncommitted scratch. The
        # canonical partial/progress pair remains the only resumable state.
        paths["index_staging"].unlink(missing_ok=True)
        paths["metadata_staging"].unlink(missing_ok=True)
    if not args.overwrite and args.output.is_file() and paths["metadata"].is_file():
        residual_work = [
            path
            for path in (
                paths["partial"],
                paths["progress"],
                paths["errors"],
                paths["index_staging"],
                paths["metadata_staging"],
                paths["commit"],
            )
            if path.exists()
        ]
        if residual_work:
            raise ValueError(
                "complete output bundle retains working artifacts; use --overwrite: "
                + ", ".join(str(path) for path in residual_work)
            )
        metadata_payload, _ = _stable_file_snapshot(paths["metadata"])
        existing = json.loads(
            metadata_payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
        validate_extraction_metadata(existing, f"existing output {args.output}")
        expected_keys = (
            "store_kind", "manifest_sha256", "extractor_sha256", "model_script_sha256",
            "model_weights_sha256", "model_bundle_sha256", "instruction", "dtype",
            "attn_implementation", "batch_size", "batch_fallback_policy",
            "progress_chain_schema_version",
            "extraction_contract_sha256", "extraction_contract_run_id",
            "extraction_contract_run_kind",
            "max_edge", "max_pixels", "shard_start", "shard_end",
            "geometry_policy", "geometry_policy_version", "geometry_target_size",
            "geometry_views_per_record", "view_aggregation", "strict_image_preprocess_guard",
            "software_environment_sha256", "accelerator_compatibility_sha256",
            "manifest_image_ids_sha256", "shard_image_ids_sha256",
            "storage_dtype", "image_id_index_sha256",
            "extraction_fingerprint_sha256",
        )
        if all(existing.get(key) == metadata[key] for key in expected_keys):
            array_payload, _ = _stable_file_snapshot(args.output)
            if hashlib.sha256(array_payload).hexdigest() != existing["embedding_array_sha256"]:
                raise ValueError(f"existing output array SHA-256 mismatch: {args.output}")
            values = np.load(io.BytesIO(array_payload), allow_pickle=False)
            validate_embedding_array(
                values,
                expected_rows=end - args.start,
                expected_dimension=int(existing["embedding_dimension"]),
                context=f"existing output {args.output}",
            )
            expected_progress_chain = recompute_progress_chain(
                values,
                shard_start=args.start,
                completed=end,
                shard_end=end,
                batch_size=args.batch_size,
                extraction_fingerprint_sha256=existing[
                    "extraction_fingerprint_sha256"
                ],
            )
            if existing["completed_progress_chain_sha256"] != expected_progress_chain:
                raise ValueError(
                    f"existing output has a stale progress chain: {args.output}"
                )
            if int(existing.get("failed_record_count", -1)) != 0:
                raise ValueError(f"existing output metadata records failures: {args.output}")
            if not paths["index"].is_file():
                raise ValueError(f"existing output has a missing or stale image-id index: {args.output}")
            index_payload, _ = _stable_file_snapshot(paths["index"])
            if (
                hashlib.sha256(index_payload).hexdigest()
                != existing["image_id_index_file_sha256"]
                or _jsonl_from_bytes(index_payload, paths["index"]) != shard_index_rows
            ):
                raise ValueError(
                    f"existing output has a missing or stale image-id index: {args.output}"
                )
            _assert_file_unchanged(
                manifest_path,
                manifest_identity,
                manifest_sha256,
                context="embedding manifest before existing-output reuse",
            )
            _assert_file_unchanged(
                extractor_path,
                extractor_identity,
                extractor_sha256,
                context="extractor before existing-output reuse",
            )
            assert_model_bundle_unchanged(
                model_path,
                model_identities,
                context="before existing-output reuse",
            )
            if contract_binding["path"] is not None:
                _assert_file_unchanged(
                    contract_binding["path"],
                    contract_binding["identity"],
                    contract_binding["sha256"],
                    context="extraction contract before existing-output reuse",
                )
                for support_path, support_sha256, support_identity in contract_binding[
                    "protected_snapshots"
                ]:
                    _assert_file_unchanged(
                        support_path,
                        support_identity,
                        support_sha256,
                        context="contract support file before existing-output reuse",
                    )
            return {"status": "already_complete", "output": str(args.output), **existing}
        raise ValueError(f"existing output has incompatible metadata: {args.output}")
    if not args.overwrite and any(
        path.exists() for path in (args.output, paths["metadata"], paths["index"])
    ):
        raise FileExistsError(
            f"final output bundle is incomplete; use --overwrite: {args.output}"
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    completed = args.start
    errors: dict[int, dict[str, Any]] = {}
    partial_exists = paths["partial"].is_file()
    progress_exists = paths["progress"].is_file()
    if partial_exists and not progress_exists:
        # A process can stop after the newly initialized NaN array is flushed
        # but before the first progress record is atomically installed. Recover
        # only that exact empty state; any finite/partially initialized content
        # remains ambiguous and requires an explicit overwrite.
        try:
            orphan = np.load(paths["partial"], mmap_mode="r+", allow_pickle=False)
        except Exception as exc:
            raise ValueError(
                f"partial without progress is not a valid initialized array: "
                f"{paths['partial']}"
            ) from exc
        expected_shape = (end - args.start, metadata["embedding_dimension"])
        safe_empty = orphan.shape == expected_shape and orphan.dtype == np.float32
        if safe_empty:
            for offset in range(0, orphan.shape[0], 1024):
                if not np.isnan(np.asarray(orphan[offset : offset + 1024])).all():
                    safe_empty = False
                    break
        del orphan
        if not safe_empty or paths["errors"].exists():
            raise ValueError(
                f"partial without progress is not safely recoverable; use --overwrite: "
                f"{paths['partial']}"
            )
        write_json(
            paths["progress"],
            {
                "manifest_sha256": metadata["manifest_sha256"],
                "model_weights_sha256": metadata["model_weights_sha256"],
                "extraction_fingerprint_sha256": metadata[
                    "extraction_fingerprint_sha256"
                ],
                "shard_start": args.start,
                "shard_end": end,
                "completed": args.start,
                "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
                "completed_progress_chain_sha256": progress_chain,
                "failed_record_count": 0,
                "elapsed_seconds": 0.0,
                "state": "recovered_initialized",
            },
        )
        progress_exists = True
    if progress_exists and not partial_exists:
        raise ValueError(
            f"partial/progress pair is incomplete; use --overwrite: {paths['partial']}"
        )
    if partial_exists and progress_exists:
        progress_payload, _ = _stable_file_snapshot(paths["progress"])
        progress = json.loads(
            progress_payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
        expected = (metadata["extraction_fingerprint_sha256"], args.start, end)
        observed = (
            progress.get("extraction_fingerprint_sha256"),
            progress.get("shard_start"),
            progress.get("shard_end"),
        )
        if observed != expected:
            raise ValueError(f"stale partial output: {paths['partial']}")
        completed = int(progress["completed"])
        if not args.start <= completed <= end:
            raise ValueError(f"partial progress is outside shard bounds: {completed}")
        if completed != end and (completed - args.start) % args.batch_size:
            raise ValueError(f"partial progress is not batch-aligned: {completed}")
        store = np.lib.format.open_memmap(
            paths["partial"], mode="r+", dtype=np.float32,
            shape=(end - args.start, metadata["embedding_dimension"]),
        )
        if store.shape != (end - args.start, metadata["embedding_dimension"]):
            raise ValueError(f"partial output has unexpected shape {store.shape}")
        if store.dtype != np.float32:
            raise ValueError(f"partial output has unexpected dtype {store.dtype}")
        if paths["errors"].is_file():
            errors = {int(row["record_index"]): row for row in read_jsonl(paths["errors"])}
        valid_rows = contiguous_valid_rows(store)
        claimed_rows = completed - args.start
        if valid_rows < claimed_rows:
            raise ValueError(
                f"partial progress claims {claimed_rows} rows but only {valid_rows} are valid"
            )
        observed_chain = progress.get("completed_progress_chain_sha256")
        recomputed_chain = recompute_progress_chain(
            store,
            shard_start=args.start,
            completed=completed,
            shard_end=end,
            batch_size=args.batch_size,
            extraction_fingerprint_sha256=metadata[
                "extraction_fingerprint_sha256"
            ],
        )
        if (
            progress.get("progress_chain_schema_version") != PROGRESS_CHAIN_SCHEMA
            or observed_chain != recomputed_chain
        ):
            raise ValueError(f"partial progress chain differs: {paths['partial']}")
        progress_chain = recomputed_chain
        # Rows after completed may have been flushed before an interrupted
        # progress update. Recompute them to keep resume semantics unambiguous.
        if claimed_rows < store.shape[0]:
            store[claimed_rows:] = np.nan
            store.flush()
    else:
        # Do not create a partial artifact before model initialization succeeds;
        # otherwise an initialization error leaves an orphan without progress.
        store = None

    dtype = getattr(torch, args.dtype)
    assert_model_bundle_unchanged(model_path, model_identities, context="before import")
    embedder_class = load_embedder_class(model_path)
    embedder = embedder_class(
        str(model_path),
        max_pixels=args.max_pixels,
        torch_dtype=dtype,
        attn_implementation=args.attn_implementation,
    )
    assert_model_bundle_unchanged(
        model_path, model_identities, context="after model initialization"
    )
    _assert_file_unchanged(
        manifest_path,
        manifest_identity,
        manifest_sha256,
        context="embedding manifest",
    )
    _assert_file_unchanged(
        extractor_path,
        extractor_identity,
        extractor_sha256,
        context="extractor",
    )
    install_strict_image_preprocess_guard(embedder)
    if store is None:
        store = np.lib.format.open_memmap(
            paths["partial"], mode="w+", dtype=np.float32,
            shape=(end - args.start, metadata["embedding_dimension"]),
        )
        store[:] = np.nan
        store.flush()
        write_json(
            paths["progress"],
            {
                "manifest_sha256": metadata["manifest_sha256"],
                "model_weights_sha256": metadata["model_weights_sha256"],
                "extraction_fingerprint_sha256": metadata[
                    "extraction_fingerprint_sha256"
                ],
                "shard_start": args.start,
                "shard_end": end,
                "completed": args.start,
                "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
                "completed_progress_chain_sha256": progress_chain,
                "failed_record_count": 0,
                "elapsed_seconds": 0.0,
                "state": "initialized",
            },
        )

    started = time.time()
    executor = ThreadPoolExecutor(max_workers=args.workers) if args.workers > 1 else None
    try:
        for batch_start in range(completed, end, args.batch_size):
            batch_end = min(batch_start + args.batch_size, end)
            batch = records[batch_start:batch_end]
            # A failed batch is retried in full. Remove its stale ledger rows;
            # current failures will be written back below.
            for record_index in range(batch_start, batch_end):
                errors.pop(record_index, None)
            if errors:
                write_jsonl(paths["errors"], [errors[index] for index in sorted(errors)])
            else:
                paths["errors"].unlink(missing_ok=True)
            if executor:
                loaded = list(
                    executor.map(
                        lambda record: try_load_image(
                            record, args.max_edge, args.geometry_policy
                        ),
                        batch,
                    )
                )
            else:
                loaded = [
                    try_load_image(record, args.max_edge, args.geometry_policy)
                    for record in batch
                ]
            valid_record_views: list[list[Any]] = []
            valid_offsets: list[int] = []
            for offset, (views, error) in enumerate(loaded):
                if views is None:
                    record_index = batch_start + offset
                    errors[record_index] = {"record_index": record_index, **(error or {})}
                    continue
                valid_record_views.append(views)
                valid_offsets.append(offset)

            array = np.full(
                (len(batch), metadata["embedding_dimension"]), np.nan, dtype=np.float32
            )
            if valid_record_views:
                try:
                    values, embedding_failures = embed_record_views(
                        embedder,
                        valid_record_views,
                        args.instruction,
                        metadata["embedding_dimension"],
                    )
                    array[valid_offsets] = values
                    for valid_offset, failure in embedding_failures.items():
                        offset = valid_offsets[valid_offset]
                        record_index = batch_start + offset
                        record = batch[offset]
                        errors[record_index] = {
                            "record_index": record_index,
                            "image_id": record.get("image_id"),
                            "image_path": record.get("image_path"),
                            **failure,
                        }
                finally:
                    for views in valid_record_views:
                        for image in views:
                            image.close()

            batch_failed = [
                batch_start + offset
                for offset in range(len(batch))
                if not np.isfinite(array[offset]).all()
            ]
            if batch_failed:
                if errors:
                    write_jsonl(paths["errors"], [errors[index] for index in sorted(errors)])
                write_json(
                    paths["progress"],
                    {
                        "manifest_sha256": metadata["manifest_sha256"],
                        "model_weights_sha256": metadata["model_weights_sha256"],
                        "extraction_fingerprint_sha256": metadata[
                            "extraction_fingerprint_sha256"
                        ],
                        "shard_start": args.start,
                        "shard_end": end,
                        "completed": batch_start,
                        "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
                        "completed_progress_chain_sha256": progress_chain,
                        "failed_record_count": len(errors),
                        "elapsed_seconds": time.time() - started,
                    },
                )
                raise RuntimeError(
                    f"embedding failed for {len(batch_failed)} records in batch "
                    f"[{batch_start}, {batch_end}); partial shard retained for retry"
                )
            local_start = batch_start - args.start
            store[local_start : local_start + len(batch)] = array
            store.flush()
            progress_chain = extend_progress_chain(
                progress_chain,
                batch_start,
                batch_end,
                array,
            )
            if errors:
                write_jsonl(paths["errors"], [errors[index] for index in sorted(errors)])
            write_json(
                paths["progress"],
                {
                    "manifest_sha256": metadata["manifest_sha256"],
                    "model_weights_sha256": metadata["model_weights_sha256"],
                    "extraction_fingerprint_sha256": metadata[
                        "extraction_fingerprint_sha256"
                    ],
                    "shard_start": args.start,
                    "shard_end": end,
                    "completed": batch_end,
                    "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
                    "completed_progress_chain_sha256": progress_chain,
                    "failed_record_count": len(errors),
                    "elapsed_seconds": time.time() - started,
                },
            )
            if batch_end == end or (batch_end - args.start) % (args.batch_size * 10) == 0:
                print(
                    json.dumps(
                        {
                            "completed": batch_end,
                            "shard_end": end,
                            "failed": len(errors),
                            "elapsed_seconds": round(time.time() - started, 1),
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
    finally:
        if executor:
            executor.shutdown(wait=True, cancel_futures=True)

    del store
    completed_values = np.load(paths["partial"], mmap_mode="r")
    validate_embedding_array(
        completed_values,
        expected_rows=end - args.start,
        expected_dimension=metadata["embedding_dimension"],
        context=f"completed shard {paths['partial']}",
    )
    del completed_values
    if errors:
        raise RuntimeError("completed shard retains an error ledger")
    metadata["failed_record_count"] = 0
    metadata["record_count"] = end - args.start
    metadata["completed_progress_chain_sha256"] = progress_chain
    metadata["image_id_index_path"] = str(paths["index"])
    metadata["completed_at_unix"] = time.time()
    _assert_file_unchanged(
        manifest_path,
        manifest_identity,
        manifest_sha256,
        context="embedding manifest before commit",
    )
    _assert_file_unchanged(
        extractor_path,
        extractor_identity,
        extractor_sha256,
        context="extractor before commit",
    )
    assert_model_bundle_unchanged(model_path, model_identities, context="before commit")
    if contract_binding["path"] is not None:
        _assert_file_unchanged(
            contract_binding["path"],
            contract_binding["identity"],
            contract_binding["sha256"],
            context="extraction contract before commit",
        )
        for support_path, support_sha256, support_identity in contract_binding[
            "protected_snapshots"
        ]:
            _assert_file_unchanged(
                support_path,
                support_identity,
                support_sha256,
                context="contract support file before commit",
            )
    metadata = finalize_output_bundle(
        args.output,
        paths["partial"],
        shard_index_rows,
        lambda array_sha256, index_file_sha256: {
            **metadata,
            "embedding_array_sha256": array_sha256,
            "image_id_index_file_sha256": index_file_sha256,
        },
    )
    return {"status": "complete", "output": str(args.output), **metadata}


def merge(args: argparse.Namespace) -> dict[str, Any]:
    with hold_bundle_locks([args.output, *args.parts]):
        return _merge_locked(args)


def _merge_locked(args: argparse.Namespace) -> dict[str, Any]:
    if not args.parts:
        raise ValueError("at least one embedding part is required")
    merger_path = Path(__file__).resolve()
    merger_sha256, merger_identity = _stable_file_measurement(merger_path)
    protected_inputs = [args.manifest]
    for part in args.parts:
        protected_inputs.extend(output_bundle_artifacts(part))
    validate_output_bundle_is_disjoint(
        args.output,
        protected_inputs,
        context="merge",
    )
    cleanup_output_atomic_temporaries(args.output)
    _finish_pending_bundle_commit_locked(args.output)
    manifest_path = args.manifest.expanduser().resolve(strict=False)
    manifest_payload, manifest_identity = _stable_file_snapshot(manifest_path)
    manifest_sha256 = hashlib.sha256(manifest_payload).hexdigest()
    records = _jsonl_from_bytes(manifest_payload, manifest_path)
    image_ids = manifest_image_ids(records)
    parts: list[PartSnapshot] = []
    for configured_part in args.parts:
        part = configured_part.expanduser().resolve(strict=False)
        part_paths = output_paths(part)
        metadata_path = part_paths["metadata"]
        index_path = part_paths["index"]
        if not part.is_file() or not metadata_path.is_file() or not index_path.is_file():
            raise FileNotFoundError(f"part or metadata is missing: {part}")
        working_artifacts = [
            part_paths[name]
            for name in (
                "partial",
                "progress",
                "errors",
                "metadata_staging",
                "index_staging",
                "commit",
            )
            if part_paths[name].exists()
        ]
        if working_artifacts:
            if part_paths["errors"] in working_artifacts:
                raise ValueError(
                    f"part has an error ledger working artifact: {part_paths['errors']}"
                )
            raise ValueError(
                f"part retains working/commit artifacts: "
                + ", ".join(str(path) for path in working_artifacts)
            )
        metadata_payload, metadata_identity = _stable_file_snapshot(metadata_path)
        metadata = json.loads(
            metadata_payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
        validate_extraction_metadata(metadata, f"embedding part {part}")
        array_payload, array_identity = _stable_file_snapshot(part)
        if hashlib.sha256(array_payload).hexdigest() != metadata["embedding_array_sha256"]:
            raise ValueError(f"embedding array SHA-256 mismatch: {part}")
        index_payload, index_identity = _stable_file_snapshot(index_path)
        if metadata.get("manifest_sha256") != manifest_sha256:
            raise ValueError(f"manifest fingerprint mismatch: {part}")
        if metadata.get("manifest_image_ids_sha256") != canonical_sha256(image_ids):
            raise ValueError(f"manifest image-id fingerprint mismatch: {part}")
        if int(metadata.get("manifest_record_count", -1)) != len(records):
            raise ValueError(f"manifest record count mismatch: {part}")
        if int(metadata.get("failed_record_count", -1)) != 0:
            raise ValueError(f"part metadata records failures: {part}")
        parts.append(
            PartSnapshot(
                metadata=metadata,
                path=part,
                array_payload=array_payload,
                array_identity=array_identity,
                metadata_path=metadata_path,
                metadata_payload=metadata_payload,
                metadata_identity=metadata_identity,
                index_path=index_path,
                index_payload=index_payload,
                index_identity=index_identity,
            )
        )
    contract_binding = _validate_merge_contract(
        args,
        manifest_path=manifest_path,
        manifest_sha256=manifest_sha256,
        records=records,
        image_ids=image_ids,
        merger_path=merger_path,
        merger_sha256=merger_sha256,
        parts=parts,
    )
    if contract_binding["path"] is not None:
        validate_output_bundle_is_disjoint(
            args.output,
            [contract_binding["path"], *contract_binding["protected_paths"]],
            context="merge contract",
        )
    parts.sort(key=lambda item: int(item.metadata["shard_start"]))
    expected_start = 0
    for snapshot in parts:
        metadata, part = snapshot.metadata, snapshot.path
        start, end = int(metadata["shard_start"]), int(metadata["shard_end"])
        if start != expected_start:
            raise ValueError(f"non-contiguous part at {part}; expected start {expected_start}")
        if not start < end <= len(records):
            raise ValueError(f"invalid shard bounds [{start}, {end}) in {part}")
        if int(metadata.get("shard_record_count", -1)) != end - start:
            raise ValueError(f"shard record count mismatch: {part}")
        if int(metadata.get("record_count", -1)) != end - start:
            raise ValueError(f"completed record count mismatch: {part}")
        if metadata.get("shard_image_ids_sha256") != canonical_sha256(image_ids[start:end]):
            raise ValueError(f"shard image-id fingerprint mismatch: {part}")
        expected_index = image_id_index_rows(image_ids[start:end], start)
        if metadata.get("image_id_index_sha256") != canonical_sha256(expected_index):
            raise ValueError(f"shard image-id index fingerprint mismatch: {part}")
        if (
            hashlib.sha256(snapshot.index_payload).hexdigest()
            != metadata["image_id_index_file_sha256"]
            or _jsonl_from_bytes(snapshot.index_payload, snapshot.index_path)
            != expected_index
        ):
            raise ValueError(f"part has a missing or stale image-id index: {part}")
        expected_start = end
    if expected_start != len(records):
        raise ValueError(f"parts cover {expected_start} of {len(records)} manifest records")

    first = parts[0].metadata
    compatibility_keys = (
        "schema_version", "store_kind", "extractor_sha256", "model_script_sha256",
        "model_weights_sha256", "instruction",
        "dtype", "attn_implementation", "batch_size", "batch_fallback_policy",
        "progress_chain_schema_version",
        "extraction_contract_sha256", "extraction_contract_run_kind",
        "max_edge", "max_pixels", "embedding_dimension",
        "geometry_policy", "geometry_policy_version", "geometry_target_size",
        "geometry_views_per_record", "view_aggregation", "strict_image_preprocess_guard",
        "model_bundle_sha256",
        "software_environment_sha256", "accelerator_compatibility_sha256",
        "normalized", "storage_dtype",
    )
    for snapshot in parts[1:]:
        metadata, part = snapshot.metadata, snapshot.path
        if any(metadata.get(key) != first.get(key) for key in compatibility_keys):
            raise ValueError(f"incompatible embedding part: {part}")
    if first.get("normalized") is not True:
        raise ValueError("embedding parts are not declared normalized")
    if first.get("storage_dtype") != "float32":
        raise ValueError(f"unsupported embedding storage dtype: {first.get('storage_dtype')}")
    part_artifacts = [
        {
            "path": str(snapshot.path),
            "shard_start": int(snapshot.metadata["shard_start"]),
            "shard_end": int(snapshot.metadata["shard_end"]),
            "embedding_array_sha256": snapshot.metadata["embedding_array_sha256"],
            "metadata_path": str(snapshot.metadata_path),
            "metadata_file_sha256": hashlib.sha256(
                snapshot.metadata_payload
            ).hexdigest(),
            "image_id_index_path": str(snapshot.index_path),
            "image_id_index_file_sha256": hashlib.sha256(
                snapshot.index_payload
            ).hexdigest(),
            "extraction_fingerprint_sha256": snapshot.metadata[
                "extraction_fingerprint_sha256"
            ],
        }
        for snapshot in parts
    ]
    part_artifacts_sha256 = canonical_sha256(part_artifacts)

    dimension = int(first["embedding_dimension"])
    if dimension < 1:
        raise ValueError(f"invalid embedding dimension: {dimension}")
    # Validate every complete part before touching any prior merged output.
    # This is intentionally a separate pass from the copy below so
    # ``merge --overwrite`` preserves the old bundle on all input failures.
    for snapshot in parts:
        part = snapshot.path
        start = int(snapshot.metadata["shard_start"])
        end = int(snapshot.metadata["shard_end"])
        values = np.load(io.BytesIO(snapshot.array_payload), allow_pickle=False)
        validate_embedding_array(
            values,
            expected_rows=end - start,
            expected_dimension=dimension,
            context=f"embedding part {part}",
        )
        expected_progress_chain = recompute_progress_chain(
            values,
            shard_start=start,
            completed=end,
            shard_end=end,
            batch_size=int(snapshot.metadata["batch_size"]),
            extraction_fingerprint_sha256=snapshot.metadata[
                "extraction_fingerprint_sha256"
            ],
        )
        if (
            snapshot.metadata["completed_progress_chain_sha256"]
            != expected_progress_chain
        ):
            raise ValueError(f"embedding part has a stale progress chain: {part}")
        del values

    args.output.parent.mkdir(parents=True, exist_ok=True)
    paths = output_paths(args.output)
    final_artifacts = (args.output, paths["metadata"], paths["index"])
    working_artifacts = (
        paths["partial"],
        paths["progress"],
        paths["errors"],
        paths["metadata_staging"],
        paths["index_staging"],
    )
    existing_artifacts = [
        path for path in (*final_artifacts, *working_artifacts) if path.exists()
    ]
    if existing_artifacts and not args.overwrite:
        raise FileExistsError(
            "merge output artifacts already exist: "
            + ", ".join(str(path) for path in existing_artifacts)
        )
    # Keep the old final array/meta/index in place until the staged replacement
    # is fully built and journaled.
    for path in working_artifacts:
        path.unlink(missing_ok=True)
    store = np.lib.format.open_memmap(
        paths["partial"], mode="w+", dtype=np.float32, shape=(len(records), dimension)
    )
    failed = 0
    for snapshot in parts:
        part_metadata, part = snapshot.metadata, snapshot.path
        start, end = int(part_metadata["shard_start"]), int(part_metadata["shard_end"])
        values = np.load(io.BytesIO(snapshot.array_payload), allow_pickle=False)
        validate_embedding_array(
            values,
            expected_rows=end - start,
            expected_dimension=dimension,
            context=f"embedding part {part}",
        )
        store[start:end] = values
        failed += int(part_metadata.get("failed_record_count", 0))
        del values
    store.flush()
    del store
    merged_values = np.load(paths["partial"], mmap_mode="r", allow_pickle=False)
    validate_embedding_array(
        merged_values,
        expected_rows=len(records),
        expected_dimension=dimension,
        context=f"staged merged output {paths['partial']}",
    )
    del merged_values
    merged_index_rows = image_id_index_rows(image_ids)
    compatibility = {key: first[key] for key in compatibility_keys}

    def build_merged_metadata(
        embedding_array_sha256: str, image_id_index_file_sha256: str
    ) -> dict[str, Any]:
        merge_fingerprint_payload = {
            "schema_version": MERGE_FINGERPRINT_SCHEMA,
            "merger_sha256": merger_sha256,
            "manifest_sha256": manifest_sha256,
            "manifest_image_ids_sha256": canonical_sha256(image_ids),
            "manifest_record_count": len(records),
            "compatibility": compatibility,
            "part_artifacts_sha256": part_artifacts_sha256,
            "embedding_array_sha256": embedding_array_sha256,
            "image_id_index_file_sha256": image_id_index_file_sha256,
        }
        return {
            **compatibility,
            "schema_version": "qwen3_vl_embedding_store_v2",
            "store_kind": "merged",
            "source_store_kind": "shard",
            "model_path": first.get("model_path"),
            "model_bundle_manifest": first.get("model_bundle_manifest"),
            "software_environment": first.get("software_environment"),
            "accelerator_compatibility": first.get("accelerator_compatibility"),
            "extraction_contract_path": first.get("extraction_contract_path"),
            "extraction_contract_id": first.get("extraction_contract_id"),
            "merge_contract_path": (
                str(contract_binding["path"])
                if contract_binding["path"] is not None
                else None
            ),
            "merge_contract_sha256": contract_binding["sha256"],
            "merge_contract_run_id": contract_binding["run_id"],
            "merge_contract_run_kind": contract_binding["run_kind"],
            "merger_path": str(merger_path),
            "merger_sha256": merger_sha256,
            "manifest_path": str(manifest_path),
            "manifest_sha256": manifest_sha256,
            "manifest_image_ids_sha256": canonical_sha256(image_ids),
            "manifest_record_count": len(records),
            "record_count": len(records),
            "normalized": True,
            "failed_record_count": failed,
            "parts": [str(snapshot.path) for snapshot in parts],
            "part_artifacts": part_artifacts,
            "part_artifacts_sha256": part_artifacts_sha256,
            "embedding_array_sha256": embedding_array_sha256,
            "image_id_index_path": str(paths["index"]),
            "image_id_index_sha256": canonical_sha256(merged_index_rows),
            "image_id_index_file_sha256": image_id_index_file_sha256,
            "merge_fingerprint_schema_version": merge_fingerprint_payload[
                "schema_version"
            ],
            "merge_fingerprint_sha256": canonical_sha256(merge_fingerprint_payload),
            "completed_at_unix": time.time(),
        }

    _assert_file_unchanged(
        manifest_path,
        manifest_identity,
        manifest_sha256,
        context="merge manifest before commit",
    )
    _assert_file_unchanged(
        merger_path,
        merger_identity,
        merger_sha256,
        context="merger before commit",
    )
    for snapshot in parts:
        _assert_file_unchanged(
            snapshot.path,
            snapshot.array_identity,
            snapshot.metadata["embedding_array_sha256"],
            context=f"embedding part before merge commit {snapshot.path}",
        )
        _assert_file_unchanged(
            snapshot.metadata_path,
            snapshot.metadata_identity,
            hashlib.sha256(snapshot.metadata_payload).hexdigest(),
            context=f"embedding metadata before merge commit {snapshot.metadata_path}",
        )
        _assert_file_unchanged(
            snapshot.index_path,
            snapshot.index_identity,
            hashlib.sha256(snapshot.index_payload).hexdigest(),
            context=f"embedding index before merge commit {snapshot.index_path}",
        )
    if contract_binding["path"] is not None:
        _assert_file_unchanged(
            contract_binding["path"],
            contract_binding["identity"],
            contract_binding["sha256"],
            context="merge contract before commit",
        )
        for support_path, support_sha256, support_identity in contract_binding[
            "protected_snapshots"
        ]:
            _assert_file_unchanged(
                support_path,
                support_identity,
                support_sha256,
                context="merge contract support file before commit",
            )
    metadata = finalize_output_bundle(
        args.output,
        paths["partial"],
        merged_index_rows,
        build_merged_metadata,
    )
    return {"status": "complete", "output": str(args.output), **metadata}


def main() -> int:
    args = parse_args()
    result = extract(args) if args.command == "extract" else merge(args)
    print(json.dumps(result, indent=2, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

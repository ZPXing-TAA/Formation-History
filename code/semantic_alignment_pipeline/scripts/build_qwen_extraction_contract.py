#!/usr/bin/env python3
"""Freeze the Formation History formal Qwen extraction contract without using a GPU.

The contract is intentionally deterministic: it contains no timestamp, hostname, GPU
index, or output-file self hash.  The final contract file hash is measured by the
dataset-finalization registry and is later copied into extraction metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import io
import json
import math
import os
import platform
import stat
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence


CONTRACT_SCHEMA = "qwen3_vl_formal_extraction_contract_v1"
CONTRACT_ID = "formation-history-qwen3vl2b-square-three-crop-b4-formal-v1"
MANIFEST_SCHEMA = "semantic_embedding_input_manifest_v1"
MANIFEST_QA_SCHEMA = "semantic_embedding_input_manifest_report_v1"
SHARD_PLAN_SCHEMA = "qwen_embedding_shard_plan_v1"

FORMAL_RECORD_COUNT = 16_673
FORMAL_RECORDS_BY_DATASET = {"raise": 7_822, "fivek": 5_000, "fodb": 3_851}
FORMAL_GROUPS_BY_DATASET = {"raise": 7_822, "fivek": 5_000, "fodb": 143}
FORMAL_FODB_GROUP_SIZES = {27: 136, 26: 5, 25: 1, 24: 1}
FORMAL_FODB_DEVICE_COUNT = 27
ALLOWED_SPLITS = frozenset({"train", "validation", "test"})
EMBEDDING_ORDER_NAMESPACE = "formation-history-qwen-embedding-order-v1"
EMBEDDING_ORDER_POLICY = "sha256(namespace_nul_image_id)_then_image_id_lexical"
EMBEDDING_RECORD_FIELDS = frozenset(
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

DEFAULT_INSTRUCTION = (
    "Represent this image for semantic distribution measurement of camera photographs, "
    "focusing on scene, subjects, activities, lighting, composition, texture, and "
    "photographic conditions."
)
BATCH_FALLBACK_POLICY = "reject_batch_failure_masked_by_single_success_v1"
PROGRESS_CHAIN_SCHEMA = "qwen3_vl_embedding_progress_chain_v1"
GEOMETRY_POLICY_VERSION = "qwen_square_input_geometry_v1"
VIEW_AGGREGATION = "l2_normalized_mean_of_l2_normalized_views"
STRICT_IMAGE_PREPROCESS_GUARD = "require_pixel_values_and_image_grid_thw_v1"

MODEL_SCRIPT_RELATIVE_PATH = "scripts/qwen3_vl_embedding.py"
MODEL_WEIGHTS_RELATIVE_PATH = "model.safetensors"
STAT_IDENTITY_FIELDS = (
    "st_dev",
    "st_ino",
    "st_size",
    "st_mtime_ns",
    "st_ctime_ns",
)
HEX_DIGITS = frozenset("0123456789abcdef")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build the deterministic formal Qwen extraction contract"
    )
    parser.add_argument("--extractor", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-qa", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--shard-root", type=Path, required=True)
    parser.add_argument("--merged-output", type=Path, required=True)
    parser.add_argument("--smoke-output", type=Path, required=True)
    parser.add_argument("--python-executable", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args(argv)


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for key, value in pairs:
        if key in output:
            raise ValueError(f"duplicate JSON key: {key!r}")
        output[key] = value
    return output


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _identity(value: os.stat_result) -> tuple[int, int, int, int, int]:
    return tuple(int(getattr(value, field)) for field in STAT_IDENTITY_FIELDS)


def _stable_file_snapshot(
    path: Path,
) -> tuple[bytes, tuple[int, int, int, int, int]]:
    resolved = path.expanduser().resolve(strict=False)
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(resolved, flags)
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


def _stable_file_measurement(
    path: Path,
) -> tuple[str, tuple[int, int, int, int, int]]:
    """Stream-hash a stable regular file without retaining a model weight in RAM."""

    resolved = path.expanduser().resolve(strict=False)
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(resolved, flags)
    digest = hashlib.sha256()
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"input is not a regular file: {resolved}")
        while True:
            chunk = os.read(descriptor, 4 * 1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    if _identity(before) != _identity(after):
        raise RuntimeError(f"input changed while hashing: {resolved}")
    live = os.stat(resolved, follow_symlinks=False)
    if not stat.S_ISREG(live.st_mode) or _identity(live) != _identity(after):
        raise RuntimeError(f"input path changed while hashing: {resolved}")
    return digest.hexdigest(), _identity(after)


def _assert_file_unchanged(
    path: Path,
    expected_identity: tuple[int, int, int, int, int],
    expected_sha256: str,
) -> None:
    payload, identity = _stable_file_snapshot(path)
    if identity != expected_identity or sha256_bytes(payload) != expected_sha256:
        raise RuntimeError(f"input changed after validation: {path}")


def _parse_json_object(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid JSON object in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON document is not an object: {path}")
    return value


def _parse_jsonl(payload: bytes, path: Path) -> list[dict[str, Any]]:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"JSONL input is not UTF-8: {path}") from exc
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(
                line,
                object_pairs_hook=_without_duplicate_json_keys,
            )
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid JSON at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"record at {path}:{line_number} is not an object")
        rows.append(value)
    if not rows:
        raise ValueError(f"JSONL input is empty: {path}")
    return rows


def _required_text(value: Mapping[str, Any], field: str, context: str) -> str:
    observed = value.get(field)
    if not isinstance(observed, str) or not observed.strip():
        raise ValueError(f"{context} has no valid {field}")
    return observed.strip()


def _required_int(value: Any, description: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{description} must be an integer >= {minimum}")
    return value


def _required_sha256(value: Any, description: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{description} must be a SHA-256 string")
    normalized = value.strip().lower()
    if len(normalized) != 64 or any(character not in HEX_DIGITS for character in normalized):
        raise ValueError(f"{description} is not a valid SHA-256")
    return normalized


def _validate_manifest(
    records: Sequence[Mapping[str, Any]],
) -> tuple[list[str], dict[str, int], dict[str, int], str]:
    if len(records) != FORMAL_RECORD_COUNT:
        raise ValueError(
            f"formal manifest must contain {FORMAL_RECORD_COUNT} records, "
            f"found {len(records)}"
        )
    image_ids: list[str] = []
    datasets: Counter[str] = Counter()
    groups: defaultdict[str, list[Mapping[str, Any]]] = defaultdict(list)
    lineage_hashes: set[str] = set()
    for index, record in enumerate(records):
        context = f"manifest record {index}"
        if set(record) != EMBEDDING_RECORD_FIELDS:
            raise ValueError(
                f"{context} fields differ: "
                f"missing={sorted(EMBEDDING_RECORD_FIELDS - set(record))}, "
                f"unknown={sorted(set(record) - EMBEDDING_RECORD_FIELDS)}"
            )
        if record.get("schema_version") != MANIFEST_SCHEMA:
            raise ValueError(f"{context} has an unsupported schema")
        image_id = _required_text(record, "image_id", context)
        _required_text(record, "image_path", context)
        _required_sha256(record.get("proxy_sha256"), f"{context} proxy_sha256")
        dataset = _required_text(record, "dataset_id", context)
        if dataset not in FORMAL_RECORDS_BY_DATASET:
            raise ValueError(f"{context} has unsupported dataset {dataset!r}")
        group_id = _required_text(record, "semantic_group_id", context)
        split = _required_text(record, "split", context)
        if split not in ALLOWED_SPLITS:
            raise ValueError(f"{context} has unsupported split {split!r}")
        weight = record.get("fit_weight")
        if (
            isinstance(weight, bool)
            or not isinstance(weight, (int, float))
            or not math.isfinite(float(weight))
            or float(weight) <= 0
        ):
            raise ValueError(f"{context} has invalid fit_weight")
        lineage_hashes.add(
            _required_sha256(
                record.get("lineage_manifest_sha256"),
                f"{context} lineage_manifest_sha256",
            )
        )
        image_ids.append(image_id)
        datasets[dataset] += 1
        groups[group_id].append(record)
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("formal manifest contains duplicate image_id values")
    observed_counts = {
        dataset: datasets.get(dataset, 0) for dataset in FORMAL_RECORDS_BY_DATASET
    }
    if observed_counts != FORMAL_RECORDS_BY_DATASET:
        raise ValueError(
            "formal manifest dataset counts differ: "
            f"expected={FORMAL_RECORDS_BY_DATASET}, observed={observed_counts}"
        )
    if len(lineage_hashes) != 1:
        raise ValueError("formal manifest mixes lineage fingerprints")
    expected_order = sorted(
        image_ids,
        key=lambda image_id: (
            hashlib.sha256(
                f"{EMBEDDING_ORDER_NAMESPACE}\0{image_id}".encode("utf-8")
            ).hexdigest(),
            image_id,
        ),
    )
    if image_ids != expected_order:
        raise ValueError("formal manifest is not in canonical embedding order")

    group_counts: Counter[str] = Counter()
    fodb_size_counts: Counter[int] = Counter()
    fodb_devices: set[str] = set()
    fodb_scene_to_group: dict[str, str] = {}
    for group_id, members in groups.items():
        member_datasets = {str(member["dataset_id"]) for member in members}
        member_splits = {str(member["split"]) for member in members}
        if len(member_datasets) != 1 or len(member_splits) != 1:
            raise ValueError(f"semantic group crosses dataset or split: {group_id}")
        dataset = next(iter(member_datasets))
        group_counts[dataset] += 1
        weight_sum = sum(float(member["fit_weight"]) for member in members)
        if not math.isclose(weight_sum, 1.0, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(f"semantic group fit weights do not sum to one: {group_id}")
        if dataset in {"raise", "fivek"}:
            if len(members) != 1 or not math.isclose(
                float(members[0]["fit_weight"]), 1.0, rel_tol=0.0, abs_tol=1e-12
            ):
                raise ValueError(f"{dataset} semantic group is not singleton: {group_id}")
            if members[0].get("scene_id") is not None:
                raise ValueError(f"{dataset} singleton has an unexpected scene_id")
            device_id = members[0].get("camera_device_id")
            if dataset == "raise" and device_id is not None:
                raise ValueError("RAISE singleton has an unexpected camera_device_id")
            if dataset == "fivek" and device_id is not None:
                prefix = "fivek:device:hmac-sha256-v1:"
                if (
                    not isinstance(device_id, str)
                    or not device_id.startswith(prefix)
                    or len(device_id) != len(prefix) + 64
                    or any(character not in HEX_DIGITS for character in device_id[len(prefix) :])
                ):
                    raise ValueError("FiveK singleton has an invalid sanitized device ID")
            continue
        scenes = {
            _required_text(member, "scene_id", f"FODB group {group_id}")
            for member in members
        }
        if len(scenes) != 1:
            raise ValueError(f"FODB semantic group crosses scenes: {group_id}")
        scene = next(iter(scenes))
        prior_group = fodb_scene_to_group.setdefault(scene, group_id)
        if prior_group != group_id:
            raise ValueError(f"FODB scene crosses semantic groups: {scene}")
        devices = [
            _required_text(member, "camera_device_id", f"FODB group {group_id}")
            for member in members
        ]
        if len(set(devices)) != len(devices):
            raise ValueError(f"FODB group repeats a camera device: {group_id}")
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
            raise ValueError(f"FODB group weights are not 1/n_scene: {group_id}")
        fodb_size_counts[len(members)] += 1
        fodb_devices.update(devices)
    normalized_group_counts = {
        dataset: group_counts.get(dataset, 0) for dataset in FORMAL_GROUPS_BY_DATASET
    }
    if normalized_group_counts != FORMAL_GROUPS_BY_DATASET:
        raise ValueError("formal manifest semantic-group counts differ")
    if dict(fodb_size_counts) != FORMAL_FODB_GROUP_SIZES:
        raise ValueError("formal manifest FODB scene-size distribution differs")
    if len(fodb_devices) != FORMAL_FODB_DEVICE_COUNT:
        raise ValueError("formal manifest FODB device count differs")
    return (
        image_ids,
        observed_counts,
        normalized_group_counts,
        next(iter(lineage_hashes)),
    )


def _validate_manifest_qa(
    qa: Mapping[str, Any],
    *,
    manifest_path: Path,
    manifest_sha256: str,
    dataset_counts: Mapping[str, int],
    group_counts: Mapping[str, int],
    lineage_manifest_sha256: str,
) -> None:
    if qa.get("schema_version") != MANIFEST_QA_SCHEMA:
        raise ValueError("manifest QA has an unsupported schema")
    if qa.get("status") != "complete":
        raise ValueError("manifest QA is not complete")
    qa_manifest = Path(
        _required_text(qa, "output_manifest_path", "manifest QA")
    ).expanduser().resolve(strict=False)
    if qa_manifest != manifest_path:
        raise ValueError("manifest QA output path differs from the formal manifest")
    if (
        _required_sha256(
            qa.get("output_manifest_sha256"), "manifest QA output_manifest_sha256"
        )
        != manifest_sha256
    ):
        raise ValueError("manifest QA output hash differs from the formal manifest")
    if _required_int(qa.get("records"), "manifest QA records") != FORMAL_RECORD_COUNT:
        raise ValueError("manifest QA record count differs from the formal manifest")
    counts = qa.get("records_by_dataset")
    if not isinstance(counts, dict):
        raise ValueError("manifest QA records_by_dataset must be an object")
    normalized = {
        dataset: _required_int(counts.get(dataset), f"QA count for {dataset}")
        for dataset in FORMAL_RECORDS_BY_DATASET
    }
    if set(counts) != set(FORMAL_RECORDS_BY_DATASET) or normalized != dict(dataset_counts):
        raise ValueError("manifest QA dataset counts differ from the formal manifest")
    qa_groups = qa.get("semantic_groups_by_dataset")
    if not isinstance(qa_groups, dict):
        raise ValueError("manifest QA semantic_groups_by_dataset must be an object")
    normalized_groups = {
        dataset: _required_int(qa_groups.get(dataset), f"QA group count for {dataset}")
        for dataset in FORMAL_GROUPS_BY_DATASET
    }
    if (
        set(qa_groups) != set(FORMAL_GROUPS_BY_DATASET)
        or normalized_groups != dict(group_counts)
        or qa.get("semantic_groups") != sum(group_counts.values())
        or qa.get("sort_namespace") != EMBEDDING_ORDER_NAMESPACE
        or qa.get("sort_policy") != EMBEDDING_ORDER_POLICY
        or qa.get("dataset_balance_applied") is not False
        or qa.get("fit_weight_scope") != "within_semantic_group_only"
        or _required_sha256(
            qa.get("lineage_manifest_sha256"),
            "manifest QA lineage_manifest_sha256",
        )
        != lineage_manifest_sha256
    ):
        raise ValueError("manifest QA semantic/order policy differs from the manifest")


def _expected_shard_bounds() -> list[tuple[int, int]]:
    return [
        (start, min(start + FORMAL_SHARD_SIZE, FORMAL_RECORD_COUNT))
        for start in range(0, FORMAL_RECORD_COUNT, FORMAL_SHARD_SIZE)
    ]


def _expected_part_filename(index: int, start: int, end: int) -> str:
    return f"{FORMAL_PART_PREFIX}.part-{index:03d}-{start:05d}-{end:05d}.npy"


def _validate_shard_plan(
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
    del plan_path  # retained in the signature to make call sites self-documenting
    if plan.get("schema_version") != SHARD_PLAN_SCHEMA:
        raise ValueError("shard plan has an unsupported schema")
    if Path(_required_text(plan, "manifest_path", "shard plan")).expanduser().resolve(
        strict=False
    ) != manifest_path:
        raise ValueError("shard plan manifest path differs")
    if _required_sha256(plan.get("manifest_sha256"), "plan manifest_sha256") != manifest_sha256:
        raise ValueError("shard plan manifest hash differs")
    if _required_int(plan.get("manifest_record_count"), "plan manifest_record_count") != len(
        image_ids
    ):
        raise ValueError("shard plan manifest record count differs")
    image_ids_sha256 = canonical_sha256(list(image_ids))
    if (
        _required_sha256(
            plan.get("manifest_image_ids_sha256"), "plan manifest_image_ids_sha256"
        )
        != image_ids_sha256
    ):
        raise ValueError("shard plan manifest image-ID hash differs")
    if Path(_required_text(plan, "manifest_qa_path", "shard plan")).expanduser().resolve(
        strict=False
    ) != manifest_qa_path:
        raise ValueError("shard plan manifest QA path differs")
    if (
        _required_sha256(plan.get("manifest_qa_sha256"), "plan manifest_qa_sha256")
        != manifest_qa_sha256
    ):
        raise ValueError("shard plan manifest QA hash differs")
    if _required_int(plan.get("shard_size"), "plan shard_size", minimum=1) != FORMAL_SHARD_SIZE:
        raise ValueError("formal shard plan must use shard_size=2048")
    if _required_int(plan.get("shard_count"), "plan shard_count", minimum=1) != FORMAL_SHARD_COUNT:
        raise ValueError("formal shard plan must contain exactly nine shards")
    if plan.get("part_prefix") != FORMAL_PART_PREFIX:
        raise ValueError("formal shard plan has an unexpected part prefix")
    if plan.get("range_semantics") != "[start,end)":
        raise ValueError("formal shard plan has unexpected range semantics")
    if plan.get("formal_record_count_contract_enforced") is not True:
        raise ValueError("formal shard plan did not enforce the record-count contract")
    if (
        plan.get("records_by_dataset") != FORMAL_RECORDS_BY_DATASET
        or plan.get("expected_records_by_dataset") != FORMAL_RECORDS_BY_DATASET
        or plan.get("semantic_groups") != sum(FORMAL_GROUPS_BY_DATASET.values())
        or plan.get("semantic_groups_by_dataset") != FORMAL_GROUPS_BY_DATASET
        or plan.get("expected_semantic_groups_by_dataset")
        != FORMAL_GROUPS_BY_DATASET
        or plan.get("formal_semantic_group_contract_enforced") is not True
        or plan.get("fodb_camera_devices") != FORMAL_FODB_DEVICE_COUNT
        or plan.get("expected_fodb_camera_devices") != FORMAL_FODB_DEVICE_COUNT
    ):
        raise ValueError("formal shard plan semantic contracts differ")
    if plan.get("all_shards_cover_all_three_datasets") is not True:
        raise ValueError("formal shard plan does not cover all datasets in every shard")
    if plan.get("shards_covering_all_three_datasets") != FORMAL_SHARD_COUNT:
        raise ValueError("formal shard plan has incomplete cross-dataset shard coverage")

    raw_shards = plan.get("shards")
    if not isinstance(raw_shards, list) or len(raw_shards) != FORMAL_SHARD_COUNT:
        raise ValueError("formal shard plan must provide exactly nine shard rows")
    if any(not isinstance(row, dict) for row in raw_shards):
        raise ValueError("formal shard plan contains a non-object shard row")
    plan_shards = [dict(row) for row in raw_shards]
    if (
        _required_sha256(plan.get("shard_index_sha256"), "plan shard_index_sha256")
        != canonical_sha256(plan_shards)
    ):
        raise ValueError("formal shard plan has a stale shard-index fingerprint")

    expected_bounds = _expected_shard_bounds()
    if len(expected_bounds) != FORMAL_SHARD_COUNT:
        raise AssertionError("internal formal shard-count contract is inconsistent")
    for index, (row, (start, end)) in enumerate(zip(plan_shards, expected_bounds)):
        context = f"formal shard {index}"
        expected_dataset_counts = dict(
            sorted(Counter(str(record["dataset_id"]) for record in records[start:end]).items())
        )
        expected_split_counts = dict(
            sorted(Counter(str(record["split"]) for record in records[start:end]).items())
        )
        if _required_int(row.get("shard_index"), f"{context} shard_index") != index:
            raise ValueError(f"{context} has an unexpected shard_index")
        if row.get("shard_id") != f"shard-{index:03d}":
            raise ValueError(f"{context} has an unexpected shard_id")
        if row.get("range_semantics") != "[start,end)":
            raise ValueError(f"{context} has unexpected range semantics")
        if row.get("start") != start or row.get("end") != end:
            raise ValueError(f"{context} has unexpected range bounds")
        if row.get("record_count") != end - start:
            raise ValueError(f"{context} has an unexpected record count")
        expected_image_hash = canonical_sha256(list(image_ids[start:end]))
        if (
            _required_sha256(row.get("image_ids_sha256"), f"{context} image_ids_sha256")
            != expected_image_hash
        ):
            raise ValueError(f"{context} image-ID hash differs from the manifest")
        expected_filename = _expected_part_filename(index, start, end)
        if row.get("suggested_part_filename") != expected_filename:
            raise ValueError(f"{context} has an unexpected part filename")
        if (
            row.get("dataset_counts") != expected_dataset_counts
            or row.get("split_counts") != expected_split_counts
            or set(expected_dataset_counts) != set(FORMAL_RECORDS_BY_DATASET)
            or row.get("covers_all_three_datasets") is not True
            or row.get("missing_datasets") != []
        ):
            raise ValueError(f"{context} does not cover all three datasets")
    return plan_shards


def _model_files(model_path: Path) -> list[Path]:
    root = model_path.expanduser().resolve(strict=False)
    if not root.is_dir():
        raise FileNotFoundError(f"model directory is missing: {root}")
    files: list[Path] = []
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root)
        if ".cache" in relative.parts or "__pycache__" in relative.parts:
            continue
        if path.suffix == ".pyc" or not path.is_file():
            continue
        if path.is_symlink():
            raise ValueError(f"model bundle may not contain symlinked files: {path}")
        files.append(path)
    return files


def _build_model_bundle(
    model_path: Path,
) -> tuple[list[dict[str, Any]], dict[str, tuple[int, int, int, int, int]]]:
    root = model_path.expanduser().resolve(strict=False)
    rows: list[dict[str, Any]] = []
    identities: dict[str, tuple[int, int, int, int, int]] = {}
    for path in _model_files(root):
        relative = path.relative_to(root).as_posix()
        digest, identity = _stable_file_measurement(path)
        rows.append(
            {
                "relative_path": relative,
                "size_bytes": identity[2],
                "sha256": digest,
            }
        )
        identities[relative] = identity
    if not rows:
        raise ValueError(f"model bundle contains no files: {root}")
    relative_paths = [row["relative_path"] for row in rows]
    for required in (MODEL_SCRIPT_RELATIVE_PATH, MODEL_WEIGHTS_RELATIVE_PATH):
        if relative_paths.count(required) != 1:
            raise FileNotFoundError(f"model bundle lacks exactly one {required}")
    return rows, identities


def _assert_model_bundle_unchanged(
    model_path: Path,
    identities: Mapping[str, tuple[int, int, int, int, int]],
) -> None:
    root = model_path.expanduser().resolve(strict=False)
    observed = [path.relative_to(root).as_posix() for path in _model_files(root)]
    if observed != list(identities):
        raise RuntimeError(f"model bundle inventory changed after validation: {root}")
    for relative, expected in identities.items():
        path = root / relative
        try:
            current = os.stat(path, follow_symlinks=False)
        except OSError as exc:
            raise RuntimeError(f"model file disappeared after validation: {path}") from exc
        if not stat.S_ISREG(current.st_mode) or _identity(current) != expected:
            raise RuntimeError(f"model file changed after validation: {path}")


def _bundle_file_sha256(rows: Sequence[Mapping[str, Any]], relative_path: str) -> str:
    matches = [row.get("sha256") for row in rows if row.get("relative_path") == relative_path]
    if len(matches) != 1:
        raise FileNotFoundError(f"model bundle lacks exactly one {relative_path}")
    return _required_sha256(matches[0], f"model file {relative_path} SHA-256")


def _distribution_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def collect_runtime_environment() -> tuple[dict[str, Any], dict[str, Any]]:
    """Read package/build metadata only; no model or CUDA tensor is created."""

    import numpy as np
    import PIL
    import torch
    from PIL import features

    software = {
        "python_implementation": platform.python_implementation(),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "pillow_version": PIL.__version__,
        "libjpeg_version": features.version_codec("jpg"),
        "torch_version": getattr(torch, "__version__", None)
        or _distribution_version("torch"),
        "transformers_version": _distribution_version("transformers"),
        "qwen_vl_utils_version": _distribution_version("qwen-vl-utils"),
    }
    torch_version = getattr(torch, "version", None)
    cudnn = getattr(getattr(torch, "backends", None), "cudnn", None)
    cudnn_version = cudnn.version() if cudnn is not None else None
    torch_cuda_version = getattr(torch_version, "cuda", None)
    if torch_cuda_version is None or cudnn_version is None:
        raise RuntimeError("the formal runtime must provide CUDA and cuDNN build metadata")
    accelerator = {
        "backend": "cuda",
        "device_name": "NVIDIA RTX A6000",
        "compute_capability": [8, 6],
        "torch_cuda_version": torch_cuda_version,
        "cudnn_version": cudnn_version,
    }
    return software, accelerator


def _sidecar_paths(array_path: Path) -> dict[str, str]:
    return {
        "array_path": str(array_path),
        "metadata_path": str(array_path.with_suffix(array_path.suffix + ".meta.json")),
        "image_id_index_path": str(
            array_path.with_suffix(array_path.suffix + ".image_ids.jsonl")
        ),
    }


def _owned_output_artifacts(array_path: Path) -> list[Path]:
    canonical = [
        array_path,
        array_path.with_suffix(array_path.suffix + ".meta.json"),
        array_path.with_suffix(array_path.suffix + ".meta.json.staging"),
        array_path.with_suffix(array_path.suffix + ".progress.json"),
        array_path.with_suffix(array_path.suffix + ".partial"),
        array_path.with_suffix(array_path.suffix + ".errors.jsonl"),
        array_path.with_suffix(array_path.suffix + ".image_ids.jsonl"),
        array_path.with_suffix(array_path.suffix + ".image_ids.jsonl.staging"),
        array_path.with_suffix(array_path.suffix + ".commit.json"),
    ]
    return [
        candidate.resolve(strict=False)
        for path in canonical
        for candidate in (path, path.with_suffix(path.suffix + ".tmp"))
    ]


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _validate_output_layout(
    *,
    contract_output: Path,
    shard_root: Path,
    part_paths: Sequence[Path],
    merged_output: Path,
    smoke_output: Path,
    protected_files: Sequence[Path],
    model_root: Path,
) -> None:
    if merged_output.suffix != ".npy" or smoke_output.suffix != ".npy":
        raise ValueError("merged and smoke outputs must use the .npy suffix")
    if _is_relative_to(contract_output, shard_root):
        raise ValueError("contract output must be outside the formal shard root")
    if _is_relative_to(smoke_output, shard_root):
        raise ValueError("qualification smoke output must be outside the formal shard root")
    if _is_relative_to(merged_output, shard_root):
        raise ValueError("merged output must be outside the formal shard root")
    all_outputs: list[Path] = [contract_output]
    for array in [*part_paths, merged_output, smoke_output]:
        all_outputs.extend(_owned_output_artifacts(array))
    if len(set(all_outputs)) != len(all_outputs):
        raise ValueError("contract output layout contains colliding artifact paths")
    for candidate in all_outputs:
        if any(
            other != candidate and _is_relative_to(other, candidate)
            for other in all_outputs
        ):
            raise ValueError(
                f"contract output artifact would be an ancestor path: {candidate}"
            )
    protected = {path.expanduser().resolve(strict=False) for path in protected_files}
    for output in all_outputs:
        if output in protected:
            raise ValueError(f"contract output aliases a protected input: {output}")
        if _is_relative_to(output, model_root):
            raise ValueError(f"contract output may not be inside the model bundle: {output}")
        if output != contract_output and os.path.lexists(output):
            raise FileExistsError(f"contracted output already exists: {output}")


def _atomic_write_json_no_clobber(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError as exc:
            raise FileExistsError(
                f"contract output appeared during construction: {path}"
            ) from exc
        temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def build_contract(
    *,
    extractor_path: Path,
    model_path: Path,
    manifest_path: Path,
    manifest_qa_path: Path,
    plan_path: Path,
    shard_root: Path,
    merged_output: Path,
    smoke_output: Path,
    python_executable: Path,
    output_path: Path,
    runtime_environment: tuple[Mapping[str, Any], Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    extractor = extractor_path.expanduser().resolve(strict=False)
    model = model_path.expanduser().resolve(strict=False)
    manifest = manifest_path.expanduser().resolve(strict=False)
    manifest_qa = manifest_qa_path.expanduser().resolve(strict=False)
    plan = plan_path.expanduser().resolve(strict=False)
    shards = shard_root.expanduser().resolve(strict=False)
    merged = merged_output.expanduser().resolve(strict=False)
    smoke = smoke_output.expanduser().resolve(strict=False)
    configured_python = python_executable.expanduser().absolute()
    resolved_python = configured_python.resolve(strict=False)
    configured_output = output_path.expanduser().absolute()
    if os.path.lexists(configured_output):
        raise FileExistsError(f"contract output already exists: {configured_output}")
    output = configured_output.resolve(strict=False)

    if output.exists() or os.path.lexists(output):
        raise FileExistsError(f"contract output already exists: {output}")
    if output.suffix != ".json":
        raise ValueError("contract output must use the .json suffix")
    for description, path in (
        ("extractor", extractor),
        ("manifest", manifest),
        ("manifest QA", manifest_qa),
        ("shard plan", plan),
        ("Python executable", resolved_python),
    ):
        if not path.is_file():
            raise FileNotFoundError(f"{description} is missing: {path}")
    if extractor.name != "extract_qwen3_vl_embeddings.py":
        raise ValueError("extractor must be named extract_qwen3_vl_embeddings.py")
    if resolved_python != Path(sys.executable).resolve(strict=False):
        raise ValueError(
            "python-executable must resolve to the interpreter running the contract builder"
        )

    extractor_payload, extractor_identity = _stable_file_snapshot(extractor)
    extractor_sha256 = sha256_bytes(extractor_payload)
    python_payload, python_identity = _stable_file_snapshot(resolved_python)
    python_sha256 = sha256_bytes(python_payload)
    manifest_payload, manifest_identity = _stable_file_snapshot(manifest)
    manifest_sha256 = sha256_bytes(manifest_payload)
    records = _parse_jsonl(manifest_payload, manifest)
    (
        image_ids,
        dataset_counts,
        group_counts,
        lineage_manifest_sha256,
    ) = _validate_manifest(records)
    manifest_image_ids_sha256 = canonical_sha256(image_ids)

    qa_payload, qa_identity = _stable_file_snapshot(manifest_qa)
    qa_sha256 = sha256_bytes(qa_payload)
    qa = _parse_json_object(qa_payload, manifest_qa)
    _validate_manifest_qa(
        qa,
        manifest_path=manifest,
        manifest_sha256=manifest_sha256,
        dataset_counts=dataset_counts,
        group_counts=group_counts,
        lineage_manifest_sha256=lineage_manifest_sha256,
    )

    plan_payload, plan_identity = _stable_file_snapshot(plan)
    plan_sha256 = sha256_bytes(plan_payload)
    plan_value = _parse_json_object(plan_payload, plan)
    plan_shards = _validate_shard_plan(
        plan_value,
        plan_path=plan,
        manifest_path=manifest,
        manifest_sha256=manifest_sha256,
        manifest_qa_path=manifest_qa,
        manifest_qa_sha256=qa_sha256,
        image_ids=image_ids,
        records=records,
    )

    model_bundle, model_identities = _build_model_bundle(model)
    model_bundle_sha256 = canonical_sha256(model_bundle)
    model_script_sha256 = _bundle_file_sha256(
        model_bundle, MODEL_SCRIPT_RELATIVE_PATH
    )
    model_weights_sha256 = _bundle_file_sha256(
        model_bundle, MODEL_WEIGHTS_RELATIVE_PATH
    )

    if runtime_environment is None:
        software_environment, accelerator_compatibility = collect_runtime_environment()
    else:
        software_environment = dict(runtime_environment[0])
        accelerator_compatibility = dict(runtime_environment[1])
    expected_software_keys = {
        "python_implementation",
        "python_version",
        "numpy_version",
        "pillow_version",
        "libjpeg_version",
        "torch_version",
        "transformers_version",
        "qwen_vl_utils_version",
    }
    if set(software_environment) != expected_software_keys:
        raise ValueError("software environment has unexpected or missing fields")
    if any(
        not isinstance(software_environment[key], str)
        or not software_environment[key]
        for key in expected_software_keys
    ):
        raise ValueError("software environment fields must be non-empty strings")
    expected_accelerator_keys = {
        "backend",
        "device_name",
        "compute_capability",
        "torch_cuda_version",
        "cudnn_version",
    }
    if set(accelerator_compatibility) != expected_accelerator_keys:
        raise ValueError("accelerator compatibility has unexpected or missing fields")
    if (
        accelerator_compatibility.get("backend") != "cuda"
        or accelerator_compatibility.get("device_name") != "NVIDIA RTX A6000"
        or accelerator_compatibility.get("compute_capability") != [8, 6]
        or not isinstance(accelerator_compatibility.get("torch_cuda_version"), str)
        or not accelerator_compatibility.get("torch_cuda_version")
        or isinstance(accelerator_compatibility.get("cudnn_version"), bool)
        or not isinstance(accelerator_compatibility.get("cudnn_version"), int)
        or accelerator_compatibility.get("cudnn_version", 0) < 1
    ):
        raise ValueError("accelerator compatibility is not the formal A6000 class")

    part_paths = [
        (shards / str(row["suggested_part_filename"])).resolve(strict=False)
        for row in plan_shards
    ]
    _validate_output_layout(
        contract_output=output,
        shard_root=shards,
        part_paths=part_paths,
        merged_output=merged,
        smoke_output=smoke,
        protected_files=(extractor, manifest, manifest_qa, plan, resolved_python),
        model_root=model,
    )

    part_contracts: list[dict[str, Any]] = []
    for row, array_path in zip(plan_shards, part_paths):
        part_contracts.append(
            {
                "run_id": str(row["shard_id"]),
                "shard_index": int(row["shard_index"]),
                "start": int(row["start"]),
                "end": int(row["end"]),
                "record_count": int(row["record_count"]),
                "image_ids_sha256": str(row["image_ids_sha256"]),
                **_sidecar_paths(array_path),
            }
        )
    smoke_image_ids_sha256 = canonical_sha256(
        image_ids[FORMAL_SMOKE_START:FORMAL_SMOKE_END]
    )
    contract = {
        "schema_version": CONTRACT_SCHEMA,
        "contract_id": CONTRACT_ID,
        "manifest": {
            "path": str(manifest),
            "sha256": manifest_sha256,
            "record_count": len(records),
            "image_ids_sha256": manifest_image_ids_sha256,
        },
        "manifest_qa": {
            "path": str(manifest_qa),
            "sha256": qa_sha256,
            "schema_version": str(qa["schema_version"]),
            "status": str(qa["status"]),
        },
        "shard_plan": {
            "path": str(plan),
            "sha256": plan_sha256,
            "schema_version": str(plan_value["schema_version"]),
            "shard_count": int(plan_value["shard_count"]),
            "shard_index_sha256": str(plan_value["shard_index_sha256"]),
        },
        "extractor": {
            "path": str(extractor),
            "sha256": extractor_sha256,
        },
        "model": {
            "path": str(model),
            "bundle_manifest": model_bundle,
            "bundle_sha256": model_bundle_sha256,
            "script_relative_path": MODEL_SCRIPT_RELATIVE_PATH,
            "script_sha256": model_script_sha256,
            "weights_relative_path": MODEL_WEIGHTS_RELATIVE_PATH,
            "weights_sha256": model_weights_sha256,
        },
        "instruction": {
            "text": DEFAULT_INSTRUCTION,
            "utf8_sha256": sha256_bytes(DEFAULT_INSTRUCTION.encode("utf-8")),
        },
        "inference": {
            "compute_dtype": "bfloat16",
            "storage_dtype": "float32",
            "attn_implementation": "sdpa",
            "batch_size": 4,
            "batch_fallback_policy": BATCH_FALLBACK_POLICY,
            "normalized": True,
            "embedding_dimension": 2_048,
            "progress_chain_schema_version": PROGRESS_CHAIN_SCHEMA,
        },
        "geometry": {
            "policy": "square_three_crop",
            "policy_version": GEOMETRY_POLICY_VERSION,
            "max_edge": 512,
            "max_pixels": 512 * 512,
            "target_size": [512, 512],
            "views_per_record": 3,
            "crop_positions": [
                "leading_square",
                "center_square",
                "trailing_square",
            ],
            "view_aggregation": VIEW_AGGREGATION,
            "strict_image_preprocess_guard": STRICT_IMAGE_PREPROCESS_GUARD,
            "decode_orientation": "exif_transpose",
            "color_mode": "RGB",
            "resize_resampling": "PIL.Image.Resampling.LANCZOS",
        },
        "runtime": {
            "python_executable": {
                "path": str(configured_python),
                "resolved_path": str(resolved_python),
                "sha256": python_sha256,
            },
            "software_environment": software_environment,
            "software_environment_sha256": canonical_sha256(software_environment),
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
            "shard_root": str(shards),
            "parts": part_contracts,
            "merged": {"run_id": "merged", **_sidecar_paths(merged)},
            "smoke": {
                "run_id": "smoke-000",
                "start": FORMAL_SMOKE_START,
                "end": FORMAL_SMOKE_END,
                "record_count": FORMAL_SMOKE_END - FORMAL_SMOKE_START,
                "image_ids_sha256": smoke_image_ids_sha256,
                **_sidecar_paths(smoke),
                "qualification_only": True,
                "merge_input": False,
            },
        },
    }

    _assert_file_unchanged(extractor, extractor_identity, extractor_sha256)
    _assert_file_unchanged(resolved_python, python_identity, python_sha256)
    _assert_file_unchanged(manifest, manifest_identity, manifest_sha256)
    _assert_file_unchanged(manifest_qa, qa_identity, qa_sha256)
    _assert_file_unchanged(plan, plan_identity, plan_sha256)
    _assert_model_bundle_unchanged(model, model_identities)
    if output.exists() or os.path.lexists(output):
        raise FileExistsError(f"contract output appeared during validation: {output}")
    _atomic_write_json_no_clobber(output, contract)
    return contract


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    contract = build_contract(
        extractor_path=args.extractor,
        model_path=args.model,
        manifest_path=args.manifest,
        manifest_qa_path=args.manifest_qa,
        plan_path=args.plan,
        shard_root=args.shard_root,
        merged_output=args.merged_output,
        smoke_output=args.smoke_output,
        python_executable=args.python_executable,
        output_path=args.output,
    )
    print(json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

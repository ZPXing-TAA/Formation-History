#!/usr/bin/env python3
"""Refresh the Formation History pre-generation root audit without changing v1.

The v2 audit is deliberately a no-clobber, evidence-refresh operation.  It
accepts the previously completed v1 root audit, the byte-identical lineage
rebuilt with an integrity-bound QA report, and the formal v3 embedding input
manifest with its QA report.  Statistics that depend only on the unchanged
lineage may be inherited; lineage, embedding, privacy, and VISION invariants
are recomputed from the supplied files.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import re
import stat
import tempfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


AUDIT_SCHEMA = "formation_history_root_shortcut_audit_v2"
PRIOR_AUDIT_SCHEMA = "formation_history_root_shortcut_audit_v1"
PRIOR_AUDIT_STATUS = "complete_pre_generation_audit"
LINEAGE_SCHEMA = "multisource_camera_lineage_v1"
LINEAGE_QA_SCHEMA = "multisource_camera_lineage_report_v1"
EMBEDDING_SCHEMA = "semantic_embedding_input_manifest_v1"
EMBEDDING_QA_SCHEMA = "semantic_embedding_input_manifest_report_v1"
EMBEDDING_SORT_NAMESPACE = "formation-history-qwen-embedding-order-v1"
EMBEDDING_SORT_POLICY = "sha256(namespace_nul_image_id)_then_image_id_lexical"
DATASETS = ("raise", "fivek", "fodb")
SPLITS = ("train", "validation", "test")
MAX_SENSITIVE_MODE = 0o640
VISION_TOKEN = re.compile(r"(^|[^a-z0-9])vision([^a-z0-9]|$)", re.IGNORECASE)
STAT_IDENTITY_FIELDS = (
    "st_dev",
    "st_ino",
    "st_size",
    "st_mtime_ns",
    "st_ctime_ns",
    "st_mode",
)
INHERITED_FIELDS = (
    "camera_nuisance_by_dataset",
    "codec_standardization",
    "white_balance_policy_by_dataset_and_main_split",
    "pre_generation_gate",
    "main_split_scope",
)
FORMAL_EMBEDDING_POLICY = {
    "geometry_policy": "square_three_crop",
    "geometry_policy_version": "qwen_square_input_geometry_v1",
    "geometry_target_size": [512, 512],
    "geometry_views_per_record": 3,
    "crop_positions": ["leading_square", "center_square", "trailing_square"],
    "view_aggregation": "l2_normalized_mean_of_l2_normalized_views",
    "view_aggregation_steps": [
        "l2_normalize_each_view",
        "arithmetic_mean_three_views",
        "l2_normalize_view_mean",
    ],
    "strict_image_preprocess_guard": "require_pixel_values_and_image_grid_thw_v1",
    "legacy_preserve_aspect_status": "valid_superseded_not_formal",
}


class FileSnapshot:
    def __init__(
        self,
        path: Path,
        sha256: str,
        identity: tuple[int, ...],
        mode: int,
        payload: bytes | None,
    ) -> None:
        self.path = path
        self.sha256 = sha256
        self.identity = identity
        self.mode = mode
        self.payload = payload


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a no-clobber Formation History root shortcut audit v2"
    )
    parser.add_argument("--prior-audit", type=Path, required=True)
    parser.add_argument("--lineage-manifest", type=Path, required=True)
    parser.add_argument("--lineage-qa", type=Path, required=True)
    parser.add_argument("--embedding-manifest", type=Path, required=True)
    parser.add_argument("--embedding-qa", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args(argv)


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _reject_nonfinite_json_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON constant is not allowed: {value}")


def _stat_identity(value: os.stat_result) -> tuple[int, ...]:
    return tuple(int(getattr(value, field)) for field in STAT_IDENTITY_FIELDS)


def _stable_file_snapshot(path: Path, *, keep_payload: bool) -> FileSnapshot:
    resolved = path.expanduser().resolve(strict=False)
    before = resolved.stat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError(f"input is not a regular file: {resolved}")
    digest = hashlib.sha256()
    chunks: list[bytes] | None = [] if keep_payload else None
    with resolved.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            if chunks is not None:
                chunks.append(chunk)
    after = resolved.stat()
    if _stat_identity(before) != _stat_identity(after):
        raise RuntimeError(f"input changed while reading: {resolved}")
    payload = b"".join(chunks) if chunks is not None else None
    return FileSnapshot(
        resolved,
        digest.hexdigest(),
        _stat_identity(after),
        stat.S_IMODE(after.st_mode),
        payload,
    )


def _assert_snapshot_unchanged(snapshot: FileSnapshot) -> None:
    current = _stable_file_snapshot(snapshot.path, keep_payload=False)
    if current.identity != snapshot.identity or current.sha256 != snapshot.sha256:
        raise RuntimeError(f"input changed after validation: {snapshot.path}")


def _parse_json_object(payload: bytes | None, path: Path) -> dict[str, Any]:
    if payload is None:  # pragma: no cover - internal misuse guard
        raise AssertionError(f"no retained payload for {path}")
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
            parse_constant=_reject_nonfinite_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON document is not an object: {path}")
    return value


def _iter_jsonl(payload: bytes | None, path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    if payload is None:  # pragma: no cover - internal misuse guard
        raise AssertionError(f"no retained payload for {path}")
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"JSONL input is not UTF-8: {path}: {exc}") from exc
    found = False
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        found = True
        try:
            value = json.loads(
                line,
                object_pairs_hook=_without_duplicate_json_keys,
                parse_constant=_reject_nonfinite_json_constant,
            )
        except (json.JSONDecodeError, ValueError) as exc:
            raise ValueError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"JSONL row is not an object at {path}:{line_number}")
        yield line_number, value
    if not found:
        raise ValueError(f"JSONL input is empty: {path}")


def _required_mapping(value: Any, description: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{description} must be an object")
    return value


def _required_text(value: Mapping[str, Any], field: str, description: str) -> str:
    observed = value.get(field)
    if not isinstance(observed, str) or not observed.strip():
        raise ValueError(f"{description} has no valid {field}")
    return observed.strip()


def _required_sha256(value: Mapping[str, Any], field: str, description: str) -> str:
    observed = _required_text(value, field, description).lower()
    if len(observed) != 64 or any(character not in "0123456789abcdef" for character in observed):
        raise ValueError(f"{description} has invalid {field}")
    return observed


def _required_nonnegative_int(value: Any, description: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{description} must be a non-negative integer")
    return value


def _required_positive_int(value: Any, description: str) -> int:
    observed = _required_nonnegative_int(value, description)
    if observed < 1:
        raise ValueError(f"{description} must be positive")
    return observed


def _required_bool(value: Any, description: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{description} must be boolean")
    return value


def _fit_weight(value: Any, description: str, *, allow_zero: bool) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{description} has invalid fit_weight")
    try:
        observed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{description} has invalid fit_weight") from exc
    lower_bound_ok = observed >= 0 if allow_zero else observed > 0
    if not math.isfinite(observed) or not lower_bound_ok:
        raise ValueError(f"{description} has invalid fit_weight")
    return observed


def _normalized_counts(value: Any, description: str) -> dict[str, int]:
    mapping = _required_mapping(value, description)
    result: dict[str, int] = {}
    for key, count in mapping.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"{description} has an invalid key")
        result[key] = _required_nonnegative_int(count, f"{description}[{key!r}]")
    return dict(sorted(result.items()))


def _normalized_dataset_counts(value: Any, description: str) -> dict[str, int]:
    result = _normalized_counts(value, description)
    if set(result) != set(DATASETS):
        raise ValueError(f"{description} must contain exactly {list(DATASETS)}")
    return {dataset: result[dataset] for dataset in DATASETS}


def _normalized_split_counts(value: Any, description: str) -> dict[str, int]:
    result = _normalized_counts(value, description)
    if set(result) != set(SPLITS):
        raise ValueError(f"{description} must contain exactly {list(SPLITS)}")
    return {split: result[split] for split in SPLITS}


def _normalized_sha_path_mapping(value: Any, description: str) -> dict[str, str]:
    mapping = _required_mapping(value, description)
    result: dict[str, str] = {}
    for raw_path, raw_sha256 in mapping.items():
        if not isinstance(raw_path, str) or not raw_path.strip():
            raise ValueError(f"{description} has an invalid path")
        path = str(Path(raw_path).expanduser().resolve(strict=False))
        digest = str(raw_sha256 or "").strip().lower()
        if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
            raise ValueError(f"{description} has an invalid SHA-256 for {path}")
        if path in result:
            raise ValueError(f"{description} resolves the same path more than once: {path}")
        result[path] = digest
    if not result:
        raise ValueError(f"{description} may not be empty")
    return dict(sorted(result.items()))


def _mode_text(mode: int) -> str:
    return f"0o{mode:03o}"


def _validate_sensitive_mode(snapshot: FileSnapshot) -> None:
    if snapshot.mode & ~MAX_SENSITIVE_MODE:
        raise PermissionError(
            "sensitive input permissions are wider than 0640: "
            f"{snapshot.path} ({_mode_text(snapshot.mode)})"
        )


def _iter_nested_strings(value: Any, key_path: tuple[str, ...] = ()) -> Iterable[tuple[tuple[str, ...], str]]:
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


def _vision_flags(record: Mapping[str, Any]) -> dict[str, bool]:
    dataset_reference = False
    path_reference = False
    token_reference = False
    for key_path, text in _iter_nested_strings(record):
        if not VISION_TOKEN.search(text):
            continue
        token_reference = True
        terminal_key = key_path[-1].casefold() if key_path else ""
        if terminal_key in {"dataset", "dataset_id", "source_dataset"}:
            dataset_reference = True
        if "path" in terminal_key or terminal_key.endswith("root"):
            path_reference = True
    return {
        "dataset": dataset_reference,
        "path": path_reference,
        "token": token_reference,
    }


def _reject_vision_record(record: Mapping[str, Any], description: str) -> None:
    flags = _vision_flags(record)
    if any(flags.values()):
        kinds = [kind for kind, present in flags.items() if present]
        raise ValueError(f"VISION reference found in {description}: {kinds}")


def _embedding_order_key(image_id: str) -> tuple[str, str]:
    digest = hashlib.sha256(
        f"{EMBEDDING_SORT_NAMESPACE}\0{image_id}".encode("utf-8")
    ).hexdigest()
    return digest, image_id


def _scan_lineage(payload: bytes | None, path: Path) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    records_by_dataset: Counter[str] = Counter()
    split_record_counts: Counter[str] = Counter()
    groups: dict[str, dict[str, Any]] = {}
    exact_groups: Counter[str] = Counter()
    records_by_id: dict[str, dict[str, Any]] = {}
    formation_label_fields_present = 0
    fodb_generation = Counter()

    for line_number, record in _iter_jsonl(payload, path):
        description = f"lineage record {line_number}"
        _reject_vision_record(record, description)
        image_id = _required_text(record, "image_id", description)
        if image_id in records_by_id:
            raise ValueError(f"lineage contains duplicate image_id: {image_id}")
        if record.get("schema_version") != LINEAGE_SCHEMA:
            raise ValueError(f"unexpected lineage schema for {image_id}")
        dataset = _required_text(record, "dataset_id", description)
        if dataset not in DATASETS:
            raise ValueError(f"unsupported lineage dataset for {image_id}: {dataset}")
        image_path = _required_text(record, "image_path", description)
        proxy_sha256 = _required_sha256(record, "proxy_sha256", description)
        group_id = _required_text(record, "semantic_group_id", description)
        exact_group_id = _required_text(record, "exact_duplicate_group_id", description)
        split = _required_text(record, "split", description)
        if split not in SPLITS:
            raise ValueError(f"unsupported lineage split for {image_id}: {split}")
        weight = _fit_weight(record.get("fit_weight"), description, allow_zero=True)
        eligible = _required_bool(
            record.get("eligible_for_semantic_fit"),
            f"{description} eligible_for_semantic_fit",
        )
        if eligible and weight <= 0:
            raise ValueError(f"eligible lineage record has non-positive fit_weight: {image_id}")
        if not eligible and not math.isclose(weight, 0.0, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(f"ineligible lineage record has non-zero fit_weight: {image_id}")
        group_size = _required_positive_int(record.get("group_size"), f"{description} group_size")
        scene_id: str | None = None
        camera_device_id: str | None = None
        if dataset == "fodb":
            scene_id = _required_text(record, "scene_id", description)
            camera_device_id = _required_text(record, "camera_device_id", description)
            fodb_generation["records"] += 1
            fodb_generation["candidate_view_records"] += int(
                record.get("eligible_for_generation_candidate_pool") is True
            )
            fodb_generation["eligible_for_generation_records_before_medoid"] += int(
                record.get("eligible_for_generation") is True
            )
            fodb_generation["nonnull_generation_medoid_records"] += int(
                record.get("generation_medoid_id") is not None
            )
            fodb_generation["pending_embedding_medoid_records"] += int(
                record.get("generation_selection_status") == "pending_embedding_medoid"
            )
        formation_label_fields_present += sum(
            str(key).casefold().startswith("formation_label") for key in record
        )
        records_by_dataset[dataset] += 1
        split_record_counts[split] += 1
        exact_groups[exact_group_id] += 1
        group = groups.setdefault(
            group_id,
            {
                "datasets": set(),
                "splits": set(),
                "weights": [],
                "image_ids": [],
                "declared_sizes": set(),
                "scene_ids": [],
                "device_ids": [],
            },
        )
        group["datasets"].add(dataset)
        group["splits"].add(split)
        group["weights"].append(weight)
        group["image_ids"].append(image_id)
        group["declared_sizes"].add(group_size)
        if dataset == "fodb":
            group["scene_ids"].append(scene_id)
            group["device_ids"].append(camera_device_id)
        records_by_id[image_id] = {
            "image_id": image_id,
            "image_path": image_path,
            "proxy_sha256": proxy_sha256,
            "dataset_id": dataset,
            "semantic_group_id": group_id,
            "split": split,
            "fit_weight": weight,
            "eligible_for_semantic_fit": eligible,
            "scene_id": scene_id,
            "camera_device_id": camera_device_id,
            "group_size": group_size,
        }

    if set(records_by_dataset) != set(DATASETS):
        raise ValueError(
            "lineage does not cover all three development datasets: "
            f"{dict(records_by_dataset)}"
        )
    semantic_groups_by_dataset: Counter[str] = Counter()
    semantic_group_counts_by_dataset_and_split: Counter[str] = Counter()
    split_group_counts: Counter[str] = Counter()
    crossing_datasets = 0
    crossing_splits = 0
    weight_errors = 0
    scene_to_groups: dict[str, set[str]] = defaultdict(set)
    fodb_scene_sizes: Counter[int] = Counter()
    fodb_devices: set[str] = set()
    fodb_scene_device_pairs: set[tuple[str, str]] = set()
    for group_id, group in groups.items():
        if len(group["datasets"]) != 1:
            crossing_datasets += 1
            continue
        dataset = next(iter(group["datasets"]))
        semantic_groups_by_dataset[dataset] += 1
        if len(group["splits"]) != 1:
            crossing_splits += 1
        else:
            split = next(iter(group["splits"]))
            split_group_counts[split] += 1
            semantic_group_counts_by_dataset_and_split[f"{dataset}:{split}"] += 1
        if not math.isclose(sum(group["weights"]), 1.0, rel_tol=0.0, abs_tol=1e-12):
            weight_errors += 1
        member_count = len(group["image_ids"])
        if group["declared_sizes"] != {member_count}:
            raise ValueError(f"lineage group_size differs from members: {group_id}")
        if dataset == "fodb":
            scenes = set(group["scene_ids"])
            if len(scenes) != 1:
                raise ValueError(f"FODB semantic group crosses scenes: {group_id}")
            scene_id = next(iter(scenes))
            scene_to_groups[scene_id].add(group_id)
            devices = list(group["device_ids"])
            if len(set(devices)) != len(devices):
                raise ValueError(f"FODB scene repeats a camera device: {scene_id}")
            fodb_scene_sizes[member_count] += 1
            for device_id in devices:
                pair = (scene_id, device_id)
                if pair in fodb_scene_device_pairs:
                    raise ValueError(f"duplicate FODB scene/device pair: {pair}")
                fodb_scene_device_pairs.add(pair)
                fodb_devices.add(device_id)
    if crossing_datasets:
        raise ValueError(f"semantic groups crossing datasets: {crossing_datasets}")
    if crossing_splits:
        raise ValueError(f"semantic groups crossing splits: {crossing_splits}")
    if weight_errors:
        raise ValueError(f"semantic group fit_weight sum errors: {weight_errors}")
    scenes_crossing_groups = [
        scene_id for scene_id, group_ids in scene_to_groups.items() if len(group_ids) != 1
    ]
    if scenes_crossing_groups:
        raise ValueError(
            "FODB scenes cross semantic groups: "
            f"{scenes_crossing_groups[:5]}"
        )

    summary = {
        "records": len(records_by_id),
        "records_by_dataset": dict(sorted(records_by_dataset.items())),
        "split_record_counts": dict(sorted(split_record_counts.items())),
        "semantic_groups": len(groups),
        "semantic_groups_by_dataset": dict(sorted(semantic_groups_by_dataset.items())),
        "semantic_group_counts_by_dataset_and_split": dict(
            sorted(semantic_group_counts_by_dataset_and_split.items())
        ),
        "split_group_counts": dict(sorted(split_group_counts.items())),
        "semantic_groups_crossing_datasets": crossing_datasets,
        "semantic_groups_crossing_main_splits": crossing_splits,
        "semantic_group_fit_weight_sum_errors": weight_errors,
        "exact_groups": len(exact_groups),
        "exact_duplicate_groups": sum(count > 1 for count in exact_groups.values()),
        "exact_duplicate_records": sum(
            count for count in exact_groups.values() if count > 1
        ),
        "formation_label_fields_present": formation_label_fields_present,
        "vision_references": {
            "dataset_references": 0,
            "path_references": 0,
            "token_references": 0,
            "record_references": 0,
        },
        "fodb": {
            "scene_groups": len(scene_to_groups),
            "scene_size_distribution": {
                str(size): count for size, count in sorted(fodb_scene_sizes.items())
            },
            "unique_camera_device_ids": len(fodb_devices),
            "unique_scene_device_pairs": len(fodb_scene_device_pairs),
            "semantic_groups_crossing_scenes": 0,
            "scenes_crossing_semantic_groups": 0,
            "scene_groups_with_duplicate_camera_devices": 0,
        },
        "fodb_generation": dict(fodb_generation),
    }
    return summary, records_by_id


def _scan_embedding(
    payload: bytes | None,
    path: Path,
    *,
    lineage_sha256: str,
    lineage_records: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    eligible_ids = {
        image_id
        for image_id, record in lineage_records.items()
        if record["eligible_for_semantic_fit"] is True
    }
    seen_ids: set[str] = set()
    proxy_hashes: set[str] = set()
    records_by_dataset: Counter[str] = Counter()
    split_record_counts: Counter[str] = Counter()
    groups: dict[str, dict[str, Any]] = {}
    previous_order_key: tuple[str, str] | None = None
    for line_number, record in _iter_jsonl(payload, path):
        description = f"embedding record {line_number}"
        _reject_vision_record(record, description)
        image_id = _required_text(record, "image_id", description)
        if image_id in seen_ids:
            raise ValueError(f"embedding manifest contains duplicate image_id: {image_id}")
        if record.get("schema_version") != EMBEDDING_SCHEMA:
            raise ValueError(f"unexpected embedding schema for {image_id}")
        order_key = _embedding_order_key(image_id)
        if previous_order_key is not None and order_key < previous_order_key:
            raise ValueError("embedding manifest is not in canonical Qwen order")
        previous_order_key = order_key
        expected = lineage_records.get(image_id)
        if expected is None or image_id not in eligible_ids:
            raise ValueError(f"embedding record is not lineage-fit eligible: {image_id}")
        dataset = _required_text(record, "dataset_id", description)
        if dataset not in DATASETS:
            raise ValueError(f"unsupported embedding dataset for {image_id}: {dataset}")
        image_path = _required_text(record, "image_path", description)
        proxy_sha256 = _required_sha256(record, "proxy_sha256", description)
        group_id = _required_text(record, "semantic_group_id", description)
        split = _required_text(record, "split", description)
        if split not in SPLITS:
            raise ValueError(f"unsupported embedding split for {image_id}: {split}")
        weight = _fit_weight(record.get("fit_weight"), description, allow_zero=False)
        record_lineage_sha256 = _required_sha256(
            record, "lineage_manifest_sha256", description
        )
        if record_lineage_sha256 != lineage_sha256:
            raise ValueError(f"embedding lineage hash differs for {image_id}")
        comparisons = {
            "image_path": (image_path, expected["image_path"]),
            "proxy_sha256": (proxy_sha256, expected["proxy_sha256"]),
            "dataset_id": (dataset, expected["dataset_id"]),
            "semantic_group_id": (group_id, expected["semantic_group_id"]),
            "split": (split, expected["split"]),
        }
        for field, (observed, reference) in comparisons.items():
            if observed != reference:
                raise ValueError(
                    f"embedding {field} differs from lineage for {image_id}"
                )
        if not math.isclose(
            weight, float(expected["fit_weight"]), rel_tol=0.0, abs_tol=1e-12
        ):
            raise ValueError(f"embedding fit_weight differs from lineage for {image_id}")
        scene_id: str | None = None
        camera_device_id: str | None = None
        if dataset == "fodb":
            scene_id = _required_text(record, "scene_id", description)
            camera_device_id = _required_text(record, "camera_device_id", description)
            if scene_id != expected["scene_id"]:
                raise ValueError(f"embedding scene_id differs from lineage for {image_id}")
            if camera_device_id != expected["camera_device_id"]:
                raise ValueError(
                    f"embedding camera_device_id differs from lineage for {image_id}"
                )
        seen_ids.add(image_id)
        proxy_hashes.add(proxy_sha256)
        records_by_dataset[dataset] += 1
        split_record_counts[split] += 1
        group = groups.setdefault(
            group_id,
            {
                "datasets": set(),
                "splits": set(),
                "weights": [],
                "scene_ids": [],
                "device_ids": [],
                "expected_sizes": set(),
            },
        )
        group["datasets"].add(dataset)
        group["splits"].add(split)
        group["weights"].append(weight)
        if dataset == "fodb":
            group["scene_ids"].append(scene_id)
            group["device_ids"].append(camera_device_id)
            group["expected_sizes"].add(int(expected["group_size"]))

    missing = sorted(eligible_ids - seen_ids)
    extra = sorted(seen_ids - eligible_ids)
    if missing or extra:
        raise ValueError(
            "embedding membership differs from lineage-fit eligibility: "
            f"missing={missing[:5]}, extra={extra[:5]}"
        )
    if set(records_by_dataset) != set(DATASETS):
        raise ValueError(
            "embedding manifest does not cover all three datasets: "
            f"{dict(records_by_dataset)}"
        )
    if len(proxy_hashes) != len(seen_ids):
        raise ValueError("embedding manifest contains duplicate proxy_sha256 values")

    groups_by_dataset: Counter[str] = Counter()
    split_group_counts: Counter[str] = Counter()
    scene_to_groups: dict[str, set[str]] = defaultdict(set)
    scene_size_distribution: Counter[int] = Counter()
    devices: set[str] = set()
    scene_device_pairs: set[tuple[str, str]] = set()
    for group_id, group in groups.items():
        if len(group["datasets"]) != 1:
            raise ValueError(f"embedding semantic group crosses datasets: {group_id}")
        if len(group["splits"]) != 1:
            raise ValueError(f"embedding semantic group crosses splits: {group_id}")
        dataset = next(iter(group["datasets"]))
        split = next(iter(group["splits"]))
        groups_by_dataset[dataset] += 1
        split_group_counts[split] += 1
        if not math.isclose(sum(group["weights"]), 1.0, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(
                f"embedding semantic group fit_weight sum differs from one: {group_id}"
            )
        if dataset == "fodb":
            scenes = set(group["scene_ids"])
            if len(scenes) != 1:
                raise ValueError(f"embedding FODB semantic group crosses scenes: {group_id}")
            scene_id = next(iter(scenes))
            scene_to_groups[scene_id].add(group_id)
            device_ids = list(group["device_ids"])
            if len(set(device_ids)) != len(device_ids):
                raise ValueError(f"embedding FODB scene repeats a camera device: {scene_id}")
            if group["expected_sizes"] != {len(device_ids)}:
                raise ValueError(f"embedding FODB scene size differs from lineage: {scene_id}")
            scene_size_distribution[len(device_ids)] += 1
            for device_id in device_ids:
                pair = (scene_id, device_id)
                if pair in scene_device_pairs:
                    raise ValueError(f"duplicate embedding FODB scene/device pair: {pair}")
                scene_device_pairs.add(pair)
                devices.add(device_id)
    crossing_scenes = [
        scene_id for scene_id, group_ids in scene_to_groups.items() if len(group_ids) != 1
    ]
    if crossing_scenes:
        raise ValueError(f"embedding FODB scenes cross semantic groups: {crossing_scenes[:5]}")

    return {
        "records": len(seen_ids),
        "records_by_dataset": dict(sorted(records_by_dataset.items())),
        "records_by_split": dict(sorted(split_record_counts.items())),
        "semantic_groups": len(groups),
        "semantic_groups_by_dataset": dict(sorted(groups_by_dataset.items())),
        "semantic_groups_by_split": dict(sorted(split_group_counts.items())),
        "unique_proxy_sha256": len(proxy_hashes),
        "semantic_group_fit_weight_sum_errors": 0,
        "semantic_groups_crossing_datasets": 0,
        "semantic_groups_crossing_splits": 0,
        "vision_references": {
            "dataset_references": 0,
            "path_references": 0,
            "token_references": 0,
            "record_references": 0,
        },
        "fodb": {
            "records": records_by_dataset["fodb"],
            "scene_groups": len(scene_to_groups),
            "semantic_groups": groups_by_dataset["fodb"],
            "scene_size_distribution": {
                str(size): count
                for size, count in sorted(scene_size_distribution.items())
            },
            "minimum_scene_size": min(scene_size_distribution) if scene_size_distribution else None,
            "maximum_scene_size": max(scene_size_distribution) if scene_size_distribution else None,
            "unique_camera_device_ids": len(devices),
            "unique_scene_device_pairs": len(scene_device_pairs),
            "semantic_groups_crossing_scenes": 0,
            "scenes_crossing_semantic_groups": 0,
            "scene_groups_with_duplicate_camera_devices": 0,
            "scene_size_field_mismatches": 0,
        },
    }


def _validate_prior_audit(prior: Mapping[str, Any]) -> tuple[Mapping[str, Any], dict[str, str]]:
    if prior.get("schema_version") != PRIOR_AUDIT_SCHEMA:
        raise ValueError("prior audit has an unsupported schema")
    if prior.get("status") != PRIOR_AUDIT_STATUS:
        raise ValueError("prior audit is not a complete pre-generation audit")
    inputs = _required_mapping(prior.get("inputs"), "prior audit inputs")
    _required_sha256(inputs, "lineage_sha256", "prior audit inputs")
    _required_nonnegative_int(inputs.get("lineage_records"), "prior audit lineage_records")
    finalized = _normalized_sha_path_mapping(
        inputs.get("input_finalized_manifests"),
        "prior audit input_finalized_manifests",
    )
    if len(finalized) != len(DATASETS):
        raise ValueError("prior audit must bind three finalized manifests")
    for field in INHERITED_FIELDS:
        _required_mapping(prior.get(field), f"prior audit {field}")
    vision = _required_mapping(
        prior.get("vision_external_holdout"), "prior audit vision_external_holdout"
    )
    for field in ("input_manifest_references", "lineage_record_references"):
        if _required_nonnegative_int(vision.get(field), f"prior audit {field}") != 0:
            raise ValueError("prior audit contains VISION development references")
    if vision.get("status") != "unseen_and_reserved":
        raise ValueError("prior audit does not reserve VISION as an external holdout")
    return inputs, finalized


def _validate_lineage_qa(
    qa: Mapping[str, Any],
    *,
    lineage_path: Path,
    lineage_sha256: str,
    summary: Mapping[str, Any],
    finalized_manifests: Mapping[str, str],
) -> None:
    if qa.get("schema_version") != LINEAGE_QA_SCHEMA:
        raise ValueError("lineage QA has an unsupported schema")
    if qa.get("status") != "complete":
        raise ValueError("lineage QA is not complete")
    configured_output = Path(
        _required_text(qa, "output", "lineage QA")
    ).expanduser().resolve(strict=False)
    if configured_output != lineage_path:
        raise ValueError("lineage QA output path differs from the supplied lineage")
    if _required_sha256(qa, "output_sha256", "lineage QA") != lineage_sha256:
        raise ValueError("lineage QA output_sha256 differs from the supplied lineage")
    if qa.get("input_manifest_mode") != "finalized_proxy_manifest_v1":
        raise ValueError("lineage QA does not use finalized proxy manifests")
    qa_finalized = _normalized_sha_path_mapping(
        qa.get("input_finalized_manifests"),
        "lineage QA input_finalized_manifests",
    )
    qa_inputs = _normalized_sha_path_mapping(
        qa.get("input_manifests"), "lineage QA input_manifests"
    )
    if qa_finalized != dict(finalized_manifests) or qa_inputs != dict(finalized_manifests):
        raise ValueError("lineage QA finalized manifest hashes differ")
    expected_scalars = {
        "records": summary["records"],
        "semantic_groups": summary["semantic_groups"],
        "semantic_group_fit_weight_sum_errors": summary[
            "semantic_group_fit_weight_sum_errors"
        ],
        "semantic_groups_crossing_splits": summary[
            "semantic_groups_crossing_main_splits"
        ],
    }
    for field, expected in expected_scalars.items():
        observed = _required_nonnegative_int(qa.get(field), f"lineage QA {field}")
        if observed != expected:
            raise ValueError(f"lineage QA {field} differs: {observed} != {expected}")
    expected_mappings = {
        "records_by_dataset": summary["records_by_dataset"],
        "semantic_groups_by_dataset": summary["semantic_groups_by_dataset"],
        "split_record_counts": summary["split_record_counts"],
        "split_group_counts": summary["split_group_counts"],
    }
    for field, expected in expected_mappings.items():
        observed = _normalized_counts(qa.get(field), f"lineage QA {field}")
        if observed != dict(sorted(expected.items())):
            raise ValueError(f"lineage QA {field} differs")
    if expected_scalars["semantic_group_fit_weight_sum_errors"] != 0:
        raise ValueError("lineage has fit_weight sum errors")
    if expected_scalars["semantic_groups_crossing_splits"] != 0:
        raise ValueError("lineage has semantic groups crossing splits")
    for field in (
        "matches_configured_semantic_group_count",
        "matches_expected_full_semantic_group_count",
        "matches_expected_full_semantic_groups_by_dataset",
    ):
        if qa.get(field) is not True:
            raise ValueError(f"lineage QA {field} is not true")
    if qa.get("dataset_balance_applied") is not False:
        raise ValueError("lineage QA must declare dataset_balance_applied=false")


def _validate_embedding_qa(
    qa: Mapping[str, Any],
    *,
    embedding_path: Path,
    embedding_sha256: str,
    lineage_path: Path,
    lineage_sha256: str,
    summary: Mapping[str, Any],
) -> None:
    if qa.get("schema_version") != EMBEDDING_QA_SCHEMA:
        raise ValueError("embedding QA has an unsupported schema")
    if qa.get("status") != "complete":
        raise ValueError("embedding QA is not complete")
    configured_output = Path(
        _required_text(qa, "output_manifest_path", "embedding QA")
    ).expanduser().resolve(strict=False)
    if configured_output != embedding_path:
        raise ValueError("embedding QA output path differs from the supplied manifest")
    if _required_sha256(
        qa, "output_manifest_sha256", "embedding QA"
    ) != embedding_sha256:
        raise ValueError("embedding QA output hash differs from the supplied manifest")
    configured_lineage = Path(
        _required_text(qa, "lineage_manifest_path", "embedding QA")
    ).expanduser().resolve(strict=False)
    if configured_lineage != lineage_path:
        raise ValueError("embedding QA lineage path differs")
    if _required_sha256(
        qa, "lineage_manifest_sha256", "embedding QA"
    ) != lineage_sha256:
        raise ValueError("embedding QA lineage hash differs")
    for field in ("records", "semantic_groups"):
        observed = _required_nonnegative_int(qa.get(field), f"embedding QA {field}")
        if observed != summary[field]:
            raise ValueError(f"embedding QA {field} differs")
    for field in ("records_by_dataset", "semantic_groups_by_dataset"):
        observed = _normalized_counts(qa.get(field), f"embedding QA {field}")
        if observed != dict(sorted(summary[field].items())):
            raise ValueError(f"embedding QA {field} differs")
    if qa.get("sort_policy") != EMBEDDING_SORT_POLICY:
        raise ValueError("embedding QA sort policy differs")
    if qa.get("sort_namespace") != EMBEDDING_SORT_NAMESPACE:
        raise ValueError("embedding QA sort namespace differs")
    if qa.get("dataset_balance_applied") is not False:
        raise ValueError("embedding QA must declare dataset_balance_applied=false")
    if qa.get("fit_weight_scope") != "within_semantic_group_only":
        raise ValueError("embedding QA fit_weight_scope differs")


def _compare_prior_recomputed(
    prior: Mapping[str, Any],
    lineage: Mapping[str, Any],
    embedding: Mapping[str, Any],
) -> None:
    prior_dataset_records = _normalized_dataset_counts(
        prior.get("dataset_records"), "prior audit dataset_records"
    )
    if prior_dataset_records != {
        dataset: int(lineage["records_by_dataset"][dataset]) for dataset in DATASETS
    }:
        raise ValueError("prior audit dataset_records differ from recomputed lineage")
    prior_lineage = _required_mapping(
        prior.get("lineage_invariants"), "prior audit lineage_invariants"
    )
    lineage_fields = (
        "exact_groups",
        "exact_duplicate_groups",
        "semantic_groups",
        "semantic_group_fit_weight_sum_errors",
        "semantic_groups_crossing_main_splits",
    )
    for field in lineage_fields:
        observed = _required_nonnegative_int(
            prior_lineage.get(field), f"prior audit lineage_invariants.{field}"
        )
        if observed != lineage[field]:
            raise ValueError(f"prior audit lineage invariant differs: {field}")
    prior_group_splits = _normalized_counts(
        prior_lineage.get("semantic_group_counts_by_dataset_and_split"),
        "prior audit semantic_group_counts_by_dataset_and_split",
    )
    if prior_group_splits != dict(
        sorted(lineage["semantic_group_counts_by_dataset_and_split"].items())
    ):
        raise ValueError("prior audit semantic group split counts differ")
    prior_embedding = _required_mapping(
        prior.get("embedding_input"), "prior audit embedding_input"
    )
    if _required_nonnegative_int(prior_embedding.get("records"), "prior embedding records") != embedding["records"]:
        raise ValueError("prior audit embedding record count differs")
    if _normalized_dataset_counts(
        prior_embedding.get("records_by_dataset"), "prior embedding records_by_dataset"
    ) != {dataset: int(embedding["records_by_dataset"][dataset]) for dataset in DATASETS}:
        raise ValueError("prior audit embedding dataset counts differ")
    if _required_nonnegative_int(
        prior_embedding.get("semantic_groups_after_fodb_medoid"),
        "prior embedding semantic_groups_after_fodb_medoid",
    ) != embedding["semantic_groups"]:
        raise ValueError("prior audit embedding semantic group count differs")
    if _required_nonnegative_int(
        prior_embedding.get("unique_proxy_sha256"), "prior embedding unique_proxy_sha256"
    ) != embedding["unique_proxy_sha256"]:
        raise ValueError("prior audit embedding proxy hash count differs")


def _verify_finalized_manifests(
    finalized_manifests: Mapping[str, str],
) -> list[FileSnapshot]:
    snapshots: list[FileSnapshot] = []
    for path_text, expected_sha256 in finalized_manifests.items():
        snapshot = _stable_file_snapshot(Path(path_text), keep_payload=False)
        _validate_sensitive_mode(snapshot)
        if snapshot.sha256 != expected_sha256:
            raise ValueError(
                f"finalized manifest hash differs from lineage QA: {snapshot.path}"
            )
        snapshots.append(snapshot)
    return snapshots


def _compose_report(
    *,
    prior: Mapping[str, Any],
    prior_snapshot: FileSnapshot,
    lineage_snapshot: FileSnapshot,
    lineage_qa_snapshot: FileSnapshot,
    embedding_snapshot: FileSnapshot,
    embedding_qa_snapshot: FileSnapshot,
    tool_snapshot: FileSnapshot,
    finalized_manifests: Mapping[str, str],
    lineage_summary: Mapping[str, Any],
    embedding_summary: Mapping[str, Any],
    sensitive_snapshots: Sequence[FileSnapshot],
) -> dict[str, Any]:
    inherited_status = {
        field: "inherited_due_to_identical_lineage_sha" for field in INHERITED_FIELDS
    }
    embedding_input = {
        "records": embedding_summary["records"],
        "records_by_dataset": embedding_summary["records_by_dataset"],
        "records_by_split": embedding_summary["records_by_split"],
        "semantic_groups": embedding_summary["semantic_groups"],
        "semantic_groups_by_dataset": embedding_summary["semantic_groups_by_dataset"],
        "semantic_groups_by_split": embedding_summary["semantic_groups_by_split"],
        "semantic_groups_after_fodb_medoid": embedding_summary["semantic_groups"],
        "unique_proxy_sha256": embedding_summary["unique_proxy_sha256"],
        "raise_exact_duplicate_aliases_excluded": (
            int(lineage_summary["records_by_dataset"]["raise"])
            - int(embedding_summary["records_by_dataset"]["raise"])
        ),
        "dataset_balance_applied": False,
        "fit_weight_scope": "within_semantic_group_only",
        "formal_embedding_policy": copy.deepcopy(FORMAL_EMBEDDING_POLICY),
        "embedding_vectors_verified": False,
        "extraction_status": "pending_gpu_extraction",
        "interpretation": (
            "Embed every lineage-fit-eligible source/root view first; retain all "
            "FODB device views until one embedding medoid is selected per scene."
        ),
    }
    fodb_generation_values = lineage_summary["fodb_generation"]
    fodb_generation = {
        "candidate_view_records": int(
            fodb_generation_values.get("candidate_view_records", 0)
        ),
        "eligible_for_generation_records_before_medoid": int(
            fodb_generation_values.get(
                "eligible_for_generation_records_before_medoid", 0
            )
        ),
        "nonnull_generation_medoid_records": int(
            fodb_generation_values.get("nonnull_generation_medoid_records", 0)
        ),
        "pending_embedding_medoid_records": int(
            fodb_generation_values.get("pending_embedding_medoid_records", 0)
        ),
        "scene_groups": embedding_summary["fodb"]["scene_groups"],
        "selection_rule": [
            "nearest_view_to_l2_normalized_scene_embedding_prototype"
        ],
        "status": "pending_embedding_medoid",
    }
    privacy = copy.deepcopy(
        _required_mapping(prior.get("privacy_permissions"), "prior privacy_permissions")
    )
    privacy.update(
        {
            "lineage_mode": _mode_text(lineage_snapshot.mode),
            "recommended_maximum_mode": "0640",
            "ordinary_sensitive_input_modes": {
                str(snapshot.path): _mode_text(snapshot.mode)
                for snapshot in sorted(sensitive_snapshots, key=lambda item: str(item.path))
            },
            "all_ordinary_sensitive_inputs_at_or_below_0640": True,
            "directories_checked": False,
        }
    )
    report: dict[str, Any] = {
        "schema_version": AUDIT_SCHEMA,
        "status": PRIOR_AUDIT_STATUS,
        "inputs": {
            "prior_audit_path": str(prior_snapshot.path),
            "prior_audit_sha256": prior_snapshot.sha256,
            "lineage_path": str(lineage_snapshot.path),
            "lineage_sha256": lineage_snapshot.sha256,
            "lineage_records": lineage_summary["records"],
            "lineage_qa_path": str(lineage_qa_snapshot.path),
            "lineage_qa_sha256": lineage_qa_snapshot.sha256,
            "lineage_qa_contains_output_sha256": True,
            "embedding_manifest_path": str(embedding_snapshot.path),
            "embedding_manifest_sha256": embedding_snapshot.sha256,
            "embedding_records": embedding_summary["records"],
            "embedding_qa_path": str(embedding_qa_snapshot.path),
            "embedding_qa_sha256": embedding_qa_snapshot.sha256,
            "embedding_qa_contains_output_manifest_sha256": True,
            "input_finalized_manifests": dict(finalized_manifests),
            "audit_tool_path": str(tool_snapshot.path),
            "audit_tool_sha256": tool_snapshot.sha256,
        },
        "lineage_identity": {
            "byte_identical_to_prior_audited_lineage": True,
            "actual_lineage_sha256": lineage_snapshot.sha256,
            "prior_audit_lineage_sha256": lineage_snapshot.sha256,
            "lineage_qa_output_sha256": lineage_snapshot.sha256,
            "inherited_statistics_basis": "identical_lineage_bytes",
        },
        "inherited_section_status": inherited_status,
        "dataset_records": lineage_summary["records_by_dataset"],
        "lineage_invariants": {
            field: lineage_summary[field]
            for field in (
                "exact_groups",
                "exact_duplicate_groups",
                "exact_duplicate_records",
                "semantic_groups",
                "semantic_groups_by_dataset",
                "semantic_group_counts_by_dataset_and_split",
                "split_record_counts",
                "split_group_counts",
                "semantic_groups_crossing_datasets",
                "semantic_groups_crossing_main_splits",
                "semantic_group_fit_weight_sum_errors",
            )
        },
        "embedding_input": embedding_input,
        "embedding_invariants": {
            field: embedding_summary[field]
            for field in (
                "semantic_group_fit_weight_sum_errors",
                "semantic_groups_crossing_datasets",
                "semantic_groups_crossing_splits",
            )
        },
        "fodb_embedding_invariants": embedding_summary["fodb"],
        "fodb_generation": fodb_generation,
        "formation_label_fields_present": lineage_summary[
            "formation_label_fields_present"
        ],
        "vision_external_holdout": {
            "lineage_record_references": 0,
            "embedding_manifest_references": 0,
            "input_manifest_references": 0,
            "lineage_dataset_references": 0,
            "lineage_path_references": 0,
            "lineage_token_references": 0,
            "embedding_dataset_references": 0,
            "embedding_path_references": 0,
            "embedding_token_references": 0,
            "status": "unseen_and_reserved",
        },
        "privacy_permissions": privacy,
        "embedding_extraction_gate": {
            "input_manifest_and_lineage_verified": True,
            "embedding_vectors_verified": False,
            "status": "pending_gpu_extraction",
            "formal_embedding_policy": copy.deepcopy(FORMAL_EMBEDDING_POLICY),
            "claim_scope": (
                "This audit validates the formal embedding input manifest and lineage "
                "only; it does not claim that embedding vectors have been generated."
            ),
        },
    }
    for field in INHERITED_FIELDS:
        report[field] = copy.deepcopy(prior[field])
    pre_generation_gate = report["pre_generation_gate"]
    prior_gate_status = pre_generation_gate.get("status")
    pre_generation_gate["inherited_status_before_v2_refresh"] = prior_gate_status
    pre_generation_gate["status"] = (
        "pending_formal_gpu_embedding_extraction_medoid_quota_and_label_plan"
    )
    pre_generation_gate["formal_embedding_policy"] = copy.deepcopy(
        FORMAL_EMBEDDING_POLICY
    )
    pre_generation_gate["embedding_vectors_verified"] = False
    pre_generation_gate["v2_policy_update"] = (
        "formal_policy_appended_after_inheriting_lineage_bound_v1_controls"
    )
    return report


def _atomic_write_json_no_clobber(path: Path, value: Mapping[str, Any]) -> None:
    if os.path.lexists(path):
        raise FileExistsError(f"audit v2 output already exists: {path}")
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
                f"audit v2 output appeared during construction: {path}"
            ) from exc
        temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def build_root_audit_v2(
    prior_audit_path: Path,
    lineage_manifest_path: Path,
    lineage_qa_path: Path,
    embedding_manifest_path: Path,
    embedding_qa_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    prior_path = prior_audit_path.expanduser().resolve(strict=False)
    lineage_path = lineage_manifest_path.expanduser().resolve(strict=False)
    lineage_qa = lineage_qa_path.expanduser().resolve(strict=False)
    embedding_path = embedding_manifest_path.expanduser().resolve(strict=False)
    embedding_qa = embedding_qa_path.expanduser().resolve(strict=False)
    output = output_path.expanduser().resolve(strict=False)
    tool_path = Path(__file__).resolve()
    explicit_inputs = (prior_path, lineage_path, lineage_qa, embedding_path, embedding_qa)
    if len(set(explicit_inputs)) != len(explicit_inputs):
        raise ValueError("root-audit input paths must be distinct")
    if output in {*explicit_inputs, tool_path}:
        raise ValueError("root-audit output must be distinct from every input and the tool")
    if output == prior_path:
        raise ValueError("root shortcut audit v1 may never be overwritten")
    if os.path.lexists(output):
        raise FileExistsError(f"audit v2 output already exists: {output}")

    prior_snapshot = _stable_file_snapshot(prior_path, keep_payload=True)
    lineage_snapshot = _stable_file_snapshot(lineage_path, keep_payload=True)
    lineage_qa_snapshot = _stable_file_snapshot(lineage_qa, keep_payload=True)
    embedding_snapshot = _stable_file_snapshot(embedding_path, keep_payload=True)
    embedding_qa_snapshot = _stable_file_snapshot(embedding_qa, keep_payload=True)
    tool_snapshot = _stable_file_snapshot(tool_path, keep_payload=False)
    explicit_sensitive = [
        prior_snapshot,
        lineage_snapshot,
        lineage_qa_snapshot,
        embedding_snapshot,
        embedding_qa_snapshot,
    ]
    for snapshot in explicit_sensitive:
        _validate_sensitive_mode(snapshot)

    prior = _parse_json_object(prior_snapshot.payload, prior_snapshot.path)
    lineage_qa_value = _parse_json_object(
        lineage_qa_snapshot.payload, lineage_qa_snapshot.path
    )
    embedding_qa_value = _parse_json_object(
        embedding_qa_snapshot.payload, embedding_qa_snapshot.path
    )
    prior_inputs, prior_finalized = _validate_prior_audit(prior)
    qa_finalized = _normalized_sha_path_mapping(
        lineage_qa_value.get("input_finalized_manifests"),
        "lineage QA input_finalized_manifests",
    )
    if qa_finalized != prior_finalized:
        raise ValueError("lineage QA finalized manifest hashes differ from prior audit")
    finalized_snapshots = _verify_finalized_manifests(qa_finalized)

    if lineage_snapshot.sha256 != _required_sha256(
        prior_inputs, "lineage_sha256", "prior audit inputs"
    ):
        raise ValueError(
            "actual lineage SHA differs from prior audit; inherited statistics are unsafe"
        )
    lineage_summary, lineage_records = _scan_lineage(
        lineage_snapshot.payload, lineage_snapshot.path
    )
    if lineage_summary["records"] != _required_nonnegative_int(
        prior_inputs.get("lineage_records"), "prior audit lineage_records"
    ):
        raise ValueError("actual lineage record count differs from prior audit")
    _validate_lineage_qa(
        lineage_qa_value,
        lineage_path=lineage_snapshot.path,
        lineage_sha256=lineage_snapshot.sha256,
        summary=lineage_summary,
        finalized_manifests=qa_finalized,
    )

    embedding_summary = _scan_embedding(
        embedding_snapshot.payload,
        embedding_snapshot.path,
        lineage_sha256=lineage_snapshot.sha256,
        lineage_records=lineage_records,
    )
    _validate_embedding_qa(
        embedding_qa_value,
        embedding_path=embedding_snapshot.path,
        embedding_sha256=embedding_snapshot.sha256,
        lineage_path=lineage_snapshot.path,
        lineage_sha256=lineage_snapshot.sha256,
        summary=embedding_summary,
    )
    _compare_prior_recomputed(prior, lineage_summary, embedding_summary)
    # Compare the common lineage/embedding scene/device invariants explicitly;
    # the embedding summary contains a few additional descriptive fields.
    common_fodb_fields = (
        "scene_groups",
        "scene_size_distribution",
        "unique_camera_device_ids",
        "unique_scene_device_pairs",
        "semantic_groups_crossing_scenes",
        "scenes_crossing_semantic_groups",
        "scene_groups_with_duplicate_camera_devices",
    )
    if any(
        embedding_summary["fodb"][field] != lineage_summary["fodb"][field]
        for field in common_fodb_fields
    ):
        raise ValueError("FODB lineage and embedding scene/device invariants differ")

    sensitive_snapshots = [*explicit_sensitive, *finalized_snapshots]
    report = _compose_report(
        prior=prior,
        prior_snapshot=prior_snapshot,
        lineage_snapshot=lineage_snapshot,
        lineage_qa_snapshot=lineage_qa_snapshot,
        embedding_snapshot=embedding_snapshot,
        embedding_qa_snapshot=embedding_qa_snapshot,
        tool_snapshot=tool_snapshot,
        finalized_manifests=qa_finalized,
        lineage_summary=lineage_summary,
        embedding_summary=embedding_summary,
        sensitive_snapshots=sensitive_snapshots,
    )

    # Release the two large retained byte buffers before the second hashing pass.
    lineage_snapshot.payload = None
    embedding_snapshot.payload = None
    snapshots_to_revalidate = [*sensitive_snapshots, tool_snapshot]
    for snapshot in snapshots_to_revalidate:
        _assert_snapshot_unchanged(snapshot)
    _atomic_write_json_no_clobber(output, report)
    return report


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    report = build_root_audit_v2(
        args.prior_audit,
        args.lineage_manifest,
        args.lineage_qa,
        args.embedding_manifest,
        args.embedding_qa,
        args.output,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

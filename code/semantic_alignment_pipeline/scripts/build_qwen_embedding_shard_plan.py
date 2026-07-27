#!/usr/bin/env python3
"""Build a deterministic contiguous-shard plan for Qwen image embeddings."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence


MANIFEST_SCHEMA = "semantic_embedding_input_manifest_v1"
QA_SCHEMA = "semantic_embedding_input_manifest_report_v1"
PLAN_SCHEMA = "qwen_embedding_shard_plan_v1"
ORDER_NAMESPACE = "formation-history-qwen-embedding-order-v1"
SORT_POLICY = "sha256(namespace_nul_image_id)_then_image_id_lexical"
DATASETS = ("raise", "fivek", "fodb")
SPLITS = ("train", "validation", "test")
FULL_RECORDS_BY_DATASET = {"raise": 7822, "fivek": 5000, "fodb": 3851}
FULL_GROUPS_BY_DATASET = {"raise": 7822, "fivek": 5000, "fodb": 143}
FULL_FODB_DEVICE_COUNT = 27
DEFAULT_SHARD_SIZE = 2048
DEFAULT_PART_PREFIX = "qwen3vl2b"
STAT_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
SAFE_PART_PREFIX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a deterministic Qwen embedding shard plan"
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-qa", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--shard-size", type=int, default=DEFAULT_SHARD_SIZE)
    parser.add_argument("--part-prefix", default=DEFAULT_PART_PREFIX)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args(argv)


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _stat_identity(stat: os.stat_result) -> tuple[int, int, int, int]:
    return tuple(int(getattr(stat, field)) for field in STAT_IDENTITY_FIELDS)


def _stable_file_snapshot(path: Path) -> tuple[bytes, tuple[int, int, int, int]]:
    before = path.stat()
    if not path.is_file():
        raise ValueError(f"input is not a regular file: {path}")
    payload = path.read_bytes()
    after = path.stat()
    if any(
        getattr(before, field) != getattr(after, field)
        for field in STAT_IDENTITY_FIELDS
    ):
        raise RuntimeError(f"input changed while reading: {path}")
    return payload, _stat_identity(after)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _parse_json_object(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON in {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON document is not an object: {path}")
    return value


def _parse_jsonl(payload: bytes, path: Path) -> list[dict[str, Any]]:
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"manifest is not UTF-8: {path}: {exc}") from exc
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
            raise ValueError(
                f"invalid manifest JSON at {path}:{line_number}: {exc}"
            ) from exc
        if not isinstance(value, dict):
            raise ValueError(
                f"manifest row is not an object at {path}:{line_number}"
            )
        rows.append(value)
    if not rows:
        raise ValueError(f"embedding manifest is empty: {path}")
    return rows


def _required_text(record: Mapping[str, Any], field: str, description: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{description} has no valid {field}")
    return value.strip()


def _required_sha256(record: Mapping[str, Any], field: str, description: str) -> str:
    value = _required_text(record, field, description).lower()
    if len(value) != 64 or any(
        character not in "0123456789abcdef" for character in value
    ):
        raise ValueError(f"{description} has invalid {field}")
    return value


def embedding_order_key(image_id: str) -> tuple[str, str]:
    digest = hashlib.sha256(
        f"{ORDER_NAMESPACE}\0{image_id}".encode("utf-8")
    ).hexdigest()
    return digest, image_id


def _validate_manifest_records(
    records: Sequence[Mapping[str, Any]],
) -> tuple[
    list[str],
    Counter[str],
    Counter[str],
    list[str],
    str,
    Counter[str],
    int,
]:
    image_ids: list[str] = []
    proxy_hashes: list[str] = []
    dataset_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    lineage_hashes: set[str] = set()
    fodb_device_ids: set[str] = set()
    groups: dict[str, list[tuple[str, str, float, str | None, str | None]]] = {}
    for index, record in enumerate(records):
        description = f"manifest record {index}"
        image_id = _required_text(record, "image_id", description)
        if record.get("schema_version") != MANIFEST_SCHEMA:
            raise ValueError(f"unexpected manifest schema for {image_id}")
        _required_text(record, "image_path", description)
        proxy_hashes.append(_required_sha256(record, "proxy_sha256", description))
        dataset = _required_text(record, "dataset_id", description)
        if dataset not in DATASETS:
            raise ValueError(f"unsupported dataset for {image_id}: {dataset}")
        split = _required_text(record, "split", description)
        if split not in SPLITS:
            raise ValueError(f"unsupported split for {image_id}: {split}")
        group_id = _required_text(record, "semantic_group_id", description)
        lineage_hashes.add(
            _required_sha256(record, "lineage_manifest_sha256", description)
        )
        raw_weight = record.get("fit_weight")
        if isinstance(raw_weight, bool):
            raise ValueError(f"invalid fit_weight for {image_id}")
        try:
            fit_weight = float(raw_weight)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid fit_weight for {image_id}") from exc
        if not math.isfinite(fit_weight) or fit_weight <= 0:
            raise ValueError(f"invalid fit_weight for {image_id}")
        scene_id: str | None = None
        camera_device_id: str | None = None
        if dataset == "fodb":
            scene_id = _required_text(record, "scene_id", description)
            camera_device_id = _required_text(
                record, "camera_device_id", description
            )
            fodb_device_ids.add(camera_device_id)
        image_ids.append(image_id)
        dataset_counts[dataset] += 1
        split_counts[split] += 1
        groups.setdefault(group_id, []).append(
            (dataset, split, fit_weight, scene_id, camera_device_id)
        )
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("embedding manifest contains duplicate image_id values")
    if set(dataset_counts) != set(DATASETS):
        missing = sorted(set(DATASETS) - set(dataset_counts))
        raise ValueError(
            "embedding manifest does not cover all three datasets; "
            f"missing={missing}"
        )
    expected_order = sorted(image_ids, key=embedding_order_key)
    if image_ids != expected_order:
        raise ValueError("embedding manifest is not in canonical Qwen order")
    if len(lineage_hashes) != 1:
        raise ValueError("embedding manifest mixes lineage_manifest_sha256 values")
    group_counts: Counter[str] = Counter()
    fodb_group_by_scene: dict[str, str] = {}
    for group_id, members in groups.items():
        datasets = {dataset for dataset, _, _, _, _ in members}
        splits = {split for _, split, _, _, _ in members}
        if len(datasets) != 1:
            raise ValueError(f"semantic group crosses datasets: {group_id}")
        if len(splits) != 1:
            raise ValueError(f"semantic group crosses splits: {group_id}")
        dataset = next(iter(datasets))
        if dataset == "fodb":
            scene_ids = {scene_id for _, _, _, scene_id, _ in members}
            if len(scene_ids) != 1:
                raise ValueError(f"FODB semantic group crosses scenes: {group_id}")
            scene_id = next(iter(scene_ids))
            prior_group = fodb_group_by_scene.setdefault(str(scene_id), group_id)
            if prior_group != group_id:
                raise ValueError(
                    f"FODB scene crosses semantic groups: {scene_id} "
                    f"({prior_group}, {group_id})"
                )
            device_ids = [device_id for _, _, _, _, device_id in members]
            if len(set(device_ids)) != len(device_ids):
                raise ValueError(
                    f"FODB semantic group repeats a camera device: {group_id}"
                )
        weight_sum = sum(weight for _, _, weight, _, _ in members)
        if not math.isclose(weight_sum, 1.0, rel_tol=0.0, abs_tol=1e-12):
            raise ValueError(
                f"semantic group fit_weight sum differs from one: "
                f"{group_id} ({weight_sum})"
            )
        group_counts[dataset] += 1
    return (
        image_ids,
        dataset_counts,
        split_counts,
        proxy_hashes,
        next(iter(lineage_hashes)),
        group_counts,
        len(fodb_device_ids),
    )


def _required_nonnegative_int(value: Any, description: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{description} must be a non-negative integer")
    return value


def _normalized_count_mapping(value: Any, description: str) -> dict[str, int]:
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be an object")
    result: dict[str, int] = {}
    for key, count in value.items():
        if not isinstance(key, str):
            raise ValueError(f"{description} has a non-string key")
        result[key] = _required_nonnegative_int(count, f"{description}[{key!r}]")
    return result


def _validate_expected_counts(
    observed: Mapping[str, int],
    expected: Mapping[str, int] | None,
    *,
    description: str,
) -> dict[str, int] | None:
    if expected is None:
        return None
    normalized = _normalized_count_mapping(
        dict(expected), description
    )
    if set(normalized) != set(DATASETS):
        raise ValueError(
            f"{description} must contain exactly {list(DATASETS)}"
        )
    actual = {dataset: int(observed.get(dataset, 0)) for dataset in DATASETS}
    if normalized != actual:
        raise ValueError(
            f"formal embedding {description} differ: "
            f"expected={normalized}, observed={actual}"
        )
    return normalized


def _validate_manifest_qa(
    qa: Mapping[str, Any],
    *,
    manifest_path: Path,
    manifest_sha256: str,
    record_count: int,
    dataset_counts: Mapping[str, int],
    lineage_manifest_sha256: str,
    group_counts: Mapping[str, int],
) -> None:
    if qa.get("schema_version") != QA_SCHEMA:
        raise ValueError("manifest QA has an unsupported schema")
    if qa.get("status") != "complete":
        raise ValueError("manifest QA is not complete")
    configured_output = Path(
        _required_text(qa, "output_manifest_path", "manifest QA")
    ).expanduser().resolve(strict=False)
    if configured_output != manifest_path:
        raise ValueError("manifest QA output path differs from the input manifest")
    bound_hash = _required_sha256(
        qa, "output_manifest_sha256", "manifest QA"
    )
    if bound_hash != manifest_sha256:
        raise ValueError("manifest QA output hash differs from the input manifest")
    qa_records = _required_nonnegative_int(qa.get("records"), "manifest QA records")
    if qa_records != record_count:
        raise ValueError(
            f"manifest QA record count differs: {qa_records} != {record_count}"
        )
    qa_dataset_counts = _normalized_count_mapping(
        qa.get("records_by_dataset"), "manifest QA records_by_dataset"
    )
    expected_dataset_counts = {
        dataset: int(dataset_counts.get(dataset, 0)) for dataset in DATASETS
    }
    if qa_dataset_counts != expected_dataset_counts:
        raise ValueError(
            "manifest QA dataset counts differ: "
            f"{qa_dataset_counts} != {expected_dataset_counts}"
        )
    if qa.get("sort_policy") != SORT_POLICY:
        raise ValueError("manifest QA sort policy differs")
    if qa.get("sort_namespace") != ORDER_NAMESPACE:
        raise ValueError("manifest QA sort namespace differs")
    qa_lineage_hash = _required_sha256(
        qa, "lineage_manifest_sha256", "manifest QA"
    )
    if qa_lineage_hash != lineage_manifest_sha256:
        raise ValueError("manifest QA lineage hash differs")
    semantic_groups = _required_nonnegative_int(
        qa.get("semantic_groups"), "manifest QA semantic_groups"
    )
    observed_semantic_groups = sum(group_counts.values())
    if semantic_groups != observed_semantic_groups:
        raise ValueError(
            "manifest QA semantic group count differs: "
            f"{semantic_groups} != {observed_semantic_groups}"
        )
    qa_group_counts = _normalized_count_mapping(
        qa.get("semantic_groups_by_dataset"),
        "manifest QA semantic_groups_by_dataset",
    )
    expected_group_counts = {
        dataset: int(group_counts.get(dataset, 0)) for dataset in DATASETS
    }
    if qa_group_counts != expected_group_counts:
        raise ValueError(
            "manifest QA semantic group dataset counts differ: "
            f"{qa_group_counts} != {expected_group_counts}"
        )
    if qa.get("dataset_balance_applied") is not False:
        raise ValueError("manifest QA must declare dataset_balance_applied=false")
    if qa.get("fit_weight_scope") != "within_semantic_group_only":
        raise ValueError("manifest QA fit_weight_scope differs")


def _validate_part_prefix(value: Any) -> str:
    if not isinstance(value, str) or not SAFE_PART_PREFIX.fullmatch(value):
        raise ValueError(
            "part prefix must contain only letters, digits, '.', '_' or '-' "
            "and must start with a letter or digit"
        )
    return value


def _fixed_counts(values: Sequence[str], vocabulary: Sequence[str]) -> dict[str, int]:
    counts = Counter(values)
    return {key: counts.get(key, 0) for key in vocabulary}


def _build_shards(
    records: Sequence[Mapping[str, Any]],
    *,
    shard_size: int,
    part_prefix: str,
) -> list[dict[str, Any]]:
    shard_count = (len(records) + shard_size - 1) // shard_size
    index_width = max(3, len(str(max(0, shard_count - 1))))
    record_width = max(5, len(str(len(records))))
    shards: list[dict[str, Any]] = []
    for shard_index, start in enumerate(range(0, len(records), shard_size)):
        end = min(start + shard_size, len(records))
        members = records[start:end]
        image_ids = [
            _required_text(record, "image_id", f"manifest record {start + offset}")
            for offset, record in enumerate(members)
        ]
        datasets = [
            _required_text(record, "dataset_id", f"manifest record {start + offset}")
            for offset, record in enumerate(members)
        ]
        splits = [
            _required_text(record, "split", f"manifest record {start + offset}")
            for offset, record in enumerate(members)
        ]
        dataset_counts = _fixed_counts(datasets, DATASETS)
        missing_datasets = [
            dataset for dataset in DATASETS if dataset_counts[dataset] == 0
        ]
        shards.append(
            {
                "shard_index": shard_index,
                "shard_id": f"shard-{shard_index:0{index_width}d}",
                "start": start,
                "end": end,
                "range_semantics": "[start,end)",
                "record_count": end - start,
                "dataset_counts": dataset_counts,
                "split_counts": _fixed_counts(splits, SPLITS),
                "covers_all_three_datasets": not missing_datasets,
                "missing_datasets": missing_datasets,
                "image_ids_sha256": canonical_sha256(image_ids),
                "suggested_part_filename": (
                    f"{part_prefix}.part-{shard_index:0{index_width}d}-"
                    f"{start:0{record_width}d}-{end:0{record_width}d}.npy"
                ),
            }
        )
    return shards


def _assert_input_unchanged(
    path: Path,
    *,
    expected_identity: tuple[int, int, int, int],
    expected_sha256: str,
) -> None:
    payload, identity = _stable_file_snapshot(path)
    if identity != expected_identity or sha256_bytes(payload) != expected_sha256:
        raise RuntimeError(f"input changed after validation: {path}")


def _atomic_write_json(
    path: Path,
    value: Mapping[str, Any],
    *,
    overwrite: bool,
) -> None:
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
        if overwrite:
            os.replace(temporary, path)
        else:
            try:
                os.link(temporary, path)
            except FileExistsError as exc:
                raise FileExistsError(
                    f"shard-plan output appeared during construction: {path}"
                ) from exc
            temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def build_shard_plan(
    manifest_path: Path,
    manifest_qa_path: Path,
    output_path: Path,
    *,
    shard_size: int = DEFAULT_SHARD_SIZE,
    part_prefix: str = DEFAULT_PART_PREFIX,
    expected_records_by_dataset: Mapping[str, int] | None = FULL_RECORDS_BY_DATASET,
    expected_groups_by_dataset: Mapping[str, int] | None = FULL_GROUPS_BY_DATASET,
    expected_fodb_device_count: int | None = FULL_FODB_DEVICE_COUNT,
    overwrite: bool = False,
) -> dict[str, Any]:
    if isinstance(shard_size, bool) or not isinstance(shard_size, int) or shard_size < 1:
        raise ValueError("shard_size must be a positive integer")
    prefix = _validate_part_prefix(part_prefix)
    manifest = manifest_path.expanduser().resolve(strict=False)
    manifest_qa = manifest_qa_path.expanduser().resolve(strict=False)
    output = output_path.expanduser().resolve(strict=False)
    if len({manifest, manifest_qa, output}) != 3:
        raise ValueError("manifest, manifest QA, and output paths must be distinct")
    if not manifest.is_file():
        raise FileNotFoundError(f"embedding manifest is missing: {manifest}")
    if not manifest_qa.is_file():
        raise FileNotFoundError(f"embedding manifest QA is missing: {manifest_qa}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"shard-plan output already exists: {output}")
    if output.exists() and not output.is_file():
        raise ValueError(f"shard-plan output is not a regular file: {output}")

    manifest_payload, manifest_identity = _stable_file_snapshot(manifest)
    manifest_sha256 = sha256_bytes(manifest_payload)
    records = _parse_jsonl(manifest_payload, manifest)
    (
        image_ids,
        dataset_counts,
        split_counts,
        proxy_hashes,
        lineage_manifest_sha256,
        group_counts,
        fodb_device_count,
    ) = _validate_manifest_records(records)
    expected_counts = _validate_expected_counts(
        dataset_counts,
        expected_records_by_dataset,
        description="record counts",
    )
    expected_group_counts = _validate_expected_counts(
        group_counts,
        expected_groups_by_dataset,
        description="semantic group counts",
    )
    if expected_fodb_device_count is not None:
        if (
            isinstance(expected_fodb_device_count, bool)
            or not isinstance(expected_fodb_device_count, int)
            or expected_fodb_device_count < 1
        ):
            raise ValueError("expected FODB device count must be a positive integer")
        if fodb_device_count != expected_fodb_device_count:
            raise ValueError(
                "formal embedding FODB device count differs: "
                f"expected={expected_fodb_device_count}, observed={fodb_device_count}"
            )
    qa_payload, qa_identity = _stable_file_snapshot(manifest_qa)
    qa_sha256 = sha256_bytes(qa_payload)
    qa = _parse_json_object(qa_payload, manifest_qa)
    _validate_manifest_qa(
        qa,
        manifest_path=manifest,
        manifest_sha256=manifest_sha256,
        record_count=len(records),
        dataset_counts=dataset_counts,
        lineage_manifest_sha256=lineage_manifest_sha256,
        group_counts=group_counts,
    )

    shards = _build_shards(records, shard_size=shard_size, part_prefix=prefix)
    covered = sum(bool(shard["covers_all_three_datasets"]) for shard in shards)
    plan = {
        "schema_version": PLAN_SCHEMA,
        "manifest_path": str(manifest),
        "manifest_sha256": manifest_sha256,
        "manifest_qa_path": str(manifest_qa),
        "manifest_qa_sha256": qa_sha256,
        "manifest_record_count": len(records),
        "manifest_image_ids_sha256": canonical_sha256(image_ids),
        "manifest_proxy_sha256s_sha256": canonical_sha256(proxy_hashes),
        "lineage_manifest_sha256": lineage_manifest_sha256,
        "records_by_dataset": {
            dataset: dataset_counts.get(dataset, 0) for dataset in DATASETS
        },
        "expected_records_by_dataset": expected_counts,
        "semantic_groups": sum(group_counts.values()),
        "semantic_groups_by_dataset": {
            dataset: group_counts.get(dataset, 0) for dataset in DATASETS
        },
        "expected_semantic_groups_by_dataset": expected_group_counts,
        "fodb_camera_devices": fodb_device_count,
        "expected_fodb_camera_devices": expected_fodb_device_count,
        "formal_record_count_contract_enforced": expected_counts is not None,
        "formal_semantic_group_contract_enforced": expected_group_counts is not None,
        "records_by_split": {
            split: split_counts.get(split, 0) for split in SPLITS
        },
        "sort_policy": SORT_POLICY,
        "sort_namespace": ORDER_NAMESPACE,
        "range_semantics": "[start,end)",
        "shard_size": shard_size,
        "shard_count": len(shards),
        "part_prefix": prefix,
        "shards_covering_all_three_datasets": covered,
        "all_shards_cover_all_three_datasets": covered == len(shards),
        "shard_index_sha256": canonical_sha256(shards),
        "shards": shards,
    }
    _assert_input_unchanged(
        manifest,
        expected_identity=manifest_identity,
        expected_sha256=manifest_sha256,
    )
    _assert_input_unchanged(
        manifest_qa,
        expected_identity=qa_identity,
        expected_sha256=qa_sha256,
    )
    _atomic_write_json(output, plan, overwrite=overwrite)
    return plan


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    plan = build_shard_plan(
        args.manifest,
        args.manifest_qa,
        args.output,
        shard_size=args.shard_size,
        part_prefix=args.part_prefix,
        overwrite=args.overwrite,
    )
    print(json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

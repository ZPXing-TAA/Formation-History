from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .io import read_jsonl, sha256_file, write_json, write_jsonl


SCHEMA_VERSION = "multisource_camera_lineage_v1"
LEDGER_SCHEMA_VERSION = "source_sha256_ledger_v1"
FINALIZED_PROXY_SCHEMA_VERSION = "finalized_proxy_manifest_v1"
FULL_EXPECTED_SEMANTIC_GROUPS = {"raise": 7822, "fivek": 5000, "fodb": 143}
FULL_EXPECTED_SEMANTIC_GROUP_COUNT = sum(FULL_EXPECTED_SEMANTIC_GROUPS.values())
DEFAULT_SPLIT_RATIOS = (("train", 0.8), ("validation", 0.1), ("test", 0.1))
_DATASET_ALIASES = {
    "raise": "raise",
    "raise-all": "raise",
    "mit-adobe fivek": "fivek",
    "mit-adobe-fivek": "fivek",
    "fivek": "fivek",
    "fodb": "fodb",
}


def _hash_id(namespace: str, kind: str, value: str, length: int = 24) -> str:
    digest = hashlib.sha256(f"{namespace}\0{kind}\0{value}".encode("utf-8")).hexdigest()
    return f"{kind}:{digest[:length]}"


def _stable_hash(namespace: str, purpose: str, value: str) -> str:
    return hashlib.sha256(f"{namespace}\0{purpose}\0{value}".encode("utf-8")).hexdigest()


def _dataset_id(record: Mapping[str, Any]) -> str:
    raw = str(record.get("dataset_id") or record.get("dataset") or "").strip().lower()
    dataset_id = _DATASET_ALIASES.get(raw)
    if dataset_id is None:
        raise ValueError(f"unsupported or missing dataset: {record.get('dataset')!r}")
    return dataset_id


def _image_id(record: Mapping[str, Any]) -> str:
    image_id = str(record.get("image_id") or "").strip()
    if not image_id:
        raise ValueError("every source record must have a non-empty image_id")
    return image_id


def _proxy_sha256(record: Mapping[str, Any]) -> str | None:
    semantic_proxy = record.get("semantic_proxy") or {}
    if isinstance(semantic_proxy, Mapping):
        value = str(semantic_proxy.get("output_sha256") or "").strip().lower()
        return value or None
    return None


def _valid_sha256(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return len(text) == 64 and all(character in "0123456789abcdef" for character in text)


def _required_sha256(record: Mapping[str, Any], field: str) -> str:
    value = str(record.get(field) or "").strip().lower()
    if not _valid_sha256(value):
        raise ValueError(f"finalized manifest has invalid {field}")
    return value


def _finalized_manifest_provenance(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, str]:
    fields = (
        "legacy_proxy_manifest_path",
        "legacy_proxy_manifest_sha256",
        "source_sha256_ledger_path",
        "source_sha256_ledger_sha256",
        "source_sha256_ledger_metadata_sha256",
    )
    normalized_rows: list[dict[str, str]] = []
    for record in records:
        normalized_rows.append(
            {
                "legacy_proxy_manifest_path": str(
                    Path(str(record.get("legacy_proxy_manifest_path") or ""))
                    .expanduser()
                    .resolve()
                ),
                "legacy_proxy_manifest_sha256": _required_sha256(
                    record, "legacy_proxy_manifest_sha256"
                ),
                "source_sha256_ledger_path": str(
                    Path(str(record.get("source_sha256_ledger_path") or ""))
                    .expanduser()
                    .resolve()
                ),
                "source_sha256_ledger_sha256": _required_sha256(
                    record, "source_sha256_ledger_sha256"
                ),
                "source_sha256_ledger_metadata_sha256": _required_sha256(
                    record, "source_sha256_ledger_metadata_sha256"
                ),
            }
        )
    first = normalized_rows[0]
    for row in normalized_rows[1:]:
        if row != first:
            inconsistent = [field for field in fields if row[field] != first[field]]
            raise ValueError(
                f"finalized manifest rows have inconsistent provenance: {inconsistent}"
            )
    if not Path(first["legacy_proxy_manifest_path"]).is_file():
        raise FileNotFoundError(
            "finalized manifest legacy proxy manifest is missing: "
            f"{first['legacy_proxy_manifest_path']}"
        )
    if sha256_file(Path(first["legacy_proxy_manifest_path"])) != first[
        "legacy_proxy_manifest_sha256"
    ]:
        raise ValueError("finalized manifest legacy proxy manifest hash differs")
    return first


def _source_path(record: Mapping[str, Any]) -> str:
    value = record.get("source_image_path") or record.get("image_path")
    if not value:
        raise ValueError(f"record {_image_id(record)!r} has no source path")
    return str(Path(str(value)).expanduser().resolve())


def _source_format(record: Mapping[str, Any]) -> str:
    value = str(record.get("source_format") or "").strip().upper()
    if not value:
        value = Path(_source_path(record)).suffix.lstrip(".").upper()
    return value


def _ledger_key(record: Mapping[str, Any]) -> tuple[str, str]:
    return _dataset_id(record), _image_id(record)


def _load_and_validate_ledgers(
    ledger_paths: Sequence[Path],
    manifest_records: Sequence[Mapping[str, Any]],
    manifest_contexts: Sequence[Mapping[str, Any]],
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[str, dict[str, Any]],
    str,
    dict[str, str],
]:
    if not ledger_paths:
        raise ValueError("source SHA ledgers are required; pass one --ledger per source manifest")
    manifest_by_key: dict[tuple[str, str], Mapping[str, Any]] = {}
    for record in manifest_records:
        key = _ledger_key(record)
        if key in manifest_by_key:
            raise ValueError(f"duplicate manifest identity: {key}")
        manifest_by_key[key] = record
    rows_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    ledger_audit: dict[str, dict[str, Any]] = {}
    bound_manifest_hashes: set[str] = set()
    modes = {str(context["mode"]) for context in manifest_contexts}
    if len(modes) != 1:
        raise ValueError("cannot mix finalized and legacy proxy manifests")
    input_mode = next(iter(modes))
    legacy_hash_to_path = {
        str(context["sha256"]): str(context["path"])
        for context in manifest_contexts
        if input_mode == "legacy"
    }
    finalized_by_ledger = {
        str(context["provenance"]["source_sha256_ledger_path"]): context
        for context in manifest_contexts
        if input_mode == FINALIZED_PROXY_SCHEMA_VERSION
    }
    if input_mode == FINALIZED_PROXY_SCHEMA_VERSION and len(finalized_by_ledger) != len(
        manifest_contexts
    ):
        raise ValueError("multiple finalized manifests reference the same source ledger")
    supplied_ledgers: set[str] = set()
    bound_legacy_manifests: dict[str, str] = {}
    for ledger_path in ledger_paths:
        resolved = ledger_path.resolve()
        resolved_text = str(resolved)
        if resolved_text in supplied_ledgers:
            raise ValueError(f"source ledger was supplied more than once: {resolved}")
        supplied_ledgers.add(resolved_text)
        rows = read_jsonl(resolved)
        if not rows:
            raise ValueError(f"source ledger is empty: {resolved}")
        metadata_path = resolved.with_suffix(resolved.suffix + ".meta.json")
        if not metadata_path.is_file():
            raise ValueError(f"source ledger metadata is missing: {metadata_path}")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("schema_version") != LEDGER_SCHEMA_VERSION:
            raise ValueError(f"invalid ledger metadata schema: {metadata_path}")
        if metadata.get("status") != "complete":
            raise ValueError(f"source ledger metadata is not complete: {metadata_path}")
        stored_ledger_hash = str(metadata.get("ledger_sha256") or "").lower()
        if not _valid_sha256(stored_ledger_hash):
            raise ValueError(f"ledger metadata has invalid ledger_sha256: {resolved}")
        actual_ledger_hash = sha256_file(resolved)
        if stored_ledger_hash != actual_ledger_hash:
            raise ValueError(f"ledger hash differs from its metadata: {resolved}")
        bound_hash = str(metadata.get("manifest_sha256") or "").lower()
        if not _valid_sha256(bound_hash):
            raise ValueError(f"ledger metadata has invalid manifest_sha256: {resolved}")
        if input_mode == FINALIZED_PROXY_SCHEMA_VERSION:
            context = finalized_by_ledger.get(resolved_text)
            if context is None:
                raise ValueError(f"ledger is not referenced by a supplied finalized manifest: {resolved}")
            provenance = context["provenance"]
            if actual_ledger_hash != provenance["source_sha256_ledger_sha256"]:
                raise ValueError(f"finalized manifest source ledger hash differs: {resolved}")
            if sha256_file(metadata_path) != provenance[
                "source_sha256_ledger_metadata_sha256"
            ]:
                raise ValueError(f"finalized manifest source ledger metadata hash differs: {resolved}")
            expected_manifest_path = provenance["legacy_proxy_manifest_path"]
            expected_bound_hash = provenance["legacy_proxy_manifest_sha256"]
            if bound_hash != expected_bound_hash:
                raise ValueError(f"ledger legacy manifest hash differs from finalized provenance: {resolved}")
            input_manifest_path = str(context["path"])
            input_manifest_sha256 = str(context["sha256"])
        else:
            if bound_hash not in legacy_hash_to_path:
                raise ValueError(f"ledger is not bound to any supplied manifest: {resolved}")
            expected_manifest_path = legacy_hash_to_path[bound_hash]
            expected_bound_hash = bound_hash
            input_manifest_path = expected_manifest_path
            input_manifest_sha256 = bound_hash
        if str(Path(str(metadata.get("manifest_path") or "")).expanduser().resolve()) != expected_manifest_path:
            raise ValueError(f"ledger metadata manifest_path mismatch: {resolved}")
        if str(Path(str(metadata.get("output") or "")).expanduser().resolve()) != str(resolved):
            raise ValueError(f"ledger metadata output path mismatch: {resolved}")
        if int(metadata.get("records", -1)) != len(rows):
            raise ValueError(f"ledger metadata record count mismatch: {resolved}")
        if bound_hash in bound_manifest_hashes:
            raise ValueError(f"multiple ledgers bind the same source manifest hash: {bound_hash}")
        bound_manifest_hashes.add(bound_hash)
        bound_legacy_manifests[expected_manifest_path] = expected_bound_hash
        for row in rows:
            if row.get("schema_version") != LEDGER_SCHEMA_VERSION:
                raise ValueError(f"invalid ledger row schema in {resolved}")
            key = _ledger_key(row)
            if key in rows_by_key:
                raise ValueError(f"duplicate ledger identity: {key}")
            rows_by_key[key] = row
        ledger_audit[str(resolved)] = {
            "ledger_sha256": actual_ledger_hash,
            "metadata_sha256": sha256_file(metadata_path),
            "manifest_sha256": bound_hash,
            "ledger_bound_legacy_manifest_path": expected_manifest_path,
            "ledger_bound_legacy_manifest_sha256": expected_bound_hash,
            "input_manifest_path": input_manifest_path,
            "input_manifest_sha256": input_manifest_sha256,
            "input_manifest_mode": input_mode,
            "records": len(rows),
        }
    if input_mode == FINALIZED_PROXY_SCHEMA_VERSION:
        missing_ledgers = set(finalized_by_ledger).difference(supplied_ledgers)
        if missing_ledgers:
            raise ValueError(
                f"{len(missing_ledgers)} finalized manifests have no supplied source ledger"
            )
    else:
        missing_manifest_bindings = set(legacy_hash_to_path).difference(bound_manifest_hashes)
        if missing_manifest_bindings:
            raise ValueError(
                f"{len(missing_manifest_bindings)} supplied manifests have no bound source ledger"
            )
    manifest_keys = set(manifest_by_key)
    ledger_keys = set(rows_by_key)
    missing = sorted(manifest_keys - ledger_keys)
    extra = sorted(ledger_keys - manifest_keys)
    if missing or extra:
        raise ValueError(
            f"ledger/manifest identity mismatch: missing={missing[:5]}, extra={extra[:5]}"
        )
    for key, record in manifest_by_key.items():
        row = rows_by_key[key]
        if record.get("source_size_bytes") is None:
            raise ValueError(f"proxy manifest has no source_size_bytes for {key}")
        expected = {
            "dataset": record.get("dataset"),
            "source_path": _source_path(record),
            "relative_source_path": record.get("relative_source_path"),
            "source_format": _source_format(record),
            "source_size_bytes": int(record["source_size_bytes"]),
        }
        for field, value in expected.items():
            if row.get(field) != value:
                raise ValueError(f"ledger {field} mismatch for {key}: {row.get(field)!r} != {value!r}")
        source_path = Path(expected["source_path"])
        if not source_path.is_file():
            raise FileNotFoundError(f"source file is missing for ledger identity {key}: {source_path}")
        source_stat = source_path.stat()
        if source_stat.st_size != int(row.get("source_size_bytes", -1)):
            raise ValueError(f"ledger source_size_bytes differs from current source file for {key}")
        if source_stat.st_mtime_ns != int(row.get("source_mtime_ns", -1)):
            raise ValueError(f"ledger source_mtime_ns differs from current source file for {key}")
        semantic_proxy = record.get("semantic_proxy") or {}
        source_identity = record.get("source_identity") or {}
        manifest_mtime = record.get("source_mtime_ns")
        if manifest_mtime is None and isinstance(source_identity, Mapping):
            manifest_mtime = source_identity.get("source_mtime_ns")
        if manifest_mtime is not None and int(row.get("source_mtime_ns", -1)) != int(manifest_mtime):
            raise ValueError(f"ledger source_mtime_ns mismatch for {key}")
        if not isinstance(semantic_proxy, Mapping):
            raise ValueError(f"record {key} has invalid semantic_proxy")
        if not _valid_sha256(semantic_proxy.get("output_sha256")):
            raise ValueError(f"proxy manifest has invalid semantic_proxy.output_sha256 for {key}")
        if input_mode == FINALIZED_PROXY_SCHEMA_VERSION:
            finalized_proxy_hash = _required_sha256(record, "proxy_sha256")
            nested_proxy_hash = str(semantic_proxy["output_sha256"]).strip().lower()
            if finalized_proxy_hash != nested_proxy_hash:
                raise ValueError(
                    f"finalized manifest proxy_sha256 differs from "
                    f"semantic_proxy.output_sha256 for {key}"
                )
        source_hash = str(row.get("source_sha256") or "").lower()
        if not _valid_sha256(source_hash):
            raise ValueError(f"ledger has invalid source_sha256 for {key}")
        if input_mode == FINALIZED_PROXY_SCHEMA_VERSION:
            finalized_source_hash = _required_sha256(record, "source_sha256")
            if finalized_source_hash != source_hash:
                raise ValueError(f"finalized manifest source_sha256 differs from ledger for {key}")
    return rows_by_key, ledger_audit, input_mode, bound_legacy_manifests


def _normalized_tags(record: Mapping[str, Any]) -> tuple[str, ...]:
    values = record.get("native_tags") or []
    if isinstance(values, str):
        values = values.split(";")
    if not isinstance(values, Sequence):
        raise ValueError(f"record {_image_id(record)!r} has invalid native_tags")
    return tuple(sorted({str(value).strip().lower() for value in values if str(value).strip()}))


def _split_intervals(
    ratios: Sequence[tuple[str, float]],
) -> tuple[list[tuple[str, float]], dict[str, float]]:
    if not ratios:
        raise ValueError("split ratios cannot be empty")
    names = [name for name, _ in ratios]
    if len(set(names)) != len(names) or any(not name for name in names):
        raise ValueError("split names must be non-empty and unique")
    if any(ratio <= 0 for _, ratio in ratios):
        raise ValueError("split ratios must be positive")
    total = sum(ratio for _, ratio in ratios)
    normalized = {name: ratio / total for name, ratio in ratios}
    cumulative = 0.0
    intervals: list[tuple[str, float]] = []
    for name, _ in ratios:
        cumulative += normalized[name]
        intervals.append((name, cumulative))
    intervals[-1] = (intervals[-1][0], 1.0)
    return intervals, normalized


def deterministic_group_split(
    split_group_id: str,
    *,
    namespace: str,
    split_ratios: Sequence[tuple[str, float]] = DEFAULT_SPLIT_RATIOS,
) -> str:
    intervals, _ = _split_intervals(split_ratios)
    digest = _stable_hash(namespace, "main-split", split_group_id)
    draw = int(digest[:16], 16) / float(2**64)
    for name, upper_bound in intervals:
        if draw < upper_bound:
            return name
    raise AssertionError("split intervals did not cover the hash draw")


def _choose_representative(members: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
    return min(
        members,
        key=lambda record: (-len(_normalized_tags(record)), _image_id(record)),
    )


def _diagnostic_holdout(
    value: str | None,
    *,
    namespace: str,
    purpose: str,
    holdout_fraction: float,
) -> bool | None:
    if not value:
        return None
    draw = int(_stable_hash(namespace, purpose, value)[:16], 16) / float(2**64)
    return draw < holdout_fraction


def _fodb_diagnostic_fields(
    record: Mapping[str, Any],
    *,
    namespace: str,
    holdout_fraction: float,
) -> dict[str, Any]:
    device_id = str(record.get("camera_device_id") or "").strip() or None
    scene_id = str(record.get("scene_id") or record.get("content_group_id") or "").strip() or None
    device_held_out = _diagnostic_holdout(
        device_id,
        namespace=namespace,
        purpose="fodb-device-holdout",
        holdout_fraction=holdout_fraction,
    )
    scene_held_out = _diagnostic_holdout(
        scene_id,
        namespace=namespace,
        purpose="fodb-scene-holdout",
        holdout_fraction=holdout_fraction,
    )
    if device_held_out is None or scene_held_out is None:
        quadrant = "unknown"
    elif not device_held_out and not scene_held_out:
        quadrant = "seen_device_seen_scene"
    elif not device_held_out and scene_held_out:
        quadrant = "seen_device_heldout_scene"
    elif device_held_out and not scene_held_out:
        quadrant = "heldout_device_seen_scene"
    else:
        quadrant = "heldout_device_heldout_scene"
    return {
        "fodb_device_id": device_id,
        "fodb_scene_id": scene_id,
        "fodb_device_held_out": device_held_out,
        "fodb_scene_held_out": scene_held_out,
        "fodb_device_scene_quadrant": quadrant,
    }


def finalize_multisource_lineage(
    source_manifests: Sequence[Path],
    output_path: Path,
    *,
    source_ledgers: Sequence[Path] | None = None,
    report_path: Path | None = None,
    namespace: str = "formation-history-camera-lineage-v1",
    split_ratios: Sequence[tuple[str, float]] = DEFAULT_SPLIT_RATIOS,
    fodb_diagnostic_holdout_fraction: float = 0.2,
    expected_semantic_groups: int | None = 12965,
) -> dict[str, Any]:
    """Finalize camera roots into exact-duplicate and content-safe lineage groups.

    ``fit_weight`` is an intra-semantic-group weight only. No dataset-level
    balancing is applied here. Downstream clustering may either aggregate one
    prototype per ``semantic_group_id`` or use the emitted weights per view.
    """
    if not 0.0 < fodb_diagnostic_holdout_fraction < 1.0:
        raise ValueError("FODB diagnostic holdout fraction must be in (0, 1)")
    if expected_semantic_groups is not None and expected_semantic_groups < 1:
        raise ValueError("expected semantic group count must be positive")
    _, normalized_ratios = _split_intervals(split_ratios)
    if not source_manifests:
        raise ValueError("at least one source manifest is required")

    input_records: list[dict[str, Any]] = []
    input_manifest_hashes: dict[str, str] = {}
    manifest_contexts: list[dict[str, Any]] = []
    for manifest_path in source_manifests:
        resolved = manifest_path.resolve()
        rows = read_jsonl(resolved)
        if not rows:
            raise ValueError(f"source manifest is empty: {resolved}")
        manifest_sha256 = sha256_file(resolved)
        input_manifest_hashes[str(resolved)] = manifest_sha256
        finalized_flags = [
            row.get("schema_version") == FINALIZED_PROXY_SCHEMA_VERSION for row in rows
        ]
        if any(finalized_flags) and not all(finalized_flags):
            raise ValueError(f"manifest mixes finalized and legacy rows: {resolved}")
        if all(finalized_flags):
            mode = FINALIZED_PROXY_SCHEMA_VERSION
            provenance = _finalized_manifest_provenance(rows)
        else:
            mode = "legacy"
            provenance = None
        manifest_contexts.append(
            {
                "path": str(resolved),
                "sha256": manifest_sha256,
                "mode": mode,
                "provenance": provenance,
            }
        )
        input_records.extend(dict(record) for record in rows)
    if not input_records:
        raise ValueError("source manifests contain no records")

    ledger_by_key, ledger_audit, input_manifest_mode, bound_legacy_manifests = (
        _load_and_validate_ledgers(
            list(source_ledgers or []), input_records, manifest_contexts
        )
    )
    exact_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    dataset_counts: Counter[str] = Counter()
    for record in input_records:
        record["dataset_id"] = _dataset_id(record)
        ledger_row = ledger_by_key[_ledger_key(record)]
        record["source_sha256"] = str(ledger_row["source_sha256"]).lower()
        record["source_mtime_ns"] = int(ledger_row["source_mtime_ns"])
        exact_groups[record["source_sha256"]].append(record)
        dataset_counts[record["dataset_id"]] += 1

    cross_dataset_exact = [
        source_hash
        for source_hash, members in exact_groups.items()
        if len({member["dataset_id"] for member in members}) > 1
    ]
    if cross_dataset_exact:
        raise ValueError(
            f"found {len(cross_dataset_exact)} exact-source groups crossing datasets; "
            "resolve cross-source aliases before finalization"
        )

    semantic_members: dict[str, list[dict[str, Any]]] = defaultdict(list)
    group_meta: dict[str, dict[str, Any]] = {}
    for source_hash, members in exact_groups.items():
        dataset_id = str(members[0]["dataset_id"])
        exact_group_id = _hash_id(namespace, "exact", source_hash)
        if dataset_id == "fodb":
            scene_values = {
                str(member.get("scene_id") or member.get("content_group_id") or "").strip()
                for member in members
            }
            if "" in scene_values or len(scene_values) != 1:
                raise ValueError("every FODB record must have one unambiguous scene/content group")
            semantic_key = f"fodb-scene:{next(iter(scene_values))}"
        elif dataset_id == "raise":
            semantic_key = f"raise-exact:{source_hash}"
        elif dataset_id == "fivek":
            if len(members) != 1:
                raise ValueError("FiveK records must be singleton exact-source groups")
            semantic_key = f"fivek-image:{_image_id(members[0])}"
        else:  # pragma: no cover - guarded by _dataset_id
            raise AssertionError(dataset_id)
        semantic_group_id = _hash_id(namespace, "semantic", semantic_key)
        for member in members:
            member["exact_duplicate_group_id"] = exact_group_id
            member["semantic_group_id"] = semantic_group_id
            semantic_members[semantic_group_id].append(member)
        group_meta.setdefault(
            semantic_group_id,
            {"dataset_id": dataset_id, "semantic_key": semantic_key},
        )

    output_records: list[dict[str, Any]] = []
    tag_conflict_groups = 0
    duplicate_alias_records = 0
    for semantic_group_id, members in sorted(semantic_members.items()):
        dataset_id = str(group_meta[semantic_group_id]["dataset_id"])
        representative = _choose_representative(members)
        representative_id = _image_id(representative)
        tag_sets = {_normalized_tags(member) for member in members}
        tag_union = sorted({tag for member in members for tag in _normalized_tags(member)})
        tags_conflict = len(tag_sets) > 1
        tag_conflict_groups += int(tags_conflict)
        split_group_id = _hash_id(namespace, "split", semantic_group_id)
        split = deterministic_group_split(
            split_group_id,
            namespace=namespace,
            split_ratios=split_ratios,
        )
        group_size = len(members)
        for member in sorted(members, key=_image_id):
            is_representative = _image_id(member) == representative_id
            exact_group_size = len(exact_groups[member["source_sha256"]])
            duplicate_alias_records += int(dataset_id == "raise" and not is_representative)
            if dataset_id == "raise":
                eligible_for_semantic_fit = is_representative
                eligible_for_generation = is_representative
                fit_weight = 1.0 if is_representative else 0.0
            elif dataset_id == "fodb":
                eligible_for_semantic_fit = True
                eligible_for_generation = False
                fit_weight = 1.0 / group_size
            else:
                eligible_for_semantic_fit = True
                eligible_for_generation = True
                fit_weight = 1.0
            if dataset_id == "fodb":
                generation_candidate_pool = "fodb_scene_views_pre_medoid"
                generation_selection_status = "pending_embedding_medoid"
                generation_selection_rule = (
                    "nearest_view_to_l2_normalized_scene_embedding_prototype"
                )
                generation_selected_id = None
                representative_role = "lineage_canonical_only_pending_embedding_medoid"
            elif dataset_id == "raise" and not is_representative:
                generation_candidate_pool = "excluded_exact_duplicate_alias"
                generation_selection_status = "excluded_exact_duplicate_alias"
                generation_selection_rule = "tag_richness_then_image_id_representative"
                generation_selected_id = representative_id
                representative_role = "exact_duplicate_alias"
            else:
                generation_candidate_pool = "selected_root"
                generation_selection_status = "selected"
                generation_selection_rule = "lineage_representative"
                generation_selected_id = representative_id
                representative_role = "lineage_and_generation_root"
            record = {
                **member,
                "schema_version": SCHEMA_VERSION,
                "source_record_id": _image_id(member),
                "proxy_sha256": _proxy_sha256(member),
                "semantic_group_id": semantic_group_id,
                "split_group_id": split_group_id,
                "split": split,
                "group_size": group_size,
                "exact_duplicate_group_size": exact_group_size,
                "representative_id": representative_id,
                "is_representative": is_representative,
                "eligible_for_semantic_fit": eligible_for_semantic_fit,
                "eligible_for_generation": eligible_for_generation,
                "eligible_for_generation_candidate_pool": dataset_id == "fodb",
                "generation_candidate_pool": generation_candidate_pool,
                "generation_selection_status": generation_selection_status,
                "generation_selection_rule": generation_selection_rule,
                "generation_medoid_id": generation_selected_id,
                "representative_role": representative_role,
                "fit_weight": fit_weight,
                "group_native_tags_union": tag_union,
                "group_native_tags_conflict": tags_conflict,
                "split_policy_version": "group_hash_split_v1",
                "split_namespace": namespace,
            }
            if dataset_id == "fodb":
                record.update(
                    _fodb_diagnostic_fields(
                        member,
                        namespace=namespace,
                        holdout_fraction=fodb_diagnostic_holdout_fraction,
                    )
                )
            else:
                record.update(
                    {
                        "fodb_device_id": None,
                        "fodb_scene_id": None,
                        "fodb_device_held_out": None,
                        "fodb_scene_held_out": None,
                        "fodb_device_scene_quadrant": "not_applicable",
                    }
                )
            output_records.append(record)

    output_records.sort(key=lambda record: (record["dataset_id"], record["source_record_id"]))
    weight_sums: dict[str, float] = defaultdict(float)
    splits_by_group: dict[str, set[str]] = defaultdict(set)
    for record in output_records:
        weight_sums[record["semantic_group_id"]] += float(record["fit_weight"])
        splits_by_group[record["semantic_group_id"]].add(record["split"])
    invalid_weight_groups = sorted(
        group_id for group_id, value in weight_sums.items() if abs(value - 1.0) > 1e-12
    )
    crossing_groups = sorted(
        group_id for group_id, splits in splits_by_group.items() if len(splits) != 1
    )
    if invalid_weight_groups or crossing_groups:
        raise AssertionError(
            f"lineage invariant failed: weight_groups={invalid_weight_groups[:5]}, "
            f"split_crossings={crossing_groups[:5]}"
        )
    semantic_group_counts = Counter(meta["dataset_id"] for meta in group_meta.values())
    matches_full_group_breakdown = dict(semantic_group_counts) == FULL_EXPECTED_SEMANTIC_GROUPS
    if expected_semantic_groups is not None and len(semantic_members) != expected_semantic_groups:
        raise ValueError(
            f"expected {expected_semantic_groups} semantic groups but found {len(semantic_members)}"
        )
    if (
        expected_semantic_groups == FULL_EXPECTED_SEMANTIC_GROUP_COUNT
        and not matches_full_group_breakdown
    ):
        raise ValueError(
            "full semantic-group breakdown differs: "
            f"expected={FULL_EXPECTED_SEMANTIC_GROUPS}, "
            f"found={dict(sorted(semantic_group_counts.items()))}"
        )
    write_jsonl(output_path, output_records)
    output_sha256 = sha256_file(output_path)
    report = {
        "schema_version": "multisource_camera_lineage_report_v1",
        "status": "complete",
        "namespace": namespace,
        "input_manifests": input_manifest_hashes,
        "input_manifest_mode": input_manifest_mode,
        "input_finalized_manifests": (
            input_manifest_hashes
            if input_manifest_mode == FINALIZED_PROXY_SCHEMA_VERSION
            else {}
        ),
        "ledger_bound_legacy_manifests": dict(sorted(bound_legacy_manifests.items())),
        "source_ledgers": ledger_audit,
        "source_hashes_computed_from_files": 0,
        "output": str(output_path.resolve()),
        "output_sha256": output_sha256,
        "records": len(output_records),
        "records_by_dataset": dict(sorted(dataset_counts.items())),
        "semantic_groups": len(semantic_members),
        "semantic_groups_by_dataset": dict(
            sorted(semantic_group_counts.items())
        ),
        "exact_duplicate_groups": sum(len(members) > 1 for members in exact_groups.values()),
        "exact_duplicate_records": sum(
            len(members) for members in exact_groups.values() if len(members) > 1
        ),
        "duplicate_alias_records_excluded": duplicate_alias_records,
        "native_tag_conflict_groups": tag_conflict_groups,
        "split_ratios": normalized_ratios,
        "split_record_counts": dict(
            sorted(Counter(record["split"] for record in output_records).items())
        ),
        "split_group_counts": dict(
            sorted(
                Counter(
                    split
                    for split, _ in {
                        (record["split"], record["split_group_id"])
                        for record in output_records
                    }
                ).items()
            )
        ),
        "fodb_device_scene_quadrants": dict(
            sorted(
                Counter(
                    record["fodb_device_scene_quadrant"]
                    for record in output_records
                    if record["dataset_id"] == "fodb"
                ).items()
            )
        ),
        "dataset_balance_applied": False,
        "expected_full_semantic_groups_by_dataset": FULL_EXPECTED_SEMANTIC_GROUPS,
        "expected_full_semantic_group_count": FULL_EXPECTED_SEMANTIC_GROUP_COUNT,
        "configured_expected_semantic_group_count": expected_semantic_groups,
        "matches_expected_full_semantic_group_count": (
            len(semantic_members) == FULL_EXPECTED_SEMANTIC_GROUP_COUNT
        ),
        "matches_expected_full_semantic_groups_by_dataset": matches_full_group_breakdown,
        "matches_configured_semantic_group_count": (
            expected_semantic_groups is None or len(semantic_members) == expected_semantic_groups
        ),
        "semantic_group_fit_weight_sum_errors": len(invalid_weight_groups),
        "semantic_groups_crossing_splits": len(crossing_groups),
    }
    if report_path is not None:
        write_json(report_path, report)
    return report


def parse_split_ratios(values: Iterable[str]) -> tuple[tuple[str, float], ...]:
    parsed: list[tuple[str, float]] = []
    for value in values:
        try:
            name, ratio_text = value.rsplit("=", 1)
            ratio = float(ratio_text)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"invalid split ratio {value!r}; expected NAME=RATIO") from exc
        parsed.append((name.strip(), ratio))
    _split_intervals(parsed)
    return tuple(parsed)

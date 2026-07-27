#!/usr/bin/env python3
"""Compile a Formation History server inventory into a generic registry config.

This compiler is intentionally metadata-only: it never trusts or accepts manually
entered artifact hashes.  The downstream dataset-finalization registry builder
measures every existing file after this profile and its status policy are frozen.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence


INVENTORY_SCHEMA = "formation_history_server_registry_inventory_v1"
GENERIC_CONFIG_SCHEMA = "dataset_finalization_registry_config_v1"
RESERVED_INVENTORY_ARTIFACT_ID = "formation-history-server-registry-inventory"
PLACEHOLDER_TOKEN = "REPLACE_WITH_"
STAT_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
VISION_TOKEN = re.compile(r"(^|[^a-z0-9])vision([^a-z0-9]|$)", re.IGNORECASE)
PRIVATE_KEY_BLOCK = re.compile(r"-----BEGIN [^-]*PRIVATE KEY-----", re.IGNORECASE)
SENSITIVE_METADATA_KEYS = {
    "api_key",
    "credential",
    "hmac_key",
    "private_key",
    "secret",
    "token",
}
V7_TOOL_KEY_FILES = frozenset(
    {
        "scripts/extract_qwen3_vl_embeddings.py",
        "scripts/build_semantic_group_prototypes.py",
        "semantic_alignment/group_prototypes.py",
        "semantic_alignment/io.py",
        "scripts/build_qwen_embedding_shard_plan.py",
        "scripts/build_qwen_extraction_contract.py",
        "scripts/build_dataset_finalization_registry.py",
        "scripts/compile_formation_history_server_registry_config.py",
        "scripts/build_formation_history_root_audit_v2.py",
    }
)
REQUIRED_TOOL_KEY_FILES = V7_TOOL_KEY_FILES | {
    "scripts/build_formation_history_post_embedding_audit_v1.py"
}
FORMAL_SHARD_COUNT = 9
FINALIZATION_ROOT = Path(
    "/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/"
    "finalization-v1-20260725"
)
FODB_SOURCE_ROOT = Path("/data0/xzp/dataset/camera-source/FODB")
V7_TOOL_BUNDLE_ROOT = Path(
    "/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/"
    "finalization_v7_realdata_contract_20260725"
)
V8_TOOL_BUNDLE_ROOT = Path(
    "/data0/xzp/dataset/formation-history-derived/semantic-jpeg-proxy-v2/tools/"
    "finalization_v8_post_embedding_audit_20260725"
)
FODB_SOURCE_EVIDENCE_KEYS = frozenset(
    {
        "README.md",
        "SHA256SUMS.local",
        "manifests/fodb_orig_canonical_v1.jsonl",
        "manifests/fodb_orig_canonical_v1.qa.json",
    }
)
SOURCE_ACQUISITION_METADATA = {
    "dataset_scope": "fodb_original",
    "archive_hash_evidence": "SHA256SUMS.local",
    "archive_hash_verification": (
        "Archive hashes were verified by a read-only sha256sum -c check in this audit."
    ),
    "archive_payload_rehashed_by_registry": False,
    "archive_payload_exclusion_reason": (
        "The 22 GB archive payload is not re-hashed by the directory registry; "
        "SHA256SUMS.local plus the source SHA ledger preserve the verified evidence."
    ),
}


PROFILE_ASSERTIONS = {
    "profile": "formation_history_broad_generalization_v1",
    "development_candidate_datasets": [
        "raise",
        "mit_adobe_fivek",
        "fodb_original",
    ],
    "external_generalization_holdout_datasets": ["vision"],
    "vision_references_in_development_registry": 0,
    "vision_policy": (
        "VISION native is excluded from development, semantic fitting, generation, "
        "and split construction; it remains an external device/generalization holdout."
    ),
    "private_key_material_included": False,
    "private_key_policy": (
        "The FiveK device-HMAC key and all other private credentials are excluded; "
        "only sanitized derived identifiers or overlays may be registered."
    ),
    "converter_implementation_hash_bound_at_proxy_generation": False,
    "converter_implementation_binding_limitation": (
        "The proxy-generation policy and per-image sidecars did not bind the converter "
        "implementation hash at generation time. A current converter file may be "
        "registered only as retrospective evidence, not as proof of the implementation "
        "that produced the already-frozen JPEG pixels."
    ),
}


ROLE_POLICIES: dict[str, dict[str, Any]] = {
    "source_acquisition_evidence": {
        "kind": "directory",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "fodb-source-acquisition-evidence",
    },
    "formal_proxy_bundle": {
        "kind": "directory",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
    },
    "finalization_evidence_bundle": {
        "kind": "directory",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
    },
    "joint_lineage": {
        "kind": "file",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
    },
    "superseded_lineage": {
        "kind": "file",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": None,
    },
    "superseded_embedding_manifest_v1": {
        "kind": "file",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "embedding-manifest-v1-old",
    },
    "superseded_embedding_manifest_v2": {
        "kind": "file",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "embedding-manifest-v2-old",
    },
    "superseded_root_shortcut_audit_v1": {
        "kind": "file",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "root-shortcut-audit-v1",
    },
    "root_shortcut_audit_v2": {
        "kind": "file",
        "statuses": frozenset({"canonical", "valid_superseded"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "root-shortcut-audit-v2",
        "path": "qa/root_shortcut_audit_v2_v7.json",
    },
    "post_embedding_shortcut_audit": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "post-embedding-shortcut-audit-v1",
        "path": "qa/post_embedding_shortcut_audit_v1.json",
    },
    "valid_superseded_pilot": {
        "kind": "directory",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": None,
    },
    "failed_incomplete_pilot": {
        "kind": "directory",
        "statuses": frozenset({"failed_incomplete"}),
        "minimum": 1,
        "maximum": None,
    },
    "embedding_manifest": {
        "kind": "file",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
    },
    "embedding_manifest_qa": {
        "kind": "file",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
    },
    "embedding_shard_plan": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "embedding_extraction_contract": {
        "kind": "file",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "formal-qwen-extraction-contract",
    },
    "embedding_shard_bundle": {
        "kind": "directory",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "formal-qwen-shard-bundle",
    },
    "embedding_store": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "embedding_store_metadata": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "embedding_image_id_index": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_prototype_store": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_prototype_metadata": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_group_index": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_train_index": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_prototype_report": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "fodb_medoid_overlay": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_center_store": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_quota_plan": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "semantic_generation_plan": {
        "kind": "file",
        "statuses": frozenset({"canonical", "pending"}),
        "minimum": 1,
        "maximum": 1,
    },
    "canonical_tool_bundle": {
        "kind": "directory",
        "statuses": frozenset({"canonical"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "canonical-dataset-construction-tools",
        "server_path": V8_TOOL_BUNDLE_ROOT,
    },
    "superseded_tool_bundle_v7": {
        "kind": "directory",
        "statuses": frozenset({"valid_superseded"}),
        "minimum": 1,
        "maximum": 1,
        "artifact_id": "dataset-construction-tools-v7",
        "server_path": V7_TOOL_BUNDLE_ROOT,
    },
}

TOP_LEVEL_FIELDS = {"schema_version", "registry_id", "base_dir", "artifacts"}
ARTIFACT_FIELDS = {
    "artifact_id",
    "role",
    "kind",
    "status",
    "path",
    "key_files",
    "description",
    "metadata",
}


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Compile a Formation History server inventory into a measured-registry config"
        )
    )
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output-config", type=Path, required=True)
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
        raise ValueError(f"inventory is not a regular file: {path}")
    payload = path.read_bytes()
    after = path.stat()
    if _stat_identity(before) != _stat_identity(after):
        raise RuntimeError(f"inventory changed while reading: {path}")
    return payload, _stat_identity(after)


def _parse_json_object(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid inventory JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("Formation History inventory must be a JSON object")
    return value


def _check_unknown_fields(
    value: Mapping[str, Any], allowed: set[str], description: str
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"unknown {description} field(s): {', '.join(unknown)}")


def _required_text(value: Any, description: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{description} must be a non-empty string")
    return value.strip()


def _reject_manual_integrity_fields(value: Any, location: str = "inventory") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).lower()
            if "sha256" in normalized or normalized in {
                "size_bytes",
                "expected_size_bytes",
            }:
                raise ValueError(
                    f"{location} may not manually supply hash/size field {key!r}"
                )
            _reject_manual_integrity_fields(child, f"{location}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_manual_integrity_fields(child, f"{location}[{index}]")


def _walk_user_strings(value: Any, location: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, child in value.items():
            key_text = str(key)
            found.append((f"{location} key", key_text))
            found.extend(_walk_user_strings(child, f"{location}.{key_text}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_walk_user_strings(child, f"{location}[{index}]"))
    elif isinstance(value, str):
        found.append((location, value))
    return found


def _reject_vision_reference(value: Any, location: str) -> None:
    for string_location, text in _walk_user_strings(value, location):
        if VISION_TOKEN.search(text):
            raise ValueError(
                "VISION may not be referenced by a development-registry artifact: "
                f"{string_location}={text!r}"
            )


def _reject_private_material(value: Any, location: str) -> None:
    for string_location, text in _walk_user_strings(value, location):
        normalized = text.lower()
        path_parts = {part.lower() for part in Path(text).parts}
        if (
            normalized in SENSITIVE_METADATA_KEYS
            or any(token in SENSITIVE_METADATA_KEYS for token in path_parts)
            or "private" in path_parts
            or normalized.endswith((".key", ".pem", ".secret"))
            or ("hmac" in normalized and "key" in normalized)
            or PRIVATE_KEY_BLOCK.search(text)
        ):
            raise ValueError(
                f"private key or credential material is forbidden: "
                f"{string_location}={text!r}"
            )


def _reject_unresolved_placeholders(value: Any) -> None:
    for location, text in _walk_user_strings(value, "inventory"):
        if PLACEHOLDER_TOKEN in text:
            raise ValueError(f"unresolved inventory placeholder: {location}={text!r}")


def _validate_key_files(
    value: Any,
    *,
    artifact_id: str,
    required: bool,
) -> list[dict[str, str]]:
    if value is None:
        key_files: list[Any] = []
    elif isinstance(value, list):
        key_files = value
    else:
        raise ValueError(f"key_files for {artifact_id} must be a list of relative paths")
    if required and not key_files:
        raise ValueError(f"directory artifact {artifact_id} requires key_files")
    output: list[dict[str, str]] = []
    seen: set[str] = set()
    for index, raw in enumerate(key_files):
        path_text = _required_text(raw, f"key_files[{index}] for {artifact_id}")
        path = Path(path_text)
        if path.is_absolute() or ".." in path.parts or path == Path("."):
            raise ValueError(
                f"key file must be a contained relative file for {artifact_id}: "
                f"{path_text}"
            )
        normalized = path.as_posix()
        if normalized in seen:
            raise ValueError(f"duplicate key file for {artifact_id}: {normalized}")
        seen.add(normalized)
        output.append({"path": normalized})
    return output


def _validate_canonical_tool_bundle(
    key_files: Sequence[Mapping[str, str]], artifact_id: str
) -> None:
    observed = {str(row["path"]) for row in key_files}
    missing = sorted(REQUIRED_TOOL_KEY_FILES - observed)
    if missing:
        raise ValueError(
            f"canonical tool bundle {artifact_id} is missing required key files: "
            f"{missing}"
        )
    extras = sorted(observed - REQUIRED_TOOL_KEY_FILES)
    if extras:
        raise ValueError(
            f"canonical tool bundle {artifact_id} has unexpected key files: {extras}"
        )


def _validate_v7_tool_bundle(
    key_files: Sequence[Mapping[str, str]], artifact_id: str
) -> None:
    observed = {str(row["path"]) for row in key_files}
    if observed != V7_TOOL_KEY_FILES:
        raise ValueError(
            f"superseded v7 tool bundle {artifact_id} key files must be exactly "
            f"{sorted(V7_TOOL_KEY_FILES)}, found {sorted(observed)}"
        )


def _validate_source_acquisition_evidence(
    key_files: Sequence[Mapping[str, str]], artifact_id: str
) -> None:
    observed = {str(row["path"]) for row in key_files}
    if observed != FODB_SOURCE_EVIDENCE_KEYS:
        raise ValueError(
            f"source acquisition evidence {artifact_id} key files must be exactly "
            f"{sorted(FODB_SOURCE_EVIDENCE_KEYS)}, found {sorted(observed)}"
        )


def _validate_canonical_shard_bundle(
    key_files: Sequence[Mapping[str, str]], artifact_id: str
) -> None:
    observed = {str(row["path"]) for row in key_files}
    arrays = sorted(path for path in observed if path.endswith(".npy"))
    if len(arrays) != FORMAL_SHARD_COUNT:
        raise ValueError(
            f"canonical shard bundle {artifact_id} must contain exactly "
            f"{FORMAL_SHARD_COUNT} part arrays, found {len(arrays)}"
        )
    missing_sidecars: list[str] = []
    for array in arrays:
        for suffix in (".meta.json", ".image_ids.jsonl"):
            sidecar = array + suffix
            if sidecar not in observed:
                missing_sidecars.append(sidecar)
    if missing_sidecars:
        raise ValueError(
            f"canonical shard bundle {artifact_id} is missing part sidecars: "
            f"{missing_sidecars}"
        )


def _single_status(role_statuses: Mapping[str, list[str]], role: str) -> str:
    values = role_statuses.get(role, [])
    if len(values) != 1:
        raise AssertionError(f"role cardinality was not validated for {role}")
    return values[0]


def _validate_cross_artifact_statuses(
    role_statuses: Mapping[str, list[str]],
) -> None:
    shard_plan = _single_status(role_statuses, "embedding_shard_plan")
    extraction_contract = _single_status(
        role_statuses, "embedding_extraction_contract"
    )
    if extraction_contract == "canonical" and shard_plan != "canonical":
        raise ValueError("canonical extraction contract requires a canonical shard plan")
    shard_bundle = _single_status(role_statuses, "embedding_shard_bundle")
    if shard_bundle == "canonical" and shard_plan != "canonical":
        raise ValueError("canonical shard bundle requires a canonical shard plan")

    embedding_roles = (
        "embedding_store",
        "embedding_store_metadata",
        "embedding_image_id_index",
    )
    embedding_statuses = {_single_status(role_statuses, role) for role in embedding_roles}
    if len(embedding_statuses) != 1:
        raise ValueError("merged embedding array, metadata, and index statuses must match")
    embedding_status = next(iter(embedding_statuses))
    if embedding_status == "canonical" and shard_bundle != "canonical":
        raise ValueError("canonical merged embedding requires a canonical shard bundle")

    prototype_roles = (
        "semantic_prototype_store",
        "semantic_prototype_metadata",
        "semantic_group_index",
        "semantic_train_index",
        "semantic_prototype_report",
        "fodb_medoid_overlay",
    )
    prototype_statuses = {_single_status(role_statuses, role) for role in prototype_roles}
    if len(prototype_statuses) != 1:
        raise ValueError("semantic prototype bundle component statuses must match")
    prototype_status = next(iter(prototype_statuses))
    if prototype_status == "canonical" and embedding_status != "canonical":
        raise ValueError("canonical semantic prototypes require a canonical embedding store")
    post_embedding_audit_status = _single_status(
        role_statuses, "post_embedding_shortcut_audit"
    )
    root_audit_status = _single_status(role_statuses, "root_shortcut_audit_v2")
    if (
        post_embedding_audit_status == "canonical"
        and root_audit_status != "valid_superseded"
    ):
        raise ValueError(
            "canonical post-embedding audit requires root shortcut audit v2 to be "
            "valid_superseded"
        )
    if post_embedding_audit_status == "canonical" and embedding_status != "canonical":
        raise ValueError(
            "canonical post-embedding audit requires a canonical embedding store"
        )
    if post_embedding_audit_status == "canonical" and prototype_status != "canonical":
        raise ValueError(
            "canonical post-embedding audit requires canonical semantic prototypes"
        )
    center_status = _single_status(role_statuses, "semantic_center_store")
    if center_status == "canonical" and prototype_status != "canonical":
        raise ValueError("canonical semantic centers require canonical prototypes")
    quota_status = _single_status(role_statuses, "semantic_quota_plan")
    if quota_status == "canonical" and center_status != "canonical":
        raise ValueError("canonical semantic quotas require canonical semantic centers")
    generation_status = _single_status(role_statuses, "semantic_generation_plan")
    if generation_status == "canonical" and quota_status != "canonical":
        raise ValueError("canonical generation plan requires canonical semantic quotas")


def _validate_role_cardinality(counts: Mapping[str, int]) -> None:
    for role, policy in ROLE_POLICIES.items():
        count = int(counts.get(role, 0))
        minimum = int(policy["minimum"])
        maximum = policy["maximum"]
        if count < minimum or (maximum is not None and count > int(maximum)):
            expected = (
                f"at least {minimum}"
                if maximum is None
                else f"between {minimum} and {maximum}"
            )
            raise ValueError(
                f"artifact role {role!r} requires {expected} entries, found {count}"
            )


def _resolve_configured_path(base_dir: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = base_dir / path
    return path.resolve(strict=False)


def compile_inventory(
    inventory_path: Path,
    output_config_path: Path,
    *,
    overwrite: bool = False,
    allow_placeholders: bool = False,
    allow_nonserver_paths: bool = False,
) -> dict[str, Any]:
    inventory_file = inventory_path.expanduser().resolve(strict=False)
    output = output_config_path.expanduser().resolve(strict=False)
    if inventory_file == output:
        raise ValueError("inventory and output config paths must be distinct")
    if not inventory_file.is_file():
        raise FileNotFoundError(f"Formation History inventory is missing: {inventory_file}")
    if output.exists() and not overwrite:
        raise FileExistsError(f"compiled registry config already exists: {output}")
    if output.exists() and not output.is_file():
        raise ValueError(f"compiled registry config is not a regular file: {output}")

    payload, inventory_identity = _stable_file_snapshot(inventory_file)
    inventory = _parse_json_object(payload, inventory_file)
    _reject_manual_integrity_fields(inventory)
    if not allow_placeholders:
        _reject_unresolved_placeholders(inventory)
    _check_unknown_fields(inventory, TOP_LEVEL_FIELDS, "inventory")
    if inventory.get("schema_version") != INVENTORY_SCHEMA:
        raise ValueError(f"inventory schema_version must be {INVENTORY_SCHEMA!r}")
    registry_id = _required_text(inventory.get("registry_id"), "registry_id")
    base_dir_text = _required_text(inventory.get("base_dir"), "base_dir")
    scope_fields = {"registry_id": registry_id, "base_dir": base_dir_text}
    _reject_vision_reference(scope_fields, "inventory scope")
    base_dir = Path(base_dir_text).expanduser()
    if not base_dir.is_absolute():
        raise ValueError("server inventory base_dir must be absolute")
    base_dir = base_dir.resolve(strict=False)
    if not allow_nonserver_paths and base_dir != FINALIZATION_ROOT:
        raise ValueError(
            f"server inventory base_dir must be {FINALIZATION_ROOT}, found {base_dir}"
        )
    raw_artifacts = inventory.get("artifacts")
    if not isinstance(raw_artifacts, list) or not raw_artifacts:
        raise ValueError("inventory artifacts must be a non-empty list")

    ids = {RESERVED_INVENTORY_ARTIFACT_ID}
    role_counts: Counter[str] = Counter()
    role_statuses: dict[str, list[str]] = {}
    compiled_artifacts: list[dict[str, Any]] = []
    registered_paths: set[Path] = {inventory_file}
    missing_directories: list[Path] = []
    for index, raw in enumerate(raw_artifacts):
        if not isinstance(raw, dict):
            raise ValueError(f"artifacts[{index}] must be an object")
        _check_unknown_fields(raw, ARTIFACT_FIELDS, f"artifacts[{index}]")
        _reject_vision_reference(raw, f"artifacts[{index}]")
        _reject_private_material(raw, f"artifacts[{index}]")
        artifact_id = _required_text(raw.get("artifact_id"), "artifact_id")
        if artifact_id in ids:
            raise ValueError(f"duplicate or reserved artifact_id: {artifact_id}")
        ids.add(artifact_id)
        role = _required_text(raw.get("role"), f"role for {artifact_id}")
        try:
            policy = ROLE_POLICIES[role]
        except KeyError as exc:
            raise ValueError(f"unsupported Formation History artifact role: {role}") from exc
        role_counts[role] += 1
        required_artifact_id = policy.get("artifact_id")
        if required_artifact_id is not None and artifact_id != required_artifact_id:
            raise ValueError(
                f"artifact role {role} requires artifact_id {required_artifact_id!r}, "
                f"found {artifact_id!r}"
            )
        kind = _required_text(raw.get("kind"), f"kind for {artifact_id}")
        if kind != policy["kind"]:
            raise ValueError(
                f"artifact {artifact_id} kind must be {policy['kind']!r} for role {role}"
            )
        status = _required_text(raw.get("status"), f"status for {artifact_id}")
        if status not in policy["statuses"]:
            raise ValueError(
                f"artifact {artifact_id} status {status!r} is invalid for role {role}"
            )
        role_statuses.setdefault(role, []).append(status)
        path_text = _required_text(raw.get("path"), f"path for {artifact_id}")
        required_path = policy.get("path")
        if required_path is not None and path_text != required_path:
            raise ValueError(
                f"artifact role {role} requires path {required_path!r}, "
                f"found {path_text!r}"
            )
        resolved_path = _resolve_configured_path(base_dir, path_text)
        required_server_path = policy.get("server_path")
        if (
            required_server_path is not None
            and not allow_nonserver_paths
            and resolved_path != required_server_path
        ):
            raise ValueError(
                f"artifact role {role} requires server path {required_server_path}, "
                f"found {resolved_path}"
            )
        if (
            role == "source_acquisition_evidence"
            and not allow_nonserver_paths
            and resolved_path != FODB_SOURCE_ROOT
        ):
            raise ValueError(
                "FODB source acquisition evidence path must be "
                f"{FODB_SOURCE_ROOT}, found {resolved_path}"
            )
        if resolved_path in registered_paths:
            raise ValueError(f"duplicate registered artifact path: {resolved_path}")
        registered_paths.add(resolved_path)
        description = _required_text(
            raw.get("description"), f"description for {artifact_id}"
        )
        if kind == "file" and raw.get("key_files") not in (None, []):
            raise ValueError(f"file artifact {artifact_id} may not have key_files")
        key_files = _validate_key_files(
            raw.get("key_files"),
            artifact_id=artifact_id,
            required=kind == "directory" and status != "pending",
        )
        if role == "canonical_tool_bundle":
            _validate_canonical_tool_bundle(key_files, artifact_id)
        if role == "superseded_tool_bundle_v7":
            _validate_v7_tool_bundle(key_files, artifact_id)
        if role == "source_acquisition_evidence":
            _validate_source_acquisition_evidence(key_files, artifact_id)
        if role == "embedding_shard_bundle" and status == "canonical":
            _validate_canonical_shard_bundle(key_files, artifact_id)
        for key_file in key_files:
            key_path = (resolved_path / key_file["path"]).resolve(strict=False)
            try:
                key_path.relative_to(resolved_path)
            except ValueError as exc:
                raise ValueError(
                    f"key file escapes artifact directory for {artifact_id}: {key_path}"
                ) from exc
            if key_path in registered_paths:
                raise ValueError(f"duplicate registered key file path: {key_path}")
            registered_paths.add(key_path)
        metadata = raw.get("metadata", {})
        if not isinstance(metadata, dict):
            raise ValueError(f"metadata for {artifact_id} must be an object")
        if role == "source_acquisition_evidence" and metadata:
            raise ValueError(
                "source acquisition evidence metadata is compiler-controlled"
            )
        compiled_metadata = dict(metadata)
        compiled_metadata["formation_history_role"] = role
        if role == "source_acquisition_evidence":
            compiled_metadata.update(SOURCE_ACQUISITION_METADATA)
        if status == "pending":
            compiled_metadata["pending_expected_path"] = str(resolved_path)
            missing_directories.extend(
                [resolved_path] if kind == "directory" else []
            )
        compiled: dict[str, Any] = {
            "artifact_id": artifact_id,
            "kind": kind,
            "status": status,
            "path": path_text,
            "description": description,
            "metadata": compiled_metadata,
        }
        if key_files:
            compiled["key_files"] = key_files
        if status == "pending":
            compiled["allow_missing"] = True
        compiled_artifacts.append(compiled)

    _validate_role_cardinality(role_counts)
    _validate_cross_artifact_statuses(role_statuses)
    if output in registered_paths:
        raise ValueError(f"output config may not overwrite a registered artifact: {output}")
    for pending_directory in missing_directories:
        try:
            output.relative_to(pending_directory)
        except ValueError:
            continue
        raise ValueError(
            "output config may not materialize a pending artifact directory: "
            f"{pending_directory}"
        )

    inventory_artifact = {
        "artifact_id": RESERVED_INVENTORY_ARTIFACT_ID,
        "kind": "file",
        "status": "canonical",
        "path": str(inventory_file),
        "description": (
            "Source inventory and fixed Formation History scope assertions used to "
            "compile this measured-registry configuration."
        ),
        "metadata": {
            "formation_history_role": "registry_inventory",
            "profile_assertions": PROFILE_ASSERTIONS,
        },
    }
    compiled_artifacts.append(inventory_artifact)
    compiled_artifacts.sort(key=lambda artifact: artifact["artifact_id"])
    config = {
        "schema_version": GENERIC_CONFIG_SCHEMA,
        "registry_id": registry_id,
        "base_dir": str(base_dir),
        "artifacts": compiled_artifacts,
    }

    current_payload, current_identity = _stable_file_snapshot(inventory_file)
    if current_identity != inventory_identity or current_payload != payload:
        raise RuntimeError(f"inventory changed after validation: {inventory_file}")
    _atomic_write_json(output, config, overwrite=overwrite)
    return config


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
                    f"compiled registry config appeared during construction: {path}"
                ) from exc
            temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    config = compile_inventory(
        args.inventory,
        args.output_config,
        overwrite=args.overwrite,
    )
    print(json.dumps(config, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

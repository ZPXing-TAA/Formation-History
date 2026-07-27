#!/usr/bin/env python3
"""Build a deterministic, content-bound registry for dataset finalization artifacts.

Directory artifacts are deliberately *not* traversed.  Their digest binds only the
key files explicitly named in the configuration, making large pilot/proxy trees
cheap to register without implying that every image was re-hashed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence


CONFIG_SCHEMA = "dataset_finalization_registry_config_v1"
REGISTRY_SCHEMA = "dataset_finalization_registry_v1"
DIRECTORY_INDEX_SCHEMA = "configured_key_file_index_v1"
CHUNK_BYTES = 4 * 1024 * 1024
STAT_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns")
VALID_STATUSES = (
    "canonical",
    "valid_superseded",
    "failed_incomplete",
    "pending",
)
VALID_KINDS = ("file", "directory")
TOP_LEVEL_FIELDS = {"schema_version", "registry_id", "base_dir", "artifacts"}
ARTIFACT_FIELDS = {
    "artifact_id",
    "path",
    "kind",
    "status",
    "allow_missing",
    "expected_sha256",
    "expected_size_bytes",
    "key_files",
    "description",
    "metadata",
}
KEY_FILE_FIELDS = {"path", "expected_sha256", "expected_size_bytes"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a content-bound top-level dataset finalization registry"
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def _parse_json(payload: bytes, path: Path) -> dict[str, Any]:
    try:
        value = json.loads(
            payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid JSON config {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("registry config must be a JSON object")
    return value


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _stat_identity(stat: os.stat_result) -> tuple[int, int, int, int]:
    return tuple(int(getattr(stat, field)) for field in STAT_IDENTITY_FIELDS)


def _stable_file_snapshot(path: Path) -> tuple[bytes, tuple[int, int, int, int]]:
    before = path.stat()
    if not path.is_file():
        raise ValueError(f"registered file is not a regular file: {path}")
    payload = path.read_bytes()
    after = path.stat()
    if any(
        getattr(before, field) != getattr(after, field)
        for field in STAT_IDENTITY_FIELDS
    ):
        raise RuntimeError(f"registered file changed while reading: {path}")
    return payload, _stat_identity(after)


def _stable_file_bytes(path: Path) -> bytes:
    return _stable_file_snapshot(path)[0]


def read_json(path: Path) -> dict[str, Any]:
    return _parse_json(_stable_file_bytes(path), path)


def _measure_file(path: Path) -> tuple[str, int, tuple[int, int, int, int]]:
    before = path.stat()
    if not path.is_file():
        raise ValueError(f"registered file is not a regular file: {path}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    after = path.stat()
    if any(
        getattr(before, field) != getattr(after, field)
        for field in STAT_IDENTITY_FIELDS
    ):
        raise RuntimeError(f"registered file changed while hashing: {path}")
    return digest.hexdigest(), after.st_size, _stat_identity(after)


def _stable_file_sha256(path: Path) -> tuple[str, int]:
    digest, size, _ = _measure_file(path)
    return digest, size


def sha256_path(path: Path) -> str:
    return _stable_file_sha256(path)[0]


def _check_unknown_fields(
    value: Mapping[str, Any], allowed: set[str], description: str
) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"unknown {description} field(s): {', '.join(unknown)}")


def _nonempty_string(value: Any, description: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{description} must be a non-empty string")
    return value.strip()


def _expected_sha256(value: Any, description: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{description} must be a 64-character hexadecimal string")
    normalized = value.strip().lower()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError(f"invalid {description}: {value!r}")
    return normalized


def _expected_size(value: Any, description: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{description} must be a non-negative integer")
    return value


def _check_expected(
    *,
    actual_sha256: str,
    actual_size_bytes: int,
    expected_sha256: str | None,
    expected_size_bytes: int | None,
    description: str,
) -> None:
    if expected_sha256 is not None and actual_sha256 != expected_sha256:
        raise ValueError(
            f"{description} SHA-256 mismatch: expected {expected_sha256}, "
            f"found {actual_sha256}"
        )
    if expected_size_bytes is not None and actual_size_bytes != expected_size_bytes:
        raise ValueError(
            f"{description} size mismatch: expected {expected_size_bytes}, "
            f"found {actual_size_bytes}"
        )


def _resolve_from(base_dir: Path, value: Any, description: str) -> Path:
    configured = Path(_nonempty_string(value, description)).expanduser()
    if not configured.is_absolute():
        configured = base_dir / configured
    return configured.resolve(strict=False)


def _resolve_key_file(
    artifact_root: Path,
    value: Any,
    *,
    artifact_id: str,
) -> tuple[str, Path]:
    configured = Path(_nonempty_string(value, f"key file path for {artifact_id}"))
    if configured.is_absolute():
        raise ValueError(f"key file path must be relative for {artifact_id}: {configured}")
    if ".." in configured.parts:
        raise ValueError(f"key file path may not contain '..' for {artifact_id}: {configured}")
    if configured == Path("."):
        raise ValueError(f"key file path must name a file for {artifact_id}")
    resolved = (artifact_root / configured).resolve(strict=False)
    try:
        resolved.relative_to(artifact_root)
    except ValueError as exc:
        raise ValueError(
            f"key file resolves outside artifact directory for {artifact_id}: {configured}"
        ) from exc
    relative = resolved.relative_to(artifact_root).as_posix()
    return relative, resolved


def _parse_key_files(
    raw_key_files: Any,
    *,
    artifact_id: str,
    artifact_root: Path,
) -> tuple[
    list[dict[str, Any]],
    set[Path],
    dict[Path, tuple[int, int, int, int]],
]:
    if not isinstance(raw_key_files, list) or not raw_key_files:
        raise ValueError(
            f"directory artifact {artifact_id} must configure at least one key file"
        )
    prepared: list[tuple[str, Path, str | None, int | None]] = []
    seen_paths: set[Path] = set()
    for index, raw in enumerate(raw_key_files):
        if not isinstance(raw, dict):
            raise ValueError(f"key_files[{index}] for {artifact_id} must be an object")
        _check_unknown_fields(raw, KEY_FILE_FIELDS, f"key_files[{index}]")
        relative, resolved = _resolve_key_file(
            artifact_root,
            raw.get("path"),
            artifact_id=artifact_id,
        )
        if resolved in seen_paths:
            raise ValueError(f"duplicate key file for {artifact_id}: {relative}")
        seen_paths.add(resolved)
        if not resolved.exists():
            raise FileNotFoundError(f"key file is missing for {artifact_id}: {resolved}")
        if not resolved.is_file():
            raise ValueError(f"key file is not a regular file for {artifact_id}: {resolved}")
        prepared.append(
            (
                relative,
                resolved,
                _expected_sha256(
                    raw.get("expected_sha256"),
                    f"expected SHA-256 for {artifact_id}/{relative}",
                ),
                _expected_size(
                    raw.get("expected_size_bytes"),
                    f"expected size for {artifact_id}/{relative}",
                ),
            )
        )

    rows: list[dict[str, Any]] = []
    identities: dict[Path, tuple[int, int, int, int]] = {}
    for relative, resolved, expected_hash, expected_size in sorted(prepared):
        actual_hash, actual_size, identity = _measure_file(resolved)
        _check_expected(
            actual_sha256=actual_hash,
            actual_size_bytes=actual_size,
            expected_sha256=expected_hash,
            expected_size_bytes=expected_size,
            description=f"key file {artifact_id}/{relative}",
        )
        rows.append(
            {
                "path": str(resolved),
                "relative_path": relative,
                "sha256": actual_hash,
                "size_bytes": actual_size,
            }
        )
        identities[resolved] = identity
    return rows, seen_paths, identities


def _validate_metadata(value: Any, artifact_id: str) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError(f"metadata for {artifact_id} must be a JSON object")
    # Round-tripping catches values supplied programmatically that JSON cannot encode.
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"metadata for {artifact_id} is not JSON serializable") from exc


def _materialize_artifact(
    raw: Mapping[str, Any],
    *,
    base_dir: Path,
) -> tuple[
    dict[str, Any],
    set[Path],
    dict[Path, tuple[int, int, int, int]],
]:
    _check_unknown_fields(raw, ARTIFACT_FIELDS, "artifact")
    artifact_id = _nonempty_string(raw.get("artifact_id"), "artifact_id")
    kind = _nonempty_string(raw.get("kind"), f"kind for {artifact_id}")
    if kind not in VALID_KINDS:
        raise ValueError(
            f"invalid kind for {artifact_id}: {kind!r}; expected one of {VALID_KINDS}"
        )
    status = _nonempty_string(raw.get("status"), f"status for {artifact_id}")
    if status not in VALID_STATUSES:
        raise ValueError(
            f"invalid status for {artifact_id}: {status!r}; expected one of {VALID_STATUSES}"
        )
    allow_missing = raw.get("allow_missing", False)
    if not isinstance(allow_missing, bool):
        raise ValueError(f"allow_missing for {artifact_id} must be boolean")
    if allow_missing and status != "pending":
        raise ValueError(f"allow_missing is only valid for pending artifacts: {artifact_id}")

    path = _resolve_from(base_dir, raw.get("path"), f"path for {artifact_id}")
    exists = path.exists()
    expected_hash = _expected_sha256(
        raw.get("expected_sha256"), f"expected SHA-256 for {artifact_id}"
    )
    expected_size = _expected_size(
        raw.get("expected_size_bytes"), f"expected size for {artifact_id}"
    )
    description_value = raw.get("description")
    description = None
    if description_value is not None:
        description = _nonempty_string(description_value, f"description for {artifact_id}")
    metadata = _validate_metadata(raw.get("metadata"), artifact_id)

    if not exists:
        if not allow_missing:
            raise FileNotFoundError(f"artifact path is missing for {artifact_id}: {path}")
        if raw.get("key_files") not in (None, []):
            raise ValueError(f"missing pending artifact {artifact_id} cannot have key_files")
        if expected_hash is not None or expected_size is not None:
            raise ValueError(
                f"missing pending artifact {artifact_id} cannot have expected hash or size"
            )
        row: dict[str, Any] = {
            "artifact_id": artifact_id,
            "kind": kind,
            "status": status,
            "path": str(path),
            "exists": False,
            "sha256": None,
            "sha256_scope": None,
            "size_bytes": None,
            "key_file_count": 0,
            "key_files": [],
        }
        registered_paths = {path}
        measured_identities: dict[Path, tuple[int, int, int, int]] = {}
    elif kind == "file":
        if not path.is_file():
            raise ValueError(f"artifact {artifact_id} is not a regular file: {path}")
        if raw.get("key_files") not in (None, []):
            raise ValueError(f"file artifact {artifact_id} cannot have key_files")
        digest, size, identity = _measure_file(path)
        _check_expected(
            actual_sha256=digest,
            actual_size_bytes=size,
            expected_sha256=expected_hash,
            expected_size_bytes=expected_size,
            description=f"artifact {artifact_id}",
        )
        row = {
            "artifact_id": artifact_id,
            "kind": kind,
            "status": status,
            "path": str(path),
            "exists": True,
            "sha256": digest,
            "sha256_scope": "file_content",
            "size_bytes": size,
            "key_file_count": 0,
            "key_files": [],
        }
        registered_paths = {path}
        measured_identities = {path: identity}
    else:
        if not path.is_dir():
            raise ValueError(f"artifact {artifact_id} is not a directory: {path}")
        key_rows, key_paths, measured_identities = _parse_key_files(
            raw.get("key_files"),
            artifact_id=artifact_id,
            artifact_root=path,
        )
        digest_input = {
            "schema_version": DIRECTORY_INDEX_SCHEMA,
            "files": [
                {
                    "relative_path": key["relative_path"],
                    "sha256": key["sha256"],
                    "size_bytes": key["size_bytes"],
                }
                for key in key_rows
            ],
        }
        digest = canonical_sha256(digest_input)
        size = sum(int(key["size_bytes"]) for key in key_rows)
        _check_expected(
            actual_sha256=digest,
            actual_size_bytes=size,
            expected_sha256=expected_hash,
            expected_size_bytes=expected_size,
            description=f"artifact {artifact_id} configured key-file index",
        )
        row = {
            "artifact_id": artifact_id,
            "kind": kind,
            "status": status,
            "path": str(path),
            "exists": True,
            "sha256": digest,
            "sha256_scope": DIRECTORY_INDEX_SCHEMA,
            "size_bytes": size,
            "key_file_count": len(key_rows),
            "key_files": key_rows,
        }
        registered_paths = {path, *key_paths}

    if description is not None:
        row["description"] = description
    if metadata is not None:
        row["metadata"] = metadata
    return row, registered_paths, measured_identities


def _atomic_write_json(
    path: Path,
    value: Mapping[str, Any],
    *,
    overwrite: bool,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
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
                    f"registry output appeared during construction: {path}"
                ) from exc
            temporary.unlink()
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _load_and_validate_config(
    config_path: Path,
) -> tuple[dict[str, Any], Path, str, tuple[int, int, int, int]]:
    resolved = config_path.expanduser().resolve(strict=False)
    if not resolved.is_file():
        raise FileNotFoundError(f"registry config is missing: {resolved}")
    config_payload, config_identity = _stable_file_snapshot(resolved)
    config_hash = hashlib.sha256(config_payload).hexdigest()
    config = _parse_json(config_payload, resolved)
    _check_unknown_fields(config, TOP_LEVEL_FIELDS, "top-level config")
    if config.get("schema_version") != CONFIG_SCHEMA:
        raise ValueError(
            f"config schema_version must be {CONFIG_SCHEMA!r}, "
            f"found {config.get('schema_version')!r}"
        )
    _nonempty_string(config.get("registry_id"), "registry_id")
    raw_artifacts = config.get("artifacts")
    if not isinstance(raw_artifacts, list) or not raw_artifacts:
        raise ValueError("artifacts must be a non-empty list")
    return config, resolved, config_hash, config_identity


def _assert_file_identity(
    path: Path,
    expected: tuple[int, int, int, int],
    description: str,
) -> None:
    try:
        stat = path.stat()
    except OSError as exc:
        raise RuntimeError(f"{description} disappeared after validation: {path}") from exc
    if not path.is_file() or _stat_identity(stat) != expected:
        raise RuntimeError(f"{description} changed after validation: {path}")


def build_registry(
    config_path: Path,
    output_path: Path,
    *,
    overwrite: bool = False,
) -> dict[str, Any]:
    config, resolved_config, config_hash, config_identity = _load_and_validate_config(
        config_path
    )
    output = output_path.expanduser().resolve(strict=False)
    if output == resolved_config:
        raise ValueError("output path must not overwrite the registry config")
    if output.exists() and not overwrite:
        raise FileExistsError(f"output already exists: {output}")
    if output.exists() and not output.is_file():
        raise ValueError(f"output path is not a regular file: {output}")

    base_value = config.get("base_dir")
    base_dir = (
        resolved_config.parent
        if base_value is None
        else _resolve_from(resolved_config.parent, base_value, "base_dir")
    )
    if not base_dir.is_dir():
        raise FileNotFoundError(f"base_dir is missing or not a directory: {base_dir}")

    rows: list[dict[str, Any]] = []
    ids: set[str] = set()
    artifact_paths: set[Path] = set()
    registered_content_files: set[Path] = set()
    measured_identities: dict[Path, tuple[int, int, int, int]] = {}
    missing_pending_paths: set[Path] = set()
    for index, raw in enumerate(config["artifacts"]):
        if not isinstance(raw, dict):
            raise ValueError(f"artifacts[{index}] must be an object")
        row, registered_paths, artifact_identities = _materialize_artifact(
            raw, base_dir=base_dir
        )
        artifact_id = row["artifact_id"]
        if artifact_id in ids:
            raise ValueError(f"duplicate artifact_id: {artifact_id}")
        ids.add(artifact_id)
        artifact_path = Path(row["path"])
        if artifact_path in artifact_paths:
            raise ValueError(f"duplicate artifact path: {artifact_path}")
        artifact_paths.add(artifact_path)
        content_files = registered_paths - {artifact_path}
        if row["exists"] and row["kind"] == "file":
            content_files.add(artifact_path)
        for registered in content_files:
            if registered in registered_content_files:
                raise ValueError(f"duplicate registered content file: {registered}")
            registered_content_files.add(registered)
        measured_identities.update(artifact_identities)
        if not row["exists"]:
            missing_pending_paths.add(artifact_path)
        rows.append(row)

    all_registered_paths = artifact_paths | registered_content_files
    if output in all_registered_paths:
        raise ValueError(f"output path must not overwrite a registered artifact: {output}")
    for row in rows:
        if row["exists"] or row["kind"] != "directory":
            continue
        pending_directory = Path(row["path"])
        try:
            output.relative_to(pending_directory)
        except ValueError:
            continue
        raise ValueError(
            "output path must not materialize a registered missing directory: "
            f"{pending_directory}"
        )

    # Sorting makes byte-for-byte output independent of config artifact order while
    # the raw config hash still records the exact input configuration.
    rows.sort(key=lambda row: row["artifact_id"])
    counts = Counter(str(row["status"]) for row in rows)
    status_counts = {status: counts.get(status, 0) for status in VALID_STATUSES}
    artifact_index_hash = canonical_sha256(rows)
    registry = {
        "schema_version": REGISTRY_SCHEMA,
        "registry_id": _nonempty_string(config.get("registry_id"), "registry_id"),
        "config_path": str(resolved_config),
        "config_sha256": config_hash,
        "base_dir": str(base_dir),
        "artifact_count": len(rows),
        "status_counts": status_counts,
        "artifact_index_sha256": artifact_index_hash,
        "artifacts": rows,
    }
    for path, identity in sorted(
        measured_identities.items(), key=lambda item: str(item[0])
    ):
        _assert_file_identity(path, identity, "registered content file")
    for path in sorted(missing_pending_paths, key=str):
        if path.exists():
            raise RuntimeError(
                f"pending artifact appeared after validation: {path}"
            )
    _assert_file_identity(resolved_config, config_identity, "registry config")
    _atomic_write_json(output, registry, overwrite=overwrite)
    return registry


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args() if argv is None else _parse_args(argv)
    registry = build_registry(args.config, args.output, overwrite=args.overwrite)
    print(json.dumps(registry, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


def _parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a content-bound top-level dataset finalization registry"
    )
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(main())

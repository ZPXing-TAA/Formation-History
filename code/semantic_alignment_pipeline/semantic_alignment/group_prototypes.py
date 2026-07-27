from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import stat
import tempfile
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any, Iterator, Mapping, Sequence

import numpy as np

from .io import read_jsonl, sha256_file, write_json, write_jsonl


EMBEDDING_INPUT_SCHEMA = "semantic_embedding_input_manifest_v1"
PROTOTYPE_STORE_SCHEMA = "semantic_group_prototype_store_v1"
FULL_EMBEDDING_RECORDS = {"raise": 7822, "fivek": 5000, "fodb": 3851}
FULL_SEMANTIC_GROUPS = {"raise": 7822, "fivek": 5000, "fodb": 143}
FULL_FODB_GROUP_SIZES = {27: 136, 26: 5, 25: 1, 24: 1}
FULL_FODB_DEVICE_COUNT = 27
ALLOWED_DATASETS = frozenset(FULL_EMBEDDING_RECORDS)
ALLOWED_SPLITS = frozenset({"train", "validation", "test"})
EMBEDDING_ORDER_NAMESPACE = "formation-history-qwen-embedding-order-v1"
QWEN_STORE_SCHEMA = "qwen3_vl_embedding_store_v2"
EMBEDDING_MANIFEST_BUNDLE_COMMIT_SCHEMA = (
    "semantic_embedding_manifest_bundle_commit_v1"
)
PROTOTYPE_BUNDLE_COMMIT_SCHEMA = "semantic_group_prototype_bundle_commit_v1"
FORMAL_GEOMETRY_POLICY = "square_three_crop"
FORMAL_GEOMETRY_POLICY_VERSION = "qwen_square_input_geometry_v1"
FORMAL_VIEW_AGGREGATION = "l2_normalized_mean_of_l2_normalized_views"
FORMAL_PREPROCESS_GUARD = "require_pixel_values_and_image_grid_thw_v1"
FORMAL_BATCH_SIZE = 4
FORMAL_BATCH_FALLBACK_POLICY = "reject_batch_failure_masked_by_single_success_v1"
FORMAL_PROGRESS_CHAIN_SCHEMA = "qwen3_vl_embedding_progress_chain_v1"
FORMAL_CONTRACT_SCHEMA = "qwen3_vl_formal_extraction_contract_v1"
FORMAL_CONTRACT_ID = "formation-history-qwen3vl2b-square-three-crop-b4-formal-v1"
FORMAL_INSTRUCTION = (
    "Represent this image for semantic distribution measurement of camera photographs, "
    "focusing on scene, subjects, activities, lighting, composition, texture, and "
    "photographic conditions."
)
FORMAL_EMBEDDING_DIMENSION = 2048
FORMAL_SHARD_SIZE = 2048
FORMAL_SHARD_COUNT = 9
FORMAL_RECORD_COUNT = 16_673
QWEN_MERGE_FINGERPRINT_SCHEMA = "qwen3_vl_embedding_merge_fingerprint_v2"
QWEN_COMPATIBILITY_KEYS = (
    "schema_version",
    "store_kind",
    "extractor_sha256",
    "model_script_sha256",
    "model_weights_sha256",
    "instruction",
    "dtype",
    "attn_implementation",
    "batch_size",
    "batch_fallback_policy",
    "progress_chain_schema_version",
    "extraction_contract_sha256",
    "extraction_contract_run_kind",
    "max_edge",
    "max_pixels",
    "embedding_dimension",
    "geometry_policy",
    "geometry_policy_version",
    "geometry_target_size",
    "geometry_views_per_record",
    "view_aggregation",
    "strict_image_preprocess_guard",
    "model_bundle_sha256",
    "software_environment_sha256",
    "accelerator_compatibility_sha256",
    "normalized",
    "storage_dtype",
)
FILE_IDENTITY_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _without_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"duplicate JSON key: {key!r}")
        value[key] = item
    return value


def _exact_keys(value: Any, expected: set[str], context: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{context} must be an object")
    if set(value) != expected:
        raise ValueError(f"{context} fields differ")
    return value


def _absolute_path(value: Any, context: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{context} must be an absolute path")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError(f"{context} must be an absolute path")
    return path.resolve(strict=False)


def _sha256_value(value: Any, context: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{context} must be a SHA-256 string")
    normalized = value.lower()
    if len(normalized) != 64 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise ValueError(f"{context} must be a SHA-256 string")
    return normalized


@contextmanager
def _hold_bundle_locks(paths: Sequence[Path]) -> Iterator[None]:
    lock_root = Path(tempfile.gettempdir()) / f"formation-history-semantic-locks-{os.getuid()}"
    lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_stat = os.stat(lock_root, follow_symlinks=False)
    if (
        not stat.S_ISDIR(root_stat.st_mode)
        or root_stat.st_uid != os.getuid()
        or stat.S_IMODE(root_stat.st_mode) & 0o077
    ):
        raise RuntimeError(f"unsafe semantic bundle lock directory: {lock_root}")
    resolved = sorted({path.expanduser().resolve() for path in paths}, key=str)
    with ExitStack() as stack:
        for path in resolved:
            key = hashlib.sha256(str(path).encode("utf-8")).hexdigest()
            lock_path = lock_root / f"{key}.lock"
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
                    raise RuntimeError(f"unsafe semantic bundle lock: {lock_path}")
                try:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError as exc:
                    raise RuntimeError(
                        f"another process owns a semantic output bundle: {path}"
                    ) from exc
            except BaseException:
                os.close(descriptor)
                raise
            stack.callback(os.close, descriptor)
            stack.callback(fcntl.flock, descriptor, fcntl.LOCK_UN)
        yield


@contextmanager
def _hold_qwen_bundle_locks(paths: Sequence[Path]) -> Iterator[None]:
    """Share the extractor's lock namespace for embedding-store readers."""

    lock_root = Path(tempfile.gettempdir()) / f"formation-history-qwen-locks-{os.getuid()}"
    lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root_stat = os.stat(lock_root, follow_symlinks=False)
    if (
        not stat.S_ISDIR(root_stat.st_mode)
        or root_stat.st_uid != os.getuid()
        or stat.S_IMODE(root_stat.st_mode) & 0o077
    ):
        raise RuntimeError(f"unsafe Qwen bundle lock directory: {lock_root}")
    resolved = sorted({path.expanduser().resolve() for path in paths}, key=str)
    with ExitStack() as stack:
        for path in resolved:
            key = hashlib.sha256(str(path).encode("utf-8")).hexdigest()
            lock_path = lock_root / f"{key}.lock"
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
                        f"another process owns the Qwen embedding bundle: {path}"
                    ) from exc
            except BaseException:
                os.close(descriptor)
                raise
            stack.callback(os.close, descriptor)
            stack.callback(fcntl.flock, descriptor, fcntl.LOCK_UN)
        yield


def _stable_file_bytes(path: Path) -> bytes:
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
    before_identity = tuple(
        int(getattr(before, field)) for field in FILE_IDENTITY_FIELDS
    )
    after_identity = tuple(
        int(getattr(after, field)) for field in FILE_IDENTITY_FIELDS
    )
    if before_identity != after_identity:
        raise RuntimeError(f"input changed while reading: {resolved}")
    live = os.stat(resolved, follow_symlinks=False)
    live_identity = tuple(int(getattr(live, field)) for field in FILE_IDENTITY_FIELDS)
    if not stat.S_ISREG(live.st_mode) or live_identity != after_identity:
        raise RuntimeError(f"input path changed while reading: {resolved}")
    return b"".join(chunks)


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
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid JSON at {path}:{line_number}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"record at {path}:{line_number} is not an object")
        records.append(value)
    return records


def embedding_order_key(record: Mapping[str, Any]) -> tuple[str, str]:
    """Interleave sources deterministically so contiguous shards are not dataset blocks."""

    image_id = _required_text(record, "image_id")
    digest = hashlib.sha256(
        f"{EMBEDDING_ORDER_NAMESPACE}\0{image_id}".encode("utf-8")
    ).hexdigest()
    return digest, image_id


def embedding_store_paths(path: Path) -> dict[str, Path]:
    return {
        "metadata": path.with_suffix(path.suffix + ".meta.json"),
        "metadata_staging": path.with_suffix(path.suffix + ".meta.json.staging"),
        "index": path.with_suffix(path.suffix + ".image_ids.jsonl"),
        "index_staging": path.with_suffix(
            path.suffix + ".image_ids.jsonl.staging"
        ),
        "errors": path.with_suffix(path.suffix + ".errors.jsonl"),
        "progress": path.with_suffix(path.suffix + ".progress.json"),
        "partial": path.with_suffix(path.suffix + ".partial"),
        "commit": path.with_suffix(path.suffix + ".commit.json"),
    }


def prototype_bundle_paths(
    prototype_path: Path,
    group_index_path: Path,
    train_index_path: Path,
    medoid_overlay_path: Path,
    report_path: Path,
) -> dict[str, Path]:
    metadata_path = prototype_path.with_suffix(prototype_path.suffix + ".meta.json")
    return {
        "prototype": prototype_path,
        "prototype_stage": prototype_path.with_suffix(prototype_path.suffix + ".partial"),
        "metadata": metadata_path,
        "metadata_stage": metadata_path.with_suffix(metadata_path.suffix + ".staging"),
        "group_index": group_index_path,
        "group_index_stage": group_index_path.with_suffix(group_index_path.suffix + ".staging"),
        "train_index": train_index_path,
        "train_index_stage": train_index_path.with_suffix(train_index_path.suffix + ".staging"),
        "medoid_overlay": medoid_overlay_path,
        "medoid_overlay_stage": medoid_overlay_path.with_suffix(
            medoid_overlay_path.suffix + ".staging"
        ),
        "report": report_path,
        "report_stage": report_path.with_suffix(report_path.suffix + ".staging"),
        "commit": prototype_path.with_suffix(prototype_path.suffix + ".commit.json"),
    }


def embedding_manifest_bundle_paths(
    output_path: Path,
    report_path: Path | None,
) -> dict[str, Path]:
    paths = {
        "manifest": output_path,
        "manifest_stage": output_path.with_suffix(output_path.suffix + ".staging"),
        "commit": output_path.with_suffix(output_path.suffix + ".commit.json"),
    }
    if report_path is not None:
        paths["report"] = report_path
        paths["report_stage"] = report_path.with_suffix(report_path.suffix + ".staging")
    return paths


def _embedding_manifest_commit_layout(
    paths: Mapping[str, Path],
) -> list[dict[str, str]]:
    names = ["manifest"] + (["report"] if "report" in paths else [])
    return [
        {
            "name": name,
            "stage_path": str(paths[f"{name}_stage"].resolve()),
            "target_path": str(paths[name].resolve()),
        }
        for name in names
    ]


def _stable_file_measurement(
    path: Path,
) -> tuple[str, tuple[int, int, int, int, int]]:
    resolved = path.expanduser().resolve(strict=False)
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(resolved, flags)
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
    before_identity = tuple(
        int(getattr(before, field)) for field in FILE_IDENTITY_FIELDS
    )
    after_identity = tuple(
        int(getattr(after, field)) for field in FILE_IDENTITY_FIELDS
    )
    if before_identity != after_identity:
        raise RuntimeError(f"bundle artifact changed while hashing: {resolved}")
    live = os.stat(resolved, follow_symlinks=False)
    live_identity = tuple(int(getattr(live, field)) for field in FILE_IDENTITY_FIELDS)
    if not stat.S_ISREG(live.st_mode) or live_identity != after_identity:
        raise RuntimeError(f"bundle artifact path changed while hashing: {resolved}")
    return digest.hexdigest(), after_identity


def _assert_file_identity(
    path: Path,
    expected: tuple[int, int, int, int, int],
    *,
    context: str,
) -> None:
    try:
        observed = os.stat(path.expanduser().resolve(strict=False), follow_symlinks=False)
    except OSError as exc:
        raise RuntimeError(f"{context} disappeared after preflight: {path}") from exc
    identity = tuple(int(getattr(observed, field)) for field in FILE_IDENTITY_FIELDS)
    if not stat.S_ISREG(observed.st_mode) or identity != expected:
        raise RuntimeError(f"{context} changed after preflight: {path}")


def _preflight_bundle_commit(
    artifacts: Any,
    layout: Sequence[Mapping[str, str]],
    *,
    overwrite: bool,
    journal_path: Path,
    description: str,
) -> list[
    tuple[str, Path, Path, str, str, tuple[int, int, int, int, int] | None]
]:
    """Validate a whole journal before any target is changed."""

    if not isinstance(artifacts, list) or len(artifacts) != len(layout):
        raise ValueError(f"malformed {description} journal: {journal_path}")
    prepared: list[
        tuple[str, Path, Path, str, str, tuple[int, int, int, int, int] | None]
    ] = []
    for observed, expected in zip(artifacts, layout):
        if not isinstance(observed, dict):
            raise ValueError(f"malformed {description} journal: {journal_path}")
        if any(
            observed.get(field) != expected[field]
            for field in ("name", "stage_path", "target_path")
        ):
            raise ValueError(f"{description} commit path mismatch: {journal_path}")
        expected_sha256 = str(observed.get("sha256") or "")
        if len(expected_sha256) != 64 or any(
            character not in "0123456789abcdef" for character in expected_sha256
        ):
            raise ValueError(f"{description} journal has invalid SHA-256: {journal_path}")
        name = expected["name"]
        stage = Path(expected["stage_path"])
        target = Path(expected["target_path"])
        if stage.is_file():
            observed_sha256, identity = _stable_file_measurement(stage)
            if observed_sha256 != expected_sha256:
                raise ValueError(f"staged {description} artifact hash differs: {stage}")
            if target.exists() and not target.is_file():
                raise ValueError(f"{description} target is not a file: {target}")
            if overwrite:
                action = "replace"
            elif target.exists():
                target_sha256, _ = _stable_file_measurement(target)
                if target_sha256 != expected_sha256:
                    raise FileExistsError(
                        f"{description} output appeared during commit: {target}"
                    )
                action = "discard_stage"
            else:
                action = "link"
            prepared.append(
                (name, stage, target, expected_sha256, action, identity)
            )
            continue
        if os.path.lexists(stage):
            raise ValueError(f"{description} stage is not a file: {stage}")
        if not target.is_file():
            raise ValueError(
                f"{description} artifact exists at neither a valid stage nor target: {name}"
            )
        target_sha256, _ = _stable_file_measurement(target)
        if target_sha256 != expected_sha256:
            raise ValueError(
                f"{description} artifact exists at neither a valid stage nor target: {name}"
            )
        prepared.append((name, stage, target, expected_sha256, "complete", None))
    for name, stage, _, _, _, identity in prepared:
        if identity is not None:
            _assert_file_identity(stage, identity, context=f"staged {description} {name}")
    return prepared


def _commit_preflighted_bundle(
    prepared: Sequence[
        tuple[str, Path, Path, str, str, tuple[int, int, int, int, int] | None]
    ],
    *,
    description: str,
) -> None:
    for name, stage, target, expected_sha256, action, identity in prepared:
        if identity is not None:
            _assert_file_identity(
                stage,
                identity,
                context=f"staged {description} {name} before commit",
            )
        if action == "replace":
            os.replace(stage, target)
        elif action == "link":
            try:
                os.link(stage, target)
            except FileExistsError as exc:
                raise FileExistsError(
                    f"{description} output appeared during commit: {target}"
                ) from exc
            stage.unlink()
        elif action == "discard_stage":
            stage.unlink()
        elif action != "complete":
            raise AssertionError(f"unsupported commit action: {action}")
        if not target.is_file() or _stable_file_measurement(target)[0] != expected_sha256:
            raise RuntimeError(f"committed {description} {name} is missing or corrupt")
    for name, _, target, expected_sha256, _, _ in prepared:
        if not target.is_file() or _stable_file_measurement(target)[0] != expected_sha256:
            raise RuntimeError(f"committed {description} {name} is missing or corrupt")


def _finish_pending_embedding_manifest_bundle_commit_locked(
    paths: Mapping[str, Path],
) -> bool:
    journal_path = paths["commit"]
    if not journal_path.is_file():
        return False
    journal = json.loads(
        _stable_file_bytes(journal_path).decode("utf-8"),
        object_pairs_hook=_without_duplicate_json_keys,
    )
    if not isinstance(journal, dict):
        raise ValueError(f"embedding-manifest journal is not an object: {journal_path}")
    fingerprint = journal.pop("commit_fingerprint_sha256", None)
    if journal.get("schema_version") != EMBEDDING_MANIFEST_BUNDLE_COMMIT_SCHEMA:
        raise ValueError(f"unsupported embedding-manifest journal: {journal_path}")
    if fingerprint != canonical_sha256(journal):
        raise ValueError(f"corrupt embedding-manifest journal: {journal_path}")
    overwrite = journal.get("overwrite")
    if not isinstance(overwrite, bool):
        raise ValueError(f"embedding-manifest journal lacks overwrite policy: {journal_path}")
    layout = _embedding_manifest_commit_layout(paths)
    prepared = _preflight_bundle_commit(
        journal.get("artifacts"),
        layout,
        overwrite=overwrite,
        journal_path=journal_path,
        description="embedding-manifest",
    )
    _commit_preflighted_bundle(prepared, description="embedding-manifest")
    journal_path.unlink()
    return True


def finish_pending_embedding_manifest_bundle_commit(
    paths: Mapping[str, Path],
) -> bool:
    targets = [paths["manifest"]]
    if "report" in paths:
        targets.append(paths["report"])
    with _hold_bundle_locks(targets):
        return _finish_pending_embedding_manifest_bundle_commit_locked(paths)


def commit_embedding_manifest_bundle(
    paths: Mapping[str, Path],
    *,
    overwrite: bool,
) -> None:
    artifacts = [
        {
            **artifact,
            "sha256": sha256_file(Path(artifact["stage_path"])),
        }
        for artifact in _embedding_manifest_commit_layout(paths)
    ]
    journal: dict[str, Any] = {
        "schema_version": EMBEDDING_MANIFEST_BUNDLE_COMMIT_SCHEMA,
        "overwrite": overwrite,
        "artifacts": artifacts,
    }
    journal["commit_fingerprint_sha256"] = canonical_sha256(journal)
    write_json(paths["commit"], journal)
    _finish_pending_embedding_manifest_bundle_commit_locked(paths)


def _required_text(record: Mapping[str, Any], field: str) -> str:
    value = str(record.get(field) or "").strip()
    if not value:
        raise ValueError(f"record has no {field}: {record.get('image_id')!r}")
    return value


def _required_sha256(record: Mapping[str, Any], field: str) -> str:
    value = _required_text(record, field).lower()
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"record has invalid {field}: {record.get('image_id')!r}")
    return value


def _metadata_sha256(metadata: Mapping[str, Any], field: str) -> str:
    value = str(metadata.get(field) or "").strip().lower()
    if len(value) != 64 or any(character not in "0123456789abcdef" for character in value):
        raise ValueError(f"embedding metadata has invalid {field}")
    return value


def _prototype_commit_layout(paths: Mapping[str, Path]) -> list[dict[str, str]]:
    return [
        {
            "name": name,
            "stage_path": str(paths[f"{name}_stage"].resolve()),
            "target_path": str(paths[name].resolve()),
        }
        for name in (
            "prototype",
            "group_index",
            "train_index",
            "medoid_overlay",
            "metadata",
            "report",
        )
    ]


def _prototype_commit_artifacts(paths: Mapping[str, Path]) -> list[dict[str, str]]:
    return [
        {
            **artifact,
            "sha256": sha256_file(Path(artifact["stage_path"])),
        }
        for artifact in _prototype_commit_layout(paths)
    ]


def _finish_pending_prototype_bundle_commit_locked(paths: Mapping[str, Path]) -> bool:
    """Finish an interrupted prototype bundle commit without guessing paths."""

    journal_path = paths["commit"]
    if not journal_path.is_file():
        return False
    journal = json.loads(
        _stable_file_bytes(journal_path).decode("utf-8"),
        object_pairs_hook=_without_duplicate_json_keys,
    )
    if not isinstance(journal, dict):
        raise ValueError(f"prototype commit journal is not an object: {journal_path}")
    fingerprint = journal.pop("commit_fingerprint_sha256", None)
    if journal.get("schema_version") != PROTOTYPE_BUNDLE_COMMIT_SCHEMA:
        raise ValueError(f"unsupported prototype commit journal: {journal_path}")
    if fingerprint != canonical_sha256(journal):
        raise ValueError(f"corrupt prototype commit journal: {journal_path}")
    overwrite = journal.get("overwrite")
    if not isinstance(overwrite, bool):
        raise ValueError(f"prototype commit journal lacks overwrite policy: {journal_path}")
    prepared = _preflight_bundle_commit(
        journal.get("artifacts"),
        _prototype_commit_layout(paths),
        overwrite=overwrite,
        journal_path=journal_path,
        description="prototype",
    )
    _commit_preflighted_bundle(prepared, description="prototype")
    journal_path.unlink()
    return True


def finish_pending_prototype_bundle_commit(paths: Mapping[str, Path]) -> bool:
    targets = [
        paths[name]
        for name in (
            "prototype",
            "group_index",
            "train_index",
            "medoid_overlay",
            "metadata",
            "report",
        )
    ]
    with _hold_bundle_locks(targets):
        return _finish_pending_prototype_bundle_commit_locked(paths)


def commit_prototype_bundle(
    paths: Mapping[str, Path],
    *,
    overwrite: bool,
) -> None:
    artifacts = _prototype_commit_artifacts(paths)
    journal: dict[str, Any] = {
        "schema_version": PROTOTYPE_BUNDLE_COMMIT_SCHEMA,
        "overwrite": overwrite,
        "artifacts": artifacts,
    }
    journal["commit_fingerprint_sha256"] = canonical_sha256(journal)
    write_json(paths["commit"], journal)
    _finish_pending_prototype_bundle_commit_locked(paths)


def _fit_weight(record: Mapping[str, Any]) -> float:
    try:
        value = float(record.get("fit_weight", float("nan")))
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"record has invalid fit_weight: {record.get('image_id')!r}"
        ) from exc
    if not np.isfinite(value):
        raise ValueError(f"record has invalid fit_weight: {record.get('image_id')!r}")
    return value


def _resolved_path(path: Path) -> Path:
    return path.expanduser().resolve()


def _validate_distinct_paths(paths: Sequence[Path], description: str) -> None:
    resolved = [_resolved_path(path) for path in paths]
    if len(set(resolved)) != len(resolved):
        raise ValueError(f"{description} paths must be distinct")


def _validate_expected(
    observed: Mapping[str, int],
    expected: Mapping[str, int] | None,
    description: str,
) -> None:
    if expected is not None and dict(observed) != dict(expected):
        raise ValueError(
            f"{description} differs: expected={dict(expected)}, observed={dict(observed)}"
        )


def _group_records(
    records: Sequence[Mapping[str, Any]],
) -> dict[str, list[Mapping[str, Any]]]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for record in records:
        groups[_required_text(record, "semantic_group_id")].append(record)
    return groups


def _validate_group_invariants(
    groups: Mapping[str, Sequence[Mapping[str, Any]]],
) -> None:
    fodb_group_by_scene: dict[str, str] = {}
    for group_id, members in groups.items():
        datasets = {_required_text(member, "dataset_id") for member in members}
        splits = {_required_text(member, "split") for member in members}
        if len(datasets) != 1:
            raise ValueError(f"semantic group crosses datasets: {group_id}")
        if len(splits) != 1:
            raise ValueError(f"semantic group crosses splits: {group_id}")
        if next(iter(splits)) not in ALLOWED_SPLITS:
            raise ValueError(f"semantic group has unsupported split: {group_id}")
        dataset_id = next(iter(datasets))
        if dataset_id == "fodb":
            scene_ids = {_required_text(member, "scene_id") for member in members}
            if len(scene_ids) != 1:
                raise ValueError(f"FODB semantic group crosses scenes: {group_id}")
            scene_id = next(iter(scene_ids))
            prior_group = fodb_group_by_scene.setdefault(scene_id, group_id)
            if prior_group != group_id:
                raise ValueError(
                    f"FODB scene crosses semantic groups: {scene_id} "
                    f"({prior_group}, {group_id})"
                )
            device_ids = [
                _required_text(member, "camera_device_id") for member in members
            ]
            if len(set(device_ids)) != len(device_ids):
                raise ValueError(
                    f"FODB semantic group repeats a camera device: {group_id}"
                )
        weight_sum = sum(_fit_weight(member) for member in members)
        if not np.isfinite(weight_sum) or not np.isclose(weight_sum, 1.0, rtol=0, atol=1e-12):
            raise ValueError(
                f"semantic group fit_weight sum differs from one: {group_id} ({weight_sum})"
            )


def _validate_lineage_records(records: Sequence[Mapping[str, Any]]) -> None:
    for record in records:
        image_id = _required_text(record, "image_id")
        if record.get("schema_version") != "multisource_camera_lineage_v1":
            raise ValueError(f"unexpected lineage schema for {image_id}")
        _required_text(record, "image_path")
        _required_sha256(record, "proxy_sha256")
        dataset_id = _required_text(record, "dataset_id")
        if dataset_id not in ALLOWED_DATASETS:
            raise ValueError(f"unsupported dataset for {image_id}: {dataset_id}")
        _required_text(record, "semantic_group_id")
        split = _required_text(record, "split")
        if split not in ALLOWED_SPLITS:
            raise ValueError(f"unsupported split for {image_id}: {split}")
        eligibility = record.get("eligible_for_semantic_fit")
        if not isinstance(eligibility, bool):
            raise ValueError(f"record has non-boolean semantic-fit eligibility: {image_id}")
        weight = _fit_weight(record)
        if eligibility and weight <= 0:
            raise ValueError(f"eligible record has invalid fit_weight: {image_id}")
        if not eligibility and not np.isclose(weight, 0.0, rtol=0, atol=1e-12):
            raise ValueError(f"ineligible record has non-zero fit_weight: {image_id}")
    _validate_group_invariants(_group_records(records))


def _validate_embedding_manifest_records(
    records: Sequence[Mapping[str, Any]],
) -> None:
    for record in records:
        image_id = _required_text(record, "image_id")
        if record.get("schema_version") != EMBEDDING_INPUT_SCHEMA:
            raise ValueError(f"unexpected embedding manifest schema for {image_id}")
        _required_text(record, "image_path")
        _required_sha256(record, "proxy_sha256")
        dataset_id = _required_text(record, "dataset_id")
        if dataset_id not in ALLOWED_DATASETS:
            raise ValueError(f"unsupported dataset for {image_id}: {dataset_id}")
        _required_text(record, "semantic_group_id")
        split = _required_text(record, "split")
        if split not in ALLOWED_SPLITS:
            raise ValueError(f"unsupported split for {image_id}: {split}")
        if _fit_weight(record) <= 0:
            raise ValueError(f"embedding record has invalid fit_weight: {image_id}")
        _required_sha256(record, "lineage_manifest_sha256")
    _validate_group_invariants(_group_records(records))


def build_embedding_manifest(
    lineage_manifest_path: Path,
    output_path: Path,
    *,
    report_path: Path | None = None,
    expected_records_by_dataset: Mapping[str, int] | None = FULL_EMBEDDING_RECORDS,
    expected_groups_by_dataset: Mapping[str, int] | None = FULL_SEMANTIC_GROUPS,
    overwrite: bool = False,
) -> dict[str, Any]:
    lock_targets = [output_path]
    if report_path is not None:
        lock_targets.append(report_path)
    with _hold_bundle_locks(lock_targets):
        return _build_embedding_manifest_locked(
            lineage_manifest_path,
            output_path,
            report_path=report_path,
            expected_records_by_dataset=expected_records_by_dataset,
            expected_groups_by_dataset=expected_groups_by_dataset,
            overwrite=overwrite,
        )


def _build_embedding_manifest_locked(
    lineage_manifest_path: Path,
    output_path: Path,
    *,
    report_path: Path | None,
    expected_records_by_dataset: Mapping[str, int] | None,
    expected_groups_by_dataset: Mapping[str, int] | None,
    overwrite: bool,
) -> dict[str, Any]:
    bundle = embedding_manifest_bundle_paths(output_path, report_path)
    output_artifacts = [bundle["manifest"]]
    if "report" in bundle:
        output_artifacts.append(bundle["report"])
    staged_artifacts = [
        bundle["manifest_stage"],
        *([bundle["report_stage"]] if "report_stage" in bundle else []),
        bundle["commit"],
    ]
    atomic_temporaries = [
        path.with_suffix(path.suffix + ".tmp") for path in staged_artifacts
    ]
    working_artifacts = [*staged_artifacts, *atomic_temporaries]
    _validate_distinct_paths(
        [
            lineage_manifest_path,
            *output_artifacts,
            *working_artifacts,
        ],
        "embedding-manifest input/output",
    )
    _finish_pending_embedding_manifest_bundle_commit_locked(bundle)
    existing = [path for path in output_artifacts if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(
            "embedding-manifest output artifacts already exist: "
            + ", ".join(map(str, existing))
        )
    stale_working = [path for path in working_artifacts if path.exists()]
    if stale_working and not overwrite:
        raise FileExistsError(
            "embedding-manifest working artifacts already exist: "
            + ", ".join(map(str, stale_working))
        )
    for path in stale_working:
        path.unlink()
    lineage_payload = _stable_file_bytes(lineage_manifest_path)
    lineage_sha256 = hashlib.sha256(lineage_payload).hexdigest()
    lineage_records = _jsonl_from_bytes(lineage_payload, lineage_manifest_path)
    if not lineage_records:
        raise ValueError("joint lineage manifest is empty")
    image_ids = [_required_text(record, "image_id") for record in lineage_records]
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("joint lineage manifest contains duplicate image IDs")
    _validate_lineage_records(lineage_records)
    selected = [
        record for record in lineage_records if record.get("eligible_for_semantic_fit") is True
    ]
    selected.sort(key=embedding_order_key)
    counts = Counter(_required_text(record, "dataset_id") for record in selected)
    _validate_expected(counts, expected_records_by_dataset, "embedding record counts")
    groups = _group_records(selected)
    _validate_group_invariants(groups)
    group_counts = Counter(
        _required_text(members[0], "dataset_id") for members in groups.values()
    )
    _validate_expected(group_counts, expected_groups_by_dataset, "semantic group counts")
    output_records = [
        {
            "schema_version": EMBEDDING_INPUT_SCHEMA,
            "image_id": _required_text(record, "image_id"),
            "image_path": _required_text(record, "image_path"),
            "proxy_sha256": _required_sha256(record, "proxy_sha256"),
            "dataset_id": _required_text(record, "dataset_id"),
            "semantic_group_id": _required_text(record, "semantic_group_id"),
            "split": _required_text(record, "split"),
            "fit_weight": _fit_weight(record),
            "camera_device_id": record.get("camera_device_id"),
            "scene_id": record.get("scene_id"),
            "lineage_manifest_sha256": lineage_sha256,
        }
        for record in selected
    ]
    try:
        write_jsonl(bundle["manifest_stage"], output_records)
        output_sha256 = sha256_file(bundle["manifest_stage"])
        report = {
            "schema_version": "semantic_embedding_input_manifest_report_v1",
            "status": "complete",
            "lineage_manifest_path": str(lineage_manifest_path.resolve()),
            "lineage_manifest_sha256": lineage_sha256,
            "output_manifest_path": str(output_path.resolve()),
            "output_manifest_sha256": output_sha256,
            "records": len(output_records),
            "records_by_dataset": dict(sorted(counts.items())),
            "semantic_groups": len(groups),
            "semantic_groups_by_dataset": dict(sorted(group_counts.items())),
            "sort_policy": "sha256(namespace_nul_image_id)_then_image_id_lexical",
            "sort_namespace": EMBEDDING_ORDER_NAMESPACE,
            "dataset_balance_applied": False,
            "fit_weight_scope": "within_semantic_group_only",
        }
        if "report_stage" in bundle:
            write_json(bundle["report_stage"], report)
        current_lineage = _stable_file_bytes(lineage_manifest_path)
        if current_lineage != lineage_payload:
            raise RuntimeError("joint lineage changed before embedding-manifest commit")
        commit_embedding_manifest_bundle(bundle, overwrite=overwrite)
        return report
    except BaseException:
        if not bundle["commit"].exists():
            for path in working_artifacts:
                path.unlink(missing_ok=True)
        raise


def _expected_embedding_index(image_ids: Sequence[str]) -> list[dict[str, Any]]:
    return [
        {"embedding_index": index, "manifest_index": index, "image_id": image_id}
        for index, image_id in enumerate(image_ids)
    ]


def _validate_formal_contract_binding(
    *,
    contract_path: Path,
    contract_payload: bytes,
    contract_sha256: str,
    metadata: Mapping[str, Any],
    embedding_path: Path,
    manifest_path: Path,
    manifest_sha256: str,
    image_ids: Sequence[str],
    part_artifacts: Sequence[Mapping[str, Any]],
    expected_dimension: int,
) -> None:
    try:
        value = json.loads(
            contract_payload.decode("utf-8"),
            object_pairs_hook=_without_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise ValueError("embedding extraction contract is invalid") from exc
    contract = _exact_keys(
        value,
        {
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
        },
        "embedding extraction contract",
    )
    if (
        contract["schema_version"] != FORMAL_CONTRACT_SCHEMA
        or contract["contract_id"] != FORMAL_CONTRACT_ID
        or expected_dimension != FORMAL_EMBEDDING_DIMENSION
        or len(image_ids) != FORMAL_RECORD_COUNT
    ):
        raise ValueError("embedding extraction contract is not the formal contract")
    if (
        metadata.get("extraction_contract_id") != FORMAL_CONTRACT_ID
        or _sha256_value(
            metadata.get("extraction_contract_sha256"),
            "embedding extraction contract SHA-256",
        )
        != contract_sha256
        or _absolute_path(
            metadata.get("extraction_contract_path"),
            "embedding extraction contract path",
        )
        != contract_path
        or _sha256_value(
            metadata.get("merge_contract_sha256"), "embedding merge contract SHA-256"
        )
        != contract_sha256
        or _absolute_path(
            metadata.get("merge_contract_path"), "embedding merge contract path"
        )
        != contract_path
        or metadata.get("merge_contract_run_id") != "merged"
        or metadata.get("merge_contract_run_kind") != "formal_merged"
        or metadata.get("extraction_contract_run_kind") != "formal_shard"
    ):
        raise ValueError("merged embedding contract provenance differs")

    manifest = _exact_keys(
        contract["manifest"],
        {"path", "sha256", "record_count", "image_ids_sha256"},
        "contract manifest",
    )
    if (
        _absolute_path(manifest["path"], "contract manifest path") != manifest_path
        or _sha256_value(manifest["sha256"], "contract manifest SHA-256")
        != manifest_sha256
        or manifest["record_count"] != FORMAL_RECORD_COUNT
        or _sha256_value(manifest["image_ids_sha256"], "contract image-ID SHA-256")
        != canonical_sha256(list(image_ids))
    ):
        raise ValueError("embedding contract manifest binding differs")
    manifest_qa = _exact_keys(
        contract["manifest_qa"],
        {"path", "sha256", "schema_version", "status"},
        "contract manifest QA",
    )
    shard_plan = _exact_keys(
        contract["shard_plan"],
        {"path", "sha256", "schema_version", "shard_count", "shard_index_sha256"},
        "contract shard plan",
    )
    if (
        manifest_qa["schema_version"] != "semantic_embedding_input_manifest_report_v1"
        or manifest_qa["status"] != "complete"
        or shard_plan["schema_version"] != "qwen_embedding_shard_plan_v1"
        or shard_plan["shard_count"] != FORMAL_SHARD_COUNT
    ):
        raise ValueError("embedding contract QA/shard-plan summary differs")
    for section, description in (
        (manifest_qa, "manifest QA"),
        (shard_plan, "shard plan"),
    ):
        support_path = _absolute_path(section["path"], f"contract {description} path")
        support_payload = _stable_file_bytes(support_path)
        if hashlib.sha256(support_payload).hexdigest() != _sha256_value(
            section["sha256"], f"contract {description} SHA-256"
        ):
            raise ValueError(f"embedding contract {description} file differs")

    extractor = _exact_keys(
        contract["extractor"], {"path", "sha256"}, "contract extractor"
    )
    extractor_path = _absolute_path(extractor["path"], "contract extractor path")
    extractor_sha256 = _sha256_value(
        extractor["sha256"], "contract extractor SHA-256"
    )
    if (
        hashlib.sha256(_stable_file_bytes(extractor_path)).hexdigest() != extractor_sha256
        or metadata.get("extractor_sha256") != extractor_sha256
        or metadata.get("merger_sha256") != extractor_sha256
    ):
        raise ValueError("embedding contract extractor provenance differs")

    model = _exact_keys(
        contract["model"],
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
    _absolute_path(model["path"], "contract model path")
    model_bundle = model["bundle_manifest"]
    if (
        not isinstance(model_bundle, list)
        or not model_bundle
        or any(not isinstance(row, Mapping) for row in model_bundle)
    ):
        raise ValueError("contract model bundle is malformed")
    bundle_by_path: dict[str, str] = {}
    for row in model_bundle:
        _exact_keys(
            row,
            {"relative_path", "size_bytes", "sha256"},
            "contract model bundle row",
        )
        relative_path = str(row.get("relative_path") or "")
        digest = _sha256_value(row.get("sha256"), "contract model file SHA-256")
        size_bytes = row.get("size_bytes")
        if (
            not relative_path
            or relative_path in bundle_by_path
            or isinstance(size_bytes, bool)
            or not isinstance(size_bytes, int)
            or size_bytes < 0
        ):
            raise ValueError("contract model bundle is malformed")
        bundle_by_path[relative_path] = digest
    if list(bundle_by_path) != sorted(bundle_by_path):
        raise ValueError("contract model bundle is not canonical")
    if (
        _sha256_value(model["bundle_sha256"], "contract model bundle SHA-256")
        != canonical_sha256(model_bundle)
        or model["script_relative_path"] != "scripts/qwen3_vl_embedding.py"
        or model["weights_relative_path"] != "model.safetensors"
        or _sha256_value(model["script_sha256"], "contract model script SHA-256")
        != bundle_by_path.get("scripts/qwen3_vl_embedding.py")
        or _sha256_value(model["weights_sha256"], "contract model weights SHA-256")
        != bundle_by_path.get("model.safetensors")
        or metadata.get("model_path") != str(_absolute_path(model["path"], "model path"))
        or metadata.get("model_bundle_manifest") != model_bundle
        or metadata.get("model_bundle_sha256") != model["bundle_sha256"]
        or metadata.get("model_script_sha256") != model["script_sha256"]
        or metadata.get("model_weights_sha256") != model["weights_sha256"]
    ):
        raise ValueError("embedding contract model binding differs")

    instruction = _exact_keys(
        contract["instruction"], {"text", "utf8_sha256"}, "contract instruction"
    )
    if (
        instruction["text"] != FORMAL_INSTRUCTION
        or _sha256_value(instruction["utf8_sha256"], "contract instruction SHA-256")
        != hashlib.sha256(FORMAL_INSTRUCTION.encode("utf-8")).hexdigest()
        or metadata.get("instruction") != FORMAL_INSTRUCTION
    ):
        raise ValueError("embedding contract instruction differs")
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
    expected_inference = {
        "compute_dtype": "bfloat16",
        "storage_dtype": "float32",
        "attn_implementation": "sdpa",
        "batch_size": FORMAL_BATCH_SIZE,
        "batch_fallback_policy": FORMAL_BATCH_FALLBACK_POLICY,
        "normalized": True,
        "embedding_dimension": FORMAL_EMBEDDING_DIMENSION,
        "progress_chain_schema_version": FORMAL_PROGRESS_CHAIN_SCHEMA,
    }
    if inference != expected_inference or any(
        metadata.get(field) != expected
        for field, expected in {
            "dtype": inference["compute_dtype"],
            "storage_dtype": inference["storage_dtype"],
            "attn_implementation": inference["attn_implementation"],
            "batch_size": inference["batch_size"],
            "batch_fallback_policy": inference["batch_fallback_policy"],
            "normalized": inference["normalized"],
            "embedding_dimension": inference["embedding_dimension"],
            "progress_chain_schema_version": inference["progress_chain_schema_version"],
        }.items()
    ):
        raise ValueError("embedding contract inference binding differs")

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
    expected_geometry = {
        "policy": FORMAL_GEOMETRY_POLICY,
        "policy_version": FORMAL_GEOMETRY_POLICY_VERSION,
        "max_edge": 512,
        "max_pixels": 512 * 512,
        "target_size": [512, 512],
        "views_per_record": 3,
        "crop_positions": ["leading_square", "center_square", "trailing_square"],
        "view_aggregation": FORMAL_VIEW_AGGREGATION,
        "strict_image_preprocess_guard": FORMAL_PREPROCESS_GUARD,
        "decode_orientation": "exif_transpose",
        "color_mode": "RGB",
        "resize_resampling": "PIL.Image.Resampling.LANCZOS",
    }
    if geometry != expected_geometry or any(
        metadata.get(field) != expected
        for field, expected in {
            "geometry_policy": geometry["policy"],
            "geometry_policy_version": geometry["policy_version"],
            "max_edge": geometry["max_edge"],
            "max_pixels": geometry["max_pixels"],
            "geometry_target_size": geometry["target_size"],
            "geometry_views_per_record": geometry["views_per_record"],
            "view_aggregation": geometry["view_aggregation"],
            "strict_image_preprocess_guard": geometry["strict_image_preprocess_guard"],
        }.items()
    ):
        raise ValueError("embedding contract geometry binding differs")

    runtime = _exact_keys(
        contract["runtime"],
        {
            "python_executable",
            "software_environment",
            "software_environment_sha256",
            "software_environment_policy",
            "accelerator_compatibility",
            "accelerator_compatibility_sha256",
            "accelerator_compatibility_policy",
        },
        "contract runtime",
    )
    python_executable = _exact_keys(
        runtime["python_executable"],
        {"path", "resolved_path", "sha256"},
        "contract Python executable",
    )
    python_path = _absolute_path(
        python_executable["resolved_path"], "contract resolved Python path"
    )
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
        _absolute_path(python_executable["path"], "contract configured Python path")
        != python_path
        or hashlib.sha256(_stable_file_bytes(python_path)).hexdigest()
        != _sha256_value(python_executable["sha256"], "contract Python SHA-256")
        or any(not isinstance(item, str) or not item for item in software.values())
        or accelerator.get("backend") != "cuda"
        or accelerator.get("device_name") != "NVIDIA RTX A6000"
        or accelerator.get("compute_capability") != [8, 6]
        or not isinstance(accelerator.get("torch_cuda_version"), str)
        or not accelerator.get("torch_cuda_version")
        or isinstance(accelerator.get("cudnn_version"), bool)
        or not isinstance(accelerator.get("cudnn_version"), int)
        or accelerator.get("cudnn_version", 0) < 1
        or
        runtime["software_environment_policy"] != "exact_across_shards"
        or runtime["accelerator_compatibility_policy"]
        != "exact_class_across_shards_excluding_device_index"
        or _sha256_value(
            runtime["software_environment_sha256"], "contract software SHA-256"
        )
        != canonical_sha256(runtime["software_environment"])
        or _sha256_value(
            runtime["accelerator_compatibility_sha256"],
            "contract accelerator SHA-256",
        )
        != canonical_sha256(runtime["accelerator_compatibility"])
        or metadata.get("software_environment") != runtime["software_environment"]
        or metadata.get("software_environment_sha256")
        != runtime["software_environment_sha256"]
        or metadata.get("accelerator_compatibility")
        != runtime["accelerator_compatibility"]
        or metadata.get("accelerator_compatibility_sha256")
        != runtime["accelerator_compatibility_sha256"]
    ):
        raise ValueError("embedding contract runtime binding differs")

    outputs = _exact_keys(
        contract["outputs"],
        {"shard_root", "parts", "merged", "smoke"},
        "contract outputs",
    )
    _absolute_path(outputs["shard_root"], "contract shard root")
    parts = outputs["parts"]
    if (
        not isinstance(parts, list)
        or len(parts) != FORMAL_SHARD_COUNT
        or len(part_artifacts) != FORMAL_SHARD_COUNT
    ):
        raise ValueError("embedding contract lacks nine parts")
    shard_root = _absolute_path(outputs["shard_root"], "contract shard root")
    expected_start = 0
    contract_part_paths: list[str] = []
    for index, (part, artifact) in enumerate(zip(parts, part_artifacts)):
        part = _exact_keys(
            part,
            {
                "run_id",
                "shard_index",
                "start",
                "end",
                "record_count",
                "image_ids_sha256",
                "array_path",
                "metadata_path",
                "image_id_index_path",
            },
            f"contract part {index}",
        )
        expected_end = min(expected_start + FORMAL_SHARD_SIZE, FORMAL_RECORD_COUNT)
        array_path = _absolute_path(part["array_path"], "contract part array")
        expected_array_path = (
            shard_root
            / f"qwen3vl2b.part-{index:03d}-{expected_start:05d}-{expected_end:05d}.npy"
        ).resolve(strict=False)
        sidecars = embedding_store_paths(array_path)
        if (
            part["run_id"] != f"shard-{index:03d}"
            or part["shard_index"] != index
            or part["start"] != expected_start
            or part["end"] != expected_end
            or part["record_count"] != expected_end - expected_start
            or _sha256_value(part["image_ids_sha256"], "contract part image IDs")
            != canonical_sha256(list(image_ids[expected_start:expected_end]))
            or array_path != expected_array_path
            or _absolute_path(part["metadata_path"], "contract part metadata")
            != sidecars["metadata"].resolve()
            or _absolute_path(part["image_id_index_path"], "contract part index")
            != sidecars["index"].resolve()
            or artifact.get("path") != str(array_path)
            or artifact.get("shard_start") != expected_start
            or artifact.get("shard_end") != expected_end
            or artifact.get("metadata_path") != str(sidecars["metadata"].resolve())
            or artifact.get("image_id_index_path") != str(sidecars["index"].resolve())
        ):
            raise ValueError(f"embedding contract part {index} binding differs")
        contract_part_paths.append(str(array_path))
        expected_start = expected_end
    if metadata.get("parts") != contract_part_paths:
        raise ValueError("merged embedding part paths differ from the contract")
    merged = _exact_keys(
        outputs["merged"],
        {"run_id", "array_path", "metadata_path", "image_id_index_path"},
        "contract merged output",
    )
    embedding_paths = embedding_store_paths(embedding_path)
    if (
        merged["run_id"] != "merged"
        or _absolute_path(merged["array_path"], "contract merged array")
        != embedding_path.resolve()
        or _absolute_path(merged["metadata_path"], "contract merged metadata")
        != embedding_paths["metadata"].resolve()
        or _absolute_path(merged["image_id_index_path"], "contract merged index")
        != embedding_paths["index"].resolve()
    ):
        raise ValueError("merged embedding output differs from the contract")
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
    smoke_array = _absolute_path(smoke["array_path"], "contract smoke array")
    smoke_paths = embedding_store_paths(smoke_array)
    if (
        smoke["run_id"] != "smoke-000"
        or smoke["start"] != 0
        or smoke["end"] != 12
        or smoke["record_count"] != 12
        or _sha256_value(smoke["image_ids_sha256"], "contract smoke image IDs")
        != canonical_sha256(list(image_ids[:12]))
        or _absolute_path(smoke["metadata_path"], "contract smoke metadata")
        != smoke_paths["metadata"].resolve()
        or _absolute_path(smoke["image_id_index_path"], "contract smoke index")
        != smoke_paths["index"].resolve()
        or smoke["qualification_only"] is not True
        or smoke["merge_input"] is not False
    ):
        raise ValueError("embedding contract smoke output differs")


def _load_embedding_store(
    embedding_path: Path,
    manifest_path: Path,
    records: Sequence[Mapping[str, Any]],
    *,
    manifest_sha256: str,
    expected_dimension: int,
    allow_uncontracted_diagnostic: bool = False,
) -> tuple[np.ndarray, dict[str, Any], list[dict[str, Any]], dict[str, str]]:
    paths = embedding_store_paths(embedding_path)
    if (
        not embedding_path.is_file()
        or not paths["metadata"].is_file()
        or not paths["index"].is_file()
    ):
        raise FileNotFoundError("embedding array, metadata, or image-id index is missing")
    if paths["progress"].exists() or paths["partial"].exists():
        raise ValueError("embedding store retains partial/progress artifacts")
    if any(
        paths[name].exists()
        for name in ("commit", "metadata_staging", "index_staging")
    ):
        raise ValueError("embedding store retains pending commit/staging artifacts")
    if paths["errors"].exists():
        raise ValueError("embedding store retains an error-ledger artifact")
    metadata_payload = _stable_file_bytes(paths["metadata"])
    try:
        metadata = json.loads(metadata_payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("embedding metadata is not valid UTF-8 JSON") from exc
    if not isinstance(metadata, dict):
        raise ValueError("embedding metadata is not an object")
    if metadata.get("schema_version") != QWEN_STORE_SCHEMA:
        raise ValueError("embedding metadata has an unsupported schema")
    if metadata.get("store_kind") != "merged":
        raise ValueError("embedding metadata is not a merged embedding store")
    if metadata.get("source_store_kind") != "shard":
        raise ValueError("embedding metadata has an unsupported source store kind")
    formal_geometry = {
        "geometry_policy": FORMAL_GEOMETRY_POLICY,
        "geometry_policy_version": FORMAL_GEOMETRY_POLICY_VERSION,
        "geometry_target_size": [512, 512],
        "geometry_views_per_record": 3,
        "view_aggregation": FORMAL_VIEW_AGGREGATION,
        "strict_image_preprocess_guard": FORMAL_PREPROCESS_GUARD,
        "batch_size": FORMAL_BATCH_SIZE,
        "batch_fallback_policy": FORMAL_BATCH_FALLBACK_POLICY,
        "progress_chain_schema_version": FORMAL_PROGRESS_CHAIN_SCHEMA,
        "max_edge": 512,
        "max_pixels": 512 * 512,
    }
    for field, expected in formal_geometry.items():
        if metadata.get(field) != expected:
            raise ValueError(
                f"embedding metadata {field} is not the formal geometry policy: "
                f"{metadata.get(field)!r} != {expected!r}"
            )
    contract_sha256 = _metadata_sha256(metadata, "extraction_contract_sha256")
    if contract_sha256 == "0" * 64:
        raise ValueError("embedding metadata is not bound to a formal extraction contract")
    if metadata.get("extraction_contract_run_kind") != "formal_shard":
        raise ValueError("embedding metadata contract source kind is not formal_shard")
    contract_id = metadata.get("extraction_contract_id")
    if not isinstance(contract_id, str) or not contract_id.strip():
        raise ValueError("embedding metadata has no extraction contract ID")
    contract_path_value = metadata.get("extraction_contract_path")
    if not isinstance(contract_path_value, str) or not contract_path_value.strip():
        raise ValueError("embedding metadata has no extraction contract path")
    contract_path = Path(contract_path_value).expanduser().resolve(strict=False)
    if not contract_path.is_file():
        raise ValueError("embedding extraction contract file differs from metadata")
    contract_payload = _stable_file_bytes(contract_path)
    if hashlib.sha256(contract_payload).hexdigest() != contract_sha256:
        raise ValueError("embedding extraction contract file differs from metadata")
    for field in ("software_environment", "accelerator_compatibility"):
        value = metadata.get(field)
        if not isinstance(value, Mapping):
            raise ValueError(f"embedding metadata has no {field} mapping")
        if _metadata_sha256(metadata, f"{field}_sha256") != canonical_sha256(value):
            raise ValueError(f"embedding metadata has a stale {field} fingerprint")
    model_bundle = metadata.get("model_bundle_manifest")
    if not isinstance(model_bundle, list) or not model_bundle:
        raise ValueError("embedding metadata has no model bundle manifest")
    if _metadata_sha256(metadata, "model_bundle_sha256") != canonical_sha256(model_bundle):
        raise ValueError("embedding metadata has a stale model bundle fingerprint")
    bundle_by_path: dict[str, str] = {}
    for row in model_bundle:
        if not isinstance(row, Mapping):
            raise ValueError("embedding metadata has a malformed model bundle manifest")
        relative_path = str(row.get("relative_path") or "")
        digest = str(row.get("sha256") or "").lower()
        size = row.get("size_bytes")
        if (
            not relative_path
            or relative_path in bundle_by_path
            or len(digest) != 64
            or any(character not in "0123456789abcdef" for character in digest)
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
        ):
            raise ValueError("embedding metadata has a malformed model bundle manifest")
        bundle_by_path[relative_path] = digest
    if list(bundle_by_path) != sorted(bundle_by_path):
        raise ValueError("embedding metadata model bundle is not canonically ordered")
    if bundle_by_path.get("scripts/qwen3_vl_embedding.py") != _metadata_sha256(
        metadata, "model_script_sha256"
    ):
        raise ValueError("embedding metadata model script differs from its bundle")
    if bundle_by_path.get("model.safetensors") != _metadata_sha256(
        metadata, "model_weights_sha256"
    ):
        raise ValueError("embedding metadata model weights differ from its bundle")
    image_ids = [_required_text(record, "image_id") for record in records]
    expected_index = _expected_embedding_index(image_ids)
    index_payload = _stable_file_bytes(paths["index"])
    observed_index = _jsonl_from_bytes(index_payload, paths["index"])
    if observed_index != expected_index:
        raise ValueError("embedding image-id index differs from the manifest order")
    index_file_sha256 = hashlib.sha256(index_payload).hexdigest()
    expected_meta = {
        "manifest_path": str(manifest_path.resolve()),
        "manifest_sha256": manifest_sha256,
        "manifest_record_count": len(records),
        "record_count": len(records),
        "manifest_image_ids_sha256": canonical_sha256(image_ids),
        "image_id_index_sha256": canonical_sha256(expected_index),
        "embedding_dimension": expected_dimension,
        "storage_dtype": "float32",
        "normalized": True,
        "failed_record_count": 0,
    }
    for field, expected in expected_meta.items():
        observed = metadata.get(field)
        if observed != expected:
            raise ValueError(
                f"embedding metadata {field} differs: {observed!r} != {expected!r}"
            )
    if Path(str(metadata.get("image_id_index_path") or "")).expanduser().resolve() != paths[
        "index"
    ].resolve():
        raise ValueError("embedding metadata image-id index path differs")
    if _metadata_sha256(metadata, "image_id_index_file_sha256") != index_file_sha256:
        raise ValueError("embedding metadata image-id index file hash differs")
    part_artifacts = metadata.get("part_artifacts")
    if not isinstance(part_artifacts, list) or not part_artifacts:
        raise ValueError("embedding metadata has no ordered part provenance")
    if _metadata_sha256(metadata, "part_artifacts_sha256") != canonical_sha256(
        part_artifacts
    ):
        raise ValueError("embedding metadata has stale part provenance")
    if any(not isinstance(part, Mapping) for part in part_artifacts):
        raise ValueError("embedding metadata has malformed part provenance")
    if not allow_uncontracted_diagnostic:
        _validate_formal_contract_binding(
            contract_path=contract_path,
            contract_payload=contract_payload,
            contract_sha256=contract_sha256,
            metadata=metadata,
            embedding_path=embedding_path,
            manifest_path=manifest_path,
            manifest_sha256=manifest_sha256,
            image_ids=image_ids,
            part_artifacts=part_artifacts,
            expected_dimension=expected_dimension,
        )
    expected_start = 0
    for part in part_artifacts:
        if not isinstance(part, Mapping):
            raise ValueError("embedding metadata has malformed part provenance")
        try:
            start = int(part["shard_start"])
            end = int(part["shard_end"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("embedding metadata has malformed shard bounds") from exc
        for field in (
            "embedding_array_sha256",
            "metadata_file_sha256",
            "image_id_index_file_sha256",
            "extraction_fingerprint_sha256",
        ):
            _metadata_sha256(part, field)
        if start != expected_start or not start < end <= len(records):
            raise ValueError("embedding metadata part provenance is not contiguous")
        expected_start = end
    if expected_start != len(records):
        raise ValueError("embedding metadata parts do not cover the full manifest")
    embedding_payload = _stable_file_bytes(embedding_path)
    embedding_sha256 = hashlib.sha256(embedding_payload).hexdigest()
    values = np.load(io.BytesIO(embedding_payload), allow_pickle=False)
    if values.shape != (len(records), expected_dimension):
        raise ValueError(
            "embedding array shape differs: "
            f"{values.shape} != ({len(records)}, {expected_dimension})"
        )
    if values.dtype != np.float32:
        raise ValueError(f"embedding array dtype differs: {values.dtype} != float32")
    for start in range(0, len(records), 1024):
        chunk = np.asarray(values[start : start + 1024])
        if not np.isfinite(chunk).all():
            raise ValueError("embedding array contains non-finite values")
        norms = np.linalg.norm(chunk, axis=1)
        if not np.allclose(norms, 1.0, rtol=1e-4, atol=1e-5):
            raise ValueError("embedding array contains non-unit vectors")
    if _metadata_sha256(metadata, "embedding_array_sha256") != embedding_sha256:
        raise ValueError("embedding metadata array hash differs")
    if metadata.get("merge_fingerprint_schema_version") != QWEN_MERGE_FINGERPRINT_SCHEMA:
        raise ValueError("embedding metadata has an unsupported merge fingerprint")
    # The merge fingerprint binds the common *part* contract.  The merged
    # metadata therefore exposes its own kind as ``merged`` while preserving
    # the part kind as ``source_store_kind=shard`` for exact reconstruction.
    compatibility = {
        key: (
            metadata.get("source_store_kind")
            if key == "store_kind"
            else metadata.get(key)
        )
        for key in QWEN_COMPATIBILITY_KEYS
    }
    if any(value is None for value in compatibility.values()):
        raise ValueError("embedding metadata lacks merge compatibility fields")
    merge_payload = {
        "schema_version": QWEN_MERGE_FINGERPRINT_SCHEMA,
        "merger_sha256": _metadata_sha256(metadata, "merger_sha256"),
        "manifest_sha256": manifest_sha256,
        "manifest_image_ids_sha256": canonical_sha256(image_ids),
        "manifest_record_count": len(records),
        "compatibility": compatibility,
        "part_artifacts_sha256": metadata["part_artifacts_sha256"],
        "embedding_array_sha256": embedding_sha256,
        "image_id_index_file_sha256": index_file_sha256,
    }
    if _metadata_sha256(metadata, "merge_fingerprint_sha256") != canonical_sha256(
        merge_payload
    ):
        raise ValueError("embedding metadata has a stale merge fingerprint")
    hashes = {
        "embedding_sha256": embedding_sha256,
        "embedding_metadata_sha256": hashlib.sha256(metadata_payload).hexdigest(),
        "embedding_index_sha256": index_file_sha256,
        "embedding_manifest_sha256": manifest_sha256,
        "extraction_contract_sha256": contract_sha256,
    }
    return values, metadata, expected_index, hashes


def aggregate_group_prototypes(
    embedding_manifest_path: Path,
    embedding_path: Path,
    prototype_path: Path,
    group_index_path: Path,
    train_index_path: Path,
    medoid_overlay_path: Path,
    report_path: Path,
    *,
    expected_records_by_dataset: Mapping[str, int] | None = FULL_EMBEDDING_RECORDS,
    expected_groups_by_dataset: Mapping[str, int] | None = FULL_SEMANTIC_GROUPS,
    expected_fodb_group_sizes: Mapping[int, int] | None = FULL_FODB_GROUP_SIZES,
    expected_fodb_device_count: int | None = FULL_FODB_DEVICE_COUNT,
    expected_dimension: int = 2048,
    overwrite: bool = False,
    allow_uncontracted_diagnostic: bool = False,
) -> dict[str, Any]:
    lock_targets = (
        prototype_path,
        prototype_path.with_suffix(prototype_path.suffix + ".meta.json"),
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        report_path,
    )
    with _hold_bundle_locks([*lock_targets, embedding_manifest_path]):
        with _hold_qwen_bundle_locks([embedding_path]):
            return _aggregate_group_prototypes_locked(
                embedding_manifest_path,
                embedding_path,
                prototype_path,
                group_index_path,
                train_index_path,
                medoid_overlay_path,
                report_path,
                expected_records_by_dataset=expected_records_by_dataset,
                expected_groups_by_dataset=expected_groups_by_dataset,
                expected_fodb_group_sizes=expected_fodb_group_sizes,
                expected_fodb_device_count=expected_fodb_device_count,
                expected_dimension=expected_dimension,
                overwrite=overwrite,
                allow_uncontracted_diagnostic=allow_uncontracted_diagnostic,
            )


def _aggregate_group_prototypes_locked(
    embedding_manifest_path: Path,
    embedding_path: Path,
    prototype_path: Path,
    group_index_path: Path,
    train_index_path: Path,
    medoid_overlay_path: Path,
    report_path: Path,
    *,
    expected_records_by_dataset: Mapping[str, int] | None,
    expected_groups_by_dataset: Mapping[str, int] | None,
    expected_fodb_group_sizes: Mapping[int, int] | None,
    expected_fodb_device_count: int | None,
    expected_dimension: int,
    overwrite: bool,
    allow_uncontracted_diagnostic: bool,
) -> dict[str, Any]:
    if expected_dimension < 1:
        raise ValueError("expected embedding dimension must be positive")
    bundle = prototype_bundle_paths(
        prototype_path,
        group_index_path,
        train_index_path,
        medoid_overlay_path,
        report_path,
    )
    prototype_meta_path = bundle["metadata"]
    temporary = bundle["prototype_stage"]
    outputs = (
        bundle["prototype"],
        bundle["metadata"],
        bundle["group_index"],
        bundle["train_index"],
        bundle["medoid_overlay"],
        bundle["report"],
    )
    staged_outputs = (
        bundle["prototype_stage"],
        bundle["metadata_stage"],
        bundle["group_index_stage"],
        bundle["train_index_stage"],
        bundle["medoid_overlay_stage"],
        bundle["report_stage"],
        bundle["commit"],
    )
    atomic_write_temporaries = tuple(
        path.with_suffix(path.suffix + ".tmp")
        for path in staged_outputs
        if path != bundle["prototype_stage"]
    )
    working_outputs = (*staged_outputs, *atomic_write_temporaries)
    embedding_inputs = embedding_store_paths(embedding_path)
    _validate_distinct_paths(
        (
            embedding_manifest_path,
            embedding_path,
            *embedding_inputs.values(),
            *outputs,
            *working_outputs,
        ),
        "prototype input/output",
    )
    _finish_pending_prototype_bundle_commit_locked(bundle)
    existing = [path for path in outputs if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(
            "prototype output artifacts already exist: "
            + ", ".join(map(str, existing))
        )
    stale_working = [path for path in working_outputs if path.exists()]
    if stale_working and not overwrite:
        raise FileExistsError(
            "prototype working artifacts already exist: "
            + ", ".join(map(str, stale_working))
        )
    for path in stale_working:
        path.unlink()
    manifest_payload = _stable_file_bytes(embedding_manifest_path)
    manifest_sha256 = hashlib.sha256(manifest_payload).hexdigest()
    records = _jsonl_from_bytes(manifest_payload, embedding_manifest_path)
    if not records:
        raise ValueError("embedding manifest is empty")
    image_ids = [_required_text(record, "image_id") for record in records]
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("embedding manifest contains duplicate image IDs")
    _validate_embedding_manifest_records(records)
    canonical_records = sorted(records, key=embedding_order_key)
    if records != canonical_records:
        raise ValueError("embedding manifest is not in canonical order")
    lineage_hashes = {
        _required_sha256(record, "lineage_manifest_sha256") for record in records
    }
    if len(lineage_hashes) != 1:
        raise ValueError("embedding manifest mixes lineage fingerprints")
    lineage_manifest_sha256 = next(iter(lineage_hashes))
    record_counts = Counter(_required_text(record, "dataset_id") for record in records)
    _validate_expected(record_counts, expected_records_by_dataset, "embedding record counts")
    groups = _group_records(records)
    group_counts = Counter(
        _required_text(members[0], "dataset_id") for members in groups.values()
    )
    _validate_expected(group_counts, expected_groups_by_dataset, "semantic group counts")
    fodb_sizes = Counter(
        len(members)
        for members in groups.values()
        if _required_text(members[0], "dataset_id") == "fodb"
    )
    if (
        expected_fodb_group_sizes is not None
        and dict(fodb_sizes) != dict(expected_fodb_group_sizes)
    ):
        raise ValueError(
            "FODB scene-size distribution differs: "
            f"expected={dict(expected_fodb_group_sizes)}, observed={dict(fodb_sizes)}"
        )
    fodb_device_ids = {
        _required_text(member, "camera_device_id")
        for members in groups.values()
        if _required_text(members[0], "dataset_id") == "fodb"
        for member in members
    }
    if expected_fodb_device_count is not None:
        if (
            isinstance(expected_fodb_device_count, bool)
            or not isinstance(expected_fodb_device_count, int)
            or expected_fodb_device_count < 1
        ):
            raise ValueError("expected FODB device count must be a positive integer")
        if len(fodb_device_ids) != expected_fodb_device_count:
            raise ValueError(
                "FODB camera-device count differs: "
                f"expected={expected_fodb_device_count}, "
                f"observed={len(fodb_device_ids)}"
            )
    for group_id, members in groups.items():
        dataset_id = _required_text(members[0], "dataset_id")
        if dataset_id in {"raise", "fivek"} and len(members) != 1:
            raise ValueError(f"{dataset_id} semantic group is not singleton: {group_id}")
        if dataset_id == "fodb":
            expected_weight = 1.0 / len(members)
            if any(
                not np.isclose(float(member["fit_weight"]), expected_weight, rtol=0, atol=1e-12)
                for member in members
            ):
                raise ValueError(f"FODB fit weights are not 1/n_scene: {group_id}")
    values, qwen_metadata, _, input_hashes = _load_embedding_store(
        embedding_path,
        embedding_manifest_path,
        records,
        manifest_sha256=manifest_sha256,
        expected_dimension=expected_dimension,
        allow_uncontracted_diagnostic=allow_uncontracted_diagnostic,
    )
    record_index = {image_id: index for index, image_id in enumerate(image_ids)}
    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (
            _required_text(item[1][0], "dataset_id"),
            item[0],
        ),
    )
    for path in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
    temporary.unlink(missing_ok=True)
    prototype_store: np.memmap | None = None
    group_index_rows: list[dict[str, Any]] = []
    medoid_rows: list[dict[str, Any]] = []
    try:
        prototype_store = np.lib.format.open_memmap(
            temporary,
            mode="w+",
            dtype=np.float32,
            shape=(len(ordered_groups), expected_dimension),
        )
        for prototype_index, (group_id, members) in enumerate(ordered_groups):
            members = sorted(
                members, key=lambda record: _required_text(record, "image_id")
            )
            dataset_id = _required_text(members[0], "dataset_id")
            split = _required_text(members[0], "split")
            indices = [
                record_index[_required_text(member, "image_id")] for member in members
            ]
            member_values = np.asarray(values[indices], dtype=np.float32)
            if len(members) == 1:
                prototype = member_values[0].copy()
                method = "singleton_copy"
                similarities = np.asarray([1.0], dtype=np.float32)
            else:
                if dataset_id != "fodb":
                    raise ValueError(
                        f"only FODB groups may contain multiple views: {group_id}"
                    )
                mean = np.mean(member_values.astype(np.float64), axis=0)
                norm = float(np.linalg.norm(mean))
                if not np.isfinite(norm) or norm <= 1e-12:
                    raise ValueError(
                        f"semantic group has a zero/non-finite mean: {group_id}"
                    )
                prototype = (mean / norm).astype(np.float32)
                method = "l2_normalized_unweighted_view_mean"
                similarities = member_values @ prototype
            medoid_order = sorted(
                range(len(members)),
                key=lambda offset: (
                    -float(similarities[offset]),
                    _required_text(members[offset], "image_id"),
                ),
            )
            medoid_offset = medoid_order[0]
            medoid_id = _required_text(members[medoid_offset], "image_id")
            medoid_similarity = float(similarities[medoid_offset])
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
            prototype_store[prototype_index] = prototype
            group_index_rows.append(
                {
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
                }
            )
        train_rows = [row for row in group_index_rows if row["eligible_for_center_fit"]]
        selected_medoid_count = sum(row["is_generation_medoid"] for row in medoid_rows)
        if len(medoid_rows) != record_counts.get("fodb", 0):
            raise AssertionError("FODB medoid overlay does not cover every candidate view")
        if selected_medoid_count != group_counts.get("fodb", 0):
            raise AssertionError(
                "FODB medoid overlay does not select exactly one view per scene"
            )
        prototype_store.flush()
        del prototype_store
        prototype_store = None
        staged_prototypes = np.load(temporary, mmap_mode="r", allow_pickle=False)
        if (
            staged_prototypes.shape != (len(ordered_groups), expected_dimension)
            or staged_prototypes.dtype != np.float32
        ):
            raise AssertionError("written prototype array has the wrong shape or dtype")
        for start in range(0, len(ordered_groups), 1024):
            chunk = np.asarray(staged_prototypes[start : start + 1024])
            if not np.isfinite(chunk).all() or not np.allclose(
                np.linalg.norm(chunk, axis=1), 1.0, rtol=1e-5, atol=1e-6
            ):
                raise AssertionError("written prototypes are non-finite or non-unit")
        del staged_prototypes
        write_jsonl(bundle["group_index_stage"], group_index_rows)
        write_jsonl(bundle["train_index_stage"], train_rows)
        write_jsonl(bundle["medoid_overlay_stage"], medoid_rows)
        output_hashes = {
            "prototype_sha256": sha256_file(bundle["prototype_stage"]),
            "group_index_sha256": sha256_file(bundle["group_index_stage"]),
            "train_index_sha256": sha256_file(bundle["train_index_stage"]),
            "medoid_overlay_sha256": sha256_file(bundle["medoid_overlay_stage"]),
        }
        metadata = {
            "schema_version": PROTOTYPE_STORE_SCHEMA,
            "prototype_path": str(prototype_path.resolve()),
            "prototype_count": len(group_index_rows),
            "embedding_dimension": expected_dimension,
            "storage_dtype": "float32",
            "normalized": True,
            "group_index_path": str(group_index_path.resolve()),
            "group_index_canonical_sha256": canonical_sha256(group_index_rows),
            "train_index_path": str(train_index_path.resolve()),
            "medoid_overlay_path": str(medoid_overlay_path.resolve()),
            "embedding_manifest_path": str(embedding_manifest_path.resolve()),
            "lineage_manifest_sha256": lineage_manifest_sha256,
            "embedding_store_path": str(embedding_path.resolve()),
            **input_hashes,
            **output_hashes,
            "qwen_store_kind": qwen_metadata["store_kind"],
            "qwen_source_store_kind": qwen_metadata["source_store_kind"],
            "qwen_merge_fingerprint_sha256": qwen_metadata[
                "merge_fingerprint_sha256"
            ],
            "qwen_model_bundle_sha256": qwen_metadata["model_bundle_sha256"],
            "qwen_geometry_policy": qwen_metadata["geometry_policy"],
            "qwen_extraction_contract_id": qwen_metadata["extraction_contract_id"],
            "qwen_extraction_contract_path": qwen_metadata[
                "extraction_contract_path"
            ],
            "qwen_extraction_contract_sha256": qwen_metadata[
                "extraction_contract_sha256"
            ],
            "qwen_merge_contract_sha256": qwen_metadata.get(
                "merge_contract_sha256"
            ),
            "qwen_merge_contract_run_id": qwen_metadata.get(
                "merge_contract_run_id"
            ),
            "dataset_balance_applied": False,
            "center_fit_policy": {
                "required_split": "train",
                "input_index": str(train_index_path.resolve()),
                "prototype_index_field": "prototype_index",
                "prototype_index_space": "global_prototype_store",
                "prototype_weight": "one_per_semantic_group",
                "cluster_count_selected": False,
            },
        }
        write_json(bundle["metadata_stage"], metadata)
        report = {
            "schema_version": "semantic_group_prototype_report_v1",
            "status": "complete",
            "embedding_records": len(records),
            "embedding_records_by_dataset": dict(sorted(record_counts.items())),
            "semantic_groups": len(group_index_rows),
            "semantic_groups_by_dataset": dict(sorted(group_counts.items())),
            "fodb_scene_size_distribution": {
                str(size): count for size, count in sorted(fodb_sizes.items())
            },
            "fodb_camera_devices": len(fodb_device_ids),
            "fodb_medoid_candidates": len(medoid_rows),
            "fodb_medoids_selected": selected_medoid_count,
            "train_center_fit_prototypes": len(train_rows),
            "semantic_groups_crossing_splits": 0,
            "semantic_group_fit_weight_sum_errors": 0,
            "dataset_balance_applied": False,
            "cluster_count_selected": False,
            "prototype_metadata_path": str(prototype_meta_path.resolve()),
            "prototype_metadata_sha256": sha256_file(bundle["metadata_stage"]),
            **input_hashes,
            **output_hashes,
        }
        write_json(bundle["report_stage"], report)

        bound_inputs = {
            embedding_manifest_path: input_hashes["embedding_manifest_sha256"],
            embedding_path: input_hashes["embedding_sha256"],
            embedding_inputs["metadata"]: input_hashes[
                "embedding_metadata_sha256"
            ],
            embedding_inputs["index"]: input_hashes["embedding_index_sha256"],
            Path(str(qwen_metadata["extraction_contract_path"])): input_hashes[
                "extraction_contract_sha256"
            ],
        }
        for path, expected_sha256 in bound_inputs.items():
            if not path.is_file() or sha256_file(path) != expected_sha256:
                raise RuntimeError(f"prototype input changed before commit: {path}")
        if any(
            embedding_inputs[name].exists()
            for name in (
                "errors",
                "progress",
                "partial",
                "commit",
                "metadata_staging",
                "index_staging",
            )
        ):
            raise RuntimeError("embedding store gained working artifacts before commit")
        commit_prototype_bundle(bundle, overwrite=overwrite)
        return report
    except BaseException:
        if prototype_store is not None:
            del prototype_store
        if not bundle["commit"].exists():
            for path in working_outputs:
                path.unlink(missing_ok=True)
        raise

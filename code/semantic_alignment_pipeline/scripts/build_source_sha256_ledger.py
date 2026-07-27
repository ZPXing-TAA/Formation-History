#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Iterable


SCHEMA_VERSION = "source_sha256_ledger_v1"
CHUNK_BYTES = 4 * 1024 * 1024


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build a resumable source SHA-256 ledger from a camera/proxy manifest"
    )
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--progress-every", type=int, default=100)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_BYTES), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest_sha256(path: Path) -> str:
    return sha256_path(path)


def _source_path(record: dict[str, Any]) -> Path:
    value = record.get("source_image_path") or record.get("image_path")
    if not value:
        raise ValueError(f"record {record.get('image_id')!r} has no source path")
    return Path(str(value)).expanduser().resolve()


def source_identity(record: dict[str, Any]) -> dict[str, Any]:
    image_id = str(record.get("image_id") or "").strip()
    dataset = str(record.get("dataset") or "").strip()
    if not image_id or not dataset:
        raise ValueError("every source record must have non-empty image_id and dataset")
    path = _source_path(record)
    if not path.is_file():
        raise FileNotFoundError(f"source file is missing: {path}")
    stat = path.stat()
    expected_size = record.get("source_size_bytes")
    if expected_size is not None and int(expected_size) != stat.st_size:
        raise ValueError(
            f"source size is stale for {image_id}: expected {expected_size}, found {stat.st_size}"
        )
    return {
        "image_id": image_id,
        "dataset": dataset,
        "source_path": str(path),
        "relative_source_path": record.get("relative_source_path"),
        "source_format": str(
            record.get("source_format") or path.suffix.lstrip(".")
        ).upper(),
        "source_size_bytes": stat.st_size,
        "source_mtime_ns": stat.st_mtime_ns,
    }


def hash_identity(identity: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        **identity,
        "source_sha256": sha256_path(Path(identity["source_path"])),
    }


def _identity_matches(row: dict[str, Any], identity: dict[str, Any]) -> bool:
    return row.get("schema_version") == SCHEMA_VERSION and all(
        row.get(field) == identity.get(field)
        for field in (
            "image_id",
            "dataset",
            "source_path",
            "relative_source_path",
            "source_format",
            "source_size_bytes",
            "source_mtime_ns",
        )
    ) and isinstance(row.get("source_sha256"), str) and len(row["source_sha256"]) == 64


def _read_partial(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                # A killed append can leave only the final line incomplete.
                if any(remaining.strip() for remaining in handle):
                    raise ValueError(f"corrupt partial ledger at line {line_number}: {path}")
                break
    return rows


def _write_metadata(path: Path, value: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _append_rows(path: Path, rows: Iterable[dict[str, Any]]) -> int:
    count = 0
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    return count


def build_ledger(
    manifest: Path,
    output: Path,
    *,
    workers: int = 4,
    progress_every: int = 100,
) -> dict[str, Any]:
    if workers < 1:
        raise ValueError("workers must be positive")
    if progress_every < 1:
        raise ValueError("progress_every must be positive")
    records = read_jsonl(manifest)
    if not records:
        raise ValueError("manifest is empty")
    identities = [source_identity(record) for record in records]
    image_ids = [row["image_id"] for row in identities]
    if len(set(image_ids)) != len(image_ids):
        raise ValueError("manifest contains duplicate image IDs")

    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(output.suffix + ".partial")
    metadata_path = output.with_suffix(output.suffix + ".meta.json")
    source_manifest_hash = manifest_sha256(manifest)

    if output.is_file():
        existing = read_jsonl(output)
        if len(existing) == len(identities) and all(
            _identity_matches(row, identity)
            for row, identity in zip(existing, identities)
        ):
            return {
                "status": "already_complete",
                "records": len(existing),
                "output": str(output),
                "manifest_sha256": source_manifest_hash,
            }
        raise ValueError(f"existing ledger is incompatible: {output}")

    completed_rows = _read_partial(partial)
    if len(completed_rows) > len(identities):
        raise ValueError("partial ledger contains more rows than the manifest")
    for index, row in enumerate(completed_rows):
        if not _identity_matches(row, identities[index]):
            raise ValueError(f"partial ledger identity mismatch at record {index}")

    started = time.time()
    completed = len(completed_rows)
    with ThreadPoolExecutor(max_workers=workers) as executor:
        pending = executor.map(hash_identity, identities[completed:])
        buffer: list[dict[str, Any]] = []
        for row in pending:
            buffer.append(row)
            if len(buffer) >= progress_every:
                completed += _append_rows(partial, buffer)
                buffer.clear()
                print(
                    json.dumps(
                        {
                            "completed": completed,
                            "total": len(identities),
                            "elapsed_seconds": round(time.time() - started, 1),
                        },
                        sort_keys=True,
                    ),
                    flush=True,
                )
        if buffer:
            completed += _append_rows(partial, buffer)

    if completed != len(identities):
        raise RuntimeError(f"ledger stopped at {completed} of {len(identities)} records")
    os.replace(partial, output)
    ledger_hash = sha256_path(output)
    report = {
        "schema_version": SCHEMA_VERSION,
        "status": "complete",
        "records": completed,
        "manifest_path": str(manifest.resolve()),
        "manifest_sha256": source_manifest_hash,
        "output": str(output.resolve()),
        "ledger_sha256": ledger_hash,
        "workers": workers,
        "elapsed_seconds": time.time() - started,
    }
    _write_metadata(metadata_path, report)
    return report


def main() -> int:
    args = parse_args()
    report = build_ledger(
        args.manifest,
        args.output,
        workers=args.workers,
        progress_every=args.progress_every,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

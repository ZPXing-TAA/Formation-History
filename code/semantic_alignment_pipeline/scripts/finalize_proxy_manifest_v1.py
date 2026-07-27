#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
from typing import Any, Mapping


FINALIZED_SCHEMA = "finalized_proxy_manifest_v1"
QA_SCHEMA = "finalized_proxy_manifest_qa_v1"
LEDGER_SCHEMA = "source_sha256_ledger_v1"
DATASET_ALIASES = {
    "raise": "raise",
    "raise-all": "raise",
    "mit-adobe fivek": "fivek",
    "mit-adobe-fivek": "fivek",
    "fivek": "fivek",
    "fodb": "fodb",
}
CORE_OVERLAY_FIELDS = {
    "schema_version",
    "record_type",
    "candidate_modality",
    "image_id",
    "dataset",
    "dataset_id",
    "image_path",
    "source_image_path",
    "relative_source_path",
    "relative_proxy_path",
    "relative_sidecar_path",
    "portable_proxy_path",
    "portable_proxy_sidecar_path",
    "proxy_sidecar_path",
    "immutable_proxy_dataset_root",
    "proxy_id",
    "semantic_proxy",
    "width",
    "height",
    "source_width",
    "source_height",
    "source_catalog_width",
    "source_catalog_height",
    "source_rendered_width",
    "source_rendered_height",
    "source_format",
    "source_size_bytes",
    "source_mtime_ns",
    "source_branch",
    "source_provenance",
    "raw_input_used",
    "social_network_derivative",
    "scene_id",
    "content_group_id",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build or audit an immutable, content-bound finalized proxy manifest"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    for command in ("build", "audit"):
        sub = subparsers.add_parser(command)
        sub.add_argument("--dataset-id", choices=sorted(set(DATASET_ALIASES.values())), required=True)
        sub.add_argument("--legacy-dataset-root", type=Path, required=True)
        sub.add_argument("--source-ledger", type=Path, required=True)
        sub.add_argument("--converter-tool", type=Path, required=True)
        sub.add_argument("--metadata-overlay", type=Path)
        sub.add_argument("--output-manifest", type=Path, required=True)
        sub.add_argument("--report", type=Path, required=True)
    subparsers.choices["build"].add_argument("--overwrite", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _resolved_file(path: Path, description: str) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"{description} is missing: {resolved}")
    return resolved


def _dataset_id(value: Any) -> str:
    normalized = str(value or "").strip().lower()
    try:
        return DATASET_ALIASES[normalized]
    except KeyError as exc:
        raise ValueError(f"unsupported or missing dataset: {value!r}") from exc


def _valid_sha256(value: Any, description: str) -> str:
    normalized = str(value or "").strip().lower()
    if len(normalized) != 64 or any(character not in "0123456789abcdef" for character in normalized):
        raise ValueError(f"invalid {description}: {value!r}")
    return normalized


def _expected_proxy_id(dataset: str, image_id: str) -> str:
    return hashlib.sha256(f"{dataset}\0{image_id}".encode("utf-8")).hexdigest()[:32]


def _same_path(left: Any, right: Any) -> bool:
    return Path(str(left)).expanduser().resolve() == Path(str(right)).expanduser().resolve()


def _source_path(record: Mapping[str, Any]) -> Path:
    value = record.get("source_image_path")
    if not value:
        raise ValueError(f"legacy record {record.get('image_id')!r} has no source_image_path")
    return Path(str(value)).expanduser().resolve()


def _inspect_jpeg(path: Path) -> dict[str, Any]:
    from PIL import Image, JpegImagePlugin

    with Image.open(path) as image:
        if image.format != "JPEG" or image.mode != "RGB":
            raise ValueError(f"proxy is not an RGB JPEG: {path}")
        metadata_keys = sorted(
            key
            for key in ("exif", "icc_profile", "xmp", "comment")
            if image.info.get(key)
        )
        if image.getexif() or metadata_keys:
            raise ValueError(f"proxy retains metadata: {path}")
        sampling = JpegImagePlugin.get_sampling(image)
        if sampling != 0:
            raise ValueError(f"proxy is not JPEG 4:4:4: {path}")
        quantization = {
            str(key): [int(value) for value in values]
            for key, values in sorted((image.quantization or {}).items())
        }
        result = {
            "width": image.width,
            "height": image.height,
            "mode": image.mode,
            "jpeg_sampling_code": sampling,
            "jpeg_quantization_sha256": canonical_sha256(quantization),
            "metadata_keys": metadata_keys,
        }
        image.verify()
    result["output_size_bytes"] = path.stat().st_size
    result["output_sha256"] = sha256_path(path)
    return result


def _expected_resize(pre_resize_size: Any, policy: Mapping[str, Any]) -> list[int]:
    if not isinstance(pre_resize_size, list) or len(pre_resize_size) != 2:
        raise ValueError("semantic_proxy.pre_resize_size must contain two dimensions")
    width, height = (int(value) for value in pre_resize_size)
    if width < 1 or height < 1:
        raise ValueError("semantic_proxy.pre_resize_size contains non-positive dimensions")
    resize = policy.get("resize")
    if not isinstance(resize, Mapping):
        raise ValueError("proxy policy has no resize mapping")
    max_edge = int(resize["max_edge"])
    if not bool(resize.get("allow_upscale")) and max(width, height) <= max_edge:
        return [width, height]
    scale = max_edge / max(width, height)
    return [
        max(1, int(math.floor(width * scale + 0.5))),
        max(1, int(math.floor(height * scale + 0.5))),
    ]


def _load_policy(dataset_root: Path) -> tuple[Path, dict[str, Any], str, str]:
    policy_path = _resolved_file(dataset_root / "images" / "proxy_policy.json", "proxy policy")
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    stored_hash = _valid_sha256(policy.get("policy_sha256"), "policy SHA-256")
    unhashed = dict(policy)
    del unhashed["policy_sha256"]
    if canonical_sha256(unhashed) != stored_hash:
        raise ValueError("proxy policy self-hash does not match")
    return policy_path, policy, sha256_path(policy_path), stored_hash


def _load_ledger(
    ledger_path: Path,
    *,
    legacy_manifest_path: Path,
    legacy_manifest_sha256: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], str, str]:
    resolved = _resolved_file(ledger_path, "source SHA-256 ledger")
    rows = read_jsonl(resolved)
    if not rows:
        raise ValueError("source SHA-256 ledger is empty")
    metadata_path = _resolved_file(
        resolved.with_suffix(resolved.suffix + ".meta.json"), "source ledger metadata"
    )
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    ledger_sha256 = sha256_path(resolved)
    if metadata.get("schema_version") != LEDGER_SCHEMA or metadata.get("status") != "complete":
        raise ValueError("source ledger metadata is not a complete v1 ledger")
    if int(metadata.get("records", -1)) != len(rows):
        raise ValueError("source ledger metadata record count differs")
    if _valid_sha256(metadata.get("ledger_sha256"), "ledger metadata SHA-256") != ledger_sha256:
        raise ValueError("source ledger hash differs from its metadata")
    if not _same_path(metadata.get("output"), resolved):
        raise ValueError("source ledger metadata output path differs")
    if _valid_sha256(metadata.get("manifest_sha256"), "bound manifest SHA-256") != legacy_manifest_sha256:
        raise ValueError("source ledger is not bound to the legacy proxy manifest")
    if not _same_path(metadata.get("manifest_path"), legacy_manifest_path):
        raise ValueError("source ledger bound manifest path differs")
    return rows, metadata, ledger_sha256, sha256_path(metadata_path)


def _load_overlay(
    path: Path | None,
    *,
    image_ids: list[str],
    dataset_id: str,
) -> tuple[dict[str, dict[str, Any]], dict[str, int], str | None]:
    if path is None:
        return {}, {}, None
    resolved = _resolved_file(path, "metadata overlay")
    rows = read_jsonl(resolved)
    by_id: dict[str, dict[str, Any]] = {}
    field_coverage: Counter[str] = Counter()
    for index, row in enumerate(rows):
        image_id = str(row.get("image_id") or "").strip()
        if not image_id:
            raise ValueError(f"metadata overlay row {index} has no image_id")
        if image_id in by_id:
            raise ValueError(f"metadata overlay contains duplicate image_id: {image_id}")
        if row.get("dataset") is not None and _dataset_id(row["dataset"]) != dataset_id:
            raise ValueError(f"metadata overlay dataset differs for {image_id}")
        payload: dict[str, Any] = {}
        for field, value in row.items():
            if field in {"image_id", "dataset"}:
                continue
            lowered = field.lower()
            if (
                field in CORE_OVERLAY_FIELDS
                or lowered.endswith("sha256")
                or "_path" in lowered
                or lowered.endswith("_mtime_ns")
                or lowered.endswith("_size_bytes")
            ):
                raise ValueError(f"metadata overlay may not override core field {field!r}")
            payload[field] = value
            if value is not None and value != "":
                field_coverage[field] += 1
        by_id[image_id] = payload
    expected = set(image_ids)
    observed = set(by_id)
    if observed != expected:
        raise ValueError(
            "metadata overlay does not match legacy manifest one-to-one "
            f"(missing={len(expected - observed)}, extra={len(observed - expected)})"
        )
    return by_id, dict(sorted(field_coverage.items())), sha256_path(resolved)


def _catalog_dimension(record: Mapping[str, Any], name: str) -> Any:
    source_name = f"source_{name}"
    return record[source_name] if source_name in record else record.get(name)


def _validate_and_finalize(
    *,
    dataset_id: str,
    dataset_root: Path,
    legacy_records: list[dict[str, Any]],
    ledger_rows: list[dict[str, Any]],
    policy: dict[str, Any],
    provenance: dict[str, str],
    overlay_by_id: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if len(legacy_records) != len(ledger_rows):
        raise ValueError(
            f"legacy manifest/ledger length mismatch: {len(legacy_records)} != {len(ledger_rows)}"
        )
    images_root = dataset_root / "images"
    finalized: list[dict[str, Any]] = []
    seen_image_ids: set[str] = set()
    seen_proxy_ids: set[str] = set()
    referenced_jpegs: set[Path] = set()
    referenced_sidecars: set[Path] = set()
    coverage: Counter[str] = Counter()
    dataset_labels: Counter[str] = Counter()
    for index, (legacy, ledger) in enumerate(zip(legacy_records, ledger_rows, strict=True)):
        image_id = str(legacy.get("image_id") or "").strip()
        dataset = str(legacy.get("dataset") or "").strip()
        if not image_id or not dataset:
            raise ValueError(f"legacy manifest row {index} lacks image_id/dataset")
        if image_id in seen_image_ids:
            raise ValueError(f"legacy manifest contains duplicate image_id: {image_id}")
        seen_image_ids.add(image_id)
        if _dataset_id(dataset) != dataset_id:
            raise ValueError(f"legacy row {image_id} does not belong to {dataset_id}")
        dataset_labels[dataset] += 1

        if ledger.get("schema_version") != LEDGER_SCHEMA:
            raise ValueError(f"ledger row {index} has invalid schema")
        if ledger.get("image_id") != image_id or ledger.get("dataset") != dataset:
            raise ValueError(f"ledger row {index} identity/order differs from legacy manifest")
        source_path = _source_path(legacy)
        if not source_path.is_file():
            raise FileNotFoundError(f"source file is missing for {image_id}: {source_path}")
        if not _same_path(ledger.get("source_path"), source_path):
            raise ValueError(f"ledger source path differs for {image_id}")
        source_stat = source_path.stat()
        source_size = int(ledger.get("source_size_bytes", -1))
        source_mtime = int(ledger.get("source_mtime_ns", -1))
        if source_stat.st_size != source_size or source_stat.st_mtime_ns != source_mtime:
            raise ValueError(f"ledger source size/mtime is stale for {image_id}")
        if legacy.get("source_size_bytes") is not None and int(legacy["source_size_bytes"]) != source_size:
            raise ValueError(f"legacy source size differs for {image_id}")
        if legacy.get("source_mtime_ns") is not None and int(legacy["source_mtime_ns"]) != source_mtime:
            raise ValueError(f"legacy source mtime differs for {image_id}")
        source_format = str(legacy.get("source_format") or "").strip().upper()
        if source_format != str(ledger.get("source_format") or "").strip().upper():
            raise ValueError(f"ledger source format differs for {image_id}")
        if (
            legacy.get("relative_source_path") is not None
            and ledger.get("relative_source_path") != legacy.get("relative_source_path")
        ):
            raise ValueError(f"ledger relative source path differs for {image_id}")
        source_sha256 = _valid_sha256(ledger.get("source_sha256"), "source SHA-256")
        if sha256_path(source_path) != source_sha256:
            raise ValueError(f"source content hash differs from ledger for {image_id}")
        if legacy.get("source_sha256") is not None and legacy.get("source_sha256") != source_sha256:
            raise ValueError(f"legacy source SHA-256 differs for {image_id}")

        proxy_id = str(legacy.get("proxy_id") or "").strip()
        if not proxy_id or proxy_id in seen_proxy_ids:
            raise ValueError(f"legacy manifest has missing/duplicate proxy_id for {image_id}")
        seen_proxy_ids.add(proxy_id)
        if proxy_id != _expected_proxy_id(dataset, image_id):
            raise ValueError(f"proxy_id does not match dataset/image_id for {image_id}")
        proxy_path = (images_root / f"{proxy_id}.jpg").resolve()
        sidecar_path = (images_root / f"{proxy_id}.json").resolve()
        if not proxy_path.is_file() or not sidecar_path.is_file():
            raise FileNotFoundError(f"proxy/sidecar pair is missing for {image_id}")
        if not _same_path(legacy.get("image_path"), proxy_path):
            raise ValueError(f"legacy proxy path differs for {image_id}")
        if legacy.get("relative_proxy_path") is not None and Path(
            str(legacy["relative_proxy_path"])
        ) != Path(proxy_path.name):
            raise ValueError(f"legacy relative proxy path differs for {image_id}")
        if legacy.get("relative_sidecar_path") is not None and Path(
            str(legacy["relative_sidecar_path"])
        ) != Path(sidecar_path.name):
            raise ValueError(f"legacy relative sidecar path differs for {image_id}")

        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        if sidecar.get("proxy_id") != proxy_id:
            raise ValueError(f"sidecar proxy_id differs for {image_id}")
        if sidecar.get("policy") != policy:
            raise ValueError(f"sidecar policy differs for {image_id}")
        if sidecar.get("policy_sha256") != provenance["proxy_policy_sha256"]:
            raise ValueError(f"sidecar policy SHA-256 differs for {image_id}")
        semantic_proxy = legacy.get("semantic_proxy")
        if not isinstance(semantic_proxy, dict) or sidecar.get("semantic_proxy") != semantic_proxy:
            raise ValueError(f"manifest/sidecar semantic_proxy differs for {image_id}")
        if semantic_proxy.get("proxy_id") != proxy_id:
            raise ValueError(f"semantic_proxy proxy_id differs for {image_id}")
        if semantic_proxy.get("policy_id") != policy.get("policy_id"):
            raise ValueError(f"semantic_proxy policy_id differs for {image_id}")
        if semantic_proxy.get("policy_sha256") != provenance["proxy_policy_sha256"]:
            raise ValueError(f"semantic_proxy policy SHA-256 differs for {image_id}")
        source_identity = sidecar.get("source_identity")
        if not isinstance(source_identity, dict):
            raise ValueError(f"sidecar source_identity is missing for {image_id}")
        identity_expected = {
            "image_id": image_id,
            "dataset": dataset,
            "source_path": str(source_path),
            "source_format": source_format,
            "source_size_bytes": source_size,
            "source_mtime_ns": source_mtime,
        }
        for field, value in identity_expected.items():
            observed = source_identity.get(field)
            if field == "source_path":
                matches = _same_path(observed, value)
            elif field == "source_format":
                matches = str(observed or "").upper() == str(value).upper()
            else:
                matches = observed == value
            if not matches:
                raise ValueError(f"sidecar source_identity.{field} differs for {image_id}")
        if source_identity.get("source_sha256") not in (None, source_sha256):
            raise ValueError(f"sidecar source SHA-256 differs for {image_id}")

        jpeg_audit = _inspect_jpeg(proxy_path)
        for field, value in jpeg_audit.items():
            if semantic_proxy.get(field) != value:
                raise ValueError(f"semantic_proxy.{field} differs from JPEG for {image_id}")
        expected_size = _expected_resize(semantic_proxy.get("pre_resize_size"), policy)
        if expected_size != [jpeg_audit["width"], jpeg_audit["height"]]:
            raise ValueError(f"proxy resize policy differs for {image_id}")
        pre_resize = [int(value) for value in semantic_proxy["pre_resize_size"]]
        proxy_sha256 = jpeg_audit["output_sha256"]
        sidecar_sha256 = sha256_path(sidecar_path)
        portable_proxy_path = proxy_path.relative_to(dataset_root).as_posix()
        portable_sidecar_path = sidecar_path.relative_to(dataset_root).as_posix()
        overlay = overlay_by_id.get(image_id, {})
        row = {
            **legacy,
            **overlay,
            "schema_version": FINALIZED_SCHEMA,
            "dataset_id": dataset_id,
            "image_path": str(proxy_path),
            "proxy_sidecar_path": str(sidecar_path),
            "source_image_path": str(source_path),
            "proxy_id": proxy_id,
            "width": jpeg_audit["width"],
            "height": jpeg_audit["height"],
            "source_catalog_width": _catalog_dimension(legacy, "width"),
            "source_catalog_height": _catalog_dimension(legacy, "height"),
            "source_rendered_width": pre_resize[0],
            "source_rendered_height": pre_resize[1],
            "relative_proxy_path": portable_proxy_path,
            "relative_sidecar_path": portable_sidecar_path,
            "portable_proxy_path": portable_proxy_path,
            "portable_proxy_sidecar_path": portable_sidecar_path,
            "immutable_proxy_dataset_root": str(dataset_root),
            "source_size_bytes": source_size,
            "source_mtime_ns": source_mtime,
            "source_sha256": source_sha256,
            "proxy_sha256": proxy_sha256,
            "proxy_sidecar_sha256": sidecar_sha256,
            **provenance,
        }
        finalized.append(row)
        referenced_jpegs.add(proxy_path)
        referenced_sidecars.add(sidecar_path)
        coverage["source_sha256"] += 1
        coverage["proxy_sha256"] += 1
        coverage["proxy_sidecar_sha256"] += 1
        coverage["portable_proxy_path"] += 1
        coverage["source_rendered_dimensions"] += 1
        coverage["source_catalog_dimensions"] += int(
            row["source_catalog_width"] is not None and row["source_catalog_height"] is not None
        )
        coverage["camera_model"] += int(bool(str(row.get("camera_model") or "").strip()))
        coverage["camera_device_id"] += int(bool(str(row.get("camera_device_id") or "").strip()))

    actual_jpegs = {path.resolve() for path in images_root.glob("*.jpg")}
    actual_sidecars = {
        path.resolve() for path in images_root.glob("*.json") if path.name != "proxy_policy.json"
    }
    if actual_jpegs != referenced_jpegs or actual_sidecars != referenced_sidecars:
        raise ValueError(
            "legacy proxy filesystem coverage differs from manifest "
            f"(jpg_extra={len(actual_jpegs - referenced_jpegs)}, "
            f"jpg_missing={len(referenced_jpegs - actual_jpegs)}, "
            f"sidecar_extra={len(actual_sidecars - referenced_sidecars)}, "
            f"sidecar_missing={len(referenced_sidecars - actual_sidecars)})"
        )
    return finalized, {
        "records": len(finalized),
        "dataset_labels": dict(sorted(dataset_labels.items())),
        "coverage": dict(sorted(coverage.items())),
        "filesystem_jpegs": len(actual_jpegs),
        "filesystem_sidecars": len(actual_sidecars),
    }


def _inputs(
    *,
    dataset_id: str,
    legacy_dataset_root: Path,
    source_ledger: Path,
    converter_tool: Path,
    metadata_overlay: Path | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    dataset_root = legacy_dataset_root.expanduser().resolve()
    if not dataset_root.is_dir():
        raise FileNotFoundError(f"legacy proxy dataset root is missing: {dataset_root}")
    legacy_manifest = _resolved_file(dataset_root / "manifest.jsonl", "legacy proxy manifest")
    legacy_records = read_jsonl(legacy_manifest)
    if not legacy_records:
        raise ValueError("legacy proxy manifest is empty")
    legacy_sha256 = sha256_path(legacy_manifest)
    ledger_rows, _, ledger_sha256, ledger_metadata_sha256 = _load_ledger(
        source_ledger,
        legacy_manifest_path=legacy_manifest,
        legacy_manifest_sha256=legacy_sha256,
    )
    policy_path, policy, policy_file_sha256, policy_sha256 = _load_policy(dataset_root)
    converter = _resolved_file(converter_tool, "legacy converter tool")
    converter_sha256 = sha256_path(converter)
    policy_converter_sha256 = policy.get("converter_implementation_sha256")
    if policy_converter_sha256 is not None and _valid_sha256(
        policy_converter_sha256, "policy converter implementation SHA-256"
    ) != converter_sha256:
        raise ValueError("converter tool SHA-256 differs from the hash bound in proxy policy")
    image_ids = [str(record.get("image_id") or "").strip() for record in legacy_records]
    overlay, overlay_coverage, overlay_sha256 = _load_overlay(
        metadata_overlay, image_ids=image_ids, dataset_id=dataset_id
    )
    provenance = {
        "legacy_proxy_manifest_path": str(legacy_manifest),
        "legacy_proxy_manifest_sha256": legacy_sha256,
        "source_sha256_ledger_path": str(source_ledger.expanduser().resolve()),
        "source_sha256_ledger_sha256": ledger_sha256,
        "source_sha256_ledger_metadata_sha256": ledger_metadata_sha256,
        "proxy_policy_path": str(policy_path),
        "proxy_policy_file_sha256": policy_file_sha256,
        "proxy_policy_sha256": policy_sha256,
        "converter_tool_path": str(converter),
        "converter_tool_sha256": converter_sha256,
    }
    finalized, validation = _validate_and_finalize(
        dataset_id=dataset_id,
        dataset_root=dataset_root,
        legacy_records=legacy_records,
        ledger_rows=ledger_rows,
        policy=policy,
        provenance=provenance,
        overlay_by_id=overlay,
    )
    context = {
        "dataset_id": dataset_id,
        "dataset_root": dataset_root,
        "provenance": provenance,
        "metadata_overlay_path": (
            str(metadata_overlay.expanduser().resolve()) if metadata_overlay is not None else None
        ),
        "metadata_overlay_sha256": overlay_sha256,
        "metadata_overlay_records": len(overlay),
        "metadata_overlay_field_coverage": overlay_coverage,
        "validation": validation,
    }
    return finalized, context


def audit_finalized_manifest(
    *,
    dataset_id: str,
    legacy_dataset_root: Path,
    source_ledger: Path,
    converter_tool: Path,
    output_manifest: Path,
    report_path: Path,
    metadata_overlay: Path | None = None,
) -> dict[str, Any]:
    resolved_output = _resolved_file(output_manifest, "finalized proxy manifest")
    expected, context = _inputs(
        dataset_id=dataset_id,
        legacy_dataset_root=legacy_dataset_root,
        source_ledger=source_ledger,
        converter_tool=converter_tool,
        metadata_overlay=metadata_overlay,
    )
    observed = read_jsonl(resolved_output)
    if observed != expected:
        if len(observed) != len(expected):
            detail = f"record count {len(observed)} != {len(expected)}"
        else:
            mismatch = next(index for index, pair in enumerate(zip(observed, expected)) if pair[0] != pair[1])
            detail = f"first row mismatch at index {mismatch}"
        raise ValueError(f"finalized manifest differs from strictly reconstructed records: {detail}")
    manifest_sha256 = sha256_path(resolved_output)
    validation = context["validation"]
    report = {
        "schema_version": QA_SCHEMA,
        "status": "complete",
        "dataset_id": dataset_id,
        "immutable_proxy_dataset_root": str(context["dataset_root"]),
        "output_manifest": str(resolved_output),
        "output_manifest_sha256": manifest_sha256,
        **context["provenance"],
        "metadata_overlay_path": context["metadata_overlay_path"],
        "metadata_overlay_sha256": context["metadata_overlay_sha256"],
        "metadata_overlay_records": context["metadata_overlay_records"],
        "metadata_overlay_field_coverage": context["metadata_overlay_field_coverage"],
        **validation,
    }
    write_json(report_path, report)
    # Confirm that the serialized report did not race with manifest validation.
    if sha256_path(resolved_output) != manifest_sha256:
        raise RuntimeError("finalized manifest changed while writing QA report")
    return report


def build_finalized_manifest(
    *,
    dataset_id: str,
    legacy_dataset_root: Path,
    source_ledger: Path,
    converter_tool: Path,
    output_manifest: Path,
    report_path: Path,
    metadata_overlay: Path | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    if output_manifest.exists() and not overwrite:
        raise FileExistsError(f"finalized manifest already exists: {output_manifest}")
    expected, _ = _inputs(
        dataset_id=dataset_id,
        legacy_dataset_root=legacy_dataset_root,
        source_ledger=source_ledger,
        converter_tool=converter_tool,
        metadata_overlay=metadata_overlay,
    )
    write_jsonl(output_manifest, expected)
    try:
        return audit_finalized_manifest(
            dataset_id=dataset_id,
            legacy_dataset_root=legacy_dataset_root,
            source_ledger=source_ledger,
            converter_tool=converter_tool,
            output_manifest=output_manifest,
            report_path=report_path,
            metadata_overlay=metadata_overlay,
        )
    except Exception:
        # Never leave a manifest that has not passed the independent audit.
        output_manifest.unlink(missing_ok=True)
        raise


def main() -> int:
    args = parse_args()
    common = {
        "dataset_id": args.dataset_id,
        "legacy_dataset_root": args.legacy_dataset_root,
        "source_ledger": args.source_ledger,
        "converter_tool": args.converter_tool,
        "output_manifest": args.output_manifest,
        "report_path": args.report,
        "metadata_overlay": args.metadata_overlay,
    }
    if args.command == "build":
        report = build_finalized_manifest(**common, overwrite=args.overwrite)
    else:
        report = audit_finalized_manifest(**common)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

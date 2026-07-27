#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit a semantic JPEG proxy v2 dataset")
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--expected-records", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify-file-hashes", action="store_true")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def sha256_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_sha256(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _relative_path(value: Any, *, field: str) -> Path:
    path = Path(str(value))
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"{field} must be a safe relative path")
    return path


def _expected_resize(pre_resize_size: Any, policy: dict[str, Any]) -> list[int]:
    if not isinstance(pre_resize_size, list) or len(pre_resize_size) != 2:
        raise ValueError("semantic proxy has invalid pre_resize_size")
    width, height = (int(value) for value in pre_resize_size)
    if width < 1 or height < 1:
        raise ValueError("semantic proxy has non-positive pre-resize dimensions")
    resize = policy["resize"]
    max_edge = int(resize["max_edge"])
    if not bool(resize.get("allow_upscale")) and max(width, height) <= max_edge:
        return [width, height]
    scale = max_edge / max(width, height)
    return [
        max(1, int(math.floor(width * scale + 0.5))),
        max(1, int(math.floor(height * scale + 0.5))),
    ]


def _same_path(left: Any, right: Any) -> bool:
    return Path(str(left)).expanduser().resolve() == Path(str(right)).expanduser().resolve()


def _expected_proxy_id(record: dict[str, Any]) -> str:
    image_id = str(record.get("image_id") or "").strip()
    dataset = str(record.get("dataset") or "unspecified").strip()
    return hashlib.sha256(f"{dataset}\0{image_id}".encode("utf-8")).hexdigest()[:32]


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def main() -> int:
    from PIL import Image, JpegImagePlugin

    args = parse_args()
    manifest_path = args.dataset_root / "manifest.jsonl"
    errors_path = args.dataset_root / "errors.jsonl"
    image_root = args.dataset_root / "images"
    policy_path = image_root / "proxy_policy.json"
    records = read_jsonl(manifest_path)
    conversion_errors = read_jsonl(errors_path)
    policy = json.loads(policy_path.read_text(encoding="utf-8"))
    stored_policy_sha256 = str(policy["policy_sha256"])
    policy_without_hash = dict(policy)
    del policy_without_hash["policy_sha256"]
    errors: list[str] = []
    if canonical_sha256(policy_without_hash) != stored_policy_sha256:
        errors.append("proxy policy self-hash does not match")
    if len(records) != args.expected_records:
        errors.append(f"expected {args.expected_records} records but found {len(records)}")
    if conversion_errors:
        errors.append(f"conversion error manifest contains {len(conversion_errors)} rows")
    image_ids = [str(record["image_id"]) for record in records]
    proxy_ids = [str(record["proxy_id"]) for record in records]
    if len(set(image_ids)) != len(image_ids):
        errors.append("manifest contains duplicate image IDs")
    if len(set(proxy_ids)) != len(proxy_ids):
        errors.append("manifest contains duplicate proxy IDs")

    source_formats: Counter[str] = Counter()
    wb_policies: Counter[str] = Counter()
    quantization_hashes: Counter[str] = Counter()
    sampling_codes: Counter[int] = Counter()
    metadata_signatures: Counter[tuple[str, ...]] = Counter()
    dimensions: Counter[str] = Counter()
    output_bytes = 0
    verified_hashes = 0
    for index, record in enumerate(records):
        proxy = record["semantic_proxy"]
        source_formats[str(proxy["source_format"])] += 1
        decode = proxy.get("decode") or {}
        wb_policies[str(decode.get("wb_policy_applied") or "not_raw")] += 1
        sampling_codes[int(proxy["jpeg_sampling_code"])] += 1
        metadata_signatures[tuple(proxy.get("metadata_keys") or [])] += 1
        dimensions[f"{proxy['width']}x{proxy['height']}"] += 1
        if proxy.get("policy_sha256") != stored_policy_sha256:
            errors.append(f"record {index} has a different policy hash")
        try:
            expected_size = _expected_resize(proxy.get("pre_resize_size"), policy)
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"record {index} cannot validate resize policy: {exc}")
            expected_size = None
        if expected_size is not None and [int(proxy["width"]), int(proxy["height"])] != expected_size:
            errors.append(
                f"record {index} dimensions do not match resize policy: "
                f"expected {expected_size}, found {[proxy['width'], proxy['height']]}"
            )

        proxy_id = str(record["proxy_id"])
        if proxy.get("proxy_id") != proxy_id:
            errors.append(f"record {index} semantic proxy ID differs")
        if proxy_id != _expected_proxy_id(record):
            errors.append(f"record {index} proxy ID does not match dataset/image identity")
        legacy_proxy_path = Path(f"{proxy_id}.jpg")
        legacy_sidecar_path = Path(f"{proxy_id}.json")
        has_relative_paths = record.get("relative_proxy_path") is not None
        try:
            proxy_relpath = (
                _relative_path(record["relative_proxy_path"], field="relative_proxy_path")
                if has_relative_paths
                else legacy_proxy_path
            )
            sidecar_relpath = (
                _relative_path(record["relative_sidecar_path"], field="relative_sidecar_path")
                if record.get("relative_sidecar_path") is not None
                else legacy_sidecar_path
            )
        except ValueError as exc:
            errors.append(f"record {index} has invalid portable paths: {exc}")
            continue
        if proxy_relpath != legacy_proxy_path or sidecar_relpath != legacy_sidecar_path:
            errors.append(f"record {index} has non-canonical portable paths")
            continue
        image_path = image_root / proxy_relpath
        sidecar_path = image_root / sidecar_relpath
        manifest_image_path = Path(str(record["image_path"]))
        if has_relative_paths:
            # The relative path is authoritative after a dataset directory is
            # moved; the legacy absolute path must still identify the same file.
            if manifest_image_path.name != proxy_relpath.name:
                errors.append(f"record {index} image_path conflicts with relative_proxy_path")
        elif not _same_path(manifest_image_path, image_path):
            errors.append(f"record {index} has a non-canonical legacy image path")
            continue
        if not image_path.is_file() or not sidecar_path.is_file():
            errors.append(f"record {index} is missing its image or sidecar")
            continue
        output_bytes += image_path.stat().st_size
        if image_path.stat().st_size != int(proxy["output_size_bytes"]):
            errors.append(f"record {index} output size differs from manifest")
        if args.verify_file_hashes:
            if sha256_path(image_path) != proxy["output_sha256"]:
                errors.append(f"record {index} output hash differs from manifest")
            verified_hashes += 1
        with Image.open(image_path) as image:
            if image.format != "JPEG" or image.mode != "RGB":
                errors.append(f"record {index} is not RGB JPEG")
            if [image.width, image.height] != [proxy["width"], proxy["height"]]:
                errors.append(f"record {index} decoded dimensions differ from manifest")
            if JpegImagePlugin.get_sampling(image) != 0:
                errors.append(f"record {index} is not JPEG 4:4:4")
            quantization = {
                str(key): [int(value) for value in values]
                for key, values in sorted((image.quantization or {}).items())
            }
            actual_quantization_sha256 = canonical_sha256(quantization)
            quantization_hashes[actual_quantization_sha256] += 1
            if actual_quantization_sha256 != proxy.get("jpeg_quantization_sha256"):
                errors.append(f"record {index} JPEG quantization hash differs from manifest")
            metadata_keys = [
                key
                for key in ("exif", "icc_profile", "xmp", "comment")
                if image.info.get(key)
            ]
            if image.getexif() or metadata_keys:
                errors.append(f"record {index} retains metadata")
            image.verify()
        sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
        if sidecar.get("proxy_id") != record["proxy_id"]:
            errors.append(f"record {index} sidecar proxy ID differs")
        if sidecar.get("policy") != policy:
            errors.append(f"record {index} sidecar policy differs from policy file")
        if sidecar.get("policy_sha256") != stored_policy_sha256:
            errors.append(f"record {index} sidecar policy hash differs")
        if sidecar.get("semantic_proxy") != proxy:
            errors.append(f"record {index} semantic proxy differs from sidecar")

        source_identity = sidecar.get("source_identity")
        if not isinstance(source_identity, dict):
            errors.append(f"record {index} sidecar lacks source identity")
        else:
            if source_identity.get("image_id") != record.get("image_id"):
                errors.append(f"record {index} source identity image ID differs")
            if source_identity.get("dataset") != record.get("dataset"):
                errors.append(f"record {index} source identity dataset differs")
            if not _same_path(source_identity.get("source_path"), record.get("source_image_path")):
                errors.append(f"record {index} source identity path differs")
            if str(source_identity.get("source_format") or "").upper() != str(
                record.get("source_format") or ""
            ).upper():
                errors.append(f"record {index} source identity format differs")
            for field in ("source_size_bytes", "source_sha256"):
                if record.get(field) is not None and source_identity.get(field) != record.get(field):
                    errors.append(f"record {index} source identity {field} differs")
            source_path = Path(str(source_identity.get("source_path") or ""))
            if not source_path.is_file():
                errors.append(f"record {index} source identity path is missing")
            else:
                source_stat = source_path.stat()
                if source_stat.st_size != int(source_identity.get("source_size_bytes", -1)):
                    errors.append(f"record {index} source identity size is stale")
                if source_stat.st_mtime_ns != int(source_identity.get("source_mtime_ns", -1)):
                    errors.append(f"record {index} source identity mtime is stale")
                if args.verify_file_hashes and source_identity.get("source_sha256"):
                    if sha256_path(source_path) != source_identity["source_sha256"]:
                        errors.append(f"record {index} source hash differs from sidecar")

        if has_relative_paths:
            if sidecar.get("relative_proxy_path") != record.get("relative_proxy_path"):
                errors.append(f"record {index} sidecar proxy relative path differs")
            if sidecar.get("relative_sidecar_path") != record.get("relative_sidecar_path"):
                errors.append(f"record {index} sidecar relative path differs")
            if [record.get("width"), record.get("height")] != [proxy["width"], proxy["height"]]:
                errors.append(f"record {index} top-level proxy dimensions differ")
            if "source_width" not in record or "source_height" not in record:
                errors.append(f"record {index} lacks preserved source dimensions")
        if len(errors) >= 100:
            break

    actual_jpegs = len(list(image_root.glob("*.jpg")))
    actual_sidecars = len(list(image_root.glob("*.json"))) - 1
    if actual_jpegs != len(records) or actual_sidecars != len(records):
        errors.append(
            f"filesystem counts differ: JPEG={actual_jpegs}, sidecar={actual_sidecars}, "
            f"manifest={len(records)}"
        )
    if set(sampling_codes) != {0}:
        errors.append(f"unexpected JPEG sampling codes: {dict(sampling_codes)}")
    if set(metadata_signatures) != {()}:
        errors.append(f"unexpected metadata signatures: {dict(metadata_signatures)}")
    if len(quantization_hashes) != 1:
        errors.append(f"found {len(quantization_hashes)} JPEG quantization signatures")

    report = {
        "schema_version": "semantic_jpeg_proxy_audit_v2",
        "status": "failed" if errors else "complete",
        "dataset_root": str(args.dataset_root),
        "records": len(records),
        "conversion_errors": len(conversion_errors),
        "unique_image_ids": len(set(image_ids)),
        "unique_proxy_ids": len(set(proxy_ids)),
        "source_formats": dict(sorted(source_formats.items())),
        "white_balance_policies": dict(sorted(wb_policies.items())),
        "jpeg_quantization_signatures": len(quantization_hashes),
        "jpeg_sampling_codes": dict(sorted(sampling_codes.items())),
        "metadata_signatures": {"|".join(key) or "none": value for key, value in metadata_signatures.items()},
        "dimension_signature_count": len(dimensions),
        "output_bytes": output_bytes,
        "verified_file_hashes": verified_hashes,
        "manifest_sha256": sha256_path(manifest_path),
        "policy_file_sha256": sha256_path(policy_path),
        "policy_id": policy["policy_id"],
        "policy_sha256": stored_policy_sha256,
        "errors": errors,
    }
    write_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

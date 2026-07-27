from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from .artifacts import decoded_pixel_hash, sha256_file
from .prompt_routing import PROMPT_ROUTING_VERSION


REQUIRED_SIDECAR_FIELDS = {
    "schema_version", "sample_id", "root_source_ids", "source_branches", "split",
    "role_bucket", "execution_status", "sample_status", "generator_id",
    "prompt_family", "visual_domain", "seed_control_level", "seed_policy", "seed",
    "requested_resolution", "actual_resolution", "file_name", "relative_asset_path",
    "relative_sidecar_path", "relative_preview_path", "output_asset_hash",
    "decoded_pixel_hash", "perceptual_hash", "label_status", "initial_digital_event",
    "last_acquisition_event", "chain_events", "dense_masks", "qa_status",
    "rights_snapshot_ref", "redistribution_status",
}


def _load_sidecars(output_root: Path) -> list[tuple[Path, dict[str, Any]]]:
    base = output_root / "ai_generated_root"
    sidecars: list[tuple[Path, dict[str, Any]]] = []
    if not base.exists():
        return sidecars
    for path in sorted(base.rglob("*.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            sidecars.append((path, {"_parse_error": f"{type(exc).__name__}: {exc}"}))
            continue
        sidecars.append((path, record))
    return sidecars


def verify_outputs(output_root: Path) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    records = _load_sidecars(output_root)
    output_hashes: dict[str, list[str]] = defaultdict(list)
    pixel_hashes: dict[str, list[str]] = defaultdict(list)
    qa_counts: Counter[str] = Counter()
    generator_counts: Counter[str] = Counter()

    for sidecar_path, record in records:
        label = sidecar_path.relative_to(output_root).as_posix()
        if "_parse_error" in record:
            errors.append(f"{label}: {record['_parse_error']}")
            continue
        missing = sorted(REQUIRED_SIDECAR_FIELDS - set(record))
        if missing:
            errors.append(f"{label}: missing fields {missing}")
            continue
        if record["schema_version"] != "ai_generated_root_record_v1":
            errors.append(f"{label}: invalid schema_version")
        if record["source_branches"] is not None:
            errors.append(f"{label}: source_branches must be null")
        if record["root_source_ids"] != [f"root_{record['sample_id']}"]:
            errors.append(f"{label}: root_source_ids mismatch")
        if record.get("parent_asset_hashes") != []:
            errors.append(f"{label}: parent_asset_hashes must be []")
        if record["chain_events"] != []:
            errors.append(f"{label}: chain_events must be []")
        if record["initial_digital_event"] != "model_to_digital_ai_generation":
            errors.append(f"{label}: invalid initial_digital_event")
        if record["last_acquisition_event"] != "none":
            errors.append(f"{label}: invalid last_acquisition_event")
        if record.get("prompt_routing_version") == PROMPT_ROUTING_VERSION:
            routing_required = {
                "canonical_prompt_text", "canonical_negative_prompt_text",
                "prompt_route_catalog_id", "prompt_routing_profile", "prompt_route_hash",
                "effective_prompt_text", "effective_prompt_2", "effective_prompt_3",
                "effective_negative_prompt_text", "effective_negative_prompt_2",
                "effective_negative_prompt_3",
            }
            routing_missing = sorted(routing_required - set(record))
            if routing_missing:
                errors.append(f"{label}: missing prompt routing fields {routing_missing}")
            if record.get("canonical_prompt_text") != record.get("prompt_text"):
                errors.append(f"{label}: canonical_prompt_text differs from prompt_text")
            if not str(record.get("prompt_route_hash", "")).startswith("sha256:"):
                errors.append(f"{label}: invalid prompt_route_hash")
            if not record.get("effective_prompt_text"):
                errors.append(f"{label}: empty effective_prompt_text")

        asset = output_root / record["relative_asset_path"]
        preview = output_root / record["relative_preview_path"]
        expected_sidecar = output_root / record["relative_sidecar_path"]
        if expected_sidecar.resolve() != sidecar_path.resolve():
            errors.append(f"{label}: relative_sidecar_path does not resolve to this file")
        if not asset.is_file():
            errors.append(f"{label}: missing asset {record['relative_asset_path']}")
            continue
        if not preview.is_file():
            errors.append(f"{label}: missing preview {record['relative_preview_path']}")
        else:
            try:
                with Image.open(preview) as preview_image:
                    preview_image.verify()
                with Image.open(preview) as preview_image:
                    if preview_image.format != "JPEG":
                        errors.append(
                            f"{label}: expected JPEG preview, found {preview_image.format}"
                        )
                    if max(preview_image.size) > 512:
                        errors.append(
                            f"{label}: preview exceeds 512 px maximum dimension "
                            f"({preview_image.width}x{preview_image.height})"
                        )
            except Exception as exc:
                errors.append(
                    f"{label}: invalid preview {record['relative_preview_path']} "
                    f"({type(exc).__name__}: {exc})"
                )
        actual_file_hash = sha256_file(asset)
        if actual_file_hash != record["output_asset_hash"]:
            errors.append(f"{label}: output_asset_hash mismatch")
        actual_pixel_hash, _ = decoded_pixel_hash(asset)
        if actual_pixel_hash != record["decoded_pixel_hash"]:
            errors.append(f"{label}: decoded_pixel_hash mismatch")
        with Image.open(asset) as image:
            if list(image.size) != record["actual_resolution"]:
                errors.append(f"{label}: actual_resolution mismatch")
            if image.format != "PNG":
                errors.append(f"{label}: expected PNG, found {image.format}")

        output_hashes[record["output_asset_hash"]].append(record["sample_id"])
        pixel_hashes[record["decoded_pixel_hash"]].append(record["sample_id"])
        qa_counts[record["qa_status"]] += 1
        generator_counts[record["generator_id"]] += 1
        if record["qa_status"] == "pass" and not record.get("visual_qc_pass"):
            errors.append(f"{label}: qa_status=pass but visual_qc_pass is false")
        if record["qa_status"] != "pass":
            warnings.append(f"{label}: awaiting or failed QA ({record['qa_status']})")

    duplicate_file_groups = [ids for ids in output_hashes.values() if len(ids) > 1]
    duplicate_pixel_groups = [ids for ids in pixel_hashes.values() if len(ids) > 1]
    for ids in duplicate_file_groups:
        errors.append(f"duplicate output bytes: {ids}")
    for ids in duplicate_pixel_groups:
        errors.append(f"duplicate decoded pixels: {ids}")

    return {
        "schema_version": "ai_root_verification_report_v1",
        "output_root": str(output_root),
        "sidecars_checked": len(records),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "counts_by_generator": dict(sorted(generator_counts.items())),
        "counts_by_qa_status": dict(sorted(qa_counts.items())),
        "duplicate_file_groups": duplicate_file_groups,
        "duplicate_pixel_groups": duplicate_pixel_groups,
    }


def export_manifest(output_root: Path, destination: Path) -> int:
    records = [record for _, record in _load_sidecars(output_root) if "_parse_error" not in record]
    records.sort(key=lambda record: record["sample_id"])
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(f".{destination.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, destination)
    return len(records)

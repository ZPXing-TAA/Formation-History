from __future__ import annotations

import csv
import json
import re
import sqlite3
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlparse

from .io import read_jsonl, write_jsonl


DEFAULT_PHOTOGRAPHIC_STYLES = frozenset({"photographic"})
_DIMENSION_PATTERN = re.compile(r"(\d+)\s*x\s*(\d+)", re.IGNORECASE)
FODB_PROVENANCE_BRANCHES = (
    "orig",
    "facebook",
    "instagram",
    "telegram",
    "twitter",
    "whatsapp",
)
_FODB_DEVICE_PATTERN = re.compile(r"^(D\d{2})_([^_]+)_(.+)_(\d+)$", re.IGNORECASE)
_FODB_IMAGE_PATTERN = re.compile(
    r"^(D\d{2})_img_([a-z]+)_(\d{4})\.jpe?g$",
    re.IGNORECASE,
)
_FIVEK_DNG_PATTERN = re.compile(r"^(a\d{4})-(.+)\.dng$", re.IGNORECASE)


def normalize_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return sorted({part.strip().lower() for part in value.split(";") if part.strip()})


def _dimensions(value: str | None) -> tuple[int | None, int | None]:
    match = _DIMENSION_PATTERN.search(value or "")
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))


def _limit(records: Iterable[dict[str, Any]], max_records: int | None) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for record in records:
        if max_records is not None and len(result) >= max_records:
            break
        result.append(record)
    return result


def _text_metadata(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    normalized = str(value).replace("\x00", "").strip()
    return normalized or None


def _camera_model_label(
    camera_make: str | None,
    camera_model_name: str | None,
) -> str | None:
    """Combine make/model metadata without repeating an existing make prefix."""
    if not camera_make:
        return camera_model_name
    if not camera_model_name:
        return camera_make
    if camera_model_name.casefold().startswith(camera_make.casefold()):
        return camera_model_name
    return f"{camera_make} {camera_model_name}"


def _fivek_camera_metadata(image_path: Path) -> dict[str, Any]:
    """Read DNG identity without exposing a camera serial or trusting preview dimensions."""
    camera_make: str | None = None
    camera_model_name: str | None = None
    dng_unique_camera_model: str | None = None
    serial_present = False
    rawpy_visible_width: int | None = None
    rawpy_visible_height: int | None = None
    rawpy_version: str | None = None
    metadata_errors: list[str] = []

    try:
        from PIL import Image

        with Image.open(image_path) as source:
            exif = source.getexif()
            camera_make = _text_metadata(exif.get(271))
            camera_model_name = _text_metadata(exif.get(272))
            dng_unique_camera_model = _text_metadata(exif.get(50708))
            # DNG CameraSerialNumber is TIFF tag 50735; EXIF BodySerialNumber
            # (42033) is a secondary source used by some cameras.
            serial_present = bool(
                _text_metadata(exif.get(50735)) or _text_metadata(exif.get(42033))
            )
    except Exception as exc:
        metadata_errors.append(f"Pillow:{type(exc).__name__}")

    try:
        import rawpy

        rawpy_version = _text_metadata(getattr(rawpy, "__version__", None))
        with rawpy.imread(str(image_path)) as raw:
            sizes = raw.sizes
            # These are observations from the installed rawpy/libraw runtime.
            # They are neither stable across decoder versions nor the frozen
            # dimensions of a JPEG produced by a particular render recipe.
            rawpy_visible_width = int(sizes.width)
            rawpy_visible_height = int(sizes.height)
            raw_width = int(sizes.raw_width)
            raw_height = int(sizes.raw_height)
    except Exception as exc:
        metadata_errors.append(f"rawpy:{type(exc).__name__}")
        raw_width = None
        raw_height = None

    camera_model = _camera_model_label(camera_make, camera_model_name)
    return {
        "camera_make": camera_make,
        "camera_model_name": camera_model_name,
        "camera_model": camera_model,
        "dng_unique_camera_model": dng_unique_camera_model,
        # Device identifiers require a deployment-owned HMAC key. The generic
        # canonical builder must never persist a raw or unsalted camera serial.
        "camera_serial_present": serial_present,
        "camera_device_id": None,
        # Generic source manifests do not define frozen rendered dimensions.
        # Keep the common keys unset for compatibility and expose the current
        # decoder observation only under explicitly rawpy-scoped names.
        "width": None,
        "height": None,
        "rawpy_visible_width": rawpy_visible_width,
        "rawpy_visible_height": rawpy_visible_height,
        "rawpy_version": rawpy_version,
        "raw_storage_width": raw_width,
        "raw_storage_height": raw_height,
        "metadata_errors": metadata_errors,
    }


def _build_raise_source_manifest(
    csv_path: Path,
    image_root: Path,
    output_path: Path,
    *,
    source_column: str,
    source_format: str,
    raw_input_used: bool,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    missing: list[str] = []
    resolved_root = image_root.resolve()
    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"File", source_column, "Device", "Keywords"}
        absent = required.difference(reader.fieldnames or [])
        if absent:
            raise ValueError(f"RAISE CSV is missing columns: {sorted(absent)}")
        for row in reader:
            url_name = Path(urlparse(row[source_column]).path).name
            fallback_extension = "TIF" if source_format == "TIFF" else source_format
            filename = url_name or f"{row['File']}.{fallback_extension}"
            image_path = (image_root / filename).resolve()
            exists = image_path.is_file()
            if not exists:
                missing.append(str(image_path))
            width, height = _dimensions(row.get("Image Size"))
            records.append(
                {
                    "record_type": "camera_image",
                    "candidate_modality": "image",
                    "image_id": f"raise:{row['File']}",
                    "dataset": "RAISE",
                    "image_path": str(image_path),
                    "relative_source_path": image_path.relative_to(resolved_root).as_posix(),
                    "source_format": source_format,
                    "source_branch": source_format,
                    "source_provenance": "camera_raw" if raw_input_used else "camera_rendered",
                    "social_network_derivative": False,
                    "raw_input_used": raw_input_used,
                    "camera_model": row.get("Device", "").strip(),
                    "camera_device_id": None,
                    "scene_id": None,
                    "content_group_id": f"raise:{row['File']}",
                    "lens": row.get("Lens", "").strip(),
                    "width": width,
                    "height": height,
                    "native_tags": normalize_tags(row.get("Keywords")),
                    "date_created": row.get("Date Created", "").strip(),
                    "date_shot": row.get("Date Shot", "").strip(),
                    "iso": row.get("ISO Sensitivity", "").strip(),
                    "aperture": row.get("Aperture", "").strip(),
                    "shutter_speed": row.get("Shutter Speed", "").strip(),
                    "color_space": row.get("Color Space", "").strip(),
                    "source_size_bytes": image_path.stat().st_size if exists else None,
                }
            )
    records = _limit(records, max_records)
    limited_paths = {record["image_path"] for record in records}
    missing = [path for path in missing if path in limited_paths]
    if require_files and missing:
        preview = ", ".join(missing[:3])
        raise FileNotFoundError(f"{len(missing)} RAISE TIFF files are missing; first: {preview}")
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "missing_files": len(missing),
        "output": str(output_path),
        "source_format": source_format,
        "raw_input_used": raw_input_used,
    }


def build_raise_manifest(
    csv_path: Path,
    tiff_root: Path,
    output_path: Path,
    *,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    return _build_raise_source_manifest(
        csv_path,
        tiff_root,
        output_path,
        source_column="TIFF",
        source_format="TIFF",
        raw_input_used=False,
        require_files=require_files,
        max_records=max_records,
    )


def build_raise_nef_manifest(
    csv_path: Path,
    nef_root: Path,
    output_path: Path,
    *,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    return _build_raise_source_manifest(
        csv_path,
        nef_root,
        output_path,
        source_column="NEF",
        source_format="NEF",
        raw_input_used=True,
        require_files=require_files,
        max_records=max_records,
    )


def build_fivek_manifest(
    dng_root: Path,
    output_path: Path,
    *,
    require_complete: bool = True,
    expected_records: int | None = 5000,
    max_records: int | None = None,
) -> dict[str, Any]:
    if not dng_root.is_dir():
        raise FileNotFoundError(f"FiveK DNG root does not exist: {dng_root}")
    resolved_root = dng_root.resolve()
    by_sample_id: dict[str, Path] = {}
    invalid_files: list[str] = []
    duplicate_ids: list[str] = []
    zero_byte_files: list[str] = []
    for image_path in sorted(
        path for path in dng_root.rglob("*") if path.is_file() and path.suffix.lower() == ".dng"
    ):
        match = _FIVEK_DNG_PATTERN.fullmatch(image_path.name)
        if match is None:
            invalid_files.append(str(image_path))
            continue
        sample_id = match.group(1).lower()
        if sample_id in by_sample_id:
            duplicate_ids.append(str(image_path))
            continue
        resolved_path = image_path.resolve()
        if resolved_path.stat().st_size == 0:
            zero_byte_files.append(str(resolved_path))
        by_sample_id[sample_id] = resolved_path

    completeness_errors: list[str] = []
    if expected_records is not None:
        if len(by_sample_id) != expected_records:
            completeness_errors.append(
                f"expected {expected_records} DNG images but found {len(by_sample_id)}"
            )
        expected_ids = {f"a{index:04d}" for index in range(1, expected_records + 1)}
        actual_ids = set(by_sample_id)
        if actual_ids != expected_ids:
            completeness_errors.append(
                f"FiveK ID coverage differs (missing={len(expected_ids - actual_ids)}, "
                f"unexpected={len(actual_ids - expected_ids)})"
            )
    if invalid_files:
        completeness_errors.append(f"found {len(invalid_files)} invalid DNG filenames")
    if duplicate_ids:
        completeness_errors.append(f"found {len(duplicate_ids)} duplicate FiveK IDs")
    if zero_byte_files:
        completeness_errors.append(f"found {len(zero_byte_files)} zero-byte DNG files")
    if require_complete and completeness_errors:
        raise ValueError("incomplete FiveK layout: " + "; ".join(completeness_errors))

    records: list[dict[str, Any]] = []
    metadata_error_count = 0
    for sample_id, image_path in sorted(by_sample_id.items()):
        camera = _fivek_camera_metadata(image_path)
        metadata_error_count += int(bool(camera.pop("metadata_errors")))
        records.append(
            {
            "record_type": "camera_image",
            "candidate_modality": "image",
            "image_id": f"fivek:{sample_id}",
            "dataset": "MIT-Adobe FiveK",
            "image_path": str(image_path),
            "relative_source_path": image_path.relative_to(resolved_root).as_posix(),
            "source_format": "DNG",
            "source_branch": "raw_photos",
            "source_provenance": "camera_raw",
            "social_network_derivative": False,
            "raw_input_used": True,
            **camera,
            "scene_id": None,
            "content_group_id": f"fivek:{sample_id}",
            "native_tags": [],
            "source_size_bytes": image_path.stat().st_size,
            }
        )
    records = _limit(records, max_records)
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "discovered_records": len(by_sample_id),
        "invalid_files": len(invalid_files),
        "duplicate_ids": len(duplicate_ids),
        "zero_byte_files": len(zero_byte_files),
        "camera_model_records": sum(bool(record["camera_model"]) for record in records),
        "camera_device_records": sum(bool(record["camera_device_id"]) for record in records),
        # Preserve the original report key as a compatibility alias. Both
        # counters refer only to runtime-observed rawpy visible dimensions.
        "raw_dimension_records": sum(
            record["rawpy_visible_width"] is not None
            and record["rawpy_visible_height"] is not None
            for record in records
        ),
        "rawpy_visible_dimension_records": sum(
            record["rawpy_visible_width"] is not None
            and record["rawpy_visible_height"] is not None
            for record in records
        ),
        "metadata_error_records": metadata_error_count,
        "source_format": "DNG",
        "raw_input_used": True,
        "output": str(output_path),
    }


def build_fodb_manifest(
    extracted_root: Path,
    output_path: Path,
    *,
    require_complete: bool = True,
    verify_images: bool = True,
    expected_records: int | None = 3851,
    expected_devices: int | None = 27,
    max_records: int | None = None,
) -> dict[str, Any]:
    """Build a camera-image manifest from FODB's camera-native ``orig`` branch.

    The five social-network branches are inspected only as a source-integrity
    check. They are never emitted as development/training candidates.
    """
    if not extracted_root.is_dir():
        raise FileNotFoundError(f"FODB extracted root does not exist: {extracted_root}")

    device_rows: list[tuple[Path, re.Match[str]]] = []
    invalid_device_directories: list[str] = []
    for path in sorted(extracted_root.iterdir()):
        if not path.is_dir() or not path.name.lower().startswith("d"):
            continue
        match = _FODB_DEVICE_PATTERN.fullmatch(path.name)
        if match is None:
            invalid_device_directories.append(str(path))
            continue
        device_rows.append((path, match))

    branch_assets: dict[str, dict[tuple[str, str], Path]] = {
        branch: {} for branch in FODB_PROVENANCE_BRANCHES
    }
    missing_branch_directories: list[str] = []
    invalid_database_files: list[str] = []
    duplicate_assets: list[str] = []
    device_metadata: dict[str, dict[str, Any]] = {}

    for device_path, device_match in device_rows:
        device_id = device_match.group(1).upper()
        camera_make = device_match.group(2)
        camera_model_name = device_match.group(3).replace("_", " ")
        camera_instance = int(device_match.group(4))
        device_metadata[device_id] = {
            "camera_make": camera_make,
            "camera_model_name": camera_model_name,
            "camera_model": f"{camera_make} {camera_model_name}",
            "camera_instance": camera_instance,
            "camera_device_id": f"fodb:{device_id.lower()}",
        }
        for branch in FODB_PROVENANCE_BRANCHES:
            branch_root = device_path / branch
            if not branch_root.is_dir():
                missing_branch_directories.append(str(branch_root))
                continue
            for image_path in sorted(branch_root.iterdir()):
                if not image_path.is_file():
                    continue
                image_match = _FODB_IMAGE_PATTERN.fullmatch(image_path.name)
                if image_match is None:
                    invalid_database_files.append(str(image_path))
                    continue
                file_device_id = image_match.group(1).upper()
                file_branch = image_match.group(2).lower()
                scene_number = image_match.group(3)
                if file_device_id != device_id or file_branch != branch:
                    invalid_database_files.append(str(image_path))
                    continue
                key = (device_id, scene_number)
                if key in branch_assets[branch]:
                    duplicate_assets.append(str(image_path))
                    continue
                branch_assets[branch][key] = image_path.resolve()

    orig_keys = set(branch_assets["orig"])
    unpaired_by_branch = {
        branch: {
            "missing_from_branch": len(orig_keys.difference(branch_assets[branch])),
            "absent_from_orig": len(set(branch_assets[branch]).difference(orig_keys)),
        }
        for branch in FODB_PROVENANCE_BRANCHES[1:]
        if set(branch_assets[branch]) != orig_keys
    }
    completeness_errors: list[str] = []
    if expected_devices is not None and len(device_rows) != expected_devices:
        completeness_errors.append(
            f"expected {expected_devices} device directories but found {len(device_rows)}"
        )
    if expected_records is not None and len(orig_keys) != expected_records:
        completeness_errors.append(
            f"expected {expected_records} orig images but found {len(orig_keys)}"
        )
    if invalid_device_directories:
        completeness_errors.append(
            f"found {len(invalid_device_directories)} invalid device directories"
        )
    if missing_branch_directories:
        completeness_errors.append(
            f"found {len(missing_branch_directories)} missing provenance directories"
        )
    if invalid_database_files:
        completeness_errors.append(f"found {len(invalid_database_files)} invalid database files")
    if duplicate_assets:
        completeness_errors.append(f"found {len(duplicate_assets)} duplicate device-scene assets")
    if unpaired_by_branch:
        completeness_errors.append(
            f"found unpaired device-scene assets in: {sorted(unpaired_by_branch)}"
        )
    if require_complete and completeness_errors:
        raise ValueError("incomplete FODB layout: " + "; ".join(completeness_errors))

    image_errors: list[dict[str, str]] = []
    records: list[dict[str, Any]] = []
    image_module: Any | None = None
    if verify_images:
        try:
            from PIL import Image
        except ImportError as exc:
            raise RuntimeError("verifying FODB images requires Pillow") from exc
        Image.MAX_IMAGE_PIXELS = None
        image_module = Image

    for device_id, scene_number in sorted(orig_keys):
        image_path = branch_assets["orig"][(device_id, scene_number)]
        width: int | None = None
        height: int | None = None
        actual_format = "JPEG"
        if image_module is not None:
            try:
                with image_module.open(image_path) as source:
                    width, height = source.size
                    actual_format = str(source.format or "").upper()
                    source.verify()
                if actual_format != "JPEG":
                    raise ValueError(f"expected JPEG but decoded {actual_format or 'unknown'}")
            except Exception as exc:
                image_errors.append(
                    {
                        "image_path": str(image_path),
                        "error_type": type(exc).__name__,
                        "error_message": str(exc),
                    }
                )
                continue
        metadata = device_metadata[device_id]
        records.append(
            {
                "record_type": "camera_image",
                "candidate_modality": "image",
                "image_id": f"fodb:{device_id.lower()}:scene-{scene_number}",
                "dataset": "FODB",
                "image_path": str(image_path),
                "relative_source_path": image_path.relative_to(extracted_root.resolve()).as_posix(),
                "source_format": actual_format,
                "source_branch": "orig",
                "source_provenance": "camera_native",
                "social_network_derivative": False,
                "raw_input_used": False,
                **metadata,
                "scene_id": f"fodb:scene-{scene_number}",
                "content_group_id": f"fodb:scene-{scene_number}",
                "width": width,
                "height": height,
                "native_tags": [],
                "source_size_bytes": image_path.stat().st_size,
            }
        )

    if require_complete and image_errors:
        preview = image_errors[0]
        raise ValueError(
            f"{len(image_errors)} FODB orig images failed verification; "
            f"first: {preview['image_path']} ({preview['error_type']}: {preview['error_message']})"
        )
    records = _limit(records, max_records)
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "discovered_orig_records": len(orig_keys),
        "device_count": len(device_rows),
        "branch_counts": {
            branch: len(branch_assets[branch]) for branch in FODB_PROVENANCE_BRANCHES
        },
        "paired_device_scene_groups": len(orig_keys) if not unpaired_by_branch else None,
        "unpaired_by_branch": unpaired_by_branch,
        "invalid_device_directories": len(invalid_device_directories),
        "missing_branch_directories": len(missing_branch_directories),
        "invalid_database_files": len(invalid_database_files),
        "duplicate_assets": len(duplicate_assets),
        "verified_images": len(orig_keys) - len(image_errors) if verify_images else 0,
        "image_errors": len(image_errors),
        "selected_branch": "orig",
        "excluded_branches": list(FODB_PROVENANCE_BRANCHES[1:]),
        "raw_input_used": False,
        "output": str(output_path),
    }


def _is_photographic(record: dict[str, Any], styles: set[str]) -> bool:
    return str(record.get("render_style_family", "")).strip().lower() in styles


def _resolve_generated_image(root: Path, sidecar_path: Path, record: dict[str, Any]) -> Path | None:
    candidates: list[Path] = []
    relative = record.get("relative_asset_path")
    if relative:
        relative_path = Path(str(relative))
        candidates.extend((root / relative_path, root.parent / relative_path))
    actual_format = str(record.get("output_format_actual") or "png").lower()
    candidates.append(sidecar_path.with_suffix(f".{actual_format}"))
    candidates.extend(sidecar_path.with_suffix(suffix) for suffix in (".png", ".jpg", ".jpeg", ".webp"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return None


def _load_source_task(root: Path, record: dict[str, Any]) -> dict[str, Any]:
    relative = record.get("raw_provider_response_ref")
    if not relative:
        return {}
    response_path = root / str(relative)
    try:
        response = json.loads(response_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    source_task = response.get("source_task") if isinstance(response, dict) else None
    return source_task if isinstance(source_task, dict) else {}


def build_generated_manifest(
    generated_root: Path,
    output_path: Path,
    *,
    allowed_render_styles: set[str] | None = None,
    require_files: bool = True,
    max_records: int | None = None,
) -> dict[str, Any]:
    styles = {value.lower() for value in (allowed_render_styles or DEFAULT_PHOTOGRAPHIC_STYLES)}
    records: list[dict[str, Any]] = []
    skipped_nonphotographic = 0
    skipped_invalid = 0
    missing_files = 0
    for sidecar_path in sorted(generated_root.rglob("*.json")):
        try:
            record = json.loads(sidecar_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            skipped_invalid += 1
            continue
        if not isinstance(record, dict) or not record.get("relative_asset_path"):
            skipped_invalid += 1
            continue
        if not _is_photographic(record, styles):
            skipped_nonphotographic += 1
            continue
        image_path = _resolve_generated_image(generated_root, sidecar_path, record)
        if image_path is None:
            missing_files += 1
            if require_files:
                continue
        identifier = record.get("generation_request_id") or record.get("output_asset_hash") or sidecar_path.stem
        source_task = _load_source_task(generated_root, record)
        records.append(
            {
                "record_type": "generated_image",
                "candidate_modality": "image",
                "image_id": f"generated:{identifier}",
                "image_path": str(image_path) if image_path else None,
                "sidecar_path": str(sidecar_path.resolve()),
                "task_id": source_task.get("task_id"),
                "generation_request_id": record.get("generation_request_id"),
                "generator_id": record.get("generator_id"),
                "prompt_family": record.get("prompt_family"),
                "visual_domain": record.get("visual_domain"),
                "render_style_family": record.get("render_style_family"),
                "prompt_text": record.get("effective_prompt_text") or record.get("prompt_text"),
                "camera_anchor_card_id": record.get("camera_anchor_card_id"),
                "camera_anchor_module": record.get("camera_anchor_module"),
                "prompt_group_id": record.get("prompt_group_id"),
                "prompt_variant_id": record.get("prompt_variant_id"),
                "seed": source_task.get("seed", record.get("seed")),
                "semantic_cluster_id": source_task.get("semantic_cluster_id"),
                "source_raise_image_id": source_task.get("source_raise_image_id"),
                "caption_anchor_id": source_task.get("caption_anchor_id"),
                "semantic_reference_dataset": source_task.get("semantic_reference_dataset"),
                "semantic_reference_count": source_task.get("semantic_reference_count"),
                "semantic_embedding_space": source_task.get("semantic_embedding_space"),
                "semantic_cluster_count": source_task.get("semantic_cluster_count"),
                "semantic_cluster_seed": source_task.get("semantic_cluster_seed"),
                "semantic_anchor_policy": source_task.get("semantic_anchor_policy"),
                "semantic_caption_model": source_task.get("semantic_caption_model"),
            }
        )
        if max_records is not None and len(records) >= max_records:
            break
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "missing_files": missing_files,
        "skipped_nonphotographic": skipped_nonphotographic,
        "skipped_invalid": skipped_invalid,
        "allowed_render_styles": sorted(styles),
        "output": str(output_path),
    }


def build_task_manifest(
    tasks_path: Path,
    output_path: Path,
    *,
    allowed_render_styles: set[str] | None = None,
    allowed_role_buckets: set[str] | None = None,
    max_records: int | None = None,
) -> dict[str, Any]:
    styles = {value.lower() for value in (allowed_render_styles or DEFAULT_PHOTOGRAPHIC_STYLES)}
    roles = {value.lower() for value in (allowed_role_buckets or {"production_pool"})}
    records: list[dict[str, Any]] = []
    skipped_nonphotographic = 0
    skipped_role_bucket = 0
    skipped_without_text = 0
    with tasks_path.open("r", encoding="utf-8") as handle:
        for source_line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            source = json.loads(line)
            if not _is_photographic(source, styles):
                skipped_nonphotographic += 1
                continue
            role_bucket = str(source.get("role_bucket") or "").strip().lower()
            if role_bucket and role_bucket not in roles:
                skipped_role_bucket += 1
                continue
            text = source.get("effective_prompt_text") or source.get("prompt_text")
            if not text:
                skipped_without_text += 1
                continue
            identifier = source.get("generation_request_id") or source.get("task_id")
            if not identifier:
                identifier = f"line-{source_line_number}"
            records.append(
                {
                    "record_type": "planned_prompt",
                    "candidate_modality": "text",
                    "image_id": f"planned:{identifier}",
                    "text": text,
                    "source_tasks_path": str(tasks_path.resolve()),
                    "source_line_number": source_line_number,
                    "generation_request_id": source.get("generation_request_id"),
                    "generator_id": source.get("generator_id"),
                    "role_bucket": source.get("role_bucket"),
                    "execution_status": source.get("execution_status"),
                    "seed": source.get("seed"),
                    "prompt_family": source.get("prompt_family"),
                    "visual_domain": source.get("visual_domain"),
                    "render_style_family": source.get("render_style_family"),
                    "camera_anchor_card_id": source.get("camera_anchor_card_id"),
                    "camera_anchor_module": source.get("camera_anchor_module"),
                    "prompt_group_id": source.get("prompt_group_id"),
                    "prompt_variant_id": source.get("prompt_variant_id"),
                }
            )
            if max_records is not None and len(records) >= max_records:
                break
    write_jsonl(output_path, records)
    return {
        "records": len(records),
        "skipped_nonphotographic": skipped_nonphotographic,
        "skipped_role_bucket": skipped_role_bucket,
        "skipped_without_text": skipped_without_text,
        "allowed_render_styles": sorted(styles),
        "allowed_role_buckets": sorted(roles),
        "output": str(output_path),
    }


def materialize_selected_tasks(selection_path: Path, output_path: Path) -> dict[str, Any]:
    selection = read_jsonl(selection_path)
    source_cache: dict[Path, dict[int, dict[str, Any]]] = {}
    requested_lines: dict[Path, set[int]] = {}
    for record in selection:
        source_value = record.get("source_tasks_path")
        line_value = record.get("source_line_number")
        if not source_value or not line_value:
            raise ValueError(f"selection record lacks source task reference: {record.get('image_id')}")
        source_path = Path(str(source_value)).expanduser().resolve()
        requested_lines.setdefault(source_path, set()).add(int(line_value))

    for source_path, line_numbers in requested_lines.items():
        found: dict[int, dict[str, Any]] = {}
        with source_path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, start=1):
                if line_number in line_numbers:
                    found[line_number] = json.loads(line)
        missing = sorted(line_numbers.difference(found))
        if missing:
            raise ValueError(f"source task lines are missing from {source_path}: {missing[:5]}")
        source_cache[source_path] = found

    materialized: list[dict[str, Any]] = []
    for record in selection:
        source_path = Path(str(record["source_tasks_path"])).expanduser().resolve()
        source = dict(source_cache[source_path][int(record["source_line_number"])])
        expected = record.get("generation_request_id")
        if expected and source.get("generation_request_id") != expected:
            raise ValueError(f"generation request mismatch for {record.get('image_id')}")
        if record.get("cluster_id") is not None:
            source["semantic_cluster_id"] = int(record["cluster_id"])
        if record.get("cluster_similarity") is not None:
            source["semantic_cluster_similarity"] = float(record["cluster_similarity"])
        materialized.append(source)
    write_jsonl(output_path, materialized)
    return {
        "records": len(materialized),
        "source_files": [str(path) for path in sorted(source_cache)],
        "output": str(output_path),
    }


def combine_task_plans(
    task_paths: list[Path],
    output_path: Path,
    *,
    expected_records: int | None = None,
) -> dict[str, Any]:
    if not task_paths:
        raise ValueError("at least one task plan is required")
    combined: list[dict[str, Any]] = []
    seen: dict[str, set[str]] = {"task_id": set(), "generation_request_id": set()}
    source_counts: dict[str, int] = {}
    for task_path in task_paths:
        records = read_jsonl(task_path)
        source_counts[str(task_path)] = len(records)
        for record in records:
            for field, values in seen.items():
                value = str(record.get(field) or "").strip()
                if not value:
                    raise ValueError(f"task in {task_path} lacks {field}")
                if value in values:
                    raise ValueError(f"duplicate {field}: {value}")
                values.add(value)
            combined.append(record)
    if expected_records is not None and len(combined) != expected_records:
        raise ValueError(f"expected {expected_records} tasks but found {len(combined)}")
    write_jsonl(output_path, combined)
    return {
        "records": len(combined),
        "source_counts": source_counts,
        "output": str(output_path),
    }


def _largest_remainder_counts(weights: dict[Any, int], total: int) -> dict[Any, int]:
    if total < 1:
        raise ValueError("desired count must be at least 1")
    weight_sum = sum(weights.values())
    if weight_sum < 1:
        raise ValueError("sampling weights must contain positive mass")
    exact = {key: total * value / weight_sum for key, value in weights.items()}
    result = {key: int(value) for key, value in exact.items()}
    remaining = total - sum(result.values())
    order = sorted(weights, key=lambda key: (-(exact[key] - result[key]), str(key)))
    for key in order[:remaining]:
        result[key] += 1
    return result


def _flow_allocation(
    cluster_quota: dict[int, int],
    generator_quota: dict[str, int],
    capacity: dict[tuple[int, str], int],
) -> dict[tuple[int, str], int]:
    clusters = sorted(cluster_quota)
    generators = sorted(generator_quota)
    remaining_cluster = dict(cluster_quota)
    remaining_generator = dict(generator_quota)
    residual_capacity = dict(capacity)
    preallocated: dict[tuple[int, str], int] = {}

    # Equal generator quotas permit an exact floor/ceil allocation within every
    # cluster. This prevents content clusters from being partitioned by generator.
    if generators and len(set(generator_quota.values())) == 1 and all(
        capacity.get((cluster, generator), 0) > 0
        for cluster in clusters
        for generator in generators
    ):
        for cluster in clusters:
            base = cluster_quota[cluster] // len(generators)
            if any(capacity[(cluster, generator)] < base for generator in generators):
                continue
            for generator in generators:
                if base:
                    preallocated[(cluster, generator)] = base
                    remaining_generator[generator] -= base
                residual_capacity[(cluster, generator)] = min(
                    capacity[(cluster, generator)] - base,
                    1,
                )
            remaining_cluster[cluster] -= base * len(generators)

    if any(value < 0 for value in remaining_generator.values()):
        raise ValueError("balanced preallocation exceeded a generator quota")
    source = 0
    cluster_node = {cluster: index + 1 for index, cluster in enumerate(clusters)}
    generator_node = {
        generator: len(clusters) + index + 1 for index, generator in enumerate(generators)
    }
    sink = len(clusters) + len(generators) + 1
    graph: list[list[list[int]]] = [[] for _ in range(sink + 1)]

    def add_edge(start: int, end: int, cap: int) -> list[int]:
        forward = [end, len(graph[end]), cap, cap]
        reverse = [start, len(graph[start]), 0, 0]
        graph[start].append(forward)
        graph[end].append(reverse)
        return forward

    for cluster, quota in remaining_cluster.items():
        add_edge(source, cluster_node[cluster], quota)
    allocation_edges: dict[tuple[int, str], list[int]] = {}
    for cluster in clusters:
        for generator in generators:
            cap = residual_capacity.get((cluster, generator), 0)
            if cap:
                allocation_edges[(cluster, generator)] = add_edge(
                    cluster_node[cluster], generator_node[generator], cap
                )
    for generator, quota in remaining_generator.items():
        add_edge(generator_node[generator], sink, quota)

    flow = 0
    required = sum(remaining_cluster.values())
    while flow < required:
        level = [-1] * len(graph)
        level[source] = 0
        queue = deque([source])
        while queue:
            node = queue.popleft()
            for end, _, cap, _ in graph[node]:
                if cap > 0 and level[end] < 0:
                    level[end] = level[node] + 1
                    queue.append(end)
        if level[sink] < 0:
            break
        offsets = [0] * len(graph)

        def send(node: int, amount: int) -> int:
            if node == sink:
                return amount
            while offsets[node] < len(graph[node]):
                edge = graph[node][offsets[node]]
                end, reverse_index, cap, _ = edge
                if cap > 0 and level[end] == level[node] + 1:
                    sent = send(end, min(amount, cap))
                    if sent:
                        edge[2] -= sent
                        graph[end][reverse_index][2] += sent
                        return sent
                offsets[node] += 1
            return 0

        while True:
            sent = send(source, required - flow)
            if not sent:
                break
            flow += sent
    if flow != required:
        raise ValueError(f"pilot quotas are infeasible: allocated {flow} of {required}")
    result = dict(preallocated)
    for key, edge in allocation_edges.items():
        allocated = edge[3] - edge[2]
        if allocated:
            result[key] = result.get(key, 0) + allocated
    return result


def _diverse_task_order(tasks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    for task in sorted(
        tasks,
        key=lambda task: (
            int(task.get("seed_index_in_group") or 0),
            str(task.get("prompt_group_id") or ""),
            str(task["task_id"]),
        ),
    ):
        groups[str(task.get("prompt_group_id") or task["task_id"])].append(task)
    ordered: list[dict[str, Any]] = []
    while groups:
        for group in sorted(list(groups)):
            ordered.append(groups[group].popleft())
            if not groups[group]:
                del groups[group]
    return ordered


def _take_tasks_with_shared_group_usage(
    tasks: list[dict[str, Any]],
    count: int,
    group_usage: Counter[str],
) -> list[dict[str, Any]]:
    groups: dict[str, deque[dict[str, Any]]] = defaultdict(deque)
    for task in sorted(
        tasks,
        key=lambda task: (
            int(task.get("seed_index_in_group") or 0),
            str(task["task_id"]),
        ),
    ):
        group = str(task.get("prompt_group_id") or task["task_id"])
        groups[group].append(task)
    chosen: list[dict[str, Any]] = []
    while len(chosen) < count and groups:
        group = min(groups, key=lambda value: (group_usage[value], value))
        chosen.append(groups[group].popleft())
        group_usage[group] += 1
        if not groups[group]:
            del groups[group]
    if len(chosen) != count:
        raise ValueError(f"requested {count} tasks but only selected {len(chosen)}")
    return chosen


def select_pilot_tasks(
    tasks_path: Path,
    cluster_summary_path: Path,
    output_path: Path,
    *,
    desired_count: int = 1000,
    completed_ledger_path: Path | None = None,
) -> dict[str, Any]:
    tasks = read_jsonl(tasks_path)
    if desired_count > len(tasks):
        raise ValueError(f"pilot requests {desired_count} tasks from only {len(tasks)} candidates")
    task_by_id = {str(task["task_id"]): task for task in tasks}
    if len(task_by_id) != len(tasks):
        raise ValueError("candidate tasks contain duplicate task_id values")
    with cluster_summary_path.open("r", encoding="utf-8", newline="") as handle:
        cluster_weights = {
            int(row["cluster_id"]): int(row["desired_count"]) for row in csv.DictReader(handle)
        }
    positive_clusters = {cluster: weight for cluster, weight in cluster_weights.items() if weight > 0}
    if sum(positive_clusters.values()) == desired_count:
        cluster_quota = dict(positive_clusters)
    elif desired_count >= len(positive_clusters):
        remaining = desired_count - len(positive_clusters)
        extra = (
            _largest_remainder_counts(positive_clusters, remaining)
            if remaining
            else {cluster: 0 for cluster in positive_clusters}
        )
        cluster_quota = {cluster: 1 + extra[cluster] for cluster in positive_clusters}
    else:
        cluster_quota = _largest_remainder_counts(positive_clusters, desired_count)
    generators = sorted({str(task["generator_id"]) for task in tasks})
    generator_quota = _largest_remainder_counts({generator: 1 for generator in generators}, desired_count)

    preferred_ids: set[str] = set()
    if completed_ledger_path is not None:
        connection = sqlite3.connect(str(completed_ledger_path))
        try:
            preferred_ids = {
                str(row[0])
                for row in connection.execute("SELECT task_id FROM tasks WHERE status='completed'")
                if str(row[0]) in task_by_id
            }
        finally:
            connection.close()

    selected: list[dict[str, Any]] = []
    remaining_cluster = dict(cluster_quota)
    remaining_generator = dict(generator_quota)
    for task_id in sorted(preferred_ids):
        task = task_by_id[task_id]
        cluster = int(task["semantic_cluster_id"])
        generator = str(task["generator_id"])
        if remaining_cluster.get(cluster, 0) < 1 or remaining_generator.get(generator, 0) < 1:
            continue
        selected.append(task)
        remaining_cluster[cluster] -= 1
        remaining_generator[generator] -= 1

    cells: dict[tuple[int, str], list[dict[str, Any]]] = defaultdict(list)
    selected_ids = {str(task["task_id"]) for task in selected}
    for task in tasks:
        if str(task["task_id"]) in selected_ids:
            continue
        cells[(int(task["semantic_cluster_id"]), str(task["generator_id"]))].append(task)
    allocation = _flow_allocation(
        remaining_cluster,
        remaining_generator,
        {key: len(value) for key, value in cells.items()},
    )
    group_usage_by_cluster: dict[int, Counter[str]] = defaultdict(Counter)
    for key, count in sorted(allocation.items()):
        cluster, _ = key
        selected.extend(
            _take_tasks_with_shared_group_usage(
                cells[key], count, group_usage_by_cluster[cluster]
            )
        )
    selected.sort(key=lambda task: (str(task["generator_id"]), str(task["task_id"])))

    actual_clusters = Counter(int(task["semantic_cluster_id"]) for task in selected)
    actual_generators = Counter(str(task["generator_id"]) for task in selected)
    if len(selected) != desired_count or any(
        actual_clusters[cluster] != quota for cluster, quota in cluster_quota.items()
    ):
        raise AssertionError("pilot selection did not satisfy cluster quotas")
    if dict(actual_generators) != generator_quota:
        raise AssertionError("pilot selection did not satisfy generator quotas")
    write_jsonl(output_path, selected)
    return {
        "records": len(selected),
        "reused_completed": len(selected_ids.intersection(preferred_ids)),
        "cluster_count": len(actual_clusters),
        "counts_by_generator": dict(sorted(actual_generators.items())),
        "cluster_quotas": {str(key): value for key, value in sorted(cluster_quota.items())},
        "output": str(output_path),
    }

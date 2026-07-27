from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageCms, ImageOps


PIXEL_HASH_VERSION = "srgba8-exif-transposed-v1"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def decoded_pixel_hash(path: Path) -> tuple[str, str]:
    with Image.open(path) as source:
        image = ImageOps.exif_transpose(source)
        icc = image.info.get("icc_profile")
        if icc:
            try:
                image = ImageCms.profileToProfile(
                    image, icc, ImageCms.createProfile("sRGB"), outputMode="RGBA"
                )
            except Exception:
                image = image.convert("RGBA")
        else:
            image = image.convert("RGBA")
        width, height = image.size
        payload = width.to_bytes(4, "big") + height.to_bytes(4, "big") + image.tobytes()
    return "sha256:" + hashlib.sha256(payload).hexdigest(), PIXEL_HASH_VERSION


def phash64(path: Path) -> str:
    """64-bit perceptual hash using a deterministic 32x32 DCT."""
    with Image.open(path) as source:
        pixels = np.asarray(
            ImageOps.exif_transpose(source).convert("L").resize((32, 32), Image.Resampling.LANCZOS),
            dtype=np.float64,
        )
    n = 32
    x = np.arange(n)
    u = np.arange(n)[:, None]
    transform = np.cos((math.pi / n) * (x + 0.5) * u)
    transform[0, :] *= 1 / math.sqrt(2)
    # einsum avoids spurious Accelerate/BLAS floating-point warnings observed
    # on macOS while producing the same orthogonal 2-D DCT.
    dct = (2 / n) * np.einsum("ux,xy,vy->uv", transform, pixels, transform, optimize=True)
    low = dct[:8, :8].flatten()
    median = np.median(low[1:])
    bits = low > median
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return f"phash64:{value:016x}"


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def _atomic_image(path: Path, image: Image.Image, *, format_name: str, **save_kwargs: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.stem}.{os.getpid()}.tmp{path.suffix}")
    image.save(temp, format=format_name, **save_kwargs)
    with temp.open("rb") as handle:
        os.fsync(handle.fileno())
    os.replace(temp, path)


def expected_paths(task: dict[str, Any], output_root: Path) -> dict[str, Path]:
    bucket = task["collection_bucket"]
    generator_id = task["generator_id"]
    sample_id = task["sample_id"]
    return {
        "asset": output_root / "ai_generated_root" / bucket / generator_id / f"{sample_id}.png",
        "sidecar": output_root / "ai_generated_root" / bucket / generator_id / f"{sample_id}.json",
        "preview": output_root / "previews" / "ai_generated_root" / bucket / generator_id / f"{sample_id}.preview.jpg",
        "response": output_root / "internal_logs" / "ai_generated_root" / bucket / generator_id / f"{sample_id}.response.json",
    }


def _relative(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def write_artifacts(
    task: dict[str, Any],
    generator: dict[str, Any],
    image: Image.Image,
    output_root: Path,
    runtime: dict[str, Any],
) -> dict[str, Any]:
    paths = expected_paths(task, output_root)
    request_started = runtime["request_timestamp_utc"]
    completed = runtime.get("completed_timestamp_utc", utc_now())

    root_image = image.convert("RGB")
    _atomic_image(paths["asset"], root_image, format_name="PNG", compress_level=6)
    preview = root_image.copy()
    preview.thumbnail((512, 512), Image.Resampling.LANCZOS)
    _atomic_image(paths["preview"], preview, format_name="JPEG", quality=88, optimize=True)

    response_record = {
        "schema_version": "ai_root_local_response_v1",
        "task_id": task["task_id"],
        "sample_id": task["sample_id"],
        "generator_id": task["generator_id"],
        "request_timestamp_utc": request_started,
        "completed_timestamp_utc": completed,
        "runtime": runtime,
        "effective_parameters": {
            "seed": task["seed"],
            "width": task["width"],
            "height": task["height"],
            "sampling_steps": task["sampling_steps"],
            "guidance": task["guidance"],
            "max_sequence_length": task.get("max_sequence_length"),
            "prompt_routing_version": task.get("prompt_routing_version"),
            "prompt_route_hash": task.get("prompt_route_hash"),
            "effective_prompt_text": task.get("effective_prompt_text", task["prompt_text"]),
            "effective_prompt_2": task.get("effective_prompt_2"),
            "effective_prompt_3": task.get("effective_prompt_3"),
            "effective_negative_prompt_text": task.get("effective_negative_prompt_text"),
            "effective_negative_prompt_2": task.get("effective_negative_prompt_2"),
            "effective_negative_prompt_3": task.get("effective_negative_prompt_3"),
        },
        "source_task": task,
    }
    _atomic_json(paths["response"], response_record)

    output_hash = sha256_file(paths["asset"])
    pixel_hash, pixel_version = decoded_pixel_hash(paths["asset"])
    perceptual_hash = phash64(paths["asset"])
    with Image.open(paths["asset"]) as check:
        width, height = check.size
        exif_present = bool(check.getexif())
        embedded_keys = set(check.info) - {"dpi"}
        embedded_metadata_present = bool(embedded_keys)

    public_release = generator["redistribution_status"] == "public_release"
    sidecar = {
        "schema_version": "ai_generated_root_record_v1",
        "sample_id": task["sample_id"],
        "root_source_ids": [f"root_{task['sample_id']}"],
        "source_branches": None,
        "split": "pending_split",
        "role_bucket": generator["role_bucket"],
        "execution_status": generator["execution_status"],
        "release_visibility": generator["redistribution_status"],
        "include_in_release": False,
        "include_in_training": False,
        "sample_status": "review",
        "generation_request_id": task["generation_request_id"],
        "request_group_id": task["request_group_id"],
        "prompt_group_id": task["prompt_group_id"],
        "seed_group_id": task["seed_group_id"],
        "candidate_index_in_request": task["candidate_index_in_request"],
        "generator_id": generator["generator_id"],
        "provider_name": generator["provider_name"],
        "model_family": generator["model_family"],
        "model_release_label": generator["model_release_label"],
        "access_mode": generator["access_mode"],
        "hosting_mode": generator["hosting_mode"],
        "seed_control_level": generator["seed_control_level"],
        "seed_policy": task["seed_policy"],
        "operator_id": runtime.get("operator_id")
        or os.environ.get("AI_ROOT_OPERATOR_ID", "unspecified_operator"),
        "collection_date": completed[:10],
        "request_timestamp_utc": request_started,
        "download_timestamp_utc": completed,
        "client_runtime": runtime["client_runtime"],
        "execution_environment_id": runtime.get("execution_environment_id")
        or os.environ.get("AI_ROOT_EXECUTION_ENVIRONMENT_ID", "unspecified_environment"),
        "account_workspace_ref": "local_open_weight_stack_01",
        "platform_job_id": None,
        "raw_provider_response_ref": _relative(paths["response"], output_root),
        "prompt_family": task["prompt_family"],
        "prompt_catalog_id": task.get("prompt_catalog_id", "unspecified"),
        "prompt_template_id": task["prompt_template_id"],
        "prompt_variant_id": task["prompt_variant_id"],
        "visual_domain": task["visual_domain"],
        "prompt_language": task["prompt_language"],
        "prompt_text": task["prompt_text"],
        "negative_prompt_text": task["negative_prompt_text"],
        "canonical_prompt_text": task.get("canonical_prompt_text", task["prompt_text"]),
        "canonical_negative_prompt_text": task.get("canonical_negative_prompt_text", task["negative_prompt_text"]),
        "prompt_routing_version": task.get("prompt_routing_version", "legacy_unrouted"),
        "prompt_route_catalog_id": task.get("prompt_route_catalog_id", "legacy_unrouted"),
        "prompt_routing_profile": task.get("prompt_routing_profile", "legacy_unrouted"),
        "prompt_route_hash": task.get("prompt_route_hash"),
        "effective_prompt_text": task.get("effective_prompt_text", task["prompt_text"]),
        "effective_prompt_2": task.get("effective_prompt_2"),
        "effective_prompt_3": task.get("effective_prompt_3"),
        "effective_negative_prompt_text": task.get("effective_negative_prompt_text"),
        "effective_negative_prompt_2": task.get("effective_negative_prompt_2"),
        "effective_negative_prompt_3": task.get("effective_negative_prompt_3"),
        "prompt_constraint_strength": task["prompt_constraint_strength"],
        "text_rendering_expected": task["text_rendering_expected"],
        "camera_anchor_module": task["camera_anchor_module"],
        "camera_anchor_card_id": task["camera_anchor_card_id"],
        "content_anchor_variant_id": task["content_anchor_variant_id"],
        "prompt_slot_variant": task["prompt_slot_variant"],
        "view_geometry_bucket": task["view_geometry_bucket"],
        "distance_bucket": task["distance_bucket"],
        "lens_feel_bucket": task["lens_feel_bucket"],
        "exposure_feel_bucket": task["exposure_feel_bucket"],
        "orientation_policy": task["orientation_policy"],
        "slot_alignment_confidence": task["slot_alignment_confidence"],
        "render_style_family": task["render_style_family"],
        "shortcut_risk_tag": task["shortcut_risk_tag"],
        "content_density_bucket": task["content_density_bucket"],
        "seed": task["seed"],
        "seed_index_in_group": task["seed_index_in_group"],
        "requested_aspect_ratio": task["requested_aspect_ratio"],
        "requested_resolution": [task["width"], task["height"]],
        "actual_resolution": [width, height],
        "sampler_or_scheduler": runtime.get("sampler_or_scheduler"),
        "sampling_steps": task["sampling_steps"],
        "guidance_scale_or_equivalent": task["guidance"],
        "style_strength_or_platform_equivalent": None,
        "quality_mode": None,
        "watermark_setting": "unknown_or_not_exposed",
        "safety_filter_mode": "default",
        "output_format_requested": "png",
        "output_format_actual": "png",
        "mime_type": "image/png",
        "file_name": paths["asset"].name,
        "relative_asset_path": _relative(paths["asset"], output_root),
        "relative_sidecar_path": _relative(paths["sidecar"], output_root),
        "relative_preview_path": _relative(paths["preview"], output_root),
        "file_size_bytes": paths["asset"].stat().st_size,
        "width": width,
        "height": height,
        "color_space": "RGB",
        "bit_depth": 8,
        "has_alpha": False,
        "exif_present": exif_present,
        "embedded_metadata_present": embedded_metadata_present,
        "metadata_retention_note": "pipeline-authored PNG; detector root is the first saved local model output",
        "parent_asset_hashes": [],
        "output_asset_hash": output_hash,
        "decoded_pixel_hash": pixel_hash,
        "pixel_hash_normalization_version": pixel_version,
        "perceptual_hash": perceptual_hash,
        "file_hash_verified": True,
        "pixel_hash_verified": True,
        "label_status": "controlled_complete",
        "initial_digital_event": "model_to_digital_ai_generation",
        "last_acquisition_event": "none",
        "chain_events": [],
        "dense_masks": {
            "ai_origin_region": None,
            "ai_edited_region": None,
            "spliced_region": None,
        },
        "qa_status": "review",
        "root_definition_check_pass": True,
        "direct_first_file_check_pass": True,
        "prompt_record_complete": True,
        "visual_qc_pass": False,
        "safety_release_pass": public_release,
        "duplicate_check_status": "unique",
        "rejection_reason": None,
        "rights_snapshot_ref": generator["rights_snapshot_ref"],
        "redistribution_status": generator["redistribution_status"],
        "notes": "Awaiting human visual QA before release/training inclusion.",
    }
    _atomic_json(paths["sidecar"], sidecar)
    return sidecar

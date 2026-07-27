#!/usr/bin/env python3
"""Run quota-zero FLUX.2 Klein capability gates for Parts 3, 4 and 5."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import platform
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch
from diffusers import Flux2KleinPipeline
from PIL import Image, ImageCms, ImageFilter


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
MODEL_ID = "black-forest-labs/FLUX.2-klein-4B"
MODEL_REVISION = "e7b7dc27f91deacad38e78976d1f2b499d76a294"
DIFFUSERS_REVISION = "ed58810cb940e4e38e3d730b4b9c75d4db39cd4f"
PRODUCTION_SIZE = 1024
DETECTOR_SIZE = 896
SEED = 260726
STEPS = 4
GUIDANCE = 1.0


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha_pixels(image: Image.Image) -> str:
    image = image.convert("RGB")
    header = f"RGB\0{image.width}x{image.height}\0".encode("ascii")
    return hashlib.sha256(header + image.tobytes()).hexdigest()


def save_png(image: Image.Image, path: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(path, format="PNG", optimize=False, compress_level=9)
    with Image.open(path) as decoded:
        metadata_keys = sorted(decoded.info)
        mode = decoded.mode
        size = list(decoded.size)
        pixel_hash = sha_pixels(decoded)
    return {
        "relative_path": None,
        "file_sha256": sha_file(path),
        "decoded_pixel_sha256": pixel_hash,
        "size": size,
        "mode": mode,
        "media_type": "image/png",
        "metadata_keys": metadata_keys,
        "size_bytes": path.stat().st_size,
    }


def convert_to_srgb(image: Image.Image) -> tuple[Image.Image, str]:
    icc = image.info.get("icc_profile")
    if icc:
        try:
            source_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            srgb_profile = ImageCms.createProfile("sRGB")
            converted = ImageCms.profileToProfile(image, source_profile, srgb_profile, outputMode="RGB")
            return converted, "embedded_icc_to_srgb_pillow_imagecms"
        except Exception:
            pass
    return image.convert("RGB"), "rgb_convert_without_usable_embedded_icc"


def prepare_source(source_path: Path, output_path: Path) -> dict:
    with Image.open(source_path) as opened:
        native_size = list(opened.size)
        native_format = opened.format
        image, color_policy = convert_to_srgb(opened)
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    crop_box = [left, top, left + side, top + side]
    image = image.crop(tuple(crop_box)).resize(
        (PRODUCTION_SIZE, PRODUCTION_SIZE), resample=Image.Resampling.LANCZOS
    )
    artifact = save_png(image, output_path)
    return {
        "source_path": str(source_path),
        "source_file_sha256": sha_file(source_path),
        "source_format": native_format,
        "native_size": native_size,
        "crop_box_native": crop_box,
        "color_policy": color_policy,
        "normalization": "center_square_crop_then_lanczos_1024",
        "normalized": artifact,
    }


def detector_view(image: Image.Image) -> Image.Image:
    return image.convert("RGB").resize(
        (DETECTOR_SIZE, DETECTOR_SIZE), resample=Image.Resampling.LANCZOS
    )


def edge_map(image: Image.Image) -> np.ndarray:
    gray = np.asarray(image.convert("L").filter(ImageFilter.FIND_EDGES), dtype=np.float32)
    return gray[2:-2, 2:-2]


def comparison_metrics(source: Image.Image, output: Image.Image, roi: list[float] | None = None) -> dict:
    source_array = np.asarray(source.convert("RGB"), dtype=np.float32)
    output_array = np.asarray(output.convert("RGB"), dtype=np.float32)
    absolute = np.abs(output_array - source_array)
    source_edge = edge_map(source).ravel()
    output_edge = edge_map(output).ravel()
    edge_correlation = float(np.corrcoef(source_edge, output_edge)[0, 1])
    metrics = {
        "mean_absolute_rgb_difference": float(absolute.mean()),
        "changed_pixel_fraction_threshold_20": float((absolute.max(axis=2) > 20).mean()),
        "exactly_unchanged_pixel_fraction": float((absolute.max(axis=2) == 0).mean()),
        "grayscale_edge_correlation": edge_correlation,
        "source_mean_luma": float(np.asarray(source.convert("L"), dtype=np.float32).mean()),
        "output_mean_luma": float(np.asarray(output.convert("L"), dtype=np.float32).mean()),
    }
    if roi is not None:
        x0, y0, x1, y1 = roi
        x0i, x1i = int(x0 * PRODUCTION_SIZE), int(x1 * PRODUCTION_SIZE)
        y0i, y1i = int(y0 * PRODUCTION_SIZE), int(y1 * PRODUCTION_SIZE)
        mask = np.zeros((PRODUCTION_SIZE, PRODUCTION_SIZE), dtype=bool)
        mask[y0i:y1i, x0i:x1i] = True
        pixel_delta = absolute.mean(axis=2)
        changed = absolute.max(axis=2) > 20
        total_delta = float(pixel_delta.sum())
        metrics.update({
            "intended_roi_normalized_xyxy": roi,
            "intended_roi_area_fraction": float(mask.mean()),
            "mean_absolute_difference_inside_roi": float(pixel_delta[mask].mean()),
            "mean_absolute_difference_outside_roi": float(pixel_delta[~mask].mean()),
            "changed_fraction_inside_roi_threshold_20": float(changed[mask].mean()),
            "changed_fraction_outside_roi_threshold_20": float(changed[~mask].mean()),
            "change_energy_inside_roi_fraction": float(pixel_delta[mask].sum() / total_delta) if total_delta else 0.0,
        })
    return metrics


def relative(root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(root.resolve()))


def call_pipeline(pipe: Flux2KleinPipeline, device: str, prompt: str, seed: int, image: Image.Image | None) -> tuple[Image.Image, dict]:
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats(device)
    generator = torch.Generator(device=device).manual_seed(seed)
    started = time.perf_counter()
    output = pipe(
        image=image,
        prompt=prompt,
        height=PRODUCTION_SIZE,
        width=PRODUCTION_SIZE,
        guidance_scale=GUIDANCE,
        num_inference_steps=STEPS,
        generator=generator,
    ).images[0].convert("RGB")
    torch.cuda.synchronize(device)
    elapsed = time.perf_counter() - started
    return output, {
        "elapsed_seconds": elapsed,
        "peak_allocated_bytes": torch.cuda.max_memory_allocated(device),
        "peak_reserved_bytes": torch.cuda.max_memory_reserved(device),
    }


def write_record(root: Path, record: dict) -> Path:
    path = root / "records" / f"{record['sample_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


def artifact_pair(root: Path, part: int, sample_id: str, image: Image.Image) -> tuple[dict, dict]:
    master_path = root / f"p{part}" / "outputs_1024" / f"{sample_id}.png"
    detector_path = root / f"p{part}" / "detector_views_896_png" / f"{sample_id}.png"
    master = save_png(image, master_path)
    detector = save_png(detector_view(image), detector_path)
    master["relative_path"] = relative(root, master_path)
    detector["relative_path"] = relative(root, detector_path)
    return master, detector


def base_record(part: int, sample_id: str, prompt: str, seed: int, attempt_index: int, master: dict, detector: dict) -> dict:
    return {
        "schema_version": "fh_v2_pilot_diagnostic_record_v1",
        "run_id": RUN_ID,
        "sample_id": sample_id,
        "part": part,
        "sample_role": "diagnostic",
        "quota_credit": 0,
        "split": {"name": "pending_split"},
        "formal_admission": False,
        "attempt_index": attempt_index,
        "model": {"model_id": MODEL_ID, "revision": MODEL_REVISION},
        "request": {
            "prompt": prompt,
            "seed": seed,
            "num_inference_steps": STEPS,
            "guidance_scale": GUIDANCE,
            "height": PRODUCTION_SIZE,
            "width": PRODUCTION_SIZE,
        },
        "canonicalization": {
            "production_canvas": [PRODUCTION_SIZE, PRODUCTION_SIZE],
            "detector_canvas": [DETECTOR_SIZE, DETECTOR_SIZE],
            "rgb_interpolation": "lanczos",
            "detector_encoding": "image/png",
        },
        "master_artifact": master,
        "detector_artifact": detector,
        "created_at": now(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--source-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=1)
    args = parser.parse_args()

    root = args.pilot_root.resolve()
    model_path = args.model_path.resolve()
    device = f"cuda:{args.gpu}"
    trace_dir = root / "shared" / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    started_at = now()

    source_output = root / "shared" / "inputs_1024" / "raise_r00de2590t.png"
    source_provenance = prepare_source(args.source_path, source_output)
    source_provenance["normalized"]["relative_path"] = relative(root, source_output)
    source = Image.open(source_output).convert("RGB")

    load_started = time.perf_counter()
    torch.cuda.set_device(args.gpu)
    torch.cuda.reset_peak_memory_stats(device)
    pipe = Flux2KleinPipeline.from_pretrained(
        model_path,
        torch_dtype=torch.bfloat16,
        local_files_only=True,
    )
    pipe.to(device)
    torch.cuda.synchronize(device)
    load_metrics = {
        "elapsed_seconds": time.perf_counter() - load_started,
        "peak_allocated_bytes": torch.cuda.max_memory_allocated(device),
        "peak_reserved_bytes": torch.cuda.max_memory_reserved(device),
    }

    common = {
        "run_id": RUN_ID,
        "started_at": started_at,
        "finished_at": None,
        "host": platform.node(),
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "model_local_path": str(model_path),
        "diffusers_git_revision": DIFFUSERS_REVISION,
        "runtime": {
            "python": platform.python_version(),
            "torch": torch.__version__,
            "diffusers": version("diffusers"),
            "transformers": version("transformers"),
            "accelerate": version("accelerate"),
            "pillow": version("Pillow"),
            "cuda_runtime": torch.version.cuda,
            "device": device,
            "gpu_name": torch.cuda.get_device_name(args.gpu),
        },
        "load_metrics": load_metrics,
        "source": source_provenance,
        "parts": {},
    }

    p3_prompt = (
        "A documentary-style color photograph of a quiet neighborhood bakery at early morning, "
        "glass storefront, two bicycles parked outside, natural overcast light, realistic camera perspective, "
        "fine architectural detail, no text, no watermark"
    )
    p3_cases = []
    for attempt_index in (1, 2):
        sample_id = f"pilot_p3_flux2klein_seed260726_r{attempt_index}"
        output, runtime = call_pipeline(pipe, device, p3_prompt, SEED, None)
        master, detector = artifact_pair(root, 3, sample_id, output)
        record = base_record(3, sample_id, p3_prompt, SEED, attempt_index, master, detector)
        record["history_label"] = "text_to_image"
        record_path = write_record(root, record)
        p3_cases.append({
            "sample_id": sample_id,
            "attempt_index": attempt_index,
            "runtime": runtime,
            "master": master,
            "detector": detector,
            "record": relative(root, record_path),
        })
    p3_same_pixels = p3_cases[0]["master"]["decoded_pixel_sha256"] == p3_cases[1]["master"]["decoded_pixel_sha256"]
    p3_same_files = p3_cases[0]["master"]["file_sha256"] == p3_cases[1]["master"]["file_sha256"]
    common["parts"]["p3"] = {
        "experiment_id": "p3_flux2_klein_4b_t2i_capability_v1",
        "prompt": p3_prompt,
        "seed": SEED,
        "cases": p3_cases,
        "same_seed_decoded_pixels_equal": p3_same_pixels,
        "same_seed_png_bytes_equal": p3_same_files,
    }

    p4_prompt = (
        "Transform this exact architectural photograph into a realistic rainy blue-hour evening scene. "
        "Wet the street and facade with subtle reflections and turn on warm interior window lights. "
        "Preserve the building geometry, camera viewpoint, clock, windows, balconies, and all structural details."
    )
    p4_output, p4_runtime = call_pipeline(pipe, device, p4_prompt, SEED + 1, source)
    p4_id = "pilot_p4_flux2klein_global_rainy_blue_hour"
    p4_master, p4_detector = artifact_pair(root, 4, p4_id, p4_output)
    p4_record = base_record(4, p4_id, p4_prompt, SEED + 1, 1, p4_master, p4_detector)
    p4_record.update({
        "history_label": "image_to_image_global",
        "source": source_provenance,
        "operation_family": "global_appearance_and_lighting",
    })
    p4_record_path = write_record(root, p4_record)
    common["parts"]["p4"] = {
        "experiment_id": "p4_flux2_klein_4b_global_edit_capability_v1",
        "prompt": p4_prompt,
        "seed": SEED + 1,
        "runtime": p4_runtime,
        "master": p4_master,
        "detector": p4_detector,
        "record": relative(root, p4_record_path),
        "source_output_comparison": comparison_metrics(source, p4_output),
    }

    operations = [
        {
            "name": "entity_add",
            "prompt": "Add one small red flag hanging from the center balcony directly below the large round clock. Change nothing else in the photograph.",
            "roi": [0.34, 0.08, 0.66, 0.53],
        },
        {
            "name": "entity_remove",
            "prompt": "Remove only the large round clock at the top center and reconstruct the matching stone facade behind it. Change nothing else in the photograph.",
            "roi": [0.36, 0.00, 0.64, 0.31],
        },
        {
            "name": "entity_replace",
            "prompt": "Replace only the large round clock at the top center with a circular stained-glass rose window of the same size. Change nothing else in the photograph.",
            "roi": [0.36, 0.00, 0.64, 0.31],
        },
        {
            "name": "attribute_modify",
            "prompt": "Change only the turquoise ground-floor awnings to deep red fabric. Preserve the entire building, all people, and every other color and detail.",
            "roi": [0.00, 0.72, 1.00, 1.00],
        },
    ]
    p5_cases = []
    for index, operation in enumerate(operations, start=1):
        sample_id = f"pilot_p5_flux2klein_{operation['name']}"
        output, runtime = call_pipeline(pipe, device, operation["prompt"], SEED + 10 + index, source)
        master, detector = artifact_pair(root, 5, sample_id, output)
        record = base_record(5, sample_id, operation["prompt"], SEED + 10 + index, 1, master, detector)
        record.update({
            "history_label": "image_to_image_local_semantic",
            "source": source_provenance,
            "operation_family": operation["name"],
            "pilot_intended_roi_normalized_xyxy": operation["roi"],
            "annotation_policy": "p5_annotation_v2",
            "containment_tolerance_px_1024": 18,
        })
        record_path = write_record(root, record)
        p5_cases.append({
            "sample_id": sample_id,
            "operation": operation["name"],
            "prompt": operation["prompt"],
            "seed": SEED + 10 + index,
            "runtime": runtime,
            "master": master,
            "detector": detector,
            "record": relative(root, record_path),
            "source_output_comparison": comparison_metrics(source, output, operation["roi"]),
        })
    common["parts"]["p5"] = {
        "experiment_id": "p5_flux2_klein_4b_local_edit_capability_v1",
        "cases": p5_cases,
    }

    common["finished_at"] = now()
    trace_path = trace_dir / "flux2_klein_p3_p5_capability_raw_v1.json"
    trace_path.write_text(json.dumps(common, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "trace": str(trace_path),
        "p3_same_seed_decoded_pixels_equal": p3_same_pixels,
        "p3_same_seed_png_bytes_equal": p3_same_files,
        "p3_elapsed_seconds": [case["runtime"]["elapsed_seconds"] for case in p3_cases],
        "p4_elapsed_seconds": p4_runtime["elapsed_seconds"],
        "p5_elapsed_seconds": [case["runtime"]["elapsed_seconds"] for case in p5_cases],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

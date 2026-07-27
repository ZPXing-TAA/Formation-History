#!/usr/bin/env python3
"""Run two mask-aware inpainting families on the frozen 16 matched operation contracts."""

from __future__ import annotations

import argparse
import gc
import json
import math
import os
import platform
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import torch
from diffusers import StableDiffusionInpaintPipeline, StableDiffusionXLInpaintPipeline
from PIL import Image, ImageChops, ImageDraw

from run_flux2_klein_capability import (
    DETECTOR_SIZE,
    PRODUCTION_SIZE,
    RUN_ID,
    relative,
    save_png,
    sha_file,
)
from run_p4_p5_flux2_joint_16 import P5_TASKS


EXPERIMENT_ID = "p6_two_family_joint16_inpainting_pilot_v1"
SEED_BASE = 202607266000
ROI_TARGETS = [0.02, 0.07, 0.16]
MODEL_CONFIGS = [
    {
        "family": "stable_diffusion_1_5_inpainting",
        "model_id": "stable-diffusion-v1-5/stable-diffusion-inpainting",
        "revision": "8a4288a76071f7280aedbdb3253bdb9e9d5d84bb",
        "snapshot_dir": "models--stable-diffusion-v1-5--stable-diffusion-inpainting/snapshots/8a4288a76071f7280aedbdb3253bdb9e9d5d84bb",
        "pipeline": StableDiffusionInpaintPipeline,
        "steps": 20,
        "guidance": 7.5,
    },
    {
        "family": "stable_diffusion_xl_inpainting_0_1",
        "model_id": "diffusers/stable-diffusion-xl-1.0-inpainting-0.1",
        "revision": "115134f363124c53c7d878647567d04daf26e41e",
        "snapshot_dir": "models--diffusers--stable-diffusion-xl-1.0-inpainting-0.1/snapshots/115134f363124c53c7d878647567d04daf26e41e",
        "pipeline": StableDiffusionXLInpaintPipeline,
        "steps": 20,
        "guidance": 7.5,
    },
]


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def causal_mask(roi: list[float], target_fraction: float) -> tuple[Image.Image, list[int]]:
    x0, y0, x1, y1 = roi
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2
    roi_width = max(0.08, x1 - x0)
    roi_height = max(0.08, y1 - y0)
    aspect = min(2.0, max(0.5, roi_width / roi_height))
    width = math.sqrt(target_fraction * 4 / math.pi * aspect)
    height = width / aspect
    width = min(width, roi_width * 0.92, 0.70)
    height = min(height, roi_height * 0.92, 0.70)
    left = min(max(cx - width / 2, 0.0), 1.0 - width)
    top = min(max(cy - height / 2, 0.0), 1.0 - height)
    box = [
        int(left * PRODUCTION_SIZE),
        int(top * PRODUCTION_SIZE),
        int((left + width) * PRODUCTION_SIZE),
        int((top + height) * PRODUCTION_SIZE),
    ]
    mask = Image.new("L", (PRODUCTION_SIZE, PRODUCTION_SIZE), 0)
    ImageDraw.Draw(mask).ellipse(tuple(box), fill=255)
    return mask, box


def prompt_for(operation: str, clause: str) -> tuple[str, str]:
    if operation == "entity_remove":
        return (
            "Photorealistic seamless background reconstruction inside the mask. " + clause,
            "object, artifact, blur, duplicate",
        )
    return (
        "Photorealistic localized edit inside the mask only. " + clause,
        "artifact, duplicate, extra object, text, watermark",
    )


def outside_mismatch(source: Image.Image, final: Image.Image, mask: Image.Image) -> int:
    source_array = np.asarray(source.convert("RGB"))
    final_array = np.asarray(final.convert("RGB"))
    outside = np.asarray(mask) == 0
    return int(np.count_nonzero(source_array[outside] != final_array[outside]))


def inside_metrics(source: Image.Image, final: Image.Image, mask: Image.Image) -> dict:
    source_array = np.asarray(source.convert("RGB"), dtype=np.float32)
    final_array = np.asarray(final.convert("RGB"), dtype=np.float32)
    support = np.asarray(mask) > 0
    absolute = np.abs(source_array - final_array)
    return {
        "mean_absolute_rgb_difference_inside": float(absolute[support].mean()),
        "changed_pixel_fraction_inside_threshold_20": float((absolute.max(axis=2)[support] > 20).mean()),
        "mask_fraction": float(support.mean()),
    }


def make_sheet(root: Path, family: str, cases: list[dict]) -> str:
    thumb = 174
    cell_width = thumb * 3 + 12
    cell_height = thumb + 38
    sheet = Image.new("RGB", (4 * cell_width, 4 * cell_height), "white")
    draw = ImageDraw.Draw(sheet)
    for index, case in enumerate(cases):
        source = Image.open(root / case["source_path"]).convert("RGB")
        mask = Image.open(root / case["mask_path"]).convert("L")
        final = Image.open(root / case["master_path"]).convert("RGB")
        overlay = source.copy()
        tint = Image.new("RGB", overlay.size, (255, 0, 0))
        overlay = Image.composite(tint, overlay, mask.point(lambda value: 110 if value else 0))
        images = [source, overlay, final]
        x = (index % 4) * cell_width
        y = (index // 4) * cell_height
        for column, image in enumerate(images):
            image.thumbnail((thumb, thumb), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + column * (thumb + 4), y))
        draw.text((x + 3, y + thumb + 4), f"{index + 1:02d} {case['operation']}", fill="black")
        draw.text((x + 3, y + thumb + 20), f"outside mismatch={case['outside_mismatch_values']}", fill="black")
    path = root / "p6" / "qa" / f"p6_{family}_joint16_sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--anchor-manifest", type=Path, required=True)
    parser.add_argument("--hf-cache", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=2)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    anchors = [json.loads(line) for line in args.anchor_manifest.read_text().splitlines() if line.strip()]
    if len(anchors) != 16:
        raise ValueError("expected 16 matched anchors")
    p45_trace = json.loads((root / "shared/traces/flux2_klein_joint_p4_p5_16_raw_v1.json").read_text())
    p5_by_anchor = {case["anchor_id"]: case for case in p45_trace["p5"]["cases"]}
    device = f"cuda:{args.gpu}"
    started_at = now()
    all_families = []

    for family_index, config in enumerate(MODEL_CONFIGS):
        snapshot = args.hf_cache / config["snapshot_dir"]
        if not snapshot.is_dir():
            raise FileNotFoundError(snapshot)
        torch.cuda.set_device(args.gpu)
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats(device)
        load_started = time.perf_counter()
        kwargs = {
            "dtype": torch.float16,
            "variant": "fp16",
            "local_files_only": True,
        }
        if config["family"] == "stable_diffusion_1_5_inpainting":
            kwargs.update({"safety_checker": None, "feature_extractor": None, "requires_safety_checker": False})
        pipe = config["pipeline"].from_pretrained(snapshot, **kwargs)
        pipe.to(device)
        pipe.set_progress_bar_config(disable=True)
        torch.cuda.synchronize(device)
        load_metrics = {
            "elapsed_seconds": time.perf_counter() - load_started,
            "peak_allocated_bytes": torch.cuda.max_memory_allocated(device),
            "peak_reserved_bytes": torch.cuda.max_memory_reserved(device),
        }
        cases = []
        for index, anchor in enumerate(anchors):
            anchor_id = anchor["anchor_id"]
            matched = p5_by_anchor[anchor_id]
            operation, clause, roi = P5_TASKS[index]
            if operation != matched["operation"]:
                raise ValueError(f"operation mismatch for {anchor_id}")
            source_path = root / f"shared/joint_16_inputs_1024/anchor_{index + 1:02d}.png"
            source = Image.open(source_path).convert("RGB")
            mask, mask_box = causal_mask(roi, ROI_TARGETS[index % 3])
            prompt, negative_prompt = prompt_for(operation, clause)
            seed = SEED_BASE + family_index * 1000 + index
            generator = torch.Generator(device=device).manual_seed(seed)
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats(device)
            call_started = time.perf_counter()
            raw_output = pipe(
                prompt=prompt,
                negative_prompt=negative_prompt,
                image=source,
                mask_image=mask,
                height=PRODUCTION_SIZE,
                width=PRODUCTION_SIZE,
                num_inference_steps=config["steps"],
                guidance_scale=config["guidance"],
                generator=generator,
            ).images[0].convert("RGB")
            torch.cuda.synchronize(device)
            runtime = {
                "elapsed_seconds": time.perf_counter() - call_started,
                "peak_allocated_bytes": torch.cuda.max_memory_allocated(device),
                "peak_reserved_bytes": torch.cuda.max_memory_reserved(device),
            }
            final = Image.composite(raw_output, source, mask)
            mismatch = outside_mismatch(source, final, mask)
            sample_id = f"pilot_p6_{config['family']}_joint16_{index + 1:02d}_{operation}"
            raw_path = root / "p6/work/raw_model_outputs_1024" / f"{sample_id}.png"
            master_path = root / "p6/outputs_1024" / f"{sample_id}.png"
            detector_path = root / "p6/detector_views_896_png" / f"{sample_id}.png"
            mask_path = root / "p6/labels_1024" / f"{sample_id}_causal_mask.png"
            c_path = root / "p6/targets_896" / f"{sample_id}_C.png"
            g_path = root / "p6/targets_896" / f"{sample_id}_G.png"
            b_path = root / "p6/targets_896" / f"{sample_id}_B.png"
            save_png(raw_output, raw_path)
            master_artifact = save_png(final, master_path)
            save_png(final.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS), detector_path)
            save_png(mask, mask_path)
            g_896 = mask.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.NEAREST)
            c_896 = ImageChops.invert(g_896)
            b_896 = ImageChops.subtract(
                g_896.filter(ImageFilter.MaxFilter(3)), g_896.filter(ImageFilter.MinFilter(3))
            )
            save_png(c_896, c_path)
            save_png(g_896, g_path)
            save_png(b_896, b_path)
            record = {
                "schema_version": "fh_v2_pilot_diagnostic_record_v1",
                "run_id": RUN_ID,
                "sample_id": sample_id,
                "part": 6,
                "history_label": "inpaint_pixel_local",
                "sample_role": "diagnostic",
                "quota_credit": 0,
                "split": {"name": "pending_split"},
                "formal_admission": False,
                "attempt_index": 1,
                "anchor_id": anchor_id,
                "lineage_group_id": anchor["lineage_group_id"],
                "matched_part5_record": matched["record"],
                "operation_family": operation,
                "model": {"family": config["family"], "model_id": config["model_id"], "revision": config["revision"]},
                "request": {"prompt": prompt, "negative_prompt": negative_prompt, "seed": seed, "steps": config["steps"], "guidance": config["guidance"]},
                "causal_mask": {"asset": relative(root, mask_path), "box_xyxy_1024": mask_box, "roi_target_fraction": ROI_TARGETS[index % 3]},
                "artifacts": {"raw_model_output": relative(root, raw_path), "master": relative(root, master_path), "detector": relative(root, detector_path), "C": relative(root, c_path), "G": relative(root, g_path), "B": relative(root, b_path)},
                "qa": {"outside_mask_pixel_identity_pre_postprocess": mismatch == 0, "outside_mismatch_values": mismatch, "operation_status": "pending_visual_audit", "s_annotation_status": "pending_after_operation_acceptance"},
                "created_at": now(),
            }
            record_path = root / "records" / f"{sample_id}.json"
            record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
            metrics = inside_metrics(source, final, mask)
            cases.append({
                "index": index + 1,
                "sample_id": sample_id,
                "anchor_id": anchor_id,
                "lineage_group_id": anchor["lineage_group_id"],
                "operation": operation,
                "source_path": relative(root, source_path),
                "mask_path": relative(root, mask_path),
                "raw_output_path": relative(root, raw_path),
                "master_path": relative(root, master_path),
                "detector_path": relative(root, detector_path),
                "record": relative(root, record_path),
                "outside_mismatch_values": mismatch,
                "inside_metrics": metrics,
                "runtime": runtime,
            })
        sheet = make_sheet(root, config["family"], cases)
        all_families.append({
            "family": config["family"],
            "model_id": config["model_id"],
            "revision": config["revision"],
            "steps": config["steps"],
            "guidance": config["guidance"],
            "load_metrics": load_metrics,
            "cases": cases,
            "contact_sheet": sheet,
        })
        del pipe
        gc.collect()
        torch.cuda.empty_cache()

    trace = {
        "schema_version": "fh_v2_p6_two_family_joint16_raw_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "started_at": started_at,
        "finished_at": now(),
        "runtime": {"host": platform.node(), "python": platform.python_version(), "torch": torch.__version__, "diffusers": version("diffusers"), "device": device, "gpu_name": torch.cuda.get_device_name(args.gpu)},
        "configuration": {"matched_groups": 16, "families": 2, "production_canvas": [1024, 1024], "detector_canvas": [896, 896], "writer_exterior_policy": "hard_source_restore_before_postprocess", "quota_credit": 0, "split_name": "pending_split"},
        "families": all_families,
        "formal_admission": False,
    }
    trace_path = root / "shared/traces/p6_two_family_joint16_raw_v1.json"
    trace_path.write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "trace": str(trace_path),
        "families": [
            {
                "family": item["family"],
                "cases": len(item["cases"]),
                "outside_mismatch_total": sum(case["outside_mismatch_values"] for case in item["cases"]),
                "mean_seconds": sum(case["runtime"]["elapsed_seconds"] for case in item["cases"]) / len(item["cases"]),
                "sheet": item["contact_sheet"],
            }
            for item in all_families
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    from PIL import ImageFilter

    raise SystemExit(main())

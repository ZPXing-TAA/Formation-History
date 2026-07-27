#!/usr/bin/env python3
"""Generate 50 independent FLUX backgrounds and foreground assets for P7/P8 pilots."""

from __future__ import annotations

import argparse
import gc
import json
import platform
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np
import torch
from diffusers import Flux2KleinPipeline
from PIL import Image, ImageDraw, ImageFilter

from run_flux2_klein_capability import (
    DIFFUSERS_REVISION,
    GUIDANCE,
    MODEL_ID,
    MODEL_REVISION,
    PRODUCTION_SIZE,
    RUN_ID,
    STEPS,
    relative,
    save_png,
    sha_file,
)


EXPERIMENT_ID = "p7_p8_flux2_independent_asset_registry_50_v1"
SEED_BASE = 202607267800
BACKGROUND_TEMPLATES = [
    "a quiet urban plaza with open paving and soft overcast daylight",
    "a broad grassy park with distant trees and an uncluttered foreground",
    "a clean modern living room with open floor area and natural window light",
    "a calm lakeside shore with open ground in the foreground",
    "a wide pedestrian street with neutral daylight and clear perspective",
    "a simple studio-like interior with a plain floor and subtle wall texture",
    "a desert overlook with open sandy foreground and distant rock formations",
    "a garden walkway with open space near the center and diffuse daylight",
    "a snow-covered field with distant mountains and an open foreground",
    "a coastal promenade with open pavement and a clear horizon",
]
FOREGROUND_CATEGORIES = [
    "wooden chair",
    "red umbrella",
    "travel backpack",
    "potted green plant",
    "small bicycle",
    "hard-shell suitcase",
    "ceramic table lamp",
    "woven picnic basket",
    "blue canoe",
    "small camping tent",
]


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def segment_isolated_asset(image: Image.Image) -> tuple[Image.Image, dict]:
    rgb = np.asarray(image.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    mask = np.zeros((PRODUCTION_SIZE, PRODUCTION_SIZE), np.uint8)
    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    margin = PRODUCTION_SIZE // 14
    cv2.grabCut(
        bgr,
        mask,
        (margin, margin, PRODUCTION_SIZE - 2 * margin, PRODUCTION_SIZE - 2 * margin),
        bg_model,
        fg_model,
        5,
        cv2.GC_INIT_WITH_RECT,
    )
    binary = np.where(
        (mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0
    ).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if count <= 1:
        raise ValueError("foreground segmentation produced no component")
    component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    binary = (labels == component).astype(np.uint8)
    hard = Image.fromarray(binary * 255, mode="L")
    fraction = float(binary.mean())
    bbox = list(hard.getbbox() or (0, 0, 0, 0))
    return hard, {
        "method": "opencv_grabcut_center_rect_largest_component_v1",
        "support_fraction": fraction,
        "bbox_xyxy_1024": bbox,
        "machine_usable": 0.005 <= fraction <= 0.70 and bbox != [0, 0, 0, 0],
        "human_review_status": "pending_visual_audit",
    }


def call(pipe: Flux2KleinPipeline, device: str, prompt: str, seed: int) -> tuple[Image.Image, dict]:
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats(device)
    generator = torch.Generator(device=device).manual_seed(seed)
    started = time.perf_counter()
    output = pipe(
        prompt=prompt,
        height=PRODUCTION_SIZE,
        width=PRODUCTION_SIZE,
        guidance_scale=GUIDANCE,
        num_inference_steps=STEPS,
        generator=generator,
    ).images[0].convert("RGB")
    torch.cuda.synchronize(device)
    return output, {
        "elapsed_seconds": time.perf_counter() - started,
        "peak_allocated_bytes": torch.cuda.max_memory_allocated(device),
        "peak_reserved_bytes": torch.cuda.max_memory_reserved(device),
    }


def contact_sheet(root: Path, entries: list[dict]) -> str:
    tile = 172
    cell_w = tile * 3 + 18
    cell_h = tile + 38
    sheet = Image.new("RGB", (5 * cell_w, 10 * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, entry in enumerate(entries):
        background = Image.open(root / entry["background"]["asset_path"]).convert("RGB")
        foreground = Image.open(root / entry["foreground"]["asset_path"]).convert("RGB")
        mask = Image.open(root / entry["foreground"]["hard_mask_path"]).convert("L")
        overlay = foreground.copy()
        tint = Image.new("RGB", foreground.size, (255, 0, 0))
        soft = mask.point(lambda value: 105 if value else 0)
        overlay = Image.composite(tint, overlay, soft)
        x = (index % 5) * cell_w
        y = (index // 5) * cell_h
        for column, image in enumerate((background, foreground, overlay)):
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + column * (tile + 5), y))
        draw.text((x + 3, y + tile + 4), f"{index + 1:02d} {entry['semantic_template']}", fill="black")
        fraction = entry["foreground"]["segmentation"]["support_fraction"]
        draw.text((x + 3, y + tile + 21), f"mask={fraction:.3f}", fill="black")
    path = root / "shared" / "p7_p8_assets" / "qa" / "flux2_asset_registry_50_sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=3)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    marker = root / "CONTROL" / "PILOT_ONLY_DO_NOT_PROMOTE.json"
    if not marker.is_file():
        raise SystemExit("pilot-only marker is missing")
    registry_path = root / "manifests" / "p7_p8_flux2_asset_registry_50_v1.json"
    if registry_path.exists():
        raise SystemExit(f"refusing to overwrite asset registry: {registry_path}")

    started_at = now()
    device = f"cuda:{args.gpu}"
    torch.cuda.set_device(args.gpu)
    load_started = time.perf_counter()
    pipe = Flux2KleinPipeline.from_pretrained(
        args.model_path.resolve(), dtype=torch.bfloat16, local_files_only=True
    )
    pipe.to(device)
    pipe.set_progress_bar_config(disable=True)
    torch.cuda.synchronize(device)
    load_seconds = time.perf_counter() - load_started

    entries = []
    for index in range(50):
        category = FOREGROUND_CATEGORIES[index % len(FOREGROUND_CATEGORIES)]
        scene = BACKGROUND_TEMPLATES[index % len(BACKGROUND_TEMPLATES)]
        variation = index // len(BACKGROUND_TEMPLATES) + 1
        background_prompt = (
            f"Photorealistic empty background scene: {scene}. Variation {variation}. "
            "No dominant foreground subject, no text, no watermark, one coherent camera view."
        )
        foreground_prompt = (
            f"Photorealistic product photograph of exactly one {category}, fully visible and centered, "
            "on a uniform light gray seamless studio background. No other object, no person, no text, "
            "no watermark, no cropped edges, minimal contact shadow."
        )
        background_seed = SEED_BASE + index * 2
        foreground_seed = background_seed + 1
        background, background_runtime = call(pipe, device, background_prompt, background_seed)
        foreground, foreground_runtime = call(pipe, device, foreground_prompt, foreground_seed)
        hard_mask, segmentation = segment_isolated_asset(foreground)
        soft_alpha = hard_mask.filter(ImageFilter.GaussianBlur(2))
        template_id = f"p78template:{index + 1:03d}"
        background_path = root / "shared" / "p7_p8_assets" / "backgrounds_1024" / f"background_{index + 1:03d}.png"
        foreground_path = root / "shared" / "p7_p8_assets" / "foregrounds_1024" / f"foreground_{index + 1:03d}.png"
        mask_path = root / "shared" / "p7_p8_assets" / "masks_1024" / f"foreground_{index + 1:03d}_hard.png"
        alpha_path = root / "shared" / "p7_p8_assets" / "masks_1024" / f"foreground_{index + 1:03d}_alpha.png"
        background_artifact = save_png(background, background_path)
        foreground_artifact = save_png(foreground, foreground_path)
        save_png(hard_mask.convert("RGB"), mask_path)
        save_png(soft_alpha.convert("RGB"), alpha_path)
        entries.append({
            "template_id": template_id,
            "semantic_template": category,
            "sample_role": "diagnostic_asset",
            "quota_credit": 0,
            "split_name": "pending_split",
            "formal_admission": False,
            "background": {
                "root_id": f"generator:flux2klein:bg:{background_seed}",
                "model_id": MODEL_ID,
                "model_revision": MODEL_REVISION,
                "prompt": background_prompt,
                "seed": background_seed,
                "asset_path": relative(root, background_path),
                "file_sha256": background_artifact["file_sha256"],
                "runtime": background_runtime,
            },
            "foreground": {
                "root_id": f"generator:flux2klein:fg:{foreground_seed}",
                "model_id": MODEL_ID,
                "model_revision": MODEL_REVISION,
                "prompt": foreground_prompt,
                "seed": foreground_seed,
                "asset_path": relative(root, foreground_path),
                "file_sha256": foreground_artifact["file_sha256"],
                "hard_mask_path": relative(root, mask_path),
                "soft_alpha_path": relative(root, alpha_path),
                "segmentation": segmentation,
                "runtime": foreground_runtime,
            },
        })

    sheet = contact_sheet(root, entries)
    runtime = {
        "host": platform.node(),
        "python": platform.python_version(),
        "torch": torch.__version__,
        "diffusers": version("diffusers"),
        "transformers": version("transformers"),
        "pillow": version("Pillow"),
        "opencv": cv2.__version__,
        "device": device,
        "gpu_name": torch.cuda.get_device_name(args.gpu),
        "load_elapsed_seconds": load_seconds,
    }
    registry = {
        "schema_version": "fh_v2_p7_p8_flux2_asset_registry_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "diffusers_git_revision": DIFFUSERS_REVISION,
        "started_at": started_at,
        "finished_at": now(),
        "configuration": {
            "asset_pairs": 50,
            "steps": STEPS,
            "guidance": GUIDANCE,
            "production_canvas": [PRODUCTION_SIZE, PRODUCTION_SIZE],
            "quota_credit": 0,
            "formal_admission": False,
        },
        "runtime": runtime,
        "entries": entries,
        "contact_sheet": sheet,
    }
    registry_path.write_text(json.dumps(registry, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "registry": str(registry_path),
        "entries": len(entries),
        "machine_usable_masks": sum(entry["foreground"]["segmentation"]["machine_usable"] for entry in entries),
        "mean_background_seconds": float(np.mean([entry["background"]["runtime"]["elapsed_seconds"] for entry in entries])),
        "mean_foreground_seconds": float(np.mean([entry["foreground"]["runtime"]["elapsed_seconds"] for entry in entries])),
        "contact_sheet": sheet,
    }, indent=2))
    del pipe
    gc.collect()
    torch.cuda.empty_cache()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

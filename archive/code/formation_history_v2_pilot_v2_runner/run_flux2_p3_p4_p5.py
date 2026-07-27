#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import platform
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from diffusers import Flux2KleinPipeline
from PIL import Image, ImageDraw, ImageFilter

from common import (
    DETECTOR_SIZE,
    PRODUCTION_SIZE,
    RUN_ID,
    append_jsonl,
    attempt_record,
    ensure_pilot_root,
    relative,
    save_png,
    sha256_file,
    utc_now,
    write_json,
    write_jsonl,
)


MODEL_ID = "black-forest-labs/FLUX.2-klein-4B"
MODEL_REVISION = "e7b7dc27f91deacad38e78976d1f2b499d76a294"
STEPS = 4
GUIDANCE = 1.0
SEED_BASE = 202607270300


P3_TASKS = (
    {
        "sample_id": "p3_ai_fg_red_vase",
        "asset_role": "foreground_candidate",
        "target_description": "one complete red ceramic vase",
        "grounding_text": "a red ceramic vase.",
        "prompt": "Realistic product photograph of one complete red ceramic vase, centered and fully visible, isolated against a plain light gray studio background, even soft lighting, no cast shadow, no text, no other objects.",
    },
    {
        "sample_id": "p3_ai_fg_potted_plant",
        "asset_role": "foreground_candidate",
        "target_description": "one complete small green potted plant",
        "grounding_text": "a potted plant.",
        "prompt": "Realistic product photograph of one complete small green potted plant in a terracotta pot, centered and fully visible, isolated against a plain light gray studio background, even soft lighting, no cast shadow, no text, no other objects.",
    },
    {
        "sample_id": "p3_ai_bg_table",
        "asset_role": "background_candidate",
        "prompt": "Realistic photograph of an empty wooden tabletop against a neutral interior wall, eye-level camera, clear horizontal support surface, soft daylight from the left, no objects, no people, no text.",
    },
    {
        "sample_id": "p3_ai_bg_lawn",
        "asset_role": "background_candidate",
        "prompt": "Realistic photograph of an empty level park lawn with a visible paved path behind it, eye-level camera, soft overcast daylight, clear ground support plane, no people, no animals, no objects, no text.",
    },
)


P4_TASKS = (
    ("real_rose_01", "global_relighting", "Re-render this exact photograph under soft overcast late-afternoon light. Preserve the flower, stem, background, camera viewpoint, geometry, count, identity, and composition. Do not add, remove, replace, move, crop, or reshape anything."),
    ("real_photographer_01", "global_relighting", "Re-render this exact photograph under warm natural golden-hour light. Preserve the person, camera, vegetation, pavement, camera viewpoint, geometry, count, identity, and composition. Do not add, remove, replace, move, crop, or reshape anything."),
    ("real_clock_01", "global_color_grade", "Apply a restrained cool neutral documentary color grade to this exact photograph. Preserve the clock, wall, text, geometry, count, identity, viewpoint, and composition. Do not add, remove, replace, move, crop, or reshape anything."),
    ("real_car_01", "global_color_grade", "Apply a restrained low-contrast daylight film color grade to this exact photograph. Preserve the car, buildings, street, people, geometry, count, identity, viewpoint, and composition. Do not add, remove, replace, move, crop, or reshape anything."),
)


P5_TASKS = (
    ("real_deer_01", "entity_add", "Add exactly one small red rubber ball on the grass in the lower-left foreground. Change nothing else.", [0.08, 0.63, 0.34, 0.91]),
    ("real_photographer_01", "entity_add", "Add exactly one closed blue backpack on the pavement to the right of the seated person. Change nothing else.", [0.64, 0.58, 0.93, 0.91]),
    ("real_clock_01", "entity_remove", "Remove only the ornate wall clock and reconstruct the wall behind it. Change nothing else.", None),
    ("real_bird_01", "entity_remove", "Remove only the gray bird and reconstruct the stone and foliage behind it. Change nothing else.", None),
    ("real_horse_01", "entity_replace", "Replace only the black horse with a chestnut horse in the same pose and position. Preserve the snow, fence, building, framing, and all other content.", None),
    ("real_car_01", "entity_replace", "Replace only the black vintage car with a modern black sedan of similar footprint and viewpoint. Preserve the street, buildings, people, and all other content.", None),
    ("real_rose_01", "attribute_modify", "Change only the pink petals of the foreground rose to yellow. Preserve the flower shape, stem, leaves, background, and all other content.", None),
    ("real_dog_01", "attribute_modify", "Change only the dog's green coat to red. Preserve the dog, leash, pavement, pose, and all other content.", None),
)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def call_pipeline(pipe, device: str, prompt: str, seed: int, image: Image.Image | None) -> tuple[Image.Image, dict[str, Any]]:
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
    return output, {
        "elapsed_seconds": time.perf_counter() - started,
        "peak_allocated_bytes": int(torch.cuda.max_memory_allocated(device)),
        "peak_reserved_bytes": int(torch.cuda.max_memory_reserved(device)),
    }


def artifact_pair(root: Path, part: int, sample_id: str, image: Image.Image) -> dict[str, Any]:
    master_path = root / f"p{part}/outputs_1024/{sample_id}.png"
    detector_path = root / f"p{part}/detector_views_896_png/{sample_id}.png"
    master = save_png(image, master_path)
    detector = save_png(
        image.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS),
        detector_path,
    )
    return {
        "master": {**master, "path": relative(root, master_path)},
        "detector": {**detector, "path": relative(root, detector_path)},
    }


def expand_mask(mask: Image.Image, pixels: int) -> Image.Image:
    array = (np.asarray(mask.convert("L")) > 0).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pixels + 1, 2 * pixels + 1))
    return Image.fromarray(cv2.dilate(array, kernel) * 255, "L")


def rectangle_mask(xyxy: list[float]) -> Image.Image:
    image = Image.new("L", (PRODUCTION_SIZE, PRODUCTION_SIZE), 0)
    ImageDraw.Draw(image).rectangle(
        tuple(round(value * PRODUCTION_SIZE) for value in xyxy),
        fill=255,
    )
    return image


def semantic_support(source: Image.Image, output: Image.Image) -> tuple[Image.Image, Image.Image, dict[str, Any]]:
    left = np.asarray(source.convert("RGB"), dtype=np.int16)
    right = np.asarray(output.convert("RGB"), dtype=np.int16)
    absolute = np.abs(right - left).astype(np.uint8)
    delta_max = absolute.max(axis=2)
    support = (delta_max >= 36).astype(np.uint8)
    support = cv2.morphologyEx(support, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    support = cv2.morphologyEx(support, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(support, 8)
    cleaned = np.zeros_like(support)
    minimum = int(0.0004 * support.size)
    for component in range(1, count):
        if stats[component, cv2.CC_STAT_AREA] >= minimum:
            cleaned[labels == component] = 1
    preview = np.clip(absolute.astype(np.float32) * 4.0, 0, 255).astype(np.uint8)
    return (
        Image.fromarray(cleaned * 255, "L"),
        Image.fromarray(preview, "RGB"),
        {
            "threshold_max_rgb": 36,
            "changed_fraction": float(cleaned.mean()),
            "mean_absolute_rgb_delta": float(absolute.mean()),
            "max_rgb_delta_p95": float(np.percentile(delta_max, 95)),
            "component_min_fraction": 0.0004,
            "status": "machine_candidate_requires_human_semantic_review",
        },
    )


def overlay(base: Image.Image, mask: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    alpha = mask.point(lambda value: 110 if value else 0)
    return Image.composite(Image.new("RGB", base.size, color), base.convert("RGB"), alpha)


def compare(source: Image.Image, output: Image.Image) -> dict[str, Any]:
    left = np.asarray(source.convert("RGB"), dtype=np.int16)
    right = np.asarray(output.convert("RGB"), dtype=np.int16)
    delta = np.abs(right - left)
    return {
        "mean_absolute_rgb_delta": float(delta.mean()),
        "changed_pixel_fraction_threshold_20": float((delta.max(axis=2) > 20).mean()),
        "exact_pixel_identity_fraction": float((delta.max(axis=2) == 0).mean()),
    }


def write_record(root: Path, row: dict[str, Any]) -> str:
    path = root / "records" / f"{row['sample_id']}.json"
    path.write_text(json.dumps(row, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return relative(root, path)


def make_sheet(root: Path, part: int, cases: list[dict[str, Any]], source_by_id: dict[str, Image.Image]) -> str:
    tile = 220
    cell_w, cell_h = tile * 2 + 12, tile + 44
    cols = 2
    sheet = Image.new("RGB", (cols * cell_w, ((len(cases) + cols - 1) // cols) * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, case in enumerate(cases):
        source = source_by_id[case["source_key"]].copy()
        output = Image.open(root / case["artifacts"]["master"]["path"]).convert("RGB")
        source.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        output.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x = (index % cols) * cell_w
        y = (index // cols) * cell_h
        sheet.paste(source, (x, y))
        sheet.paste(output, (x + tile + 4, y))
        draw.text((x + 3, y + tile + 4), f"{case['sample_id']} | {case['operation_family']}", fill="black")
        draw.text((x + 3, y + tile + 21), "source / output", fill="black")
    path = root / f"p{part}/qa/p{part}_source_output_contact_sheet_v2.png"
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--segmentation-results", type=Path, required=True)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=8)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    output_trace = root / "shared/traces/flux2_p3_p4_p5_v2.json"
    if output_trace.exists():
        raise FileExistsError(output_trace)
    targets = {row["target_id"]: row for row in load_jsonl(args.targets)}
    segments = {row["target_id"]: row for row in load_jsonl(args.segmentation_results)}
    missing = [target_id for target_id, *_ in P5_TASKS if segments.get(target_id, {}).get("machine_gate") != "pass_candidate"]
    if missing:
        raise RuntimeError(f"P5 requires machine-pass upstream masks: {missing}")
    device = f"cuda:{args.gpu}"
    torch.cuda.set_device(args.gpu)
    load_started = time.perf_counter()
    pipe = Flux2KleinPipeline.from_pretrained(
        args.model_path.resolve(),
        dtype=torch.bfloat16,
        local_files_only=True,
    )
    pipe.to(device)
    torch.cuda.synchronize(device)
    load_seconds = time.perf_counter() - load_started
    source_by_id = {
        target_id: Image.open(row["source_path"]).convert("RGB")
        for target_id, row in targets.items()
    }
    p3_cases, p4_cases, p5_cases = [], [], []

    for index, task in enumerate(P3_TASKS):
        seed = SEED_BASE + index
        sample_id = task["sample_id"]
        output, runtime = call_pipeline(pipe, device, task["prompt"], seed, None)
        artifacts = artifact_pair(root, 3, sample_id, output)
        case = {
            "sample_id": sample_id,
            "source_key": sample_id,
            "operation_family": "text_to_image",
            "asset_role": task["asset_role"],
            "target_description": task.get("target_description"),
            "grounding_text": task.get("grounding_text"),
            "prompt": task["prompt"],
            "seed": seed,
            "runtime": runtime,
            "artifacts": artifacts,
        }
        p3_cases.append(case)
        source_by_id[sample_id] = output
        record = {
            "schema_version": "fhv2_pilot_diagnostic_record_v2",
            "run_id": RUN_ID,
            "sample_id": sample_id,
            "part": 3,
            "history_label": "text_to_image",
            "sample_role": "pilot_only",
            "quota_credit": 0,
            "formal_admission": False,
            "model": {"id": MODEL_ID, "revision": MODEL_REVISION},
            "recipe": {"prompt": task["prompt"], "seed": seed, "steps": STEPS, "guidance": GUIDANCE},
            "artifacts": artifacts,
        }
        case["record"] = write_record(root, record)
        append_jsonl(
            root / "attempts/attempt_ledger.jsonl",
            attempt_record(
                attempt_id=f"p3:{sample_id}:a1",
                stage="flux2_klein_t2i",
                status="completed",
                inputs=[],
                outputs=[{"role": role, "path": value["path"], "sha256": value["file_sha256"]} for role, value in artifacts.items()],
                recipe={"model_id": MODEL_ID, "revision": MODEL_REVISION, "prompt": task["prompt"], "seed": seed, "steps": STEPS, "guidance": GUIDANCE, "device": device},
            ),
        )

    for index, (target_id, operation_family, prompt) in enumerate(P4_TASKS):
        seed = SEED_BASE + 100 + index
        source = source_by_id[target_id]
        sample_id = f"p4_{target_id}_{operation_family}"
        output, runtime = call_pipeline(pipe, device, prompt, seed, source)
        artifacts = artifact_pair(root, 4, sample_id, output)
        case = {
            "sample_id": sample_id,
            "source_key": target_id,
            "target_id": target_id,
            "lineage_root_id": targets[target_id]["lineage_root_id"],
            "operation_family": operation_family,
            "operation_description": prompt,
            "seed": seed,
            "runtime": runtime,
            "comparison": compare(source, output),
            "artifacts": artifacts,
            "machine_gate": "pending_visual_identity_and_content_preservation",
        }
        p4_cases.append(case)
        record = {
            "schema_version": "fhv2_pilot_diagnostic_record_v2",
            "run_id": RUN_ID,
            "sample_id": sample_id,
            "part": 4,
            "history_label": "i2i_global",
            "sample_role": "pilot_only",
            "quota_credit": 0,
            "formal_admission": False,
            "source": {"target_id": target_id, "path": targets[target_id]["source_path"], "sha256": targets[target_id]["source_sha256"]},
            "model": {"id": MODEL_ID, "revision": MODEL_REVISION},
            "recipe": {"operation_family": operation_family, "prompt": prompt, "seed": seed, "steps": STEPS, "guidance": GUIDANCE},
            "artifacts": artifacts,
            "qa": case["comparison"],
        }
        case["record"] = write_record(root, record)
        append_jsonl(
            root / "attempts/attempt_ledger.jsonl",
            attempt_record(
                attempt_id=f"p4:{sample_id}:a1",
                stage="flux2_klein_global_edit_qualification",
                status="completed",
                inputs=[{"role": "source", "path": targets[target_id]["source_path"], "sha256": targets[target_id]["source_sha256"]}],
                outputs=[{"role": role, "path": value["path"], "sha256": value["file_sha256"]} for role, value in artifacts.items()],
                recipe={"model_id": MODEL_ID, "revision": MODEL_REVISION, "operation_family": operation_family, "prompt": prompt, "seed": seed, "steps": STEPS, "guidance": GUIDANCE, "geometry": [1024, 1024], "device": device},
            ),
        )

    for index, (target_id, operation_family, clause, add_roi) in enumerate(P5_TASKS):
        seed = SEED_BASE + 200 + index
        source = source_by_id[target_id]
        prompt = f"Edit this exact photograph with one atomic local semantic change. {clause} Return one complete independent raster. Do not crop or perform any second edit."
        sample_id = f"p5_{target_id}_{operation_family}"
        if add_roi is None:
            segment_path = root / segments[target_id]["artifacts"]["semantic_mask"]["path"]
            causal_mask = expand_mask(Image.open(segment_path).convert("L"), 24)
            causal_source = "dilate_24px_from_human_selected_semantic_instance"
        else:
            causal_mask = rectangle_mask(add_roi)
            causal_source = "human_frozen_addition_envelope_normalized_xyxy"
        causal_path = root / f"p5/labels_1024/{sample_id}_M.png"
        save_png(causal_mask, causal_path)
        output, runtime = call_pipeline(pipe, device, prompt, seed, source)
        artifacts = artifact_pair(root, 5, sample_id, output)
        support, delta_preview, support_stats = semantic_support(source, output)
        support_path = root / f"p5/labels_1024/{sample_id}_S_candidate.png"
        delta_path = root / f"p5/evidence/{sample_id}_delta_preview.png"
        m_overlay_path = root / f"p5/evidence/{sample_id}_M_overlay.png"
        s_overlay_path = root / f"p5/evidence/{sample_id}_S_overlay.png"
        save_png(support, support_path)
        save_png(delta_preview, delta_path)
        save_png(overlay(source, causal_mask, (255, 50, 35)), m_overlay_path)
        save_png(overlay(output, support, (35, 220, 80)), s_overlay_path)
        m_array = np.asarray(causal_mask) > 0
        s_array = np.asarray(support) > 0
        tolerance = expand_mask(causal_mask, 18)
        tolerance_array = np.asarray(tolerance) > 0
        outside = np.logical_and(s_array, ~tolerance_array)
        containment = {
            "coordinate_space": "canonical_1024_pixels",
            "tolerance_px": 18,
            "s_pixels": int(s_array.sum()),
            "s_outside_tolerance_pixels": int(outside.sum()),
            "s_outside_tolerance_fraction_of_s": float(outside.sum() / max(1, s_array.sum())),
            "machine_pass": int(outside.sum()) == 0 and int(s_array.sum()) > 0,
        }
        case = {
            "sample_id": sample_id,
            "source_key": target_id,
            "target_id": target_id,
            "lineage_root_id": targets[target_id]["lineage_root_id"],
            "operation_family": operation_family,
            "operation_description": clause,
            "prompt": prompt,
            "seed": seed,
            "runtime": runtime,
            "comparison": compare(source, output),
            "causal_mask": relative(root, causal_path),
            "causal_mask_source": causal_source,
            "semantic_support_candidate": relative(root, support_path),
            "semantic_support_stats": support_stats,
            "delta_preview": relative(root, delta_path),
            "causal_mask_overlay": relative(root, m_overlay_path),
            "semantic_support_overlay": relative(root, s_overlay_path),
            "m_equals_s": sha256_file(causal_path) == sha256_file(support_path),
            "containment": containment,
            "artifacts": artifacts,
            "machine_gate": "pass_candidate" if containment["machine_pass"] else "fail",
            "human_semantic_support_verdict": "pending",
        }
        p5_cases.append(case)
        record = {
            "schema_version": "fhv2_pilot_diagnostic_record_v2",
            "run_id": RUN_ID,
            "sample_id": sample_id,
            "part": 5,
            "history_label": "i2i_global_local_semantic",
            "sample_role": "pilot_only",
            "quota_credit": 0,
            "formal_admission": False,
            "source": {"target_id": target_id, "path": targets[target_id]["source_path"], "sha256": targets[target_id]["source_sha256"]},
            "model": {"id": MODEL_ID, "revision": MODEL_REVISION},
            "recipe": {"operation_family": operation_family, "prompt": prompt, "seed": seed, "steps": STEPS, "guidance": GUIDANCE},
            "dense_labels": {"M": relative(root, causal_path), "S_candidate": relative(root, support_path), "m_equals_s": case["m_equals_s"]},
            "annotation_containment": containment,
            "artifacts": artifacts,
        }
        case["record"] = write_record(root, record)
        append_jsonl(
            root / "attempts/attempt_ledger.jsonl",
            attempt_record(
                attempt_id=f"p5:{sample_id}:a1",
                stage="flux2_klein_local_semantic_edit_qualification",
                status="completed",
                inputs=[
                    {"role": "source", "path": targets[target_id]["source_path"], "sha256": targets[target_id]["source_sha256"]},
                    {"role": "causal_mask_M", "path": relative(root, causal_path), "sha256": sha256_file(causal_path)},
                ],
                outputs=[
                    *[{"role": role, "path": value["path"], "sha256": value["file_sha256"]} for role, value in artifacts.items()],
                    {"role": "semantic_support_S_candidate", "path": relative(root, support_path), "sha256": sha256_file(support_path)},
                ],
                recipe={"model_id": MODEL_ID, "revision": MODEL_REVISION, "operation_family": operation_family, "prompt": prompt, "seed": seed, "steps": STEPS, "guidance": GUIDANCE, "geometry": [1024, 1024], "containment_tolerance_px": 18, "device": device},
            ),
        )

    p4_sheet = make_sheet(root, 4, p4_cases, source_by_id)
    p5_sheet = make_sheet(root, 5, p5_cases, source_by_id)
    trace = {
        "schema_version": "fhv2_flux2_p3_p4_p5_trace_v2",
        "run_id": RUN_ID,
        "model": {"id": MODEL_ID, "revision": MODEL_REVISION},
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "torch": torch.__version__,
            "diffusers": version("diffusers"),
            "transformers": version("transformers"),
            "device": device,
            "gpu_name": torch.cuda.get_device_name(args.gpu),
            "model_load_seconds": load_seconds,
        },
        "configuration": {"steps": STEPS, "guidance": GUIDANCE, "production_size": PRODUCTION_SIZE, "detector_size": DETECTOR_SIZE},
        "p3": {"cases": p3_cases},
        "p4": {"cases": p4_cases, "contact_sheet": p4_sheet},
        "p5": {"cases": p5_cases, "contact_sheet": p5_sheet},
        "quota_credit": 0,
        "formal_admission": False,
        "finished_at": utc_now(),
    }
    write_json(output_trace, trace)
    write_jsonl(root / "manifests/p3_generated_assets_v2.jsonl", p3_cases)
    print(json.dumps({"p3": len(p3_cases), "p4": len(p4_cases), "p5": len(p5_cases), "trace": str(output_trace)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

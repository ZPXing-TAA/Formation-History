#!/usr/bin/env python3
"""Run the frozen 16-anchor FLUX.2 Klein Part 4/5 joint qualification pilot."""

from __future__ import annotations

import argparse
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
from PIL import Image, ImageDraw, ImageOps

from run_flux2_klein_capability import (
    DETECTOR_SIZE,
    DIFFUSERS_REVISION,
    GUIDANCE,
    MODEL_ID,
    MODEL_REVISION,
    PRODUCTION_SIZE,
    RUN_ID,
    STEPS,
    artifact_pair,
    base_record,
    call_pipeline,
    comparison_metrics,
    now,
    relative,
    save_png,
    sha_file,
    write_record,
)


P4_EXPERIMENT_ID = "p4_flux2_klein_16anchor_qualification_v1"
P5_EXPERIMENT_ID = "p5_flux2_klein_16anchor_four_operation_qualification_v1"
SEED_BASE = 202607264500
P4_PROMPT = (
    "Re-render this exact photograph in realistic soft overcast late-afternoon light with a subtle neutral filmic color grade. "
    "Preserve every subject and object, their count, identity, geometry, text, spatial relations, camera viewpoint, and composition. "
    "Do not add, remove, replace, move, or reshape anything. Return one complete independent raster."
)


P5_TASKS = [
    ("attribute_modify", "Change only the orange-red leaves in the upper-left tree canopy to vivid crimson red; preserve every other leaf, branch and background detail.", [0.00, 0.00, 0.76, 0.68]),
    ("entity_add", "Add exactly one small closed red umbrella standing on the open lawn near the lower center; change nothing else.", [0.38, 0.56, 0.67, 0.88]),
    ("entity_remove", "Remove only the single round trimmed bush nearest the center of the garden and reconstruct the matching lawn behind it; change nothing else.", [0.37, 0.50, 0.65, 0.76]),
    ("entity_replace", "Replace only the prominent central upright desert rock with a weathered dark metal abstract sculpture of similar size; change nothing else.", [0.30, 0.16, 0.72, 0.72]),
    ("attribute_modify", "Change only the red tulip blossoms near the upper center to deep blue; preserve stems, onions, signs and all other produce.", [0.16, 0.16, 0.72, 0.70]),
    ("attribute_modify", "Change only the orange gerbera flower petals near the center to purple; preserve the bouquet composition and all other flowers.", [0.16, 0.14, 0.82, 0.83]),
    ("entity_add", "Add exactly one small red sailboat on the open water near the center; preserve the coast, rocks, waves and sky.", [0.33, 0.35, 0.68, 0.68]),
    ("entity_remove", "Remove only the man in the white shirt standing on the right side of the doorway and reconstruct the doorway behind him; preserve every other person.", [0.47, 0.25, 0.86, 0.91]),
    ("entity_add", "Add exactly one small red expedition tent on the open snow near the lower center; preserve the mountains, snow and sky.", [0.35, 0.55, 0.68, 0.86]),
    ("entity_replace", "Replace only the wooden balcony on the right-hand building with a modern transparent glass balcony of the same size; preserve both buildings.", [0.47, 0.16, 0.96, 0.80]),
    ("entity_remove", "Remove only the brown horse nearest the center-right and reconstruct the ground and fence visible behind it; preserve all other horses.", [0.40, 0.25, 0.83, 0.79]),
    ("entity_replace", "Replace only the central green-shuttered rectangular window with one round stained-glass window occupying the same wall area; preserve the stone wall and foliage.", [0.23, 0.18, 0.80, 0.82]),
    ("entity_add", "Add exactly one small red canoe floating on the lake near the lower center; preserve the reeds, mountains, water and sky.", [0.30, 0.50, 0.70, 0.82]),
    ("attribute_modify", "Change only the visible lake water from green to deep blue; preserve the flowering branch, distant object, reflections and composition.", [0.00, 0.00, 1.00, 1.00]),
    ("entity_replace", "Replace only the framed gold artwork at the center with a framed landscape oil painting of the same dimensions; preserve wall, lights and frame position.", [0.20, 0.10, 0.82, 0.88]),
    ("entity_remove", "Remove only the large blue backpack worn by the foreground person and reconstruct the person's clothing behind it; preserve every person and the shop.", [0.45, 0.34, 0.96, 1.00]),
]


def normalize(path: Path) -> Image.Image:
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    return ImageOps.fit(
        image,
        (PRODUCTION_SIZE, PRODUCTION_SIZE),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )


def contact_sheet(rows: list[dict], source_by_id: dict[str, Image.Image], output_key: str, path: Path) -> None:
    tile = 240
    sheet = Image.new("RGB", (4 * (tile * 2 + 16), 4 * (tile + 42)), "white")
    draw = ImageDraw.Draw(sheet)
    for index, row in enumerate(rows):
        source = source_by_id[row["anchor_id"]].copy()
        output = Image.open(row[output_key]["relative_path_abs"]).convert("RGB")
        source.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        output.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x = (index % 4) * (tile * 2 + 16)
        y = (index // 4) * (tile + 42)
        sheet.paste(source, (x, y))
        sheet.paste(output, (x + tile + 4, y))
        label = f"{index + 1:02d} {row.get('operation', 'global')}"
        draw.text((x + 4, y + tile + 5), label, fill="black")
        draw.text((x + 4, y + tile + 21), row["lineage_group_id"][:34], fill="black")
    save_png(sheet, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--anchor-manifest", type=Path, required=True)
    parser.add_argument("--model-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=1)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    anchors = [json.loads(line) for line in args.anchor_manifest.read_text().splitlines() if line.strip()]
    if len(anchors) != 16:
        raise ValueError(f"expected 16 anchors, got {len(anchors)}")
    started_at = now()
    device = f"cuda:{args.gpu}"
    torch.cuda.set_device(args.gpu)
    load_started = time.perf_counter()
    pipe = Flux2KleinPipeline.from_pretrained(args.model_path.resolve(), dtype=torch.bfloat16, local_files_only=True)
    pipe.to(device)
    torch.cuda.synchronize(device)
    load_seconds = time.perf_counter() - load_started

    sources: dict[str, Image.Image] = {}
    source_details: dict[str, dict] = {}
    p4_cases: list[dict] = []
    p5_cases: list[dict] = []
    for index, anchor in enumerate(anchors):
        anchor_id = anchor["anchor_id"]
        source_path = Path(anchor["source_record"]["path"])
        source = normalize(source_path)
        sources[anchor_id] = source
        source_output_path = root / "shared" / "joint_16_inputs_1024" / f"anchor_{index + 1:02d}.png"
        source_artifact = save_png(source, source_output_path)
        source_details[anchor_id] = {
            "anchor_id": anchor_id,
            "lineage_group_id": anchor["lineage_group_id"],
            "source_dataset": anchor["source_dataset"],
            "source_path": str(source_path),
            "source_file_sha256": sha_file(source_path),
            "normalized_path": relative(root, source_output_path),
            "normalized_sha256": source_artifact["file_sha256"],
        }

        p4_seed = SEED_BASE + index
        p4_output, p4_runtime = call_pipeline(pipe, device, P4_PROMPT, p4_seed, source)
        p4_sample_id = f"pilot_p4_flux2klein_joint16_{index + 1:02d}"
        p4_master, p4_detector = artifact_pair(root, 4, p4_sample_id, p4_output)
        p4_record = base_record(4, p4_sample_id, P4_PROMPT, p4_seed, 1, p4_master, p4_detector)
        p4_record.update({
            "history_label": "i2i_global",
            "source": source_details[anchor_id],
            "anchor_id": anchor_id,
            "lineage_group_id": anchor["lineage_group_id"],
            "qa_status": "pending_joint_visual_audit",
        })
        p4_record_path = write_record(root, p4_record)
        p4_master["relative_path_abs"] = str(root / p4_master["relative_path"])
        p4_cases.append({
            **source_details[anchor_id],
            "seed": p4_seed,
            "runtime": p4_runtime,
            "comparison": comparison_metrics(source, p4_output),
            "master": p4_master,
            "detector": p4_detector,
            "record": relative(root, p4_record_path),
        })

        operation, clause, roi = P5_TASKS[index]
        p5_prompt = (
            "Edit this exact photograph with one atomic local semantic change. " + clause + " "
            "Return one complete independent raster. Do not crop, paste back source pixels, or perform a second edit."
        )
        p5_seed = SEED_BASE + 100 + index
        p5_output, p5_runtime = call_pipeline(pipe, device, p5_prompt, p5_seed, source)
        p5_sample_id = f"pilot_p5_flux2klein_joint16_{index + 1:02d}_{operation}"
        p5_master, p5_detector = artifact_pair(root, 5, p5_sample_id, p5_output)
        envelope = Image.new("L", (PRODUCTION_SIZE, PRODUCTION_SIZE), 0)
        draw = ImageDraw.Draw(envelope)
        xyxy = [int(value * PRODUCTION_SIZE) for value in roi]
        draw.rectangle(tuple(xyxy), fill=255)
        envelope_path = root / "p5" / "labels_1024" / f"{p5_sample_id}_pre_edit_envelope.png"
        save_png(envelope, envelope_path)
        p5_record = base_record(5, p5_sample_id, p5_prompt, p5_seed, 1, p5_master, p5_detector)
        p5_record.update({
            "history_label": "i2i_global_local_semantic",
            "source": source_details[anchor_id],
            "anchor_id": anchor_id,
            "lineage_group_id": anchor["lineage_group_id"],
            "operation_family": operation,
            "pre_edit_target_envelope_normalized_xyxy": roi,
            "pre_edit_target_envelope_asset": relative(root, envelope_path),
            "annotation_policy": "p5_annotation_v2",
            "containment_tolerance_px_1024": 18,
            "qa_status": "pending_joint_visual_audit_and_s_annotation",
        })
        p5_record_path = write_record(root, p5_record)
        p5_master["relative_path_abs"] = str(root / p5_master["relative_path"])
        p5_cases.append({
            **source_details[anchor_id],
            "operation": operation,
            "prompt": p5_prompt,
            "target_roi": roi,
            "seed": p5_seed,
            "runtime": p5_runtime,
            "comparison": comparison_metrics(source, p5_output, roi),
            "master": p5_master,
            "detector": p5_detector,
            "record": relative(root, p5_record_path),
            "envelope": relative(root, envelope_path),
        })

    p4_sheet = root / "p4" / "qa" / "p4_flux2_klein_joint16_source_output_sheet.png"
    p5_sheet = root / "p5" / "qa" / "p5_flux2_klein_joint16_source_output_sheet.png"
    p4_sheet.parent.mkdir(parents=True, exist_ok=True)
    p5_sheet.parent.mkdir(parents=True, exist_ok=True)
    contact_sheet(p4_cases, sources, "master", p4_sheet)
    contact_sheet(p5_cases, sources, "master", p5_sheet)
    for cases in (p4_cases, p5_cases):
        for case in cases:
            case["master"].pop("relative_path_abs", None)

    raw = {
        "schema_version": "fh_v2_joint_p4_p5_qualification_raw_v1",
        "run_id": RUN_ID,
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "diffusers_git_revision": DIFFUSERS_REVISION,
        "started_at": started_at,
        "finished_at": now(),
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "torch": torch.__version__,
            "diffusers": version("diffusers"),
            "transformers": version("transformers"),
            "pillow": version("Pillow"),
            "device": device,
            "gpu_name": torch.cuda.get_device_name(args.gpu),
            "load_elapsed_seconds": load_seconds,
        },
        "configuration": {
            "anchors": 16,
            "production_canvas": [PRODUCTION_SIZE, PRODUCTION_SIZE],
            "detector_canvas": [DETECTOR_SIZE, DETECTOR_SIZE],
            "steps": STEPS,
            "guidance": GUIDANCE,
            "quota_credit": 0,
            "split_name": "pending_split",
        },
        "p4": {"experiment_id": P4_EXPERIMENT_ID, "prompt": P4_PROMPT, "cases": p4_cases, "contact_sheet": relative(root, p4_sheet)},
        "p5": {"experiment_id": P5_EXPERIMENT_ID, "cases": p5_cases, "contact_sheet": relative(root, p5_sheet)},
        "formal_admission": False,
    }
    trace_path = root / "shared" / "traces" / "flux2_klein_joint_p4_p5_16_raw_v1.json"
    trace_path.write_text(json.dumps(raw, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "trace": str(trace_path),
        "p4_cases": len(p4_cases),
        "p5_cases": len(p5_cases),
        "p4_mean_seconds": float(np.mean([c["runtime"]["elapsed_seconds"] for c in p4_cases])),
        "p5_mean_seconds": float(np.mean([c["runtime"]["elapsed_seconds"] for c in p5_cases])),
        "p4_sheet": str(p4_sheet),
        "p5_sheet": str(p5_sheet),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

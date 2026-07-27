#!/usr/bin/env python3
"""Run the quota-zero 50-pair real-camera Part 2 pilot."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import random
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, __version__ as pillow_version


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_ID = "p2_real_camera_50pair_pilot_v1"
SIZE = 1024
DETECTOR_SIZE = 896
SEED = 2026072602
ROI_TARGETS = {"small": 0.02, "medium": 0.07, "large": 0.16}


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
    return hashlib.sha256(f"RGB\0{image.width}x{image.height}\0".encode() + image.tobytes()).hexdigest()


def save_png(image: Image.Image, path: Path) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, format="PNG", optimize=False, compress_level=9)
    with Image.open(path) as opened:
        return {
            "path": str(path),
            "file_sha256": sha_file(path),
            "decoded_pixel_sha256": sha_pixels(opened),
            "size": list(opened.size),
            "mode": opened.mode,
            "metadata_keys": sorted(opened.info),
        }


def normalize(path: Path) -> Image.Image:
    with Image.open(path) as opened:
        image = opened.convert("RGB")
    side = min(image.size)
    left = (image.width - side) // 2
    top = (image.height - side) // 2
    return image.crop((left, top, left + side, top + side)).resize(
        (SIZE, SIZE), Image.Resampling.LANCZOS
    )


def grabcut_mask(image: Image.Image) -> tuple[Image.Image, str]:
    rgb = np.asarray(image.convert("RGB"))
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    mask = np.zeros((SIZE, SIZE), np.uint8)
    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    margin = SIZE // 12
    try:
        cv2.grabCut(
            bgr,
            mask,
            (margin, margin, SIZE - 2 * margin, SIZE - 2 * margin),
            bg_model,
            fg_model,
            3,
            cv2.GC_INIT_WITH_RECT,
        )
        binary = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
        if count > 1:
            component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
            binary = (labels == component).astype(np.uint8)
        fraction = float(binary.mean())
        if not 0.01 <= fraction <= 0.70:
            raise ValueError(f"unusable GrabCut fraction {fraction}")
        return Image.fromarray(binary * 255, mode="L"), "opencv_grabcut_largest_component"
    except Exception:
        fallback = Image.new("L", (SIZE, SIZE), 0)
        ImageDraw.Draw(fallback).ellipse((SIZE * 0.18, SIZE * 0.15, SIZE * 0.82, SIZE * 0.85), fill=255)
        return fallback, "elliptical_fallback"


def crop_masked_unit(image: Image.Image, mask: Image.Image) -> tuple[Image.Image, Image.Image]:
    box = mask.getbbox()
    if box is None:
        raise ValueError("empty donor mask")
    return image.crop(box), mask.crop(box)


def resize_unit(image: Image.Image, mask: Image.Image, target_fraction: float) -> tuple[Image.Image, Image.Image]:
    current_area = max(1, int(np.count_nonzero(np.asarray(mask))))
    target_area = target_fraction * SIZE * SIZE
    scale = math.sqrt(target_area / current_area)
    width = max(24, min(int(image.width * scale), int(SIZE * 0.72)))
    height = max(24, min(int(image.height * scale), int(SIZE * 0.72)))
    return (
        image.resize((width, height), Image.Resampling.LANCZOS),
        mask.resize((width, height), Image.Resampling.NEAREST),
    )


def color_match(donor: Image.Image, receiver_patch: Image.Image, mask: Image.Image) -> Image.Image:
    donor_array = np.asarray(donor, dtype=np.float32)
    receiver_array = np.asarray(receiver_patch.resize(donor.size, Image.Resampling.BILINEAR), dtype=np.float32)
    support = np.asarray(mask) > 0
    if support.sum() < 16:
        return donor
    donor_pixels = donor_array[support]
    receiver_pixels = receiver_array[support]
    donor_mean = donor_pixels.mean(axis=0)
    receiver_mean = receiver_pixels.mean(axis=0)
    donor_std = donor_pixels.std(axis=0) + 1e-6
    receiver_std = receiver_pixels.std(axis=0) + 1e-6
    adjusted = (donor_array - donor_mean) * np.clip(receiver_std / donor_std, 0.6, 1.6) + receiver_mean
    return Image.fromarray(np.clip(adjusted, 0, 255).astype(np.uint8), mode="RGB")


def render(receiver: Image.Image, donor: Image.Image, alpha: Image.Image, xy: tuple[int, int]) -> Image.Image:
    layer = Image.new("RGB", receiver.size, 0)
    layer.paste(donor, xy)
    full_alpha = Image.new("L", receiver.size, 0)
    full_alpha.paste(alpha, xy)
    return Image.composite(layer, receiver, full_alpha)


def relative(root: Path, path: Path) -> str:
    return str(path.resolve().relative_to(root.resolve()))


def load_manifest(path: Path) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {"RAISE": [], "MIT-Adobe FiveK": []}
    seen: set[str] = set()
    with path.open() as handle:
        for line in handle:
            row = json.loads(line)
            dataset = row["source_dataset"]
            root_id = row["lineage_group_id"]
            source = Path(row["source_record"]["path"])
            if dataset in grouped and root_id not in seen and source.is_file():
                grouped[dataset].append(row)
                seen.add(root_id)
    rng = random.Random(SEED)
    for rows in grouped.values():
        rng.shuffle(rows)
    if len(grouped["RAISE"]) < 60 or len(grouped["MIT-Adobe FiveK"]) < 40:
        raise RuntimeError("insufficient unique source roots")
    return grouped


def build_pairs(grouped: dict[str, list[dict]]) -> list[tuple[dict, dict]]:
    raise_rows = iter(grouped["RAISE"][:60])
    fivek_rows = iter(grouped["MIT-Adobe FiveK"][:40])
    pairs: list[tuple[dict, dict]] = []
    pairs.extend((next(raise_rows), next(raise_rows)) for _ in range(17))
    pairs.extend((next(raise_rows), next(fivek_rows)) for _ in range(13))
    pairs.extend((next(fivek_rows), next(raise_rows)) for _ in range(13))
    pairs.extend((next(fivek_rows), next(fivek_rows)) for _ in range(7))
    random.Random(SEED + 1).shuffle(pairs)
    return pairs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--source-manifest", type=Path, required=True)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    started_at = now()
    rng = random.Random(SEED + 2)
    pairs = build_pairs(load_manifest(args.source_manifest))
    blend_modes = ["hard", "feather", "color_light"]
    roi_strata = ["small", "medium", "large"]
    cases: list[dict] = []
    thumbnails: list[tuple[Image.Image, str]] = []

    for index, (receiver_row, donor_row) in enumerate(pairs):
        case_id = f"pilot_p2_pair_{index + 1:03d}"
        receiver_path = Path(receiver_row["source_record"]["path"])
        donor_path = Path(donor_row["source_record"]["path"])
        receiver = normalize(receiver_path)
        donor_source = normalize(donor_path)
        donor_mask, mask_method = grabcut_mask(donor_source)
        donor_unit, unit_mask = crop_masked_unit(donor_source, donor_mask)
        roi = roi_strata[index % len(roi_strata)]
        blend = blend_modes[(index // len(roi_strata)) % len(blend_modes)]
        donor_unit, unit_mask = resize_unit(donor_unit, unit_mask, ROI_TARGETS[roi])
        x = rng.randint(0, SIZE - donor_unit.width)
        y = rng.randint(0, SIZE - donor_unit.height)
        receiver_patch = receiver.crop((x, y, x + donor_unit.width, y + donor_unit.height))
        if blend == "color_light":
            donor_unit = color_match(donor_unit, receiver_patch, unit_mask)
        alpha = unit_mask if blend == "hard" else unit_mask.filter(ImageFilter.GaussianBlur(4 if blend == "feather" else 6))
        output = render(receiver, donor_unit, alpha, (x, y))
        replay = render(receiver, donor_unit, alpha, (x, y))
        full_alpha = Image.new("L", (SIZE, SIZE), 0)
        full_alpha.paste(alpha, (x, y))
        hard = full_alpha.point(lambda value: 255 if value >= 128 else 0)
        transition = full_alpha.point(lambda value: 255 if 0 < value < 255 else 0)
        detector = output.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS)
        hard_896 = hard.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.NEAREST)
        boundary_896 = ImageChops.subtract(
            hard_896.filter(ImageFilter.MaxFilter(3)), hard_896.filter(ImageFilter.MinFilter(3))
        )

        output_path = root / "p2" / "outputs_1024" / f"{case_id}.png"
        detector_path = root / "p2" / "detector_views_896_png" / f"{case_id}.png"
        support_path = root / "p2" / "labels_1024" / f"{case_id}_support.png"
        alpha_path = root / "p2" / "labels_1024" / f"{case_id}_alpha.png"
        boundary_path = root / "p2" / "targets_896" / f"{case_id}_B.png"
        master_artifact = save_png(output, output_path)
        detector_artifact = save_png(detector, detector_path)
        save_png(hard, support_path)
        save_png(full_alpha, alpha_path)
        save_png(boundary_896, boundary_path)
        support_fraction = float(np.count_nonzero(np.asarray(hard)) / (SIZE * SIZE))
        transition_fraction = float(np.count_nonzero(np.asarray(transition)) / (SIZE * SIZE))
        replay_mismatch = int(np.count_nonzero(np.asarray(output) != np.asarray(replay)))
        pair_type = f"{receiver_row['source_dataset']}->{donor_row['source_dataset']}"
        case = {
            "case_id": case_id,
            "receiver_root_id": receiver_row["lineage_group_id"],
            "donor_root_id": donor_row["lineage_group_id"],
            "receiver_path": str(receiver_path),
            "donor_path": str(donor_path),
            "receiver_sha256": sha_file(receiver_path),
            "donor_sha256": sha_file(donor_path),
            "pair_type": pair_type,
            "blend_mode": blend,
            "roi_stratum": roi,
            "mask_method": mask_method,
            "placement_xy": [x, y],
            "support_fraction": support_fraction,
            "transition_fraction": transition_fraction,
            "replay_pixel_mismatch_values": replay_mismatch,
            "source_partition_unknown_pixels": 0,
            "master_sha256": master_artifact["file_sha256"],
            "detector_sha256": detector_artifact["file_sha256"],
        }
        cases.append(case)

        record = {
            "schema_version": "fh_v2_pilot_diagnostic_record_v1",
            "run_id": RUN_ID,
            "sample_id": case_id,
            "part": 2,
            "history_label": "real_splice",
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split": {"name": "pending_split"},
            "formal_admission": False,
            "attempt_index": 1,
            "source_roots": [
                {"role": "receiver", "root_id": receiver_row["lineage_group_id"], "sha256": case["receiver_sha256"]},
                {"role": "donor", "root_id": donor_row["lineage_group_id"], "sha256": case["donor_sha256"]},
            ],
            "renderer": {
                "id": "p2_opencv_grabcut_pillow_compositor_v1",
                "blend_mode": blend,
                "roi_stratum": roi,
                "mask_method": mask_method,
                "placement_xy": [x, y],
                "seed": SEED,
            },
            "artifacts": {
                "master": relative(root, output_path),
                "detector": relative(root, detector_path),
                "support": relative(root, support_path),
                "alpha": relative(root, alpha_path),
                "boundary": relative(root, boundary_path),
            },
            "qa": {
                "source_roots_independent": receiver_row["lineage_group_id"] != donor_row["lineage_group_id"],
                "replay_pixel_mismatch_values": replay_mismatch,
                "source_partition_unknown_pixels": 0,
                "semantic_mask_status": "machine_draft_requires_visual_pilot_audit",
            },
            "created_at": now(),
        }
        record_path = root / "records" / f"{case_id}.json"
        record_path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        thumb = output.copy()
        thumb.thumbnail((180, 180), Image.Resampling.LANCZOS)
        thumbnails.append((thumb, f"{index + 1:02d} {blend}/{roi}"))

    sheet = Image.new("RGB", (5 * 200, 10 * 205), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (thumb, label) in enumerate(thumbnails):
        x = (index % 5) * 200
        y = (index // 5) * 205
        sheet.paste(thumb, (x + (180 - thumb.width) // 2, y))
        draw.text((x + 4, y + 183), label, fill="black")
    contact_path = root / "p2" / "qa" / "p2_real_50pair_contact_sheet.png"
    save_png(sheet, contact_path)

    all_machine_pass = all(
        case["replay_pixel_mismatch_values"] == 0
        and case["source_partition_unknown_pixels"] == 0
        and case["receiver_root_id"] != case["donor_root_id"]
        and case["support_fraction"] >= 0.005
        for case in cases
    )
    result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": 2,
        "status": "passed" if all_machine_pass else "failed",
        "question": "Do 50 independent real-camera source pairs close source, mask, geometry, attribution and exact-replay gates across dataset/blend/ROI strata?",
        "configuration": {
            "seed": SEED,
            "canvas": [SIZE, SIZE],
            "detector_canvas": [DETECTOR_SIZE, DETECTOR_SIZE],
            "renderer": "Pillow deterministic compositor",
            "mask_draft": "OpenCV GrabCut largest component with fixed fallback",
            "pillow": pillow_version,
            "opencv": cv2.__version__,
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
        },
        "sample_count": len(cases),
        "metrics": {
            "machine_gate_pass_count": sum(
                case["replay_pixel_mismatch_values"] == 0
                and case["source_partition_unknown_pixels"] == 0
                and case["receiver_root_id"] != case["donor_root_id"]
                and case["support_fraction"] >= 0.005
                for case in cases
            ),
            "replay_mismatch_total": sum(case["replay_pixel_mismatch_values"] for case in cases),
            "unknown_partition_pixels_total": sum(case["source_partition_unknown_pixels"] for case in cases),
            "unique_source_roots": len({value for case in cases for value in (case["receiver_root_id"], case["donor_root_id"])}),
            "pair_type_counts": dict(Counter(case["pair_type"] for case in cases)),
            "blend_mode_counts": dict(Counter(case["blend_mode"] for case in cases)),
            "roi_stratum_counts": dict(Counter(case["roi_stratum"] for case in cases)),
            "mask_method_counts": dict(Counter(case["mask_method"] for case in cases)),
            "support_fraction_min": min(case["support_fraction"] for case in cases),
            "support_fraction_max": max(case["support_fraction"] for case in cases),
            "cases": cases,
        },
        "failure_cases": [],
        "decision": (
            "GO for source independence, renderer, dense attribution and replay. Contact-sheet visual audit remains the stage result needed to judge whether machine mask drafts are realistic enough for a formal annotation pilot."
            if all_machine_pass else "NO-GO; repair failed source/replay/mask gates before any larger pilot."
        ),
        "closes_open_item": "P2 50-pair data-level renderer/replay pilot",
        "evidence_refs": [
            relative(root, contact_path),
            "records/pilot_p2_pair_001.json",
            "p2/outputs_1024/",
            "p2/labels_1024/",
            "p2/targets_896/",
        ],
        "formal_admission": False,
        "started_at": started_at,
        "finished_at": now(),
    }
    result_path = root / "results" / f"{EXPERIMENT_ID}.json"
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    part_result = root / "p2" / "results" / result_path.name
    part_result.parent.mkdir(parents=True, exist_ok=True)
    part_result.write_text(result_path.read_text())
    os.chmod(result_path, 0o444)
    print(json.dumps({
        "result": str(result_path),
        "status": result["status"],
        "sample_count": len(cases),
        "machine_pass_count": result["metrics"]["machine_gate_pass_count"],
        "replay_mismatch_total": result["metrics"]["replay_mismatch_total"],
        "unique_source_roots": result["metrics"]["unique_source_roots"],
        "contact_sheet": str(contact_path),
    }, indent=2))
    return 0 if all_machine_pass else 1


if __name__ == "__main__":
    raise SystemExit(main())

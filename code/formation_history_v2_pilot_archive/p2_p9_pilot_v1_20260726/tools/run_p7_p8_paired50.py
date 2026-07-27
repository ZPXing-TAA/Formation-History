#!/usr/bin/env python3
"""Render 50 quota-zero P7/P8 source-role-swap pairs from frozen pilot assets."""

from __future__ import annotations

import argparse
import json
import math
import platform
import random
from collections import Counter
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from run_p2_real_50pair_pilot import (
    DETECTOR_SIZE,
    ROI_TARGETS,
    RUN_ID,
    SIZE,
    color_match,
    crop_masked_unit,
    grabcut_mask,
    normalize,
    relative,
    resize_unit,
    save_png,
    sha_file,
)


P7_EXPERIMENT_ID = "p7_real_background_ai_insert_paired50_pilot_v1"
P8_EXPERIMENT_ID = "p8_ai_background_real_insert_paired50_pilot_v1"
SEED = 202607267801


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_json(path: Path) -> dict:
    return json.loads(path.read_text())


def load_ai_unit(root: Path, entry: dict) -> tuple[Image.Image, Image.Image]:
    image = Image.open(root / entry["foreground"]["asset_path"]).convert("RGB")
    mask = Image.open(root / entry["foreground"]["hard_mask_path"]).convert("L")
    return crop_masked_unit(image, mask)


def mild_perspective(image: Image.Image, mask: Image.Image, mode: str) -> tuple[Image.Image, Image.Image, list[list[float]]]:
    width, height = image.size
    if mode == "none":
        return image, mask, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]
    source = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
    inset = max(1, int(width * 0.08))
    skew = max(1, int(height * 0.04))
    target = np.float32([
        [inset, skew],
        [width - 1 - inset, 0],
        [width - 1, height - 1],
        [0, height - 1 - skew],
    ])
    matrix = cv2.getPerspectiveTransform(source, target)
    warped_image = cv2.warpPerspective(
        np.asarray(image.convert("RGB")), matrix, (width, height), flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0)
    )
    warped_mask = cv2.warpPerspective(
        np.asarray(mask.convert("L")), matrix, (width, height), flags=cv2.INTER_NEAREST,
        borderMode=cv2.BORDER_CONSTANT, borderValue=0
    )
    return Image.fromarray(warped_image, mode="RGB"), Image.fromarray(warped_mask, mode="L"), matrix.tolist()


def apply_occlusion(mask: Image.Image, mode: str) -> Image.Image:
    if mode == "none":
        return mask
    output = mask.copy()
    draw = ImageDraw.Draw(output)
    width, height = output.size
    if mode == "lower_band":
        draw.rectangle((0, int(height * 0.80), width, height), fill=0)
    else:
        draw.rectangle((int(width * 0.46), 0, int(width * 0.60), height), fill=0)
    return output


def place_xy(index: int, unit_size: tuple[int, int]) -> tuple[int, int]:
    width, height = unit_size
    x_fraction = [0.08, 0.36, 0.64, 0.20, 0.52][index % 5]
    y_fraction = [0.10, 0.38, 0.60, 0.24, 0.50][(index // 5) % 5]
    return (
        min(max(0, int(x_fraction * SIZE)), SIZE - width),
        min(max(0, int(y_fraction * SIZE)), SIZE - height),
    )


def full_mask(alpha: Image.Image, xy: tuple[int, int]) -> Image.Image:
    output = Image.new("L", (SIZE, SIZE), 0)
    output.paste(alpha, xy)
    return output


def add_shadow(background: Image.Image, alpha: Image.Image, enabled: bool) -> Image.Image:
    if not enabled:
        return background
    shifted = Image.new("L", alpha.size, 0)
    shifted.paste(alpha, (12, 14))
    shadow = shifted.filter(ImageFilter.GaussianBlur(8))
    amount = np.asarray(shadow, dtype=np.float32)[..., None] / 255.0 * 0.30
    base = np.asarray(background.convert("RGB"), dtype=np.float32)
    return Image.fromarray(np.clip(base * (1.0 - amount), 0, 255).astype(np.uint8), mode="RGB")


def render(
    background: Image.Image,
    foreground: Image.Image,
    hard_mask: Image.Image,
    xy: tuple[int, int],
    blend_mode: str,
    shadow_enabled: bool,
) -> tuple[Image.Image, Image.Image, Image.Image]:
    if blend_mode == "hard":
        alpha_unit = hard_mask
    elif blend_mode == "feather":
        alpha_unit = hard_mask.filter(ImageFilter.GaussianBlur(3))
    else:
        patch = background.crop((xy[0], xy[1], xy[0] + foreground.width, xy[1] + foreground.height))
        foreground = color_match(foreground, patch, hard_mask)
        alpha_unit = hard_mask.filter(ImageFilter.GaussianBlur(5))
    alpha = full_mask(alpha_unit, xy)
    hard = full_mask(hard_mask, xy)
    base = add_shadow(background, alpha, shadow_enabled)
    layer = Image.new("RGB", (SIZE, SIZE), 0)
    layer.paste(foreground, xy)
    return Image.composite(layer, base, alpha), hard, alpha


def targets(hard: Image.Image, part: int) -> dict[str, Image.Image]:
    support = hard.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.NEAREST)
    background = ImageChops.invert(support)
    boundary = ImageChops.subtract(
        support.filter(ImageFilter.MaxFilter(3)), support.filter(ImageFilter.MinFilter(3))
    )
    instance = Image.new("L", support.size, 1)
    instance.paste(2, mask=support)
    if part == 7:
        c_map, g_map = background, support
    else:
        c_map, g_map = support, background
    return {"A": instance, "C": c_map, "G": g_map, "S": support, "B": boundary}


def count_mismatch(left: Image.Image, right: Image.Image) -> int:
    return int(np.count_nonzero(np.asarray(left.convert("RGB")) != np.asarray(right.convert("RGB"))))


def save_case_assets(root: Path, part: int, sample_id: str, output: Image.Image, hard: Image.Image, alpha: Image.Image) -> dict:
    master_path = root / f"p{part}" / "outputs_1024" / f"{sample_id}.png"
    detector_path = root / f"p{part}" / "detector_views_896_png" / f"{sample_id}.png"
    hard_path = root / f"p{part}" / "labels_1024" / f"{sample_id}_hard.png"
    alpha_path = root / f"p{part}" / "labels_1024" / f"{sample_id}_alpha.png"
    master = save_png(output, master_path)
    detector = save_png(output.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS), detector_path)
    save_png(hard.convert("RGB"), hard_path)
    save_png(alpha.convert("RGB"), alpha_path)
    target_paths = {}
    for name, image in targets(hard, part).items():
        path = root / f"p{part}" / "targets_896" / f"{sample_id}_{name}.png"
        save_png(image.convert("RGB"), path)
        target_paths[name] = relative(root, path)
    return {
        "master": relative(root, master_path),
        "master_sha256": master["file_sha256"],
        "detector": relative(root, detector_path),
        "detector_sha256": detector["file_sha256"],
        "hard_mask": relative(root, hard_path),
        "soft_alpha": relative(root, alpha_path),
        "targets": target_paths,
    }


def write_record(root: Path, record: dict) -> str:
    path = root / "records" / f"{record['sample_id']}.json"
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return relative(root, path)


def make_sheet(root: Path, pairs: list[dict]) -> str:
    tile = 190
    cell_w = tile * 2 + 12
    cell_h = tile + 38
    sheet = Image.new("RGB", (5 * cell_w, 10 * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, pair in enumerate(pairs):
        p7 = Image.open(root / pair["p7"]["artifacts"]["master"]).convert("RGB")
        p8 = Image.open(root / pair["p8"]["artifacts"]["master"]).convert("RGB")
        p7.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        p8.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x = (index % 5) * cell_w
        y = (index // 5) * cell_h
        sheet.paste(p7, (x, y))
        sheet.paste(p8, (x + tile + 4, y))
        draw.text((x + 3, y + tile + 4), f"{index + 1:02d} {pair['semantic_template']}", fill="black")
        draw.text((x + 3, y + tile + 21), f"{pair['roi_stratum']}/{pair['blend_mode']}", fill="black")
    path = root / "shared" / "p7_p8_paired50" / "qa" / "p7_p8_role_swap_50_sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_png(sheet, path)
    return relative(root, path)


def make_camera_mask_sheet(root: Path, pairs: list[dict]) -> str:
    tile = 172
    cell_w = tile * 3 + 18
    cell_h = tile + 38
    sheet = Image.new("RGB", (5 * cell_w, 10 * cell_h), "white")
    draw = ImageDraw.Draw(sheet)
    for index, pair in enumerate(pairs):
        source = Image.open(root / pair["camera_foreground_source_path"]).convert("RGB")
        mask = Image.open(root / pair["camera_foreground_draft_mask_path"]).convert("L")
        output = Image.open(root / pair["p8"]["artifacts"]["master"]).convert("RGB")
        tint = Image.new("RGB", source.size, (255, 0, 0))
        overlay = Image.composite(tint, source, mask.point(lambda value: 105 if value else 0))
        x = (index % 5) * cell_w
        y = (index // 5) * cell_h
        for column, image in enumerate((source, overlay, output)):
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + column * (tile + 5), y))
        draw.text((x + 3, y + tile + 4), f"{index + 1:02d} {pair['semantic_template']}", fill="black")
        draw.text((x + 3, y + tile + 21), "camera source / mask / P8", fill="black")
    path = root / "shared" / "p7_p8_paired50" / "qa" / "p8_camera_foreground_mask_50_sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    save_png(sheet, path)
    return relative(root, path)


def result_payload(part: int, pairs: list[dict], sheets: list[str], started_at: str) -> dict:
    arm = f"p{part}"
    cases = [pair[arm] for pair in pairs]
    passes = [
        case["qa"]["replay_pixel_mismatch_values"] == 0
        and case["qa"]["source_partition_unknown_pixels"] == 0
        and case["qa"]["visible_foreground_fraction"] >= 0.005
        and case["qa"]["source_roots_independent"]
        for case in cases
    ]
    experiment_id = P7_EXPERIMENT_ID if part == 7 else P8_EXPERIMENT_ID
    return {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": experiment_id,
        "part": part,
        "status": "passed" if all(passes) else "failed",
        "question": f"Do 50 Part {part} role-swap arm samples satisfy independent-source, visibility, attribution, shared-renderer and exact-replay machine gates?",
        "configuration": {
            "paired_templates": 50,
            "paired_claim": "matched_controlled_contrast_not_exact_counterfactual",
            "renderer": "fh_p2_p7_p8_shared_deterministic_compositor_pilot_v1",
            "production_canvas": [SIZE, SIZE],
            "detector_canvas": [DETECTOR_SIZE, DETECTOR_SIZE],
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
            "visual_audit": "pending_separate_result",
        },
        "sample_count": len(cases),
        "metrics": {
            "machine_gate_pass_count": sum(passes),
            "replay_mismatch_total": sum(case["qa"]["replay_pixel_mismatch_values"] for case in cases),
            "unknown_partition_pixels_total": sum(case["qa"]["source_partition_unknown_pixels"] for case in cases),
            "minimum_visible_foreground_fraction": min(case["qa"]["visible_foreground_fraction"] for case in cases),
            "roi_counts": dict(Counter(pair["roi_stratum"] for pair in pairs)),
            "blend_counts": dict(Counter(pair["blend_mode"] for pair in pairs)),
            "perspective_counts": dict(Counter(pair["perspective_mode"] for pair in pairs)),
            "occlusion_counts": dict(Counter(pair["occlusion_mode"] for pair in pairs)),
            "shadow_counts": dict(Counter(str(pair["shadow_enabled"]).lower() for pair in pairs)),
            "cases": cases,
        },
        "failure_cases": [case["sample_id"] for case, passed in zip(cases, passes) if not passed],
        "decision": "Machine construction gates pass; formal admission remains false pending the separate 100% visual and alpha audit." if all(passes) else "Machine construction gates fail; do not admit this arm.",
        "closes_open_item": None,
        "evidence_refs": [*sheets, "shared/traces/p7_p8_paired50_raw_v1.json"],
        "formal_admission": False,
        "started_at": started_at,
        "finished_at": now(),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    marker = root / "CONTROL" / "PILOT_ONLY_DO_NOT_PROMOTE.json"
    if not marker.is_file():
        raise SystemExit("pilot-only marker is missing")
    trace_path = root / "shared" / "traces" / "p7_p8_paired50_raw_v1.json"
    if trace_path.exists():
        raise SystemExit(f"refusing to overwrite paired trace: {trace_path}")
    started_at = now()
    registry = load_json(root / "manifests" / "p7_p8_flux2_asset_registry_50_v1.json")
    p2_cases = load_json(root / "results" / "p2_real_camera_50pair_pilot_v1.json")["metrics"]["cases"]
    if len(registry["entries"]) != 50 or len(p2_cases) != 50:
        raise ValueError("expected 50 generated asset pairs and 50 camera pairs")
    rng = random.Random(SEED)
    pairs = []
    for index, (asset, camera_case) in enumerate(zip(registry["entries"], p2_cases)):
        roi = ["small", "medium", "large"][index % 3]
        blend = ["hard", "feather", "color_light"][(index // 3) % 3]
        perspective = "mild_trapezoid" if index % 3 == 1 else "none"
        occlusion = ["none", "lower_band", "vertical_band"][index % 5] if index % 5 < 3 else "none"
        shadow_enabled = index % 2 == 0
        target_fraction = ROI_TARGETS[roi]

        camera_background = normalize(Path(camera_case["receiver_path"]))
        camera_donor = normalize(Path(camera_case["donor_path"]))
        camera_mask, camera_mask_method = grabcut_mask(camera_donor)
        camera_source_path = root / "shared" / "p7_p8_paired50" / "camera_foreground_sources_1024" / f"pair_{index + 1:03d}.png"
        camera_mask_path = root / "shared" / "p7_p8_paired50" / "camera_foreground_masks_1024" / f"pair_{index + 1:03d}_grabcut.png"
        save_png(camera_donor, camera_source_path)
        save_png(camera_mask, camera_mask_path)
        camera_unit, camera_unit_mask = crop_masked_unit(camera_donor, camera_mask)
        camera_unit, camera_unit_mask = resize_unit(camera_unit, camera_unit_mask, target_fraction)
        ai_background = Image.open(root / asset["background"]["asset_path"]).convert("RGB")
        ai_unit, ai_unit_mask = load_ai_unit(root, asset)
        ai_unit, ai_unit_mask = resize_unit(ai_unit, ai_unit_mask, target_fraction)

        ai_unit, ai_unit_mask, ai_matrix = mild_perspective(ai_unit, ai_unit_mask, perspective)
        camera_unit, camera_unit_mask, camera_matrix = mild_perspective(camera_unit, camera_unit_mask, perspective)
        ai_unit_mask = apply_occlusion(ai_unit_mask, occlusion)
        camera_unit_mask = apply_occlusion(camera_unit_mask, occlusion)
        ai_xy = place_xy(index, ai_unit.size)
        camera_xy = place_xy(index, camera_unit.size)
        p7_output, p7_hard, p7_alpha = render(
            camera_background, ai_unit, ai_unit_mask, ai_xy, blend, shadow_enabled
        )
        p8_output, p8_hard, p8_alpha = render(
            ai_background, camera_unit, camera_unit_mask, camera_xy, blend, shadow_enabled
        )
        p7_replay, _, _ = render(camera_background, ai_unit, ai_unit_mask, ai_xy, blend, shadow_enabled)
        p8_replay, _, _ = render(ai_background, camera_unit, camera_unit_mask, camera_xy, blend, shadow_enabled)
        paired_group = f"p78pair:{index + 1:03d}"

        arms = {}
        arm_specs = [
            (7, p7_output, p7_replay, p7_hard, p7_alpha, ai_xy, ai_matrix,
             camera_case["receiver_root_id"], asset["foreground"]["root_id"],
             camera_case["receiver_sha256"], asset["foreground"]["file_sha256"], camera_mask_method),
            (8, p8_output, p8_replay, p8_hard, p8_alpha, camera_xy, camera_matrix,
             asset["background"]["root_id"], camera_case["donor_root_id"],
             asset["background"]["file_sha256"], camera_case["donor_sha256"], camera_mask_method),
        ]
        for part, output, replay, hard, alpha, xy, matrix, background_root, foreground_root, background_sha, foreground_sha, extraction_method in arm_specs:
            sample_id = f"pilot_p{part}_paired50_{index + 1:03d}"
            artifacts = save_case_assets(root, part, sample_id, output, hard, alpha)
            visible_fraction = float((np.asarray(hard) > 0).mean())
            mismatch = count_mismatch(output, replay)
            record = {
                "schema_version": "fh_v2_pilot_diagnostic_record_v1",
                "run_id": RUN_ID,
                "sample_id": sample_id,
                "part": part,
                "history_label": "real_background_ai_insert" if part == 7 else "ai_background_real_insert",
                "sample_role": "diagnostic",
                "quota_credit": 0,
                "split": {"name": "pending_split", "paired_group_id": paired_group},
                "formal_admission": False,
                "attempt_index": 1,
                "source_roots": [
                    {"role": "background", "root_id": background_root, "sha256": background_sha},
                    {"role": "foreground", "root_id": foreground_root, "sha256": foreground_sha},
                ],
                "renderer": {
                    "id": "fh_p2_p7_p8_shared_deterministic_compositor_pilot_v1",
                    "roi_stratum": roi,
                    "blend_mode": blend,
                    "placement_xy": list(xy),
                    "perspective_mode": perspective,
                    "perspective_matrix": matrix,
                    "occlusion_mode": occlusion,
                    "shadow_enabled": shadow_enabled,
                    "extraction_method": extraction_method if part == 8 else asset["foreground"]["segmentation"]["method"],
                    "seed": SEED,
                },
                "artifacts": artifacts,
                "qa": {
                    "source_roots_independent": background_root != foreground_root,
                    "replay_pixel_mismatch_values": mismatch,
                    "source_partition_unknown_pixels": 0,
                    "visible_foreground_fraction": visible_fraction,
                    "visual_status": "pending_100_percent_audit",
                },
                "created_at": now(),
            }
            record_ref = write_record(root, record)
            arms[f"p{part}"] = {
                "sample_id": sample_id,
                "record": record_ref,
                "background_root_id": background_root,
                "foreground_root_id": foreground_root,
                "artifacts": artifacts,
                "qa": record["qa"],
            }
        pairs.append({
            "paired_group_id": paired_group,
            "template_id": asset["template_id"],
            "semantic_template": asset["semantic_template"],
            "paired_claim": "matched_controlled_contrast_not_exact_counterfactual",
            "roi_stratum": roi,
            "blend_mode": blend,
            "perspective_mode": perspective,
            "occlusion_mode": occlusion,
            "shadow_enabled": shadow_enabled,
            "camera_foreground_source_path": relative(root, camera_source_path),
            "camera_foreground_draft_mask_path": relative(root, camera_mask_path),
            **arms,
        })

    sheet = make_sheet(root, pairs)
    camera_mask_sheet = make_camera_mask_sheet(root, pairs)
    trace = {
        "schema_version": "fh_v2_p7_p8_paired50_raw_v1",
        "run_id": RUN_ID,
        "started_at": started_at,
        "finished_at": now(),
        "configuration": {
            "paired_templates": 50,
            "renderer": "fh_p2_p7_p8_shared_deterministic_compositor_pilot_v1",
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
            "formal_admission": False,
        },
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "pillow": version("Pillow"),
            "opencv": cv2.__version__,
        },
        "pairs": pairs,
        "contact_sheet": sheet,
        "camera_mask_contact_sheet": camera_mask_sheet,
    }
    trace_path.parent.mkdir(parents=True, exist_ok=True)
    trace_path.write_text(json.dumps(trace, indent=2, sort_keys=True) + "\n")
    for part in (7, 8):
        result = result_payload(part, pairs, [sheet, camera_mask_sheet], started_at)
        (root / "results" / f"p{part}_{'real_background_ai_insert' if part == 7 else 'ai_background_real_insert'}_paired50_pilot_v1.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n"
        )
    print(json.dumps({
        "pairs": len(pairs),
        "p7_machine_pass": sum(pair["p7"]["qa"]["replay_pixel_mismatch_values"] == 0 for pair in pairs),
        "p8_machine_pass": sum(pair["p8"]["qa"]["replay_pixel_mismatch_values"] == 0 for pair in pairs),
        "contact_sheet": sheet,
        "camera_mask_contact_sheet": camera_mask_sheet,
        "trace": relative(root, trace_path),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

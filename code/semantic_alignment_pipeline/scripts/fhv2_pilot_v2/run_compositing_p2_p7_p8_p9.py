#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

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
)


SEED = 202607270789


@dataclass(frozen=True)
class Placement:
    x_center: float
    contact_y: float
    height_fraction: float
    support_surface: str
    placement_intent: str
    shadow_strength: float = 0.22


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def normalize(path: Path) -> Image.Image:
    image = Image.open(path).convert("RGB")
    if image.size == (PRODUCTION_SIZE, PRODUCTION_SIZE):
        return image
    return image.resize((PRODUCTION_SIZE, PRODUCTION_SIZE), Image.Resampling.LANCZOS)


def checkerboard_cutout(source: Image.Image, alpha: Image.Image) -> Image.Image:
    yy, xx = np.indices((PRODUCTION_SIZE, PRODUCTION_SIZE))
    board = np.where(((xx // 32) + (yy // 32)) % 2 == 0, 224, 168).astype(np.uint8)
    base = Image.fromarray(np.repeat(board[..., None], 3, axis=2), "RGB").convert("RGBA")
    rgba = source.convert("RGBA")
    rgba.putalpha(alpha)
    base.alpha_composite(rgba)
    return base.convert("RGB")


def color_match(unit: Image.Image, alpha: Image.Image, patch: Image.Image, policy: str) -> tuple[Image.Image, list[float]]:
    foreground = np.asarray(unit.convert("RGB"), dtype=np.float32)
    target = np.asarray(patch.resize(unit.size, Image.Resampling.BILINEAR), dtype=np.float32)
    support = np.asarray(alpha.convert("L")) >= 128
    if support.sum() < 32:
        return unit, [1.0, 1.0, 1.0]
    fg_mean = foreground[support].mean(axis=0) + 1e-6
    target_mean = target[support].mean(axis=0) + 1e-6
    if policy == "rgb_channel_mean_clamped":
        gains = np.clip(target_mean / fg_mean, 0.78, 1.22)
    elif policy == "luma_scalar_clamped":
        luma_weights = np.asarray([0.2126, 0.7152, 0.0722], dtype=np.float32)
        gain = float(np.clip((target_mean @ luma_weights) / (fg_mean @ luma_weights), 0.88, 1.12))
        gains = np.asarray([gain, gain, gain], dtype=np.float32)
    else:
        raise ValueError(f"unsupported color-match policy: {policy}")
    adjusted = np.clip(foreground * gains, 0, 255).astype(np.uint8)
    return Image.fromarray(adjusted, "RGB"), [float(value) for value in gains]


def extract_and_resize(source: Image.Image, alpha: Image.Image, height_fraction: float) -> tuple[Image.Image, Image.Image, Image.Image]:
    bbox = alpha.getbbox()
    if bbox is None:
        raise RuntimeError("empty component alpha")
    unit = source.crop(bbox)
    alpha_unit = alpha.crop(bbox)
    target_height = max(48, round(PRODUCTION_SIZE * height_fraction))
    scale = target_height / unit.height
    target_width = max(24, round(unit.width * scale))
    unit = unit.resize((target_width, target_height), Image.Resampling.LANCZOS)
    alpha_unit = alpha_unit.resize((target_width, target_height), Image.Resampling.LANCZOS)
    hard_unit = alpha_unit.point(lambda value: 255 if value >= 128 else 0)
    return unit, alpha_unit, hard_unit


def render_component(
    background: Image.Image,
    source: Image.Image,
    alpha: Image.Image,
    placement: Placement,
    color_policy: str,
) -> tuple[Image.Image, dict[str, Image.Image], dict[str, Any]]:
    unit, alpha_unit, hard_unit = extract_and_resize(source, alpha, placement.height_fraction)
    x0 = round(placement.x_center * PRODUCTION_SIZE - unit.width / 2)
    y0 = round(placement.contact_y * PRODUCTION_SIZE - unit.height)
    clipped = x0 < 0 or y0 < 0 or x0 + unit.width > PRODUCTION_SIZE or y0 + unit.height > PRODUCTION_SIZE
    if clipped:
        raise RuntimeError("placement clips the production canvas")
    patch = background.crop((x0, y0, x0 + unit.width, y0 + unit.height))
    adjusted, gains = color_match(unit, alpha_unit, patch, color_policy)
    full_alpha = Image.new("L", background.size, 0)
    full_alpha.paste(alpha_unit, (x0, y0))
    full_hard = Image.new("L", background.size, 0)
    full_hard.paste(hard_unit, (x0, y0))
    layer = Image.new("RGB", background.size, 0)
    layer.paste(adjusted, (x0, y0))
    shadow = Image.new("L", background.size, 0)
    shadow_draw = ImageDraw.Draw(shadow)
    contact_x = round(placement.x_center * PRODUCTION_SIZE)
    contact_y = round(placement.contact_y * PRODUCTION_SIZE)
    shadow_width = max(16, round(unit.width * 0.72))
    shadow_height = max(6, round(unit.height * 0.055))
    shadow_draw.ellipse(
        (contact_x - shadow_width // 2, contact_y - shadow_height // 2, contact_x + shadow_width // 2, contact_y + shadow_height // 2),
        fill=round(255 * placement.shadow_strength),
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(max(3, shadow_height // 2)))
    background_array = np.asarray(background.convert("RGB"), dtype=np.float32)
    shadow_amount = np.asarray(shadow, dtype=np.float32)[..., None] / 255.0
    shadowed = Image.fromarray(np.clip(background_array * (1.0 - shadow_amount), 0, 255).astype(np.uint8), "RGB")
    output = Image.composite(layer, shadowed, full_alpha)
    overlay = output.copy()
    draw = ImageDraw.Draw(overlay)
    draw.rectangle((x0, y0, x0 + unit.width, y0 + unit.height), outline=(255, 45, 35), width=4)
    draw.line((0, contact_y, PRODUCTION_SIZE, contact_y), fill=(30, 220, 90), width=3)
    draw.ellipse((contact_x - 7, contact_y - 7, contact_x + 7, contact_y + 7), fill=(30, 220, 90))
    return output, {
        "alpha": full_alpha,
        "hard": full_hard,
        "shadow": shadow,
        "placement_overlay": overlay,
        "foreground_cutout": checkerboard_cutout(source, alpha),
    }, {
        "placement_xy": [x0, y0],
        "placed_size": [unit.width, unit.height],
        "contact_point": [contact_x, contact_y],
        "support_surface": placement.support_surface,
        "placement_intent": placement.placement_intent,
        "color_match_gain_rgb": gains,
        "color_match_policy": color_policy,
        "perspective_transform": "identity_front_parallel_candidate",
        "occlusion_topology": "none_no_mask_holes",
        "shadow_policy": "separate_soft_contact_shadow_layer",
        "shadow_strength": placement.shadow_strength,
        "clipped": clipped,
    }


def pixel_mismatch(left: Image.Image, right: Image.Image) -> int:
    return int(np.count_nonzero(np.asarray(left.convert("RGB")) != np.asarray(right.convert("RGB"))))


def save_case(
    root: Path,
    part: int,
    sample_id: str,
    output: Image.Image,
    layers: dict[str, Image.Image],
) -> dict[str, Any]:
    master_path = root / f"p{part}/outputs_1024/{sample_id}.png"
    detector_path = root / f"p{part}/detector_views_896_png/{sample_id}.png"
    alpha_path = root / f"p{part}/labels_1024/{sample_id}_alpha.png"
    hard_path = root / f"p{part}/labels_1024/{sample_id}_support.png"
    shadow_path = root / f"p{part}/layers/{sample_id}_shadow.png"
    overlay_path = root / f"p{part}/evidence/{sample_id}_placement_overlay.png"
    foreground_path = root / f"p{part}/evidence/{sample_id}_foreground_cutout.png"
    master = save_png(output, master_path)
    detector = save_png(output.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS), detector_path)
    save_png(layers["alpha"], alpha_path)
    save_png(layers["hard"], hard_path)
    save_png(layers["shadow"], shadow_path)
    save_png(layers["placement_overlay"], overlay_path)
    save_png(layers["foreground_cutout"], foreground_path)
    support = layers["hard"].resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.NEAREST)
    boundary = ImageChops.subtract(
        support.filter(ImageFilter.MaxFilter(3)),
        support.filter(ImageFilter.MinFilter(3)),
    )
    support_896_path = root / f"p{part}/targets_896/{sample_id}_S.png"
    boundary_path = root / f"p{part}/targets_896/{sample_id}_B.png"
    save_png(support, support_896_path)
    save_png(boundary, boundary_path)
    return {
        "master": relative(root, master_path),
        "master_sha256": master["file_sha256"],
        "detector": relative(root, detector_path),
        "detector_sha256": detector["file_sha256"],
        "alpha": relative(root, alpha_path),
        "hard_support": relative(root, hard_path),
        "shadow_layer": relative(root, shadow_path),
        "placement_overlay": relative(root, overlay_path),
        "foreground_cutout": relative(root, foreground_path),
        "S_896": relative(root, support_896_path),
        "B_896": relative(root, boundary_path),
    }


def write_record(root: Path, case: dict[str, Any]) -> str:
    path = root / f"records/{case['sample_id']}.json"
    path.write_text(json.dumps(case, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return relative(root, path)


def make_sheet(root: Path, part: int, cases: list[dict[str, Any]], attempt_tag: str) -> str:
    tile = 230
    sheet = Image.new("RGB", (3 * tile, len(cases) * (tile + 34)), "white")
    draw = ImageDraw.Draw(sheet)
    for row, case in enumerate(cases):
        images = [
            Image.open(Path(case["background_path"])).convert("RGB"),
            Image.open(root / case["artifacts"]["placement_overlay"]).convert("RGB"),
            Image.open(root / case["artifacts"]["master"]).convert("RGB"),
        ]
        for column, image in enumerate(images):
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(image, (column * tile + (tile - image.width) // 2, row * (tile + 34)))
        y = row * (tile + 34) + tile + 3
        draw.text((3, y), f"{case['sample_id']} | background / overlay / composite", fill="black")
        draw.text((3, y + 15), f"machine={case['machine_gate']} replay={case['qa']['replay_mismatch_values']}", fill="black")
    path = root / f"p{part}/qa/p{part}_placement_review_v2_{attempt_tag}.png"
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--real-targets", type=Path, required=True)
    parser.add_argument("--real-segments", type=Path, required=True)
    parser.add_argument("--real-human-review", type=Path, required=True)
    parser.add_argument("--ai-targets", type=Path, required=True)
    parser.add_argument("--ai-segments", type=Path, required=True)
    parser.add_argument("--ai-human-review", type=Path, required=True)
    parser.add_argument("--source-candidates", type=Path, required=True)
    parser.add_argument("--p3-assets", type=Path, required=True)
    parser.add_argument("--attempt-tag", choices=("a1", "a2"), default="a2")
    parser.add_argument(
        "--color-policy",
        choices=("rgb_channel_mean_clamped", "luma_scalar_clamped"),
        default="luma_scalar_clamped",
    )
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    trace_path = root / "shared/traces" / f"compositing_p2_p7_p8_p9_v2_{args.attempt_tag}.json"
    if trace_path.exists():
        raise FileExistsError(trace_path)
    real_targets = {row["target_id"]: row for row in load_jsonl(args.real_targets)}
    real_segments = {row["target_id"]: row for row in load_jsonl(args.real_segments)}
    real_review = {row["target_id"]: row for row in load_jsonl(args.real_human_review)}
    ai_targets = {row["target_id"]: row for row in load_jsonl(args.ai_targets)}
    ai_segments = {row["target_id"]: row for row in load_jsonl(args.ai_segments)}
    ai_review = {row["target_id"]: row for row in load_jsonl(args.ai_human_review)}
    candidates = {row["candidate_id"]: row for row in load_jsonl(args.source_candidates)}
    p3_assets = {row["sample_id"]: row for row in load_jsonl(args.p3_assets)}

    def component(target_id: str) -> tuple[Image.Image, Image.Image, dict[str, Any]]:
        if target_id.startswith("real_"):
            if real_review[target_id]["human_portable_component_verdict"] != "pass":
                raise RuntimeError(f"real component did not pass human portability gate: {target_id}")
            target, segment = real_targets[target_id], real_segments[target_id]
            review_ref = str(args.real_human_review)
        else:
            if ai_review[target_id]["human_portable_component_verdict"] != "pass":
                raise RuntimeError(f"AI component did not pass human portability gate: {target_id}")
            target, segment = ai_targets[target_id], ai_segments[target_id]
            review_ref = str(args.ai_human_review)
        source = normalize(Path(target["source_path"]))
        alpha = Image.open(root / segment["artifacts"]["alpha_matte"]["path"]).convert("L")
        return source, alpha, {
            "target_id": target_id,
            "target_description": target["target_description"],
            "source_path": target["source_path"],
            "source_sha256": target["source_sha256"],
            "alpha_path": segment["artifacts"]["alpha_matte"]["path"],
            "mask_gate_ref": review_ref,
        }

    p3_backgrounds = {
        sample_id: root / p3_assets[sample_id]["artifacts"]["master"]["path"]
        for sample_id in ("p3_ai_bg_table", "p3_ai_bg_lawn")
    }
    p2_specs = (
        ("real_rose_01", "real_dog_01", Placement(0.72, 0.88, 0.28, "pavement region", "place the flower as an intentionally spliced foreground on the lower-right pavement")),
        ("real_photographer_01", "real_car_01", Placement(0.78, 0.93, 0.46, "street plane", "place the photographer standing on the street beside the car")),
        ("real_deer_01", "real_horse_01", Placement(0.40, 0.90, 0.38, "snow-covered ground", "place the deer on the snowy ground")),
        ("real_bird_01", "real_rose_01", Placement(0.78, 0.86, 0.18, "foreground foliage", "place the bird as a deliberately spliced foreground near the flower")),
    )
    p7_specs = (
        ("ai_vase_01", "c42_s04", Placement(0.36, 0.84, 0.30, "dining tabletop", "place the vase upright on the visible dining table")),
        ("ai_plant_01", "c42_s03", Placement(0.48, 0.84, 0.32, "dining tabletop", "place the potted plant upright on the visible dining table")),
    )
    p8_specs = (
        ("real_deer_01", "p3_ai_bg_lawn", Placement(0.70, 0.86, 0.34, "level park lawn", "place the deer standing on the lawn")),
        ("real_photographer_01", "p3_ai_bg_lawn", Placement(0.34, 0.90, 0.44, "level park lawn", "place the photographer on the lawn near the path")),
        ("real_bird_01", "p3_ai_bg_lawn", Placement(0.52, 0.84, 0.20, "level park lawn", "place the bird standing on the lawn")),
    )

    part_cases: dict[int, list[dict[str, Any]]] = {2: [], 7: [], 8: [], 9: []}

    def run_single(part: int, index: int, target_id: str, background_path: Path, placement: Placement, history_label: str) -> dict[str, Any]:
        source, alpha, component_meta = component(target_id)
        background = normalize(background_path)
        output, layers, placement_meta = render_component(background, source, alpha, placement, args.color_policy)
        replay, _, _ = render_component(background, source, alpha, placement, args.color_policy)
        sample_id = f"p{part}_{args.attempt_tag}_{index:02d}_{target_id}"
        artifacts = save_case(root, part, sample_id, output, layers)
        visible_fraction = float((np.asarray(layers["hard"]) > 0).mean())
        replay_mismatch = pixel_mismatch(output, replay)
        machine_pass = visible_fraction >= 0.005 and replay_mismatch == 0 and not placement_meta["clipped"]
        background_sha = sha256_file(background_path)
        case = {
            "schema_version": "fhv2_pilot_composite_record_v2",
            "run_id": RUN_ID,
            "sample_id": sample_id,
            "part": part,
            "history_label": history_label,
            "sample_role": "pilot_only",
            "quota_credit": 0,
            "formal_admission": False,
            "background_path": str(background_path),
            "background_sha256": background_sha,
            "component": component_meta,
            "placement": placement_meta,
            "artifacts": artifacts,
            "qa": {"visible_foreground_fraction": visible_fraction, "replay_mismatch_values": replay_mismatch, "source_partition_unknown_pixels": 0, "fake_occlusion_holes": 0},
            "machine_gate": "pass_candidate" if machine_pass else "fail",
            "human_visual_verdict": "pending",
        }
        case["record"] = write_record(root, case)
        append_jsonl(
            root / "attempts/attempt_ledger.jsonl",
            attempt_record(
                attempt_id=f"p{part}:{sample_id}:{args.attempt_tag}",
                stage=f"p{part}_deterministic_compositing",
                status="completed" if machine_pass else "rejected",
                inputs=[
                    {"role": "background", "path": str(background_path), "sha256": background_sha},
                    {"role": "foreground", "path": component_meta["source_path"], "sha256": component_meta["source_sha256"]},
                    {"role": "alpha", "path": component_meta["alpha_path"], "sha256": sha256_file(root / component_meta["alpha_path"])},
                ],
                outputs=[{"role": "master", "path": artifacts["master"], "sha256": artifacts["master_sha256"]}],
                recipe={"renderer": "fhv2_practical_placement_v2", "seed": SEED, "placement": placement_meta, "color_match_policy": args.color_policy, "geometry": [1024, 1024], "shadow_layer_separate": True, "occlusion_policy": "none_no_mask_holes"},
                failure_code=None if machine_pass else "COMPOSITING_MACHINE_GATE_FAILED",
            ),
        )
        return case

    for index, (foreground_id, receiver_id, placement) in enumerate(p2_specs, start=1):
        part_cases[2].append(run_single(2, index, foreground_id, Path(real_targets[receiver_id]["source_path"]), placement, "real_splice"))
    for index, (foreground_id, candidate_id, placement) in enumerate(p7_specs, start=1):
        part_cases[7].append(run_single(7, index, foreground_id, Path(candidates[candidate_id]["normalized_path"]), placement, "real_background_ai_insert"))
    for index, (foreground_id, background_id, placement) in enumerate(p8_specs, start=1):
        part_cases[8].append(run_single(8, index, foreground_id, p3_backgrounds[background_id], placement, "ai_background_real_insert"))

    background_path = p3_backgrounds["p3_ai_bg_lawn"]
    current = normalize(background_path)
    p9_layers = (
        ("real_deer_01", Placement(0.72, 0.86, 0.31, "level park lawn", "place the deer on the right side of the lawn")),
        ("ai_plant_01", Placement(0.28, 0.87, 0.20, "level park lawn", "place the potted plant on the left side of the lawn")),
        ("real_bird_01", Placement(0.48, 0.84, 0.20, "level park lawn", "place the bird between the plant and deer")),
    )
    dag_rows, layer_previews, combined_hard = [], [], Image.new("L", current.size, 0)
    for layer_index, (target_id, placement) in enumerate(p9_layers, start=1):
        source, alpha, component_meta = component(target_id)
        output, layers, placement_meta = render_component(current, source, alpha, placement, args.color_policy)
        layer_path = root / f"p9/layers/p9_multi_01_{args.attempt_tag}_layer_{layer_index:02d}_{target_id}.png"
        save_png(output, layer_path)
        shadow_path = root / f"p9/layers/p9_multi_01_{args.attempt_tag}_layer_{layer_index:02d}_{target_id}_shadow.png"
        save_png(layers["shadow"], shadow_path)
        combined_hard = Image.fromarray(np.maximum(np.asarray(combined_hard), np.asarray(layers["hard"])).astype(np.uint8), "L")
        dag_rows.append({
            "layer_index": layer_index,
            "target_id": target_id,
            "component": component_meta,
            "placement": placement_meta,
            "output_after_layer": relative(root, layer_path),
            "shadow_layer": relative(root, shadow_path),
            "machine_gate": "pass_candidate" if float((np.asarray(layers["hard"]) > 0).mean()) >= 0.005 else "fail",
            "human_visual_verdict": "pending",
        })
        layer_previews.append(output.copy())
        current = output
    sample_id = f"p9_multi_01_{args.attempt_tag}"
    final_layers = {
        "alpha": combined_hard,
        "hard": combined_hard,
        "shadow": Image.new("L", current.size, 0),
        "placement_overlay": current,
        "foreground_cutout": current,
    }
    artifacts = save_case(root, 9, sample_id, current, final_layers)
    contact = Image.new("RGB", (len(layer_previews) * 260, 290), "white")
    draw = ImageDraw.Draw(contact)
    for index, image in enumerate(layer_previews):
        image.thumbnail((250, 250), Image.Resampling.LANCZOS)
        contact.paste(image, (index * 260, 0))
        draw.text((index * 260 + 3, 255), f"after layer {index + 1}", fill="black")
    contact_path = root / f"p9/qa/p9_multi_01_{args.attempt_tag}_layer_contact_sheet.png"
    save_png(contact, contact_path)
    dag_path = root / f"p9/layers/p9_multi_01_{args.attempt_tag}_visibility_dag.json"
    write_json(dag_path, {"schema_version": "fhv2_p9_visibility_dag_v2", "background": str(background_path), "layers": dag_rows, "fake_occlusion_holes": 0, "formal_admission": False})
    p9_machine = all(row["machine_gate"] == "pass_candidate" for row in dag_rows)
    p9_case = {
        "schema_version": "fhv2_pilot_composite_record_v2",
        "run_id": RUN_ID,
        "sample_id": sample_id,
        "part": 9,
        "history_label": "multi_source_composite",
        "sample_role": "pilot_only",
        "quota_credit": 0,
        "formal_admission": False,
        "background_path": str(background_path),
        "background_sha256": sha256_file(background_path),
        "layers": dag_rows,
        "visibility_dag": relative(root, dag_path),
        "layer_contact_sheet": relative(root, contact_path),
        "artifacts": artifacts,
        "qa": {"layer_count": len(dag_rows), "fake_occlusion_holes": 0, "all_components_mask_admitted": True},
        "machine_gate": "pass_candidate" if p9_machine else "fail",
        "human_visual_verdict": "pending",
    }
    p9_case["record"] = write_record(root, p9_case)
    part_cases[9].append(p9_case)
    append_jsonl(
        root / "attempts/attempt_ledger.jsonl",
        attempt_record(
            attempt_id=f"p9:p9_multi_01:{args.attempt_tag}",
            stage="p9_layered_compositing",
            status="completed" if p9_machine else "rejected",
            inputs=[{"role": "background", "path": str(background_path), "sha256": sha256_file(background_path)}] + [
                {"role": f"foreground_{row['layer_index']}", "path": row["component"]["source_path"], "sha256": row["component"]["source_sha256"]}
                for row in dag_rows
            ],
            outputs=[{"role": "master", "path": artifacts["master"], "sha256": artifacts["master_sha256"]}],
            recipe={"renderer": "fhv2_practical_multisource_v2", "seed": SEED, "visibility_dag": relative(root, dag_path), "layer_count": len(dag_rows), "color_match_policy": args.color_policy, "occlusion_policy": "none_no_mask_holes", "shadow_layer_separate": True},
            failure_code=None if p9_machine else "P9_LAYER_GATE_FAILED",
        ),
    )

    sheets = {part: make_sheet(root, part, cases, args.attempt_tag) for part, cases in part_cases.items() if part != 9}
    sheets[9] = relative(root, contact_path)
    trace = {
        "schema_version": "fhv2_compositing_trace_v2",
        "run_id": RUN_ID,
        "renderer": "fhv2_practical_placement_v2",
        "attempt_tag": args.attempt_tag,
        "color_match_policy": args.color_policy,
        "parts": {str(part): {"cases": cases, "review_sheet": sheets[part]} for part, cases in part_cases.items()},
        "policy": {"semantic_pairing_frozen": True, "perspective": "front_parallel_pilot_candidates", "support_contact_required": True, "shadow_separate": True, "occlusion": "none_no_artificial_mask_holes"},
        "quota_credit": 0,
        "formal_admission": False,
        "finished_at": utc_now(),
    }
    write_json(trace_path, trace)
    print(json.dumps({"counts": {str(part): len(cases) for part, cases in part_cases.items()}, "machine_pass": {str(part): sum(case["machine_gate"] == "pass_candidate" for case in cases) for part, cases in part_cases.items()}, "trace": str(trace_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

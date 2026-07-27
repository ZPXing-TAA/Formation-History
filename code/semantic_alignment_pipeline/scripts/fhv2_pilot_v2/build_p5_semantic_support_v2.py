#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw

from common import RUN_ID, ensure_pilot_root, relative, save_png, sha256_file, utc_now, write_json, write_jsonl
from run_flux2_p3_p4_p5 import expand_mask, overlay


POST_ID = {
    "real_deer_01": "p5_post_red_ball",
    "real_photographer_01": "p5_post_blue_backpack",
    "real_horse_01": "p5_post_chestnut_horse",
    "real_car_01": "p5_post_modern_sedan",
}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def binary(path: Path) -> np.ndarray:
    return (np.asarray(Image.open(path).convert("L")) >= 128).astype(np.uint8)


def clean(mask: np.ndarray) -> np.ndarray:
    mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    output = np.zeros_like(mask)
    minimum = int(mask.size * 0.0002)
    for component in range(1, count):
        if stats[component, cv2.CC_STAT_AREA] >= minimum:
            output[labels == component] = 1
    return output


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--p5-trace", type=Path, required=True)
    parser.add_argument("--real-segments", type=Path, required=True)
    parser.add_argument("--post-segments", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    p5 = json.loads(args.p5_trace.read_text(encoding="utf-8"))["p5"]["cases"]
    real_segments = {row["target_id"]: row for row in load_jsonl(args.real_segments)}
    post_segments = {row["target_id"]: row for row in load_jsonl(args.post_segments)}
    rows = []
    tile = 190
    sheet = Image.new("RGB", (5 * tile, len(p5) * (tile + 34)), "white")
    draw = ImageDraw.Draw(sheet)
    for row_index, case in enumerate(p5):
        target_id = case["target_id"]
        operation = case["operation_family"]
        source = Image.open(Path(json.loads((root / case["record"]).read_text())["source"]["path"])).convert("RGB")
        output = Image.open(root / case["artifacts"]["master"]["path"]).convert("RGB")
        m_path = root / case["causal_mask"]
        m = binary(m_path)
        original_path = root / real_segments[target_id]["artifacts"]["semantic_mask"]["path"]
        original = binary(original_path)
        delta = binary(root / case["semantic_support_candidate"])
        if operation == "entity_add":
            post = post_segments[POST_ID[target_id]]
            if post["machine_gate"] != "pass_candidate":
                raise RuntimeError(f"post-edit add segmentation failed: {POST_ID[target_id]}")
            post_path = root / post["artifacts"]["semantic_mask"]["path"]
            s = binary(post_path)
            derivation = "postedit_grounded_semantic_unit"
            source_masks = [relative(root, post_path)]
        elif operation == "entity_replace":
            post = post_segments[POST_ID[target_id]]
            if post["machine_gate"] != "pass_candidate":
                raise RuntimeError(f"post-edit replacement segmentation failed: {POST_ID[target_id]}")
            post_path = root / post["artifacts"]["semantic_mask"]["path"]
            s = np.maximum(original, binary(post_path))
            derivation = "union_preedit_and_postedit_grounded_semantic_units"
            source_masks = [relative(root, original_path), relative(root, post_path)]
        else:
            s = np.logical_and(original > 0, cv2.dilate(delta, np.ones((5, 5), np.uint8)) > 0).astype(np.uint8)
            derivation = "preedit_grounded_semantic_unit_intersect_significant_registered_delta"
            source_masks = [relative(root, original_path), case["semantic_support_candidate"]]
        s = clean(s)
        s_image = Image.fromarray(s * 255, "L")
        s_path = root / f"p5/labels_1024/{case['sample_id']}_S_v2.png"
        s_overlay_path = root / f"p5/evidence/{case['sample_id']}_S_v2_overlay.png"
        save_png(s_image, s_path)
        save_png(overlay(output, s_image, (35, 220, 80)), s_overlay_path)
        tolerance = np.asarray(expand_mask(Image.open(m_path).convert("L"), 18)) > 0
        outside = np.logical_and(s > 0, ~tolerance)
        containment = {
            "coordinate_space": "canonical_1024_pixels",
            "tolerance_px": 18,
            "s_pixels": int(s.sum()),
            "s_outside_tolerance_pixels": int(outside.sum()),
            "s_outside_tolerance_fraction_of_s": float(outside.sum() / max(1, s.sum())),
            "machine_pass": int(s.sum()) > 0 and int(outside.sum()) == 0,
        }
        revision = {
            "schema_version": "fhv2_p5_postedit_semantic_support_v2",
            "run_id": RUN_ID,
            "sample_id": case["sample_id"],
            "target_id": target_id,
            "operation_family": operation,
            "causal_mask_M": case["causal_mask"],
            "semantic_support_S": relative(root, s_path),
            "semantic_support_derivation": derivation,
            "semantic_support_source_masks": source_masks,
            "delta_preview": case["delta_preview"],
            "m_equals_s": sha256_file(m_path) == sha256_file(s_path),
            "containment": containment,
            "human_visual_verdict": "pending",
            "quota_credit": 0,
            "formal_admission": False,
            "created_at": utc_now(),
        }
        revision_path = root / f"records/revisions/{case['sample_id']}_postedit_s_v2.json"
        revision_path.parent.mkdir(parents=True, exist_ok=True)
        revision_path.write_text(json.dumps(revision, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        revision["revision_record"] = relative(root, revision_path)
        revision["source_path"] = str(json.loads((root / case["record"]).read_text())["source"]["path"])
        revision["output_path"] = case["artifacts"]["master"]["path"]
        revision["m_overlay"] = case["causal_mask_overlay"]
        revision["s_overlay"] = relative(root, s_overlay_path)
        rows.append(revision)
        images = [
            source,
            Image.open(root / case["causal_mask_overlay"]).convert("RGB"),
            output,
            Image.open(root / case["delta_preview"]).convert("RGB"),
            Image.open(s_overlay_path).convert("RGB"),
        ]
        for column, image in enumerate(images):
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(image, (column * tile + (tile - image.width) // 2, row_index * (tile + 34)))
        y = row_index * (tile + 34) + tile + 3
        draw.text((3, y), f"{case['sample_id']} | source/M/output/delta/Sv2", fill="black")
        draw.text((3, y + 15), f"containment={containment['machine_pass']} outside={containment['s_outside_tolerance_pixels']} M==S={revision['m_equals_s']}", fill="black")
    output_manifest = root / "manifests/p5_postedit_semantic_support_v2.jsonl"
    write_jsonl(output_manifest, rows)
    sheet_path = root / "p5/qa/p5_source_M_output_delta_Sv2_review.png"
    save_png(sheet, sheet_path)
    write_json(
        root / "results/p5_semantic_support_v2_summary.json",
        {
            "schema_version": "fhv2_p5_semantic_support_summary_v2",
            "run_id": RUN_ID,
            "cases": len(rows),
            "containment_machine_pass": sum(row["containment"]["machine_pass"] for row in rows),
            "m_equals_s_count": sum(row["m_equals_s"] for row in rows),
            "review_sheet": relative(root, sheet_path),
            "human_review_status": "pending",
            "quota_credit": 0,
            "formal_admission": False,
        },
    )
    print(json.dumps({"cases": len(rows), "containment_pass": sum(row["containment"]["machine_pass"] for row in rows), "output": str(output_manifest)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

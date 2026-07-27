#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import RUN_ID, ensure_pilot_root, utc_now, write_json, write_jsonl


REVIEWS = {
    "real_rose_01": ("pass", "pass", None, "The selected foreground bloom is isolated with usable petal and sepal boundaries."),
    "real_horse_01": ("pass", "fail", "SOURCE_OBJECT_TRUNCATED_BY_FRAME", "The visible horse head and neck are segmented correctly, but the source truncates the animal and is not a portable component."),
    "real_photographer_01": ("pass", "pass", None, "The single seated photographer is complete and separated from the background."),
    "real_deer_01": ("pass", "pass", None, "The foreground deer is complete; the background deer is excluded."),
    "real_clock_01": ("pass", "fail", "SOURCE_OBJECT_TRUNCATED_BY_FRAME", "The visible clock is segmented, but its lower structure terminates at the source frame."),
    "real_dog_01": ("pass", "fail", "TETHER_CONTAMINATION", "The dog is segmented, but the leash remains attached to an out-of-component handler."),
    "real_bird_01": ("pass", "pass", None, "The single foreground bird is cleanly isolated from stone and foliage."),
    "real_car_01": ("pass", "fail", "SOURCE_OBJECT_TRUNCATED_BY_FRAME", "The car mask follows the visible vehicle, but the foreground vehicle is clipped by the frame."),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    with args.results.open(encoding="utf-8") as handle:
        results = {row["target_id"]: row for row in (json.loads(line) for line in handle if line.strip())}
    if set(results) != set(REVIEWS):
        raise RuntimeError("review fixture and segmentation result IDs differ")
    rows = []
    for target_id, (semantic_verdict, component_verdict, failure_code, note) in REVIEWS.items():
        rows.append(
            {
                "schema_version": "fhv2_human_mask_review_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "machine_gate": results[target_id]["machine_gate"],
                "human_semantic_mask_verdict": semantic_verdict,
                "human_portable_component_verdict": component_verdict,
                "failure_code": failure_code,
                "review_note": note,
                "review_evidence": "shared/segmentation/real_target_masks_review_v2.png",
                "reviewer": "codex_agent_manual_visual_inspection",
                "reviewed_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )
    output = root / "shared/segmentation/real_target_masks_human_review_v2.jsonl"
    write_jsonl(output, rows)
    write_json(
        root / "results/real_target_mask_gate_v2.json",
        {
            "schema_version": "fhv2_real_target_mask_gate_v2",
            "run_id": RUN_ID,
            "machine_pass_candidates": sum(row["machine_gate"] == "pass_candidate" for row in rows),
            "human_semantic_mask_pass": sum(row["human_semantic_mask_verdict"] == "pass" for row in rows),
            "human_portable_component_pass": sum(row["human_portable_component_verdict"] == "pass" for row in rows),
            "portable_component_ids": [row["target_id"] for row in rows if row["human_portable_component_verdict"] == "pass"],
            "decision": "GO for four explicitly admitted components; rejected targets remain usable only for edit-mask qualification.",
            "formal_admission": False,
            "quota_credit": 0,
        },
    )
    print(json.dumps({"reviewed": len(rows), "portable_pass": sum(row["human_portable_component_verdict"] == "pass" for row in rows)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

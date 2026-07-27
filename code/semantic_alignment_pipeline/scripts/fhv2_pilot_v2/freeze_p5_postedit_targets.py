#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import RUN_ID, ensure_pilot_root, sha256_file, utc_now, write_jsonl


POST_TARGETS = {
    "real_deer_01": ("p5_post_red_ball", "the single newly added red ball", "a red ball."),
    "real_photographer_01": ("p5_post_blue_backpack", "the single newly added blue backpack", "a blue backpack."),
    "real_horse_01": ("p5_post_chestnut_horse", "the replacement chestnut horse", "a chestnut horse."),
    "real_car_01": ("p5_post_modern_sedan", "the replacement modern black sedan", "a modern black sedan."),
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--p5-trace", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    trace = json.loads(args.p5_trace.read_text(encoding="utf-8"))
    cases = {row["target_id"]: row for row in trace["p5"]["cases"]}
    rows = []
    for source_target_id, (target_id, description, grounding_text) in POST_TARGETS.items():
        case = cases[source_target_id]
        source_path = root / case["artifacts"]["master"]["path"]
        rows.append(
            {
                "schema_version": "fhv2_frozen_p5_postedit_target_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "source_target_id": source_target_id,
                "p5_sample_id": case["sample_id"],
                "operation_family": case["operation_family"],
                "source_path": str(source_path),
                "source_sha256": sha256_file(source_path),
                "target_description": description,
                "target_count": 1,
                "grounding_text": grounding_text,
                "proposal_selector": {"kind": "rank", "value": 1},
                "selection_basis": "postedit_target_declared_before_grounded_segmentation",
                "frozen_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )
    output = root / "manifests/frozen_p5_postedit_targets_v2.jsonl"
    write_jsonl(output, rows)
    print(json.dumps({"targets": len(rows), "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

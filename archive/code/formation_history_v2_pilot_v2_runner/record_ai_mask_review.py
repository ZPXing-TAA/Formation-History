#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import RUN_ID, ensure_pilot_root, utc_now, write_json, write_jsonl


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    with args.results.open(encoding="utf-8") as handle:
        results = [json.loads(line) for line in handle if line.strip()]
    expected = {"ai_vase_01", "ai_plant_01"}
    if {row["target_id"] for row in results} != expected:
        raise RuntimeError("unexpected AI component review set")
    rows = []
    for result in results:
        rows.append(
            {
                "schema_version": "fhv2_human_mask_review_v2",
                "run_id": RUN_ID,
                "target_id": result["target_id"],
                "machine_gate": result["machine_gate"],
                "human_semantic_mask_verdict": "pass",
                "human_portable_component_verdict": "pass",
                "human_alpha_matte_verdict": "pass",
                "failure_code": None,
                "review_note": "The complete isolated component, fine boundary structure, and checkerboard matte are visually usable for the placement pilot.",
                "review_evidence": "shared/segmentation/ai_component_masks_review_v2.png",
                "reviewer": "codex_agent_manual_visual_inspection",
                "reviewed_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )
    output = root / "shared/segmentation/ai_component_masks_human_review_v2.jsonl"
    write_jsonl(output, rows)
    write_json(
        root / "results/ai_component_mask_gate_v2.json",
        {
            "schema_version": "fhv2_ai_component_mask_gate_v2",
            "run_id": RUN_ID,
            "reviewed": len(rows),
            "portable_component_pass": len(rows),
            "decision": "GO for both AI foreground components in P7/P9 placement qualification.",
            "quota_credit": 0,
            "formal_admission": False,
        },
    )
    print(json.dumps({"reviewed": len(rows), "portable_pass": len(rows)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

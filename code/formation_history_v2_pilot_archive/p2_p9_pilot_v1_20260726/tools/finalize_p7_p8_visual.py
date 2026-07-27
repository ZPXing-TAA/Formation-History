#!/usr/bin/env python3
"""Freeze the 100% P7/P8 visual, alpha and paired-semantic audit."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_IDS = {
    7: "p7_real_background_ai_insert_paired50_visual_audit_v1",
    8: "p8_ai_background_real_insert_paired50_visual_audit_v1",
}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def expand(section: dict, expected: set[int]) -> tuple[list[dict], set[int]]:
    accepted = set(section["accepted_indices"])
    rows = [
        {"index": index, "accepted": True, "failure_mode": None}
        for index in sorted(accepted)
    ]
    rejected = set()
    for mode, indices in section["rejection_categories"].items():
        for index in indices:
            if index in rejected:
                raise ValueError(f"index {index} appears in multiple rejection categories")
            rejected.add(index)
            rows.append({"index": index, "accepted": False, "failure_mode": mode})
    if accepted & rejected:
        raise ValueError(f"accepted/rejected overlap: {sorted(accepted & rejected)}")
    if accepted | rejected != expected:
        raise ValueError(f"audit coverage mismatch: missing={sorted(expected - accepted - rejected)} extra={sorted((accepted | rejected) - expected)}")
    return sorted(rows, key=lambda row: row["index"]), accepted


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    audit = json.loads(args.audit.read_text())
    trace = json.loads((root / "shared" / "traces" / "p7_p8_paired50_raw_v1.json").read_text())
    expected = set(range(1, 51))
    pair_ids = {int(pair["paired_group_id"].rsplit(":", 1)[1]) for pair in trace["pairs"]}
    if pair_ids != expected:
        raise ValueError("trace does not contain exactly pair indices 1..50")
    paired_rows, paired_match = expand(audit["paired_semantic_match"], expected)

    for part in (7, 8):
        section = audit[f"p{part}"]
        rows, accepted = expand(section, expected)
        result_path = root / "results" / f"p{part}_{'real_background_ai_insert' if part == 7 else 'ai_background_real_insert'}_paired50_visual_audit_v1.json"
        if result_path.exists():
            raise SystemExit(f"refusing to overwrite visual result: {result_path}")
        rejection_counts = Counter(row["failure_mode"] for row in rows if not row["accepted"])
        result = {
            "schema_version": "fh_v2_pilot_result_v1",
            "run_id": RUN_ID,
            "experiment_id": EXPERIMENT_IDS[part],
            "part": part,
            "status": "passed" if section["workflow_go"] else "failed",
            "question": f"Does the Part {part} arm pass complete visual, source-mask and controlled-pair review across all 50 quota-zero templates?",
            "configuration": {
                "paired_templates": 50,
                "audit_coverage": "100_percent",
                "paired_claim": "matched_controlled_contrast_not_exact_counterfactual",
                "sample_role": "diagnostic",
                "quota_credit": 0,
                "split_name": "pending_split",
            },
            "sample_count": 50,
            "metrics": {
                "visual_accepted_count": len(accepted),
                "visual_rejected_count": 50 - len(accepted),
                "visual_acceptance_yield": len(accepted) / 50,
                "paired_semantic_match_count": len(paired_match),
                "paired_semantic_match_yield": len(paired_match) / 50,
                "rejection_category_counts": dict(rejection_counts),
                "visual_audit": rows,
                "paired_semantic_audit": paired_rows,
            },
            "failure_cases": [
                f"case {row['index']:02d}: {row['failure_mode']}"
                for row in rows if not row["accepted"]
            ],
            "decision": section["decision"],
            "closes_open_item": f"p{part}_paired50_visual_and_alpha_gate",
            "evidence_refs": [
                "shared/p7_p8_paired50/qa/p7_p8_role_swap_50_sheet.png",
                "shared/p7_p8_paired50/qa/p8_camera_foreground_mask_50_sheet.png",
                "shared/p7_p8_assets/qa/flux2_asset_registry_50_sheet.png",
                "shared/traces/p7_p8_paired50_raw_v1.json",
                str(args.audit.resolve().relative_to(root)),
            ],
            "formal_admission": False,
            "started_at": trace["started_at"],
            "finished_at": now(),
        }
        result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(json.dumps({
            "part": part,
            "result": str(result_path),
            "workflow_go": section["workflow_go"],
            "accepted": len(accepted),
            "paired_semantic_match": len(paired_match),
        }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Finalize visual qualification verdicts for the FLUX.2 Klein joint 16-anchor pilot."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
P4_ACCEPTED = {1, 2, 3, 4, 6, 7, 9, 10, 11, 13, 14}
P5_ACCEPTED = {1, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16}
P4_REASONS = {
    5: "visible product-color drift violates no-semantic-change preservation",
    8: "human face and identity details changed",
    12: "person/face behind the window changed materially",
    15: "artwork content and fine identity changed materially",
    16: "people and identity-sensitive details changed",
}
P5_REASONS = {
    2: "requested exactly one closed umbrella but produced two open umbrellas",
    3: "pre-edit target bush was not uniquely identifiable; operation eligibility invalid",
    4: "metal sculpture was added while the target rock remained; add/replace confusion",
    13: "requested exactly one canoe but produced two canoes",
}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write(root: Path, part: int, result: dict) -> None:
    text = json.dumps(result, indent=2, sort_keys=True) + "\n"
    path = root / "results" / f"{result['experiment_id']}.json"
    path.write_text(text)
    part_path = root / f"p{part}" / "results" / path.name
    part_path.write_text(text)
    os.chmod(path, 0o444)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    raw = json.loads((root / "shared/traces/flux2_klein_joint_p4_p5_16_raw_v1.json").read_text())
    common = {
        "model_id": raw["model_id"],
        "model_revision": raw["model_revision"],
        "diffusers_git_revision": raw["diffusers_git_revision"],
        "runtime": raw["runtime"],
        **raw["configuration"],
        "sample_role": "diagnostic",
        "quota_credit": 0,
        "split_name": "pending_split",
        "visual_audit": "100_percent_source_output_pair_review",
    }

    p4_cases = raw["p4"]["cases"]
    p4_audit = []
    for index, case in enumerate(p4_cases, start=1):
        p4_audit.append({
            "index": index,
            "anchor_id": case["anchor_id"],
            "accepted": index in P4_ACCEPTED,
            "failure_reason": P4_REASONS.get(index),
        })
    p4_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": raw["p4"]["experiment_id"],
        "part": 4,
        "status": "failed",
        "question": "Does the fixed FLUX.2 Klein global-edit recipe preserve content and identity across all 16 frozen qualification anchors?",
        "configuration": {**common, "prompt": raw["p4"]["prompt"]},
        "sample_count": 16,
        "metrics": {
            "accepted_count": len(P4_ACCEPTED),
            "rejected_count": 16 - len(P4_ACCEPTED),
            "acceptance_yield": len(P4_ACCEPTED) / 16,
            "mean_inference_seconds": sum(case["runtime"]["elapsed_seconds"] for case in p4_cases) / 16,
            "peak_allocated_bytes": max(case["runtime"]["peak_allocated_bytes"] for case in p4_cases),
            "visual_audit": p4_audit,
            "failure_mode_counts": {
                "identity_sensitive_human_drift": 3,
                "attribute_or_product_color_drift": 1,
                "artwork_content_drift": 1,
            },
        },
        "failure_cases": [f"anchor_{index:02d}: {P4_REASONS[index]}" for index in sorted(P4_REASONS)],
        "decision": "NO-GO for formal P4 admission of this fixed FLUX.2 Klein recipe. Full-raster generation works, but 11/16 content-preservation yield does not satisfy the all-anchor qualification gate.",
        "closes_open_item": None,
        "evidence_refs": [
            "shared/traces/flux2_klein_joint_p4_p5_16_raw_v1.json",
            raw["p4"]["contact_sheet"],
            *[case["record"] for case in p4_cases],
        ],
        "formal_admission": False,
        "started_at": raw["started_at"],
        "finished_at": now(),
    }
    write(root, 4, p4_result)

    p5_cases = raw["p5"]["cases"]
    p5_audit = []
    operation_totals = Counter(case["operation"] for case in p5_cases)
    operation_accepted = Counter()
    for index, case in enumerate(p5_cases, start=1):
        accepted = index in P5_ACCEPTED
        if accepted:
            operation_accepted[case["operation"]] += 1
        p5_audit.append({
            "index": index,
            "anchor_id": case["anchor_id"],
            "operation": case["operation"],
            "accepted": accepted,
            "failure_reason": P5_REASONS.get(index),
        })
    operation_yield = {
        operation: {
            "accepted": operation_accepted[operation],
            "total": operation_totals[operation],
            "yield": operation_accepted[operation] / operation_totals[operation],
        }
        for operation in sorted(operation_totals)
    }
    p5_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": raw["p5"]["experiment_id"],
        "part": 5,
        "status": "failed",
        "question": "Does the fixed FLUX.2 Klein one-call recipe fulfill all four atomic operations without target or count errors across 16 frozen anchors?",
        "configuration": {
            **common,
            "operations": sorted(operation_totals),
            "annotation_policy": "p5_annotation_v2",
            "containment_tolerance_px_1024": 18,
            "post_edit_s_annotation_status": "not_started_for_rejected_qualification_recipe",
        },
        "sample_count": 16,
        "metrics": {
            "accepted_count": len(P5_ACCEPTED),
            "rejected_count": 16 - len(P5_ACCEPTED),
            "acceptance_yield": len(P5_ACCEPTED) / 16,
            "operation_yield": operation_yield,
            "mean_inference_seconds": sum(case["runtime"]["elapsed_seconds"] for case in p5_cases) / 16,
            "peak_allocated_bytes": max(case["runtime"]["peak_allocated_bytes"] for case in p5_cases),
            "visual_audit": p5_audit,
        },
        "failure_cases": [f"anchor_{index:02d}: {P5_REASONS[index]}" for index in sorted(P5_REASONS)],
        "decision": "NO-GO for formal P5 admission of this fixed FLUX.2 Klein recipe. Overall yield is 12/16, and add/remove/replace each fail at least one mandatory operation cell.",
        "closes_open_item": None,
        "evidence_refs": [
            "shared/traces/flux2_klein_joint_p4_p5_16_raw_v1.json",
            raw["p5"]["contact_sheet"],
            *[case["record"] for case in p5_cases],
        ],
        "formal_admission": False,
        "started_at": raw["started_at"],
        "finished_at": now(),
    }
    write(root, 5, p5_result)
    print(json.dumps({
        "p4": {"status": "failed", "accepted": len(P4_ACCEPTED), "total": 16},
        "p5": {"status": "failed", "accepted": len(P5_ACCEPTED), "total": 16, "operation_yield": operation_yield},
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Freeze the machine and 100% visual audit result for the P6 joint16 pilot."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_ID = "p6_two_family_joint16_inpainting_pilot_v1"

FAILURE_REASONS = {
    "stable_diffusion_1_5_inpainting": [
        "requested crimson leaf recolor was not realized",
        "generated a wrong face-like object rather than one red umbrella",
        "causal mask missed the target bush and inserted circular synthetic content",
        "target rock was not replaced with the requested sculpture",
        "target tulip color change was not realized",
        "non-atomic flower replacement and collateral bouquet changes instead of attribute-only recolor",
        "requested sailboat is absent",
        "target person was not cleanly removed",
        "requested tent is absent",
        "target balcony was not replaced",
        "target horse remains",
        "window was not replaced with a round stained-glass window",
        "requested canoe is absent",
        "circular synthetic artifact instead of coherent water recolor",
        "wrong replacement content: skull-like image instead of landscape artwork",
        "backpack remains and receives new patch-like content",
    ],
    "stable_diffusion_xl_inpainting_0_1": [
        "requested crimson leaf recolor was not realized",
        "requested umbrella is absent",
        "causal mask missed the target bush and altered the building/landscape",
        "target rock was not replaced with the requested sculpture",
        "target tulip color change was not realized",
        "requested purple gerbera recolor was not realized atomically",
        "requested sailboat is absent",
        "target person remains",
        "tent was added but with a large unrequested terrain and rock rewrite inside the mask",
        "target balcony was not replaced",
        "target horse remains or is regenerated as another horse rather than removed",
        "wrong green figure-like content instead of a round stained-glass window",
        "requested canoe is absent",
        "circular color patch instead of coherent water recolor",
        "wrong face-like replacement instead of landscape artwork",
        "backpack remains",
    ],
}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def failure_mode(reason: str) -> str:
    if "missed the target" in reason:
        return "causal_mask_target_misalignment"
    if "wrong" in reason or "rather than" in reason or "instead of" in reason:
        return "wrong_semantic_realization"
    if "collateral" in reason or "unrequested" in reason or "atomically" in reason:
        return "non_atomic_or_collateral_change"
    if "remains" in reason or "absent" in reason or "not realized" in reason or "not replaced" in reason:
        return "requested_operation_not_realized"
    return "other_visual_failure"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    trace_path = root / "shared" / "traces" / "p6_two_family_joint16_raw_v1.json"
    result_path = root / "results" / "p6_two_family_joint16_inpainting_pilot_v1.json"
    if result_path.exists():
        raise SystemExit(f"refusing to overwrite result: {result_path}")
    trace = json.loads(trace_path.read_text())
    family_metrics = {}
    visual_audit = []
    all_failures = []
    modes = Counter()
    for family in trace["families"]:
        name = family["family"]
        reasons = FAILURE_REASONS[name]
        if len(family["cases"]) != len(reasons):
            raise ValueError(f"audit length mismatch for {name}")
        family_rows = []
        for case, reason in zip(family["cases"], reasons):
            mode = failure_mode(reason)
            modes[mode] += 1
            row = {
                "family": name,
                "index": case["index"],
                "sample_id": case["sample_id"],
                "anchor_id": case["anchor_id"],
                "operation": case["operation"],
                "accepted": False,
                "failure_mode": mode,
                "failure_reason": reason,
                "outside_mismatch_values": case["outside_mismatch_values"],
            }
            family_rows.append(row)
            visual_audit.append(row)
            all_failures.append(f"{name} case {case['index']:02d}: {reason}")
        outside_total = sum(case["outside_mismatch_values"] for case in family["cases"])
        family_metrics[name] = {
            "model_id": family["model_id"],
            "revision": family["revision"],
            "attempts": len(family["cases"]),
            "outside_identity_pass_count": sum(case["outside_mismatch_values"] == 0 for case in family["cases"]),
            "outside_mismatch_values_total": outside_total,
            "visual_accepted_count": 0,
            "visual_rejected_count": len(family["cases"]),
            "visual_acceptance_yield": 0.0,
            "mean_inference_seconds": sum(case["runtime"]["elapsed_seconds"] for case in family["cases"]) / len(family["cases"]),
            "contact_sheet": family["contact_sheet"],
            "visual_audit": family_rows,
        }
    result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": 6,
        "status": "failed",
        "question": "Do both pinned mask-aware editor families preserve exact source pixels outside the causal mask and correctly realize all 16 frozen P5 operation contracts without collateral semantic changes?",
        "configuration": {
            **trace["configuration"],
            "visual_audit": "100_percent_source_mask_output_review",
            "families": 2,
            "matched_contracts_per_family": 16,
        },
        "sample_count": 32,
        "metrics": {
            "outside_identity_machine_gate_pass_count": sum(
                item["outside_identity_pass_count"] for item in family_metrics.values()
            ),
            "outside_mismatch_values_total": sum(
                item["outside_mismatch_values_total"] for item in family_metrics.values()
            ),
            "visual_accepted_count": 0,
            "visual_rejected_count": 32,
            "visual_acceptance_yield": 0.0,
            "failure_mode_counts": dict(modes),
            "families": family_metrics,
        },
        "failure_cases": all_failures,
        "decision": "NO-GO for formal P6 admission of both fixed recipes. Hard source restoration proves outside-mask pixel identity, but neither family correctly and atomically realizes any of the 16 frozen semantic operation contracts under this mask/prompt recipe.",
        "closes_open_item": "p6_two_family_joint16_capability_gate",
        "evidence_refs": [
            "shared/traces/p6_two_family_joint16_raw_v1.json",
            "p6/qa/p6_stable_diffusion_1_5_inpainting_joint16_sheet.png",
            "p6/qa/p6_stable_diffusion_xl_inpainting_0_1_joint16_sheet.png",
        ],
        "formal_admission": False,
        "started_at": trace["started_at"],
        "finished_at": now(),
    }
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "result": str(result_path),
        "outside_identity_pass": result["metrics"]["outside_identity_machine_gate_pass_count"],
        "visual_accepted": 0,
        "visual_rejected": 32,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

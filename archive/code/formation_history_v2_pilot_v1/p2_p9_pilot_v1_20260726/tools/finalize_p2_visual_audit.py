#!/usr/bin/env python3
"""Record the visual-screening verdict for the P2 50-pair machine pilot."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_ID = "p2_real_camera_50pair_visual_audit_v1"
ACCEPTED = {3, 4, 11, 14, 17, 20, 23, 31, 36, 44}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    machine = json.loads((root / "results" / "p2_real_camera_50pair_pilot_v1.json").read_text())
    accepted_ids = [f"pilot_p2_pair_{index:03d}" for index in sorted(ACCEPTED)]
    rejected_ids = [f"pilot_p2_pair_{index:03d}" for index in range(1, 51) if index not in ACCEPTED]
    result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": 2,
        "status": "failed",
        "question": "Are fixed GrabCut donor-mask drafts visually credible enough to advance the 50 real-camera pairs to semantic annotation?",
        "configuration": {
            "audit_mode": "100_percent_contact_sheet_visual_screen",
            "screening_resolution": "180px maximum tile edge",
            "mask_method": "opencv_grabcut_largest_component_with_fixed_fallback",
            "machine_result_ref": "results/p2_real_camera_50pair_pilot_v1.json",
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
        },
        "sample_count": 50,
        "metrics": {
            "machine_gate_pass_count": machine["metrics"]["machine_gate_pass_count"],
            "visual_screen_accept_count": len(accepted_ids),
            "visual_screen_reject_count": len(rejected_ids),
            "visual_screen_acceptance_yield": len(accepted_ids) / 50,
            "accepted_case_ids": accepted_ids,
            "rejected_case_ids": rejected_ids,
            "dominant_failure_modes": [
                "scene-fragment rather than semantic-unit extraction",
                "implausible scale or placement",
                "obvious cut boundary or low-context patch",
            ],
        },
        "failure_cases": rejected_ids,
        "decision": "NO-GO for fixed GrabCut as the P2 donor-mask workflow. Source independence, dense attribution and exact replay remain passed; rerun mask/visual admission with semantic segmentation drafts plus human correction.",
        "closes_open_item": None,
        "evidence_refs": [
            "p2/qa/p2_real_50pair_contact_sheet.png",
            "results/p2_real_camera_50pair_pilot_v1.json",
            "p2/outputs_1024/",
            "p2/labels_1024/",
        ],
        "formal_admission": False,
        "started_at": machine["started_at"],
        "finished_at": now(),
    }
    path = root / "results" / f"{EXPERIMENT_ID}.json"
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    part_path = root / "p2" / "results" / path.name
    part_path.write_text(path.read_text())
    os.chmod(path, 0o444)
    print(json.dumps({"result": str(path), "status": "failed", "visual_yield": 0.2}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

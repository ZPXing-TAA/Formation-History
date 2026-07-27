#!/usr/bin/env python3
"""Freeze the 100% P9 visual and source-mask audit."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_ID = "p9_multi_source_50unit_visual_audit_v1"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    audit = json.loads(args.audit.read_text())
    trace = json.loads((root / "shared" / "traces" / "p9_multi_source_50unit_raw_v1.json").read_text())
    result_path = root / "results" / "p9_multi_source_50unit_visual_audit_v1.json"
    if result_path.exists():
        raise SystemExit(f"refusing to overwrite visual result: {result_path}")
    expected = set(range(1, 51))
    accepted = set(audit["accepted_indices"])
    rejected = set()
    rows = [{"index": index, "accepted": True, "failure_mode": None} for index in sorted(accepted)]
    for mode, indices in audit["rejection_categories"].items():
        for index in indices:
            if index in rejected:
                raise ValueError(f"index {index} appears in multiple rejection categories")
            rejected.add(index)
            rows.append({"index": index, "accepted": False, "failure_mode": mode})
    if accepted & rejected or accepted | rejected != expected:
        raise ValueError("P9 visual audit must partition indices 1..50 exactly once")
    rows.sort(key=lambda row: row["index"])
    rejection_counts = Counter(row["failure_mode"] for row in rows if not row["accepted"])
    result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": 9,
        "status": "passed" if audit["workflow_go"] else "failed",
        "question": "Do all 50 P9 multi-source outputs pass complete visual plausibility, source visibility and mask-boundary review after the machine DAG/replay gate?",
        "configuration": {
            "units": 50,
            "audit_coverage": "100_percent",
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
        },
        "sample_count": 50,
        "metrics": {
            "visual_accepted_count": len(accepted),
            "visual_rejected_count": 50 - len(accepted),
            "visual_acceptance_yield": len(accepted) / 50,
            "rejection_category_counts": dict(rejection_counts),
            "visual_audit": rows,
        },
        "failure_cases": [
            f"case {row['index']:02d}: {row['failure_mode']}"
            for row in rows if not row["accepted"]
        ],
        "decision": audit["decision"],
        "closes_open_item": "p9_50unit_visual_and_mask_gate",
        "evidence_refs": [
            "p9/qa/p9_multi_source_50unit_sheet.png",
            "shared/traces/p9_multi_source_50unit_raw_v1.json",
            "p9/dags/",
            str(args.audit.resolve().relative_to(root)),
        ],
        "formal_admission": False,
        "started_at": trace["started_at"],
        "finished_at": now(),
    }
    result_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "result": str(result_path),
        "workflow_go": audit["workflow_go"],
        "accepted": len(accepted),
        "rejected": len(rejected),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

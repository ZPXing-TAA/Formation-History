#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from common import RUN_ID, ensure_pilot_root, write_json, write_jsonl


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def rate(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)

    index = load_jsonl(root / "shared/qwen/pilot/pilot_request_index_v2.jsonl")
    results = load_jsonl(root / "shared/qwen/results/pilot_qwen3vl_8b_results_v2.jsonl")
    result_by_id = {row["request_id"]: row for row in results}
    if len(result_by_id) != len(results):
        raise ValueError("duplicate Qwen result request IDs")
    if {row["request_id"] for row in index} != set(result_by_id):
        raise ValueError("Qwen result IDs do not match the frozen request index")

    operation_by_sample: dict[str, str] = {}
    editor_family_by_sample: dict[str, str] = {}
    flux = load_json(root / "shared/traces/flux2_p3_p4_p5_v2.json")
    for part_key in ("p4", "p5"):
        for case in flux[part_key]["cases"]:
            operation_by_sample[case["sample_id"]] = case["operation_family"]
            editor_family_by_sample[case["sample_id"]] = "flux2_klein_4b"
    p6 = load_json(root / "shared/traces/p6_two_family_v2.json")
    for family in p6["families"]:
        family_id = family["family"]
        for case in family["cases"]:
            operation_by_sample[case["sample_id"]] = case["operation_family"]
            editor_family_by_sample[case["sample_id"]] = family_id

    comparisons = []
    for sidecar in index:
        result = result_by_id[sidecar["request_id"]]
        complete = result["response_status"] == "complete_diagnostic"
        machine = result.get("machine_verdict", "error")
        human = sidecar["human_verdict"]
        comparisons.append(
            {
                "schema_version": "fhv2_qwen_human_comparison_v2",
                "run_id": RUN_ID,
                "request_id": sidecar["request_id"],
                "part": sidecar["part"],
                "sample_id": sidecar["sample_id"],
                "task": sidecar["task"],
                "profile": sidecar["profile"],
                "operation_family": operation_by_sample.get(sidecar["sample_id"]),
                "editor_family": editor_family_by_sample.get(sidecar["sample_id"]),
                "human_verdict": human,
                "human_failure_codes": sidecar["human_failure_codes"],
                "machine_verdict": machine,
                "machine_failure_codes": result.get("failure_codes", []),
                "machine_response_status": result["response_status"],
                "exact_agreement": complete and machine == human,
                "human_nonpass_detected": (
                    complete and machine != "pass" if human in {"fail", "uncertain"} else None
                ),
                "failure_code_overlap": sorted(
                    set(sidecar["human_failure_codes"]) & set(result.get("failure_codes", []))
                ),
                "qwen_authority": "shadow_only",
                "requires_human_review": True,
                "quota_credit": 0,
                "formal_admission": False,
            }
        )

    def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
        complete = [row for row in rows if row["machine_response_status"] == "complete_diagnostic"]
        nonpass = [row for row in complete if row["human_verdict"] in {"fail", "uncertain"}]
        human_pass = [row for row in complete if row["human_verdict"] == "pass"]
        return {
            "records": len(rows),
            "complete": len(complete),
            "failed_or_parse_error": len(rows) - len(complete),
            "exact_agreement": sum(row["exact_agreement"] for row in complete),
            "exact_agreement_rate": rate(sum(row["exact_agreement"] for row in complete), len(complete)),
            "human_nonpass": len(nonpass),
            "human_nonpass_detected": sum(bool(row["human_nonpass_detected"]) for row in nonpass),
            "human_nonpass_detection_rate": rate(
                sum(bool(row["human_nonpass_detected"]) for row in nonpass), len(nonpass)
            ),
            "human_pass": len(human_pass),
            "human_pass_recalled": sum(row["machine_verdict"] == "pass" for row in human_pass),
            "human_pass_recall": rate(
                sum(row["machine_verdict"] == "pass" for row in human_pass), len(human_pass)
            ),
            "machine_verdicts": dict(sorted(Counter(row["machine_verdict"] for row in rows).items())),
            "human_verdicts": dict(sorted(Counter(row["human_verdict"] for row in rows).items())),
        }

    by_part: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    by_qualification_cell: dict[str, list[dict[str, Any]]] = defaultdict(list)
    confusion: Counter[str] = Counter()
    for row in comparisons:
        by_part[str(row["part"])].append(row)
        by_task[row["task"]].append(row)
        confusion[f"human={row['human_verdict']}|machine={row['machine_verdict']}"] += 1
        if row["editor_family"] and row["operation_family"]:
            key = f"p{row['part']}:{row['editor_family']}:{row['operation_family']}"
            by_qualification_cell[key].append(row)

    output_path = root / "audits/qwen_human_comparison_v2.jsonl"
    write_jsonl(output_path, comparisons)
    summary = {
        "schema_version": "fhv2_qwen_human_comparison_summary_v2",
        "run_id": RUN_ID,
        "authority": "unvalidated_shadow_only_no_admission_effect",
        "overall": summarize(comparisons),
        "by_task": {key: summarize(value) for key, value in sorted(by_task.items())},
        "by_part": {key: summarize(value) for key, value in sorted(by_part.items())},
        "by_editor_operation_cell": {
            key: summarize(value) for key, value in sorted(by_qualification_cell.items())
        },
        "confusion": dict(sorted(confusion.items())),
        "gold_calibration_reference": {
            "cases": 9,
            "exact_agreement": 3,
            "human_nonpass": 6,
            "human_nonpass_detected": 0,
        },
        "quota_credit": 0,
        "formal_admission": False,
    }
    write_json(root / "results/qwen_human_comparison_summary_v2.json", summary)
    print(json.dumps(summary["overall"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from semantic_alignment.qualification import P6_OPERATIONS, ensure_run_root, utc_now, write_json


REQUIRED_DIMENSIONS = {
    "operation_correctness",
    "atomicity",
    "target_geometry",
    "boundary_transition",
    "outside_M_identity",
    "actual_S_review_status",
    "go_no_go",
    "finding",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Record unblinded agent review for P6 r2 smoke.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--review-input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    root = ensure_run_root(args.root, args.run_id)
    trace = load_json(args.trace)
    review_input = load_json(args.review_input)
    if review_input.get("reviewer_type") != "agent_unblinded_visual_review_not_human_gold":
        raise ValueError("review must not be represented as blinded human gold")
    input_rows = {row["operation_family"]: row for row in review_input.get("cases", [])}
    if set(input_rows) != P6_OPERATIONS:
        raise ValueError("review input must cover exactly four P6 operations")

    rows = []
    errors = []
    for case in trace.get("cases", []):
        operation = case["operation_family"]
        review = input_rows[operation]
        missing = sorted(REQUIRED_DIMENSIONS - set(review))
        if missing:
            errors.append(f"{operation}: missing review dimensions {missing}")
        outside_exact = case.get("outside_metrics", {}).get("restored_outside_exact_identity")
        if outside_exact is not True:
            errors.append(f"{operation}: trace does not prove outside-M exact identity")
        if review.get("outside_M_identity") != "pass_exact_after_restore":
            errors.append(f"{operation}: review contradicts the machine outside-M gate")
        rows.append(
            {
                "case_id": case["case_id"],
                "operation_family": operation,
                "recipe_version": case["recipe_version"],
                "machine": {
                    "mask_gate": case["mask_machine_gate"],
                    "model_status": case["model_status"],
                    "record_validation_errors": case["record_validation_errors"],
                    "outside_M_exact_identity": outside_exact,
                    "S_candidate_stats": case.get("S_candidate_stats", {}),
                },
                "agent_review": review,
                "formal_admission": False,
                "quota_credit": 0,
            }
        )

    if {row["operation_family"] for row in rows} != P6_OPERATIONS:
        errors.append("trace does not contain all four operations")
    payload = {
        "schema_version": "fhv2_p6_flux1_fill_agent_visual_review_v2",
        "run_id": args.run_id,
        "reviewed_at": utc_now(),
        "reviewer_type": review_input["reviewer_type"],
        "review_scope": "single_attempt_operation_r2_smoke",
        "blinded_human_gold": False,
        "qwen_or_vlm_admission_authority": "none_shadow_only_not_used_for_verdict",
        "quota_credit": 0,
        "formal_admission": False,
        "yield_estimated": False,
        "production_admission_granted": False,
        "cases": rows,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.relative_to(root.resolve())
    if output.exists():
        existing = load_json(output)
        existing_reviews = {
            row["operation_family"]: row["agent_review"] for row in existing.get("cases", [])
        }
        current_reviews = {
            row["operation_family"]: row["agent_review"] for row in payload["cases"]
        }
        if existing.get("run_id") != args.run_id or existing_reviews != current_reviews:
            raise FileExistsError(f"existing review output disagrees with current input: {output}")
        payload = existing
    else:
        write_json(output, payload)

    report_path = (root / args.report).resolve() if not args.report.is_absolute() else args.report.resolve()
    report_path.relative_to(root.resolve())
    lines = [
        "# P6 FLUX.1 Fill operation-r2 quota-zero smoke 结果",
        "",
        f"- Run: `{args.run_id}`",
        "- Review: agent/unblinded visual review；不是 blinded human gold。",
        "- Scope: 单次 smoke，只决定 recipe 是否值得扩大 qualification；不估计 yield，不授予 production admission。",
        "- Qwen/VLM: shadow-only，本次视觉结论未使用 machine pass 授权准入。",
        "",
        "| Operation | Recipe | Correctness | Atomicity | Geometry | Boundary | Outside-M | Decision |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in rows:
        review = row["agent_review"]
        lines.append(
            f"| {row['operation_family']} | {row['recipe_version']} | "
            f"{review['operation_correctness']} | {review['atomicity']} | "
            f"{review['target_geometry']} | {review['boundary_transition']} | "
            f"{review['outside_M_identity']} | {review['go_no_go']} |"
        )
    lines.extend(["", "## 逐例结论", ""])
    for row in rows:
        review = row["agent_review"]
        lines.extend(
            [
                f"### {row['operation_family']}",
                "",
                review["finding"],
                "",
                f"`S` 状态：{review['actual_S_review_status']}。p60 RGB delta 仅用于复核定位，不是 semantic ground truth。",
                "",
            ]
        )
    lines.extend(
        [
            "## 总结",
            "",
            "四个 cell 的 schema、hash、attempt ledger、1024→896 PNG 与 outside-M exact restoration 均闭合；这只说明工程骨架通过。科学上仅 replace-r2 可进入扩大 quota-zero qualification，其余 recipe 需要改版后从新 cell 重新 smoke。",
        ]
    )
    if report_path.exists():
        raise FileExistsError(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "errors": errors, "output": str(output), "report": str(report_path)}))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from semantic_alignment.qualification import (
    ensure_run_root,
    load_semantic_registry,
    sha256_file,
    utc_now,
    validate_p7_p8_tier_quota_plan,
    validate_qualification_record,
    write_json,
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_errors(
    validator: Draft202012Validator,
    record: dict[str, Any],
) -> list[str]:
    return [error.message for error in validator.iter_errors(record)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit isolated P5/P7/P8 policy-v2 smoke.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--semantic-registry", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    root = ensure_run_root(args.root, args.run_id)
    schema = _load_json(args.schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    semantic_plans = load_semantic_registry(args.semantic_registry)
    summary = _load_json(args.summary)
    quota_plan = _load_json(root / "manifests" / "p7_p8_tier_quota_plan.json")
    calibration = _load_json(root / "manifests" / "p5_calibration_status.json")
    errors: list[str] = []

    if (
        summary.get("quota_credit") != 0
        or summary.get("formal_admission") is not False
        or summary.get("pilot_outputs_promoted") is not False
        or summary.get("production_admission_granted") is not False
    ):
        errors.append("summary escaped quota-zero/no-admission boundary")
    if summary.get("yield_estimated") is not False:
        errors.append("connectivity smoke cannot estimate yield")
    if not summary.get("all_expectations_matched"):
        errors.append("policy-v2 fixture expectations did not all match")

    replayed = []
    for case in summary.get("case_results", []):
        path = (root / case["record_ref"]).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError:
            errors.append(f"record escapes run root: {case['record_ref']}")
            continue
        if sha256_file(path) != case.get("record_sha256"):
            errors.append(f"record hash changed: {case['case_id']}")
        record = _load_json(path)
        observed = _schema_errors(validator, record)
        observed.extend(
            validate_qualification_record(record, semantic_plans=semantic_plans, root=root)
        )
        actual = "pass" if not observed else "fail"
        if actual != case.get("actual") or actual != case.get("expected"):
            errors.append(f"case replay mismatch: {case['case_id']}")
        if (
            record.get("quota_credit") != 0
            or record.get("formal_admission") is not False
            or record.get("pilot_outputs_promoted") is not False
        ):
            errors.append(f"record escaped quota-zero boundary: {case['case_id']}")
        replayed.append(
            {
                "case_id": case["case_id"],
                "record_ref": case["record_ref"],
                "expected": case["expected"],
                "actual": actual,
                "errors": observed,
            }
        )

    ledger_path = root / "attempts" / "attempt_ledger.jsonl"
    ledger = [
        json.loads(line)
        for line in ledger_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(ledger) != summary.get("records"):
        errors.append("attempt ledger count does not match summary")
    for row in ledger:
        record_path = root / row["record_ref"]
        if sha256_file(record_path) != row.get("record_sha256"):
            errors.append(f"ledger record hash mismatch: {row.get('case_id')}")
        if (
            row.get("quota_credit") != 0
            or row.get("formal_admission") is not False
            or row.get("pilot_outputs_promoted") is not False
        ):
            errors.append(f"ledger row escaped quota-zero boundary: {row.get('case_id')}")

    quota_plan_errors = validate_p7_p8_tier_quota_plan(quota_plan)
    errors.extend(quota_plan_errors)
    if (
        calibration.get("required_independent_roots_per_cell") != 64
        or calibration.get("executed_independent_roots_per_cell") != 0
        or calibration.get("calibration_complete") is not False
        or calibration.get("status") != "incomplete_not_executed_by_smoke"
    ):
        errors.append("P5 calibration status must remain explicitly incomplete")

    p5 = summary.get("p5", {})
    if not isinstance(p5.get("pass_outside_effect_fraction"), (int, float)) or p5.get(
        "pass_outside_effect_fraction", 1
    ) > p5.get("threshold", 0.02):
        errors.append("P5 pass fixture does not pass recomputed containment")
    if not isinstance(p5.get("over_threshold_fraction"), (int, float)) or p5.get(
        "over_threshold_fraction", 0
    ) <= p5.get("threshold", 0.02):
        errors.append("P5 over-threshold diagnostic does not exceed 0.02")
    if p5.get("operation_correctness_evaluated") is not False:
        errors.append("P5 containment smoke cannot claim operation correctness")

    valid_tiers = {
        (case.get("part"), case.get("case_id", "").split("_")[1].upper())
        for case in summary.get("case_results", [])
        if case.get("expected") == "pass"
        and case.get("part") in {7, 8}
        and case.get("case_id", "").endswith("_state")
    }
    expected_tiers = {(part, tier) for part in (7, 8) for tier in ("N3", "N2", "N1", "N0")}
    if valid_tiers != expected_tiers:
        errors.append("P7/P8 valid fixtures do not cover N3/N2/N1/N0 for both Parts")

    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.relative_to(root.resolve())
    parsed_json = 0
    for path in root.rglob("*.json"):
        if path.resolve() == output:
            continue
        _load_json(path)
        parsed_json += 1

    snapshots = []
    for base in (root / "CONTROL", root / "tools"):
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in {".json", ".md", ".py"}:
                snapshots.append(
                    {"path": str(path.relative_to(root)), "sha256": sha256_file(path)}
                )

    result = {
        "schema_version": "fhv2_p5_p7_p8_policy_v2_integrity_audit_v1",
        "run_id": args.run_id,
        "audited_at": utc_now(),
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_admission_granted": False,
        "workflow_connectivity_go": not errors,
        "records_replayed": len(replayed),
        "ledger_rows": len(ledger),
        "json_files_parsed": parsed_json,
        "p5_calibration_complete": False,
        "p7_p8_production_quota_achieved": False,
        "records": replayed,
        "snapshot_files": snapshots,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }
    write_json(output, result)
    print(json.dumps({"status": result["status"], "errors": errors, "output": str(output)}))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from semantic_alignment.qualification import (
    P6_OPERATIONS,
    ensure_run_root,
    load_semantic_registry,
    sha256_file,
    utc_now,
    validate_qualification_record,
    write_json,
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _schema_errors(validator: Draft202012Validator, record: dict[str, Any]) -> list[str]:
    return [error.message for error in validator.iter_errors(record)]


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit an isolated Formation History qualification run.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--semantic-registry", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    schema = _load_json(args.schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    semantic_plans = load_semantic_registry(args.semantic_registry)
    summary = _load_json(root / "results" / "phase_ab_smoke_results.json")
    preflight = _load_json(root / "preflight" / "flux1_fill_dev_preflight.json")
    p6_manifest = _load_json(root / "manifests" / "p6_four_operation_requests.json")

    errors: list[str] = []
    if summary.get("quota_credit") != 0 or summary.get("formal_admission") is not False:
        errors.append("smoke summary violates quota-zero/no-admission boundary")
    if not summary.get("all_expectations_matched"):
        errors.append("phase A/B fixture expectations did not all match")
    if preflight.get("model_launch_attempted") is not False:
        errors.append("preflight unexpectedly claims a model launch")
    if preflight.get("fallback_model_allowed") is not False:
        errors.append("preflight permits a forbidden fallback model")

    ledger_path = root / "attempts" / "attempt_ledger.jsonl"
    ledger = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(ledger) != summary.get("records"):
        errors.append("attempt ledger count does not match smoke summary")
    for row in ledger:
        if row.get("quota_credit") != 0 or row.get("formal_admission") is not False:
            errors.append(f"ledger row escaped quota-zero boundary: {row.get('case_id')}")

    for case in summary.get("case_results", []):
        record_path = root / case["record_ref"]
        record = _load_json(record_path)
        observed = _schema_errors(validator, record) + validate_qualification_record(
            record, semantic_plans=semantic_plans, root=root
        )
        actual = "pass" if not observed else "fail"
        if actual != case["actual"] or actual != case["expected"]:
            errors.append(f"case replay mismatch: {case['case_id']}")
        if record.get("quota_credit") != 0 or record.get("formal_admission") is not False:
            errors.append(f"fixture escaped quota-zero boundary: {case['case_id']}")

    requests = p6_manifest.get("requests", [])
    operations = {item.get("operation_family") for item in requests}
    if operations != P6_OPERATIONS:
        errors.append(f"P6 operation cells incomplete: {sorted(operations)}")
    if len({item.get("qualification_cell_id") for item in requests}) != 4:
        errors.append("P6 operation requests do not have four distinct cells")
    if preflight.get("blockers"):
        for item in requests:
            if item.get("execution_status") != "not_started_preflight_blocked":
                errors.append(f"blocked P6 request claims execution: {item.get('operation_family')}")

    parsed_json_files = 0
    for path in root.rglob("*.json"):
        _load_json(path)
        parsed_json_files += 1

    snapshot_files = []
    for base in (root / "CONTROL" / "contracts", root / "CONTROL" / "overlay", root / "tools"):
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in {".py", ".json", ".md"}:
                snapshot_files.append(
                    {"path": str(path.relative_to(root)), "sha256": sha256_file(path)}
                )

    result = {
        "schema_version": "fhv2_qualification_integrity_audit_v1",
        "run_id": args.run_id,
        "audited_at": utc_now(),
        "quota_credit": 0,
        "formal_admission": False,
        "json_files_parsed": parsed_json_files,
        "ledger_rows": len(ledger),
        "p6_operation_cells": sorted(operations),
        "preflight_blockers": preflight.get("blockers", []),
        "snapshot_files": snapshot_files,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.relative_to(root)
    write_json(output, result)
    print(json.dumps({"status": result["status"], "errors": errors, "output": str(output)}))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from semantic_alignment.qualification import (
    P6_MODEL_ID,
    P6_OPERATIONS,
    P6_PIPELINE,
    P6_REVISION,
    ensure_run_root,
    sha256_file,
    utc_now,
    validate_qualification_record,
    write_json,
)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit the quota-zero P6 FLUX.1 Fill smoke run.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    output = (root / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    output.relative_to(root.resolve())
    trace = load_json(args.trace)
    schema = load_json(args.schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    errors: list[str] = []

    if trace.get("quota_credit") != 0 or trace.get("formal_admission") is not False:
        errors.append("trace escaped quota-zero/no-admission boundary")
    model = trace.get("model", {})
    if (model.get("model_id"), model.get("revision"), model.get("pipeline")) != (
        P6_MODEL_ID,
        P6_REVISION,
        P6_PIPELINE,
    ):
        errors.append("trace model identity does not match the frozen candidate")
    if model.get("inventory", {}).get("duplicate_single_file_checkpoint_present"):
        errors.append("excluded duplicate single-file checkpoint is present")
    cases = trace.get("cases", [])
    operations = {case.get("operation_family") for case in cases}
    if operations != P6_OPERATIONS:
        errors.append(f"four operation cells are incomplete: {sorted(operations)}")
    if len({case.get("qualification_cell_id") for case in cases}) != 4:
        errors.append("P6 operation cells do not have four distinct cell ids")

    record_results = []
    for relative in trace.get("records", []):
        path = (root / relative).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError:
            errors.append(f"record escapes qualification root: {relative}")
            continue
        record = load_json(path)
        record_errors = [error.message for error in validator.iter_errors(record)]
        record_errors.extend(validate_qualification_record(record, semantic_plans={}, root=root))
        if record.get("quota_credit") != 0 or record.get("formal_admission") is not False:
            record_errors.append("record escaped quota-zero/no-admission boundary")
        if record.get("recipe", {}).get("model_id") != P6_MODEL_ID:
            record_errors.append("record used a non-frozen P6 model")
        if record.get("recipe", {}).get("model_revision") != P6_REVISION:
            record_errors.append("record used a non-frozen P6 revision")
        if record_errors:
            errors.append(f"invalid record {relative}: {'; '.join(record_errors)}")
        record_results.append({"record_ref": relative, "errors": record_errors})

    ledger_path = root / "attempts" / "attempt_ledger.jsonl"
    ledger = [json.loads(line) for line in ledger_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for row in ledger:
        if row.get("quota_credit") != 0 or row.get("formal_admission") is not False:
            errors.append(f"ledger row escaped quota-zero boundary: {row.get('attempt_id')}")
    model_rows = [row for row in ledger if row.get("stage") == "p6_flux1_fill_four_operation_smoke"]
    if {row.get("operation_family") for row in model_rows} != P6_OPERATIONS:
        errors.append("attempt ledger does not close the four FLUX operation cells")
    if len(model_rows) != 4:
        errors.append(f"expected four FLUX attempts, observed {len(model_rows)}")

    parsed_json = 0
    for path in root.rglob("*.json"):
        if path.resolve() == output:
            continue
        load_json(path)
        parsed_json += 1
    snapshots = []
    for base in (root / "CONTROL", root / "tools"):
        for path in sorted(base.rglob("*")):
            if path.is_file() and path.suffix in {".json", ".md", ".py"}:
                snapshots.append(
                    {"path": str(path.relative_to(root)), "sha256": sha256_file(path)}
                )
    result = {
        "schema_version": "fhv2_p6_flux1_fill_integrity_audit_v1",
        "run_id": args.run_id,
        "audited_at": utc_now(),
        "quota_credit": 0,
        "formal_admission": False,
        "production_admission_granted": False,
        "operations": sorted(operations),
        "model_attempt_rows": len(model_rows),
        "ledger_rows": len(ledger),
        "records": record_results,
        "json_files_parsed": parsed_json,
        "snapshot_files": snapshots,
        "errors": errors,
        "status": "pass" if not errors else "fail",
    }
    write_json(output, result)
    print(json.dumps({"status": result["status"], "errors": errors, "output": str(output)}))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

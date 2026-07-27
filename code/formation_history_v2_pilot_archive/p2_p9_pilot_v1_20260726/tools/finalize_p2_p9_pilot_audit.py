#!/usr/bin/env python3
"""Validate the complete quota-zero P2-P9 pilot and freeze a final audit result."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import jsonschema


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"
EXPERIMENT_ID = "p2_p9_pilot_final_contract_audit_v1"
TERMINAL = {"completed", "failed", "rejected"}


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def load_json_or_jsonl(path: Path) -> list[dict]:
    text = path.read_text()
    if not text.strip():
        return []
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list):
        return value
    raise ValueError(f"unsupported JSON payload in {path}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--formal-root", type=Path, required=True)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    formal_root = args.formal_root
    final_path = root / "results" / "p2_p9_pilot_final_contract_audit_v1.json"
    if final_path.exists():
        raise SystemExit(f"refusing to overwrite final audit: {final_path}")
    errors = []

    marker = root / "CONTROL" / "PILOT_ONLY_DO_NOT_PROMOTE.json"
    if not marker.is_file():
        errors.append("pilot-only marker missing")
    if formal_root.exists():
        errors.append(f"formal root exists: {formal_root}")

    result_schema = json.loads((root / "CONTROL" / "pilot_result_v1.schema.json").read_text())
    validator = jsonschema.Draft202012Validator(
        result_schema, format_checker=jsonschema.FormatChecker()
    )
    result_files = sorted((root / "results").glob("*.json"))
    result_status_counts = Counter()
    experiment_ids = set()
    for path in result_files:
        try:
            result = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(root)}: parse error: {exc}")
            continue
        schema_errors = sorted(validator.iter_errors(result), key=lambda item: list(item.path))
        for error in schema_errors:
            errors.append(f"{path.relative_to(root)}: schema: {error.message}")
        if result.get("run_id") != RUN_ID:
            errors.append(f"{path.relative_to(root)}: wrong run_id")
        if result.get("formal_admission") is not False:
            errors.append(f"{path.relative_to(root)}: formal_admission must be false")
        experiment_id = result.get("experiment_id")
        if experiment_id in experiment_ids:
            errors.append(f"duplicate result experiment_id: {experiment_id}")
        experiment_ids.add(experiment_id)
        result_status_counts[result.get("status", "missing")] += 1
        for evidence_ref in result.get("evidence_refs", []):
            evidence = root / evidence_ref.rstrip("/")
            if not evidence.exists():
                errors.append(f"{path.relative_to(root)}: missing evidence {evidence_ref}")

    record_files = sorted((root / "records").glob("*.json"))
    record_part_counts = Counter()
    sample_ids = set()
    for path in record_files:
        try:
            record = json.loads(path.read_text())
        except json.JSONDecodeError as exc:
            errors.append(f"{path.relative_to(root)}: parse error: {exc}")
            continue
        prefix = str(path.relative_to(root))
        if record.get("run_id") != RUN_ID:
            errors.append(f"{prefix}: wrong run_id")
        if record.get("sample_role") != "diagnostic":
            errors.append(f"{prefix}: sample_role must be diagnostic")
        if record.get("quota_credit") != 0:
            errors.append(f"{prefix}: quota_credit must be 0")
        if (record.get("split") or {}).get("name") != "pending_split":
            errors.append(f"{prefix}: split.name must be pending_split")
        if record.get("formal_admission") is not False:
            errors.append(f"{prefix}: formal_admission must be false")
        if record.get("holdout_mechanism") is not None:
            errors.append(f"{prefix}: holdout_mechanism must be absent")
        sample_id = record.get("sample_id")
        if sample_id in sample_ids:
            errors.append(f"duplicate sample_id: {sample_id}")
        sample_ids.add(sample_id)
        record_part_counts[str(record.get("part"))] += 1

    ledger_path = root / "attempts" / "attempt_ledger.jsonl"
    ledger_events = load_json_or_jsonl(ledger_path)
    units = defaultdict(list)
    for index, event in enumerate(ledger_events, start=1):
        prefix = f"attempt ledger line {index}"
        if event.get("run_id") != RUN_ID:
            errors.append(f"{prefix}: wrong run_id")
        if event.get("quota_credit") != 0:
            errors.append(f"{prefix}: quota_credit must be 0")
        if event.get("formal_admission") is not False:
            errors.append(f"{prefix}: formal_admission must be false")
        key = (event.get("experiment_id"), event.get("unit_id"))
        units[key].append(event.get("status"))
    open_units = {
        f"{experiment}|{unit}": statuses
        for (experiment, unit), statuses in units.items()
        if not statuses or statuses[-1] not in TERMINAL
    }
    if open_units:
        errors.append(f"open attempt units: {sorted(open_units)}")

    required_results = {
        "p2_real_camera_50pair_pilot_v1",
        "p2_real_camera_50pair_visual_audit_v1",
        "p3_flux2_klein_4b_t2i_capability_v1",
        "p4_flux2_klein_16anchor_qualification_v1",
        "p5_flux2_klein_16anchor_four_operation_qualification_v1",
        "p6_two_family_joint16_inpainting_pilot_v1",
        "p7_real_background_ai_insert_paired50_pilot_v1",
        "p7_real_background_ai_insert_paired50_visual_audit_v1",
        "p8_ai_background_real_insert_paired50_pilot_v1",
        "p8_ai_background_real_insert_paired50_visual_audit_v1",
        "p9_multi_source_50unit_topology_pilot_v1",
        "p9_multi_source_50unit_visual_audit_v1",
    }
    missing_results = sorted(required_results - experiment_ids)
    if missing_results:
        errors.append(f"missing required result experiments: {missing_results}")

    status = "passed" if not errors else "failed"
    final_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": EXPERIMENT_ID,
        "part": "shared",
        "status": status,
        "question": "Are all P2-P9 pilot results schema-valid, all diagnostic records quota-zero and pending-split, all attempt units terminal, all required scientific pilots present, and the formal production root untouched?",
        "configuration": {
            "pilot_root": str(root),
            "formal_root": str(formal_root),
            "required_result_experiments": sorted(required_results),
            "sample_role": "diagnostic",
            "quota_credit": 0,
            "split_name": "pending_split",
        },
        "sample_count": len(record_files),
        "metrics": {
            "result_file_count_before_final_audit": len(result_files),
            "result_status_counts": dict(result_status_counts),
            "record_count": len(record_files),
            "record_part_counts": dict(record_part_counts),
            "attempt_event_count": len(ledger_events),
            "attempt_unit_count": len(units),
            "open_attempt_unit_count": len(open_units),
            "required_result_missing_count": len(missing_results),
            "formal_root_exists": formal_root.exists(),
            "error_count": len(errors),
        },
        "failure_cases": errors,
        "decision": "Final quota-zero pilot contract audit passes. Scientific Go/No-Go decisions remain those recorded by each part result and no pilot output is formally admitted." if not errors else "Final audit fails; inspect failure_cases before closing the pilot.",
        "closes_open_item": "p2_p9_quota_zero_pilot_execution",
        "evidence_refs": [
            "attempts/attempt_ledger.jsonl",
            "results/",
            "records/",
            "CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json",
        ],
        "formal_admission": False,
        "started_at": now(),
        "finished_at": now(),
    }
    schema_errors = list(validator.iter_errors(final_result))
    if schema_errors:
        raise ValueError("final result fails schema: " + "; ".join(error.message for error in schema_errors))
    final_path.write_text(json.dumps(final_result, indent=2, sort_keys=True) + "\n")
    print(json.dumps({
        "result": str(final_path),
        "status": status,
        "errors": errors,
        "record_count": len(record_files),
        "result_count_before_final": len(result_files),
        "open_attempt_units": open_units,
        "formal_root_exists": formal_root.exists(),
    }, indent=2))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Reject any formal-production semantics inside the v2 pilot root."""

from __future__ import annotations

import json
import sys
from pathlib import Path


EXPECTED_RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"


def load_records(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    if not text.strip():
        return []
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    if isinstance(value, dict):
        return [value]
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    raise ValueError("expected a JSON object, object array, or JSONL")


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    marker_path = root / "CONTROL" / "PILOT_ONLY_DO_NOT_PROMOTE.json"
    manifest_path = root / "manifests" / "pilot_run_manifest_v1.json"
    errors: list[str] = []

    if not marker_path.is_file():
        errors.append("missing CONTROL/PILOT_ONLY_DO_NOT_PROMOTE.json")
    else:
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        if marker.get("marker") != "PILOT_ONLY_DO_NOT_PROMOTE":
            errors.append("invalid pilot-only marker")
        if marker.get("formal_admission") is not False:
            errors.append("marker formal_admission must be false")

    if not manifest_path.is_file():
        errors.append("missing pilot run manifest")
    else:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != EXPECTED_RUN_ID:
            errors.append("unexpected run_id")
        if manifest.get("scope", {}).get("formal_generation") is not False:
            errors.append("formal_generation must remain false")
        if manifest.get("record_policy", {}).get("promotion_to_formal_is_forbidden") is not True:
            errors.append("promotion_to_formal_is_forbidden must remain true")

    records_root = root / "records"
    for path in sorted(records_root.rglob("*.json")) + sorted(records_root.rglob("*.jsonl")):
        try:
            records = load_records(path)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{path.relative_to(root)}: cannot parse: {exc}")
            continue
        for index, record in enumerate(records, start=1):
            prefix = f"{path.relative_to(root)} record {index}"
            if record.get("sample_role") != "diagnostic":
                errors.append(f"{prefix}: sample_role must be diagnostic")
            if record.get("quota_credit") != 0:
                errors.append(f"{prefix}: quota_credit must be 0")
            if (record.get("split") or {}).get("name") != "pending_split":
                errors.append(f"{prefix}: split.name must be pending_split")
            if record.get("holdout_mechanism") is not None:
                errors.append(f"{prefix}: holdout_mechanism must be absent")

    if errors:
        print("PILOT BOUNDARY FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"PILOT BOUNDARY PASS root={root}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

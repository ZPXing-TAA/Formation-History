from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def apply_review_decisions(output_root: Path, decisions_path: Path, reviewer_id: str) -> dict[str, int]:
    sidecars: dict[str, Path] = {}
    for path in (output_root / "ai_generated_root").rglob("*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        sidecars[record["sample_id"]] = path

    counts = {"pass": 0, "fail": 0}
    seen: set[str] = set()
    with decisions_path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            decision = json.loads(line)
            sample_id = decision.get("sample_id")
            outcome = decision.get("decision")
            reason = decision.get("reason")
            if sample_id in seen:
                raise ValueError(f"duplicate decision for {sample_id} at line {line_no}")
            seen.add(sample_id)
            if sample_id not in sidecars:
                raise KeyError(f"unknown sample_id in decisions line {line_no}: {sample_id}")
            if outcome not in {"pass", "fail"}:
                raise ValueError(f"decision must be pass/fail at line {line_no}")
            if outcome == "fail" and not reason:
                raise ValueError(f"failed review requires reason at line {line_no}")

            path = sidecars[sample_id]
            record = json.loads(path.read_text(encoding="utf-8"))
            if outcome == "pass":
                record.update({
                    "sample_status": "accepted",
                    "qa_status": "pass",
                    "visual_qc_pass": True,
                    "include_in_training": True,
                    "include_in_release": record["redistribution_status"] == "public_release",
                    "rejection_reason": None,
                    "notes": None,
                })
            else:
                record.update({
                    "sample_status": "rejected",
                    "qa_status": "fail",
                    "visual_qc_pass": False,
                    "include_in_training": False,
                    "include_in_release": False,
                    "rejection_reason": reason,
                    "notes": decision.get("notes"),
                })
            record["visual_qc_record"] = {
                "reviewer_id": reviewer_id,
                "reviewed_at_utc": decision.get("reviewed_at_utc", utc_now()),
                "decision": outcome,
                "reason": reason,
            }
            _atomic_json(path, record)
            counts[outcome] += 1
    return counts

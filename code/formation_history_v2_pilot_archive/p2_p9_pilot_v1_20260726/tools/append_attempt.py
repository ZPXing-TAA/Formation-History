#!/usr/bin/env python3
"""Append one immutable event to the pilot attempt ledger."""

from __future__ import annotations

import argparse
import json
import os
import socket
from datetime import datetime
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--part", required=True, choices=["shared", "p2", "p3", "p4", "p5", "p6", "p7", "p8", "p9"])
    parser.add_argument("--unit-id", required=True)
    parser.add_argument("--status", required=True, choices=["started", "completed", "failed", "rejected"])
    parser.add_argument("--evidence-ref", action="append", default=[])
    args = parser.parse_args()

    ledger = args.pilot_root.resolve() / "attempts" / "attempt_ledger.jsonl"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "schema_version": "fh_v2_pilot_attempt_event_v1",
        "run_id": "fhv2-p2-p9-pilot-v1-20260726",
        "experiment_id": args.experiment_id,
        "part": args.part,
        "unit_id": args.unit_id,
        "status": args.status,
        "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "quota_credit": 0,
        "formal_admission": False,
        "evidence_refs": args.evidence_ref,
    }
    with ledger.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=True, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    print(json.dumps(event, ensure_ascii=True, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

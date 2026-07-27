#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import RUN_ID, ensure_pilot_root, sha256_file, utc_now, write_jsonl


TARGETS = (
    ("real_rose_01", "c02_s01", "one foreground pink rose bloom", "a pink rose.", 1),
    ("real_horse_01", "c09_s02", "the large black horse head and neck in the foreground", "a black horse.", 1),
    ("real_photographer_01", "c16_s02", "the single seated person holding a camera", "a person holding a camera.", 1),
    ("real_deer_01", "c25_s04", "the single standing deer in the foreground", "a deer.", 1),
    ("real_clock_01", "c33_s02", "the single ornate wall clock", "a wall clock.", 1),
    ("real_dog_01", "c35_s03", "the single small dog wearing a green coat", "a dog.", 1),
    ("real_bird_01", "c46_s02", "the single gray bird standing on the stone", "a bird.", 1),
    ("real_car_01", "c56_s02", "the single black vintage car in the foreground", "a vintage car.", 1),
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--candidates", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    with args.candidates.open(encoding="utf-8") as handle:
        candidates = {row["candidate_id"]: row for row in (json.loads(line) for line in handle if line.strip())}
    rows = []
    for target_id, candidate_id, description, grounding_text, count in TARGETS:
        candidate = candidates[candidate_id]
        source_path = Path(candidate["normalized_path"])
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        rows.append(
            {
                "schema_version": "fhv2_frozen_instance_target_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "candidate_id": candidate_id,
                "lineage_root_id": candidate["lineage_root_id"],
                "dataset": candidate["dataset"],
                "source_path": str(source_path),
                "source_sha256": sha256_file(source_path),
                "target_description": description,
                "target_count": count,
                "grounding_text": grounding_text,
                "proposal_selector": {"kind": "rank", "value": 1},
                "selection_basis": "human_contact_sheet_review_for_unique_complete_localizable_instance",
                "frozen_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )
    output = root / "manifests/frozen_instance_targets_v2.jsonl"
    write_jsonl(output, rows)
    print(json.dumps({"targets": len(rows), "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

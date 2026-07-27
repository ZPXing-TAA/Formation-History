#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from common import RUN_ID, ensure_pilot_root, sha256_file, utc_now, write_jsonl


TARGET_IDS = {
    "p3_ai_fg_red_vase": "ai_vase_01",
    "p3_ai_fg_potted_plant": "ai_plant_01",
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--p3-assets", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    with args.p3_assets.open(encoding="utf-8") as handle:
        assets = {row["sample_id"]: row for row in (json.loads(line) for line in handle if line.strip())}
    rows = []
    for sample_id, target_id in TARGET_IDS.items():
        asset = assets[sample_id]
        source_path = root / asset["artifacts"]["master"]["path"]
        rows.append(
            {
                "schema_version": "fhv2_frozen_ai_component_target_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "source_sample_id": sample_id,
                "source_path": str(source_path),
                "source_sha256": sha256_file(source_path),
                "target_description": asset["target_description"],
                "target_count": 1,
                "grounding_text": asset["grounding_text"],
                "proposal_selector": {"kind": "rank", "value": 1},
                "selection_basis": "frozen_P3_isolated_foreground_generation_recipe",
                "frozen_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )
    output = root / "manifests/frozen_ai_component_targets_v2.jsonl"
    write_jsonl(output, rows)
    print(json.dumps({"targets": len(rows), "output": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

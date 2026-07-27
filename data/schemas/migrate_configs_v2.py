#!/usr/bin/env python3
"""Bring data/configs/*.json into agreement with the v2 contract set.

Two independent changes:

1. label_truth.policy_ref: fa_qwen_dense_v1 -> fa_qwen_dense_v2, everywhere it
   appears at any nesting depth.

2. FH-SC-002 on the Part 3 config: realign role_bucket with fh_holdout_v1.
   The config had 5 held_out_analysis_candidate rows (1,500); the frozen policy
   holds out 3 (900). ProGAN and SD-v1.4 move to production_pool. See
   holdout_policy_v1.json generator_family.reconciliation_with_existing_config
   for why.

Run:  python3 data/schemas/migrate_configs_v2.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(__file__).parent.parent / "configs"
OLD_POLICY = "fa_qwen_dense_v1"
NEW_POLICY = "fa_qwen_dense_v2"

# fh_holdout_v1 generator_family.held_out_entities
POLICY_HELD_OUT_ROWS = {"StyleGAN-XL", "Z-Image-Turbo", "DALL-E 3"}
PART3_CONFIG = "text_to_image_model_coverage_v1.json"

_SC002_ENTRY = {
    "scope_change_id": "FH-SC-002",
    "decision_date": "2026-07-26",
    "change": "realign_role_bucket_with_frozen_holdout_policy",
    "policy_ref": "fh_holdout_v1",
    "rows_moved_to_production_pool": ["ProGAN", "SD-v1.4"],
    "held_out_rows": sorted(POLICY_HELD_OUT_ROWS),
    "quota_delta": 0,
    "collection_quota_unchanged": True,
    "training_pool_delta": 600,
    "execution_status_normalised": (
        "All 13 rows become mandatory or mandatory_held_out. The inherited "
        "optional_older_baseline and analysis_candidate values contradicted "
        "collection_requirement=mandatory_for_frozen_3900 and the plan's 13/13 "
        "rows requirement: an optional row cannot be a load-bearing training "
        "anchor, and a held-out row that is never collected yields no "
        "transfer_gap."
    ),
    "note": (
        "The 13 rows, the 300-per-row quota and the 3,900 total are unchanged. "
        "Only the future-evaluation role_bucket metadata moves, which Part3 plan "
        "line 48 explicitly allows because it is not an executed split."
    ),
    "decision_source": "fh_holdout_v1_freeze",
}


def _retarget_policy_refs(node: Any, path: str, changes: list[str]) -> Any:
    if isinstance(node, dict):
        return {
            key: (
                (changes.append(f"{path}.{key}: {OLD_POLICY} -> {NEW_POLICY}"), NEW_POLICY)[1]
                if key == "policy_ref" and value == OLD_POLICY
                else _retarget_policy_refs(value, f"{path}.{key}", changes)
            )
            for key, value in node.items()
        }
    if isinstance(node, list):
        return [
            _retarget_policy_refs(item, f"{path}[{index}]", changes)
            for index, item in enumerate(node)
        ]
    return node


def _apply_sc002(config: dict[str, Any], changes: list[str]) -> None:
    held_out_total = 0
    production_total = 0
    for row in config["models"]:
        key = row["parent_model_key"]
        want = (
            "held_out_analysis_candidate"
            if key in POLICY_HELD_OUT_ROWS
            else "production_pool"
        )
        if row["role_bucket"] != want:
            changes.append(f"models[{key}].role_bucket: {row['role_bucket']} -> {want}")
            row["role_bucket"] = want

        # All 13 rows are mandatory collection against the frozen 3,900. The
        # inherited optional_older_baseline / analysis_candidate values were
        # future-evaluation hints, and leaving them contradicts both
        # collection_requirement=mandatory_for_frozen_3900 and the plan's
        # "13/13 rows 均需采集".
        want_status = (
            "mandatory_held_out" if want == "held_out_analysis_candidate" else "mandatory"
        )
        if row["execution_status"] != want_status:
            changes.append(
                f"models[{key}].execution_status: {row['execution_status']} "
                f"-> {want_status}"
            )
            row["execution_status"] = want_status

        if want == "held_out_analysis_candidate":
            held_out_total += row["accepted_root_quota"]
        else:
            production_total += row["accepted_root_quota"]

    for field, value in (
        ("production_accepted_root_quota", production_total),
        ("held_out_accepted_root_quota", held_out_total),
    ):
        if config[field] != value:
            changes.append(f"{field}: {config[field]} -> {value}")
            config[field] = value

    total = production_total + held_out_total
    if total != config["total_accepted_root_quota"]:
        raise SystemExit(
            f"FH-SC-002 would change the frozen collection quota "
            f"({config['total_accepted_root_quota']} -> {total}); refusing"
        )

    scope_changes = config.setdefault("scope_changes", [])
    existing = next(
        (item for item in scope_changes if item.get("scope_change_id") == "FH-SC-002"),
        None,
    )
    if existing is not None:
        # Backfill fields added after the entry was first written, so re-running
        # converges instead of leaving a partial record.
        for key, value in _SC002_ENTRY.items():
            if key not in existing:
                existing[key] = value
                changes.append(f"scope_changes[FH-SC-002].{key}: added")
    else:
        scope_changes.append(
            dict(_SC002_ENTRY)
        )
        changes.append("scope_changes: added FH-SC-002")

    if config.get("role_bucket_status") == "inherited_future_evaluation_metadata_only":
        config["role_bucket_status"] = "frozen_by_fh_holdout_v1"
        changes.append(
            "role_bucket_status: inherited_future_evaluation_metadata_only "
            "-> frozen_by_fh_holdout_v1"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    total_changes = 0
    for path in sorted(CONFIG_DIR.glob("*.json")):
        config = json.loads(path.read_text(encoding="utf-8"))
        changes: list[str] = []
        config = _retarget_policy_refs(config, path.stem, changes)
        if path.name == PART3_CONFIG:
            _apply_sc002(config, changes)

        if changes:
            print(f"{path.name}")
            for change in changes:
                print(f"  {change}")
            if not args.dry_run:
                path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n")
            total_changes += len(changes)
        else:
            print(f"{path.name}: no change")

    print(f"changes={total_changes}{' (dry run)' if args.dry_run else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

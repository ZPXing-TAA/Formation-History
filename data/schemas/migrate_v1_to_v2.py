#!/usr/bin/env python3
"""Build staging-only v1-to-v2 audit records and gap reports.

This helper never grants formal detector admission. Formal v2 records are
rebuilt from frozen quota/split manifests and source masters by the v2 writer.

What this can do mechanically:
  - bump schema_version
  - set quota_credit from sample_role and holdout mechanism (a quota fact only)
  - derive c_label_mode and s_evidence_mode from the fa_qwen_dense_v2 truth table
  - add the transition_band provenance entry
  - carry canonicalization.interpolation forward unchanged
  - recompute contract_status and contract_gaps

What it CANNOT do, and therefore reports instead of guessing:
  - a pinned resample implementation (library and version are unfrozen)
  - the true scale_factor of an already-produced asset
  - codec_generations of an already-produced asset
  - the g_resampling_gate_v1 per-tile stats asset for Parts 4 and 5
  - whether the real transition band is observed or not_applicable

A record with gaps is marked contract_status=evidence_incomplete and, if it
held a detector-facing role, demoted to sample_role=collection /
split=pending_split. It is NOT given quota_credit=0 to make it pass: quota
credit is an immutable fact about whether the unit counts against a frozen
quota, and using it as a validation switch is what previously let a stripped
record with sample_role=training validate clean.

Runs on v1 and v2 alike, so re-running after evidence is filled re-audits the
completeness status. It never restores a detector-facing role or grants formal
admission; only the v2 writer may do that from frozen manifests. It is
idempotent on a complete staging record.

Run:  python3 data/schemas/migrate_v1_to_v2.py <in> [-o <out>] [--report]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))

# One definition of "what is missing", shared with the validator. Duplicating it
# here is how the two drifted apart the first time.
from validate_formation_sample import (  # noqa: E402
    DENSE_TRUTH_TABLE,
    DETECTOR_FACING_ROLES,
    HOLDOUT_ROLES,
    contract_gaps,
)

# fh_holdout_v1: only the generator axis holds out units already inside a
# frozen collection quota, so only it keeps quota_credit=1.
QUOTA_BEARING_HOLDOUT_ROLES = {"held_out_generator"}


def _truth_table_entry(label: str) -> dict[str, Any]:
    entry = DENSE_TRUTH_TABLE.get(label)
    if entry is None:
        raise ValueError(f"no fa_qwen_dense_v2 truth-table entry for {label!r}")
    return entry


def audit_record(record: dict[str, Any]) -> tuple[str, list[str]]:
    """Recompute contract status and gaps for a record of either version.

    Runs on v1 and v2 alike. An early return for v2 is what previously made a
    second pass report an unfixed record as complete, and made re-running after
    production filled the facts a no-op.
    """

    gaps = contract_gaps(record)
    return ("evidence_incomplete" if gaps else "evidence_complete"), gaps


def migrate_record(record: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Return the migrated (or re-audited) record and the gaps that remain."""

    version = record.get("schema_version")
    if version not in ("formation_sample_v1", "formation_sample_v2"):
        raise ValueError(f"unsupported schema_version {version!r}")

    out = json.loads(json.dumps(record))
    out["schema_version"] = "formation_sample_v2"

    label = out["formation"]["history_label"]
    dense = out["dense_labels"]
    targets = dense["model_targets"]
    expected = _truth_table_entry(label)

    # Derived from the contract, not from a second copy of the assignment rules.
    targets["C"]["c_label_mode"] = expected["C"]["c_label_mode"]
    targets["S"]["s_evidence_mode"] = expected["S"]["s_evidence_mode"]

    prov = dense["provenance_maps"]
    if "transition_band" not in prov:
        # B is now an unconditional 3px morphological band for every class, so
        # any real feather or soft-alpha support has to be recorded separately
        # or it is lost. Absent evidence, declare it unknown rather than zero:
        # an all-zero mask here would be a false claim of a hard edge.
        prov["transition_band"] = {
            "status": "unknown",
            "definition": (
                "Real soft-alpha or feather support, distinct from the fixed "
                "3px morphological B band."
            ),
            "source_event_ids": [],
            "reason": (
                "Migrated from fa_qwen_dense_v1, which folded the transition "
                "band into B and recorded no separate support. Resolve to "
                "observed or not_applicable from the recipe before this record "
                "can hold a detector-facing role."
            ),
        }

    if dense.get("policy_version") != "fa_qwen_dense_v2":
        dense["policy_version"] = "fa_qwen_dense_v2"

    # quota_credit is an immutable quota fact derived from the role and the
    # holdout mechanism. It is NOT a completeness signal and NOT a validation
    # switch: writing 0 here to make an incomplete record pass is exactly the
    # bypass this migrator used to create.
    role = out["sample_role"]
    if version == "formation_sample_v2" and "quota_credit" in out:
        # A prior staging pass may already have demoted the role to collection.
        # Re-deriving from that temporary role would mutate an external
        # holdout's immutable credit from 0 to 1 on the second pass.
        pass
    elif role in QUOTA_BEARING_HOLDOUT_ROLES:
        out["quota_credit"] = 1
    elif role in HOLDOUT_ROLES or role == "diagnostic":
        out["quota_credit"] = 0
    else:
        out["quota_credit"] = 1

    status, gaps = audit_record(out)
    out["contract_status"] = status
    if gaps:
        out["contract_gaps"] = gaps
        # An incomplete record must not claim a detector-facing role. Demoting
        # to collection states the truth. A later formal role assignment is a
        # separate v2-writer action sourced from the frozen split manifest.
        if role in DETECTOR_FACING_ROLES:
            out["sample_role"] = "collection"
            out["split"] = dict(out["split"], name="pending_split")
    else:
        out.pop("contract_gaps", None)

    return out, gaps


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--report", action="store_true", help="print gaps only")
    args = parser.parse_args()

    raw = json.loads(args.input.read_text(encoding="utf-8"))
    records = raw if isinstance(raw, list) else [raw]

    migrated: list[dict[str, Any]] = []
    total_gaps = 0
    for record in records:
        out, gaps = migrate_record(record)
        migrated.append(out)
        total_gaps += len(gaps)
        if gaps:
            demoted = out["sample_role"] != record.get("sample_role")
            suffix = " (demoted to collection)" if demoted else ""
            print(
                f"{out['sample_id']}: {out['contract_status']}, "
                f"role={out['sample_role']}, quota_credit={out['quota_credit']}{suffix}"
            )
            for gap in gaps:
                print(f"  needs {gap}")
        else:
            print(
                f"{out['sample_id']}: evidence_complete, role={out['sample_role']}, "
                f"quota_credit={out['quota_credit']}"
            )

    if not args.report:
        target = args.output or args.input
        payload = migrated if isinstance(raw, list) else migrated[0]
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        print(f"wrote {target}")

    print(f"records={len(records)} gaps={total_gaps}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

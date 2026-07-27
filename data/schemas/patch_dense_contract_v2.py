#!/usr/bin/env python3
"""Complete the fa_qwen_dense_v2 truth table so it can drive assertions.

The contract already required truth_table_assertion, but two columns needed to
evaluate it were missing:

  s_evidence_mode  present for parts 4, 5, 6 only
  transition_band  no per-class rule at all, so status=unknown was accepted on
                   records claiming to be detector-ready

Both are derivable from the class definitions already in the contract, so this
fills them rather than inventing policy. Run once; idempotent.
"""

from __future__ import annotations

import json
from pathlib import Path

CONTRACT = Path(__file__).with_name("dense_label_contract_v2.json")

# Derived from each class's own S basis, already stated in the contract.
S_EVIDENCE_MODE = {
    1: (
        "verified_none",
        "No tracked source-relative intervention exists and none was performed; "
        "the zero is a verified fact about the recipe, not an assumption.",
    ),
    2: (
        "deterministic_construction",
        "S support is the donor instance partition, produced by the compositing "
        "recipe rather than annotated.",
    ),
    3: (
        "undefined",
        "No tracked source image exists, so source-relative semantic "
        "intervention is undefined. Must accompany S.status=undefined and m_S=0.",
    ),
    4: (
        "verified_none",
        "Assigned only after 100 percent paired-source content-preservation QA. "
        "This is a verified zero, not an assumed zero, and analysis must be able "
        "to tell the difference.",
    ),
    5: (
        "human_annotated_adjudicated",
        "Semantic support is human-drawn and adjudicated; it cannot be derived "
        "from the process graph.",
    ),
    6: (
        "human_annotated_adjudicated",
        "The causal edit mask is authored and reviewed before the edit is run.",
    ),
    7: (
        "deterministic_construction",
        "S support is the inserted foreground partition, known exactly from the "
        "compositing recipe.",
    ),
    8: (
        "deterministic_construction",
        "S support is the inserted real foreground partition, known exactly from "
        "the compositing recipe.",
    ),
    9: (
        "deterministic_construction",
        "S support is the union of inserted or replaced source partitions, known "
        "exactly from the compositing recipe.",
    ),
}

# B is now a fixed 3px morphological band for every class, so any real feather
# or soft-alpha support lives in transition_band. status=unknown is never
# acceptable on a detector-ready record: it means the recipe was not recorded.
TRANSITION_BAND = {
    1: (
        ["not_applicable"],
        "No local edit and no source partition exists, so there is no transition "
        "to describe.",
    ),
    2: (
        ["observed", "not_applicable"],
        "observed when the splice used feathering or alpha blending, "
        "not_applicable when the recipe specifies a hard-edge paste. The recipe "
        "is known at construction time, so unknown is a recording failure.",
    ),
    3: (
        ["not_applicable"],
        "Source-free generation has no composited boundary.",
    ),
    4: (
        ["not_applicable"],
        "Global regeneration has no local boundary; B is zero everywhere.",
    ),
    5: (
        ["observed", "not_applicable"],
        "observed when the editor emits a soft alpha for the semantic ROI, "
        "not_applicable when the ROI is a hard binary region.",
    ),
    6: (
        ["observed", "not_applicable"],
        "observed when the inpainting family feathers the mask edge, "
        "not_applicable for a hard-masked family. Which of the two applies is a "
        "property of the admitted family and must be recorded per family.",
    ),
    7: (
        ["observed", "not_applicable"],
        "observed when the insert was alpha-composited, not_applicable for a "
        "hard-edge paste.",
    ),
    8: (
        ["observed", "not_applicable"],
        "observed when the insert was alpha-composited, not_applicable for a "
        "hard-edge paste.",
    ),
    9: (
        ["observed", "not_applicable"],
        "observed when any adjacent source pair was blended, not_applicable when "
        "all partitions meet at hard edges.",
    ),
}


def main() -> int:
    contract = json.loads(CONTRACT.read_text(encoding="utf-8"))
    changed = 0

    for entry in contract["truth_table"]["classes"]:
        part = entry["part"]

        mode, basis = S_EVIDENCE_MODE[part]
        if entry["S"].get("s_evidence_mode") != mode:
            if "s_evidence_mode" in entry["S"] and entry["S"]["s_evidence_mode"] != mode:
                raise SystemExit(
                    f"part {part}: contract says s_evidence_mode="
                    f"{entry['S']['s_evidence_mode']}, this script says {mode}; "
                    "resolve by hand rather than overwriting"
                )
            entry["S"]["s_evidence_mode"] = mode
            changed += 1
        entry["S"].setdefault("s_evidence_mode_basis", basis)

        allowed, note = TRANSITION_BAND[part]
        if "transition_band" not in entry:
            entry["transition_band"] = {
                "allowed_status": allowed,
                "forbidden_status": ["unknown"],
                "note": note,
            }
            changed += 1

    requirements = contract["validation_requirements"]
    if not any(item["id"] == "transition_band_status" for item in requirements):
        requirements.append(
            {
                "id": "transition_band_status",
                "where": "validate_formation_sample.py",
                "rule": (
                    "Assert transition_band.status is in the per-class "
                    "allowed_status set for every detector-ready record. "
                    "status=unknown is a hard error there: B no longer carries "
                    "the real transition support, so an unrecorded band means "
                    "the information is lost rather than deferred."
                ),
            }
        )
        changed += 1
    if not any(item["id"] == "s_evidence_mode_assertion" for item in requirements):
        requirements.append(
            {
                "id": "s_evidence_mode_assertion",
                "where": "validate_formation_sample.py",
                "rule": (
                    "Assert s_evidence_mode equals this table's value for the "
                    "record's history_label, for all nine classes. Checking only "
                    "Part 4 leaves the annotated classes free to claim a "
                    "deterministic construction they did not perform."
                ),
            }
        )
        changed += 1

    CONTRACT.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n")
    print(f"patched {CONTRACT.name}: {changed} additions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

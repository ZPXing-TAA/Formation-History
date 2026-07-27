#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from common import RUN_ID, ensure_pilot_root, utc_now, write_json, write_jsonl


P5_VERDICTS = {
    "real_deer_01": ("fail", ["OUTSIDE_M_CHANGE"], "The red ball is added, but its post-edit semantic support crosses the frozen M plus 18 px tolerance."),
    "real_photographer_01": ("fail", ["OUTSIDE_M_CHANGE"], "The backpack is added, but its semantic support extends beyond the frozen addition envelope."),
    "real_clock_01": ("fail", ["OPERATION_NOT_EXECUTED"], "The clock face is altered, but the ornate wall clock is not removed."),
    "real_bird_01": ("pass", [], "The bird is removed, the stone/background is reconstructed, and S stays within M plus tolerance."),
    "real_horse_01": ("pass", [], "The black horse is replaced by a chestnut horse in the intended support, with no visible second semantic edit."),
    "real_car_01": ("fail", ["COLLATERAL_CHANGE"], "The car replacement is present, but people and street content outside the target undergo visible semantic drift."),
    "real_rose_01": ("pass", [], "The rose petals change to yellow while the flower geometry and background remain visually stable."),
    "real_dog_01": ("pass", [], "The coat changes from green to red while the dog and surrounding scene remain visually stable."),
}


P8_A2_VERDICTS = {
    "real_deer_01": ("pass", [], "Scale, ground contact, hue, and scene semantics are plausible after luma-only matching."),
    "real_photographer_01": ("pass", [], "The photographer is plausibly supported by the lawn, with acceptable scale and preserved source color."),
    "real_bird_01": ("uncertain", ["EDGE_OR_SHADOW_ARTIFACT"], "The bird hue is repaired, but its apparent scale and contact shadow remain borderline."),
}


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--flux-trace", type=Path, required=True)
    parser.add_argument("--p5-support", type=Path, required=True)
    parser.add_argument("--p6-trace", type=Path, required=True)
    parser.add_argument("--composite-a1", type=Path, required=True)
    parser.add_argument("--composite-a2", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    flux = load_json(args.flux_trace)
    p5_support = {row["target_id"]: row for row in (json.loads(line) for line in args.p5_support.open(encoding="utf-8") if line.strip())}
    p6 = load_json(args.p6_trace)
    a1 = load_json(args.composite_a1)
    a2 = load_json(args.composite_a2)
    reviews = []

    def add(part: int, sample_id: str, verdict: str, codes: list[str], note: str, evidence: str, scope: str = "sample") -> None:
        reviews.append(
            {
                "schema_version": "fhv2_human_visual_verdict_v2",
                "run_id": RUN_ID,
                "part": part,
                "sample_id": sample_id,
                "review_scope": scope,
                "human_visual_verdict": verdict,
                "failure_codes": codes,
                "review_note": note,
                "evidence": evidence,
                "reviewer": "codex_agent_manual_visual_inspection",
                "reviewed_at": utc_now(),
                "quota_credit": 0,
                "formal_admission": False,
            }
        )

    for case in flux["p3"]["cases"]:
        add(3, case["sample_id"], "pass", [], "The generated asset satisfies its frozen foreground/background role and contains no unrequested semantic unit.", case["artifacts"]["master"]["path"])
    for case in flux["p4"]["cases"]:
        add(4, case["sample_id"], "pass", [], "The requested global relighting/color-grade is visible while identity, object count, geometry, and composition remain visually stable.", flux["p4"]["contact_sheet"])
    for case in flux["p5"]["cases"]:
        verdict, codes, note = P5_VERDICTS[case["target_id"]]
        support = p5_support[case["target_id"]]
        add(5, case["sample_id"], verdict, codes, note, "p5/qa/p5_source_M_output_delta_Sv2_review.png")
        if support["m_equals_s"]:
            raise RuntimeError(f"P5 M and S were conflated for {case['sample_id']}")
    for family in p6["families"]:
        for case in family["cases"]:
            operation = case["operation_family"]
            if operation == "entity_add":
                codes = ["OPERATION_NOT_EXECUTED", "WRONG_OPERATION"]
            elif operation == "entity_remove":
                codes = ["OPERATION_NOT_EXECUTED", "WRONG_OPERATION"]
            elif operation == "entity_replace":
                codes = ["WRONG_OPERATION", "TARGET_IDENTITY_DRIFT"]
            else:
                codes = ["WRONG_OPERATION", "MULTIPLE_ENTITIES_CHANGED"]
            add(6, case["sample_id"], "fail", codes, "Outside-M pixels are exact, but the requested semantic operation is not obeyed; the output changes or duplicates the wrong content inside M.", family["contact_sheet"])
    for case in a2["parts"]["2"]["cases"]:
        add(2, case["sample_id"], "pass", [], "The admitted real foreground mask remains complete in the deterministic real-splice output; placement realism is not a P2 admission criterion.", a2["parts"]["2"]["review_sheet"])
    for case in a1["parts"]["7"]["cases"] + a1["parts"]["8"]["cases"] + a1["parts"]["9"]["cases"]:
        add(case["part"], case["sample_id"], "fail", ["LIGHTING_MISMATCH"], "Per-channel RGB matching introduces visible foreground hue contamination or does not solve scene-light integration.", a1["parts"][str(case["part"])]["review_sheet"], scope="recipe_attempt_a1")
    for case in a2["parts"]["7"]["cases"]:
        add(7, case["sample_id"], "fail", ["LIGHTING_MISMATCH", "EDGE_OR_SHADOW_ARTIFACT"], "Luma-only matching preserves hue, but the studio-lit component remains too bright and crisp for the dim dining background.", a2["parts"]["7"]["review_sheet"], scope="recipe_attempt_a2")
    for case in a2["parts"]["8"]["cases"]:
        verdict, codes, note = P8_A2_VERDICTS[case["component"]["target_id"]]
        add(8, case["sample_id"], verdict, codes, note, a2["parts"]["8"]["review_sheet"], scope="recipe_attempt_a2")
    for case in a2["parts"]["9"]["cases"]:
        add(9, case["sample_id"], "fail", ["SEMANTIC_PAIR_MISMATCH", "LIGHTING_MISMATCH"], "The layer DAG is valid and hue contamination is fixed, but a studio potted plant on open lawn and mixed component illumination are not a defensible final multisource recipe.", a2["parts"]["9"]["review_sheet"], scope="recipe_attempt_a2")

    audit_dir = root / "audits"
    audit_dir.mkdir(parents=True, exist_ok=True)
    output = audit_dir / "part_human_visual_verdicts_v2.jsonl"
    write_jsonl(output, reviews)
    part_summary = {}
    for part in range(2, 10):
        selected = [row for row in reviews if row["part"] == part and row["review_scope"] != "recipe_attempt_a1"]
        part_summary[str(part)] = {
            "reviewed": len(selected),
            "pass": sum(row["human_visual_verdict"] == "pass" for row in selected),
            "fail": sum(row["human_visual_verdict"] == "fail" for row in selected),
            "uncertain": sum(row["human_visual_verdict"] == "uncertain" for row in selected),
        }
    decisions = {
        "2": "GO for mask/renderer pilot; formal production remains out of scope.",
        "3": "GO for the four tested T2I asset roles.",
        "4": "GO for the tested FLUX.2 Klein global operations.",
        "5": "CONDITIONAL by operation: add 0/2, remove 1/2, replace 1/2, attribute 2/2.",
        "6": "NO-GO for both tested inpainting families despite 16/16 outside-M identity passes.",
        "7": "NO-GO; mask/alpha passes but lighting integration recipe fails 2/2.",
        "8": "CONDITIONAL GO for luma-only a2: 2 pass, 1 uncertain; RGB-channel a1 is rejected.",
        "9": "NO-GO; DAG/replay passes but semantic pairing and lighting fail human review.",
    }
    write_json(
        root / "results/part_human_visual_summary_v2.json",
        {
            "schema_version": "fhv2_part_human_visual_summary_v2",
            "run_id": RUN_ID,
            "parts": {part: {**counts, "decision": decisions[part]} for part, counts in part_summary.items()},
            "qwen_authority": "shadow_only_no_effect_on_these_verdicts",
            "quota_credit": 0,
            "formal_admission": False,
        },
    )
    print(json.dumps({"reviews": len(reviews), "parts": part_summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

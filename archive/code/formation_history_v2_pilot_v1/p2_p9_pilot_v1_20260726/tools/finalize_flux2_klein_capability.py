#!/usr/bin/env python3
"""Finalize reviewed FLUX.2 Klein P3-P5 pilot results from raw traces."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path


RUN_ID = "fhv2-p2-p9-pilot-v1-20260726"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_result(root: Path, part: int, payload: dict) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    (root / "results" / f"{payload['experiment_id']}.json").write_text(text, encoding="utf-8")
    part_dir = root / f"p{part}" / "results"
    part_dir.mkdir(parents=True, exist_ok=True)
    (part_dir / f"{payload['experiment_id']}.json").write_text(text, encoding="utf-8")


def common(raw: dict) -> dict:
    return {
        "model_id": raw["model_id"],
        "model_revision": raw["model_revision"],
        "diffusers_git_revision": raw["diffusers_git_revision"],
        "runtime": raw["runtime"],
        "production_canvas": [1024, 1024],
        "detector_canvas": [896, 896],
        "detector_encoding": "image/png",
        "num_inference_steps": 4,
        "guidance_scale": 1.0,
        "sample_role": "diagnostic",
        "quota_credit": 0,
        "split_name": "pending_split",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("pilot_root", type=Path)
    args = parser.parse_args()
    root = args.pilot_root.resolve()
    raw = json.loads((root / "shared" / "traces" / "flux2_klein_p3_p5_capability_raw_v1.json").read_text())
    retry = json.loads((root / "shared" / "traces" / "flux2_klein_p5_attribute_retry2_raw_v1.json").read_text())
    configuration = common(raw)

    p3 = raw["parts"]["p3"]
    p3_cases = p3["cases"]
    p3_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": p3["experiment_id"],
        "part": 3,
        "status": "passed",
        "question": "Can the smallest executable open-weight row produce detector-ready 1024 T2I output and replay exactly for two same-seed calls on ss420h?",
        "configuration": {**configuration, "prompt": p3["prompt"], "seed": p3["seed"]},
        "sample_count": 2,
        "metrics": {
            "same_seed_decoded_pixels_equal": p3["same_seed_decoded_pixels_equal"],
            "same_seed_png_bytes_equal": p3["same_seed_png_bytes_equal"],
            "inference_seconds": [case["runtime"]["elapsed_seconds"] for case in p3_cases],
            "peak_allocated_bytes": max(case["runtime"]["peak_allocated_bytes"] for case in p3_cases),
            "peak_reserved_bytes": max(case["runtime"]["peak_reserved_bytes"] for case in p3_cases),
            "master_png_metadata_keys": [case["master"]["metadata_keys"] for case in p3_cases],
            "visual_audit": {
                "prompt_content_present": True,
                "photographic_output": True,
                "observed": "bakery storefront, two bicycles, overcast documentary-style street view",
            },
        },
        "failure_cases": [],
        "decision": "GO for the P3 capability gate. This validates one model row only; it does not admit the row to formal production or validate the full 13-row roster.",
        "closes_open_item": "P3 minimum executable T2I capability gate",
        "evidence_refs": [
            "shared/traces/flux2_klein_p3_p5_capability_raw_v1.json",
            p3_cases[0]["record"],
            p3_cases[1]["record"],
            p3_cases[0]["master"]["relative_path"],
            p3_cases[0]["detector"]["relative_path"],
        ],
        "formal_admission": False,
        "started_at": raw["started_at"],
        "finished_at": now(),
    }
    write_result(root, 3, p3_result)

    p4 = raw["parts"]["p4"]
    p4_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": p4["experiment_id"],
        "part": 4,
        "status": "passed",
        "question": "Can FLUX.2 Klein perform a full-canvas global edit while preserving source content and emit detector-ready geometry?",
        "configuration": {
            **configuration,
            "prompt": p4["prompt"],
            "seed": p4["seed"],
            "source_image_id": "raise:r00de2590t",
        },
        "sample_count": 1,
        "metrics": {
            "inference_seconds": p4["runtime"]["elapsed_seconds"],
            "peak_allocated_bytes": p4["runtime"]["peak_allocated_bytes"],
            "peak_reserved_bytes": p4["runtime"]["peak_reserved_bytes"],
            "source_output_comparison": p4["source_output_comparison"],
            "visual_audit": {
                "requested_global_change_present": True,
                "preserved_elements": ["camera viewpoint", "clock", "two statues", "facade", "columns", "window layout"],
                "observed_global_changes": ["blue-hour illumination", "heavy rain", "wet reflections", "warm window lights"],
            },
        },
        "failure_cases": [],
        "decision": "GO for the single-root P4 capability gate. Continue to the independent-root preservation/acceptance-yield pilot before editor-family admission.",
        "closes_open_item": "P4 single-root editor capability gate",
        "evidence_refs": [
            "shared/traces/flux2_klein_p3_p5_capability_raw_v1.json",
            p4["record"],
            p4["master"]["relative_path"],
            p4["detector"]["relative_path"],
            raw["source"]["normalized"]["relative_path"],
        ],
        "formal_admission": False,
        "started_at": raw["started_at"],
        "finished_at": now(),
    }
    write_result(root, 4, p4_result)

    p5 = raw["parts"]["p5"]
    visual_cases = [
        {
            "operation": "entity_add",
            "attempt_index": 1,
            "accepted": True,
            "observation": "one red flag added at the requested center balcony; building composition preserved",
        },
        {
            "operation": "entity_remove",
            "attempt_index": 1,
            "accepted": True,
            "observation": "clock removed and localized stone backing reconstructed",
        },
        {
            "operation": "entity_replace",
            "attempt_index": 1,
            "accepted": True,
            "observation": "clock replaced by a same-location circular stained-glass window",
        },
        {
            "operation": "attribute_modify",
            "attempt_index": 1,
            "accepted": False,
            "observation": "turquoise awnings changed, but six unrequested black window canopies also became red",
        },
        {
            "operation": "attribute_modify",
            "attempt_index": 2,
            "accepted": True,
            "observation": "the two turquoise bottom-left awnings changed to red while the black window canopies remained black",
        },
    ]
    first_attempt_cases = {case["operation"]: case for case in p5["cases"]}
    p5_result = {
        "schema_version": "fh_v2_pilot_result_v1",
        "run_id": RUN_ID,
        "experiment_id": p5["experiment_id"],
        "part": 5,
        "status": "passed",
        "question": "Can FLUX.2 Klein realize all four P5 semantic operations on a paired source without unreviewed semantic over-edit?",
        "configuration": {
            **configuration,
            "source_image_id": "raise:r00de2590t",
            "operation_families": ["entity_add", "entity_remove", "entity_replace", "attribute_modify"],
            "annotation_policy": "p5_annotation_v2",
            "containment_tolerance_px_1024": 18,
            "semantic_support_note": "P5 is full-canvas regeneration plus a local semantic ROI; RGB differences outside the semantic ROI are not the S support.",
        },
        "sample_count": 5,
        "metrics": {
            "distinct_operations": 4,
            "attempts": 5,
            "accepted_attempts": 4,
            "rejected_attempts": 1,
            "attempt_acceptance_yield": 0.8,
            "operations_eventually_accepted": 4,
            "first_attempt_metrics": {
                name: {
                    "runtime": case["runtime"],
                    "source_output_comparison": case["source_output_comparison"],
                }
                for name, case in first_attempt_cases.items()
            },
            "attribute_retry2_metrics": {
                "runtime": retry["runtime"],
                "source_output_comparison": retry["source_output_comparison"],
            },
            "visual_audit": visual_cases,
        },
        "failure_cases": ["attribute_modify_attempt_1_semantic_over_edit_of_black_window_canopies"],
        "decision": "GO for the four-operation capability gate after one recorded retry. NO-GO for formal editor-family admission until multi-root acceptance yield and human annotation containment are measured.",
        "closes_open_item": "P5 single-root four-operation editor capability gate",
        "evidence_refs": [
            "shared/traces/flux2_klein_p3_p5_capability_raw_v1.json",
            "shared/traces/flux2_klein_p5_attribute_retry2_raw_v1.json",
            *[case["record"] for case in p5["cases"]],
            retry["record"],
        ],
        "formal_admission": False,
        "started_at": raw["started_at"],
        "finished_at": now(),
    }
    write_result(root, 5, p5_result)
    print(json.dumps({"written": [p3["experiment_id"], p4["experiment_id"], p5["experiment_id"]]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

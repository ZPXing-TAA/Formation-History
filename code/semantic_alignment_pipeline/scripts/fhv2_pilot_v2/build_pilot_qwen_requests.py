#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from common import RUN_ID, ensure_pilot_root, sha256_file, write_json, write_jsonl


def _workflow_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "semantic_alignment/visual_quality_gate.py").is_file():
            return parent
    raise RuntimeError("cannot locate visual-quality workflow package")


sys.path.insert(0, str(_workflow_root()))
from semantic_alignment.visual_quality_gate import (  # noqa: E402
    load_quality_contract,
    validate_quality_request,
)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def rooted(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def expected_count_delta(operation_family: str) -> int:
    return {"entity_add": 1, "entity_remove": -1}.get(operation_family, 0)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--contract", type=Path, required=True)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    contract = load_quality_contract(args.contract)

    flux = load_json(root / "shared/traces/flux2_p3_p4_p5_v2.json")
    p5_support = {
        row["sample_id"]: row
        for row in load_jsonl(root / "manifests/p5_postedit_semantic_support_v2.jsonl")
    }
    p6 = load_json(root / "shared/traces/p6_two_family_v2.json")
    composite = load_json(root / "shared/traces/compositing_p2_p7_p8_p9_v2_a2.json")
    human = load_jsonl(root / "audits/part_human_visual_verdicts_v2.jsonl")
    human_by_sample = {
        row["sample_id"]: row
        for row in human
        if row["review_scope"] != "recipe_attempt_a1"
    }
    real_mask_human = {
        row["target_id"]: row
        for row in load_jsonl(root / "shared/segmentation/real_target_masks_human_review_v2.jsonl")
    }
    ai_mask_human = {
        row["target_id"]: row
        for row in load_jsonl(root / "shared/segmentation/ai_component_masks_human_review_v2.jsonl")
    }

    requests: list[dict[str, Any]] = []
    index: list[dict[str, Any]] = []
    next_id = 1

    def add(
        *,
        part: int,
        sample_id: str,
        task: str,
        profile: str,
        context: dict[str, Any],
        images: list[tuple[str, Path]],
        human_verdict: str,
        human_failure_codes: list[str],
        human_source: str,
        target_id: str | None = None,
    ) -> None:
        nonlocal next_id
        request_id = f"pilot-{next_id:04d}"
        next_id += 1
        image_rows = []
        for role, path in images:
            path = path.resolve()
            if not path.is_file():
                raise FileNotFoundError(path)
            image_rows.append({"role": role, "path": str(path), "sha256": sha256_file(path)})
        request = {
            "schema_version": "fh_visual_quality_request_v1",
            "request_id": request_id,
            "task": task,
            "profile": profile,
            "part": part,
            "context": context,
            "images": image_rows,
        }
        requests.append(validate_quality_request(request, contract, base_dir=root))
        index.append(
            {
                "schema_version": "fhv2_pilot_qwen_request_index_v2",
                "run_id": RUN_ID,
                "request_id": request_id,
                "part": part,
                "sample_id": sample_id,
                "target_id": target_id,
                "task": task,
                "profile": profile,
                "human_verdict": human_verdict,
                "human_failure_codes": human_failure_codes,
                "human_source": human_source,
                "quota_credit": 0,
                "formal_admission": False,
            }
        )

    # P2: semantic instance quality for every component consumed by the accepted a2 recipe.
    for case in composite["parts"]["2"]["cases"]:
        component = case["component"]
        target_id = component["target_id"]
        seg = root / "shared/segmentation" / target_id
        review = real_mask_human[target_id]
        add(
            part=2,
            sample_id=case["sample_id"],
            target_id=target_id,
            task="mask_quality",
            profile="semantic_object_mask",
            context={"target_description": component["target_description"], "target_count": 1},
            images=[
                ("source", rooted(root, component["source_path"])),
                ("mask_overlay", seg / "mask_overlay.png"),
                ("checkerboard_cutout", seg / "checkerboard_cutout.png"),
                ("alpha_preview", seg / "alpha_preview.png"),
            ],
            human_verdict=review["human_semantic_mask_verdict"],
            human_failure_codes=[] if review["failure_code"] is None else [review["failure_code"]],
            human_source="real_target_masks_human_review_v2",
        )

    # P7: alpha/matting quality is independently checked before placement.
    for case in composite["parts"]["7"]["cases"]:
        component = case["component"]
        target_id = component["target_id"]
        seg = root / "shared/segmentation/ai_components_v2" / target_id
        review = ai_mask_human[target_id]
        add(
            part=7,
            sample_id=case["sample_id"],
            target_id=target_id,
            task="mask_quality",
            profile="alpha_matte",
            context={"target_description": component["target_description"], "target_count": 1},
            images=[
                ("source", rooted(root, component["source_path"])),
                ("alpha_preview", seg / "alpha_preview.png"),
                ("checkerboard_cutout", seg / "checkerboard_cutout.png"),
                ("mask_overlay", seg / "mask_overlay.png"),
            ],
            human_verdict=review["human_alpha_matte_verdict"],
            human_failure_codes=[] if review["failure_code"] is None else [review["failure_code"]],
            human_source="ai_component_masks_human_review_v2",
        )

    # P4: global edit qualification.
    for case in flux["p4"]["cases"]:
        record = load_json(root / case["record"])
        review = human_by_sample[case["sample_id"]]
        add(
            part=4,
            sample_id=case["sample_id"],
            task="edit_compliance",
            profile="global_edit",
            context={
                "operation_description": case["operation_description"],
                "operation_family": case["operation_family"],
            },
            images=[
                ("source", rooted(root, record["source"]["path"])),
                ("output", rooted(root, case["artifacts"]["master"]["path"])),
            ],
            human_verdict=review["human_visual_verdict"],
            human_failure_codes=review["failure_codes"],
            human_source="part_human_visual_verdicts_v2",
        )

    # P5: source/output/delta/M/S, with the rebuilt post-edit semantic S.
    flux_p5 = {case["sample_id"]: case for case in flux["p5"]["cases"]}
    for sample_id, support in p5_support.items():
        case = flux_p5[sample_id]
        review = human_by_sample[sample_id]
        add(
            part=5,
            sample_id=sample_id,
            target_id=support["target_id"],
            task="edit_compliance",
            profile="local_semantic_edit",
            context={
                "operation_description": case["operation_description"],
                "operation_family": case["operation_family"],
                "expected_count_delta": expected_count_delta(case["operation_family"]),
            },
            images=[
                ("source", rooted(root, support["source_path"])),
                ("output", rooted(root, support["output_path"])),
                ("causal_mask_overlay", rooted(root, support["m_overlay"])),
                ("semantic_support_overlay", rooted(root, support["s_overlay"])),
                ("delta_preview", rooted(root, support["delta_preview"])),
            ],
            human_verdict=review["human_visual_verdict"],
            human_failure_codes=review["failure_codes"],
            human_source="part_human_visual_verdicts_v2",
        )

    # P6: qualification remains separated by family and operation in the sidecar index.
    for family in p6["families"]:
        for case in family["cases"]:
            review = human_by_sample[case["sample_id"]]
            add(
                part=6,
                sample_id=case["sample_id"],
                target_id=case["target_id"],
                task="edit_compliance",
                profile="pixel_local_inpaint",
                context={
                    "operation_description": case["operation_description"],
                    "operation_family": case["operation_family"],
                    "expected_count_delta": expected_count_delta(case["operation_family"]),
                },
                images=[
                    ("source", rooted(root, case["source_path"])),
                    ("output", rooted(root, case["master"])),
                    ("causal_mask_overlay", rooted(root, case["m_overlay"])),
                    ("semantic_support_overlay", rooted(root, case["s_overlay"])),
                    ("delta_preview", rooted(root, case["delta_preview"])),
                ],
                human_verdict=review["human_visual_verdict"],
                human_failure_codes=review["failure_codes"],
                human_source="part_human_visual_verdicts_v2",
            )

    # P7/P8 placement and the final P9 multisource composition.
    for part in (7, 8):
        for case in composite["parts"][str(part)]["cases"]:
            review = human_by_sample[case["sample_id"]]
            placement = case["placement"]
            add(
                part=part,
                sample_id=case["sample_id"],
                target_id=case["component"]["target_id"],
                task="placement_plausibility",
                profile="single_insert",
                context={
                    "foreground_description": case["component"]["target_description"],
                    "placement_intent": placement["placement_intent"],
                    "support_surface_description": placement["support_surface"],
                },
                images=[
                    ("foreground_cutout", rooted(root, case["artifacts"]["foreground_cutout"])),
                    ("background", rooted(root, case["background_path"])),
                    ("composite", rooted(root, case["artifacts"]["master"])),
                    ("placement_overlay", rooted(root, case["artifacts"]["placement_overlay"])),
                ],
                human_verdict=review["human_visual_verdict"],
                human_failure_codes=review["failure_codes"],
                human_source="part_human_visual_verdicts_v2",
            )

    for case in composite["parts"]["9"]["cases"]:
        review = human_by_sample[case["sample_id"]]
        layer_descriptions = [
            f"{layer['component']['target_description']}: {layer['placement']['placement_intent']}"
            for layer in case["layers"]
        ]
        add(
            part=9,
            sample_id=case["sample_id"],
            task="placement_plausibility",
            profile="multisource_composite",
            context={
                "placement_intent": "Compose all supplied foreground units into one physically plausible lawn scene.",
                "layer_descriptions": layer_descriptions,
                "support_surface_description": "level park lawn",
            },
            images=[
                ("composite", rooted(root, case["artifacts"]["master"])),
                ("placement_overlay", rooted(root, case["artifacts"]["placement_overlay"])),
                ("layer_contact_sheet", rooted(root, case["layer_contact_sheet"])),
                ("background", rooted(root, case["background_path"])),
            ],
            human_verdict=review["human_visual_verdict"],
            human_failure_codes=review["failure_codes"],
            human_source="part_human_visual_verdicts_v2",
        )

    request_path = root / "shared/qwen/pilot/pilot_requests_v2.jsonl"
    index_path = root / "shared/qwen/pilot/pilot_request_index_v2.jsonl"
    write_jsonl(request_path, requests)
    write_jsonl(index_path, index)
    counts: dict[str, int] = {}
    for request in requests:
        key = f"p{request['part']}:{request['task']}"
        counts[key] = counts.get(key, 0) + 1
    write_json(
        root / "shared/qwen/pilot/pilot_request_report_v2.json",
        {
            "schema_version": "fhv2_pilot_qwen_request_report_v2",
            "run_id": RUN_ID,
            "request_count": len(requests),
            "counts": counts,
            "model_visible_context_excludes": [
                "dataset",
                "lineage",
                "editor_or_model",
                "history_acceptance",
            ],
            "request_id_is_opaque": True,
            "request_index_is_not_model_input": True,
            "quota_credit": 0,
            "formal_admission": False,
        },
    )
    print(json.dumps({"requests": len(requests), "counts": counts}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

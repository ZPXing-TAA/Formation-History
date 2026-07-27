#!/usr/bin/env python3
from __future__ import annotations

import argparse
import inspect
import json
import platform
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageOps

from semantic_alignment.qualification import (
    P6_OPERATIONS,
    append_jsonl,
    asset_ref,
    ensure_run_root,
    sha256_file,
    utc_now,
    write_json,
)


def load_models(gdino_path: Path, sam2_checkpoint: Path, sam2_config: str, device: str):
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    from transformers import AutoProcessor, GroundingDinoForObjectDetection

    processor = AutoProcessor.from_pretrained(gdino_path, local_files_only=True)
    gdino = GroundingDinoForObjectDetection.from_pretrained(
        gdino_path, local_files_only=True
    ).to(device)
    gdino.eval()
    sam2 = build_sam2(
        sam2_config,
        str(sam2_checkpoint),
        device=device,
        apply_postprocessing=False,
    )
    return processor, gdino, SAM2ImagePredictor(sam2)


def detect(
    image: Image.Image,
    grounding_text: str,
    processor,
    model,
    device: str,
    box_threshold: float,
    text_threshold: float,
) -> list[dict[str, Any]]:
    inputs = processor(images=image, text=grounding_text, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = model(**inputs)
    signature = inspect.signature(processor.post_process_grounded_object_detection)
    kwargs: dict[str, Any] = {"target_sizes": [(image.height, image.width)]}
    if "box_threshold" in signature.parameters:
        kwargs.update(box_threshold=box_threshold, text_threshold=text_threshold)
    else:
        kwargs["threshold"] = box_threshold
    result = processor.post_process_grounded_object_detection(outputs, inputs.input_ids, **kwargs)[0]
    labels = result.get("text_labels") or result.get("labels") or [grounding_text] * len(result["boxes"])
    rows = []
    for score, box, label in zip(result["scores"], result["boxes"], labels):
        rows.append(
            {
                "score": float(score.detach().cpu()),
                "box_xyxy": [float(value) for value in box.detach().cpu().tolist()],
                "label": str(label),
            }
        )
    return sorted(rows, key=lambda row: row["score"], reverse=True)


def choose_detection(detections: list[dict[str, Any]], selector: dict[str, Any]) -> dict[str, Any]:
    if not detections:
        raise RuntimeError("NO_GROUNDING_DETECTION")
    if selector.get("kind") != "rank":
        raise ValueError(f"unsupported proposal selector: {selector}")
    index = int(selector["value"]) - 1
    if index < 0 or index >= len(detections):
        raise RuntimeError("GROUNDING_RANK_OUT_OF_RANGE")
    return detections[index]


def segment(image: Image.Image, detection: dict[str, Any], predictor) -> tuple[np.ndarray, float, list[float]]:
    predictor.set_image(np.asarray(image.convert("RGB")))
    box = np.asarray(detection["box_xyxy"], dtype=np.float32)[None, :]
    masks, scores, _ = predictor.predict(
        point_coords=None,
        point_labels=None,
        box=box,
        multimask_output=True,
    )
    index = int(np.argmax(scores))
    binary = masks[index].astype(np.uint8)
    return binary, float(scores[index]), [float(value) for value in scores.tolist()]


def segment_with_proposal_fallback(
    image: Image.Image,
    detections: list[dict[str, Any]],
    selector: dict[str, Any],
    predictor,
    *,
    max_attempts: int,
    retry_reference: float,
) -> tuple[dict[str, Any], np.ndarray, float, list[float], list[dict[str, Any]]]:
    primary = choose_detection(detections, selector)
    primary_index = detections.index(primary)
    ordered_indices = [primary_index] + [
        index for index in range(len(detections)) if index != primary_index
    ]
    attempts: list[dict[str, Any]] = []
    candidates: list[tuple[dict[str, Any], np.ndarray, float, list[float]]] = []
    for attempt_index, detection_index in enumerate(ordered_indices[:max_attempts], 1):
        detection = detections[detection_index]
        binary, sam_iou, proposal_ious = segment(image, detection, predictor)
        metrics = mask_metrics(Image.fromarray(binary * 255, "L"))
        attempts.append(
            {
                "attempt_index": attempt_index,
                "detection_rank": detection_index + 1,
                "grounding_score": detection["score"],
                "sam_selected_iou": sam_iou,
                "sam_proposal_ious": proposal_ious,
                "mask_metrics": metrics,
            }
        )
        candidates.append((detection, binary, sam_iou, proposal_ious))
        if attempt_index == 1 and sam_iou >= retry_reference and metrics["pixel_count"] > 0:
            break

    if not candidates:
        raise RuntimeError("NO_SEGMENTATION_PROPOSAL")
    selected_index = max(
        range(len(candidates)),
        key=lambda index: (
            candidates[index][2],
            candidates[index][0]["score"],
            -index,
        ),
    )
    selected, binary, sam_iou, proposal_ious = candidates[selected_index]
    for index, attempt in enumerate(attempts):
        attempt["selected"] = index == selected_index
    return selected, binary, sam_iou, proposal_ious, attempts


def normalize_1024(path: Path) -> Image.Image:
    with Image.open(path) as opened:
        image = ImageOps.exif_transpose(opened).convert("RGB")
    return ImageOps.fit(
        image,
        (1024, 1024),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )


def save_png(path: Path, image: Image.Image) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=False, compress_level=4)


def overlay(image: Image.Image, mask: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    tint = Image.new("RGB", image.size, color)
    alpha = mask.convert("L").point(lambda value: 112 if value else 0)
    return Image.composite(tint, image.convert("RGB"), alpha)


def mask_metrics(mask: Image.Image) -> dict[str, Any]:
    binary = (np.asarray(mask.convert("L")) > 0).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    edge = np.concatenate((binary[0], binary[-1], binary[:, 0], binary[:, -1]))
    area = int(binary.sum())
    bbox = mask.getbbox()
    return {
        "pixel_count": area,
        "area_fraction": float(area / binary.size),
        "connected_components": int(max(0, count - 1)),
        "edge_touch_fraction": float(edge.mean()),
        "bbox_xyxy": list(bbox) if bbox else None,
        "largest_component_pixels": int(stats[1:, cv2.CC_STAT_AREA].max()) if count > 1 else 0,
    }


def frame_margin(bbox: tuple[int, int, int, int] | None, canvas: int = 1024) -> int:
    if bbox is None:
        return 0
    left, top, right, bottom = bbox
    return min(left, top, canvas - right, canvas - bottom)


def operation_recipe_map(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    recipes = {row["operation_family"]: row for row in payload.get("recipes", [])}
    if set(recipes) != P6_OPERATIONS:
        raise ValueError("recipe contract must define exactly the four P6 operations")
    return recipes


def ledger_row(run_id: str, case: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "fhv2_qualification_attempt_ledger_v1",
        "run_id": run_id,
        "attempt_id": f"{case['case_id']}:mask:a1",
        "attempt_index": 1,
        "stage": "fresh_grounded_semantic_instance_to_M_causal",
        "status": "completed_diagnostic",
        "failure_code": None if result["mask_machine_gate"] == "pass" else "MASK_MACHINE_GATE_FAILED",
        "quota_credit": 0,
        "formal_admission": False,
        "root_id": case["root_id"],
        "operation_family": case["operation_family"],
        "inputs": [{"path": case["source_path"], "sha256": result["original_source_sha256"]}],
        "outputs": [result["source_asset"], result["semantic_instance_asset"], result["M_causal_asset"]],
        "recipe": result["mask_recipe"],
        "recorded_at": utc_now(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare fresh P6 FLUX Fill inputs and causal masks.")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--recipe-contract", type=Path, required=True)
    parser.add_argument("--gdino-path", type=Path, required=True)
    parser.add_argument("--sam2-checkpoint", type=Path, required=True)
    parser.add_argument("--sam2-config", default="configs/sam2.1/sam2.1_hiera_t.yaml")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--box-threshold", type=float, default=0.28)
    parser.add_argument("--text-threshold", type=float, default=0.22)
    parser.add_argument("--max-proposal-attempts", type=int, default=3)
    parser.add_argument("--sam-retry-reference", type=float, default=0.70)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    output_path = root / "manifests" / "p6_flux1_fill_input_manifest.json"
    if output_path.exists():
        raise FileExistsError(output_path)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    recipe_payload = json.loads(args.recipe_contract.read_text(encoding="utf-8"))
    recipes = operation_recipe_map(recipe_payload)
    cases = config.get("cases", [])
    if {case.get("operation_family") for case in cases} != P6_OPERATIONS:
        raise ValueError("input config must contain exactly the four frozen P6 operations")
    for case in cases:
        if case.get("split") != "train":
            raise ValueError(f"qualification input is not train-side: {case.get('case_id')}")

    load_started = time.perf_counter()
    processor, gdino, predictor = load_models(
        args.gdino_path.resolve(),
        args.sam2_checkpoint.resolve(),
        args.sam2_config,
        args.device,
    )
    model_load_seconds = time.perf_counter() - load_started
    results: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for case in cases:
        source_original = Path(case["source_path"]).resolve()
        source = normalize_1024(source_original)
        case_dir = root / "assets" / "p6_inputs" / case["case_id"]
        case_dir.mkdir(parents=True, exist_ok=False)
        source_path = case_dir / "source_1024.png"
        semantic_path = case_dir / "semantic_instance_preedit.png"
        causal_path = case_dir / "M_causal_1024.png"
        save_png(source_path, source)

        detections: list[dict[str, Any]] = []
        selected: dict[str, Any] | None = None
        sam_iou: float | None = None
        proposal_ious: list[float] = []
        proposal_attempts: list[dict[str, Any]] = []
        operation = case["operation_family"]
        transition_width = int(case["transition_width_1024"])
        if operation == "entity_add":
            semantic = Image.new("L", (1024, 1024), 0)
            causal = Image.new("L", (1024, 1024), 0)
            effect_box = tuple(case["effect_support_envelope_xyxy_1024"])
            left, top, right, bottom = effect_box
            causal_box = (
                max(0, left - transition_width),
                max(0, top - transition_width),
                min(1024, right + transition_width),
                min(1024, bottom + transition_width),
            )
            ImageDraw.Draw(causal).rounded_rectangle(
                causal_box, radius=28 + transition_width, fill=255
            )
            target_bbox = effect_box
            workflow = "contextual_effect_support_envelope_plus_inner_transition_v2"
        else:
            detections = detect(
                source,
                case["grounding_text"],
                processor,
                gdino,
                args.device,
                args.box_threshold,
                args.text_threshold,
            )
            if detections:
                selected, binary, sam_iou, proposal_ious, proposal_attempts = (
                    segment_with_proposal_fallback(
                        source,
                        detections,
                        case["proposal_selector"],
                        predictor,
                        max_attempts=args.max_proposal_attempts,
                        retry_reference=args.sam_retry_reference,
                    )
                )
            else:
                binary = np.zeros((1024, 1024), dtype=np.uint8)
            semantic = Image.fromarray(binary * 255, "L")
            kernel = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE,
                (transition_width * 2 + 1, transition_width * 2 + 1),
            )
            causal_array = cv2.dilate(binary, kernel, iterations=1)
            causal = Image.fromarray(causal_array * 255, "L")
            target_bbox = semantic.getbbox()
            workflow = "grounding_dino_tiny_ranked_box_to_sam2_instance_plus_inner_transition_v2"

        save_png(semantic_path, semantic)
        save_png(causal_path, causal)
        save_png(case_dir / "semantic_instance_overlay.png", overlay(source, semantic, (35, 220, 80)))
        save_png(case_dir / "M_causal_overlay.png", overlay(source, causal, (255, 50, 35)))
        semantic_metrics = mask_metrics(semantic)
        causal_metrics = mask_metrics(causal)
        detection_ok = operation == "entity_add" or (
            selected is not None and selected["score"] >= args.box_threshold
        )
        observed_frame_margin = frame_margin(target_bbox)
        complete_in_frame = target_bbox is not None and observed_frame_margin >= transition_width
        frame_ok = operation not in {"entity_remove", "entity_replace"} or complete_in_frame
        closure = case["attached_support_closure"]
        closure_ok = operation not in {"entity_remove", "entity_replace"} or closure in {
            "included_in_M",
            "target_has_no_attached_support",
        }
        contextual_ok = operation != "entity_add" or (
            case.get("contextual_intent_present") is True
            and bool(case.get("support_relation"))
            and frame_margin(causal.getbbox()) >= 0
        )
        structural_ok = causal_metrics["pixel_count"] > 0 and causal_metrics["area_fraction"] <= 0.70
        gate_checks = {
            "detection_available": detection_ok,
            "nonempty_and_not_scene_filling": structural_ok,
            "operation_specific_frame_margin": frame_ok,
            "attached_support_closure": closure_ok,
            "contextual_intent_and_support": contextual_ok,
        }
        gate = all(gate_checks.values())
        gate_reasons = [name for name, passed in gate_checks.items() if not passed]
        recipe_contract = recipes[operation]
        if case["method"] not in recipe_contract["method_candidates"]:
            raise ValueError(f"method is not frozen for {operation}: {case['method']}")
        operation_contract = {
            "operation_family": operation,
            "prompt_contract_version": recipe_contract["prompt_contract_version"],
            "mask_contract_version": recipe_contract["mask_contract_version"],
            "method": case["method"],
            "target_eligibility": {
                "status": "pass" if gate else "fail",
                "eligible_for_inference": bool(gate),
                "complete_in_frame": complete_in_frame,
                "frame_margin_px": observed_frame_margin,
                "attached_support_closure": closure,
                "risk_flags": case.get("risk_flags", []),
                "gate_reasons": gate_reasons,
                "segmentation_assessment": {
                    "sam_score_role": "diagnostic_not_universal_hard_gate",
                    "connected_components_role": "diagnostic_not_universal_hard_gate",
                    "minimum_area_role": "diagnostic_not_universal_hard_gate",
                    "proposal_attempts": len(proposal_attempts),
                    "selected_proposal_rank": (
                        detections.index(selected) + 1 if selected is not None else None
                    ),
                    "selected_sam_iou": sam_iou,
                },
            },
            "effect_support_policy": recipe_contract["effect_support_policy"],
            "transition_treatment": {
                "mode": "contextual_support_aware" if operation == "entity_add" else "inner_feather",
                "inside_M_causal": True,
                "width_px": transition_width,
            },
            "outside_M_exact_identity": True,
            "generative_event_required": case["generative_event_required"],
            "geometry_preservation_target": case["geometry_preservation_target"],
            "contextual_intent_present": case["contextual_intent_present"],
            "support_relation": case.get("support_relation"),
            "S_candidate_policy": {
                "p60_delta_use": "review_localization_only",
                "low_threshold_rgb_max": 10,
                "low_threshold_use": "raw_localization_candidate",
                "high_confidence_channel": "adaptive_p60_diagnostic_only",
                "stored_S_candidate_morphology": "none",
                "overlay_morphology_only": True,
                "semantic_ground_truth": False,
                "requires_human_adjudication": True,
            },
        }
        mask_recipe = {
            "workflow": workflow,
            "grounding_dino_path": str(args.gdino_path.resolve()),
            "grounding_dino_revision": args.gdino_path.resolve().name,
            "grounding_text": case.get("grounding_text"),
            "box_threshold": args.box_threshold,
            "text_threshold": args.text_threshold,
            "proposal_selector": case.get("proposal_selector"),
            "proposal_fallback": {
                "max_attempts": args.max_proposal_attempts,
                "sam_retry_reference": args.sam_retry_reference,
                "reference_is_hard_gate": False,
                "attempts": proposal_attempts,
            },
            "sam2_checkpoint": str(args.sam2_checkpoint.resolve()),
            "sam2_checkpoint_sha256": sha256_file(args.sam2_checkpoint.resolve()),
            "sam2_config": args.sam2_config,
            "transition_width_1024": transition_width,
            "effect_support_envelope_xyxy_1024": case.get("effect_support_envelope_xyxy_1024"),
            "causal_envelope_xyxy_1024": list(causal.getbbox()) if causal.getbbox() else None,
            "inner_transition_fully_inside_M_causal": True,
            "semantic_instance_retained_separately": True,
        }
        result = {
            **case,
            "recipe_version": recipe_contract["recipe_version"],
            "operation_contract": operation_contract,
            "original_source_sha256": sha256_file(source_original),
            "source_asset": asset_ref(root, source_path, f"{case['case_id']}-source"),
            "semantic_instance_asset": asset_ref(root, semantic_path, f"{case['case_id']}-semantic-instance"),
            "M_causal_asset": asset_ref(root, causal_path, f"{case['case_id']}-M-causal"),
            "semantic_overlay_ref": str((case_dir / "semantic_instance_overlay.png").relative_to(root)),
            "M_overlay_ref": str((case_dir / "M_causal_overlay.png").relative_to(root)),
            "detections": detections,
            "selected_detection": selected,
            "sam2_predicted_iou": sam_iou,
            "sam2_proposal_ious": proposal_ious,
            "semantic_instance_metrics": semantic_metrics,
            "M_causal_metrics": causal_metrics,
            "mask_recipe": mask_recipe,
            "mask_machine_gate": "pass" if gate else "fail",
            "human_mask_review": "pending",
            "quota_credit": 0,
            "formal_admission": False,
        }
        results.append(result)
        ledger.append(ledger_row(args.run_id, case, result))

    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)
    payload = {
        "schema_version": "fhv2_p6_flux1_fill_input_manifest_v1",
        "run_id": args.run_id,
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "input_config_sha256": sha256_file(args.config.resolve()),
        "operation_recipe_contract_sha256": sha256_file(args.recipe_contract.resolve()),
        "runtime": {
            "host": platform.node(),
            "python": platform.python_version(),
            "torch": torch.__version__,
            "opencv": cv2.__version__,
            "device": args.device,
            "model_load_seconds": model_load_seconds,
        },
        "cases": results,
        "created_at": utc_now(),
    }
    write_json(output_path, payload)
    print(json.dumps({"manifest": str(output_path), "mask_gates": {row["case_id"]: row["mask_machine_gate"] for row in results}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

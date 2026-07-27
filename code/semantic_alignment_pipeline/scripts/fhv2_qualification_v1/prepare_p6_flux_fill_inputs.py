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
    count, labels, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    if count > 1:
        component = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        binary = (labels == component).astype(np.uint8)
    return binary, float(scores[index]), [float(value) for value in scores.tolist()]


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
    parser.add_argument("--gdino-path", type=Path, required=True)
    parser.add_argument("--sam2-checkpoint", type=Path, required=True)
    parser.add_argument("--sam2-config", default="configs/sam2.1/sam2.1_hiera_t.yaml")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--box-threshold", type=float, default=0.28)
    parser.add_argument("--text-threshold", type=float, default=0.22)
    args = parser.parse_args()
    root = ensure_run_root(args.root, args.run_id)
    output_path = root / "manifests" / "p6_flux1_fill_input_manifest.json"
    if output_path.exists():
        raise FileExistsError(output_path)
    config = json.loads(args.config.read_text(encoding="utf-8"))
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
        if case["operation_family"] == "entity_add":
            semantic = Image.new("L", (1024, 1024), 0)
            causal = Image.new("L", (1024, 1024), 0)
            ImageDraw.Draw(causal).rounded_rectangle(
                tuple(case["intent_envelope_xyxy_1024"]), radius=28, fill=255
            )
            workflow = "versioned_empty_water_intent_envelope_v1"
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
            selected = choose_detection(detections, case["proposal_selector"])
            binary, sam_iou, proposal_ious = segment(source, selected, predictor)
            semantic = Image.fromarray(binary * 255, "L")
            radius = int(case["causal_dilation_radius_1024"])
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (radius * 2 + 1, radius * 2 + 1))
            causal_array = cv2.dilate(binary, kernel, iterations=1)
            causal = Image.fromarray(causal_array * 255, "L")
            workflow = "grounding_dino_tiny_ranked_box_to_sam2_instance_then_operation_dilation_v1"

        save_png(semantic_path, semantic)
        save_png(causal_path, causal)
        save_png(case_dir / "semantic_instance_overlay.png", overlay(source, semantic, (35, 220, 80)))
        save_png(case_dir / "M_causal_overlay.png", overlay(source, causal, (255, 50, 35)))
        semantic_metrics = mask_metrics(semantic)
        causal_metrics = mask_metrics(causal)
        detection_ok = case["operation_family"] == "entity_add" or (
            selected is not None
            and selected["score"] >= args.box_threshold
            and sam_iou is not None
            and sam_iou >= 0.70
        )
        gate = (
            detection_ok
            and causal_metrics["connected_components"] == 1
            and 0.002 <= causal_metrics["area_fraction"] <= 0.70
        )
        mask_recipe = {
            "workflow": workflow,
            "grounding_dino_path": str(args.gdino_path.resolve()),
            "grounding_dino_revision": args.gdino_path.resolve().name,
            "grounding_text": case.get("grounding_text"),
            "box_threshold": args.box_threshold,
            "text_threshold": args.text_threshold,
            "proposal_selector": case.get("proposal_selector"),
            "sam2_checkpoint": str(args.sam2_checkpoint.resolve()),
            "sam2_checkpoint_sha256": sha256_file(args.sam2_checkpoint.resolve()),
            "sam2_config": args.sam2_config,
            "causal_dilation_radius_1024": case.get("causal_dilation_radius_1024"),
            "intent_envelope_xyxy_1024": case.get("intent_envelope_xyxy_1024"),
            "semantic_instance_retained_separately": True,
        }
        result = {
            **case,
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

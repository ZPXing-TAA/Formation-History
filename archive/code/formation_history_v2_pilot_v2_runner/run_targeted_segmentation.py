#!/usr/bin/env python3
from __future__ import annotations

import argparse
import inspect
import json
import math
import platform
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from common import (
    RUN_ID,
    append_jsonl,
    attempt_record,
    ensure_pilot_root,
    relative,
    save_png,
    sha256_file,
    utc_now,
    write_json,
    write_jsonl,
)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def load_models(
    gdino_path: Path,
    sam2_checkpoint: Path,
    sam2_config: str,
    device: str,
):
    from transformers import AutoProcessor, GroundingDinoForObjectDetection
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    processor = AutoProcessor.from_pretrained(gdino_path, local_files_only=True)
    gdino = GroundingDinoForObjectDetection.from_pretrained(
        gdino_path,
        local_files_only=True,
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
    labels = result.get("text_labels")
    if labels is None:
        labels = result.get("labels")
    if labels is None:
        labels = [grounding_text] * len(result["boxes"])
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


def choose_detection(detections: list[dict[str, Any]], target: dict[str, Any]) -> dict[str, Any]:
    if not detections:
        raise RuntimeError("NO_GROUNDING_DETECTION")
    selector = target.get("proposal_selector", {"kind": "rank", "value": 1})
    if selector["kind"] == "rank":
        index = int(selector["value"]) - 1
        if index < 0 or index >= len(detections):
            raise RuntimeError("GROUNDING_RANK_OUT_OF_RANGE")
        return detections[index]
    if selector["kind"] == "closest_center":
        cx, cy = [float(value) for value in selector["value"]]
        return min(
            detections,
            key=lambda row: (
                ((row["box_xyxy"][0] + row["box_xyxy"][2]) / 2 / 1024 - cx) ** 2
                + ((row["box_xyxy"][1] + row["box_xyxy"][3]) / 2 / 1024 - cy) ** 2
            ),
        )
    raise RuntimeError(f"unsupported proposal selector: {selector}")


def segment(image: Image.Image, detection: dict[str, Any], predictor) -> tuple[np.ndarray, float, list[float]]:
    rgb = np.asarray(image.convert("RGB"))
    predictor.set_image(rgb)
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


def matte(image: Image.Image, binary: np.ndarray, downsample: int = 512) -> np.ndarray:
    from pymatting import estimate_alpha_cf

    height, width = binary.shape
    kernel = np.ones((7, 7), np.uint8)
    eroded = cv2.erode(binary, kernel, iterations=2)
    dilated = cv2.dilate(binary, kernel, iterations=2)
    trimap = np.full(binary.shape, 0.5, dtype=np.float64)
    trimap[dilated == 0] = 0.0
    trimap[eroded > 0] = 1.0
    rgb = np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0
    if max(width, height) > downsample:
        scale = downsample / max(width, height)
        small_size = (max(2, round(width * scale)), max(2, round(height * scale)))
        rgb_small = cv2.resize(rgb, small_size, interpolation=cv2.INTER_AREA)
        trimap_small = cv2.resize(trimap, small_size, interpolation=cv2.INTER_NEAREST)
        alpha = estimate_alpha_cf(rgb_small, trimap_small)
        alpha = cv2.resize(alpha, (width, height), interpolation=cv2.INTER_LINEAR)
    else:
        alpha = estimate_alpha_cf(rgb, trimap)
    alpha[dilated == 0] = 0.0
    alpha[eroded > 0] = 1.0
    return np.clip(alpha, 0.0, 1.0)


def checkerboard(size: tuple[int, int], cell: int = 32) -> Image.Image:
    width, height = size
    yy, xx = np.indices((height, width))
    values = np.where(((xx // cell) + (yy // cell)) % 2 == 0, 224, 168).astype(np.uint8)
    return Image.fromarray(np.repeat(values[..., None], 3, axis=2), "RGB")


def build_evidence(image: Image.Image, mask: Image.Image, alpha: Image.Image) -> dict[str, Image.Image]:
    tint = Image.new("RGB", image.size, (255, 45, 35))
    overlay_alpha = mask.point(lambda value: 112 if value else 0)
    overlay = Image.composite(tint, image, overlay_alpha)
    rgba = image.copy().convert("RGBA")
    rgba.putalpha(alpha)
    check = checkerboard(image.size).convert("RGBA")
    check.alpha_composite(rgba)
    alpha_preview = Image.merge("RGB", (alpha, alpha, alpha))
    return {
        "mask_overlay": overlay,
        "checkerboard_cutout": check.convert("RGB"),
        "alpha_preview": alpha_preview,
    }


def mask_metrics(binary: np.ndarray, alpha: np.ndarray) -> dict[str, Any]:
    count, _, stats, _ = cv2.connectedComponentsWithStats(binary.astype(np.uint8), 8)
    height, width = binary.shape
    edge = np.concatenate((binary[0], binary[-1], binary[:, 0], binary[:, -1]))
    binary_pixels = int(binary.sum())
    soft = np.logical_and(alpha > 0.0, alpha < 1.0)
    return {
        "area_fraction": binary_pixels / (width * height),
        "connected_components": max(0, count - 1),
        "edge_touch_fraction": float(edge.mean()),
        "soft_alpha_fraction": float(soft.mean()),
        "alpha_support_fraction": float((alpha > 0.0).mean()),
        "empty": binary_pixels == 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--gdino-path", type=Path, required=True)
    parser.add_argument("--sam2-checkpoint", type=Path, required=True)
    parser.add_argument("--sam2-config", default="configs/sam2.1/sam2.1_hiera_t.yaml")
    parser.add_argument("--device", default="cuda:4")
    parser.add_argument("--box-threshold", type=float, default=0.28)
    parser.add_argument("--text-threshold", type=float, default=0.22)
    parser.add_argument("--run-name", default="v2")
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    targets = load_jsonl(args.targets)
    if not targets:
        raise RuntimeError("target manifest is empty")
    output_manifest = root / "manifests" / f"targeted_segmentation_results_{args.run_name}.jsonl"
    if output_manifest.exists():
        raise FileExistsError(output_manifest)
    load_started = time.perf_counter()
    processor, gdino, predictor = load_models(
        args.gdino_path.resolve(),
        args.sam2_checkpoint.resolve(),
        args.sam2_config,
        args.device,
    )
    model_load_seconds = time.perf_counter() - load_started
    results = []
    for index, target in enumerate(targets):
        target_id = target["target_id"]
        attempt_id = f"segment:{target_id}:a1"
        started_at = utc_now()
        source_path = Path(target["source_path"])
        image = Image.open(source_path).convert("RGB")
        case_dir = root / "shared/segmentation" / args.run_name / target_id
        case_dir.mkdir(parents=True, exist_ok=False)
        try:
            detections = detect(
                image,
                target["grounding_text"],
                processor,
                gdino,
                args.device,
                args.box_threshold,
                args.text_threshold,
            )
            selected = choose_detection(detections, target)
            binary, predicted_iou, proposal_ious = segment(image, selected, predictor)
            alpha_array = matte(image, binary)
            mask = Image.fromarray(binary * 255, "L")
            alpha = Image.fromarray(np.round(alpha_array * 255).astype(np.uint8), "L")
            mask_path = case_dir / "semantic_mask.png"
            alpha_path = case_dir / "alpha_matte.png"
            mask_artifact = save_png(mask, mask_path)
            alpha_artifact = save_png(alpha, alpha_path)
            evidence_artifacts: dict[str, dict[str, Any]] = {}
            for role, evidence in build_evidence(image, mask, alpha).items():
                evidence_artifacts[role] = save_png(evidence, case_dir / f"{role}.png")
            metrics = mask_metrics(binary, alpha_array)
            machine_gate = (
                not metrics["empty"]
                and metrics["connected_components"] == 1
                and 0.002 <= metrics["area_fraction"] <= 0.70
                and selected["score"] >= args.box_threshold
                and predicted_iou >= 0.70
            )
            result = {
                "schema_version": "fhv2_targeted_segmentation_result_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "source_path": str(source_path),
                "source_sha256": sha256_file(source_path),
                "target_description": target["target_description"],
                "target_count": int(target["target_count"]),
                "grounding_text": target["grounding_text"],
                "proposal_selector": target.get("proposal_selector", {"kind": "rank", "value": 1}),
                "detections": detections,
                "selected_detection": selected,
                "sam2_predicted_iou": predicted_iou,
                "sam2_proposal_ious": proposal_ious,
                "metrics": metrics,
                "artifacts": {
                    "semantic_mask": {**mask_artifact, "path": relative(root, mask_path)},
                    "alpha_matte": {**alpha_artifact, "path": relative(root, alpha_path)},
                    **{
                        role: {**artifact, "path": relative(root, Path(artifact["path"]))}
                        for role, artifact in evidence_artifacts.items()
                    },
                },
                "machine_gate": "pass_candidate" if machine_gate else "fail",
                "human_visual_verdict": "pending",
                "formal_admission": False,
                "quota_credit": 0,
                "started_at": started_at,
                "finished_at": utc_now(),
            }
            results.append(result)
            outputs = [
                {"role": role, "path": artifact["path"], "sha256": artifact["file_sha256"]}
                for role, artifact in result["artifacts"].items()
            ]
            append_jsonl(
                root / "attempts/attempt_ledger.jsonl",
                attempt_record(
                    attempt_id=attempt_id,
                    stage="targeted_grounding_sam2_matting",
                    status="completed" if machine_gate else "rejected",
                    inputs=[{"role": "source", "path": str(source_path), "sha256": result["source_sha256"]}],
                    outputs=outputs,
                    recipe={
                        "grounding_dino_path": str(args.gdino_path),
                        "grounding_dino_revision": args.gdino_path.name,
                        "grounding_text": target["grounding_text"],
                        "box_threshold": args.box_threshold,
                        "text_threshold": args.text_threshold,
                        "sam2_checkpoint": str(args.sam2_checkpoint),
                        "sam2_checkpoint_sha256": sha256_file(args.sam2_checkpoint),
                        "sam2_config": args.sam2_config,
                        "alpha_matting": "pymatting.estimate_alpha_cf_512_trimap_7px_x2",
                        "device": args.device,
                    },
                    failure_code=None if machine_gate else "SEGMENTATION_MACHINE_GATE_FAILED",
                ),
            )
        except Exception as error:
            result = {
                "schema_version": "fhv2_targeted_segmentation_result_v2",
                "run_id": RUN_ID,
                "target_id": target_id,
                "source_path": str(source_path),
                "target_description": target["target_description"],
                "grounding_text": target["grounding_text"],
                "machine_gate": "error",
                "error": f"{type(error).__name__}: {error}",
                "human_visual_verdict": "not_reviewable",
                "formal_admission": False,
                "quota_credit": 0,
                "started_at": started_at,
                "finished_at": utc_now(),
            }
            results.append(result)
            append_jsonl(
                root / "attempts/attempt_ledger.jsonl",
                attempt_record(
                    attempt_id=attempt_id,
                    stage="targeted_grounding_sam2_matting",
                    status="failed",
                    inputs=[{"role": "source", "path": str(source_path), "sha256": sha256_file(source_path)}],
                    outputs=[],
                    recipe={
                        "grounding_dino_path": str(args.gdino_path),
                        "grounding_text": target["grounding_text"],
                        "sam2_checkpoint": str(args.sam2_checkpoint),
                        "device": args.device,
                    },
                    failure_code=result["error"],
                ),
            )
        write_jsonl(output_manifest, results, exclusive=False)

    write_json(
        root / "results" / f"targeted_segmentation_summary_{args.run_name}.json",
        {
            "schema_version": "fhv2_targeted_segmentation_summary_v2",
            "run_id": RUN_ID,
            "segmentation_run_name": args.run_name,
            "sample_count": len(results),
            "machine_pass_candidates": sum(row["machine_gate"] == "pass_candidate" for row in results),
            "machine_fails": sum(row["machine_gate"] == "fail" for row in results),
            "errors": sum(row["machine_gate"] == "error" for row in results),
            "model_load_seconds": model_load_seconds,
            "runtime": {
                "host": platform.node(),
                "python": platform.python_version(),
                "torch": torch.__version__,
                "opencv": cv2.__version__,
                "device": args.device,
            },
            "human_visual_verdict": "pending_100_percent_review",
            "quota_credit": 0,
            "formal_admission": False,
        },
    )
    print(json.dumps({"results": len(results), "output": str(output_manifest)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

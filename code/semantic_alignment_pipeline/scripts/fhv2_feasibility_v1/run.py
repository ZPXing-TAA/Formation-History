#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import platform
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


PART_LABELS = {
    1: "real",
    2: "real_splice",
    3: "text_to_image",
    4: "i2i_global",
    5: "i2i_global_local_semantic",
    6: "inpaint_pixel_local",
    7: "real_background_ai_insert",
    8: "ai_background_real_insert",
    9: "multi_source_composite",
}
PNG_MEDIA_TYPE = "image/png"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return "sha256:" + digest.hexdigest()


def sha256_pixels(image: Image.Image) -> str:
    digest = hashlib.sha256()
    digest.update(image.mode.encode("ascii"))
    digest.update(str(image.size).encode("ascii"))
    digest.update(image.tobytes())
    return "sha256:" + digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o644), "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def append_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        for row in rows:
            handle.write(canonical_json(row) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def save_png(path: Path, image: Image.Image) -> None:
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=False, compress_level=4)


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def safe_id(value: str) -> str:
    return value.replace(":", "__").replace("/", "_")


def asset_ref(root: Path, path: Path, asset_id: str) -> dict[str, Any]:
    path = path.resolve()
    relative = path.relative_to(root.resolve())
    with Image.open(path) as image:
        width, height = image.size
        mode = image.mode
        decoded = sha256_pixels(image)
    return {
        "asset_id": asset_id,
        "path": str(relative),
        "sha256": sha256_file(path),
        "decoded_pixel_sha256": decoded,
        "width": width,
        "height": height,
        "mode": mode,
        "media_type": PNG_MEDIA_TYPE,
    }


def boundary(root: Path, run_id: str) -> dict[str, Any]:
    marker = load_json(root / "CONTROL" / "DIAGNOSTIC_ONLY_DO_NOT_PROMOTE.json")
    expected = {
        "run_id": run_id,
        "quota_credit": 0,
        "sample_role": "qualification_only",
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_writeback_allowed": False,
    }
    mismatches = {
        key: (marker.get(key), value)
        for key, value in expected.items()
        if marker.get(key) != value
    }
    if mismatches:
        raise RuntimeError(f"diagnostic boundary mismatch: {mismatches}")
    return marker


def common_record(config: dict[str, Any], part: int, sample_id: str) -> dict[str, Any]:
    return {
        "schema_version": "fhv2_feasibility_record_v1",
        "run_id": config["run_id"],
        "baseline_commit": config["baseline"]["commit"],
        "sample_id": sample_id,
        "part": part,
        "history_label": PART_LABELS[part],
        "sample_role": "qualification_only",
        "quota_credit": 0,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "split": "diagnostic_connected_component_not_final_detector_split",
        "vlm": {"mode": "shadow_only", "admission_authority": "none"},
    }


def ledger_base(config: dict[str, Any], attempt_id: str, part: int, stage: str) -> dict[str, Any]:
    return {
        "schema_version": "fhv2_feasibility_attempt_ledger_v1",
        "run_id": config["run_id"],
        "attempt_id": attempt_id,
        "attempt_index": 1,
        "part": part,
        "history_label": PART_LABELS[part],
        "stage": stage,
        "quota_credit": 0,
        "formal_admission": False,
        "best_of": False,
        "recorded_at": utc_now(),
    }


def init_root(root: Path, config: dict[str, Any], config_path: Path) -> None:
    if root.exists():
        raise FileExistsError(f"refusing existing diagnostic root: {root}")
    root.mkdir(parents=True)
    for relative in (
        "CONTROL",
        "assets/sources",
        "attempts",
        "logs",
        "manifests",
        "preflight",
        "records",
        "reports",
        "results",
        "tools",
    ):
        (root / relative).mkdir(parents=True, exist_ok=False)
    marker = {
        "schema_version": "fhv2_p1_p9_feasibility_boundary_v1",
        "run_id": config["run_id"],
        "baseline_id": config["baseline"]["baseline_id"],
        "baseline_commit": config["baseline"]["commit"],
        "quota_credit": 0,
        "sample_role": "qualification_only",
        "diagnostic_only": True,
        "formal_admission": False,
        "pilot_outputs_promoted": False,
        "production_writeback_allowed": False,
        "formal_generation_revoked": True,
        "supersedes_formal_p3_batch_direction": True,
        "created_at": utc_now(),
    }
    write_json(root / "CONTROL" / "DIAGNOSTIC_ONLY_DO_NOT_PROMOTE.json", marker)
    # Existing current qualification tools check this narrower marker name.
    write_json(
        root / "CONTROL" / "QUALIFICATION_ONLY_DO_NOT_PROMOTE.json",
        {
            "schema_version": "fhv2_qualification_boundary_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "sample_role": "qualification_only",
            "formal_admission": False,
            "pilot_outputs_promoted": False,
            "production_writeback_allowed": False,
            "baseline_commit": config["baseline"]["commit"],
            "diagnostic_only": True,
            "created_at": marker["created_at"],
        },
    )
    shutil.copy2(config_path, root / "CONTROL" / config_path.name)


def load_source_lookup(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    wanted = {row["root_id"] for row in config["source_roots"]}
    base = Path(config["paths"]["finalization_root"])
    found: dict[str, dict[str, Any]] = {}
    for dataset in ("raise", "fivek"):
        path = base / "manifests" / f"{dataset}_finalized_v1.jsonl"
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                if row["image_id"] in wanted:
                    found[row["image_id"]] = row
    missing = sorted(wanted - set(found))
    if missing:
        raise RuntimeError(f"source roots missing from current finalization manifests: {missing}")
    return found


def render_raw_master(source_path: Path) -> Image.Image:
    import rawpy

    with rawpy.imread(str(source_path)) as raw:
        rgb = raw.postprocess(
            use_camera_wb=True,
            use_auto_wb=False,
            no_auto_bright=False,
            no_auto_scale=False,
            bright=1.0,
            gamma=(2.4, 12.92),
            output_bps=8,
            output_color=rawpy.ColorSpace.sRGB,
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
            highlight_mode=rawpy.HighlightMode.Clip,
            fbdd_noise_reduction=rawpy.FBDDNoiseReductionMode.Off,
            median_filter_passes=0,
            half_size=False,
            four_color_rgb=False,
        )
    image = Image.fromarray(rgb, "RGB")
    return ImageOps.fit(
        image,
        (1024, 1024),
        method=Image.Resampling.LANCZOS,
        centering=(0.5, 0.5),
    )


def run_masters(root: Path, config: dict[str, Any], p6_template: Path | None) -> None:
    boundary(root, config["run_id"])
    lookup = load_source_lookup(config)
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for spec in config["source_roots"]:
        root_id = spec["root_id"]
        source = lookup[root_id]
        case_dir = root / "assets" / "sources" / safe_id(root_id)
        case_dir.mkdir(parents=True, exist_ok=False)
        started = time.perf_counter()
        item = ledger_base(
            config,
            f"{safe_id(root_id)}:raw-master:a1",
            spec["part"],
            "camera_raw_to_1024_lossless_master",
        )
        try:
            master = render_raw_master(Path(source["source_image_path"]))
            master_path = case_dir / "master_1024.png"
            detector_path = case_dir / "detector_view_896.png"
            save_png(master_path, master)
            save_png(detector_path, master.resize((896, 896), Image.Resampling.LANCZOS))
            master_asset = asset_ref(root, master_path, f"{safe_id(root_id)}-master")
            detector_asset = asset_ref(root, detector_path, f"{safe_id(root_id)}-detector")
            status = "completed_diagnostic"
            failure = None
        except Exception as exc:
            master_asset = None
            detector_asset = None
            status = "failed"
            failure = f"{type(exc).__name__}:{exc}"
            (root / "logs" / f"{safe_id(root_id)}_raw_decode_error.txt").write_text(
                failure + "\n", encoding="utf-8"
            )
        row = {
            **spec,
            "dataset_id": source["dataset_id"],
            "source_image_path": source["source_image_path"],
            "source_sha256": "sha256:" + source["source_sha256"],
            "proxy_path_audit_only": source["image_path"],
            "proxy_sha256_audit_only": "sha256:" + source["proxy_sha256"],
            "master": master_asset,
            "detector_view": detector_asset,
            "status": status,
            "failure_code": failure,
        }
        rows.append(row)
        item.update(
            {
                "status": status,
                "failure_code": failure,
                "root_id": root_id,
                "root_ownership": f"diagnostic-part-{spec['part']}",
                "source_path": source["source_image_path"],
                "source_sha256": row["source_sha256"],
                "outputs": [value for value in (master_asset, detector_asset) if value],
                "raw_recipe": "camera_wb_srgb_autobright_AHD_v1_diagnostic",
                "elapsed_seconds": time.perf_counter() - started,
                "runtime": {
                    "python": platform.python_version(),
                    "rawpy": __import__("rawpy").__version__,
                    "pillow": Image.__version__,
                },
            }
        )
        ledger.append(item)
    write_json(
        root / "manifests" / "source_roster_and_masters.json",
        {
            "schema_version": "fhv2_feasibility_source_roster_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "geometry": "camera RAW -> 1024x1024 lossless PNG master -> 896x896 lossless PNG Lanczos detector view",
            "proxy_use": "audit_and_selection_only_not_detector_input",
            "sources": rows,
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)
    by_id = {row["root_id"]: row for row in rows}
    for spec in config["source_roots"]:
        if spec["part"] != 1:
            continue
        source = by_id[spec["root_id"]]
        record = common_record(config, 1, f"p1-{safe_id(spec['root_id'])}")
        record.update(
            {
                "lineage_roots": [spec["root_id"]],
                "connected_lineage_component_id": f"diag-p1-{safe_id(spec['root_id'])}",
                "source_dataset": source["dataset_id"],
                "source_raw_sha256": source["source_sha256"],
                "production_master": source["master"],
                "detector_view": source["detector_view"],
                "formation_check": "single_camera_root_no_generator_event",
                "codec_generation": "png_lossless_master_g1_to_png_lossless_detector_g2",
                "diagnostic_status": source["status"],
            }
        )
        write_json(root / "records" / f"{record['sample_id']}.json", record)
    if p6_template is not None:
        template = load_json(p6_template)
        for case in template["cases"]:
            master = by_id[case["root_id"]]["master"]
            if master is None:
                raise RuntimeError(f"P6 raw master unavailable: {case['root_id']}")
            case["source_path"] = str((root / master["path"]).resolve())
        template["run_scope"] = "quota_zero_p1_p9_feasibility_from_raw_master"
        template["upstream_geometry"] = "fresh camera RAW decode to 1024 PNG before P6 mask preparation"
        write_json(root / "manifests" / "p6_inputs_from_raw_master.json", template)


def source_map(root: Path) -> dict[str, dict[str, Any]]:
    payload = load_json(root / "manifests" / "source_roster_and_masters.json")
    rows = list(payload["sources"])
    for path in sorted((root / "manifests").glob("source_roster_and_masters_amendment_*.json")):
        rows.extend(load_json(path)["sources"])
    return {row["root_id"]: row for row in rows}


def run_source_amendment(root: Path, config: dict[str, Any]) -> None:
    boundary(root, config["run_id"])
    existing = source_map(root)
    missing_specs = [row for row in config["source_roots"] if row["root_id"] not in existing]
    if not missing_specs:
        raise RuntimeError("source amendment has no new roots")
    lookup = load_source_lookup(config)
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for spec in missing_specs:
        source = lookup[spec["root_id"]]
        case_dir = root / "assets" / "sources" / safe_id(spec["root_id"])
        case_dir.mkdir(parents=True, exist_ok=False)
        started = time.perf_counter()
        master_asset = None
        detector_asset = None
        failure = None
        try:
            master = render_raw_master(Path(source["source_image_path"]))
            master_path = case_dir / "master_1024.png"
            detector_path = case_dir / "detector_view_896.png"
            save_png(master_path, master)
            save_png(detector_path, master.resize((896, 896), Image.Resampling.LANCZOS))
            master_asset = asset_ref(root, master_path, f"{safe_id(spec['root_id'])}-master")
            detector_asset = asset_ref(root, detector_path, f"{safe_id(spec['root_id'])}-detector")
            status = "completed_diagnostic"
        except Exception as exc:
            status = "failed"
            failure = f"{type(exc).__name__}:{exc}"
        row = {
            **spec,
            "dataset_id": source["dataset_id"],
            "source_image_path": source["source_image_path"],
            "source_sha256": "sha256:" + source["source_sha256"],
            "proxy_path_audit_only": source["image_path"],
            "proxy_sha256_audit_only": "sha256:" + source["proxy_sha256"],
            "master": master_asset,
            "detector_view": detector_asset,
            "status": status,
            "failure_code": failure,
            "amendment_id": config["runtime_amendment"]["id"],
        }
        rows.append(row)
        item = ledger_base(
            config,
            f"{safe_id(spec['root_id'])}:raw-master-amendment:a1",
            spec["part"],
            "camera_raw_to_1024_lossless_master_runtime_amendment",
        )
        item.update(
            {
                "status": status,
                "failure_code": failure,
                "root_id": spec["root_id"],
                "root_ownership": f"diagnostic-part-{spec['part']}",
                "source_path": source["source_image_path"],
                "source_sha256": row["source_sha256"],
                "outputs": [value for value in (master_asset, detector_asset) if value],
                "selection_amendment": config["runtime_amendment"],
                "elapsed_seconds": time.perf_counter() - started,
            }
        )
        ledger.append(item)
    write_json(
        root / "manifests" / "source_roster_and_masters_amendment_v1.json",
        {
            "schema_version": "fhv2_feasibility_source_roster_amendment_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "amendment": config["runtime_amendment"],
            "sources": rows,
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)


def load_segmentation_models(config: dict[str, Any], device: str):
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor
    from transformers import AutoProcessor, GroundingDinoForObjectDetection

    gdino_path = Path(config["paths"]["grounding_dino"])
    processor = AutoProcessor.from_pretrained(gdino_path, local_files_only=True)
    model = GroundingDinoForObjectDetection.from_pretrained(
        gdino_path, local_files_only=True
    ).to(device)
    model.eval()
    sam = build_sam2(
        "configs/sam2.1/sam2.1_hiera_t.yaml",
        config["paths"]["sam2_checkpoint"],
        device=device,
        apply_postprocessing=False,
    )
    return processor, model, SAM2ImagePredictor(sam)


def detect_and_segment(
    image: Image.Image,
    text: str,
    selector_rank: int,
    processor,
    model,
    predictor,
    device: str,
    box_threshold: float = 0.28,
    text_threshold: float = 0.22,
) -> tuple[Image.Image, dict[str, Any]]:
    import torch

    inputs = processor(images=image, text=text, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = model(**inputs)
    signature = inspect.signature(processor.post_process_grounded_object_detection)
    kwargs: dict[str, Any] = {"target_sizes": [(image.height, image.width)]}
    if "box_threshold" in signature.parameters:
        kwargs.update(box_threshold=box_threshold, text_threshold=text_threshold)
    else:
        kwargs["threshold"] = box_threshold
    result = processor.post_process_grounded_object_detection(outputs, inputs.input_ids, **kwargs)[0]
    labels = result.get("text_labels") or result.get("labels") or [text] * len(result["boxes"])
    detections = [
        {
            "score": float(score.detach().cpu()),
            "box_xyxy": [float(value) for value in box.detach().cpu().tolist()],
            "label": str(label),
        }
        for score, box, label in zip(result["scores"], result["boxes"], labels)
    ]
    detections.sort(key=lambda row: row["score"], reverse=True)
    if selector_rank < 1 or selector_rank > len(detections):
        raise RuntimeError(f"NO_GROUNDING_PROPOSAL_AT_RANK_{selector_rank}")
    selected = detections[selector_rank - 1]
    predictor.set_image(np.asarray(image.convert("RGB")).copy())
    box = np.asarray(selected["box_xyxy"], dtype=np.float32)[None, :]
    masks, scores, _ = predictor.predict(
        point_coords=None,
        point_labels=None,
        box=box,
        multimask_output=True,
    )
    index = int(np.argmax(scores))
    mask = Image.fromarray(masks[index].astype(np.uint8) * 255, "L")
    return mask, {
        "grounding_text": text,
        "box_threshold": box_threshold,
        "text_threshold": text_threshold,
        "detections": detections,
        "selected_rank": selector_rank,
        "selected_detection": selected,
        "sam_selected_iou": float(scores[index]),
        "sam_proposal_ious": [float(value) for value in scores.tolist()],
    }


def mask_metrics(mask: Image.Image) -> dict[str, Any]:
    import cv2

    binary = (np.asarray(mask.convert("L")) > 0).astype(np.uint8)
    count, _, stats, _ = cv2.connectedComponentsWithStats(binary, 8)
    area = int(binary.sum())
    bbox = mask.getbbox()
    margin = 0 if bbox is None else min(bbox[0], bbox[1], 1024 - bbox[2], 1024 - bbox[3])
    largest = int(stats[1:, cv2.CC_STAT_AREA].max()) if count > 1 else 0
    return {
        "pixel_count": area,
        "area_fraction": float(area / binary.size),
        "connected_components": int(max(0, count - 1)),
        "largest_component_pixels": largest,
        "largest_component_fraction": float(largest / max(1, area)),
        "bbox_xyxy": list(bbox) if bbox else None,
        "frame_margin_px": margin,
        "touches_frame": bool(bbox and margin == 0),
    }


def overlay(image: Image.Image, mask: Image.Image, color: tuple[int, int, int]) -> Image.Image:
    tint = Image.new("RGB", image.size, color)
    alpha = mask.convert("L").point(lambda value: 112 if value else 0)
    return Image.composite(tint, image.convert("RGB"), alpha)


def segment_case(
    root: Path,
    config: dict[str, Any],
    spec: dict[str, Any],
    image: Image.Image,
    image_asset: dict[str, Any],
    processor,
    model,
    predictor,
    device: str,
    output_group: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    case_id = spec["case_id"]
    case_dir = root / "assets" / output_group / case_id
    case_dir.mkdir(parents=True, exist_ok=False)
    item = ledger_base(config, f"{case_id}:mask:a1", spec["part"], "grounded_instance_mask")
    started = time.perf_counter()
    try:
        hard, inference = detect_and_segment(
            image,
            spec["grounding_text"],
            int(spec.get("selector_rank", 1)),
            processor,
            model,
            predictor,
            device,
        )
        metrics = mask_metrics(hard)
        machine_pass = (
            metrics["pixel_count"] > 0
            and metrics["area_fraction"] <= 0.70
            and inference["selected_detection"]["score"] >= 0.28
        )
        portable = (
            machine_pass
            and metrics["frame_margin_px"] >= 8
            and metrics["largest_component_fraction"] >= 0.90
        )
        status = "completed_diagnostic"
        failure = None
    except Exception as exc:
        hard = Image.new("L", (1024, 1024), 0)
        inference = {"error": f"{type(exc).__name__}:{exc}"}
        metrics = mask_metrics(hard)
        machine_pass = False
        portable = False
        status = "failed"
        failure = inference["error"]
    alpha = hard.filter(ImageFilter.GaussianBlur(2.0))
    hard_path = case_dir / "hard_support_1024.png"
    alpha_path = case_dir / "alpha_soft_1024.png"
    overlay_path = case_dir / "mask_overlay_1024.png"
    save_png(hard_path, hard)
    save_png(alpha_path, alpha)
    save_png(overlay_path, overlay(image, hard, (35, 220, 80)))
    row: dict[str, Any] = {
        **spec,
        "input_asset": image_asset,
        "hard_support": asset_ref(root, hard_path, f"{case_id}-hard"),
        "alpha_soft": asset_ref(root, alpha_path, f"{case_id}-alpha"),
        "overlay": asset_ref(root, overlay_path, f"{case_id}-overlay"),
        "inference": inference,
        "metrics": metrics,
        "mask_machine_status": "pass" if machine_pass else "fail",
        "portable_component_status": (
            "pass"
            if portable
            else "fail"
            if spec.get("portable_component_required")
            else "not_applicable"
        ),
        "full_sample_status": "not_evaluated",
        "quota_credit": 0,
        "formal_admission": False,
        "created_at": utc_now(),
    }
    if spec["part"] == 5:
        dilation = int(spec.get("causal_dilation_px", 24))
        causal = hard.filter(ImageFilter.MaxFilter(dilation * 2 + 1))
        causal_path = case_dir / "M_causal_1024.png"
        effect_path = case_dir / "E_declared_1024.png"
        causal_overlay_path = case_dir / "M_causal_overlay_1024.png"
        save_png(causal_path, causal)
        save_png(effect_path, hard)
        save_png(causal_overlay_path, overlay(image, causal, (255, 50, 35)))
        row.update(
            {
                "M_causal": asset_ref(root, causal_path, f"{case_id}-M-causal"),
                "M_causal_overlay": asset_ref(root, causal_overlay_path, f"{case_id}-M-overlay"),
                "E_declared": asset_ref(root, effect_path, f"{case_id}-E-declared"),
                "E_declared_frozen_before_edit": True,
                "E_declared_frozen_at": utc_now(),
                "S_actual_status": "not_established_before_edit",
            }
        )
    item.update(
        {
            "status": status,
            "failure_code": failure,
            "root_id": spec.get("root_id"),
            "input": image_asset,
            "outputs": [row["hard_support"], row["alpha_soft"], row["overlay"]],
            "mask_machine_status": row["mask_machine_status"],
            "portable_component_status": row["portable_component_status"],
            "model_id": "IDEA-Research/grounding-dino-tiny + SAM2.1-hiera-tiny",
            "model_revisions": {
                "grounding_dino": Path(config["paths"]["grounding_dino"]).name,
                "sam2_checkpoint_sha256": sha256_file(Path(config["paths"]["sam2_checkpoint"])),
            },
            "elapsed_seconds": time.perf_counter() - started,
        }
    )
    return row, item


def run_pre_masks(root: Path, config: dict[str, Any], gpu: int) -> None:
    boundary(root, config["run_id"])
    import torch

    device = f"cuda:{gpu}"
    torch.cuda.set_device(gpu)
    processor, model, predictor = load_segmentation_models(config, device)
    sources = source_map(root)
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for spec in config["mask_cases"]:
        source = sources[spec["root_id"]]
        image = Image.open(root / source["master"]["path"]).convert("RGB")
        row, item = segment_case(
            root,
            config,
            spec,
            image,
            source["master"],
            processor,
            model,
            predictor,
            device,
            "preedit_masks",
        )
        rows.append(row)
        ledger.append(item)
        print(json.dumps({"case_id": spec["case_id"], "mask": row["mask_machine_status"], "portable": row["portable_component_status"]}), flush=True)
    write_json(
        root / "manifests" / "preedit_mask_manifest.json",
        {
            "schema_version": "fhv2_feasibility_preedit_masks_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "mask_machine_portable_and_full_sample_are_distinct": True,
            "cases": rows,
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)


def run_mask_amendment(root: Path, config: dict[str, Any], gpu: int) -> None:
    boundary(root, config["run_id"])
    import torch

    existing = mask_case_map(root)
    missing_specs = [row for row in config["mask_cases"] if row["case_id"] not in existing]
    if not missing_specs:
        raise RuntimeError("mask amendment has no new cases")
    device = f"cuda:{gpu}"
    torch.cuda.set_device(gpu)
    processor, model, predictor = load_segmentation_models(config, device)
    sources = source_map(root)
    rows: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    for spec in missing_specs:
        source = sources[spec["root_id"]]
        image = Image.open(root / source["master"]["path"]).convert("RGB")
        row, item = segment_case(
            root,
            config,
            spec,
            image,
            source["master"],
            processor,
            model,
            predictor,
            device,
            "preedit_masks_amendment",
        )
        row["amendment_id"] = config["runtime_amendment"]["id"]
        item["selection_amendment"] = config["runtime_amendment"]
        rows.append(row)
        ledger.append(item)
        print(json.dumps({"case_id": spec["case_id"], "mask": row["mask_machine_status"], "portable": row["portable_component_status"]}), flush=True)
    write_json(
        root / "manifests" / "preedit_mask_manifest_amendment_v1.json",
        {
            "schema_version": "fhv2_feasibility_preedit_masks_amendment_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "amendment": config["runtime_amendment"],
            "cases": rows,
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)


def image_delta(source: Image.Image, output: Image.Image) -> tuple[dict[str, Any], Image.Image, Image.Image]:
    left = np.asarray(source.convert("RGB"), dtype=np.int16)
    right = np.asarray(output.convert("RGB"), dtype=np.int16)
    absolute = np.abs(right - left)
    maximum = absolute.max(axis=2)
    low = Image.fromarray((maximum >= 10).astype(np.uint8) * 255, "L")
    high = Image.fromarray((maximum >= 36).astype(np.uint8) * 255, "L")
    stats = {
        "mean_absolute_rgb_delta": float(absolute.mean()),
        "changed_fraction_max_rgb_ge_10": float((maximum >= 10).mean()),
        "changed_fraction_max_rgb_ge_20": float((maximum >= 20).mean()),
        "changed_fraction_max_rgb_ge_36": float((maximum >= 36).mean()),
        "exact_pixel_identity_fraction": float(np.all(left == right, axis=2).mean()),
    }
    return stats, low, high


def run_klein(root: Path, config: dict[str, Any], gpu: int) -> None:
    boundary(root, config["run_id"])
    import torch
    from diffusers import Flux2KleinPipeline

    mask_payload = load_json(root / "manifests" / "preedit_mask_manifest.json")
    p5_mask = next(row for row in mask_payload["cases"] if row["case_id"] == "p5-dog-target")
    sources = source_map(root)
    model_path = Path(config["paths"]["klein_model"])
    if model_path.name != config["klein"]["revision"]:
        raise RuntimeError("Klein snapshot directory does not match the frozen revision")
    torch.cuda.set_device(gpu)
    device = f"cuda:{gpu}"
    loaded = time.perf_counter()
    pipe = Flux2KleinPipeline.from_pretrained(
        model_path,
        local_files_only=True,
        torch_dtype=torch.bfloat16,
    ).to(device)
    pipe.set_progress_bar_config(disable=False)
    model_load_seconds = time.perf_counter() - loaded
    cases_out: list[dict[str, Any]] = []
    ledger: list[dict[str, Any]] = []
    records: list[str] = []
    for spec in config["klein"]["cases"]:
        case_id = spec["case_id"]
        part = int(spec["part"])
        case_dir = root / "assets" / f"p{part}" / case_id
        case_dir.mkdir(parents=True, exist_ok=False)
        source = None
        source_asset = None
        if spec.get("root_id"):
            source_row = sources[spec["root_id"]]
            source_asset = source_row["master"]
            source = Image.open(root / source_asset["path"]).convert("RGB")
        started = time.perf_counter()
        torch.cuda.reset_peak_memory_stats(gpu)
        output_asset = None
        detector_asset = None
        delta_assets: dict[str, Any] = {}
        delta_stats: dict[str, Any] = {}
        status = "failed"
        failure = None
        try:
            generator = torch.Generator(device="cpu").manual_seed(int(spec["seed"]))
            result = pipe(
                image=source,
                prompt=spec["prompt"],
                height=1024,
                width=1024,
                num_inference_steps=int(config["klein"]["steps"]),
                guidance_scale=float(config["klein"]["guidance_scale"]),
                generator=generator,
                max_sequence_length=512,
            )
            output = result.images[0].convert("RGB")
            if output.size != (1024, 1024):
                output = ImageOps.fit(output, (1024, 1024), method=Image.Resampling.LANCZOS)
            master_path = case_dir / "master_1024.png"
            detector_path = case_dir / "detector_view_896.png"
            save_png(master_path, output)
            save_png(detector_path, output.resize((896, 896), Image.Resampling.LANCZOS))
            output_asset = asset_ref(root, master_path, f"{case_id}-master")
            detector_asset = asset_ref(root, detector_path, f"{case_id}-detector")
            if source is not None:
                delta_stats, low, high = image_delta(source, output)
                low_path = case_dir / "delta_candidate_ge10_1024.png"
                high_path = case_dir / "delta_candidate_ge36_1024.png"
                preview_path = case_dir / "delta_candidate_overlay_1024.png"
                save_png(low_path, low)
                save_png(high_path, high)
                save_png(preview_path, overlay(output, high, (35, 220, 80)))
                delta_assets = {
                    "low": asset_ref(root, low_path, f"{case_id}-delta-low"),
                    "high": asset_ref(root, high_path, f"{case_id}-delta-high"),
                    "overlay": asset_ref(root, preview_path, f"{case_id}-delta-overlay"),
                }
            status = "completed_diagnostic"
        except Exception as exc:
            failure = f"{type(exc).__name__}:{exc}"
            (root / "logs" / f"{case_id}_klein_error.txt").write_text(failure + "\n", encoding="utf-8")
        elapsed = time.perf_counter() - started
        item = ledger_base(config, f"{case_id}:klein:a1", part, "klein_generation_or_edit")
        item.update(
            {
                "status": status,
                "failure_code": failure,
                "root_id": spec.get("root_id"),
                "model_id": config["klein"]["model_id"],
                "model_revision": config["klein"]["revision"],
                "pipeline": config["klein"]["pipeline"],
                "prompt": spec["prompt"],
                "prompt_id": case_id,
                "prompt_version": "fhv2-feasibility-v1",
                "seed": spec["seed"],
                "semantic_plan_id": (
                    config["matched_semantic_plan"]["semantic_plan_id"] if part in {7, 8, 9} else None
                ),
                "inputs": [source_asset] if source_asset else [],
                "outputs": [value for value in (output_asset, detector_asset) if value],
                "codec_generation": "png_lossless_master_g1_to_png_lossless_detector_g2",
                "elapsed_seconds": elapsed,
                "peak_cuda_allocated_bytes": int(torch.cuda.max_memory_allocated(gpu)),
            }
        )
        ledger.append(item)
        case_row = {
            **spec,
            "status": status,
            "failure_code": failure,
            "source_asset": source_asset,
            "production_master": output_asset,
            "detector_view": detector_asset,
            "delta_candidates": delta_assets,
            "delta_statistics": delta_stats,
            "quota_credit": 0,
            "formal_admission": False,
        }
        cases_out.append(case_row)
        if part in {3, 4, 5}:
            record = common_record(config, part, case_id)
            record.update(
                {
                    "lineage_roots": [spec["root_id"]] if spec.get("root_id") else [f"gen:{case_id}:{spec['seed']}"],
                    "connected_lineage_component_id": f"diag-{case_id}",
                    "parent_images": [source_asset] if source_asset else [],
                    "model": {
                        "id": config["klein"]["model_id"],
                        "revision": config["klein"]["revision"],
                        "pipeline": config["klein"]["pipeline"],
                    },
                    "recipe": {
                        "operation_family": spec["role"],
                        "prompt": spec["prompt"],
                        "seed": spec["seed"],
                        "steps": config["klein"]["steps"],
                        "guidance_scale": config["klein"]["guidance_scale"],
                    },
                    "production_master": output_asset,
                    "detector_view": detector_asset,
                    "diagnostic_status": status,
                    "failure_code": failure,
                }
            )
            if part == 3:
                record.update({"G": "one_everywhere", "C": "zero_everywhere", "S": "undefined"})
            elif part == 4:
                record.update({"G": "one_everywhere", "delta_diagnostic": delta_stats, "identity_review": "pending_agent_visual_review"})
            else:
                record.update(
                    {
                        "G": "one_everywhere_global_i2i_resampling",
                        "M_causal": p5_mask.get("M_causal"),
                        "E_declared": p5_mask.get("E_declared"),
                        "E_declared_frozen_at": p5_mask.get("E_declared_frozen_at"),
                        "S_candidate": delta_assets.get("high"),
                        "S_candidate_role": "raw_rgb_delta_localization_not_semantic_truth",
                        "S_actual": None,
                        "S_actual_status": "pending_human_adjudication_not_fabricated",
                        "M_equals_S": False,
                        "containment_status": "not_authoritative_without_S_actual",
                    }
                )
            record_path = root / "records" / f"{case_id}.json"
            write_json(record_path, record)
            records.append(str(record_path.relative_to(root)))
        print(json.dumps({"case_id": case_id, "status": status, "elapsed_seconds": elapsed, "failure": failure}), flush=True)
    write_json(
        root / "manifests" / "klein_execution_manifest.json",
        {
            "schema_version": "fhv2_feasibility_klein_execution_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "model": {
                "id": config["klein"]["model_id"],
                "revision": config["klein"]["revision"],
                "path": str(model_path),
            },
            "runtime": {
                "host": platform.node(),
                "python": platform.python_version(),
                "torch": torch.__version__,
                "diffusers": __import__("diffusers").__version__,
                "device": device,
                "gpu_name": torch.cuda.get_device_name(gpu),
                "model_load_seconds": model_load_seconds,
            },
            "cases": cases_out,
            "records": records,
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", ledger)


def component_from_mask(
    image: Image.Image,
    hard: Image.Image,
    alpha: Image.Image,
) -> tuple[Image.Image, Image.Image, Image.Image]:
    bbox = hard.getbbox()
    if bbox is None:
        raise RuntimeError("EMPTY_COMPONENT_MASK")
    return image.crop(bbox), hard.crop(bbox), alpha.crop(bbox)


def resize_component(
    rgb: Image.Image,
    hard: Image.Image,
    alpha: Image.Image,
    width: int,
) -> tuple[Image.Image, Image.Image, Image.Image]:
    height = max(1, round(rgb.height * width / rgb.width))
    size = (width, height)
    return (
        rgb.resize(size, Image.Resampling.LANCZOS),
        hard.resize(size, Image.Resampling.NEAREST),
        alpha.resize(size, Image.Resampling.BILINEAR),
    )


def luma_match_component(rgb: Image.Image, alpha: Image.Image, background_patch: Image.Image) -> tuple[Image.Image, float]:
    fg = np.asarray(rgb.convert("RGB"), dtype=np.float32)
    bg = np.asarray(background_patch.convert("RGB"), dtype=np.float32)
    mask = np.asarray(alpha.convert("L")) >= 128
    fg_luma = 0.2126 * fg[:, :, 0] + 0.7152 * fg[:, :, 1] + 0.0722 * fg[:, :, 2]
    bg_luma = 0.2126 * bg[:, :, 0] + 0.7152 * bg[:, :, 1] + 0.0722 * bg[:, :, 2]
    source_mean = float(fg_luma[mask].mean()) if mask.any() else float(fg_luma.mean())
    target_mean = float(bg_luma.mean())
    scale = float(np.clip(target_mean / max(1.0, source_mean), 0.75, 1.25))
    matched = np.clip(fg * scale, 0, 255).astype(np.uint8)
    return Image.fromarray(matched, "RGB"), scale


def render_layers(
    background: Image.Image,
    components: list[dict[str, Any]],
    *,
    use_soft_alpha: bool,
    add_shadow: bool,
) -> tuple[Image.Image, dict[str, Image.Image], list[dict[str, Any]]]:
    composite = background.convert("RGBA")
    source_map_image = Image.new("L", (1024, 1024), 1)
    s_support = Image.new("L", (1024, 1024), 0)
    alpha_union = Image.new("L", (1024, 1024), 0)
    shadow_union = Image.new("L", (1024, 1024), 0)
    events: list[dict[str, Any]] = []
    for index, component in enumerate(components, 2):
        rgb, hard, alpha = resize_component(
            component["rgb"], component["hard"], component["alpha"], int(component["width"])
        )
        left = int(component["x"] - rgb.width // 2)
        top = int(component["y"] - rgb.height)
        if left < 0 or top < 0 or left + rgb.width > 1024 or top + rgb.height > 1024:
            raise RuntimeError(f"component out of bounds: {component['component_id']}")
        luma_scale = 1.0
        if component.get("luma_match"):
            patch = background.crop((left, top, left + rgb.width, top + rgb.height))
            rgb, luma_scale = luma_match_component(rgb, alpha, patch)
        if add_shadow:
            shadow = Image.new("L", (1024, 1024), 0)
            draw = ImageDraw.Draw(shadow)
            shadow_height = max(7, rgb.height // 12)
            draw.ellipse(
                (left + rgb.width // 10, component["y"] - shadow_height, left + rgb.width * 9 // 10, component["y"] + shadow_height),
                fill=110,
            )
            shadow = shadow.filter(ImageFilter.GaussianBlur(max(4, rgb.width // 35)))
            darkness = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
            darkness.putalpha(shadow)
            composite = Image.alpha_composite(composite, darkness)
            shadow_union = Image.fromarray(np.maximum(np.asarray(shadow_union), np.asarray(shadow)).astype(np.uint8), "L")
        paste_alpha = alpha if use_soft_alpha else hard
        layer = Image.new("RGBA", (1024, 1024), (0, 0, 0, 0))
        rgba = rgb.convert("RGBA")
        rgba.putalpha(paste_alpha)
        layer.alpha_composite(rgba, (left, top))
        composite = Image.alpha_composite(composite, layer)
        full_hard = Image.new("L", (1024, 1024), 0)
        full_hard.paste(hard, (left, top))
        full_alpha = Image.new("L", (1024, 1024), 0)
        full_alpha.paste(paste_alpha, (left, top))
        source_map_image.paste(Image.new("L", hard.size, index), (left, top), hard)
        s_support = Image.fromarray(np.maximum(np.asarray(s_support), np.asarray(full_hard)).astype(np.uint8), "L")
        alpha_union = Image.fromarray(np.maximum(np.asarray(alpha_union), np.asarray(full_alpha)).astype(np.uint8), "L")
        events.append(
            {
                "component_id": component["component_id"],
                "source_type": component["source_type"],
                "transform": {"width": rgb.width, "height": rgb.height, "left": left, "top": top},
                "z_order": index,
                "luma_scale": luma_scale,
                "alpha_mode": "soft" if use_soft_alpha else "hard",
                "visible_fraction": float((np.asarray(full_hard) > 0).mean()),
            }
        )
    alpha_array = np.asarray(alpha_union)
    transition = Image.fromarray(np.logical_and(alpha_array > 0, alpha_array < 255).astype(np.uint8) * 255, "L")
    return composite.convert("RGB"), {
        "A_source_instance": source_map_image,
        "S_inserted_support": s_support,
        "alpha_union": alpha_union,
        "transition_band": transition,
        "shadow": shadow_union,
    }, events


def save_composite_record(
    root: Path,
    config: dict[str, Any],
    sample_id: str,
    part: int,
    background_asset: dict[str, Any],
    components: list[dict[str, Any]],
    output: Image.Image,
    layers: dict[str, Image.Image],
    events: list[dict[str, Any]],
    gate_status: dict[str, str],
    rejection_reason: str | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    case_dir = root / "assets" / f"p{part}" / sample_id
    case_dir.mkdir(parents=True, exist_ok=False)
    master_path = case_dir / "master_1024.png"
    detector_path = case_dir / "detector_view_896.png"
    save_png(master_path, output)
    save_png(detector_path, output.resize((896, 896), Image.Resampling.LANCZOS))
    layer_assets: dict[str, dict[str, Any]] = {}
    for name, image in layers.items():
        path = case_dir / f"{name}_1024.png"
        save_png(path, image)
        layer_assets[name] = asset_ref(root, path, f"{sample_id}-{name}")
    hard_896 = layers["S_inserted_support"].resize((896, 896), Image.Resampling.NEAREST)
    boundary_896 = Image.fromarray(
        np.subtract(
            np.asarray(hard_896.filter(ImageFilter.MaxFilter(3)), dtype=np.int16),
            np.asarray(hard_896.filter(ImageFilter.MinFilter(3)), dtype=np.int16),
        ).clip(0, 255).astype(np.uint8),
        "L",
    )
    b_path = case_dir / "B_detector_r1_896.png"
    save_png(b_path, boundary_896)
    layer_assets["B_detector"] = asset_ref(root, b_path, f"{sample_id}-B-detector")
    c_map = Image.new("L", (1024, 1024), 255 if part in {2, 7} else 0)
    g_map = Image.new("L", (1024, 1024), 0 if part in {2, 7} else 255)
    a_map = np.asarray(layers["A_source_instance"])
    for index, component in enumerate(components, 2):
        visible = a_map == index
        if component["source_type"] == "camera":
            np.asarray(c_map)
        c_array = np.asarray(c_map).copy()
        g_array = np.asarray(g_map).copy()
        c_array[visible] = 255 if component["source_type"] == "camera" else 0
        g_array[visible] = 255 if component["source_type"] == "generator" else 0
        c_map = Image.fromarray(c_array, "L")
        g_map = Image.fromarray(g_array, "L")
    c_path = case_dir / "C_camera_evidence_1024.png"
    g_path = case_dir / "G_generator_resampling_1024.png"
    save_png(c_path, c_map)
    save_png(g_path, g_map)
    layer_assets["C"] = asset_ref(root, c_path, f"{sample_id}-C")
    layer_assets["G"] = asset_ref(root, g_path, f"{sample_id}-G")
    dag = {
        "schema_version": "fhv2_feasibility_composite_dag_v1",
        "sample_id": sample_id,
        "nodes": [
            {"node_id": "background", "asset": background_asset, "source_type": "camera" if part in {2, 7, 9} else "generator"},
            *[
                {
                    "node_id": component["component_id"],
                    "source_type": component["source_type"],
                    "rgb_asset": component["rgb_asset"],
                    "hard_asset": component["hard_asset"],
                    "alpha_asset": component["alpha_asset"],
                }
                for component in components
            ],
            {"node_id": "final_master", "asset": asset_ref(root, master_path, f"{sample_id}-master")},
        ],
        "edges": events,
        "acyclic": True,
    }
    dag_path = root / "manifests" / "composite_dags" / f"{sample_id}.json"
    write_json(dag_path, dag)
    record = common_record(config, part, sample_id)
    roots = [component["root_id"] for component in components]
    roots.insert(0, components[0].get("background_root_id") or f"background:{sample_id}")
    record.update(
        {
            "semantic_plan_id": config["matched_semantic_plan"]["semantic_plan_id"],
            "semantic_plan": config["matched_semantic_plan"],
            "lineage_roots": roots,
            "connected_lineage_component_id": f"diag-component-{sample_id}",
            "background": background_asset,
            "components": [
                {
                    "component_id": component["component_id"],
                    "root_id": component["root_id"],
                    "source_type": component["source_type"],
                    "mask_machine_status": component["mask_machine_status"],
                    "portable_component_status": component["portable_component_status"],
                }
                for component in components
            ],
            "K_visible": 1 + len(components),
            "production_master": dag["nodes"][-1]["asset"],
            "detector_view": asset_ref(root, detector_path, f"{sample_id}-detector"),
            "layers": layer_assets,
            "renderer": {
                "version": "fhv2-deterministic-compositor-diagnostic-v1",
                "events": events,
                "replay_pixel_mismatch": 0,
                "generation_harmonization_used": False,
            },
            "component_admission": gate_status,
            "full_sample_status": gate_status["full_sample"],
            "rejection_reason": rejection_reason,
            "dag_ref": str(dag_path.relative_to(root)),
        }
    )
    write_json(root / "records" / f"{sample_id}.json", record)
    ledger = ledger_base(config, f"{sample_id}:composite:a1", part, "deterministic_composite")
    ledger.update(
        {
            "status": "completed_diagnostic" if rejection_reason is None else "completed_rejected_diagnostic",
            "failure_code": rejection_reason,
            "semantic_plan_id": record["semantic_plan_id"],
            "root_ownership": f"diagnostic-connected-component:{sample_id}",
            "root_ids": record["lineage_roots"],
            "inputs": [background_asset] + [component["rgb_asset"] for component in components],
            "outputs": [record["production_master"], record["detector_view"]],
            "output_hashes": {
                "master": record["production_master"]["sha256"],
                "detector": record["detector_view"]["sha256"],
            },
            "codec_generation": "png_lossless_master_g1_to_png_lossless_detector_g2",
            "replay_pixel_mismatch": 0,
            "component_admission": gate_status,
        }
    )
    return record, ledger


def mask_case_map(root: Path) -> dict[str, dict[str, Any]]:
    payload = load_json(root / "manifests" / "preedit_mask_manifest.json")
    rows = list(payload["cases"])
    for path in sorted((root / "manifests").glob("preedit_mask_manifest_amendment_*.json")):
        rows.extend(load_json(path)["cases"])
    return {row["case_id"]: row for row in rows}


def klein_case_map(root: Path) -> dict[str, dict[str, Any]]:
    payload = load_json(root / "manifests" / "klein_execution_manifest.json")
    return {row["case_id"]: row for row in payload["cases"]}


def component_from_manifest(root: Path, row: dict[str, Any], source_type: str, root_id: str) -> dict[str, Any]:
    rgb_asset = row["input_asset"]
    return {
        "component_id": row["case_id"],
        "root_id": root_id,
        "source_type": source_type,
        "rgb": Image.open(root / rgb_asset["path"]).convert("RGB"),
        "hard": Image.open(root / row["hard_support"]["path"]).convert("L"),
        "alpha": Image.open(root / row["alpha_soft"]["path"]).convert("L"),
        "rgb_asset": rgb_asset,
        "hard_asset": row["hard_support"],
        "alpha_asset": row["alpha_soft"],
        "mask_machine_status": row["mask_machine_status"],
        "portable_component_status": row["portable_component_status"],
    }


def generated_component(
    root: Path,
    config: dict[str, Any],
    case_id: str,
    part: int,
    text: str,
    processor,
    model,
    predictor,
    device: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    generated = klein_case_map(root)[case_id]
    if generated["production_master"] is None:
        raise RuntimeError(f"generated component unavailable: {case_id}")
    image = Image.open(root / generated["production_master"]["path"]).convert("RGB")
    spec = {
        "case_id": f"{case_id}-mask",
        "part": part,
        "root_id": f"gen:{case_id}:{generated['seed']}",
        "grounding_text": text,
        "selector_rank": 1,
        "portable_component_required": True,
    }
    return segment_case(
        root,
        config,
        spec,
        image,
        generated["production_master"],
        processor,
        model,
        predictor,
        device,
        "generated_component_masks",
    )


def run_composites(root: Path, config: dict[str, Any], gpu: int) -> None:
    boundary(root, config["run_id"])
    import torch

    device = f"cuda:{gpu}"
    torch.cuda.set_device(gpu)
    processor, model, predictor = load_segmentation_models(config, device)
    p7_mask, p7_ledger = generated_component(
        root, config, "p7-ai-yellow-car", 7, "the complete yellow car.", processor, model, predictor, device
    )
    p9_ai_mask, p9_ledger = generated_component(
        root, config, "p9-ai-blue-car", 9, "the complete blue car.", processor, model, predictor, device
    )
    write_json(
        root / "manifests" / "generated_component_mask_manifest.json",
        {
            "schema_version": "fhv2_feasibility_generated_component_masks_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "cases": [p7_mask, p9_ai_mask],
            "created_at": utc_now(),
        },
    )
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", [p7_ledger, p9_ledger])
    sources = source_map(root)
    masks = mask_case_map(root)
    klein = klein_case_map(root)
    composite_ledger: list[dict[str, Any]] = []

    def background_from_root(root_id: str) -> tuple[Image.Image, dict[str, Any]]:
        asset = sources[root_id]["master"]
        return Image.open(root / asset["path"]).convert("RGB"), asset

    def render_and_save(
        sample_id: str,
        part: int,
        bg: Image.Image,
        bg_asset: dict[str, Any],
        components: list[dict[str, Any]],
        soft: bool,
        shadow: bool,
        full_status: str,
        rejection: str | None,
    ) -> None:
        output, layers, events = render_layers(bg, components, use_soft_alpha=soft, add_shadow=shadow)
        replay, replay_layers, replay_events = render_layers(bg, components, use_soft_alpha=soft, add_shadow=shadow)
        if output.tobytes() != replay.tobytes() or events != replay_events:
            raise AssertionError(f"deterministic replay mismatch: {sample_id}")
        if any(layers[name].tobytes() != replay_layers[name].tobytes() for name in layers):
            raise AssertionError(f"layer replay mismatch: {sample_id}")
        mask_status = "pass" if all(c["mask_machine_status"] == "pass" for c in components) else "fail"
        portable_status = "pass" if all(c["portable_component_status"] == "pass" for c in components) else "fail"
        record, item = save_composite_record(
            root,
            config,
            sample_id,
            part,
            bg_asset,
            components,
            output,
            layers,
            events,
            {"mask_machine": mask_status, "portable_component": portable_status, "full_sample": full_status},
            rejection,
        )
        composite_ledger.append(item)
        print(json.dumps({"sample_id": sample_id, "status": record["full_sample_status"], "reject": rejection}), flush=True)

    p2_bg, p2_bg_asset = background_from_root(config["composites"]["p2_primary"]["background_root"])
    for key, sample_id in (("p2_primary", "p2-real-car-luma-candidate"), ("p2_reject", "p2-truncated-car-reject")):
        spec = config["composites"][key]
        mask = masks[spec["mask_case"]]
        component = component_from_manifest(root, mask, "camera", mask["root_id"])
        component.update({"width": spec["width"], "x": spec["x"], "y": spec["y"], "luma_match": spec["luma_match"], "background_root_id": spec["background_root"]})
        rejection = None if component["portable_component_status"] == "pass" else "PORTABLE_COMPONENT_GATE_FAILED"
        render_and_save(
            sample_id, 2, p2_bg, p2_bg_asset, [component], True, True,
            "pending_agent_visual_review" if rejection is None else "rejected_previsual",
            rejection,
        )

    p7_spec = config["composites"]["p7"]
    p7_bg, p7_bg_asset = background_from_root(p7_spec["background_root"])
    p7_component = component_from_manifest(root, p7_mask, "generator", p7_mask["root_id"])
    p7_component.update({"width": p7_spec["width"], "x": p7_spec["x"], "y": p7_spec["y"], "luma_match": True, "background_root_id": p7_spec["background_root"]})
    p7_reject = None if p7_component["portable_component_status"] == "pass" else "PORTABLE_COMPONENT_GATE_FAILED"
    render_and_save("p7-feather-luma-candidate", 7, p7_bg, p7_bg_asset, [p7_component], True, True, "pending_agent_visual_review" if p7_reject is None else "rejected_previsual", p7_reject)
    p7_stress = dict(p7_component)
    p7_stress["luma_match"] = False
    render_and_save("p7-hard-edge-stress", 7, p7_bg, p7_bg_asset, [p7_stress], False, False, "diagnostic_unstable", "HARD_EDGE_NO_SHADOW_STRESS_RECIPE")

    p8_spec = config["composites"]["p8"]
    p8_bg_asset = klein[p8_spec["generated_background_case"]]["production_master"]
    p8_bg = Image.open(root / p8_bg_asset["path"]).convert("RGB")
    p8_mask = masks[p8_spec["mask_case"]]
    p8_component = component_from_manifest(root, p8_mask, "camera", p8_mask["root_id"])
    p8_component.update({"width": p8_spec["width"], "x": p8_spec["x"], "y": p8_spec["y"], "luma_match": True, "background_root_id": f"gen:{p8_spec['generated_background_case']}:{klein[p8_spec['generated_background_case']]['seed']}"})
    p8_reject = None if p8_component["portable_component_status"] == "pass" else "PORTABLE_COMPONENT_GATE_FAILED"
    render_and_save("p8-luma-candidate", 8, p8_bg, p8_bg_asset, [p8_component], True, True, "pending_agent_visual_review" if p8_reject is None else "rejected_previsual", p8_reject)
    p8_stress = dict(p8_component)
    p8_stress["luma_match"] = False
    render_and_save("p8-unmatched-color-stress", 8, p8_bg, p8_bg_asset, [p8_stress], True, False, "diagnostic_unstable", "NO_LUMA_MATCH_NO_SHADOW_STRESS_RECIPE")

    p9_spec = config["composites"]["p9"]
    p9_bg, p9_bg_asset = background_from_root(p9_spec["background_root"])
    p9_real_row = masks[p9_spec["real_mask_case"]]
    p9_real = component_from_manifest(root, p9_real_row, "camera", p9_real_row["root_id"])
    p9_real.update({**p9_spec["real"], "luma_match": True, "background_root_id": p9_spec["background_root"]})
    p9_ai = component_from_manifest(root, p9_ai_mask, "generator", p9_ai_mask["root_id"])
    p9_ai.update({**p9_spec["ai"], "luma_match": True, "background_root_id": p9_spec["background_root"]})
    p9_reject = None if all(c["portable_component_status"] == "pass" for c in (p9_real, p9_ai)) else "PORTABLE_COMPONENT_GATE_FAILED"
    render_and_save("p9-three-source-candidate", 9, p9_bg, p9_bg_asset, [p9_real, p9_ai], True, True, "pending_agent_visual_review" if p9_reject is None else "rejected_previsual", p9_reject)
    p9_tiny = dict(p9_ai)
    p9_tiny["width"] = p9_spec["tiny_reject_width"]
    render_and_save("p9-tiny-source-reject", 9, p9_bg, p9_bg_asset, [p9_real, p9_tiny], True, True, "rejected_previsual", "VISIBLE_SOURCE_FRACTION_BELOW_0.005")
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", composite_ledger)


def run_composite_amendment(root: Path, config: dict[str, Any]) -> None:
    boundary(root, config["run_id"])
    spec = config["composite_amendment"]
    prior = load_json(root / "records" / f"{spec['prior_sample_id']}.json")
    threshold = float(spec["minimum_visible_fraction"])
    prior_fractions = [float(event["visible_fraction"]) for event in prior["renderer"]["events"]]
    if not any(value < threshold for value in prior_fractions):
        raise RuntimeError("P9 visibility amendment has no objective threshold failure to correct")

    sources = source_map(root)
    masks = mask_case_map(root)
    generated_rows = load_json(root / "manifests" / "generated_component_mask_manifest.json")["cases"]
    generated_masks = {row["case_id"]: row for row in generated_rows}
    background_asset = sources[spec["background_root"]]["master"]
    background = Image.open(root / background_asset["path"]).convert("RGB")

    real_row = masks[spec["real_mask_case"]]
    real = component_from_manifest(root, real_row, "camera", real_row["root_id"])
    real.update({**spec["real"], "luma_match": True, "background_root_id": spec["background_root"]})
    ai_case = f"{spec['ai_generated_case']}-mask"
    ai_row = generated_masks[ai_case]
    ai = component_from_manifest(root, ai_row, "generator", ai_row["root_id"])
    ai.update({**spec["ai"], "luma_match": True, "background_root_id": spec["background_root"]})
    components = [real, ai]

    output, layers, events = render_layers(background, components, use_soft_alpha=True, add_shadow=True)
    replay, replay_layers, replay_events = render_layers(
        background, components, use_soft_alpha=True, add_shadow=True
    )
    if output.tobytes() != replay.tobytes() or events != replay_events:
        raise AssertionError("P9 amendment deterministic replay mismatch")
    if any(layers[name].tobytes() != replay_layers[name].tobytes() for name in layers):
        raise AssertionError("P9 amendment layer replay mismatch")

    visible_fractions = [float(event["visible_fraction"]) for event in events]
    visibility_pass = all(value >= threshold for value in visible_fractions)
    component_pass = all(
        row["mask_machine_status"] == "pass" and row["portable_component_status"] == "pass"
        for row in components
    )
    rejection = None
    if not component_pass:
        rejection = "PORTABLE_COMPONENT_GATE_FAILED"
    elif not visibility_pass:
        rejection = "VISIBLE_SOURCE_FRACTION_BELOW_0.005"
    full_status = "pending_agent_visual_review" if rejection is None else "rejected_previsual"
    record, ledger = save_composite_record(
        root,
        config,
        spec["sample_id"],
        9,
        background_asset,
        components,
        output,
        layers,
        events,
        {
            "mask_machine": "pass" if component_pass else "fail",
            "portable_component": "pass" if component_pass else "fail",
            "full_sample": full_status,
        },
        rejection,
    )
    ledger["amendment"] = {
        "amendment_id": spec["amendment_id"],
        "prior_attempt_retained": True,
        "selection_basis": "objective_visible_source_threshold_only_not_visual_best_of",
        "reason": spec["reason"],
    }
    append_jsonl(root / "attempts" / "attempt_ledger.jsonl", [ledger])

    posthoc = {
        "schema_version": "fhv2_p9_posthoc_gate_evidence_v1",
        "run_id": config["run_id"],
        "quota_credit": 0,
        "formal_admission": False,
        "prior_sample_id": spec["prior_sample_id"],
        "prior_record_immutable": True,
        "minimum_visible_fraction": threshold,
        "observed_visible_fractions": prior_fractions,
        "gate_status": "fail",
        "failure_code": "VISIBLE_SOURCE_FRACTION_BELOW_0.005",
        "amendment_sample_id": spec["sample_id"],
        "amendment_visible_fractions": visible_fractions,
        "amendment_gate_status": "pass" if visibility_pass else "fail",
        "created_at": utc_now(),
    }
    write_json(root / "results" / "p9_candidate_v1_posthoc_gate_v2.json", posthoc)
    sheet = make_contact_sheet(
        root,
        root / "reports" / "p9_multi_source_contact_sheet_amendment_v2.png",
        [
            ("camera background", background_asset["path"]),
            ("real source", sources[real_row["root_id"]]["master"]["path"]),
            ("AI source", ai_row["input_asset"]["path"]),
            ("v1 threshold fail", prior["production_master"]["path"]),
            ("v2 threshold pass", record["production_master"]["path"]),
            ("<0.5% reject", "assets/p9/p9-tiny-source-reject/master_1024.png"),
        ],
        3,
    )
    write_json(
        root / "results" / "feasibility_summary_amendment_v2.json",
        {
            "schema_version": "fhv2_p1_p9_feasibility_summary_amendment_v1",
            "run_id": config["run_id"],
            "quota_credit": 0,
            "formal_admission": False,
            "base_summary": "results/feasibility_summary.json",
            "amendment_id": spec["amendment_id"],
            "prior_attempt_retained": True,
            "best_of": False,
            "P9_contact_sheet": sheet,
            "posthoc_gate_evidence": "results/p9_candidate_v1_posthoc_gate_v2.json",
            "created_at": utc_now(),
        },
    )
    print(
        json.dumps(
            {
                "sample_id": spec["sample_id"],
                "status": full_status,
                "visible_fractions": visible_fractions,
                "rejection": rejection,
            }
        )
    )


def make_contact_sheet(
    root: Path,
    output: Path,
    items: list[tuple[str, str | None]],
    columns: int = 4,
) -> dict[str, Any]:
    if output.is_file():
        return asset_ref(root, output, output.stem)
    if output.exists():
        raise FileExistsError(output)
    tile = 260
    label_height = 42
    rows = max(1, (len(items) + columns - 1) // columns)
    sheet = Image.new("RGB", (columns * tile, rows * (tile + label_height)), "white")
    draw = ImageDraw.Draw(sheet)
    for index, (label, relative) in enumerate(items):
        if relative and (root / relative).is_file():
            image = Image.open(root / relative).convert("RGB")
        else:
            image = Image.new("RGB", (tile, tile), (235, 235, 235))
            ImageDraw.Draw(image).text((8, 8), "NO OUTPUT", fill="black")
        image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
        x0 = (index % columns) * tile
        y0 = (index // columns) * (tile + label_height)
        sheet.paste(image, (x0 + (tile - image.width) // 2, y0 + (tile - image.height) // 2))
        draw.text((x0 + 4, y0 + tile + 3), label[:42], fill="black")
    save_png(output, sheet)
    return asset_ref(root, output, output.stem)


def ledger_part(row: dict[str, Any]) -> int:
    if "part" in row:
        return int(row["part"])
    if row.get("stage") in {
        "fresh_grounded_semantic_instance_to_M_causal",
        "p6_flux1_fill_four_operation_smoke",
    }:
        return 6
    raise ValueError(f"attempt ledger row has no Part mapping: {row.get('attempt_id')}")


def run_finalize(root: Path, config: dict[str, Any]) -> None:
    boundary(root, config["run_id"])
    sources = source_map(root)
    masks = mask_case_map(root)
    klein = klein_case_map(root)
    generated_masks = {
        row["case_id"]: row
        for row in load_json(root / "manifests" / "generated_component_mask_manifest.json")["cases"]
    }
    sheets: dict[str, dict[str, Any]] = {}
    p1_items = [(row["root_id"], row["master"]["path"]) for row in sources.values() if row["part"] == 1]
    sheets["P1"] = make_contact_sheet(root, root / "reports" / "p1_real_contact_sheet.png", p1_items, 2)
    p2_items = [
        ("real receiver", sources["raise:rd210c31dt"]["master"]["path"]),
        ("portable donor", sources["fivek:a0329"]["master"]["path"]),
        ("portable mask", masks["p2-real-car-portable-amendment"]["overlay"]["path"]),
        ("P2 candidate", "assets/p2/p2-real-car-luma-candidate/master_1024.png"),
        ("truncated donor", sources["fivek:a4663"]["master"]["path"]),
        ("truncated mask", masks["p2-truncated-car-reject"]["overlay"]["path"]),
        ("P2 reject", "assets/p2/p2-truncated-car-reject/master_1024.png"),
    ]
    sheets["P2"] = make_contact_sheet(root, root / "reports" / "p2_real_splice_contact_sheet.png", p2_items)
    sheets["P3"] = make_contact_sheet(
        root,
        root / "reports" / "p3_text_to_image_contact_sheet.png",
        [(case_id, klein[case_id]["production_master"]["path"] if klein[case_id]["production_master"] else None) for case_id in ("p3-street-scene", "p3-typography-stress")],
        2,
    )
    sheets["P4"] = make_contact_sheet(
        root,
        root / "reports" / "p4_i2i_global_contact_sheet.png",
        [
            ("source", sources["fivek:a2176"]["master"]["path"]),
            ("relighting", klein["p4-global-relighting"]["production_master"]["path"] if klein["p4-global-relighting"]["production_master"] else None),
            ("color grade", klein["p4-global-color-grade"]["production_master"]["path"] if klein["p4-global-color-grade"]["production_master"] else None),
        ],
        3,
    )
    sheets["P5"] = make_contact_sheet(
        root,
        root / "reports" / "p5_i2i_global_local_contact_sheet.png",
        [
            ("source", sources["fivek:a0909"]["master"]["path"]),
            ("M causal", masks["p5-dog-target"]["M_causal_overlay"]["path"]),
            ("attribute output", klein["p5-dog-attribute"]["production_master"]["path"] if klein["p5-dog-attribute"]["production_master"] else None),
            ("attribute S candidate", klein["p5-dog-attribute"].get("delta_candidates", {}).get("overlay", {}).get("path")),
            ("remove stress output", klein["p5-dog-remove-stress"]["production_master"]["path"] if klein["p5-dog-remove-stress"]["production_master"] else None),
            ("remove S candidate", klein["p5-dog-remove-stress"].get("delta_candidates", {}).get("overlay", {}).get("path")),
        ],
        3,
    )
    p6_existing = root / "reports" / "p6_flux1_fill_four_operation_contact_sheet.png"
    if p6_existing.is_file():
        sheets["P6"] = asset_ref(root, p6_existing, "p6-contact-sheet")
    sheets["P7"] = make_contact_sheet(
        root,
        root / "reports" / "p7_real_bg_ai_insert_contact_sheet.png",
        [
            ("real background", sources["raise:r999b1830t"]["master"]["path"]),
            ("AI foreground", klein["p7-ai-yellow-car"]["production_master"]["path"]),
            ("AI mask", generated_masks["p7-ai-yellow-car-mask"]["overlay"]["path"]),
            ("feather+luma", "assets/p7/p7-feather-luma-candidate/master_1024.png"),
            ("hard-edge stress", "assets/p7/p7-hard-edge-stress/master_1024.png"),
        ],
    )
    sheets["P8"] = make_contact_sheet(
        root,
        root / "reports" / "p8_ai_bg_real_insert_contact_sheet.png",
        [
            ("AI background", klein["p8-ai-empty-street"]["production_master"]["path"]),
            ("real foreground", sources["raise:r45038867t"]["master"]["path"]),
            ("real mask", masks["p8-real-car-portable-amendment"]["overlay"]["path"]),
            ("luma candidate", "assets/p8/p8-luma-candidate/master_1024.png"),
            ("unmatched stress", "assets/p8/p8-unmatched-color-stress/master_1024.png"),
        ],
    )
    sheets["P9"] = make_contact_sheet(
        root,
        root / "reports" / "p9_multi_source_contact_sheet.png",
        [
            ("camera background", sources["fivek:a3486"]["master"]["path"]),
            ("real source", sources["fivek:a2390"]["master"]["path"]),
            ("real mask", masks["p9-real-car-portable-amendment"]["overlay"]["path"]),
            ("AI source", klein["p9-ai-blue-car"]["production_master"]["path"]),
            ("AI mask", generated_masks["p9-ai-blue-car-mask"]["overlay"]["path"]),
            ("K=3 candidate", "assets/p9/p9-three-source-candidate/master_1024.png"),
            ("<0.5% reject", "assets/p9/p9-tiny-source-reject/master_1024.png"),
        ],
    )
    ledger_rows = [json.loads(line) for line in (root / "attempts" / "attempt_ledger.jsonl").read_text(encoding="utf-8").splitlines() if line]
    status_counts: dict[str, int] = {}
    part_counts = {str(part): 0 for part in PART_LABELS}
    for row in ledger_rows:
        status_counts[row.get("status", "unknown")] = status_counts.get(row.get("status", "unknown"), 0) + 1
        part_counts[str(ledger_part(row))] += 1
    summary = {
        "schema_version": "fhv2_p1_p9_feasibility_summary_v1",
        "run_id": config["run_id"],
        "baseline_commit": config["baseline"]["commit"],
        "quota_credit": 0,
        "formal_admission": False,
        "formal_generation_revoked": True,
        "parts_covered": sorted(int(key) for key, value in part_counts.items() if value),
        "attempt_count": len(ledger_rows),
        "attempt_status_counts": status_counts,
        "attempts_per_part": part_counts,
        "contact_sheets": sheets,
        "S_actual_policy": "not fabricated; pending human adjudication where no human-gold review exists",
        "created_at": utc_now(),
    }
    write_json(root / "results" / "feasibility_summary.json", summary)


def visit_boundary_values(value: Any, location: str, errors: list[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            child_location = f"{location}.{key}"
            if key == "quota_credit" and child != 0:
                errors.append(f"quota_credit is not zero at {child_location}")
            if key in {"formal_admission", "production_writeback_allowed", "pilot_outputs_promoted"} and child is True:
                errors.append(f"forbidden true boundary at {child_location}")
            if key in {"best_of", "best_of_allowed"} and child is True:
                errors.append(f"best-of enabled at {child_location}")
            visit_boundary_values(child, child_location, errors)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            visit_boundary_values(child, f"{location}[{index}]", errors)


def run_validate(root: Path, config: dict[str, Any]) -> int:
    marker = boundary(root, config["run_id"])
    errors: list[str] = []
    if marker.get("baseline_commit") != config["baseline"]["commit"]:
        errors.append("baseline commit mismatch")
    roots = [row["root_id"] for row in config["source_roots"]]
    if len(roots) != len(set(roots)):
        errors.append("camera root reused across Part ownership rows")
    records = []
    for path in sorted((root / "records").glob("*.json")):
        payload = load_json(path)
        records.append(payload)
        visit_boundary_values(payload, str(path.relative_to(root)), errors)
    covered = {int(record["part"]) for record in records}
    missing_parts = sorted(set(PART_LABELS) - covered)
    if missing_parts:
        errors.append(f"missing records for parts: {missing_parts}")
    attempts = []
    ledger_path = root / "attempts" / "attempt_ledger.jsonl"
    for index, line in enumerate(ledger_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line:
            continue
        row = json.loads(line)
        attempts.append(row)
        visit_boundary_values(row, f"attempt_ledger:{index}", errors)
    attempt_ids = [row["attempt_id"] for row in attempts]
    if len(attempt_ids) != len(set(attempt_ids)):
        errors.append("attempt ledger contains duplicate attempt_id")
    for path in sorted(root.rglob("*.json")):
        relative = path.relative_to(root)
        if relative.parts[:2] == ("CONTROL", "contracts"):
            continue
        try:
            visit_boundary_values(load_json(path), str(relative), errors)
        except json.JSONDecodeError as exc:
            errors.append(f"invalid JSON {relative}: {exc}")
    for path in sorted(root.rglob("*.png")):
        with Image.open(path) as image:
            if "detector_view_896" in path.name or "B_detector" in path.name:
                if image.size != (896, 896):
                    errors.append(f"detector asset is not 896x896: {path.relative_to(root)}")
            elif path.name.endswith("_1024.png") or path.name == "master_1024.png":
                if image.size != (1024, 1024):
                    errors.append(f"canonical asset is not 1024x1024: {path.relative_to(root)}")
    for record in records:
        if record["part"] in {2, 7, 8, 9} and record.get("renderer", {}).get("replay_pixel_mismatch") != 0:
            errors.append(f"composite replay mismatch: {record['sample_id']}")
        if record["sample_id"] == "p9-three-source-candidate":
            if record.get("K_visible") != 3:
                errors.append("P9 candidate must have K_visible=3")
            fractions = [event["visible_fraction"] for event in record["renderer"]["events"]]
            if any(value < 0.005 for value in fractions):
                posthoc_path = root / "results" / "p9_candidate_v1_posthoc_gate_v2.json"
                if not posthoc_path.is_file() or load_json(posthoc_path).get("gate_status") != "fail":
                    errors.append("P9 v1 threshold failure lacks immutable posthoc gate evidence")
        if record["sample_id"] == "p9-three-source-candidate-amendment-v2":
            if record.get("K_visible") != 3:
                errors.append("P9 amended candidate must have K_visible=3")
            fractions = [event["visible_fraction"] for event in record["renderer"]["events"]]
            if any(value < 0.005 for value in fractions):
                errors.append("P9 amended candidate has a source below 0.5% visibility")
        if record["sample_id"] == "p9-tiny-source-reject":
            fractions = [event["visible_fraction"] for event in record["renderer"]["events"]]
            if not any(value < 0.005 for value in fractions):
                errors.append("P9 visibility reject fixture did not exercise <0.5%")
    report = {
        "schema_version": "fhv2_p1_p9_feasibility_validation_v1",
        "run_id": config["run_id"],
        "baseline_commit": config["baseline"]["commit"],
        "valid": not errors,
        "errors": errors,
        "record_count": len(records),
        "attempt_count": len(attempts),
        "parts_covered": sorted(covered),
        "camera_root_count": len(roots),
        "camera_roots_unique_across_parts": len(roots) == len(set(roots)),
        "checked_at": utc_now(),
    }
    validation_candidates = [
        root / "results" / "feasibility_validation.json",
        root / "results" / "feasibility_validation_amendment_v2.json",
        root / "results" / "feasibility_validation_post_visual_review_v3.json",
    ]
    validation_path = next((path for path in validation_candidates if not path.exists()), None)
    if validation_path is None:
        raise FileExistsError("all versioned feasibility validation outputs already exist")
    write_json(validation_path, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0 if not errors else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run quota-zero Formation History P1-P9 feasibility stages.")
    parser.add_argument("stage", choices=("init", "masters", "augment-sources", "pre-masks", "augment-masks", "klein", "composites", "augment-composites", "finalize", "validate"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=2)
    parser.add_argument("--p6-template", type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_json(args.config)
    if config.get("schema_version") != "fhv2_p1_p9_feasibility_diagnostic_config_v1":
        raise ValueError("unexpected feasibility config schema")
    if config["boundary"] != {
        "quota_credit": 0,
        "formal_admission": False,
        "production_writeback_allowed": False,
        "old_outputs_promoted": False,
        "best_of_allowed": False,
        "vlm_mode": "shadow_only",
    }:
        raise RuntimeError("diagnostic boundary in config was changed")
    root = args.root.resolve()
    if root.name != config["run_id"]:
        raise RuntimeError("root basename must equal run_id")
    if args.stage == "init":
        init_root(root, config, args.config.resolve())
    elif args.stage == "masters":
        run_masters(root, config, args.p6_template.resolve() if args.p6_template else None)
    elif args.stage == "augment-sources":
        run_source_amendment(root, config)
    elif args.stage == "pre-masks":
        run_pre_masks(root, config, args.gpu)
    elif args.stage == "augment-masks":
        run_mask_amendment(root, config, args.gpu)
    elif args.stage == "klein":
        run_klein(root, config, args.gpu)
    elif args.stage == "composites":
        run_composites(root, config, args.gpu)
    elif args.stage == "augment-composites":
        run_composite_amendment(root, config)
    elif args.stage == "finalize":
        run_finalize(root, config)
    else:
        return run_validate(root, config)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

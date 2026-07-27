#!/usr/bin/env python3
"""Grounded-SAM2 mask generator.

Uses Grounding DINO to detect object bounding boxes via text prompt, then
SAM2 ImagePredictor (box-prompt mode) to produce precise instance masks.
Replaces the automatic-grid approach with semantically-guided object segmentation.

Usage:
    python3 grounded_sam_mask_generator.py \
        --parent-manifest <path> \
        --parent-dir      <path> \
        --run-dir         <path> \
        --count           30 \
        --seed            20260627 \
        --max-long-edge   2048 \
        --device          cuda \
        --sam2-checkpoint ~/.cache/sam2/sam2.1_hiera_tiny.pt \
        --sam2-config     configs/sam2.1/sam2.1_hiera_t.yaml \
        --gdino-model     IDEA-Research/grounding-dino-tiny \
        --text-prompt     "person . animal . vehicle . furniture . food . bag . bottle . plant . appliance . clothing"
"""

from __future__ import annotations
import argparse, hashlib, json, random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import pillow_heif; pillow_heif.register_heif_opener()
except ImportError:
    pass

AREA_MIN = 0.01
AREA_MAX = 0.40
EDGE_MARGIN_FRAC = 0.02
BOX_CONF_THRESH = 0.40   # GDINO box confidence threshold — require confident detections
MIN_SALIENCY = 0.15      # reject masks whose mean U2-Net saliency is below this (no salient object)


def _utc_now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256(path):
    d = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""): d.update(chunk)
    return "sha256:" + d.hexdigest()


def _load_rgb(path, max_long_edge):
    with Image.open(path) as img:
        rgb = img.convert("RGB")
    if max_long_edge and max(rgb.size) > max_long_edge:
        scale = max_long_edge / max(rgb.size)
        rgb = rgb.resize((int(rgb.width * scale), int(rgb.height * scale)), Image.LANCZOS)
    return rgb, np.asarray(rgb)


def _qualifies(box_xyxy, area_frac, W, H):
    """Filter by area range and not hugging the frame edge."""
    if not (AREA_MIN <= area_frac <= AREA_MAX):
        return False
    x1, y1, x2, y2 = box_xyxy
    mx, my = W * EDGE_MARGIN_FRAC, H * EDGE_MARGIN_FRAC
    if (x2 - x1) >= W * 0.92 or (y2 - y1) >= H * 0.92:
        return False
    if x2 < mx or x1 > W - mx or y2 < my or y1 > H - my:
        return False
    return True


def _build_models(gdino_model_id, sam2_ckpt, sam2_config, device):
    from transformers import AutoProcessor, GroundingDinoForObjectDetection
    import torch
    from sam2.build_sam import build_sam2
    from sam2.sam2_image_predictor import SAM2ImagePredictor

    gdino_proc = AutoProcessor.from_pretrained(gdino_model_id)
    gdino_model = GroundingDinoForObjectDetection.from_pretrained(gdino_model_id).to(device)
    gdino_model.eval()

    sam2 = build_sam2(sam2_config, str(Path(sam2_ckpt).expanduser()),
                      device=device, apply_postprocessing=False)
    predictor = SAM2ImagePredictor(sam2)

    return gdino_proc, gdino_model, predictor, torch


def _detect_boxes(pil_rgb, text_prompt, gdino_proc, gdino_model, device, torch):
    """Return list of (conf, [x1,y1,x2,y2]) in pixel coords, sorted by conf desc."""
    W, H = pil_rgb.size
    inputs = gdino_proc(images=pil_rgb, text=text_prompt, return_tensors="pt").to(device)
    with torch.no_grad():
        out = gdino_model(**inputs)
    # transformers>=4.38 renamed the threshold args; handle both APIs
    import inspect
    pp_sig = inspect.signature(gdino_proc.post_process_grounded_object_detection)
    pp_kwargs = dict(target_sizes=[(H, W)])
    if "box_threshold" in pp_sig.parameters:
        pp_kwargs.update(box_threshold=BOX_CONF_THRESH, text_threshold=BOX_CONF_THRESH)
    else:
        pp_kwargs["threshold"] = BOX_CONF_THRESH
    results = gdino_proc.post_process_grounded_object_detection(
        out, inputs.input_ids, **pp_kwargs
    )[0]
    boxes = results["boxes"].cpu().numpy()   # (N,4) xyxy pixels
    scores = results["scores"].cpu().numpy()
    return sorted(zip(scores.tolist(), boxes.tolist()), key=lambda t: t[0], reverse=True)


def _build_saliency_session():
    """U2-Net session via rembg. Returns None if unavailable."""
    try:
        from rembg import new_session
        return new_session("u2net")
    except Exception as e:
        print(f"  WARN: saliency unavailable ({type(e).__name__}: {e}); falling back to conf order")
        return None


def _saliency_map(pil_rgb, session):
    """Return a float saliency map in [0,1], same HxW as the image.
    Uses U2-Net's alpha matte (foreground probability) as saliency."""
    from rembg import remove
    import numpy as np
    # only_mask=True returns a single-channel foreground/saliency mask
    out = remove(pil_rgb, session=session, only_mask=True, post_process_mask=True)
    sal = np.asarray(out.convert("L")).astype("float32") / 255.0
    return sal


def _saliency_score(seg_bool, sal):
    """Mean saliency inside the mask. seg_bool and sal must be same HxW."""
    import numpy as np
    if seg_bool.shape != sal.shape:
        from PIL import Image as _I
        sal_img = _I.fromarray((sal * 255).astype("uint8"))
        sal_img = sal_img.resize((seg_bool.shape[1], seg_bool.shape[0]))
        sal = np.asarray(sal_img).astype("float32") / 255.0
    if seg_bool.sum() == 0:
        return 0.0
    return float(sal[seg_bool].mean())


def _sam_predict_box(predictor, np_rgb, box_xyxy):
    """Run SAM2 with one box prompt; return best mask + iou."""
    import numpy as np
    predictor.set_image(np_rgb)
    masks, scores, _ = predictor.predict(
        point_coords=None,
        point_labels=None,
        box=np.array(box_xyxy, dtype=np.float32)[None],
        multimask_output=True,
    )
    best = int(np.argmax(scores))
    return masks[best], float(scores[best])


@dataclass
class MaskRecord:
    schema_version: str = "local_edit_mask_v1"
    mask_id: str = ""
    parent_sample_id: str = ""
    parent_asset_hash: str = ""
    mask_source: str = "grounded_sam2"
    mask_path: str = ""
    mask_asset_hash: str = ""
    coordinate_space: str = "parent_image_pixels"
    area_fraction: float = 0.0
    bbox_xywh: list = field(default_factory=list)
    shape_type: str = "instance_segment"
    random_seed: int = 0
    model_or_tool_ref: str = ""
    prompt_type: str = "box_from_gdino"
    gdino_label: str = ""
    gdino_conf: float = 0.0
    predicted_iou: float = 0.0
    qa_status: str = "auto_accepted"

    def to_dict(self):
        return self.__dict__.copy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parent-manifest", type=Path, required=True)
    parser.add_argument("--parent-dir",      type=Path, required=True)
    parser.add_argument("--run-dir",         type=Path, required=True)
    parser.add_argument("--count",     type=int, default=30)
    parser.add_argument("--seed",      type=int, default=20260627)
    parser.add_argument("--max-long-edge", type=int, default=None)
    parser.add_argument("--device",    type=str, default="cuda")
    parser.add_argument("--sam2-checkpoint", required=True)
    parser.add_argument("--sam2-config", default="configs/sam2.1/sam2.1_hiera_t.yaml")
    parser.add_argument("--gdino-model", default="IDEA-Research/grounding-dino-tiny")
    parser.add_argument("--text-prompt",
        default="person . animal . vehicle . furniture . food . bag . bottle . "
                "plant . appliance . clothing . toy . tool . box . chair . table . "
                "cup . book . screen . phone . bicycle . motorcycle . dog . cat")
    parser.add_argument("--model-ref",  default="grounding-dino-tiny+sam2.1-hiera-tiny")
    parser.add_argument("--no-saliency", action="store_true",
                        help="Disable U2-Net saliency ranking; fall back to GDINO-conf order.")
    args = parser.parse_args()

    mask_dir = args.run_dir / "outputs" / "masks"
    mask_dir.mkdir(parents=True, exist_ok=True)

    parents = [json.loads(l) for l in args.parent_manifest.read_text().splitlines() if l.strip()][:args.count]
    rng = random.Random(args.seed)

    print(f"Loading models (GDINO={args.gdino_model})...")
    gdino_proc, gdino_model, predictor, torch = _build_models(
        args.gdino_model, args.sam2_checkpoint, args.sam2_config, args.device)
    sal_session = _build_saliency_session() if not args.no_saliency else None

    records, skipped = [], []
    for idx, parent in enumerate(parents):
        img_path = args.parent_dir / parent["output_path"]
        pil_rgb, np_rgb = _load_rgb(img_path, args.max_long_edge)
        W, H = pil_rgb.size

        # 1. Detect objects with GDINO
        detections = _detect_boxes(pil_rgb, args.text_prompt, gdino_proc, gdino_model, args.device, torch)

        # 1b. Saliency map for this image (U2-Net). None -> fall back to conf order.
        sal = _saliency_map(pil_rgb, sal_session) if sal_session is not None else None

        # 2. Score EVERY qualifying detection; pick the most salient (not the first).
        candidates = []  # (sal_score, conf, box, mask, iou)
        for conf, box in detections:
            x1, y1, x2, y2 = box
            bw, bh = x2 - x1, y2 - y1
            area_frac = (bw * bh) / (W * H)
            if not _qualifies(box, area_frac, W, H):
                continue
            mask, iou = _sam_predict_box(predictor, np_rgb, box)
            mask_area = float(mask.sum()) / float(W * H)
            if not (AREA_MIN <= mask_area <= AREA_MAX):
                continue
            seg_bool = mask.astype(bool)
            sscore = _saliency_score(seg_bool, sal) if sal is not None else conf
            candidates.append((sscore, conf, box, mask, iou))

        chosen_box = chosen_conf = chosen_iou = chosen_mask = chosen_sal = None
        if candidates:
            # Rank by saliency overlap (when available); conf as tiebreaker.
            candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
            chosen_sal, chosen_conf, chosen_box, chosen_mask, chosen_iou = candidates[0]

        # Reject when the best candidate isn't actually salient (no foreground subject).
        if chosen_box is not None and sal is not None and chosen_sal < MIN_SALIENCY:
            skipped.append({"parent_sample_id": parent["sample_id"],
                             "reason": "no_salient_object",
                             "best_saliency": round(chosen_sal, 4),
                             "n_candidates": len(candidates)})
            print(f"  [{idx+1}/{len(parents)}] {parent['sample_id']}: SKIP (best saliency {chosen_sal:.3f} < {MIN_SALIENCY})")
            continue

        if chosen_box is None:
            skipped.append({"parent_sample_id": parent["sample_id"],
                             "reason": "no_qualifying_detection",
                             "n_detections": len(detections)})
            print(f"  [{idx+1}/{len(parents)}] {parent['sample_id']}: SKIP ({len(detections)} detections, none qualify)")
            continue

        seg = chosen_mask.astype("uint8") * 255
        mask_img = Image.fromarray(seg, mode="L")
        af = float(chosen_mask.sum()) / float(W * H)
        x1, y1, x2, y2 = [int(v) for v in chosen_box]

        mask_id = f"mask_{idx+1:06d}"
        mask_path = mask_dir / f"{mask_id}.png"
        mask_img.save(str(mask_path))

        rec = MaskRecord(
            mask_id=mask_id,
            parent_sample_id=parent["sample_id"],
            parent_asset_hash=parent.get("output_asset_hash", ""),
            mask_path=str(mask_path.relative_to(args.run_dir)),
            mask_asset_hash=_sha256(mask_path),
            area_fraction=round(af, 6),
            bbox_xywh=[x1, y1, x2-x1, y2-y1],
            random_seed=args.seed + idx,
            model_or_tool_ref=args.model_ref,
            gdino_conf=round(chosen_conf, 4),
            predicted_iou=round(chosen_iou, 4),
        )
        rec_d = rec.to_dict()
        rec_d["saliency_score"] = round(chosen_sal, 4) if chosen_sal is not None else None
        records.append(rec_d)
        sal_str = f" saliency={chosen_sal:.3f}" if chosen_sal is not None else ""
        print(f"  [{idx+1}/{len(parents)}] {parent['sample_id']}: area={af:.3f} gdino_conf={chosen_conf:.3f} iou={chosen_iou:.3f}{sal_str}")

    manifest_path = args.run_dir / "masks_manifest.jsonl"
    manifest_path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))

    qa_dir = args.run_dir / "qa"
    qa_dir.mkdir(exist_ok=True)
    qa_rows = []
    for r in records:
        p = args.run_dir / r["mask_path"]
        checks = {
            "exists": p.exists(), "is_png": p.suffix == ".png",
            "area_in_range": AREA_MIN <= r["area_fraction"] <= AREA_MAX,
            "non_empty": r["area_fraction"] > 0,
            "has_model_ref": bool(r["model_or_tool_ref"]),
            "has_gdino_detection": r["gdino_conf"] > 0,
        }
        qa_rows.append({"mask_id": r["mask_id"], "checks": checks, "passed": all(checks.values())})
    (qa_dir / "mask_validation.jsonl").write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in qa_rows))
    if skipped:
        (qa_dir / "mask_skipped.jsonl").write_text("".join(json.dumps(s, ensure_ascii=False) + "\n" for s in skipped))

    passed = sum(1 for q in qa_rows if q["passed"])
    print(f"\nGenerated {len(records)} masks ({len(skipped)} skipped), QA {passed}/{len(qa_rows)} passed")
    print(f"-> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

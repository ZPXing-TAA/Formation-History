#!/usr/bin/env python3
from __future__ import annotations

import argparse
import gc
import json
import platform
import time
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np
import torch
from diffusers import StableDiffusionInpaintPipeline, StableDiffusionXLInpaintPipeline
from PIL import Image, ImageDraw

from common import (
    DETECTOR_SIZE,
    RUN_ID,
    append_jsonl,
    attempt_record,
    ensure_pilot_root,
    relative,
    save_png,
    sha256_file,
    utc_now,
    write_json,
)
from run_flux2_p3_p4_p5 import overlay, semantic_support


SEED_BASE = 202607270600
MODEL_CONFIGS = (
    {
        "family": "stable_diffusion_1_5_inpainting",
        "model_id": "stable-diffusion-v1-5/stable-diffusion-inpainting",
        "revision": "8a4288a76071f7280aedbdb3253bdb9e9d5d84bb",
        "pipeline": StableDiffusionInpaintPipeline,
        "steps": 20,
        "guidance": 7.5,
    },
    {
        "family": "stable_diffusion_xl_inpainting_0_1",
        "model_id": "diffusers/stable-diffusion-xl-1.0-inpainting-0.1",
        "revision": "115134f363124c53c7d878647567d04daf26e41e",
        "pipeline": StableDiffusionXLInpaintPipeline,
        "steps": 20,
        "guidance": 7.5,
    },
)


def load_trace(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def outside_mismatch(source: Image.Image, output: Image.Image, mask: Image.Image) -> int:
    left = np.asarray(source.convert("RGB"))
    right = np.asarray(output.convert("RGB"))
    outside = np.asarray(mask.convert("L")) == 0
    return int(np.count_nonzero(left[outside] != right[outside]))


def inside_metrics(source: Image.Image, output: Image.Image, mask: Image.Image) -> dict[str, Any]:
    left = np.asarray(source.convert("RGB"), dtype=np.int16)
    right = np.asarray(output.convert("RGB"), dtype=np.int16)
    support = np.asarray(mask.convert("L")) > 0
    absolute = np.abs(right - left)
    return {
        "mask_fraction": float(support.mean()),
        "mean_absolute_rgb_difference_inside": float(absolute[support].mean()),
        "changed_pixel_fraction_inside_threshold_20": float((absolute.max(axis=2)[support] > 20).mean()),
    }


def prompt_for(operation: str, description: str) -> tuple[str, str]:
    if operation == "entity_remove":
        return (
            "Photorealistic seamless reconstruction inside the supplied mask. " + description,
            "artifact, blur, duplicate, extra object, text, watermark",
        )
    return (
        "Photorealistic localized edit inside the supplied mask only. " + description,
        "artifact, blur, duplicate, extra object, text, watermark",
    )


def make_sheet(root: Path, family: str, cases: list[dict[str, Any]]) -> str:
    tile = 190
    roles = ("source_path", "m_overlay", "master", "s_overlay")
    sheet = Image.new("RGB", (len(roles) * tile, len(cases) * (tile + 32)), "white")
    draw = ImageDraw.Draw(sheet)
    for row, case in enumerate(cases):
        for column, role in enumerate(roles):
            path = Path(case[role]) if role == "source_path" else root / case[role]
            image = Image.open(path).convert("RGB")
            image.thumbnail((tile, tile), Image.Resampling.LANCZOS)
            sheet.paste(image, (column * tile + (tile - image.width) // 2, row * (tile + 32)))
        y = row * (tile + 32) + tile + 3
        draw.text((3, y), f"{case['target_id']} | {case['operation_family']} | source/M/output/S", fill="black")
        draw.text((3, y + 14), f"outside={case['outside_mismatch_values']} inside_change={case['inside_metrics']['changed_pixel_fraction_inside_threshold_20']:.3f}", fill="black")
    path = root / f"p6/qa/p6_{family}_source_M_output_S_v2.png"
    save_png(sheet, path)
    return relative(root, path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--p5-trace", type=Path, required=True)
    parser.add_argument("--sd15-path", type=Path, required=True)
    parser.add_argument("--sdxl-path", type=Path, required=True)
    parser.add_argument("--gpu", type=int, default=9)
    args = parser.parse_args()
    root = ensure_pilot_root(args.root)
    trace_path = root / "shared/traces/p6_two_family_v2.json"
    if trace_path.exists():
        raise FileExistsError(trace_path)
    p5_cases = load_trace(args.p5_trace)["p5"]["cases"]
    if len(p5_cases) != 8:
        raise RuntimeError(f"expected 8 P5 operation contracts, got {len(p5_cases)}")
    model_paths = {
        "stable_diffusion_1_5_inpainting": args.sd15_path.resolve(),
        "stable_diffusion_xl_inpainting_0_1": args.sdxl_path.resolve(),
    }
    device = f"cuda:{args.gpu}"
    torch.cuda.set_device(args.gpu)
    families = []
    for family_index, config in enumerate(MODEL_CONFIGS):
        model_path = model_paths[config["family"]]
        if not model_path.is_dir():
            raise FileNotFoundError(model_path)
        torch.cuda.empty_cache()
        load_started = time.perf_counter()
        kwargs: dict[str, Any] = {"dtype": torch.float16, "variant": "fp16", "local_files_only": True}
        if config["family"] == "stable_diffusion_1_5_inpainting":
            kwargs.update({"safety_checker": None, "feature_extractor": None, "requires_safety_checker": False})
        pipe = config["pipeline"].from_pretrained(model_path, **kwargs)
        pipe.to(device)
        pipe.set_progress_bar_config(disable=True)
        torch.cuda.synchronize(device)
        load_seconds = time.perf_counter() - load_started
        cases = []
        for index, p5 in enumerate(p5_cases):
            target_id = p5["target_id"]
            operation = p5["operation_family"]
            source_path = Path(json.loads((root / p5["record"]).read_text())["source"]["path"])
            source = Image.open(source_path).convert("RGB")
            mask_path = root / p5["causal_mask"]
            mask = Image.open(mask_path).convert("L")
            prompt, negative_prompt = prompt_for(operation, p5["operation_description"])
            seed = SEED_BASE + family_index * 1000 + index
            generator = torch.Generator(device=device).manual_seed(seed)
            torch.cuda.empty_cache()
            call_started = time.perf_counter()
            raw = pipe(
                prompt=prompt,
                negative_prompt=negative_prompt,
                image=source,
                mask_image=mask,
                height=1024,
                width=1024,
                num_inference_steps=config["steps"],
                guidance_scale=config["guidance"],
                generator=generator,
            ).images[0].convert("RGB")
            torch.cuda.synchronize(device)
            runtime = {
                "elapsed_seconds": time.perf_counter() - call_started,
                "peak_allocated_bytes": int(torch.cuda.max_memory_allocated(device)),
                "peak_reserved_bytes": int(torch.cuda.max_memory_reserved(device)),
            }
            final = Image.composite(raw, source, mask)
            mismatch = outside_mismatch(source, final, mask)
            support, delta_preview, support_stats = semantic_support(source, final)
            sample_id = f"p6_{config['family']}_{target_id}_{operation}"
            raw_path = root / f"p6/layers/{sample_id}_raw.png"
            master_path = root / f"p6/outputs_1024/{sample_id}.png"
            detector_path = root / f"p6/detector_views_896_png/{sample_id}.png"
            support_path = root / f"p6/labels_1024/{sample_id}_S_candidate.png"
            delta_path = root / f"p6/evidence/{sample_id}_delta_preview.png"
            m_overlay_path = root / f"p6/evidence/{sample_id}_M_overlay.png"
            s_overlay_path = root / f"p6/evidence/{sample_id}_S_overlay.png"
            save_png(raw, raw_path)
            master_artifact = save_png(final, master_path)
            detector_artifact = save_png(final.resize((DETECTOR_SIZE, DETECTOR_SIZE), Image.Resampling.LANCZOS), detector_path)
            save_png(support, support_path)
            save_png(delta_preview, delta_path)
            save_png(overlay(source, mask, (255, 50, 35)), m_overlay_path)
            save_png(overlay(final, support, (35, 220, 80)), s_overlay_path)
            metrics = inside_metrics(source, final, mask)
            machine_pass = mismatch == 0 and metrics["changed_pixel_fraction_inside_threshold_20"] >= 0.02
            case = {
                "sample_id": sample_id,
                "target_id": target_id,
                "operation_family": operation,
                "operation_description": p5["operation_description"],
                "source_path": str(source_path),
                "causal_mask_M": p5["causal_mask"],
                "semantic_support_S_candidate": relative(root, support_path),
                "m_equals_s": sha256_file(mask_path) == sha256_file(support_path),
                "m_overlay": relative(root, m_overlay_path),
                "s_overlay": relative(root, s_overlay_path),
                "delta_preview": relative(root, delta_path),
                "raw_model_output": relative(root, raw_path),
                "master": relative(root, master_path),
                "detector": relative(root, detector_path),
                "master_sha256": master_artifact["file_sha256"],
                "detector_sha256": detector_artifact["file_sha256"],
                "outside_mismatch_values": mismatch,
                "inside_metrics": metrics,
                "semantic_support_stats": support_stats,
                "seed": seed,
                "runtime": runtime,
                "machine_gate": "pass_candidate" if machine_pass else "fail",
                "human_operation_verdict": "pending",
            }
            record = {
                "schema_version": "fhv2_pilot_diagnostic_record_v2",
                "run_id": RUN_ID,
                "sample_id": sample_id,
                "part": 6,
                "history_label": "inpaint_pixel_local",
                "sample_role": "pilot_only",
                "quota_credit": 0,
                "formal_admission": False,
                "source": {"path": str(source_path), "sha256": sha256_file(source_path)},
                "model": {"family": config["family"], "id": config["model_id"], "revision": config["revision"]},
                "recipe": {"prompt": prompt, "negative_prompt": negative_prompt, "seed": seed, "steps": config["steps"], "guidance": config["guidance"]},
                "dense_labels": {"M": p5["causal_mask"], "S_candidate": relative(root, support_path), "m_equals_s": case["m_equals_s"]},
                "qa": {"outside_mask_pixel_identity": mismatch == 0, **metrics},
                "artifacts": {"master": case["master"], "detector": case["detector"], "raw_model_output": case["raw_model_output"]},
            }
            record_path = root / f"records/{sample_id}.json"
            record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            case["record"] = relative(root, record_path)
            cases.append(case)
            append_jsonl(
                root / "attempts/attempt_ledger.jsonl",
                attempt_record(
                    attempt_id=f"p6:{sample_id}:a1",
                    stage="mask_aware_inpainting_qualification",
                    status="completed" if machine_pass else "rejected",
                    inputs=[
                        {"role": "source", "path": str(source_path), "sha256": sha256_file(source_path)},
                        {"role": "causal_mask_M", "path": p5["causal_mask"], "sha256": sha256_file(mask_path)},
                    ],
                    outputs=[
                        {"role": "master", "path": case["master"], "sha256": master_artifact["file_sha256"]},
                        {"role": "semantic_support_S_candidate", "path": case["semantic_support_S_candidate"], "sha256": sha256_file(support_path)},
                    ],
                    recipe={"model_id": config["model_id"], "revision": config["revision"], "family": config["family"], "operation_family": operation, "prompt": prompt, "negative_prompt": negative_prompt, "seed": seed, "steps": config["steps"], "guidance": config["guidance"], "geometry": [1024, 1024], "outside_policy": "hard_source_restore", "device": device},
                    failure_code=None if machine_pass else "P6_MACHINE_GATE_FAILED",
                ),
            )
        sheet = make_sheet(root, config["family"], cases)
        families.append({
            "family": config["family"],
            "model_id": config["model_id"],
            "revision": config["revision"],
            "load_seconds": load_seconds,
            "steps": config["steps"],
            "guidance": config["guidance"],
            "contact_sheet": sheet,
            "cases": cases,
        })
        del pipe
        gc.collect()
        torch.cuda.empty_cache()
    trace = {
        "schema_version": "fhv2_p6_two_family_trace_v2",
        "run_id": RUN_ID,
        "runtime": {"host": platform.node(), "python": platform.python_version(), "torch": torch.__version__, "diffusers": version("diffusers"), "device": device, "gpu_name": torch.cuda.get_device_name(args.gpu)},
        "families": families,
        "quota_credit": 0,
        "formal_admission": False,
        "finished_at": utc_now(),
    }
    write_json(trace_path, trace)
    print(json.dumps({"families": [{"family": row["family"], "cases": len(row["cases"]), "machine_pass": sum(case["machine_gate"] == "pass_candidate" for case in row["cases"])} for row in families], "trace": str(trace_path)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

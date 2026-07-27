#!/usr/bin/env python3
"""Run a quota-zero Z-Image img2img capability audit on one frozen source."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
from diffusers import ZImageImg2ImgPipeline
from PIL import Image


DEFAULT_GLOBAL_PROMPT = (
    "A realistic documentary photograph of dense woodland foliage in early autumn, "
    "with orange and green compound leaves filling the frame, natural overcast light, "
    "the same viewpoint, composition, branches, and vegetation as the input photograph."
)
DEFAULT_LOCAL_PROMPT = (
    "Edit the input photograph by changing only the central orange compound leaves to "
    "vivid red autumn leaves. Keep every branch, all surrounding green foliage, the "
    "viewpoint, composition, lighting, and background unchanged. Photorealistic."
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--model-revision", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--expected-source-sha256", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--height", type=int, default=512)
    parser.add_argument("--width", type=int, default=768)
    parser.add_argument("--steps", type=int, default=28)
    parser.add_argument("--guidance-scale", type=float, default=4.0)
    parser.add_argument("--global-strength", type=float, default=0.45)
    parser.add_argument("--local-strength", type=float, default=0.35)
    parser.add_argument("--global-seed", type=int, default=420703)
    parser.add_argument("--local-seed", type=int, default=420704)
    parser.add_argument("--global-prompt", default=DEFAULT_GLOBAL_PROMPT)
    parser.add_argument("--local-prompt", default=DEFAULT_LOCAL_PROMPT)
    return parser.parse_args()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def image_metrics(reference: Image.Image, candidate: Image.Image) -> dict[str, Any]:
    reference_array = np.asarray(reference.convert("RGB"), dtype=np.float32) / 255.0
    candidate_array = np.asarray(candidate.convert("RGB"), dtype=np.float32) / 255.0
    delta = np.abs(reference_array - candidate_array)

    reference_gray = reference_array.mean(axis=2)
    candidate_gray = candidate_array.mean(axis=2)
    reference_edges = np.hypot(*np.gradient(reference_gray))
    candidate_edges = np.hypot(*np.gradient(candidate_gray))
    edge_correlation = float(np.corrcoef(reference_edges.ravel(), candidate_edges.ravel())[0, 1])

    return {
        "mean_absolute_error_rgb_0_1": float(delta.mean()),
        "root_mean_square_error_rgb_0_1": float(np.sqrt(np.mean((reference_array - candidate_array) ** 2))),
        "fraction_pixels_rgb_exact": float(np.all(reference_array == candidate_array, axis=2).mean()),
        "fraction_pixels_max_channel_delta_gt_0_10": float((np.max(delta, axis=2) > 0.10).mean()),
        "edge_magnitude_correlation": edge_correlation,
    }


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    report_path = args.output_dir / "audit.json"

    report: dict[str, Any] = {
        "schema_version": "formation_history_zimage_img2img_capability_audit_v1",
        "quota_credit": 0,
        "started_at": utc_now(),
        "status": "running",
        "model": {
            "path": str(args.model.resolve()),
            "repo_id": "Tongyi-MAI/Z-Image",
            "revision": args.model_revision,
        },
        "runtime": {
            "hostname": platform.node(),
            "python": platform.python_version(),
            "torch": torch.__version__,
            "torch_cuda": torch.version.cuda,
            "diffusers": package_version("diffusers"),
            "transformers": package_version("transformers"),
            "accelerate": package_version("accelerate"),
            "cuda_visible_devices": __import__("os").environ.get("CUDA_VISIBLE_DEVICES"),
        },
        "source": {
            "path": str(args.source.resolve()),
            "expected_sha256": args.expected_source_sha256.removeprefix("sha256:"),
        },
        "recipe": {
            "height": args.height,
            "width": args.width,
            "num_inference_steps": args.steps,
            "guidance_scale": args.guidance_scale,
            "dtype": "bfloat16",
            "cfg_normalization": False,
            "input_pre_normalized_to_requested_size": True,
        },
        "attempts": [],
    }
    write_report(report_path, report)

    try:
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA is not available")

        actual_source_sha256 = sha256_file(args.source)
        report["source"]["actual_sha256"] = actual_source_sha256
        if actual_source_sha256 != report["source"]["expected_sha256"]:
            raise RuntimeError("source SHA-256 does not match the frozen pilot manifest")

        source = Image.open(args.source).convert("RGB")
        report["source"]["original_size"] = list(source.size)
        reference = source.resize((args.width, args.height), Image.Resampling.LANCZOS)
        reference_path = args.output_dir / "source_normalized.png"
        reference.save(reference_path)
        report["source"]["normalized_path"] = str(reference_path.resolve())
        report["source"]["normalized_sha256"] = sha256_file(reference_path)

        device = torch.cuda.current_device()
        properties = torch.cuda.get_device_properties(device)
        report["runtime"]["gpu"] = {
            "logical_index": device,
            "name": properties.name,
            "total_memory_bytes": properties.total_memory,
        }

        load_started = time.perf_counter()
        pipe = ZImageImg2ImgPipeline.from_pretrained(
            args.model,
            torch_dtype=torch.bfloat16,
            low_cpu_mem_usage=False,
            local_files_only=True,
        )
        pipe.to("cuda")
        torch.cuda.synchronize()
        report["model"]["pipeline_class"] = type(pipe).__name__
        report["model"]["load_seconds"] = time.perf_counter() - load_started
        report["model"]["loaded_cuda_memory_bytes"] = torch.cuda.memory_allocated()
        write_report(report_path, report)

        attempts = (
            ("global", args.global_prompt, args.global_strength, args.global_seed),
            ("local", args.local_prompt, args.local_strength, args.local_seed),
        )
        for name, prompt, strength, seed in attempts:
            torch.cuda.reset_peak_memory_stats()
            baseline_memory = torch.cuda.memory_allocated()
            started = time.perf_counter()
            output = pipe(
                prompt=prompt,
                # Current Diffusers does not resize init_image to explicit height/width.
                image=reference,
                strength=strength,
                height=args.height,
                width=args.width,
                num_inference_steps=args.steps,
                guidance_scale=args.guidance_scale,
                cfg_normalization=False,
                generator=torch.Generator(device="cuda").manual_seed(seed),
            ).images[0]
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - started
            output_path = args.output_dir / f"{name}_output.png"
            output.save(output_path)
            attempt = {
                "name": name,
                "prompt": prompt,
                "strength": strength,
                "seed": seed,
                "elapsed_seconds": elapsed,
                "output_path": str(output_path.resolve()),
                "output_sha256": sha256_file(output_path),
                "output_size": list(output.size),
                "cuda_memory_baseline_bytes": baseline_memory,
                "cuda_memory_peak_bytes": torch.cuda.max_memory_allocated(),
                "cuda_memory_peak_delta_bytes": torch.cuda.max_memory_allocated() - baseline_memory,
                "comparison_to_normalized_source": image_metrics(reference, output),
            }
            report["attempts"].append(attempt)
            write_report(report_path, report)

        report["status"] = "completed"
        report["completed_at"] = utc_now()
        write_report(report_path, report)
        return 0
    except Exception as exc:
        report["status"] = "failed"
        report["completed_at"] = utc_now()
        report["error"] = {"type": type(exc).__name__, "message": str(exc)}
        write_report(report_path, report)
        raise


if __name__ == "__main__":
    raise SystemExit(main())

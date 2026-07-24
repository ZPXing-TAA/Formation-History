#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import subprocess
import time
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Wait for generation and run a Qwen3-VL closed-loop image audit"
    )
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--audit-root", type=Path, required=True)
    parser.add_argument("--camera-manifest", type=Path, required=True)
    parser.add_argument("--camera-embeddings", type=Path, required=True)
    parser.add_argument("--pipeline-root", type=Path, required=True)
    parser.add_argument("--semantic-root", type=Path, required=True)
    parser.add_argument("--pipeline-python", type=Path, required=True)
    parser.add_argument("--qwen-python", type=Path, required=True)
    parser.add_argument("--qwen-model-path", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--gpu-ids", default="3,6,7")
    parser.add_argument("--expected", type=int, required=True)
    parser.add_argument("--clusters", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20260720)
    parser.add_argument("--poll-seconds", type=int, default=60)
    return parser.parse_args()


def task_counts(ledger: Path) -> dict[str, int]:
    connection = sqlite3.connect(str(ledger))
    try:
        return {
            str(status): int(count)
            for status, count in connection.execute(
                "SELECT status, COUNT(*) FROM tasks GROUP BY status"
            )
        }
    finally:
        connection.close()


def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def count_jsonl(path: Path) -> int:
    with path.open("r", encoding="utf-8") as handle:
        return sum(bool(line.strip()) for line in handle)


def main() -> int:
    args = parse_args()
    gpu_ids = [value.strip() for value in args.gpu_ids.split(",") if value.strip()]
    if not gpu_ids:
        raise ValueError("at least one GPU ID is required")
    while True:
        counts = task_counts(args.ledger)
        print(json.dumps(counts, sort_keys=True), flush=True)
        if counts.get("failed", 0):
            raise RuntimeError(f"generation has failed tasks: {counts['failed']}")
        if counts.get("completed", 0) == args.expected:
            break
        time.sleep(args.poll_seconds)
    time.sleep(20)

    args.audit_root.mkdir(parents=True, exist_ok=True)
    logs = args.audit_root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    manifest = args.audit_root / "generated_images.jsonl"
    jpeg_root = args.audit_root / "jpeg_proxy"
    jpeg_manifest = args.audit_root / "generated_images_jpeg512_q95.jsonl"
    jpeg_errors = args.audit_root / "generated_images_jpeg512_q95.errors.jsonl"
    embeddings = args.audit_root / "generated_jpeg_qwen3vl_2b.npy"
    verify_report = args.audit_root / "artifact_verification.json"
    report_dir = args.audit_root / "image_alignment_report"

    base_env = os.environ.copy()
    pipeline_env = {**base_env, "PYTHONPATH": str(args.pipeline_root)}
    semantic_env = {**base_env, "PYTHONPATH": str(args.semantic_root)}
    run(
        [
            str(args.pipeline_python), "-m", "ai_root_pipeline", "--registry",
            str(args.registry), "verify", "--output-root", str(args.output_root),
            "--report", str(verify_report),
        ],
        cwd=args.pipeline_root,
        env=pipeline_env,
    )
    run(
        [
            str(args.pipeline_python), "-m", "semantic_alignment",
            "build-generated-manifest", "--generated-root", str(args.output_root),
            "--output", str(manifest),
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    if count_jsonl(manifest) != args.expected:
        raise RuntimeError("generated manifest count does not match expected count")
    run(
        [
            str(args.pipeline_python), str(args.semantic_root / "scripts" / "build_semantic_jpeg_proxy.py"),
            "--manifest", str(manifest), "--output-root", str(jpeg_root),
            "--output-manifest", str(jpeg_manifest), "--errors", str(jpeg_errors),
            "--max-edge", "512", "--quality", "95", "--workers", "16",
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    if count_jsonl(jpeg_manifest) != args.expected or count_jsonl(jpeg_errors):
        raise RuntimeError("JPEG proxy conversion is incomplete")

    extractor = args.semantic_root / "scripts" / "extract_qwen3_vl_embeddings.py"
    shard_size = (args.expected + len(gpu_ids) - 1) // len(gpu_ids)
    processes: list[tuple[subprocess.Popen[bytes], object]] = []
    parts: list[Path] = []
    for shard, gpu_id in enumerate(gpu_ids):
        start = shard * shard_size
        end = min(args.expected, start + shard_size)
        if start >= end:
            continue
        part = embeddings.with_name(f"{embeddings.stem}.part{shard}.npy")
        parts.append(part)
        log_handle = (logs / f"embedding_gpu{gpu_id}.log").open("wb")
        command = [
            str(args.qwen_python), str(extractor), "extract", "--manifest",
            str(jpeg_manifest), "--output", str(part), "--model-path",
            str(args.qwen_model_path), "--start", str(start), "--end", str(end),
            "--batch-size", "8", "--workers", "8", "--max-edge", "512",
        ]
        print("+", " ".join(command), flush=True)
        process = subprocess.Popen(
            command,
            cwd=args.semantic_root,
            env={**semantic_env, "CUDA_VISIBLE_DEVICES": gpu_id},
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        processes.append((process, log_handle))
    failures = []
    for process, log_handle in processes:
        return_code = process.wait()
        log_handle.close()
        if return_code:
            failures.append(return_code)
    if failures:
        raise RuntimeError(f"Qwen embedding shards failed: {failures}")
    run(
        [
            str(args.qwen_python), str(extractor), "merge", "--manifest",
            str(jpeg_manifest), "--output", str(embeddings), "--parts",
            *(str(path) for path in parts),
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    run(
        [
            str(args.pipeline_python), "-m", "semantic_alignment", "analyze",
            "--camera-manifest", str(args.camera_manifest), "--camera-embeddings",
            str(args.camera_embeddings), "--candidate-manifest", str(jpeg_manifest),
            "--candidate-embeddings", str(embeddings), "--output-dir", str(report_dir),
            "--clusters", str(args.clusters), "--desired-count", str(args.expected),
            "--seed", str(args.seed), "--embedding-space-label", "Qwen3-VL-Embedding-2B",
            "--camera-input-format", "JPEG-proxy-q95-512",
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    completion = {
        "status": "complete",
        "records": args.expected,
        "manifest": str(manifest),
        "jpeg_manifest": str(jpeg_manifest),
        "embeddings": str(embeddings),
        "report_dir": str(report_dir),
        "verify_report": str(verify_report),
    }
    (args.audit_root / "post_audit_complete.json").write_text(
        json.dumps(completion, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(completion, indent=2, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

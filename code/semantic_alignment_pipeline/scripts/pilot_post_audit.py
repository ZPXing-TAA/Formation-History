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
    parser = argparse.ArgumentParser(description="Wait for a pilot and run its image-side audit")
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--audit-root", type=Path, required=True)
    parser.add_argument("--camera-manifest", type=Path, required=True)
    parser.add_argument("--camera-embeddings", type=Path, required=True)
    parser.add_argument("--pipeline-root", type=Path, required=True)
    parser.add_argument("--semantic-root", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--gpu-id", default="6")
    parser.add_argument("--expected", type=int, default=1000)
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


def main() -> int:
    args = parse_args()
    while True:
        counts = task_counts(args.ledger)
        print(json.dumps(counts, sort_keys=True), flush=True)
        if counts.get("failed", 0):
            raise RuntimeError(f"pilot has failed tasks: {counts['failed']}")
        if counts.get("completed", 0) == args.expected:
            break
        time.sleep(args.poll_seconds)
    time.sleep(30)

    args.audit_root.mkdir(parents=True, exist_ok=True)
    manifest = args.audit_root / "generated_photographic_images.jsonl"
    embeddings = args.audit_root / "generated_clip_l14.npy"
    report_dir = args.audit_root / "image_alignment_report"
    verify_report = args.audit_root / "artifact_verification.json"

    base_env = os.environ.copy()
    pipeline_env = {**base_env, "PYTHONPATH": str(args.pipeline_root)}
    semantic_env = {**base_env, "PYTHONPATH": str(args.semantic_root)}
    run(
        [
            str(args.python),
            "-m",
            "ai_root_pipeline",
            "--registry",
            str(args.registry),
            "verify",
            "--output-root",
            str(args.output_root),
            "--report",
            str(verify_report),
        ],
        cwd=args.pipeline_root,
        env=pipeline_env,
    )
    run(
        [
            str(args.python),
            "-m",
            "semantic_alignment",
            "build-generated-manifest",
            "--generated-root",
            str(args.output_root),
            "--output",
            str(manifest),
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    records = sum(1 for line in manifest.open("r", encoding="utf-8") if line.strip())
    if records != args.expected:
        raise RuntimeError(f"generated manifest has {records} records, expected {args.expected}")

    gpu_env = {**semantic_env, "CUDA_VISIBLE_DEVICES": str(args.gpu_id)}
    run(
        [
            str(args.python),
            "-m",
            "semantic_alignment",
            "extract-images",
            "--manifest",
            str(manifest),
            "--output",
            str(embeddings),
            "--model-id",
            "openai/clip-vit-large-patch14",
            "--device",
            "cuda:0",
            "--batch-size",
            "16",
            "--workers",
            "8",
        ],
        cwd=args.semantic_root,
        env=gpu_env,
    )
    run(
        [
            str(args.python),
            "-m",
            "semantic_alignment",
            "analyze",
            "--camera-manifest",
            str(args.camera_manifest),
            "--camera-embeddings",
            str(args.camera_embeddings),
            "--candidate-manifest",
            str(manifest),
            "--candidate-embeddings",
            str(embeddings),
            "--output-dir",
            str(report_dir),
            "--clusters",
            "64",
            "--desired-count",
            str(args.expected),
        ],
        cwd=args.semantic_root,
        env=semantic_env,
    )
    completion = {
        "status": "complete",
        "records": records,
        "manifest": str(manifest),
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

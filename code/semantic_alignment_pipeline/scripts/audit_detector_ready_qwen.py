#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Re-embed detector-ready images and audit Qwen semantic alignment"
    )
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--pipeline-root", type=Path, required=True)
    parser.add_argument("--qwen-python", type=Path, required=True)
    parser.add_argument("--qwen-model-path", type=Path, required=True)
    parser.add_argument("--gpu-ids", default="3,6,7")
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-edge", type=int, default=512)
    parser.add_argument("--clusters", type=int, default=64)
    parser.add_argument("--seed", type=int, default=20260720)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def run(command: list[str], *, cwd: Path, env: dict[str, str]) -> None:
    print("+", " ".join(command), flush=True)
    subprocess.run(command, cwd=cwd, env=env, check=True)


def extract_embedding_store(
    *,
    label: str,
    manifest: Path,
    output: Path,
    logs: Path,
    extractor: Path,
    qwen_python: Path,
    model_path: Path,
    pipeline_root: Path,
    gpu_ids: list[str],
    batch_size: int,
    workers: int,
    max_edge: int,
) -> None:
    records = read_jsonl(manifest)
    shard_size = math.ceil(len(records) / len(gpu_ids))
    parts: list[Path] = []
    processes: list[tuple[subprocess.Popen[bytes], Any, Path]] = []
    base_env = {**os.environ, "PYTHONPATH": str(pipeline_root)}
    for shard, gpu_id in enumerate(gpu_ids):
        start = shard * shard_size
        end = min(len(records), start + shard_size)
        if start >= end:
            continue
        part = output.with_name(f"{output.stem}.part{shard}.npy")
        parts.append(part)
        log_path = logs / f"{label}_gpu{gpu_id}.log"
        log_handle = log_path.open("wb")
        command = [
            str(qwen_python),
            str(extractor),
            "extract",
            "--manifest",
            str(manifest),
            "--output",
            str(part),
            "--model-path",
            str(model_path),
            "--start",
            str(start),
            "--end",
            str(end),
            "--batch-size",
            str(batch_size),
            "--workers",
            str(workers),
            "--max-edge",
            str(max_edge),
        ]
        print("+", " ".join(command), flush=True)
        process = subprocess.Popen(
            command,
            cwd=pipeline_root,
            env={**base_env, "CUDA_VISIBLE_DEVICES": gpu_id},
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )
        processes.append((process, log_handle, log_path))
    failures = []
    for process, log_handle, log_path in processes:
        return_code = process.wait()
        log_handle.close()
        if return_code:
            failures.append((return_code, str(log_path)))
    if failures:
        raise RuntimeError(f"Qwen embedding shards failed: {failures}")
    if not output.is_file():
        run(
            [
                str(qwen_python),
                str(extractor),
                "merge",
                "--manifest",
                str(manifest),
                "--output",
                str(output),
                "--parts",
                *(str(part) for part in parts),
            ],
            cwd=pipeline_root,
            env=base_env,
        )


def classification_metrics(
    train_values: np.ndarray,
    train_labels: np.ndarray,
    test_values: np.ndarray,
    test_labels: np.ndarray,
    seed: int,
) -> dict[str, Any]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score

    model = LogisticRegression(
        class_weight="balanced",
        max_iter=3000,
        random_state=seed,
        solver="liblinear",
    )
    model.fit(train_values, train_labels)
    predicted = model.predict(test_values)
    probability = model.predict_proba(test_values)[:, 1]
    return {
        "train_records": int(len(train_labels)),
        "test_records": int(len(test_labels)),
        "accuracy": float(accuracy_score(test_labels, predicted)),
        "balanced_accuracy": float(balanced_accuracy_score(test_labels, predicted)),
        "roc_auc": float(roc_auc_score(test_labels, probability)),
    }


def qwen_probe(
    dataset_root: Path,
    real_embeddings_path: Path,
    t2i_embeddings_path: Path,
    seed: int,
) -> dict[str, Any]:
    real_manifest = read_jsonl(dataset_root / "manifests/qwen/real.jsonl")
    t2i_manifest = read_jsonl(dataset_root / "manifests/qwen/text_to_image.jsonl")
    real_embeddings = np.asarray(np.load(real_embeddings_path, mmap_mode="r"), dtype=np.float32)
    t2i_embeddings = np.asarray(np.load(t2i_embeddings_path, mmap_mode="r"), dtype=np.float32)
    if len(real_manifest) != len(real_embeddings) or len(t2i_manifest) != len(t2i_embeddings):
        raise ValueError("Qwen manifest and embedding counts differ")
    embedding_by_id = {
        record["image_id"]: real_embeddings[index]
        for index, record in enumerate(real_manifest)
    }
    embedding_by_id.update(
        {
            record["image_id"]: t2i_embeddings[index]
            for index, record in enumerate(t2i_manifest)
        }
    )
    internal = read_jsonl(dataset_root / "manifests/internal_lineage.jsonl")
    diagnostic_manifest = read_jsonl(
        dataset_root / "manifests/semantic_matched_diagnostic_subset.jsonl"
    )
    internal_by_id = {record["sample_id"]: record for record in internal}

    def run_subset(diagnostic_only: bool) -> dict[str, Any]:
        selected = (
            internal
            if not diagnostic_only
            else [
                {**internal_by_id[record["sample_id"]], "split": record["split"]}
                for record in diagnostic_manifest
            ]
        )
        train = [record for record in selected if record["split"] == "train"]
        test = [record for record in selected if record["split"] == "controlled_test"]
        return classification_metrics(
            np.asarray([embedding_by_id[record["sample_id"]] for record in train]),
            np.asarray([record["history_label"] == "text_to_image" for record in train]),
            np.asarray([embedding_by_id[record["sample_id"]] for record in test]),
            np.asarray([record["history_label"] == "text_to_image" for record in test]),
            seed,
        )

    return {
        "full_pool": run_subset(False),
        "semantic_matched_diagnostic_subset": run_subset(True),
        "interpretation": (
            "This is a visual separability diagnostic, not a hard shortcut failure: Qwen embeddings "
            "contain both semantic content and potentially legitimate provenance evidence."
        ),
    }


def main() -> int:
    args = parse_args()
    gpu_ids = [value.strip() for value in args.gpu_ids.split(",") if value.strip()]
    if not gpu_ids:
        raise ValueError("at least one GPU ID is required")
    audit_root = args.dataset_root / "audits" / "qwen_detector_ready"
    logs = audit_root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    extractor = args.pipeline_root / "scripts" / "extract_qwen3_vl_embeddings.py"
    real_manifest = args.dataset_root / "manifests" / "qwen" / "real.jsonl"
    t2i_manifest = args.dataset_root / "manifests" / "qwen" / "text_to_image.jsonl"
    real_embeddings = audit_root / "real_qwen3vl_2b.npy"
    t2i_embeddings = audit_root / "text_to_image_qwen3vl_2b.npy"
    for label, manifest, output in (
        ("real", real_manifest, real_embeddings),
        ("text_to_image", t2i_manifest, t2i_embeddings),
    ):
        extract_embedding_store(
            label=label,
            manifest=manifest,
            output=output,
            logs=logs,
            extractor=extractor,
            qwen_python=args.qwen_python,
            model_path=args.qwen_model_path,
            pipeline_root=args.pipeline_root,
            gpu_ids=gpu_ids,
            batch_size=args.batch_size,
            workers=args.workers,
            max_edge=args.max_edge,
        )

    alignment_root = audit_root / "semantic_alignment"
    env = {**os.environ, "PYTHONPATH": str(args.pipeline_root)}
    run(
        [
            sys.executable,
            "-m",
            "semantic_alignment",
            "analyze",
            "--camera-manifest",
            str(real_manifest),
            "--camera-embeddings",
            str(real_embeddings),
            "--candidate-manifest",
            str(t2i_manifest),
            "--candidate-embeddings",
            str(t2i_embeddings),
            "--output-dir",
            str(alignment_root),
            "--clusters",
            str(args.clusters),
            "--desired-count",
            str(len(read_jsonl(t2i_manifest))),
            "--seed",
            str(args.seed),
            "--embedding-space-label",
            "Qwen3-VL-Embedding-2B detector-ready",
            "--camera-input-format",
            "JPEG-q95-1024x768-4:4:4",
        ],
        cwd=args.pipeline_root,
        env=env,
    )
    alignment = json.loads((alignment_root / "alignment_report.json").read_text(encoding="utf-8"))
    probe = qwen_probe(args.dataset_root, real_embeddings, t2i_embeddings, args.seed)
    report = {
        "schema_version": "detector_ready_qwen_audit_v1",
        "status": "complete",
        "model": "Qwen3-VL-Embedding-2B",
        "dataset_root": str(args.dataset_root),
        "real_records": len(read_jsonl(real_manifest)),
        "text_to_image_records": len(read_jsonl(t2i_manifest)),
        "alignment": alignment,
        "linear_probe": probe,
    }
    report_path = audit_root / "qwen_audit.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    diagnostic_probe = probe["semantic_matched_diagnostic_subset"]
    markdown = f"""# Detector-ready Qwen audit

- Model: `Qwen3-VL-Embedding-2B`
- Real records: {report['real_records']}
- Text-to-image records: {report['text_to_image_records']}
- Semantic clusters: {alignment['clusters']}
- Jensen-Shannon divergence: {alignment['jensen_shannon_divergence_normalized']:.6f}
- Total variation distance: {alignment['total_variation_distance']:.6f}
- Target mass covered: {alignment['target_mass_covered']:.6f}
- Semantic-matched diagnostic probe balanced accuracy: {diagnostic_probe['balanced_accuracy']:.6f}
- Semantic-matched diagnostic probe ROC AUC: {diagnostic_probe['roc_auc']:.6f}

The linear probe is diagnostic rather than a hard shortcut gate. It sees normalized image
content and style through Qwen, so predictability may include intended provenance evidence.
"""
    (audit_root / "qwen_audit.md").write_text(markdown, encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

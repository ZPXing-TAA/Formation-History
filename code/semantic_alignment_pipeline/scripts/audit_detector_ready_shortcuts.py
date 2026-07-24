#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image


RELEASE_FIELDS = {
    "schema_version",
    "sample_id",
    "image_relpath",
    "target_label",
    "split",
    "sample_weight",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Audit detector-ready shortcut channels")
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-md", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--seed", type=int, default=20260720)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def classification_metrics(
    train_features: Any,
    train_labels: np.ndarray,
    test_features: Any,
    test_labels: np.ndarray,
    *,
    scale: bool,
    seed: int,
) -> dict[str, float]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, balanced_accuracy_score, roc_auc_score
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    classifier = LogisticRegression(
        class_weight="balanced",
        max_iter=2000,
        random_state=seed,
        solver="liblinear",
    )
    model = make_pipeline(StandardScaler(), classifier) if scale else classifier
    model.fit(train_features, train_labels)
    predicted = model.predict(test_features)
    probability = model.predict_proba(test_features)[:, 1]
    return {
        "accuracy": float(accuracy_score(test_labels, predicted)),
        "balanced_accuracy": float(balanced_accuracy_score(test_labels, predicted)),
        "roc_auc": float(roc_auc_score(test_labels, probability)),
    }


def filename_probe(records: list[dict[str, Any]], seed: int) -> dict[str, Any]:
    from sklearn.feature_extraction.text import TfidfVectorizer

    train = [record for record in records if record["split"] == "train"]
    test = [record for record in records if record["split"] == "controlled_test"]
    vectorizer = TfidfVectorizer(analyzer="char", ngram_range=(2, 4), lowercase=False)
    train_values = vectorizer.fit_transform(record["sample_id"] for record in train)
    test_values = vectorizer.transform(record["sample_id"] for record in test)
    metrics = classification_metrics(
        train_values,
        np.asarray([record["target_label"] == "text_to_image" for record in train]),
        test_values,
        np.asarray([record["target_label"] == "text_to_image" for record in test]),
        scale=False,
        seed=seed,
    )
    metrics.update(
        {
            "train_records": len(train),
            "test_records": len(test),
            "indicator": "low"
            if metrics["balanced_accuracy"] <= 0.55 and metrics["roc_auc"] <= 0.58
            else "elevated",
            "hard_gate": False,
        }
    )
    return metrics


def cluster_probe(
    records: list[dict[str, Any]], seed: int, allowed_ids: set[str] | None = None
) -> dict[str, Any]:
    from sklearn.preprocessing import OneHotEncoder

    if allowed_ids is not None:
        records = [record for record in records if record["sample_id"] in allowed_ids]
    cluster_field = (
        "detector_qwen_cluster_id"
        if records and "detector_qwen_cluster_id" in records[0]
        else "semantic_cluster_id"
    )
    train = [record for record in records if record["split"] == "train"]
    test = [record for record in records if record["split"] == "controlled_test"]
    encoder = OneHotEncoder(handle_unknown="ignore")
    train_values = encoder.fit_transform([[record[cluster_field]] for record in train])
    test_values = encoder.transform([[record[cluster_field]] for record in test])
    metrics = classification_metrics(
        train_values,
        np.asarray([record["history_label"] == "text_to_image" for record in train]),
        test_values,
        np.asarray([record["history_label"] == "text_to_image" for record in test]),
        scale=False,
        seed=seed,
    )
    metrics.update(
        {
            "train_records": len(train),
            "test_records": len(test),
            "cluster_field": cluster_field,
            "indicator": "low"
            if metrics["balanced_accuracy"] <= 0.55 and metrics["roc_auc"] <= 0.58
            else "elevated",
            "hard_gate": False,
        }
    )
    return metrics


def _visual_features(job: tuple[str, str, str, int]) -> tuple[str, str, str, list[float]]:
    sample_id, path_text, label, cluster = job
    with Image.open(path_text) as image:
        image = image.convert("RGB").resize((128, 96), Image.Resampling.BILINEAR)
        values = np.asarray(image, dtype=np.float32) / 255.0
    means = values.mean(axis=(0, 1))
    standard_deviations = values.std(axis=(0, 1))
    maximum = values.max(axis=2)
    minimum = values.min(axis=2)
    saturation = (maximum - minimum) / np.maximum(maximum, 1e-6)
    luminance = values @ np.asarray([0.2126, 0.7152, 0.0722], dtype=np.float32)
    horizontal = np.abs(np.diff(luminance, axis=1)).reshape(-1)
    vertical = np.abs(np.diff(luminance, axis=0)).reshape(-1)
    edges = np.concatenate([horizontal, vertical])
    features = np.concatenate(
        [
            means,
            standard_deviations,
            np.asarray(
                [
                    luminance.mean(),
                    luminance.std(),
                    saturation.mean(),
                    saturation.std(),
                    edges.mean(),
                    edges.std(),
                ],
                dtype=np.float32,
            ),
        ]
    )
    return sample_id, label, str(cluster), [float(value) for value in features]


def visual_probe(
    dataset_root: Path,
    diagnostic_release: list[dict[str, Any]],
    internal_by_id: dict[str, dict[str, Any]],
    workers: int,
    seed: int,
) -> dict[str, Any]:
    jobs = []
    for release in diagnostic_release:
        internal = internal_by_id[release["sample_id"]]
        jobs.append(
            (
                release["sample_id"],
                str(dataset_root / release["image_relpath"]),
                release["target_label"],
                int(
                    internal.get(
                        "detector_qwen_cluster_id", internal["semantic_cluster_id"]
                    )
                ),
            )
        )
    extracted = []
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for completed, row in enumerate(executor.map(_visual_features, jobs), start=1):
            extracted.append(row)
            if completed == len(jobs) or completed % 500 == 0:
                print(json.dumps({"visual_features": completed, "total": len(jobs)}), flush=True)
    split_by_id = {
        record["sample_id"]: record["split"] for record in diagnostic_release
    }
    train = [row for row in extracted if split_by_id[row[0]] == "train"]
    test = [row for row in extracted if split_by_id[row[0]] == "controlled_test"]
    metrics = classification_metrics(
        np.asarray([row[3] for row in train], dtype=np.float32),
        np.asarray([row[1] == "text_to_image" for row in train]),
        np.asarray([row[3] for row in test], dtype=np.float32),
        np.asarray([row[1] == "text_to_image" for row in test]),
        scale=True,
        seed=seed,
    )
    metrics.update(
        {
            "feature_count": len(extracted[0][3]),
            "features": [
                "rgb_mean_std",
                "luminance_mean_std",
                "saturation_mean_std",
                "gradient_mean_std",
            ],
            "train_records": len(train),
            "test_records": len(test),
            "indicator": "low" if metrics["balanced_accuracy"] <= 0.65 else "elevated",
            "hard_gate": False,
            "interpretation": "This probe mixes simple photographic style and low-level statistics; it is a risk diagnostic, not a hard provenance-quality score.",
        }
    )
    return metrics


def main() -> int:
    args = parse_args()
    if args.workers < 1:
        raise ValueError("workers must be positive")
    release_path = args.dataset_root / "manifests" / "detector_samples.jsonl"
    internal_path = args.dataset_root / "manifests" / "internal_lineage.jsonl"
    diagnostic_path = (
        args.dataset_root / "manifests" / "semantic_matched_diagnostic_subset.jsonl"
    )
    export_report = json.loads((args.dataset_root / "export_report.json").read_text())
    release = read_jsonl(release_path)
    internal = read_jsonl(internal_path)
    diagnostic = read_jsonl(diagnostic_path)
    internal_by_id = {record["sample_id"]: record for record in internal}
    release_by_id = {record["sample_id"]: record for record in release}
    errors: list[str] = []
    warnings: list[str] = []
    if len(release) != len(internal) or set(release_by_id) != set(internal_by_id):
        errors.append("release and internal manifests do not contain identical samples")
    release_fields_valid = all(set(record) == RELEASE_FIELDS for record in release)
    if not release_fields_valid:
        errors.append("release manifest exposes fields outside the minimal allowlist")
    opaque_pattern = re.compile(r"^[0-9a-f]{32}$")
    opaque_paths_valid = True
    for record in release:
        if not opaque_pattern.fullmatch(record["sample_id"]):
            opaque_paths_valid = False
            errors.append(f"non-opaque sample id: {record['sample_id']}")
        expected_path = f"images/{record['sample_id']}.jpg"
        if record["image_relpath"] != expected_path:
            opaque_paths_valid = False
            errors.append(f"non-canonical image path: {record['image_relpath']}")
        if not (args.dataset_root / record["image_relpath"]).is_file():
            opaque_paths_valid = False
            errors.append(f"missing detector image: {record['image_relpath']}")

    expected_spec = export_report["output_spec"]
    quantization_hashes = Counter()
    output_hashes = Counter()
    pixel_hashes = Counter()
    metadata_violations = 0
    technical_signatures = Counter()
    for record in internal:
        technical = record["technical"]
        quantization_hashes[technical["jpeg_quantization_hash"]] += 1
        output_hashes[technical["output_sha256"]] += 1
        pixel_hashes[technical["decoded_pixel_sha256"]] += 1
        signature = (
            technical["format"],
            technical["width"],
            technical["height"],
            technical["jpeg_sampling"],
            technical["jpeg_quantization_hash"],
            technical["exif_field_count"],
            technical["embedded_icc_profile"],
            technical["embedded_xmp"],
        )
        technical_signatures[signature] += 1
        if (
            technical["format"] != expected_spec["format"]
            or technical["width"] != expected_spec["width"]
            or technical["height"] != expected_spec["height"]
            or technical["jpeg_sampling"] != 0
            or technical["exif_field_count"]
            or technical["embedded_icc_profile"]
            or technical["embedded_xmp"]
        ):
            metadata_violations += 1
    duplicate_file_groups = sum(count > 1 for count in output_hashes.values())
    duplicate_pixel_groups = sum(count > 1 for count in pixel_hashes.values())
    if len(technical_signatures) != 1:
        errors.append(f"detector technical signatures are not constant: {len(technical_signatures)}")
    if len(quantization_hashes) != 1:
        errors.append(f"JPEG quantization signatures are not constant: {len(quantization_hashes)}")
    if metadata_violations:
        errors.append(f"metadata/format violations: {metadata_violations}")
    if duplicate_file_groups or duplicate_pixel_groups:
        errors.append(
            f"duplicate detector images: files={duplicate_file_groups}, pixels={duplicate_pixel_groups}"
        )

    lineage_splits: dict[str, set[str]] = defaultdict(set)
    split_group_splits: dict[str, set[str]] = defaultdict(set)
    prompt_splits: dict[str, set[str]] = defaultdict(set)
    perceptual_splits: dict[tuple[str, str], set[str]] = defaultdict(set)
    for record in internal:
        lineage_splits[record["lineage_group_id"]].add(record["split"])
        split_group_splits[record["split_group_id"]].add(record["split"])
        if record.get("prompt_group_id"):
            prompt_splits[record["prompt_group_id"]].add(record["split"])
        perceptual_splits[
            (record["technical"]["average_hash_64"], record["technical"]["difference_hash_64"])
        ].add(record["split"])
    lineage_crossings = sum(len(splits) > 1 for splits in lineage_splits.values())
    split_group_crossings = sum(len(splits) > 1 for splits in split_group_splits.values())
    prompt_crossings = sum(len(splits) > 1 for splits in prompt_splits.values())
    perceptual_crossings = sum(len(splits) > 1 for splits in perceptual_splits.values())
    if lineage_crossings or split_group_crossings or prompt_crossings or perceptual_crossings:
        errors.append(
            "split leakage detected: "
            f"lineage={lineage_crossings}, split_group={split_group_crossings}, "
            f"prompt={prompt_crossings}, perceptual={perceptual_crossings}"
        )

    diagnostic_counts = Counter(record["target_label"] for record in diagnostic)
    if len(diagnostic_counts) != 2 or len(set(diagnostic_counts.values())) != 1:
        errors.append(
            "semantic diagnostic manifest is not class-balanced: "
            f"{dict(diagnostic_counts)}"
        )
    for record in diagnostic:
        if record["sample_id"] not in release_by_id:
            errors.append(
                f"semantic diagnostic manifest contains unknown sample {record['sample_id']}"
            )
    diagnostic_internal = [
        {**internal_by_id[record["sample_id"]], "split": record["split"]}
        for record in diagnostic
        if record["sample_id"] in internal_by_id
    ]
    diagnostic_cells: dict[tuple[str, int], Counter[str]] = defaultdict(Counter)
    for record in diagnostic:
        internal_record = internal_by_id.get(record["sample_id"])
        if internal_record is None:
            continue
        cluster = internal_record.get(
            "detector_qwen_cluster_id", internal_record["semantic_cluster_id"]
        )
        diagnostic_cells[(record["split"], int(cluster))][record["target_label"]] += 1
    diagnostic_cell_mismatches = {
        f"{split}:{cluster}": dict(counts)
        for (split, cluster), counts in diagnostic_cells.items()
        if counts.get("real", 0) != counts.get("text_to_image", 0)
    }
    if diagnostic_cell_mismatches:
        errors.append(
            "semantic diagnostic split/cluster cells are not class-matched: "
            f"{len(diagnostic_cell_mismatches)}"
        )

    print("running filename probe", flush=True)
    path_result = filename_probe(release, args.seed)
    print("running cluster-only probe", flush=True)
    cluster_result = cluster_probe(internal, args.seed)
    print("running semantic-matched diagnostic cluster-only probe", flush=True)
    diagnostic_cluster_result = cluster_probe(diagnostic_internal, args.seed)
    print("running low-complexity visual probe", flush=True)
    visual_result = visual_probe(
        args.dataset_root, diagnostic, internal_by_id, args.workers, args.seed
    )
    for name, result in (
        ("filename/path-only", path_result),
        ("full-pool semantic cluster-only", cluster_result),
        ("diagnostic-subset semantic cluster-only", diagnostic_cluster_result),
        ("low-complexity visual", visual_result),
    ):
        if result["indicator"] == "elevated":
            warnings.append(f"{name} probe is elevated; diagnostic only")

    split_counts = {
        split: dict(sorted(Counter(record["target_label"] for record in release if record["split"] == split).items()))
        for split in ("train", "validation", "controlled_test")
    }
    report = {
        "schema_version": "detector_ready_shortcut_audit_v2",
        "status": "fail_integrity" if errors else "complete_with_diagnostics",
        "dataset_root": str(args.dataset_root),
        "records": len(release),
        "counts_by_label": dict(sorted(Counter(record["target_label"] for record in release).items())),
        "split_counts_by_label": split_counts,
        "semantic_matched_diagnostic_counts": dict(sorted(diagnostic_counts.items())),
        "semantic_matched_diagnostic_cell_mismatches": diagnostic_cell_mismatches,
        "hard_errors": errors,
        "warnings": warnings,
        "detector_facing_controls": {
            "minimal_release_manifest_fields": release_fields_valid,
            "opaque_single_directory_paths": opaque_paths_valid,
            "constant_technical_signature_count": len(technical_signatures),
            "constant_jpeg_quantization_signature_count": len(quantization_hashes),
            "metadata_violations": metadata_violations,
            "duplicate_file_groups": duplicate_file_groups,
            "duplicate_pixel_groups": duplicate_pixel_groups,
        },
        "split_leakage": {
            "lineage_groups_crossing_splits": lineage_crossings,
            "merged_split_groups_crossing_splits": split_group_crossings,
            "prompt_groups_crossing_splits": prompt_crossings,
            "identical_perceptual_hash_groups_crossing_splits": perceptual_crossings,
        },
        "probes": {
            "filename_char_ngram": path_result,
            "technical_metadata_format_resolution": {
                "status": "pass" if len(technical_signatures) == 1 and not metadata_violations else "fail",
                "unique_detector_facing_signatures": len(technical_signatures),
                "expected_balanced_accuracy": 0.5,
                "note": "All detector-visible format, dimensions, JPEG tables, and metadata-presence features are constant.",
            },
            "semantic_cluster_only_full_unweighted": cluster_result,
            "semantic_cluster_only_semantic_matched_diagnostic": diagnostic_cluster_result,
            "low_complexity_visual": visual_result,
        },
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    markdown = f"""# RAISE + T2I detector-ready shortcut audit

- Status: `{report['status']}`
- Records: {len(release)}
- Real: {report['counts_by_label'].get('real', 0)}
- Text-to-image: {report['counts_by_label'].get('text_to_image', 0)}
- Semantic-matched diagnostic subset: {sum(diagnostic_counts.values())} ({dict(diagnostic_counts)})
- Hard errors: {len(errors)}
- Warnings: {len(warnings)}

## Hard controls

- Detector technical signatures: {len(technical_signatures)}
- JPEG quantization signatures: {len(quantization_hashes)}
- Metadata violations: {metadata_violations}
- Lineage groups crossing splits: {lineage_crossings}
- Prompt groups crossing splits: {prompt_crossings}
- Perceptual-hash groups crossing splits: {perceptual_crossings}

## Probes

| Probe | Balanced accuracy | ROC AUC | Status |
|---|---:|---:|---|
| Filename char n-gram | {path_result['balanced_accuracy']:.4f} | {path_result['roc_auc']:.4f} | {path_result['indicator']} |
| Semantic cluster only (full, unweighted) | {cluster_result['balanced_accuracy']:.4f} | {cluster_result['roc_auc']:.4f} | {cluster_result['indicator']} |
| Semantic cluster only (matched diagnostic) | {diagnostic_cluster_result['balanced_accuracy']:.4f} | {diagnostic_cluster_result['roc_auc']:.4f} | {diagnostic_cluster_result['indicator']} |
| Low-complexity visual | {visual_result['balanced_accuracy']:.4f} | {visual_result['roc_auc']:.4f} | {visual_result['indicator']} |

All learned probes in this table are diagnostic indicators, not pass/fail gates. They can reveal
content, style, path, or low-level differences, but elevated separability does not by itself make
formation-history data invalid. Structural file, duplicate, metadata, and split-leakage checks
remain hard integrity controls. Qwen detector-ready embedding results are reported separately.
"""
    args.output_md.write_text(markdown, encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())

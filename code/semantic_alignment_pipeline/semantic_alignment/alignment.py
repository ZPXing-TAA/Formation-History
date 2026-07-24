from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

import numpy as np

from .io import read_jsonl, write_json, write_jsonl


def _normalize(values: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(values, axis=1, keepdims=True)
    return values / np.maximum(norms, 1e-12)


def _assign(values: np.ndarray, centers: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    similarities = values @ centers.T
    labels = np.argmax(similarities, axis=1)
    scores = similarities[np.arange(len(values)), labels]
    return labels.astype(np.int32), scores.astype(np.float32)


def _distribution(counts: np.ndarray) -> np.ndarray:
    total = float(counts.sum())
    return counts.astype(np.float64) / total if total else np.zeros_like(counts, dtype=np.float64)


def _js_divergence(left: np.ndarray, right: np.ndarray) -> float | None:
    if not left.sum() or not right.sum():
        return None
    midpoint = (left + right) / 2.0

    def kl(first: np.ndarray, second: np.ndarray) -> float:
        mask = first > 0
        return float(np.sum(first[mask] * np.log(first[mask] / second[mask])))

    return (kl(left, midpoint) + kl(right, midpoint)) / (2.0 * math.log(2.0))


def _largest_remainder(probabilities: np.ndarray, total: int) -> np.ndarray:
    raw = probabilities * total
    result = np.floor(raw).astype(np.int64)
    remainder = total - int(result.sum())
    if remainder:
        order = np.argsort(-(raw - result), kind="stable")
        result[order[:remainder]] += 1
    return result


def _round_robin_select(
    indices: list[int],
    records: list[dict[str, Any]],
    scores: np.ndarray,
    count: int,
) -> list[int]:
    groups: dict[str, deque[int]] = {}
    grouped: dict[str, list[int]] = defaultdict(list)
    for index in indices:
        grouped[str(records[index].get("generator_id") or "ungrouped")].append(index)
    for group, members in grouped.items():
        members.sort(key=lambda item: (-float(scores[item]), records[item]["image_id"]))
        groups[group] = deque(members)
    selected: list[int] = []
    names = sorted(groups)
    while len(selected) < count and names:
        next_names: list[str] = []
        for name in names:
            if groups[name] and len(selected) < count:
                selected.append(groups[name].popleft())
            if groups[name]:
                next_names.append(name)
        names = next_names
    return selected


def _tag_summary(records: list[dict[str, Any]], labels: np.ndarray, cluster: int) -> dict[str, int]:
    counts: Counter[str] = Counter()
    for index in np.flatnonzero(labels == cluster):
        counts.update(records[int(index)].get("native_tags") or [])
    return dict(sorted(counts.items()))


def analyze_alignment(
    camera_manifest_path: Path,
    camera_embeddings_path: Path,
    output_dir: Path,
    *,
    candidate_manifest_path: Path | None = None,
    candidate_embeddings_path: Path | None = None,
    clusters: int = 64,
    desired_count: int = 1500,
    representative_count: int = 3,
    seed: int = 20260719,
    max_weight: float = 10.0,
    embedding_space_label: str = "CLIP",
    camera_input_format: str = "TIFF",
) -> dict[str, Any]:
    try:
        from sklearn.cluster import MiniBatchKMeans
    except ImportError as exc:
        raise RuntimeError("analyze requires scikit-learn") from exc

    all_camera_records = read_jsonl(camera_manifest_path)
    camera = np.load(camera_embeddings_path, mmap_mode="r")
    if len(all_camera_records) != len(camera):
        raise ValueError("camera manifest and embedding counts differ")
    if not all_camera_records:
        raise ValueError("camera manifest is empty")
    raw_camera_values = np.asarray(camera, dtype=np.float32)
    camera_valid = np.isfinite(raw_camera_values).all(axis=1)
    camera_valid &= np.linalg.norm(np.nan_to_num(raw_camera_values), axis=1) > 1e-8
    camera_records = [record for index, record in enumerate(all_camera_records) if camera_valid[index]]
    camera_values = _normalize(raw_camera_values[camera_valid])
    if not camera_records:
        raise ValueError("no valid camera embeddings remain after decode errors")
    cluster_count = min(clusters, len(camera_records))
    model = MiniBatchKMeans(
        n_clusters=cluster_count,
        random_state=seed,
        batch_size=min(1024, len(camera_records)),
        n_init=10,
        max_iter=200,
    )
    model.fit(camera_values)
    centers = _normalize(model.cluster_centers_.astype(np.float32))
    camera_labels, camera_scores = _assign(camera_values, centers)
    camera_counts = np.bincount(camera_labels, minlength=cluster_count)
    target = _distribution(camera_counts)

    candidate_records: list[dict[str, Any]] = []
    candidate_values = np.empty((0, camera_values.shape[1]), dtype=np.float32)
    if candidate_manifest_path or candidate_embeddings_path:
        if not candidate_manifest_path or not candidate_embeddings_path:
            raise ValueError("candidate manifest and embeddings must be supplied together")
        all_candidate_records = read_jsonl(candidate_manifest_path)
        candidate = np.load(candidate_embeddings_path, mmap_mode="r")
        if len(all_candidate_records) != len(candidate):
            raise ValueError("candidate manifest and embedding counts differ")
        raw_candidate_values = np.asarray(candidate, dtype=np.float32)
        candidate_valid = np.isfinite(raw_candidate_values).all(axis=1)
        candidate_valid &= np.linalg.norm(np.nan_to_num(raw_candidate_values), axis=1) > 1e-8
        candidate_records = [
            record for index, record in enumerate(all_candidate_records) if candidate_valid[index]
        ]
        candidate_values = _normalize(raw_candidate_values[candidate_valid])

    if len(candidate_records):
        candidate_labels, candidate_scores = _assign(candidate_values, centers)
        candidate_counts = np.bincount(candidate_labels, minlength=cluster_count)
    else:
        candidate_labels = np.empty(0, dtype=np.int32)
        candidate_scores = np.empty(0, dtype=np.float32)
        candidate_counts = np.zeros(cluster_count, dtype=np.int64)
    observed = _distribution(candidate_counts)
    requested_desired_count = desired_count
    desired_count = min(desired_count, len(camera_records))
    quota = _largest_remainder(target, desired_count)

    output_dir.mkdir(parents=True, exist_ok=True)
    np.save(output_dir / "raise_cluster_centers.npy", centers)
    write_jsonl(
        output_dir / "camera_assignments.jsonl",
        (
            {
                "image_id": record["image_id"],
                "image_path": record["image_path"],
                "cluster_id": int(camera_labels[index]),
                "cluster_similarity": float(camera_scores[index]),
                "native_tags": record.get("native_tags") or [],
            }
            for index, record in enumerate(camera_records)
        ),
    )

    weights = np.empty(0, dtype=np.float64)
    if len(candidate_records):
        alpha = 0.5
        smoothed_target = (camera_counts + alpha) / (camera_counts.sum() + alpha * cluster_count)
        smoothed_observed = (candidate_counts + alpha) / (candidate_counts.sum() + alpha * cluster_count)
        cluster_weights = np.minimum(smoothed_target / smoothed_observed, max_weight)
        weights = cluster_weights[candidate_labels]
        weights /= max(float(weights.mean()), 1e-12)
        write_jsonl(
            output_dir / "candidate_weights.jsonl",
            (
                {
                    "image_id": record["image_id"],
                    "cluster_id": int(candidate_labels[index]),
                    "cluster_similarity": float(candidate_scores[index]),
                    "semantic_weight": float(weights[index]),
                    "generator_id": record.get("generator_id"),
                    "prompt_family": record.get("prompt_family"),
                }
                for index, record in enumerate(candidate_records)
            ),
        )

    selected_indices: list[int] = []
    selected_by_cluster = np.zeros(cluster_count, dtype=np.int64)
    for cluster in range(cluster_count):
        members = [int(value) for value in np.flatnonzero(candidate_labels == cluster)]
        chosen = _round_robin_select(
            members, candidate_records, candidate_scores, min(int(quota[cluster]), len(members))
        )
        selected_indices.extend(chosen)
        selected_by_cluster[cluster] = len(chosen)
    selected_indices.sort(key=lambda index: candidate_records[index]["image_id"])
    selected_set = set(selected_indices)
    write_jsonl(
        output_dir / "selected_candidates.jsonl",
        (
            {
                **candidate_records[index],
                "cluster_id": int(candidate_labels[index]),
                "cluster_similarity": float(candidate_scores[index]),
                "selection_target_count": int(quota[candidate_labels[index]]),
            }
            for index in selected_indices
        ),
    )

    cluster_rows: list[dict[str, Any]] = []
    anchor_records: list[dict[str, Any]] = []
    for cluster in range(cluster_count):
        members = np.flatnonzero(camera_labels == cluster)
        ordered = sorted(
            (int(index) for index in members),
            key=lambda index: (-float(camera_scores[index]), camera_records[index]["image_id"]),
        )
        representatives = ordered[:representative_count]
        tags = _tag_summary(camera_records, camera_labels, cluster)
        row = {
            "cluster_id": cluster,
            "raise_count": int(camera_counts[cluster]),
            "raise_share": float(target[cluster]),
            "candidate_count": int(candidate_counts[cluster]),
            "candidate_share": float(observed[cluster]),
            "desired_count": int(quota[cluster]),
            "selected_count": int(selected_by_cluster[cluster]),
            "shortfall": int(quota[cluster] - selected_by_cluster[cluster]),
            "native_tag_counts": tags,
            "representative_image_ids": [camera_records[index]["image_id"] for index in representatives],
            "representative_image_paths": [camera_records[index]["image_path"] for index in representatives],
        }
        cluster_rows.append(row)
        anchor_records.append(
            {
                "cluster_id": cluster,
                "target_share": float(target[cluster]),
                "desired_generated_count": int(quota[cluster]),
                "native_tag_counts": tags,
                "representatives": [
                    {
                        "image_id": camera_records[index]["image_id"],
                        "image_path": camera_records[index]["image_path"],
                        "native_tags": camera_records[index].get("native_tags") or [],
                        "cluster_similarity": float(camera_scores[index]),
                    }
                    for index in representatives
                ],
            }
        )
    write_jsonl(output_dir / "raise_anchor_manifest.jsonl", anchor_records)
    with (output_dir / "cluster_summary.csv").open("w", encoding="utf-8", newline="") as handle:
        fieldnames = [
            "cluster_id", "raise_count", "raise_share", "candidate_count", "candidate_share",
            "desired_count", "selected_count", "shortfall", "native_tag_counts",
            "representative_image_ids", "representative_image_paths",
        ]
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in cluster_rows:
            writer.writerow({key: row[key] for key in fieldnames})

    generator_rows: list[dict[str, Any]] = []
    selected_counts_by_generator: dict[str, int] = {}
    if candidate_records:
        generators = sorted({str(record.get("generator_id") or "ungrouped") for record in candidate_records})
        with (output_dir / "generator_summary.csv").open("w", encoding="utf-8", newline="") as handle:
            fields = [
                "generator_id", "available_count", "selected_count", "available_js_divergence",
                "selected_js_divergence", "available_target_mass_covered", "selected_target_mass_covered",
            ]
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            for generator in generators:
                available_indices = [
                    index for index, record in enumerate(candidate_records)
                    if str(record.get("generator_id") or "ungrouped") == generator
                ]
                chosen_indices = [index for index in available_indices if index in selected_set]
                available_counts = np.bincount(candidate_labels[available_indices], minlength=cluster_count)
                chosen_counts = np.bincount(candidate_labels[chosen_indices], minlength=cluster_count)
                available_distribution = _distribution(available_counts)
                chosen_distribution = _distribution(chosen_counts)
                row = {
                    "generator_id": generator,
                    "available_count": len(available_indices),
                    "selected_count": len(chosen_indices),
                    "available_js_divergence": _js_divergence(target, available_distribution),
                    "selected_js_divergence": _js_divergence(target, chosen_distribution),
                    "available_target_mass_covered": float(target[available_counts > 0].sum()),
                    "selected_target_mass_covered": float(target[chosen_counts > 0].sum()),
                }
                generator_rows.append(row)
                selected_counts_by_generator[generator] = len(chosen_indices)
                writer.writerow(row)

    js = _js_divergence(target, observed)
    total_variation = float(0.5 * np.abs(target - observed).sum()) if observed.sum() else None
    covered_mass = float(target[candidate_counts > 0].sum()) if observed.sum() else 0.0
    candidate_modality = (
        candidate_records[0].get("candidate_modality") if candidate_records else "none"
    )
    record_type = candidate_records[0].get("record_type") if candidate_records else "none"
    status = "complete" if candidate_records else "awaiting_candidates"
    report = {
        "schema_version": "raise_semantic_alignment_report_v1",
        "status": status,
        "reference_dataset": "RAISE",
        "camera_input": camera_input_format,
        "raw_input_used": False,
        "embedding_space": embedding_space_label,
        "camera_count": len(camera_records),
        "camera_manifest_count": len(all_camera_records),
        "camera_embedding_error_count": len(all_camera_records) - len(camera_records),
        "candidate_count": len(candidate_records),
        "candidate_record_type": record_type,
        "candidate_modality": candidate_modality,
        "alignment_evidence_level": "planning_proxy" if candidate_modality == "text" else "observed_image",
        "clusters": cluster_count,
        "requested_desired_count": requested_desired_count,
        "desired_count": desired_count,
        "selected_count": len(selected_indices),
        "selection_shortfall": desired_count - len(selected_indices),
        "selected_counts_by_generator": selected_counts_by_generator,
        "jensen_shannon_divergence_normalized": js,
        "total_variation_distance": total_variation,
        "target_mass_covered": covered_mass,
        "seed": seed,
    }
    write_json(output_dir / "alignment_report.json", report)
    evidence_note = (
        f"This is a {embedding_space_label} text-to-image planning proxy; audit generated pixels "
        "again after generation."
        if candidate_modality == "text"
        else f"This report measures completed candidate images in the RAISE-derived "
        f"{embedding_space_label} space."
    )
    metric = "n/a" if js is None else f"{js:.6f}"
    tv_text = "n/a" if total_variation is None else f"{total_variation:.6f}"
    generator_text = ", ".join(
        f"{name}={count}" for name, count in sorted(selected_counts_by_generator.items())
    ) or "n/a"
    markdown = f"""# RAISE-only semantic alignment report

- Status: `{status}`
- Real reference: RAISE TIFF only ({len(camera_records)} images)
- RAW/NEF used: no
- Candidate type: `{record_type}`
- Candidate modality: `{candidate_modality}`
- Candidate records: {len(candidate_records)}
- Embedding space: `{embedding_space_label}`
- Camera input: `{camera_input_format}`
- Semantic clusters: {cluster_count}
- Normalized Jensen-Shannon divergence: {metric}
- Total variation distance: {tv_text}
- RAISE target mass covered: {covered_mass:.6f}
- Requested aligned subset: {desired_count}
- Selected candidates: {len(selected_indices)}
- Selection shortfall: {desired_count - len(selected_indices)}
- Selected by generator: {generator_text}

## Interpretation

{evidence_note}

The clustering target describes semantic content only. It does not remove file-format,
resolution, compression, metadata, or source-dataset shortcuts. Those controls must be
applied independently when detector-ready images are exported.
"""
    (output_dir / "alignment_report.md").write_text(markdown, encoding="utf-8")
    return report

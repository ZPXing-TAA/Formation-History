from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

from .io import write_json


def _largest_remainder(values: dict[str, int], total: int) -> dict[str, int]:
    if total < 1:
        raise ValueError("target T2I count must be positive")
    value_total = sum(values.values())
    if value_total < 1:
        raise ValueError("Real reference counts are empty")
    keys = sorted(values)
    raw = np.asarray([values[key] / value_total * total for key in keys])
    quotas = np.floor(raw).astype(np.int64)
    remainder = total - int(quotas.sum())
    order = sorted(
        range(len(keys)),
        key=lambda index: (-(raw[index] - quotas[index]), keys[index]),
    )
    for index in order[:remainder]:
        quotas[index] += 1
    return {key: int(quotas[index]) for index, key in enumerate(keys)}


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def build_prompt_quotas(
    cluster_summary_path: Path,
    category_map_path: Path,
    output_dir: Path,
    *,
    target_t2i_count: int | None = None,
) -> dict[str, Any]:
    """Convert full-Real cluster statistics into human category prompt quotas."""
    with cluster_summary_path.open("r", encoding="utf-8", newline="") as handle:
        clusters = list(csv.DictReader(handle))
    if not clusters:
        raise ValueError("cluster summary is empty")
    required = {"cluster_id", "raise_count", "candidate_count"}
    if not required.issubset(clusters[0]):
        raise ValueError(f"cluster summary must contain {sorted(required)}")

    mapping = json.loads(category_map_path.read_text(encoding="utf-8"))
    category_defs = {row["category_id"]: row for row in mapping["categories"]}
    cluster_defs = {int(row["cluster_id"]): row for row in mapping["clusters"]}
    observed_cluster_ids = {int(row["cluster_id"]) for row in clusters}
    if observed_cluster_ids != set(cluster_defs):
        missing = sorted(observed_cluster_ids - set(cluster_defs))
        extra = sorted(set(cluster_defs) - observed_cluster_ids)
        raise ValueError(f"category map cluster mismatch: missing={missing}, extra={extra}")
    unknown_categories = sorted(
        {row["category_id"] for row in cluster_defs.values()} - set(category_defs)
    )
    if unknown_categories:
        raise ValueError(f"unknown category IDs in cluster map: {unknown_categories}")

    reference_count = sum(int(row["raise_count"]) for row in clusters)
    expected_reference_count = mapping.get("reference_count")
    if expected_reference_count is not None and reference_count != int(
        expected_reference_count
    ):
        raise ValueError(
            f"full Real reference count changed: {reference_count} != "
            f"{expected_reference_count}"
        )
    current_t2i_count = sum(int(row["candidate_count"]) for row in clusters)
    target_t2i_count = target_t2i_count or current_t2i_count

    category_real: dict[str, int] = defaultdict(int)
    category_current: dict[str, int] = defaultdict(int)
    category_clusters: dict[str, list[int]] = defaultdict(list)
    for row in clusters:
        cluster_id = int(row["cluster_id"])
        category_id = cluster_defs[cluster_id]["category_id"]
        category_real[category_id] += int(row["raise_count"])
        category_current[category_id] += int(row["candidate_count"])
        category_clusters[category_id].append(cluster_id)

    category_targets = _largest_remainder(dict(category_real), target_t2i_count)
    cluster_targets = _largest_remainder(
        {row["cluster_id"]: int(row["raise_count"]) for row in clusters},
        target_t2i_count,
    )

    category_rows: list[dict[str, Any]] = []
    quota_categories: list[dict[str, Any]] = []
    for category_id in sorted(category_defs):
        real_count = category_real.get(category_id, 0)
        current_count = category_current.get(category_id, 0)
        target_count = category_targets.get(category_id, 0)
        delta = target_count - current_count
        definition = category_defs[category_id]
        row = {
            "category_id": category_id,
            "category_label": definition["label"],
            "cluster_ids": " ".join(map(str, sorted(category_clusters[category_id]))),
            "real_count": real_count,
            "real_share": real_count / reference_count,
            "prompt_target_quota": target_count,
            "current_t2i_count": current_count,
            "current_t2i_share": current_count / max(current_t2i_count, 1),
            "target_minus_current": delta,
            "supplement_count": max(delta, 0),
            "reduce_or_replace_count": max(-delta, 0),
        }
        category_rows.append(row)
        quota_categories.append(
            {
                **row,
                "prompt_guidance": definition.get("prompt_guidance", ""),
            }
        )

    cluster_rows: list[dict[str, Any]] = []
    for row in sorted(clusters, key=lambda value: int(value["cluster_id"])):
        cluster_id = int(row["cluster_id"])
        current_count = int(row["candidate_count"])
        target_count = cluster_targets[str(cluster_id)]
        delta = target_count - current_count
        cluster_definition = cluster_defs[cluster_id]
        cluster_rows.append(
            {
                "cluster_id": cluster_id,
                "category_id": cluster_definition["category_id"],
                "review_status": cluster_definition.get("review_status", "reviewed"),
                "semantic_summary": cluster_definition.get("semantic_summary", ""),
                "raise_count": int(row["raise_count"]),
                "raise_share": int(row["raise_count"]) / reference_count,
                "current_t2i_count": current_count,
                "diagnostic_target_count": target_count,
                "diagnostic_delta": delta,
                "diagnostic_supplement_count": max(delta, 0),
                "diagnostic_reduce_or_replace_count": max(-delta, 0),
            }
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(
        output_dir / "real_cluster_distribution.csv",
        cluster_rows,
        list(cluster_rows[0]),
    )
    _write_csv(
        output_dir / "prompt_category_distribution.csv",
        category_rows,
        list(category_rows[0]),
    )
    _write_csv(
        output_dir / "cluster_gap_diagnostics.csv",
        cluster_rows,
        list(cluster_rows[0]),
    )

    supplement_total = sum(row["supplement_count"] for row in category_rows)
    reduce_total = sum(row["reduce_or_replace_count"] for row in category_rows)
    quota = {
        "schema_version": "real_guided_t2i_prompt_quota_v1",
        "reference": {
            "manifest_role": "full_real_pool",
            "records": reference_count,
            "quality_scope": (
                "RAISE records after corrupt-image removal and decoded-RGB exact dedup"
            ),
            "embedding_space": mapping.get("embedding_space"),
            "cluster_count": len(clusters),
            "cluster_seed": mapping.get("cluster_seed"),
        },
        "current_t2i_records": current_t2i_count,
        "target_t2i_records": target_t2i_count,
        "quota_basis": (
            "largest-remainder allocation from human categories aggregated over the "
            "complete Real reference distribution"
        ),
        "categories": quota_categories,
        "recommended_replacement_batch": {
            "supplement_total": supplement_total,
            "reduce_or_replace_total": reduce_total,
            "keeps_pool_size_constant": supplement_total == reduce_total,
        },
        "cluster_guidance_role": (
            "diagnostic detail for prompt diversity and targeted replacement; not a "
            "main-pool exact-balance requirement"
        ),
        "cluster_guidance": cluster_rows,
        "unreviewed_cluster_ids": sorted(
            cluster_id
            for cluster_id, row in cluster_defs.items()
            if row.get("review_status") != "reviewed"
        ),
    }
    quota_path = output_dir / "t2i_prompt_quotas.json"
    write_json(quota_path, quota)

    lines = [
        "# Full-Real-guided T2I prompt quota report",
        "",
        f"- Full Real reference: {reference_count}",
        f"- Current T2I: {current_t2i_count}",
        f"- Target T2I: {target_t2i_count}",
        f"- Suggested additions/replacements: {supplement_total}",
        f"- Suggested reductions/replacements: {reduce_total}",
        "",
        "| Category | Real | Real share | Target | Current | Add | Reduce/replace |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in category_rows:
        lines.append(
            f"| {row['category_label']} | {row['real_count']} | "
            f"{row['real_share']:.2%} | {row['prompt_target_quota']} | "
            f"{row['current_t2i_count']} | {row['supplement_count']} | "
            f"{row['reduce_or_replace_count']} |"
        )
    lines.extend(
        [
            "",
            "Category quotas guide prompt construction. Cluster deltas are retained as diagnostics",
            "for within-category diversity and do not require deleting unmatched Real images.",
        ]
    )
    (output_dir / "prompt_quota_report.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return {
        "reference_records": reference_count,
        "current_t2i_records": current_t2i_count,
        "target_t2i_records": target_t2i_count,
        "supplement_total": supplement_total,
        "reduce_or_replace_total": reduce_total,
        "quota_config": str(quota_path),
        "output_dir": str(output_dir),
    }

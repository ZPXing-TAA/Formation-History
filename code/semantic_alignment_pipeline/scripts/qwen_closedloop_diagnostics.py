#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare planned and observed Qwen cluster IDs")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--candidate-weights", type=Path, required=True)
    parser.add_argument("--target-summary", type=Path, required=True)
    parser.add_argument("--output-json", type=Path, required=True)
    parser.add_argument("--output-csv", type=Path, required=True)
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def distribution(counts: Counter[int], clusters: int) -> np.ndarray:
    values = np.asarray([counts[index] for index in range(clusters)], dtype=np.float64)
    return values / values.sum()


def js_divergence(left: np.ndarray, right: np.ndarray) -> float:
    midpoint = 0.5 * (left + right)

    def kl(values: np.ndarray) -> float:
        mask = values > 0
        return float(np.sum(values[mask] * np.log2(values[mask] / midpoint[mask])))

    return 0.5 * (kl(left) + kl(right))


def main() -> int:
    args = parse_args()
    manifest = read_jsonl(args.manifest)
    observed = {row["image_id"]: row for row in read_jsonl(args.candidate_weights)}
    with args.target_summary.open("r", encoding="utf-8", newline="") as handle:
        targets = {
            int(row["cluster_id"]): int(row["desired_count"])
            for row in csv.DictReader(handle)
        }
    clusters = max(targets) + 1
    if len(manifest) != len(observed):
        raise ValueError("manifest and observed assignment counts differ")

    planned_counts: Counter[int] = Counter()
    observed_counts: Counter[int] = Counter()
    transitions: Counter[tuple[int, int]] = Counter()
    generator_planned: dict[str, Counter[int]] = defaultdict(Counter)
    generator_observed: dict[str, Counter[int]] = defaultdict(Counter)
    generator_retained: Counter[str] = Counter()
    for row in manifest:
        image_id = row["image_id"]
        if image_id not in observed:
            raise ValueError(f"missing observed assignment for {image_id}")
        planned = int(row["semantic_cluster_id"])
        assigned = int(observed[image_id]["cluster_id"])
        generator = str(row.get("generator_id") or "ungrouped")
        planned_counts[planned] += 1
        observed_counts[assigned] += 1
        transitions[(planned, assigned)] += 1
        generator_planned[generator][planned] += 1
        generator_observed[generator][assigned] += 1
        if planned == assigned:
            generator_retained[generator] += 1

    planned_dist = distribution(planned_counts, clusters)
    observed_dist = distribution(observed_counts, clusters)
    same_cluster = sum(count for (left, right), count in transitions.items() if left == right)
    generator_rows: dict[str, Any] = {}
    for generator in sorted(generator_planned):
        left = distribution(generator_planned[generator], clusters)
        right = distribution(generator_observed[generator], clusters)
        count = sum(generator_planned[generator].values())
        generator_rows[generator] = {
            "count": count,
            "same_cluster": generator_retained[generator],
            "hard_cluster_retention": generator_retained[generator] / count,
            "planned_vs_observed_js": js_divergence(left, right),
            "planned_vs_observed_tv": float(0.5 * np.abs(left - right).sum()),
        }

    args.output_csv.parent.mkdir(parents=True, exist_ok=True)
    with args.output_csv.open("w", encoding="utf-8", newline="") as handle:
        fields = ["cluster_id", "target_count", "planned_count", "observed_count", "delta"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for cluster in range(clusters):
            writer.writerow(
                {
                    "cluster_id": cluster,
                    "target_count": targets.get(cluster, 0),
                    "planned_count": planned_counts[cluster],
                    "observed_count": observed_counts[cluster],
                    "delta": observed_counts[cluster] - targets.get(cluster, 0),
                }
            )
    report = {
        "schema_version": "qwen_closedloop_diagnostics_v1",
        "records": len(manifest),
        "clusters": clusters,
        "planned_matches_target": all(
            planned_counts[cluster] == targets.get(cluster, 0) for cluster in range(clusters)
        ),
        "same_hard_cluster": same_cluster,
        "hard_cluster_retention": same_cluster / len(manifest),
        "planned_vs_observed_js": js_divergence(planned_dist, observed_dist),
        "planned_vs_observed_tv": float(0.5 * np.abs(planned_dist - observed_dist).sum()),
        "zero_observed_clusters": [
            cluster for cluster in range(clusters) if observed_counts[cluster] == 0
        ],
        "generators": generator_rows,
        "top_off_diagonal_transitions": [
            {"planned_cluster": left, "observed_cluster": right, "count": count}
            for (left, right), count in sorted(
                transitions.items(), key=lambda item: (-item[1], item[0])
            )
            if left != right
        ][:30],
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

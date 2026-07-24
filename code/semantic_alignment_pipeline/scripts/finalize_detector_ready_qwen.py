#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Finalize full-pool manifests and the semantic-matched diagnostic subset "
            "from the detector JPEG Qwen audit"
        )
    )
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--alignment-root", type=Path, required=True)
    parser.add_argument("--namespace", default="raise_t2i_detector_ready_v1_20260720")
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    temporary.replace(path)


def deterministic_key(namespace: str, purpose: str, sample_id: str) -> str:
    return hashlib.sha256(f"{namespace}:{purpose}:{sample_id}".encode("utf-8")).hexdigest()


def main() -> int:
    args = parse_args()
    internal_path = args.dataset_root / "manifests" / "internal_lineage.jsonl"
    release_path = args.dataset_root / "manifests" / "detector_samples.jsonl"
    full_real_path = args.dataset_root / "manifests" / "full_real_pool.jsonl"
    full_t2i_path = args.dataset_root / "manifests" / "full_t2i_pool.jsonl"
    diagnostic_path = (
        args.dataset_root / "manifests" / "semantic_matched_diagnostic_subset.jsonl"
    )
    semantic_weighted_path = (
        args.dataset_root
        / "manifests"
        / "semantic_reweighted_diagnostic_full_pool.jsonl"
    )
    internal = read_jsonl(internal_path)
    internal_by_id = {record["sample_id"]: record for record in internal}
    full_pool_splits = {record["sample_id"]: record["split"] for record in internal}
    release = read_jsonl(release_path)
    camera_assignments = {
        record["image_id"]: record
        for record in read_jsonl(args.alignment_root / "camera_assignments.jsonl")
    }
    candidate_weights = {
        record["image_id"]: record
        for record in read_jsonl(args.alignment_root / "candidate_weights.jsonl")
    }
    selected_rows = read_jsonl(args.alignment_root / "selected_candidates.jsonl")
    selected_ids = {record["image_id"] for record in selected_rows}
    if set(internal_by_id) != set(camera_assignments) | set(candidate_weights):
        raise ValueError("detector records and Qwen assignment records differ")

    for sample_id, record in internal_by_id.items():
        assignment = camera_assignments.get(sample_id) or candidate_weights[sample_id]
        record["detector_qwen_cluster_id"] = int(assignment["cluster_id"])
        record["detector_qwen_cluster_similarity"] = float(assignment["cluster_similarity"])
        record["detector_qwen_semantic_weight"] = float(
            assignment.get("semantic_weight", 1.0)
        )
        record.pop("detector_qwen_strict_semantic_match", None)
        record["detector_qwen_semantic_diagnostic_match"] = sample_id in selected_ids

    real_capacity = Counter(
        (record["split"], record["detector_qwen_cluster_id"])
        for record in internal
        if record["history_label"] == "real"
    )
    selected_counts = Counter(
        (
            internal_by_id[sample_id]["split"],
            internal_by_id[sample_id]["detector_qwen_cluster_id"],
        )
        for sample_id in selected_ids
    )
    split_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in internal:
        split_groups[record["split_group_id"]].append(record)
    movable_real: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for members in split_groups.values():
        if len(members) != 1 or members[0]["history_label"] != "real":
            continue
        record = members[0]
        movable_real[(record["split"], record["detector_qwen_cluster_id"])].append(record)
    for values in movable_real.values():
        values.sort(
            key=lambda record: deterministic_key(
                args.namespace, "final-real-rebalance", record["sample_id"]
            )
        )
    real_split_swaps: list[dict[str, Any]] = []
    while True:
        deficits = sorted(
            (key, count - real_capacity[key])
            for key, count in selected_counts.items()
            if count > real_capacity[key]
        )
        if not deficits:
            break
        (target_split, target_cluster), _ = deficits[0]
        donor_options = []
        for donor_split in ("train", "validation", "controlled_test"):
            if donor_split == target_split:
                continue
            key = (donor_split, target_cluster)
            surplus = real_capacity[key] - selected_counts[key]
            if surplus > 0 and movable_real[key]:
                donor_options.append((-surplus, donor_split, movable_real[key][0]))
        return_options = []
        for (candidate_split, candidate_cluster), candidates in movable_real.items():
            if candidate_split != target_split or candidate_cluster == target_cluster or not candidates:
                continue
            key = (target_split, candidate_cluster)
            surplus = real_capacity[key] - selected_counts[key]
            if surplus > 0:
                return_options.append((-surplus, candidate_cluster, candidates[0]))
        if not donor_options or not return_options:
            break
        _, donor_split, incoming = sorted(donor_options, key=lambda item: (item[0], item[1]))[0]
        _, return_cluster, outgoing = sorted(return_options, key=lambda item: (item[0], item[1]))[0]
        movable_real[(donor_split, target_cluster)].remove(incoming)
        movable_real[(target_split, return_cluster)].remove(outgoing)
        incoming["split"] = target_split
        outgoing["split"] = donor_split
        movable_real[(target_split, target_cluster)].append(incoming)
        movable_real[(donor_split, return_cluster)].append(outgoing)
        real_capacity[(donor_split, target_cluster)] -= 1
        real_capacity[(target_split, target_cluster)] += 1
        real_capacity[(target_split, return_cluster)] -= 1
        real_capacity[(donor_split, return_cluster)] += 1
        real_split_swaps.append(
            {
                "target_split": target_split,
                "donor_split": donor_split,
                "incoming_sample_id": incoming["sample_id"],
                "incoming_cluster": target_cluster,
                "outgoing_sample_id": outgoing["sample_id"],
                "outgoing_cluster": return_cluster,
            }
        )
    replacements: list[dict[str, Any]] = []
    while True:
        deficits = sorted(
            (key, count - real_capacity[key])
            for key, count in selected_counts.items()
            if count > real_capacity[key]
        )
        if not deficits:
            break
        (overfull_split, cluster), overflow = deficits[0]
        removable = sorted(
            (
                internal_by_id[sample_id]
                for sample_id in selected_ids
                if internal_by_id[sample_id]["split"] == overfull_split
                and internal_by_id[sample_id]["detector_qwen_cluster_id"] == cluster
            ),
            key=lambda record: (
                record["detector_qwen_cluster_similarity"],
                deterministic_key(
                    args.namespace, "diagnostic-remove", record["sample_id"]
                ),
            ),
        )
        for removed in removable[:overflow]:
            alternatives = []
            for candidate_id, candidate in candidate_weights.items():
                if candidate_id in selected_ids or int(candidate["cluster_id"]) != cluster:
                    continue
                record = internal_by_id[candidate_id]
                key = (record["split"], cluster)
                spare = real_capacity[key] - selected_counts[key]
                if spare > 0:
                    alternatives.append(
                        (
                            -spare,
                            -float(candidate["cluster_similarity"]),
                            deterministic_key(
                                args.namespace, "diagnostic-add", candidate_id
                            ),
                            record,
                        )
                    )
            if not alternatives:
                raise ValueError(
                    f"no same-cluster replacement for {(overfull_split, cluster)}"
                )
            added = sorted(alternatives, key=lambda item: item[:3])[0][3]
            selected_ids.remove(removed["sample_id"])
            selected_ids.add(added["sample_id"])
            selected_counts[(removed["split"], cluster)] -= 1
            selected_counts[(added["split"], cluster)] += 1
            replacements.append(
                {
                    "cluster_id": cluster,
                    "removed_sample_id": removed["sample_id"],
                    "removed_split": removed["split"],
                    "added_sample_id": added["sample_id"],
                    "added_split": added["split"],
                }
            )

    for record in internal:
        record["detector_qwen_semantic_diagnostic_match"] = (
            record["sample_id"] in selected_ids
        )

    class_counts = Counter(record["history_label"] for record in internal)
    class_weights = {
        label: len(internal) / (len(class_counts) * count)
        for label, count in class_counts.items()
    }
    real_by_cell: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for record in internal:
        if record["history_label"] == "real":
            real_by_cell[(record["split"], record["detector_qwen_cluster_id"])].append(record)
    for values in real_by_cell.values():
        values.sort(
            key=lambda record: deterministic_key(
                args.namespace, "final-diagnostic-real", record["sample_id"]
            )
        )
    final_needed = Counter(
        (
            internal_by_id[sample_id]["split"],
            internal_by_id[sample_id]["detector_qwen_cluster_id"],
        )
        for sample_id in selected_ids
    )
    selected_real = []
    for key, count in sorted(final_needed.items()):
        if len(real_by_cell[key]) < count:
            raise ValueError(f"insufficient final real capacity for {key}")
        selected_real.extend(real_by_cell[key][:count])
    selected_t2i = [internal_by_id[sample_id] for sample_id in sorted(selected_ids)]
    diagnostic_records = []
    for record in selected_real + selected_t2i:
        diagnostic_records.append(
            {
                "schema_version": "detector_ready_semantic_matched_diagnostic_qwen_v1",
                "sample_id": record["sample_id"],
                "image_relpath": record["image_relpath"],
                "target_label": record["history_label"],
                "split": record["split"],
                "sample_weight": 1.0,
            }
        )
    write_jsonl(
        diagnostic_path,
        sorted(diagnostic_records, key=lambda record: record["sample_id"]),
    )

    # The temporary swaps above serve only the diagnostic manifest. Restore the
    # lineage-safe full-pool split before writing the default training views.
    for record in internal:
        record["split"] = full_pool_splits[record["sample_id"]]
    write_jsonl(internal_path, sorted(internal, key=lambda record: record["sample_id"]))

    semantic_weighted_records = []
    for record in release:
        internal_record = internal_by_id[record["sample_id"]]
        record["split"] = internal_record["split"]
        semantic_weighted_record = dict(record)
        semantic_weighted_record["sample_weight"] = (
            class_weights[record["target_label"]]
            * internal_record["detector_qwen_semantic_weight"]
        )
        semantic_weighted_records.append(semantic_weighted_record)
        record["sample_weight"] = class_weights[record["target_label"]]
    release = sorted(release, key=lambda record: record["sample_id"])
    write_jsonl(release_path, release)
    write_jsonl(
        semantic_weighted_path,
        sorted(semantic_weighted_records, key=lambda record: record["sample_id"]),
    )
    write_jsonl(
        full_real_path,
        [record for record in release if record["target_label"] == "real"],
    )
    write_jsonl(
        full_t2i_path,
        [record for record in release if record["target_label"] == "text_to_image"],
    )

    report = {
        "schema_version": "detector_ready_qwen_finalization_v2",
        "status": "complete",
        "full_records": len(internal),
        "semantic_matched_diagnostic_records": len(diagnostic_records),
        "semantic_matched_diagnostic_records_per_label": len(selected_ids),
        "diagnostic_only_real_split_swaps": real_split_swaps,
        "diagnostic_t2i_replacements": replacements,
        "semantic_matched_diagnostic_split_counts": dict(
            sorted(Counter(record["split"] for record in selected_t2i).items())
        ),
        "full_release_weight": "class_balance_only",
        "recommended_training_manifest": str(release_path),
        "full_real_pool_manifest": str(full_real_path),
        "full_t2i_pool_manifest": str(full_t2i_path),
        "semantic_matched_diagnostic_manifest": str(diagnostic_path),
        "semantic_reweighted_diagnostic_full_pool_manifest": str(
            semantic_weighted_path
        ),
        "sampling_policy": (
            "Use a balanced sampler or class-weighted loss on the full pools; "
            "rotate Real samples across epochs. The semantic-matched subset and "
            "semantic-reweighted full pool are diagnostic views."
        ),
    }
    report_path = args.dataset_root / "audits" / "qwen_detector_ready" / "finalization_report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    export_report_path = args.dataset_root / "export_report.json"
    export_report = json.loads(export_report_path.read_text(encoding="utf-8"))
    export_report["detector_qwen_finalization"] = report
    export_report.pop("strict_semantic_records", None)
    export_report.pop("strict_semantic_per_label", None)
    export_report.pop("strict_semantic_manifest", None)
    export_report["semantic_matched_diagnostic_records"] = len(diagnostic_records)
    export_report["semantic_matched_diagnostic_per_label"] = len(selected_ids)
    export_report["semantic_matched_diagnostic_manifest"] = str(diagnostic_path)
    export_report["full_real_pool_manifest"] = str(full_real_path)
    export_report["full_t2i_pool_manifest"] = str(full_t2i_path)
    export_report["recommended_training_manifest"] = str(release_path)
    export_report["default_sampling_policy"] = report["sampling_policy"]
    export_report_path.write_text(
        json.dumps(export_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

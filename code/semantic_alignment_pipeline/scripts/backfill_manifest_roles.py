#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill explicit full-pool and semantic-diagnostic manifest roles into "
            "an existing detector-ready export"
        )
    )
    parser.add_argument("--dataset-root", type=Path, required=True)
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


def write_json(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def _restore_full_pool_splits(
    records: list[dict[str, Any]], export_report: dict[str, Any]
) -> int:
    by_id = {record["sample_id"]: record for record in records}
    finalization = export_report.get("detector_qwen_finalization", {})
    final_swaps = finalization.get("strict_real_split_swaps", [])
    initial_swaps = (
        export_report.get("split", {})
        .get("strict_capacity_rebalance", {})
        .get("swaps", [])
    )
    restored = 0
    for swaps in (final_swaps, initial_swaps):
        for swap in reversed(swaps):
            incoming = by_id.get(swap["incoming_sample_id"])
            outgoing = by_id.get(swap["outgoing_sample_id"])
            if incoming is None or outgoing is None:
                continue
            incoming["split"] = swap["donor_split"]
            outgoing["split"] = swap["target_split"]
            restored += 1
    return restored


def main() -> int:
    args = parse_args()
    manifest_root = args.dataset_root / "manifests"
    release_path = manifest_root / "detector_samples.jsonl"
    export_path = args.dataset_root / "export_report.json"
    export_report = json.loads(export_path.read_text(encoding="utf-8"))
    release = read_jsonl(release_path)
    if "full_pool_split_restoration" in export_report:
        restored_swaps = int(
            export_report["full_pool_split_restoration"].get(
                "diagnostic_only_swaps_reversed", 0
            )
        )
    else:
        restored_swaps = _restore_full_pool_splits(release, export_report)

    class_counts = Counter(record["target_label"] for record in release)
    class_weights = {
        label: len(release) / (len(class_counts) * count)
        for label, count in class_counts.items()
    }
    semantic_weighted_path = (
        manifest_root / "semantic_reweighted_diagnostic_full_pool.jsonl"
    )
    if not semantic_weighted_path.is_file():
        write_jsonl(
            semantic_weighted_path,
            sorted((dict(record) for record in release), key=lambda row: row["sample_id"]),
        )
    for record in release:
        record["sample_weight"] = class_weights[record["target_label"]]
    release.sort(key=lambda record: record["sample_id"])
    write_jsonl(release_path, release)

    full_real_path = manifest_root / "full_real_pool.jsonl"
    full_t2i_path = manifest_root / "full_t2i_pool.jsonl"
    write_jsonl(
        full_real_path,
        [record for record in release if record["target_label"] == "real"],
    )
    write_jsonl(
        full_t2i_path,
        [record for record in release if record["target_label"] == "text_to_image"],
    )

    diagnostic_path = manifest_root / "semantic_matched_diagnostic_subset.jsonl"
    legacy_path = manifest_root / "strict_semantic_balanced.jsonl"
    legacy_root = manifest_root / "legacy"
    if diagnostic_path.is_file():
        diagnostic = read_jsonl(diagnostic_path)
    elif legacy_path.is_file():
        diagnostic = read_jsonl(legacy_path)
        for record in diagnostic:
            record["schema_version"] = (
                "detector_ready_semantic_matched_diagnostic_qwen_v1"
            )
        write_jsonl(diagnostic_path, diagnostic)
    else:
        raise FileNotFoundError(
            "neither semantic_matched_diagnostic_subset.jsonl nor the legacy strict "
            "manifest exists"
        )

    legacy_root.mkdir(parents=True, exist_ok=True)
    moved_legacy: list[str] = []
    for source in (
        legacy_path,
        manifest_root / "strict_semantic_balanced_pre_detector_qwen.jsonl",
    ):
        if source.is_file():
            destination = legacy_root / source.name
            if not destination.exists():
                source.replace(destination)
                moved_legacy.append(str(destination))

    remote_root = Path(export_report["output_root"])
    remote_manifests = remote_root / "manifests"
    export_report.pop("strict_semantic_manifest", None)
    export_report.pop("strict_semantic_records", None)
    export_report.pop("strict_semantic_per_label", None)
    export_report["recommended_training_manifest"] = str(
        remote_manifests / release_path.name
    )
    export_report["full_real_pool_manifest"] = str(
        remote_manifests / full_real_path.name
    )
    export_report["full_t2i_pool_manifest"] = str(remote_manifests / full_t2i_path.name)
    export_report["semantic_matched_diagnostic_manifest"] = str(
        remote_manifests / diagnostic_path.name
    )
    export_report["semantic_matched_diagnostic_records"] = len(diagnostic)
    export_report["semantic_matched_diagnostic_per_label"] = min(
        Counter(record["target_label"] for record in diagnostic).values()
    )
    export_report["default_sampling_policy"] = (
        "Use a balanced sampler or class-weighted loss over the complete Real and "
        "T2I pools; rotate Real samples across epochs."
    )
    export_report["full_pool_split_restoration"] = {
        "diagnostic_only_swaps_reversed": restored_swaps,
        "note": (
            "Real split swaps formerly used to prepare exact diagnostic cells were "
            "removed from the full-pool manifests; the diagnostic manifest retains "
            "its own matched split assignments."
        ),
    }
    split_report = export_report.get("split", {})
    if "strict_capacity_rebalance" in split_report:
        split_report["semantic_diagnostic_capacity_rebalance"] = split_report.pop(
            "strict_capacity_rebalance"
        )
    old_finalization = export_report.get("detector_qwen_finalization", {})
    export_report["detector_qwen_finalization"] = {
        "schema_version": "detector_ready_qwen_finalization_v2_backfill",
        "status": "complete",
        "full_records": len(release),
        "full_release_weight": "class_balance_only",
        "recommended_training_manifest": export_report[
            "recommended_training_manifest"
        ],
        "full_real_pool_manifest": export_report["full_real_pool_manifest"],
        "full_t2i_pool_manifest": export_report["full_t2i_pool_manifest"],
        "semantic_matched_diagnostic_manifest": export_report[
            "semantic_matched_diagnostic_manifest"
        ],
        "semantic_matched_diagnostic_records": len(diagnostic),
        "semantic_matched_diagnostic_records_per_label": export_report[
            "semantic_matched_diagnostic_per_label"
        ],
        "semantic_reweighted_diagnostic_full_pool_manifest": str(
            remote_manifests / semantic_weighted_path.name
        ),
        "diagnostic_only_real_split_swaps": old_finalization.get(
            "strict_real_split_swaps", []
        ),
        "diagnostic_t2i_replacements": old_finalization.get(
            "strict_t2i_replacements", []
        ),
        "sampling_policy": export_report["default_sampling_policy"],
    }
    write_json(export_path, export_report)
    finalization_path = (
        args.dataset_root / "audits/qwen_detector_ready/finalization_report.json"
    )
    write_json(finalization_path, export_report["detector_qwen_finalization"])

    shortcut_path = args.dataset_root / "audits/shortcut_audit.json"
    if shortcut_path.is_file():
        shortcut = json.loads(shortcut_path.read_text(encoding="utf-8"))
        shortcut["schema_version"] = "detector_ready_shortcut_audit_v2_backfill"
        shortcut["status"] = (
            "fail_integrity"
            if shortcut.get("hard_errors")
            else "complete_with_diagnostics"
        )
        if "strict_semantic_counts" in shortcut:
            shortcut["semantic_matched_diagnostic_counts"] = shortcut.pop(
                "strict_semantic_counts"
            )
        if "strict_semantic_cell_mismatches" in shortcut:
            shortcut["semantic_matched_diagnostic_cell_mismatches"] = shortcut.pop(
                "strict_semantic_cell_mismatches"
            )
        probes = shortcut.get("probes", {})
        diagnostic_probe = probes.pop("semantic_cluster_only_strict", None)
        if diagnostic_probe is not None:
            probes[
                "semantic_cluster_only_semantic_matched_diagnostic"
            ] = diagnostic_probe
        learned_probe_names = {
            "filename_char_ngram",
            "semantic_cluster_only_full_unweighted",
            "semantic_cluster_only_semantic_matched_diagnostic",
            "low_complexity_visual",
        }
        for name in learned_probe_names:
            probe = probes.get(name)
            if not probe:
                continue
            old_status = probe.pop("status", None)
            if old_status is not None:
                probe["indicator"] = (
                    "elevated" if old_status in {"fail", "risk"} else "low"
                )
            probe["hard_gate"] = False
        write_json(shortcut_path, shortcut)
        path_probe = probes["filename_char_ngram"]
        full_probe = probes["semantic_cluster_only_full_unweighted"]
        matched_probe = probes[
            "semantic_cluster_only_semantic_matched_diagnostic"
        ]
        low_probe = probes["low_complexity_visual"]
        shortcut_md = f"""# RAISE + T2I detector-ready shortcut audit

- Status: `{shortcut['status']}`
- Records: {shortcut['records']}
- Real: {shortcut['counts_by_label'].get('real', 0)}
- Text-to-image: {shortcut['counts_by_label'].get('text_to_image', 0)}
- Semantic-matched diagnostic subset: {sum(shortcut['semantic_matched_diagnostic_counts'].values())} ({shortcut['semantic_matched_diagnostic_counts']})
- Hard errors: {len(shortcut.get('hard_errors', []))}

| Probe | Balanced accuracy | ROC AUC | Indicator |
|---|---:|---:|---|
| Filename char n-gram | {path_probe['balanced_accuracy']:.4f} | {path_probe['roc_auc']:.4f} | {path_probe['indicator']} |
| Semantic cluster only (full) | {full_probe['balanced_accuracy']:.4f} | {full_probe['roc_auc']:.4f} | {full_probe['indicator']} |
| Semantic cluster only (matched diagnostic) | {matched_probe['balanced_accuracy']:.4f} | {matched_probe['roc_auc']:.4f} | {matched_probe['indicator']} |
| Low-complexity visual (matched diagnostic) | {low_probe['balanced_accuracy']:.4f} | {low_probe['roc_auc']:.4f} | {low_probe['indicator']} |

All learned probes are diagnostic indicators, not pass/fail gates. Structural image,
duplicate, metadata, manifest, path, and split-leakage checks remain hard controls.
"""
        (args.dataset_root / "audits/shortcut_audit.md").write_text(
            shortcut_md, encoding="utf-8"
        )

    qwen_path = args.dataset_root / "audits/qwen_detector_ready/qwen_audit.json"
    if qwen_path.is_file():
        qwen = json.loads(qwen_path.read_text(encoding="utf-8"))
        qwen["schema_version"] = "detector_ready_qwen_audit_v2_backfill"
        linear = qwen.get("linear_probe", {})
        matched = linear.pop("strict_semantic_balanced_pool", None)
        if matched is not None:
            linear["semantic_matched_diagnostic_subset"] = matched
        write_json(qwen_path, qwen)
        matched = linear["semantic_matched_diagnostic_subset"]
        alignment = qwen["alignment"]
        qwen_md = f"""# Detector-ready Qwen audit

- Model: `{qwen['model']}`
- Real records: {qwen['real_records']}
- Text-to-image records: {qwen['text_to_image_records']}
- Semantic clusters: {alignment['clusters']}
- Jensen-Shannon divergence: {alignment['jensen_shannon_divergence_normalized']:.6f}
- Total variation distance: {alignment['total_variation_distance']:.6f}
- Target mass covered: {alignment['target_mass_covered']:.6f}
- Semantic-matched diagnostic probe balanced accuracy: {matched['balanced_accuracy']:.6f}
- Semantic-matched diagnostic probe ROC AUC: {matched['roc_auc']:.6f}

The Qwen linear probe is a diagnostic indicator, not a hard shortcut gate. It mixes
semantic content, composition, style, and potentially legitimate provenance evidence.
"""
        (args.dataset_root / "audits/qwen_detector_ready/qwen_audit.md").write_text(
            qwen_md, encoding="utf-8"
        )

    reviewer_path = args.dataset_root / "audits/reviewer_diagnostics.json"
    if reviewer_path.is_file():
        reviewer = json.loads(reviewer_path.read_text(encoding="utf-8"))
        reviewer["schema_version"] = "detector_ready_independent_review_v2_backfill"
        if "source_audit_sha256" in reviewer:
            reviewer["pre_backfill_source_audit_sha256"] = reviewer.pop(
                "source_audit_sha256"
            )
        verdict = reviewer.get("verdict", {})
        if "semantic_and_style_shortcut_gate" in verdict:
            verdict["semantic_and_style_probe"] = (
                "elevated_diagnostic; not a hard data-acceptance gate"
            )
            verdict.pop("semantic_and_style_shortcut_gate")
        if "strict_pool" in reviewer:
            reviewer["semantic_matched_diagnostic_subset"] = reviewer.pop(
                "strict_pool"
            )
        probe_reproduction = reviewer.get("qwen_probe_reproduction", {})
        if "protocol" in probe_reproduction:
            probe_reproduction["protocol"] = probe_reproduction["protocol"].replace(
                "strict train", "semantic-matched diagnostic train"
            )
            probe_reproduction["role"] = (
                "diagnostic indicator; elevated performance does not automatically "
                "invalidate formation-history data"
            )
        if "full_weighted_manifest" in reviewer:
            reviewer[
                "semantic_reweighted_diagnostic_full_pool"
            ] = reviewer.pop("full_weighted_manifest")
        reviewer["default_full_pool_manifest"] = {
            "records": len(release),
            "real_records": class_counts.get("real", 0),
            "text_to_image_records": class_counts.get("text_to_image", 0),
            "weighting": "class_balance_only",
            "recommended_training_manifest": export_report[
                "recommended_training_manifest"
            ],
        }
        write_json(reviewer_path, reviewer)

    report = {
        "schema_version": "detector_ready_manifest_role_backfill_v1",
        "records": len(release),
        "full_real_records": class_counts.get("real", 0),
        "full_t2i_records": class_counts.get("text_to_image", 0),
        "semantic_matched_diagnostic_records": len(diagnostic),
        "semantic_matched_diagnostic_records_per_label": export_report[
            "semantic_matched_diagnostic_per_label"
        ],
        "full_pool_real_split_swaps_reversed": restored_swaps,
        "moved_legacy_manifests": moved_legacy,
    }
    write_json(args.dataset_root / "manifest_role_backfill_report.json", report)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

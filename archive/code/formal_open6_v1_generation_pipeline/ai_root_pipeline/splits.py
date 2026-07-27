from __future__ import annotations

import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Iterable


SPLITS = ("train", "validation", "controlled_test")
RATIOS = {"train": 0.8, "validation": 0.1, "controlled_test": 0.1}


def _stable_int(*parts: object) -> int:
    payload = "\x1f".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(payload).digest()[:8], "big")


def _target_counts(total: int) -> dict[str, int]:
    train = round(total * RATIOS["train"])
    validation = round(total * RATIOS["validation"])
    return {"train": train, "validation": validation, "controlled_test": total - train - validation}


def assign_splits(records: list[dict[str, Any]], *, seed: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    sample_ids = [record["sample_id"] for record in records]
    if len(sample_ids) != len(set(sample_ids)):
        raise ValueError("duplicate sample_id in split input")
    eligible = [
        record for record in records
        if record.get("qa_status") == "pass"
        and record.get("sample_status") == "accepted"
        and record.get("include_in_training") is True
    ]
    excluded = len(records) - len(eligible)

    # content_anchor_variant_id closes all slot/view variants of one semantic
    # scene. It is stronger than prompt_group_id, which closes only the models
    # and seed sweep for one concrete prompt variant.
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in eligible:
        key = (
            record.get("content_anchor_variant_id")
            or record.get("prompt_group_id")
            or record.get("request_group_id")
            or record["sample_id"]
        )
        groups[key].append(record)

    group_items = sorted(
        groups.items(),
        key=lambda item: (-len(item[1]), _stable_int(seed, item[0])),
    )
    global_targets = _target_counts(len(eligible))
    global_counts: Counter[str] = Counter()

    stratum_totals: Counter[tuple[str, str]] = Counter(
        (record["generator_id"], record["prompt_family"]) for record in eligible
    )
    stratum_targets = {key: _target_counts(total) for key, total in stratum_totals.items()}
    stratum_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    group_assignments: dict[str, str] = {}

    for group_id, members in group_items:
        group_strata = Counter((record["generator_id"], record["prompt_family"]) for record in members)
        candidate_scores: list[tuple[float, int, str]] = []
        for split in SPLITS:
            global_target = max(global_targets[split], 1)
            global_fill = (global_counts[split] + len(members)) / global_target
            stratum_fill = 0.0
            for stratum, amount in group_strata.items():
                target = max(stratum_targets[stratum][split], 1)
                stratum_fill += (stratum_counts[stratum][split] + amount) / target
            # Global 8:1:1 is the primary invariant. A small stratum term only
            # breaks near-ties so rare generator/family buckets do not dominate
            # and pull the whole dataset away from the requested ratio.
            # Keep the coefficient deliberately tiny: strata break ties but
            # cannot override the dataset-level 8:1:1 target.
            score = global_fill + 0.001 * stratum_fill / max(len(group_strata), 1)
            candidate_scores.append((score, _stable_int(seed, group_id, split), split))
        _, _, chosen = min(candidate_scores)
        group_assignments[group_id] = chosen
        global_counts[chosen] += len(members)
        for stratum, amount in group_strata.items():
            stratum_counts[stratum][chosen] += amount

    assigned: list[dict[str, Any]] = []
    for record in eligible:
        group_id = (
            record.get("content_anchor_variant_id")
            or record.get("prompt_group_id")
            or record.get("request_group_id")
            or record["sample_id"]
        )
        output = dict(record)
        output["split"] = group_assignments[group_id]
        assigned.append(output)
    assigned.sort(key=lambda record: record["sample_id"])

    per_generator: dict[str, Counter[str]] = defaultdict(Counter)
    per_family: dict[str, Counter[str]] = defaultdict(Counter)
    for record in assigned:
        per_generator[record["generator_id"]][record["split"]] += 1
        per_family[record["prompt_family"]][record["split"]] += 1
    leakage_counts: dict[str, int] = {}
    for field in ("content_anchor_variant_id", "prompt_group_id", "request_group_id", "seed_group_id"):
        observed: dict[str, set[str]] = defaultdict(set)
        for record in assigned:
            value = record.get(field)
            if value is not None:
                observed[value].add(record["split"])
        report_field = field[:-3] if field.endswith("_id") else field
        leakage_counts[f"{report_field}_crosses_splits"] = sum(
            len(splits) > 1 for splits in observed.values()
        )
    report = {
        "schema_version": "ai_root_split_report_v1",
        "seed": seed,
        "input_records": len(records),
        "eligible_records": len(eligible),
        "excluded_not_accepted": excluded,
        "group_count": len(groups),
        "grouping_rule": "content_anchor_variant_id_then_prompt_group_id",
        "target_counts": global_targets,
        "actual_counts": {split: global_counts[split] for split in SPLITS},
        "counts_by_generator": {
            key: {split: value[split] for split in SPLITS} for key, value in sorted(per_generator.items())
        },
        "counts_by_prompt_family": {
            key: {split: value[split] for split in SPLITS} for key, value in sorted(per_family.items())
        },
        "leakage_checks": leakage_counts,
    }
    return assigned, report


def _read_sidecars(output_root: Path) -> list[dict[str, Any]]:
    records = []
    for path in sorted((output_root / "ai_generated_root").rglob("*.json")):
        records.append(json.loads(path.read_text(encoding="utf-8")))
    return records


def _atomic_jsonl(path: Path, records: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with temp.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temp, path)


def build_split_manifest(output_root: Path, destination: Path, report_path: Path, *, seed: int) -> dict[str, Any]:
    assigned, report = assign_splits(_read_sidecars(output_root), seed=seed)
    _atomic_jsonl(destination, assigned)
    temp = report_path.with_name(f".{report_path.name}.{os.getpid()}.tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(temp, report_path)
    return report

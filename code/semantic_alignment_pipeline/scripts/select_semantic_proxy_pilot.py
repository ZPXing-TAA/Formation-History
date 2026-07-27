#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import defaultdict
from pathlib import Path
from typing import Any


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Select a deterministic source-proxy pilot")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--group-field", default="camera_model")
    parser.add_argument("--seed", type=int, default=20260725)
    parser.add_argument(
        "--match-ids-from",
        type=Path,
        help="select exactly the image IDs present in another pilot manifest",
    )
    return parser.parse_args()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    os.replace(temporary, path)


def stable_key(seed: int, image_id: str) -> str:
    return hashlib.sha256(f"{seed}:{image_id}".encode("utf-8")).hexdigest()


def largest_remainder_counts(sizes: dict[str, int], total: int) -> dict[str, int]:
    size_sum = sum(sizes.values())
    exact = {key: total * size / size_sum for key, size in sizes.items()}
    counts = {key: int(value) for key, value in exact.items()}
    remaining = total - sum(counts.values())
    order = sorted(sizes, key=lambda key: (-(exact[key] - counts[key]), key))
    for key in order[:remaining]:
        counts[key] += 1
    return counts


def select_records(
    records: list[dict[str, Any]],
    *,
    count: int,
    group_field: str,
    seed: int,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    if count < 1 or count > len(records):
        raise ValueError(f"pilot count must be in [1, {len(records)}]")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        group = str(record.get(group_field) or "unspecified")
        groups[group].append(record)
    for group_records in groups.values():
        group_records.sort(key=lambda record: stable_key(seed, str(record["image_id"])))

    if count >= len(groups):
        base = {group: 1 for group in groups}
        remaining = count - len(groups)
        capacities = {group: len(values) - 1 for group, values in groups.items()}
        extra = largest_remainder_counts(
            {group: size for group, size in capacities.items() if size > 0},
            remaining,
        ) if remaining else {}
        quotas = {group: base[group] + extra.get(group, 0) for group in groups}
    else:
        quotas = largest_remainder_counts(
            {group: len(values) for group, values in groups.items()},
            count,
        )
    selected = [
        record
        for group in sorted(groups)
        for record in groups[group][: quotas.get(group, 0)]
    ]
    if len(selected) != count:
        raise AssertionError(f"selected {len(selected)} records instead of {count}")
    selected.sort(key=lambda record: str(record["image_id"]))
    return selected, {group: quotas.get(group, 0) for group in sorted(groups)}


def main() -> int:
    args = parse_args()
    records = read_jsonl(args.manifest)
    by_id = {str(record["image_id"]): record for record in records}
    if len(by_id) != len(records):
        raise ValueError("input manifest contains duplicate image IDs")
    if args.match_ids_from:
        requested = [str(record["image_id"]) for record in read_jsonl(args.match_ids_from)]
        if len(set(requested)) != len(requested):
            raise ValueError("matching manifest contains duplicate image IDs")
        missing = sorted(set(requested).difference(by_id))
        if missing:
            raise ValueError(f"matching manifest IDs are absent: {missing[:5]}")
        if len(requested) != args.count:
            raise ValueError(
                f"matching manifest contains {len(requested)} IDs, expected {args.count}"
            )
        selected = [by_id[image_id] for image_id in requested]
        quotas: dict[str, int] = {}
        for record in selected:
            group = str(record.get(args.group_field) or "unspecified")
            quotas[group] = quotas.get(group, 0) + 1
    else:
        selected, quotas = select_records(
            records,
            count=args.count,
            group_field=args.group_field,
            seed=args.seed,
        )
    write_jsonl(args.output, selected)
    print(
        json.dumps(
            {
                "records": len(selected),
                "group_field": args.group_field,
                "counts_by_group": dict(sorted(quotas.items())),
                "seed": args.seed,
                "output": str(args.output),
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
